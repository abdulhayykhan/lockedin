"""Exam Prep agent (#17): builds a day-by-day revision plan and daily quiz up to an exam date."""

import uuid
from typing import Any

from google.genai import types

from app.agents.runtime import build_structured_agent, run_structured_agent
from app.config import get_settings
from app.models.study import ExamPrepResult


async def run(
    *,
    course_label: str,
    exam_title: str,
    exam_date: str,
    today_iso: str,
    passages: list[dict[str, Any]],
    weak_topics: list[str],
    user_id: str,
) -> ExamPrepResult:
    """Create a day-by-day exam revision plan and a 5-question daily prep quiz."""
    settings = get_settings()
    context_str = "\n\n".join(
        f"[{p['title']} | Week {p.get('week')}]\n{p['text'][:800]}" for p in passages[:8]
    ) or f"Course syllabus for {course_label}"

    agent = build_structured_agent(
        name="exam_prep",
        model=settings.gemini_pro_model,
        description="Builds a day-by-day revision plan and a daily quiz ahead of an upcoming exam.",
        instruction=(
            "You are the lockedin Exam Prep agent.\n"
            f"Today is {today_iso}; the exam '{exam_title}' for {course_label} is on {exam_date}.\n"
            "Build a focused day-by-day revision schedule (up to 14 days) prioritizing weak topics and high-yield concepts.\n"
            "Also generate a 5-question dailyQuiz with 4 options each to test readiness today."
        ),
        output_schema=ExamPrepResult,
    )
    weak_str = ", ".join(weak_topics) if weak_topics else "None identified yet"
    prompt = f"Weak topics: {weak_str}\n\nCourse Material:\n{context_str}"
    result = await run_structured_agent(
        agent, [types.Part(text=prompt)], ExamPrepResult, user_id=user_id
    )
    for idx, q in enumerate(result.dailyQuiz):
        if not q.id:
            q.id = f"epq-{idx+1}-{uuid.uuid4().hex[:5]}"
    return result
