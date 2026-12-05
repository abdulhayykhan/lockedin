"""Moderation agent (#31): blocks spam, abuse, and off-topic content before anything is shared beyond Private."""

from typing import Any, Literal, Optional

from fastapi import HTTPException, status
from google.genai import types
from pydantic import BaseModel, Field

from app.agents.runs import record_run, utc_now
from app.agents.runtime import build_structured_agent, run_structured_agent
from app.config import get_settings


class ModerationResult(BaseModel):
    """Structured decision from the Moderation agent."""

    decision: Literal["allow", "block", "escalate"] = "allow"
    reason: str = Field(default="Content looks safe and relevant.", max_length=240)
    categories: list[str] = Field(default_factory=list)


async def run(text: str, *, context: str, user_id: str) -> ModerationResult:
    """Evaluate shared text for spam, abuse, hate speech, or off-topic abuse."""
    settings = get_settings()
    agent = build_structured_agent(
        name="moderation",
        model=settings.gemini_fast_model,
        description="Checks shared academic content and social posts for spam, abuse, and safety.",
        instruction=(
            "You are the lockedin Moderation safety agent for university students.\n"
            "Classify the content as:\n"
            "- 'allow': normal academic notes, study questions, project updates, campus events, respectful messages.\n"
            "- 'block': clear spam, scams, hate speech, harassment, explicit abuse, or malicious links.\n"
            "- 'escalate': borderline/ambiguous cases that need human University Admin review.\n"
            "Be fair to legitimate academic discussions (e.g., cybersecurity concepts, exam stress)."
        ),
        output_schema=ModerationResult,
    )
    prompt = f"Context: {context}\n\nContent to review:\n{text[:8000]}"
    return await run_structured_agent(
        agent, [types.Part(text=prompt)], ModerationResult, user_id=user_id
    )


async def enforce_moderation(
    db: Any,
    *,
    uid: str,
    uni_id: str,
    text: str,
    context: str,
    trigger: str,
    item_id: Optional[str] = None,
) -> ModerationResult:
    """Run Moderation, log in `agentRuns`, escalate if unclear, and block unsafe content."""
    res = await run(text, context=context, user_id=uid)
    now = utc_now()

    record_run(
        db,
        uid=uid,
        uni_id=uni_id,
        agent="Moderation",
        trigger=trigger,
        input_summary=f"{context}: {text[:100]}",
        output_summary=f"{res.decision}: {res.reason}",
        status="completed",
        item_id=item_id,
    )

    if res.decision == "escalate":
        db.collection("reports").add(
            {
                "uniId": uni_id,
                "uid": uid,
                "context": context,
                "itemId": item_id,
                "excerpt": text[:400],
                "reason": res.reason,
                "categories": res.categories,
                "status": "pending_university_admin",
                "createdAt": now,
            }
        )

    if res.decision == "block":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Blocked by Moderation: {res.reason}",
        )

    return res
