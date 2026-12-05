"""Run a Google ADK LlmAgent with a Pydantic output schema and return validated output.

Every lockedin agent is an ADK ``LlmAgent`` with an ``output_schema``. This module
runs one turn of such an agent with text and file parts, then validates the
structured result against the schema before anything is saved to Firestore.
"""

import json
import uuid
from typing import TypeVar

from google.adk.agents import LlmAgent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from pydantic import BaseModel

from app.services.gemini import ensure_api_key

T = TypeVar("T", bound=BaseModel)

APP_NAME = "lockedin"
OUTPUT_KEY = "result"


class AgentOutputError(RuntimeError):
    """Raised when an agent returns no output or output that fails validation."""


def build_structured_agent(
    *,
    name: str,
    model: str,
    description: str,
    instruction: str,
    output_schema: type[BaseModel],
) -> LlmAgent:
    """Create an ADK LlmAgent whose final answer is stored under ``OUTPUT_KEY``."""
    return LlmAgent(
        name=name,
        model=model,
        description=description,
        instruction=instruction,
        output_schema=output_schema,
        output_key=OUTPUT_KEY,
    )


async def run_structured_agent(
    agent: LlmAgent,
    parts: list[types.Part],
    schema: type[T],
    user_id: str,
) -> T:
    """Run one turn of ``agent`` on ``parts`` and return output validated by ``schema``."""
    ensure_api_key()
    session_service = InMemorySessionService()
    session_id = str(uuid.uuid4())
    await session_service.create_session(
        app_name=APP_NAME, user_id=user_id, session_id=session_id
    )
    runner = Runner(agent=agent, app_name=APP_NAME, session_service=session_service)
    message = types.Content(role="user", parts=parts)

    final_text = ""
    async for event in runner.run_async(
        user_id=user_id, session_id=session_id, new_message=message
    ):
        if event.is_final_response() and event.content and event.content.parts:
            final_text = "".join(
                p.text for p in event.content.parts if getattr(p, "text", None)
            ).strip()

    session = await session_service.get_session(
        app_name=APP_NAME, user_id=user_id, session_id=session_id
    )
    raw = (session.state or {}).get(OUTPUT_KEY) if session else None
    if raw is None and final_text:
        raw = final_text
    if raw is None:
        raise AgentOutputError(f"Agent '{agent.name}' returned no output.")
    try:
        if isinstance(raw, str):
            return schema.model_validate(json.loads(raw))
        return schema.model_validate(raw)
    except Exception as exc:
        raise AgentOutputError(
            f"Agent '{agent.name}' returned output that failed validation."
        ) from exc
