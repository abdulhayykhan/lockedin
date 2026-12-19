"""Phase 5 Section Space & Notes Hub routes."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from google.cloud.firestore_v1.base_query import FieldFilter

from app.agents import moderation, section_sync
from app.agents.runs import utc_now
from app.auth import CurrentUser, get_current_user, get_db
from app.models.collaboration import PinToggleRequest, ShareNoteRequest
from app.services.sharing import can_access_section_item
from app.services.vault_store import VAULT, item_share_text, load_profile, public_item, update_chunk_visibility
from app.rate_limit import enforce_llm_rate_limit
from app.services import safety
from app.services.rollover import assert_section_writable
from app.services.user_flow import with_contributor_names

router = APIRouter(prefix="/api/sections", tags=["sections"])


@router.get("")
async def list_my_sections(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """List Section Spaces the user belongs to."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    sec_ref = db.collection("universities").document(uni_id).collection("sections")
    sections = []
    for sec_id in section_sync.reconciled_section_ids(db, profile, user.uid):
        snap = sec_ref.document(sec_id).get()
        if snap.exists:
            data = snap.to_dict() or {}
            sections.append(
                {"id": snap.id, **data, "memberCount": len(data.get("members") or [])}
            )
    sections.sort(key=lambda s: str(s.get("courseCode") or s.get("courseId") or s["id"]))
    return {"sections": sections}


@router.get("/{section_id}")
async def get_section_space(
    section_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Return section details, pinned/shared vault material, past papers, and Notes Hub."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    section = section_sync.get_section_or_403(
        db, uni_id, section_id, user.uid, require_cr=False
    )
    course_id = section.get("courseId")

    vault_snaps = (
        db.collection(VAULT)
        .where(filter=FieldFilter("uniId", "==", uni_id))
        .stream()
    )
    blocked = safety.blocked_uids(db, user.uid)
    shared_items = []
    past_papers = []
    for s in vault_snaps:
        d = s.to_dict() or {}
        if d.get("uid") != user.uid and d.get("uid") in blocked:
            continue
        if d.get("mergedInto"):
            continue
        vis = d.get("visibility", "private")
        if vis not in ("section", "university", "public"):
            continue
        # Section items show in their own section, and all-sections items
        # also show in every same-degree, same-semester section of the
        # course. University and public items of the same course show in
        # every section of that course.
        if vis == "section":
            if not can_access_section_item(d, member_section_ids=[section_id]):
                continue
        elif not course_id or d.get("courseId") != course_id:
            continue
        item = public_item(s.id, d)
        item["pinned"] = bool(d.get("pinned", False))
        shared_items.append(item)
        if d.get("category") == "past_paper":
            past_papers.append(item)

    shared_items = with_contributor_names(db, shared_items, viewer_uid=user.uid)
    for item in shared_items:
        if item.get("uid") != user.uid:
            # Contributor credit is the name, gated by profile privacy.
            # The owner's uid is never needed by classmates.
            item.pop("uid", None)
            item.pop("uniId", None)
    by_id = {item["id"]: item for item in shared_items}
    past_papers = [by_id[item["id"]] for item in past_papers if item["id"] in by_id]
    shared_items.sort(key=lambda x: x.get("createdAt") or "", reverse=True)
    shared_items.sort(key=lambda x: not x.get("pinned"))

    notes = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection("notesHub")
        .where(filter=FieldFilter("uniId", "==", uni_id))
        .where(filter=FieldFilter("sectionId", "==", section_id))
        .stream()
        if (s.to_dict() or {}).get("uniId") == uni_id
        and (
            (s.to_dict() or {}).get("uid") == user.uid
            or (s.to_dict() or {}).get("uid") not in blocked
        )
    ]
    for note in notes:
        if note.get("authorName"):
            note["contributorName"] = note["authorName"]
    notes.sort(key=lambda n: len(n.get("upvotes") or []), reverse=True)

    section = {**section, "memberCount": len(section.get("members") or [])}
    from app.services.cr_claims import user_name

    section = {**section, "crName": user_name(db, section.get("crUid"))}
    return {
        "section": section,
        "sharedItems": shared_items,
        "pastPapers": past_papers,
        "notes": notes,
    }


@router.post("/{section_id}/notes", dependencies=[Depends(enforce_llm_rate_limit)])
async def create_section_note(
    section_id: str,
    req: ShareNoteRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Share notes into the section Notes Hub (or promote a vault item to section visibility)."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    section = section_sync.get_section_or_403(
        db, uni_id, section_id, user.uid, require_cr=False
    )
    assert_section_writable(profile, section_id)
    v_ref = None
    shared_text = ""
    if req.vaultItemId:
        v_ref = db.collection(VAULT).document(req.vaultItemId)
        v_snap = v_ref.get()
        v_data = v_snap.to_dict() if v_snap.exists else None
        if not v_data or v_data.get("uid") != user.uid or v_data.get("uniId") != uni_id:
            raise HTTPException(status_code=404, detail="Vault item not found.")
        shared_text = item_share_text(db, user.uid, req.vaultItemId, v_data)

    await moderation.enforce_moderation(
        db,
        uid=user.uid,
        uni_id=uni_id,
        text="\n".join(p for p in (req.title, req.content, shared_text) if p),
        context=f"section.note ({section_id})",
        trigger="section.note",
        item_id=req.vaultItemId,
    )
    now = utc_now()

    if v_ref is not None:
        # Sharing into this section must never narrow an item already
        # shared wider (all sections of the course, or the university).
        already_wider = v_data.get("visibility") in ("university", "public") or (
            v_data.get("visibility") == "section" and v_data.get("sectionScope") == "all"
        )
        if not already_wider:
            v_ref.update(
                {
                    "visibility": "section",
                    "sectionId": section_id,
                    "sectionScope": "own",
                    "updatedAt": now,
                }
            )
            update_chunk_visibility(db, user.uid, req.vaultItemId, "section", section_id, "own")

    note_ref = db.collection("notesHub").document()
    note_doc = {
        "id": note_ref.id,
        "uid": user.uid,
        "authorName": profile.get("name") or "Student",
        "uniId": uni_id,
        "sectionId": section_id,
        "courseId": section.get("courseId"),
        "title": req.title.strip(),
        "content": req.content.strip(),
        "topic": req.topic.strip(),
        "vaultItemId": req.vaultItemId,
        "upvotes": [user.uid],
        "pinned": False,
        "createdAt": now,
    }
    note_ref.set(note_doc)
    return {"note": note_doc}


@router.post("/{section_id}/notes/{note_id}/upvote")
async def toggle_note_upvote(
    section_id: str,
    note_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Toggle upvote on a Notes Hub entry."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    section_sync.get_section_or_403(db, uni_id, section_id, user.uid, require_cr=False)
    assert_section_writable(profile, section_id)

    ref = db.collection("notesHub").document(note_id)
    snap = ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data or data.get("sectionId") != section_id or data.get("uniId") != uni_id:
        raise HTTPException(status_code=404, detail="Note not found.")
    safety.assert_not_blocked(db, user.uid, data.get("uid"))

    upvotes = list(data.get("upvotes") or [])
    if user.uid in upvotes:
        upvotes.remove(user.uid)
    else:
        upvotes.append(user.uid)
    ref.update({"upvotes": upvotes})
    data["upvotes"] = upvotes
    return {"note": {"id": snap.id, **data}}


@router.post("/{section_id}/items/{item_id}/pin")
async def pin_section_item(
    section_id: str,
    item_id: str,
    req: PinToggleRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """CR pins or unpins a shared item or note in Section Space."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    section = section_sync.get_section_or_403(
        db, uni_id, section_id, user.uid, require_cr=True
    )

    for col in (VAULT, "notesHub"):
        ref = db.collection(col).document(item_id)
        snap = ref.get()
        if not snap.exists:
            continue
        data = snap.to_dict() or {}
        if data.get("uniId") != uni_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tenant mismatch.")
        if col == VAULT:
            vis = data.get("visibility", "private")
            visible_here = can_access_section_item(data, member_section_ids=[section_id]) or (
                vis in ("university", "public")
                and section.get("courseId")
                and data.get("courseId") == section.get("courseId")
            )
        else:
            visible_here = data.get("sectionId") == section_id
        if not visible_here:
            raise HTTPException(status_code=404, detail="Item not found in this section.")
        if (
            col == VAULT
            and data.get("visibility") == "section"
            and data.get("sectionScope") == "all"
            and data.get("sectionId") != section_id
        ):
            # Pinned is one shared flag, so only the anchor section CR may
            # change it for an all-sections item.
            raise HTTPException(
                status_code=403,
                detail="Only the CR of the section that shared this item can pin it.",
            )
        ref.update({"pinned": req.pinned})
        return {"id": item_id, "pinned": req.pinned}
    raise HTTPException(status_code=404, detail="Item not found.")
