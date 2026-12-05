"""Gemini text embeddings used for Firestore Vector Search over `chunks`."""

from google.genai import types

from app.config import get_settings
from app.services.gemini import get_client

# Gemini embedding requests accept a limited number of inputs per call.
_BATCH_SIZE = 50


async def embed_texts(texts: list[str], task_type: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]:
    """Embed texts with the configured Gemini embedding model.

    Vectors use ``EMBED_DIMENSIONS`` (default 768) so they fit Firestore's
    vector index limit of 2048 dimensions.
    """
    if not texts:
        return []
    settings = get_settings()
    client = get_client()
    vectors: list[list[float]] = []
    for start in range(0, len(texts), _BATCH_SIZE):
        batch = texts[start : start + _BATCH_SIZE]
        response = await client.aio.models.embed_content(
            model=settings.gemini_embed_model,
            contents=batch,
            config=types.EmbedContentConfig(
                task_type=task_type,
                output_dimensionality=settings.embed_dimensions,
            ),
        )
        for emb in response.embeddings or []:
            vectors.append(list(emb.values or []))
    if len(vectors) != len(texts):
        raise RuntimeError(
            f"Embedding count mismatch: expected {len(texts)}, got {len(vectors)}"
        )
    return vectors
