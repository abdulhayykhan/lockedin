"""Tests for Phase 7 Safety & Trace: Moderation on shared items/posts + Activity Log & Undo."""

from app.agents.moderation import ModerationResult
from tests.conftest import UNI, auth


def test_moderation_blocks_spam_and_logs_run(client, db, stubs):
    stubs.moderation = ModerationResult(
        decision="block",
        reason="Spam or promotional scam",
        categories=["spam"],
    )
    r = client.post(
        "/api/social/posts",
        headers=auth("bob"),
        json={"kind": "resource", "title": "Free Crypto", "content": "Click spam link now", "visibility": "public"},
    )
    assert r.status_code == 400
    assert "Moderation" in r.json()["detail"]

    # Moderation run is logged in agentRuns
    runs = client.get("/api/agents/runs", headers=auth("bob")).json()["runs"]
    assert any(run["agent"] == "Moderation" and "block" in run["outputSummary"] for run in runs)


def test_moderation_escalates_borderline_to_reports(client, db, stubs):
    stubs.moderation = ModerationResult(
        decision="escalate",
        reason="Needs human admin review",
        categories=["unclear"],
    )
    r = client.post(
        "/api/social/posts",
        headers=auth("bob"),
        json={"kind": "question", "title": "Exam policy?", "content": "Is sharing old lab reports allowed?", "visibility": "university"},
    )
    assert r.status_code == 409
    assert "Held for review" in r.json()["detail"]
    assert db.all("posts") == {}
    reports = db.all("reports")
    assert len(reports) == 1
    assert next(iter(reports.values()))["status"] == "pending_university_admin"


def test_vault_share_runs_moderation_and_supports_undo(client, db, stubs):
    db.collection("users").document("bob").update({"sectionIds": ["CS2001-A"]})
    # Reconciled membership: the section roster must agree with the profile.
    db.collection("universities").document(UNI).collection("sections").document(
        "CS2001-A"
    ).set({"id": "CS2001-A", "uniId": UNI, "courseId": "CS2001", "members": ["bob"]})
    db.collection("vaultItems").document("v-share").set(
        {
            "uid": "bob",
            "uniId": UNI,
            "courseId": "CS2001",
            "title": "Dijkstra Notes",
            "visibility": "private",
            "summary": "Shortest path algorithm",
        }
    )
    r_vis = client.patch(
        "/api/vault/items/v-share/visibility",
        headers=auth("bob"),
        json={"visibility": "section", "sectionId": "CS2001-A"},
    )
    assert r_vis.status_code == 200
    assert r_vis.json()["item"]["visibility"] == "section"
    assert "moderation" in stubs.calls

    run_id = r_vis.json()["runId"]
    r_undo = client.post(f"/api/agents/runs/{run_id}/undo", headers=auth("bob"))
    assert r_undo.status_code == 200
    assert r_undo.json()["item"]["visibility"] == "private"
