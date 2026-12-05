"""Reminder agent (#10): crafts timely in-app and web push reminders for deadlines and tasks."""

from typing import Any

from google.genai import types

from app.agents.runtime import build_structured_agent, run_structured_agent
from app.config import get_settings
from app.models.tracker import ReminderResult


async def run(
    deadlines: list[dict[str, Any]],
    tasks: list[dict[str, Any]],
    today_iso: str,
    user_id: str,
) -> ReminderResult:
    """Create prioritized reminders based on urgency and workload."""
    settings = get_settings()
    dl_lines = "\n".join(
        f"- id={d.get('id')} title={d.get('title')} type={d.get('type')} due={d.get('dueAt')}"
        for d in deadlines[:10]
    ) or "- None"
    task_lines = "\n".join(
        f"- date={t.get('date')} title={t.get('title')} done={t.get('done')}"
        for t in tasks[:10]
    ) or "- None"

    agent = build_structured_agent(
        name="reminder",
        model=settings.gemini_fast_model,
        description="Generates actionable reminders based on how close and how large each academic deadline is.",
        instruction=(
            "You are the lockedin Reminder agent.\n"
            f"Today is {today_iso}. Create up to 5 concise, encouraging reminders for the most urgent upcoming deadlines and today's tasks.\n"
            "Set urgency to 'high' for items due within 48 hours or exams, 'medium' for 3-5 days, 'low' otherwise."
        ),
        output_schema=ReminderResult,
    )
    prompt = f"Deadlines:\n{dl_lines}\n\nPlanned tasks:\n{task_lines}"
    return await run_structured_agent(
        agent, [types.Part(text=prompt)], ReminderResult, user_id=user_id
    )
