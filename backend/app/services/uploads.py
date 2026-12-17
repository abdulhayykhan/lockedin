"""Upload reservations, per-student storage quota, and orphan cleanup.

A signed upload URL is issued only against a reservation:
``pendingUploads/{sha256(path)}`` records who may ingest that exact
object, its declared size/type, and when the reservation expires.
``uploadQuota/{uid}`` counters (used + pending bytes/count) are updated
in Firestore transactions so concurrent grants cannot overshoot the
quota. Ingest consumes the reservation and charges the actual verified
size; expired reservations are swept by the ``upload-orphans`` job,
which deletes the abandoned object and frees the quota.

Counters are seeded lazily from the student's existing vault items the
first time they are needed, so pre-existing uploads count against the
quota without a migration.
"""

import hashlib
import logging
import time
from typing import Any, Optional

from fastapi import HTTPException, status
from google.cloud.firestore_v1.base_query import FieldFilter

from app.agents.runs import utc_now
from app.config import get_settings
from app.services import storage
from app.services.txn import run_transaction
from app.services.vault_store import VAULT

logger = logging.getLogger(__name__)

PENDING = "pendingUploads"
QUOTA = "uploadQuota"


def _pending_ref(db: Any, storage_path: str) -> Any:
    doc_id = hashlib.sha256(storage_path.encode("utf-8")).hexdigest()
    return db.collection(PENDING).document(doc_id)


def _quota_bytes() -> int:
    return get_settings().max_user_storage_mb * 1024 * 1024


def _seed_used_bytes(db: Any, uid: str) -> int:
    total = 0
    for snap in (
        db.collection(VAULT)
        .where(filter=FieldFilter("uid", "==", uid))
        .limit(1000)
        .stream()
    ):
        data = snap.to_dict() or {}
        if data.get("kind") == "file" and isinstance(data.get("sizeBytes"), int):
            total += max(0, data["sizeBytes"])
    return total


def _ensure_quota_doc(db: Any, uid: str) -> Any:
    ref = db.collection(QUOTA).document(uid)
    if not ref.get().exists:
        seeded = _seed_used_bytes(db, uid)

        def _create(txn: Any) -> None:
            if not txn.get(ref).exists:
                txn.set(
                    ref,
                    {
                        "uid": uid,
                        "usedBytes": seeded,
                        "pendingBytes": 0,
                        "pendingCount": 0,
                        "seededAt": utc_now(),
                        "updatedAt": utc_now(),
                    },
                )

        run_transaction(db, _create)
    return ref


def reserve_upload(
    db: Any,
    *,
    uid: str,
    uni_id: str,
    storage_path: str,
    size_bytes: int,
    mime_type: str,
    file_name: str,
) -> dict[str, Any]:
    """Reserve quota for one signed upload or raise 413/429."""
    settings = get_settings()
    quota_ref = _ensure_quota_doc(db, uid)
    pending_ref = _pending_ref(db, storage_path)
    now = time.time()
    expires = now + settings.pending_upload_ttl_seconds

    def _txn(txn: Any) -> Optional[str]:
        quota = txn.get(quota_ref).to_dict() or {}
        used = int(quota.get("usedBytes") or 0)
        pending_bytes = int(quota.get("pendingBytes") or 0)
        pending_count = int(quota.get("pendingCount") or 0)
        if pending_count >= settings.max_pending_uploads:
            return "pending_limit"
        if used + pending_bytes + size_bytes > _quota_bytes():
            return "quota"
        txn.update(
            quota_ref,
            {
                "pendingBytes": pending_bytes + size_bytes,
                "pendingCount": pending_count + 1,
                "updatedAt": utc_now(),
            },
        )
        txn.set(
            pending_ref,
            {
                "uid": uid,
                "uniId": uni_id,
                "storagePath": storage_path,
                "sizeBytes": size_bytes,
                "mimeType": mime_type,
                "fileName": file_name,
                "status": "pending",
                "createdAtEpoch": now,
                "expiresAtEpoch": expires,
                "createdAt": utc_now(),
            },
        )
        return None

    outcome = run_transaction(db, _txn)
    if outcome == "pending_limit":
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many uploads are still in progress. Finish or wait for them to expire, then try again.",
        )
    if outcome == "quota":
        raise HTTPException(
            status_code=413,
            detail=(
                f"Your storage is full ({settings.max_user_storage_mb} MB). "
                "Delete some vault files, then upload again."
            ),
        )
    return {"expiresAtEpoch": expires}


def get_reservation(db: Any, storage_path: str) -> Optional[dict[str, Any]]:
    snap = _pending_ref(db, storage_path).get()
    return snap.to_dict() if snap.exists else None


def consume_reservation(
    db: Any, *, uid: str, storage_path: str, actual_size: int, charge_used: bool = True
) -> None:
    """Mark a reservation ingested and charge the verified actual size.

    Idempotent: a missing or already-consumed reservation only charges
    ``usedBytes`` when ``charge_used`` is set and no reservation was
    found at all (legacy/direct ingest); retries pass
    ``charge_used=False`` because the replaced item was already charged.
    """
    quota_ref = _ensure_quota_doc(db, uid)
    pending_ref = _pending_ref(db, storage_path)

    def _txn(txn: Any) -> None:
        quota = txn.get(quota_ref).to_dict() or {}
        used = int(quota.get("usedBytes") or 0)
        pending_bytes = int(quota.get("pendingBytes") or 0)
        pending_count = int(quota.get("pendingCount") or 0)
        snap = txn.get(pending_ref)
        pending = snap.to_dict() if snap.exists else None
        if pending and pending.get("uid") == uid and pending.get("status") == "pending":
            pending_bytes = max(0, pending_bytes - int(pending.get("sizeBytes") or 0))
            pending_count = max(0, pending_count - 1)
            if charge_used:
                used += max(0, actual_size)
            txn.delete(pending_ref)
        elif pending is None and charge_used:
            used += max(0, actual_size)
        txn.update(
            quota_ref,
            {
                "usedBytes": used,
                "pendingBytes": pending_bytes,
                "pendingCount": pending_count,
                "updatedAt": utc_now(),
            },
        )

    run_transaction(db, _txn)


def cancel_reservation(db: Any, *, uid: str, storage_path: str) -> None:
    """Free a reservation without charging used bytes (failed ingest)."""
    quota_ref = _ensure_quota_doc(db, uid)
    pending_ref = _pending_ref(db, storage_path)

    def _txn(txn: Any) -> None:
        snap = txn.get(pending_ref)
        pending = snap.to_dict() if snap.exists else None
        if not pending or pending.get("uid") != uid:
            return
        if pending.get("status") == "pending":
            quota = txn.get(quota_ref).to_dict() or {}
            txn.update(
                quota_ref,
                {
                    "pendingBytes": max(
                        0,
                        int(quota.get("pendingBytes") or 0)
                        - int(pending.get("sizeBytes") or 0),
                    ),
                    "pendingCount": max(0, int(quota.get("pendingCount") or 0) - 1),
                    "updatedAt": utc_now(),
                },
            )
        txn.delete(pending_ref)

    run_transaction(db, _txn)


def mark_extracted(db: Any, *, uid: str, storage_path: str) -> None:
    """Free pending quota for a tracker/group file already read.

    The object itself stays until the reservation expires, so a retry
    within the window still works; the orphan sweep then deletes it.
    """
    quota_ref = _ensure_quota_doc(db, uid)
    pending_ref = _pending_ref(db, storage_path)

    def _txn(txn: Any) -> None:
        snap = txn.get(pending_ref)
        pending = snap.to_dict() if snap.exists else None
        if not pending or pending.get("uid") != uid or pending.get("status") != "pending":
            return
        quota = txn.get(quota_ref).to_dict() or {}
        txn.update(
            quota_ref,
            {
                "pendingBytes": max(
                    0, int(quota.get("pendingBytes") or 0) - int(pending.get("sizeBytes") or 0)
                ),
                "pendingCount": max(0, int(quota.get("pendingCount") or 0) - 1),
                "updatedAt": utc_now(),
            },
        )
        txn.update(pending_ref, {"status": "extracted"})

    run_transaction(db, _txn)


def release_used(db: Any, *, uid: str, size_bytes: Optional[int]) -> None:
    """Give quota back when a vault file item is deleted."""
    if not size_bytes or size_bytes <= 0:
        return
    quota_ref = _ensure_quota_doc(db, uid)

    def _txn(txn: Any) -> None:
        quota = txn.get(quota_ref).to_dict() or {}
        txn.update(
            quota_ref,
            {
                "usedBytes": max(0, int(quota.get("usedBytes") or 0) - int(size_bytes)),
                "updatedAt": utc_now(),
            },
        )

    run_transaction(db, _txn)


def cleanup_expired_uploads(db: Any, *, limit: int = 100) -> dict[str, Any]:
    """Delete expired pending objects and free their reservations.

    An object still referenced by a vault item is never deleted; its
    stale reservation is simply dropped. Run from the scheduler job
    ``upload-orphans``.
    """
    now = time.time()
    # Query by expiry, not by status: filtering a status query in Python
    # meant a page of unexpired reservations could hide expired ones
    # behind the limit forever. The status check stays in Python because
    # expiry alone is a single-field index, no composite index needed.
    snaps = list(
        db.collection(PENDING)
        .where(filter=FieldFilter("expiresAtEpoch", "<=", now))
        .order_by("expiresAtEpoch")
        .limit(limit)
        .stream()
    )
    expired = [
        s
        for s in snaps
        if (s.to_dict() or {}).get("status") in ("pending", "extracted")
    ]
    deleted = 0
    freed = 0
    for snap in expired:
        data = snap.to_dict() or {}
        path = data.get("storagePath") or ""
        referenced = False
        if path:
            referenced = any(
                True
                for _ in db.collection(VAULT)
                .where(filter=FieldFilter("storagePath", "==", path))
                .limit(1)
                .stream()
            )
        cancel_reservation(db, uid=data.get("uid") or "", storage_path=path)
        # Belt and braces: drop the swept document itself too, so a
        # reservation whose id is not the path hash cannot leak and be
        # re-swept forever. Deleting an already-deleted doc is a no-op.
        snap.reference.delete()
        freed += 1
        if path and not referenced:
            try:
                storage.delete_blob(path)
                deleted += 1
            except Exception:  # noqa: BLE001 - next sweep retries via a fresh reservation only
                logger.exception("Could not delete orphaned upload object")
    return {"job": "upload-orphans", "expired": len(expired), "objectsDeleted": deleted, "reservationsFreed": freed}


# Magic-byte signatures for the binary types the bucket accepts. A file
# whose bytes do not match its declared type is rejected at ingest, so a
# renamed executable or polyglot cannot ride in as a PDF/image.
_MAGIC: dict[str, tuple[bytes, ...]] = {
    "application/pdf": (b"%PDF-",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    # DOCX/PPTX are ZIP containers.
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": (b"PK\x03\x04",),
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": (b"PK\x03\x04",),
}


def verify_object_bytes(data: bytes, mime_type: str) -> bool:
    """True when the object's bytes plausibly match its declared type."""
    mime = (mime_type or "").lower()
    if mime == "image/webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    signatures = _MAGIC.get(mime)
    if signatures:
        return any(data.startswith(sig) for sig in signatures)
    if mime in ("text/plain", "text/markdown"):
        if b"\x00" in data[:8192]:
            return False
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            return False
        return True
    return False
