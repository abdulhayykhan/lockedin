"""Waitlist status for students whose university is not live yet.

GET is read-only. The record is created on the sign-in path (OTP
verification) or by POST /join, never as a side effect of reading
status.
"""

from typing import Any

from fastapi import APIRouter, Depends

from app.auth import CurrentUser, get_current_user, get_db
from app.services import waitlist as waitlist_service

router = APIRouter(prefix="/api/waitlist", tags=["waitlist"])


def _profile(db: Any, uid: str) -> dict[str, Any]:
    snap = db.collection("users").document(uid).get()
    return (snap.to_dict() or {}) if snap.exists else {}


@router.get("/status")
async def waitlist_status(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = _profile(db, user.uid)
    state = waitlist_service.waitlist_state(
        db, uid=user.uid, email=user.email, profile=profile, create=False
    )
    if not state:
        return {"waitlisted": False, "onboarded": bool(profile.get("onboarded"))}
    return state


@router.post("/join")
async def waitlist_join(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Explicitly join the waitlist. Idempotent, original date kept."""
    profile = _profile(db, user.uid)
    state = waitlist_service.ensure_waitlist_record(
        db, uid=user.uid, email=user.email, profile=profile
    )
    if not state:
        return {"waitlisted": False, "onboarded": bool(profile.get("onboarded"))}
    return state
