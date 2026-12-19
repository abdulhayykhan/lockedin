"""Report/block, CR claims, direct messages, and notification preferences."""

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from app.services import document_store as firestore
from app.services.document_store import FieldFilter

from app.agents import moderation
from app.agents.runs import utc_now
from app.agents.section_sync import cohort_id_of, user_cohorts
from app.auth import CurrentUser, get_current_user, get_db
from app.models.flow_c import (
    BlockRequest,
    CrClaimRequest,
    CrTransferRequest,
    DirectMessageRequest,
    NotificationPreferencesRequest,
    PushSubscriptionRequest,
    ReportRequest,
)
from app.rate_limit import check_rate_limit, write_rate_limit
from app.services import cr_claims, safety, web_push
from app.services.vault_store import VAULT, load_profile

router = APIRouter(prefix="/api", tags=["safety"])


def _user_doc(db: Any, uid: str) -> Optional[dict[str, Any]]:
    snap = db.collection("users").document(uid).get()
    return snap.to_dict() if snap.exists else None


# ------------------------------------------------------------------- reports


def _resolve_report_target(
    db: Any, profile: dict[str, Any], uid: str, req: ReportRequest
) -> dict[str, Any]:
    """Validate the reporter may see the target; return author + excerpt.

    Raises 404 for anything the reporter is not entitled to see, so the
    report endpoint never confirms private content exists.
    """
    uni_id = profile["uniId"]
    not_found = HTTPException(status_code=404, detail="That content was not found.")
    target_type, target_id, parent_id = req.targetType, req.targetId, req.parentId

    if target_type == "profile":
        data = _user_doc(db, target_id)
        if not data or not data.get("onboarded") or data.get("deleted"):
            raise not_found
        # A profile the reporter cannot see cannot be reported by uid
        # guessing; visible-content reports remain available.
        vis = (data.get("privacy") or {}).get("profileVisibility", "public")
        if vis == "private" or (vis == "university" and data.get("uniId") != uni_id):
            raise not_found
        return {"reportedUid": target_id, "uniId": data.get("uniId"), "excerpt": data.get("name") or ""}
    if target_type == "post":
        snap = db.collection("posts").document(target_id).get()
        data = snap.to_dict() if snap.exists else None
        if not data or not (data.get("visibility") == "public" or data.get("uniId") == uni_id):
            raise not_found
        return {"reportedUid": data.get("uid"), "uniId": data.get("uniId"), "excerpt": f"{data.get('title') or ''}\n{data.get('content') or ''}"[:400]}
    if target_type == "comment":
        if not parent_id:
            raise not_found
        post_snap = db.collection("posts").document(parent_id).get()
        post = post_snap.to_dict() if post_snap.exists else None
        if not post or not (post.get("visibility") == "public" or post.get("uniId") == uni_id):
            raise not_found
        snap = (
            db.collection("posts")
            .document(parent_id)
            .collection("comments")
            .document(target_id)
            .get()
        )
        data = snap.to_dict() if snap.exists else None
        if not data:
            raise not_found
        return {"reportedUid": data.get("uid"), "uniId": post.get("uniId"), "excerpt": (data.get("text") or "")[:400]}
    if target_type == "room":
        snap = db.collection("rooms").document(target_id).get()
        data = snap.to_dict() if snap.exists else None
        if not data:
            raise not_found
        return {"reportedUid": data.get("createdBy"), "uniId": data.get("uniId"), "excerpt": f"{data.get('name') or ''}\n{data.get('description') or ''}"[:400]}
    if target_type == "room_message":
        if not parent_id:
            raise not_found
        room_snap = db.collection("rooms").document(parent_id).get()
        room = room_snap.to_dict() if room_snap.exists else None
        if not room or uid not in (room.get("members") or []):
            raise not_found
        snap = (
            db.collection("rooms")
            .document(parent_id)
            .collection("messages")
            .document(target_id)
            .get()
        )
        data = snap.to_dict() if snap.exists else None
        if not data:
            raise not_found
        return {"reportedUid": data.get("uid"), "uniId": room.get("uniId"), "excerpt": (data.get("text") or "")[:400]}
    if target_type == "vault_item":
        snap = db.collection(VAULT).document(target_id).get()
        data = snap.to_dict() if snap.exists else None
        if not data or data.get("uniId") != uni_id:
            raise not_found
        visibility = data.get("visibility", "private")
        from app.agents.section_sync import reconciled_section_ids

        from app.services.sharing import can_access_section_item

        entitled = visibility in ("university", "public") or (
            visibility == "section"
            and (
                can_access_section_item(
                    data,
                    member_section_ids=reconciled_section_ids(db, profile, uid),
                )
                or data.get("sectionId") in (profile.get("archivedSectionIds") or [])
            )
        )
        if not entitled:
            raise not_found
        return {"reportedUid": data.get("uid"), "uniId": uni_id, "excerpt": f"{data.get('title') or ''}\n{data.get('summary') or ''}"[:400]}
    if target_type == "section_note":
        snap = db.collection("notesHub").document(target_id).get()
        data = snap.to_dict() if snap.exists else None
        member_sections = (profile.get("sectionIds") or []) + (
            profile.get("archivedSectionIds") or []
        )
        if not data or data.get("uniId") != uni_id or data.get("sectionId") not in member_sections:
            raise not_found
        return {"reportedUid": data.get("uid"), "uniId": uni_id, "excerpt": f"{data.get('title') or ''}\n{data.get('content') or ''}"[:400]}
    if target_type == "direct_message":
        if not parent_id:
            raise not_found
        thread_snap = db.collection("directThreads").document(parent_id).get()
        thread = thread_snap.to_dict() if thread_snap.exists else None
        if not thread or uid not in (thread.get("users") or []):
            raise not_found
        snap = (
            db.collection("directThreads")
            .document(parent_id)
            .collection("messages")
            .document(target_id)
            .get()
        )
        data = snap.to_dict() if snap.exists else None
        if not data:
            raise not_found
        return {"reportedUid": data.get("uid"), "uniId": uni_id, "excerpt": (data.get("text") or "")[:400]}
    if target_type == "deadline":
        snap = db.collection("deadlines").document(target_id).get()
        data = snap.to_dict() if snap.exists else None
        if not data or data.get("uniId") != uni_id:
            raise not_found
        from app.agents.section_sync import reconciled_section_ids

        reconciled = reconciled_section_ids(db, profile, uid)
        member = data.get("sectionId") in reconciled or (
            data.get("audienceType") == "whole_section"
            and data.get("cohortId")
            in user_cohorts({**profile, "sectionIds": reconciled})
        )
        if not member:
            raise not_found
        return {"reportedUid": data.get("createdBy"), "uniId": uni_id, "excerpt": (data.get("title") or "")[:400]}
    if target_type == "group":
        snap = db.collection("groups").document(target_id).get()
        data = snap.to_dict() if snap.exists else None
        if not data or data.get("uniId") != uni_id or uid not in (data.get("members") or []):
            raise not_found
        return {"reportedUid": data.get("createdBy"), "uniId": uni_id, "excerpt": (data.get("name") or "")[:400]}
    raise not_found


@router.post("/safety/reports")
async def create_report(
    req: ReportRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Report shared content or a profile into the moderation queue."""
    profile = load_profile(db, user.uid)
    if check_rate_limit(f"report:{user.uid}", 20, 3600) is not None:
        raise HTTPException(status_code=429, detail="Too many reports. Try again later.")
    target = _resolve_report_target(db, profile, user.uid, req)
    if target.get("reportedUid") == user.uid:
        raise HTTPException(status_code=400, detail="You cannot report your own content.")
    existing = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection(safety.REPORTS)
        .where(filter=FieldFilter("reporterUid", "==", user.uid))
        .where(filter=FieldFilter("targetType", "==", req.targetType))
        .where(filter=FieldFilter("targetId", "==", req.targetId))
        .stream()
        if (s.to_dict() or {}).get("status") in ("pending", "pending_university_admin")
    ]
    urgent = req.category in safety.URGENT_CATEGORIES
    if existing:
        return {
            "report": existing[0],
            "alreadyReported": True,
            "responseExpectation": safety.response_expectation(urgent),
        }
    ref = db.collection(safety.REPORTS).document()
    report = {
        "id": ref.id,
        "source": "student_report",
        "reporterUid": user.uid,
        "reporterName": profile.get("name"),
        "reportedUid": target.get("reportedUid"),
        "uniId": profile["uniId"],
        "targetUniId": target.get("uniId"),
        "targetType": req.targetType,
        "targetId": req.targetId,
        "parentId": req.parentId,
        "category": req.category,
        "details": req.details.strip(),
        "excerpt": target.get("excerpt") or "",
        "priority": "urgent" if urgent else "normal",
        "status": "pending",
        "responseDueAt": safety.response_due_at(urgent),
        "createdAt": utc_now(),
    }
    ref.set(report)
    safety.audit(
        db,
        actor_uid=user.uid,
        action="report.created",
        uni_id=profile["uniId"],
        target_type=req.targetType,
        target_id=req.targetId,
        details={"reportId": ref.id, "category": req.category},
    )
    return {"report": report, "responseExpectation": safety.response_expectation(urgent)}


@router.get("/safety/reports/mine")
async def my_reports(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    load_profile(db, user.uid)
    reports = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection(safety.REPORTS)
        .where(filter=FieldFilter("reporterUid", "==", user.uid))
        .limit(100)
        .stream()
    ]
    reports.sort(key=lambda r: r.get("createdAt") or "", reverse=True)
    return {
        "reports": reports,
        "responseExpectation": safety.response_expectation(),
    }


# -------------------------------------------------------------------- blocks


@router.post("/safety/blocks", dependencies=[Depends(write_rate_limit("block", 30, 3600))])
async def block_user(
    req: BlockRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Block a student: immediate, mutual for interaction, reversible."""
    profile = load_profile(db, user.uid)
    if req.targetUid == user.uid:
        raise HTTPException(status_code=400, detail="You cannot block yourself.")
    target = _user_doc(db, req.targetUid)
    if not target or not target.get("onboarded"):
        raise HTTPException(status_code=404, detail="Student not found.")
    ref = db.collection(safety.BLOCKS).document(
        safety.block_doc_id(user.uid, req.targetUid)
    )
    if not ref.get().exists:
        ref.set(
            {
                "id": ref.id,
                "blockerUid": user.uid,
                "blockedUid": req.targetUid,
                "uniId": profile["uniId"],
                "blockedUniId": target.get("uniId"),
                "createdAt": utc_now(),
            }
        )
    # A block ends any connection between the two students.
    pair_id = "__".join(sorted([user.uid, req.targetUid]))
    conn_ref = db.collection("connections").document(pair_id)
    if conn_ref.get().exists:
        conn_ref.delete()
    safety.audit(
        db,
        actor_uid=user.uid,
        action="user.blocked",
        uni_id=profile["uniId"],
        target_type="profile",
        target_id=req.targetUid,
    )
    return {
        "blocked": True,
        "targetUid": req.targetUid,
        "effect": (
            "This student can no longer message or connect with you, and you "
            "will stop seeing each other's posts, comments, and room messages."
        ),
    }


@router.delete("/safety/blocks/{target_uid}")
async def unblock_user(
    target_uid: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    ref = db.collection(safety.BLOCKS).document(
        safety.block_doc_id(user.uid, target_uid)
    )
    if ref.get().exists:
        ref.delete()
    safety.audit(
        db,
        actor_uid=user.uid,
        action="user.unblocked",
        uni_id=profile["uniId"],
        target_type="profile",
        target_id=target_uid,
    )
    return {"blocked": False, "targetUid": target_uid}


@router.get("/safety/blocks")
async def list_blocks(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    load_profile(db, user.uid)
    blocks = []
    for snap in (
        db.collection(safety.BLOCKS)
        .where(filter=FieldFilter("blockerUid", "==", user.uid))
        .limit(200)
        .stream()
    ):
        data = snap.to_dict() or {}
        target = _user_doc(db, data.get("blockedUid")) or {}
        blocks.append(
            {
                "targetUid": data.get("blockedUid"),
                "name": target.get("name") or "Student",
                "uniName": target.get("uniName"),
                "createdAt": data.get("createdAt"),
            }
        )
    return {"blocks": blocks}


# ----------------------------------------------------------------- CR claims


@router.get("/cr/status")
async def cr_status(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Current CR and pending claims for every cohort the student is in."""
    profile = load_profile(db, user.uid)
    cohorts = []
    for cohort in sorted(user_cohorts(profile)):
        try:
            cohorts.append(cr_claims.cohort_status(db, profile, user.uid, cohort))
        except HTTPException:
            continue
    return {"cohorts": cohorts}


@router.post("/cr/claims", dependencies=[Depends(write_rate_limit("cr-claim", 30, 3600))])
async def claim_cr(
    req: CrClaimRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Claim CR for your own cohort. This alone grants nothing."""
    profile = load_profile(db, user.uid)
    sections = cr_claims.assert_cohort_member(db, profile, user.uid, req.cohortId)
    if cr_claims.current_cr_uid(sections) is not None:
        raise HTTPException(
            status_code=409,
            detail="This section already has a CR. Ask them to transfer, or ask an admin.",
        )
    ref = db.collection(cr_claims.CR_CLAIMS).document(
        cr_claims.claim_id(profile["uniId"], req.cohortId, user.uid)
    )
    existing = ref.get()
    if existing.exists and (existing.to_dict() or {}).get("status") == "pending":
        claim = {"id": ref.id, **(existing.to_dict() or {})}
        return {"claim": cr_claims.public_claim(db, claim, user.uid), "alreadyClaimed": True}
    if existing.exists:
        # Cooldown: a withdrawn/rejected/superseded claim cannot be
        # re-filed instantly to spam the whole cohort with notifications.
        decided_raw = str((existing.to_dict() or {}).get("decidedAt") or "")
        try:
            decided = datetime.fromisoformat(decided_raw)
        except ValueError:
            decided = None
        if decided is not None and decided > datetime.now(timezone.utc) - timedelta(hours=24):
            raise HTTPException(
                status_code=429,
                detail="You recently had a CR claim decided or withdrawn. Try again tomorrow.",
            )
    claim = {
        "id": ref.id,
        "uniId": profile["uniId"],
        "cohortId": req.cohortId,
        "claimantUid": user.uid,
        "claimantName": profile.get("name") or "Student",
        "approvals": [],
        "status": "pending",
        "createdAt": utc_now(),
    }
    ref.set(claim)
    safety.audit(
        db,
        actor_uid=user.uid,
        action="cr.claim_created",
        uni_id=profile["uniId"],
        target_type="cohort",
        target_id=req.cohortId,
        details={"claimId": ref.id},
    )
    # Tell cohort members a claim is waiting for their approval.
    from app.services.tracker_service import create_direct_notification

    for member_uid in cr_claims.cohort_members(sections)[:200]:
        if member_uid == user.uid:
            continue
        create_direct_notification(
            db,
            uid=member_uid,
            uni_id=profile["uniId"],
            title="CR claim in your section",
            body=(
                f"{claim['claimantName']} claimed the CR role for {req.cohortId}. "
                f"It needs {cr_claims.APPROVALS_REQUIRED} classmate approvals. "
                "Approve in Section Space if they are your CR."
            ),
            urgency="medium",
            category="section",
        )
    return {"claim": cr_claims.public_claim(db, claim, user.uid)}


@router.post("/cr/claims/{claim_id}/approve", dependencies=[Depends(write_rate_limit("cr-approve", 30, 3600))])
async def approve_cr_claim(
    claim_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    ref = db.collection(cr_claims.CR_CLAIMS).document(claim_id)
    snap = ref.get()
    claim = snap.to_dict() if snap.exists else None
    if not claim or claim.get("uniId") != profile["uniId"] or claim.get("status") != "pending":
        raise HTTPException(status_code=404, detail="CR claim not found.")
    if claim.get("claimantUid") == user.uid:
        raise HTTPException(
            status_code=403, detail="You cannot approve your own CR claim."
        )
    cr_claims.assert_cohort_member(db, profile, user.uid, claim["cohortId"])
    safety.assert_not_blocked(db, user.uid, claim["claimantUid"])
    # ArrayUnion so two classmates approving at once cannot overwrite
    # each other's approval; re-read for the authoritative count.
    if user.uid not in (claim.get("approvals") or []):
        ref.update(
            {"approvals": firestore.ArrayUnion([user.uid]), "updatedAt": utc_now()}
        )
    fresh = ref.get()
    claim = {**claim, **(fresh.to_dict() or {})}
    if claim.get("status") == "approved":
        return {
            "claim": cr_claims.public_claim(db, {"id": claim_id, **claim}, user.uid),
            "isCrNow": True,
        }
    if claim.get("status") != "pending":
        raise HTTPException(status_code=404, detail="CR claim not found.")
    approvals = list(claim.get("approvals") or [])
    safety.audit(
        db,
        actor_uid=user.uid,
        action="cr.claim_approval",
        uni_id=profile["uniId"],
        target_type="cohort",
        target_id=claim["cohortId"],
        details={"claimId": claim_id, "approvals": len(approvals)},
    )
    if len(approvals) >= cr_claims.APPROVALS_REQUIRED:
        try:
            result = cr_claims.approve_claim(
                db, {"id": claim_id, **claim}, actor_uid=user.uid, source="classmate_approvals"
            )
        except HTTPException:
            fresh = ref.get()
            fresh_claim = fresh.to_dict() if fresh.exists else {}
            if (fresh_claim or {}).get("status") == "approved":
                return {
                    "claim": cr_claims.public_claim(
                        db, {"id": claim_id, **(fresh_claim or {})}, user.uid
                    ),
                    "isCrNow": True,
                }
            raise
        from app.services.tracker_service import create_direct_notification

        create_direct_notification(
            db,
            uid=claim["claimantUid"],
            uni_id=profile["uniId"],
            title="You are now CR",
            body=f"Classmates approved your CR claim for {claim['cohortId']}.",
            urgency="high",
            category="section",
        )
        return {
            "claim": cr_claims.public_claim(db, result["claim"], user.uid),
            "isCrNow": True,
        }
    return {"claim": cr_claims.public_claim(db, {"id": claim_id, **claim}, user.uid), "isCrNow": False}


@router.post("/cr/claims/{claim_id}/withdraw")
async def withdraw_cr_claim(
    claim_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    ref = db.collection(cr_claims.CR_CLAIMS).document(claim_id)
    snap = ref.get()
    claim = snap.to_dict() if snap.exists else None
    if not claim or claim.get("claimantUid") != user.uid or claim.get("status") != "pending":
        raise HTTPException(status_code=404, detail="CR claim not found.")
    ref.update({"status": "withdrawn", "decidedAt": utc_now()})
    safety.audit(
        db,
        actor_uid=user.uid,
        action="cr.claim_withdrawn",
        uni_id=profile["uniId"],
        target_type="cohort",
        target_id=claim["cohortId"],
    )
    return {"withdrawn": True}


@router.post("/cr/transfer", dependencies=[Depends(write_rate_limit("cr-transfer", 30, 3600))])
async def transfer_cr(
    req: CrTransferRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Current CR hands the role to another cohort member."""
    profile = load_profile(db, user.uid)
    sections = cr_claims.assert_cohort_member(db, profile, user.uid, req.cohortId)
    if cr_claims.current_cr_uid(sections) != user.uid:
        raise HTTPException(status_code=403, detail="Only the current CR can transfer the role.")
    if req.targetUid not in cr_claims.cohort_members(sections):
        raise HTTPException(status_code=400, detail="The new CR must be a member of this section.")
    safety.assert_not_blocked(db, user.uid, req.targetUid)
    result = cr_claims.set_cohort_cr(
        db,
        uni_id=profile["uniId"],
        cohort_id=req.cohortId,
        cr_uid=req.targetUid,
        actor_uid=user.uid,
        action="cr.transferred",
    )
    return {"transferred": True, **result}


@router.post("/cr/resign", dependencies=[Depends(write_rate_limit("cr-resign", 30, 3600))])
async def resign_cr(
    req: CrClaimRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    sections = cr_claims.assert_cohort_member(db, profile, user.uid, req.cohortId)
    if cr_claims.current_cr_uid(sections) != user.uid:
        raise HTTPException(status_code=403, detail="You are not the CR of this section.")
    result = cr_claims.set_cohort_cr(
        db,
        uni_id=profile["uniId"],
        cohort_id=req.cohortId,
        cr_uid=None,
        actor_uid=user.uid,
        action="cr.resigned",
    )
    return {"resigned": True, **result}


# ------------------------------------------------------------ direct messages


def _connection(db: Any, uid_a: str, uid_b: str) -> Optional[dict[str, Any]]:
    pair_id = "__".join(sorted([uid_a, uid_b]))
    snap = db.collection("connections").document(pair_id).get()
    return {"id": pair_id, **(snap.to_dict() or {})} if snap.exists else None


def _thread_id(uid_a: str, uid_b: str) -> str:
    return "__".join(sorted([uid_a, uid_b]))


@router.get("/messages/threads")
async def list_threads(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Accepted connections the student can message, with unread counts."""
    load_profile(db, user.uid)
    blocked = safety.blocked_uids(db, user.uid)
    threads = []
    for snap in (
        db.collection("connections")
        .where(filter=FieldFilter("users", "array_contains", user.uid))
        .limit(200)
        .stream()
    ):
        conn = snap.to_dict() or {}
        if conn.get("status") != "accepted":
            continue
        other_uid = next((u for u in conn.get("users") or [] if u != user.uid), None)
        if not other_uid or other_uid in blocked:
            continue
        other = _user_doc(db, other_uid) or {}
        thread_id = _thread_id(user.uid, other_uid)
        messages = [
            s.to_dict() or {}
            for s in db.collection("directThreads")
            .document(thread_id)
            .collection("messages")
            .limit(500)
            .stream()
        ]
        unread = len(
            [
                m
                for m in messages
                if m.get("uid") == other_uid and user.uid not in (m.get("readBy") or [])
            ]
        )
        threads.append(
            {
                "threadId": thread_id,
                "otherUid": other_uid,
                "otherName": other.get("name") or "Student",
                "otherUniName": other.get("uniName"),
                "unread": unread,
                "messageCount": len(messages),
            }
        )
    return {"threads": threads}


@router.get("/messages/{other_uid}")
async def list_messages(
    other_uid: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    load_profile(db, user.uid)
    conn = _connection(db, user.uid, other_uid)
    if not conn or conn.get("status") != "accepted":
        raise HTTPException(
            status_code=403,
            detail="Direct messages are for accepted connections only.",
        )
    thread_id = _thread_id(user.uid, other_uid)
    messages = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection("directThreads")
        .document(thread_id)
        .collection("messages")
        .limit(500)
        .stream()
    ]
    messages.sort(key=lambda m: m.get("createdAt") or "")
    other = _user_doc(db, other_uid) or {}
    return {
        "threadId": thread_id,
        "otherUid": other_uid,
        "otherName": other.get("name") or "Student",
        "blocked": safety.is_blocked_either(db, user.uid, other_uid),
        "messages": messages[-100:],
    }


# Moderation charges its own budget only when the LLM runs; clean
# DMs from established senders pass the deterministic prefilter.
@router.post("/messages/{other_uid}", dependencies=[Depends(write_rate_limit("direct-message", 240, 600))])
async def send_message(
    other_uid: str,
    req: DirectMessageRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Connection-scoped DM, moderation-checked, honoring allowMessages."""
    profile = load_profile(db, user.uid)
    if other_uid == user.uid:
        raise HTTPException(status_code=400, detail="You cannot message yourself.")
    conn = _connection(db, user.uid, other_uid)
    if not conn or conn.get("status") != "accepted":
        raise HTTPException(
            status_code=403,
            detail="Direct messages are for accepted connections only. Connect first.",
        )
    safety.assert_not_blocked(db, user.uid, other_uid)
    other = _user_doc(db, other_uid)
    if not other or not other.get("onboarded"):
        raise HTTPException(status_code=404, detail="Student not found.")
    allow = (other.get("privacy") or {}).get("allowMessages", "verified")
    if allow == "none":
        raise HTTPException(
            status_code=403, detail="This student does not accept direct messages."
        )
    # allowMessages "connections" and "verified" both pass here because
    # messaging is connection-scoped either way; the setting can only
    # narrow access, never widen it past an accepted connection.
    await moderation.enforce_moderation(
        db,
        uid=user.uid,
        uni_id=profile["uniId"],
        text=req.text,
        context="direct_message",
        trigger="messages.send",
        item_id=_thread_id(user.uid, other_uid),
    )
    thread_id = _thread_id(user.uid, other_uid)
    thread_ref = db.collection("directThreads").document(thread_id)
    if not thread_ref.get().exists:
        thread_ref.set(
            {
                "id": thread_id,
                "users": sorted([user.uid, other_uid]),
                "createdAt": utc_now(),
            }
        )
    ref = thread_ref.collection("messages").document()
    message = {
        "id": ref.id,
        "uid": user.uid,
        "authorName": profile.get("name") or "Student",
        "text": req.text.strip(),
        "readBy": [user.uid],
        "createdAt": utc_now(),
    }
    ref.set(message)
    from app.services.tracker_service import create_direct_notification

    # Generic notification: message text never rides in in-app/push
    # previews where a lock screen or shared device could expose it.
    create_direct_notification(
        db,
        uid=other_uid,
        uni_id=other.get("uniId") or profile["uniId"],
        title="New message",
        body="You have a new message from a connection.",
        urgency="medium",
        category="messages",
    )
    return {"message": message, "threadId": thread_id}


@router.post("/messages/{other_uid}/read")
async def mark_messages_read(
    other_uid: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    load_profile(db, user.uid)
    conn = _connection(db, user.uid, other_uid)
    if not conn or conn.get("status") != "accepted":
        raise HTTPException(
            status_code=403,
            detail="Direct messages are for accepted connections only.",
        )
    thread_id = _thread_id(user.uid, other_uid)
    updated = 0
    for snap in (
        db.collection("directThreads")
        .document(thread_id)
        .collection("messages")
        .limit(500)
        .stream()
    ):
        data = snap.to_dict() or {}
        if data.get("uid") == other_uid and user.uid not in (data.get("readBy") or []):
            snap.reference.update({"readBy": firestore.ArrayUnion([user.uid])})
            updated += 1
    return {"read": updated}


# ------------------------------------------------- notification preferences


@router.get("/notifications/preferences")
async def get_preferences(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    config = web_push.vapid_config()
    subscriptions = [
        s.id
        for s in db.collection(safety.PUSH_SUBSCRIPTIONS)
        .where(filter=FieldFilter("uid", "==", user.uid))
        .limit(10)
        .stream()
    ]
    return {
        "preferences": safety.default_notification_preferences(profile),
        "emailDeadlineReminders": profile.get("emailDeadlineReminders") is True,
        "push": {
            "configured": config is not None,
            "publicKey": config["publicKey"] if config else None,
            "subscriptions": len(subscriptions),
            "blocker": (
                None
                if config
                else "Push is not switched on yet: an operator must set the "
                "VAPID keys in the deployment environment first. In-app and "
                "email preferences below already work."
            ),
        },
    }


@router.patch("/notifications/preferences", dependencies=[Depends(write_rate_limit("notif-prefs", 60, 3600))])
async def update_preferences(
    req: NotificationPreferencesRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    prefs = safety.default_notification_preferences(profile)
    for category, channels in (req.categories or {}).items():
        if category not in prefs["categories"]:
            raise HTTPException(status_code=400, detail=f"Unknown category: {category}")
        for channel, value in (channels or {}).items():
            if channel not in ("inApp", "email", "push"):
                raise HTTPException(status_code=400, detail=f"Unknown channel: {channel}")
            prefs["categories"][category][channel] = bool(value)
    if req.quietHours is not None:
        quiet = {**prefs["quietHours"], **req.quietHours}
        tz_name = str(quiet.get("timezone") or "Asia/Karachi")[:60]
        try:
            from zoneinfo import ZoneInfo

            ZoneInfo(tz_name)
        except Exception:
            raise HTTPException(
                status_code=400, detail="Quiet hours timezone must be a valid IANA timezone."
            )
        for field in ("start", "end"):
            if safety._minutes(str(quiet.get(field) or "")) is None:
                raise HTTPException(
                    status_code=400, detail="Quiet hours use 24-hour HH:MM times."
                )
        prefs["quietHours"] = {
            "enabled": bool(quiet.get("enabled")),
            "start": quiet["start"],
            "end": quiet["end"],
            "timezone": tz_name,
        }
    db.collection("users").document(user.uid).update(
        {"notificationPreferences": prefs, "updatedAt": utc_now()}
    )
    return {"preferences": prefs}


@router.post("/notifications/push/subscribe", dependencies=[Depends(write_rate_limit("push-subscribe", 60, 3600))])
async def subscribe_push(
    req: PushSubscriptionRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    if not web_push.push_configured():
        raise HTTPException(
            status_code=503,
            detail=(
                "Push is not switched on yet. An operator must set the VAPID "
                "keys in the deployment environment before devices can subscribe."
            ),
        )
    try:
        clean = web_push.validate_subscription(
            {"endpoint": req.endpoint, "keys": req.keys}
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    import hashlib

    sub_id = hashlib.sha256(clean["endpoint"].encode("utf-8")).hexdigest()
    existing = db.collection(safety.PUSH_SUBSCRIPTIONS).document(sub_id).get()
    if existing.exists and (existing.to_dict() or {}).get("uid") != user.uid:
        # An endpoint belongs to one account; never steal/overwrite it.
        raise HTTPException(
            status_code=409, detail="This device is subscribed under another account."
        )
    if not existing.exists:
        mine = list(
            db.collection(safety.PUSH_SUBSCRIPTIONS)
            .where(filter=FieldFilter("uid", "==", user.uid))
            .limit(6)
            .stream()
        )
        if len(mine) >= 5:
            raise HTTPException(
                status_code=400,
                detail="Too many subscribed devices. Unsubscribe an old device first.",
            )
    db.collection(safety.PUSH_SUBSCRIPTIONS).document(sub_id).set(
        {
            "id": sub_id,
            "uid": user.uid,
            "uniId": profile["uniId"],
            "endpoint": clean["endpoint"],
            "keys": clean["keys"],
            "createdAt": utc_now(),
        }
    )
    return {"subscribed": True}


@router.post("/notifications/push/unsubscribe")
async def unsubscribe_push(
    req: PushSubscriptionRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    load_profile(db, user.uid)
    import hashlib

    sub_id = hashlib.sha256(req.endpoint.strip().encode("utf-8")).hexdigest()
    ref = db.collection(safety.PUSH_SUBSCRIPTIONS).document(sub_id)
    snap = ref.get()
    if snap.exists and (snap.to_dict() or {}).get("uid") == user.uid:
        ref.delete()
    return {"subscribed": False}


queue_push = safety.queue_push
process_push_outbox = safety.process_push_outbox
