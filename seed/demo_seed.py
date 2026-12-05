"""Seed demo data for Phase 8: 2 universities, 3 students, sample files, past papers, and study room."""

import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
for p in (str(ROOT_DIR), str(BACKEND_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from firebase_admin import auth as fb_auth  # noqa: E402
from firebase_admin import firestore  # noqa: E402

from app.auth import get_db, init_firebase  # noqa: E402
from seed.seed_tenants import seed_tenants  # noqa: E402

DEMO_STUDENTS = [
    {
        "uid": "demo-student-a-cr",
        "email": "hamza.cr@nu.edu.pk",
        "name": "Hamza Tariq (CR)",
        "uniId": "fast-nuces",
        "uniName": "FAST NUCES (Karachi)",
        "role": "cr",
        "degree": "BSCS",
        "semester": 3,
        "sectionName": "A",
        "courses": ["CS2001", "CS2005"],
        "sectionIds": ["BSCS-3A-CS2001", "BSCS-3A-CS2005"],
        "skills": ["Python", "FastAPI", "Graphs", "SQL"],
        "interests": ["Backend", "AI Agents", "Algorithms"],
        "weakTopics": ["Dynamic Programming"],
        "goals": "Keep BCS-3A deadlines synced and build Graph Visualizer project",
    },
    {
        "uid": "demo-student-b",
        "email": "ayesha.student@nu.edu.pk",
        "name": "Ayesha Siddiqui",
        "uniId": "fast-nuces",
        "uniName": "FAST NUCES (Karachi)",
        "role": "student",
        "degree": "BSCS",
        "semester": 3,
        "sectionName": "A",
        "courses": ["CS2001", "CS2005"],
        "sectionIds": ["BSCS-3A-CS2001", "BSCS-3A-CS2005"],
        "skills": ["JavaScript", "HTML/CSS", "Data Structures"],
        "interests": ["Frontend", "DSA", "UI/UX"],
        "weakTopics": ["AVL Trees", "Dijkstra"],
        "goals": "Ace CS2001 midterm and find study buddies for DSA",
    },
    {
        "uid": "demo-student-c-ned",
        "email": "sana.ned@neduet.edu.pk",
        "name": "Sana Farooq",
        "uniId": "ned-uet",
        "uniName": "NED University of Engineering & Technology",
        "role": "student",
        "degree": "BSCS",
        "semester": 3,
        "sectionName": "A",
        "courses": ["CS214", "CS218"],
        "sectionIds": ["BSCS-3A-CS214", "BSCS-3A-CS218"],
        "skills": ["Python", "C++", "Algorithms"],
        "interests": ["DSA", "Competitive Programming", "AI"],
        "weakTopics": ["AVL Trees", "Graph Theory"],
        "goals": "Practice DSA and prepare for ICPC with Karachi peers",
    },
]


class DemoSeedError(RuntimeError):
    """Raised when seeding would be unsafe (missing password or a real account in the way)."""


def demo_password() -> str:
    """Demo password from DEMO_USER_PASSWORD; never a default committed to the repo."""
    password = os.environ.get("DEMO_USER_PASSWORD", "")
    if len(password) < 12:
        raise DemoSeedError(
            "Set DEMO_USER_PASSWORD (at least 12 characters) before seeding demo accounts."
        )
    return password


def _ensure_auth_user(uid: str, email: str, display_name: str, password: str) -> None:
    """Create or update a demo Auth user. Never deletes or takes over another account."""
    try:
        fb_auth.get_user(uid)
        fb_auth.update_user(uid, email=email, display_name=display_name, password=password, email_verified=True)
        return
    except fb_auth.UserNotFoundError:
        pass
    try:
        existing = fb_auth.get_user_by_email(email)
    except fb_auth.UserNotFoundError:
        existing = None
    if existing is not None:
        raise DemoSeedError(
            f"{email} already belongs to another account ({existing.uid}); "
            "refusing to delete it. Change the demo email instead."
        )
    fb_auth.create_user(
        uid=uid,
        email=email,
        display_name=display_name,
        password=password,
        email_verified=True,
    )


def seed_demo() -> dict[str, int]:
    init_firebase()
    db = get_db()
    tenant_counts = seed_tenants()
    demo_pw = demo_password()
    now = datetime.now(timezone.utc).isoformat()

    for s in DEMO_STUDENTS:
        _ensure_auth_user(s["uid"], s["email"], s["name"], demo_pw)
        db.collection("users").document(s["uid"]).set(
            {
                **s,
                "communityId": f"uni-{s['uniId']}",
                "privacy": {
                    "profileVisibility": "public",
                    "allowMessages": "verified",
                    "showActivity": True,
                },
                "onboarded": True,
                "createdAt": now,
                "updatedAt": now,
            },
            merge=True,
        )
        for sec_id in s["sectionIds"]:
            sec_ref = (
                db.collection("universities")
                .document(s["uniId"])
                .collection("sections")
                .document(sec_id)
            )
            updates = {"members": firestore.ArrayUnion([s["uid"]])}
            if s["role"] == "cr":
                updates["crUid"] = s["uid"]
            sec_ref.set(updates, merge=True)

        db.collection("communities").document(f"uni-{s['uniId']}").set(
            {"members": firestore.ArrayUnion([s["uid"]])},
            merge=True,
        )

    # Seed sample past paper & shared section notes for FAST CS2001
    sample_items = [
        {
            "id": "demo-pastpaper-cs2001-2025",
            "uid": "demo-student-a-cr",
            "uniId": "fast-nuces",
            "sectionId": "BSCS-3A-CS2001",
            "kind": "note",
            "semester": 3,
            "courseId": "CS2001",
            "courseCode": "CS2001",
            "courseTitle": "Data Structures",
            "week": 6,
            "title": "CS2001 Fall 2025 Midterm Past Paper",
            "category": "past_paper",
            "tags": ["past-paper", "avl", "dijkstra"],
            "text": "Q1: Insert keys 10, 20, 30, 25 into an AVL tree and show LL/RL rotations. Q2: Trace Dijkstra shortest path from source A.",
            "summary": "Fall 2025 midterm covering AVL tree rotations (LL, RR, LR, RL) and Dijkstra shortest path tracing.",
            "keyPoints": [
                "Balance factor = height(left) - height(right) in {-1, 0, 1}",
                "LR rotation = Left rotation on left child, then Right rotation on root",
                "Dijkstra uses a min-priority queue for non-negative edge weights",
            ],
            "flashcards": [
                {"question": "When is an RL rotation needed in an AVL tree?", "answer": "When balance factor is -2 and right child has balance factor +1."}
            ],
            "visibility": "section",
            "status": "ready",
            "filedBy": "user",
            "chunkCount": 1,
            "createdAt": now,
            "updatedAt": now,
        },
        {
            "id": "demo-notes-cs2001-w5",
            "uid": "demo-student-a-cr",
            "uniId": "fast-nuces",
            "sectionId": "BSCS-3A-CS2001",
            "kind": "note",
            "semester": 3,
            "courseId": "CS2001",
            "courseCode": "CS2001",
            "courseTitle": "Data Structures",
            "week": 5,
            "title": "Week 5: AVL Trees & Height Balance",
            "category": "notes",
            "tags": ["avl", "trees", "week-5"],
            "text": "An AVL tree is a self-balancing binary search tree where the heights of the two child subtrees of any node differ by at most one. Rebalancing uses four rotations: LL, RR, LR, and RL.",
            "summary": "Lecture notes on AVL trees, balance factor invariants, and the four tree rotations.",
            "keyPoints": [
                "Search, insert, and delete run in O(log n) worst-case time.",
                "Four rotation cases: LL, RR, LR, RL.",
            ],
            "flashcards": [
                {"question": "What is the worst-case lookup time in an AVL tree?", "answer": "O(log n)"}
            ],
            "visibility": "section",
            "status": "ready",
            "filedBy": "user",
            "chunkCount": 1,
            "createdAt": now,
            "updatedAt": now,
        },
    ]
    for item in sample_items:
        db.collection("vaultItems").document(item["id"]).set(item, merge=True)
        db.collection("chunks").document(f"{item['id']}_0000").set(
            {
                "uid": item["uid"],
                "uniId": item["uniId"],
                "itemId": item["id"],
                "courseId": item["courseId"],
                "week": item["week"],
                "semester": item["semester"],
                "visibility": item["visibility"],
                "index": 0,
                "text": item["text"],
                "createdAt": now,
            },
            merge=True,
        )

    # Seed cross-university study room
    db.collection("rooms").document("demo-dsa-prep").set(
        {
            "id": "demo-dsa-prep",
            "name": "Karachi DSA Prep Room",
            "topic": "AVL Trees & Shortest Paths",
            "description": "Cross-university study room for FAST, NED, IBA, and SZABIST students.",
            "createdBy": "demo-student-a-cr",
            "uniId": "fast-nuces",
            "members": ["demo-student-a-cr", "demo-student-c-ned"],
            "createdAt": now,
        },
        merge=True,
    )

    return {**tenant_counts, "students": len(DEMO_STUDENTS), "sampleItems": len(sample_items)}


if __name__ == "__main__":
    print("DEMO_SEED_OK:", seed_demo())
