"""Deterministic helpers for USER-FLOWS chunk B.

Everything here is computed from records the student already owns or belongs
to. Nothing invents academic data: attendance and GPA guidance uses manual
inputs only, and clash warnings only name deadlines that already exist.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any, Optional
from urllib.parse import quote

from google.cloud.firestore_v1.base_query import FieldFilter

EXAM_TYPES = ("midterm", "final")
TYPE_WEIGHT = {"final": 5, "midterm": 4, "presentation": 3, "assignment": 2,
               "lab": 2, "quiz": 1, "other": 1}

NO_CR_GUIDANCE = (
    "No approved CR yet for this section, so nobody can publish confirmed "
    "dates or resolve disagreements. A classmate in this cohort can claim "
    "the CR role; the claim needs 3 classmate approvals or an admin "
    "approval, and the claimant cannot approve their own claim. Until then, "
    "dates can still be proposed and confirmed by 3 classmates."
)


def _day(value: Any) -> Optional[date]:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


# ------------------------------------------------------------------ conflicts

def competing_deadlines(deadlines: list[dict[str, Any]], target: dict[str, Any]) -> list[dict[str, Any]]:
    """All live deadlines competing with ``target`` (itself included)."""
    ids = {target.get("id"), target.get("conflictWith")}
    group = []
    for d in deadlines:
        if d.get("status") == "superseded":
            continue
        linked = d.get("id") in ids or d.get("conflictWith") in ids
        same_slot = (
            d.get("sectionId") == target.get("sectionId")
            and d.get("courseId") == target.get("courseId")
            and d.get("type") == target.get("type")
            and (str(d.get("title") or "").strip().lower()
                 == str(target.get("title") or "").strip().lower()
                 or target.get("type") in EXAM_TYPES)
        )
        if linked or (same_slot and d.get("status") in ("conflict", "confirmed", "unconfirmed")):
            if d not in group:
                group.append(d)
    return sorted(group, key=lambda d: str(d.get("dueAt") or ""))


def conflict_queue(
    deadlines: list[dict[str, Any]],
    *,
    names: dict[str, str],
    can_resolve: dict[str, bool],
    cr_names: dict[str, Optional[str]],
) -> list[dict[str, Any]]:
    """Group conflict deadlines into one queue card per disputed assessment.

    ``can_resolve`` / ``cr_names`` are keyed by audience key: the section id,
    or ``whole:<cohortId>`` for whole-section deadlines. Proposer names are
    only ever resolved for members of the same section (the caller scopes
    ``names``); unknown proposers stay anonymous as "A classmate".
    """
    seen: set[str] = set()
    queue: list[dict[str, Any]] = []
    for d in deadlines:
        if d.get("status") != "conflict" or d.get("id") in seen:
            continue
        group = competing_deadlines(deadlines, d)
        for member in group:
            seen.add(member.get("id"))
        audience_key = (
            f"whole:{d.get('cohortId')}"
            if d.get("audienceType") == "whole_section"
            else d.get("sectionId")
        )
        options = [
            {
                "deadlineId": o.get("id"),
                "title": o.get("title"),
                "dueAt": o.get("dueAt"),
                "status": o.get("status"),
                "source": o.get("source"),
                "proposerName": names.get(o.get("createdBy") or "", "A classmate"),
                "confirmations": len(o.get("confirmations") or []),
                "confirmedByCr": bool(o.get("confirmedByCr")),
            }
            for o in group
        ]
        queue.append(
            {
                "id": d.get("id"),
                "title": d.get("title"),
                "type": d.get("type"),
                "courseId": d.get("courseId"),
                "sectionId": d.get("sectionId"),
                "audienceType": d.get("audienceType") or "course_section",
                "cohortId": d.get("cohortId"),
                "options": options,
                "canResolve": bool(can_resolve.get(audience_key)),
                "crName": cr_names.get(audience_key),
                "hasCr": cr_names.get(audience_key) is not None,
                "noCrGuidance": None if cr_names.get(audience_key) else NO_CR_GUIDANCE,
            }
        )
    queue.sort(key=lambda q: min((str(o["dueAt"] or "") for o in q["options"]), default=""))
    return queue


# ------------------------------------------------------------------ clashes

def clash_warnings(deadlines: list[dict[str, Any]], today: Optional[date] = None) -> list[dict[str, Any]]:
    """Crowded-day warnings naming what to start early.

    A clash is 3+ live deadlines inside any 48-hour window, or 2+ on one day
    when at least one is an exam. Conflict and superseded deadlines are left
    out because nobody should plan around a disputed date.
    """
    today = today or date.today()
    live = []
    for d in deadlines:
        if d.get("status") in ("conflict", "superseded"):
            continue
        due = _day(d.get("dueAt"))
        if due is None or due < today:
            continue
        live.append((due, d))
    live.sort(key=lambda pair: (pair[0], str(pair[1].get("dueAt") or "")))

    warnings: list[dict[str, Any]] = []
    covered: set[str] = set()
    for start, _ in live:
        window = [(due, d) for due, d in live if start <= due <= start + timedelta(days=1)]
        same_day = [(due, d) for due, d in window if due == start]
        crowded = len(window) >= 3 or (
            len(same_day) >= 2 and any(d.get("type") in EXAM_TYPES for _, d in same_day)
        )
        if not crowded:
            continue
        members = window if len(window) >= 3 else same_day
        ids = [d.get("id") for _, d in members]
        if any(i in covered for i in ids):
            continue
        covered.update(ids)
        # Start early with the heaviest item; ties go to the earliest due.
        start_early = max(
            members,
            key=lambda pair: (TYPE_WEIGHT.get(pair[1].get("type"), 1), -pair[0].toordinal()),
        )[1]
        titles = ", ".join(
            f"{d.get('courseId') or ''} {d.get('title') or 'Deadline'}".strip()
            for _, d in members
        )
        warnings.append(
            {
                "date": start.isoformat(),
                "deadlineIds": ids,
                "count": len(members),
                "titles": [d.get("title") for _, d in members],
                "startEarly": {
                    "deadlineId": start_early.get("id"),
                    "title": start_early.get("title"),
                    "courseId": start_early.get("courseId"),
                    "dueAt": start_early.get("dueAt"),
                    "startBy": (start - timedelta(days=3)).isoformat(),
                },
                "message": (
                    f"Crowded days ahead: {titles} land together around "
                    f"{start.isoformat()}. Start {start_early.get('title')} "
                    f"({start_early.get('courseId') or 'course'}) early, by "
                    f"{(start - timedelta(days=3)).isoformat()}, so the rest "
                    "does not pile up."
                ),
            }
        )
    return warnings


# ------------------------------------------------------------------ weak topics

def weak_topics_by_course(attempts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per-course weak topics from the student's own quiz attempts.

    A topic clears when a later attempt in the same course answers it
    correctly, so the panel reflects what is still weak, not history.
    """
    ordered = sorted(attempts, key=lambda a: str(a.get("createdAt") or ""))
    per_course: dict[str, dict[str, dict[str, Any]]] = {}
    for attempt in ordered:
        course_id = attempt.get("courseId") or "General"
        topics = per_course.setdefault(course_id, {})
        for entry in attempt.get("breakdown") or []:
            topic = entry.get("topic") or "General"
            record = topics.setdefault(
                topic, {"topic": topic, "misses": 0, "lastSeenAt": None, "cleared": False}
            )
            record["lastSeenAt"] = attempt.get("createdAt")
            if entry.get("correct"):
                record["cleared"] = True
            else:
                record["misses"] += 1
                record["cleared"] = False
        # Older attempts may only carry weakTopics, without a breakdown.
        if not attempt.get("breakdown"):
            for topic in attempt.get("weakTopics") or []:
                record = topics.setdefault(
                    topic, {"topic": topic, "misses": 0, "lastSeenAt": None, "cleared": False}
                )
                record["misses"] += 1
                record["cleared"] = False
                record["lastSeenAt"] = attempt.get("createdAt")

    out = []
    for course_id in sorted(per_course):
        weak = [r for r in per_course[course_id].values() if not r["cleared"] and r["misses"]]
        if not weak:
            continue
        weak.sort(key=lambda r: (-r["misses"], r["topic"]))
        for record in weak:
            record["requizHref"] = (
                f"study.html?course={quote(course_id)}&topic={quote(record['topic'])}&action=quiz"
            )
            record["planHref"] = "calendar.html#plan"
        out.append({"courseId": course_id, "topics": weak})
    return out


# ------------------------------------------------------------------ guidance

GUIDANCE_SOURCE_NOTE = (
    "Based only on numbers you typed in here. lockedin does not read your "
    "university attendance or grade records, so if these inputs are wrong "
    "or out of date, the guidance is too. Nothing here is official."
)


def academic_guidance(manual: Optional[dict[str, Any]]) -> dict[str, Any]:
    """Attendance and GPA guidance from manual inputs only. No fake data."""
    manual = manual or {}
    attendance = []
    for row in manual.get("attendance") or []:
        attended = int(row.get("attended") or 0)
        total = int(row.get("total") or 0)
        target = float(row.get("targetPct") or 75)
        if total <= 0:
            continue
        pct = round(attended / total * 100, 1)
        # Extra classes that can be missed while staying at/above target.
        can_miss = max(0, math.floor(attended / (target / 100)) - total) if target > 0 else 0
        # Consecutive classes that must be attended to reach the target.
        need = 0
        if pct < target and target < 100:
            need = max(0, math.ceil((target / 100 * total - attended) / (1 - target / 100)))
        attendance.append(
            {
                "courseId": row.get("courseId"),
                "attended": attended,
                "total": total,
                "targetPct": target,
                "pct": pct,
                "canMiss": can_miss,
                "mustAttendNext": need,
                "message": (
                    f"{row.get('courseId')}: {attended} of {total} classes "
                    f"({pct}%), target {target:g}%. "
                    + (f"You can miss {can_miss} more and stay at target."
                       if pct >= target
                       else f"Attend the next {need} in a row to reach target.")
                ),
            }
        )

    gpa_out = None
    gpa = manual.get("gpa") or {}
    if gpa.get("current") is not None and gpa.get("target") is not None:
        current = float(gpa["current"])
        target = float(gpa["target"])
        done = float(gpa.get("creditsDone") or 0)
        nxt = float(gpa.get("creditsNext") or 0)
        if nxt > 0:
            needed = round((target * (done + nxt) - current * done) / nxt, 2)
            gpa_out = {
                "current": current,
                "target": target,
                "creditsDone": done,
                "creditsNext": nxt,
                "neededNextTerm": needed,
                "reachable": needed <= 4.0,
                "message": (
                    f"To move from {current:g} to {target:g} over the next "
                    f"{nxt:g} credits, you need about {needed:g} next term."
                    + ("" if needed <= 4.0 else
                       " That is above 4.0, so this target needs more than one term.")
                ),
            }
    return {
        "attendance": attendance,
        "gpa": gpa_out,
        "hasData": bool(attendance or gpa_out),
        "sourceNote": GUIDANCE_SOURCE_NOTE,
        "manual": manual,
    }


# ------------------------------------------------------------------ activity

def run_action_type(trigger: str) -> str:
    """Coarse action type for Activity filters, from the run trigger."""
    head = (trigger or "").split(".")[0]
    return {
        "vault": "Vault filing",
        "tracker": "Deadlines",
        "section": "Deadlines",
        "deadline": "Deadlines",
        "plan": "Study plan",
        "scheduler": "Study plan",
        "study": "Study",
        "group": "Groups",
        "organizer": "Vault filing",
        "social": "Profile and social",
    }.get(head, "Other")


def run_deep_link(run: dict[str, Any]) -> dict[str, str]:
    trigger = run.get("trigger") or ""
    item_id = run.get("itemId")
    if trigger.startswith(("vault", "organizer")):
        href = f"vault.html?item={quote(str(item_id))}" if item_id else "vault.html"
        return {"href": href, "label": "Open in Vault"}
    if trigger.startswith(("tracker", "section", "deadline", "plan", "scheduler")):
        return {"href": "calendar.html#deadlines", "label": "Open Calendar"}
    if trigger.startswith("study"):
        return {"href": "study.html", "label": "Open Study"}
    if trigger.startswith("group"):
        href = f"groups.html?group={quote(str(item_id))}" if item_id else "groups.html"
        return {"href": href, "label": "Open group"}
    if trigger.startswith("social"):
        return {"href": "profile.html", "label": "Open Profile"}
    return {"href": "dashboard.html", "label": "Open Home"}


def non_reversible_reason(run: dict[str, Any]) -> Optional[str]:
    if run.get("undone"):
        return "Already undone."
    if run.get("undoable"):
        return None
    if run.get("status") == "failed":
        return "This action failed, so there is nothing to undo."
    trigger = run.get("trigger") or ""
    if trigger.startswith(("section", "deadline")):
        return (
            "Shared with your section, so it cannot be undone here. Dates are "
            "corrected through classmate confirmations or your CR."
        )
    if trigger.startswith(("plan", "scheduler")):
        return "Plans and reminders are rebuilt, not undone. Rebuild your plan to refresh them."
    if trigger.startswith("study"):
        return "Study answers and scores are records of what happened, so they stay as they are."
    if trigger.startswith("group"):
        return "Group work is shared with teammates. Edit the task in the group instead."
    return "This action changed shared or recorded data, so it cannot be reversed from here."


# ------------------------------------------------------------------ group tasks

def list_user_group_tasks(db: Any, *, uid: str, uni_id: str) -> list[dict[str, Any]]:
    """Open group tasks owned by the student, tenant and membership scoped."""
    groups = (
        db.collection("groups")
        .where(filter=FieldFilter("uniId", "==", uni_id))
        .where(filter=FieldFilter("members", "array_contains", uid))
        .stream()
    )
    out: list[dict[str, Any]] = []
    for snap in groups:
        group = snap.to_dict() or {}
        for task_snap in snap.reference.collection("tasks").stream():
            task = task_snap.to_dict() or {}
            if task.get("ownerUid") != uid or task.get("status") == "done":
                continue
            out.append(
                {
                    "id": task_snap.id,
                    "groupId": snap.id,
                    "groupName": group.get("name"),
                    "courseId": group.get("courseId"),
                    "title": task.get("title"),
                    "dueAt": task.get("dueAt") or group.get("dueAt"),
                    "status": task.get("status") or "todo",
                    "estimatedHours": task.get("estimatedHours"),
                }
            )
    out.sort(key=lambda t: str(t.get("dueAt") or "9999"))
    return out
