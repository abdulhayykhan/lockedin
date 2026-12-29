"""Admin surface: moderation queue, catalog, sections, CR, campus launch.

Every route requires authorized admin scope (existing platform_admin /
university_admin role, or the operator email allowlists). University
admins are confined to their own tenant on every read and write. Every
mutation writes an audit entry.
"""

import copy
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from app.services import document_store as firestore
from app.services.document_store import FieldFilter

from app.agents.runs import utc_now
from app.agents.section_sync import cohort_id_of
from app.auth import CurrentUser, get_current_user, get_db
from app.models.flow_c import (
    AdminCrRequest,
    AdminUserUpdateRequest,
    CourseUpsertRequest,
    LaunchChecklistRequest,
    ResolveReportRequest,
    SectionCatalogUpsertRequest,
    SectionUpsertRequest,
)
from app.config import get_settings
from app.services import academic, admin_dashboard, cr_claims, email_auth, safety
from app.services import waitlist as waitlist_service
from app.services.vault_store import VAULT

router = APIRouter(prefix="/api/admin", tags=["admin"])

PENDING_STATUSES = ("pending", "pending_university_admin")
_ADMIN_READ_CACHE: dict[tuple[int, str, str], tuple[float, Any]] = {}
_ADMIN_READ_TTL = 15.0


def _cached_admin_read(db: Any, kind: str, uni_id: str, loader: Any) -> Any:
    key = (id(db), kind, uni_id)
    hit = _ADMIN_READ_CACHE.get(key)
    if hit and hit[0] > time.monotonic():
        return copy.deepcopy(hit[1])
    value = loader()
    if len(_ADMIN_READ_CACHE) > 64:
        _ADMIN_READ_CACHE.clear()
    _ADMIN_READ_CACHE[key] = (time.monotonic() + _ADMIN_READ_TTL, copy.deepcopy(value))
    return value


def _clear_admin_caches() -> None:
    _ADMIN_READ_CACHE.clear()
    admin_dashboard.clear_load_cache()
    waitlist_service.clear_university_cache()


def _audit(db: Any, **kwargs: Any) -> str:
    _clear_admin_caches()
    return safety.audit(db, **kwargs)


def _slugify(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", value.strip()).strip("-").upper()


def _scope_allows(scope: dict[str, Any], uni_id: Optional[str]) -> bool:
    return scope["scope"] == "platform" or scope["uniId"] == uni_id


def _normalize_report(report_id: str, data: dict[str, Any]) -> dict[str, Any]:
    """One queue shape for student reports and moderation escalations."""
    status_value = data.get("status") or "pending"
    return {
        "id": report_id,
        "source": data.get("source") or "moderation_escalation",
        "status": "pending" if status_value in PENDING_STATUSES else status_value,
        "reporterUid": data.get("reporterUid"),
        "reportedUid": data.get("reportedUid") or data.get("uid"),
        "uniId": data.get("uniId"),
        "targetUniId": data.get("targetUniId") or data.get("uniId"),
        "targetType": data.get("targetType") or "vault_item",
        "targetId": data.get("targetId") or data.get("itemId"),
        "parentId": data.get("parentId"),
        "category": data.get("category") or "other",
        "details": data.get("details") or data.get("reason") or "",
        "excerpt": data.get("excerpt") or "",
        "context": data.get("context"),
        "priority": data.get("priority") or "normal",
        "responseDueAt": data.get("responseDueAt"),
        "createdAt": data.get("createdAt"),
        "resolution": data.get("resolution"),
    }


@router.get("/overview")
async def admin_overview(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    scope = safety.require_admin(db, user)
    universities = []
    for snap in db.collection("universities").limit(100).stream():
        if not _scope_allows(scope, snap.id):
            continue
        data = snap.to_dict() or {}
        universities.append(
            {
                "id": snap.id,
                "name": data.get("name"),
                "shortName": data.get("shortName"),
                "pilotStatus": data.get("pilotStatus") or "opening_soon",
                "launchChecklist": _launch_checklist(db, snap.id, data),
            }
        )
    pending = [
        _normalize_report(s.id, s.to_dict() or {})
        for s in db.collection(safety.REPORTS).where(filter=FieldFilter("status", "in", list(PENDING_STATUSES))).limit(500).stream()
        if (s.to_dict() or {}).get("status") in PENDING_STATUSES
        and (
            _scope_allows(scope, (s.to_dict() or {}).get("uniId"))
            or _scope_allows(scope, (s.to_dict() or {}).get("targetUniId"))
        )
    ]
    return {
        "scope": scope,
        "universities": universities,
        "pendingReports": len(pending),
        "responseExpectation": safety.response_expectation(),
        "urgentResponseExpectation": safety.response_expectation(urgent=True),
        "queueExpectation": safety.queue_expectation(),
    }


def _launch_checklist_uncached(db: Any, uni_id: str, uni_data: dict[str, Any]) -> dict[str, Any]:
    uni_ref = db.collection("universities").document(uni_id)
    courses = list(uni_ref.collection("courses").limit(500).stream())
    sections = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in uni_ref.collection("sections").limit(500).stream()
    ]
    # Selectable cohort sections (what students pick at onboarding) live in
    # sectionCatalog; course sections above are per-course groups. Keep the
    # two counts separate so the launch checklist never conflates them.
    selectable_sections = list(uni_ref.collection("sectionCatalog").limit(500).stream())
    manual = uni_data.get("launchChecklist") or {}
    computed = {
        "catalogSeeded": len(courses) > 0,
        "sectionsSeeded": len(sections) > 0 or len(selectable_sections) > 0,
        "crAssigned": any(s.get("crUid") for s in sections),
        "moderationOwnerNamed": bool(uni_data.get("moderationOwner")),
        "supportContactNamed": bool(uni_data.get("supportContact")),
    }
    items = {
        **computed,
        "quotaWatch": bool(manual.get("quotaWatch")),
        "seedMaterial": bool(manual.get("seedMaterial")),
        "privacyTermsReviewed": bool(manual.get("privacyTermsReviewed")),
    }
    return {
        "items": items,
        "complete": all(items.values()),
        "courseCount": len(courses),
        "courseSectionCount": len(sections),
        "selectableSectionCount": len(selectable_sections),
        # Backward compatible alias for the course-section count.
        "sectionCount": len(sections),
        "sectionsWithCr": len([s for s in sections if s.get("crUid")]),
        "supportContact": uni_data.get("supportContact"),
        "moderationOwner": uni_data.get("moderationOwner"),
        "notes": uni_data.get("launchNotes"),
    }


def _launch_checklist(db: Any, uni_id: str, uni_data: dict[str, Any]) -> dict[str, Any]:
    return _cached_admin_read(
        db, "launch", uni_id,
        lambda: _launch_checklist_uncached(db, uni_id, uni_data),
    )


def _dashboard_uni_id(scope: dict[str, Any], uni_id: Optional[str]) -> Optional[str]:
    """University admins always stay in their tenant; platform admins may filter."""
    if scope["scope"] == "university":
        if uni_id and uni_id != scope["uniId"]:
            raise HTTPException(status_code=403, detail="University admins can only view their own university.")
        return scope["uniId"]
    return uni_id or None


@router.get("/dashboard")
async def advanced_dashboard(
    uni_id: Optional[str] = Query(default=None, alias="uniId"),
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    scope = safety.require_admin(db, user)
    return admin_dashboard.dashboard(db, scope, _dashboard_uni_id(scope, uni_id))


@router.get("/users")
async def advanced_users(
    uni_id: Optional[str] = Query(default=None, alias="uniId"),
    q: str = Query(default="", max_length=120),
    degree: str = Query(default="", max_length=40),
    semester: Optional[int] = Query(default=None, ge=1, le=12),
    section: str = Query(default="", max_length=80),
    role: str = Query(default="", max_length=40),
    limit: int = Query(default=100, ge=1, le=250),
    offset: int = Query(default=0, ge=0, le=10000),
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    scope = safety.require_admin(db, user)
    return admin_dashboard.users(
        db, _dashboard_uni_id(scope, uni_id), query=q, degree=degree,
        semester=semester, section=section, role=role, limit=limit, offset=offset,
    )


@router.patch("/users/{uid}")
async def advanced_update_user(
    uid: str,
    req: AdminUserUpdateRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    scope = safety.require_admin(db, user)
    ref = db.collection("users").document(uid)
    snap = ref.get()
    if not snap.exists:
        raise HTTPException(status_code=404, detail="User not found.")
    target = snap.to_dict() or {}
    if not _scope_allows(scope, target.get("uniId")):
        raise HTTPException(status_code=403, detail="University admins can only manage their own university.")
    updates: dict[str, Any] = {}
    if req.role is not None:
        if uid == user.uid and req.role != (target.get("role") or "student"):
            raise HTTPException(status_code=400, detail="You cannot change your own admin role here.")
        if req.role == "platform_admin" and scope["scope"] != "platform":
            raise HTTPException(status_code=403, detail="Only a platform admin can grant platform admin.")
        if (target.get("role") == "platform_admin") and scope["scope"] != "platform":
            raise HTTPException(status_code=403, detail="Only a platform admin can change a platform admin.")
        updates["role"] = req.role
    if req.sharingRestricted is not None:
        updates["sharingRestricted"] = req.sharingRestricted
    if not updates:
        raise HTTPException(status_code=400, detail="Choose a role or sharing change first.")
    updates["updatedAt"] = utc_now()
    ref.update(updates)
    _audit(
        db, actor_uid=user.uid, action="admin.user_update",
        uni_id=target.get("uniId"), target_type="user", target_id=uid,
        details={"fields": sorted(updates), "role": req.role,
                 "sharingRestricted": req.sharingRestricted, "reason": req.reason.strip()},
    )
    return {"updated": True, "uid": uid, "role": updates.get("role", target.get("role") or "student"),
            "sharingRestricted": updates.get("sharingRestricted", bool(target.get("sharingRestricted")))}


@router.get("/activity")
async def advanced_activity(
    uni_id: Optional[str] = Query(default=None, alias="uniId"),
    kind: str = Query(default="all", pattern="^(all|agent|admin|feedback)$"),
    uid: str = Query(default="", max_length=128),
    q: str = Query(default="", max_length=120),
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=100, ge=1, le=250),
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    scope = safety.require_admin(db, user)
    return admin_dashboard.activity(
        db, _dashboard_uni_id(scope, uni_id), kind=kind, uid=uid, query=q, days=days, limit=limit
    )


@router.get("/content")
async def advanced_content(
    uni_id: Optional[str] = Query(default=None, alias="uniId"),
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    scope = safety.require_admin(db, user)
    return admin_dashboard.content(db, _dashboard_uni_id(scope, uni_id))


@router.get("/universities/{uni_id}/launch-checklist")
async def get_launch_checklist(
    uni_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    safety.require_admin(db, user, uni_id)
    snap = db.collection("universities").document(uni_id).get()
    if not snap.exists:
        raise HTTPException(status_code=404, detail="University not found.")
    data = snap.to_dict() or {}
    return {
        "uniId": uni_id,
        "pilotStatus": data.get("pilotStatus") or "opening_soon",
        "checklist": _launch_checklist(db, uni_id, data),
    }


@router.patch("/universities/{uni_id}/launch-checklist")
async def update_launch_checklist(
    uni_id: str,
    req: LaunchChecklistRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    scope = safety.require_admin(db, user, uni_id)
    ref = db.collection("universities").document(uni_id)
    snap = ref.get()
    if not snap.exists:
        raise HTTPException(status_code=404, detail="University not found.")
    data = snap.to_dict() or {}
    updates: dict[str, Any] = {"updatedAt": utc_now()}
    if req.pilotStatus is not None:
        if req.pilotStatus == "live" and scope["scope"] != "platform":
            # Opening a campus is a platform decision.
            raise HTTPException(
                status_code=403,
                detail="Only a platform admin can mark a campus live.",
            )
        updates["pilotStatus"] = req.pilotStatus
    if req.checklist:
        manual = dict(data.get("launchChecklist") or {})
        for key, value in req.checklist.items():
            if key in ("quotaWatch", "seedMaterial", "privacyTermsReviewed"):
                manual[key] = bool(value)
        updates["launchChecklist"] = manual
    if req.supportContact is not None:
        updates["supportContact"] = req.supportContact.strip()
    if req.moderationOwner is not None:
        updates["moderationOwner"] = req.moderationOwner.strip()
    if req.notes is not None:
        updates["launchNotes"] = req.notes.strip()
    was_live = (data.get("pilotStatus") or "opening_soon") == "live"
    ref.update(updates)
    _clear_admin_caches()
    waitlist_notify = None
    if req.pilotStatus == "live" and not was_live:
        waitlist_notify = await _notify_waitlist(db, uni_id)
    _audit(
        db,
        actor_uid=user.uid,
        action="admin.launch_checklist",
        uni_id=uni_id,
        target_type="university",
        target_id=uni_id,
        details={"fields": sorted(updates.keys())},
    )
    data.update(updates)
    return {
        "uniId": uni_id,
        "pilotStatus": data.get("pilotStatus") or "opening_soon",
        "checklist": _launch_checklist(db, uni_id, data),
        "waitlistNotify": waitlist_notify,
    }



async def _notify_waitlist(db: Any, uni_id: str) -> dict[str, Any]:
    """Email waiting students that their university is live (quota-safe)."""
    settings = get_settings()
    sent = failed = paused = 0
    rows = [
        (snap.id, snap.to_dict() or {})
        for snap in db.collection(waitlist_service.WAITLIST).stream()
        if (snap.to_dict() or {}).get("uniId") == uni_id
        and (snap.to_dict() or {}).get("status") in ("waiting", "notify_failed")
    ]
    for doc_id, record in rows:
        if not email_auth.smtp_is_configured(settings):
            paused += 1
            continue
        day = email_auth.reserve_global_email(db, settings, category="other")
        if day is None:
            paused += 1
            continue
        try:
            await email_auth.send_waitlist_launch_email(settings, record)
        except Exception as exc:  # noqa: BLE001 - recorded for retry
            email_auth.release_global_email(db, settings, day, category="other")
            db.collection(waitlist_service.WAITLIST).document(doc_id).update(
                {"status": "notify_failed", "notifyError": str(exc)[:300], "updatedAt": utc_now()}
            )
            failed += 1
            continue
        db.collection(waitlist_service.WAITLIST).document(doc_id).update(
            {"status": "notified", "notifiedAt": utc_now(), "notifyError": None, "updatedAt": utc_now()}
        )
        sent += 1
    return {"queued": len(rows), "sent": sent, "failed": failed, "paused": paused}


@router.get("/waitlist")
async def admin_waitlist(
    uni_id: str = Query(default="", alias="uniId", max_length=80),
    q: str = Query(default="", max_length=120),
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    scope = safety.require_admin(db, user)
    rows = []
    counts: dict[str, int] = {}
    for snap in db.collection(waitlist_service.WAITLIST).stream():
        data = snap.to_dict() or {}
        if not _scope_allows(scope, data.get("uniId")):
            continue
        counts[data.get("uniId") or ""] = counts.get(data.get("uniId") or "", 0) + 1
        if uni_id and data.get("uniId") != uni_id:
            continue
        if q and q.lower() not in f"{data.get('email','')} {data.get('uniName','')}".lower():
            continue
        rows.append({"id": snap.id, **{k: data.get(k) for k in
            ("uid", "email", "uniId", "uniName", "status", "joinedAt", "notifiedAt", "notifyError")}})
    rows.sort(key=lambda r: r.get("joinedAt") or "")
    return {"total": sum(counts.values()), "countsByUniversity": counts, "waitlist": rows[:500]}


@router.post("/waitlist/{uni_id}/notify")
async def admin_notify_waitlist(
    uni_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    scope = safety.require_admin(db, user, uni_id)
    if scope["scope"] != "platform":
        raise HTTPException(status_code=403, detail="Only a platform admin can send launch emails.")
    snap = db.collection("universities").document(uni_id).get()
    if not snap.exists:
        raise HTTPException(status_code=404, detail="University not found.")
    if (snap.to_dict() or {}).get("pilotStatus") != "live":
        raise HTTPException(status_code=400, detail="Mark the university live before sending launch emails.")
    result = await _notify_waitlist(db, uni_id)
    _audit(db, actor_uid=user.uid, action="admin.waitlist_notify", uni_id=uni_id,
                 target_type="university", target_id=uni_id, details=result)
    return result

# ------------------------------------------------------------- catalog/sections


@router.get("/universities/{uni_id}/catalog")
async def admin_catalog(
    uni_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    safety.require_admin(db, user, uni_id)
    return _cached_admin_read(db, "catalog", uni_id, lambda: _admin_catalog_uncached(db, uni_id))


def _admin_catalog_uncached(db: Any, uni_id: str) -> dict[str, Any]:
    uni_ref = db.collection("universities").document(uni_id)
    if not uni_ref.get().exists:
        raise HTTPException(status_code=404, detail="University not found.")
    courses = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in uni_ref.collection("courses").limit(500).stream()
    ]
    sections = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in uni_ref.collection("sections").limit(500).stream()
    ]
    for section in sections:
        section["cohortId"] = cohort_id_of(section["id"], section.get("courseId"))
        section["memberCount"] = len(section.get("members") or [])
        section["crName"] = cr_claims.user_name(db, section.get("crUid"))
    section_catalog = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in uni_ref.collection("sectionCatalog").limit(500).stream()
    ]
    section_catalog.sort(key=lambda c: c["id"])
    courses.sort(key=lambda c: c.get("code") or c["id"])
    sections.sort(key=lambda s: s["id"])
    return {"courses": courses, "sections": sections, "sectionCatalog": section_catalog}


@router.post("/universities/{uni_id}/courses")
async def upsert_course(
    uni_id: str,
    req: CourseUpsertRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    safety.require_admin(db, user, uni_id)
    uni_ref = db.collection("universities").document(uni_id)
    if not uni_ref.get().exists:
        raise HTTPException(status_code=404, detail="University not found.")
    course_id = _slugify(req.code)
    doc = {
        "id": course_id,
        "code": req.code.strip().upper(),
        "title": req.title.strip(),
        "department": req.department.strip(),
        "creditHours": req.creditHours,
        "semester": req.semester,
        "degrees": [academic.slugify(d) for d in req.degrees if d.strip()],
        "degree": academic.slugify(req.degrees[0]) if req.degrees else "",
        "uniId": uni_id,
        "active": req.active,
        "updatedAt": utc_now(),
        "updatedBy": user.uid,
    }
    uni_ref.collection("courses").document(course_id).set(doc, merge=True)
    _audit(
        db,
        actor_uid=user.uid,
        action="admin.course_upsert",
        uni_id=uni_id,
        target_type="course",
        target_id=course_id,
    )
    return {"course": doc}


@router.post("/universities/{uni_id}/section-catalog")
async def upsert_section_catalog(
    uni_id: str,
    req: SectionCatalogUpsertRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Admin adds a selectable cohort without inventing a course."""
    safety.require_admin(db, user, uni_id)
    uni_ref = db.collection("universities").document(uni_id)
    if not uni_ref.get().exists:
        raise HTTPException(status_code=404, detail="University not found.")
    degree = academic.slugify(req.degree)
    code = academic.normalize_section_code(req.sectionCode, degree, req.semester)
    cohort = academic.cohort_name(degree, req.semester, code)
    doc = {
        "id": cohort,
        "uniId": uni_id,
        "name": cohort,
        "degree": degree,
        "semester": req.semester,
        "sectionCode": code,
        "catalogOnly": True,
        "active": req.active,
        "updatedAt": utc_now(),
        "updatedBy": user.uid,
    }
    uni_ref.collection("sectionCatalog").document(cohort).set(doc, merge=True)
    _audit(
        db,
        actor_uid=user.uid,
        action="admin.section_catalog_upsert",
        uni_id=uni_id,
        target_type="section_catalog",
        target_id=cohort,
    )
    return {"sectionCatalogEntry": doc}


@router.post("/universities/{uni_id}/sections")
async def upsert_section(
    uni_id: str,
    req: SectionUpsertRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    safety.require_admin(db, user, uni_id)
    uni_ref = db.collection("universities").document(uni_id)
    if not uni_ref.get().exists:
        raise HTTPException(status_code=404, detail="University not found.")
    course_snap = uni_ref.collection("courses").document(req.courseId).get()
    if not course_snap.exists:
        raise HTTPException(status_code=400, detail="Course not found in this catalog.")
    course = course_snap.to_dict() or {}
    section_id = f"{_slugify(req.name)}-{req.courseId}"
    ref = uni_ref.collection("sections").document(section_id)
    existing = ref.get()
    doc: dict[str, Any] = {
        "id": section_id,
        "uniId": uni_id,
        "name": req.name.strip().upper(),
        "sectionCode": (req.sectionCode or req.name).strip().upper(),
        "degree": req.degree.strip(),
        "semester": req.semester,
        "courseId": req.courseId,
        "courseCode": course.get("code", req.courseId),
        "courseTitle": course.get("title", req.courseId),
        "archived": req.archived,
        "updatedAt": utc_now(),
        "updatedBy": user.uid,
    }
    if not existing.exists:
        doc["crUid"] = None
        doc["members"] = []
    ref.set(doc, merge=True)
    _audit(
        db,
        actor_uid=user.uid,
        action="admin.section_upsert",
        uni_id=uni_id,
        target_type="section",
        target_id=section_id,
    )
    return {"section": doc}


# ------------------------------------------------------------------ CR admin


@router.post("/cr")
async def admin_set_cr(
    req: AdminCrRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Admin override: assign or revoke a cohort CR, audited."""
    safety.require_admin(db, user, req.uniId)
    sections = cr_claims.cohort_sections(db, req.uniId, req.cohortId)
    if not sections:
        raise HTTPException(status_code=404, detail="Section not found.")
    if req.crUid is not None and req.crUid not in cr_claims.cohort_members(sections):
        raise HTTPException(
            status_code=400, detail="The CR must be a member of this section."
        )
    result = cr_claims.set_cohort_cr(
        db,
        uni_id=req.uniId,
        cohort_id=req.cohortId,
        cr_uid=req.crUid,
        actor_uid=user.uid,
        action="cr.admin_override" if req.crUid else "cr.admin_revoke",
        details={"reason": req.reason},
    )
    return {"updated": True, **result}


@router.get("/cr/claims")
async def admin_cr_claims(
    uni_id: Optional[str] = Query(default=None, alias="uniId"),
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    scope = safety.require_admin(db, user, uni_id)
    claims = []
    for snap in (
        db.collection(cr_claims.CR_CLAIMS)
        .where(filter=FieldFilter("status", "==", "pending"))
        .stream()
    ):
        data = snap.to_dict() or {}
        if uni_id and data.get("uniId") != uni_id:
            continue
        if not _scope_allows(scope, data.get("uniId")):
            continue
        claims.append(cr_claims.public_claim(db, {"id": snap.id, **data}, user.uid))
    claims.sort(key=lambda c: c.get("createdAt") or "")
    return {"claims": claims}


@router.post("/cr/claims/{claim_id}/approve")
async def admin_approve_cr_claim(
    claim_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    ref = db.collection(cr_claims.CR_CLAIMS).document(claim_id)
    snap = ref.get()
    claim = snap.to_dict() if snap.exists else None
    if not claim or claim.get("status") != "pending":
        raise HTTPException(status_code=404, detail="CR claim not found.")
    safety.require_admin(db, user, claim.get("uniId"))
    result = cr_claims.approve_claim(
        db, {"id": claim_id, **claim}, actor_uid=user.uid, source="admin_approval"
    )
    return {"claim": cr_claims.public_claim(db, result["claim"], user.uid)}


@router.post("/cr/claims/{claim_id}/reject")
async def admin_reject_cr_claim(
    claim_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    ref = db.collection(cr_claims.CR_CLAIMS).document(claim_id)
    snap = ref.get()
    claim = snap.to_dict() if snap.exists else None
    if not claim or claim.get("status") != "pending":
        raise HTTPException(status_code=404, detail="CR claim not found.")
    safety.require_admin(db, user, claim.get("uniId"))
    ref.update(
        {"status": "rejected", "decidedAt": utc_now(), "decisionSource": "admin_rejection"}
    )
    _audit(
        db,
        actor_uid=user.uid,
        action="cr.claim_rejected",
        uni_id=claim.get("uniId"),
        target_type="cohort",
        target_id=claim.get("cohortId"),
        details={"claimId": claim_id},
    )
    return {"rejected": True}


@router.get("/cr/stale")
async def stale_cr_review(
    uni_id: Optional[str] = Query(default=None, alias="uniId"),
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """CR assignments that look stale and need a human decision."""
    scope = safety.require_admin(db, user, uni_id)
    stale = []
    uni_ids = [uni_id] if uni_id else [
        s.id for s in db.collection("universities").stream() if _scope_allows(scope, s.id)
    ]
    for current_uni in uni_ids:
        sections = cr_claims.cohort_sections_all(db, current_uni)
        by_cohort: dict[str, list[dict[str, Any]]] = {}
        for section in sections:
            by_cohort.setdefault(
                cohort_id_of(section["id"], section.get("courseId")), []
            ).append(section)
        for cohort, cohort_sections in sorted(by_cohort.items()):
            cr_uid = cr_claims.current_cr_uid(cohort_sections)
            reasons = []
            if cr_uid:
                snap = db.collection("users").document(cr_uid).get()
                cr_profile = snap.to_dict() if snap.exists else None
                if not cr_profile or not cr_profile.get("onboarded"):
                    reasons.append("CR account is missing or not onboarded")
                else:
                    if cr_uid not in cr_claims.cohort_members(cohort_sections):
                        reasons.append("CR is not a member of the section")
                    section_semesters = {
                        s.get("semester") for s in cohort_sections if s.get("semester")
                    }
                    if (
                        section_semesters
                        and cr_profile.get("semester") not in section_semesters
                    ):
                        reasons.append(
                            f"CR is in semester {cr_profile.get('semester')}, "
                            f"section is semester {sorted(section_semesters)}"
                        )
                    if cr_profile.get("uniId") != current_uni:
                        reasons.append("CR belongs to another university")
                if all(s.get("archived") for s in cohort_sections):
                    reasons.append("Section is archived but still has a CR")
            if reasons:
                stale.append(
                    {
                        "uniId": current_uni,
                        "cohortId": cohort,
                        "crUid": cr_uid,
                        "crName": cr_claims.user_name(db, cr_uid),
                        "reasons": reasons,
                    }
                )
    # Legacy role-only CR labels grant nothing now; list them for cleanup.
    legacy = []
    for snap in (
        db.collection("users")
        .where(filter=FieldFilter("role", "==", "cr"))
        .stream()
    ):
        data = snap.to_dict() or {}
        if not _scope_allows(scope, data.get("uniId")):
            continue
        if uni_id and data.get("uniId") != uni_id:
            continue
        is_recorded_cr = False
        if data.get("uniId"):
            is_recorded_cr = any(
                s.get("crUid") == snap.id
                for s in cr_claims.cohort_sections_all(db, data["uniId"])
            )
        if not is_recorded_cr:
            legacy.append(
                {
                    "uid": snap.id,
                    "name": data.get("name"),
                    "uniId": data.get("uniId"),
        "targetUniId": data.get("targetUniId") or data.get("uniId"),
                    "reason": "Profile says CR but no section records them; the label alone grants nothing",
                }
            )
    return {"stale": stale, "legacyRoleOnly": legacy}


# ------------------------------------------------------------ moderation queue


@router.get("/reports")
async def moderation_queue(
    status_filter: Optional[str] = Query(default="pending", alias="status"),
    uni_id: Optional[str] = Query(default=None, alias="uniId"),
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    scope = safety.require_admin(db, user, uni_id)
    reports = []
    for snap in db.collection(safety.REPORTS).stream():
        data = snap.to_dict() or {}
        if uni_id and uni_id not in (data.get("uniId"), data.get("targetUniId")):
            continue
        if not (
            _scope_allows(scope, data.get("uniId"))
            or _scope_allows(scope, data.get("targetUniId"))
        ):
            continue
        normalized = _normalize_report(snap.id, data)
        if status_filter and normalized["status"] != status_filter:
            continue
        reports.append(normalized)
    reports.sort(
        key=lambda r: (r.get("priority") != "urgent", r.get("createdAt") or "")
    )
    return {
        "reports": reports,
        "responseExpectation": safety.response_expectation(),
        "urgentResponseExpectation": safety.response_expectation(urgent=True),
        "queueExpectation": safety.queue_expectation(),
    }


# Collections whose documents carry their own uniId, keyed by target type.
_TARGET_COLLECTIONS = {
    "post": "posts",
    "room": "rooms",
    "section_note": "notesHub",
    "vault_item": VAULT,
    "deadline": "deadlines",
    "group": "groups",
    "profile": "users",
}
# Message targets inherit the tenant of their parent document.
_PARENT_COLLECTIONS = {
    "comment": "posts",
    "room_message": "rooms",
}


def _target_uni_id(db: Any, report: dict[str, Any]) -> Optional[str]:
    """Tenant that actually owns the reported content, from the document.

    A report's own uniId is the reporter's university, which differs
    from the target's for cross-university public content. Authorization
    must follow the target, and the stored targetUniId is only a hint:
    the document itself is authoritative when it exists.
    """
    target_type = report.get("targetType")
    target_id = report.get("targetId")
    parent_id = report.get("parentId")
    collection = _PARENT_COLLECTIONS.get(target_type) or _TARGET_COLLECTIONS.get(target_type)
    doc_id = parent_id if target_type in _PARENT_COLLECTIONS else target_id
    if collection and doc_id:
        snap = db.collection(collection).document(doc_id).get()
        if snap.exists:
            return (snap.to_dict() or {}).get("uniId")
    reported_uid = report.get("reportedUid")
    if reported_uid:
        snap = db.collection("users").document(reported_uid).get()
        if snap.exists:
            return (snap.to_dict() or {}).get("uniId")
    return report.get("targetUniId") or report.get("uniId")


def _remove_reported_content(
    db: Any, report: dict[str, Any], allowed_uni_id: Optional[str]
) -> str:
    """Remove reported content only if it belongs to ``allowed_uni_id``.

    ``allowed_uni_id=None`` means platform scope. A target whose
    document tenant does not match is left untouched, so a report filed
    in one university can never delete another university's content.
    """
    target_type = report.get("targetType")
    target_id = report.get("targetId")
    parent_id = report.get("parentId")
    if not target_id:
        return "No content was attached to this report."
    actual_uni = _target_uni_id(db, report)
    if allowed_uni_id is not None and actual_uni != allowed_uni_id:
        raise HTTPException(
            status_code=403,
            detail="This content belongs to another university; its own admins or a platform admin must act on it.",
        )
    if target_type == "post":
        ref = db.collection("posts").document(target_id)
        for snap in ref.collection("comments").stream():
            snap.reference.delete()
        ref.delete()
        return "Post and its comments removed."
    if target_type == "comment" and parent_id:
        db.collection("posts").document(parent_id).collection("comments").document(
            target_id
        ).delete()
        return "Comment removed."
    if target_type == "room":
        ref = db.collection("rooms").document(target_id)
        if ref.get().exists:
            ref.update({"archived": True, "archivedAt": utc_now()})
        return "Room closed."
    if target_type == "room_message" and parent_id:
        db.collection("rooms").document(parent_id).collection("messages").document(
            target_id
        ).delete()
        return "Room message removed."
    if target_type == "section_note":
        db.collection("notesHub").document(target_id).delete()
        return "Section note removed."
    if target_type == "vault_item":
        ref = db.collection(VAULT).document(target_id)
        snap = ref.get()
        if snap.exists:
            # Unshare rather than delete the owner's material.
            ref.update({"visibility": "private", "sectionId": None, "sectionScope": None, "updatedAt": utc_now()})
            for chunk in (
                db.collection("chunks")
                .where(filter=FieldFilter("itemId", "==", target_id))
                .stream()
            ):
                chunk.reference.update({"visibility": "private", "sectionId": None, "sectionScope": None})
        return "Vault item unshared back to private."
    if target_type == "direct_message" and parent_id:
        thread_ref = db.collection("directThreads").document(parent_id)
        thread_snap = thread_ref.get()
        thread = thread_snap.to_dict() if thread_snap.exists else None
        if not thread or report.get("reportedUid") not in (thread.get("users") or []):
            return "No removable content for this target type."
        thread_ref.collection("messages").document(target_id).delete()
        return "Direct message removed."
    if target_type == "profile":
        ref = db.collection("users").document(target_id)
        snap = ref.get()
        if snap.exists:
            data = snap.to_dict() or {}
            privacy = dict(data.get("privacy") or {})
            privacy["profileVisibility"] = "private"
            ref.update({"privacy": privacy, "updatedAt": utc_now()})
        return "Profile set to private."
    if target_type == "deadline":
        db.collection("deadlines").document(target_id).delete()
        return "Deadline removed."
    if target_type == "group":
        ref = db.collection("groups").document(target_id)
        if ref.get().exists:
            ref.update({"archived": True, "archivedAt": utc_now()})
        return "Group closed."
    return "No removable content for this target type."


@router.post("/reports/{report_id}/resolve")
async def resolve_report(
    report_id: str,
    req: ResolveReportRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    ref = db.collection(safety.REPORTS).document(report_id)
    snap = ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data:
        raise HTTPException(status_code=404, detail="Report not found.")
    scope = safety.require_admin(db, user)
    if not (
        _scope_allows(scope, data.get("uniId"))
        or _scope_allows(scope, data.get("targetUniId"))
    ):
        raise HTTPException(
            status_code=403,
            detail="University admins can only act on their own university.",
        )
    report = _normalize_report(report_id, data)
    # Acting on content or on the reported student requires authority
    # over the target's university, not just the reporter's. Dismissing
    # a report from your own queue stays allowed.
    target_uni = _target_uni_id(db, report)
    if req.action != "dismiss" and not _scope_allows(scope, target_uni):
        raise HTTPException(
            status_code=403,
            detail="This content belongs to another university; its own admins or a platform admin must act on it.",
        )
    allowed_uni = None if scope["scope"] == "platform" else scope["uniId"]
    outcome = ""
    if req.action == "remove_content":
        outcome = _remove_reported_content(db, report, allowed_uni)
    elif req.action in ("warn", "restrict_sharing", "unrestrict_sharing"):
        reported_uid = report.get("reportedUid")
        if reported_uid:
            if req.action == "restrict_sharing":
                db.collection("users").document(reported_uid).update(
                    {"sharingRestricted": True, "updatedAt": utc_now()}
                )
                outcome = "Sharing restricted for the reported student."
            elif req.action == "unrestrict_sharing":
                db.collection("users").document(reported_uid).update(
                    {"sharingRestricted": False, "updatedAt": utc_now()}
                )
                outcome = "Sharing restriction lifted."
            else:
                outcome = "Warning sent to the reported student."
            from app.services.tracker_service import create_direct_notification

            create_direct_notification(
                db,
                uid=reported_uid,
                uni_id=target_uni or data.get("uniId"),
                title="Moderation notice",
                body=(
                    req.note.strip()
                    or "A moderator reviewed content you shared. Please keep shared material respectful and your own work."
                ),
                urgency="high",
                category="moderation",
            )
    else:
        outcome = "Report dismissed after review."
    resolution = {
        "action": req.action,
        "note": req.note.strip(),
        "outcome": outcome,
        "resolvedBy": user.uid,
        "resolvedAt": utc_now(),
    }
    ref.update({"status": "resolved", "resolution": resolution})
    _audit(
        db,
        actor_uid=user.uid,
        action=f"report.{req.action}",
        uni_id=data.get("uniId"),
        target_type=report.get("targetType"),
        target_id=report.get("targetId"),
        details={"reportId": report_id, "note": req.note.strip(), "outcome": outcome},
    )
    return {"report": {**report, "status": "resolved", "resolution": resolution}}


@router.get("/audit")
async def audit_log(
    uni_id: Optional[str] = Query(default=None, alias="uniId"),
    limit: int = Query(default=100, ge=1, le=300),
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    scope = safety.require_admin(db, user, uni_id)
    entries = []
    for snap in db.collection(safety.AUDIT_LOG).limit(500).stream():
        data = snap.to_dict() or {}
        if uni_id and data.get("uniId") != uni_id:
            continue
        if not _scope_allows(scope, data.get("uniId")):
            continue
        entries.append({"id": snap.id, **data})
    entries.sort(key=lambda e: e.get("createdAt") or "", reverse=True)
    return {"entries": entries[:limit]}


@router.get("/jobs")
async def admin_jobs(
    limit: int = Query(default=50, ge=1, le=200),
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Recent scheduled-job runs and pagination cursors, platform admins only.

    Job runs are platform-wide (counts and cursors, no student data),
    so university admins do not see them. A run stuck in ``running``
    means the invocation timed out or died before finishing.
    """
    scope = safety.require_admin(db, user)
    if scope["scope"] != "platform":
        raise HTTPException(
            status_code=403,
            detail="Scheduled job runs are visible to platform admins only.",
        )
    runs = [
        {"id": snap.id, **(snap.to_dict() or {})}
        for snap in db.collection("jobRuns").limit(200).stream()
    ]
    runs.sort(key=lambda r: r.get("startedAt") or "", reverse=True)
    stale_before = datetime.now(timezone.utc) - timedelta(minutes=15)
    for run in runs:
        if run.get("status") != "running":
            continue
        try:
            started = datetime.fromisoformat(str(run.get("startedAt")).replace("Z", "+00:00"))
        except ValueError:
            continue
        if started < stale_before:
            run["status"] = "interrupted"
            run["stale"] = True
    state = [
        {"id": snap.id, **(snap.to_dict() or {})}
        for snap in db.collection("jobState").limit(50).stream()
    ]
    state.sort(key=lambda r: r.get("job") or "")
    return {"runs": runs[:limit], "state": state}


@router.get("/feedback")
async def admin_feedback(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Recent student issue/suggestion reports for platform admins."""
    safety.require_admin(db, user)
    rows = [
        {"id": snap.id, **(snap.to_dict() or {})}
        for snap in db.collection("feedbackReports").limit(200).stream()
    ]
    rows.sort(key=lambda r: str(r.get("createdAt") or ""), reverse=True)
    return {"feedback": rows[:100]}
