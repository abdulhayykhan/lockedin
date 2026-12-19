"""Regression tests for the 2026-12-18 codebase analysis findings."""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.agents.moderation import ModerationResult
from tests.conftest import UNI, auth


def test_code_verified_user_password_hashed_and_revokes_old_sessions(db, monkeypatch):
    from app.services import session_auth

    monkeypatch.setenv("AUTH_JWT_SECRET", "test-secret-for-session-auth")
    from app.config import get_settings
    get_settings.cache_clear()
    uid, password_set = session_auth.upsert_verified_user(db, "victim@nu.edu.pk", "StrongPassword123")
    assert password_set is True
    stored = list(db.all(session_auth.AUTH_USERS).values())[0]
    assert stored["passwordHash"] != "StrongPassword123"
    assert session_auth.authenticate_password(db, "victim@nu.edu.pk", "StrongPassword123") == uid
    token = session_auth.mint_token(db, uid, "victim@nu.edu.pk")
    assert session_auth.verify_token(token)["uid"] == uid
    session_auth.set_password(db, uid, "victim@nu.edu.pk", "AnotherPassword123")
    assert session_auth.verify_token(token)["tv"] != list(db.all(session_auth.AUTH_USERS).values())[0]["tokenVersion"]
    get_settings.cache_clear()


def test_get_current_user_fails_closed_on_database_error(monkeypatch):
    from app import auth as auth_module

    class Boom:
        def collection(self, name):
            raise RuntimeError("database down")

    monkeypatch.setattr(auth_module, "get_db", lambda: Boom())
    monkeypatch.setattr(auth_module, "verify_token", lambda t: {"uid": "alice", "email": "alice@nu.edu.pk", "email_verified": True})
    with pytest.raises(HTTPException) as err:
        auth_module.get_current_user("Bearer test-token")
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
