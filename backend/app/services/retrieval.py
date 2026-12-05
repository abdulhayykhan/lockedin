"""Grounded retrieval across a student's own vault and shared section material."""

import math
from typing import Any, Optional

from google.cloud.firestore_v1.base_query import FieldFilter

from app.services import embeddings
from app.services.vault_store import CHUNKS, VAULT


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def _keyword_score(query: str, text: str) -> float:
    words = {w.lower() for w in query.split() if len(w) >= 2}
    if not words or not text:
        return 0.0
    lower = text.lower()
    hits = sum(1 for w in words if w in lower)
    return hits / len(words)


async def retrieve_study_context(
    db: Any,
    *,
    uid: str,
    uni_id: str,
    section_ids: list[str],
    course_id: Optional[str] = None,
    week: Optional[int] = None,
    query: str = "",
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Return top matching passages with item metadata from user's + section's vault."""
    # Collect accessible vault items (own items + shared section/university items in same uni)
    vault_snaps = list(
        db.collection(VAULT)
        .where(filter=FieldFilter("uniId", "==", uni_id))
        .stream()
    )
    accessible_items: dict[str, dict[str, Any]] = {}
    for snap in vault_snaps:
        data = snap.to_dict() or {}
        vis = data.get("visibility", "private")
        is_owner = data.get("uid") == uid
        is_section_shared = (
            vis == "section"
            and data.get("sectionId") in set(section_ids)
        ) or (
            vis == "section"
            and data.get("courseId")
            and any(data.get("courseId") in sid for sid in section_ids)
        )
        is_uni_shared = vis in ("university", "public")
        if not (is_owner or is_section_shared or is_uni_shared):
            continue
        if course_id and data.get("courseId") != course_id:
            continue
        if week is not None and data.get("week") != week:
            continue
        accessible_items[snap.id] = {"id": snap.id, **data}

    if not accessible_items:
        return []

    # Load chunks belonging to those accessible items
    chunk_snaps = list(
        db.collection(CHUNKS)
        .where(filter=FieldFilter("uniId", "==", uni_id))
        .stream()
    )
    candidates: list[dict[str, Any]] = []
    for snap in chunk_snaps:
        c = snap.to_dict() or {}
        item_id = c.get("itemId")
        if item_id not in accessible_items:
            continue
        item = accessible_items[item_id]
        vec = c.get("embedding")
        if hasattr(vec, "to_map_value"):
            vec = list(vec)
        candidates.append(
            {
                "itemId": item_id,
                "title": item.get("title") or "Untitled",
                "courseId": item.get("courseId"),
                "week": item.get("week"),
                "text": c.get("text") or "",
                "embedding": list(vec) if isinstance(vec, (list, tuple)) else [],
            }
        )

    # Fallback to item summary/keyPoints/text if no chunks were indexed yet
    if not candidates:
        for item_id, item in accessible_items.items():
            snippet = item.get("summary") or item.get("text") or ""
            if item.get("keyPoints"):
                snippet = f"{snippet}\n" + "\n".join(item["keyPoints"])
            if snippet.strip():
                candidates.append(
                    {
                        "itemId": item_id,
                        "title": item.get("title") or "Untitled",
                        "courseId": item.get("courseId"),
                        "week": item.get("week"),
                        "text": snippet.strip()[:1200],
                        "embedding": [],
                    }
                )

    if not candidates:
        return []

    query_vec: list[float] = []
    if query.strip():
        try:
            vecs = await embeddings.embed_texts([query.strip()], task_type="RETRIEVAL_QUERY")
            if vecs:
                query_vec = vecs[0]
        except Exception:
            query_vec = []

    scored: list[tuple[float, dict[str, Any]]] = []
    for cand in candidates:
        kw = _keyword_score(query, cand["text"]) if query else 0.5
        cos = _cosine(query_vec, cand["embedding"]) if query_vec and cand["embedding"] else 0.0
        score = (0.7 * cos + 0.3 * kw) if (query_vec and cand["embedding"]) else kw
        scored.append((score, cand))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [
        {
            "itemId": c["itemId"],
            "title": c["title"],
            "courseId": c["courseId"],
            "week": c["week"],
            "text": c["text"],
        }
        for _, c in scored[:limit]
    ]
