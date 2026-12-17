"""Academic identity: cohort (section) naming, catalog cohorts, enrollment.

A cohort is one class group, named ``{degree}-{semester}{sectionCode}``
(for example BSAI-5A). Each course the cohort takes gets its own Section
Space document ``{cohort}-{courseId}`` under the university tenant. This
module is the single place that derives those names, so onboarding and the
Profile academic correction cannot drift apart.

Privacy rule: catalog cohort summaries carry a member *count* only. Member
uids are never exposed to students who have not joined the section.
"""

import re
from dataclasses import dataclass, field
from typing import Any, Optional

from fastapi import HTTPException, status
from firebase_admin import firestore

MAX_COURSES = 40
MAX_SECTION_CODE_LEN = 10
DUET_UNI_ID = "dawood-uet"
# ABDI, 2026-12-18: DUET CS has sections A-D; AI, CY and DS were given
# as "2 sections a,b,c". An existing BSAI section C student proves C
# exists, so AI/CY/DS are seeded A-C. This is DUET-only.
DUET_SECTION_CODES = {
    "BSCS": ("A", "B", "C", "D"),
    "BSAI": ("A", "B", "C"),
    "BSCY": ("A", "B", "C"),
    "BSDS": ("A", "B", "C"),
}


def duet_section_catalog_entries() -> list[dict[str, Any]]:
    """All DUET cohort catalog rows, semesters 1-8, no courses invented."""
    entries = []
    for degree, codes in DUET_SECTION_CODES.items():
        for semester in range(1, 9):
            for code in codes:
                entries.append({
                    "id": cohort_name(degree, semester, code),
                    "uniId": DUET_UNI_ID,
                    "name": cohort_name(degree, semester, code),
                    "degree": degree,
                    "semester": semester,
                    "sectionCode": code,
                    "catalogOnly": True,
                    "active": True,
                })
    return entries


DUET_BSAI_COURSES = {
    1: [
        ("CS-1101", "Programming Fundamentals"),
        ("HS-1003", "Functional English"),
        ("IT-1501", "Introduction to Information and Communication Technologies"),
        ("NS-1001", "Applied Physics"),
        ("NS-1008", "Calculus and Analytical Geometry"),
    ],
    2: [
        ("CS-1102", "Object Oriented Programming"),
        ("CS-1103", "Digital Logic Design"),
        ("HS-1001", "Islamic Studies / Ethics"),
        ("HS-1002", "Pakistan Studies"),
        ("HS-1004", "Communication Skills"),
        ("NS-1009", "Linear Algebra"),
    ],
    3: [
        ("CS-2104", "Database Systems"),
        ("CS-2105", "Data Structures"),
        ("CS-2106", "Information Security"),
        ("HS-2005", "Technical Report Writing"),
        ("NS-2010", "Differential Equations"),
        ("SS-2011", "Organizational Behaviour"),
    ],
    4: [
        ("AI-2201", "Programming for AI"),
        ("CS-2107", "Artificial Intelligence"),
        ("CS-2108", "Computer Networks"),
        ("CS-2109", "Software Engineering"),
        ("IDE-2401", "Discrete Structures"),
        ("SS-2015", "Introduction to Economics"),
    ],
    5: [
        ("AI-3202", "Machine Learning"),
        ("AI-3203", "Artificial Neural Networks & Deep Learning"),
        ("CS-3110", "Computer Organization & Assembly Language"),
        ("NS-3012", "Probability & Statistics"),
        ("SS-3012", "Logical and Critical Thinking"),
        ("SS-3014", "Professional Ethics"),
    ],
}


def duet_bsai_course_catalog_entries() -> list[dict[str, Any]]:
    """Confirmed DUET BSAI courses, semesters 1-5, theory/lab as one course."""
    return [
        {
            "id": code,
            "code": code,
            "title": title,
            "uniId": DUET_UNI_ID,
            "degree": "BSAI",
            "degrees": ["BSAI"],
            "semester": semester,
            "department": "Artificial Intelligence",
            "catalogOnly": True,
            "active": True,
        }
        for semester, rows in DUET_BSAI_COURSES.items()
        for code, title in rows
    ]


def is_duet_bsai_catalog_scope(uni_id: str, degree: str, semester: int) -> bool:
    return uni_id == DUET_UNI_ID and slugify(degree) == "BSAI" and semester in DUET_BSAI_COURSES

def slugify(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", (value or "").strip()).strip("-").upper()


def normalize_section_code(raw: str, degree: str, semester: int) -> str:
    """Reduce what a student typed to the bare section code, e.g. "A".

    Students type the cohort name in several shapes: "A", "5A" (semester
    plus code, as printed on timetables), or the full "BSAI-5A". All three
    must land in the same cohort, so the degree and semester prefixes are
    stripped when they match the chosen degree and semester. Anything else
    is kept as typed (upper-cased, separators removed) so a genuinely
    different code stays different and can be warned about as a near match.
    """
    code = re.sub(r"[^A-Za-z0-9]+", "", (raw or "")).upper()
    degree_flat = re.sub(r"[^A-Za-z0-9]+", "", degree or "").upper()
    if degree_flat and code.startswith(degree_flat) and len(code) > len(degree_flat):
        code = code[len(degree_flat):]
    sem = str(semester)
    if code.startswith(sem) and len(code) > len(sem) and code[len(sem)].isalpha():
        code = code[len(sem):]
    if not code or len(code) > MAX_SECTION_CODE_LEN or not re.fullmatch(r"[A-Z0-9]+", code):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Enter your section code, for example A or B.",
        )
    return code


def cohort_name(degree: str, semester: int, section_code: str) -> str:
    return f"{slugify(degree)}-{semester}{section_code}"


def section_id_for(degree: str, semester: int, section_code: str, course_id: str) -> str:
    return f"{cohort_name(degree, semester, section_code)}-{course_id}"


def _cohort_key_of_section(section_id: str, data: dict[str, Any]) -> Optional[tuple[str, int, str]]:
    """(degree, semester, sectionCode) for a section doc, fields first.

    Legacy section documents may lack the denormalized fields, so fall back
    to parsing the cohort name (or the id minus its course suffix).
    """
    degree = data.get("degree")
    semester = data.get("semester")
    code = data.get("sectionCode")
    if degree and isinstance(semester, int) and code:
        return slugify(str(degree)), semester, str(code).upper()
    name = str(data.get("name") or "")
    if not name:
        course_id = data.get("courseId")
        if course_id and section_id.endswith("-" + str(course_id)):
            name = section_id[: -len(str(course_id)) - 1]
        else:
            name = section_id.rsplit("-", 1)[0] if "-" in section_id else section_id
    match = re.fullmatch(r"(.+)-(\d{1,2})([A-Za-z0-9]+)", name.strip())
    if not match:
        return None
    return slugify(match.group(1)), int(match.group(2)), match.group(3).upper()


def list_cohorts(db: Any, uni_id: str) -> list[dict[str, Any]]:
    """Every cohort in the tenant with member count and course ids.

    Member count is the union across the cohort's course sections, which is
    the number a student cares about before joining. Uids stay server-side.
    """
    sections = (
        db.collection("universities")
        .document(uni_id)
        .collection("sections")
        .limit(1000)
        .stream()
    )
    cohorts: dict[tuple[str, int, str], dict[str, Any]] = {}
    catalog_ref = db.collection("universities").document(uni_id).collection("sectionCatalog")
    try:
        catalog_snaps = list(catalog_ref.limit(1000).stream())
    except Exception:
        catalog_snaps = []
    for snap in catalog_snaps:
        data = snap.to_dict() or {}
        if data.get("active") is False or data.get("archived"):
            continue
        key = _cohort_key_of_section(snap.id, data)
        if key is None:
            continue
        degree, semester, code = key
        cohorts[key] = {
            "degree": degree,
            "semester": semester,
            "sectionCode": code,
            "name": cohort_name(degree, semester, code),
            "_members": set(),
            "courseIds": [],
            "sectionIds": [],
            "catalog": True,
        }
    for snap in sections:
        data = snap.to_dict() or {}
        key = _cohort_key_of_section(snap.id, data)
        if key is None:
            continue
        degree, semester, code = key
        entry = cohorts.setdefault(
            key,
            {
                "degree": degree,
                "semester": semester,
                "sectionCode": code,
                "name": cohort_name(degree, semester, code),
                "_members": set(),
                "courseIds": [],
                "sectionIds": [],
                "catalog": False,
            },
        )
        entry["_members"].update(data.get("members") or [])
        if data.get("courseId") and data["courseId"] not in entry["courseIds"]:
            entry["courseIds"].append(data["courseId"])
        entry["sectionIds"].append(snap.id)
    out = []
    for entry in cohorts.values():
        entry = dict(entry)
        entry["memberCount"] = len(entry.pop("_members"))
        entry["courseIds"].sort()
        entry["sectionIds"].sort()
        out.append(entry)
    out.sort(key=lambda c: (c["degree"], c["semester"], c["sectionCode"]))
    return out


def _edit_distance(a: str, b: str) -> int:
    if abs(len(a) - len(b)) > 2:
        return 3
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def near_matches(
    cohorts: list[dict[str, Any]], degree: str, semester: int, section_code: str
) -> list[dict[str, Any]]:
    """Existing cohorts a typed code could plausibly be a typo of.

    Same degree and semester with a code one edit away (or a prefix of the
    other), plus the same code in a neighbouring semester of the same
    degree, which usually means the semester was picked wrong.
    """
    degree_slug = slugify(degree)
    matches = []
    for cohort in cohorts:
        if cohort["degree"] != degree_slug:
            continue
        if cohort["semester"] == semester and cohort["sectionCode"] == section_code:
            continue  # the exact cohort, not a near match
        code = cohort["sectionCode"]
        close_code = (
            _edit_distance(code, section_code) <= 1
            or code.startswith(section_code)
            or section_code.startswith(code)
        )
        if cohort["semester"] == semester and close_code:
            matches.append(cohort)
        elif code == section_code and abs(cohort["semester"] - semester) == 1:
            matches.append(cohort)
    matches.sort(key=lambda c: (c["semester"] != semester, -c["memberCount"], c["name"]))
    return [
        {
            "degree": c["degree"],
            "semester": c["semester"],
            "sectionCode": c["sectionCode"],
            "name": c["name"],
            "memberCount": c["memberCount"],
        }
        for c in matches[:5]
    ]


@dataclass
class Enrollment:
    degree: str
    semester: int
    section_code: str
    cohort: str
    course_ids: list[str]
    courses: dict[str, dict[str, Any]]  # courseId -> {code, title}
    section_ids: list[str]
    cohort_exists: bool
    member_count: int
    near: list[dict[str, Any]] = field(default_factory=list)
    new_custom_courses: dict[str, dict[str, Any]] = field(default_factory=dict)


def resolve_enrollment(
    db: Any,
    *,
    uni: dict[str, Any],
    uid: str,
    degree: str,
    semester: int,
    section_name: str,
    course_ids: list[str],
    custom_courses: list[Any],
    confirm_new_section: bool,
) -> Enrollment:
    """Validate an academic identity against the tenant catalog.

    Raises 400 for a degree outside the catalog, unknown course ids, or no
    courses at all. Raises 409 with near matches and member counts when the
    cohort does not exist yet and the student has not explicitly confirmed
    creating it, so a typo can never silently isolate a student.
    """
    uni_id = uni["id"]
    uni_ref = db.collection("universities").document(uni_id)

    catalog_degrees = [str(d) for d in (uni.get("degrees") or []) if str(d).strip()]
    chosen_degree = degree.strip()
    if catalog_degrees:
        match = next(
            (d for d in catalog_degrees if slugify(d) == slugify(chosen_degree)), None
        )
        if match is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"{chosen_degree} is not a degree listed for your university. "
                    f"Choose one of: {', '.join(catalog_degrees)}."
                ),
            )
        chosen_degree = match

    section_code = normalize_section_code(section_name, chosen_degree, semester)

    enrolled: list[str] = []
    for cid in course_ids or []:
        clean = str(cid).strip()
        # Course ids become Firestore document ids and section-id suffixes;
        # anything outside a safe slug is rejected, never path-joined.
        if clean and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,59}", clean):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Course ids may only contain letters, numbers, hyphens and underscores.",
            )
        if clean and clean not in enrolled:
            enrolled.append(clean)
    if len(enrolled) + len(custom_courses or []) > MAX_COURSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Choose at most {MAX_COURSES} courses.",
        )

    courses: dict[str, dict[str, Any]] = {}
    unknown: list[str] = []
    for course_id in enrolled:
        snap = uni_ref.collection("courses").document(course_id).get()
        if not snap.exists:
            unknown.append(course_id)
            continue
        data = snap.to_dict() or {}
        courses[course_id] = {
            "code": data.get("code", course_id),
            "title": data.get("title", course_id),
        }
    if unknown:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "These courses are not in your university catalog: "
                + ", ".join(sorted(unknown))
                + ". Pick from the catalog or add them as custom courses."
            ),
        )

    if is_duet_bsai_catalog_scope(uni_id, chosen_degree, semester):
        allowed = {code for code, _ in DUET_BSAI_COURSES[semester]}
        wrong = [cid for cid in enrolled if cid not in allowed]
        if wrong:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Select only listed BSAI semester "
                    f"{semester} courses: " + ", ".join(sorted(wrong)) + "."
                ),
            )
        if custom_courses:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Manual course entry is not available for listed BSAI courses. Select from the catalog.",
            )

    new_custom: dict[str, dict[str, Any]] = {}
    for custom in custom_courses or []:
        course_id = slugify(custom.code)
        if not course_id:
            continue
        if course_id in courses:
            continue  # already enrolled via the catalog
        snap = uni_ref.collection("courses").document(course_id).get()
        if snap.exists:
            # A custom course that matches the catalog joins the catalog
            # course instead of overwriting it or splitting the section.
            data = snap.to_dict() or {}
            courses[course_id] = {
                "code": data.get("code", course_id),
                "title": data.get("title", course_id),
            }
        else:
            courses[course_id] = {
                "code": custom.code.strip().upper(),
                "title": custom.title.strip(),
            }
            new_custom[course_id] = {
                "id": course_id,
                "code": custom.code.strip().upper(),
                "title": custom.title.strip(),
                "department": custom.department.strip(),
                "creditHours": custom.creditHours,
                "semester": semester,
                "uniId": uni_id,
                "addedBy": uid,
            }
        if course_id not in enrolled:
            enrolled.append(course_id)

    if not enrolled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Select at least one course or add a custom course.",
        )
    if len(enrolled) > MAX_COURSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Choose at most {MAX_COURSES} courses.",
        )

    cohorts = list_cohorts(db, uni_id)
    exact = next(
        (
            c
            for c in cohorts
            if c["degree"] == slugify(chosen_degree)
            and c["semester"] == semester
            and c["sectionCode"] == section_code
        ),
        None,
    )
    near = near_matches(cohorts, chosen_degree, semester, section_code)
    cohort = cohort_name(chosen_degree, semester, section_code)
    if uni_id == DUET_UNI_ID:
        catalog_here = [
            c for c in cohorts
            if c.get("catalog")
            and c["degree"] == slugify(chosen_degree)
            and c["semester"] == semester
        ]
        legacy_member = False
        if exact is not None and not exact.get("catalog"):
            # Preserve an existing DUET student's legacy cohort (for
            # example BSCY-5A-3) when they edit courses in Profile.
            for section_id in exact.get("sectionIds") or []:
                snap = uni_ref.collection("sections").document(section_id).get()
                if snap.exists and uid in ((snap.to_dict() or {}).get("members") or []):
                    legacy_member = True
                    break
        if not legacy_member and not (
            exact is not None and exact.get("catalog")
        ):
            available = ", ".join(c["name"] for c in catalog_here) or "none listed yet"
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "code": "section_not_in_catalog",
                    "message": (
                        f"{cohort} is not a listed Dawood UET section. "
                        f"Select one of: {available}."
                    ),
                    "availableSections": [c["name"] for c in catalog_here],
                },
            )
    if exact is None and not confirm_new_section:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "new_section_confirmation_required",
                "message": (
                    f"No section {cohort} exists yet at your university. "
                    "Check the similar sections below, or confirm that you "
                    "want to create this new section."
                ),
                "cohort": {
                    "degree": slugify(chosen_degree),
                    "semester": semester,
                    "sectionCode": section_code,
                    "name": cohort,
                    "memberCount": 0,
                },
                "nearMatches": near,
            },
        )

    return Enrollment(
        degree=chosen_degree,
        semester=semester,
        section_code=section_code,
        cohort=cohort,
        course_ids=enrolled,
        courses=courses,
        section_ids=[
            section_id_for(chosen_degree, semester, section_code, cid) for cid in enrolled
        ],
        cohort_exists=exact is not None,
        member_count=exact["memberCount"] if exact else 0,
        near=near,
        new_custom_courses=new_custom,
    )


def queue_join_sections(
    batch: Any, db: Any, *, uni_id: str, uid: str, enrollment: Enrollment
) -> None:
    """Queue custom-course creation and section membership in one batch.

    Section docs are merge-set with ArrayUnion, so joining an existing
    section preserves its CR and members, and creating a new one starts it
    with this student. Nothing here overwrites another student's data.
    """
    uni_ref = db.collection("universities").document(uni_id)
    for course_id, doc in enrollment.new_custom_courses.items():
        batch.set(uni_ref.collection("courses").document(course_id), doc, merge=True)
    for course_id, section_id in zip(enrollment.course_ids, enrollment.section_ids):
        course = enrollment.courses[course_id]
        ref = uni_ref.collection("sections").document(section_id)
        if ref.get().exists:
            batch.update(ref, {"members": firestore.ArrayUnion([uid])})
        else:
            batch.set(
                ref,
                {
                    "id": section_id,
                    "uniId": uni_id,
                    "name": enrollment.cohort,
                    "sectionCode": enrollment.section_code,
                    "degree": enrollment.degree,
                    "semester": enrollment.semester,
                    "courseId": course_id,
                    "courseCode": course["code"],
                    "courseTitle": course["title"],
                    "crUid": None,
                    "members": [uid],
                },
            )


def queue_leave_sections(
    batch: Any, db: Any, *, uni_id: str, uid: str, section_ids: list[str]
) -> list[str]:
    """Queue membership removal; returns sections where the student was CR.

    A departing CR is cleared from ``crUid`` in the same batch so the
    section is never led by a non-member.
    """
    uni_ref = db.collection("universities").document(uni_id)
    cr_left: list[str] = []
    for section_id in section_ids:
        ref = uni_ref.collection("sections").document(section_id)
        snap = ref.get()
        if not snap.exists:
            continue
        data = snap.to_dict() or {}
        updates: dict[str, Any] = {"members": firestore.ArrayRemove([uid])}
        if data.get("crUid") == uid:
            updates["crUid"] = None
            cr_left.append(section_id)
        batch.update(ref, updates)
    return cr_left


def apply_enrollment_change(
    db: Any,
    *,
    uni_id: str,
    uid: str,
    enrollment: Enrollment,
    leave_ids: Optional[list[str]] = None,
    extra_writes: Any = None,
) -> list[str]:
    """Join/leave sections and create custom courses in ONE transaction.

    The batch version read section existence outside the batch, so two
    students creating the same new section concurrently could overwrite
    each other's roster (and CR), and a custom course created in the
    race window could be overwritten by student-supplied fields. Here
    every read happens inside the transaction before any write, custom
    courses are created only when still absent, and joining an existing
    section is a roster union that preserves its CR. ``extra_writes``
    is called with the transaction for the caller's profile/community
    writes so the whole enrollment lands or none of it does.
    Returns section ids where the student was CR and left.
    """
    from app.services.firestore_txn import run_transaction

    uni_ref = db.collection("universities").document(uni_id)
    leave_ids = list(leave_ids or [])

    def _txn(txn: Any) -> list[str]:
        leave_snaps = {
            sid: txn.get(uni_ref.collection("sections").document(sid))
            for sid in leave_ids
        }
        course_snaps = {
            cid: txn.get(uni_ref.collection("courses").document(cid))
            for cid in enrollment.new_custom_courses
        }
        join_snaps = {
            sid: txn.get(uni_ref.collection("sections").document(sid))
            for sid in enrollment.section_ids
        }
        cr_left: list[str] = []
        for section_id, snap in leave_snaps.items():
            if not snap.exists:
                continue
            data = snap.to_dict() or {}
            updates: dict[str, Any] = {"members": firestore.ArrayRemove([uid])}
            if data.get("crUid") == uid:
                updates["crUid"] = None
                cr_left.append(section_id)
            txn.update(uni_ref.collection("sections").document(section_id), updates)
        for course_id, doc in enrollment.new_custom_courses.items():
            if not course_snaps[course_id].exists:
                txn.set(uni_ref.collection("courses").document(course_id), doc)
        for course_id, section_id in zip(enrollment.course_ids, enrollment.section_ids):
            ref = uni_ref.collection("sections").document(section_id)
            if join_snaps[section_id].exists:
                txn.update(ref, {"members": firestore.ArrayUnion([uid])})
            else:
                course = enrollment.courses[course_id]
                txn.set(
                    ref,
                    {
                        "id": section_id,
                        "uniId": uni_id,
                        "name": enrollment.cohort,
                        "sectionCode": enrollment.section_code,
                        "degree": enrollment.degree,
                        "semester": enrollment.semester,
                        "courseId": course_id,
                        "courseCode": course["code"],
                        "courseTitle": course["title"],
                        "crUid": None,
                        "members": [uid],
                    },
                )
        if extra_writes is not None:
            extra_writes(txn)
        return cr_left

    return run_transaction(db, _txn)
