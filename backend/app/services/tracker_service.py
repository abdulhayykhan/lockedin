"""Orchestration helpers for Phase 3 Smart Tracker (plans, reminders, notifications)."""

import logging
from datetime import datetime, timezone
from typing import Any, Optional

from google.cloud.firestore_v1.base_query import FieldFilter

from app.agents import planner, reminder
from app.agents.runs import record_run, utc_now
from app.services.vault_store import load_user_courses

logger = logging.getLogger(__name__)


def today_iso() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def list_user_deadlines(db: Any, profile: dict[str, Any]) -> list[dict[str, Any]]:
    """Return all deadlines for sections the user belongs to (tenant-scoped)."""
    uni_id = profile["uniId"]
    from app.agents.section_sync import user_cohorts

    section_ids = set(profile.get("sectionIds") or [])
    cohorts = user_cohorts(profile)
    if not section_ids:
        return []
    snaps = (
        db.collection("deadlines")
        .where(filter=FieldFilter("uniId", "==", uni_id))
        .stream()
    )
    items = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in snaps
        if (s.to_dict() or {}).get("sectionId") in section_ids
        or ((s.to_dict() or {}).get("audienceType") == "whole_section"
            and (s.to_dict() or {}).get("cohortId") in cohorts)
    ]
    items.sort(key=lambda d: d.get("dueAt") or "")
    return items


async def rebuild_plan_for_user(
    db: Any,
    *,
    uid: str,
    profile: dict[str, Any],
    trigger: str = "plan.rebuild",
    notify: bool = True,
) -> dict[str, Any]:
    """Run Planner (+ optional Reminder) for one student and save `plans/{uid}`."""
    uni_id = profile["uniId"]
    courses = load_user_courses(db, profile)
    deadlines = [
        d for d in list_user_deadlines(db, profile) if d.get("status") != "conflict"
    ]
    weak_topics = list(profile.get("weakTopics") or [])
    today = today_iso()

    plan_result = await planner.run(deadlines, courses, weak_topics, today, uid)
    now = utc_now()
    plan_doc = {
        "uid": uid,
        "uniId": uni_id,
        "summary": plan_result.summary,
        "tasks": [t.model_dump() for t in plan_result.tasks],
        "updatedAt": now,
    }
    db.collection("plans").document(uid).set(plan_doc)

    record_run(
        db,
        uid=uid,
        uni_id=uni_id,
        agent="Planner",
        trigger=trigger,
        input_summary=f"{len(deadlines)} deadline(s), {len(courses)} course(s)",
        output_summary=f"Built weekly plan with {len(plan_doc['tasks'])} task(s)",
    )

    created_notifs: list[dict[str, Any]] = []
    if notify and (deadlines or plan_doc["tasks"]):
        try:
            rem_result = await reminder.run(deadlines, plan_doc["tasks"], today, uid)
            for item in rem_result.reminders:
                n_ref = db.collection("notifications").document()
                n_doc = {
                    "id": n_ref.id,
                    "uid": uid,
                    "uniId": uni_id,
                    "title": item.title,
                    "body": item.body,
                    "deadlineId": item.deadlineId,
                    "urgency": item.urgency,
                    "read": False,
                    "createdAt": now,
                }
                n_ref.set(n_doc)
                created_notifs.append(n_doc)
            record_run(
                db,
                uid=uid,
                uni_id=uni_id,
                agent="Reminder",
                trigger=trigger,
                input_summary=f"{len(deadlines)} deadline(s)",
                output_summary=f"Created {len(created_notifs)} reminder(s)",
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Reminder failed for %s: %s", uid, exc)

    return {"plan": plan_doc, "notifications": created_notifs}


async def sync_section_plans_and_reminders(
    db: Any,
    *,
    uni_id: str,
    section: dict[str, Any],
    trigger: str,
) -> int:
    """Update plans and reminders for every member of ``section``."""
    updated = 0
    for member_uid in section.get("members") or []:
        snap = db.collection("users").document(member_uid).get()
        profile = snap.to_dict() if snap.exists else None
        if not profile or profile.get("uniId") != uni_id:
            continue
        try:
            await rebuild_plan_for_user(
                db, uid=member_uid, profile=profile, trigger=trigger, notify=True
            )
            updated += 1
        except Exception as exc:  # noqa: BLE001
            logger.warning("Plan sync failed for %s: %s", member_uid, exc)
    return updated


def create_direct_notification(
    db: Any,
    *,
    uid: str,
    uni_id: str,
    title: str,
    body: str,
    deadline_id: Optional[str] = None,
    urgency: str = "medium",
) -> dict[str, Any]:
    """Write a single notification document."""
    ref = db.collection("notifications").document()
    doc = {
        "id": ref.id,
        "uid": uid,
        "uniId": uni_id,
        "title": title,
        "body": body,
        "deadlineId": deadline_id,
        "urgency": urgency,
        "read": False,
        "createdAt": utc_now(),
    }
    ref.set(doc)
    return doc
