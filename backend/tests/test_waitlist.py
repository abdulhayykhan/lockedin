"""Waitlist flow: non-live universities wait, DUET/live campuses unchanged."""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from tests.conftest import UNI, auth


def _opening(db, uni=UNI):
    db.collection("universities").document(uni).update({"pilotStatus": "opening_soon"})


def _live(db, uni=UNI):
    db.collection("universities").document(uni).update({"pilotStatus": "live"})


def test_waitlist_record_idempotent_and_returning(db):
    _opening(db)
    from app.services import waitlist

    first = waitlist.waitlist_state(db, uid="new1", email="new1@nu.edu.pk", profile={}, create=True)
    assert first["waitlisted"] is True and first["alreadyJoined"] is False
    assert first["uniId"] == UNI
    second = waitlist.waitlist_state(db, uid="new1", email="new1@nu.edu.pk", profile={}, create=True)
    assert second["alreadyJoined"] is True
    assert second["joinedAt"] == first["joinedAt"]
    assert len(db.all("waitlist")) == 1


def test_live_university_and_onboarded_are_not_waitlisted(db):
    from app.services import waitlist

    _live(db)
    assert waitlist.waitlist_state(db, uid="new2", email="new2@nu.edu.pk", profile={}) is None
    db.collection("universities").document(UNI).update({"pilotStatus": "paused"})
    assert waitlist.waitlist_state(
        db, uid="alice", email="alice@nu.edu.pk", profile={"onboarded": True, "uniId": UNI}
    ) is None


def test_profile_me_and_status_show_waitlist(client, db):
    _opening(db)
    db.collection("users").document("waiter").set(
        {"uid": "waiter", "email": "waiter@nu.edu.pk", "uniId": UNI, "onboarded": False}
    )
    res = client.get("/api/profile/me", headers=auth("waiter"))
    assert res.status_code == 200, res.text
    profile = res.json()["profile"]
    assert profile["waitlisted"] is True and profile["onboarded"] is False
    assert profile["waitlist"]["uniName"]

    # GETs never write: no record exists until sign-in or an explicit join.
    res = client.get("/api/waitlist/status", headers=auth("waiter"))
    assert res.status_code == 200, res.text
    assert res.json()["alreadyJoined"] is False
    assert db.all("waitlist") == {}
    res = client.post("/api/waitlist/join", headers=auth("waiter"))
    assert res.status_code == 200, res.text
    res = client.get("/api/waitlist/status", headers=auth("waiter"))
    assert res.json()["alreadyJoined"] is True


def test_onboarding_blocked_for_non_live_university(client, db):
    _opening(db)
    db.collection("users").document("waiter").set(
        {"uid": "waiter", "email": "waiter@nu.edu.pk", "uniId": UNI, "onboarded": False}
    )
    # Sign-in (or the explicit join) creates the record; onboarding stays blocked.
    assert client.post("/api/waitlist/join", headers=auth("waiter")).status_code == 200
    res = client.post("/api/onboarding/complete", headers=auth("waiter"), json={
        "name": "Waiter", "degree": "BSCS", "semester": 1, "sectionName": "A",
        "courseIds": [], "customCourses": [], "skills": [], "interests": [],
        "goals": "", "confirmNewSection": True,
    })
    assert res.status_code == 403
    assert "waitlist" in res.json()["detail"].lower()
    assert "waiter" in db.all("waitlist")


def test_auth_blocks_waitlisted_app_apis_but_allows_status(db, monkeypatch):
    _opening(db)
    from app import auth as auth_module

    db.collection("users").document("waiter").set(
        {"uid": "waiter", "email": "waiter@nu.edu.pk", "uniId": UNI, "onboarded": False}
    )
    monkeypatch.setattr(auth_module, "init_firebase", lambda: None)
    monkeypatch.setattr(auth_module, "get_db", lambda: db)
    monkeypatch.setattr(
        auth_module.fb_auth, "verify_id_token",
        lambda t, check_revoked=False: {
            "uid": "waiter", "email": "waiter@nu.edu.pk", "email_verified": True,
        },
    )
    ok = auth_module.get_current_user(
        "Bearer <redacted>", request=SimpleNamespace(url=SimpleNamespace(path="/api/waitlist/status"))
    )
    assert ok.waitlisted is True
    auth_module._AUTH_CACHE.clear()
    with pytest.raises(HTTPException) as err:
        auth_module.get_current_user(
            "Bearer <redacted>", request=SimpleNamespace(url=SimpleNamespace(path="/api/vault/items"))
        )
    assert err.value.status_code == 403


def test_admin_waitlist_counts_and_launch_email(client, db, monkeypatch):
    _opening(db)
    from app.routers import admin as admin_router
    from app.services import waitlist

    waitlist.waitlist_state(db, uid="waiter", email="waiter@nu.edu.pk", profile={}, create=True)
    db.collection("users").document("admin").set(
        {"uid": "admin", "email": "admin@nu.edu.pk", "uniId": UNI,
         "role": "platform_admin", "onboarded": True}
    )
    res = client.get("/api/admin/waitlist", headers=auth("admin"))
    assert res.status_code == 200, res.text
    assert res.json()["total"] == 1
    assert res.json()["countsByUniversity"][UNI] == 1

    sent = []

    async def fake_send(settings, record):
        sent.append(record["email"])

    monkeypatch.setattr(admin_router.email_auth, "smtp_is_configured", lambda s: True)
    monkeypatch.setattr(admin_router.email_auth, "reserve_global_email", lambda db_, s, category="reminder": "day")
    monkeypatch.setattr(admin_router.email_auth, "send_waitlist_launch_email", fake_send)

    # Not live yet: notify refused.
    res = client.post(f"/api/admin/waitlist/{UNI}/notify", headers=auth("admin"))
    assert res.status_code == 400

    # Marking live queues the launch email and marks the student notified.
    res = client.patch(
        f"/api/admin/universities/{UNI}/launch-checklist",
        headers=auth("admin"), json={"pilotStatus": "live"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["waitlistNotify"]["sent"] == 1
    assert sent == ["waiter@nu.edu.pk"]
    assert db.all("waitlist")["waiter"]["status"] == "notified"
    # Next sign-in is no longer waitlisted.
    assert waitlist.waitlist_state(db, uid="waiter", email="waiter@nu.edu.pk", profile={}) is None


def test_waitlist_frontend_copy_and_route():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    page = (root / "frontend" / "waitlist.html").read_text(encoding="utf-8")
    script = (root / "frontend" / "js" / "pages" / "waitlist.js").read_text(encoding="utf-8")
    assert "You are on the waitlist" in page
    assert "You have already joined the waitlist" in script
    assert "/waitlist" in (root / "vercel.json").read_text(encoding="utf-8")
    assert "waitlisted" in (root / "frontend" / "js" / "lib" / "guard.js").read_text(encoding="utf-8")
