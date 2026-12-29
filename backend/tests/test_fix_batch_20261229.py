"""Regression tests for the 29 Dec 2026 fix batch.

Planner/reminder failedUsers (27-29 Dec): a slow Planner LLM call hit
the job-level 60 second per-student timeout, so the deterministic
fallback plan and reminders never landed and the failure was anonymous.
Also the admin moderation queue repeated its response-expectation
paragraph twice (72 hours and 24 hours versions concatenated).
"""

import asyncio

from tests.conftest import UNI


def test_slow_planner_falls_back_instead_of_failing(db, tracker_setup, monkeypatch):
    from app.agents import planner
    from app.services import tracker_service

    async def slow_planner(deadlines, courses, weak_topics, today_iso, user_id):
        await asyncio.sleep(5)
        raise AssertionError("planner should have timed out first")

    monkeypatch.setattr(planner, "run", slow_planner)
    monkeypatch.setattr(tracker_service, "PLANNER_LLM_TIMEOUT_SECONDS", 0.05)
    profile = db.collection("users").document("bob").get().to_dict()
    result = asyncio.run(
        tracker_service.rebuild_plan_for_user(
            db, uid="bob", profile=profile, trigger="scheduler.planner", notify=True
        )
    )
    # Deterministic fallback plan saved, reminders still attempted.
    assert result["plan"]["tasks"], result
    assert result["plan"]["summary"] == "Your weekly study plan."
    stored = db.collection("plans").document("bob").get().to_dict()
    assert stored["tasks"]


def test_job_failure_record_keeps_roll_prefix_and_error():
    from app.routers.tracker import _job_failure_record

    record = _job_failure_record(
        "u_abc",
        {"email": "24f-ai-051@students.duet.edu.pk"},
        TimeoutError("planner timed out"),
    )
    assert record == {
        "uid": "u_abc",
        "errorType": "TimeoutError",
        "error": "planner timed out",
        "rollPrefix": "24f-ai-051",
    }
    # Non-roll emails never leak into the record.
    record = _job_failure_record("bob", {"email": "bob@nu.edu.pk"}, ValueError("x" * 500))
    assert "rollPrefix" not in record
    assert len(record["error"]) == 300


def test_job_run_stores_failures_with_identity(client, db, tracker_setup, monkeypatch):
    from app.config import get_settings
    from app.services import tracker_service

    secret = "test-scheduler-secret-123456"
    monkeypatch.setattr(get_settings(), "scheduler_secret", secret)
    db.collection("users").document("bob").update(
        {"email": "24f-ai-099@students.duet.edu.pk"}
    )

    real_rebuild = tracker_service.rebuild_plan_for_user

    async def flaky_rebuild(db_, *, uid, profile, trigger="plan.rebuild", notify=True, **kw):
        if uid == "bob":
            raise RuntimeError("boom for bob")
        return await real_rebuild(
            db_, uid=uid, profile=profile, trigger=trigger, notify=notify, **kw
        )

    monkeypatch.setattr(tracker_service, "rebuild_plan_for_user", flaky_rebuild)
    res = client.post("/api/jobs/planner", headers={"X-Scheduler-Secret": secret})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["failedUsers"] == 1
    assert body["failures"][0]["uid"] == "bob"
    assert body["failures"][0]["rollPrefix"] == "24f-ai-099"
    assert body["failures"][0]["errorType"] == "RuntimeError"
    runs = list(db.all("jobRuns").values())
    stored = [r for r in runs if r.get("job") == "planner"][-1]
    assert stored["failures"][0]["uid"] == "bob"
    assert stored["failedUsers"] == 1


def test_queue_expectation_is_one_paragraph():
    from app.services import safety

    text = safety.queue_expectation()
    assert text.count("A moderator aims to review") == 1
    assert text.count("Blocking takes effect immediately") == 1
    assert "72 hours" in text
    assert "24 hours" in text


def test_weak_escalation_false_positives_are_allowed():
    from app.agents.moderation import ModerationResult, downgrade_weak_escalation

    blocked_complaint = ModerationResult(
        decision="escalate",
        reason="Mentions a previous message being blocked, possible bypass.",
        categories=["evasion", "ambiguous"],
    )
    out = downgrade_weak_escalation(
        blocked_complaint,
        "jee I texted smth else instead of this but it got blocked T-T",
        ["new_sender"],
    )
    assert out.decision == "allow"

    slang = ModerationResult(
        decision="escalate",
        reason="Ambiguous slang, could inquire about drug use.",
        categories=["ambiguous", "slang"],
    )
    out = downgrade_weak_escalation(slang, "What are you on", ["new_sender"])
    assert out.decision == "allow"


def test_real_violations_still_escalate_or_block():
    from app.agents.moderation import ModerationResult, downgrade_weak_escalation

    # Concrete category: drug solicitation stays escalated.
    drug = ModerationResult(
        decision="escalate", reason="Drug solicitation.",
        categories=["drug_solicitation"],
    )
    assert downgrade_weak_escalation(
        drug, "bhai charas kahan se milegi, buy karni hai", ["new_sender"]
    ).decision == "escalate"
    # Weak categories but clear-signal term in text: stays escalated.
    weak_drug = ModerationResult(
        decision="escalate", reason="Ambiguous.", categories=["ambiguous", "slang"]
    )
    assert downgrade_weak_escalation(
        weak_drug, "weed sell karte ho?", ["new_sender"]
    ).decision == "escalate"
    # Weak categories but deterministic prefilter flagged a term
    # (spaced-out banned spelling): stays escalated.
    assert downgrade_weak_escalation(
        weak_drug, "f u c k you", ["flagged_term"]
    ).decision == "escalate"
    # Block is never downgraded.
    block = ModerationResult(
        decision="block", reason="Abuse.", categories=["ambiguous"]
    )
    assert downgrade_weak_escalation(block, "hello", []).decision == "block"
    # No categories at all: keep the LLM decision (fail closed).
    bare = ModerationResult(decision="escalate", reason="Unsure.", categories=[])
    assert downgrade_weak_escalation(bare, "hello", []).decision == "escalate"


def test_enforce_allows_weak_escalation_without_report(db, monkeypatch):
    import asyncio

    from app.agents import moderation

    async def fake_run(text, *, context, user_id, media_parts=None):
        return moderation.ModerationResult(
            decision="escalate",
            reason="Ambiguous slang.",
            categories=["ambiguous", "slang"],
        )

    monkeypatch.setattr(moderation, "run", fake_run)
    result = asyncio.run(
        moderation.enforce_moderation(
            db, uid="bob", uni_id=UNI, text="What are you on",
            context="room.message", trigger="test",
        )
    )
    assert result.decision == "allow"
    assert db.all("reports") == {}


def test_vault_repair_fills_chunks_and_summary_in_place(db, fake_storage, stubs):
    import asyncio

    from app.agents import orchestrator

    path = f"tenants/{UNI}/users/bob/vault/notes.txt"
    fake_storage.blobs[path] = (
        b"Probability notes. Bayes theorem updates beliefs with evidence. " * 20
    )
    db.collection("vaultItems").document("item-1").set(
        {
            "uid": "bob", "uniId": UNI, "kind": "file", "status": "ready",
            "title": "Probability Notes", "fileName": "notes.txt",
            "mimeType": "text/plain", "storagePath": path,
            "visibility": "section", "sectionId": "BSAI-5C-NS-3012",
            "sectionScope": "all", "courseId": "NS-3012",
            "chunkCount": 0, "summary": "", "keyPoints": [],
        }
    )
    result = asyncio.run(orchestrator.repair_ready_vault_items(db))
    assert result["repaired"] == 1, result
    item = db.collection("vaultItems").document("item-1").get().to_dict()
    assert item["chunkCount"] > 0
    assert item["summary"]
    assert item["keyPoints"]
    # Identity and sharing untouched.
    assert item["title"] == "Probability Notes"
    assert item["visibility"] == "section"
    chunks = [c for c in db.all("chunks").values() if c["itemId"] == "item-1"]
    assert len(chunks) == item["chunkCount"]
    # Second sweep is a no-op.
    again = asyncio.run(orchestrator.repair_ready_vault_items(db))
    assert again["repaired"] == 0
