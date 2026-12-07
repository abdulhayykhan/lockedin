"""Tests for 100-200 user scaling optimizations: scoped retrieval and LLM fallback."""

import asyncio
import json

from google.genai import types

from app.agents import organizer, runtime
from app.config import get_settings
from app.models.vault import OrganizerResult
from app.services import retrieval
from tests.conftest import UNI, seed_basic


def test_retrieval_batches_chunks_by_accessible_items_and_skips_unrelated(db, monkeypatch):
    seed_basic(db)
    vault = db.collection("vaultItems")
    chunks = db.collection("chunks")

    vault.document("item-own").set(
        {"uid": "alice", "uniId": UNI, "courseId": "CS2001", "visibility": "private", "title": "AVL Notes"}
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
    monkeypatch.setenv("GEMINI_FAST_MODEL", "gemini-fast-test")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "gemini-fallback-test")
    get_settings.cache_clear()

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
    # Retried primary twice, fast twice, then succeeded on fallback; restored original model.
    assert seen_models == [
        "gemini-pro-test",
        "gemini-pro-test",
        "gemini-fast-test",
        "gemini-fast-test",
        "gemini-fallback-test",
    ]
    assert agent.model == "gemini-pro-test"
    get_settings.cache_clear()
