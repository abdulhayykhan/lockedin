"""Group Project Manager agent (#21): splits briefs by skills, assesses risk, and nudges inactive members."""

import uuid
from typing import Any, Optional

from google.genai import types

from app.agents.runtime import build_structured_agent, run_structured_agent
from app.config import get_settings
from app.models.collaboration import GroupSplitResult


async def run(
    parts: list[types.Part],
    *,
    members: list[dict[str, Any]],
    due_at: Optional[str],
    today_iso: str,
    user_id: str,
) -> GroupSplitResult:
    """Split an assignment brief into tasks assigned to ``members`` by skills."""
    settings = get_settings()
    member_lines = "\n".join(
        f"- uid={m['uid']} name={m.get('name', m['uid'])} skills={', '.join(m.get('skills') or ['General'])}"
        for m in members
    )

    agent = build_structured_agent(
        name="group_project_manager",
        model=settings.gemini_pro_model,
        description="Splits group assignment briefs into tasks, assigns owners by skills, and assesses deadline risk.",
        instruction=(
            "You are the lockedin Group Project Manager agent.\n"
            f"Today is {today_iso}. Target due date: {due_at or 'Not specified'}.\n"
            "Break the brief into 3 to 8 concrete, balanced tasks.\n"
            "Assign each task to one member from the roster using their exact uid as ownerUid and their name as ownerName, matching skills.\n"
            "Set riskLevel ('low', 'medium', 'high') and riskReason based on scope vs time left."
        ),
        output_schema=GroupSplitResult,
    )
    roster_part = types.Part(text=f"Team members:\n{member_lines}")
    result = await run_structured_agent(
        agent, [roster_part, *parts], GroupSplitResult, user_id=user_id
    )
    valid_uids = {m["uid"]: m.get("name", m["uid"]) for m in members}
    fallback_uid = members[0]["uid"]
    for idx, t in enumerate(result.tasks):
        if not t.id:
            t.id = f"gt-{idx+1}-{uuid.uuid4().hex[:5]}"
        if t.ownerUid not in valid_uids:
            t.ownerUid = fallback_uid
        t.ownerName = valid_uids[t.ownerUid]
    return result
