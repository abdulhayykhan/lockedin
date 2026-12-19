"""Shared fixtures: FastAPI app with fake Firestore, fake Storage, fake auth and stubbed agents."""

import os
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Never use a real key or credentials in tests.
os.environ["GOOGLE_API_KEY"] = ""
os.environ.setdefault("FIREBASE_PROJECT_ID", "lockedin-test")
# Existing tests make many stubbed LLM calls as the same user; keep the
# production rate limit out of their way. Rate-limit tests lower it explicitly.
os.environ.setdefault("LLM_RATE_LIMIT_REQUESTS", "100000")

from fastapi import Header, HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.auth import CurrentUser, get_current_user, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.agents.moderation import ModerationResult  # noqa: E402
from app.models.tracker import (  # noqa: E402
    DeadlineExtractResult,
    ExtractedDeadline,
    PlannerResult,
    ReminderItem,
    ReminderResult,
    StudyTask,
)
from app.models.vault import (  # noqa: E402
    Flashcard,
    LectureDigestResult,
    OrganizerResult,
    OutlineParserResult,
)
from tests.fakes import FakeFirestore, FakeStorage  # noqa: E402

UNI = "fast-nuces"


def seed_basic(db: FakeFirestore) -> None:
    """Two universities, a small catalog, and three onboarded students."""
    db.collection("universities").document(UNI).set(
        {"name": "FAST NUCES (Karachi)", "shortName": "FAST NUCES", "domains": ["nu.edu.pk"], "degrees": ["BSCS"], "pilotStatus": "live"}
    )
    db.collection("universities").document("ned-uet").set(
        {"name": "NED UET", "shortName": "NED UET", "domains": ["neduet.edu.pk"], "degrees": ["BSCS"], "pilotStatus": "live"}
    )
    courses = db.collection("universities").document(UNI).collection("courses")
    courses.document("CS2001").set({"code": "CS2001", "title": "Data Structures", "uniId": UNI})
    courses.document("CS2005").set({"code": "CS2005", "title": "Database Systems", "uniId": UNI})
    for uid, email, uni, course_ids in (
        ("alice", "alice@nu.edu.pk", UNI, ["CS2001", "CS2005"]),
        ("bob", "bob@nu.edu.pk", UNI, ["CS2001"]),
        ("carol", "carol@neduet.edu.pk", "ned-uet", []),
    ):
        db.collection("users").document(uid).set(
            {
                "uid": uid,
                "email": email,
                "uniId": uni,
                "role": "student",
                "semester": 3,
                "courses": course_ids,
                "onboarded": True,
            }
        )


class Stubs:
    """Configurable canned outputs for the agents and embeddings."""

    def __init__(self):
        self.organizer = OrganizerResult(
            courseId="CS2001", week=5, title="Lecture 9 - AVL Trees",
            tags=["avl", "trees"], category="lecture", confidence=0.9, reason="Mentions AVL",
        )
        self.organizer_error: Exception | None = None
        self.digest = LectureDigestResult(
            summary="AVL trees keep height balanced.",
            keyPoints=["Balance factor", "Rotations"],
            flashcards=[Flashcard(question="What is an AVL tree?", answer="A self-balancing BST.")],
        )
        self.outline = OutlineParserResult.model_validate(
            {
                "courseTitle": "Data Structures",
                "weeklyTopics": [{"week": 1, "topic": "Arrays"}],
                "gradingWeights": [{"component": "Final", "weightPct": 40}],
                "assessments": [{"title": "Midterm", "type": "midterm", "date": "2026-10-20"}],
            }
        )
        self.embed_error: Exception | None = None
        self.moderation = ModerationResult(decision="allow", reason="Safe academic content.")
        self.calls: list[str] = []


@pytest.fixture(autouse=True)
def _clear_auth_cache():
    from app import auth as _auth

    _auth._AUTH_CACHE.clear()
    from app import main as _main
    from app.routers import admin as _admin, bootstrap as _bootstrap
    from app.services import admin_dashboard, finals_prep, user_flow, waitlist

    def clear_caches():
        _main.clear_quota_breaker()
        _admin._ADMIN_READ_CACHE.clear()
        _bootstrap._BOOT_CACHE.clear()
        admin_dashboard.clear_load_cache()
        finals_prep._pack_cache.clear()
        finals_prep._material_cache.clear()
        user_flow._ACCESSIBLE_CACHE.clear()
        user_flow._ACTIVATION_CACHE.clear()
        waitlist.clear_university_cache()

    clear_caches()
    yield
    _auth._AUTH_CACHE.clear()
    clear_caches()


@pytest.fixture
def db() -> FakeFirestore:
    fake = FakeFirestore()
    seed_basic(fake)
    return fake


@pytest.fixture
def fake_storage(monkeypatch) -> FakeStorage:
    fake = FakeStorage()
    from app.services import storage

    monkeypatch.setattr(storage, "read_bytes", fake.read_bytes)
    monkeypatch.setattr(storage, "delete_blob", fake.delete_blob)
    monkeypatch.setattr(storage, "create_signed_upload_url", fake.create_signed_upload_url)
    monkeypatch.setattr(storage, "create_signed_download_url", fake.create_signed_download_url)
    return fake


@pytest.fixture
def stubs(monkeypatch) -> Stubs:
    s = Stubs()
    from app.agents import lecture_digest, moderation, organizer, outline_parser
    from app.services import embeddings

    async def fake_organizer(parts, courses, hint_course_id, hint_week, item_meta, user_id):
        s.calls.append("organizer")
        if s.organizer_error:
            raise s.organizer_error
        result = s.organizer.model_copy()
        if result.courseId not in {c["id"] for c in courses}:
            result.courseId = None
        return result

    async def fake_digest(parts, title, user_id):
        s.calls.append("lecture_digest")
        return s.digest

    async def fake_outline(parts, title, user_id):
        s.calls.append("outline_parser")
        return s.outline

    async def fake_embed(texts, task_type="RETRIEVAL_DOCUMENT"):
        s.calls.append("embed")
        if s.embed_error:
            raise s.embed_error
        return [[0.1, 0.2, 0.3] for _ in texts]

    async def fake_moderation(text, *, context, user_id, media_parts=None):
        s.calls.append("moderation")
        s.moderation_media = media_parts
        return s.moderation

    monkeypatch.setattr(organizer, "run", fake_organizer)
    monkeypatch.setattr(lecture_digest, "run", fake_digest)
    monkeypatch.setattr(outline_parser, "run", fake_outline)
    monkeypatch.setattr(embeddings, "embed_texts", fake_embed)
    monkeypatch.setattr(moderation, "run", fake_moderation)
    return s


@pytest.fixture
def client(db, fake_storage, stubs):
    """TestClient where `Authorization: Bearer <uid>` signs in as that seeded user."""

    def fake_user(authorization: str | None = Header(default=None)) -> CurrentUser:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Missing token")
        uid = authorization.removeprefix("Bearer ").strip()
        data = db.collection("users").document(uid).get().to_dict() or {}
        import time

        return CurrentUser(
            uid=uid,
            email=data.get("email", f"{uid}@nu.edu.pk"),
            role=data.get("role", "student"),
            uni_id=data.get("uniId"),
            # A real Firebase token always carries auth_time; tests that
            # need a stale sign-in override it explicitly.
            auth_time=int(data.get("authTime") or time.time()),
        )

    from app.rate_limit import reset_rate_limits

    reset_rate_limits()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = fake_user
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()


def auth(uid: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {uid}"}


@pytest.fixture
def tracker_setup(db, monkeypatch):
    """Seed a section with CR (alice) and classmates (bob, dave, erin) + stub tracker agents."""
    db.collection("users").document("alice").update(
        {"role": "cr", "sectionIds": ["BSCS-3A-CS2001"]}
    )
    db.collection("users").document("bob").update(
        {"role": "student", "sectionIds": ["BSCS-3A-CS2001"]}
    )
    for uid in ("dave", "erin"):
        db.collection("users").document(uid).set(
            {
                "uid": uid,
                "email": f"{uid}@nu.edu.pk",
                "uniId": UNI,
                "role": "student",
                "semester": 3,
                "courses": ["CS2001"],
                "sectionIds": ["BSCS-3A-CS2001"],
                "onboarded": True,
            }
        )
    db.collection("universities").document(UNI).collection("sections").document(
        "BSCS-3A-CS2001"
    ).set(
        {
            "id": "BSCS-3A-CS2001",
            "uniId": UNI,
            "courseId": "CS2001",
            "crUid": "alice",
            "members": ["alice", "bob", "dave", "erin"],
        }
    )

    from app.agents import deadline_tracker, planner, reminder

    calls = []

    async def fake_extract(parts, courses, today_iso, user_id):
        calls.append("deadline_tracker")
        return DeadlineExtractResult(
            deadlines=[
                ExtractedDeadline(
                    title="Quiz 2: AVL & Heaps",
                    type="quiz",
                    courseCode="CS2001",
                    courseId="CS2001",
                    dueAt="2026-12-11T10:00:00",
                    topics=["AVL Trees", "Heaps"],
                )
            ]
        )

    async def fake_planner(deadlines, courses, weak_topics, today_iso, user_id):
        calls.append("planner")
        return PlannerResult(
            summary=f"Plan covering {len(deadlines)} deadline(s)",
            tasks=[
                StudyTask(
                    id="task-1",
                    date=today_iso,
                    title="Revise AVL rotations",
                    courseId="CS2001",
                    durationMins=60,
                    priority="high",
                    done=False,
                )
            ],
        )

    async def fake_reminder(deadlines, tasks, today_iso, user_id):
        calls.append("reminder")
        return ReminderResult(
            reminders=[
                ReminderItem(
                    title="Upcoming Quiz 2",
                    body="CS2001 Quiz 2 is coming up on 2026-12-11.",
                    urgency="high",
                )
            ]
        )

    monkeypatch.setattr(deadline_tracker, "run", fake_extract)
    monkeypatch.setattr(planner, "run", fake_planner)
    monkeypatch.setattr(reminder, "run", fake_reminder)
    return calls
