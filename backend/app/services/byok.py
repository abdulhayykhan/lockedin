"""Bring your own key (BYOK) Personal AI Assistant support.

A student may optionally connect their own Gemini, Groq, OpenAI or
OpenRouter API key, plus an optional fallback key from any of the same
providers. Calls try the primary key first, then the fallback key, then
the lockedin platform keys. The key is sent only to this backend over HTTPS,
tested with one minimal provider call, then stored encrypted at rest in
Supabase Postgres (``byokKeys/{uid}``) with AES-256-GCM. The server encryption
key comes from the ``BYOK_ENCRYPTION_KEY`` environment variable (base64
or urlsafe-base64, 32 bytes) and is never stored in the database or sent to
the browser. The student uid and provider are bound into the ciphertext
as AES-GCM associated data, so a ciphertext copied to another user or
provider document will not decrypt.

Plaintext keys are never returned to the frontend, written to agentRuns
or activity records, or logged. Only provider, model, last four
characters and status are ever exposed. When the encryption key is not
configured, connecting a key is refused and every AI call stays on the
platform keys, exactly as before this feature existed.
"""

import base64
import binascii
import json
import logging
import os
from dataclasses import dataclass
from typing import Any, Optional

import httpx
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.agents.runs import utc_now
from app.config import get_settings

logger = logging.getLogger(__name__)

COLLECTION = "byokKeys"
CONVERSATIONS = "assistantConversations"
_VERSION = 1

# Allowlisted providers and models. Only models lockedin has a safe
# adapter for can be selected; the default is the cheapest sensible
# option so a connected key does not surprise the student with cost.
PROVIDERS: dict[str, dict[str, Any]] = {
    "gemini": {
        "label": "Gemini",
        "models": ["gemini-3.5-flash-lite", "gemini-3.5-flash"],
        "defaultModel": "gemini-3.5-flash-lite",
        "keyHint": "A Google AI Studio API key.",
    },
    "groq": {
        "label": "Groq",
        "models": ["openai/gpt-oss-20b", "llama-3.1-8b-instant"],
        "defaultModel": "openai/gpt-oss-20b",
        "keyHint": "A Groq API key, usually starting with gsk_.",
    },
    "openai": {
        "label": "OpenAI",
        "models": ["gpt-4o-mini", "gpt-4.1-mini"],
        "defaultModel": "gpt-4o-mini",
        "keyHint": "An OpenAI API key, usually starting with sk-.",
    },
    "openrouter": {
        "label": "OpenRouter",
        "models": ["openai/gpt-4o-mini", "meta-llama/llama-3.1-8b-instruct"],
        "defaultModel": "openai/gpt-4o-mini",
        "keyHint": "An OpenRouter API key, usually starting with sk-or-.",
    },
}

# OpenAI-compatible chat endpoints for the non-Gemini providers.
_CHAT_URLS = {
    "groq": "https://api.groq.com/openai/v1/chat/completions",
    "openai": "https://api.openai.com/v1/chat/completions",
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
}

SUGGESTED_PROMPTS = [
    "What should I study first this week?",
    "Summarize my latest lecture material.",
    "Which deadlines are coming up and how should I prepare?",
    "Quiz me on my weak topics.",
    "Explain the hardest topic in my courses simply.",
]


class ByokError(RuntimeError):
    """User-safe BYOK failure. Messages never contain key material."""

    def __init__(self, message: str, *, code: str = "byok_error", status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


@dataclass
class ByokCredential:
    provider: str
    model: str
    api_key: str
    last4: str
    slot: str = "primary"


def provider_catalog() -> list[dict[str, Any]]:
    """Public provider and model list for the connect UI."""
    return [
        {
            "id": pid,
            "label": meta["label"],
            "models": list(meta["models"]),
            "defaultModel": meta["defaultModel"],
            "keyHint": meta["keyHint"],
        }
        for pid, meta in PROVIDERS.items()
    ]


def validate_selection(provider: str, model: Optional[str]) -> str:
    """Return the validated model for ``provider`` or raise ByokError."""
    meta = PROVIDERS.get(provider or "")
    if meta is None:
        raise ByokError(
            "Choose Gemini, Groq, OpenAI or OpenRouter.",
            code="unknown_provider",
        )
    chosen = (model or meta["defaultModel"]).strip()
    if chosen not in meta["models"]:
        raise ByokError(
            f"That model is not available for {meta['label']} in lockedin. "
            f"Pick one of: {', '.join(meta['models'])}.",
            code="unknown_model",
        )
    return chosen


def validate_key_shape(api_key: str) -> str:
    """Trim and sanity-check a pasted key without echoing it back."""
    key = (api_key or "").strip()
    if len(key) < 10 or len(key) > 512 or any(ch.isspace() for ch in key):
        raise ByokError(
            "That does not look like an API key. Paste the full key with no spaces.",
            code="invalid_key_shape",
        )
    return key


def _encryption_key() -> Optional[bytes]:
    raw = (os.environ.get("BYOK_ENCRYPTION_KEY") or get_settings().byok_encryption_key or "").strip()
    if not raw:
        return None
    for decoder in (base64.urlsafe_b64decode, base64.b64decode):
        try:
            padded = raw + "=" * (-len(raw) % 4)
            decoded = decoder(padded.encode("ascii"))
        except (binascii.Error, ValueError, UnicodeEncodeError):
            continue
        if len(decoded) == 32:
            return decoded
    logger.error("BYOK_ENCRYPTION_KEY is set but is not base64 for 32 bytes; BYOK disabled.")
    return None


def encryption_configured() -> bool:
    """True when the server can encrypt and decrypt student keys."""
    return _encryption_key() is not None


SLOTS = ("primary", "fallback")


def _aad(uid: str, provider: str, slot: str = "primary") -> bytes:
    # Primary keeps the original associated data so keys connected before
    # fallback support still decrypt. Fallback binds the slot as well, so
    # a fallback ciphertext cannot be replayed as the primary key.
    if slot == "primary":
        return f"lockedin-byok:v{_VERSION}:{uid}:{provider}".encode("utf-8")
    return f"lockedin-byok:v{_VERSION}:{uid}:{slot}:{provider}".encode("utf-8")


def encrypt_key(uid: str, provider: str, api_key: str, slot: str = "primary") -> dict[str, str]:
    """Encrypt ``api_key`` for one user and provider. Returns stored fields."""
    key = _encryption_key()
    if key is None:
        raise ByokError(
            "Connecting your own key is not available right now. "
            "lockedin platform AI still works.",
            code="encryption_not_configured",
            status_code=503,
        )
    nonce = os.urandom(12)
    ciphertext = AESGCM(key).encrypt(nonce, api_key.encode("utf-8"), _aad(uid, provider, slot))
    return {
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
    }


def decrypt_key(uid: str, doc: dict[str, Any], slot: str = "primary") -> str:
    """Decrypt a stored key document. Raises ByokError on any tampering."""
    key = _encryption_key()
    if key is None:
        raise ByokError("BYOK encryption is not configured.", code="encryption_not_configured", status_code=503)
    try:
        nonce = base64.b64decode(str(doc["nonce"]), validate=True)
        ciphertext = base64.b64decode(str(doc["ciphertext"]), validate=True)
        plaintext = AESGCM(key).decrypt(nonce, ciphertext, _aad(uid, str(doc["provider"]), slot))
    except (InvalidTag, KeyError, ValueError, binascii.Error) as exc:
        raise ByokError(
            "Your connected key could not be read. Connect it again in Profile.",
            code="decrypt_failed",
            status_code=503,
        ) from exc
    return plaintext.decode("utf-8")


def _slot_public(slot_data: Optional[dict[str, Any]]) -> dict[str, Any]:
    """Browser-safe status for one key slot. Never includes the key."""
    if not slot_data or not slot_data.get("ciphertext"):
        return {
            "connected": False,
            "provider": None,
            "providerLabel": None,
            "model": None,
            "last4": None,
            "status": "not_connected",
        }
    provider = slot_data.get("provider")
    return {
        "connected": True,
        "provider": provider,
        "providerLabel": PROVIDERS.get(provider, {}).get("label", provider),
        "model": slot_data.get("model"),
        "last4": slot_data.get("last4"),
        "status": slot_data.get("status") or "connected",
        "connectedAt": slot_data.get("createdAt"),
        "updatedAt": slot_data.get("updatedAt"),
        "lastTestedAt": slot_data.get("lastTestedAt"),
    }


def _read_doc(db: Any, uid: str) -> Optional[dict[str, Any]]:
    snap = db.collection(COLLECTION).document(uid).get()
    return (snap.to_dict() or None) if getattr(snap, "exists", False) else None


def public_status(db: Any, uid: str) -> dict[str, Any]:
    """Connected-key status safe for the browser. Never includes keys.

    Top-level fields describe the primary key for compatibility;
    ``fallback`` describes the optional fallback key the same way.
    """
    base: dict[str, Any] = {
        "connected": False,
        "provider": None,
        "providerLabel": None,
        "model": None,
        "last4": None,
        "status": "not_connected",
        "fallback": _slot_public(None),
        "fallbackConnected": False,
        "anyConnected": False,
        "encryptionConfigured": encryption_configured(),
        "providers": provider_catalog(),
        "suggestedPrompts": list(SUGGESTED_PROMPTS),
        "costNote": (
            "Usage counts against your own provider account and its quota or billing, "
            "including scheduled planner and reminder runs for your account. "
            "Your primary key is tried first, then your fallback key if you add one, "
            "then lockedin platform AI. lockedin picks a low-cost default model, and "
            "you can replace or delete either key at any time."
        ),
        "privacyNote": (
            "When your key is used, the prompt and the study material needed to answer "
            "are sent to the provider you chose, under that provider's terms. Your keys "
            "are encrypted on the server and are never shown again after you connect them."
        ),
    }
    try:
        doc = _read_doc(db, uid)
    except Exception:  # noqa: BLE001 - status must not break Profile or Study
        return base
    if not doc:
        return base
    primary = _slot_public(doc)
    fallback = _slot_public(doc.get("fallback") if isinstance(doc.get("fallback"), dict) else None)
    base.update(primary)
    base["fallback"] = fallback
    base["fallbackConnected"] = fallback["connected"]
    base["anyConnected"] = bool(primary["connected"] or fallback["connected"])
    return base


def _credential_from(uid: str, slot: str, slot_data: Optional[dict[str, Any]]) -> Optional[ByokCredential]:
    if not slot_data or not slot_data.get("ciphertext"):
        return None
    provider = str(slot_data.get("provider") or "")
    model = validate_selection(provider, slot_data.get("model"))
    return ByokCredential(
        provider=provider,
        model=model,
        api_key=decrypt_key(uid, slot_data, slot),
        last4=str(slot_data.get("last4") or ""),
        slot=slot,
    )


def load_credentials(db: Any, uid: str) -> list[ByokCredential]:
    """Decrypt the student's keys in routing order: primary, then fallback.

    A slot that cannot be decrypted is skipped so the next key, and then
    the platform keys, can still serve the request.
    """
    if not encryption_configured():
        return []
    try:
        doc = _read_doc(db, uid)
    except Exception as exc:  # noqa: BLE001
        logger.warning("BYOK credentials unavailable for a user (%s); using platform keys.",
                       getattr(exc, "code", type(exc).__name__))
        return []
    if not doc:
        return []
    credentials = []
    for slot, slot_data in (
        ("primary", doc),
        ("fallback", doc.get("fallback") if isinstance(doc.get("fallback"), dict) else None),
    ):
        try:
            credential = _credential_from(uid, slot, slot_data)
        except Exception as exc:  # noqa: BLE001 - never log key material, only the code
            logger.warning("BYOK %s key unavailable for a user (%s); trying the next key.",
                           slot, getattr(exc, "code", type(exc).__name__))
            continue
        if credential is not None:
            credentials.append(credential)
    return credentials


def load_credential(db: Any, uid: str) -> Optional[ByokCredential]:
    """The first usable student key in routing order, or None."""
    credentials = load_credentials(db, uid)
    return credentials[0] if credentials else None


def has_connected_key(db: Any, uid: str) -> bool:
    """True only when a stored key actually decrypts and validates.

    Rate-limit bucket selection uses this: a corrupt or undecryptable
    credential (rotated server key, tampered document) must not earn
    the higher BYOK budget while its calls fall back to platform keys.
    """
    return load_credential(db, uid) is not None


def has_key_document(db: Any, uid: str) -> bool:
    """True when any credential document exists, decryptable or not."""
    if not encryption_configured():
        return False
    try:
        doc = _read_doc(db, uid)
        if not doc:
            return False
        fallback = doc.get("fallback") if isinstance(doc.get("fallback"), dict) else {}
        return bool(doc.get("ciphertext") or fallback.get("ciphertext"))
    except Exception:  # noqa: BLE001
        return False


def save_credential(
    db: Any, *, uid: str, uni_id: Optional[str], provider: str, model: str,
    api_key: str, slot: str = "primary",
) -> dict[str, Any]:
    """Store a tested key encrypted in one slot, preserving the other slot."""
    if slot not in SLOTS:
        raise ByokError("Choose the primary or fallback key slot.", code="unknown_slot")
    encrypted = encrypt_key(uid, provider, api_key, slot)
    now = utc_now()
    ref = db.collection(COLLECTION).document(uid)
    existing = _read_doc(db, uid) or {}
    slot_fields = {
        "provider": provider,
        "model": model,
        "last4": api_key[-4:],
        "status": "connected",
        "version": _VERSION,
        "nonce": encrypted["nonce"],
        "ciphertext": encrypted["ciphertext"],
        "updatedAt": now,
        "lastTestedAt": now,
    }
    if slot == "primary":
        slot_fields["createdAt"] = existing.get("createdAt") or now
        doc = {**existing, **slot_fields, "uid": uid, "uniId": uni_id}
    else:
        previous = existing.get("fallback") if isinstance(existing.get("fallback"), dict) else {}
        slot_fields["createdAt"] = previous.get("createdAt") or now
        doc = {**existing, "uid": uid, "uniId": uni_id, "fallback": slot_fields}
    ref.set(doc)
    return public_status(db, uid)


def delete_credential(db: Any, uid: str, slot: str = "primary") -> bool:
    """Delete one key slot, keeping the other. True when that slot existed."""
    if slot not in SLOTS:
        raise ByokError("Choose the primary or fallback key slot.", code="unknown_slot")
    ref = db.collection(COLLECTION).document(uid)
    doc = _read_doc(db, uid)
    if not doc:
        return False
    fallback = doc.get("fallback") if isinstance(doc.get("fallback"), dict) else None
    if slot == "fallback":
        if not fallback or not fallback.get("ciphertext"):
            return False
        remaining = {k: v for k, v in doc.items() if k != "fallback"}
        if remaining.get("ciphertext"):
            ref.set(remaining)
        else:
            ref.delete()
        return True
    if not doc.get("ciphertext"):
        return False
    if fallback and fallback.get("ciphertext"):
        # Keep the fallback key working on its own after primary deletion.
        ref.set({
            "uid": doc.get("uid") or uid,
            "uniId": doc.get("uniId"),
            "fallback": fallback,
        })
    else:
        ref.delete()
    return True


def _provider_error(provider: str, status_code: int) -> ByokError:
    label = PROVIDERS[provider]["label"]
    if status_code in (401, 403):
        return ByokError(
            f"{label} rejected that key. Check you pasted the full key for {label}, then try again.",
            code="invalid_key",
        )
    if status_code == 404:
        return ByokError(
            f"{label} could not find that model for your account. Pick another model.",
            code="model_unavailable",
        )
    if status_code == 429:
        return ByokError(
            f"Your {label} account is out of quota right now, so the key was not saved. "
            "Check your provider quota and try again.",
            code="provider_quota",
            status_code=429,
        )
    return ByokError(
        f"{label} could not verify that key right now (HTTP {status_code}). Try again shortly.",
        code="provider_unavailable",
        status_code=503,
    )


async def _chat_completion(
    provider: str,
    api_key: str,
    model: str,
    messages: list[dict[str, str]],
    *,
    json_mode: bool = False,
    max_tokens: Optional[int] = None,
    timeout: float = 45.0,
) -> str:
    """One OpenAI-compatible chat completion for Groq, OpenAI or OpenRouter."""
    payload: dict[str, Any] = {"model": model, "messages": messages}
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens
    headers = {"Authorization": f"Bearer {api_key}"}
    if provider == "openrouter":
        headers["HTTP-Referer"] = "https://lockedin-khi.vercel.app"
        headers["X-Title"] = "lockedin"
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(_CHAT_URLS[provider], headers=headers, json=payload)
    if resp.status_code >= 400:
        # Never surface the provider body: it is untrusted and may echo input.
        raise _provider_error(provider, resp.status_code)
    try:
        content = resp.json()["choices"][0]["message"]["content"]
    except Exception as exc:  # noqa: BLE001
        raise ByokError("The provider returned an unreadable reply.", code="bad_provider_reply", status_code=503) from exc
    if not isinstance(content, str) or not content.strip():
        raise ByokError("The provider returned an empty reply.", code="bad_provider_reply", status_code=503)
    return content


async def _gemini_text(
    api_key: str,
    model: str,
    *,
    system_instruction: str,
    parts: list[Any],
    json_mode: bool = False,
    max_output_tokens: Optional[int] = None,
) -> str:
    """One Gemini generateContent call with the student's own key.

    Uses the google-genai client directly so file and image parts from
    the existing agents keep working on a Gemini key.
    """
    from google import genai
    from google.genai import types

    config_kwargs: dict[str, Any] = {}
    if system_instruction:
        config_kwargs["system_instruction"] = system_instruction
    if json_mode:
        config_kwargs["response_mime_type"] = "application/json"
    if max_output_tokens is not None:
        config_kwargs["max_output_tokens"] = max_output_tokens
    client = genai.Client(api_key=api_key)
    try:
        response = await client.aio.models.generate_content(
            model=model,
            contents=[types.Content(role="user", parts=parts)],
            config=types.GenerateContentConfig(**config_kwargs) if config_kwargs else None,
        )
    except Exception as exc:  # noqa: BLE001 - map to a key-safe error
        code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
        if isinstance(code, int) and code >= 400:
            raise _provider_error("gemini", code) from exc
        raise ByokError("Gemini could not be reached right now.", code="provider_unavailable", status_code=503) from exc
    text = (getattr(response, "text", None) or "").strip()
    if not text:
        raise ByokError("Gemini returned an empty reply.", code="bad_provider_reply", status_code=503)
    return text


async def test_key(provider: str, model: str, api_key: str) -> None:
    """Minimal live provider call. Raises ByokError when the key is unusable."""
    if provider == "gemini":
        # Model metadata call: validates key and model access with no
        # generation cost and no empty-reply risk from thinking tokens.
        from google import genai

        client = genai.Client(api_key=api_key)
        try:
            await client.aio.models.get(model=model)
        except Exception as exc:  # noqa: BLE001 - map to a key-safe error
            code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
            if isinstance(code, int) and code >= 400:
                raise _provider_error("gemini", code) from exc
            raise ByokError(
                "Gemini could not be reached right now.",
                code="provider_unavailable",
                status_code=503,
            ) from exc
        return
    await _chat_completion(
        provider,
        api_key,
        model,
        [{"role": "user", "content": "Reply with OK."}],
        # Reasoning models spend tokens before answering; 64 is still a
        # minimal test while avoiding an empty-reply false rejection.
        max_tokens=64,
        timeout=20.0,
    )


async def complete_structured(
    credential: ByokCredential,
    *,
    instruction: str,
    parts: list[Any],
    schema: Any,
) -> str:
    """Run one structured agent turn on the student's key. Returns JSON text.

    Gemini keys receive the original parts, including files and images.
    The OpenAI-compatible providers are text-only in lockedin, so a turn
    carrying file or image parts raises ``unsupported_parts`` and the
    caller falls back to the platform keys for that turn.
    """
    system_prompt = (
        f"{instruction}\n\n"
        "Respond ONLY with a valid JSON object matching this JSON schema:\n"
        f"{json.dumps(schema.model_json_schema())}"
    )
    if credential.provider == "gemini":
        return await _gemini_text(
            credential.api_key,
            credential.model,
            system_instruction=system_prompt,
            parts=parts,
            json_mode=True,
        )
    text_parts = [p.text for p in parts if getattr(p, "text", None)]
    if len(text_parts) != len(parts):
        raise ByokError(
            "This turn includes a file the connected provider cannot read in lockedin.",
            code="unsupported_parts",
            status_code=503,
        )
    return await _chat_completion(
        credential.provider,
        credential.api_key,
        credential.model,
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": "\n\n".join(text_parts)},
        ],
        # OpenRouter models vary in response_format support; the schema
        # prompt plus server-side validation covers it, with platform
        # fallback if the reply is not valid JSON.
        json_mode=credential.provider in ("groq", "openai"),
    )
