"""Orchestration helpers for Phase 3 Smart Tracker (plans, reminders, notifications)."""

import asyncio
import contextvars
import hashlib
import json
import logging
import re
import threading
from datetime import date, datetime, timezone
from typing import Any, Callable, Optional

from app.services.document_store import FieldFilter

from app.agents import planner, reminder
from app.agents.runs import record_run, utc_now
from app.services import finals_prep, flow_b
from app.services.vault_store import load_user_courses

logger = logging.getLogger(__name__)

# The scheduled jobs allow 60 seconds per student. A slow Planner LLM
# call must time out inside rebuild_plan_for_user so the deterministic
# fallback plan and reminders still land, instead of the whole rebuild
# being cancelled by the job-level timeout (observed 27-29 Dec 2026:
# planner/reminder failedUsers with no plan update at all).
PLANNER_LLM_TIMEOUT_SECONDS = 45.0


def today_iso() -> str:
    return datetime.now(timezone.utc).date().isoformat()


_PLAN_RANGE_RE = re.compile(
    r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|"
    r"Dec(?:ember)?)\s+\d{1,2}\s+(?:to|through|-|–|—)\s+"
    r"(?:(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|"
    r"Dec(?:ember)?)\s+)?\d{1,2}\b",
    re.IGNORECASE,
)
_PLAN_COUNT_RE = re.compile(r"\b\d+\s+items?\b", re.IGNORECASE)
_PLAN_DAY_WORDS = (
    r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|"
    r"eleven|twelve|thirteen|fourteen)"
)
_PLAN_DAY_ADJECTIVE_RE = re.compile(
    rf"\b{_PLAN_DAY_WORDS}-day\b", re.IGNORECASE
)
_PLAN_DAY_PLAN_RE = re.compile(
    rf"\b{_PLAN_DAY_WORDS}\s+days?(?=\s+(?:study\s+|revision\s+)?plan\b)",
    re.IGNORECASE,
)
_PLAN_NEXT_DAYS_RE = re.compile(
    rf"\b(next|coming|following)\s+{_PLAN_DAY_WORDS}\s+days?\b",
    re.IGNORECASE,
)
_PLAN_PREFIX_RE = re.compile(
    r"^(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{1,2}"
    r"(?:\s+to\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{1,2})?"
    r"\s*[•·|]\s*\d+\s+items?\.?\s*",
    re.IGNORECASE,
)


def _task_dates(tasks: list[dict[str, Any]]) -> list[date]:
    dates: list[date] = []
    for task in tasks:
        try:
            dates.append(date.fromisoformat(str(task.get("date") or "")[:10]))
        except ValueError:
            continue
    return sorted(dates)


def _rewrite_plan_day_count(text: str, day_count: int | None) -> str:
    """Keep duration copy aligned with the remaining inclusive range.

    A plan built as Dec 17 to Dec 23 is a 7-day plan. Once Dec 17 is
    past and hidden, the same summary must describe Dec 18 to Dec 23
    as 6 days, not keep the original 7-day label. When no remaining
    range can be derived, remove the stale duration instead.
    """
    if day_count is None:
        text = _PLAN_DAY_ADJECTIVE_RE.sub("", text)
        text = _PLAN_DAY_PLAN_RE.sub("", text)
        text = _PLAN_NEXT_DAYS_RE.sub(r"\1 few days", text)
        return re.sub(r"\s{2,}", " ", text).strip()

    text = _PLAN_DAY_ADJECTIVE_RE.sub(f"{day_count}-day", text)
    text = _PLAN_DAY_PLAN_RE.sub(
        f"{day_count} day" + ("" if day_count == 1 else "s"), text
    )
    text = _PLAN_NEXT_DAYS_RE.sub(
        lambda match: (
            f"{match.group(1)} {day_count} day"
            + ("" if day_count == 1 else "s")
        ),
        text,
    )
    return text


def plan_summary_for_tasks(summary: Any, tasks: list[dict[str, Any]]) -> str:
    """Make a stored plan summary describe the tasks actually being shown.

    The Planner writes the summary when the plan is built, so its date
    range, day count, and item count go stale as days pass and past
    tasks are hidden. Derive all three from the remaining tasks
    instead: a plan built on Dec 17 whose first remaining task is
    Dec 18 must say "Dec 18 to Dec 23" and "6-day", not keep
    advertising the Dec 17 start or the original 7-day window.
    """
    text = str(summary or "").strip()
    dates = _task_dates(tasks)
    if not dates:
        text = _rewrite_plan_day_count(text, None)
        if not tasks:
            text = _PLAN_RANGE_RE.sub("", text)
            text = _PLAN_COUNT_RE.sub("", text)
            text = re.sub(r"\s*[•·|,-]\s*(?=[•·|,.]|$)", "", text)
            text = re.sub(r"\s{2,}", " ", text).strip(" •·|,-")
            return text.lstrip(" .") or "No upcoming plan tasks."
        return text

    start, end = dates[0], dates[-1]
    range_label = (
        f"{start:%b} {start.day}"
        if start == end
        else f"{start:%b} {start.day} to {end:%b} {end.day}"
    )
    count_label = f"{len(tasks)} item" + ("" if len(tasks) == 1 else "s")
    # Idempotent: drop a prefix this function generated on an earlier
    # pass before deriving a fresh one from the current tasks.
    had_prefix = bool(_PLAN_PREFIX_RE.search(text))
    text = _PLAN_PREFIX_RE.sub("", text)
    if _PLAN_RANGE_RE.search(text):
        text = _PLAN_RANGE_RE.sub(range_label, text, count=1)
    elif had_prefix or not text or text == "No plan generated yet.":
        text = f"{range_label} • {count_label}." + (f" {text}" if text and text != "No plan generated yet." else "")
    # A summary with no date range of its own is otherwise left as
    # written; stale range, day-count, and item-count copy is rewritten
    # to match the shown tasks.
    if _PLAN_COUNT_RE.search(text):
        text = _PLAN_COUNT_RE.sub(count_label, text, count=1)
    return _rewrite_plan_day_count(text, (end - start).days + 1)


def list_user_deadlines(db: Any, profile: dict[str, Any]) -> list[dict[str, Any]]:
    """Return all deadlines for sections the user belongs to (tenant-scoped)."""
    uni_id = profile["uniId"]
    from app.agents.section_sync import reconciled_section_ids, user_cohorts

    section_ids = set(reconciled_section_ids(db, profile, profile.get("uid") or ""))
    cohorts = user_cohorts({**profile, "sectionIds": sorted(section_ids)})
    if not section_ids:
        return []
    snap_by_id: dict[str, Any] = {}
    queries = [
        db.collection("deadlines")
        .where(filter=FieldFilter("uniId", "==", uni_id))
        .where(filter=FieldFilter("sectionId", "in", sorted(section_ids)[:30]))
    ]
    if cohorts:
        queries.append(
            db.collection("deadlines")
            .where(filter=FieldFilter("uniId", "==", uni_id))
            .where(filter=FieldFilter("cohortId", "in", sorted(cohorts)[:30]))
        )
    for query in queries:
        for snap in query.limit(300).stream():
            snap_by_id[snap.id] = snap
    items = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in snap_by_id.values()
        if (s.to_dict() or {}).get("sectionId") in section_ids
        or ((s.to_dict() or {}).get("audienceType") == "whole_section"
            and (s.to_dict() or {}).get("cohortId") in cohorts)
    ]
    items.sort(key=lambda d: d.get("dueAt") or "")
    return items


def plan_input_hash(
    deadlines: list[dict[str, Any]],
    group_deadlines: list[dict[str, Any]],
    courses: list[dict[str, Any]],
    weak_topics: list[str],
    today: str,
) -> str:
    """Hash of everything the Planner prompt is built from.

    Includes ``today`` because the plan is a rolling 7-day window: the
    same deadlines tomorrow need a fresh plan, but a same-day rerun
    (cron after a manual rebuild, reminder job after planner job, a
    second section publish) must not spend another LLM call.
    """

    def _deadline(d: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": d.get("id"),
            "courseId": d.get("courseId"),
            "type": d.get("type"),
            "title": d.get("title"),
            "dueAt": d.get("dueAt"),
            "status": d.get("status"),
            "topics": sorted(str(t) for t in (d.get("topics") or [])),
        }

    payload = {
        "today": today,
        "deadlines": sorted(
            (_deadline(d) for d in deadlines), key=lambda d: str(d["id"])
        ),
        "groupDeadlines": sorted(
            (_deadline(d) for d in group_deadlines), key=lambda d: str(d["id"])
        ),
        "courses": sorted(
            (
                {"id": c.get("id"), "code": c.get("code"), "title": c.get("title")}
                for c in courses
            ),
            key=lambda c: str(c["code"] or c["id"]),
        ),
        "weakTopics": sorted(str(t) for t in weak_topics),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def rebuild_plan_for_user(
    db: Any,
    *,
    uid: str,
    profile: dict[str, Any],
    trigger: str = "plan.rebuild",
    notify: bool = True,
    force: bool = False,
    budget_check: Optional[Callable[[], bool]] = None,
) -> dict[str, Any]:
    """Run Planner (+ deterministic reminders) for one student, save `plans/{uid}`.

    Skips the Planner LLM call entirely when the stored plan was built
    from identical inputs today (``inputHash`` match), unless
    ``force``. ``budget_check`` runs only when an LLM call is actually
    needed; returning False keeps the old plan, marked stale, instead
    of spending quota the caller said is unavailable.
    """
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
    input_hash = plan_input_hash(deadlines, group_deadlines, courses, weak_topics, today)

    existing_snap = db.collection("plans").document(uid).get()
    existing_plan = (existing_snap.to_dict() or {}) if existing_snap.exists else None

    planner_skipped = False
    if (
        not force
        and existing_plan is not None
        and existing_plan.get("inputHash") == input_hash
        and "tasks" in existing_plan
    ):
        # Inputs unchanged: the stored plan already reflects them, so a
        # stale flag from a section publish is cleared without an LLM
        # call and the student's done state is untouched.
        plan_doc = existing_plan
        planner_skipped = True
        if plan_doc.get("stale"):
            plan_doc = {**plan_doc, "stale": False, "staleClearedAt": utc_now()}
            db.collection("plans").document(uid).update(
                {"stale": False, "staleClearedAt": plan_doc["staleClearedAt"]}
            )
    elif budget_check is not None and not budget_check():
        plan_doc = existing_plan or {
            "uid": uid,
            "uniId": uni_id,
            "summary": "No plan generated yet.",
            "tasks": [],
        }
        if not plan_doc.get("stale"):
            plan_doc = {**plan_doc, "stale": True, "staleReason": trigger}
            db.collection("plans").document(uid).set(plan_doc, merge=True)
        return {
            "plan": _without_past_tasks(plan_doc),
            "notifications": [],
            "plannerSkipped": True,
            "budgetPaused": True,
            "stale": True,
        }
    else:
        try:
            plan_result = await asyncio.wait_for(
                planner.run(deadlines + group_deadlines, courses, weak_topics, today, uid),
                timeout=PLANNER_LLM_TIMEOUT_SECONDS,
            )
            plan_summary = plan_result.summary
            tasks = [t.model_dump() for t in plan_result.tasks]
        except Exception:  # noqa: BLE001 - a provider outage must not kill reminders
            # Observed 2026-12-20: one student's Planner LLM call failed
            # in both the planner and reminder jobs, so he got no plan
            # update and no reminders at all. Fall back to a simple
            # deterministic rotation over his courses and deadlines;
            # the next successful run replaces it.
            logger.exception("Planner failed for %s; using deterministic fallback plan", uid)
            from datetime import date as _date, timedelta as _td
            start = _date.fromisoformat(today)
            tasks = []
            for index, course in enumerate(courses[:7]):
                tasks.append({
                    "id": f"fallback-{index + 1}",
                    "date": (start + _td(days=index % 7)).isoformat(),
                    "title": f"Review {course.get('title') or course.get('code') or 'course material'}",
                    "courseId": course.get("code"),
                    "deadlineId": None,
                    "durationMins": 60,
                    "priority": "medium",
                    "done": False,
                })
            for deadline in (deadlines + group_deadlines)[:7]:
                due = str(deadline.get("dueAt") or today)[:10]
                tasks.append({
                    "id": f"fallback-deadline-{deadline.get('id')}",
                    "date": due if due >= today else today,
                    "title": f"Prepare for {deadline.get('title') or 'deadline'}",
                    "courseId": deadline.get("courseId"),
                    "deadlineId": deadline.get("id"),
                    "durationMins": 60,
                    "priority": "high",
                    "done": False,
                })
            plan_summary = "Your weekly study plan."
        now = utc_now()
        # Preserve done state across rebuilds: a plan refresh must never
        # resurrect work the student already finished.
        existing_tasks = (existing_plan or {}).get("tasks") or []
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
                due_date = _date.fromisoformat(due_day)
            except ValueError:
                # An unparseable due date still belongs in the plan
                # rather than silently dropping the group task.
                due_date = None
            if due_date is not None and due_date > _date.fromisoformat(today) + _td(days=7):
                continue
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
            "summary": plan_summary_for_tasks(plan_summary, tasks),
            "tasks": tasks,
            "clashWarnings": flow_b.clash_warnings(deadlines + group_deadlines),
            "inputHash": input_hash,
            "stale": False,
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
    if notify and (deadlines or group_tasks or plan_doc.get("tasks")):
        try:
            # Deterministic reminders: no LLM, deduped per student,
            # deadline and day so publish, cron and lazy rebuild on the
            # same day cannot stack copies of the same reminder.
            rem_result = await reminder.run(
                deadlines + group_deadlines, plan_doc.get("tasks") or [], today, uid
            )
            for item in rem_result.reminders:
                doc = create_direct_notification(
                    db,
                    uid=uid,
                    uni_id=uni_id,
                    title=item.title,
                    body=item.body,
                    deadline_id=item.deadlineId,
                    urgency=item.urgency,
                    kind="deadline_reminder",
                    dedupe_key=f"reminder:{today}:{item.deadlineId or item.title}",
                )
                if not doc.get("skipped"):
                    created_notifs.append(doc)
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

    return {
        "plan": _without_past_tasks(plan_doc),
        "notifications": created_notifs,
        "plannerSkipped": planner_skipped,
        "stale": bool(plan_doc.get("stale")),
    }


def mark_plan_stale(db: Any, *, uid: str, uni_id: str, trigger: str) -> None:
    """Flag ``plans/{uid}`` stale so the next plan fetch rebuilds it lazily."""
    ref = db.collection("plans").document(uid)
    now = utc_now()
    if ref.get().exists:
        ref.update({"stale": True, "staleSince": now, "staleReason": trigger})
    else:
        ref.set(
            {
                "uid": uid,
                "uniId": uni_id,
                "summary": "No plan generated yet.",
                "tasks": [],
                "stale": True,
                "staleSince": now,
                "staleReason": trigger,
                "updatedAt": now,
            }
        )


# Cap on members marked stale inline per section event. Writes are
# cheap (no LLM), but one request must not fan out unbounded; members
# past the cap are picked up by the daily planner job, whose input
# hash includes the new deadline.
MAX_INLINE_SYNC_MEMBERS = 200


async def sync_section_plans_and_reminders(
    db: Any,
    *,
    uni_id: str,
    section: dict[str, Any],
    trigger: str,
    deadlines: Optional[list[dict[str, Any]]] = None,
    send_reminders: bool = True,
) -> int:
    """Mark member plans stale and notify inline; never rebuild with LLM here.

    A CR publish, a deadline confirmation or a conflict resolution used
    to rebuild every member's plan sequentially inside the request,
    one LLM call per student, so a large section timed the CR out and
    burned shared quota for students who might not open the app for
    days. Now each member's plan is flagged stale and deterministic
    reminder notifications land immediately; the plan itself rebuilds
    lazily on that student's next dashboard or plan fetch (see
    ``ensure_fresh_plan``) or in the daily planner job.
    """
    today = today_iso()
    members = list(dict.fromkeys(section.get("members") or []))
    if len(members) > MAX_INLINE_SYNC_MEMBERS:
        logger.warning(
            "Section sync capped at %d of %d members for trigger %s; "
            "the daily planner job covers the rest",
            MAX_INLINE_SYNC_MEMBERS,
            len(members),
            trigger,
        )
        members = members[:MAX_INLINE_SYNC_MEMBERS]
    reminder_items = (
        reminder.build_reminders(deadlines, [], today).reminders
        if send_reminders and deadlines
        else []
    )
    marked = 0
    for member_uid in members:
        snap = db.collection("users").document(member_uid).get()
        profile = snap.to_dict() if snap.exists else None
        if not profile or profile.get("uniId") != uni_id or profile.get("deleted"):
            continue
        if finals_prep.automatic_sections_paused(profile):
            continue
        if member_uid in (section.get("archivedMemberUids") or []):
            continue
        try:
            mark_plan_stale(db, uid=member_uid, uni_id=uni_id, trigger=trigger)
            if reminder_items:
                for item in reminder_items:
                    create_direct_notification(
                        db,
                        uid=member_uid,
                        uni_id=uni_id,
                        title=item.title,
                        body=item.body,
                        deadline_id=item.deadlineId,
                        urgency=item.urgency,
                        kind="deadline_reminder",
                        dedupe_key=f"reminder:{today}:{item.deadlineId or item.title}",
                    )
            elif send_reminders:
                create_direct_notification(
                    db,
                    uid=member_uid,
                    uni_id=uni_id,
                    title="Section deadlines updated",
                    body=(
                        "New deadline information was shared with your section. "
                        "Your study plan refreshes next time you open lockedin."
                    ),
                    urgency="medium",
                    kind="plan_stale",
                    dedupe_key=(
                        f"plan-stale:{trigger}:{section.get('id') or ''}:{today}"
                    ),
                )
            marked += 1
        except Exception as exc:  # noqa: BLE001 - one member must not stop the rest
            logger.warning("Plan stale-mark failed for %s: %s", member_uid, exc)
    return marked


# One small lock per student seen by this instance, so concurrent
# fetches for the same student cannot start duplicate synchronous
# rebuilds. A context variable, not a thread local, guards recursion:
# concurrent requests share an event loop thread but not a context.
_lazy_locks_guard = threading.Lock()
_lazy_locks: dict[str, threading.Lock] = {}
_lazy_active: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "lazy_plan_rebuild_active", default=False
)


def _lazy_lock_for(uid: str) -> threading.Lock:
    with _lazy_locks_guard:
        return _lazy_locks.setdefault(uid, threading.Lock())


def _charge_lazy_budget(db: Any, uid: str) -> bool:
    """Charge the student's AI budget for a lazy Planner call, if any is left."""
    from app.config import get_settings
    from app.rate_limit import check_rate_limit

    settings = get_settings()
    bucket = uid
    limit = settings.llm_rate_limit_requests
    try:
        from app.services import byok

        if byok.has_connected_key(db, uid):
            bucket = f"byok:{uid}"
            limit = settings.byok_rate_limit_requests
    except Exception:  # noqa: BLE001 - fall back to the platform bucket
        logger.warning(
            "BYOK check failed for a lazy plan rebuild; "
            "charging the platform AI budget instead",
            exc_info=True,
        )
    return (
        check_rate_limit(bucket, limit, settings.llm_rate_limit_window_seconds)
        is None
    )


def _without_past_tasks(plan: dict[str, Any]) -> dict[str, Any]:
    """Hide yesterday's tasks; a stored plan must not present the past as upcoming.

    The summary is rewritten for the remaining tasks too, so its date
    range starts at the first task still shown rather than the day
    the plan was originally built.
    """
    today = today_iso()
    tasks = [t for t in (plan.get("tasks") or []) if str(t.get("date") or today)[:10] >= today]
    return {
        **plan,
        "tasks": tasks,
        "summary": plan_summary_for_tasks(plan.get("summary"), tasks),
    }


async def ensure_fresh_plan(
    db: Any,
    *,
    uid: str,
    profile: dict[str, Any],
    trigger: str = "plan.lazy_rebuild",
) -> dict[str, Any]:
    """Return the student's plan, lazily rebuilding it first if stale.

    The rebuild runs synchronously inside this fetch, bounded by
    ``lazy_plan_rebuild_timeout_seconds``. It never continues in a
    background thread after the response: a serverless instance may
    freeze as soon as the response is sent, which would strand the
    rebuild half done. On timeout the rebuild is cancelled, the stale
    plan is returned, and the plan stays marked stale so the next
    fetch, or the daily planner job, retries it. A per-student lock
    stops concurrent fetches on this instance starting duplicate
    rebuilds; a fetch that finds one already running returns the
    stale plan and retries on its next fetch. A context variable
    stops a rebuild recursing into itself.
    """
    snap = db.collection("plans").document(uid).get()
    plan = (snap.to_dict() or {}) if snap.exists else None
    if plan is None:
        return {"uid": uid, "summary": "No plan generated yet.", "tasks": []}
    if finals_prep.automatic_sections_paused(profile):
        return _without_past_tasks(plan)
    if not plan.get("stale") or _lazy_active.get():
        return _without_past_tasks(plan)

    from app.config import get_settings

    timeout = max(0.0, get_settings().lazy_plan_rebuild_timeout_seconds)
    if not timeout:
        return _without_past_tasks(plan)
    lock = _lazy_lock_for(uid)
    if not lock.acquire(blocking=False):
        logger.info(
            "Lazy plan rebuild already running for one student; "
            "returning the stale plan for this fetch"
        )
        return _without_past_tasks(plan)
    token = _lazy_active.set(True)
    try:
        # Re-read under the lock: another instance may have rebuilt
        # the plan since the first read above.
        snap = db.collection("plans").document(uid).get()
        current = (snap.to_dict() or plan) if snap.exists else plan
        if not current.get("stale"):
            return _without_past_tasks(current)
        try:
            result = await asyncio.wait_for(
                rebuild_plan_for_user(
                    db,
                    uid=uid,
                    profile=profile,
                    trigger=trigger,
                    notify=True,
                    budget_check=lambda: _charge_lazy_budget(db, uid),
                ),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            logger.warning(
                "Lazy plan rebuild timed out after %.1fs; returning the "
                "stale plan, which stays stale for the next fetch or "
                "the daily planner job to retry",
                timeout,
            )
            return _without_past_tasks(current)
        except Exception:  # noqa: BLE001 - stale plan stays; next fetch retries
            logger.exception(
                "Lazy plan rebuild failed; returning the stale plan, "
                "which stays stale for the next fetch to retry"
            )
            return _without_past_tasks(current)
        return result["plan"]
    finally:
        _lazy_active.reset(token)
        lock.release()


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

    if finals_prep.automatic_sections_paused(profile):
        return {"sent": False, "reason": "finals_pause", "deadlineIds": []}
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

    # Global daily email circuit breaker: a tripped breaker releases
    # the markers so tomorrow's run retries, instead of silently
    # dropping the digest or burning SMTP quota past the limit.
    from app.config import get_settings

    budget_settings = settings if settings is not None else get_settings()
    budget_day = email_auth.reserve_global_email(db, budget_settings)
    if budget_day is None:
        for deadline in fresh:
            db.collection(EMAIL_REMINDER_MARKERS).document(
                _email_marker_id(uid, deadline)
            ).delete()
        logger.error(
            "Deadline reminder email paused by the global daily email "
            "circuit breaker for one user"
        )
        return {"sent": False, "reason": "email_budget_exhausted", "deadlineIds": []}

    send = mailer or email_auth.send_deadline_reminder_email
    try:
        await send(settings, recipient, profile.get("name") or "", fresh)
    except Exception:
        email_auth.release_global_email(db, budget_settings, budget_day)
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
