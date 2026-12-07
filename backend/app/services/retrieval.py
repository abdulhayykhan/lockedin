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
    # Push course/week filters down to Firestore to avoid scanning all university docs at 100+ users.
    vault_query = db.collection(VAULT).where(filter=FieldFilter("uniId", "==", uni_id))
    if course_id:
        vault_query = vault_query.where(filter=FieldFilter("courseId", "==", course_id))
    if week is not None:
        vault_query = vault_query.where(filter=FieldFilter("week", "==", week))

    vault_snaps = list(vault_query.limit(200).stream())
    member_sections = set(section_ids)
    accessible_items: dict[str, dict[str, Any]] = {}
    prioritized_ids: list[tuple[int, str]] = []
    for snap in vault_snaps:
        data = snap.to_dict() or {}
        vis = data.get("visibility", "private")
        is_owner = data.get("uid") == uid
        is_section_shared = vis == "section" and data.get("sectionId") in member_sections
        is_uni_shared = vis in ("university", "public")
        if not (is_owner or is_section_shared or is_uni_shared):
            continue
        accessible_items[snap.id] = {"id": snap.id, **data}
        # Own and section items take precedence if a large campus has >60 accessible items.
        priority = 0 if is_owner else (1 if is_section_shared else 2)
        prioritized_ids.append((priority, snap.id))

    if not accessible_items:
        return []

    prioritized_ids.sort(key=lambda pair: pair[0])
    target_item_ids = [item_id for _, item_id in prioritized_ids[:60]]

    # Fetch chunks only for the accessible items (in batches of 30 for Firestore `in` limit).
    candidates: list[dict[str, Any]] = []
    for start in range(0, len(target_item_ids), 30):
        batch_ids = target_item_ids[start : start + 30]
        chunk_snaps = list(
            db.collection(CHUNKS)
            .where(filter=FieldFilter("itemId", "in", batch_ids))
            .limit(200)
            .stream()
        )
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
    has_embeddings = any(c["embedding"] for c in candidates)
    if query.strip() and has_embeddings:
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
