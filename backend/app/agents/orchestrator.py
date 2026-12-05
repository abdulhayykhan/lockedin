"""Root Orchestrator agent built with Google ADK."""

import os
import uuid
from typing import Optional

from google.adk.agents import LlmAgent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from app.config import get_settings


def build_orchestrator_agent() -> LlmAgent:
    """Create the root Orchestrator LlmAgent."""
    settings = get_settings()
    if settings.google_api_key and not os.environ.get("GOOGLE_API_KEY"):
        os.environ["GOOGLE_API_KEY"] = settings.google_api_key

    return LlmAgent(
        name="orchestrator",
        model=settings.gemini_fast_model,
        description="Root Orchestrator for lockedin that routes events to specialized academic and social agents.",
        instruction=(
            "You are the Orchestrator for lockedin, an AI academic and social platform "
            "for university students in Karachi. Be concise, accurate, and helpful."
        ),
    )


async def run_test_agent(prompt: str = "Reply with 'lockedin orchestrator ready' and nothing else.") -> str:
    """Execute a single turn against the Orchestrator ADK agent to verify setup."""
    agent = build_orchestrator_agent()
    session_service = InMemorySessionService()
    app_name = "lockedin-phase0"
    user_id = "phase0-verifier"
    session_id = str(uuid.uuid4())

    await session_service.create_session(
        app_name=app_name,
        user_id=user_id,
        session_id=session_id,
    )

    runner = Runner(
        agent=agent,
        app_name=app_name,
        session_service=session_service,
    )

    content = types.Content(role="user", parts=[types.Part(text=prompt)])
    final_text: Optional[str] = None

    async for event in runner.run_async(
        user_id=user_id,
        session_id=session_id,
        new_message=content,
    ):
        if event.is_final_response() and event.content and event.content.parts:
            final_text = "".join(
                part.text for part in event.content.parts if getattr(part, "text", None)
            ).strip()

    return final_text or ""
