"""Tenant resolution, email domain verification, catalog, and onboarding routes."""

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from firebase_admin import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

from app.auth import CurrentUser, get_current_user, get_db
from app.models.tenant import (
    AcademicUpdateRequest,
    AcademicUpdateResponse,
    EmailValidateRequest,
    EmailValidateResponse,
    OnboardingCompleteRequest,
    OnboardingCompleteResponse,
    domain_candidates,
    email_domain,
)
from app.rate_limit import write_rate_limit
from app.services import academic, safety
from app.services import waitlist as waitlist_service
from app.services.vault_store import load_profile

router = APIRouter(prefix="/api", tags=["tenants", "onboarding"])


def resolve_university_by_email(db: firestore.Client, email: str) -> dict[str, Any]:
    """Match an email address to a listed university by domain.

    The address's domain or any parent of it may be listed, so student subdomains such as
    students.duet.edu.pk resolve to the university that lists duet.edu.pk. The most
    specific listed domain wins.
    """
    domain = email_domain(email)
    if domain is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A valid university email is required.",
        )
    for candidate in domain_candidates(domain):
        matches = list(
            db.collection("universities")
            .where(filter=FieldFilter("domains", "array_contains", candidate))
            .limit(1)
            .stream()
        )
        if matches:
            data = matches[0].to_dict() or {}
            data["id"] = matches[0].id
            data["matchedDomain"] = candidate
            return data
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"'{domain}' isn't a supported university email domain. Use the address your university gave you.",
    )


@router.get("/tenants/universities")
async def list_universities(
    response: Response,
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Return all listed v1.0 universities and their allowed domains."""
    docs = db.collection("universities").limit(100).stream()
    items = []
    for doc in docs:
        data = doc.to_dict() or {}
        items.append(
            {
                "id": doc.id,
                "name": data.get("name", ""),
                "shortName": data.get("shortName", ""),
                "domains": (data.get("domains") or [])[:20],
                "degrees": (data.get("degrees") or [])[:50],
                "departments": (data.get("departments") or [])[:50],
                "demoSeeded": data.get("demoSeeded", False),
                "pilotStatus": data.get("pilotStatus") or "opening_soon",
            }
        )
    items.sort(key=lambda u: u["name"])
    response.headers["Cache-Control"] = "public, max-age=300, s-maxage=3600, stale-while-revalidate=86400"
    return {"universities": items}


@router.post("/tenants/validate-email", response_model=EmailValidateResponse)
async def validate_university_email(
    payload: EmailValidateRequest,
    db: Any = Depends(get_db),
) -> EmailValidateResponse:
    """Verify whether an email domain belongs to a supported university."""
    uni = resolve_university_by_email(db, payload.email)
    return EmailValidateResponse(
        allowed=True,
        uniId=uni["id"],
        uniName=uni["name"],
        shortName=uni.get("shortName", uni["name"]),
        domain=uni["matchedDomain"],
    )


@router.get("/tenants/{uni_id}/catalog")
async def get_university_catalog(
    uni_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Return university metadata, course catalog, and sections for the user's tenant."""
    expected_uni_id = user.uni_id
    if not expected_uni_id and user.email:
        expected_uni_id = resolve_university_by_email(db, user.email)["id"]

    if expected_uni_id != uni_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: university tenant mismatch.",
        )

    uni_ref = db.collection("universities").document(uni_id)
    uni_snap = uni_ref.get()
    if not uni_snap.exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="University not found")

    courses = [
        {"id": doc.id, **(doc.to_dict() or {})}
        for doc in uni_ref.collection("courses").limit(500).stream()
    ]
    # Sections are summarized without member uids or the CR uid: a student
    # picking a section at onboarding needs the member count, not the roster.
    sections = []
    for doc in uni_ref.collection("sections").limit(500).stream():
        data = doc.to_dict() or {}
        sections.append(
            {
                "id": doc.id,
                "name": data.get("name"),
                "sectionCode": data.get("sectionCode"),
                "degree": data.get("degree"),
                "semester": data.get("semester"),
                "courseId": data.get("courseId"),
                "courseCode": data.get("courseCode"),
                "courseTitle": data.get("courseTitle"),
                "memberCount": len(data.get("members") or []),
            }
        )
    return {
        "university": {"id": uni_snap.id, **(uni_snap.to_dict() or {})},
        "courses": courses,
        "sections": sections,
        "sectionCohorts": academic.list_cohorts(db, uni_id),
    }


@router.post("/onboarding/complete", response_model=OnboardingCompleteResponse, dependencies=[Depends(write_rate_limit("onboarding", 20, 3600))])
async def complete_onboarding(
    payload: OnboardingCompleteRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> OnboardingCompleteResponse:
    """Save student profile, create missing courses, and join Section Spaces & uni community."""
    if not user.email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Authenticated account must have a verified university email.",
        )

    uni = resolve_university_by_email(db, user.email)
    uni_id = uni["id"]
    if not waitlist_service.is_live(uni):
        waitlist_service.waitlist_state(db, uid=user.uid, email=user.email, profile={}, create=True)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"lockedin is not live at {uni['name']} yet. You are on the waitlist.",
        )

    # Re-onboarding must not leak old section memberships, reset
    # privacy, or keep a CR role from another cohort. Academic changes
    # go through PATCH /api/profile/academic, which migrates properly.
    _existing = db.collection("users").document(user.uid).get()
    if _existing.exists:
        _data = _existing.to_dict() or {}
        if _data.get("deleted"):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This account has been deleted.")
        if _data.get("onboarded"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Already onboarded. Change degree, semester, section or courses from Profile.",
            )

    enrollment = academic.resolve_enrollment(
        db,
        uni=uni,
        uid=user.uid,
        degree=payload.degree,
        semester=payload.semester,
        section_name=payload.sectionName,
        course_ids=payload.courseIds,
        custom_courses=payload.customCourses,
        confirm_new_section=payload.confirmNewSection,
    )

    # Preserve elevated role if already assigned, otherwise default to student
    user_ref = db.collection("users").document(user.uid)
    existing_user = user_ref.get()
    if existing_user.exists and (existing_user.to_dict() or {}).get("deleted"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deleted.",
        )
    existing_role = (
        (existing_user.to_dict() or {}).get("role", "student")
        if existing_user.exists
        else "student"
    )

    community_id = f"uni-{uni_id}"
    now = datetime.now(timezone.utc).isoformat()
    user_doc = {
        "uid": user.uid,
        "email": user.email.lower(),
        "name": payload.name.strip(),
        "uniId": uni_id,
        "uniName": uni["name"],
        "role": existing_role,
        "degree": enrollment.degree,
        "semester": enrollment.semester,
        "sectionName": enrollment.section_code,
        "courses": enrollment.course_ids,
        "sectionIds": enrollment.section_ids,
        "communityId": community_id,
        "skills": [s.strip() for s in payload.skills if s.strip()],
        "interests": [i.strip() for i in payload.interests if i.strip()],
        "goals": payload.goals.strip(),
        "photoUrl": payload.photoUrl,
        "privacy": {
            "profileVisibility": "university",
            "allowMessages": "connections",
            "showActivity": True,
        },
        "semesterStartedAt": now,
        "onboarded": True,
        "updatedAt": now,
    }
    if not existing_user.exists:
        user_doc["createdAt"] = now

    # One transaction: custom courses, section memberships, community,
    # profile. Either the student is fully enrolled or nothing is
    # written, and a concurrent first-join cannot overwrite the roster.
    def _extra(txn: Any) -> None:
        txn.set(
            db.collection("communities").document(community_id),
            {
                "uniId": uni_id,
                "type": "university",
                "name": f"{uni.get('shortName', uni['name'])} Community",
                "members": firestore.ArrayUnion([user.uid]),
            },
            merge=True,
        )
        txn.set(user_ref, user_doc, merge=True)

    academic.apply_enrollment_change(
        db, uni_id=uni_id, uid=user.uid, enrollment=enrollment, extra_writes=_extra
    )

    # Record onboarding event in agentRuns
    db.collection("agentRuns").add(
        {
            "uid": user.uid,
            "uniId": uni_id,
            "agent": "Orchestrator",
            "trigger": "onboarding.complete",
            "inputSummary": f"{enrollment.cohort} ({len(enrollment.course_ids)} courses)",
            "outputSummary": f"Enrolled in {len(enrollment.section_ids)} Section Spaces and {community_id}",
            "status": "completed",
            "undoable": False,
            "createdAt": now,
        }
    )

    return OnboardingCompleteResponse(
        uid=user.uid,
        uniId=uni_id,
        uniName=uni["name"],
        role=existing_role,
        degree=enrollment.degree,
        semester=enrollment.semester,
        sectionName=enrollment.section_code,
        courses=enrollment.course_ids,
        sectionIds=enrollment.section_ids,
        communityId=community_id,
        onboarded=True,
        cohortName=enrollment.cohort,
        sectionMemberCount=enrollment.member_count,
        createdNewSection=not enrollment.cohort_exists,
    )


PROFILE_ME_FIELDS = (
    "name", "email", "uniId", "uniName", "degree", "semester", "sectionName",
    "sectionIds", "courses", "role", "skills", "interests", "goals",
    "privacy", "emailDeadlineReminders", "emailConflictAlerts",
    "onboarded", "createdAt",
)


@router.get("/profile/me")
async def get_my_profile(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Return the signed-in student's own profile fields.

    Replaces the browser reading users/{uid} through the Firestore JS SDK,
    so pages no longer download that SDK just to load the profile. Only an
    allowlist of fields the client uses is returned; a student who has not
    onboarded yet gets {"profile": None} instead of an error.
    """
    if user.profile is not None:
        data = user.profile or None
    else:
        snap = db.collection("users").document(user.uid).get()
        data = snap.to_dict() if snap.exists else None
    state = waitlist_service.waitlist_state(
        db, uid=user.uid, email=user.email, profile=data or {}
    )
    if state:
        return {
            "profile": {
                "email": user.email,
                "uniId": state["uniId"],
                "uniName": state["uniName"],
                "onboarded": False,
                "waitlisted": True,
                "waitlist": state,
                "isAdmin": False,
            }
        }
    if not data:
        return {"profile": None}
    profile = {k: data.get(k) for k in PROFILE_ME_FIELDS if k in data}
    # Server-computed so the client can show the Admin link only to admins;
    # the admin endpoints still enforce scope on every request.
    profile["isAdmin"] = safety.admin_scope(db, user) is not None
    from app.services import finals_prep as finals_prep_service

    profile["finalsPrepEligible"] = finals_prep_service.eligible(data)
    profile["automaticSectionsPaused"] = (
        finals_prep_service.automatic_sections_paused(data)
    )
    return {"profile": profile}


@router.patch("/profile/academic", response_model=AcademicUpdateResponse, dependencies=[Depends(write_rate_limit("academic-update", 30, 3600))])
async def update_academic_profile(
    payload: AcademicUpdateRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> AcademicUpdateResponse:
    """Correct degree, semester, section, and courses after onboarding.

    Memberships move in one batch with the profile update: the student
    leaves the old course sections, joins the new ones, and is cleared as
    CR of any section they leave. Vault items stay theirs; items already
    shared with the old section stay shared there until the owner changes
    their visibility in the Vault, so a correction never silently exposes
    material to a new audience or retracts it from classmates.
    """
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    uni_snap = db.collection("universities").document(uni_id).get()
    if not uni_snap.exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="University not found")
    uni = {"id": uni_id, **(uni_snap.to_dict() or {})}

    enrollment = academic.resolve_enrollment(
        db,
        uni=uni,
        uid=user.uid,
        degree=payload.degree,
        semester=payload.semester,
        section_name=payload.sectionName,
        course_ids=payload.courseIds,
        custom_courses=payload.customCourses,
        confirm_new_section=payload.confirmNewSection,
    )

    old_section_ids = list(profile.get("sectionIds") or [])
    old_courses = list(profile.get("courses") or [])
    # Sections the old academic identity derives. Legacy memberships that do
    # not derive from it are kept when the cohort is unchanged, so a course
    # edit never silently drops a membership this code does not understand.
    try:
        old_code = academic.normalize_section_code(
            str(profile.get("sectionName") or ""),
            str(profile.get("degree") or ""),
            int(profile.get("semester") or enrollment.semester),
        )
        old_derived = {
            academic.section_id_for(
                str(profile.get("degree") or ""),
                int(profile.get("semester") or enrollment.semester),
                old_code,
                cid,
            )
            for cid in old_courses
        }
        old_cohort = academic.cohort_name(
            str(profile.get("degree") or ""),
            int(profile.get("semester") or enrollment.semester),
            old_code,
        )
    except HTTPException:
        old_derived = set()
        old_cohort = None

    new_section_ids = list(enrollment.section_ids)
    if old_cohort == enrollment.cohort:
        retained = [s for s in old_section_ids if s not in old_derived]
        leave_ids = [s for s in old_section_ids if s in old_derived and s not in new_section_ids]
    else:
        retained = []
        leave_ids = [s for s in old_section_ids if s not in new_section_ids]
    final_section_ids = retained + [s for s in new_section_ids if s not in retained]
    joined_ids = [s for s in new_section_ids if s not in old_section_ids]

    role = profile.get("role", "student")
    now = datetime.now(timezone.utc).isoformat()
    updates: dict[str, Any] = {
        "degree": enrollment.degree,
        "semester": enrollment.semester,
        "sectionName": enrollment.section_code,
        "courses": enrollment.course_ids,
        "sectionIds": final_section_ids,
        "updatedAt": now,
    }
    if role == "cr" and old_cohort != enrollment.cohort:
        # CR authority belongs to the old cohort and does not carry over.
        # Keep it only if the student still leads a section they remain in.
        still_cr = False
        sections_ref = db.collection("universities").document(uni_id).collection("sections")
        for section_id in final_section_ids:
            snap = sections_ref.document(section_id).get()
            if snap.exists and (snap.to_dict() or {}).get("crUid") == user.uid:
                still_cr = True
                break
        if not still_cr:
            role = "student"
            updates["role"] = role
    def _extra(txn: Any) -> None:
        txn.update(db.collection("users").document(user.uid), updates)

    cr_left = academic.apply_enrollment_change(
        db,
        uni_id=uni_id,
        uid=user.uid,
        enrollment=enrollment,
        leave_ids=leave_ids,
        extra_writes=_extra,
    )

    db.collection("agentRuns").add(
        {
            "uid": user.uid,
            "uniId": uni_id,
            "agent": "Orchestrator",
            "trigger": "profile.academic.update",
            "inputSummary": f"{old_cohort or 'unknown'} to {enrollment.cohort}",
            "outputSummary": (
                f"Joined {len(joined_ids)} section(s), left {len(leave_ids)} section(s)"
            ),
            "status": "completed",
            "undoable": False,
            "createdAt": now,
        }
    )

    return AcademicUpdateResponse(
        degree=enrollment.degree,
        semester=enrollment.semester,
        sectionName=enrollment.section_code,
        cohortName=enrollment.cohort,
        courses=enrollment.course_ids,
        sectionIds=final_section_ids,
        joinedSectionIds=joined_ids,
        leftSectionIds=leave_ids,
        crSectionsLeft=cr_left,
        role=role,
        sectionMemberCount=enrollment.member_count,
        createdNewSection=not enrollment.cohort_exists,
    )
