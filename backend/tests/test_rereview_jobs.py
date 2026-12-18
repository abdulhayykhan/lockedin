"""Re-review regressions: scheduled jobs loop pages in one call, and
the lazy plan rebuild is synchronous and bounded on fetch instead of
relying on a background thread that serverless may freeze.
"""

import asyncio
import time

from tests.conftest import UNI, auth

SECRET = "test-test-test-test"


def _seed_extra_users(db, count):
    uids = []
    for i in range(count):
        uid = f"extra{i:02d}"
        uids.append(uid)
        db.collection("users").document(uid).set(
            {
                "uid": uid,
                "email": f"{uid}@nu.edu.pk",
                "uniId": UNI,
                "role": "student",
                "semester": 3,
                "courses": ["CS2001"],
                "onboarded": True,
            }
        )
    return uids


def _job(client, monkeypatch, name):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "scheduler_secret", SECRET)
    return client.post(f"/api/jobs/{name}", headers={"X-Scheduler-Secret": SECRET})


def test_planner_job_loops_pages_in_one_run(client, db, tracker_setup, monkeypatch):
    from app.config import get_settings

    extra = _seed_extra_users(db, 7)
    # 5 seeded onboarded users plus 7 extra is 12, over two pages of 5.
    monkeypatch.setattr(get_settings(), "job_page_size", 5)
    monkeypatch.setattr(get_settings(), "job_time_budget_seconds", 240)

    res = _job(client, monkeypatch, "planner")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "completed"
    assert body["processedUsers"] == 12
    assert body["pagesProcessed"] == 3
    assert body["hasMore"] is False
    assert body["nextCursor"] is None
    assert tracker_setup.count("planner") == 12
    assert set(extra) <= set(db.all("plans"))
    runs = list(db.all("jobRuns").values())
    assert len(runs) == 1
    assert runs[0]["pagesProcessed"] == 3
    assert runs[0]["processedUsers"] == 12
    assert db.all("jobState")["planner"]["cursor"] is None


def test_reminder_job_loops_pages_with_its_own_page_size(
    client, db, tracker_setup, monkeypatch
):
    from app.config import get_settings

    _seed_extra_users(db, 4)
    # 9 onboarded users. The planner page size would fit them in one
    # page, so 3 pages proves the reminder job uses its own setting.
    monkeypatch.setattr(get_settings(), "job_page_size", 100)
    monkeypatch.setattr(get_settings(), "job_reminder_page_size", 4)
    monkeypatch.setattr(get_settings(), "job_time_budget_seconds", 240)

    res = _job(client, monkeypatch, "reminder")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "completed"
    assert body["processedUsers"] == 9
    assert body["pagesProcessed"] == 3
    assert body["hasMore"] is False
    assert body["nextCursor"] is None


def test_job_budget_stops_loop_and_next_call_resumes(
    client, db, tracker_setup, monkeypatch
):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "job_page_size", 2)
    monkeypatch.setattr(get_settings(), "job_time_budget_seconds", 0)
    res = _job(client, monkeypatch, "planner")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "partial"
    assert body["budgetExhausted"] is True
    assert body["processedUsers"] == 1
    assert body["nextCursor"] == "alice"
    assert body["hasMore"] is True

    monkeypatch.setattr(get_settings(), "job_time_budget_seconds", 240)
    res2 = _job(client, monkeypatch, "planner")
    assert res2.status_code == 200, res2.text
    body2 = res2.json()
    assert body2["status"] == "completed"
    assert body2["processedUsers"] == 4
    assert body2["pagesProcessed"] == 2
    assert body2["nextCursor"] is None


def test_reminder_page_size_default_is_larger_than_planner():
    from app.config import Settings

    settings = Settings(_env_file=None)
    assert settings.job_page_size >= 1
    assert settings.job_reminder_page_size > settings.job_page_size


def _seed_stale_plan(db, uid="bob"):
    db.collection("plans").document(uid).set(
        {
            "uid": uid,
            "uniId": UNI,
            "summary": "Old plan",
            "tasks": [],
            "stale": True,
        }
    )


def test_lazy_rebuild_timeout_cancels_and_next_fetch_retries(
    client, db, tracker_setup, monkeypatch
):
    from app.agents import planner
    from app.config import get_settings
    from app.models.tracker import PlannerResult, StudyTask

    calls = []

    async def slow_planner(deadlines, courses, weak_topics, today_iso, user_id):
        calls.append(user_id)
        await asyncio.sleep(0.6)
        return PlannerResult(
            summary="Slow plan",
            tasks=[
                StudyTask(
                    id="t1",
                    date=today_iso,
                    title="Revise",
                    durationMins=45,
                    priority="high",
                )
            ],
        )

    monkeypatch.setattr(planner, "run", slow_planner)
    monkeypatch.setattr(get_settings(), "lazy_plan_rebuild_timeout_seconds", 0.2)
    _seed_stale_plan(db)

    started = time.monotonic()
    plan = client.get("/api/tracker/plan", headers=auth("bob")).json()["plan"]
    assert time.monotonic() - started < 0.5
    assert plan["stale"] is True
    assert calls == ["bob"]

    # No background thread finishes the rebuild after the response:
    # past the planner duration, the stored plan is still stale.
    time.sleep(0.8)
    assert db.all("plans")["bob"]["stale"] is True
    assert calls == ["bob"]

    # The next fetch retries synchronously and, with a budget that
    # fits the planner, returns the fresh plan.
    monkeypatch.setattr(get_settings(), "lazy_plan_rebuild_timeout_seconds", 5)
    plan = client.get("/api/tracker/plan", headers=auth("bob")).json()["plan"]
    assert plan["stale"] is False
    assert plan["summary"] == "Slow plan"
    assert calls == ["bob", "bob"]


def test_lazy_rebuild_concurrent_fetches_run_planner_once(
    client, db, tracker_setup, monkeypatch
):
    from app.agents import planner
    from app.config import get_settings
    from app.models.tracker import PlannerResult, StudyTask
    from app.services import tracker_service

    calls = []

    async def slow_planner(deadlines, courses, weak_topics, today_iso, user_id):
        calls.append(user_id)
        await asyncio.sleep(0.3)
        return PlannerResult(
            summary="Fresh plan",
            tasks=[
                StudyTask(
                    id="t1",
                    date=today_iso,
                    title="Revise",
                    durationMins=45,
                    priority="high",
                )
            ],
        )

    monkeypatch.setattr(planner, "run", slow_planner)
    monkeypatch.setattr(get_settings(), "lazy_plan_rebuild_timeout_seconds", 5)
    _seed_stale_plan(db)
    profile = db.collection("users").document("bob").get().to_dict()

    async def fetch_twice():
        return await asyncio.gather(
            tracker_service.ensure_fresh_plan(db, uid="bob", profile=profile),
            tracker_service.ensure_fresh_plan(db, uid="bob", profile=profile),
        )

    plans = asyncio.run(fetch_twice())
    # One fetch rebuilt synchronously; the other returned the stale
    # plan instead of starting a duplicate rebuild.
    assert sorted(bool(p.get("stale")) for p in plans) == [False, True]
    assert calls == ["bob"]

    plan = asyncio.run(
        tracker_service.ensure_fresh_plan(db, uid="bob", profile=profile)
    )
    assert plan["stale"] is False
    assert calls == ["bob"]
