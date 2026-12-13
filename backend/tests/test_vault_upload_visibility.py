"""Upload-time visibility choice: private default, section, public, moderation."""
from app.agents.moderation import ModerationResult
from tests.conftest import UNI, auth


def _note(client, uid="alice", **extra):
    return client.post("/api/vault/ingest", headers=auth(uid),
                       json={"kind": "note", "text": "AVL rotations keep trees balanced.", **extra})


def test_upload_defaults_private(client, db, stubs):
    body = _note(client).json()
    assert body["item"]["visibility"] == "private"
    assert body["sharingStatus"] == "private"
    assert "moderation" not in stubs.calls


def test_upload_section_shares_with_own_section(client, db, stubs):
    db.collection("users").document("alice").update({"sectionIds": ["BSCS-3A-CS2001"]})
    db.collection("users").document("bob").update({"sectionIds": ["BSCS-3A-CS2001"]})
    db.collection("universities").document(UNI).collection("sections").document(
        "BSCS-3A-CS2001"
    ).set({"id": "BSCS-3A-CS2001", "uniId": UNI, "courseId": "CS2001",
           "members": ["alice", "bob"]})
    body = _note(client, visibility="section", courseId="CS2001").json()
    assert body["sharingStatus"] == "shared"
    assert body["item"]["visibility"] == "section"
    assert body["item"]["sectionId"] == "BSCS-3A-CS2001"
    assert "moderation" in stubs.calls
    item_id = body["item"]["id"]
    # Section member can download metadata path; other tenant cannot.
    db.collection("vaultItems").document(item_id).update({"storagePath": "tenants/x/f.pdf"})
    assert client.get(f"/api/vault/items/{item_id}/download-url", headers=auth("bob")).status_code == 200
    assert client.get(f"/api/vault/items/{item_id}/download-url", headers=auth("carol")).status_code == 404


def test_upload_public_is_university_only(client, db, stubs):
    body = _note(client, visibility="public").json()
    assert body["item"]["visibility"] == "public" and body["sharingStatus"] == "shared"
    item_id = body["item"]["id"]
    db.collection("vaultItems").document(item_id).update({"storagePath": "tenants/x/f.pdf"})
    assert client.get(f"/api/vault/items/{item_id}/download-url", headers=auth("bob")).status_code == 200
    assert client.get(f"/api/vault/items/{item_id}/download-url", headers=auth("carol")).status_code == 404


def test_upload_invalid_visibility_rejected(client, db, stubs):
    assert _note(client, visibility="everyone").status_code == 422
    assert _note(client, visibility="university").status_code == 422


def test_upload_section_without_matching_section_stays_private(client, db, stubs):
    body = _note(client, visibility="section", courseId="CS2001").json()
    assert body["item"]["visibility"] == "private"
    assert body["sharingStatus"] == "needs_section"


def test_upload_moderation_block_keeps_private(client, db, stubs):
    stubs.moderation = ModerationResult(decision="block", reason="Spam", categories=["spam"])
    body = _note(client, visibility="public").json()
    assert body["item"]["visibility"] == "private"
    assert body["sharingStatus"] == "held_private"
    assert "Kept private" in body["sharingMessage"]


def test_upload_url_accepts_30mb_rejects_more(client, db, stubs):
    ok = client.post("/api/vault/upload-url", headers=auth("alice"), json={
        "fileName": "Elementary Statistics by Bluman.pdf",
        "mimeType": "application/pdf", "sizeBytes": 30 * 1024 * 1024})
    assert ok.status_code == 200
    big = client.post("/api/vault/upload-url", headers=auth("alice"), json={
        "fileName": "book.pdf", "mimeType": "application/pdf",
        "sizeBytes": 30 * 1024 * 1024 + 1})
    assert big.status_code == 413


def test_large_pdf_uses_extracted_text_not_inline_bytes(monkeypatch):
    from app.agents import orchestrator
    from app.models.vault import IngestRequest
    from app.services import storage, text_extract

    data = b"%PDF-1.7\n" + b"x" * (27 * 1024 * 1024)
    monkeypatch.setattr(storage, "read_bytes", lambda path, max_bytes: data)
    monkeypatch.setattr(text_extract, "extract_text", lambda d, m: "Statistics chapter text. " * 100)
    req = IngestRequest(kind="file", storagePath="tenants/u/users/a/vault/1/book.pdf",
                        fileName="book.pdf", mimeType="application/pdf", sizeBytes=len(data))
    parts, text, raw = orchestrator._load_content(req, 30 * 1024 * 1024, req.storagePath)
    assert raw == data and "Statistics" in text
    assert parts[0].inline_data is None
    assert "Statistics" in parts[0].text
