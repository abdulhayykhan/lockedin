"""Signed-upload, proof-of-possession dedupe, size limit and download tests."""

import hashlib

from tests.conftest import UNI, auth
from tests.pdf_fixture import make_pdf

DATA = make_pdf("Lecture 9 AVL trees rotations")
DIGEST = hashlib.sha256(DATA).hexdigest()


def _ingest_alice(client, fake_storage):
    path = f"tenants/{UNI}/users/alice/vault/item1/lecture9.pdf"
    fake_storage.blobs[path] = DATA
    res = client.post("/api/vault/ingest", headers=auth("alice"), json={
        "kind": "file", "storagePath": path, "contentHash": DIGEST,
        "fileName": "lecture9.pdf", "mimeType": "application/pdf", "sizeBytes": len(DATA)})
    assert res.status_code == 200, res.text
    return res.json()["item"]["id"], path


def test_upload_url_issues_tenant_scoped_signed_url(client):
    res = client.post("/api/vault/upload-url", headers=auth("alice"), json={
        "fileName": "SVM.pdf", "mimeType": "application/pdf", "sizeBytes": 1000})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["deduped"] is False
    assert body["storagePath"].startswith(f"tenants/{UNI}/users/alice/vault/")
    assert body["uploadUrl"].startswith("https://storage.test/upload/")


def test_upload_url_rejects_oversize_and_bad_type(client):
    big = client.post("/api/vault/upload-url", headers=auth("alice"), json={
        "fileName": "big.pdf", "mimeType": "application/pdf", "sizeBytes": 31 * 1024 * 1024})
    assert big.status_code == 413
    bad = client.post("/api/vault/upload-url", headers=auth("alice"), json={
        "fileName": "x.exe", "mimeType": "application/x-msdownload", "sizeBytes": 10})
    assert bad.status_code == 415


def test_identical_file_is_stored_once_and_refcounted(client, db, fake_storage):
    alice_item, path = _ingest_alice(client, fake_storage)
    # No dedupe oracle: knowing the hash neither reveals that the file
    # exists nor grants access to it. Bob gets a normal upload slot.
    grant = client.post("/api/vault/upload-url", headers=auth("bob"), json={
        "fileName": "lecture9.pdf", "mimeType": "application/pdf",
        "sizeBytes": len(DATA), "contentHash": DIGEST})
    assert grant.status_code == 200, grant.text
    assert grant.json()["deduped"] is False
    assert "contentHash" not in grant.json()
    # Hash-only ingest is rejected: a hash is not proof of possession.
    claimed = client.post("/api/vault/ingest", headers=auth("bob"), json={
        "kind": "file", "contentHash": DIGEST, "fileName": "lecture9.pdf",
        "mimeType": "application/pdf", "sizeBytes": len(DATA)})
    assert claimed.status_code == 422, claimed.text
    # Bob uploads his own copy; the server hashes the bytes and stores
    # the object once, deleting Bob's duplicate upload.
    bob_path = grant.json()["storagePath"]
    fake_storage.blobs[bob_path] = DATA
    res = client.post("/api/vault/ingest", headers=auth("bob"), json={
        "kind": "file", "storagePath": bob_path, "contentHash": DIGEST,
        "fileName": "lecture9.pdf", "mimeType": "application/pdf",
        "sizeBytes": len(DATA)})
    assert res.status_code == 200, res.text
    bob_item = res.json()["item"]["id"]
    assert "contentHash" not in res.json()["item"]
    assert db.all("fileBlobs")[DIGEST]["refCount"] == 2
    assert list(fake_storage.blobs) == [path]
    # Deleting one copy keeps the shared object for the other student.
    assert client.delete(f"/api/vault/items/{alice_item}", headers=auth("alice")).status_code == 204
    assert fake_storage.deleted == [bob_path] and db.all("fileBlobs")[DIGEST]["refCount"] == 1
    assert client.delete(f"/api/vault/items/{bob_item}", headers=auth("bob")).status_code == 204
    assert fake_storage.deleted == [bob_path, path] and db.all("fileBlobs") == {}


def test_download_url_authorization(client, db, fake_storage):
    item_id, path = _ingest_alice(client, fake_storage)
    owner = client.get(f"/api/vault/items/{item_id}/download-url", headers=auth("alice"))
    assert owner.status_code == 200 and path in owner.json()["url"]
    # Private item: classmate and other-university student get 404.
    assert client.get(f"/api/vault/items/{item_id}/download-url", headers=auth("bob")).status_code == 404
    assert client.get(f"/api/vault/items/{item_id}/download-url", headers=auth("carol")).status_code == 404
    # Shared with the university: same-tenant classmate may download, Carol may not.
    db.collection("vaultItems").document(item_id).update({"visibility": "university"})
    assert client.get(f"/api/vault/items/{item_id}/download-url", headers=auth("bob")).status_code == 200
    assert client.get(f"/api/vault/items/{item_id}/download-url", headers=auth("carol")).status_code == 404
