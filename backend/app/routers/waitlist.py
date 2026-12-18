"""Waitlist status for students whose university is not live yet."""

from typing import Any

from fastapi import APIRouter, Depends

from app.auth import CurrentUser, get_current_user, get_db
from app.services import waitlist as waitlist_service

router = APIRouter(prefix="/api/waitlist", tags=["waitlist"])


@router.get("/status")
async def waitlist_status(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    snap = db.collection("users").document(user.uid).get()
    profile = (snap.to_dict() or {}) if snap.exists else {}
    state = waitlist_service.waitlist_state(
        db, uid=user.uid, email=user.email, profile=profile
    )
    if not state:
        return {"waitlisted": False, "onboarded": bool(profile.get("onboarded"))}
    return state
