"""Gemini text embeddings used for cosine search over `chunks`."""

import asyncio
import logging

from google.genai import types

from app.config import get_settings
from app.services.gemini import get_client

logger = logging.getLogger(__name__)

# Gemini embedding requests accept a limited number of inputs per call.
_BATCH_SIZE = 50


def _is_transient_embed_error(exc: Exception) -> bool:
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if code in (429, 500, 502, 503, 504):
        return True
    msg = str(exc).upper()
    return any(tok in msg for tok in ("429", "503", "RESOURCE_EXHAUSTED", "UNAVAILABLE", "TIMEOUT"))


async def _embed_batch(client, model: str, batch: list[str], task_type: str, dimensions: int):
    for attempt in range(3):
        try:
            return await client.aio.models.embed_content(
                model=model,
                contents=batch,
                config=types.EmbedContentConfig(
                    task_type=task_type,
                    output_dimensionality=dimensions,
                ),
            )
        except Exception as exc:
            if attempt == 2 or not _is_transient_embed_error(exc):
                raise
            delay = 1.0 * (2**attempt)
            logger.warning("Transient embedding error (attempt %d), retrying in %.1fs: %s", attempt + 1, delay, exc)
            await asyncio.sleep(delay)


async def embed_texts(texts: list[str], task_type: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]:
    """Embed texts with the configured Gemini embedding model.

    Vectors use ``EMBED_DIMENSIONS`` (default 768) so stored chunk vectors stay consistent with the
    vector index limit of 2048 dimensions.
    """
    if not texts:
        return []
    settings = get_settings()
    client = get_client()
    vectors: list[list[float]] = []
    for start in range(0, len(texts), _BATCH_SIZE):
        batch = texts[start : start + _BATCH_SIZE]
        response = await _embed_batch(
            client,
            settings.gemini_embed_model,
            batch,
            task_type,
            settings.embed_dimensions,
        )
        for emb in response.embeddings or []:
            vectors.append(list(emb.values or []))
    if len(vectors) != len(texts):
        raise RuntimeError(
            f"Embedding count mismatch: expected {len(texts)}, got {len(vectors)}"
        )
    return vectors
