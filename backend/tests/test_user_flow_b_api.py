"""USER-FLOWS chunk B: UF-P1-01/03/07/08/11/12 and UF-P2-04."""

from datetime import date, timedelta

import pytest

from app.models.collaboration import GroupSplitResult, PlannedGroupTask
from app.models.study import ExamPrepDay, ExamPrepResult, QuizQuestion
from tests.conftest import UNI, auth

SECTION = "BSCS-3A-CS2001"


def _propose(client, uid, due, title="Quiz 2", course="CS2001", **extra):
    return client.post(
        f"/api/sections/{SECTION}/deadlines/propose",
        headers=auth(uid),
        json={"deadlines": [{"title": title, "type": "quiz", "courseId": course,
                             "dueAt": due, **extra}]},
    )


def _make_conflict(client, db):
    for uid, name in (("alice", "Alice CR"), ("bob", "Bob Student"), ("dave", "Dave Student")):
        db.collection("users").document(uid).update({"name": name})
    assert _propose(client, "bob", "2026-12-20T10:00:00").status_code == 200
    res = _propose(client, "dave", "2026-12-22T10:00:00")
    assert res.status_code == 200, res.text
    assert len(res.json()["conflicts"]) == 1
    return res


# ---------------------------------------------------------------- UF-P1-01

def test_cr_conflict_queue_resolve_and_resync(client, db, tracker_setup):
    _make_conflict(client, db)

    queue = client.get("/api/tracker/conflicts", headers=auth("alice")).json()
    assert len(queue["conflicts"]) == 1
    card = queue["conflicts"][0]
    assert card["canResolve"] is True and card["hasCr"] is True
    assert card["crName"] == "Alice CR"
    proposers = {o["proposerName"] for o in card["options"]}
    assert proposers == {"Bob Student", "Dave Student"}
    assert {o["dueAt"][:10] for o in card["options"]} == {"2026-12-20", "2026-12-22"}

    # CR was notified in-app on conflict creation.
    notifs = client.get("/api/tracker/notifications", headers=auth("alice")).json()["notifications"]
    assert any(n.get("kind") == "deadline_conflict" for n in notifs)

    # A student sees the queue but cannot resolve.
    bob_card = client.get("/api/tracker/conflicts", headers=auth("bob")).json()["conflicts"][0]
    assert bob_card["canResolve"] is False
    chosen = next(o for o in card["options"] if o["dueAt"].startswith("2026-12-22"))
    assert client.post(
        f"/api/deadlines/{card['id']}/resolve", headers=auth("bob"),
        json={"chosenDueAt": chosen["dueAt"], "chosenDeadlineId": chosen["deadlineId"]},
    ).status_code == 403

    res = client.post(
        f"/api/deadlines/{card['id']}/resolve", headers=auth("alice"),
        json={"chosenDueAt": chosen["dueAt"], "chosenTitle": chosen["title"],
              "chosenDeadlineId": chosen["deadlineId"]},
    )
    assert res.status_code == 200, res.text
    assert res.json()["deadline"]["status"] == "confirmed"
    assert res.json()["deadline"]["dueAt"].startswith("2026-12-22")
    assert len(res.json()["supersededIds"]) == 1
    assert res.json()["membersSynced"] >= 1

    # Queue clears, competing date is superseded, members were told + resynced.
    assert client.get("/api/tracker/conflicts", headers=auth("alice")).json()["conflicts"] == []
    statuses = {d["status"] for d in db.all("deadlines").values()}
    assert statuses == {"confirmed", "superseded"}
    bob_notifs = client.get("/api/tracker/notifications", headers=auth("bob")).json()["notifications"]
    assert any(n.get("kind") == "deadline_resolved" for n in bob_notifs)
    assert db.collection("plans").document("bob").get().exists


def test_self_declared_cr_role_grants_nothing(client, db, tracker_setup):
    from app.agents.section_sync import is_section_cr

    assert is_section_cr({"crUid": None}, "bob", "cr") is False
    assert is_section_cr({"crUid": "alice"}, "bob", "cr") is False
    assert is_section_cr({"crUid": "alice"}, "alice", "student") is True
    assert is_section_cr({"crUid": None}, "bob", "university_admin") is True

    _make_conflict(client, db)
    db.collection("users").document("dave").update({"role": "cr"})
    card = client.get("/api/tracker/conflicts", headers=auth("dave")).json()["conflicts"][0]
    assert card["canResolve"] is False
    assert client.post(
        f"/api/sections/{SECTION}/deadlines/publish", headers=auth("dave"),
        json={"deadlines": [{"title": "Quiz 9", "type": "quiz",
                             "courseId": "CS2001", "dueAt": "2026-12-25"}]},
    ).status_code == 403


def test_no_cr_queue_explains_claim_path(client, db, tracker_setup):
    section_ref = (
        db.collection("universities").document(UNI)
        .collection("sections").document(SECTION)
    )
    section_ref.update({"crUid": None})
    res = _make_conflict(client, db)
    assert res.json()["crNotified"]["hasCr"] is False
    assert "claim" in res.json()["noCrGuidance"]

    card = client.get("/api/tracker/conflicts", headers=auth("alice")).json()["conflicts"][0]
    assert card["hasCr"] is False and card["canResolve"] is False
    guidance = card["noCrGuidance"]
    assert "3 classmate approvals" in guidance
    assert "cannot approve their own claim" in guidance

    # Even a self-declared cr role cannot publish while no CR is approved.
    assert client.post(
        f"/api/sections/{SECTION}/deadlines/publish", headers=auth("alice"),
        json={"deadlines": [{"title": "Quiz 9", "type": "quiz",
                             "courseId": "CS2001", "dueAt": "2026-12-25"}]},
    ).status_code == 403
    audiences = client.get("/api/tracker/deadlines", headers=auth("alice")).json()["audiences"]
    assert all(a["canPublish"] is False for a in audiences)
    assert all(a["noCrGuidance"] for a in audiences)


def test_cr_conflict_email_only_on_opt_in(client, db, tracker_setup, monkeypatch):
    from app.services import email_auth

    sent = []

    async def fake_send(settings, recipient, name, conflicts):
        sent.append((recipient, conflicts))

    monkeypatch.setattr(email_auth, "smtp_is_configured", lambda settings: True)
    monkeypatch.setattr(email_auth, "send_conflict_alert_email", fake_send)

    # Default off: in-app only.
    _make_conflict(client, db)
    assert sent == []

    db.collection("users").document("alice").update({"emailConflictAlerts": True})
    res = _propose(client, "erin", "2026-12-24T10:00:00", title="Quiz 3")
    assert res.status_code == 200
    # Quiz 3 has no competing date yet; add one to trigger the alert.
    res = _propose(client, "bob", "2026-12-26T10:00:00", title="Quiz 3")
    assert res.json()["crNotified"]["email"] is True
    assert sent and sent[0][0] == "alice@nu.edu.pk"


# ---------------------------------------------------------------- UF-P1-03

def test_edited_and_manual_deadline_share_confirmation_flow(client, db, tracker_setup, stubs):
    res = _propose(
        client, "bob", "2026-12-21T11:30:00", title="Quiz 2 (corrected)",
        sourceText="Quiz 2 on Monday, covering AVL trees.",
    )
    assert res.status_code == 200, res.text
    deadline = res.json()["deadlines"][0]
    assert deadline["status"] == "unconfirmed"  # same confirmation flow
    assert deadline["title"] == "Quiz 2 (corrected)"
    assert deadline["sourceText"].startswith("Quiz 2 on Monday")

    # Unknown course for this tenant is rejected with guidance.
    bad = _propose(client, "bob", "2026-12-21", course="XX9999")
    assert bad.status_code == 400 and "Unknown course" in bad.json()["detail"]

    # Moderation blocks abusive shared deadline text.
    from app.agents.moderation import ModerationResult

    stubs.moderation = ModerationResult(decision="block", reason="Spam.")
    blocked = _propose(client, "bob", "2026-12-21", title="Buy followers now")
    assert blocked.status_code == 400

    # Extraction returns the source for side-by-side review.
    stubs.moderation = ModerationResult(decision="allow", reason="Safe.")
    extracted = client.post(
        "/api/tracker/extract", headers=auth("bob"),
        json={"text": "Quiz 2 for CS2001 is on Friday at 10 AM."},
    )
    assert extracted.status_code == 200
    assert "Quiz 2 for CS2001" in extracted.json()["sourceText"]
    assert extracted.json()["aiBudget"]["remaining"] is not None


# ---------------------------------------------------------------- UF-P1-07

@pytest.fixture
def exam_setup(db, monkeypatch):
    from app.agents import exam_prep

    async def fake_exam_prep(*, course_label, exam_title, exam_date, today_iso,
                             passages, weak_topics, user_id):
        return ExamPrepResult(
            summary=f"Plan for {exam_title}",
            revisionDays=[
                ExamPrepDay(day=1, date=today_iso, focusTopic="AVL", activities=["Review"]),
                ExamPrepDay(day=2, date=exam_date, focusTopic="Heaps", activities=["Quiz"]),
            ],
            dailyQuiz=[QuizQuestion(id="q1", question="Balance?", options=["-1..1", "9"],
                                    correctIndex=0, topic="AVL")],
        )

    monkeypatch.setattr(exam_prep, "run", fake_exam_prep)


def test_weak_topics_per_course_and_clearing(client, db):
    def attempt(cid, created, breakdown):
        ref = db.collection("quizAttempts").document()
        ref.set({"id": ref.id, "uid": "bob", "uniId": UNI, "courseId": cid,
                 "createdAt": created, "breakdown": breakdown,
                 "weakTopics": [b["topic"] for b in breakdown if not b["correct"]]})

    attempt("CS2001", "2026-12-01T00:00:00", [
        {"topic": "AVL Rotations", "correct": False},
        {"topic": "Heaps", "correct": False},
    ])
    attempt("CS2005", "2026-12-02T00:00:00", [{"topic": "Joins", "correct": False}])
    attempt("CS2001", "2026-12-03T00:00:00", [{"topic": "Heaps", "correct": True}])
    # Another student's attempt never leaks in.
    ref = db.collection("quizAttempts").document()
    ref.set({"uid": "alice", "uniId": UNI, "courseId": "CS2001",
             "createdAt": "2026-12-04", "breakdown": [{"topic": "Secret", "correct": False}]})

    courses = client.get("/api/study/weak-topics", headers=auth("bob")).json()["courses"]
    by_course = {c["courseId"]: [t["topic"] for t in c["topics"]] for c in courses}
    assert by_course == {"CS2001": ["AVL Rotations"], "CS2005": ["Joins"]}
    topic = courses[0]["topics"][0]
    assert "topic=AVL" in topic["requizHref"] and topic["planHref"] == "calendar.html#plan"


def test_exam_prefill_from_confirmed_calendar_and_revision_tracking(
    client, db, tracker_setup, exam_setup
):
    future = (date.today() + timedelta(days=14)).isoformat()
    db.collection("deadlines").document("exam-1").set({
        "id": "exam-1", "uniId": UNI, "sectionId": SECTION, "courseId": "CS2001",
        "title": "CS2001 Midterm", "type": "midterm", "dueAt": future,
        "status": "confirmed", "confirmations": ["alice"], "createdBy": "alice",
    })
    db.collection("deadlines").document("exam-2").set({
        "id": "exam-2", "uniId": UNI, "sectionId": SECTION, "courseId": "CS2001",
        "title": "Unconfirmed Final", "type": "final", "dueAt": future,
        "status": "unconfirmed", "confirmations": ["bob"], "createdBy": "bob",
    })

    listed = client.get("/api/study/exam-prep", headers=auth("bob")).json()
    assert [e["deadlineId"] for e in listed["confirmedExams"]] == ["exam-1"]

    # Mismatched link is rejected.
    bad = client.post("/api/study/exam-prep", headers=auth("bob"), json={
        "courseId": "CS2001", "examTitle": "CS2001 Midterm",
        "examDate": (date.today() + timedelta(days=20)).isoformat(),
        "deadlineId": "exam-1",
    })
    assert bad.status_code == 400

    res = client.post("/api/study/exam-prep", headers=auth("bob"), json={
        "courseId": "CS2001", "examTitle": "CS2001 Midterm",
        "examDate": future, "deadlineId": "exam-1",
    })
    assert res.status_code == 200, res.text
    plan = res.json()["examPlan"]
    assert plan["deadlineId"] == "exam-1" and plan["completedDays"] == 0

    toggled = client.patch(
        f"/api/study/exam-prep/{plan['id']}/days/1", headers=auth("bob"),
        json={"done": True},
    )
    assert toggled.status_code == 200
    assert toggled.json()["examPlan"]["completedDays"] == 1
    assert toggled.json()["examPlan"]["totalDays"] == 2
    # Another student cannot touch the plan.
    assert client.patch(
        f"/api/study/exam-prep/{plan['id']}/days/2", headers=auth("alice"),
        json={"done": True},
    ).status_code == 404


# ---------------------------------------------------------------- UF-P1-08

@pytest.fixture
def group_setup(db, monkeypatch):
    db.collection("users").document("alice").update(
        {"name": "Alice", "sectionIds": [SECTION]})
    db.collection("users").document("bob").update(
        {"name": "Bob", "sectionIds": [SECTION]})
    db.collection("universities").document(UNI).collection("sections").document(SECTION).set({
        "id": SECTION, "uniId": UNI, "courseId": "CS2001", "crUid": "alice",
        "members": ["alice", "bob"],
    })
    from app.agents import group_project_manager, planner, reminder
    from app.models.tracker import PlannerResult, ReminderResult

    async def fake_split(parts, *, members, due_at, today_iso, user_id):
        return GroupSplitResult(
            summary="Split.", riskLevel="low", riskReason="",
            tasks=[
                PlannedGroupTask(id="gt-1", title="Build engine", ownerUid="alice",
                                 ownerName="Alice", dueAt=due_at, estimatedHours=2),
                PlannedGroupTask(id="gt-2", title="Design UI", ownerUid="bob",
                                 ownerName="Bob", dueAt=due_at, estimatedHours=2),
            ],
        )

    async def fake_planner(deadlines, courses, weak, today, uid):
        return PlannerResult(summary="Plan.", tasks=[])

    async def fake_reminder(deadlines, tasks, today, uid):
        return ReminderResult(reminders=[])

    monkeypatch.setattr(group_project_manager, "run", fake_split)
    monkeypatch.setattr(planner, "run", fake_planner)
    monkeypatch.setattr(reminder, "run", fake_reminder)


def _group(client):
    today = date.today().isoformat()
    res = client.post("/api/groups", headers=auth("alice"), json={
        "name": "DSA Team", "sectionId": SECTION,
        "memberEmails": ["bob@nu.edu.pk"], "dueAt": today,
    })
    assert res.status_code == 200, res.text
    gid = res.json()["group"]["id"]
    # Consent: bob accepts his pending invite before the split assigns him work.
    accepted = client.post(f"/api/groups/{gid}/invite/accept", headers=auth("bob"))
    assert accepted.status_code == 200, accepted.text
    split = client.post(f"/api/groups/{gid}/split", headers=auth("alice"),
                        json={"briefText": "Build it."})
    assert split.status_code == 200, split.text
    return gid


def test_group_task_editing_add_delete_and_resplit_preserves_done(client, db, group_setup):
    gid = _group(client)

    edited = client.patch(f"/api/groups/{gid}/tasks/gt-2", headers=auth("bob"), json={
        "title": "Design UI v2", "ownerUid": "bob",
        "dueAt": date.today().isoformat(), "estimatedHours": 3,
    })
    assert edited.status_code == 200
    assert edited.json()["task"]["title"] == "Design UI v2"
    # Owner must be a member; bad dates rejected.
    assert client.patch(f"/api/groups/{gid}/tasks/gt-2", headers=auth("bob"),
                        json={"ownerUid": "carol"}).status_code == 400
    assert client.patch(f"/api/groups/{gid}/tasks/gt-2", headers=auth("bob"),
                        json={"dueAt": "next friday"}).status_code == 400

    added = client.post(f"/api/groups/{gid}/tasks", headers=auth("bob"), json={
        "title": "Write report", "ownerUid": "bob", "dueAt": date.today().isoformat(),
    })
    assert added.status_code == 200
    added_id = added.json()["task"]["id"]
    # Non-owner non-creator cannot delete someone else's task.
    assert client.delete(f"/api/groups/{gid}/tasks/gt-1",
                         headers=auth("bob")).status_code == 403
    assert client.delete(f"/api/groups/{gid}/tasks/{added_id}",
                         headers=auth("bob")).status_code == 200

    # Done work survives a re-split and is not duplicated.
    client.patch(f"/api/groups/{gid}/tasks/gt-1", headers=auth("alice"),
                 json={"status": "done"})
    resplit = client.post(f"/api/groups/{gid}/split", headers=auth("alice"),
                          json={"briefText": "Build it again."})
    assert resplit.status_code == 200
    assert resplit.json()["preservedDone"] == 1
    tasks = client.get(f"/api/groups/{gid}", headers=auth("alice")).json()["tasks"]
    done = [t for t in tasks if t["status"] == "done"]
    assert len(done) == 1 and done[0]["title"] == "Build engine"
    assert len([t for t in tasks if t["title"] == "Build engine"]) == 1


def test_group_tasks_in_personal_plan_and_reminders(client, db, group_setup):
    gid = _group(client)
    rebuilt = client.post("/api/tracker/plan/rebuild", headers=auth("bob"))
    assert rebuilt.status_code == 200, rebuilt.text
    tasks = rebuilt.json()["plan"]["tasks"]
    group_tasks = [t for t in tasks if t.get("source") == "group"]
    assert len(group_tasks) == 1 and "Design UI" in group_tasks[0]["title"]

    notifs = client.get("/api/tracker/notifications", headers=auth("bob")).json()["notifications"]
    assert any(n.get("groupTaskId") == "gt-2" for n in notifs)
    # Rebuilding again does not duplicate the group reminder.
    client.post("/api/tracker/plan/rebuild", headers=auth("bob"))
    notifs = client.get("/api/tracker/notifications", headers=auth("bob")).json()["notifications"]
    assert len([n for n in notifs if n.get("groupTaskId") == "gt-2"]) == 1

    # Ticking the plan task completes the group task.
    plan_task_id = group_tasks[0]["id"]
    toggled = client.patch(f"/api/tracker/plan/tasks/{plan_task_id}",
                           headers=auth("bob"), json={"done": True})
    assert toggled.status_code == 200
    group = client.get(f"/api/groups/{gid}", headers=auth("bob")).json()
    assert next(t for t in group["tasks"] if t["id"] == "gt-2")["status"] == "done"


# ---------------------------------------------------------------- UF-P1-11

def test_activity_filters_reasons_and_deep_links(client, db):
    from app.agents.runs import record_run

    record_run(db, uid="bob", uni_id=UNI, agent="Organizer", trigger="vault.ingest.file",
               input_summary="file", output_summary="Filed", item_id="item-1",
               undo={"type": "vault.refile", "itemId": "item-1", "before": {}})
    record_run(db, uid="bob", uni_id=UNI, agent="Section Sync",
               trigger="section.deadlines.propose", input_summary="Quiz",
               output_summary="Posted")
    record_run(db, uid="alice", uni_id=UNI, agent="Planner", trigger="plan.rebuild",
               input_summary="x", output_summary="y")

    all_runs = client.get("/api/agents/runs", headers=auth("bob")).json()
    assert set(all_runs["agents"]) == {"Organizer", "Section Sync"}
    assert set(all_runs["types"]) == {"Vault filing", "Deadlines"}

    filtered = client.get("/api/agents/runs?agent=Section%20Sync",
                          headers=auth("bob")).json()["runs"]
    assert len(filtered) == 1
    run = filtered[0]
    assert "cannot be undone" in run["nonReversibleReason"]
    assert "classmate confirmations or your CR" in run["nonReversibleReason"]
    assert run["deepLink"]["href"] == "calendar.html#deadlines"

    by_type = client.get("/api/agents/runs?type=Vault%20filing",
                         headers=auth("bob")).json()["runs"]
    assert len(by_type) == 1
    assert by_type[0]["nonReversibleReason"] is None
    assert by_type[0]["deepLink"]["href"] == "vault.html?item=item-1"


# ---------------------------------------------------------------- UF-P1-12

def test_ai_budget_hint_and_429_reset_wording(client, db, tracker_setup, monkeypatch):
    from app.config import get_settings
    from app.rate_limit import budget_status, check_rate_limit, reset_rate_limits

    reset_rate_limits()
    check_rate_limit("bob", 3, 600, now=1000.0)
    status = budget_status("bob", 3, 600, now=1001.0)
    assert status["remaining"] == 2 and "About 2 of 3" in status["note"]
    reset_rate_limits()

    budget = client.get("/api/limits/ai", headers=auth("bob")).json()
    assert budget["aiBudget"]["note"]
    assert "free tiers" in budget["quotaNote"]

    monkeypatch.setattr(get_settings(), "llm_rate_limit_requests", 1)
    monkeypatch.setattr(get_settings(), "llm_rate_limit_window_seconds", 600)
    reset_rate_limits()
    first = client.post("/api/tracker/extract", headers=auth("bob"),
                        json={"text": "Quiz tomorrow"})
    assert first.status_code == 200
    second = client.post("/api/tracker/extract", headers=auth("bob"),
                         json={"text": "Quiz tomorrow"})
    assert second.status_code == 429
    assert "seconds" in second.json()["detail"]
    assert "Nothing was lost" in second.json()["detail"]
    assert second.headers.get("Retry-After")
    reset_rate_limits()


def test_failed_ingest_queues_and_retries(client, db, fake_storage, stubs):
    from app.services.gemini import GeminiUnavailableError
    from tests.test_vault_api import upload

    stubs.organizer_error = GeminiUnavailableError("quota")
    body = client.post("/api/vault/ingest", json=upload(fake_storage),
                       headers=auth("alice")).json()
    assert body["item"]["status"] == "queued_retry"
    assert body["ingestRetry"]["nextRetryAt"]
    queued_id = body["item"]["id"]
    queue = db.all("ingestRetryQueue")[queued_id]
    assert queue["status"] == "queued" and queue["attempts"] == 1

    # Another student cannot retry it.
    assert client.post(f"/api/vault/items/{queued_id}/retry-ingest",
                       headers=auth("bob")).status_code == 404

    stubs.organizer_error = None
    retried = client.post(f"/api/vault/items/{queued_id}/retry-ingest",
                          headers=auth("alice"))
    assert retried.status_code == 200, retried.text
    assert retried.json()["item"]["status"] == "ready"
    assert queued_id not in db.all("vaultItems")
    assert queued_id not in db.all("ingestRetryQueue")


def test_ingest_retry_queue_job_processes_due_items(client, db, fake_storage, stubs, monkeypatch):
    from app.config import get_settings
    from app.services.gemini import GeminiUnavailableError
    from tests.test_vault_api import upload

    stubs.organizer_error = GeminiUnavailableError("quota")
    body = client.post("/api/vault/ingest", json=upload(fake_storage),
                       headers=auth("alice")).json()
    queued_id = body["item"]["id"]
    db.collection("ingestRetryQueue").document(queued_id).update(
        {"nextRetryAt": "2020-01-01T00:00:00+00:00"})
    stubs.organizer_error = None

    secret = "test-scheduler-secret-123"
    monkeypatch.setattr(get_settings(), "scheduler_secret", secret)
    res = client.post("/api/jobs/ingest-retry", headers={"X-Scheduler-Secret": secret})
    assert res.status_code == 200, res.text
    assert res.json()["succeeded"] == 1
    assert queued_id not in db.all("ingestRetryQueue")


# ---------------------------------------------------------------- UF-P2-04

def test_clash_warning_names_what_to_start_early(client, db, tracker_setup):
    soon = (date.today() + timedelta(days=2)).isoformat()
    for idx, (title, dtype) in enumerate(
        [("Midterm", "midterm"), ("Quiz 4", "quiz"), ("Lab report", "lab")]
    ):
        db.collection("deadlines").document(f"clash-{idx}").set({
            "id": f"clash-{idx}", "uniId": UNI, "sectionId": SECTION,
            "courseId": "CS2001", "title": title, "type": dtype,
            "dueAt": soon, "status": "confirmed", "confirmations": ["alice"],
        })
    warnings = client.get("/api/tracker/deadlines",
                          headers=auth("bob")).json()["clashWarnings"]
    assert len(warnings) == 1
    assert warnings[0]["startEarly"]["title"] == "Midterm"
    assert "Start Midterm" in warnings[0]["message"]
    assert warnings[0]["startEarly"]["startBy"] < soon


def test_academic_guidance_manual_inputs_only(client, db):
    empty = client.get("/api/tracker/academic-guidance", headers=auth("bob")).json()
    assert empty["hasData"] is False and empty["attendance"] == []
    assert "does not read your university" in empty["sourceNote"]

    saved = client.put("/api/tracker/academic-guidance", headers=auth("bob"), json={
        "attendance": [{"courseId": "CS2001", "attended": 18, "total": 20, "targetPct": 75}],
        "gpa": {"current": 3.0, "target": 3.2, "creditsDone": 60, "creditsNext": 15},
    })
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["attendance"][0]["pct"] == 90.0
    assert body["attendance"][0]["canMiss"] == 4
    assert body["gpa"]["neededNextTerm"] == 4.0
    assert body["gpa"]["reachable"] is True

    # Impossible or foreign inputs are rejected, never silently fixed.
    assert client.put("/api/tracker/academic-guidance", headers=auth("bob"), json={
        "attendance": [{"courseId": "CS2001", "attended": 21, "total": 20}],
    }).status_code == 400
    assert client.put("/api/tracker/academic-guidance", headers=auth("bob"), json={
        "attendance": [{"courseId": "CS2005", "attended": 1, "total": 2}],
    }).status_code == 400
