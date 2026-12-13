"""Extract plain text from uploaded vault files for chunking and agent prompts.

Gemini reads PDFs and images natively, but retrieval needs plain text chunks,
and Office files (DOCX/PPTX) must be converted before Gemini can read them.
"""

import io
import logging
import zipfile

logger = logging.getLogger(__name__)

PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"

# MIME types Gemini accepts as inline bytes.
GEMINI_INLINE_MIME_PREFIXES = ("image/",)
GEMINI_INLINE_MIME_TYPES = {PDF_MIME}

MAX_EXTRACTED_CHARS = 300_000
MAX_PDF_PAGES = 1000
MAX_ZIP_ENTRIES = 2000
MAX_ZIP_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
MAX_ZIP_ENTRY_BYTES = 50 * 1024 * 1024
MAX_ZIP_RATIO = 100
MAX_SLIDES = 500


class FileTypeMismatch(ValueError):
    """Bytes do not match the declared MIME type, or limits are exceeded."""


def _check_zip(data: bytes, required_entry: str) -> None:
    """Zip-bomb and structure guard for Office (OOXML) files."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        infos = archive.infolist()
    except Exception as exc:
        raise FileTypeMismatch("This file is not a readable Office document.") from exc
    if len(infos) > MAX_ZIP_ENTRIES:
        raise FileTypeMismatch("This document has too many parts.")
    names = {info.filename for info in infos}
    if required_entry not in names:
        raise FileTypeMismatch("This file does not match its declared document type.")
    total = 0
    for info in infos:
        if info.flag_bits & 0x1:
            raise FileTypeMismatch("Encrypted documents cannot be processed.")
        if info.file_size > MAX_ZIP_ENTRY_BYTES:
            raise FileTypeMismatch("This document contains an oversized part.")
        total += info.file_size
        if total > MAX_ZIP_UNCOMPRESSED_BYTES:
            raise FileTypeMismatch("This document expands beyond the size limit.")
        if (
            info.file_size > 1024 * 1024
            and info.compress_size > 0
            and info.file_size / info.compress_size > MAX_ZIP_RATIO
        ):
            raise FileTypeMismatch("This document's compression looks unsafe.")


def validate_file_magic(data: bytes, mime_type: str) -> None:
    """Verify bytes match the declared type; raise FileTypeMismatch.

    The declared MIME comes from the client, so a renamed executable or
    archive must never reach Gemini inline, the extractors, or a
    classmate's download as a trusted study file type.
    """
    mime = (mime_type or "").lower().strip()
    if not data:
        raise FileTypeMismatch("This file is empty.")
    if mime == PDF_MIME:
        if not data[:1024].lstrip().startswith(b"%PDF-"):
            raise FileTypeMismatch("This file is not a PDF.")
    elif mime == "image/png":
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise FileTypeMismatch("This file is not a PNG image.")
    elif mime == "image/jpeg":
        if not data.startswith(b"\xff\xd8\xff"):
            raise FileTypeMismatch("This file is not a JPEG image.")
    elif mime == "image/webp":
        if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
            raise FileTypeMismatch("This file is not a WebP image.")
    elif mime == DOCX_MIME:
        if not data.startswith(b"PK\x03\x04"):
            raise FileTypeMismatch("This file is not a Word document.")
        _check_zip(data, "word/document.xml")
    elif mime == PPTX_MIME:
        if not data.startswith(b"PK\x03\x04"):
            raise FileTypeMismatch("This file is not a PowerPoint document.")
        _check_zip(data, "ppt/presentation.xml")
    elif is_text_mime(mime):
        sample = data[:8192]
        if b"\x00" in sample:
            raise FileTypeMismatch("This file is not plain text.")
        try:
            sample.decode("utf-8")
        except UnicodeDecodeError:
            # A multi-byte character may straddle the sample edge; only
            # reject when the bulk is not decodable text.
            text = sample.decode("utf-8", errors="replace")
            if text.count("\ufffd") > max(4, len(text) // 20):
                raise FileTypeMismatch("This file is not plain text.")
    else:
        raise FileTypeMismatch("This file type is not supported.")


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
    if reader.is_encrypted:
        raise FileTypeMismatch("Encrypted PDFs cannot be processed.")
    if len(reader.pages) > MAX_PDF_PAGES:
        raise FileTypeMismatch(f"PDFs are limited to {MAX_PDF_PAGES} pages.")
    pages = []
    total = 0
    for index, page in enumerate(reader.pages, start=1):
        page_text = (page.extract_text() or "")[:MAX_EXTRACTED_CHARS]
        if page_text.strip():
            pages.append(f"[Page {index}]\n{page_text}")
            total += len(page_text)
            if total >= MAX_EXTRACTED_CHARS:
                break
    return "\n\n".join(pages)


def _docx_text(data: bytes) -> str:
    from docx import Document

    doc = Document(io.BytesIO(data))
    parts: list[str] = []
    total = 0
    for paragraph in doc.paragraphs:
        if not paragraph.text.strip():
            continue
        parts.append(paragraph.text)
        total += len(paragraph.text)
        if total >= MAX_EXTRACTED_CHARS:
            break
    return "\n".join(parts)


def _pptx_text(data: bytes) -> str:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    if len(prs.slides) > MAX_SLIDES:
        raise FileTypeMismatch(f"Presentations are limited to {MAX_SLIDES} slides.")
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
        validate_file_magic(data, mime_type)
    except FileTypeMismatch:
        logger.warning("File magic mismatch for mime type %s", mime_type)
        return ""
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
