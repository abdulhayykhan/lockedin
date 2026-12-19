"""P0 user-flow fixes: activation, contributor credit, coverage, email
reminders (opt-in + dedupe), and tenant-safe group invite links."""

import asyncio
from datetime import date, timedelta

from tests.conftest import UNI, auth


def _vault_item(db, item_id, *, uid, visibility="private", course_id="CS2001",
                section_id=None, uni_id=UNI, week=5, category="lecture", pinned=False):
    db.collection("vaultItems").document(item_id).set(
        {
            "id": item_id,
            "uid": uid,
            "uniId": uni_id,
            "kind": "note",
            "courseId": course_id,
            "week": week,
            "title": f"Item {item_id}",
            "category": category,
            "visibility": visibility,
            "sectionId": section_id,
            "pinned": pinned,
            "summary": "Summary",
            "createdAt": "2026-12-01T00:00:00+00:00",
        }
    )


def _section(db):
    db.collection("users").document("alice").update(
        {"name": "Alice Ahmed", "sectionIds": ["BSCS-3A-CS2001"]}
    )
    db.collection("users").document("bob").update(
        {"name": "Bob Bilal", "sectionIds": ["BSCS-3A-CS2001"]}
    )
    db.collection("universities").document(UNI).collection("sections").document(
        "BSCS-3A-CS2001"
    ).set(
        {
            "id": "BSCS-3A-CS2001",
            "uniId": UNI,
            "courseId": "CS2001",
            "courseCode": "CS2001",
            "members": ["alice", "bob"],
        }
    )


# --------------------------------------------------------------- activation


def test_activation_checklist_progress_from_real_data(client, db):
    _section(db)
    _vault_item(db, "shared-1", uid="bob", visibility="section", section_id="BSCS-3A-CS2001")
    _vault_item(db, "own-1", uid="alice")
    db.collection("deadlines").document("dl-1").set(
        {
            "id": "dl-1", "uniId": UNI, "sectionId": "BSCS-3A-CS2001",
            "courseId": "CS2001", "title": "Quiz 2", "type": "quiz",
            "dueAt": "2026-12-20", "status": "confirmed",
        }
    )
    body = client.get("/api/dashboard/activation", headers=auth("alice")).json()
    steps = {s["id"]: s for s in body["steps"]}
    assert steps["section-material"]["done"] is True
    assert steps["add-material"]["done"] is True
    assert [step["id"] for step in body["steps"]] == [
        "section-material", "add-material", "ask-tutor", "add-api-key",
    ]
    assert "add-deadline" not in steps
    assert steps["ask-tutor"]["done"] is False
    assert steps["add-api-key"]["done"] is False
    assert steps["add-api-key"]["href"] == "/profile#ai-assistant"
    assert body["completedCount"] == 2
    assert body["totalCount"] == 4
    assert body["nextStepId"] == "ask-tutor"
    assert body["counts"] == {
        "ownItems": 1, "sharedItems": 1, "deadlines": 1, "apiKeyConnected": False,
    }
    assert body["emailDeadlineReminders"] is False


def test_activation_counts_own_section_shared_material(client, db):
    # Regression: the section's main contributor saw "Nothing shared yet"
    # because only classmates' shared files counted.
    _section(db)
    for index in range(3):
        _vault_item(
            db, f"own-shared-{index}", uid="alice", visibility="section",
            section_id="BSCS-3A-CS2001",
        )
    _vault_item(db, "own-private", uid="alice", visibility="private")
    body = client.get("/api/dashboard/activation", headers=auth("alice")).json()
    steps = {s["id"]: s for s in body["steps"]}
    assert steps["section-material"]["done"] is True
    assert "3 item(s) you shared" in steps["section-material"]["detail"]
    assert "Nothing shared yet" not in steps["section-material"]["detail"]
    assert body["counts"] == {
        "ownItems": 4, "sharedItems": 3, "deadlines": 0, "apiKeyConnected": False,
    }


def test_activation_empty_state_next_action_is_add_material(client, db):
    _section(db)
    # Another tenant's shared item must not count as section material.
    _vault_item(db, "other-uni", uid="carol", visibility="public", uni_id="ned-uet")
    # A classmate's private item must not count either.
    _vault_item(db, "bob-private", uid="bob", visibility="private")
    body = client.get("/api/dashboard/activation", headers=auth("alice")).json()
    assert body["completedCount"] == 0
    assert body["nextStepId"] == "add-material"
    assert body["counts"]["sharedItems"] == 0


def test_activation_api_key_step_done_when_primary_connected(client, db):
    _section(db)
    db.collection("byokKeys").document("alice").set(
        {"provider": "gemini", "ciphertext": "encrypted-value"}
    )
    body = client.get("/api/dashboard/activation", headers=auth("alice")).json()
    steps = {s["id"]: s for s in body["steps"]}
    assert steps["add-api-key"]["done"] is True
    assert "gemini key is connected" in steps["add-api-key"]["detail"]
    assert steps["add-api-key"]["actionLabel"] == "Manage API key"
    assert body["counts"]["apiKeyConnected"] is True
    assert "encrypted-value" not in str(body)


# ---------------------------------------------------------- contributor credit


def test_section_items_carry_contributor_and_pinned(client, db):
    _section(db)
    _vault_item(db, "shared-1", uid="bob", visibility="section",
                section_id="BSCS-3A-CS2001", pinned=True)
    body = client.get("/api/sections/BSCS-3A-CS2001", headers=auth("alice")).json()
    item = body["sharedItems"][0]
    assert item["contributorName"] == "Bob Bilal"
    assert item["pinned"] is True
    assert body["pastPapers"] == []


def test_contributor_hidden_when_profile_private(client, db):
    _section(db)
    db.collection("users").document("bob").update(
        {"privacy": {"profileVisibility": "private"}}
    )
    _vault_item(db, "shared-1", uid="bob", visibility="section", section_id="BSCS-3A-CS2001")
    body = client.get("/api/sections/BSCS-3A-CS2001", headers=auth("alice")).json()
    assert "contributorName" not in body["sharedItems"][0]
    # The owner still sees their own credit in their vault list.
    own = client.get("/api/vault/items", headers=auth("bob")).json()["items"]
    assert own[0]["contributorName"] == "Bob Bilal"


def test_private_items_of_others_never_named_or_listed(client, db):
    _section(db)
    _vault_item(db, "bob-private", uid="bob", visibility="private")
    body = client.get("/api/sections/BSCS-3A-CS2001", headers=auth("alice")).json()
    assert body["sharedItems"] == []


# ----------------------------------------------------------------- coverage


def test_study_coverage_counts_accessible_only(client, db):
    _section(db)
    _vault_item(db, "own-1", uid="alice", week=5)
    _vault_item(db, "shared-1", uid="bob", visibility="section",
                section_id="BSCS-3A-CS2001", week=6, category="slides")
    _vault_item(db, "bob-private", uid="bob", visibility="private")
    _vault_item(db, "other-section", uid="bob", visibility="section",
                section_id="BSCS-3B-CS2001")
    _vault_item(db, "other-uni", uid="carol", visibility="public", uni_id="ned-uet")
    body = client.get("/api/study/coverage", headers=auth("alice")).json()
    courses = {c["courseId"]: c for c in body["courses"]}
    assert courses["CS2001"]["totalItems"] == 2
    assert courses["CS2001"]["ownItems"] == 1
    assert courses["CS2001"]["sharedItems"] == 1
    assert courses["CS2001"]["weeksCovered"] == [5, 6]
    assert courses["CS2001"]["hasMaterial"] is True
    assert courses["CS2005"]["totalItems"] == 0
    assert courses["CS2005"]["hasMaterial"] is False
    assert body["coursesWithMaterial"] == 1
    assert body["totalCourses"] == 2


# ------------------------------------------------------------ email reminders


def _deadline(db, deadline_id, due, *, status="confirmed"):
    db.collection("deadlines").document(deadline_id).set(
        {
            "id": deadline_id, "uniId": UNI, "sectionId": "BSCS-3A-CS2001",
            "courseId": "CS2001", "title": f"Deadline {deadline_id}", "type": "quiz",
            "dueAt": due, "status": status,
        }
    )


def test_email_reminders_opt_in_dedupe_and_window(client, db):
    from app.services import tracker_service

    _section(db)
    today = date(2026, 12, 13)
    _deadline(db, "soon", (today + timedelta(days=2)).isoformat())
    _deadline(db, "later", (today + timedelta(days=10)).isoformat())
    _deadline(db, "unconfirmed", (today + timedelta(days=1)).isoformat(), status="unconfirmed")
    _deadline(db, "conflict", (today + timedelta(days=1)).isoformat(), status="conflict")

    sent = []

    async def fake_mailer(settings, recipient, name, deadlines):
        sent.append((recipient, [d["id"] for d in deadlines]))

    profile = db.collection("users").document("alice").get().to_dict()
    # Default off: nothing sent even though a deadline is due soon.
    result = asyncio.run(
        tracker_service.send_email_deadline_reminders(
            db, uid="alice", profile=profile, settings=None,
            mailer=fake_mailer, today=today.isoformat(),
        )
    )
    assert result == {"sent": False, "reason": "not_opted_in", "deadlineIds": []}
    assert sent == []

    profile["emailDeadlineReminders"] = True
    result = asyncio.run(
        tracker_service.send_email_deadline_reminders(
            db, uid="alice", profile=profile, settings=None,
            mailer=fake_mailer, today=today.isoformat(),
        )
    )
    assert result["sent"] is True
    assert result["deadlineIds"] == ["soon"]
    assert sent == [("alice@nu.edu.pk", ["soon"])]

    # Second run: dedupe marker stops a repeat email for the same deadline.
    result = asyncio.run(
        tracker_service.send_email_deadline_reminders(
            db, uid="alice", profile=profile, settings=None,
            mailer=fake_mailer, today=today.isoformat(),
        )
    )
    assert result == {"sent": False, "reason": "nothing_new", "deadlineIds": []}
    assert len(sent) == 1


def test_email_reminder_failure_writes_no_marker(client, db):
    from app.services import tracker_service

    _section(db)
    today = date(2026, 12, 13)
    _deadline(db, "soon", (today + timedelta(days=1)).isoformat())
    profile = db.collection("users").document("alice").get().to_dict()
    profile["emailDeadlineReminders"] = True

    async def failing_mailer(settings, recipient, name, deadlines):
        raise RuntimeError("SMTP down")

    try:
        asyncio.run(
            tracker_service.send_email_deadline_reminders(
                db, uid="alice", profile=profile, settings=None,
                mailer=failing_mailer, today=today.isoformat(),
            )
        )
        raise AssertionError("expected mailer failure to propagate")
    except RuntimeError:
        pass
    assert db.all("emailReminderMarkers") == {}


def test_profile_email_reminder_setting_round_trip(client, db):
    _section(db)
    res = client.patch(
        "/api/social/profile", headers=auth("alice"),
        json={"emailDeadlineReminders": True},
    )
    assert res.status_code == 200, res.text
    assert res.json()["profile"]["emailDeadlineReminders"] is True
    body = client.get("/api/dashboard/activation", headers=auth("alice")).json()
    assert body["emailDeadlineReminders"] is True


def test_reminder_job_sends_email_only_to_opted_in(client, db, tracker_setup, monkeypatch):
    from app.config import get_settings
    from app.services import email_auth

    today = date.today()
    _deadline(db, "soon", (today + timedelta(days=1)).isoformat())
    db.collection("users").document("alice").update({"emailDeadlineReminders": True})
    settings = get_settings()
    secret = "test-scheduler-secret-0123456789"
    monkeypatch.setattr(settings, "scheduler_secret", secret)
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.test")
    monkeypatch.setattr(settings, "smtp_user", "sender@example.test")
    monkeypatch.setattr(settings, "smtp_password", "not-a-real-password")

    sent = []

    async def fake_send(settings_, recipient, name, deadlines):
        sent.append((recipient, [d["id"] for d in deadlines]))

    monkeypatch.setattr(email_auth, "send_deadline_reminder_email", fake_send)
    res = client.post("/api/jobs/reminder", headers={"X-Scheduler-Secret": secret})
    assert res.status_code == 200, res.text
    assert res.json()["emailRemindersSent"] == 1
    assert sent == [("alice@nu.edu.pk", ["soon"])]


# ------------------------------------------------------------- invite links


def _make_group(client, db):
    _section(db)
    res = client.post(
        "/api/groups", headers=auth("alice"),
        json={"name": "Graph Team", "sectionId": "BSCS-3A-CS2001", "memberEmails": []},
    )
    assert res.status_code == 200, res.text
    return res.json()["group"]["id"]


def _invite_token(client, group_id, uid="alice"):
    res = client.post(f"/api/groups/{group_id}/invite-link", headers=auth(uid))
    assert res.status_code == 200, res.text
    path = res.json()["invitePath"]
    assert path.startswith("/groups?invite=")
    return path.split("invite=", 1)[1], res.json()


def test_group_invite_link_join_same_university(client, db):
    group_id = _make_group(client, db)
    token, body = _invite_token(client, group_id)
    assert body["expiresInDays"] == 7
    # Raw token is never stored.
    assert token not in str(db.all("groupInviteLinks"))

    res = client.post("/api/groups/invite/accept", headers=auth("bob"), json={"token": token})
    assert res.status_code == 200, res.text
    assert res.json()["alreadyMember"] is False
    assert "bob" in res.json()["group"]["members"]
    # Idempotent for an existing member.
    res = client.post("/api/groups/invite/accept", headers=auth("bob"), json={"token": token})
    assert res.json()["alreadyMember"] is True


def test_group_invite_link_cross_tenant_denied(client, db):
    group_id = _make_group(client, db)
    token, _ = _invite_token(client, group_id)
    res = client.post("/api/groups/invite/accept", headers=auth("carol"), json={"token": token})
    assert res.status_code == 403
    group = db.collection("groups").document(group_id).get().to_dict()
    assert "carol" not in group["members"]


def test_group_invite_link_revoke_and_expiry(client, db):
    group_id = _make_group(client, db)
    token, _ = _invite_token(client, group_id)
    res = client.post(
        f"/api/groups/{group_id}/invite-link/revoke", headers=auth("alice"), json={}
    )
    assert res.json()["revoked"] == 1
    res = client.post("/api/groups/invite/accept", headers=auth("bob"), json={"token": token})
    assert res.status_code == 404

    token2, _ = _invite_token(client, group_id)
    for path, doc in list(db.docs.items()):
        if len(path) == 2 and path[0] == "groupInviteLinks" and not doc.get("revoked"):
            db.collection(path[0]).document(path[1]).update(
                {"expiresAt": "2020-01-01T00:00:00+00:00"}
            )
    res = client.post("/api/groups/invite/accept", headers=auth("bob"), json={"token": token2})
    assert res.status_code == 410


def test_group_invite_link_requires_membership_to_create(client, db):
    group_id = _make_group(client, db)
    res = client.post(f"/api/groups/{group_id}/invite-link", headers=auth("bob"))
    assert res.status_code == 403
    res = client.post(
        "/api/groups/invite/accept", headers=auth("bob"), json={"token": "x" * 32}
    )
    assert res.status_code == 404
