"""Temporary finals pause: blank automatic sections, never remove."""

from datetime import datetime, timezone
from pathlib import Path

from tests.conftest import auth

ROOT = Path(__file__).resolve().parents[2]


def _bsai5(db, uid="bsai5", semester=5):
    db.collection("users").document(uid).set(
        {
            "uid": uid,
            "email": f"{uid}@students.duet.edu.pk",
            "uniId": "dawood-uet",
            "uniName": "Dawood University of Engineering & Technology (DUET)",
            "name": "Bsai Five",
            "degree": "BSAI",
            "semester": semester,
            "sectionName": "A",
            "sectionIds": [],
            "courses": [],
            "role": "student",
            "onboarded": True,
            "emailDeadlineReminders": True,
        }
    )
    return db.collection("users").document(uid).get().to_dict()


def test_pause_window_and_semester_change():
    from app.services import finals_prep

    profile = {
        "uniId": "dawood-uet",
        "degree": "BSAI",
        "semester": 5,
        "onboarded": True,
    }
    # 18:59 UTC on 9 Jan is 23:59 in Karachi: still paused.
    assert finals_prep.automatic_sections_paused(
        profile, now=datetime(2027, 1, 9, 18, 59, tzinfo=timezone.utc)
    )
    # 19:00 UTC is 10 Jan in Karachi: sections return on their own.
    assert not finals_prep.automatic_sections_paused(
        profile, now=datetime(2027, 1, 9, 19, 0, tzinfo=timezone.utc)
    )
    # A new semester ends the pause immediately.
    assert not finals_prep.automatic_sections_paused(
        {**profile, "semester": 6},
        now=datetime(2026, 12, 20, tzinfo=timezone.utc),
    )
    assert not finals_prep.automatic_sections_paused(
        {**profile, "degree": "BSCS"},
        now=datetime(2026, 12, 20, tzinfo=timezone.utc),
    )


def test_profile_and_bootstrap_pause_without_deleting_data(client, db):
    _bsai5(db)
    db.collection("plans").document("bsai5").set(
        {"uid": "bsai5", "tasks": [{"id": "t1", "title": "Old task"}], "stale": True}
    )
    db.collection("notifications").document("n1").set(
        {"id": "n1", "uid": "bsai5", "title": "Old reminder"}
    )

    profile = client.get("/api/profile/me", headers=auth("bsai5")).json()["profile"]
    assert profile["automaticSectionsPaused"] is True

    boot = client.get("/api/dashboard/bootstrap", headers=auth("bsai5")).json()
    assert boot["automaticSectionsPaused"] is True
    assert boot["plan"]["paused"] is True
    assert boot["notifications"]["paused"] is True
    assert boot["weakTopics"]["paused"] is True
    assert boot["deadlines"]["paused"] is True
    # Stored data is untouched and the stale plan was not rebuilt.
    assert db.collection("plans").document("bsai5").get().to_dict()["stale"] is True
    assert db.collection("notifications").document("n1").get().exists


def test_scheduled_jobs_skip_paused_cohort_only(client, db, monkeypatch, tracker_setup):
    _bsai5(db)
    from app.config import get_settings

    secret = "test-scheduler-" + "secret-123456"
    monkeypatch.setattr(get_settings(), "scheduler_secret", secret)
    for job in ("planner", "reminder"):
        res = client.post(f"/api/jobs/{job}", headers={"X-Scheduler-Secret": secret})
        assert res.status_code == 200, res.text
        body = res.json()
        # The three seeded non-BSAI students still process; BSAI 5 skips.
        assert body["processedUsers"] >= 3
        assert body["skippedUsers"] >= 1
    assert not db.collection("plans").document("bsai5").get().exists


def test_email_and_push_pause_and_defer(db, monkeypatch):
    import asyncio

    from app.config import get_settings
    from app.services import safety, tracker_service, web_push

    profile = _bsai5(db)
    result = asyncio.run(
        tracker_service.send_email_deadline_reminders(
            db, uid="bsai5", profile=profile, settings=get_settings()
        )
    )
    assert result == {"sent": False, "reason": "finals_pause", "deadlineIds": []}

    monkeypatch.setattr(web_push, "push_configured", lambda: True)
    assert not safety.queue_push(
        db,
        uid="bsai5",
        uni_id="dawood-uet",
        category="deadlines",
        title="Deadline",
        body="Due soon",
    )
    # An already queued deadline push is deferred, never dropped.
    db.collection("pushOutbox").document("p1").set(
        {
            "id": "p1",
            "uid": "bsai5",
            "uniId": "dawood-uet",
            "category": "deadlines",
            "title": "Deadline",
            "body": "Due soon",
            "status": "queued",
            "createdAt": "2026-12-19T00:00:00+00:00",
        }
    )
    result = safety.process_push_outbox(db)
    assert result["sent"] == 0
    item = db.collection("pushOutbox").document("p1").get().to_dict()
    assert item["status"] == "queued"
    assert item["deliverAfter"]


def test_dashboard_sections_visible_with_placeholder_not_removed():
    html = (ROOT / "frontend" / "dashboard.html").read_text(encoding="utf-8")
    js = (ROOT / "frontend" / "js" / "pages" / "dashboard.js").read_text(
        encoding="utf-8"
    )
    css = (ROOT / "frontend" / "css" / "components.css").read_text(
        encoding="utf-8"
    )
    for card_id in ("weak-card", "today-card", "deadlines-card", "reminders-card"):
        assert f'id="{card_id}"' in html
        assert f'"{card_id}"' in js
    for heading in ("Weak topics", "Today", "Coming up", "Reminders"):
        assert heading in html
    assert "automaticSectionsPaused" in js
    # Cards stay visible with a placeholder line; automatic items
    # and header links stay hidden while paused.
    assert "card.hidden = false" in js
    assert "is-paused-blank" in js
    assert ".is-paused-blank > :not(.card-head):not(h2):not(.paused-placeholder)" in css
    assert ".is-paused-blank > .paused-placeholder" in css
    assert ".is-paused-blank .card-head a" in css
    for placeholder in (
        "Nothing to show right now. Weak topics will be available next semester.",
        "Nothing planned here right now. Your daily plan will be available next semester.",
        "Nothing to show right now. Upcoming deadlines will be available next semester.",
        "No reminders right now. Reminders will be available next semester.",
    ):
        assert placeholder in html
    assert html.count('class="paused-placeholder"') == 4


def test_calendar_and_study_automatic_surfaces_paused(client, db):
    _bsai5(db)
    db.collection("plans").document("bsai5").set(
        {"uid": "bsai5", "summary": "Old plan", "tasks": [{"id": "t1", "title": "Old task"}]}
    )
    db.collection("examPlans").document("bsai5_AI-3202").set(
        {"id": "bsai5_AI-3202", "uid": "bsai5", "uniId": "dawood-uet", "revisionDays": []}
    )

    plan = client.get("/api/tracker/plan", headers=auth("bsai5")).json()
    assert plan["paused"] is True
    assert plan["plan"]["tasks"] == []
    rebuilt = client.post("/api/tracker/plan/rebuild", headers=auth("bsai5")).json()
    assert rebuilt["paused"] is True
    assert rebuilt["plan"]["tasks"] == []
    # Stored automatic data is untouched, just not shown or rebuilt.
    assert db.collection("plans").document("bsai5").get().to_dict()["tasks"]

    weak = client.get("/api/study/weak-topics", headers=auth("bsai5")).json()
    assert weak == {"courses": [], "paused": True}
    exam = client.get("/api/study/exam-prep", headers=auth("bsai5")).json()
    assert exam == {"examPlans": [], "confirmedExams": [], "paused": True}
    assert db.collection("examPlans").document("bsai5_AI-3202").get().exists

    calendar_html = (ROOT / "frontend" / "calendar.html").read_text(encoding="utf-8")
    calendar_js = (ROOT / "frontend" / "js" / "pages" / "calendar.js").read_text(
        encoding="utf-8"
    )
    study_html = (ROOT / "frontend" / "study.html").read_text(encoding="utf-8")
    study_js = (ROOT / "frontend" / "js" / "pages" / "study.js").read_text(
        encoding="utf-8"
    )
    assert (
        "Nothing to show right now. Your weekly plan will be available next semester."
        in calendar_html
    )
    assert "automaticSectionsPaused" in calendar_js
    assert "rebuildPlanBtn.hidden = automaticPaused" in calendar_js
    assert (
        "Nothing to show right now. Weak topics will be available next semester."
        in study_html
    )
    assert (
        "Nothing to show right now. Exam prep plans will be available next semester."
        in study_html
    )
    assert "automaticSectionsPaused" in study_js


def test_tutor_stays_available_and_exam_prep_create_paused(client, db, monkeypatch):
    _bsai5(db)
    from app.agents import study_tutor
    from app.models.study import StudyTutorResult

    async def fake_tutor(question, passages, uid):
        return StudyTutorResult(answer="SVM answer.", usedItemIds=[], confidence="high")

    monkeypatch.setattr(study_tutor, "run", fake_tutor)
    ask = client.post(
        "/api/study/ask",
        headers=auth("bsai5"),
        json={"question": "What is SVM?", "courseId": "AI-3202"},
    )
    assert ask.status_code == 200, ask.text
    exam = client.post(
        "/api/study/exam-prep",
        headers=auth("bsai5"),
        json={
            "courseId": "AI-3202",
            "examTitle": "Final",
            "examDate": "2027-01-05",
        },
    )
    assert exam.status_code == 409, exam.text
