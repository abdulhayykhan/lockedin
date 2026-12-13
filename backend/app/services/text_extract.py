"""Extract plain text from uploaded vault files for chunking and agent prompts.

Gemini reads PDFs and images natively, but retrieval needs plain text chunks,
and Office files (DOCX/PPTX) must be converted before Gemini can read them.
"""

import io
import logging

logger = logging.getLogger(__name__)

PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"

# MIME types Gemini accepts as inline bytes.
GEMINI_INLINE_MIME_PREFIXES = ("image/",)
GEMINI_INLINE_MIME_TYPES = {PDF_MIME}

MAX_EXTRACTED_CHARS = 300_000


def is_text_mime(mime_type: str) -> bool:
    return mime_type.startswith("text/") or mime_type in {
        "application/json",
        "application/xml",
        "application/x-python",
        "application/javascript",
    }


def gemini_reads_inline(mime_type: str) -> bool:
    """True if Gemini can read these bytes directly (PDF, images)."""
    return mime_type in GEMINI_INLINE_MIME_TYPES or mime_type.startswith(
        GEMINI_INLINE_MIME_PREFIXES
    )


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages = []
    total = 0
    for index, page in enumerate(reader.pages, start=1):
        page_text = page.extract_text() or ""
        if page_text.strip():
            pages.append(f"[Page {index}]\n{page_text}")
            total += len(page_text)
            if total >= MAX_EXTRACTED_CHARS:
                break
    return "\n\n".join(pages)


def _docx_text(data: bytes) -> str:
    from docx import Document

    doc = Document(io.BytesIO(data))
    return "\n".join(p.text for p in doc.paragraphs if p.text.strip())


def _pptx_text(data: bytes) -> str:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    slides = []
    for index, slide in enumerate(prs.slides, start=1):
        parts = []
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False) and shape.text_frame.text.strip():
                parts.append(shape.text_frame.text)
        if parts:
            slides.append(f"[Slide {index}]\n" + "\n".join(parts))
    return "\n\n".join(slides)


def extract_text(data: bytes, mime_type: str) -> str:
    """Return the file's text, or an empty string if none can be extracted."""
    mime_type = (mime_type or "").lower()
    try:
        if is_text_mime(mime_type):
            text = data.decode("utf-8", errors="replace")
        elif mime_type == PDF_MIME:
            text = _pdf_text(data)
        elif mime_type == DOCX_MIME:
            text = _docx_text(data)
        elif mime_type == PPTX_MIME:
            text = _pptx_text(data)
        else:
            text = ""
    except Exception:  # Corrupt or encrypted files: fall back to Gemini-only reading.
        logger.warning("Text extraction failed for mime type %s", mime_type, exc_info=True)
        text = ""
    return text[:MAX_EXTRACTED_CHARS]
