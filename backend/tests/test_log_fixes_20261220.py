"""Regressions from the 2026-12-20 production log review."""

import asyncio
from pathlib import Path

from tests.test_audit_lifecycle import seed_section

ROOT = Path(__file__).resolve().parents[2]


def test_planner_failure_falls_back_and_still_reminds(db, monkeypatch):
    from app.agents import planner, reminder
    from app.models.tracker import ReminderResult
    from app.services import tracker_service

    seed_section(db, members=("alice",))
    profile = db.collection("users").document("alice").get().to_dict()

    async def broken_planner(*args, **kwargs):
        raise RuntimeError("provider unavailable")

    async def fake_reminder(deadlines, tasks, today, uid):
        assert tasks  # fallback tasks reach the reminder step
        return ReminderResult(reminders=[])

    monkeypatch.setattr(planner, "run", broken_planner)
    monkeypatch.setattr(reminder, "run", fake_reminder)
    result = asyncio.run(
        tracker_service.rebuild_plan_for_user(db, uid="alice", profile=profile, notify=True)
    )
    assert result["plan"]["tasks"]
    assert db.collection("plans").document("alice").get().exists


def test_profile_does_not_probe_admin_api_for_non_admins():
    profile_js = (ROOT / "frontend/js/pages/profile.js").read_text()
    assert 'apiFetch("/api/admin/overview")' not in profile_js
    assert "profile.isAdmin" in profile_js


def test_onboarding_already_onboarded_is_success_not_error():
    onboarding_js = (ROOT / "frontend/js/pages/onboarding.js").read_text()
    assert "already onboarded" in onboarding_js
    assert 'window.location.replace("/dashboard")' in onboarding_js


def test_indexing_failure_queues_retry_instead_of_ready():
    orchestrator = (ROOT / "backend/app/agents/orchestrator.py").read_text()
    assert "if result is not None and not index_error:" in orchestrator
