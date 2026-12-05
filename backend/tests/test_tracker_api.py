"""Tests for Phase 3 Smart Tracker: extraction, Section Sync, Planner, Reminder, and jobs."""

import pytest

from app.models.tracker import (
    DeadlineExtractResult,
    ExtractedDeadline,
    PlannerResult,
    ReminderItem,
    ReminderResult,
    StudyTask,
)
from tests.conftest import UNI, auth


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


def test_extract_from_text_and_screenshot(client, fake_storage, tracker_setup):
    r1 = client.post(
        "/api/tracker/extract",
        headers=auth("alice"),
        json={"text": "CS2001 Quiz 2 on Dec 11 at 10am"},
    )
    assert r1.status_code == 200
    assert r1.json()["deadlines"][0]["courseId"] == "CS2001"

    path = f"tenants/{UNI}/users/alice/vault/wa_shot.png"
    fake_storage.blobs[path] = b"\x89PNG\r\n\x1a\n"
    r2 = client.post(
        "/api/tracker/extract",
        headers=auth("alice"),
        json={"storagePath": path, "mimeType": "image/png"},
    )
    assert r2.status_code == 200
    assert "deadline_tracker" in tracker_setup


def test_cr_publish_syncs_section_plans_and_reminders(client, db, tracker_setup):
    r_pub = client.post(
        "/api/sections/BSCS-3A-CS2001/deadlines/publish",
        headers=auth("alice"),
        json={
            "deadlines": [
                {
                    "title": "Quiz 2: AVL & Heaps",
                    "type": "quiz",
                    "courseId": "CS2001",
                    "dueAt": "2026-12-11T10:00:00",
                    "topics": ["AVL"],
                }
            ]
        },
    )
    assert r_pub.status_code == 200
    assert r_pub.json()["membersSynced"] == 4
    assert r_pub.json()["deadlines"][0]["status"] == "confirmed"

    # Student B sees the deadline, updated plan, and reminder
    r_dl = client.get("/api/tracker/deadlines", headers=auth("bob"))
    assert len(r_dl.json()["deadlines"]) == 1

    r_plan = client.get("/api/tracker/plan", headers=auth("bob"))
    assert len(r_plan.json()["plan"]["tasks"]) == 1

    r_notifs = client.get("/api/tracker/notifications", headers=auth("bob"))
    assert len(r_notifs.json()["notifications"]) >= 1

    # Student B cannot publish directly as CR
    r_forbidden = client.post(
        "/api/sections/BSCS-3A-CS2001/deadlines/publish",
        headers=auth("bob"),
        json={
            "deadlines": [
                {"title": "Fake", "type": "quiz", "courseId": "CS2001", "dueAt": "2026-12-12"}
            ]
        },
    )
    assert r_forbidden.status_code == 403


def test_student_three_confirmations_and_conflict_resolution(client, tracker_setup):
    # Bob proposes unconfirmed deadline
    r_prop = client.post(
        "/api/sections/BSCS-3A-CS2001/deadlines/propose",
        headers=auth("bob"),
        json={
            "deadlines": [
                {"title": "Assignment 3", "type": "assignment", "courseId": "CS2001", "dueAt": "2026-12-15"}
            ]
        },
    )
    assert r_prop.status_code == 200
    dl_id = r_prop.json()["deadlines"][0]["id"]
    assert r_prop.json()["deadlines"][0]["status"] == "unconfirmed"

    # Dave confirms -> still unconfirmed (2 confirmations)
    r_c2 = client.post(f"/api/deadlines/{dl_id}/confirm", headers=auth("dave"))
    assert r_c2.status_code == 200
    assert r_c2.json()["deadline"]["status"] == "unconfirmed"

    # Erin confirms -> reaches 3 confirmations -> promoted to confirmed!
    r_c3 = client.post(f"/api/deadlines/{dl_id}/confirm", headers=auth("erin"))
    assert r_c3.status_code == 200
    assert r_c3.json()["deadline"]["status"] == "confirmed"

    # Conflicting date proposed by Dave -> flagged as conflict
    r_conf = client.post(
        "/api/sections/BSCS-3A-CS2001/deadlines/propose",
        headers=auth("dave"),
        json={
            "deadlines": [
                {"title": "Assignment 3", "type": "assignment", "courseId": "CS2001", "dueAt": "2026-12-18"}
            ]
        },
    )
    assert r_conf.status_code == 200
    assert len(r_conf.json()["conflicts"]) == 1
    conf_id = r_conf.json()["conflicts"][0]["id"]

    # CR resolves conflict
    r_res = client.post(
        f"/api/deadlines/{conf_id}/resolve",
        headers=auth("alice"),
        json={"chosenDueAt": "2026-12-16"},
    )
    assert r_res.status_code == 200
    assert r_res.json()["deadline"]["status"] == "confirmed"


def test_task_toggle_and_scheduler_secret(client, tracker_setup):
    client.post("/api/tracker/plan/rebuild", headers=auth("bob"))
    r_tog = client.patch(
        "/api/tracker/plan/tasks/task-1",
        headers=auth("bob"),
        json={"done": True},
    )
    assert r_tog.status_code == 200
    assert r_tog.json()["plan"]["tasks"][0]["done"] is True

    # Scheduler rejects bad secret
    r_bad = client.post("/api/jobs/planner", headers={"X-Scheduler-Secret": "wrong"})
    assert r_bad.status_code == 403

    r_job = client.post("/api/jobs/reminder", headers={"X-Scheduler-Secret": "dev-scheduler-secret"})
    assert r_job.status_code == 200
    assert r_job.json()["processedUsers"] >= 2
