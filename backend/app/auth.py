"""Firebase Admin initialization and Firebase ID token verification."""

import hashlib
import json
import time
from dataclasses import dataclass
from typing import Optional

import firebase_admin
from firebase_admin import auth as fb_auth
from firebase_admin import credentials, firestore
from fastapi import Header, HTTPException, status

from app.config import get_settings


def init_firebase() -> None:
    """Initialize Firebase Admin SDK once using service-account JSON or ADC."""
    if firebase_admin._apps:
        return
    settings = get_settings()
    options = {"projectId": settings.firebase_project_id}
    if settings.storage_bucket:
        options["storageBucket"] = settings.storage_bucket
    if settings.firebase_service_account_json:
        cred = credentials.Certificate(json.loads(settings.firebase_service_account_json))
        firebase_admin.initialize_app(cred, options)
        return
    try:
        cred = credentials.ApplicationDefault()
        firebase_admin.initialize_app(cred, options)
    except Exception:
        # Allows local health/agent checks when ADC is not configured yet.
        firebase_admin.initialize_app(options=options)


def get_db() -> firestore.Client:
    """Return the Firestore client."""
    init_firebase()
    return firestore.client()


@dataclass
class CurrentUser:
    """Authenticated user context extracted from Firebase ID token + Firestore."""

    uid: str
    email: Optional[str]
    role: str = "student"
    uni_id: Optional[str] = None
    # Firebase auth_time (epoch seconds) for recent-sign-in checks on
    # sensitive actions such as password change.
    auth_time: Optional[int] = None


_AUTH_CACHE: dict[str, tuple[float, dict, tuple]] = {}
_AUTH_CACHE_TTL = 30.0


def _cached_auth(token: str):
    key = hashlib.sha256(token.encode()).hexdigest()
    hit = _AUTH_CACHE.get(key)
    if hit and hit[0] > time.monotonic():
        return key, hit[1], hit[2]
    return key, None, None


def get_current_user(
    authorization: Optional[str] = Header(default=None),
) -> CurrentUser:
    """Verify Firebase Bearer token and load user role and tenant (uniId)."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization header",
        )
    token = authorization.removeprefix("Bearer ").strip()
    init_firebase()
    cache_key, cached_decoded, cached_profile = _cached_auth(token)
    if cached_decoded is not None:
        decoded = cached_decoded
        role, uni_id, deleted = cached_profile
        if deleted:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This account has been deleted.")
        return CurrentUser(uid=decoded["uid"], email=decoded.get("email"), role=role, uni_id=uni_id, auth_time=decoded.get("auth_time"))
    try:
        # check_revoked: a password change / sign-out-everywhere must kill
        # already-issued ID tokens, not just refresh tokens. Result is
        # cached 30s per instance, so revocation lands within 30s.
        decoded = fb_auth.verify_id_token(token, check_revoked=True)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired Firebase ID token",
        ) from exc

    uid = decoded["uid"]
    email = decoded.get("email")
    # The university tenant comes from the email domain, so the address must be proven:
    # email-link sign-in verifies it; unverified password sign-ups must not get in.
    if not email or decoded.get("email_verified") is not True:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Verify your university email before using lockedin.",
        )

    role = "student"
    uni_id = None
    deleted = False
    try:
        user_doc = get_db().collection("users").document(uid).get()
    except Exception as exc:
        # Fail closed: a Firestore error must not wave a deleted or
        # restricted account through. Missing doc (pre-onboarding) is
        # the exists=False branch below, not an exception.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Account check is unavailable right now. Try again shortly.",
        ) from exc
    if user_doc.exists:
        data = user_doc.to_dict() or {}
        deleted = bool(data.get("deleted"))
        role = data.get("role", "student")
        uni_id = data.get("uniId")
    if len(_AUTH_CACHE) > 2000:
        _AUTH_CACHE.clear()
    _AUTH_CACHE[cache_key] = (time.monotonic() + _AUTH_CACHE_TTL, decoded, (role, uni_id, deleted))
    if deleted:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deleted.",
        )

    return CurrentUser(uid=uid, email=email, role=role, uni_id=uni_id, auth_time=decoded.get("auth_time"))
