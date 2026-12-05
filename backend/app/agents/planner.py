"""Planner agent (#9): builds a dynamic weekly study plan from deadlines, workload, and weak topics."""

import uuid
from typing import Any

from google.genai import types

from app.agents.runtime import build_structured_agent, run_structured_agent
from app.config import get_settings
from app.models.tracker import PlannerResult


async def run(
    deadlines: list[dict[str, Any]],
    courses: list[dict[str, Any]],
    weak_topics: list[str],
    today_iso: str,
    user_id: str,
) -> PlannerResult:
    """Generate a 7-day study plan starting from ``today_iso``."""
    settings = get_settings()
    dl_lines = "\n".join(
        f"- id={d.get('id')} course={d.get('courseId')} type={d.get('type')} title={d.get('title')} due={d.get('dueAt')} status={d.get('status')}"
        for d in deadlines
    ) or "- No upcoming deadlines yet"
    course_lines = ", ".join(f"{c['code']} ({c['title']})" for c in courses) or "General"
    weak_str = ", ".join(weak_topics) if weak_topics else "None identified yet"

    agent = build_structured_agent(
        name="planner",
        model=settings.gemini_pro_model,
        description="Builds a 7-day actionable study plan from upcoming deadlines, course workload, and weak topics.",
        instruction=(
            "You are the lockedin weekly study Planner agent.\n"
            f"Today's date is {today_iso}. Build a practical 7-day study plan starting today.\n"
            "Prioritize closer deadlines, heavier exams/assignments, and weak topics.\n"
            "Each task must have a unique short id, a date (YYYY-MM-DD), concise title, optional courseId/deadlineId, durationMins (30-120), and priority (low/medium/high).\n"
            "Keep the plan realistic: 1 to 3 focused tasks per day (up to 14 tasks total)."
        ),
        output_schema=PlannerResult,
    )
    prompt = (
        f"Courses: {course_lines}\n"
        f"Weak topics: {weak_str}\n"
        f"Upcoming deadlines:\n{dl_lines}"
    )
    result = await run_structured_agent(
        agent, [types.Part(text=prompt)], PlannerResult, user_id=user_id
    )
    for idx, task in enumerate(result.tasks):
        if not task.id:
            task.id = f"t-{idx+1}-{uuid.uuid4().hex[:6]}"
    return result
