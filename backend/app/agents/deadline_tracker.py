"""Deadline Tracker agent (#8): extracts structured deadlines from text, screenshots, or files."""

from typing import Any

from google.genai import types

from app.agents.runtime import build_structured_agent, run_structured_agent
from app.config import get_settings
from app.models.tracker import DeadlineExtractResult


async def run(
    parts: list[types.Part],
    courses: list[dict[str, Any]],
    today_iso: str,
    user_id: str,
) -> DeadlineExtractResult:
    """Extract structured deadlines matched against the student's enrolled courses."""
    settings = get_settings()
    course_lines = "\n".join(
        f"- id={c['id']} code={c['code']} title={c['title']}" for c in courses
    ) or "- (no courses listed)"

    agent = build_structured_agent(
        name="deadline_tracker",
        model=settings.gemini_fast_model,
        description="Extracts academic deadlines (quizzes, assignments, presentations, labs, exams) from announcements or screenshots.",
        instruction=(
            "You extract academic deadlines from WhatsApp messages, announcements, screenshots, or files.\n"
            f"Today's date is {today_iso}.\n"
            "Match each deadline to one of the student's courses if possible (set courseId and courseCode).\n"
            "Return dueAt as an ISO-8601 date or datetime string (YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS).\n"
            "Type must be one of: quiz, assignment, presentation, lab, midterm, final, other.\n"
            "Enrolled courses:\n"
            f"{course_lines}"
        ),
        output_schema=DeadlineExtractResult,
    )
    result = await run_structured_agent(agent, parts, DeadlineExtractResult, user_id=user_id)
    valid_ids = {c["id"] for c in courses}
    for d in result.deadlines:
        if d.courseId and d.courseId not in valid_ids:
            d.courseId = None
    return result
