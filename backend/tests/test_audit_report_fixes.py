"""Regression tests for the 2026-12-18 codebase analysis findings."""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.agents.moderation import ModerationResult
from tests.conftest import UNI, auth


def test_unverified_preregistered_password_discarded(monkeypatch):
    from app.routers import auth as auth_router

    calls = {}
    record = SimpleNamespace(
        uid="victim", email_verified=False,
        provider_data=[SimpleNamespace(provider_id="password")],
    )
    monkeypatch.setattr(auth_router, "init_firebase", lambda: None)
    monkeypatch.setattr(auth_router.fb_auth, "get_user_by_email", lambda e: record)
    monkeypatch.setattr(auth_router.fb_auth, "update_user",
                        lambda uid, **kw: calls.update(kw) or record)
    monkeypatch.setattr(auth_router.fb_auth, "revoke_refresh_tokens",
                        lambda uid: calls.update(revoked=uid))
    uid, password_set = auth_router._upsert_verified_firebase_user("victim@nu.edu.pk", None)
    assert uid == "victim" and password_set is False
    assert calls["email_verified"] is True
    assert calls["password"] and len(calls["password"]) >= 32  # attacker password replaced
    assert calls["revoked"] == "victim"


def test_unverified_with_extra_provider_recreated(monkeypatch):
    from app.routers import auth as auth_router

    calls = {}
    record = SimpleNamespace(
        uid="attacker-uid", email_verified=False,
        provider_data=[SimpleNamespace(provider_id="google.com")],
    )
    monkeypatch.setattr(auth_router, "init_firebase", lambda: None)
    monkeypatch.setattr(auth_router.fb_auth, "get_user_by_email", lambda e: record)
    monkeypatch.setattr(auth_router.fb_auth, "delete_user",
                        lambda uid: calls.update(deleted=uid))
    monkeypatch.setattr(auth_router.fb_auth, "create_user",
                        lambda **kw: calls.update(kw) or SimpleNamespace(uid="fresh-uid"))
    uid, _ = auth_router._upsert_verified_firebase_user("victim@nu.edu.pk", None)
    assert uid == "fresh-uid" and calls["deleted"] == "attacker-uid"
    assert calls["email_verified"] is True and "password" not in calls


def test_get_current_user_fails_closed_on_firestore_error(monkeypatch):
    from app import auth as auth_module

    class Boom:
        def collection(self, name):
            raise RuntimeError("firestore down")

    monkeypatch.setattr(auth_module, "init_firebase", lambda: None)
    monkeypatch.setattr(auth_module, "get_db", lambda: Boom())
    monkeypatch.setattr(auth_module.fb_auth, "verify_id_token",
                        lambda t, check_revoked=False: {"uid": "alice", "email": "alice@nu.edu.pk", "email_verified": True})
    with pytest.raises(HTTPException) as err:
        auth_module.get_current_user("Bearer tok-fail-closed")
    assert err.value.status_code == 503


def test_reonboarding_rejected_409(client, db):
    res = client.post("/api/onboarding/complete", headers=auth("alice"), json={
        "name": "Alice", "degree": "BSCS", "semester": 3, "sectionName": "B",
        "courseIds": ["CS2001"], "customCourses": [], "skills": [], "interests": [],
        "goals": "", "confirmNewSection": True,
    })
    assert res.status_code == 409


def _seed_item(db, **extra):
    db.collection("users").document("alice").update({"sectionIds": ["BSCS-3A-CS2001"]})
    db.collection("universities").document(UNI).collection("sections").document(
        "BSCS-3A-CS2001").set({"id": "BSCS-3A-CS2001", "uniId": UNI,
                               "courseId": "CS2001", "members": ["alice", "bob"]})
    doc = {"uid": "alice", "uniId": UNI, "kind": "note", "title": "AVL notes",
           "text": "rotations", "courseId": "CS2001", "visibility": "private",
           "sectionId": None, "status": "ready"}
    doc.update(extra)
    db.collection("vaultItems").document("item-1").set(doc)


def test_undo_widening_remoderates(client, db, stubs):
    _seed_item(db, visibility="public")
    # Narrow to private (records undo), then moderation turns block.
    res = client.patch("/api/vault/items/item-1/visibility", headers=auth("alice"),
                       json={"visibility": "private"})
    assert res.status_code == 200, res.text
    run_id = res.json()["runId"]
    stubs.moderation = ModerationResult(decision="block", reason="Spam")
    res = client.post(f"/api/agents/runs/{run_id}/undo", headers=auth("alice"))
    assert res.status_code == 400
    item = db.collection("vaultItems").document("item-1").get().to_dict()
    assert item["visibility"] == "private"


def test_undo_widening_checks_membership(client, db, stubs):
    _seed_item(db, visibility="section", sectionId="BSCS-3A-CS2001")
    res = client.patch("/api/vault/items/item-1/visibility", headers=auth("alice"),
                       json={"visibility": "private"})
    run_id = res.json()["runId"]
    # Alice leaves the section, then tries to undo back into it.
    db.collection("users").document("alice").update({"sectionIds": []})
    db.collection("universities").document(UNI).collection("sections").document(
        "BSCS-3A-CS2001").update({"members": ["bob"]})
    res = client.post(f"/api/agents/runs/{run_id}/undo", headers=auth("alice"))
    assert res.status_code == 409


def test_delete_if_unreferenced_keeps_shared_blob(db, fake_storage):
    from app.services import file_blobs

    path = "tenants/x/users/alice/vault/1/notes.pdf"
    fake_storage.blobs[path] = b"data"
    db.collection("fileBlobs").document("hash1").set(
        {"storagePath": path, "refCount": 2, "refs": ["a", "b"]})
    db.collection("vaultItems").document("bob-item").set(
        {"uid": "bob", "storagePath": path})
    assert file_blobs.delete_if_unreferenced(db, path) is False
    assert path in fake_storage.blobs
    orphan = "tenants/x/users/alice/vault/2/orphan.pdf"
    fake_storage.blobs[orphan] = b"x"
    assert file_blobs.delete_if_unreferenced(db, orphan) is True
    assert orphan not in fake_storage.blobs


def test_png_section_share_sends_media_to_moderation(client, db, stubs, fake_storage):
    _seed_item(db)
    # Minimal PNG header bytes; ingest verifies magic bytes.
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    path = "tenants/fast-nuces/users/alice/vault/9/pic.png"
    fake_storage.blobs[path] = png
    res = client.post("/api/vault/ingest", headers=auth("alice"), json={
        "kind": "file", "storagePath": path, "fileName": "pic.png",
        "mimeType": "image/png", "sizeBytes": len(png),
        "visibility": "section", "courseId": "CS2001",
    })
    assert res.status_code == 200, res.text
    assert getattr(stubs, "moderation_media", None), "moderation must receive image bytes"
