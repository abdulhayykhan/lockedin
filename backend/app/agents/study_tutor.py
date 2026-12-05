"""Study Tutor agent (#15): answers student questions grounded in vault & section material with sources."""

from typing import Any

from google.genai import types

from app.agents.runtime import build_structured_agent, run_structured_agent
from app.config import get_settings
from app.models.study import StudyTutorResult


async def run(
    question: str,
    passages: list[dict[str, Any]],
    user_id: str,
) -> StudyTutorResult:
    """Answer ``question`` using only the retrieved ``passages`` and cite itemIds."""
    settings = get_settings()
    context_str = "\n\n".join(
        f"[itemId={p['itemId']} | title={p['title']} | course={p.get('courseId')} | week={p.get('week')}]\n{p['text']}"
        for p in passages
    ) or "(No matching study material found in vault or section.)"

    agent = build_structured_agent(
        name="study_tutor",
        model=settings.gemini_pro_model,
        description="Answers academic questions grounded in the student's and section's material, citing exact sources.",
        instruction=(
            "You are the lockedin Study Tutor agent.\n"
            "Answer the student's question clearly and accurately using the provided study passages.\n"
            "In usedItemIds, list every itemId from the passages you actually relied on.\n"
            "If the passages do not contain enough information, say so honestly and set confidence='low'."
        ),
        output_schema=StudyTutorResult,
    )
    prompt = f"Question: {question}\n\nStudy Material Passages:\n{context_str}"
    return await run_structured_agent(
        agent, [types.Part(text=prompt)], StudyTutorResult, user_id=user_id
    )
