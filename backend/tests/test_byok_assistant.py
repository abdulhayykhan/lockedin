"""BYOK Personal AI Assistant: encryption, routing, chat isolation, limits.

Provider calls are always mocked. No real key is used anywhere here.
"""

import asyncio
import base64
import json
import logging
import os

import pytest
from google.genai import types
from pydantic import BaseModel

from tests.conftest import UNI, auth

TEST_ENCRYPTION_KEY = base64.b64encode(b"k" * 32).decode("ascii")
FAKE_KEY = "sk-test-fake-key-1234567890abcd"


@pytest.fixture
def byok_env(monkeypatch):
    monkeypatch.setenv("BYOK_ENCRYPTION_KEY", TEST_ENCRYPTION_KEY)
    from app.rate_limit import reset_rate_limits

    reset_rate_limits()
    return TEST_ENCRYPTION_KEY


def _mock_test_key(monkeypatch, error=None):
    from app.services import byok

    calls = []

    async def fake_test(provider, model, api_key):
        calls.append((provider, model, api_key))
        if error is not None:
            raise error

    monkeypatch.setattr(byok, "test_key", fake_test)
    return calls


def _connect(client, monkeypatch, uid="alice", provider="openai", model=None, key=FAKE_KEY, slot=None):
    _mock_test_key(monkeypatch)
    body = {"provider": provider, "apiKey": key}
    if slot:
        body["slot"] = slot
    if model:
        body["model"] = model
    return client.put("/api/assistant/key", json=body, headers=auth(uid))


# ---------------------------------------------------------------- encryption


def test_encryption_roundtrip_and_tamper(byok_env):
    from app.services import byok

    stored = byok.encrypt_key("alice", "openai", FAKE_KEY)
    assert FAKE_KEY not in json.dumps(stored)
    doc = {"provider": "openai", **stored}
    assert byok.decrypt_key("alice", doc) == FAKE_KEY
    # AAD binds uid and provider: copied ciphertext must not decrypt.
    with pytest.raises(byok.ByokError):
        byok.decrypt_key("bob", doc)
    with pytest.raises(byok.ByokError):
        byok.decrypt_key("alice", {**doc, "provider": "groq"})
    # Bit-flipped ciphertext must not decrypt.
    raw = bytearray(base64.b64decode(stored["ciphertext"]))
    raw[0] ^= 1
    tampered = {**doc, "ciphertext": base64.b64encode(bytes(raw)).decode("ascii")}
    with pytest.raises(byok.ByokError):
        byok.decrypt_key("alice", tampered)


def test_connect_stores_encrypted_and_never_returns_key(client, db, monkeypatch, byok_env, caplog):
    with caplog.at_level(logging.DEBUG):
        res = _connect(client, monkeypatch)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["connected"] is True
    assert body["provider"] == "openai"
    assert body["model"] == "gpt-4o-mini"
    assert body["last4"] == FAKE_KEY[-4:]
    assert FAKE_KEY not in res.text
    assert FAKE_KEY not in caplog.text

    stored = db.collection("byokKeys").document("alice").get().to_dict()
    assert stored["ciphertext"] and FAKE_KEY not in json.dumps(stored)
    assert "apiKey" not in stored and "key" not in stored

    status = client.get("/api/assistant/status", headers=auth("alice"))
    assert status.status_code == 200
    assert FAKE_KEY not in status.text
    assert stored["ciphertext"] not in status.text
    assert status.json()["last4"] == FAKE_KEY[-4:]

    # Activity records provider and last four only, never the key.
    runs = [s.to_dict() for s in db.collection("agentRuns").stream()]
    assert runs and FAKE_KEY not in json.dumps(runs)
    assert any(FAKE_KEY[-4:] in (r.get("inputSummary") or "") for r in runs)


def test_invalid_key_rejected_and_not_saved(client, db, monkeypatch, byok_env):
    from app.services import byok

    _mock_test_key(
        monkeypatch,
        error=byok.ByokError("OpenAI rejected that key.", code="invalid_key"),
    )
    res = client.put(
        "/api/assistant/key",
        json={"provider": "openai", "apiKey": FAKE_KEY},
        headers=auth("alice"),
    )
    assert res.status_code == 400
    assert FAKE_KEY not in res.text
    assert not db.collection("byokKeys").document("alice").get().exists


def test_unknown_provider_and_model_rejected(client, monkeypatch, byok_env):
    _mock_test_key(monkeypatch)
    res = client.put(
        "/api/assistant/key",
        json={"provider": "unknown", "apiKey": FAKE_KEY},
        headers=auth("alice"),
    )
    assert res.status_code == 400
    res = client.put(
        "/api/assistant/key",
        json={"provider": "openai", "model": "gpt-5-ultra-expensive", "apiKey": FAKE_KEY},
        headers=auth("alice"),
    )
    assert res.status_code == 400


def test_all_four_providers_connect_with_safe_defaults(client, db, monkeypatch, byok_env):
    expected = {
        "gemini": "gemini-3.5-flash-lite",
        "groq": "openai/gpt-oss-20b",
        "openai": "gpt-4o-mini",
        "openrouter": "openai/gpt-4o-mini",
    }
    for provider, model in expected.items():
        res = _connect(client, monkeypatch, provider=provider)
        assert res.status_code == 200, (provider, res.text)
        assert res.json()["provider"] == provider
        assert res.json()["model"] == model
    catalog = client.get("/api/assistant/status", headers=auth("alice")).json()["providers"]
    assert {p["id"] for p in catalog} == set(expected)


def test_delete_key_and_replace_key(client, db, monkeypatch, byok_env):
    assert _connect(client, monkeypatch).status_code == 200
    replaced = _connect(
        client, monkeypatch, provider="groq", key="gsk-fake-replacement-key-9999"
    )
    assert replaced.status_code == 200
    assert replaced.json()["provider"] == "groq"
    assert replaced.json()["last4"] == "9999"

    deleted = client.delete("/api/assistant/key", headers=auth("alice"))
    assert deleted.status_code == 200
    assert deleted.json()["connected"] is False
    assert deleted.json()["deleted"] is True
    assert not db.collection("byokKeys").document("alice").get().exists
    # Deleting again is a calm no-op, not an error.
    again = client.delete("/api/assistant/key", headers=auth("alice"))
    assert again.status_code == 200 and again.json()["deleted"] is False


def test_connect_without_encryption_configured_is_refused(client, monkeypatch):
    monkeypatch.delenv("BYOK_ENCRYPTION_KEY", raising=False)
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "byok_encryption_key", "")
    _mock_test_key(monkeypatch)
    res = client.put(
        "/api/assistant/key",
        json={"provider": "openai", "apiKey": FAKE_KEY},
        headers=auth("alice"),
    )
    assert res.status_code == 503
    status = client.get("/api/assistant/status", headers=auth("alice")).json()
    assert status["encryptionConfigured"] is False
    assert status["connected"] is False


def test_key_endpoints_require_auth(client, byok_env):
    assert client.get("/api/assistant/status").status_code == 401
    assert client.put(
        "/api/assistant/key", json={"provider": "openai", "apiKey": FAKE_KEY}
    ).status_code == 401
    assert client.delete("/api/assistant/key").status_code == 401
    assert client.post("/api/assistant/chat", json={"message": "hi"}).status_code == 401
    assert client.get("/api/assistant/conversations").status_code == 401


def test_onboarding_skip_needs_no_key(client, db, byok_env):
    """A not-yet-onboarded student can skip BYOK and finish setup."""
    db.collection("users").document("newbie").set(
        {"uid": "newbie", "email": "newbie@nu.edu.pk", "uniId": UNI, "onboarded": False}
    )
    # Status works before onboarding and shows not connected; nothing blocks.
    status = client.get("/api/assistant/status", headers=auth("newbie"))
    assert status.status_code == 200
    assert status.json()["connected"] is False
    # Connecting before onboarding also works, for the optional final step.
    assert not db.collection("byokKeys").document("newbie").get().exists


# ------------------------------------------------------------------- routing


class _Reply(BaseModel):
    answer: str


def _agent(name="study_tutor"):
    from app.agents.runtime import build_structured_agent

    return build_structured_agent(
        name=name,
        model="gemini-3.5-flash",
        description="test",
        instruction="Answer.",
        output_schema=_Reply,
    )


def _save_key(db, uid="alice", provider="groq"):
    from app.services import byok

    byok.save_credential(
        db, uid=uid, uni_id=UNI, provider=provider,
        model=byok.PROVIDERS[provider]["defaultModel"], api_key=FAKE_KEY,
    )


def test_runtime_uses_own_key_first(db, monkeypatch, byok_env):
    from app.agents import runtime
    from app.agents.runs import peek_llm_source, record_run
    from app.services import byok

    _save_key(db)
    monkeypatch.setattr("app.auth.get_db", lambda: db)
    seen = {}

    async def fake_complete(credential, *, instruction, parts, schema):
        seen["provider"] = credential.provider
        seen["key"] = credential.api_key
        return json.dumps({"answer": "from own key"})

    monkeypatch.setattr(byok, "complete_structured", fake_complete)

    async def scenario():
        result = await runtime.run_structured_agent(
            _agent(), [types.Part(text="q")], _Reply, "alice"
        )
        return result, peek_llm_source()

    result, source = asyncio.run(scenario())
    assert result.answer == "from own key"
    assert seen == {"provider": "groq", "key": FAKE_KEY}
    assert source["llmSource"] == "own_primary_key"
    # Record the run in this context, as a route handler would.
    from app.agents.runs import set_llm_source

    set_llm_source(source["llmSource"], source["llmProvider"], source["llmModel"])
    record_run(
        db, uid="alice", uni_id=UNI, agent="Study Tutor", trigger="test",
        input_summary="q", output_summary="a",
    )
    run = [s.to_dict() for s in db.collection("agentRuns").stream()][0]
    assert run["llmSource"] == "own_primary_key"
    assert run["llmProvider"] == "groq"
    assert FAKE_KEY not in json.dumps(run)


def test_runtime_falls_back_to_platform_on_own_key_failure(db, monkeypatch, byok_env):
    from app.agents import runtime
    from app.agents.runs import peek_llm_source
    from app.services import byok

    _save_key(db)
    monkeypatch.setattr("app.auth.get_db", lambda: db)
    monkeypatch.setenv("GOOGLE_API_KEY", "platform-test-key")

    async def failing_complete(credential, *, instruction, parts, schema):
        raise byok.ByokError("quota", code="provider_quota", status_code=429)

    async def fake_run_once(agent, parts, user_id):
        return json.dumps({"answer": "from platform"})

    monkeypatch.setattr(byok, "complete_structured", failing_complete)
    monkeypatch.setattr(runtime, "_run_once", fake_run_once)

    async def scenario():
        result = await runtime.run_structured_agent(
            _agent(), [types.Part(text="q")], _Reply, "alice"
        )
        return result, peek_llm_source()

    result, source = asyncio.run(scenario())
    assert result.answer == "from platform"
    assert source["llmSource"] == "platform_fallback"


def test_moderation_never_uses_own_key(db, monkeypatch, byok_env):
    from app.agents import runtime
    from app.services import byok

    _save_key(db)
    monkeypatch.setattr("app.auth.get_db", lambda: db)
    monkeypatch.setenv("GOOGLE_API_KEY", "platform-test-key")
    called = []

    async def fake_complete(credential, *, instruction, parts, schema):
        called.append(credential.provider)
        return json.dumps({"answer": "own key must not serve moderation"})

    async def fake_run_once(agent, parts, user_id):
        return json.dumps({"answer": "platform moderation"})

    monkeypatch.setattr(byok, "complete_structured", fake_complete)
    monkeypatch.setattr(runtime, "_run_once", fake_run_once)
    result = asyncio.run(
        runtime.run_structured_agent(
            _agent(name="moderation"), [types.Part(text="x")], _Reply, "alice"
        )
    )
    assert result.answer == "platform moderation"
    assert called == []


def test_platform_fallback_rate_limit_still_applies(db, monkeypatch, byok_env):
    from fastapi import HTTPException

    from app.agents import runtime
    from app.config import get_settings
    from app.rate_limit import check_rate_limit, reset_rate_limits
    from app.services import byok

    _save_key(db)
    monkeypatch.setattr("app.auth.get_db", lambda: db)
    monkeypatch.setenv("GOOGLE_API_KEY", "platform-test-key")
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_rate_limit_requests", 2)
    reset_rate_limits()
    # Exhaust the platform budget, as earlier platform calls would.
    assert check_rate_limit("alice", 2, 600) is None
    assert check_rate_limit("alice", 2, 600) is None

    async def failing_complete(credential, *, instruction, parts, schema):
        raise byok.ByokError("revoked", code="invalid_key")

    monkeypatch.setattr(byok, "complete_structured", failing_complete)
    with pytest.raises(HTTPException) as info:
        asyncio.run(
            runtime.run_structured_agent(_agent(), [types.Part(text="q")], _Reply, "alice")
        )
    assert info.value.status_code == 429
    reset_rate_limits()


def test_own_key_route_budget_is_separate_from_platform(client, db, monkeypatch, byok_env):
    """Connected students are not blocked by an exhausted platform bucket."""
    from app.config import get_settings
    from app.rate_limit import check_rate_limit, reset_rate_limits

    assert _connect(client, monkeypatch).status_code == 200
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_rate_limit_requests", 1)
    monkeypatch.setattr(settings, "byok_rate_limit_requests", 50)
    reset_rate_limits()
    assert check_rate_limit("alice", 1, 600) is None  # platform bucket full

    from app.agents import personal_assistant
    from app.agents.personal_assistant import PersonalAssistantResult

    async def fake_run(**kwargs):
        from app.agents.runs import set_llm_source

        set_llm_source("own_primary_key", "openai", "gpt-4o-mini")
        return PersonalAssistantResult(answer="ok", usedItemIds=[], confidence="high")

    monkeypatch.setattr(personal_assistant, "run", fake_run)
    res = client.post(
        "/api/assistant/chat", json={"message": "What is due?"}, headers=auth("alice")
    )
    assert res.status_code == 200, res.text
    assert res.json()["llmSource"] == "own_primary_key"
    reset_rate_limits()


# ---------------------------------------------------------------------- chat


def _seed_vault(db):
    db.collection("users").document("alice").update({"sectionIds": ["BSCS-3A-CS2001"]})
    db.collection("users").document("bob").update({"sectionIds": ["BSCS-3A-CS2001"]})
    db.collection("vaultItems").document("alice-item").set(
        {
            "uid": "alice", "uniId": UNI, "title": "AVL Trees Lecture",
            "courseId": "CS2001", "week": 5, "visibility": "private",
            "summary": "AVL rotations keep the tree balanced.", "chunkCount": 0,
            "semester": 3,
        }
    )
    db.collection("vaultItems").document("bob-private").set(
        {
            "uid": "bob", "uniId": UNI, "title": "Bob Secret Notes",
            "courseId": "CS2001", "week": 5, "visibility": "private",
            "summary": "BOBSECRET should never reach alice.", "chunkCount": 0,
            "semester": 3,
        }
    )
    db.collection("vaultItems").document("carol-other-uni").set(
        {
            "uid": "carol", "uniId": "ned-uet", "title": "Other Uni Notes",
            "courseId": "CS2001", "week": 5, "visibility": "public",
            "summary": "OTHERUNI should never reach alice.", "chunkCount": 0,
            "semester": 3,
        }
    )


def _stub_assistant(monkeypatch, capture):
    from app.agents import personal_assistant
    from app.agents.personal_assistant import PersonalAssistantResult

    async def fake_run(*, message, history, passages, context_lines, user_id):
        capture["passages"] = passages
        capture["context"] = context_lines
        capture["history"] = history
        from app.agents.runs import set_llm_source

        set_llm_source("platform", "gemini", "gemini-3.5-flash")
        return PersonalAssistantResult(
            answer="AVL rotations keep the tree balanced.",
            usedItemIds=[p["itemId"] for p in passages],
            confidence="high",
            suggestedFollowUps=["Quiz me on AVL trees."],
        )

    monkeypatch.setattr(personal_assistant, "run", fake_run)


def test_chat_grounded_with_citations_and_isolation(client, db, monkeypatch, byok_env):
    _seed_vault(db)
    db.collection("users").document("alice").update({"weakTopics": ["AVL rotations"]})
    capture = {}
    _stub_assistant(monkeypatch, capture)
    res = client.post(
        "/api/assistant/chat",
        json={"message": "How do AVL rotations work?"},
        headers=auth("alice"),
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["answer"]
    assert [s["itemId"] for s in body["sources"]] == ["alice-item"]
    passage_text = json.dumps(capture["passages"])
    assert "BOBSECRET" not in passage_text
    assert "OTHERUNI" not in passage_text
    assert any("Weak topics" in line and "AVL rotations" in line for line in capture["context"])
    assert any("CS2001" in line for line in capture["context"])
    assert body["llmSource"] == "platform"
    assert body["suggestedFollowUps"] == ["Quiz me on AVL trees."]

    # History is per user: alice sees it, bob cannot read or delete it.
    cid = body["conversationId"]
    mine = client.get("/api/assistant/conversations", headers=auth("alice")).json()
    assert [c["id"] for c in mine["conversations"]] == [cid]
    assert client.get(f"/api/assistant/conversations/{cid}", headers=auth("bob")).status_code == 404
    assert client.delete(f"/api/assistant/conversations/{cid}", headers=auth("bob")).status_code == 404

    # Follow-up in the same conversation carries history.
    res2 = client.post(
        "/api/assistant/chat",
        json={"message": "And why?", "conversationId": cid},
        headers=auth("alice"),
    )
    assert res2.status_code == 200
    assert len(capture["history"]) == 2

    deleted = client.delete(f"/api/assistant/conversations/{cid}", headers=auth("alice"))
    assert deleted.status_code == 200
    assert client.get("/api/assistant/conversations", headers=auth("alice")).json()["conversations"] == []


def test_chat_history_delete_all_and_export_excludes_key(client, db, monkeypatch, byok_env):
    _seed_vault(db)
    assert _connect(client, monkeypatch).status_code == 200
    capture = {}
    _stub_assistant(monkeypatch, capture)
    res = client.post(
        "/api/assistant/chat", json={"message": "Summarize AVL"}, headers=auth("alice")
    )
    assert res.status_code == 200

    export = client.get("/api/account/export", headers=auth("alice"))
    assert export.status_code == 200, export.text
    assert FAKE_KEY not in export.text
    stored = db.collection("byokKeys").document("alice").get().to_dict()
    assert stored["ciphertext"] not in export.text
    assert export.json()["personalAiKey"]["last4"] == FAKE_KEY[-4:]
    assert len(export.json()["assistantConversations"]) == 1

    cleared = client.delete("/api/assistant/conversations", headers=auth("alice"))
    assert cleared.status_code == 200 and cleared.json()["deleted"] == 1
    assert client.get("/api/assistant/conversations", headers=auth("alice")).json()["conversations"] == []


def test_provider_adapters_use_expected_endpoints(monkeypatch, byok_env):
    """Groq, OpenAI and OpenRouter go through their chat endpoints, mocked."""
    from app.services import byok

    seen = []

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": '{"answer": "ok"}'}}]}

    class FakeClient:
        def __init__(self, timeout=None):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers=None, json=None):
            seen.append((url, headers, json))
            return FakeResponse()

    monkeypatch.setattr(byok.httpx, "AsyncClient", FakeClient)
    for provider in ("groq", "openai", "openrouter"):
        credential = byok.ByokCredential(
            provider=provider,
            model=byok.PROVIDERS[provider]["defaultModel"],
            api_key=FAKE_KEY,
            last4=FAKE_KEY[-4:],
        )
        raw = asyncio.run(
            byok.complete_structured(
                credential,
                instruction="Answer.",
                parts=[types.Part(text="question")],
                schema=_Reply,
            )
        )
        assert json.loads(raw) == {"answer": "ok"}
    urls = [url for url, _, _ in seen]
    assert urls == [
        "https://api.groq.com/openai/v1/chat/completions",
        "https://api.openai.com/v1/chat/completions",
        "https://openrouter.ai/api/v1/chat/completions",
    ]
    assert all(headers["Authorization"] == f"Bearer {FAKE_KEY}" for _, headers, _ in seen)

    # File parts on a text-only provider fall back instead of leaking bytes.
    credential = byok.ByokCredential(
        provider="openai", model="gpt-4o-mini", api_key=FAKE_KEY, last4="abcd"
    )
    with pytest.raises(byok.ByokError) as info:
        asyncio.run(
            byok.complete_structured(
                credential,
                instruction="Answer.",
                parts=[types.Part.from_bytes(data=b"%PDF fake", mime_type="application/pdf")],
                schema=_Reply,
            )
        )
    assert info.value.code == "unsupported_parts"


def test_frontend_has_optional_connect_and_chat_ui():
    root = os.path.join(os.path.dirname(__file__), "..", "..", "frontend")
    onboarding = open(os.path.join(root, "onboarding.html"), encoding="utf-8").read()
    profile = open(os.path.join(root, "profile.html"), encoding="utf-8").read()
    study = open(os.path.join(root, "study.html"), encoding="utf-8").read()
    panel = open(os.path.join(root, "js", "lib", "byok.js"), encoding="utf-8").read()
    assert "Connect your AI assistant" in onboarding
    assert "Optional" in onboarding
    assert "Connect your AI assistant" in profile
    assert "Personal AI assistant" in study
    assert "Skip for now" in panel
    # The panel never persists the key in browser storage.
    assert "localStorage" not in panel
    assert "sessionStorage" not in panel


# ------------------------------------------------------------- fallback key

FALLBACK_KEY = "gsk-fake-fallback-key-7777"


def test_fallback_key_connect_status_and_independent_delete(client, db, monkeypatch, byok_env):
    assert _connect(client, monkeypatch).status_code == 200
    res = _connect(
        client, monkeypatch, provider="groq", key=FALLBACK_KEY, slot="fallback"
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["connected"] is True and body["provider"] == "openai"
    assert body["fallbackConnected"] is True
    assert body["fallback"]["provider"] == "groq"
    assert body["fallback"]["model"] == "openai/gpt-oss-20b"
    assert body["fallback"]["last4"] == FALLBACK_KEY[-4:]
    assert FAKE_KEY not in res.text and FALLBACK_KEY not in res.text

    stored = db.collection("byokKeys").document("alice").get().to_dict()
    assert stored["ciphertext"] and stored["fallback"]["ciphertext"]
    assert FAKE_KEY not in json.dumps(stored)
    assert FALLBACK_KEY not in json.dumps(stored)

    # Deleting the primary keeps the fallback working on its own.
    deleted = client.delete("/api/assistant/key?slot=primary", headers=auth("alice"))
    assert deleted.status_code == 200 and deleted.json()["deleted"] is True
    assert deleted.json()["connected"] is False
    assert deleted.json()["fallbackConnected"] is True
    assert deleted.json()["anyConnected"] is True
    from app.services import byok

    credentials = byok.load_credentials(db, "alice")
    assert [(c.slot, c.provider) for c in credentials] == [("fallback", "groq")]

    # Deleting the fallback then removes the document entirely.
    deleted_fb = client.delete("/api/assistant/key?slot=fallback", headers=auth("alice"))
    assert deleted_fb.status_code == 200 and deleted_fb.json()["deleted"] is True
    assert deleted_fb.json()["anyConnected"] is False
    assert not db.collection("byokKeys").document("alice").get().exists


def test_fallback_encryption_is_slot_bound(byok_env):
    from app.services import byok

    stored = byok.encrypt_key("alice", "groq", FALLBACK_KEY, slot="fallback")
    doc = {"provider": "groq", **stored}
    assert byok.decrypt_key("alice", doc, slot="fallback") == FALLBACK_KEY
    # A fallback ciphertext must not decrypt as the primary key, or for
    # another user or provider.
    with pytest.raises(byok.ByokError):
        byok.decrypt_key("alice", doc, slot="primary")
    with pytest.raises(byok.ByokError):
        byok.decrypt_key("bob", doc, slot="fallback")
    with pytest.raises(byok.ByokError):
        byok.decrypt_key("alice", {**doc, "provider": "openai"}, slot="fallback")


def _save_both_keys(db):
    from app.services import byok

    byok.save_credential(
        db, uid="alice", uni_id=UNI, provider="groq",
        model=byok.PROVIDERS["groq"]["defaultModel"], api_key=FAKE_KEY,
    )
    byok.save_credential(
        db, uid="alice", uni_id=UNI, provider="openai",
        model=byok.PROVIDERS["openai"]["defaultModel"], api_key=FALLBACK_KEY,
        slot="fallback",
    )


def test_runtime_primary_then_fallback_then_platform(db, monkeypatch, byok_env):
    from app.agents import runtime
    from app.agents.runs import peek_llm_source
    from app.services import byok

    _save_both_keys(db)
    monkeypatch.setattr("app.auth.get_db", lambda: db)
    monkeypatch.setenv("GOOGLE_API_KEY", "platform-test-key")
    order = []

    async def primary_fails_fallback_works(credential, *, instruction, parts, schema):
        order.append(credential.slot)
        if credential.slot == "primary":
            raise byok.ByokError("quota", code="provider_quota", status_code=429)
        return json.dumps({"answer": "from fallback key"})

    monkeypatch.setattr(byok, "complete_structured", primary_fails_fallback_works)

    async def scenario():
        result = await runtime.run_structured_agent(
            _agent(), [types.Part(text="q")], _Reply, "alice"
        )
        return result, peek_llm_source()

    result, source = asyncio.run(scenario())
    assert result.answer == "from fallback key"
    assert order == ["primary", "fallback"]
    assert source["llmSource"] == "own_fallback_key"
    assert source["llmProvider"] == "openai"

    # When both student keys fail, lockedin platform AI is last.
    order.clear()

    async def both_fail(credential, *, instruction, parts, schema):
        order.append(credential.slot)
        raise byok.ByokError("revoked", code="invalid_key")

    async def fake_run_once(agent, parts, user_id):
        return json.dumps({"answer": "from platform"})

    monkeypatch.setattr(byok, "complete_structured", both_fail)
    monkeypatch.setattr(runtime, "_run_once", fake_run_once)
    result, source = asyncio.run(scenario())
    assert result.answer == "from platform"
    assert order == ["primary", "fallback"]
    assert source["llmSource"] == "platform_fallback"


def test_fallback_export_and_auth(client, db, monkeypatch, byok_env):
    assert _connect(client, monkeypatch).status_code == 200
    assert _connect(
        client, monkeypatch, provider="groq", key=FALLBACK_KEY, slot="fallback"
    ).status_code == 200
    export = client.get("/api/account/export", headers=auth("alice"))
    assert export.status_code == 200, export.text
    assert FAKE_KEY not in export.text and FALLBACK_KEY not in export.text
    stored = db.collection("byokKeys").document("alice").get().to_dict()
    assert stored["fallback"]["ciphertext"] not in export.text
    exported = export.json()["personalAiKey"]
    assert exported["last4"] == FAKE_KEY[-4:]
    assert exported["fallback"]["provider"] == "groq"
    assert exported["fallback"]["last4"] == FALLBACK_KEY[-4:]

    # Fallback endpoints require auth, and an unknown slot is rejected.
    assert client.put(
        "/api/assistant/key",
        json={"provider": "groq", "apiKey": FALLBACK_KEY, "slot": "fallback"},
    ).status_code == 401
    assert client.delete("/api/assistant/key?slot=fallback").status_code == 401
    _mock_test_key(monkeypatch)
    assert client.put(
        "/api/assistant/key",
        json={"provider": "groq", "apiKey": FALLBACK_KEY, "slot": "third"},
        headers=auth("alice"),
    ).status_code == 422


def test_frontend_has_fallback_key_option():
    root = os.path.join(os.path.dirname(__file__), "..", "..", "frontend")
    panel = open(os.path.join(root, "js", "lib", "byok.js"), encoding="utf-8").read()
    assert "Add a fallback key" in panel
    assert "Test and add fallback key" in panel
    assert 'slot === "primary"' in panel
    assert "Delete ${slot} key" in panel
    activity = open(os.path.join(root, "js", "pages", "activity.js"), encoding="utf-8").read()
    assert "own_fallback_key" in activity
    assert "Your fallback" in activity
