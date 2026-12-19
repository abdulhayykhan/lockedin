"""Grounded retrieval across a student's own vault and shared section material.

Primary path: Firestore vector search (``find_nearest``, cosine) over `chunks`,
prefiltered by ``uniId`` and post-filtered against the vault items the student
may actually see (own, section-shared, university/public), so chunks never leak
across tenants or visibility boundaries.

Fallback path: the original in-memory cosine scan over accessible items' chunks.
It runs whenever vector search is unavailable (for example the
``uniId + embedding`` vector index has not been deployed yet), the query cannot
be embedded, or vector search returns fewer accessible candidates than asked
for. Production therefore cannot break if the index is missing; it just stays
on the old behaviour until ``firebase deploy --only firestore:indexes`` runs.
"""

import logging
import math
from typing import Any, Optional

from google.cloud.firestore_v1.base_query import FieldFilter
from google.cloud.firestore_v1.base_vector_query import DistanceMeasure
from google.cloud.firestore_v1.vector import Vector

from app.services import embeddings
from app.services.vault_store import CHUNKS, VAULT

logger = logging.getLogger(__name__)

# Scan caps for the in-memory fallback. The vault scan and the fallback
# item/chunk windows were raised (200/60/200 before) so a growing section
# vault does not silently push accessible material out of retrieval; the
# caps stay bounded because every candidate chunk carries its embedding
# into memory. Vector search remains the primary path at larger scale.
VAULT_SCAN_LIMIT = 500
FALLBACK_ITEM_LIMIT = 120
FALLBACK_CHUNK_BATCH_LIMIT = 600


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


def _candidate(item: dict[str, Any], chunk: dict[str, Any], cosine: Optional[float] = None) -> dict[str, Any]:
    vec = chunk.get("embedding")
    if hasattr(vec, "to_map_value"):
        vec = list(vec)
    return {
        "itemId": item["id"],
        "title": item.get("title") or "Untitled",
        "courseId": item.get("courseId"),
        "week": item.get("week"),
        "text": chunk.get("text") or "",
        "contributorUid": item.get("uid"),
        "visibility": item.get("visibility", "private"),
        "sectionScope": item.get("sectionScope"),
        "embedding": list(vec) if isinstance(vec, (list, tuple)) else [],
        "cosine": cosine,
    }


def _vector_candidates(
    db: Any,
    *,
    uni_id: str,
    query_vec: list[float],
    accessible_items: dict[str, dict[str, Any]],
    limit: int,
) -> list[dict[str, Any]]:
    """Nearest chunks in this university, post-filtered to accessible items.

    Raises whatever Firestore raises (e.g. missing vector index); the caller
    falls back to the in-memory scan.
    """
    # Over-fetch: the nearest chunks may belong to other students' private
    # items, which the post-filter drops.
    fetch = min(max(limit * 8, 64), 200)
    snaps = (
        db.collection(CHUNKS)
        .where(filter=FieldFilter("uniId", "==", uni_id))
        .find_nearest(
            vector_field="embedding",
            query_vector=Vector(query_vec),
            distance_measure=DistanceMeasure.COSINE,
            limit=fetch,
            distance_result_field="vector_distance",
        )
        .stream()
    )
    candidates: list[dict[str, Any]] = []
    for snap in snaps:
        chunk = snap.to_dict() or {}
        item = accessible_items.get(chunk.get("itemId"))
        if item is None:
            continue
        distance = chunk.get("vector_distance")
        cosine = 1.0 - float(distance) if isinstance(distance, (int, float)) else None
        candidates.append(_candidate(item, chunk, cosine=cosine))
    return candidates


def _in_memory_candidates(
    db: Any,
    *,
    accessible_items: dict[str, dict[str, Any]],
    prioritized_ids: list[tuple[int, str]],
) -> list[dict[str, Any]]:
    """Original scan: chunks of up to FALLBACK_ITEM_LIMIT accessible items,
    FALLBACK_CHUNK_BATCH_LIMIT chunks per 30-item batch."""
    prioritized_ids = sorted(prioritized_ids, key=lambda pair: pair[0])
    target_item_ids = [item_id for _, item_id in prioritized_ids[:FALLBACK_ITEM_LIMIT]]

    candidates: list[dict[str, Any]] = []
    for start in range(0, len(target_item_ids), 30):
        batch_ids = target_item_ids[start : start + 30]
        chunk_snaps = list(
            db.collection(CHUNKS)
            .where(filter=FieldFilter("itemId", "in", batch_ids))
            .limit(FALLBACK_CHUNK_BATCH_LIMIT)
            .stream()
        )
        for snap in chunk_snaps:
            chunk = snap.to_dict() or {}
            item = accessible_items.get(chunk.get("itemId"))
            if item is None:
                continue
            candidates.append(_candidate(item, chunk))

    # Fallback to item summary/keyPoints/text if no chunks were indexed yet
    if not candidates:
        for item in accessible_items.values():
            snippet = item.get("summary") or item.get("text") or ""
            if item.get("keyPoints"):
                snippet = f"{snippet}\n" + "\n".join(item["keyPoints"])
            if snippet.strip():
                candidates.append(
                    {
                        "itemId": item["id"],
                        "title": item.get("title") or "Untitled",
                        "courseId": item.get("courseId"),
                        "week": item.get("week"),
                        "text": snippet.strip()[:1200],
                        "contributorUid": item.get("uid"),
                        "visibility": item.get("visibility", "private"),
        "sectionScope": item.get("sectionScope"),
                        "embedding": [],
                        "cosine": None,
                    }
                )
    return candidates


def _rank(
    candidates: list[dict[str, Any]],
    *,
    query: str,
    query_vec: list[float],
    limit: int,
) -> list[dict[str, Any]]:
    scored: list[tuple[float, dict[str, Any]]] = []
    for cand in candidates:
        kw = _keyword_score(query, cand["text"]) if query else 0.5
        cos = cand.get("cosine")
        if cos is None and query_vec and cand["embedding"]:
            cos = _cosine(query_vec, cand["embedding"])
        score = (0.7 * cos + 0.3 * kw) if cos is not None else kw
        scored.append((score, cand))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [
        {
            "itemId": c["itemId"],
            "title": c["title"],
            "courseId": c["courseId"],
            "week": c["week"],
            "text": c["text"],
            "contributorUid": c.get("contributorUid"),
            "visibility": c.get("visibility", "private"),
            "sectionScope": c.get("sectionScope"),
        }
        for _, c in scored[:limit]
    ]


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
    current_semester: Optional[int] = None,
    include_archive: bool = False,
) -> list[dict[str, Any]]:
    """Return top matching passages with item metadata from user's + section's vault."""
    # Push course/week filters down to Firestore to avoid scanning all university docs at 100+ users.
    vault_query = db.collection(VAULT).where(filter=FieldFilter("uniId", "==", uni_id))
    if course_id:
        vault_query = vault_query.where(filter=FieldFilter("courseId", "==", course_id))
    if week is not None:
        vault_query = vault_query.where(filter=FieldFilter("week", "==", week))

    vault_snaps = list(vault_query.limit(VAULT_SCAN_LIMIT).stream())
    from app.services.safety import blocked_uids

    blocked = blocked_uids(db, uid)
    member_sections = set(section_ids)
    accessible_items: dict[str, dict[str, Any]] = {}
    prioritized_ids: list[tuple[int, str]] = []
    for snap in vault_snaps:
        data = snap.to_dict() or {}
        vis = data.get("visibility", "private")
        is_owner = data.get("uid") == uid
        from app.services.sharing import can_access_section_item

        is_section_shared = can_access_section_item(data, member_section_ids=member_sections)
        is_uni_shared = vis in ("university", "public")
        if not (is_owner or is_section_shared or is_uni_shared):
            continue
        if not is_owner and data.get("uid") in blocked:
            continue
        if data.get("mergedInto"):
            continue
        # Study scope defaults to the current semester; archived material
        # joins only on an explicit include-archive choice.
        if (
            not include_archive
            and isinstance(current_semester, int)
            and isinstance(data.get("semester"), int)
            and data["semester"] < current_semester
        ):
            continue
        accessible_items[snap.id] = {"id": snap.id, **data}
        # Own and section items take precedence if a large campus has more
        # accessible items than the fallback window.
        priority = 0 if is_owner else (1 if is_section_shared else 2)
        prioritized_ids.append((priority, snap.id))

    if not accessible_items:
        return []

    query_vec: list[float] = []
    # Items always carry chunkCount (0 when indexing failed); skip the
    # embedding call entirely when nothing accessible is indexed.
    has_indexed = any(item.get("chunkCount") != 0 for item in accessible_items.values())
    if query.strip() and has_indexed:
        try:
            vecs = await embeddings.embed_texts([query.strip()], task_type="RETRIEVAL_QUERY")
            if vecs:
                query_vec = vecs[0]
        except Exception:
            query_vec = []

    if query_vec:
        try:
            candidates = _vector_candidates(
                db,
                uni_id=uni_id,
                query_vec=query_vec,
                accessible_items=accessible_items,
                limit=limit,
            )
        except Exception as exc:  # index missing, fake without support, etc.
            logger.warning("Vector search unavailable, using in-memory retrieval: %s", exc)
            candidates = []
        if len(candidates) >= limit:
            return _rank(candidates, query=query, query_vec=query_vec, limit=limit)
        # Too few accessible nearest chunks: the in-memory scan may find
        # relevant passages deeper than the vector over-fetch window.

    candidates = _in_memory_candidates(
        db, accessible_items=accessible_items, prioritized_ids=prioritized_ids
    )
    if not candidates:
        return []
    return _rank(candidates, query=query, query_vec=query_vec, limit=limit)
