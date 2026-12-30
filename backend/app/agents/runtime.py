"""Run a Google ADK LlmAgent with a Pydantic output schema and return validated output.

Every lockedin agent is an ADK ``LlmAgent`` with an ``output_schema``. This module
runs one turn of such an agent with text and file parts, then validates the
structured result against the schema before anything is saved to the database.

BYOK: when the student has connected their own provider key, that key is
tried first through the adapter in ``app.services.byok`` (Gemini keeps
file parts; Groq, OpenAI and OpenRouter are text-only here). Any auth,
quota, provider or validation failure falls back to the platform keys
inside the normal platform rate budget. Platform-only agents are the
exception: Moderation (a personal key must never bypass or weaken a
safety check) and the multi-student agents Study Buddy Match and Group
Project Manager (other students' data must never be sent to the
requesting student's personal provider account). Platform-only calls
by a BYOK student are charged to the platform budget, since the route
budget they consumed was the higher BYOK one, except Moderation,
which charges its own separate moderation budget in
``enforce_moderation`` and never the student's AI budget. Every
platform-key turn also charges the global daily AI ceiling in
``app.rate_limit`` (moderation has a reserved share of it), so the
campus degrades with a clear message before the provider hard stop;
calls served by a student's own key are exempt. The platform
Groq fallback is text-only: a turn carrying file or image parts skips
it instead of silently dropping the attachment and answering blind.
"""

import asyncio
import json
import logging
import uuid
from typing import Any, Optional, TypeVar

import httpx
from google.adk.agents import LlmAgent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from pydantic import BaseModel

from app.agents.runs import set_llm_source
from app.config import get_settings
from app.services.gemini import ensure_api_key

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

APP_NAME = "lockedin"
PLATFORM_ONLY_AGENTS = frozenset({"moderation", "study_buddy_match", "group_project_manager"})
OUTPUT_KEY = "result"
# Per-step ceilings so automatic routing never leaves a student waiting
# through long retries: a slow step hands over to the next key.
_BYOK_STEP_TIMEOUT_SECONDS = 20.0
_PLATFORM_STEP_TIMEOUT_SECONDS = 20.0
_GROQ_STEP_TIMEOUT_SECONDS = 15.0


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


def _is_quota_or_auth_error(exc: Exception) -> bool:
    """Quota/auth/provider rejection: never retry this key, move on."""
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if code in (400, 401, 403, 404, 429):
        return True
    msg = str(exc).upper()
    return any(token in msg for token in ("RESOURCE_EXHAUSTED", "API_KEY_INVALID", "PERMISSION_DENIED"))


def _is_transient_network_error(exc: Exception) -> bool:
    """Only network-style failures earn one short retry on the same step."""
    if isinstance(exc, (AgentOutputError, ValueError)) or _is_quota_or_auth_error(exc):
        return False
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if code in (500, 502, 503, 504):
        return True
    msg = str(exc).upper()
    return any(token in msg for token in ("UNAVAILABLE", "TIMEOUT", "TIMED OUT", "CONNECTION", "NETWORK"))


def _is_transient_llm_error(exc: Exception) -> bool:
    return _is_quota_or_auth_error(exc) or _is_transient_network_error(exc)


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

_NON_TEXT_PART_FIELDS = (
    "inline_data",
    "file_data",
    "function_call",
    "function_response",
    "executable_code",
    "code_execution_result",
)


def _parts_are_text_only(parts: list[types.Part]) -> bool:
    """True only when every part is plain text a text-only model can read."""
    for part in parts:
        if any(getattr(part, field, None) is not None for field in _NON_TEXT_PART_FIELDS):
            return False
        if not getattr(part, "text", None):
            return False
    return bool(parts)


async def _run_groq_fallback(
    agent: LlmAgent,
    parts: list[types.Part],
    schema: type[T],
) -> str | None:
    """Call Groq OpenAI-compatible JSON endpoint when Gemini hits 429/503.

    Skipped for non-text turns: Groq here cannot read file or image
    parts, and sending only the text would produce a confident answer
    about an attachment the model never saw. The caller then surfaces
    the original Gemini error instead.
    """
    settings = get_settings()
    if not settings.groq_api_key or not settings.groq_fallback_model:
        return None
    if not _parts_are_text_only(parts):
        logger.warning(
            "Groq fallback skipped on agent=%s: turn carries non-text parts",
            agent.name,
        )
        return None
    text_prompt = "\n\n".join(p.text for p in parts if getattr(p, "text", None)).strip()
    if not text_prompt:
        return None

    system_prompt = (
        f"{agent.instruction}\n\n"
        "Respond ONLY with a valid JSON object matching this JSON schema:\n"
        f"{json.dumps(schema.model_json_schema())}"
    )
    async with httpx.AsyncClient(timeout=_GROQ_STEP_TIMEOUT_SECONDS) as client:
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


def _validate_raw(agent: LlmAgent, raw: Any, schema: type[T]) -> T:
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


async def _try_byok(
    agent: LlmAgent,
    parts: list[types.Part],
    schema: type[T],
    user_id: str,
) -> tuple[bool, Optional[T]]:
    """Try the student's keys in order: primary, then fallback.

    ``attempted`` is True when a key was connected and tried, even when
    every student key failed, so the caller can charge the platform
    fallback budget for the platform call that follows.
    """
    # Platform-only agents and non-string models (test fakes) never use BYOK.
    if agent.name in PLATFORM_ONLY_AGENTS or not isinstance(agent.model, str) or not user_id:
        return False, None
    from app.services import byok

    if not byok.encryption_configured():
        return False, None
    from app.auth import get_db

    try:
        db = get_db()
        credentials = byok.load_credentials(db, user_id)
    except Exception:  # noqa: BLE001 - no database, no BYOK; platform path decides
        return False, None
    if not credentials:
        # A stored but undecryptable credential still means the route
        # may have charged the BYOK bucket; report attempted so the
        # platform fallback is charged to the platform budget.
        return byok.has_key_document(db, user_id), None
    for credential in credentials:
        try:
            raw = await asyncio.wait_for(
                byok.complete_structured(
                    credential, instruction=agent.instruction, parts=parts, schema=schema
                ),
                timeout=_BYOK_STEP_TIMEOUT_SECONDS,
            )
            result = _validate_raw(agent, raw, schema)
        except Exception as exc:  # noqa: BLE001 - try the next key, then platform
            # Log only the safe error code, never provider bodies or key data.
            logger.warning(
                "BYOK %s key failed on agent=%s provider=%s code=%s; trying the next key.",
                credential.slot,
                agent.name,
                credential.provider,
                getattr(exc, "code", type(exc).__name__),
            )
            continue
        source = "own_primary_key" if credential.slot == "primary" else "own_fallback_key"
        set_llm_source(source, credential.provider, credential.model)
        return True, result
    return True, None


async def run_structured_agent(
    agent: LlmAgent,
    parts: list[types.Part],
    schema: type[T],
    user_id: str,
) -> T:
    """Run one turn of ``agent`` on ``parts`` with 429/503 retry + fallback and schema validation.

    Automatic routing, no student action: primary BYOK key, fallback
    BYOK key, platform Gemini, then platform Groq. Moderation is the
    exception and always stays on platform keys, fail closed. A failed
    step hands over immediately; an error only surfaces when every
    step has failed.
    """
    byok_attempted, byok_result = await _try_byok(agent, parts, schema, user_id)
    if byok_result is not None:
        return byok_result
    if (
        agent.name in PLATFORM_ONLY_AGENTS
        and agent.name != "moderation"
        and user_id
        and isinstance(agent.model, str)
    ):
        # This call runs on platform keys. A student with a working
        # personal key consumed the higher BYOK route budget, so charge
        # the platform budget here; without a key the route already did.
        # Moderation is exempt: it charges its own moderation budget.
        try:
            from app.auth import get_db
            from app.services import byok

            if byok.has_connected_key(get_db(), user_id):
                byok_attempted = True
        except Exception:  # noqa: BLE001 - no database, no extra charge
            pass
    if byok_attempted:
        from app.rate_limit import enforce_platform_fallback_budget

        enforce_platform_fallback_budget(user_id)
    if isinstance(agent.model, str):
        # Global daily ceiling for platform-key turns, charged here
        # because this is the one path every structured agent takes
        # to the platform provider. A call served by the student's
        # own key returned above and is exempt; BYOK fallback,
        # platform-only agents and moderation (its own reserved
        # share) are charged. Non-string models are test fakes and
        # spend no provider quota.
        from app.rate_limit import enforce_global_ai_ceiling

        try:
            from app.auth import get_db

            ceiling_db = get_db()
        except Exception:  # noqa: BLE001 - ceiling fails open without a db
            ceiling_db = None
        enforce_global_ai_ceiling(
            ceiling_db,
            "moderation" if agent.name == "moderation" else "ai",
        )
    ensure_api_key()
    original_model = agent.model
    models = _candidate_models(original_model)
    result: T | None = None
    last_exc: Exception | None = None
    served_provider = "gemini"
    served_model = str(original_model)
    network_retried = False

    try:
        for candidate in models:
            agent.model = candidate
            for attempt in range(2):
                try:
                    raw = await asyncio.wait_for(
                        _run_once(agent, parts, user_id),
                        timeout=_PLATFORM_STEP_TIMEOUT_SECONDS,
                    )
                    result = _validate_raw(agent, raw, schema)
                    last_exc = None
                    served_provider = "gemini"
                    served_model = str(candidate)
                    break
                except Exception as exc:  # noqa: BLE001 - next step serves
                    last_exc = exc
                    logger.warning(
                        "Platform Gemini step failed on agent=%s model=%s code=%s; routing on.",
                        agent.name, candidate,
                        getattr(exc, "code", type(exc).__name__),
                    )
                    if (
                        attempt == 0
                        and not network_retried
                        and _is_transient_network_error(exc)
                        and not isinstance(exc, asyncio.TimeoutError)
                    ):
                        network_retried = True
                        await asyncio.sleep(0.25)
                        continue
                    break
            if result is not None:
                break
            if isinstance(last_exc, asyncio.TimeoutError):
                break
        if result is None and isinstance(original_model, str):
            try:
                groq_raw = await _run_groq_fallback(agent, parts, schema)
                if groq_raw is not None:
                    result = _validate_raw(agent, groq_raw, schema)
                    served_provider = "groq"
                    served_model = get_settings().groq_fallback_model
                    last_exc = None
            except Exception as groq_exc:  # noqa: BLE001 - surface original
                logger.warning(
                    "Groq fallback failed on agent=%s code=%s",
                    agent.name,
                    getattr(groq_exc, "code", type(groq_exc).__name__),
                )
        if result is None:
            assert last_exc is not None
            raise last_exc
    finally:
        agent.model = original_model

    if agent.name in PLATFORM_ONLY_AGENTS and byok_attempted:
        # Intentional privacy routing, not a key failure: multi-student
        # agents never send other students' data to a personal provider.
        set_llm_source("platform_privacy", served_provider, served_model)
    elif byok_attempted:
        set_llm_source("platform_fallback", served_provider, served_model)
    elif isinstance(original_model, str):
        set_llm_source("platform", served_provider, served_model)
    return result
