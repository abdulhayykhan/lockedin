"""Audit ops regressions: CI deploy honesty, cleanup queries, caps, tooling.

Covers the deploy workflow (Firebase Hosting share-link redirect only,
documented Vercel gating), expiry-driven upload cleanup, the raised
retrieval fallback caps, the ingest-retry batch size, and the shared
asset version script.
"""

import asyncio
import importlib.util
import inspect
import json
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
UNI = "fast-nuces"


def _workflow() -> str:
    return (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8")


# --------------------------------------------------------------- CI deploys


def test_firebase_is_hosting_redirect_only_in_ci():
    workflow = _workflow()
    assert "Deploy Firebase Hosting redirect sites only" in workflow
    assert "Deploy Firestore rules and indexes" not in workflow
    assert "firestore:rules" not in workflow
    assert ".github/firebase-cli" not in workflow
    assert "Firebase Hosting deploy skipped" in workflow
    assert "FIREBASE_SERVICE_ACCOUNT" in workflow
    assert "npx" not in workflow


def test_vercel_gating_is_documented_honestly():
    workflow = _workflow()
    # Production is gated on tests: Git auto-deploys for main are off
    # in vercel.json, and the CI deploy job needs test + secret-scan.
    assert "deploymentEnabled" in workflow
    assert "needs: [test, secret-scan]" in workflow
    vercel = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
    assert vercel["git"]["deploymentEnabled"]["main"] is False


# ------------------------------------------------- Firebase hosting only


def test_firebase_json_has_hosting_redirect_only():
    config = json.loads((ROOT / "firebase.json").read_text(encoding="utf-8"))
    assert set(config) == {"hosting"}
    assert {site["site"] for site in config["hosting"]} == {
        "lockedin-karachi-2026",
        "lockedin-khi",
    }
    assert not (ROOT / "firebase/firestore.rules").exists()
    assert not (ROOT / "firebase/firestore.indexes.json").exists()
    assert not (ROOT / "firebase/storage.rules").exists()


# ------------------------------------------------------------ upload cleanup


def test_upload_cleanup_finds_expired_behind_many_unexpired(db, fake_storage):
    from app.services import uploads

    now = time.time()
    # More unexpired reservations than the cleanup limit: a status query
    # filtered in Python would never reach the expired one behind them.
    for i in range(150):
        db.collection("pendingUploads").document(f"fresh-{i}").set(
            {
                "uid": "alice",
                "uniId": UNI,
                "storagePath": f"tenants/{UNI}/users/alice/vault/fresh{i}/f.pdf",
                "sizeBytes": 10,
                "status": "pending",
                "expiresAtEpoch": now + 3600,
            }
        )
    expired_path = f"tenants/{UNI}/users/alice/vault/orphan/f.pdf"
    db.collection("pendingUploads").document("expired").set(
        {
            "uid": "alice",
            "uniId": UNI,
            "storagePath": expired_path,
            "sizeBytes": 10,
            "status": "pending",
            "expiresAtEpoch": now - 60,
        }
    )
    fake_storage.blobs[expired_path] = b"%PDF-orphan"

    result = uploads.cleanup_expired_uploads(db)

    assert result["expired"] == 1
    assert result["objectsDeleted"] == 1
    assert expired_path not in fake_storage.blobs
    remaining = db.all("pendingUploads")
    assert "expired" not in remaining
    assert len(remaining) == 150


# ---------------------------------------------------------- retrieval fallback


def _seed_item(db, item_id, *, title=None):
    db.collection("vaultItems").document(item_id).set(
        {
            "uid": "me",
            "uniId": UNI,
            "visibility": "private",
            "sectionId": None,
            "title": title or item_id,
            "courseId": "CS2001",
            "week": 5,
            "chunkCount": 1,
        }
    )


def _seed_chunk(db, chunk_id, item_id, *, text):
    db.collection("chunks").document(chunk_id).set(
        {
            "uid": "me",
            "uniId": UNI,
            "itemId": item_id,
            "courseId": "CS2001",
            "week": 5,
            "text": text,
            "embedding": [1.0, 0.0, 0.0],
        }
    )


@pytest.fixture
def fallback_db(db, monkeypatch):
    from app.services import embeddings

    async def fake_embed(texts, task_type="RETRIEVAL_DOCUMENT", **_kwargs):
        return [[1.0, 0.0, 0.0] for _ in texts]

    monkeypatch.setattr(embeddings, "embed_texts", fake_embed)
    db.vector_search_error = RuntimeError("vector index not found")
    return db


def _retrieve(db, **kw):
    from app.services import retrieval

    defaults = dict(
        uid="me", uni_id=UNI, section_ids=[], query="avl rotations", limit=2
    )
    defaults.update(kw)
    return asyncio.run(retrieval.retrieve_study_context(db, **defaults))


def test_retrieval_fallback_reaches_items_beyond_old_60_item_cap(fallback_db):
    for i in range(100):
        _seed_item(fallback_db, f"item-{i:03d}")
    _seed_item(fallback_db, "item-target")
    _seed_chunk(
        fallback_db, "c-target", "item-target", text="avl rotations deep passage"
    )

    results = _retrieve(fallback_db)

    assert [r["text"] for r in results] == ["avl rotations deep passage"]


def test_retrieval_fallback_reaches_chunks_beyond_old_200_chunk_cap(fallback_db):
    _seed_item(fallback_db, "big-item")
    for i in range(250):
        _seed_chunk(
            fallback_db, f"c-{i:03d}", "big-item", text=f"unrelated filler {i}"
        )
    _seed_chunk(
        fallback_db, "c-target", "big-item", text="avl rotations final passage"
    )

    results = _retrieve(fallback_db, limit=1)

    assert [r["text"] for r in results] == ["avl rotations final passage"]


# ------------------------------------------------------------- ingest retry


def test_ingest_retry_processes_a_batch_of_100_due_items(db, monkeypatch):
    from app.agents import orchestrator

    assert (
        inspect.signature(orchestrator.process_ingest_retry_queue)
        .parameters["limit"]
        .default
        == 100
    )

    # Not-yet-due backlog larger than the batch must not hide due items.
    for i in range(150):
        db.collection("ingestRetryQueue").document(f"later-{i}").set(
            {
                "itemId": f"later-{i}",
                "uid": "alice",
                "uniId": UNI,
                "status": "queued",
                "nextRetryAt": "2999-01-01T00:00:00+00:00",
            }
        )
    for i in range(25):
        db.collection("ingestRetryQueue").document(f"due-{i}").set(
            {
                "itemId": f"due-{i}",
                "uid": "alice",
                "uniId": UNI,
                "status": "queued",
                "nextRetryAt": "2020-01-01T00:00:00+00:00",
            }
        )

    async def fake_retry(db_, user, profile, item_id):
        return {"item": {"status": "ready"}}

    monkeypatch.setattr(orchestrator, "retry_ingest_item", fake_retry)
    result = asyncio.run(orchestrator.process_ingest_retry_queue(db))

    # 25 due items in one run: beyond the old batch of 20.
    assert result["processed"] == 25
    assert result["succeeded"] == 25
    assert result["due"] == 25


# ------------------------------------------------------------- asset versions


def _load_version_script():
    spec = importlib.util.spec_from_file_location(
        "version_assets", ROOT / "scripts/version_assets.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_frontend_assets_share_one_version():
    module = _load_version_script()
    counts = module.collect_versions(ROOT)
    assert len(counts) == 1, dict(counts)
    assert sum(counts.values()) > 100


def test_version_assets_bump_rewrites_html_and_js_imports(tmp_path):
    module = _load_version_script()
    frontend = tmp_path / "frontend"
    (frontend / "js/pages").mkdir(parents=True)
    (frontend / "index.html").write_text(
        '<link href="css/base.css?v=old-1" />'
        '<script type="module" src="js/pages/home.js?v=old-1"></script>'
        '<a href="dashboard.html?from=home">open</a>',
        encoding="utf-8",
    )
    (frontend / "js/pages/home.js").write_text(
        'import { apiFetch } from "../lib/api.js?v=old-1";\n'
        'const url = "/api/items?v=keep-me";\n',
        encoding="utf-8",
    )

    changed_files, replacements = module.bump(tmp_path, "20261218-1")

    assert (changed_files, replacements) == (2, 3)
    assert set(module.collect_versions(tmp_path)) == {"20261218-1"}
    home = (frontend / "js/pages/home.js").read_text(encoding="utf-8")
    assert "/api/items?v=keep-me" in home  # non-asset query untouched
    with pytest.raises(ValueError):
        module.bump(tmp_path, "bad version!")
