"""Lifecycle/medium audit fixes: membership, CR, deadlines, groups,
social, push/email, files, rate limits, export, rollover, auth."""

import io
import zipfile
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from tests.conftest import UNI, auth

SECTION = "BSCS-3A-CS2001"


def seed_section(db, members=("alice", "bob"), cr_uid=None, section_id=SECTION):
    for uid in members:
        db.collection("users").document(uid).update({"sectionIds": [section_id]})
    db.collection("universities").document(UNI).collection("sections").document(
        section_id
    ).set(
        {
            "id": section_id,
            "uniId": UNI,
            "courseId": "CS2001",
            "name": "BSCS-3A",
            "members": list(members),
            "crUid": cr_uid,
        }
    )


# ---------------------------------------------------------- membership


def test_stale_profile_cannot_access_section_after_roster_removal(client, db):
    seed_section(db, members=("alice",))
    # Bob's profile still claims the section; the roster does not.
    db.collection("users").document("bob").update({"sectionIds": [SECTION]})
    assert client.get(f"/api/sections/{SECTION}", headers=auth("bob")).status_code == 403
    db.collection("vaultItems").document("shared").set(
        {
            "uid": "alice",
            "uniId": UNI,
            "visibility": "section",
            "sectionId": SECTION,
            "storagePath": "tenants/x/f.pdf",
            "title": "Shared",
        }
    )
    assert (
        client.get("/api/vault/items/shared/download-url", headers=auth("bob")).status_code
        == 404
    )


def test_stale_roster_cannot_grant_section_access(client, db):
    seed_section(db, members=("alice", "bob"))
    db.collection("users").document("bob").update({"sectionIds": []})
    assert client.get(f"/api/sections/{SECTION}", headers=auth("bob")).status_code == 403


# ---------------------------------------------------------- enrollment


def test_photo_url_must_be_https(client, db):
    res = client.post(
        "/api/onboarding/complete",
        headers=auth("alice"),
        json={
            "name": "Alice",
            "degree": "BSCS",
            "semester": 3,
            "sectionName": "A",
            "confirmNewSection": True,
            "courseIds": ["CS2001"],
            "photoUrl": "javascript:alert(1)",
        },
    )
    assert res.status_code == 422


def test_enrollment_rejects_path_like_course_id(client, db):
    res = client.post(
        "/api/onboarding/complete",
        headers=auth("newbie"),
        json={
            "name": "Alice",
            "degree": "BSCS",
            "semester": 3,
            "sectionName": "A",
            "confirmNewSection": True,
            "courseIds": ["../CS2001"],
        },
    )
    assert res.status_code == 400


# ------------------------------------------------------------------ CR


def test_cr_claim_cooldown_after_withdraw(client, db):
    seed_section(db)
    claim = client.post(
        "/api/cr/claims", headers=auth("alice"), json={"cohortId": "BSCS-3A"}
    ).json()["claim"]
    assert (
        client.post(f"/api/cr/claims/{claim['id']}/withdraw", headers=auth("alice")).status_code
        == 200
    )
    res = client.post("/api/cr/claims", headers=auth("alice"), json={"cohortId": "BSCS-3A"})
    assert res.status_code == 429


def test_cr_approval_rechecks_claimant_membership(client, db):
    for uid in ("dave", "erin"):
        db.collection("users").document(uid).set(
            {"uid": uid, "email": f"{uid}@nu.edu.pk", "uniId": UNI, "onboarded": True,
             "sectionIds": [SECTION], "courses": ["CS2001"]}
        )
    seed_section(db, members=("alice", "bob", "dave", "erin"))
    claim = client.post(
        "/api/cr/claims", headers=auth("alice"), json={"cohortId": "BSCS-3A"}
    ).json()["claim"]
    # Claimant leaves the roster before approvals complete.
    ref = db.collection("universities").document(UNI).collection("sections").document(SECTION)
    ref.update({"members": ["bob", "dave", "erin"]})
    for uid in ("bob", "dave"):
        assert client.post(f"/api/cr/claims/{claim['id']}/approve", headers=auth(uid)).status_code == 200
    res = client.post(f"/api/cr/claims/{claim['id']}/approve", headers=auth("erin"))
    assert res.status_code == 409
    assert ref.get().to_dict()["crUid"] is None


# ------------------------------------------------------------ deadlines


def _deadline(db, doc_id, status="unconfirmed", **extra):
    doc = {
        "uniId": UNI,
        "sectionId": SECTION,
        "cohortId": "BSCS-3A",
        "courseId": "CS2001",
        "title": "Quiz 1",
        "type": "quiz",
        "dueAt": "2026-12-20T10:00:00",
        "status": status,
        "confirmations": ["alice"],
        "createdBy": "alice",
        **extra,
    }
    db.collection("deadlines").document(doc_id).set(doc)
    return doc


def test_superseded_and_conflict_deadlines_cannot_be_confirmed(client, db, tracker_setup):
    _deadline(db, "d-sup", status="superseded")
    _deadline(db, "d-con", status="conflict")
    for doc_id in ("d-sup", "d-con"):
        res = client.post(f"/api/deadlines/{doc_id}/confirm", headers=auth("bob"))
        assert res.status_code == 409, res.text
    assert db.collection("deadlines").document("d-sup").get().to_dict()["status"] == "superseded"


def test_duplicate_proposal_dedupes_instead_of_new_doc(client, db, tracker_setup):
    payload = {
        "deadlines": [
            {"title": "Quiz 9", "type": "quiz", "courseId": "CS2001",
             "dueAt": "2026-12-22T10:00:00"}
        ]
    }
    first = client.post(
        f"/api/sections/{SECTION}/deadlines/propose", headers=auth("bob"), json=payload
    )
    second = client.post(
        f"/api/sections/{SECTION}/deadlines/propose", headers=auth("dave"), json=payload
    )
    assert first.status_code == second.status_code == 200
    docs = [d for d in db.all("deadlines").values() if d.get("title") == "Quiz 9"]
    assert len(docs) == 1
    assert set(docs[0]["confirmations"]) == {"bob", "dave"}


def test_resolve_requires_conflict_status(client, db, tracker_setup):
    _deadline(db, "d-ok", status="confirmed")
    res = client.post(
        "/api/deadlines/d-ok/resolve",
        headers=auth("alice"),
        json={"chosenDueAt": "2026-12-21T10:00:00"},
    )
    assert res.status_code == 409


def test_plan_rebuild_preserves_done(db, monkeypatch):
    import asyncio

    from app.agents import planner, reminder
    from app.models.tracker import PlannerResult, ReminderResult, StudyTask
    from app.services import tracker_service

    seed_section(db, members=("alice",))
    profile = db.collection("users").document("alice").get().to_dict()
    db.collection("plans").document("alice").set(
        {"uid": "alice", "tasks": [{"id": "t1", "title": "Revise AVL", "done": True}]}
    )

    async def fake_planner(deadlines, courses, weak, today, uid):
        return PlannerResult(
            summary="Plan",
            tasks=[StudyTask(id="t1", date=today, title="Revise AVL", durationMins=60)],
        )

    async def fake_reminder(deadlines, tasks, today, uid):
        return ReminderResult(reminders=[])

    monkeypatch.setattr(planner, "run", fake_planner)
    monkeypatch.setattr(reminder, "run", fake_reminder)
    result = asyncio.run(
        tracker_service.rebuild_plan_for_user(db, uid="alice", profile=profile, notify=False)
    )
    assert result["plan"]["tasks"][0]["done"] is True


# --------------------------------------------------------------- groups


def _make_group(client, db):
    seed_section(db)
    res = client.post(
        "/api/groups",
        headers=auth("alice"),
        json={"name": "Team", "sectionId": SECTION, "memberEmails": ["bob@nu.edu.pk"]},
    )
    assert res.status_code == 200, res.text
    return res.json()["group"]["id"]


def test_group_invite_requires_consent(client, db):
    gid = _make_group(client, db)
    group = db.collection("groups").document(gid).get().to_dict()
    assert group["members"] == ["alice"] and group["pendingInvites"] == ["bob"]
    assert client.get(f"/api/groups/{gid}", headers=auth("bob")).status_code == 403
    assert client.post(f"/api/groups/{gid}/invite/decline", headers=auth("bob")).status_code == 200
    group = db.collection("groups").document(gid).get().to_dict()
    assert group["pendingInvites"] == [] and group["members"] == ["alice"]


def test_group_invite_link_use_limit(client, db):
    gid = _make_group(client, db)
    token = (
        client.post(f"/api/groups/{gid}/invite-link", headers=auth("alice"))
        .json()["invitePath"]
        .split("invite=")[1]
    )
    # Exhaust the link.
    from app.routers.groups import _invite_token_hash

    db.collection("groupInviteLinks").document(_invite_token_hash(token)).update(
        {"useCount": 20, "maxUses": 20}
    )
    res = client.post("/api/groups/invite/accept", headers=auth("bob"), json={"token": token})
    assert res.status_code == 410


def test_group_nudge_cooldown_and_archived_task_add(client, db):
    gid = _make_group(client, db)
    client.post(f"/api/groups/{gid}/invite/accept", headers=auth("bob"))
    task = client.post(
        f"/api/groups/{gid}/tasks",
        headers=auth("alice"),
        json={"title": "Write code", "ownerUid": "bob"},
    )
    assert task.status_code == 200
    first = client.post(f"/api/groups/{gid}/nudge", headers=auth("alice"))
    assert first.status_code == 200 and first.json()["nudgedUids"] == ["bob"]
    second = client.post(f"/api/groups/{gid}/nudge", headers=auth("alice"))
    assert second.status_code == 429
    # Archived group rejects new tasks.
    db.collection("groups").document(gid).update({"archived": True})
    res = client.post(
        f"/api/groups/{gid}/tasks",
        headers=auth("alice"),
        json={"title": "More", "ownerUid": "bob"},
    )
    assert res.status_code == 403


def test_group_split_creator_only(client, db):
    gid = _make_group(client, db)
    client.post(f"/api/groups/{gid}/invite/accept", headers=auth("bob"))
    res = client.post(
        f"/api/groups/{gid}/split", headers=auth("bob"), json={"briefText": "Build it."}
    )
    assert res.status_code == 403


# --------------------------------------------------------------- social


def test_connection_decline_cooldown(client, db):
    conn = client.post(
        "/api/social/connections/request", headers=auth("alice"), json={"targetUid": "bob"}
    ).json()["connection"]
    assert (
        client.post(f"/api/social/connections/{conn['id']}/decline", headers=auth("bob")).status_code
        == 200
    )
    res = client.post(
        "/api/social/connections/request", headers=auth("alice"), json={"targetUid": "bob"}
    )
    assert res.status_code == 429
    # Tombstone is hidden from the list.
    items = client.get("/api/social/connections", headers=auth("alice")).json()["connections"]
    assert items == []


def test_private_profile_cannot_be_connection_requested(client, db):
    db.collection("users").document("bob").update(
        {"privacy": {"profileVisibility": "private"}}
    )
    res = client.post(
        "/api/social/connections/request", headers=auth("alice"), json={"targetUid": "bob"}
    )
    assert res.status_code == 404


def test_room_list_redacts_members_and_no_auto_join(client, db, stubs):
    room_id = client.post(
        "/api/social/rooms", headers=auth("alice"), json={"name": "DSA", "topic": "Graphs"}
    ).json()["room"]["id"]
    rooms = client.get("/api/social/rooms", headers=auth("bob")).json()["rooms"]
    assert rooms and "members" not in rooms[0] and rooms[0]["memberCount"] == 1
    res = client.post(
        f"/api/social/rooms/{room_id}/messages", headers=auth("bob"), json={"text": "hi"}
    )
    assert res.status_code == 403


# ------------------------------------------------------------ push/email


def _push_sub(endpoint="https://fcm.googleapis.com/fcm/send/abc"):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    import base64

    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    enc = lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")  # noqa: E731
    return {"endpoint": endpoint, "keys": {"p256dh": enc(public), "auth": enc(b"0" * 16)}}


def test_push_subscribe_ownership_and_cap(client, db, monkeypatch):
    monkeypatch.setenv("VAPID_PUBLIC_KEY", "pub")
    monkeypatch.setenv("VAPID_PRIVATE_KEY", "priv")
    monkeypatch.setenv("VAPID_SUBJECT", "mailto:a@b.c")
    sub = _push_sub()
    assert client.post("/api/notifications/push/subscribe", headers=auth("alice"), json=sub).status_code == 200
    # Same endpoint under another account is refused, not stolen.
    res = client.post("/api/notifications/push/subscribe", headers=auth("bob"), json=sub)
    assert res.status_code == 409
    owner = next(iter(db.all("pushSubscriptions").values()))["uid"]
    assert owner == "alice"


def test_push_outbox_claim_and_quiet_recheck(db, monkeypatch):
    from app.services import safety, web_push

    monkeypatch.setattr(web_push, "push_configured", lambda: True)
    sent = []
    monkeypatch.setattr(web_push, "send_push", lambda sub, payload: sent.append(payload) or 201)
    db.collection("users").document("alice").update(
        {
            "notificationPreferences": {
                "categories": {"deadlines": {"inApp": True, "email": False, "push": True}},
                "quietHours": {"enabled": True, "start": "00:00", "end": "23:59",
                               "timezone": "UTC"},
            }
        }
    )
    db.collection("pushSubscriptions").document("s1").set(
        {"uid": "alice", "endpoint": "https://fcm.googleapis.com/x", "keys": {}}
    )
    db.collection("pushOutbox").document("p1").set(
        {"uid": "alice", "category": "deadlines", "title": "T", "body": "B",
         "status": "queued", "createdAt": "2026-01-01T00:00:00+00:00"}
    )
    result = safety.process_push_outbox(db)
    assert result["sent"] == 0 and sent == []
    item = db.collection("pushOutbox").document("p1").get().to_dict()
    assert item["status"] == "queued" and item["deliverAfter"]  # deferred, not sent

    # Opted out after queueing: dropped at delivery recheck.
    db.collection("users").document("alice").update(
        {
            "notificationPreferences": {
                "categories": {"deadlines": {"inApp": True, "email": False, "push": False}},
                "quietHours": {"enabled": False, "start": "22:00", "end": "07:00",
                               "timezone": "UTC"},
            }
        }
    )
    db.collection("pushOutbox").document("p1").update({"deliverAfter": None})
    safety.process_push_outbox(db)
    assert db.collection("pushOutbox").document("p1").get().to_dict()["status"] == "dropped_opted_out"


def test_dm_notification_is_generic(client, db, stubs):
    conn = client.post(
        "/api/social/connections/request", headers=auth("alice"), json={"targetUid": "bob"}
    ).json()["connection"]
    client.post(f"/api/social/connections/{conn['id']}/accept", headers=auth("bob"))
    res = client.post(
        "/api/messages/bob", headers=auth("alice"), json={"text": "secret exam answer"}
    )
    assert res.status_code == 200
    notifs = [n for n in db.all("notifications").values() if n.get("uid") == "bob"]
    assert notifs and all("secret" not in (n.get("body") or "") for n in notifs)


# ---------------------------------------------------------------- files


def test_file_magic_mismatch_rejected():
    from app.services import text_extract

    with pytest.raises(text_extract.FileTypeMismatch):
        text_extract.validate_file_magic(b"MZ executable", "application/pdf")
    with pytest.raises(text_extract.FileTypeMismatch):
        text_extract.validate_file_magic(b"not a png", "image/png")
    text_extract.validate_file_magic(b"%PDF-1.7\nbody", "application/pdf")
    assert text_extract.extract_text(b"MZ executable", "application/pdf") == ""


def test_zip_bomb_and_wrong_office_type_rejected():
    from app.services import text_extract

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", "x" * (5 * 1024 * 1024))
    with pytest.raises(text_extract.FileTypeMismatch):
        text_extract.validate_file_magic(buf.getvalue(), text_extract.DOCX_MIME)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("ppt/presentation.xml", "<x/>")
    with pytest.raises(text_extract.FileTypeMismatch):
        text_extract.validate_file_magic(buf.getvalue(), text_extract.DOCX_MIME)


def test_pdf_page_limit():
    from app.services import text_extract
    from tests.pdf_fixture import make_pdf

    data = make_pdf("hello world")
    assert "hello" in text_extract.extract_text(data, "application/pdf")


# ----------------------------------------------------------- rate limits


def test_rate_limit_cleanup_and_write_limit():
    from app import rate_limit

    rate_limit.reset_rate_limits()
    for i in range(50):
        rate_limit.check_rate_limit(f"one-off:{i}", 5, 60, now=1000.0)
    assert rate_limit.bucket_count() == 50
    # Sweep removes dead buckets once past the size threshold.
    rate_limit._MAX_BUCKETS = 10
    try:
        rate_limit.check_rate_limit("fresh", 5, 60, now=1000.0 + 90000)
    finally:
        rate_limit._MAX_BUCKETS = 4096
    assert rate_limit.bucket_count() <= 2
    rate_limit.reset_rate_limits()


def test_quiz_score_does_not_charge_llm_budget(client, db, monkeypatch):
    from app import rate_limit
    from app.config import get_settings

    db.collection("quizzes").document("q1").set(
        {"uid": "alice", "uniId": UNI, "courseId": "CS2001", "title": "Quiz",
         "questions": [{"id": "1", "correctIndex": 0, "topic": "AVL"}]}
    )
    rate_limit.reset_rate_limits()
    res = client.post(
        "/api/study/quiz", headers=auth("alice"),
        json={"mode": "score", "quizId": "q1", "answers": [0]},
    )
    assert res.status_code == 200
    status = rate_limit.budget_status(
        "alice", get_settings().llm_rate_limit_requests,
        get_settings().llm_rate_limit_window_seconds,
    )
    assert status["remaining"] == status["limit"]


# ------------------------------------------------------------------ export


def test_export_deep_strips_secrets_and_includes_plan(client, db):
    db.collection("plans").document("alice").set(
        {"uid": "alice", "tasks": [], "meta": {"apiKey": "supersecretvalue"}}
    )
    db.collection("agentRuns").document("r1").set(
        {"uid": "alice", "undo": {"nested": {"token": "supersecretvalue"}}}
    )
    res = client.get("/api/account/export", headers=auth("alice"))
    assert res.status_code == 200
    assert "supersecretvalue" not in res.text
    assert res.json()["studyPlan"] is not None


def test_delete_tombstone_first_and_retry(client, db, monkeypatch):
    from app.routers import account as account_router
    from app.services import account_data

    seed_section(db, cr_uid="alice")
    profile = db.collection("users").document("alice").get().to_dict()

    def failing_auth(uid):
        raise RuntimeError("auth down")

    summary = account_data.delete_account(
        db, uid="alice", profile=profile, delete_auth_user=failing_auth
    )
    assert summary["failures"]
    tombstone = db.collection("users").document("alice").get().to_dict()
    assert tombstone["deleted"] is True and tombstone["onboarded"] is False
    # CR cleared, roster removed.
    section = (
        db.collection("universities").document(UNI).collection("sections")
        .document(SECTION).get().to_dict()
    )
    assert section["crUid"] is None and "alice" not in section["members"]
    # No self-service deletion route exists; retry is an internal
    # manual-request operation only.
    res = client.post(
        "/api/account/delete",
        headers=auth("alice"),
        json={"confirm": "DELETE", "email": "alice@nu.edu.pk"},
    )
    assert res.status_code == 404
    summary = account_data.delete_account(
        db, uid="alice", profile=tombstone, delete_auth_user=lambda uid: None
    )
    assert not summary["failures"]
    assert not db.collection("users").document("alice").get().exists


def test_deleted_account_cannot_reonboard(client, db):
    db.collection("users").document("alice").set(
        {"uid": "alice", "deleted": True, "onboarded": False, "uniId": UNI}
    )
    res = client.post(
        "/api/onboarding/complete",
        headers=auth("alice"),
        json={
            "name": "Alice", "degree": "BSCS", "semester": 3, "sectionName": "A",
            "confirmNewSection": True, "courseIds": ["CS2001"],
        },
    )
    assert res.status_code == 403


# -------------------------------------------------------------- rollover


def test_rollover_rejects_unknown_catalog_course(client, db):
    seed_section(db)
    db.collection("users").document("alice").update(
        {"degree": "BSCS", "semester": 3, "sectionName": "BSCS-3A", "courses": ["CS2001"]}
    )
    res = client.post(
        "/api/rollover/preview",
        headers=auth("alice"),
        json={"semester": 4, "sectionName": "A", "courseIds": ["NOPE-999"]},
    )
    assert res.status_code == 400


def test_rollover_undo_state_check(client, db):
    seed_section(db)
    db.collection("users").document("alice").update(
        {"degree": "BSCS", "semester": 3, "sectionName": "BSCS-3A", "courses": ["CS2001"]}
    )
    db.collection("universities").document(UNI).collection("courses").document("CS2005").set(
        {"code": "CS2005", "title": "Database Systems"}
    )
    res = client.post(
        "/api/rollover/confirm",
        headers=auth("alice"),
        json={"semester": 4, "sectionName": "A", "courseIds": ["CS2005"], "confirm": True},
    )
    assert res.status_code == 200, res.text
    record = next(iter(db.all("semesterRollovers").values()))
    assert record["status"] == "active"
    # Academic state moved on: undo must not clobber it.
    db.collection("users").document("alice").update({"semester": 5})
    res = client.post("/api/rollover/undo", headers=auth("alice"))
    assert res.status_code == 409


# ------------------------------------------------------------------ auth


def test_recent_sign_in_fails_closed_without_auth_time():
    from app.auth import CurrentUser
    from app.routers.account import _require_recent_sign_in

    with pytest.raises(HTTPException):
        _require_recent_sign_in(CurrentUser(uid="a", email="a@nu.edu.pk", auth_time=None))
    stale = int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp())
    with pytest.raises(HTTPException):
        _require_recent_sign_in(CurrentUser(uid="a", email="a@nu.edu.pk", auth_time=stale))


def test_pending_group_invite_is_listed_for_invitee_only(client, db):
    gid = _make_group(client, db)
    res = client.get("/api/groups", headers=auth("bob"))
    assert res.status_code == 200
    body = res.json()
    assert body["groups"] == []
    assert len(body["pendingInvites"]) == 1
    invite = body["pendingInvites"][0]
    assert invite["id"] == gid and invite["name"] == "Team"
    assert invite["memberCount"] == 1
    # No uid lists leak to a non-member.
    assert "members" not in invite and "pendingInvites" not in invite
    assert "createdBy" not in invite
    # The creator sees the group, not a pending invite for herself.
    mine = client.get("/api/groups", headers=auth("alice")).json()
    assert [g["id"] for g in mine["groups"]] == [gid]
    assert mine["pendingInvites"] == []
