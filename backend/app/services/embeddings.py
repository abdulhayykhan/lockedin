"""Gemini text embeddings used for cosine search over `chunks`.

Automatic key routing, in order:
1. The owner's primary BYOK key, when it is a Gemini key.
2. The owner's fallback BYOK key, when it is a Gemini key.
3. The lockedin platform Gemini key.

There is no step 4 here: the platform fallback provider is Groq, which
has no embedding model in lockedin, and vectors from another embedding
model would not be comparable with the stored index. Every source uses
the same configured model and dimensions, so the index stays consistent
whichever key serves the call. A failed source moves to the next key
immediately; quota and auth errors are never retried on the same key.
Only a transient network-style error gets one short retry.
"""

import asyncio
import logging
from typing import Any, Optional

from google.genai import types

from app.config import get_settings
from app.services.gemini import get_client

logger = logging.getLogger(__name__)

_BATCH_SIZE = 50
_BATCH_TIMEOUT_SECONDS = 20.0


def _error_code(exc: Exception) -> Any:
    return getattr(exc, "code", None) or getattr(exc, "status_code", None)


def _is_quota_or_auth_error(exc: Exception) -> bool:
    if _error_code(exc) in (400, 401, 403, 404, 429):
        return True
    msg = str(exc).upper()
    return any(tok in msg for tok in ("RESOURCE_EXHAUSTED", "API_KEY_INVALID", "PERMISSION_DENIED"))


def _is_transient_network_error(exc: Exception) -> bool:
    if _is_quota_or_auth_error(exc):
        return False
    if _error_code(exc) in (500, 502, 503, 504):
        return True
    msg = str(exc).upper()
    return any(tok in msg for tok in ("UNAVAILABLE", "TIMEOUT", "TIMED OUT", "CONNECTION", "NETWORK"))


def _client_for_key(api_key: str):
    from google import genai

    return genai.Client(api_key=api_key)


async def _embed_batch(client, model: str, batch: list[str], task_type: str, dimensions: int):
    for attempt in range(2):
        try:
            return await asyncio.wait_for(
                client.aio.models.embed_content(
                    model=model,
                    contents=batch,
                    config=types.EmbedContentConfig(
                        task_type=task_type,
                        output_dimensionality=dimensions,
                    ),
                ),
                timeout=_BATCH_TIMEOUT_SECONDS,
            )
        except Exception as exc:
            if attempt == 1 or not _is_transient_network_error(exc):
                raise
            logger.warning("Transient embedding network error, one short retry: %s", type(exc).__name__)
            await asyncio.sleep(0.25)


def _routing_sources(db: Any, uid: Optional[str]) -> list[tuple[str, Any]]:
    """Ordered (source label, client factory) pairs for one owner.

    Labels are safe to log; key material never leaves the credential.
    Non-Gemini BYOK keys are skipped because they cannot embed.
    """
    sources: list[tuple[str, Any]] = []
    if db is not None and uid:
        try:
            from app.services import byok

            if byok.encryption_configured():
                for credential in byok.load_credentials(db, uid):
                    if credential.provider != "gemini":
                        continue
                    label = "own_primary_key" if credential.slot == "primary" else "own_fallback_key"
                    sources.append((label, lambda key=credential.api_key: _client_for_key(key)))
        except Exception:  # noqa: BLE001 - platform key still serves
            logger.warning("BYOK embedding keys unavailable; using platform key.")
    sources.append(("platform", get_client))
    return sources


async def _embed_all_with_client(client, texts: list[str], task_type: str) -> list[list[float]]:
    settings = get_settings()
    vectors: list[list[float]] = []
    for start in range(0, len(texts), _BATCH_SIZE):
        batch = texts[start : start + _BATCH_SIZE]
        response = await _embed_batch(client, settings.gemini_embed_model, batch, task_type, settings.embed_dimensions)
        for emb in response.embeddings or []:
            vectors.append(list(emb.values or []))
    if len(vectors) != len(texts):
        raise RuntimeError(f"Embedding count mismatch: expected {len(texts)}, got {len(vectors)}")
    return vectors


async def embed_texts(texts: list[str], task_type: str = "RETRIEVAL_DOCUMENT", *, db: Any = None, uid: Optional[str] = None) -> list[list[float]]:
    """Embed texts, automatically routing across keys in order.

    Owner primary Gemini key, owner fallback Gemini key, then the
    platform Gemini key. The user never selects or retries anything;
    an error only surfaces when every source has failed. Vectors use
    EMBED_DIMENSIONS (default 768) from the same model on every
    source, so stored chunk vectors stay consistent.
    """
    if not texts:
        return []
    last_exc: Exception | None = None
    for label, make_client in _routing_sources(db, uid):
        try:
            return await _embed_all_with_client(make_client(), texts, task_type)
        except Exception as exc:  # noqa: BLE001 - next key serves
            last_exc = exc
            logger.warning("Embedding source %s failed (%s); trying the next key.", label, _error_code(exc) or type(exc).__name__)
    assert last_exc is not None
    raise last_exc
