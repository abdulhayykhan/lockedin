"""Run a Google ADK LlmAgent with a Pydantic output schema and return validated output.

Every lockedin agent is an ADK ``LlmAgent`` with an ``output_schema``. This module
runs one turn of such an agent with text and file parts, then validates the
structured result against the schema before anything is saved to Firestore.
"""

import asyncio
import json
import logging
import uuid
from typing import TypeVar

import httpx
from google.adk.agents import LlmAgent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from pydantic import BaseModel

from app.config import get_settings
from app.services.gemini import ensure_api_key

logger = logging.getLogger(__name__)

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


def _is_transient_llm_error(exc: Exception) -> bool:
    """Return True for rate-limit (429), overload (503), or transient network errors."""
    if isinstance(exc, (AgentOutputError, ValueError)):
        return False
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if code in (429, 500, 502, 503, 504):
        return True
    msg = str(exc).upper()
    return any(
        token in msg
        for token in (
            "429",
            "503",
            "RESOURCE_EXHAUSTED",
            "UNAVAILABLE",
            "HIGH DEMAND",
            "OVERLOADED",
            "TIMEOUT",
        )
    )


def _candidate_models(primary: object) -> list[object]:
    """Build ordered model list: primary string model followed by fast/fallback free-tier models."""
    if not isinstance(primary, str):
        return [primary]
    settings = get_settings()
    candidates = [primary]
    for fallback in (settings.gemini_fast_model, settings.gemini_fallback_model):
        if fallback and fallback not in candidates:
            candidates.append(fallback)
    return candidates


async def _run_once(
    agent: LlmAgent,
    parts: list[types.Part],
    user_id: str,
) -> str | dict | list | None:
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
    return raw


async def _run_groq_fallback(
    agent: LlmAgent,
    parts: list[types.Part],
    schema: type[T],
) -> str | None:
    """Call Groq OpenAI-compatible JSON endpoint when Gemini hits 429/503."""
    settings = get_settings()
    if not settings.groq_api_key or not settings.groq_fallback_model:
        return None
    text_prompt = "\n\n".join(p.text for p in parts if getattr(p, "text", None)).strip()
    if not text_prompt:
        return None

    system_prompt = (
        f"{agent.instruction}\n\n"
        "Respond ONLY with a valid JSON object matching this JSON schema:\n"
        f"{json.dumps(schema.model_json_schema())}"
    )
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {settings.groq_api_key}"},
            json={
                "model": settings.groq_fallback_model,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": text_prompt},
                ],
            },
        )
        resp.raise_for_status()
        data = resp.json()
    return data["choices"][0]["message"]["content"]


async def run_structured_agent(
    agent: LlmAgent,
    parts: list[types.Part],
    schema: type[T],
    user_id: str,
) -> T:
    """Run one turn of ``agent`` on ``parts`` with 429/503 retry + fallback and schema validation."""
    ensure_api_key()
    original_model = agent.model
    models = _candidate_models(original_model)
    raw = None
    last_exc: Exception | None = None

    try:
        for idx, candidate in enumerate(models):
            agent.model = candidate
            for attempt in range(2):
                try:
                    raw = await _run_once(agent, parts, user_id)
                    last_exc = None
                    break
                except Exception as exc:
                    if not _is_transient_llm_error(exc):
                        raise
                    last_exc = exc
                    logger.warning(
                        "Transient LLM error on agent=%s model=%s attempt=%d: %s",
                        agent.name,
                        candidate,
                        attempt + 1,
                        exc,
                    )
                    if attempt == 0:
                        await asyncio.sleep(0.75)
            if last_exc is None:
                break
        if last_exc is not None:
            if isinstance(original_model, str):
                try:
                    groq_raw = await _run_groq_fallback(agent, parts, schema)
                    if groq_raw is not None:
                        raw = groq_raw
                        last_exc = None
                except Exception as groq_exc:
                    logger.warning("Groq fallback failed on agent=%s: %s", agent.name, groq_exc)
            if last_exc is not None:
                raise last_exc
    finally:
        agent.model = original_model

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
