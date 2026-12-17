"""Final signed-in retest P2/P3 regressions."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_internal_links_use_clean_urls():
    bad = []
    for path in list((ROOT / "frontend").rglob("*.html")) + list((ROOT / "frontend/js").rglob("*.js")):
        for ref in re.findall(r'(?:href=|["\'])([a-z-]+\.html)', path.read_text()):
            bad.append(f"{path.name}: {ref}")
    assert bad == []
    dashboard = (ROOT / "frontend/dashboard.html").read_text()
    assert 'href="/vault"' in dashboard
    assert 'href="/dashboard"' in dashboard


def test_platform_privacy_label_not_key_failure():
    runtime = (ROOT / "backend/app/agents/runtime.py").read_text()
    assert 'set_llm_source("platform_privacy"' in runtime
    activity = (ROOT / "frontend/js/pages/activity.js").read_text()
    assert "used for privacy with other students' data" in activity


def test_people_pending_state_dedupes_connect():
    social = (ROOT / "backend/app/routers/social.py").read_text()
    assert '"connectionStatus": connection_state.get(s.uid, "none")' in social
    people = (ROOT / "frontend/js/pages/people.js").read_text()
    assert "Request pending" in people
    assert "stateByUid" in people


def test_vault_folder_change_clears_search_and_calendar_filters_past():
    vault = (ROOT / "frontend/js/pages/vault.js").read_text()
    assert 'document.getElementById("vault-search-results")' in vault
    assert "searchResults.replaceChildren()" in vault
    calendar = (ROOT / "frontend/js/pages/calendar.js").read_text()
    assert "todayKey" in calendar
    tracker = (ROOT / "backend/app/services/tracker_service.py").read_text()
    assert "_without_past_tasks" in tracker


def test_grammar_copy_admin_link_and_launch_labels():
    section = (ROOT / "frontend/js/pages/section.js").read_text()
    assert 'member${(s.memberCount' in section
    profile = (ROOT / "frontend/profile.html").read_text()
    assert "Off by default" not in profile
    assert "Off unless you turn it on" in profile
    guard = (ROOT / "frontend/js/lib/guard.js").read_text()
    assert "profile?.isAdmin" in guard
    assert 'href: "/admin"' in guard
    admin = (ROOT / "frontend/js/pages/admin.js").read_text()
    assert "Course catalog seeded" in admin
    assert 'replaceAll("_", " ")' in admin


def test_plan_without_past_tasks_unit():
    from app.services.tracker_service import _without_past_tasks, today_iso

    plan = {"tasks": [{"date": "2000-01-01", "title": "old"}, {"date": today_iso(), "title": "now"}]}
    out = _without_past_tasks(plan)
    assert [t["title"] for t in out["tasks"]] == ["now"]


def test_plan_summary_range_matches_remaining_tasks():
    from datetime import datetime, timedelta, timezone

    from app.services.tracker_service import _without_past_tasks, plan_summary_for_tasks

    today = datetime.now(timezone.utc).date()
    yesterday = today - timedelta(days=1)
    first = today + timedelta(days=1)
    last = today + timedelta(days=6)
    stale = (
        f"{yesterday:%b} {yesterday.day} to {last:%b} {last.day} "
        "• 14 items. Focus on finals revision."
    )
    plan = {
        "summary": stale,
        "tasks": [
            {"date": yesterday.isoformat(), "title": "past"},
            {"date": first.isoformat(), "title": "first remaining"},
            {"date": last.isoformat(), "title": "last remaining"},
        ],
    }
    out = _without_past_tasks(plan)
    assert [t["title"] for t in out["tasks"]] == ["first remaining", "last remaining"]
    assert out["summary"] == (
        f"{first:%b} {first.day} to {last:%b} {last.day} "
        "• 2 items. Focus on finals revision."
    )
    # A summary with no range of its own is left as written.
    assert plan_summary_for_tasks("Focus on finals.", plan["tasks"][1:]) == "Focus on finals."
    # Re-running on an already rewritten summary is idempotent.
    assert plan_summary_for_tasks(out["summary"], out["tasks"]) == out["summary"]
    # No remaining tasks: no stale range or count survives.
    assert plan_summary_for_tasks(stale, []) == "Focus on finals revision."


def test_plan_summary_day_count_matches_remaining_range():
    from app.services.tracker_service import plan_summary_for_tasks

    remaining = [
        {"date": "2026-12-18", "title": "first remaining"},
        {"date": "2026-12-23", "title": "last remaining"},
    ]
    # Dec 18 through Dec 23 inclusive is six days, so the original
    # 7-day label from the Dec 17 build window must not survive.
    assert plan_summary_for_tasks(
        "Your 7-day plan for Dec 17 to Dec 23 has 14 items.",
        remaining,
    ) == "Your 6-day plan for Dec 18 to Dec 23 has 2 items."
    assert plan_summary_for_tasks(
        "A seven-day study plan for the next 7 days.",
        remaining,
    ) == "A 6-day study plan for the next 6 days."
    assert plan_summary_for_tasks(
        "Your 7-day plan.",
        [{"date": "2026-12-18", "title": "only"}],
    ) == "Your 1-day plan."
    assert plan_summary_for_tasks("Your 7-day plan.", []) == "Your plan."


def test_calendar_summary_derives_range_from_shown_tasks():
    calendar = (ROOT / "frontend/js/pages/calendar.js").read_text()
    assert "function planSummaryText(summary, tasks)" in calendar
    assert "function rewritePlanDayCount(text, dayCount)" in calendar
    assert "return rewritePlanDayCount(text, dayCount);" in calendar
    assert "planSummary.textContent = planSummaryText(plan.summary, tasks);" in calendar
