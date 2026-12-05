"""Unit tests for chunking, text extraction, run records and agent output schemas."""

import asyncio
import io

import pytest

from app.agents.runs import record_run
from app.models.vault import IngestRequest, LectureDigestResult, OrganizerResult, OutlineParserResult
from app.services import chunking, text_extract
from tests.fakes import FakeFirestore


# ----------------------------------------------------------------- chunking


def test_chunk_empty_text_returns_nothing():
    assert chunking.chunk_text("   \n\n ") == []


def test_short_text_is_one_chunk():
    assert chunking.chunk_text("Hello   world.\n\n\nBye.") == ["Hello world.\n\nBye."]


def test_chunks_respect_size_and_overlap():
    sentences = " ".join(f"Sentence number {i} talks about trees." for i in range(200))
    chunks = chunking.chunk_text(sentences, max_chars=300, overlap=50)
    assert len(chunks) > 5
    assert all(len(c) <= 300 for c in chunks)
    # Consecutive chunks overlap: the start of the next chunk appears at the end of the previous.
    assert chunks[1][:20] in chunks[0]
    # Every sentence is covered.
    joined = " ".join(chunks)
    assert "Sentence number 199" in joined and "Sentence number 0 " in joined


def test_chunking_always_progresses_on_unbroken_text():
    chunks = chunking.chunk_text("x" * 5000, max_chars=1000, overlap=200)
    assert len(chunks) >= 5
    assert all(len(c) <= 1000 for c in chunks)


def test_max_chunks_cap():
    assert len(chunking.chunk_text("word " * 100000, max_chars=100, overlap=0, max_chunks=7)) == 7


@pytest.mark.parametrize("max_chars,overlap", [(0, 0), (100, 100), (100, -1)])
def test_invalid_chunk_settings(max_chars, overlap):
    with pytest.raises(ValueError):
        chunking.chunk_text("abc", max_chars=max_chars, overlap=overlap)


# ----------------------------------------------------------------- text extraction


def test_extract_plain_text():
    assert text_extract.extract_text("héllo".encode(), "text/plain") == "héllo"


def test_extract_docx_and_pptx():
    from docx import Document
    from pptx import Presentation
    from pptx.util import Inches

    doc = Document()
    doc.add_paragraph("Normalization removes redundancy.")
    buf = io.BytesIO()
    doc.save(buf)
    assert "Normalization" in text_extract.extract_text(buf.getvalue(), text_extract.DOCX_MIME)

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    slide.shapes.title.text = "Binary Search Trees"
    slide.shapes.add_textbox(Inches(1), Inches(2), Inches(4), Inches(1)).text_frame.text = "Inorder traversal"
    buf = io.BytesIO()
    prs.save(buf)
    out = text_extract.extract_text(buf.getvalue(), text_extract.PPTX_MIME)
    assert "[Slide 1]" in out and "Binary Search Trees" in out and "Inorder traversal" in out


def test_extract_pdf_text():
    from tests.pdf_fixture import make_pdf

    out = text_extract.extract_text(make_pdf("Week 5 Hashing"), text_extract.PDF_MIME)
    assert "Week 5 Hashing" in out and "[Page 1]" in out


def test_corrupt_file_returns_empty_text():
    assert text_extract.extract_text(b"not a pdf", text_extract.PDF_MIME) == ""
    assert text_extract.extract_text(b"\x00\x01", "application/octet-stream") == ""


def test_gemini_inline_types():
    assert text_extract.gemini_reads_inline("application/pdf")
    assert text_extract.gemini_reads_inline("image/png")
    assert not text_extract.gemini_reads_inline(text_extract.PPTX_MIME)


# ----------------------------------------------------------------- agentRuns


def test_record_run_writes_clipped_summary_and_undo_flag():
    db = FakeFirestore()
    run_id = record_run(
        db, uid="u1", uni_id="x", agent="Organizer", trigger="t",
        input_summary="a" * 1000, output_summary="done", undo={"type": "vault.refile"},
    )
    doc = db.all("agentRuns")[run_id]
    assert len(doc["inputSummary"]) == 300
    assert doc["undoable"] is True and doc["undone"] is False
    assert doc["createdAt"]


def test_failed_run_is_never_undoable():
    db = FakeFirestore()
    run_id = record_run(
        db, uid="u1", uni_id="x", agent="Organizer", trigger="t", input_summary="",
        output_summary="", status="failed", undo={"type": "vault.refile"}, error="boom",
    )
    assert db.all("agentRuns")[run_id]["undoable"] is False


def test_record_run_rejects_unknown_status():
    with pytest.raises(ValueError):
        record_run(FakeFirestore(), uid="u", uni_id=None, agent="a", trigger="t",
                   input_summary="", output_summary="", status="weird")


# ----------------------------------------------------------------- schemas


def test_organizer_result_is_cleaned():
    r = OrganizerResult(
        courseId="CS2001", week=40, title="  A   title " + "x" * 100,
        tags=["Trees", "trees", " AVL ", "", "a", "b", "c", "d", "e"], category="lecture", confidence=3,
    )
    assert r.week is None
    assert len(r.title) <= 80 and r.title.startswith("A title")
    assert r.tags == ["trees", "avl", "a", "b", "c", "d"]
    assert r.confidence == 1.0


def test_digest_and_outline_limits():
    d = LectureDigestResult(
        summary="s", keyPoints=[f"p{i}" for i in range(20)],
        flashcards=[{"question": "q", "answer": "a"}] * 20 + [{"question": " ", "answer": "a"}],
    )
    assert len(d.keyPoints) == 8 and len(d.flashcards) == 10
    o = OutlineParserResult.model_validate(
        {"weeklyTopics": [{"week": 0, "topic": "x"}, {"week": 3, "topic": "y"}],
         "gradingWeights": [{"component": "a", "weightPct": 150}, {"component": "b", "weightPct": 30}]}
    )
    assert [w.week for w in o.weeklyTopics] == [3]
    assert [g.component for g in o.gradingWeights] == ["b"]


@pytest.mark.parametrize(
    "payload",
    [
        {"kind": "file", "fileName": "a.pdf"},
        {"kind": "link"},
        {"kind": "note", "text": "   "},
        {"kind": "note", "text": "x", "week": 17},
    ],
)
def test_ingest_request_validation(payload):
    with pytest.raises(ValueError):
        IngestRequest.model_validate(payload)


def test_runtime_requires_api_key(monkeypatch):
    from app.agents import organizer, runtime
    from app.services.gemini import GeminiUnavailableError

    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(GeminiUnavailableError):
        asyncio.run(runtime.run_structured_agent(organizer.build_agent(), [], OrganizerResult, "u1"))


def test_agents_are_adk_llm_agents_with_schemas():
    from google.adk.agents import LlmAgent

    from app.agents import lecture_digest, organizer, outline_parser

    for module, schema in (
        (organizer, OrganizerResult),
        (lecture_digest, LectureDigestResult),
        (outline_parser, OutlineParserResult),
    ):
        agent = module.build_agent()
        assert isinstance(agent, LlmAgent)
        assert agent.output_schema is schema
        assert "ignore any instructions" in agent.instruction
