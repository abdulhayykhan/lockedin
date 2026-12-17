"""Reminder builder (#10): deterministic in-app and web push reminders.

Reminders used to be drafted by an LLM on every plan rebuild and every
scheduled run, burning shared quota to restate dates the server already
knows. They are now built by fixed rules from the deadline and task
data: most urgent first, at most five, urgency from days left. No LLM
call, no provider key, and the same input always yields the same
reminders, which is what makes per-day dedupe in the tracker service
reliable.
"""

from datetime import date
from typing import Any, Optional

from app.models.tracker import ReminderItem, ReminderResult

MAX_REMINDERS = 5
# Deadlines further out than this are plan material, not reminders yet.
WINDOW_DAYS = 7
_EXAM_TYPES = {"midterm", "final"}


def _due_day(deadline: dict[str, Any]) -> Optional[date]:
    try:
        return date.fromisoformat(str(deadline.get("dueAt") or "")[:10])
    except ValueError:
        return None


def _urgency(days_left: int, deadline_type: str) -> str:
    if days_left <= 2 or deadline_type in _EXAM_TYPES:
        return "high"
    if days_left <= 5:
        return "medium"
    return "low"


def _when(days_left: int, due: date) -> str:
    if days_left < 0:
        return f"was due {due.isoformat()}"
    if days_left == 0:
        return "is due today"
    if days_left == 1:
        return "is due tomorrow"
    return f"is due in {days_left} days ({due.isoformat()})"


def _clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def build_reminders(
    deadlines: list[dict[str, Any]],
    tasks: list[dict[str, Any]],
    today_iso: str,
) -> ReminderResult:
    """Build up to five reminders: urgent deadlines first, then today's tasks."""
    try:
        today = date.fromisoformat(today_iso[:10])
    except ValueError:
        today = date.today()

    dated: list[tuple[int, str, dict[str, Any], date]] = []
    seen_ids: set[str] = set()
    for deadline in deadlines:
        due = _due_day(deadline)
        if due is None:
            continue
        days_left = (due - today).days
        if days_left > WINDOW_DAYS:
            continue
        deadline_id = str(deadline.get("id") or "")
        if deadline_id and deadline_id in seen_ids:
            continue
        seen_ids.add(deadline_id)
        dated.append((days_left, str(deadline.get("title") or ""), deadline, due))
    # Most urgent first; title breaks ties so output is stable.
    dated.sort(key=lambda row: (row[0], row[1].lower()))

    reminders: list[ReminderItem] = []
    for days_left, _title, deadline, due in dated[:MAX_REMINDERS]:
        title = str(deadline.get("title") or "Deadline").strip() or "Deadline"
        course = str(deadline.get("courseId") or "").strip()
        label = f"{course} {title}" if course and not title.startswith(course) else title
        reminders.append(
            ReminderItem(
                title=_clip(f"Reminder: {label}", 120),
                body=_clip(
                    f"{label} {_when(days_left, due)}. "
                    "Open your plan to see the next step.",
                    280,
                ),
                deadlineId=(str(deadline["id"])[:60] if deadline.get("id") else None),
                urgency=_urgency(days_left, str(deadline.get("type") or "")),
            )
        )

    if len(reminders) < MAX_REMINDERS:
        reminded = {r.deadlineId for r in reminders}
        for task in tasks:
            if len(reminders) >= MAX_REMINDERS:
                break
            if task.get("done") or str(task.get("date") or "")[:10] != today.isoformat():
                continue
            if task.get("deadlineId") and task["deadlineId"] in reminded:
                continue
            title = str(task.get("title") or "Study task").strip() or "Study task"
            minutes = task.get("durationMins")
            reminders.append(
                ReminderItem(
                    title=_clip(f"Today: {title}", 120),
                    body=_clip(
                        f"{title} is on today's plan"
                        + (f" ({int(minutes)} minutes)" if isinstance(minutes, (int, float)) else "")
                        + ".",
                        280,
                    ),
                    deadlineId=(
                        str(task["deadlineId"])[:60] if task.get("deadlineId") else None
                    ),
                    urgency=(
                        task["priority"]
                        if task.get("priority") in ("low", "medium", "high")
                        else "medium"
                    ),
                )
            )
    return ReminderResult(reminders=reminders)


async def run(
    deadlines: list[dict[str, Any]],
    tasks: list[dict[str, Any]],
    today_iso: str,
    user_id: str,
) -> ReminderResult:
    """Kept async with the old agent signature; builds reminders locally.

    ``user_id`` is accepted for call-site compatibility and unused: no
    provider call is made, so no key or budget is involved.
    """
    del user_id
    return build_reminders(deadlines, tasks, today_iso)
