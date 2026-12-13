"""Supabase Storage helpers for vault files (private bucket, server-side key).

Firebase Cloud Storage requires the Blaze plan, so uploaded files live in a
private Supabase Storage bucket instead. The browser never sees the service
key: the backend issues short-lived signed upload/download URLs after its
own auth and tenant checks, and reads/deletes objects with the key directly.
"""

from urllib.parse import quote

import httpx

from app.config import get_settings

# Study file types accepted for upload (mirrors the bucket allowlist).
ALLOWED_MIME_TYPES = frozenset({
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "text/plain",
    "text/markdown",
    "image/png",
    "image/jpeg",
    "image/webp",
})


class StorageNotConfigured(RuntimeError):
    """Raised when Supabase Storage env vars are missing."""


def _base_and_headers() -> tuple[str, dict[str, str]]:
    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise StorageNotConfigured("File storage is not configured.")
    base = settings.supabase_url.rstrip("/") + "/storage/v1"
    key = settings.supabase_service_role_key
    return base, {"apikey": key, "Authorization": f"Bearer {key}"}


def _bucket() -> str:
    return get_settings().supabase_storage_bucket


def _object_url(base: str, path: str) -> str:
    return f"{base}/object/{_bucket()}/{quote(path, safe='/')}"


def read_bytes(path: str, max_bytes: int) -> bytes:
    """Download an object's bytes, refusing objects larger than ``max_bytes``."""
    base, headers = _base_and_headers()
    with httpx.stream("GET", _object_url(base, path), headers=headers, timeout=60) as resp:
        if resp.status_code in (400, 404):  # Supabase reports missing objects as 400
            raise FileNotFoundError(path)
        resp.raise_for_status()
        chunks: list[bytes] = []
        total = 0
        for chunk in resp.iter_bytes():
            total += len(chunk)
            if total > max_bytes:
                raise ValueError(f"File is larger than the {max_bytes // (1024 * 1024)} MB limit.")
            chunks.append(chunk)
    return b"".join(chunks)


def delete_blob(path: str) -> None:
    """Delete an object; a missing object is not an error."""
    base, headers = _base_and_headers()
    resp = httpx.request("DELETE", f"{base}/object/{_bucket()}", headers=headers,
                         json={"prefixes": [path]}, timeout=30)
    if resp.status_code not in (200, 404):
        resp.raise_for_status()


def create_signed_upload_url(path: str) -> str:
    """Return a one-time signed URL the browser can PUT the file bytes to."""
    base, headers = _base_and_headers()
    resp = httpx.post(f"{base}/object/upload/sign/{_bucket()}/{quote(path, safe='/')}",
                      headers=headers, json={}, timeout=30)
    resp.raise_for_status()
    url = resp.json().get("url") or ""
    return url if url.startswith("http") else base + url


def create_signed_download_url(path: str, expires_in: int = 300) -> str:
    """Return a short-lived signed download URL for a private object."""
    base, headers = _base_and_headers()
    resp = httpx.post(f"{base}/object/sign/{_bucket()}/{quote(path, safe='/')}",
                      headers=headers, json={"expiresIn": expires_in}, timeout=30)
    resp.raise_for_status()
    url = resp.json().get("signedURL") or ""
    return url if url.startswith("http") else base + url
