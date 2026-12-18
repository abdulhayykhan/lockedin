"""Student issue and suggestion reports, stored and emailed to the operator."""

import re
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.agents.runs import utc_now
from app.auth import CurrentUser, get_current_user, get_db
from app.config import get_settings
from app.rate_limit import write_rate_limit
from app.services import email_auth
from app.services.vault_store import load_profile

router = APIRouter(prefix="/api", tags=["feedback"])


class FeedbackRequest(BaseModel):
    type: Literal["issue", "suggestion"]
    message: str = Field(..., min_length=3, max_length=4000)
    page: str = Field(default="", max_length=300)


@router.post("/feedback", dependencies=[Depends(write_rate_limit("feedback", 5, 3600))])
async def submit_feedback(
    payload: FeedbackRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid) or {}
    message = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", payload.message).strip()
    page = re.sub(r"[\x00-\x1f]", "", payload.page).strip()[:300]
    feedback_id = uuid.uuid4().hex
    record = {
        "id": feedback_id,
        "type": payload.type,
        "message": message,
        "page": page,
        "uid": user.uid,
        "name": profile.get("name") or "",
        "email": user.email or profile.get("email") or "",
        "uniId": profile.get("uniId") or user.uni_id or "",
        "degree": profile.get("degree") or "",
        "semester": profile.get("semester") or "",
        "sectionName": profile.get("sectionName") or "",
        "status": "new",
        "emailStatus": "pending",
        "createdAt": utc_now(),
    }
    ref = db.collection("feedbackReports").document(feedback_id)
    ref.set(record)
    settings = get_settings()
    email_sent = False
    email_error = ""
    if not email_auth.smtp_is_configured(settings):
        email_error = "smtp_not_configured"
    else:
        day = email_auth.reserve_global_email(db, settings, category="other")
        if day is None:
            email_error = "email_quota_paused"
        else:
            try:
                await email_auth.send_feedback_email(settings, record)
                email_sent = True
            except Exception:
                email_auth.release_global_email(db, settings, day, category="other")
                email_error = "email_delivery_failed"
    ref.update({"emailStatus": "sent" if email_sent else "failed", "emailError": email_error})
    return {
        "ok": True,
        "feedbackId": feedback_id,
        "emailSent": email_sent,
        "message": (
            "Thanks, your report was sent."
            if email_sent
            else "Thanks, your report was saved. Email delivery is paused right now, but it is visible to the admin."
        ),
    }
