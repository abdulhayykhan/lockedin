"""Agent activity log (`agentRuns`) and Undo."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from google.cloud.firestore_v1.base_query import FieldFilter

from app.agents.runs import utc_now
from app.services import flow_b
from app.auth import CurrentUser, get_current_user, get_db
from app.services.vault_store import (
    VAULT,
    filed_in_label,
    item_share_text,
    load_profile,
    moderation_media_batches,
    public_item,
    update_chunk_placement,
    update_chunk_visibility,
)

router = APIRouter(prefix="/api/agents", tags=["agents"])

RUN_FIELDS = (
    "agent", "trigger", "inputSummary", "outputSummary", "status", "undoable",
    "undone", "createdAt", "parentRunId", "itemId", "error",
    "llmSource", "llmProvider", "llmModel",
)


def _public_run(run_id: str, data: dict[str, Any]) -> dict[str, Any]:
    out = {k: data.get(k) for k in RUN_FIELDS if k in data}
    out["id"] = run_id
    out["actionType"] = flow_b.run_action_type(data.get("trigger") or "")
    out["nonReversibleReason"] = flow_b.non_reversible_reason({**data, **out})
    out["deepLink"] = flow_b.run_deep_link(data)
    return out


@router.get("/runs")
async def list_runs(
    limit: int = Query(default=50, ge=1, le=200),
    agent: str | None = Query(default=None, max_length=80),
    action_type: str | None = Query(default=None, alias="type", max_length=80),
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Return the user's agent runs, newest first, filterable by agent/type."""
    query = (
        db.collection("agentRuns")
        .where(filter=FieldFilter("uid", "==", user.uid))
        .limit(500)
    )
    runs = [_public_run(s.id, s.to_dict() or {}) for s in query.stream()]
    runs.sort(key=lambda r: r.get("createdAt") or "", reverse=True)
    agents = sorted({r.get("agent") for r in runs if r.get("agent")})
    types = sorted({r.get("actionType") for r in runs if r.get("actionType")})
    if agent:
        runs = [r for r in runs if r.get("agent") == agent]
    if action_type:
        runs = [r for r in runs if r.get("actionType") == action_type]
    return {"runs": runs[:limit], "agents": agents, "types": types}


def _undo_refile(db: Any, uid: str, undo: dict[str, Any]) -> dict[str, Any]:
    item_ref = db.collection(VAULT).document(undo["itemId"])
    snap = item_ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data or data.get("uid") != uid:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The item this action filed no longer exists.",
        )
    before = undo.get("before") or {}
    updates = {
        "courseId": before.get("courseId"),
        "courseCode": before.get("courseCode"),
        "courseTitle": before.get("courseTitle"),
        "week": before.get("week"),
        "filedBy": "user",
        "updatedAt": utc_now(),
    }
    # Restoring an earlier course must not carry section sharing to a
    # different audience; retract it like a manual move does.
    if data.get("visibility") == "section" and updates.get("courseId") != data.get("courseId"):
        updates["visibility"] = "private"
        updates["sectionId"] = None
        updates["sectionScope"] = None
        updates["pinned"] = False
    item_ref.update(updates)
    update_chunk_placement(db, uid, undo["itemId"], updates)
    if updates.get("visibility") == "private":
        update_chunk_visibility(db, uid, undo["itemId"], "private", None)
    data.update(updates)
    return {"item": public_item(undo["itemId"], data), "filedIn": filed_in_label(data)}


_VIS_RANK = {"private": 0, "section": 1, "public": 2}


async def _undo_visibility(db: Any, uid: str, undo: dict[str, Any]) -> dict[str, Any]:
    item_ref = db.collection(VAULT).document(undo["itemId"])
    snap = item_ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data or data.get("uid") != uid:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The item this action shared no longer exists.",
        )
    prev = undo.get("previousVisibility", "private")
    current = data.get("visibility", "private")
    previous_scope = undo.get("previousSectionScope") if prev == "section" else None
    current_scope = data.get("sectionScope") if current == "section" else None
    widening = _VIS_RANK.get(prev, 0) > _VIS_RANK.get(current, 0) or (
        prev == "section" and current == "section"
        and (
            undo.get("previousSectionId") != data.get("sectionId")
            or (current_scope == "own" and previous_scope == "all")
            # Restoring a legacy no-scope share reopens Finals Prep pack
            # access across sections, so it is a widening too.
            or (current_scope == "own" and previous_scope is None)
        )
    )
    if widening:
        # Undoing a narrowing is a new widening: re-check membership,
        # sharing restriction and moderation on current content.
        from app.agents import moderation
        from app.agents.section_sync import reconciled_section_ids

        profile = load_profile(db, uid)
        if prev == "section":
            target = undo.get("previousSectionId")
            if not target or target not in reconciled_section_ids(db, profile, uid):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="You are no longer in that section, so this cannot be re-shared there. Share it again from the Vault.",
                )
        # Always inspect the file itself, not only when text extraction
        # came up empty: a text layer must not hide embedded media, and
        # a file with no checkable text stays private.
        media_batches = moderation_media_batches(data)
        await moderation.enforce_moderation_batches(
            db, uid=uid, uni_id=profile["uniId"],
            text=item_share_text(db, uid, undo["itemId"], data) or (data.get("title") or "Shared vault item"),
            context=f"vault.undo-share ({prev})",
            trigger="vault.visibility.undo", item_id=undo["itemId"],
            media_batches=media_batches,
        )
    updates = {"visibility": prev, "sectionScope": previous_scope, "updatedAt": utc_now()}
    if "previousSectionId" in undo:
        updates["sectionId"] = undo["previousSectionId"] if prev == "section" else None
    if prev == "private":
        updates["pinned"] = False
    item_ref.update(updates)
    # Chunks drive study retrieval, so they must retract with the item.
    update_chunk_visibility(
        db, uid, undo["itemId"], prev, updates.get("sectionId"), previous_scope
    )
    data.update(updates)
    return {"item": public_item(undo["itemId"], data)}


UNDO_HANDLERS = {
    "vault.refile": _undo_refile,
    "vault.visibility": _undo_visibility,
}


@router.post("/runs/{run_id}/undo")
async def undo_run(
    run_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Reverse a reversible agent action using its stored undo data."""
    run_ref = db.collection("agentRuns").document(run_id)
    snap = run_ref.get()
    run = snap.to_dict() if snap.exists else None
    if not run or run.get("uid") != user.uid:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent run not found.")
    if run.get("undone"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This action was already undone.")
    undo = run.get("undo") or {}
    handler = UNDO_HANDLERS.get(undo.get("type"))
    if not run.get("undoable") or handler is None:
        reason = flow_b.non_reversible_reason(run) or "This action cannot be undone."
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=reason)
    result = handler(db, user.uid, undo)
    if hasattr(result, "__await__"):
        result = await result
    run_ref.update({"undone": True, "undoable": False, "undoneAt": utc_now()})
    return {"runId": run_id, "undone": True, **result}
