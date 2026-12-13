"""Study Buddy Match agent (#26): matches peers across universities by courses and skills.

Only public profile signals of other students (name, university,
courses, skills) enter the prompt. Their weak topics and goals are
private and are never sent, and this multi-student agent always runs
on platform keys (see agents/runtime.py), never on the requesting
student's personal BYOK key.
"""

from typing import Any

from google.genai import types

from app.agents.runtime import build_structured_agent, run_structured_agent
from app.config import get_settings
from app.models.social import StudyBuddyMatchResult


async def run(
    student_profile: dict[str, Any],
    candidates: list[dict[str, Any]],
    user_id: str,
) -> StudyBuddyMatchResult:
    """Rank up to 5 cross-university study buddy matches from ``candidates``."""
    if not candidates:
        return StudyBuddyMatchResult(suggestions=[])

    settings = get_settings()
    cand_lines = "\n".join(
        f"- uid={c['uid']} name={c.get('name')} uni={c.get('uniName', c.get('uniId'))} "
        f"courses={','.join(c.get('courses') or [])} "
        f"skills={','.join(c.get('skills') or [])}"
        for c in candidates[:25]
    )

    agent = build_structured_agent(
        name="study_buddy_match",
        model=settings.gemini_fast_model,
        description="Suggests compatible study buddies across Karachi universities based on shared courses and skills.",
        instruction=(
            "You are the lockedin Study Buddy Match agent.\n"
            "Select up to 5 best study partners for the student from the candidate list (same or different universities).\n"
            "Use exact candidate uid values. Provide a clear, friendly 1-sentence reason and sharedFocus list."
        ),
        output_schema=StudyBuddyMatchResult,
    )
    prompt = (
        f"Student: uni={student_profile.get('uniName', student_profile.get('uniId'))}, "
        f"courses={','.join(student_profile.get('courses') or [])}, "
        f"weakTopics={','.join(student_profile.get('weakTopics') or [])}, "
        f"skills={','.join(student_profile.get('skills') or [])}, "
        f"goals={student_profile.get('goals', '')}\n\n"
        f"Candidates:\n{cand_lines}"
    )
    res = await run_structured_agent(
        agent, [types.Part(text=prompt)], StudyBuddyMatchResult, user_id=user_id
    )
    valid_uids = {c["uid"] for c in candidates}
    res.suggestions = [s for s in res.suggestions if s.uid in valid_uids][:5]
    return res
