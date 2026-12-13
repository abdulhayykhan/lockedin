"""Phase 3 Smart Tracker routes: extraction, section sync, plans, reminders, scheduled jobs."""

import hmac
import logging
from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, status
from google.cloud.firestore_v1.base_query import FieldFilter
from google.genai import types

from app.agents import deadline_tracker, section_sync
from app.agents.orchestrator import resolve_upload_path
from app.agents.runs import record_run, utc_now
from app.auth import CurrentUser, get_current_user, get_db
from app.config import get_settings
from app.models.tracker import (
    DeadlineExtractRequest,
    PublishDeadlinesRequest,
    ResolveConflictRequest,
    TaskToggleRequest,
)
from app.services import storage, text_extract, tracker_service
from app.services.vault_store import load_profile, load_user_courses
from app.rate_limit import enforce_llm_rate_limit
from app.services.user_flow import activation_checklist

router = APIRouter(prefix="/api", tags=["tracker"])
logger = logging.getLogger(__name__)

# Shipped placeholder values: a server still using one has no real secret configured.
PLACEHOLDER_SECRETS = {"dev-scheduler-secret", "change-me-in-production"}
MIN_SECRET_LENGTH = 16


def _scheduler_secret_ok(given: Optional[str], expected: str) -> bool:
    if not expected or len(expected) < MIN_SECRET_LENGTH or expected in PLACEHOLDER_SECRETS:
        return False  # jobs stay off until a real SCHEDULER_SECRET is set
    return bool(given) and hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


def _job_authorized(x_scheduler_secret: Optional[str], authorization: Optional[str], settings: Any) -> bool:
    """Allow either X-Scheduler-Secret or Vercel Schedules Authorization: Bearer <CRON_SECRET>."""
    if _scheduler_secret_ok(x_scheduler_secret, settings.scheduler_secret):
        return True
    bearer = ""
    if authorization and authorization.startswith("Bearer "):
        bearer = authorization.removeprefix("Bearer ").strip()
    return bool(
        bearer
        and (
            _scheduler_secret_ok(bearer, settings.cron_secret)
            or _scheduler_secret_ok(bearer, settings.scheduler_secret)
        )
    )


def _build_extract_parts(
    db: Any, req: DeadlineExtractRequest, user: CurrentUser, uni_id: str, max_bytes: int
) -> list[types.Part]:
    parts: list[types.Part] = []
    if req.text and req.text.strip():
        parts.append(types.Part(text=f"Announcement / message text:\n{req.text.strip()}"))
    path = resolve_upload_path(db, req.storagePath, req.contentHash, user, uni_id)
    if path:
        data = storage.read_bytes(path, max_bytes)
        mime = (req.mimeType or "image/png").lower()
        if text_extract.gemini_reads_inline(mime):
            parts.append(types.Part.from_bytes(data=data, mime_type=mime))
        else:
            extracted = text_extract.extract_text(data, mime)
            if extracted:
                parts.append(types.Part(text=f"Uploaded file content:\n{extracted[:40000]}"))
    if not parts:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide announcement text or an uploaded screenshot/file.",
        )
    return parts


@router.post("/tracker/extract", dependencies=[Depends(enforce_llm_rate_limit)])
async def extract_deadlines(
    req: DeadlineExtractRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Run Deadline Tracker on pasted text, screenshot, or uploaded file."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    settings = get_settings()
    courses = load_user_courses(db, profile)
    parts = _build_extract_parts(db, req, user, uni_id, settings.max_upload_mb * 1024 * 1024)

    result = await deadline_tracker.run(
        parts, courses, tracker_service.today_iso(), user.uid
    )
    record_run(
        db,
        uid=user.uid,
        uni_id=uni_id,
        agent="Deadline Tracker",
        trigger="tracker.extract",
        input_summary=(req.text or req.storagePath or "upload")[:120],
        output_summary=f"Extracted {len(result.deadlines)} deadline(s)",
    )
    return {"deadlines": [d.model_dump() for d in result.deadlines]}


@router.get("/dashboard/activation")
async def get_activation_checklist(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """First-day checklist with progress from the student's real data."""
    profile = load_profile(db, user.uid)
    deadlines = tracker_service.list_user_deadlines(db, profile)
    return activation_checklist(db, uid=user.uid, profile=profile, deadlines=deadlines)


@router.get("/tracker/deadlines")
async def get_deadlines(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """List deadlines across all sections the student belongs to."""
    profile = load_profile(db, user.uid)
    return {"deadlines": tracker_service.list_user_deadlines(db, profile)}


@router.post("/sections/{section_id}/deadlines/publish")
async def publish_section_deadlines(
    section_id: str,
    req: PublishDeadlinesRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """CR publishes confirmed deadlines → Section Sync → Planner → Reminder."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    section = section_sync.get_audience_or_403(
        db, uni_id, section_id, user.uid, require_cr=True
    )
    sync_res = section_sync.sync_section_deadlines(
        db,
        uni_id=uni_id,
        section=section,
        items=[d.model_dump() for d in req.deadlines],
        actor_uid=user.uid,
        is_cr_publish=True,
    )
    members_updated = await tracker_service.sync_section_plans_and_reminders(
        db, uni_id=uni_id, section=section, trigger="section.deadlines.publish"
    )
    return {
        "deadlines": sync_res["created"],
        "membersSynced": members_updated,
    }


@router.post("/sections/{section_id}/deadlines/propose")
async def propose_section_deadlines(
    section_id: str,
    req: PublishDeadlinesRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Student posts an unconfirmed deadline; flags conflicts if another date exists."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    section = section_sync.get_audience_or_403(
        db, uni_id, section_id, user.uid, require_cr=False
    )
    if section.get("readOnly"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This section is archived from a previous semester and is read-only.",
        )
    sync_res = section_sync.sync_section_deadlines(
        db,
        uni_id=uni_id,
        section=section,
        items=[d.model_dump() for d in req.deadlines],
        actor_uid=user.uid,
        is_cr_publish=False,
    )
    return {
        "deadlines": sync_res["created"],
        "conflicts": sync_res["conflicts"],
    }


@router.post("/deadlines/{deadline_id}/confirm")
async def confirm_section_deadline(
    deadline_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Confirm a deadline; promotes to confirmed at 3 confirmations or CR confirm."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    updated = section_sync.confirm_deadline(
        db, deadline_id=deadline_id, uid=user.uid, uni_id=uni_id
    )
    if updated.get("status") == "confirmed":
        section = section_sync.get_audience_or_403(
            db, uni_id, ("whole:" + updated["cohortId"]) if updated.get("audienceType") == "whole_section" else updated["sectionId"], user.uid, require_cr=False
        )
        await tracker_service.sync_section_plans_and_reminders(
            db, uni_id=uni_id, section=section, trigger="deadline.confirmed"
        )
    return {"deadline": updated}


@router.post("/deadlines/{deadline_id}/resolve")
async def resolve_deadline_conflict(
    deadline_id: str,
    req: ResolveConflictRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """CR resolves a conflicting deadline and confirms the official date."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    ref = db.collection("deadlines").document(deadline_id)
    snap = ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data or data.get("uniId") != uni_id:
        raise HTTPException(status_code=404, detail="Deadline not found.")

    section = section_sync.get_audience_or_403(
        db, uni_id, ("whole:" + data["cohortId"]) if data.get("audienceType") == "whole_section" else data["sectionId"], user.uid, require_cr=True
    )
    now = utc_now()
    updates: dict[str, Any] = {
        "dueAt": req.chosenDueAt.strip(),
        "status": "confirmed",
        "confirmedByCr": True,
        "updatedAt": now,
    }
    if req.chosenTitle:
        updates["title"] = req.chosenTitle.strip()
    ref.update(updates)
    data.update(updates)
    await tracker_service.sync_section_plans_and_reminders(
        db, uni_id=uni_id, section=section, trigger="deadline.conflict_resolved"
    )
    return {"deadline": {"id": snap.id, **data}}


@router.get("/tracker/plan")
async def get_study_plan(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Fetch the student's current weekly study plan."""
    load_profile(db, user.uid)
    snap = db.collection("plans").document(user.uid).get()
    if not snap.exists:
        return {"plan": {"uid": user.uid, "summary": "No plan generated yet.", "tasks": []}}
    return {"plan": snap.to_dict()}


@router.post("/tracker/plan/rebuild", dependencies=[Depends(enforce_llm_rate_limit)])
async def rebuild_study_plan(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Rebuild the student's weekly plan and reminders using Planner + Reminder."""
    profile = load_profile(db, user.uid)
    return await tracker_service.rebuild_plan_for_user(
        db, uid=user.uid, profile=profile, trigger="plan.manual_rebuild", notify=True
    )


@router.patch("/tracker/plan/tasks/{task_id}")
async def toggle_plan_task(
    task_id: str,
    req: TaskToggleRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Mark a study plan task done/undone."""
    load_profile(db, user.uid)
    ref = db.collection("plans").document(user.uid)
    snap = ref.get()
    plan = snap.to_dict() if snap.exists else None
    if not plan:
        raise HTTPException(status_code=404, detail="Study plan not found.")
    tasks = list(plan.get("tasks") or [])
    matched = False
    for t in tasks:
        if t.get("id") == task_id:
            t["done"] = req.done
            matched = True
            break
    if not matched:
        raise HTTPException(status_code=404, detail="Task not found.")
    now = utc_now()
    ref.update({"tasks": tasks, "updatedAt": now})
    plan["tasks"] = tasks
    plan["updatedAt"] = now
    return {"plan": plan}


@router.get("/tracker/notifications")
async def list_notifications(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """List the student's in-app notifications, newest first."""
    load_profile(db, user.uid)
    snaps = (
        db.collection("notifications")
        .where(filter=FieldFilter("uid", "==", user.uid))
        .stream()
    )
    items = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in snaps
        if not (s.to_dict() or {}).get("archived")
    ]
    items.sort(key=lambda n: n.get("createdAt") or "", reverse=True)
    return {"notifications": items[:30]}


@router.post("/tracker/notifications/{notif_id}/read")
async def mark_notification_read(
    notif_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Mark a notification as read."""
    load_profile(db, user.uid)
    ref = db.collection("notifications").document(notif_id)
    snap = ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data or data.get("uid") != user.uid:
        raise HTTPException(status_code=404, detail="Notification not found.")
    ref.update({"read": True})
    return {"id": notif_id, "read": True}


@router.post("/jobs/{name}")
async def run_scheduled_job(
    name: str,
    x_scheduler_secret: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Protected scheduler route for daily/weekly planner & reminder jobs."""
    settings = get_settings()
    if not _job_authorized(x_scheduler_secret, authorization, settings):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid scheduler secret.",
        )
    if name == "push":
        from app.services.safety import process_push_outbox

        return {"job": name, **process_push_outbox(db)}
    if name == "semester-reports":
        from app.routers.account import process_queued_reports

        return {"job": name, **process_queued_reports(db)}
    if name not in {"planner", "reminder"}:
        raise HTTPException(status_code=404, detail=f"Unknown job: {name}")

    users = [
        (s.id, s.to_dict() or {})
        for s in db.collection("users")
        .where(filter=FieldFilter("onboarded", "==", True))
        .limit(500)
        .stream()
    ]
    processed = 0
    failed = 0
    email_reminders_sent = 0
    email_reminder_failures = 0
    for uid, profile in users:
        if not profile.get("uniId"):
            continue
        try:
            await tracker_service.rebuild_plan_for_user(
                db,
                uid=uid,
                profile=profile,
                trigger=f"scheduler.{name}",
                notify=(name == "reminder"),
            )
            if name == "reminder":
                try:
                    email_result = await tracker_service.send_email_deadline_reminders(
                        db, uid=uid, profile=profile, settings=settings
                    )
                    if email_result.get("sent"):
                        email_reminders_sent += 1
                except Exception:  # noqa: BLE001 - in-app reminders already landed
                    logger.exception("Email deadline reminder failed for one user")
                    email_reminder_failures += 1
        except Exception:  # noqa: BLE001 - one student's failure must not stop the rest
            logger.exception("Scheduled %s job failed for one user", name)
            failed += 1
            continue
        processed += 1
    return {
        "job": name,
        "processedUsers": processed,
        "failedUsers": failed,
        "emailRemindersSent": email_reminders_sent,
        "emailReminderFailures": email_reminder_failures,
    }
