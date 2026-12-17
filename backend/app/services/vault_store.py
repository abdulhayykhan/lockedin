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
    "visibility", "sectionId", "status", "chunkCount", "filedBy", "confidence", "createdAt", "updatedAt",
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
    db: Any, uid: str, item_id: str, visibility: str, section_id: Optional[str]
) -> int:
    """Keep chunk visibility in step with the item so retrieval never leaks
    material the owner has narrowed or retracted."""
    refs = item_chunk_refs(db, uid, item_id)
    fields = {"visibility": visibility, "sectionId": section_id}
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
MAX_MODERATION_MEDIA_BYTES = 10 * 1024 * 1024


def is_visual_item(data: dict[str, Any]) -> bool:
    mime = (data.get("mimeType") or "").lower()
    return mime.startswith(VISUAL_MIME_PREFIXES) or mime in VISUAL_MIMES


def moderation_media_parts(data: dict[str, Any], raw: bytes | None = None) -> list | None:
    """Multimodal parts so Moderation sees pixels, not only text.

    Returns None when the item is not visual. Raises HTTPException
    (fail closed) when a visual item cannot be inspected: no bytes,
    too large, or storage read failure. Callers only invoke this when
    extracted text is missing, so scanned PDFs and images are never
    shared on the strength of a title or AI summary alone.
    """
    if not is_visual_item(data):
        return None
    mime = (data.get("mimeType") or "").lower()
    if raw is None:
        path = data.get("storagePath")
        if not path:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This file has no readable text and cannot be safety-checked, so it stays private.",
            )
        from app.services import storage

        try:
            raw = storage.read_bytes(path, MAX_MODERATION_MEDIA_BYTES + 1)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Safety check could not read this file, so it was not shared.",
            ) from exc
    if not raw or len(raw) > MAX_MODERATION_MEDIA_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This file has no readable text and is too large to safety-check, so it stays private.",
        )
    from google.genai import types

    return [types.Part.from_bytes(data=raw, mime_type=mime)]


def has_extracted_text(db: Any, uid: str, item_id: str, data: dict[str, Any]) -> bool:
    """True when chunks or note text exist beyond title/summary."""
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
