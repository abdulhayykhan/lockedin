"""Split extracted text into overlapping chunks for embedding and retrieval."""

import re

DEFAULT_CHUNK_CHARS = 1500
DEFAULT_OVERLAP_CHARS = 200
MAX_CHUNKS_PER_ITEM = 200


def normalize_whitespace(text: str) -> str:
    """Collapse runs of spaces/tabs and limit blank lines to one."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def chunk_text(
    text: str,
    max_chars: int = DEFAULT_CHUNK_CHARS,
    overlap: int = DEFAULT_OVERLAP_CHARS,
    max_chunks: int = MAX_CHUNKS_PER_ITEM,
) -> list[str]:
    """Split text into chunks of at most ``max_chars``, preferring paragraph and
    sentence boundaries, with ``overlap`` characters carried between chunks."""
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")
    if overlap < 0 or overlap >= max_chars:
        raise ValueError("overlap must be >= 0 and smaller than max_chars")

    text = normalize_whitespace(text)
    if not text:
        return []

    chunks: list[str] = []
    start = 0
    length = len(text)
    while start < length and len(chunks) < max_chunks:
        end = min(start + max_chars, length)
        if end < length:
            window = text[start:end]
            # Prefer a paragraph break, then a sentence end, then a space,
            # but only if it keeps the chunk at least half full.
            min_cut = max_chars // 2
            for sep in ("\n\n", "\n", ". ", "? ", "! ", " "):
                cut = window.rfind(sep)
                if cut >= min_cut:
                    end = start + cut + len(sep)
                    break
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= length:
            break
        next_start = end - overlap
        start = next_start if next_start > start else end
    return chunks
