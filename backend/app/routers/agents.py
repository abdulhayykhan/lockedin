"""Agent activity log (`agentRuns`) and Undo."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from google.cloud.firestore_v1.base_query import FieldFilter

from app.agents.runs import utc_now
from app.auth import CurrentUser, get_current_user, get_db
from app.services.vault_store import (
    VAULT,
    filed_in_label,
    public_item,
    update_chunk_placement,
    update_chunk_visibility,
)

router = APIRouter(prefix="/api/agents", tags=["agents"])

RUN_FIELDS = (
    "agent", "trigger", "inputSummary", "outputSummary", "status", "undoable",
    "undone", "createdAt", "parentRunId", "itemId", "error",
)


def _public_run(run_id: str, data: dict[str, Any]) -> dict[str, Any]:
    out = {k: data.get(k) for k in RUN_FIELDS if k in data}
    out["id"] = run_id
    return out


@router.get("/runs")
async def list_runs(
    limit: int = Query(default=50, ge=1, le=200),
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Return the user's most recent agent runs, newest first."""
    query = (
        db.collection("agentRuns")
        .where(filter=FieldFilter("uid", "==", user.uid))
        .limit(max(limit * 2, 100))
    )
    runs = [_public_run(s.id, s.to_dict() or {}) for s in query.stream()]
    runs.sort(key=lambda r: r.get("createdAt") or "", reverse=True)
    return {"runs": runs[:limit]}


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
        updates["pinned"] = False
    item_ref.update(updates)
    update_chunk_placement(db, uid, undo["itemId"], updates)
    if updates.get("visibility") == "private":
        update_chunk_visibility(db, uid, undo["itemId"], "private", None)
    data.update(updates)
    return {"item": public_item(undo["itemId"], data), "filedIn": filed_in_label(data)}


def _undo_visibility(db: Any, uid: str, undo: dict[str, Any]) -> dict[str, Any]:
    item_ref = db.collection(VAULT).document(undo["itemId"])
    snap = item_ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data or data.get("uid") != uid:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The item this action shared no longer exists.",
        )
    prev = undo.get("previousVisibility", "private")
    updates = {"visibility": prev, "updatedAt": utc_now()}
    if "previousSectionId" in undo:
        updates["sectionId"] = undo["previousSectionId"] if prev == "section" else None
    if prev == "private":
        updates["pinned"] = False
    item_ref.update(updates)
    # Chunks drive study retrieval, so they must retract with the item.
    update_chunk_visibility(db, uid, undo["itemId"], prev, updates.get("sectionId"))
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
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This action cannot be undone.")
    result = handler(db, user.uid, undo)
    run_ref.update({"undone": True, "undoable": False, "undoneAt": utc_now()})
    return {"runId": run_id, "undone": True, **result}
