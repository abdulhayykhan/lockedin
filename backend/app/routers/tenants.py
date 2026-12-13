"""Tenant resolution, email domain verification, catalog, and onboarding routes."""

import re
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from firebase_admin import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

from app.auth import CurrentUser, get_current_user, get_db
from app.models.tenant import (
    EmailValidateRequest,
    EmailValidateResponse,
    OnboardingCompleteRequest,
    OnboardingCompleteResponse,
    domain_candidates,
    email_domain,
)

router = APIRouter(prefix="/api", tags=["tenants", "onboarding"])


def _slugify(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", value.strip()).strip("-").upper()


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
    docs = db.collection("universities").stream()
    items = []
    for doc in docs:
        data = doc.to_dict() or {}
        items.append(
            {
                "id": doc.id,
                "name": data.get("name", ""),
                "shortName": data.get("shortName", ""),
                "domains": data.get("domains", []),
                "degrees": data.get("degrees", []),
                "departments": data.get("departments", []),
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
        for doc in uni_ref.collection("courses").stream()
    ]
    sections = [
        {"id": doc.id, **(doc.to_dict() or {})}
        for doc in uni_ref.collection("sections").stream()
    ]
    return {
        "university": {"id": uni_snap.id, **(uni_snap.to_dict() or {})},
        "courses": courses,
        "sections": sections,
    }


@router.post("/onboarding/complete", response_model=OnboardingCompleteResponse)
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
    uni_ref = db.collection("universities").document(uni_id)

    enrolled_course_ids: list[str] = []
    for cid in payload.courseIds:
        clean_cid = cid.strip()
        if clean_cid and clean_cid not in enrolled_course_ids:
            enrolled_course_ids.append(clean_cid)

    # Create any missing custom courses under this university tenant
    for custom in payload.customCourses:
        course_id = _slugify(custom.code)
        if not course_id:
            continue
        uni_ref.collection("courses").document(course_id).set(
            {
                "id": course_id,
                "code": custom.code.strip().upper(),
                "title": custom.title.strip(),
                "department": custom.department.strip(),
                "creditHours": custom.creditHours,
                "semester": payload.semester,
                "uniId": uni_id,
                "addedBy": user.uid,
            },
            merge=True,
        )
        if course_id not in enrolled_course_ids:
            enrolled_course_ids.append(course_id)

    if not enrolled_course_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Select at least one course or add a custom course.",
        )

    # Join the user to a Section Space for each enrolled course
    section_ids: list[str] = []
    clean_section = _slugify(payload.sectionName)
    clean_degree = _slugify(payload.degree)

    for course_id in enrolled_course_ids:
        course_snap = uni_ref.collection("courses").document(course_id).get()
        course_data = course_snap.to_dict() if course_snap.exists else {}
        course_code = course_data.get("code", course_id)
        course_title = course_data.get("title", course_id)

        section_id = f"{clean_degree}-{payload.semester}{clean_section}-{course_id}"
        sec_ref = uni_ref.collection("sections").document(section_id)
        if sec_ref.get().exists:
            sec_ref.update({"members": firestore.ArrayUnion([user.uid])})
        else:
            sec_ref.set(
                {
                    "id": section_id,
                    "uniId": uni_id,
                    "name": f"{clean_degree}-{payload.semester}{clean_section}",
                    "sectionCode": clean_section,
                    "degree": payload.degree.strip(),
                    "semester": payload.semester,
                    "courseId": course_id,
                    "courseCode": course_code,
                    "courseTitle": course_title,
                    "crUid": None,
                    "members": [user.uid],
                }
            )
        section_ids.append(section_id)

    # Join university community
    community_id = f"uni-{uni_id}"
    comm_ref = db.collection("communities").document(community_id)
    comm_ref.set(
        {
            "uniId": uni_id,
            "type": "university",
            "name": f"{uni.get('shortName', uni['name'])} Community",
            "members": firestore.ArrayUnion([user.uid]),
        },
        merge=True,
    )

    # Preserve elevated role if already assigned, otherwise default to student
    user_ref = db.collection("users").document(user.uid)
    existing_user = user_ref.get()
    existing_role = (
        (existing_user.to_dict() or {}).get("role", "student")
        if existing_user.exists
        else "student"
    )

    now = datetime.now(timezone.utc).isoformat()
    user_doc = {
        "uid": user.uid,
        "email": user.email.lower(),
        "name": payload.name.strip(),
        "uniId": uni_id,
        "uniName": uni["name"],
        "role": existing_role,
        "degree": payload.degree.strip(),
        "semester": payload.semester,
        "sectionName": payload.sectionName.strip().upper(),
        "courses": enrolled_course_ids,
        "sectionIds": section_ids,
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

    user_ref.set(user_doc, merge=True)

    # Record onboarding event in agentRuns
    db.collection("agentRuns").add(
        {
            "uid": user.uid,
            "uniId": uni_id,
            "agent": "Orchestrator",
            "trigger": "onboarding.complete",
            "inputSummary": f"{payload.degree} Sem {payload.semester} Sec {payload.sectionName} ({len(enrolled_course_ids)} courses)",
            "outputSummary": f"Enrolled in {len(section_ids)} Section Spaces and {community_id}",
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
        degree=user_doc["degree"],
        semester=user_doc["semester"],
        sectionName=user_doc["sectionName"],
        courses=enrolled_course_ids,
        sectionIds=section_ids,
        communityId=community_id,
        onboarded=True,
    )
