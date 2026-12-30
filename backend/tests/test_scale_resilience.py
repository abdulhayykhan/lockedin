"""Tests for 100-200 user scaling optimizations: scoped retrieval and LLM fallback."""

import asyncio
import json

import pytest
from google.genai import types

from app.agents import organizer, runtime
from app.config import get_settings
from app.models.vault import OrganizerResult
from app.services import retrieval
from tests.conftest import UNI, seed_basic


@pytest.fixture(autouse=True)
def _clean_settings_cache(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_retrieval_batches_chunks_by_accessible_items_and_skips_unrelated(db, monkeypatch):
    seed_basic(db)
    vault = db.collection("vaultItems")
    chunks = db.collection("chunks")

    vault.document("item-own").set(
        {"uid": "alice", "uniId": UNI, "courseId": "CS2001", "visibility": "private", "title": "AVL Notes", "chunkCount": 0}
    )
    vault.document("item-other-course").set(
        {"uid": "bob", "uniId": UNI, "courseId": "CS2005", "visibility": "university", "title": "SQL Joins"}
    )
    vault.document("item-other-private").set(
        {"uid": "bob", "uniId": UNI, "courseId": "CS2001", "visibility": "private", "title": "Bob Secret"}
    )

    chunks.document("c1").set({"itemId": "item-own", "uniId": UNI, "text": "AVL tree rotations"})
    chunks.document("c2").set({"itemId": "item-other-course", "uniId": UNI, "text": "SQL rotations"})
    chunks.document("c3").set({"itemId": "item-other-private", "uniId": UNI, "text": "Bob secret rotations"})

    # No chunk has embeddings, so embedding API shouldn't even be invoked.
    called_embed = False

    async def _no_embed(*_args, **_kwargs):
        nonlocal called_embed
        called_embed = True
        return []

    monkeypatch.setattr(retrieval.embeddings, "embed_texts", _no_embed)

    passages = asyncio.run(
        retrieval.retrieve_study_context(
            db, uid="alice", uni_id=UNI, section_ids=[], course_id="CS2001", query="rotations"
        )
    )
    assert [p["itemId"] for p in passages] == ["item-own"]
    assert called_embed is False


def test_runtime_retries_and_falls_back_on_transient_errors(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key-not-real")
    s = get_settings()
    monkeypatch.setattr(s, "gemini_fast_model", "gemini-fast-test")
    monkeypatch.setattr(s, "gemini_fallback_model", "gemini-fallback-test")

    seen_models: list[str] = []

    async def fake_sleep(_sec):
        return None

    async def fake_run_once(agent, _parts, _user_id):
        seen_models.append(str(agent.model))
        if agent.model != "gemini-fallback-test":
            raise RuntimeError("503 UNAVAILABLE: high demand")
        return json.dumps(
            {"courseId": "CS2001", "week": 1, "title": "Arrays", "tags": ["arrays"], "category": "notes", "confidence": 0.9}
        )

    monkeypatch.setattr(runtime.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(runtime, "_run_once", fake_run_once)

    agent = organizer.build_agent()
    agent.model = "gemini-pro-test"
    result = asyncio.run(
        runtime.run_structured_agent(agent, [types.Part(text="notes")], OrganizerResult, "u1")
    )

    assert result.title == "Arrays"
    # One short network retry total, then straight through the sibling
    # models with no repeated waiting; restored original model.
    assert seen_models == [
        "gemini-pro-test",
        "gemini-pro-test",
        "gemini-fast-test",
        "gemini-fallback-test",
    ]
    assert agent.model == "gemini-pro-test"


def test_embeddings_quota_error_is_not_retried_on_same_key(monkeypatch):
    from types import SimpleNamespace
    from app.services import embeddings

    monkeypatch.setenv("GOOGLE_API_KEY", "test-key-not-real")
    attempts = 0

    async def fake_sleep(_sec):
        return None

    class FakeModels:
        async def embed_content(self, **_kwargs):
            nonlocal attempts
            attempts += 1
            if attempts < 2:
                raise RuntimeError("429 RESOURCE_EXHAUSTED")
            return SimpleNamespace(embeddings=[SimpleNamespace(values=[0.1, 0.2])])

    monkeypatch.setattr(embeddings.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(embeddings, "get_client", lambda: SimpleNamespace(aio=SimpleNamespace(models=FakeModels())))

    # Quota errors move to the next key immediately; with no other key
    # configured the error surfaces after exactly one attempt.
    with pytest.raises(RuntimeError, match="RESOURCE_EXHAUSTED"):
        asyncio.run(embeddings.embed_texts(["hello"]))
    assert attempts == 1


def test_chunk_text_caps_at_200_chunks():
    from app.services import chunking

    long_text = ("Paragraph of lecture notes about distributed databases. " * 2000).strip()
    chunks = chunking.chunk_text(long_text)
    assert len(chunks) <= 200


def test_jobs_accepts_vercel_cron_bearer_secret(client, tracker_setup, monkeypatch):
    secret = "vercel-cron-secret-0123456789abcdef"
    monkeypatch.setattr(get_settings(), "cron_secret", secret)

    r_bad = client.post("/api/jobs/reminder", headers={"Authorization": "Bearer wrong"})
    assert r_bad.status_code == 403

    r_ok = client.post("/api/jobs/reminder", headers={"Authorization": f"Bearer {secret}"})
    assert r_ok.status_code == 200
    assert r_ok.json()["job"] == "reminder"


def test_runtime_falls_back_to_groq_when_gemini_exhausted(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key-not-real")
    s = get_settings()
    monkeypatch.setattr(s, "gemini_fast_model", "gemini-fast-test")
    monkeypatch.setattr(s, "gemini_fallback_model", "gemini-fallback-test")
    monkeypatch.setattr(s, "groq_api_key", "gsk_test_not_real")
    monkeypatch.setattr(s, "groq_fallback_model", "openai/gpt-oss-20b")

    async def fake_sleep(_sec):
        return None

    async def always_429(_agent, _parts, _user_id):
        raise RuntimeError("429 RESOURCE_EXHAUSTED")

    class FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "courseId": "CS2001",
                                    "week": 4,
                                    "title": "Heaps",
                                    "tags": ["heaps"],
                                    "category": "notes",
                                    "confidence": 0.85,
                                }
                            )
                        }
                    }
                ]
            }

    seen_urls = []

    class FakeAsyncClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, url, **_kwargs):
            seen_urls.append(url)
            return FakeResp()

    monkeypatch.setattr(runtime.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(runtime, "_run_once", always_429)
    monkeypatch.setattr(runtime.httpx, "AsyncClient", FakeAsyncClient)

    agent = organizer.build_agent()
    agent.model = "gemini-pro-test"
    result = asyncio.run(
        runtime.run_structured_agent(agent, [types.Part(text="Heap lecture notes")], OrganizerResult, "u1")
    )
    assert result.title == "Heaps"
    assert result.courseId == "CS2001"
    assert seen_urls == ["https://api.groq.com/openai/v1/chat/completions"]
