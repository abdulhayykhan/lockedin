"""Phase 3 Smart Tracker routes: extraction, section sync, plans, reminders, scheduled jobs."""

import asyncio
import hmac
import logging
import re
import time
from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from app.services.document_store import FieldFilter
from google.genai import types

from app.agents import deadline_tracker, moderation, section_sync
from app.agents.orchestrator import read_verified_upload, resolve_upload_path
from app.agents.runs import record_run, utc_now
from app.auth import CurrentUser, get_current_user, get_db
from app.config import get_settings
from app.models.tracker import (
    AcademicGuidanceRequest,
    DeadlineExtractRequest,
    PublishDeadlinesRequest,
    ResolveConflictRequest,
    TaskToggleRequest,
)
from app.services import email_auth, finals_prep, flow_b, text_extract, tracker_service
from app.services.vault_store import load_profile, load_user_courses
from app.rate_limit import budget_status, enforce_llm_rate_limit, write_rate_limit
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
        mime = (req.mimeType or "image/png").lower()
        data = read_verified_upload(db, path, req.contentHash, mime, user, uni_id, max_bytes)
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


def _user_name(db: Any, uid: Optional[str], uni_id: str) -> Optional[str]:
    if not uid:
        return None
    snap = db.collection("users").document(uid).get()
    data = snap.to_dict() if snap.exists else None
    if not data or data.get("uniId") != uni_id:
        return None
    return data.get("name") or None


def _audience_info(db: Any, profile: dict[str, Any], uid: str) -> list[dict[str, Any]]:
    """Per-audience CR state, from approved ``crUid`` only, never role claims."""
    uni_id = profile["uniId"]
    role = profile.get("role", "student")
    sections_ref = db.collection("universities").document(uni_id).collection("sections")
    info: list[dict[str, Any]] = []
    cohort_cr: dict[str, Optional[str]] = {}
    for section_id in profile.get("sectionIds") or []:
        snap = sections_ref.document(section_id).get()
        data = snap.to_dict() if snap.exists else {}
        section = {"id": section_id, **data}
        cr_uid = data.get("crUid")
        cohort = section_sync.cohort_id_of(section_id, data.get("courseId"))
        if cr_uid and not cohort_cr.get(cohort):
            cohort_cr[cohort] = cr_uid
        info.append(
            {
                "audienceKey": section_id,
                "sectionId": section_id,
                "cohortId": cohort,
                "courseId": data.get("courseId"),
                "hasCr": bool(cr_uid),
                "crName": _user_name(db, cr_uid, uni_id),
                "canPublish": section_sync.is_section_cr(section, uid, role),
                "noCrGuidance": None if cr_uid else flow_b.NO_CR_GUIDANCE,
            }
        )
    for cohort in sorted(section_sync.user_cohorts(profile)):
        cr_uid = cohort_cr.get(cohort)
        synthetic = {"id": cohort, "crUid": cr_uid, "members": [uid]}
        info.append(
            {
                "audienceKey": f"whole:{cohort}",
                "sectionId": cohort,
                "cohortId": cohort,
                "courseId": None,
                "hasCr": bool(cr_uid),
                "crName": _user_name(db, cr_uid, uni_id),
                "canPublish": section_sync.is_section_cr(synthetic, uid, role),
                "noCrGuidance": None if cr_uid else flow_b.NO_CR_GUIDANCE,
            }
        )
    return info


def _conflict_payload(db: Any, profile: dict[str, Any], uid: str) -> dict[str, Any]:
    deadlines = tracker_service.list_user_deadlines(db, profile)
    audiences = _audience_info(db, profile, uid)
    can_resolve = {a["audienceKey"]: a["canPublish"] for a in audiences}
    cr_names = {a["audienceKey"]: a["crName"] for a in audiences}
    # Proposer names only for same-university section members; never emails.
    member_ids: set[str] = set()
    for section_id in profile.get("sectionIds") or []:
        snap = (
            db.collection("universities").document(profile["uniId"])
            .collection("sections").document(section_id).get()
        )
        if snap.exists:
            member_ids.update((snap.to_dict() or {}).get("members") or [])
    names = {}
    for d in deadlines:
        proposer = d.get("createdBy")
        if proposer and proposer in member_ids and proposer not in names:
            name = _user_name(db, proposer, profile["uniId"])
            if name:
                names[proposer] = name
    return {
        "conflicts": flow_b.conflict_queue(
            deadlines, names=names, can_resolve=can_resolve, cr_names=cr_names
        ),
        "audiences": audiences,
        "deadlines": deadlines,
    }


async def _validate_and_moderate_deadlines(
    db: Any, *, uid: str, uni_id: str, items: list[dict[str, Any]],
    whole_section: bool = False,
) -> None:
    """Tenant course check plus Moderation before a date reaches the section."""
    catalog = {
        snap.id
        for snap in db.collection("universities").document(uni_id)
        .collection("courses").stream()
    }
    if catalog:
        allowed = catalog | ({"GENERAL"} if whole_section else set())
        wrong = sorted({i["courseId"] for i in items if i["courseId"] not in allowed})
        if wrong:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown course for your university: {', '.join(wrong)}. Pick the course from your enrolled courses.",
            )
    text = "\n".join(
        part
        for item in items
        for part in (item.get("title") or "", item.get("notes") or "",
                     item.get("sourceText") or "")
        if part
    ).strip()
    if text:
        await moderation.enforce_moderation(
            db, uid=uid, uni_id=uni_id, text=text,
            context="deadline.share", trigger="deadline.share",
        )


async def _notify_cr_of_conflicts(
    db: Any, *, uni_id: str, section: dict[str, Any], conflicts: list[dict[str, Any]]
) -> dict[str, Any]:
    """In-app alert for the approved CR; email only on explicit opt-in."""
    result = {"inApp": False, "email": False, "hasCr": bool(section.get("crUid"))}
    cr_uid = section.get("crUid")
    if not cr_uid or not conflicts:
        return result
    for conflict in conflicts:
        existing = list(
            db.collection("notifications")
            .where(filter=FieldFilter("uid", "==", cr_uid))
            .where(filter=FieldFilter("deadlineId", "==", conflict["id"]))
            .where(filter=FieldFilter("kind", "==", "deadline_conflict"))
            .limit(1)
            .stream()
        )
        if existing:
            continue
        tracker_service.create_direct_notification(
            db, uid=cr_uid, uni_id=uni_id,
            title=f"Dates disagree: {conflict.get('title')}",
            body="Classmates shared different dates. Open Calendar and pick the official date in the conflict queue.",
            deadline_id=conflict["id"], urgency="high", kind="deadline_conflict",
        )
        result["inApp"] = True

    cr_snap = db.collection("users").document(cr_uid).get()
    cr_profile = cr_snap.to_dict() if cr_snap.exists else {}
    if cr_profile.get("emailConflictAlerts") is not True:
        return result
    recipient = str(cr_profile.get("email") or "").strip()
    settings = get_settings()
    if not recipient or not email_auth.smtp_is_configured(settings):
        return result
    import hashlib

    # Claim markers before sending so concurrent proposes cannot email
    # the CR twice about the same conflict; released on failure below.
    from app.services.firestore_txn import run_transaction

    fresh = []
    for conflict in conflicts:
        marker = hashlib.sha256(f"{cr_uid}:{conflict['id']}".encode()).hexdigest()
        marker_ref = db.collection("conflictEmailMarkers").document(marker)

        def _claim(txn: Any, ref: Any = marker_ref, conflict: dict[str, Any] = conflict) -> bool:
            if txn.get(ref).exists:
                return False
            txn.set(
                ref,
                {
                    "uid": cr_uid,
                    "uniId": uni_id,
                    "deadlineId": conflict["id"],
                    "status": "sending",
                    "claimedAt": utc_now(),
                },
            )
            return True

        if run_transaction(db, _claim):
            fresh.append((marker, conflict))
    if not fresh:
        return result
    payload = _conflict_payload(db, cr_profile, cr_uid)["conflicts"]
    wanted = {c["id"] for _, c in fresh}
    to_send = [c for c in payload if c["id"] in wanted] or [
        {"title": c.get("title"), "courseId": c.get("courseId"),
         "options": [{"dueAt": c.get("dueAt"), "proposerName": "a classmate"}]}
        for _, c in fresh
    ]
    budget_day = email_auth.reserve_global_email(db, settings)
    if budget_day is None:
        logger.error(
            "CR conflict email paused by the global daily email circuit breaker"
        )
        for marker, _conflict in fresh:
            db.collection("conflictEmailMarkers").document(marker).delete()
        return result
    try:
        await email_auth.send_conflict_alert_email(
            settings, recipient, cr_profile.get("name") or "", to_send
        )
    except Exception:  # noqa: BLE001 - in-app alert already landed
        logger.exception("CR conflict email failed")
        email_auth.release_global_email(db, settings, budget_day)
        for marker, _conflict in fresh:
            db.collection("conflictEmailMarkers").document(marker).delete()
        return result
    for marker, conflict in fresh:
        db.collection("conflictEmailMarkers").document(marker).update(
            {"status": "sent", "sentAt": utc_now()}
        )
    result["email"] = True
    return result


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
    source_text = (req.text or "").strip()[:2000]
    if not source_text and (req.storagePath or req.contentHash):
        source_text = "From the screenshot or file you added. Compare each date with it before sharing."
    return {
        "deadlines": [d.model_dump() for d in result.deadlines],
        "sourceText": source_text,
        "aiBudget": budget_status(
            user.uid, settings.llm_rate_limit_requests,
            settings.llm_rate_limit_window_seconds,
        ),
    }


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
    payload = _conflict_payload(db, profile, user.uid)
    deadlines = [d for d in payload["deadlines"] if d.get("status") != "superseded"]
    group_tasks = flow_b.list_user_group_tasks(db, uid=user.uid, uni_id=profile["uniId"])
    return {
        "deadlines": deadlines,
        "conflicts": payload["conflicts"],
        "audiences": payload["audiences"],
        "groupTasks": group_tasks,
        "clashWarnings": flow_b.clash_warnings(
            deadlines
            + [
                {"id": f"group:{t['groupId']}:{t['id']}", "title": t.get("title"),
                 "courseId": t.get("courseId"), "type": "assignment",
                 "dueAt": t.get("dueAt"), "status": "confirmed"}
                for t in group_tasks if t.get("dueAt")
            ]
        ),
    }


@router.get("/tracker/conflicts")
async def get_conflict_queue(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """CR conflict queue: competing dates with proposers, one-action resolve."""
    profile = load_profile(db, user.uid)
    payload = _conflict_payload(db, profile, user.uid)
    return {"conflicts": payload["conflicts"], "audiences": payload["audiences"]}


@router.post("/sections/{section_id}/deadlines/publish", dependencies=[Depends(enforce_llm_rate_limit)])
async def publish_section_deadlines(
    section_id: str,
    req: PublishDeadlinesRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """CR publishes confirmed deadlines; member plans go stale, rebuild lazily."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    section = section_sync.get_audience_or_403(
        db, uni_id, section_id, user.uid, require_cr=True
    )
    await _validate_and_moderate_deadlines(
        db, uid=user.uid, uni_id=uni_id, items=[d.model_dump() for d in req.deadlines],
        whole_section=section.get("audienceType") == "whole_section",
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
        db, uni_id=uni_id, section=section, trigger="section.deadlines.publish",
        deadlines=sync_res["created"],
    )
    return {
        "deadlines": sync_res["created"],
        "membersSynced": members_updated,
    }


@router.post("/sections/{section_id}/deadlines/propose", dependencies=[Depends(enforce_llm_rate_limit)])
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
    await _validate_and_moderate_deadlines(
        db, uid=user.uid, uni_id=uni_id, items=[d.model_dump() for d in req.deadlines],
        whole_section=section.get("audienceType") == "whole_section",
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
    cr_notified = await _notify_cr_of_conflicts(
        db, uni_id=uni_id, section=section, conflicts=sync_res["conflicts"]
    )
    return {
        "deadlines": sync_res["created"],
        "conflicts": sync_res["conflicts"],
        "crNotified": cr_notified,
        "noCrGuidance": None if section.get("crUid") else flow_b.NO_CR_GUIDANCE,
    }


@router.post("/deadlines/{deadline_id}/confirm", dependencies=[Depends(write_rate_limit("deadline-confirm", 60, 600))])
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
            db, uni_id=uni_id, section=section, trigger="deadline.confirmed",
            deadlines=[updated],
        )
    return {"deadline": updated}


@router.post("/deadlines/{deadline_id}/resolve", dependencies=[Depends(write_rate_limit("deadline-resolve", 30, 600))])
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

    # Only the approved crUid (or an admin) resolves; a self-declared cr
    # role is not enough, and with no CR the queue explains the claim path.
    section = section_sync.get_audience_or_403(
        db, uni_id, ("whole:" + data["cohortId"]) if data.get("audienceType") == "whole_section" else data["sectionId"], user.uid, require_cr=True
    )
    if data.get("status") != "conflict":
        raise HTTPException(
            status_code=409,
            detail="Only a deadline with disagreeing dates can be resolved.",
        )
    if req.chosenTitle and req.chosenTitle.strip() != str(data.get("title") or "").strip():
        # A renamed official title is new shared text: same Moderation
        # gate as publishing, never a bypass around it.
        await moderation.enforce_moderation(
            db, uid=user.uid, uni_id=uni_id, text=req.chosenTitle.strip(),
            context="deadline.resolve", trigger="deadline.resolve",
            item_id=deadline_id,
        )
    all_deadlines = tracker_service.list_user_deadlines(db, profile)
    target = {"id": snap.id, **data}
    competing = flow_b.competing_deadlines(all_deadlines, target)
    if req.chosenDeadlineId:
        chosen = next((c for c in competing if c.get("id") == req.chosenDeadlineId), None)
        if chosen is None:
            raise HTTPException(
                status_code=400,
                detail="That date is not one of the competing dates for this deadline.",
            )
        if str(chosen.get("dueAt") or "")[:10] != req.chosenDueAt.strip()[:10]:
            raise HTTPException(
                status_code=400,
                detail="The chosen date does not match the competing date you picked.",
            )
    now = utc_now()
    updates: dict[str, Any] = {
        "dueAt": req.chosenDueAt.strip(),
        "status": "confirmed",
        "confirmedByCr": True,
        "resolvedBy": user.uid,
        "resolvedAt": now,
        "conflictWith": None,
        "updatedAt": now,
    }
    if req.chosenTitle:
        updates["title"] = req.chosenTitle.strip()
    # Atomic: official date + superseded rivals land together or not at
    # all, capped so a pathological conflict group cannot fan out
    # unbounded writes/notifications in one request.
    competing = competing[:50]
    batch = db.batch()
    batch.update(ref, updates)
    data.update(updates)
    superseded = []
    for other in competing:
        if other.get("id") == snap.id:
            continue
        batch.update(
            db.collection("deadlines").document(other["id"]),
            {"status": "superseded", "supersededBy": snap.id,
             "resolvedBy": user.uid, "resolvedAt": now, "updatedAt": now},
        )
        superseded.append(other["id"])
    batch.commit()
    record_run(
        db, uid=user.uid, uni_id=uni_id, agent="Section Sync",
        trigger="deadline.conflict_resolved",
        input_summary=f"Resolved {data.get('title')}",
        output_summary=f"Official date {updates['dueAt']}; {len(superseded)} competing date(s) superseded",
        item_id=snap.id,
    )
    for member_uid in list(dict.fromkeys(section.get("members") or []))[:200]:
        if member_uid == user.uid:
            continue
        tracker_service.create_direct_notification(
            db, uid=member_uid, uni_id=uni_id,
            title=f"Official date decided: {data.get('title')}",
            body=f"Your CR picked {updates['dueAt']} as the official date. Your plan refreshes next time you open lockedin.",
            deadline_id=snap.id, urgency="high", kind="deadline_resolved",
            dedupe_key=f"deadline-resolved:{snap.id}:{updates['dueAt']}",
        )
    # Members already got the official-date notification above; this
    # only marks plans stale for a lazy rebuild on their next fetch.
    members_synced = await tracker_service.sync_section_plans_and_reminders(
        db, uni_id=uni_id, section=section, trigger="deadline.conflict_resolved",
        send_reminders=False,
    )
    return {
        "deadline": {"id": snap.id, **data},
        "supersededIds": superseded,
        "membersSynced": members_synced,
    }


@router.get("/tracker/plan")
async def get_study_plan(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Fetch the student's weekly plan, lazily rebuilding it if stale.

    Section events only mark plans stale; the Planner call happens
    here, once, for the student who actually opened the app, bounded
    by a timeout that returns the stale plan instead of hanging.
    """
    profile = load_profile(db, user.uid)
    if finals_prep.automatic_sections_paused(profile):
        # Stored plan stays untouched; nothing automatic is shown
        # or rebuilt during the finals pause.
        return {
            "plan": {"summary": "", "tasks": [], "clashWarnings": [], "groupTasks": []},
            "paused": True,
        }
    plan = await tracker_service.ensure_fresh_plan(
        db, uid=user.uid, profile=profile
    )
    if "clashWarnings" not in plan:
        deadlines = tracker_service.list_user_deadlines(db, profile)
        plan["clashWarnings"] = flow_b.clash_warnings(deadlines)
    plan["groupTasks"] = flow_b.list_user_group_tasks(
        db, uid=user.uid, uni_id=profile["uniId"]
    )
    return {"plan": plan}


@router.post("/tracker/plan/rebuild", dependencies=[Depends(enforce_llm_rate_limit)])
async def rebuild_study_plan(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Rebuild the student's weekly plan and deterministic reminders.

    An explicit rebuild always runs the Planner, even when inputs are
    unchanged; scheduled and lazy rebuilds skip unchanged inputs.
    """
    profile = load_profile(db, user.uid)
    if finals_prep.automatic_sections_paused(profile):
        return {
            "plan": {"summary": "", "tasks": []},
            "notifications": [],
            "plannerSkipped": True,
            "paused": True,
        }
    return await tracker_service.rebuild_plan_for_user(
        db, uid=user.uid, profile=profile, trigger="plan.manual_rebuild",
        notify=True, force=True,
    )


@router.patch("/tracker/plan/tasks/{task_id}", dependencies=[Depends(write_rate_limit("plan-toggle", 240, 600))])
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
    # Group tasks in the personal plan stay in step with the group workspace.
    matched_task = next((t for t in tasks if t.get("id") == task_id), {})
    if matched_task.get("source") == "group" and matched_task.get("groupId"):
        profile = load_profile(db, user.uid)
        group_ref = db.collection("groups").document(matched_task["groupId"])
        group_snap = group_ref.get()
        group = group_snap.to_dict() if group_snap.exists else None
        if group and group.get("uniId") == profile["uniId"] and user.uid in (group.get("members") or []):
            task_ref = group_ref.collection("tasks").document(matched_task["groupTaskId"])
            task_snap = task_ref.get()
            task_data = task_snap.to_dict() if task_snap.exists else None
            if task_data and task_data.get("ownerUid") == user.uid:
                task_ref.update(
                    {"status": "done" if req.done else "todo", "updatedAt": now}
                )
    return {"plan": plan}


@router.get("/tracker/academic-guidance")
async def get_academic_guidance(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Attendance/GPA guidance from the student's manual inputs only."""
    profile = load_profile(db, user.uid)
    return flow_b.academic_guidance(profile.get("manualAcademic"))


@router.put("/tracker/academic-guidance")
async def put_academic_guidance(
    req: AcademicGuidanceRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Save manual attendance/GPA inputs; courses must be the student's own."""
    profile = load_profile(db, user.uid)
    enrolled = set(profile.get("courses") or [])
    for row in req.attendance:
        if row.courseId not in enrolled:
            raise HTTPException(
                status_code=400,
                detail=f"{row.courseId} is not one of your enrolled courses.",
            )
        if row.attended > row.total:
            raise HTTPException(
                status_code=400,
                detail=f"Attended classes cannot exceed total classes for {row.courseId}.",
            )
    manual = {
        "attendance": [r.model_dump() for r in req.attendance],
        "gpa": req.gpa.model_dump() if req.gpa else None,
        "updatedAt": utc_now(),
    }
    db.collection("users").document(user.uid).update({"manualAcademic": manual})
    return flow_b.academic_guidance(manual)


@router.get("/limits/ai")
async def get_ai_budget(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Remaining AI budget hint, without consuming any of it."""
    load_profile(db, user.uid)
    settings = get_settings()
    from app.services import byok

    connected = byok.has_connected_key(db, user.uid)
    bucket = f"byok:{user.uid}" if connected else user.uid
    limit = settings.byok_rate_limit_requests if connected else settings.llm_rate_limit_requests
    return {
        "aiBudget": budget_status(
            bucket, limit, settings.llm_rate_limit_window_seconds,
        ),
        "byokConnected": connected,
        "quotaNote": (
            "Your connected key pays for your AI actions, so they use your "
            "provider quota. If your key fails, lockedin falls back to its "
            "platform keys within the normal platform budget."
            if connected else
            "lockedin runs on free tiers with no credit card. When a daily "
            "AI quota runs out, AI actions pause until it resets; your saved "
            "material, deadlines and plans stay exactly as they are. You can "
            "connect your own AI key in Profile to use your own quota."
        ),
    }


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
        .limit(100)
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


_ROLL_PREFIX_RE = re.compile(r"^\d{2}f-[a-z]+-\d{3}$")


def _job_failure_record(uid: str, profile: dict[str, Any], exc: Exception) -> dict[str, Any]:
    """Identity and error for one failed scheduled-job user.

    Stored on the jobRuns doc so a failedUsers count is never anonymous
    again. Only the roll prefix (when the email has one) and uid are
    kept, never the full email, and the message is truncated.
    """
    email = str(profile.get("email") or "")
    prefix = email.split("@", 1)[0].strip().lower()
    record: dict[str, Any] = {
        "uid": uid,
        "errorType": type(exc).__name__,
        "error": str(exc)[:300] or type(exc).__name__,
    }
    if _ROLL_PREFIX_RE.match(prefix):
        record["rollPrefix"] = prefix
    return record


JOB_RUNS = "jobRuns"
JOB_STATE = "jobState"
KNOWN_JOBS = {"planner", "reminder", "ingest-retry", "upload-orphans", "push", "semester-reports"}


def _start_job_run(db: Any, name: str, cursor: Optional[str]) -> str:
    """Write a running ``jobRuns`` doc first, so a timed-out run stays visible."""
    ref = db.collection(JOB_RUNS).document()
    ref.set(
        {
            "id": ref.id,
            "job": name,
            "status": "running",
            "cursorStart": cursor,
            "startedAt": utc_now(),
        }
    )
    return ref.id


def _finish_job_run(db: Any, run_id: str, name: str, started: float, **fields: Any) -> None:
    """Close out a ``jobRuns`` doc and persist the pagination cursor."""
    doc = {
        "finishedAt": utc_now(),
        "durationMs": int((time.monotonic() - started) * 1000),
        **fields,
    }
    try:
        db.collection(JOB_RUNS).document(run_id).update(doc)
        if "nextCursor" in fields or fields.get("status") == "completed":
            db.collection(JOB_STATE).document(name).set(
                {
                    "job": name,
                    "cursor": fields.get("nextCursor"),
                    "lastRunId": run_id,
                    "lastStatus": fields.get("status"),
                    "updatedAt": utc_now(),
                }
            )
    except Exception:  # noqa: BLE001 - bookkeeping must not fail the job
        logger.exception("Could not record job run %s for %s", run_id, name)


def _persist_job_cursor(db: Any, name: str, run_id: str, cursor: Optional[str]) -> None:
    """Checkpoint the pagination cursor after each completed page.

    A run killed by the platform timeout mid-loop then resumes after
    the last completed page on its next call instead of restarting
    from the cursor it began with.
    """
    try:
        db.collection(JOB_STATE).document(name).set(
            {
                "job": name,
                "cursor": cursor,
                "lastRunId": run_id,
                "lastStatus": "running",
                "updatedAt": utc_now(),
            }
        )
    except Exception:  # noqa: BLE001 - bookkeeping must not fail the job
        logger.exception("Could not checkpoint job cursor for %s", name)


@router.post("/jobs/{name}")
async def run_scheduled_job(
    name: str,
    x_scheduler_secret: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
    cursor: Optional[str] = Query(default=None),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Protected scheduler route for daily/weekly planner & reminder jobs.

    Planner and reminder process onboarded users in pages ordered by
    user id, looping page after page inside this one call until every
    user is processed or the time budget is spent. The page size is
    only the query batch (smaller for the planner, whose changed
    plans cost an LLM call, larger for the deterministic reminder
    job), never a per-day cap. The cursor persists in
    ``jobState/{name}``, checkpointed after each completed page, so a
    run that spends its time budget or is killed by the platform
    timeout resumes where it stopped on the next call instead of
    restarting at the first users; ``hasMore`` and ``nextCursor`` in
    the response let a scheduler call again immediately. Every run
    lands in ``jobRuns`` for admin visibility, including runs that
    never finish.
    """
    settings = get_settings()
    if not _job_authorized(x_scheduler_secret, authorization, settings):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid scheduler secret.",
        )
    if name not in KNOWN_JOBS:
        raise HTTPException(status_code=404, detail=f"Unknown job: {name}")

    started = time.monotonic()
    if name in {"planner", "reminder"} and cursor is None:
        state = db.collection(JOB_STATE).document(name).get()
        cursor = (state.to_dict() or {}).get("cursor") if state.exists else None
    run_id = _start_job_run(db, name, cursor)
    try:
        if name == "ingest-retry":
            from app.agents import orchestrator

            result = await orchestrator.process_ingest_retry_queue(db)
            _finish_job_run(
                db, run_id, name, started, status="completed",
                processedUsers=int(result.get("processed") or 0),
                failedUsers=int(result.get("failed") or 0),
            )
            return {"job": name, "runId": run_id, **result}
        if name == "upload-orphans":
            from app.services import uploads

            result = uploads.cleanup_expired_uploads(db)
            _finish_job_run(db, run_id, name, started, status="completed")
            return {"job": name, "runId": run_id, **result}
        if name == "push":
            from app.services.safety import process_push_outbox

            result = process_push_outbox(db)
            _finish_job_run(db, run_id, name, started, status="completed")
            return {"job": name, "runId": run_id, **result}
        if name == "semester-reports":
            from app.routers.account import process_queued_reports

            result = process_queued_reports(db)
            _finish_job_run(db, run_id, name, started, status="completed")
            return {"job": name, "runId": run_id, **result}

        # An explicit limit overrides the per-page batch size only;
        # it does not cap how many users this call processes.
        if limit:
            page_size = limit
        elif name == "reminder":
            page_size = max(1, settings.job_reminder_page_size)
        else:
            page_size = max(1, settings.job_page_size)
        budget = max(0.0, settings.job_time_budget_seconds)

        processed = 0
        failed = 0
        failures: list[dict[str, Any]] = []
        skipped = 0
        planner_skipped = 0
        email_reminders_sent = 0
        email_reminder_failures = 0
        pages_processed = 0
        last_seen: Optional[str] = None
        has_more = False
        budget_exhausted = False
        page_cursor = cursor
        # Loop pages inside this one invocation: a daily cron call
        # must cover every onboarded user, not just the first page,
        # stopping only when no page remains or the time budget is
        # spent. At least one user is always attempted, so a zero or
        # tiny budget still makes progress the next call resumes from.
        while True:
            query = (
                db.collection("users")
                .where(filter=FieldFilter("onboarded", "==", True))
                .order_by("__name__")
            )
            if page_cursor:
                query = query.start_after(page_cursor)
            # One extra row tells us whether another page exists.
            rows = [
                (snap.id, snap.to_dict() or {})
                for snap in query.limit(page_size + 1).stream()
            ]
            has_more = len(rows) > page_size
            page = rows[:page_size]
            if not page:
                has_more = False
                break
            pages_processed += 1
            page_completed = True
            for uid, profile in page:
                if (
                    processed + failed + skipped > 0
                    and time.monotonic() - started > budget
                ):
                    budget_exhausted = True
                    has_more = True
                    page_completed = False
                    break
                last_seen = uid
                if not profile.get("uniId") or profile.get("deleted"):
                    skipped += 1
                    continue
                if finals_prep.automatic_sections_paused(profile):
                    # Temporary finals pause: skip scheduled planner
                    # and reminder work (including email) for this
                    # cohort. Existing data is left untouched.
                    skipped += 1
                    continue
                try:
                    rebuild = await asyncio.wait_for(
                        tracker_service.rebuild_plan_for_user(
                            db,
                            uid=uid,
                            profile=profile,
                            trigger=f"scheduler.{name}",
                            notify=(name == "reminder"),
                        ),
                        timeout=60,
                    )
                    if rebuild.get("plannerSkipped"):
                        planner_skipped += 1
                    if name == "reminder":
                        try:
                            email_result = (
                                await tracker_service.send_email_deadline_reminders(
                                    db, uid=uid, profile=profile, settings=settings
                                )
                            )
                            if email_result.get("sent"):
                                email_reminders_sent += 1
                        except Exception:  # noqa: BLE001 - in-app reminders already landed
                            logger.exception(
                                "Email deadline reminder failed for one user"
                            )
                            email_reminder_failures += 1
                except Exception as exc:  # noqa: BLE001 - one student's failure must not stop the rest
                    logger.exception("Scheduled %s job failed for one user", name)
                    failed += 1
                    failures.append(_job_failure_record(uid, profile, exc))
                    continue
                processed += 1
            if not page_completed or not has_more:
                break
            # Checkpoint before fetching the next page, then keep
            # going in this call unless the budget is already spent.
            _persist_job_cursor(db, name, run_id, last_seen)
            if time.monotonic() - started > budget:
                budget_exhausted = True
                break
            page_cursor = last_seen

        next_cursor = last_seen if has_more else None
        run_status = "partial" if has_more else "completed"
        _finish_job_run(
            db, run_id, name, started,
            status=run_status,
            processedUsers=processed,
            failedUsers=failed,
            failures=failures,
            skippedUsers=skipped,
            plannerSkippedUsers=planner_skipped,
            emailRemindersSent=email_reminders_sent,
            emailReminderFailures=email_reminder_failures,
            pagesProcessed=pages_processed,
            pageSize=page_size,
            timeBudgetSeconds=budget,
            budgetExhausted=budget_exhausted,
            nextCursor=next_cursor,
            hasMore=has_more,
        )
        return {
            "job": name,
            "runId": run_id,
            "status": run_status,
            "processedUsers": processed,
            "failedUsers": failed,
            "failures": failures,
            "skippedUsers": skipped,
            "plannerSkippedUsers": planner_skipped,
            "emailRemindersSent": email_reminders_sent,
            "emailReminderFailures": email_reminder_failures,
            "pagesProcessed": pages_processed,
            "nextCursor": next_cursor,
            "hasMore": has_more,
            "budgetExhausted": budget_exhausted,
        }
    except asyncio.CancelledError:
        _finish_job_run(
            db, run_id, name, started, status="failed", error="cancelled"
        )
        raise
    except Exception as exc:
        _finish_job_run(
            db, run_id, name, started, status="failed", error=type(exc).__name__
        )
        raise
