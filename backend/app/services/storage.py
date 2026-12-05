"""Firebase Cloud Storage helpers (Admin SDK) for vault files."""

from firebase_admin import storage

from app.auth import init_firebase


def _bucket():
    init_firebase()
    return storage.bucket()


def read_bytes(path: str, max_bytes: int) -> bytes:
    """Download an object's bytes, refusing objects larger than ``max_bytes``."""
    blob = _bucket().blob(path)
    blob.reload()
    if blob.size is not None and blob.size > max_bytes:
        raise ValueError(f"File is larger than the {max_bytes // (1024 * 1024)} MB limit.")
    return blob.download_as_bytes()


def delete_blob(path: str) -> None:
    """Delete an object; a missing object is not an error."""
    blob = _bucket().blob(path)
    try:
        blob.delete()
    except Exception as exc:  # google.api_core.exceptions.NotFound
        if exc.__class__.__name__ != "NotFound":
            raise
