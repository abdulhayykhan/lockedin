"""Run the real ADK Runner path with a fake model, so the structured-output plumbing is
verified without a Gemini key."""

import asyncio
import json
from typing import AsyncGenerator

import pytest
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from app.agents import lecture_digest, organizer, runtime
from app.models.vault import LectureDigestResult, OrganizerResult


class FakeLlm(BaseLlm):
    """Returns a fixed text reply and records the request it received."""

    reply: str = ""
    seen_parts: list = []

    async def generate_content_async(self, llm_request, stream: bool = False) -> AsyncGenerator[LlmResponse, None]:
        for content in llm_request.contents:
            self.seen_parts.extend(content.parts or [])
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text=self.reply)]))


@pytest.fixture(autouse=True)
def fake_key(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key-not-real")


def _with_model(agent, reply):
    agent.model = FakeLlm(model="fake", reply=reply, seen_parts=[])
    return agent


def test_structured_output_is_validated():
    reply = json.dumps(
        {"courseId": "CS2001", "week": 3, "title": "Stacks", "tags": ["Stack"], "category": "slides", "confidence": 0.8}
    )
    agent = _with_model(organizer.build_agent(), reply)
    pdf_part = types.Part.from_bytes(data=b"%PDF-1.4 fake", mime_type="application/pdf")
    result = asyncio.run(
        runtime.run_structured_agent(agent, [types.Part(text="ctx"), pdf_part], OrganizerResult, "u1")
    )
    assert isinstance(result, OrganizerResult)
    assert result.courseId == "CS2001" and result.tags == ["stack"]
    # The file bytes reached the model.
    assert any(p.inline_data and p.inline_data.mime_type == "application/pdf" for p in agent.model.seen_parts)


def test_invalid_output_raises_agent_output_error():
    agent = _with_model(lecture_digest.build_agent(), "not json at all")
    with pytest.raises(Exception) as info:
        asyncio.run(runtime.run_structured_agent(agent, [types.Part(text="x")], LectureDigestResult, "u1"))
    assert isinstance(info.value, (runtime.AgentOutputError, ValueError))


def test_organizer_run_drops_unknown_course(monkeypatch):
    reply = json.dumps({"courseId": "HACKED", "week": 2, "title": "t", "category": "notes"})
    real_build = organizer.build_agent
    monkeypatch.setattr(organizer, "build_agent", lambda: _with_model(real_build(), reply))
    result = asyncio.run(
        organizer.run([types.Part(text="x")], [{"id": "CS2001", "code": "CS2001", "title": "DS"}], None, None, {}, "u1")
    )
    assert result.courseId is None and result.week == 2
