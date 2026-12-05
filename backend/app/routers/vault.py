"""Academic Vault routes: ingest (agent chain), list, move/rename, and delete."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from google.cloud.firestore_v1.base_query import FieldFilter

from app.agents import orchestrator
from app.agents.runs import utc_now
from app.auth import CurrentUser, get_current_user, get_db
from app.models.vault import IngestRequest, MoveRequest
from app.services import storage
from app.services.vault_store import (
    VAULT,
    course_fields,
    delete_item_chunks,
    filed_in_label,
    get_owned_item,
    load_profile,
    load_user_courses,
    public_item,
    update_chunk_placement,
)

router = APIRouter(prefix="/api/vault", tags=["vault"])

MAX_LIST_ITEMS = 500


@router.post("/ingest")
async def ingest(
    payload: IngestRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Add a file, link or note and run Organizer → Lecture Digest / Outline Parser → embeddings."""
    profile = load_profile(db, user.uid)
    return await orchestrator.ingest_vault_item(db, user, profile, payload)


@router.get("/items")
async def list_items(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Return the student's vault items and their enrolled courses (for the tree)."""
    profile = load_profile(db, user.uid)
    query = (
        db.collection(VAULT)
        .where(filter=FieldFilter("uid", "==", user.uid))
        .limit(MAX_LIST_ITEMS)
    )
    items = [public_item(s.id, s.to_dict() or {}) for s in query.stream()]
    items.sort(key=lambda i: i.get("createdAt") or "", reverse=True)
    return {
        "items": items,
        "courses": load_user_courses(db, profile),
        "semester": profile.get("semester"),
    }


@router.patch("/items/{item_id}")
async def move_item(
    item_id: str,
    payload: MoveRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Move an item to another course/week (null course = Unsorted) and/or rename it."""
    profile = load_profile(db, user.uid)
    ref, data = get_owned_item(db, user.uid, item_id)
    courses = load_user_courses(db, profile)
    updates: dict[str, Any] = {**course_fields(courses, payload.courseId), "week": payload.week}
    if payload.title is not None:
        title = " ".join(payload.title.split())
        if not title:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Title cannot be empty.")
        updates["title"] = title
    updates["filedBy"] = "user"
    updates["updatedAt"] = utc_now()
    ref.update(updates)
    update_chunk_placement(db, user.uid, item_id, updates)
    data.update(updates)
    return {"item": public_item(item_id, data), "filedIn": filed_in_label(data)}


@router.delete("/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_item(
    item_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> Response:
    """Delete an item, its search chunks and its stored file."""
    ref, data = get_owned_item(db, user.uid, item_id)
    delete_item_chunks(db, user.uid, item_id)
    if data.get("storagePath"):
        storage.delete_blob(data["storagePath"])
    ref.delete()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
