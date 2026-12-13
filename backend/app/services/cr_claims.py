"""Safe CR claim and approval flow.

Nobody becomes CR by declaring it. A student may claim the CR role for
their own cohort (for example BSAI-5A) only while no CR is recorded. The
claim is visible to cohort members and takes effect only after three
classmate approvals (the claimant cannot approve their own claim) or an
authorized admin approval. Approval writes ``crUid`` to every course
section of the cohort, so there is exactly one CR per cohort. Transfer,
resignation, and admin override/revoke are audited.

Backcompat: ``is_section_cr`` no longer treats a bare ``role: "cr"``
profile field as authority. A read-only check of the live pilot on
2026-12-13 found every user on the student role and no section with a
``crUid``, so tightening this removes no real CR's access; a legacy
role-only account must claim and be approved like everyone else.
"""

from typing import Any, Optional

from fastapi import HTTPException, status
from google.cloud.firestore_v1.base_query import FieldFilter

from app.agents.runs import utc_now
from app.agents.section_sync import cohort_id_of, user_cohorts
from app.services import safety

CR_CLAIMS = "crClaims"
APPROVALS_REQUIRED = 3


def cohort_sections(db: Any, uni_id: str, cohort_id: str) -> list[dict[str, Any]]:
    """Every course section belonging to one cohort in one tenant."""
    snaps = (
        db.collection("universities")
        .document(uni_id)
        .collection("sections")
        .stream()
    )
    out = []
    for snap in snaps:
        data = snap.to_dict() or {}
        if cohort_id_of(snap.id, data.get("courseId")) == cohort_id:
            out.append({"id": snap.id, **data})
    out.sort(key=lambda s: s["id"])
    return out


def cohort_members(sections: list[dict[str, Any]]) -> list[str]:
    members: list[str] = []
    for section in sections:
        for uid in section.get("members") or []:
            if uid not in members:
                members.append(uid)
    return members


def current_cr_uid(sections: list[dict[str, Any]]) -> Optional[str]:
    for section in sections:
        if section.get("crUid"):
            return section["crUid"]
    return None


def user_name(db: Any, uid: Optional[str]) -> Optional[str]:
    if not uid:
        return None
    snap = db.collection("users").document(uid).get()
    data = snap.to_dict() if snap.exists else {}
    return (data or {}).get("name") or "Student"


def assert_cohort_member(
    db: Any, profile: dict[str, Any], uid: str, cohort_id: str
) -> list[dict[str, Any]]:
    """The caller must belong to the cohort in their own tenant."""
    uni_id = profile["uniId"]
    if cohort_id not in user_cohorts(profile):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only act on your own section.",
        )
    sections = cohort_sections(db, uni_id, cohort_id)
    if not sections or uid not in cohort_members(sections):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this section.",
        )
    return sections


def claim_id(uni_id: str, cohort_id: str, claimant_uid: str) -> str:
    return f"{uni_id}__{cohort_id}__{claimant_uid}"


def public_claim(db: Any, claim: dict[str, Any], viewer_uid: str) -> dict[str, Any]:
    approvals = list(claim.get("approvals") or [])
    return {
        "id": claim.get("id"),
        "uniId": claim.get("uniId"),
        "cohortId": claim.get("cohortId"),
        "claimantUid": claim.get("claimantUid"),
        "claimantName": claim.get("claimantName") or user_name(db, claim.get("claimantUid")),
        "status": claim.get("status"),
        "approvals": len(approvals),
        "approvalsRequired": APPROVALS_REQUIRED,
        "approvedByMe": viewer_uid in approvals,
        "isMine": claim.get("claimantUid") == viewer_uid,
        "createdAt": claim.get("createdAt"),
        "decidedAt": claim.get("decidedAt"),
        "decisionSource": claim.get("decisionSource"),
    }


def pending_claims(db: Any, uni_id: str, cohort_id: str) -> list[dict[str, Any]]:
    snaps = (
        db.collection(CR_CLAIMS)
        .where(filter=FieldFilter("uniId", "==", uni_id))
        .where(filter=FieldFilter("cohortId", "==", cohort_id))
        .where(filter=FieldFilter("status", "==", "pending"))
        .stream()
    )
    claims = [{"id": s.id, **(s.to_dict() or {})} for s in snaps]
    claims.sort(key=lambda c: c.get("createdAt") or "")
    return claims


def cohort_status(
    db: Any, profile: dict[str, Any], uid: str, cohort_id: str
) -> dict[str, Any]:
    sections = assert_cohort_member(db, profile, uid, cohort_id)
    cr_uid = current_cr_uid(sections)
    claims = pending_claims(db, profile["uniId"], cohort_id)
    return {
        "cohortId": cohort_id,
        "uniId": profile["uniId"],
        "sectionIds": [s["id"] for s in sections],
        "memberCount": len(cohort_members(sections)),
        "crUid": cr_uid,
        "crName": user_name(db, cr_uid),
        "isCr": cr_uid == uid,
        "canClaim": cr_uid is None
        and not any(c.get("claimantUid") == uid for c in claims),
        "approvalsRequired": APPROVALS_REQUIRED,
        "claims": [public_claim(db, c, uid) for c in claims],
        "howItWorks": (
            "Nobody becomes CR by declaring it. A claim needs "
            f"{APPROVALS_REQUIRED} classmate approvals or an admin approval, "
            "and the claimant cannot approve their own claim."
        ),
    }


def _sync_role(db: Any, uid: str, *, make_cr: bool) -> None:
    """Keep the profile role label in step without demoting admins.

    Authority comes from ``crUid`` on the sections, never from this label.
    """
    ref = db.collection("users").document(uid)
    snap = ref.get()
    if not snap.exists:
        return
    role = (snap.to_dict() or {}).get("role", "student")
    if make_cr and role == "student":
        ref.update({"role": "cr", "updatedAt": utc_now()})
    elif not make_cr and role == "cr":
        # Only drop the label when the student is CR of no other cohort.
        still_cr = False
        user = snap.to_dict() or {}
        uni_id = user.get("uniId")
        if uni_id:
            for section in cohort_sections_all(db, uni_id):
                if section.get("crUid") == uid:
                    still_cr = True
                    break
        if not still_cr:
            ref.update({"role": "student", "updatedAt": utc_now()})


def cohort_sections_all(db: Any, uni_id: str) -> list[dict[str, Any]]:
    snaps = (
        db.collection("universities")
        .document(uni_id)
        .collection("sections")
        .stream()
    )
    return [{"id": s.id, **(s.to_dict() or {})} for s in snaps]


def set_cohort_cr(
    db: Any,
    *,
    uni_id: str,
    cohort_id: str,
    cr_uid: Optional[str],
    actor_uid: str,
    action: str,
    details: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Write one CR (or none) across every course section of the cohort."""
    sections = cohort_sections(db, uni_id, cohort_id)
    if not sections:
        raise HTTPException(status_code=404, detail="Section not found.")
    if cr_uid is not None and cr_uid not in cohort_members(sections):
        raise HTTPException(
            status_code=400, detail="The CR must be a member of this section."
        )
    previous = current_cr_uid(sections)
    now = utc_now()
    sec_ref = db.collection("universities").document(uni_id).collection("sections")
    # One batch: a cohort never ends up with two different CRs because a
    # write failed halfway across its course sections.
    batch = db.batch()
    for section in sections:
        batch.update(
            sec_ref.document(section["id"]),
            {"crUid": cr_uid, "crUpdatedAt": now, "crUpdatedBy": actor_uid},
        )
    batch.commit()
    if previous and previous != cr_uid:
        _sync_role(db, previous, make_cr=False)
    if cr_uid:
        _sync_role(db, cr_uid, make_cr=True)
    safety.audit(
        db,
        actor_uid=actor_uid,
        action=action,
        uni_id=uni_id,
        target_type="cohort",
        target_id=cohort_id,
        details={
            "previousCrUid": previous,
            "crUid": cr_uid,
            "sectionIds": [s["id"] for s in sections],
            **(details or {}),
        },
    )
    return {"previousCrUid": previous, "crUid": cr_uid, "sectionIds": [s["id"] for s in sections]}


def approve_claim(
    db: Any, claim: dict[str, Any], *, actor_uid: str, source: str
) -> dict[str, Any]:
    """Finalize a claim atomically: crUid + claim statuses in one transaction.

    Re-checks inside the transaction that the cohort still has no CR and
    the claimant is still a cohort member, so a claim approved after the
    claimant left (or after a rival claim won) cannot install a CR.
    """
    from app.services.firestore_txn import run_transaction

    uni_id = claim["uniId"]
    cohort_id = claim["cohortId"]
    sections = cohort_sections(db, uni_id, cohort_id)
    if not sections:
        raise HTTPException(status_code=404, detail="Section not found.")
    rivals = pending_claims(db, uni_id, cohort_id)
    sec_ref = db.collection("universities").document(uni_id).collection("sections")
    now = utc_now()

    def _txn(txn: Any) -> dict[str, Any]:
        fresh_sections = []
        for section in sections:
            snap = txn.get(sec_ref.document(section["id"]))
            fresh_sections.append({"id": section["id"], **(snap.to_dict() or {})})
        fresh_claims = {}
        for rival in rivals:
            snap = txn.get(db.collection(CR_CLAIMS).document(rival["id"]))
            fresh_claims[rival["id"]] = snap.to_dict() or {}
        mine = fresh_claims.get(claim["id"]) or {}
        if mine.get("status") != "pending":
            raise HTTPException(status_code=409, detail="This CR claim is no longer pending.")
        if current_cr_uid(fresh_sections) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This section already has a CR.",
            )
        if claim["claimantUid"] not in cohort_members(fresh_sections):
            raise HTTPException(
                status_code=409,
                detail="The claimant is no longer a member of this section.",
            )
        for section in fresh_sections:
            txn.update(
                sec_ref.document(section["id"]),
                {
                    "crUid": claim["claimantUid"],
                    "crUpdatedAt": now,
                    "crUpdatedBy": actor_uid,
                },
            )
        for rival_id, rival in fresh_claims.items():
            if rival.get("status") != "pending":
                continue
            txn.update(
                db.collection(CR_CLAIMS).document(rival_id),
                {
                    "status": "approved" if rival_id == claim["id"] else "superseded",
                    "decidedAt": now,
                    "decisionSource": (
                        source if rival_id == claim["id"] else "another_claim_approved"
                    ),
                },
            )
        return {
            "previousCrUid": None,
            "crUid": claim["claimantUid"],
            "sectionIds": [s["id"] for s in fresh_sections],
        }

    result = run_transaction(db, _txn)
    _sync_role(db, claim["claimantUid"], make_cr=True)
    safety.audit(
        db,
        actor_uid=actor_uid,
        action="cr.claim_approved",
        uni_id=uni_id,
        target_type="cohort",
        target_id=cohort_id,
        details={"claimId": claim["id"], "source": source},
    )
    claim = {**claim, "status": "approved", "decidedAt": now, "decisionSource": source}
    return {"claim": claim, **result}
