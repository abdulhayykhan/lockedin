"""Firestore helpers for vault items, their chunks and the student's courses."""

from typing import Any, Optional

from fastapi import HTTPException, status
from google.cloud.firestore_v1.base_query import FieldFilter

VAULT = "vaultItems"
CHUNKS = "chunks"

# Fields returned to the browser for an item (never chunk text or internal data).
PUBLIC_ITEM_FIELDS = (
    "id", "uid", "uniId", "kind", "semester", "courseId", "courseCode", "courseTitle",
    "week", "title", "tags", "category", "fileName", "mimeType", "sizeBytes",
    "url", "text", "summary", "keyPoints", "flashcards", "outline",
    "visibility", "sectionId", "sectionScope", "status", "chunkCount", "filedBy", "confidence", "createdAt", "updatedAt",
    "pinned", "contributorName", "ingestRetry",
    "pinned", "contributorName",
    "linkStatus", "linkSummary", "fetchedAt", "finalUrl", "version", "duplicateOf",
)


def public_item(item_id: str, data: dict[str, Any]) -> dict[str, Any]:
    out = {k: data.get(k) for k in PUBLIC_ITEM_FIELDS if k in data}
    out["id"] = item_id
    return out


def load_profile(db: Any, uid: str) -> dict[str, Any]:
    """Return the onboarded user's profile or raise 403."""
    snap = db.collection("users").document(uid).get()
    profile = snap.to_dict() if snap.exists else None
    if not profile or not profile.get("onboarded") or not profile.get("uniId"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Complete onboarding before using the vault.",
        )
    return profile


def batch_get(db: Any, refs: list[Any]) -> list[Any]:
    """Fetch many documents in one round trip when the client supports it.

    Firestore ``get_all`` replaces an N+1 loop of single-document gets on
    hot list paths (courses, sections). Falls back to per-document gets
    for clients without it (including the test fakes).
    """
    if not refs:
        return []
    get_all = getattr(db, "get_all", None)
    if callable(get_all):
        return list(get_all(refs))
    return [ref.get() for ref in refs]


def load_user_courses(db: Any, profile: dict[str, Any]) -> list[dict[str, Any]]:
    """Return id/code/title for each course the student is enrolled in."""
    uni_ref = db.collection("universities").document(profile["uniId"])
    course_ids = list(profile.get("courses", []))
    snaps = batch_get(db, [uni_ref.collection("courses").document(c) for c in course_ids])
    # Firestore get_all does not guarantee result order, so key snapshots by
    # document id. Zipping ids with snaps shifted code/title onto the wrong
    # course whenever profile course order differed from document order.
    by_id = {}
    for snap in snaps:
        snap_id = getattr(snap, "id", None) or getattr(getattr(snap, "reference", None), "id", None)
        if snap_id:
            by_id[snap_id] = snap
    courses = []
    for course_id in course_ids:
        snap = by_id.get(course_id)
        data = (snap.to_dict() if snap is not None and snap.exists else {}) or {}
        courses.append(
            {
                "id": course_id,
                "code": data.get("code", course_id),
                "title": data.get("title", course_id),
            }
        )
    # Sensible stable order (AI-3202 before SS-3014) regardless of the order
    # courses were picked at onboarding, so defaults are core courses first.
    courses.sort(key=lambda c: str(c["code"]))
    return courses


def course_fields(courses: list[dict[str, Any]], course_id: Optional[str]) -> dict[str, Any]:
    """Denormalized course fields stored on an item (None = Unsorted)."""
    if course_id is None:
        return {"courseId": None, "courseCode": None, "courseTitle": None}
    match = next((c for c in courses if c["id"] == course_id), None)
    if match is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You are not enrolled in that course.",
        )
    return {"courseId": match["id"], "courseCode": match["code"], "courseTitle": match["title"]}


def filed_in_label(data: dict[str, Any]) -> str:
    """Human label such as 'CS2001 Data Structures › Week 5'."""
    if not data.get("courseId"):
        return "Unsorted"
    label = f"{data.get('courseCode') or data['courseId']} {data.get('courseTitle') or ''}".strip()
    if data.get("week"):
        label += f" › Week {data['week']}"
    return label


def get_owned_item(db: Any, uid: str, item_id: str) -> tuple[Any, dict[str, Any]]:
    """Return (ref, data) for an item the user owns, or raise 404."""
    ref = db.collection(VAULT).document(item_id)
    snap = ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data or data.get("uid") != uid:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found.")
    return ref, data


def item_chunk_refs(db: Any, uid: str, item_id: str) -> list[Any]:
    query = (
        db.collection(CHUNKS)
        .where(filter=FieldFilter("itemId", "==", item_id))
        .where(filter=FieldFilter("uid", "==", uid))
    )
    return [snap.reference for snap in query.stream()]


def update_chunk_placement(db: Any, uid: str, item_id: str, placement: dict[str, Any]) -> None:
    """Keep chunk course/week in step with the item so search filters stay correct."""
    fields = {"courseId": placement.get("courseId"), "week": placement.get("week")}
    refs = item_chunk_refs(db, uid, item_id)
    for start in range(0, len(refs), 400):
        batch = db.batch()
        for ref in refs[start : start + 400]:
            batch.update(ref, fields)
        batch.commit()


def update_chunk_visibility(
    db: Any,
    uid: str,
    item_id: str,
    visibility: str,
    section_id: Optional[str],
    section_scope: Optional[str] = None,
) -> int:
    """Keep chunk visibility in step with the item so retrieval never leaks
    material the owner has narrowed or retracted."""
    refs = item_chunk_refs(db, uid, item_id)
    fields = {"visibility": visibility, "sectionId": section_id, "sectionScope": section_scope}
    for start in range(0, len(refs), 400):
        batch = db.batch()
        for ref in refs[start : start + 400]:
            batch.update(ref, fields)
        batch.commit()
    return len(refs)


def delete_item_chunks(db: Any, uid: str, item_id: str) -> int:
    refs = item_chunk_refs(db, uid, item_id)
    for start in range(0, len(refs), 400):
        batch = db.batch()
        for ref in refs[start : start + 400]:
            batch.delete(ref)
        batch.commit()
    return len(refs)


# Extracted text is capped at 300k chars (text_extract); moderation
# reviews long shares in chunks, so nothing shared goes unreviewed.
SHARE_TEXT_LIMIT = 400_000


def item_share_text(db: Any, uid: str, item_id: str, data: dict[str, Any]) -> str:
    """Everything another student could read once the item is shared, for Moderation."""
    parts: list[str] = [
        data.get("title") or "",
        data.get("summary") or "",
        data.get("text") or "",
        " ".join(data.get("keyPoints") or []),
    ]
    for card in data.get("flashcards") or []:
        if isinstance(card, dict):
            parts.append(f"{card.get('question') or ''} {card.get('answer') or ''}")
    chunks = [
        snap.to_dict() or {}
        for snap in db.collection(CHUNKS)
        .where(filter=FieldFilter("itemId", "==", item_id))
        .where(filter=FieldFilter("uid", "==", uid))
        .stream()
    ]
    chunks.sort(key=lambda c: c.get("index") or 0)
    parts.extend(c.get("text") or "" for c in chunks)
    return "\n".join(p for p in parts if p).strip()[:SHARE_TEXT_LIMIT]


VISUAL_MIME_PREFIXES = ("image/",)
VISUAL_MIMES = {"application/pdf"}
OFFICE_MIMES = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}
# One Moderation check carries at most this much inline media. Larger
# documents are split into sequential batches that each fit, and every
# batch must pass before sharing.
MAX_MODERATION_MEDIA_BYTES = 10 * 1024 * 1024
MAX_MODERATION_MEDIA_PARTS = 32
# Uploads are capped at 30 MB; a stored file larger than this cannot
# be read back for inspection, so it cannot be shared either.
MAX_SHARE_INSPECT_BYTES = 32 * 1024 * 1024
# Embedded image types Moderation can actually look at. Anything else
# embedded in a shared document (EMF/WMF vector art, GIF, video, an
# OLE object) cannot be inspected here, so sharing is blocked.
_EMBEDDED_IMAGE_MIMES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


def is_visual_item(data: dict[str, Any]) -> bool:
    mime = (data.get("mimeType") or "").lower()
    return mime.startswith(VISUAL_MIME_PREFIXES) or mime in VISUAL_MIMES


def _share_blocked(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def _read_share_bytes(data: dict[str, Any], raw: bytes | None) -> bytes:
    """The stored file bytes, or fail closed: uninspectable stays private."""
    if raw is None:
        path = data.get("storagePath")
        if not path:
            raise _share_blocked(
                "This file cannot be safety-checked, so it stays private."
            )
        from app.services import storage

        try:
            raw = storage.read_bytes(path, MAX_SHARE_INSPECT_BYTES)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Safety check could not read this file, so it was not shared.",
            ) from exc
    if not raw or len(raw) > MAX_SHARE_INSPECT_BYTES:
        raise _share_blocked(
            "This file is too large to safety-check, so it stays private."
        )
    return raw


def _image_part(raw: bytes, mime: str) -> Any:
    from google.genai import types

    from app.services import text_extract

    try:
        text_extract.validate_file_magic(raw, mime)
    except text_extract.FileTypeMismatch as exc:
        raise _share_blocked(
            "Part of this file cannot be safety-checked, so it stays private."
        ) from exc
    return types.Part.from_bytes(data=raw, mime_type=mime)


def _sniff_image_mime(raw: bytes) -> str | None:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


def _batch_media(entries: list[tuple[Any, int]]) -> list[list]:
    """Group media parts into sequential batches that fit one check."""
    if MAX_MODERATION_MEDIA_PARTS < 1 or MAX_MODERATION_MEDIA_BYTES < 1:
        raise _share_blocked(
            "This file cannot be safety-checked, so it stays private."
        )
    batches: list[list] = []
    current: list = []
    current_bytes = 0
    for part, size in entries:
        if size > MAX_MODERATION_MEDIA_BYTES:
            raise _share_blocked(
                "Part of this file is too large to safety-check, so it stays private."
            )
        if current and (
            len(current) >= MAX_MODERATION_MEDIA_PARTS
            or current_bytes + size > MAX_MODERATION_MEDIA_BYTES
        ):
            batches.append(current)
            current = []
            current_bytes = 0
        current.append(part)
        current_bytes += size
    if current:
        batches.append(current)
    return batches


def _office_embedded_batches(raw: bytes) -> list[list]:
    """Moderation batches for the images embedded in a DOCX/PPTX.

    Gemini cannot read Office files inline, so the embedded media is
    pulled out of the package and checked directly, in as many
    sequential batches as it takes. Embedded objects or media in a
    format Moderation cannot look at block sharing instead of
    slipping through unchecked.
    """
    import io
    import zipfile

    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
        infos = archive.infolist()
    except Exception as exc:
        raise _share_blocked(
            "This file cannot be safety-checked, so it stays private."
        ) from exc
    entries: list[tuple[Any, int]] = []
    seen: set[bytes] = set()
    for info in infos:
        name = info.filename.lower()
        if "/embeddings/" in name or "/activex/" in name:
            raise _share_blocked(
                "This file contains an embedded object that cannot be "
                "safety-checked, so it stays private."
            )
        if "/media/" not in name or name.endswith("/"):
            continue
        extension = "." + name.rsplit(".", 1)[-1] if "." in name else ""
        mime = _EMBEDDED_IMAGE_MIMES.get(extension)
        if mime is None:
            raise _share_blocked(
                "This file contains embedded media that cannot be "
                "safety-checked, so it stays private."
            )
        try:
            blob = archive.read(info.filename)
        except Exception as exc:
            raise _share_blocked(
                "Part of this file cannot be safety-checked, so it stays private."
            ) from exc
        if blob in seen:
            continue
        seen.add(blob)
        entries.append((_image_part(blob, mime), len(blob)))
    return _batch_media(entries)


def _pdf_page_image_batches(page: Any) -> list[list]:
    """Embedded-image batches for one PDF page too large to send whole."""
    entries: list[tuple[Any, int]] = []
    seen: set[bytes] = set()
    for image in page.images:
        blob = image.data
        if blob in seen:
            continue
        seen.add(blob)
        mime = _sniff_image_mime(blob)
        if mime is None:
            raise _share_blocked(
                "This file contains embedded media that cannot be "
                "safety-checked, so it stays private."
            )
        entries.append((_image_part(blob, mime), len(blob)))
    if not entries:
        raise _share_blocked(
            "Part of this file cannot be safety-checked, so it stays private."
        )
    return _batch_media(entries)


def _serialize_pdf_pages(reader: Any, start: int, end: int) -> bytes:
    import io

    from pypdf import PdfWriter

    writer = PdfWriter()
    for index in range(start, end):
        writer.add_page(reader.pages[index])
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _pdf_batches(raw: bytes) -> list[list]:
    """Moderation batches covering every page of a PDF.

    A PDF that fits inline is sent whole. A larger one is split into
    page-range sub-PDFs, each small enough for one check, so text,
    embedded images and vector art on every page are inspected.
    Splitting is recursive: a range that serializes over the cap is
    halved until it fits. A single page that still does not fit has
    its embedded images checked in batches instead.
    """
    import io

    from google.genai import types
    from pypdf import PdfReader

    if MAX_MODERATION_MEDIA_PARTS < 1 or MAX_MODERATION_MEDIA_BYTES < 1:
        raise _share_blocked(
            "This file cannot be safety-checked, so it stays private."
        )
    if len(raw) <= MAX_MODERATION_MEDIA_BYTES:
        return [[types.Part.from_bytes(data=raw, mime_type="application/pdf")]]
    try:
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted or not reader.pages:
            raise _share_blocked(
                "This file cannot be safety-checked, so it stays private."
            )
        batches: list[list] = []

        def add_range(start: int, end: int) -> None:
            blob = _serialize_pdf_pages(reader, start, end)
            if len(blob) <= MAX_MODERATION_MEDIA_BYTES:
                batches.append(
                    [types.Part.from_bytes(data=blob, mime_type="application/pdf")]
                )
                return
            if end - start == 1:
                batches.extend(_pdf_page_image_batches(reader.pages[start]))
                return
            middle = (start + end) // 2
            add_range(start, middle)
            add_range(middle, end)

        add_range(0, len(reader.pages))
        return batches
    except HTTPException:
        raise
    except Exception as exc:
        raise _share_blocked(
            "Part of this file cannot be safety-checked, so it stays private."
        ) from exc


def moderation_media_batches(
    data: dict[str, Any], raw: bytes | None = None
) -> list[list] | None:
    """Media batches Moderation must see before a vault item may be shared.

    Callers invoke this on every widening share, not only when text
    extraction came up empty, and a raised HTTPException keeps the
    item private. Every returned batch must pass its own Moderation
    check, in order. Returns None only when the moderated text covers
    everything a classmate could read: a note or link, a plain-text
    file with text, or an Office file with text and no embedded media.

    Everything else is inspected directly. Images and PDFs up to the
    inline cap are sent whole, so a PDF text layer can never hide its
    embedded images (or vector art) from the check. Larger PDFs are
    split into page-range batches covering all pages, and Office
    embedded images are batched, so size alone never blocks a
    legitimate file. A file with no extracted text that is neither
    an image nor a PDF (an image-only PPTX/DOCX, an empty text file)
    cannot be checked at all and stays private, however good its
    title or AI summary looks. Text is re-extracted from the stored
    bytes here, because summary chunks are not extracted file text.
    """
    mime = (data.get("mimeType") or "").lower().strip()
    if data.get("kind") != "file" and not mime:
        return None  # Note or link: the shared text is the content.

    from app.services import text_extract

    is_image = mime.startswith(VISUAL_MIME_PREFIXES)
    if not (is_image or mime in VISUAL_MIMES or mime in OFFICE_MIMES
            or text_extract.is_text_mime(mime)):
        raise _share_blocked(
            "This file type cannot be safety-checked, so it stays private."
        )
    raw = _read_share_bytes(data, raw)
    try:
        text_extract.validate_file_magic(raw, mime)
    except text_extract.FileTypeMismatch as exc:
        raise _share_blocked(
            "This file cannot be safety-checked, so it stays private."
        ) from exc

    if is_image:
        if len(raw) > MAX_MODERATION_MEDIA_BYTES:
            raise _share_blocked(
                "This file is too large to safety-check, so it stays private."
            )
        return [[_image_part(raw, mime)]]

    if mime in VISUAL_MIMES:
        # An attached file inside the PDF is content Moderation would
        # not see even in the whole-file check, so it blocks sharing.
        import io

        from pypdf import PdfReader

        try:
            attachments = list(PdfReader(io.BytesIO(raw)).attachments)
        except Exception as exc:
            raise _share_blocked(
                "This file cannot be safety-checked, so it stays private."
            ) from exc
        if attachments:
            raise _share_blocked(
                "This file contains an attachment that cannot be "
                "safety-checked, so it stays private."
            )
        return _pdf_batches(raw)

    # Office and plain-text files: no extracted text means nothing
    # checkable was found, whatever media or shapes the file holds.
    if not text_extract.extract_text(raw, mime).strip():
        raise _share_blocked(
            "This file has no readable text and cannot be "
            "safety-checked, so it stays private."
        )
    if mime in OFFICE_MIMES:
        return _office_embedded_batches(raw) or None
    return None


def moderation_media_parts(data: dict[str, Any], raw: bytes | None = None) -> list | None:
    """Single-batch compatibility wrapper around moderation_media_batches."""
    batches = moderation_media_batches(data, raw=raw)
    if not batches:
        return None
    if len(batches) > 1:
        raise _share_blocked(
            "This file needs a batched safety check, so it stays private."
        )
    return batches[0]


def has_extracted_text(db: Any, uid: str, item_id: str, data: dict[str, Any]) -> bool:
    """True when chunks or note text exist beyond title/summary.

    Not a sharing gate: chunks can come from an AI summary of a file
    with no extracted text at all. Sharing decisions re-inspect the
    stored bytes through moderation_media_parts instead.
    """
    if (data.get("text") or "").strip():
        return True
    for snap in (
        db.collection(CHUNKS)
        .where(filter=FieldFilter("itemId", "==", item_id))
        .where(filter=FieldFilter("uid", "==", uid))
        .limit(1)
        .stream()
    ):
        if ((snap.to_dict() or {}).get("text") or "").strip():
            return True
    return False
