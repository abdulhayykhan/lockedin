"""Seed all 13 Karachi v1.0 universities and full demo catalogs for 2 universities."""

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.auth import get_db  # noqa: E402

DEMO_CATALOG = {
    "fast-nuces": {
        "courses": [
            {"id": "CS2001", "code": "CS2001", "title": "Data Structures", "department": "Computer Science", "creditHours": 3, "semester": 3},
            {"id": "CS2005", "code": "CS2005", "title": "Database Systems", "department": "Computer Science", "creditHours": 3, "semester": 3},
            {"id": "CS2009", "code": "CS2009", "title": "Design & Analysis of Algorithms", "department": "Computer Science", "creditHours": 3, "semester": 4},
            {"id": "CS3001", "code": "CS3001", "title": "Computer Networks", "department": "Computer Science", "creditHours": 3, "semester": 5},
            {"id": "AI2002", "code": "AI2002", "title": "Artificial Intelligence", "department": "Artificial Intelligence", "creditHours": 3, "semester": 4},
            {"id": "SE1001", "code": "SE1001", "title": "Introduction to Software Engineering", "department": "Software Engineering", "creditHours": 3, "semester": 2},
        ],
        "sections": [
            {"id": "BSCS-3A-CS2001", "name": "BCS-3A", "degree": "BSCS", "semester": 3, "courseId": "CS2001", "courseCode": "CS2001", "courseTitle": "Data Structures"},
            {"id": "BSCS-3A-CS2005", "name": "BCS-3A", "degree": "BSCS", "semester": 3, "courseId": "CS2005", "courseCode": "CS2005", "courseTitle": "Database Systems"},
            {"id": "BSCS-3B-CS2001", "name": "BCS-3B", "degree": "BSCS", "semester": 3, "courseId": "CS2001", "courseCode": "CS2001", "courseTitle": "Data Structures"},
            {"id": "BSAI-4A-AI2002", "name": "BAI-4A", "degree": "BSAI", "semester": 4, "courseId": "AI2002", "courseCode": "AI2002", "courseTitle": "Artificial Intelligence"},
        ],
    },
    "ned-uet": {
        "courses": [
            {"id": "CS214", "code": "CS-214", "title": "Data Structures & Algorithms", "department": "Computer Science & Information Technology", "creditHours": 3, "semester": 3},
            {"id": "CS218", "code": "CS-218", "title": "Database Management Systems", "department": "Computer Science & Information Technology", "creditHours": 3, "semester": 3},
            {"id": "SE205", "code": "SE-205", "title": "Software Design & Architecture", "department": "Software Engineering", "creditHours": 3, "semester": 4},
            {"id": "CS312", "code": "CS-312", "title": "Operating Systems", "department": "Computer Science & Information Technology", "creditHours": 3, "semester": 5},
            {"id": "CIS304", "code": "CIS-304", "title": "Machine Learning Fundamentals", "department": "Computer & Information Systems", "creditHours": 3, "semester": 6},
        ],
        "sections": [
            {"id": "BSCS-3A-CS214", "name": "CS-3A", "degree": "BSCS", "semester": 3, "courseId": "CS214", "courseCode": "CS-214", "courseTitle": "Data Structures & Algorithms"},
            {"id": "BSCS-3A-CS218", "name": "CS-3A", "degree": "BSCS", "semester": 3, "courseId": "CS218", "courseCode": "CS-218", "courseTitle": "Database Management Systems"},
            {"id": "BE-SE-4A-SE205", "name": "SE-4A", "degree": "BE-SE", "semester": 4, "courseId": "SE205", "courseCode": "SE-205", "courseTitle": "Software Design & Architecture"},
        ],
    },
}


def seed_tenants() -> dict[str, int]:
    """Seed universities, university communities, and full demo catalogs into Firestore."""
    db = get_db()
    uni_path = Path(__file__).resolve().parent / "universities.json"
    universities = json.loads(uni_path.read_text(encoding="utf-8"))

    uni_count = 0
    course_count = 0
    section_count = 0

    for uni in universities:
        uni_id = uni["id"]
        uni_ref = db.collection("universities").document(uni_id)
        uni_ref.set(
            {
                "uniId": uni_id,
                "name": uni["name"],
                "shortName": uni["shortName"],
                "domains": uni["domains"],
                "departments": uni["departments"],
                "degrees": uni["degrees"],
                "minAttendancePct": uni.get("minAttendancePct", 75),
                "demoSeeded": uni.get("demoSeeded", False),
            },
            merge=True,
        )
        uni_count += 1

        # Create/ensure university community document
        db.collection("communities").document(f"uni-{uni_id}").set(
            {
                "uniId": uni_id,
                "type": "university",
                "name": f"{uni['shortName']} Community",
                "description": f"Official campus community for {uni['name']}",
            },
            merge=True,
        )

        catalog = DEMO_CATALOG.get(uni_id)
        if not catalog:
            continue

        for course in catalog["courses"]:
            uni_ref.collection("courses").document(course["id"]).set(
                {**course, "uniId": uni_id},
                merge=True,
            )
            course_count += 1

        for section in catalog["sections"]:
            sec_ref = uni_ref.collection("sections").document(section["id"])
            existing = sec_ref.get()
            payload = {
                **section,
                "uniId": uni_id,
            }
            if not existing.exists:
                payload["members"] = []
                payload["crUid"] = None
            sec_ref.set(payload, merge=True)
            section_count += 1

    return {
        "universities": uni_count,
        "courses": course_count,
        "sections": section_count,
    }


if __name__ == "__main__":
    counts = seed_tenants()
    print("SEED_TENANTS_OK:", json.dumps(counts))
