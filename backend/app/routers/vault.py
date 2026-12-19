"""Academic Vault routes: ingest (agent chain), list, move/rename, and delete."""

from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Response, status
from google.cloud.firestore_v1.base_query import FieldFilter
from pydantic import BaseModel, Field

from app.agents import moderation, orchestrator
from app.agents.runs import record_run, utc_now
from app.auth import CurrentUser, get_current_user, get_db
from app.models.vault import IngestRequest, MoveRequest
from app.config import get_settings
from app.services import file_blobs, storage, uploads
from app.services.vault_store import (
    VAULT,
    batch_get,
    course_fields,
    delete_item_chunks,
    filed_in_label,
    get_owned_item,
    item_share_text,
    load_profile,
    load_user_courses,
    public_item,
    update_chunk_placement,
    update_chunk_visibility,
)
from app.rate_limit import enforce_llm_rate_limit, write_rate_limit
from app.services import safety
from app.agents.section_sync import reconciled_section_ids
from app.services.sharing import can_access_section_item, normalize_section_scope, section_scope_of
from app.services.user_flow import with_contributor_names

router = APIRouter(prefix="/api/vault", tags=["vault"])


class UploadUrlRequest(BaseModel):
    fileName: str = Field(..., min_length=1, max_length=255)
    mimeType: str = Field(..., min_length=3, max_length=150)
    sizeBytes: int = Field(..., ge=1)
    contentHash: Optional[str] = Field(default=None, max_length=64)


@router.post("/upload-url", dependencies=[Depends(write_rate_limit("vault-upload-url", 60, 3600))])
async def upload_url(
    payload: UploadUrlRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Issue a signed direct-upload URL against a quota reservation.

    The browser uploads straight to the private Supabase bucket, so files
    never pass through the API server or its body-size limit. There is
    deliberately no content-hash dedupe shortcut here: answering whether
    a hash already exists would leak other students' material, and a
    hash alone is not proof the caller holds the file. Identical content
    is still stored once, but only after ingest reads and hashes the
    bytes this student actually uploaded.
    """
    import re
    import uuid

    profile = load_profile(db, user.uid)
    settings = get_settings()
    if payload.mimeType.lower() not in storage.ALLOWED_MIME_TYPES:
        raise HTTPException(status_code=415, detail="This file type is not supported.")
    if payload.sizeBytes <= 0 or payload.sizeBytes > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(
            status_code=413,
            detail=f"Files must be {settings.max_upload_mb} MB or smaller.",
        )
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", payload.fileName).strip("_")[-120:] or "file"
    path = f"tenants/{profile['uniId']}/users/{user.uid}/vault/{uuid.uuid4()}/{safe_name}"
    uploads.reserve_upload(
        db,
        uid=user.uid,
        uni_id=profile["uniId"],
        storage_path=path,
        size_bytes=payload.sizeBytes,
        mime_type=payload.mimeType.lower(),
        file_name=safe_name,
    )
    try:
        url = storage.create_signed_upload_url(path)
    except Exception as exc:
        uploads.cancel_reservation(db, uid=user.uid, storage_path=path)
        if isinstance(exc, storage.StorageNotConfigured):
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        raise
    return {"deduped": False, "storagePath": path, "uploadUrl": url}


@router.get("/items/{item_id}/download-url")
async def download_url(
    item_id: str,
    download: bool = False,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Short-lived signed URL, only for viewers the sharing allows.

    ``download=true`` asks storage for an attachment disposition so the
    browser saves the file instead of previewing it. Permission checks are
    identical either way: owner, the chosen section scope for Section
    items, own university for Public (university) items, nobody else.
    """
    profile = load_profile(db, user.uid)
    snap = db.collection(VAULT).document(item_id).get()
    data = snap.to_dict() if snap.exists else None
    if not data or not data.get("storagePath"):
        raise HTTPException(status_code=404, detail="Item not found.")
    visibility = data.get("visibility", "private")
    allowed = data.get("uid") == user.uid or (
        data.get("uniId") == profile["uniId"]
        and (
            visibility in ("university", "public")
            or can_access_section_item(
                data, member_section_ids=reconciled_section_ids(db, profile, user.uid)
            )
        )
    )
    if not allowed:
        raise HTTPException(status_code=404, detail="Item not found.")
    if data.get("uid") != user.uid:
        safety.assert_not_blocked(db, user.uid, data.get("uid"))
    try:
        url = storage.create_signed_download_url(data["storagePath"])
    except storage.StorageNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    file_name = data.get("fileName") or "file"
    if download:
        from urllib.parse import quote

        separator = "&" if "?" in url else "?"
        url = f"{url}{separator}download={quote(str(file_name))}"
    return {"url": url, "fileName": file_name}


MAX_LIST_ITEMS = 500


@router.post("/ingest", dependencies=[Depends(enforce_llm_rate_limit)])
async def ingest(
    payload: IngestRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Add a file, link or note and run Organizer → Lecture Digest / Outline Parser → embeddings."""
    profile = load_profile(db, user.uid)
    return await orchestrator.ingest_vault_item(db, user, profile, payload)


@router.post("/items/{item_id}/retry-ingest", dependencies=[Depends(enforce_llm_rate_limit)])
async def retry_ingest(
    item_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Retry filing for a queued item now, instead of waiting for the queue."""
    profile = load_profile(db, user.uid)
    return await orchestrator.retry_ingest_item(db, user, profile, item_id)


@router.get("/items")
async def list_items(
    limit: int = MAX_LIST_ITEMS,
    offset: int = 0,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Return the student's vault items and their enrolled courses (for the tree).

    Paginated with ``limit`` (default and maximum 500) and ``offset`` so a
    large vault never returns an unbounded payload; ``hasMore`` says whether
    another page exists. The default page is unchanged for existing clients.
    """
    limit = max(1, min(int(limit), MAX_LIST_ITEMS))
    offset = max(0, int(offset))
    profile = load_profile(db, user.uid)
    base_query = db.collection(VAULT).where(filter=FieldFilter("uid", "==", user.uid))
    query = base_query.order_by("createdAt", direction="DESCENDING").limit(
        min(offset + limit + 1, MAX_LIST_ITEMS + offset + 1)
    )
    try:
        snaps = list(query.stream())
    except Exception:  # noqa: BLE001 - composite index may still be building
        # Fall back to the capped unordered query and sort in memory, so the
        # vault keeps working while the uid+createdAt index builds.
        snaps = list(base_query.limit(MAX_LIST_ITEMS).stream())
    raw = []
    for snap in snaps:
        data = snap.to_dict() or {}
        if not data.get("mergedInto"):
            raw.append(public_item(snap.id, data))
    raw.sort(key=lambda i: i.get("createdAt") or "", reverse=True)
    has_more = len(raw) > offset + limit
    items = with_contributor_names(db, raw[offset : offset + limit], viewer_uid=user.uid)
    sections_ref = (
        db.collection("universities").document(profile["uniId"]).collection("sections")
    )
    section_ids = reconciled_section_ids(db, profile, user.uid)
    sections = []
    for snap in batch_get(db, [sections_ref.document(s) for s in section_ids]):
        if not snap.exists:
            continue
        data = snap.to_dict() or {}
        sections.append(
            {
                "id": snap.id,
                "name": data.get("name") or snap.id,
                "courseId": data.get("courseId"),
                "courseCode": data.get("courseCode"),
                "memberCount": len(data.get("members") or []),
            }
        )
    sections.sort(key=lambda s: str(s.get("courseCode") or s.get("courseId") or s["id"]))
    return {
        "items": items,
        "courses": load_user_courses(db, profile),
        "semester": profile.get("semester"),
        "sections": sections,
        "limit": limit,
        "offset": offset,
        "hasMore": has_more,
    }


@router.patch("/items/{item_id}", dependencies=[Depends(write_rate_limit("vault-move", 120, 3600))])
async def move_item(
    item_id: str,
    payload: MoveRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Move an item to another course/week (null course = Unsorted) and/or rename it."""
    profile = load_profile(db, user.uid)
    ref, data = get_owned_item(db, user.uid, item_id)
    if data.get("uniId") != profile["uniId"]:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found.")
    courses = load_user_courses(db, profile)
    updates: dict[str, Any] = {**course_fields(courses, payload.courseId), "week": payload.week}
    if payload.title is not None:
        title = " ".join(payload.title.split())
        if not title:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Title cannot be empty.")
        updates["title"] = title
    # Renaming an already-shared item changes what classmates see, so the
    # new title runs Moderation first and fails closed, exactly like the
    # original share. Private renames stay instant.
    if (
        payload.title is not None
        and updates.get("title") != data.get("title")
        and data.get("visibility", "private") != "private"
    ):
        await enforce_llm_rate_limit(user)
        await moderation.enforce_moderation(
            db,
            uid=user.uid,
            uni_id=profile["uniId"],
            text=updates["title"],
            context=f"vault.rename ({data.get('visibility')})",
            trigger="vault.rename",
            item_id=item_id,
        )
    updates["filedBy"] = "user"
    updates["updatedAt"] = utc_now()
    # Sharing was granted to one course section. Moving the item to another
    # course must not carry that audience along or expose it to a new one,
    # so section sharing is retracted and the owner can share again.
    retracted = False
    if data.get("visibility") == "section" and updates.get("courseId") != data.get("courseId"):
        updates["visibility"] = "private"
        updates["sectionId"] = None
        updates["sectionScope"] = None
        updates["pinned"] = False
        retracted = True
    ref.update(updates)
    update_chunk_placement(db, user.uid, item_id, updates)
    if retracted:
        update_chunk_visibility(db, user.uid, item_id, "private", None)
    data.update(updates)
    item = with_contributor_names(db, [public_item(item_id, data)], viewer_uid=user.uid)[0]
    return {"item": item, "filedIn": filed_in_label(data), "sharingRetracted": retracted}


class VisibilityRequest(BaseModel):
    visibility: Literal["private", "section", "university", "public"]
    sectionId: Optional[str] = None
    sectionScope: Literal["own", "all"] = "own"


VISIBILITY_RANK = {"private": 0, "section": 1, "university": 2, "public": 2}


def _canonical_visibility(value: str) -> str:
    # "public" is the stored name for Public (university); accept both.
    return "public" if value in ("public", "university") else value


@router.patch("/items/{item_id}/visibility")
async def update_visibility(
    item_id: str,
    payload: VisibilityRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Widen, narrow, or retract an item's audience after filing.

    Widening (Private to Section, Section to Public (university), Private
    to Public, or moving Section sharing to a different section) runs
    Moderation first and fails closed: on block, escalate, or an
    unavailable check nothing changes. Narrowing and retracting never need
    the safety check or the AI quota, so an owner can always take material
    back immediately. Item and chunk visibility move together.
    """
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    ref, data = get_owned_item(db, user.uid, item_id)
    if data.get("uniId") != uni_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found.")
    previous_vis = _canonical_visibility(data.get("visibility", "private"))
    previous_section = data.get("sectionId")
    previous_scope_raw = section_scope_of(data)
    previous_scope = previous_scope_raw or "own"
    visibility = _canonical_visibility(payload.visibility)
    section_scope = normalize_section_scope(payload.sectionScope, visibility)

    section_id: Optional[str] = None
    if visibility == "section":
        own_sections = reconciled_section_ids(db, profile, user.uid)
        section_id = payload.sectionId
        if not section_id and previous_vis == "section":
            section_id = previous_section
        if not section_id and data.get("courseId"):
            section_id = next(
                (s for s in own_sections if s.endswith("-" + str(data["courseId"]))), None
            )
        if not section_id or section_id not in own_sections:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Choose one of your own sections to share with.",
            )
        snap = (
            db.collection("universities")
            .document(uni_id)
            .collection("sections")
            .document(section_id)
            .get()
        )
        section_course = (snap.to_dict() or {}).get("courseId") if snap.exists else None
        if data.get("courseId") and section_course and section_course != data["courseId"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="That section is for a different course than this item.",
            )
        if section_scope == "all" and not data.get("courseId"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Move this item into a course before sharing it with all sections of that course.",
            )

    if (
        visibility == previous_vis
        and section_id == previous_section
        and section_scope == (previous_scope_raw if visibility == "section" else None)
    ):
        item = with_contributor_names(db, [public_item(item_id, data)], viewer_uid=user.uid)[0]
        return {
            "item": item,
            "runId": None,
            "visibility": visibility,
            "sectionScope": section_scope,
            "moderated": False,
        }

    widening = VISIBILITY_RANK[visibility] > VISIBILITY_RANK[previous_vis] or (
        visibility == "section"
        and previous_vis == "section"
        and (
            section_id != previous_section
            or (previous_scope == "own" and section_scope == "all")
        )
    )
    if widening:
        await enforce_llm_rate_limit(user)
        text = item_share_text(db, user.uid, item_id, data)
        from app.services.vault_store import moderation_media_batches

        # Always inspect the file itself, not only when text extraction
        # came up empty: a text layer must not hide embedded media, and
        # a file with no checkable text stays private.
        media_batches = moderation_media_batches(data)
        await moderation.enforce_moderation_batches(
            db,
            uid=user.uid,
            uni_id=uni_id,
            text=text or (data.get("title") or "Shared vault item"),
            context=f"vault.share ({visibility})",
            trigger="vault.visibility",
            item_id=item_id,
            media_batches=media_batches,
        )

    updates: dict[str, Any] = {
        "visibility": visibility,
        "sectionId": section_id,
        "sectionScope": section_scope,
        "updatedAt": utc_now(),
    }
    if visibility == "private":
        updates["pinned"] = False
    ref.update(updates)
    update_chunk_visibility(db, user.uid, item_id, visibility, section_id, section_scope)
    data.update(updates)

    run_id = record_run(
        db,
        uid=user.uid,
        uni_id=uni_id,
        agent="Orchestrator",
        trigger="vault.visibility",
        input_summary=f"{data.get('title')} to {visibility}",
        output_summary=f"Updated visibility from {previous_vis} to {visibility}",
        undo={
            "type": "vault.visibility",
            "itemId": item_id,
            "previousVisibility": previous_vis,
            "previousSectionId": previous_section,
            "previousSectionScope": previous_scope_raw if previous_vis == "section" else None,
        },
        item_id=item_id,
    )
    item = with_contributor_names(db, [public_item(item_id, data)], viewer_uid=user.uid)[0]
    return {
        "item": item,
        "runId": run_id,
        "visibility": visibility,
        "sectionScope": section_scope,
        "moderated": widening,
    }


@router.delete("/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(write_rate_limit("vault-delete", 120, 3600))])
async def delete_item(
    item_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> Response:
    """Delete an item, its search chunks and its stored file."""
    ref, data = get_owned_item(db, user.uid, item_id)
    delete_item_chunks(db, user.uid, item_id)
    file_blobs.release_blob(
        db, data.get("contentHash"), data.get("storagePath"), ref_id=item_id
    )
    if data.get("kind") == "file":
        uploads.release_used(db, uid=user.uid, size_bytes=data.get("sizeBytes"))
    ref.delete()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
