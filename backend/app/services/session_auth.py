"""Backend-issued session tokens and password credentials.

Replaces Firebase Auth. After the existing Brevo 6-digit code proves the
university inbox, the backend mints a signed HS256 JWT the frontend stores
and sends as a Bearer token. Passwords are PBKDF2-HMAC-SHA256 hashes in the
``authUsers`` document collection (Supabase Postgres), never plaintext.
Existing Firebase passwords cannot be exported, so students sign in once
with a code after migration and may set a password again.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any, Optional

from app.config import get_settings
from app.services.document_store import FieldFilter

AUTH_USERS = "authUsers"
TOKEN_TTL_SECONDS = 30 * 24 * 3600
_PBKDF2_ITERATIONS = 240_000


def _secret() -> bytes:
    settings = get_settings()
    secret = (
        getattr(settings, "auth_jwt_secret", "")
        or settings.otp_hmac_secret
        or settings.smtp_password
        or settings.byok_encryption_key
        or settings.scheduler_secret
        or settings.cron_secret
    )
    if not secret:
        raise RuntimeError("Session signing secret is not configured.")
    return secret.encode()


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def deterministic_uid(email: str) -> str:
    digest = hashlib.sha256(email.strip().lower().encode()).hexdigest()
    return f"u_{digest[:28]}"


def _auth_doc_id(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${_b64url(salt)}${_b64url(derived)}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        scheme, iterations, salt_b64, hash_b64 = stored.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        derived = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), _b64url_decode(salt_b64), int(iterations)
        )
        return hmac.compare_digest(_b64url(derived), hash_b64)
    except (ValueError, TypeError):
        return False


def find_uid_for_email(db: Any, email: str) -> Optional[str]:
    """Existing profile uid for an email, so migrated data keeps its owner."""
    clean = email.strip().lower()
    snap = db.collection(AUTH_USERS).document(_auth_doc_id(clean)).get()
    if snap.exists:
        uid = (snap.to_dict() or {}).get("uid")
        if uid:
            return str(uid)
    rows = list(
        db.collection("users")
        .where(filter=FieldFilter("email", "==", clean))
        .limit(1)
        .stream()
    )
    if rows:
        return rows[0].id
    return None


def upsert_verified_user(db: Any, email: str, password: str | None) -> tuple[str, bool]:
    """Ensure auth record exists for a code-verified email.

    Returns (uid, password_configured_by_this_call). A password supplied
    with a fresh code replaces any previous hash and bumps tokenVersion,
    revoking older sessions.
    """
    clean = email.strip().lower()
    ref = db.collection(AUTH_USERS).document(_auth_doc_id(clean))
    snap = ref.get()
    existing = (snap.to_dict() or {}) if snap.exists else {}
    uid = existing.get("uid") or find_uid_for_email(db, clean) or deterministic_uid(clean)
    updates: dict[str, Any] = {
        "uid": uid,
        "email": clean,
        "emailVerified": True,
        "updatedAt": int(time.time()),
    }
    if password:
        updates["passwordHash"] = hash_password(password)
        updates["tokenVersion"] = int(existing.get("tokenVersion") or 0) + 1
    elif "tokenVersion" not in existing:
        updates["tokenVersion"] = 0
    ref.set({**existing, **updates}, merge=False)
    return uid, bool(password)


def set_password(db: Any, uid: str, email: str, password: str) -> None:
    clean = email.strip().lower()
    ref = db.collection(AUTH_USERS).document(_auth_doc_id(clean))
    snap = ref.get()
    existing = (snap.to_dict() or {}) if snap.exists else {}
    ref.set(
        {
            **existing,
            "uid": uid,
            "email": clean,
            "emailVerified": True,
            "passwordHash": hash_password(password),
            "tokenVersion": int(existing.get("tokenVersion") or 0) + 1,
            "updatedAt": int(time.time()),
        },
        merge=False,
    )


def has_password(db: Any, email: str | None) -> bool:
    if not email:
        return False
    snap = db.collection(AUTH_USERS).document(_auth_doc_id(email)).get()
    return bool(snap.exists and (snap.to_dict() or {}).get("passwordHash"))


def authenticate_password(db: Any, email: str, password: str) -> Optional[str]:
    clean = email.strip().lower()
    snap = db.collection(AUTH_USERS).document(_auth_doc_id(clean)).get()
    if not snap.exists:
        return None
    data = snap.to_dict() or {}
    if not verify_password(password, data.get("passwordHash")):
        return None
    return str(data.get("uid") or deterministic_uid(clean))


def mint_token(db: Any, uid: str, email: str) -> str:
    snap = db.collection(AUTH_USERS).document(_auth_doc_id(email)).get()
    token_version = int(((snap.to_dict() or {}).get("tokenVersion") or 0)) if snap.exists else 0
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "uid": uid,
        "sub": uid,
        "email": email.strip().lower(),
        "email_verified": True,
        "auth_time": now,
        "iat": now,
        "exp": now + TOKEN_TTL_SECONDS,
        "tv": token_version,
    }
    signing_input = f"{_b64url(json.dumps(header, separators=(',', ':')).encode())}.{_b64url(json.dumps(payload, separators=(',', ':')).encode())}"
    signature = hmac.new(_secret(), signing_input.encode(), hashlib.sha256).digest()
    return f"{signing_input}.{_b64url(signature)}"


def verify_token(token: str) -> dict[str, Any]:
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Malformed session token")
    signing_input = f"{parts[0]}.{parts[1]}"
    expected = hmac.new(_secret(), signing_input.encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(_b64url(expected), parts[2]):
        raise ValueError("Invalid session token signature")
    payload = json.loads(_b64url_decode(parts[1]))
    if int(payload.get("exp") or 0) < int(time.time()):
        raise ValueError("Session token expired")
    if not payload.get("uid") or payload.get("email_verified") is not True:
        raise ValueError("Session token missing verified identity")
    return payload
