"""Orchestration helpers for Phase 3 Smart Tracker (plans, reminders, notifications)."""

import logging
from datetime import datetime, timezone
from typing import Any, Optional

from google.cloud.firestore_v1.base_query import FieldFilter

from app.agents import planner, reminder
from app.agents.runs import record_run, utc_now
from app.services import flow_b
from app.services.vault_store import load_user_courses

logger = logging.getLogger(__name__)


def today_iso() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def list_user_deadlines(db: Any, profile: dict[str, Any]) -> list[dict[str, Any]]:
    """Return all deadlines for sections the user belongs to (tenant-scoped)."""
    uni_id = profile["uniId"]
    from app.agents.section_sync import reconciled_section_ids, user_cohorts

    section_ids = set(reconciled_section_ids(db, profile, profile.get("uid") or ""))
    cohorts = user_cohorts({**profile, "sectionIds": sorted(section_ids)})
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
        d for d in list_user_deadlines(db, profile) if d.get("status") not in ("conflict", "superseded")
    ]
    # Group work the student owns belongs in the personal plan too, not only
    # inside the group workspace.
    group_tasks = flow_b.list_user_group_tasks(db, uid=uid, uni_id=uni_id)
    group_deadlines = [
        {
            "id": f"group:{t['groupId']}:{t['id']}",
            "courseId": t.get("courseId"),
            "type": "assignment",
            "title": f"Group ({t.get('groupName') or 'project'}): {t.get('title')}",
            "dueAt": t.get("dueAt"),
            "status": "confirmed",
            "source": "group",
        }
        for t in group_tasks if t.get("dueAt")
    ]
    weak_topics = list(profile.get("weakTopics") or [])
    today = today_iso()

    plan_result = await planner.run(deadlines + group_deadlines, courses, weak_topics, today, uid)
    now = utc_now()
    tasks = [t.model_dump() for t in plan_result.tasks]
    # Preserve done state across rebuilds: a plan refresh must never
    # resurrect work the student already finished.
    existing_snap = db.collection("plans").document(uid).get()
    existing_tasks = (
        (existing_snap.to_dict() or {}).get("tasks") or [] if existing_snap.exists else []
    )
    done_ids = {t.get("id") for t in existing_tasks if t.get("done")}
    done_deadlines = {
        t.get("deadlineId") for t in existing_tasks if t.get("done") and t.get("deadlineId")
    }
    done_titles = {
        str(t.get("title") or "").strip().lower() for t in existing_tasks if t.get("done")
    }
    for task in tasks:
        if (
            task.get("id") in done_ids
            or (task.get("deadlineId") and task["deadlineId"] in done_deadlines)
            or str(task.get("title") or "").strip().lower() in done_titles
        ):
            task["done"] = True
    planned_ids = {t.get("deadlineId") for t in tasks}
    for t in group_tasks:
        marker = f"group:{t['groupId']}:{t['id']}"
        if marker in planned_ids:
            continue
        due_day = str(t.get("dueAt") or today)[:10]
        # The weekly plan only carries group work due this week or overdue;
        # later group deadlines still reach the Planner as context above.
        from datetime import date as _date, timedelta as _td
        try:
            if _date.fromisoformat(due_day) > _date.fromisoformat(today) + _td(days=7):
                continue
        except ValueError:
            pass
        tasks.append(
            {
                "id": marker,
                "date": max(due_day, today) if due_day >= today else today,
                "title": f"Group ({t.get('groupName') or 'project'}): {t.get('title')}",
                "courseId": t.get("courseId"),
                "deadlineId": marker,
                "durationMins": min(240, max(15, int((t.get("estimatedHours") or 1) * 60))),
                "priority": "high" if due_day <= today else "medium",
                "done": marker in done_ids or marker in done_deadlines,
                "source": "group",
                "groupId": t["groupId"],
                "groupTaskId": t["id"],
                "dueAt": t.get("dueAt"),
            }
        )
    plan_doc = {
        "uid": uid,
        "uniId": uni_id,
        "summary": plan_result.summary,
        "tasks": tasks,
        "clashWarnings": flow_b.clash_warnings(deadlines + group_deadlines),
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
    if notify and (deadlines or group_tasks or plan_doc["tasks"]):
        try:
            rem_result = await reminder.run(deadlines + group_deadlines, plan_doc["tasks"], today, uid)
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
                    "category": "deadlines",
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
            created_notifs.extend(
                _group_task_reminders(db, uid=uid, uni_id=uni_id, group_tasks=group_tasks, today=today)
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
    """Update plans and reminders for every member of ``section``.

    Quota guard: each rebuild spends shared LLM quota, so the fan-out is
    capped, deduplicated, skips archived/deleted members, and charges
    each member's own AI budget (a member over budget keeps their old
    plan instead of burning platform quota on someone else's publish).
    """
    from app.config import get_settings
    from app.rate_limit import check_rate_limit

    settings = get_settings()
    updated = 0
    members = list(dict.fromkeys(section.get("members") or []))[:60]
    for member_uid in members:
        snap = db.collection("users").document(member_uid).get()
        profile = snap.to_dict() if snap.exists else None
        if not profile or profile.get("uniId") != uni_id or profile.get("deleted"):
            continue
        if member_uid in (section.get("archivedMemberUids") or []):
            continue
        if check_rate_limit(
            member_uid,
            settings.llm_rate_limit_requests,
            settings.llm_rate_limit_window_seconds,
        ) is not None:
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
    kind: Optional[str] = None,
    category: str = "deadlines",
    dedupe_key: Optional[str] = None,
) -> dict[str, Any]:
    """Write a notification honoring per-category consent, and queue push.

    In-app delivery follows the student's preference center (default on).
    Moderation notices always land in-app. Push is queued only with
    per-category consent, a subscribed device, and quiet-hours rules.
    """
    from app.services import safety

    snap = db.collection("users").document(uid).get()
    profile = snap.to_dict() if snap.exists else None
    if category != "moderation" and not safety.channel_allowed(
        profile, category, "inApp", respect_quiet=False
    ):
        return {"skipped": True, "reason": "in_app_opted_out", "category": category}
    if dedupe_key:
        import hashlib

        ref = db.collection("notifications").document(
            hashlib.sha256(f"{uid}:{dedupe_key}".encode("utf-8")).hexdigest()
        )
        if ref.get().exists:
            return {"skipped": True, "reason": "duplicate", "category": category}
    else:
        ref = db.collection("notifications").document()
    doc = {
        "id": ref.id,
        "uid": uid,
        "uniId": uni_id,
        "title": title,
        "body": body,
        "deadlineId": deadline_id,
        "urgency": urgency,
        "category": category,
        "read": False,
        "createdAt": utc_now(),
    }
    if kind:
        doc["kind"] = kind
    ref.set(doc)
    try:
        safety.queue_push(
            db, uid=uid, uni_id=uni_id, category=category, title=title, body=body
        )
    except Exception:  # noqa: BLE001 - push must never break in-app delivery
        logger.warning("Push queue failed for %s", uid)
    return doc


EMAIL_REMINDER_MARKERS = "emailReminderMarkers"
EMAIL_REMINDER_WINDOW_DAYS = 3


def _email_marker_id(uid: str, deadline: dict[str, Any]) -> str:
    import hashlib

    due_day = str(deadline.get("dueAt") or "")[:10]
    return hashlib.sha256(f"{uid}:{deadline.get('id')}:{due_day}".encode("utf-8")).hexdigest()


async def send_email_deadline_reminders(
    db: Any,
    *,
    uid: str,
    profile: dict[str, Any],
    settings: Any,
    mailer: Any = None,
    today: Optional[str] = None,
) -> dict[str, Any]:
    """Email one digest of confirmed deadlines due soon, opt-in students only.

    Default is off: nothing is sent unless ``emailDeadlineReminders`` is
    exactly True on the profile. Each deadline is emailed at most once per
    due date; the dedupe marker is written only after a successful send, so
    a failed delivery is retried by the next scheduled run instead of being
    silently dropped. ``mailer`` is injectable for tests.
    """
    from datetime import date, timedelta

    if profile.get("emailDeadlineReminders") is not True:
        return {"sent": False, "reason": "not_opted_in", "deadlineIds": []}
    from app.services import safety as _safety

    prefs = _safety.default_notification_preferences(profile)
    # The preference center can only narrow the long-standing opt-in:
    # an explicit email-off or quiet hours pause the digest.
    stored = (profile.get("notificationPreferences") or {}).get("categories") or {}
    if (stored.get("deadlines") or {}).get("email") is False:
        return {"sent": False, "reason": "preference_center_off", "deadlineIds": []}
    if _safety.in_quiet_hours(prefs):
        return {"sent": False, "reason": "quiet_hours", "deadlineIds": []}
    recipient = str(profile.get("email") or "").strip()
    if not recipient:
        return {"sent": False, "reason": "no_email", "deadlineIds": []}

    from app.services import email_auth

    if mailer is None and not email_auth.smtp_is_configured(settings):
        return {"sent": False, "reason": "smtp_not_configured", "deadlineIds": []}

    start = date.fromisoformat(today or today_iso())
    end = start + timedelta(days=EMAIL_REMINDER_WINDOW_DAYS)
    due_soon = []
    for deadline in list_user_deadlines(db, profile):
        if deadline.get("status") != "confirmed":
            continue
        try:
            due_day = date.fromisoformat(str(deadline.get("dueAt") or "")[:10])
        except ValueError:
            continue
        if start <= due_day <= end:
            due_soon.append(deadline)

    # Claim markers BEFORE sending (transaction per marker), so two
    # scheduler runs cannot email the same digest twice. A failed send
    # releases its claims so the next run retries.
    from app.services.firestore_txn import run_transaction

    fresh = []
    for deadline in due_soon:
        marker_ref = db.collection(EMAIL_REMINDER_MARKERS).document(
            _email_marker_id(uid, deadline)
        )

        def _claim(txn: Any, ref: Any = marker_ref, deadline: dict[str, Any] = deadline) -> bool:
            snap = txn.get(ref)
            if snap.exists:
                data = snap.to_dict() or {}
                if data.get("status") == "sending":
                    claimed_raw = str(data.get("claimedAt") or "")
                    try:
                        from datetime import datetime as _dt, timezone as _tz, timedelta as _td

                        claimed = _dt.fromisoformat(claimed_raw)
                    except ValueError:
                        claimed = None
                    if claimed is not None and claimed > _dt.now(_tz.utc) - _td(minutes=15):
                        return False
                else:
                    return False
            txn.set(
                ref,
                {
                    "uid": uid,
                    "uniId": profile.get("uniId"),
                    "deadlineId": deadline.get("id"),
                    "dueAt": deadline.get("dueAt"),
                    "status": "sending",
                    "claimedAt": utc_now(),
                },
            )
            return True

        if run_transaction(db, _claim):
            fresh.append(deadline)
    if not fresh:
        return {"sent": False, "reason": "nothing_new", "deadlineIds": []}

    send = mailer or email_auth.send_deadline_reminder_email
    try:
        await send(settings, recipient, profile.get("name") or "", fresh)
    except Exception:
        for deadline in fresh:
            db.collection(EMAIL_REMINDER_MARKERS).document(
                _email_marker_id(uid, deadline)
            ).delete()
        raise

    now = utc_now()
    for deadline in fresh:
        db.collection(EMAIL_REMINDER_MARKERS).document(_email_marker_id(uid, deadline)).update(
            {"status": "sent", "sentAt": now}
        )
    return {"sent": True, "reason": "sent", "deadlineIds": [d["id"] for d in fresh]}


def _group_task_reminders(db: Any, *, uid: str, uni_id: str,
                          group_tasks: list[dict[str, Any]], today: str) -> list[dict[str, Any]]:
    """One in-app reminder per group task due within 3 days, deduped by due date."""
    from datetime import date, timedelta

    try:
        start = date.fromisoformat(today)
    except ValueError:
        return []
    existing = {
        (n.get("groupTaskId"), str(n.get("dueAt") or "")[:10])
        for n in (
            s.to_dict() or {}
            for s in db.collection("notifications")
            .where(filter=FieldFilter("uid", "==", uid))
            .stream()
        )
        if n.get("groupTaskId")
    }
    created = []
    for task in group_tasks:
        due_day = str(task.get("dueAt") or "")[:10]
        try:
            due = date.fromisoformat(due_day)
        except ValueError:
            continue
        if not (start - timedelta(days=1) <= due <= start + timedelta(days=3)):
            continue
        if (task["id"], due_day) in existing:
            continue
        ref = db.collection("notifications").document()
        doc = {
            "id": ref.id,
            "uid": uid,
            "uniId": uni_id,
            "title": f"Group task due {due_day}: {task.get('title')}",
            "body": f"Your part of {task.get('groupName') or 'the group project'} is due {due_day}.",
            "deadlineId": None,
            "groupId": task["groupId"],
            "groupTaskId": task["id"],
            "dueAt": task.get("dueAt"),
            "urgency": "high" if due <= start + timedelta(days=1) else "medium",
            "read": False,
            "createdAt": utc_now(),
        }
        ref.set(doc)
        created.append(doc)
    return created
