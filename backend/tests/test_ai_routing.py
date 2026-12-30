"""Automatic AI key routing: own primary, own fallback, platform
Gemini, platform Groq. No student action, no long retry delays."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from google.genai import types
from pydantic import BaseModel

from app.agents import runtime
from app.services import byok, embeddings


class _Reply(BaseModel):
    answer: str


def _agent(name="study_tutor"):
    return runtime.build_structured_agent(
        name=name,
        model="gemini-test",
        description="test",
        instruction="Answer.",
        output_schema=_Reply,
    )


def _credential(slot, provider):
    return byok.ByokCredential(
        provider=provider,
        model="test-model",
        api_key=f"fake-{slot}-key",
        last4="1234",
        slot=slot,
    )


def test_structured_routing_order_is_automatic(db, monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "platform-test-key")
    monkeypatch.setattr("app.auth.get_db", lambda: db)
    monkeypatch.setattr(byok, "encryption_configured", lambda: True)
    monkeypatch.setattr(
        byok,
        "load_credentials",
        lambda _db, _uid: [_credential("primary", "gemini"), _credential("fallback", "groq")],
    )
    order = []

    async def own_keys_fail(credential, *, instruction, parts, schema):
        order.append(f"own_{credential.slot}")
        raise byok.ByokError("quota", code="provider_quota", status_code=429)

    async def platform_gemini_fails(agent, parts, user_id):
        order.append("platform_gemini")
        raise RuntimeError("429 RESOURCE_EXHAUSTED")

    async def platform_groq_works(agent, parts, schema):
        order.append("platform_groq")
        return json.dumps({"answer": "from platform groq"})

    monkeypatch.setattr(byok, "complete_structured", own_keys_fail)
    monkeypatch.setattr(runtime, "_candidate_models", lambda _m: ["gemini-test"])
    monkeypatch.setattr(runtime, "_run_once", platform_gemini_fails)
    monkeypatch.setattr(runtime, "_run_groq_fallback", platform_groq_works)

    result = asyncio.run(
        runtime.run_structured_agent(_agent(), [types.Part(text="q")], _Reply, "alice")
    )
    assert result.answer == "from platform groq"
    assert order == ["own_primary", "own_fallback", "platform_gemini", "platform_groq"]


def test_platform_auth_error_goes_straight_to_groq(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "platform-test-key")
    attempts = []

    async def auth_fails(agent, parts, user_id):
        attempts.append("gemini")
        raise RuntimeError("403 PERMISSION_DENIED")

    async def groq_works(agent, parts, schema):
        attempts.append("groq")
        return json.dumps({"answer": "ok"})

    monkeypatch.setattr(runtime, "_candidate_models", lambda _m: ["gemini-test"])
    monkeypatch.setattr(runtime, "_run_once", auth_fails)
    monkeypatch.setattr(runtime, "_run_groq_fallback", groq_works)
    result = asyncio.run(
        runtime.run_structured_agent(_agent(), [types.Part(text="q")], _Reply, "alice")
    )
    assert result.answer == "ok"
    assert attempts == ["gemini", "groq"]


def _embed_client(order, label, *, fail=False):
    class FakeModels:
        async def embed_content(self, **kwargs):
            order.append((label, kwargs["model"], kwargs["config"].output_dimensionality))
            if fail:
                raise RuntimeError("429 RESOURCE_EXHAUSTED")
            return SimpleNamespace(
                embeddings=[SimpleNamespace(values=[0.1] * 768) for _ in kwargs["contents"]]
            )

    return SimpleNamespace(aio=SimpleNamespace(models=FakeModels()))


def test_embedding_routing_skips_groq_and_uses_platform_last(db, monkeypatch):
    monkeypatch.setattr(byok, "encryption_configured", lambda: True)
    monkeypatch.setattr(
        byok,
        "load_credentials",
        lambda _db, _uid: [_credential("primary", "gemini"), _credential("fallback", "groq")],
    )
    order = []
    monkeypatch.setattr(
        embeddings, "_client_for_key", lambda _key: _embed_client(order, "own_primary", fail=True)
    )
    monkeypatch.setattr(embeddings, "get_client", lambda: _embed_client(order, "platform"))

    vecs = asyncio.run(embeddings.embed_texts(["hello"], db=db, uid="alice"))
    assert len(vecs[0]) == 768
    # Primary Gemini tried once (quota, no same-key retry), Groq fallback
    # skipped because it cannot embed, platform Gemini served.
    assert [label for label, _model, _dims in order] == ["own_primary", "platform"]
    assert all(model == "gemini-embedding-001" and dims == 768 for _l, model, dims in order)


def test_embedding_fallback_gemini_key_serves_before_platform(db, monkeypatch):
    monkeypatch.setattr(byok, "encryption_configured", lambda: True)
    monkeypatch.setattr(
        byok,
        "load_credentials",
        lambda _db, _uid: [_credential("primary", "groq"), _credential("fallback", "gemini")],
    )
    order = []
    monkeypatch.setattr(
        embeddings, "_client_for_key", lambda _key: _embed_client(order, "own_fallback")
    )
    monkeypatch.setattr(
        embeddings, "get_client", lambda: _embed_client(order, "platform", fail=True)
    )

    vecs = asyncio.run(embeddings.embed_texts(["hello"], db=db, uid="alice"))
    assert len(vecs[0]) == 768
    assert [label for label, _m, _d in order] == ["own_fallback"]


def test_moderation_stays_platform_only(db, monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "platform-test-key")
    monkeypatch.setattr("app.auth.get_db", lambda: db)
    monkeypatch.setattr(byok, "encryption_configured", lambda: True)
    monkeypatch.setattr(
        byok, "load_credentials", lambda _db, _uid: [_credential("primary", "gemini")]
    )
    called = []

    async def own_key(credential, *, instruction, parts, schema):
        called.append(credential.slot)
        return json.dumps({"answer": "own key must not serve moderation"})

    async def platform(agent, parts, user_id):
        return json.dumps({"answer": "platform moderation"})

    monkeypatch.setattr(byok, "complete_structured", own_key)
    monkeypatch.setattr(runtime, "_candidate_models", lambda _m: ["gemini-test"])
    monkeypatch.setattr(runtime, "_run_once", platform)
    result = asyncio.run(
        runtime.run_structured_agent(
            _agent(name="moderation"), [types.Part(text="x")], _Reply, "alice"
        )
    )
    assert result.answer == "platform moderation"
    assert called == []
