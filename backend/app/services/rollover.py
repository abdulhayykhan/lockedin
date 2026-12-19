"""Semester rollover, archive semantics, and the semester report.

Rollover is non-destructive: nothing is deleted. The old term becomes a
read-only archive for the student (vault material keeps its semester,
visibility, and contributor credit; old deadlines leave the active
calendar, plan, and reminders but stay viewable; old section spaces and
groups accept no new posts from the rolled-over student; weak topics,
quiz history, connections, and profile carry forward). A preview states
every consequence before confirming, and the rollover can be undone for
a stated window. Rollover sends no email and runs no AI job.
"""

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import HTTPException, status
from app.services.document_store import FieldFilter

from app.agents.runs import record_run, utc_now
from app.agents.section_sync import cohort_id_of, user_cohorts
from app.config import get_settings
from app.services import cr_claims, safety
from app.services.vault_store import VAULT

ROLLOVERS = "semesterRollovers"
REPORTS = "semesterReports"


def _slugify(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", value.strip()).strip("-").upper()


def normalize_section(profile: dict[str, Any], semester: int, section_name: str) -> tuple[str, str]:
    """Return (cohort name, section letter) accepting 'A', '6A', or 'BSAI-6A'.

    Section ids are ``<degree>-<semester><letter>-<course>``; students type
    the full cohort name they see in the app, so the full form must not be
    treated as the letter.
    """
    degree = _slugify(profile.get("degree") or "")
    from app.services.academic import normalize_section_code

    # Same validation as onboarding: bounded alphanumeric code, degree
    # and semester prefixes stripped. Invalid codes are rejected, never
    # turned into unbounded section ids.
    letter = normalize_section_code(section_name, degree, semester)
    cohort = f"{degree}-{semester}{letter}" if degree else f"{semester}{letter}"
    return cohort, letter


def archived_section_ids(profile: dict[str, Any]) -> set[str]:
    return set(profile.get("archivedSectionIds") or [])


def is_archived_for(profile: dict[str, Any], section_id: str) -> bool:
    return section_id in archived_section_ids(profile) and section_id not in (
        profile.get("sectionIds") or []
    )


def assert_section_writable(profile: dict[str, Any], section_id: str) -> None:
    if is_archived_for(profile, section_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This section is archived from a previous semester and is read-only.",
        )


def _user_deadlines_in(db: Any, uni_id: str, section_ids: set[str], cohorts: set[str]):
    snaps = (
        db.collection("deadlines")
        .where(filter=FieldFilter("uniId", "==", uni_id))
        .stream()
    )
    out = []
    for snap in snaps:
        data = snap.to_dict() or {}
        if data.get("sectionId") in section_ids or (
            data.get("audienceType") == "whole_section"
            and data.get("cohortId") in cohorts
        ):
            out.append({"id": snap.id, **data})
    return out


def _validate_catalog_courses(
    db: Any, uni_id: str, course_ids: list[str], custom_codes: set[str]
) -> list[str]:
    """Enrolled courses must exist in the tenant catalog (or be custom)."""
    uni_ref = db.collection("universities").document(uni_id)
    enrolled: list[str] = []
    unknown: list[str] = []
    for raw in course_ids or []:
        course_id = str(raw).strip()
        if not course_id or course_id in enrolled:
            continue
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,59}", course_id):
            unknown.append(course_id)
            continue
        if course_id in custom_codes or uni_ref.collection("courses").document(course_id).get().exists:
            enrolled.append(course_id)
        else:
            unknown.append(course_id)
    if unknown:
        raise HTTPException(
            status_code=400,
            detail=(
                "These courses are not in your university catalog: "
                + ", ".join(sorted(unknown))
                + ". Pick from the catalog or add them as custom courses."
            ),
        )
    if len(enrolled) > 40:
        raise HTTPException(status_code=400, detail="Choose at most 40 courses.")
    return enrolled


def preview_rollover(
    db: Any,
    *,
    uid: str,
    profile: dict[str, Any],
    semester: int,
    section_name: str,
    course_ids: list[str],
    custom_codes: Optional[set[str]] = None,
) -> dict[str, Any]:
    uni_id = profile["uniId"]
    if isinstance(profile.get("semester"), int) and semester < profile["semester"]:
        raise HTTPException(
            status_code=400,
            detail="Rollover moves to the same or a later semester, not backwards.",
        )
    course_ids = _validate_catalog_courses(db, uni_id, course_ids, custom_codes or set())
    old_section_ids = list(profile.get("sectionIds") or [])
    cohorts = user_cohorts(profile)
    deadlines = _user_deadlines_in(db, uni_id, set(old_section_ids), cohorts)
    conflicts = [d for d in deadlines if d.get("status") == "conflict"]
    vault_items = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection(VAULT)
        .where(filter=FieldFilter("uid", "==", uid))
        .limit(20)
        .stream()
    ]
    groups = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection("groups")
        .where(filter=FieldFilter("members", "array_contains", uid))
        .stream()
        if (s.to_dict() or {}).get("uniId") == uni_id
        and (s.to_dict() or {}).get("sectionId") in old_section_ids
    ]
    cr_cohorts = []
    for cohort in sorted(cohorts):
        sections = cr_claims.cohort_sections(db, uni_id, cohort)
        if cr_claims.current_cr_uid(sections) == uid:
            cr_cohorts.append(cohort)
    cohort_name, clean_section = normalize_section(profile, semester, section_name)
    new_section_ids = [f"{cohort_name}-{course_id}" for course_id in course_ids]
    settings = get_settings()
    return {
        "currentSemester": profile.get("semester"),
        "newSemester": semester,
        "currentSectionName": profile.get("sectionName"),
        "newSectionName": cohort_name,
        "newCourseIds": course_ids,
        "newSectionIds": new_section_ids,
        "archive": {
            "sectionIds": old_section_ids,
            "deadlineCount": len(deadlines),
            "unresolvedConflicts": [
                {
                    "id": d["id"],
                    "title": d.get("title"),
                    "courseId": d.get("courseId"),
                    "dueAt": d.get("dueAt"),
                    "sectionId": d.get("sectionId"),
                }
                for d in conflicts
            ],
            "vaultItemCount": len(
                [i for i in vault_items if i.get("semester") == profile.get("semester")]
            ),
            "groupCount": len(groups),
            "crCohorts": cr_cohorts,
        },
        "carryForward": {
            "weakTopics": list(profile.get("weakTopics") or []),
            "connections": True,
            "profile": True,
            "quizHistory": True,
        },
        "consequences": [
            "Your old sections become a read-only archive. Shared material, notes, pins, and contributor credit stay visible to members.",
            "Old deadlines leave Upcoming deadlines, your plan, and reminders. They stay viewable as past deadlines with their outcome.",
            "Your Vault material stays under its semester and keeps its visibility. Study uses the new semester by default; include the archive explicitly for revision.",
            "Old group workspaces close read-only with tasks frozen at their final status.",
            "Weak topics, quiz history, connections, and your profile carry forward.",
            "New sections start with no CR. CR authority never carries into a new term automatically.",
            "Nothing is deleted, no email is sent, and no AI job runs for rollover itself.",
        ],
        "undoWindowDays": settings.rollover_undo_days,
        "requiresConflictHandover": bool(cr_cohorts and conflicts),
    }


def confirm_rollover(
    db: Any,
    *,
    uid: str,
    profile: dict[str, Any],
    semester: int,
    section_name: str,
    course_ids: list[str],
    custom_courses: list[dict[str, Any]],
    conflict_handovers: list[dict[str, Any]],
) -> dict[str, Any]:
    uni_id = profile["uniId"]
    cohort_name, clean_section = normalize_section(profile, semester, section_name)
    if semester == profile.get("semester") and cohort_name == _slugify(
        profile.get("sectionName") or ""
    ):
        raise HTTPException(
            status_code=400,
            detail="That is already your current semester and section.",
        )
    custom_codes = {
        _slugify(c.get("code") or "") for c in custom_courses if _slugify(c.get("code") or "")
    }
    preview = preview_rollover(
        db,
        uid=uid,
        profile=profile,
        semester=semester,
        section_name=section_name,
        course_ids=[*course_ids, *sorted(custom_codes)],
        custom_codes=custom_codes,
    )
    conflicts = preview["archive"]["unresolvedConflicts"]
    if preview["requiresConflictHandover"]:
        handed = {h.get("deadlineId") for h in conflict_handovers if (h.get("note") or "").strip()}
        missing = [c for c in conflicts if c["id"] not in handed]
        if missing:
            raise HTTPException(
                status_code=400,
                detail=(
                    "As outgoing CR, resolve each unresolved deadline conflict "
                    "or hand it over with a note before rolling over."
                ),
            )

    uni_ref = db.collection("universities").document(uni_id)
    enrolled = _validate_catalog_courses(
        db, uni_id, [*course_ids, *sorted(custom_codes)], custom_codes
    )
    if not enrolled:
        raise HTTPException(status_code=400, detail="Choose at least one course for the new semester.")

    now = utc_now()
    snapshot = {
        "semester": profile.get("semester"),
        "sectionName": profile.get("sectionName"),
        "degree": profile.get("degree"),
        "courses": list(profile.get("courses") or []),
        "sectionIds": list(profile.get("sectionIds") or []),
        "archivedSectionIds": list(profile.get("archivedSectionIds") or []),
        "archivedTerms": list(profile.get("archivedTerms") or []),
        "semesterStartedAt": profile.get("semesterStartedAt"),
    }
    plan_snap = db.collection("plans").document(uid).get()
    snapshot["plan"] = plan_snap.to_dict() if plan_snap.exists else None

    # Record FIRST (status pending): if any later step fails, the undo
    # record already exists and the student can recover, instead of a
    # half-rolled-over profile with no way back.
    settings = get_settings()
    undo_until = (
        datetime.now(timezone.utc) + timedelta(days=settings.rollover_undo_days)
    ).isoformat()
    record_ref = db.collection(ROLLOVERS).document()
    record_ref.set(
        {
            "id": record_ref.id,
            "uid": uid,
            "uniId": uni_id,
            "fromSemester": snapshot["semester"],
            "toSemester": semester,
            "snapshot": snapshot,
            "newSectionIds": [],
            "addedToSections": [],
            "archivedGroupIds": [],
            "archivedNotificationIds": [],
            "handedOverCrCohorts": [],
            "conflictHandovers": conflict_handovers,
            "status": "pending",
            "createdAt": now,
            "undoUntil": undo_until,
        }
    )
    # Custom courses are created only when absent: a student-supplied
    # title never overwrites a catalog course.
    for custom in custom_courses:
        course_id = _slugify(custom.get("code") or "")
        if not course_id:
            continue
        course_ref = uni_ref.collection("courses").document(course_id)
        if not course_ref.get().exists:
            course_ref.set(
                {
                    "id": course_id,
                    "code": (custom.get("code") or "").strip().upper(),
                    "title": (custom.get("title") or course_id).strip(),
                    "department": (custom.get("department") or "Computer Science").strip(),
                    "creditHours": custom.get("creditHours") or 3,
                    "semester": semester,
                    "uniId": uni_id,
                    "addedBy": uid,
                }
            )

    new_section_ids: list[str] = []
    added_to_sections: list[str] = []
    for course_id in enrolled:
        course_snap = uni_ref.collection("courses").document(course_id).get()
        course_data = course_snap.to_dict() if course_snap.exists else {}
        section_id = f"{cohort_name}-{course_id}"
        sec_ref = uni_ref.collection("sections").document(section_id)
        snap = sec_ref.get()
        if snap.exists:
            members = (snap.to_dict() or {}).get("members") or []
            if uid not in members:
                from app.services import document_store as fs

                sec_ref.update({"members": fs.ArrayUnion([uid])})
                added_to_sections.append(section_id)
        else:
            sec_ref.set(
                {
                    "id": section_id,
                    "uniId": uni_id,
                    "name": cohort_name,
                    "sectionCode": clean_section,
                    "degree": profile.get("degree"),
                    "semester": semester,
                    "courseId": course_id,
                    "courseCode": course_data.get("code", course_id),
                    "courseTitle": course_data.get("title", course_id),
                    "crUid": None,
                    "members": [uid],
                }
            )
            added_to_sections.append(section_id)
        new_section_ids.append(section_id)

    old_section_ids = snapshot["sectionIds"]
    archived = list(dict.fromkeys([*snapshot["archivedSectionIds"], *old_section_ids]))
    archived = [s for s in archived if s not in new_section_ids]
    archived_terms = [
        *snapshot["archivedTerms"],
        {
            "semester": snapshot["semester"],
            "sectionName": snapshot["sectionName"],
            "sectionIds": old_section_ids,
            "courses": snapshot["courses"],
            "archivedAt": now,
        },
    ]

    # Mark old sections/groups archived for this student; a section or
    # group becomes fully archived when every member has rolled over.
    from app.services import document_store as fs

    for section_id in old_section_ids:
        ref = uni_ref.collection("sections").document(section_id)
        snap = ref.get()
        if not snap.exists:
            continue
        data = snap.to_dict() or {}
        archived_members = list(dict.fromkeys([*(data.get("archivedMemberUids") or []), uid]))
        updates: dict[str, Any] = {"archivedMemberUids": archived_members}
        if set(data.get("members") or []) <= set(archived_members):
            updates["archived"] = True
            updates["archivedAt"] = now
        ref.update(updates)

    group_snaps = list(
        db.collection("groups")
        .where(filter=FieldFilter("members", "array_contains", uid))
        .stream()
    )
    archived_group_ids = []
    for snap in group_snaps:
        data = snap.to_dict() or {}
        if data.get("uniId") != uni_id or data.get("sectionId") not in old_section_ids:
            continue
        archived_members = list(dict.fromkeys([*(data.get("archivedMemberUids") or []), uid]))
        updates = {"archivedMemberUids": archived_members}
        if set(data.get("members") or []) <= set(archived_members):
            updates["archived"] = True
            updates["archivedAt"] = now
        snap.reference.update(updates)
        archived_group_ids.append(snap.id)

    # Archive reminder notifications tied to old-term deadlines so stale
    # obligations stop acting like current ones. Nothing is deleted.
    old_deadline_ids = {
        d["id"]
        for d in _user_deadlines_in(
            db, uni_id, set(old_section_ids), user_cohorts(profile)
        )
    }
    archived_notification_ids = []
    for snap in (
        db.collection("notifications")
        .where(filter=FieldFilter("uid", "==", uid))
        .stream()
    ):
        data = snap.to_dict() or {}
        if data.get("deadlineId") in old_deadline_ids and not data.get("archived"):
            snap.reference.update({"archived": True, "archivedAt": now})
            archived_notification_ids.append(snap.id)

    # Outgoing CR authority ends with the term; conflicts were resolved or
    # handed over with a note above (R6), never silently dropped.
    # Pending CR claims in the old term do not carry forward either.
    for snap in (
        db.collection(cr_claims.CR_CLAIMS)
        .where(filter=FieldFilter("claimantUid", "==", uid))
        .limit(50)
        .stream()
    ):
        if (snap.to_dict() or {}).get("status") == "pending":
            snap.reference.update({"status": "withdrawn", "decidedAt": now})
    handed_over_cohorts = []
    for cohort in preview["archive"]["crCohorts"]:
        cr_claims.set_cohort_cr(
            db,
            uni_id=uni_id,
            cohort_id=cohort,
            cr_uid=None,
            actor_uid=uid,
            action="cr.rollover_handover",
            details={"conflictHandovers": conflict_handovers},
        )
        handed_over_cohorts.append(cohort)

    db.collection("users").document(uid).update(
        {
            "semester": semester,
            "sectionName": cohort_name,
            "courses": enrolled,
            "sectionIds": new_section_ids,
            "archivedSectionIds": archived,
            "archivedTerms": archived_terms,
            "semesterStartedAt": now,
            "rolloverSnoozedUntil": None,
            "updatedAt": now,
        }
    )
    # The plan rebuilds empty without an AI call; the student or the
    # scheduled planner fills it from new-term deadlines.
    db.collection("plans").document(uid).set(
        {
            "uid": uid,
            "uniId": uni_id,
            "summary": f"Semester {semester} starts clean. Add your first deadline to build a plan.",
            "tasks": [],
            "updatedAt": now,
        }
    )

    ref = record_ref
    record = {
        "newSectionIds": new_section_ids,
        "addedToSections": added_to_sections,
        "archivedGroupIds": archived_group_ids,
        "archivedNotificationIds": archived_notification_ids,
        "handedOverCrCohorts": handed_over_cohorts,
        "status": "active",
        "completedAt": utc_now(),
    }
    ref.update(record)
    safety.audit(
        db,
        actor_uid=uid,
        action="semester.rollover",
        uni_id=uni_id,
        target_type="rollover",
        target_id=ref.id,
        details={"fromSemester": snapshot["semester"], "toSemester": semester},
    )
    record_run(
        db,
        uid=uid,
        uni_id=uni_id,
        agent="Orchestrator",
        trigger="semester.rollover",
        input_summary=f"Semester {snapshot['semester']} to {semester}",
        output_summary="Old term archived read-only; new sections joined; undo available",
    )
    return {
        "rolloverId": ref.id,
        "semester": semester,
        "sectionName": cohort_name,
        "sectionIds": new_section_ids,
        "archivedSectionIds": archived,
        "undoUntil": undo_until,
        "nextSteps": [
            "Add your first lecture file",
            "Paste your first announcement",
            "Confirm who your CR is, or claim the role for classmate approval",
        ],
    }


def latest_rollover(db: Any, uid: str) -> Optional[dict[str, Any]]:
    snaps = (
        db.collection(ROLLOVERS)
        .where(filter=FieldFilter("uid", "==", uid))
        .stream()
    )
    records = [{"id": s.id, **(s.to_dict() or {})} for s in snaps]
    records = [r for r in records if r.get("status") in ("active", "pending")]
    records.sort(key=lambda r: r.get("createdAt") or "", reverse=True)
    return records[0] if records else None


def undo_rollover(db: Any, *, uid: str, profile: dict[str, Any]) -> dict[str, Any]:
    record = latest_rollover(db, uid)
    if not record:
        raise HTTPException(status_code=404, detail="No rollover to undo.")
    try:
        undo_until = datetime.fromisoformat(str(record.get("undoUntil") or ""))
    except ValueError:
        undo_until = None
    if undo_until is None or undo_until <= datetime.now(timezone.utc):
        raise HTTPException(
            status_code=410,
            detail="The rollover undo window has closed. Your archive is still intact.",
        )
    uni_id = profile["uniId"]
    if record.get("uniId") not in (None, uni_id):
        raise HTTPException(status_code=404, detail="No rollover to undo.")
    snapshot = record.get("snapshot") or {}
    # State check: undo only from the state this rollover produced (or a
    # pending partial state). If the student has since corrected their
    # academic profile, undoing must not clobber that newer state.
    current_semester = profile.get("semester")
    if record.get("status") == "active" and current_semester != record.get("toSemester"):
        raise HTTPException(
            status_code=409,
            detail="Your semester changed after this rollover, so it cannot be undone safely.",
        )
    uni_ref = db.collection("universities").document(uni_id)
    from app.services import document_store as fs

    for section_id in record.get("addedToSections") or []:
        ref = uni_ref.collection("sections").document(section_id)
        snap = ref.get()
        if snap.exists:
            updates: dict[str, Any] = {"members": fs.ArrayRemove([uid])}
            if (snap.to_dict() or {}).get("crUid") == uid:
                updates["crUid"] = None
            ref.update(updates)
    for section_id in snapshot.get("sectionIds") or []:
        ref = uni_ref.collection("sections").document(section_id)
        snap = ref.get()
        if snap.exists:
            data = snap.to_dict() or {}
            remaining = [
                m for m in (data.get("archivedMemberUids") or []) if m != uid
            ]
            ref.update(
                {
                    "archivedMemberUids": remaining,
                    # Fully archived only when every member archived;
                    # one undo must not unarchive for everyone else.
                    "archived": bool(data.get("members"))
                    and set(data.get("members") or []) <= set(remaining),
                }
            )
    for group_id in record.get("archivedGroupIds") or []:
        ref = db.collection("groups").document(group_id)
        snap = ref.get()
        if snap.exists:
            data = snap.to_dict() or {}
            remaining = [
                m for m in (data.get("archivedMemberUids") or []) if m != uid
            ]
            ref.update(
                {
                    "archivedMemberUids": remaining,
                    "archived": bool(data.get("members"))
                    and set(data.get("members") or []) <= set(remaining),
                }
            )
    # Restore handed-over CR only where the cohort still has none.
    for cohort in record.get("handedOverCrCohorts") or []:
        sections = cr_claims.cohort_sections(db, uni_id, cohort)
        if sections and cr_claims.current_cr_uid(sections) is None:
            if uid in cr_claims.cohort_members(sections):
                cr_claims.set_cohort_cr(
                    db, uni_id=uni_id, cohort_id=cohort, cr_uid=uid,
                    actor_uid=uid, action="cr.rollover_undo_restore",
                )
    for notif_id in record.get("archivedNotificationIds") or []:
        ref = db.collection("notifications").document(notif_id)
        if ref.get().exists:
            ref.update({"archived": False})
    db.collection("users").document(uid).update(
        {
            "semester": snapshot.get("semester"),
            "sectionName": snapshot.get("sectionName"),
            "courses": snapshot.get("courses") or [],
            "sectionIds": snapshot.get("sectionIds") or [],
            "archivedSectionIds": snapshot.get("archivedSectionIds") or [],
            "archivedTerms": snapshot.get("archivedTerms") or [],
            "semesterStartedAt": snapshot.get("semesterStartedAt"),
            "updatedAt": utc_now(),
        }
    )
    if snapshot.get("plan"):
        current_plan_snap = db.collection("plans").document(uid).get()
        current_tasks = (
            (current_plan_snap.to_dict() or {}).get("tasks") or []
            if current_plan_snap.exists
            else []
        )
        # Never overwrite a new-term plan the student already built.
        if not current_tasks:
            db.collection("plans").document(uid).set(snapshot["plan"])
    db.collection(ROLLOVERS).document(record["id"]).update(
        {"status": "undone", "undoneAt": utc_now()}
    )
    safety.audit(
        db,
        actor_uid=uid,
        action="semester.rollover_undo",
        uni_id=uni_id,
        target_type="rollover",
        target_id=record["id"],
    )
    return {"undone": True, "semester": snapshot.get("semester")}


# ---------------------------------------------------------- semester report


def build_semester_report(
    db: Any, *, uid: str, profile: dict[str, Any], semester: int
) -> dict[str, Any]:
    """Deterministic report from real data; no AI quota spike at term end."""
    uni_id = profile["uniId"]
    items = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection(VAULT)
        .where(filter=FieldFilter("uid", "==", uid))
        .stream()
        if (s.to_dict() or {}).get("semester") == semester
    ]
    shared = [i for i in items if i.get("visibility") not in (None, "private")]
    notes = [
        s.to_dict() or {}
        for s in db.collection("notesHub")
        .where(filter=FieldFilter("uid", "==", uid))
        .stream()
    ]
    upvotes = sum(len(n.get("upvotes") or []) for n in notes)
    attempts = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection("quizAttempts")
        .where(filter=FieldFilter("uid", "==", uid))
        .stream()
    ]
    attempts.sort(key=lambda a: a.get("createdAt") or "")
    scores = [a.get("scorePct") for a in attempts if isinstance(a.get("scorePct"), (int, float))]
    archived_terms = profile.get("archivedTerms") or []
    term = next((t for t in archived_terms if t.get("semester") == semester), None)
    section_ids = set((term or {}).get("sectionIds") or profile.get("sectionIds") or [])
    cohorts = {
        cohort_id_of(s, next((c for c in (profile.get("courses") or []) if s.endswith("-" + c)), None))
        for s in section_ids
    }
    deadlines = _user_deadlines_in(db, uni_id, section_ids, cohorts)
    confirmed = [d for d in deadlines if d.get("status") == "confirmed"]
    groups = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection("groups")
        .where(filter=FieldFilter("members", "array_contains", uid))
        .stream()
        if (s.to_dict() or {}).get("sectionId") in section_ids
    ]
    weak = list(profile.get("weakTopics") or [])
    suggestions = []
    for topic in weak[:5]:
        suggestions.append(
            {
                "id": f"weak:{topic}",
                "kind": "weak_topic",
                "label": f"Revisit weak topic: {topic}",
                "href": "/study",
            }
        )
    new_courses = set(profile.get("courses") or [])
    for item in items:
        if item.get("courseId") in new_courses:
            suggestions.append(
                {
                    "id": f"archive:{item['id']}",
                    "kind": "archive_material",
                    "label": f"Archive material for a current course: {item.get('title')}",
                    "href": "/vault",
                }
            )
            if len(suggestions) >= 10:
                break
    connections = [
        s.to_dict() or {}
        for s in db.collection("connections")
        .where(filter=FieldFilter("users", "array_contains", uid))
        .stream()
        if (s.to_dict() or {}).get("status") == "accepted"
    ]
    for conn in connections[:3]:
        other = conn.get("toName") if conn.get("fromUid") == uid else conn.get("fromName")
        suggestions.append(
            {
                "id": f"buddy:{conn.get('id')}",
                "kind": "study_buddy",
                "label": f"Study again with {other or 'a connection'}",
                "href": "/people",
            }
        )
    return {
        "semester": semester,
        "coursesCompleted": list((term or {}).get("courses") or profile.get("courses") or []),
        "materialContributed": len(shared),
        "vaultItems": len(items),
        "upvotesEarned": upvotes,
        "deadlinesConfirmed": len(confirmed),
        "deadlinesTotal": len(deadlines),
        "quizAttempts": len(attempts),
        "quizScoreFirst": scores[0] if scores else None,
        "quizScoreLatest": scores[-1] if scores else None,
        "weakTopicsCarried": weak,
        "groupsDelivered": len([g for g in groups if g.get("archived")]),
        "groupsTotal": len(groups),
        "carryForwardSuggestions": suggestions,
    }
