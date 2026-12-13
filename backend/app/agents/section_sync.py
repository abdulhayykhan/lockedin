"""Section Sync logic (#20): distributes CR-confirmed deadlines, collects student confirmations, and flags conflicts."""

from typing import Any

from fastapi import HTTPException, status
from google.cloud.firestore_v1.base_query import FieldFilter

from app.agents.runs import record_run, utc_now

CONFIRMATION_THRESHOLD = 3


def _due_day(due_at: str) -> str:
    return (due_at or "").strip()[:10]


ADMIN_ROLES = ("university_admin", "platform_admin")


def is_section_cr(section: dict[str, Any], uid: str, role: str) -> bool:
    """Only the approved CR named on the section, or an admin.

    A self-declared ``cr`` role never grants authority: CR status comes from
    the approved claim flow recording ``crUid`` (one CR per cohort,
    propagated to its sections), or from an admin role.
    """
    if role in ADMIN_ROLES:
        return True
    cr_uid = section.get("crUid")
    return bool(cr_uid) and cr_uid == uid


def reconciled_section_ids(db: Any, profile: dict[str, Any], uid: str) -> list[str]:
    """Section ids where BOTH membership records agree.

    Membership is stored twice: ``users/{uid}.sectionIds`` and each
    section's ``members`` roster. Either copy can go stale (a partial
    write, an admin edit, a removed member whose profile was not
    updated). Authorization must use the intersection, never one copy
    alone, so a stale profile cannot keep section access after removal
    and a stale roster cannot grant access the profile never claimed.
    """
    uni_id = profile.get("uniId")
    claimed = list(dict.fromkeys(profile.get("sectionIds") or []))
    if not uni_id or not claimed:
        return []
    sections_ref = db.collection("universities").document(uni_id).collection("sections")
    out = []
    for section_id in claimed:
        snap = sections_ref.document(section_id).get()
        if snap.exists and uid in ((snap.to_dict() or {}).get("members") or []):
            out.append(section_id)
    return out


def get_section_or_403(
    db: Any, uni_id: str, section_id: str, uid: str, *, require_cr: bool = False
) -> dict[str, Any]:
    """Load section document and enforce membership (and optional CR/admin role)."""
    ref = db.collection("universities").document(uni_id).collection("sections").document(section_id)
    snap = ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Section not found.")
    members = data.get("members") or []
    user_snap = db.collection("users").document(uid).get()
    user_data = user_snap.to_dict() if user_snap.exists else {}
    role = user_data.get("role", "student")

    archived_for_user = section_id in (user_data.get("archivedSectionIds") or []) and (
        section_id not in (user_data.get("sectionIds") or [])
    )
    # Reconciled membership: roster AND profile must agree (an archived
    # section counts through archivedSectionIds, read-only). A deleted
    # account's tombstone never authorizes anything.
    claimed = section_id in (user_data.get("sectionIds") or []) or archived_for_user
    if role not in ADMIN_ROLES and (
        uid not in members or not claimed or user_data.get("deleted")
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this section.",
        )
    if require_cr:
        if archived_for_user and role not in ADMIN_ROLES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This section is archived from a previous semester and is read-only, including for its former CR.",
            )
        if not is_section_cr(data, uid, role):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the Section CR or University Admin can publish confirmed deadlines directly.",
            )
    return {
        "id": snap.id,
        **data,
        "archivedForUser": archived_for_user,
        "readOnly": archived_for_user,
    }


def cohort_id_of(section_id: str, course_id: str | None = None) -> str:
    """Course-scoped section id -> cohort id, e.g. BSAI-5A-CS-3110 -> BSAI-5A."""
    if course_id and section_id.endswith("-" + course_id):
        return section_id[: -len(course_id) - 1]
    return section_id.rsplit("-", 1)[0] if "-" in section_id else section_id


def user_cohorts(profile: dict[str, Any]) -> set[str]:
    courses = profile.get("courses") or []
    cohorts = set()
    for section_id in profile.get("sectionIds") or []:
        match = next((c for c in courses if section_id.endswith("-" + c)), None)
        cohorts.add(cohort_id_of(section_id, match))
    return cohorts


def get_cohort_or_403(db: Any, uni_id: str, cohort_id: str, uid: str, *, require_cr: bool = False) -> dict[str, Any]:
    """Whole-section audience: union of members across the cohort's course sections."""
    user_snap = db.collection("users").document(uid).get()
    user_data = user_snap.to_dict() if user_snap.exists else {}
    role = user_data.get("role", "student")
    if cohort_id not in user_cohorts(user_data) and role not in ADMIN_ROLES:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="You are not a member of this section.")
    members: list[str] = []
    cr_uid = None
    sections = db.collection("universities").document(uni_id).collection("sections").stream()
    for snap in sections:
        data = snap.to_dict() or {}
        if cohort_id_of(snap.id, data.get("courseId")) != cohort_id:
            continue
        for member in data.get("members") or []:
            if member not in members:
                members.append(member)
        cr_uid = cr_uid or data.get("crUid")
    if uid not in members and role not in ADMIN_ROLES:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="You are not a member of this section.")
    section = {"id": cohort_id, "uniId": uni_id, "courseId": None, "members": members,
               "crUid": cr_uid, "audienceType": "whole_section", "cohortId": cohort_id}
    archived_ids = set(user_data.get("archivedSectionIds") or [])
    active_ids = set(user_data.get("sectionIds") or [])
    section["archivedForUser"] = bool(archived_ids - active_ids) and cohort_id not in user_cohorts(
        {**user_data, "sectionIds": list(active_ids)}
    )
    section["readOnly"] = section["archivedForUser"]
    if require_cr and section["archivedForUser"] and role not in ADMIN_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This section is archived from a previous semester and is read-only, including for its former CR.",
        )
    if require_cr and not is_section_cr(section, uid, role):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Only the Section CR or University Admin can publish confirmed deadlines directly.")
    return section


def get_audience_or_403(db: Any, uni_id: str, section_id: str, uid: str, *, require_cr: bool = False) -> dict[str, Any]:
    if section_id.startswith("whole:"):
        return get_cohort_or_403(db, uni_id, section_id.removeprefix("whole:"), uid, require_cr=require_cr)
    return get_section_or_403(db, uni_id, section_id, uid, require_cr=require_cr)


def sync_section_deadlines(
    db: Any,
    *,
    uni_id: str,
    section: dict[str, Any],
    items: list[dict[str, Any]],
    actor_uid: str,
    is_cr_publish: bool,
) -> dict[str, Any]:
    """Create deadlines for a section, flagging conflicts when dates disagree.

    Exact duplicates (same course, type, title and due day, still live)
    never create a second document: a student re-proposing counts as a
    confirmation, and a CR re-publishing promotes the existing deadline.
    All writes land in one batch, so a failure cannot leave half a
    publish (or a demoted conflict target) behind.
    """
    section_id = section["id"]
    section_course = section.get("courseId")
    if section_course:
        wrong = sorted({i["courseId"] for i in items if i["courseId"] != section_course})
        if wrong:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"This section is for {section_course}; deadlines for {', '.join(wrong)} belong elsewhere.",
            )
    now = utc_now()
    existing_snaps = list(
        db.collection("deadlines")
        .where(filter=FieldFilter("uniId", "==", uni_id))
        .where(filter=FieldFilter("sectionId", "==", section_id))
        .limit(500)
        .stream()
    )
    # Section ids are only unique inside a university; never let another
    # tenant's deadline conflict with, or be demoted by, this section.
    existing = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in existing_snaps
        if (s.to_dict() or {}).get("uniId") == uni_id
    ]
    # Superseded deadlines never dedupe or conflict with a new publish.
    live = [e for e in existing if e.get("status") != "superseded"]

    created: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    deduped: list[dict[str, Any]] = []
    batch = db.batch()
    batch_ops = 0

    for item in items:
        course_id = item["courseId"]
        dtype = item["type"]
        title = item["title"].strip()
        due_at = item["dueAt"].strip()
        day = _due_day(due_at)

        duplicate = next(
            (
                ex
                for ex in live
                if ex.get("courseId") == course_id
                and ex.get("type") == dtype
                and _due_day(ex.get("dueAt", "")) == day
                and ex.get("title", "").strip().lower() == title.lower()
            ),
            None,
        )
        if duplicate is not None:
            updates: dict[str, Any] = {"updatedAt": now}
            confirmations = list(duplicate.get("confirmations") or [])
            if actor_uid not in confirmations:
                confirmations.append(actor_uid)
                updates["confirmations"] = confirmations
            if is_cr_publish and duplicate.get("status") != "confirmed":
                updates["status"] = "confirmed"
                updates["confirmedByCr"] = True
                updates["conflictWith"] = None
            elif (
                not is_cr_publish
                and duplicate.get("status") == "unconfirmed"
                and len(confirmations) >= CONFIRMATION_THRESHOLD
            ):
                updates["status"] = "confirmed"
            if len(updates) > 1:
                batch.update(db.collection("deadlines").document(duplicate["id"]), updates)
                batch_ops += 1
                duplicate.update(updates)
            deduped.append(duplicate)
            created.append(duplicate)
            continue

        conflict_target = None
        for ex in live:
            if (
                ex.get("courseId") == course_id
                and ex.get("type") == dtype
                and _due_day(ex.get("dueAt", "")) != day
                and (
                    ex.get("title", "").strip().lower() == title.lower()
                    or dtype in ("midterm", "final")
                )
            ):
                conflict_target = ex
                break

        dl_status = "confirmed" if is_cr_publish else "unconfirmed"
        conflict_with = None
        if conflict_target and not is_cr_publish:
            dl_status = "conflict"
            conflict_with = conflict_target["id"]
            # A student's different date is flagged for the CR, but it never demotes a
            # deadline the CR or the class already confirmed.
            if conflict_target.get("status") != "confirmed" and not conflict_target.get("confirmedByCr"):
                batch.update(
                    db.collection("deadlines").document(conflict_target["id"]),
                    {"status": "conflict", "updatedAt": now},
                )
                batch_ops += 1
                conflict_target["status"] = "conflict"

        doc_ref = db.collection("deadlines").document()
        dl_doc = {
            "id": doc_ref.id,
            "uniId": uni_id,
            "sectionId": section_id,
            "audienceType": section.get("audienceType", "course_section"),
            "cohortId": section.get("cohortId") or cohort_id_of(section_id, section_course),
            "courseId": course_id,
            "title": title,
            "type": dtype,
            "dueAt": due_at,
            "topics": item.get("topics") or [],
            "notes": item.get("notes") or "",
            "status": dl_status,
            "confirmations": [actor_uid],
            "confirmedByCr": is_cr_publish,
            "conflictWith": conflict_with,
            "source": "cr" if is_cr_publish else "student",
            "sourceText": (item.get("sourceText") or "")[:2000],
            "createdBy": actor_uid,
            "createdAt": now,
            "updatedAt": now,
        }
        batch.set(doc_ref, dl_doc)
        batch_ops += 1
        live.append(dl_doc)
        created.append(dl_doc)
        if dl_status == "conflict":
            conflicts.append(dl_doc)

    if batch_ops:
        batch.commit()

    record_run(
        db,
        uid=actor_uid,
        uni_id=uni_id,
        agent="Section Sync",
        trigger="section.deadlines.publish" if is_cr_publish else "section.deadlines.propose",
        input_summary=f"{len(items)} deadline(s) for section {section_id}",
        output_summary=(
            f"Published {len(created)} confirmed deadline(s)"
            if is_cr_publish
            else f"Posted {len(created)} deadline(s); {len(conflicts)} conflict(s) flagged"
        ),
    )

    return {"created": created, "conflicts": conflicts, "deduped": deduped}


def confirm_deadline(
    db: Any,
    *,
    deadline_id: str,
    uid: str,
    uni_id: str,
) -> dict[str, Any]:
    """Add a student's confirmation; promote to confirmed at 3 or CR confirm.

    Transition guards: a superseded deadline stays superseded (confirming
    it must not resurrect it), and a conflicted deadline is settled only
    through CR resolution, never by piling confirmations onto one side.
    The read-modify-write runs in a transaction so concurrent
    confirmations cannot overwrite each other.
    """
    from app.services.firestore_txn import run_transaction

    ref = db.collection("deadlines").document(deadline_id)
    snap = ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data or data.get("uniId") != uni_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deadline not found.")
    if data.get("status") == "superseded":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This date was superseded by the official date and cannot be confirmed.",
        )
    if data.get("status") == "conflict":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Classmates disagree on this date. The CR resolves it in the conflict queue.",
        )

    if data.get("audienceType") == "whole_section":
        section = get_cohort_or_403(db, uni_id, data.get("cohortId") or data["sectionId"], uid)
    else:
        section = get_section_or_403(db, uni_id, data["sectionId"], uid, require_cr=False)
    if section.get("readOnly"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This section is archived from a previous semester and is read-only.",
        )
    user_snap = db.collection("users").document(uid).get()
    role = (user_snap.to_dict() or {}).get("role", "student") if user_snap.exists else "student"
    is_cr = is_section_cr(section, uid, role)
    now = utc_now()

    def _txn(txn: Any) -> dict[str, Any]:
        fresh_snap = txn.get(ref)
        fresh = fresh_snap.to_dict() if fresh_snap.exists else None
        if not fresh or fresh.get("uniId") != uni_id:
            raise HTTPException(status_code=404, detail="Deadline not found.")
        if fresh.get("status") in ("superseded", "conflict"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This deadline changed state and cannot be confirmed now.",
            )
        confirmations = list(fresh.get("confirmations") or [])
        if uid not in confirmations:
            confirmations.append(uid)
        new_status = fresh.get("status", "unconfirmed")
        confirmed_by_cr = bool(fresh.get("confirmedByCr")) or is_cr
        if is_cr or len(confirmations) >= CONFIRMATION_THRESHOLD:
            new_status = "confirmed"
        updates = {
            "confirmations": confirmations,
            "status": new_status,
            "confirmedByCr": confirmed_by_cr,
            "updatedAt": now,
        }
        txn.update(ref, updates)
        return {**fresh, "id": deadline_id, **updates}

    updated = run_transaction(db, _txn)
    record_run(
        db,
        uid=uid,
        uni_id=uni_id,
        agent="Section Sync",
        trigger="deadline.confirm",
        input_summary=f"Confirmed {updated.get('title')}",
        output_summary=f"Status: {updated['status']} ({len(updated['confirmations'])} confirmation(s))",
    )
    return updated
