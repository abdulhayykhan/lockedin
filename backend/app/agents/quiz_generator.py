"""Quiz Generator agent (#16): builds MCQs from chosen notes, weeks, or course material."""

import uuid
from typing import Any, Optional

from google.genai import types

from app.agents.runtime import build_structured_agent, run_structured_agent
from app.config import get_settings
from app.models.study import QuizGenerateResult


async def run(
    passages: list[dict[str, Any]],
    *,
    num_questions: int,
    course_label: str,
    topic: Optional[str],
    user_id: str,
) -> QuizGenerateResult:
    """Generate ``num_questions`` multiple-choice questions."""
    settings = get_settings()
    context_str = "\n\n".join(
        f"[{p['title']} | Week {p.get('week')}]\n{p['text']}" for p in passages
    ) or f"General university curriculum for {course_label}"

    agent = build_structured_agent(
        name="quiz_generator",
        model=settings.gemini_fast_model,
        description="Generates multiple-choice quizzes from a student's notes, weeks, or course material.",
        instruction=(
            "You are the lockedin Quiz Generator agent.\n"
            f"Create exactly {num_questions} multiple-choice questions with 4 options each.\n"
            "Set correctIndex (0-3), a concise topic tag for each question, and a brief explanation.\n"
            "Ground questions in the provided material whenever available."
        ),
        output_schema=QuizGenerateResult,
    )
    prompt = (
        f"Course: {course_label}\n"
        f"Requested focus topic: {topic or 'All provided material'}\n"
        f"Number of questions: {num_questions}\n\n"
        f"Material:\n{context_str}"
    )
    result = await run_structured_agent(
        agent, [types.Part(text=prompt)], QuizGenerateResult, user_id=user_id
    )
    for idx, q in enumerate(result.questions):
        if not q.id:
            q.id = f"q-{idx+1}-{uuid.uuid4().hex[:5]}"
    return result
