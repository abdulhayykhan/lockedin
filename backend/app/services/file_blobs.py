"""Content-hash registry so identical uploads are stored only once.

``fileBlobs/{sha256}`` maps a file's content hash to its single stored
object plus a reference count of vault items using it. Extracted text and
chunks live in Supabase Postgres per item, so study features keep working even if
the original object is later removed.

The hash is server-computed from bytes the student actually uploaded
(proof of possession); it is never accepted as a claim on an existing
object and never returned to clients. Refcount changes run in a
document-store transaction and are idempotent per vault item id (``ref_id``),
so concurrent uploads/deletes and retries cannot lose or double-count a
reference.
"""

import hashlib
from typing import Any, Optional

from app.agents.runs import utc_now
from app.services import storage
from app.services.txn import run_transaction

FILE_BLOBS = "fileBlobs"


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def get_blob(db: Any, digest: str) -> Optional[dict[str, Any]]:
    snap = db.collection(FILE_BLOBS).document(digest).get()
    data = snap.to_dict() if snap.exists else None
    return data if data and data.get("storagePath") else None


def register_blob(
    db: Any,
    digest: str,
    storage_path: str,
    size_bytes: int,
    ref_id: Optional[str] = None,
) -> str:
    """Record one more reference; returns the canonical stored path.

    If another upload of the same content won the race, the duplicate
    object just uploaded is deleted (after the transaction commits) and
    the existing path is returned instead. Registering the same
    ``ref_id`` twice counts once.
    """
    ref = db.collection(FILE_BLOBS).document(digest)

    def _txn(txn: Any) -> tuple[str, Optional[str]]:
        snap = txn.get(ref)
        data = snap.to_dict() if snap.exists else None
        if data and data.get("storagePath"):
            canonical = data["storagePath"]
            refs = list(data.get("refs") or [])
            if ref_id and ref_id in refs:
                return canonical, (storage_path if canonical != storage_path else None)
            if ref_id:
                refs.append(ref_id)
            txn.update(
                ref,
                {
                    "refCount": int(data.get("refCount") or 0) + 1,
                    "refs": refs,
                    "updatedAt": utc_now(),
                },
            )
            return canonical, (storage_path if canonical != storage_path else None)
        txn.set(
            ref,
            {
                "storagePath": storage_path,
                "sizeBytes": size_bytes,
                "refCount": 1,
                "refs": [ref_id] if ref_id else [],
                "createdAt": utc_now(),
                "updatedAt": utc_now(),
            },
        )
        return storage_path, None

    canonical, duplicate_path = run_transaction(db, _txn)
    if duplicate_path:
        storage.delete_blob(duplicate_path)
    return canonical


def release_blob(
    db: Any,
    digest: Optional[str],
    storage_path: Optional[str],
    ref_id: Optional[str] = None,
) -> None:
    """Drop one reference, deleting the object when the last item goes.

    Idempotent per ``ref_id``: releasing an item that was already
    released (or never registered, once every counted reference is a
    known item) changes nothing. Legacy documents created before item
    ids were tracked may have ``refCount`` above ``len(refs)``; those
    un-tracked references are released by count.
    """
    if not digest:
        if storage_path:
            storage.delete_blob(storage_path)
        return
    ref = db.collection(FILE_BLOBS).document(digest)

    def _txn(txn: Any) -> Optional[str]:
        snap = txn.get(ref)
        data = snap.to_dict() if snap.exists else None
        if not data:
            return storage_path
        refs = list(data.get("refs") or [])
        ref_count = int(data.get("refCount") or 0)
        if ref_id and ref_id in refs:
            refs.remove(ref_id)
        elif ref_id and ref_count <= len(refs):
            return None  # Already released; do not double-decrement.
        remaining = ref_count - 1
        if remaining <= 0:
            txn.delete(ref)
            return data.get("storagePath") or storage_path
        txn.update(
            ref,
            {"refCount": remaining, "refs": refs, "updatedAt": utc_now()},
        )
        return None

    delete_path = run_transaction(db, _txn)
    if delete_path:
        storage.delete_blob(delete_path)


def delete_if_unreferenced(db: Any, storage_path: Optional[str]) -> bool:
    """Delete a stored object only when nothing references it.

    Failed-ingest cleanup must never delete the canonical deduplicated
    object other students' items point at. Checks the fileBlobs
    registry (by storagePath) and vaultItems references first.
    Returns True when the object was deleted.
    """
    if not storage_path:
        return False
    from app.services.document_store import FieldFilter

    for snap in (
        db.collection(FILE_BLOBS)
        .where(filter=FieldFilter("storagePath", "==", storage_path))
        .limit(1)
        .stream()
    ):
        data = snap.to_dict() or {}
        if int(data.get("refCount") or 0) > 0 or (data.get("refs") or []):
            return False
    for _snap in (
        db.collection("vaultItems")
        .where(filter=FieldFilter("storagePath", "==", storage_path))
        .limit(1)
        .stream()
    ):
        return False
    storage.delete_blob(storage_path)
    return True
