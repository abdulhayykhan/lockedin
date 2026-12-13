"""Content-hash registry so identical uploads are stored only once.

``fileBlobs/{sha256}`` maps a file's content hash to its single stored
object plus a reference count of vault items using it. Extracted text and
chunks live in Firestore per item, so study features keep working even if
the original object is later removed.
"""

import hashlib
from typing import Any, Optional

from app.agents.runs import utc_now
from app.services import storage

FILE_BLOBS = "fileBlobs"


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def get_blob(db: Any, digest: str) -> Optional[dict[str, Any]]:
    snap = db.collection(FILE_BLOBS).document(digest).get()
    data = snap.to_dict() if snap.exists else None
    return data if data and data.get("storagePath") else None


def register_blob(db: Any, digest: str, storage_path: str, size_bytes: int) -> str:
    """Record one more reference; returns the canonical stored path.

    If another upload of the same content won the race, the duplicate object
    just uploaded is deleted and the existing path is returned instead.
    """
    ref = db.collection(FILE_BLOBS).document(digest)
    snap = ref.get()
    data = snap.to_dict() if snap.exists else None
    if data and data.get("storagePath"):
        canonical = data["storagePath"]
        if canonical != storage_path:
            storage.delete_blob(storage_path)
        ref.update({"refCount": int(data.get("refCount") or 0) + 1, "updatedAt": utc_now()})
        return canonical
    ref.set({
        "storagePath": storage_path,
        "sizeBytes": size_bytes,
        "refCount": 1,
        "createdAt": utc_now(),
        "updatedAt": utc_now(),
    })
    return storage_path


def release_blob(db: Any, digest: Optional[str], storage_path: Optional[str]) -> None:
    """Drop one reference, deleting the object when the last item goes."""
    if not digest:
        if storage_path:
            storage.delete_blob(storage_path)
        return
    ref = db.collection(FILE_BLOBS).document(digest)
    snap = ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data:
        if storage_path:
            storage.delete_blob(storage_path)
        return
    remaining = int(data.get("refCount") or 1) - 1
    if remaining <= 0:
        storage.delete_blob(data.get("storagePath") or storage_path or "")
        ref.delete()
    else:
        ref.update({"refCount": remaining, "updatedAt": utc_now()})
