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
