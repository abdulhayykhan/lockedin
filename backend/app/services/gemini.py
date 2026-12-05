"""Gemini client access shared by Google ADK agents and the embedding service."""

import os
from functools import lru_cache

from google import genai

from app.config import get_settings


class GeminiUnavailableError(RuntimeError):
    """Raised when no Gemini API key is configured for the backend."""


def ensure_api_key() -> str:
    """Export GOOGLE_API_KEY for ADK/genai and return it, or raise if missing."""
    settings = get_settings()
    key = os.environ.get("GOOGLE_API_KEY") or settings.google_api_key
    if not key or key.startswith("your-"):
        raise GeminiUnavailableError(
            "GOOGLE_API_KEY is not configured; AI agents are unavailable."
        )
    os.environ["GOOGLE_API_KEY"] = key
    return key


def is_configured() -> bool:
    """Return True when a Gemini API key is available."""
    try:
        ensure_api_key()
        return True
    except GeminiUnavailableError:
        return False


@lru_cache
def get_client() -> genai.Client:
    """Return a cached google-genai client (Gemini Developer API)."""
    return genai.Client(api_key=ensure_api_key())
