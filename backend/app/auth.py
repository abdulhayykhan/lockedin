"""Backend session verification and Supabase document-store access."""

import hashlib
import time
from dataclasses import dataclass
from typing import Optional

from fastapi import Header, HTTPException, Request, status

from app.services.document_store import get_document_client
from app.services.session_auth import verify_token


def init_firebase() -> None:
    """Backward-compatible no-op; Firebase Auth/data are retired."""


def get_db():
    """Return the Supabase Postgres document client."""
    return get_document_client()


@dataclass
class CurrentUser:
    uid: str
    email: Optional[str]
    role: str = "student"
    uni_id: Optional[str] = None
    onboarded: bool = False
    waitlisted: bool = False
    auth_time: Optional[int] = None
    profile: Optional[dict] = None


_AUTH_CACHE: dict[str, tuple[float, dict, tuple]] = {}
_AUTH_CACHE_TTL = 30.0
WAITLIST_ALLOWED_PATHS = {"/api/profile/me", "/api/waitlist/status", "/api/waitlist/join"}


def _enforce_waitlist(request, *, uid, email, role, profile):
    if role in ("platform_admin", "university_admin"):
        return False
    from app.services import waitlist as waitlist_service

    state = waitlist_service.waitlist_state(get_db(), uid=uid, email=email, profile=profile)
    if not state:
        return False
    path = request.url.path if request is not None else ""
    if path not in WAITLIST_ALLOWED_PATHS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"lockedin is not live at {state['uniName']} yet. You are on the waitlist and we will email you when it opens.",
        )
    return True


def get_current_user(
    authorization: Optional[str] = Header(default=None),
    request: Request = None,
) -> CurrentUser:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")
    token = authorization.removeprefix("Bearer ").strip()
    cache_key = hashlib.sha256(token.encode()).hexdigest()
    hit = _AUTH_CACHE.get(cache_key)
    if hit and hit[0] > time.monotonic():
        decoded, (role, uni_id, deleted, onboarded, profile) = hit[1], hit[2]
        if deleted:
            raise HTTPException(status_code=403, detail="This account has been deleted.")
        waitlisted = _enforce_waitlist(request, uid=decoded["uid"], email=decoded.get("email"), role=role, profile=profile)
        return CurrentUser(uid=decoded["uid"], email=decoded.get("email"), role=role, uni_id=uni_id, auth_time=decoded.get("auth_time"), onboarded=onboarded, waitlisted=waitlisted, profile=profile)
    try:
        decoded = verify_token(token)
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired session. Sign in again.") from exc
    uid = decoded["uid"]
    email = decoded.get("email")
    if not email or decoded.get("email_verified") is not True:
        raise HTTPException(status_code=403, detail="Verify your university email before using lockedin.")
    role, uni_id, deleted, onboarded, profile = "student", None, False, False, {}
    try:
        # Token-version revocation check (password change bumps tv).
        from app.services.session_auth import AUTH_USERS, _auth_doc_id

        auth_doc = get_db().collection(AUTH_USERS).document(_auth_doc_id(email)).get()
        if auth_doc.exists:
            current_tv = int((auth_doc.to_dict() or {}).get("tokenVersion") or 0)
            if int(decoded.get("tv") or 0) != current_tv:
                raise HTTPException(status_code=401, detail="Session revoked. Sign in again.")
        user_doc = get_db().collection("users").document(uid).get()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Account check is unavailable right now. Try again shortly.") from exc
    if user_doc.exists:
        data = user_doc.to_dict() or {}
        profile = data
        deleted = bool(data.get("deleted"))
        role = data.get("role", "student")
        uni_id = data.get("uniId")
        onboarded = bool(data.get("onboarded"))
    if len(_AUTH_CACHE) > 2000:
        _AUTH_CACHE.clear()
    _AUTH_CACHE[cache_key] = (time.monotonic() + _AUTH_CACHE_TTL, decoded, (role, uni_id, deleted, onboarded, profile))
    if deleted:
        raise HTTPException(status_code=403, detail="This account has been deleted.")
    waitlisted = _enforce_waitlist(request, uid=uid, email=email, role=role, profile=profile)
    return CurrentUser(uid=uid, email=email, role=role, uni_id=uni_id, auth_time=decoded.get("auth_time"), onboarded=onboarded, waitlisted=waitlisted, profile=profile)
