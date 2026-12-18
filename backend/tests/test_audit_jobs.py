"""Regression tests: deterministic reminders, planner hash skip, cron
pagination and jobRuns, non-blocking section sync with lazy rebuild,
moderation prefilter and separate budget, OTP recipient and global
email caps, and the Groq non-text guard.
"""

import asyncio
import json
import logging
import time
from datetime import date, timedelta

import pytest
from fastapi import HTTPException
from google.genai import types

from tests.conftest import UNI, auth

SECRET = "test-test-test-test"
OLD_ACCOUNT = "2025-01-01T00:00:00+00:00"


def _tomorrow() -> str:
    return (date.today() + timedelta(days=1)).isoformat()


def _publish(client, due=None, title="Quiz 2"):
    return client.post(
        "/api/sections/BSCS-3A-CS2001/deadlines/publish",
        headers=auth("alice"),
        json={
            "deadlines": [
                {
                    "title": title,
                    "type": "quiz",
                    "courseId": "CS2001",
                    "dueAt": due or _tomorrow(),
                    "topics": ["AVL"],
                }
            ]
        },
    )


def _job(client, monkeypatch, name="planner", **params):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "scheduler_secret", SECRET)
    return client.post(
        f"/api/jobs/{name}", headers={"X-Scheduler-Secret": SECRET}, params=params
    )


# ---------------------------------------------------------- 7: reminders


def test_reminders_are_deterministic_and_llm_free():
    from app.agents import reminder

    assert not hasattr(reminder, "run_structured_agent")
    deadlines = [
        {"id": "far", "title": "Final", "courseId": "CS2001", "type": "final",
         "dueAt": "2026-12-25"},
        {"id": "soon", "title": "Quiz 2", "courseId": "CS2001", "type": "quiz",
         "dueAt": "2026-12-19"},
        {"id": "later", "title": "Assignment", "courseId": "CS2005",
         "type": "assignment", "dueAt": "2026-12-23"},
        {"id": "beyond", "title": "Next term", "courseId": "CS2001",
         "type": "assignment", "dueAt": "2027-02-01"},
    ]
    tasks = [
        {"date": "2026-12-18", "title": "Revise AVL", "done": False,
         "durationMins": 45, "priority": "high"},
        {"date": "2026-12-18", "title": "Done thing", "done": True},
    ]
    first = reminder.build_reminders(deadlines, tasks, "2026-12-18")
    second = reminder.build_reminders(list(reversed(deadlines)), tasks, "2026-12-18")
    assert first == second
    assert [r.deadlineId for r in first.reminders] == ["soon", "later", "far", None]
    assert first.reminders[0].urgency == "high"
    assert "due tomorrow" in first.reminders[0].body
    assert first.reminders[2].urgency == "high"  # exam type
    assert first.reminders[3].title.startswith("Today:")


def test_reminder_notifications_dedupe_per_day(client, db, tracker_setup, monkeypatch):
    # tracker_setup stubs reminder.run with a canned item; restore the
    # real deterministic builder for this dedupe check.
    from app.agents import reminder

    async def real_reminder(deadlines, tasks, today_iso, user_id):
        return reminder.build_reminders(deadlines, tasks, today_iso)

    monkeypatch.setattr(reminder, "run", real_reminder)
    assert _publish(client).status_code == 200
    bob_notifs = [n for n in db.all("notifications").values() if n["uid"] == "bob"]
    assert len(bob_notifs) == 1
    # Reminder cron the same day must not stack a copy of the deadline
    # reminder (a separate today-task reminder may appear once).
    assert _job(client, monkeypatch, "reminder").status_code == 200
    after_first = [n for n in db.all("notifications").values() if n["uid"] == "bob"]
    assert len([n for n in after_first if n.get("deadlineId")]) == 1
    assert _job(client, monkeypatch, "reminder").status_code == 200
    after_second = [n for n in db.all("notifications").values() if n["uid"] == "bob"]
    assert len(after_second) == len(after_first)


def test_planner_skips_unchanged_inputs(client, db, tracker_setup, monkeypatch):
    assert _publish(client).status_code == 200
    first = _job(client, monkeypatch, "planner")
    assert first.status_code == 200, first.text
    planner_calls = tracker_setup.count("planner")
    assert planner_calls >= 1
    second = _job(client, monkeypatch, "planner")
    assert second.status_code == 200, second.text
    assert tracker_setup.count("planner") == planner_calls
    assert second.json()["plannerSkippedUsers"] == second.json()["processedUsers"]
    # The reminder job right after also costs no Planner calls.
    third = _job(client, monkeypatch, "reminder")
    assert third.status_code == 200, third.text
    assert tracker_setup.count("planner") == planner_calls


# ------------------------------------------------- 7: cron pagination


def test_cron_pagination_cursor_and_job_runs(client, db, tracker_setup, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "job_page_size", 2)
    seen = []
    for _ in range(4):
        res = _job(client, monkeypatch, "planner")
        assert res.status_code == 200, res.text
        body = res.json()
        seen.append(body)
        if not body["hasMore"]:
            break
    # One scheduled run loops through every page (page size 2, 5 users),
    # so a single call processes everyone instead of 2 students per day.
    assert len(seen) == 1
    assert seen[0]["processedUsers"] == 5 and seen[0]["hasMore"] is False
    assert seen[0]["pagesProcessed"] == 3
    assert seen[-1]["status"] == "completed"
    assert seen[-1]["nextCursor"] is None
    total = sum(b["processedUsers"] for b in seen)
    assert total == 5  # alice, bob, carol, dave, erin
    runs = list(db.all("jobRuns").values())
    assert len(runs) == len(seen)
    assert all(r["job"] == "planner" and r["finishedAt"] for r in runs)
    assert db.all("jobState")["planner"]["cursor"] is None

    # Admin visibility: platform admin sees runs, student does not.
    db.collection("users").document("alice").update({"role": "platform_admin"})
    res = client.get("/api/admin/jobs", headers=auth("alice"))
    assert res.status_code == 200, res.text
    assert len(res.json()["runs"]) == len(seen)
    assert res.json()["state"][0]["job"] == "planner"
    assert client.get("/api/admin/jobs", headers=auth("bob")).status_code == 403


def test_cron_time_budget_stops_and_resumes(client, db, tracker_setup, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "job_time_budget_seconds", 0)
    res = _job(client, monkeypatch, "planner")
    body = res.json()
    assert body["status"] == "partial"
    assert body["budgetExhausted"] is True
    assert body["processedUsers"] == 1
    assert body["nextCursor"] == "alice"
    # Next call resumes after alice instead of restarting.
    monkeypatch.setattr(get_settings(), "job_time_budget_seconds", 240)
    res2 = _job(client, monkeypatch, "planner")
    assert res2.json()["status"] == "completed"
    assert res2.json()["processedUsers"] == 4


# ------------------------------------------------------- F3: lazy sync


def test_publish_marks_stale_without_llm_then_lazy_rebuild(client, db, tracker_setup):
    res = _publish(client)
    assert res.status_code == 200, res.text
    assert res.json()["membersSynced"] == 4
    assert "planner" not in tracker_setup
    assert "reminder" not in tracker_setup
    bob_plan = db.all("plans")["bob"]
    assert bob_plan["stale"] is True
    assert bob_plan["tasks"] == []
    bob_notifs = [n for n in db.all("notifications").values() if n["uid"] == "bob"]
    assert len(bob_notifs) == 1
    assert "Quiz 2" in bob_notifs[0]["title"]

    plan = client.get("/api/tracker/plan", headers=auth("bob")).json()["plan"]
    assert len(plan["tasks"]) == 1
    assert plan["stale"] is False
    assert tracker_setup.count("planner") == 1
    # Second fetch: fresh plan, no second Planner call.
    client.get("/api/tracker/plan", headers=auth("bob"))
    assert tracker_setup.count("planner") == 1
    # Dashboard bootstrap takes the same lazy path.
    assert _publish(client, title="Quiz 3").status_code == 200
    assert tracker_setup.count("planner") == 1
    boot = client.get("/api/dashboard/bootstrap", headers=auth("bob"))
    assert boot.status_code == 200, boot.text
    assert tracker_setup.count("planner") == 2


def test_confirm_and_resolve_mark_stale_without_llm(client, db, tracker_setup):
    # Propose then confirm to promotion.
    prop = client.post(
        "/api/sections/BSCS-3A-CS2001/deadlines/propose",
        headers=auth("bob"),
        json={"deadlines": [{"title": "Assignment 3", "type": "assignment",
                             "courseId": "CS2001", "dueAt": _tomorrow()}]},
    )
    dl_id = prop.json()["deadlines"][0]["id"]
    client.post(f"/api/deadlines/{dl_id}/confirm", headers=auth("dave"))
    res = client.post(f"/api/deadlines/{dl_id}/confirm", headers=auth("erin"))
    assert res.json()["deadline"]["status"] == "confirmed"
    assert "planner" not in tracker_setup
    assert db.all("plans")["alice"]["stale"] is True

    # Conflict resolution also only marks stale.
    assert _publish(client).status_code == 200
    conflict = client.post(
        "/api/sections/BSCS-3A-CS2001/deadlines/propose",
        headers=auth("bob"),
        json={"deadlines": [{"title": "Quiz 2", "type": "quiz", "courseId": "CS2001",
                             "dueAt": (date.today() + timedelta(days=3)).isoformat()}]},
    )
    assert len(conflict.json()["conflicts"]) == 1
    conflict_id = conflict.json()["conflicts"][0]["id"]
    resolved = client.post(
        f"/api/deadlines/{conflict_id}/resolve",
        headers=auth("alice"),
        json={"chosenDueAt": _tomorrow()},
    )
    assert resolved.status_code == 200, resolved.text
    assert "planner" not in tracker_setup
    assert db.all("plans")["bob"]["stale"] is True


def test_lazy_rebuild_timeout_returns_stale_then_retries_next_fetch(
    client, db, tracker_setup, monkeypatch
):
    from app.agents import planner
    from app.config import get_settings
    from app.models.tracker import PlannerResult, StudyTask

    async def slow_planner(deadlines, courses, weak_topics, today_iso, user_id):
        await asyncio.sleep(1.2)
        return PlannerResult(
            summary="Slow plan",
            tasks=[StudyTask(id="t1", date=today_iso, title="Revise",
                             durationMins=45, priority="high")],
        )

    monkeypatch.setattr(planner, "run", slow_planner)
    monkeypatch.setattr(get_settings(), "lazy_plan_rebuild_timeout_seconds", 0.2)
    assert _publish(client).status_code == 200
    started = time.monotonic()
    plan = client.get("/api/tracker/plan", headers=auth("bob")).json()["plan"]
    assert time.monotonic() - started < 1.0
    assert plan["stale"] is True
    # No background thread: the timed-out rebuild is cancelled and the
    # plan stays stale. The next fetch retries synchronously and, with
    # a workable timeout, lands the fresh plan.
    time.sleep(1.5)
    assert db.all("plans")["bob"]["stale"] is True
    monkeypatch.setattr(get_settings(), "lazy_plan_rebuild_timeout_seconds", 5)
    plan = client.get("/api/tracker/plan", headers=auth("bob")).json()["plan"]
    assert plan["stale"] is False
    assert plan["summary"] == "Slow plan"


def test_lazy_rebuild_respects_ai_budget(client, db, tracker_setup, monkeypatch):
    from app.config import get_settings
    from app.rate_limit import check_rate_limit, reset_rate_limits

    monkeypatch.setattr(get_settings(), "llm_rate_limit_requests", 1)
    reset_rate_limits()
    assert check_rate_limit("bob", 1, 600) is None  # budget spent
    assert _publish(client).status_code == 200
    plan = client.get("/api/tracker/plan", headers=auth("bob")).json()["plan"]
    assert plan["stale"] is True
    assert "planner" not in tracker_setup
    reset_rate_limits()


# ------------------------------------------------------ 8: moderation


def _post(client, uid, content="Memoization guide", title="DP Notes"):
    return client.post(
        "/api/social/posts",
        headers=auth(uid),
        json={"kind": "resource", "title": title, "content": content,
              "visibility": "public"},
    )


def test_moderation_prefilter_clean_established_skips_llm(client, db, stubs):
    db.collection("users").document("alice").update({"createdAt": OLD_ACCOUNT})
    assert _post(client, "alice").status_code == 200
    assert "moderation" not in stubs.calls
    # DM and comment take the same path.
    pair = "alice__bob"
    db.collection("connections").document(pair).set(
        {"id": pair, "users": ["alice", "bob"], "status": "accepted"}
    )
    res = client.post("/api/messages/bob", headers=auth("alice"),
                      json={"text": "kal quiz ki tayyari kar li?"})
    assert res.status_code == 200, res.text
    assert "moderation" not in stubs.calls


def test_moderation_llm_only_for_flagged_link_and_new_sender(client, db, stubs):
    db.collection("users").document("alice").update({"createdAt": OLD_ACCOUNT})
    assert _post(client, "alice", content="notes at https://example.com/dp").status_code == 200
    assert stubs.calls.count("moderation") == 1
    assert _post(client, "alice", content="earn money online, daily profit").status_code == 200
    assert stubs.calls.count("moderation") == 2
    # Bob has no createdAt: new sender, clean text still gets checked.
    assert _post(client, "bob").status_code == 200
    assert stubs.calls.count("moderation") == 3


def test_moderation_shared_docs_always_llm_and_fail_closed(client, db, stubs, monkeypatch):
    from app.agents import moderation

    db.collection("users").document("alice").update({"createdAt": OLD_ACCOUNT})
    result = asyncio.run(
        moderation.enforce_moderation(
            db, uid="alice", uni_id=UNI, text="Clean lecture notes",
            context="vault.share (section)", trigger="vault.visibility",
        )
    )
    assert result.decision == "allow"
    assert stubs.calls.count("moderation") == 1

    async def boom(text, *, context, user_id):
        raise RuntimeError("provider down")

    monkeypatch.setattr(moderation, "run", boom)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            moderation.enforce_moderation(
                db, uid="alice", uni_id=UNI, text="Clean lecture notes",
                context="vault.share (section)", trigger="vault.visibility",
            )
        )
    assert exc.value.status_code == 503


def test_moderation_budget_is_separate_from_ai_budget(client, db, stubs, monkeypatch):
    from app.config import get_settings
    from app.rate_limit import check_rate_limit, reset_rate_limits

    db.collection("users").document("alice").update({"createdAt": OLD_ACCOUNT})
    monkeypatch.setattr(get_settings(), "llm_rate_limit_requests", 1)
    monkeypatch.setattr(get_settings(), "moderation_rate_limit_requests", 1)
    reset_rate_limits()
    assert check_rate_limit("alice", 1, 600) is None  # AI budget spent
    # Clean post still works: no AI budget, no moderation budget spent.
    assert _post(client, "alice").status_code == 200
    # First flagged post uses the one moderation slot.
    assert _post(client, "alice", content="see https://example.com").status_code == 200
    blocked = _post(client, "alice", content="see https://example.org")
    assert blocked.status_code == 429
    assert blocked.headers.get("retry-after")
    reset_rate_limits()


def test_prefilter_flags():
    from app.agents.moderation import prefilter_flags

    assert prefilter_flags("CS2001 AVL rotations samjha do") == []
    assert prefilter_flags("password hashing lecture") == []
    assert "link" in prefilter_flags("visit notesite.xyz")
    assert "contact" in prefilter_flags("call 0300-1234567")
    assert "flagged_term" in prefilter_flags("fuuuck off")
    assert "scam_term" in prefilter_flags("crypto giveaway, double your money")


# ------------------------------------------------------------ 9: OTP


def _otp_settings(monkeypatch, **overrides):
    from app.config import Settings

    values = {
        "smtp_host": "smtp.example.com",
        "smtp_user": "sender@example.com",
        "smtp_password": "not-a-real-password",
        "otp_resend_cooldown_seconds": 0,
    }
    values.update(overrides)
    return Settings(**values)


def _issue(db, settings, email="student@nu.edu.pk", ip="1.2.3.4"):
    from app.services import email_auth

    return asyncio.run(
        email_auth.issue_email_otp(
            db, settings, email, {"id": UNI, "name": "FAST"}, client_ip=ip
        )
    )


@pytest.fixture
def otp_db(db, monkeypatch):
    from app.services import email_auth

    sent = []
    monkeypatch.setattr(
        email_auth, "_send_via_smtp_sync",
        lambda settings, recipient, code, uni: sent.append(recipient),
    )
    return db, sent


def test_otp_recipient_hour_and_day_caps(otp_db, monkeypatch):
    db, sent = otp_db
    settings = _otp_settings(monkeypatch)
    for i in range(5):
        _issue(db, settings, ip=f"1.2.3.{i}")
    with pytest.raises(HTTPException) as exc:
        _issue(db, settings, ip="9.9.9.9")
    assert exc.value.status_code == 429
    assert "last hour" in exc.value.detail
    assert len(sent) == 5
    # A different recipient is unaffected.
    _issue(db, settings, email="other@nu.edu.pk")

    # Day cap: 10 in the last day, spread past the hour window.
    from app.services import email_auth

    now = time.time()
    ref = db.collection(email_auth.RECIPIENT_RATE_COLLECTION).document(
        email_auth.otp_doc_id("recipient:busy@nu.edu.pk")
    )
    ref.set({"sentAtEpochs": [now - 7200 - i * 60 for i in range(10)]})
    with pytest.raises(HTTPException) as exc:
        _issue(db, settings, email="busy@nu.edu.pk")
    assert exc.value.status_code == 429
    assert "today" in exc.value.detail


def test_otp_global_daily_circuit_breaker(otp_db, monkeypatch, caplog):
    db, sent = otp_db
    settings = _otp_settings(monkeypatch, email_global_daily_limit=2)
    _issue(db, settings, email="a@nu.edu.pk")
    _issue(db, settings, email="b@nu.edu.pk")
    with caplog.at_level(logging.ERROR, logger="app.services.email_auth"):
        with pytest.raises(HTTPException) as exc:
            _issue(db, settings, email="c@nu.edu.pk")
    assert exc.value.status_code == 503
    assert "Daily email limit reached" in exc.value.detail
    assert exc.value.headers.get("Retry-After")
    assert "circuit breaker" in caplog.text
    assert len(sent) == 2


def test_global_email_reserve_and_release(otp_db, monkeypatch):
    from app.services import email_auth

    db, _sent = otp_db
    settings = _otp_settings(monkeypatch, email_global_daily_limit=1)
    day = email_auth.reserve_global_email(db, settings)
    assert day is not None
    assert email_auth.reserve_global_email(db, settings) is None
    email_auth.release_global_email(db, settings, day)
    assert email_auth.reserve_global_email(db, settings) == day


def test_deadline_reminder_email_respects_global_breaker(client, db, monkeypatch):
    from app.services import tracker_service

    db.collection("universities").document(UNI).collection("sections").document(
        "BSCS-3A-CS2001"
    ).set({"id": "BSCS-3A-CS2001", "uniId": UNI, "courseId": "CS2001",
           "members": ["alice"]})
    db.collection("users").document("alice").update(
        {"sectionIds": ["BSCS-3A-CS2001"], "emailDeadlineReminders": True}
    )
    db.collection("deadlines").document("soon").set(
        {"id": "soon", "uniId": UNI, "sectionId": "BSCS-3A-CS2001",
         "courseId": "CS2001", "title": "Quiz", "type": "quiz",
         "dueAt": _tomorrow(), "status": "confirmed"}
    )
    settings = _otp_settings(monkeypatch, email_global_daily_limit=0)
    from app.services import email_auth

    # Trip the breaker by hand for today.
    settings.email_global_daily_limit = 1
    assert email_auth.reserve_global_email(db, settings) is not None

    sent = []

    async def fake_mailer(settings_, recipient, name, deadlines):
        sent.append(recipient)

    profile = db.collection("users").document("alice").get().to_dict()
    result = asyncio.run(
        tracker_service.send_email_deadline_reminders(
            db, uid="alice", profile=profile, settings=settings, mailer=fake_mailer
        )
    )
    assert result == {"sent": False, "reason": "email_budget_exhausted",
                      "deadlineIds": []}
    assert sent == []
    assert db.all("emailReminderMarkers") == {}


# ----------------------------------------------------- F10: Groq guard


def test_groq_fallback_skips_non_text_parts(monkeypatch):
    from app.agents import organizer, runtime
    from app.config import get_settings
    from app.models.vault import OrganizerResult

    monkeypatch.setenv("GOOGLE_API_KEY", "test-key-not-real")
    settings = get_settings()
    monkeypatch.setattr(settings, "gemini_fast_model", "gemini-fast-test")
    monkeypatch.setattr(settings, "gemini_fallback_model", "gemini-fallback-test")
    monkeypatch.setattr(settings, "groq_api_key", "gsk_test_not_real")
    monkeypatch.setattr(settings, "groq_fallback_model", "openai/gpt-oss-20b")

    async def fake_sleep(_sec):
        return None

    async def always_429(_agent, _parts, _user_id):
        raise RuntimeError("429 RESOURCE_EXHAUSTED")

    class ExplodingClient:
        def __init__(self, **_kwargs):
            raise AssertionError("Groq must not be called for non-text parts")

    monkeypatch.setattr(runtime.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(runtime, "_run_once", always_429)
    monkeypatch.setattr(runtime.httpx, "AsyncClient", ExplodingClient)

    agent = organizer.build_agent()
    agent.model = "gemini-pro-test"
    parts = [
        types.Part(text="Organize this scan"),
        types.Part.from_bytes(data=b"\x89PNG", mime_type="image/png"),
    ]
    with pytest.raises(RuntimeError, match="429"):
        asyncio.run(
            runtime.run_structured_agent(agent, parts, OrganizerResult, "u1")
        )
    assert runtime._parts_are_text_only([types.Part(text="hi")]) is True
    assert runtime._parts_are_text_only(parts) is False
    assert runtime._parts_are_text_only([]) is False
