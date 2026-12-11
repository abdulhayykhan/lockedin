"""Phase 5 Group Assignment Workspace routes + Group Project Manager."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from firebase_admin import firestore
from google.cloud.firestore_v1.base_query import FieldFilter
from google.genai import types

from app.agents import group_project_manager, section_sync
from app.agents.orchestrator import validate_storage_path
from app.agents.runs import record_run, utc_now
from app.auth import CurrentUser, get_current_user, get_db
from app.config import get_settings
from app.models.collaboration import (
    CreateGroupRequest,
    GroupSplitRequest,
    GroupTaskUpdateRequest,
    InviteMemberRequest,
)
from app.services import storage, text_extract, tracker_service
from app.services.vault_store import load_profile
from app.rate_limit import enforce_llm_rate_limit

router = APIRouter(prefix="/api/groups", tags=["groups"])


def _get_group_or_403(db: Any, group_id: str, uid: str, uni_id: str) -> tuple[Any, dict[str, Any]]:
    ref = db.collection("groups").document(group_id)
    snap = ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data or data.get("uniId") != uni_id:
        raise HTTPException(status_code=404, detail="Group not found.")
    if uid not in (data.get("members") or []):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not a member of this group.")
    return ref, {"id": snap.id, **data}


def _load_member_profiles(db: Any, member_uids: list[str]) -> list[dict[str, Any]]:
    members = []
    for uid in member_uids:
        snap = db.collection("users").document(uid).get()
        d = snap.to_dict() if snap.exists else {}
        members.append(
            {
                "uid": uid,
                "name": d.get("name") or "Student",
                "skills": d.get("skills") or [],
            }
        )
    return members


@router.post("")
async def create_group(
    req: CreateGroupRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Create a group assignment workspace from a Section Space."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    section = section_sync.get_section_or_403(
        db, uni_id, req.sectionId, user.uid, require_cr=False
    )

    member_uids = [user.uid]
    for email in req.memberEmails:
        clean = email.strip().lower()
        if not clean:
            continue
        matches = list(
            db.collection("users")
            .where(filter=FieldFilter("email", "==", clean))
            .where(filter=FieldFilter("uniId", "==", uni_id))
            .limit(1)
            .stream()
        )
        if matches and matches[0].id not in member_uids:
            member_uids.append(matches[0].id)

    now = utc_now()
    ref = db.collection("groups").document()
    group_doc = {
        "id": ref.id,
        "uniId": uni_id,
        "sectionId": req.sectionId,
        "courseId": req.courseId or section.get("courseId"),
        "name": req.name.strip(),
        "dueAt": req.dueAt,
        "createdBy": user.uid,
        "members": member_uids,
        "briefSummary": "",
        "riskLevel": "low",
        "riskReason": "",
        "createdAt": now,
        "updatedAt": now,
    }
    ref.set(group_doc)
    return {"group": group_doc}


@router.get("")
async def list_groups(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """List groups the student belongs to."""
    profile = load_profile(db, user.uid)
    snaps = (
        db.collection("groups")
        .where(filter=FieldFilter("uniId", "==", profile["uniId"]))
        .where(filter=FieldFilter("members", "array_contains", user.uid))
        .stream()
    )
    groups = [{"id": s.id, **(s.to_dict() or {})} for s in snaps]
    groups.sort(key=lambda g: g.get("createdAt") or "", reverse=True)
    return {"groups": groups}


@router.get("/{group_id}")
async def get_group(
    group_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Return group metadata, member profiles, and tasks."""
    profile = load_profile(db, user.uid)
    ref, group = _get_group_or_403(db, group_id, user.uid, profile["uniId"])
    tasks = [{"id": s.id, **(s.to_dict() or {})} for s in ref.collection("tasks").stream()]
    members = _load_member_profiles(db, group.get("members") or [])
    return {"group": group, "members": members, "tasks": tasks}


@router.post("/{group_id}/invite")
async def invite_member(
    group_id: str,
    req: InviteMemberRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Invite a classmate in the same university to the group."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    ref, group = _get_group_or_403(db, group_id, user.uid, uni_id)

    target_uid = req.uid
    if not target_uid and req.email:
        matches = list(
            db.collection("users")
            .where(filter=FieldFilter("email", "==", req.email.strip().lower()))
            .limit(1)
            .stream()
        )
        if matches:
            target_uid = matches[0].id
    if not target_uid:
        raise HTTPException(status_code=404, detail="Student not found.")

    target_snap = db.collection("users").document(target_uid).get()
    target_data = target_snap.to_dict() if target_snap.exists else None
    if not target_data or target_data.get("uniId") != uni_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invited student must belong to the same university.",
        )

    ref.update({"members": firestore.ArrayUnion([target_uid]), "updatedAt": utc_now()})
    if target_uid not in group["members"]:
        group["members"].append(target_uid)
    return {"group": group}


@router.post("/{group_id}/split", dependencies=[Depends(enforce_llm_rate_limit)])
async def split_group_brief(
    group_id: str,
    req: GroupSplitRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Run Group Project Manager on a brief to split tasks by skills & flag deadline risk."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    ref, group = _get_group_or_403(db, group_id, user.uid, uni_id)
    settings = get_settings()

    parts: list[types.Part] = []
    if req.briefText and req.briefText.strip():
        parts.append(types.Part(text=f"Assignment brief:\n{req.briefText.strip()}"))
    if req.storagePath:
        validate_storage_path(req.storagePath, user, uni_id)
        data = storage.read_bytes(req.storagePath, settings.max_upload_mb * 1024 * 1024)
        mime = (req.mimeType or "application/pdf").lower()
        if text_extract.gemini_reads_inline(mime):
            parts.append(types.Part.from_bytes(data=data, mime_type=mime))
        else:
            extracted = text_extract.extract_text(data, mime)
            if extracted:
                parts.append(types.Part(text=f"Assignment brief file:\n{extracted[:40000]}"))

    if not parts:
        raise HTTPException(status_code=400, detail="Provide brief text or upload a brief file.")

    members = _load_member_profiles(db, group.get("members") or [])
    due_at = req.dueAt or group.get("dueAt")
    split = await group_project_manager.run(
        parts,
        members=members,
        due_at=due_at,
        today_iso=tracker_service.today_iso(),
        user_id=user.uid,
    )

    now = utc_now()
    # Replace existing tasks with the newly split tasks
    for old in ref.collection("tasks").stream():
        old.reference.delete()

    saved_tasks = []
    for t in split.tasks:
        t_doc = {
            "id": t.id,
            "groupId": group_id,
            "uniId": uni_id,
            "title": t.title,
            "description": t.description,
            "ownerUid": t.ownerUid,
            "ownerName": t.ownerName,
            "dueAt": t.dueAt or due_at,
            "estimatedHours": t.estimatedHours,
            "status": "todo",
            "createdAt": now,
            "updatedAt": now,
        }
        ref.collection("tasks").document(t.id).set(t_doc)
        saved_tasks.append(t_doc)
        tracker_service.create_direct_notification(
            db,
            uid=t.ownerUid,
            uni_id=uni_id,
            title=f"Group Task Assigned: {group['name']}",
            body=f"{t.title} (due {t_doc['dueAt'] or 'TBD'})",
            urgency="high" if split.riskLevel == "high" else "medium",
        )

    ref.update(
        {
            "briefSummary": split.summary,
            "riskLevel": split.riskLevel,
            "riskReason": split.riskReason,
            "dueAt": due_at,
            "updatedAt": now,
        }
    )

    record_run(
        db,
        uid=user.uid,
        uni_id=uni_id,
        agent="Group Project Manager",
        trigger="group.brief.split",
        input_summary=f"Group '{group['name']}' ({len(members)} members)",
        output_summary=f"Split into {len(saved_tasks)} tasks; risk={split.riskLevel}",
    )

    group.update(
        {
            "briefSummary": split.summary,
            "riskLevel": split.riskLevel,
            "riskReason": split.riskReason,
            "dueAt": due_at,
        }
    )
    return {"group": group, "tasks": saved_tasks}


@router.patch("/{group_id}/tasks/{task_id}")
async def update_group_task(
    group_id: str,
    task_id: str,
    req: GroupTaskUpdateRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Update a group task's status or assigned owner."""
    profile = load_profile(db, user.uid)
    ref, group = _get_group_or_403(db, group_id, user.uid, profile["uniId"])
    t_ref = ref.collection("tasks").document(task_id)
    snap = t_ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data:
        raise HTTPException(status_code=404, detail="Group task not found.")

    updates: dict[str, Any] = {"updatedAt": utc_now()}
    if req.status is not None:
        updates["status"] = req.status
    if req.ownerUid is not None:
        if req.ownerUid not in (group.get("members") or []):
            raise HTTPException(status_code=400, detail="Owner must be a group member.")
        updates["ownerUid"] = req.ownerUid
        owner_snap = db.collection("users").document(req.ownerUid).get()
        updates["ownerName"] = (owner_snap.to_dict() or {}).get("name", req.ownerUid)
    t_ref.update(updates)
    data.update(updates)
    return {"task": {"id": snap.id, **data}}


@router.post("/{group_id}/nudge")
async def nudge_inactive_members(
    group_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Send nudges to group members who still have unfinished ('todo') tasks."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    ref, group = _get_group_or_403(db, group_id, user.uid, uni_id)
    tasks = [s.to_dict() or {} for s in ref.collection("tasks").stream()]
    pending_by_owner: dict[str, list[str]] = {}
    for t in tasks:
        if t.get("status") == "todo":
            pending_by_owner.setdefault(t["ownerUid"], []).append(t.get("title", "Task"))

    nudged = []
    for owner_uid, titles in pending_by_owner.items():
        tracker_service.create_direct_notification(
            db,
            uid=owner_uid,
            uni_id=uni_id,
            title=f"Group Nudge: {group['name']}",
            body=f"Pending task(s): {', '.join(titles[:3])}",
            urgency="high",
        )
        nudged.append(owner_uid)

    record_run(
        db,
        uid=user.uid,
        uni_id=uni_id,
        agent="Group Project Manager",
        trigger="group.nudge",
        input_summary=f"Group '{group['name']}'",
        output_summary=f"Nudged {len(nudged)} member(s) with pending tasks",
    )
    return {"nudgedUids": nudged}
