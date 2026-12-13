"""Phase 5 Group Assignment Workspace routes + Group Project Manager."""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from firebase_admin import firestore
from google.cloud.firestore_v1.base_query import FieldFilter
from google.genai import types

from app.agents import group_project_manager, moderation, section_sync
from app.agents.orchestrator import read_verified_upload, resolve_upload_path
from app.agents.runs import record_run, utc_now
from app.auth import CurrentUser, get_current_user, get_db
from app.config import get_settings
from app.models.collaboration import (
    AcceptInviteLinkRequest,
    CreateGroupRequest,
    GroupSplitRequest,
    GroupTaskCreateRequest,
    GroupTaskUpdateRequest,
    InviteMemberRequest,
    RevokeInviteLinkRequest,
)
from app.services import storage, text_extract, tracker_service
from app.services import safety
from app.services.vault_store import load_profile
from app.rate_limit import enforce_llm_rate_limit

router = APIRouter(prefix="/api/groups", tags=["groups"])

INVITE_LINKS = "groupInviteLinks"
INVITE_LINK_TTL_DAYS = 7


def _invite_token_hash(token: str) -> str:
    """Only the hash is stored, so a database read never yields a usable link."""
    return hashlib.sha256(token.strip().encode("utf-8")).hexdigest()


def _load_invite(db: Any, token: str) -> tuple[Any, Optional[dict[str, Any]]]:
    ref = db.collection(INVITE_LINKS).document(_invite_token_hash(token))
    snap = ref.get()
    return ref, (snap.to_dict() if snap.exists else None)


def _get_group_or_403(db: Any, group_id: str, uid: str, uni_id: str) -> tuple[Any, dict[str, Any]]:
    ref = db.collection("groups").document(group_id)
    snap = ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data or data.get("uniId") != uni_id:
        raise HTTPException(status_code=404, detail="Group not found.")
    if uid not in (data.get("members") or []):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not a member of this group.")
    return ref, {"id": snap.id, **data}


def _assert_group_writable(group: dict[str, Any], uid: str) -> None:
    if group.get("archived") or uid in (group.get("archivedMemberUids") or []):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This group is archived from a previous semester and is read-only.",
        )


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
            if not safety.is_blocked_either(db, user.uid, matches[0].id):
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
    _assert_group_writable(group, user.uid)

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
    safety.assert_not_blocked(db, user.uid, target_uid)

    ref.update({"members": firestore.ArrayUnion([target_uid]), "updatedAt": utc_now()})
    if target_uid not in group["members"]:
        group["members"].append(target_uid)
    return {"group": group}



@router.post("/{group_id}/invite-link")
async def create_invite_link(
    group_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Create a shareable invite link; only verified same-university students can use it."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    _get_group_or_403(db, group_id, user.uid, uni_id)
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=INVITE_LINK_TTL_DAYS)
    db.collection(INVITE_LINKS).document(_invite_token_hash(token)).set(
        {
            "groupId": group_id,
            "uniId": uni_id,
            "createdBy": user.uid,
            "createdAt": now.isoformat(),
            "expiresAt": expires_at.isoformat(),
            "revoked": False,
        }
    )
    return {
        "invitePath": f"groups.html?invite={token}",
        "expiresAt": expires_at.isoformat(),
        "expiresInDays": INVITE_LINK_TTL_DAYS,
    }


@router.post("/{group_id}/invite-link/revoke")
async def revoke_invite_link(
    group_id: str,
    req: RevokeInviteLinkRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Revoke one link, or every link the caller created for this group.

    The group creator may revoke links created by any member.
    """
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    _, group = _get_group_or_403(db, group_id, user.uid, uni_id)
    is_creator = group.get("createdBy") == user.uid
    now = utc_now()
    revoked = 0
    if req.token:
        ref, invite = _load_invite(db, req.token)
        if (
            not invite
            or invite.get("groupId") != group_id
            or invite.get("uniId") != uni_id
            or (invite.get("createdBy") != user.uid and not is_creator)
        ):
            raise HTTPException(status_code=404, detail="Invite link not found.")
        if not invite.get("revoked"):
            ref.update({"revoked": True, "revokedAt": now, "revokedBy": user.uid})
            revoked = 1
        return {"revoked": revoked}
    snaps = (
        db.collection(INVITE_LINKS)
        .where(filter=FieldFilter("groupId", "==", group_id))
        .where(filter=FieldFilter("uniId", "==", uni_id))
        .stream()
    )
    for snap in snaps:
        invite = snap.to_dict() or {}
        if invite.get("revoked"):
            continue
        if invite.get("createdBy") != user.uid and not is_creator:
            continue
        snap.reference.update({"revoked": True, "revokedAt": now, "revokedBy": user.uid})
        revoked += 1
    return {"revoked": revoked}


@router.post("/invite/accept")
async def accept_invite_link(
    req: AcceptInviteLinkRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Join a group from an invite link after verified sign-in and onboarding.

    ``get_current_user`` already requires a verified university email and
    ``load_profile`` requires completed onboarding, so a signed-out visitor
    lands on login/onboarding first and only joins once both are done. The
    invite's university must match the student's own tenant.
    """
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    _, invite = _load_invite(db, req.token)
    if not invite or invite.get("revoked"):
        raise HTTPException(status_code=404, detail="This invite link is no longer valid.")
    try:
        expires_at = datetime.fromisoformat(str(invite.get("expiresAt") or ""))
    except ValueError:
        expires_at = None
    if expires_at is None or expires_at <= datetime.now(timezone.utc):
        raise HTTPException(status_code=410, detail="This invite link has expired. Ask for a new one.")
    if invite.get("uniId") != uni_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This invite is for a different university.",
        )
    ref = db.collection("groups").document(invite["groupId"])
    snap = ref.get()
    group = snap.to_dict() if snap.exists else None
    if not group or group.get("uniId") != uni_id:
        raise HTTPException(status_code=404, detail="Group not found.")
    if group.get("archived"):
        raise HTTPException(status_code=410, detail="This group is archived.")
    safety.assert_not_blocked(db, user.uid, group.get("createdBy"))
    members = list(group.get("members") or [])
    already_member = user.uid in members
    if not already_member:
        ref.update({"members": firestore.ArrayUnion([user.uid]), "updatedAt": utc_now()})
        members.append(user.uid)
    return {
        "group": {"id": snap.id, **group, "members": members},
        "alreadyMember": already_member,
    }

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
    _assert_group_writable(group, user.uid)
    settings = get_settings()

    parts: list[types.Part] = []
    if req.briefText and req.briefText.strip():
        parts.append(types.Part(text=f"Assignment brief:\n{req.briefText.strip()}"))
    path = resolve_upload_path(db, req.storagePath, req.contentHash, user, uni_id)
    if path:
        mime = (req.mimeType or "application/pdf").lower()
        data = read_verified_upload(
            db, path, req.contentHash, mime, user, uni_id,
            settings.max_upload_mb * 1024 * 1024,
        )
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
    # Re-splitting never deletes finished work: done tasks stay, and new
    # tasks that duplicate a done title are skipped.
    preserved_done = []
    for old in ref.collection("tasks").stream():
        old_data = old.to_dict() or {}
        if old_data.get("status") == "done":
            preserved_done.append({"id": old.id, **old_data})
        else:
            old.reference.delete()
    done_titles = {str(t.get("title") or "").strip().lower() for t in preserved_done}
    used_ids = {t["id"] for t in preserved_done}

    saved_tasks = list(preserved_done)
    for t in split.tasks:
        if t.title.strip().lower() in done_titles:
            continue
        task_id = t.id
        suffix = 2
        while task_id in used_ids:
            task_id = f"{t.id}-{suffix}"
            suffix += 1
        used_ids.add(task_id)
        owner_uid = t.ownerUid if t.ownerUid in (group.get("members") or []) else user.uid
        owner_name = next(
            (m["name"] for m in members if m["uid"] == owner_uid), t.ownerName
        )
        t_doc = {
            "id": task_id,
            "groupId": group_id,
            "uniId": uni_id,
            "title": t.title,
            "description": t.description,
            "ownerUid": owner_uid,
            "ownerName": owner_name,
            "dueAt": t.dueAt or due_at,
            "estimatedHours": t.estimatedHours,
            "status": "todo",
            "createdAt": now,
            "updatedAt": now,
        }
        ref.collection("tasks").document(task_id).set(t_doc)
        saved_tasks.append(t_doc)
        tracker_service.create_direct_notification(
            db,
            uid=owner_uid,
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
    return {"group": group, "tasks": saved_tasks, "preservedDone": len(preserved_done)}


def _check_due_at(due_at: Optional[str]) -> Optional[str]:
    if due_at is None:
        return None
    from datetime import date, datetime

    value = due_at.strip()
    try:
        if len(value) == 10:
            date.fromisoformat(value)
        else:
            datetime.fromisoformat(value)
    except ValueError:
        raise HTTPException(
            status_code=400, detail="Use a due date like 2026-12-18 or 2026-12-18T17:00:00."
        )
    return value


@router.post("/{group_id}/tasks")
async def add_group_task(
    group_id: str,
    req: GroupTaskCreateRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Add a task by hand. Members only; shared text runs Moderation."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    ref, group = _get_group_or_403(db, group_id, user.uid, uni_id)
    owner_uid = req.ownerUid or user.uid
    if owner_uid not in (group.get("members") or []):
        raise HTTPException(status_code=400, detail="Owner must be a group member.")
    await moderation.enforce_moderation(
        db, uid=user.uid, uni_id=uni_id,
        text=f"{req.title}\n{req.description}".strip(),
        context="group.task", trigger="group.task.add",
    )
    members = _load_member_profiles(db, group.get("members") or [])
    now = utc_now()
    task_ref = ref.collection("tasks").document()
    task = {
        "id": task_ref.id,
        "groupId": group_id,
        "uniId": uni_id,
        "title": req.title.strip(),
        "description": req.description.strip(),
        "ownerUid": owner_uid,
        "ownerName": next((m["name"] for m in members if m["uid"] == owner_uid), ""),
        "dueAt": _check_due_at(req.dueAt) or group.get("dueAt"),
        "estimatedHours": req.estimatedHours,
        "status": "todo",
        "createdAt": now,
        "updatedAt": now,
    }
    task_ref.set(task)
    record_run(
        db, uid=user.uid, uni_id=uni_id, agent="Group Project Manager",
        trigger="group.task.add", input_summary=f"Group '{group['name']}'",
        output_summary=f"Added task '{task['title']}'", item_id=group_id,
    )
    return {"task": task}


@router.patch("/{group_id}/tasks/{task_id}")
async def update_group_task(
    group_id: str,
    task_id: str,
    req: GroupTaskUpdateRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Edit a group task: status, owner, title, description, date, estimate."""
    profile = load_profile(db, user.uid)
    ref, group = _get_group_or_403(db, group_id, user.uid, profile["uniId"])
    _assert_group_writable(group, user.uid)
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
    if req.title is not None:
        updates["title"] = req.title.strip()
    if req.description is not None:
        updates["description"] = req.description.strip()
    if req.dueAt is not None:
        updates["dueAt"] = _check_due_at(req.dueAt)
    if req.estimatedHours is not None:
        updates["estimatedHours"] = req.estimatedHours
    if "title" in updates or "description" in updates:
        await moderation.enforce_moderation(
            db, uid=user.uid, uni_id=profile["uniId"],
            text=f"{updates.get('title', data.get('title') or '')}\n"
                 f"{updates.get('description', data.get('description') or '')}".strip(),
            context="group.task", trigger="group.task.edit",
        )
    t_ref.update(updates)
    data.update(updates)
    return {"task": {"id": snap.id, **data}}


@router.delete("/{group_id}/tasks/{task_id}")
async def delete_group_task(
    group_id: str,
    task_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Delete a task. Only its owner or the group creator, to prevent vandalism."""
    profile = load_profile(db, user.uid)
    ref, group = _get_group_or_403(db, group_id, user.uid, profile["uniId"])
    t_ref = ref.collection("tasks").document(task_id)
    snap = t_ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data:
        raise HTTPException(status_code=404, detail="Group task not found.")
    if user.uid not in (data.get("ownerUid"), group.get("createdBy")):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the task owner or the group creator can delete this task.",
        )
    t_ref.delete()
    record_run(
        db, uid=user.uid, uni_id=profile["uniId"], agent="Group Project Manager",
        trigger="group.task.delete", input_summary=f"Group '{group['name']}'",
        output_summary=f"Deleted task '{data.get('title')}'", item_id=group_id,
    )
    return {"deleted": task_id}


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
    _assert_group_writable(group, user.uid)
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
