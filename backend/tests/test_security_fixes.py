"""Regression tests for the security fixes: auth, Moderation coverage, visibility, deadlines, jobs."""

import asyncio

import pytest
from fastapi import HTTPException

from app.agents.moderation import ModerationResult
from app.models.social import StudyBuddyMatchResult
from tests.conftest import UNI, auth

BLOCK = ModerationResult(decision="block", reason="Harassment", categories=["abuse"])
ESCALATE = ModerationResult(decision="escalate", reason="Unclear", categories=["unclear"])


# ---------------------------------------------------------------- auth


@pytest.mark.parametrize(
    "claims, expected",
    [
        ({"uid": "alice", "email": "alice@nu.edu.pk", "email_verified": False}, 403),
        ({"uid": "alice", "email": "alice@nu.edu.pk"}, 403),
        ({"uid": "alice", "email_verified": True}, 403),
        ({"uid": "alice", "email": "alice@nu.edu.pk", "email_verified": True}, None),
    ],
)
def test_auth_requires_verified_email(db, monkeypatch, claims, expected):
    from app import auth as auth_module

    monkeypatch.setattr(auth_module, "init_firebase", lambda: None)
    monkeypatch.setattr(auth_module, "get_db", lambda: db)
    monkeypatch.setattr(auth_module.fb_auth, "verify_id_token", lambda token, check_revoked=False: dict(claims))

    if expected is None:
        user = auth_module.get_current_user("Bearer token")
        assert user.uid == "alice" and user.uni_id == UNI
    else:
        with pytest.raises(HTTPException) as err:
            auth_module.get_current_user("Bearer token")
        assert err.value.status_code == expected


# ---------------------------------------------------------------- moderation coverage


def _post(client, uid="alice", visibility="university"):
    r = client.post(
        "/api/social/posts",
        headers=auth(uid),
        json={"kind": "question", "title": "AVL help", "content": "How do rotations work?", "visibility": visibility},
    )
    assert r.status_code == 200, r.text
    return r.json()["post"]["id"]


def test_comment_is_moderated(client, db, stubs):
    post_id = _post(client)
    stubs.moderation = BLOCK
    r = client.post(f"/api/social/posts/{post_id}/comment", headers=auth("bob"), json={"text": "abuse"})
    assert r.status_code == 400
    assert db.all("posts")[post_id]["commentCount"] == 0

    stubs.moderation = ModerationResult(decision="allow", reason="ok")
    r = client.post(f"/api/social/posts/{post_id}/comment", headers=auth("bob"), json={"text": "Rotate left"})
    assert r.status_code == 200
    assert db.all("posts")[post_id]["commentCount"] == 1


def test_room_create_and_messages_are_moderated(client, db, stubs):
    stubs.moderation = BLOCK
    r = client.post("/api/social/rooms", headers=auth("alice"), json={"name": "Bad room", "topic": "spam"})
    assert r.status_code == 400
    assert db.all("rooms") == {}

    stubs.moderation = ModerationResult(decision="allow", reason="ok")
    room_id = client.post(
        "/api/social/rooms", headers=auth("alice"), json={"name": "DSA room", "topic": "Graphs"}
    ).json()["room"]["id"]

    # Posting requires membership (no auto-join).
    assert client.post(
        f"/api/social/rooms/{room_id}/messages", headers=auth("bob"), json={"text": "hi"}
    ).status_code == 403
    assert client.post(f"/api/social/rooms/{room_id}/join", headers=auth("bob")).status_code == 200
    stubs.moderation = ESCALATE
    r = client.post(f"/api/social/rooms/{room_id}/messages", headers=auth("bob"), json={"text": "hmm"})
    assert r.status_code == 409
    messages = client.get(f"/api/social/rooms/{room_id}/messages", headers=auth("alice")).json()["messages"]
    assert messages == []
    assert len(db.all("reports")) == 1


def test_profile_text_is_moderated(client, db, stubs):
    stubs.moderation = BLOCK
    r = client.patch("/api/social/profile", headers=auth("bob"), json={"name": "Slur Name"})
    assert r.status_code == 400
    assert "name" not in db.all("users")["bob"]

    # Privacy-only changes carry no public text and skip the agent.
    stubs.calls.clear()
    r = client.patch("/api/social/profile", headers=auth("bob"), json={"privacy": {"profileVisibility": "private"}})
    assert r.status_code == 200
    assert "moderation" not in stubs.calls


def test_moderation_failure_shares_nothing(client, db, stubs, monkeypatch):
    from app.agents import moderation

    async def broken(text, *, context, user_id):
        raise RuntimeError("Gemini unavailable")

    monkeypatch.setattr(moderation, "run", broken)
    r = client.post(
        "/api/social/posts",
        headers=auth("bob"),
        json={"kind": "resource", "title": "Notes", "content": "Graph notes", "visibility": "public"},
    )
    assert r.status_code == 503
    assert db.all("posts") == {}
    runs = db.all("agentRuns").values()
    assert any(run["agent"] == "Moderation" and run["status"] == "failed" for run in runs)


def test_vault_share_moderates_full_content_and_checks_section(client, db, stubs, monkeypatch):
    from app.agents import moderation

    db.collection("users").document("bob").update({"sectionIds": ["CS2001-A"]})
    db.collection("universities").document(UNI).collection("sections").document(
        "CS2001-A"
    ).set({"id": "CS2001-A", "uniId": UNI, "courseId": "CS2001", "members": ["bob"]})
    db.collection("vaultItems").document("v1").set(
        {"uid": "bob", "uniId": UNI, "courseId": "CS2001", "title": "Graphs", "visibility": "private"}
    )
    db.collection("chunks").document("c1").set(
        {"uid": "bob", "uniId": UNI, "itemId": "v1", "index": 0, "text": "hidden chunk body"}
    )
    seen: list[str] = []

    async def capture(text, *, context, user_id, **kwargs):
        seen.append(text)
        return ModerationResult(decision="allow", reason="ok")

    monkeypatch.setattr(moderation, "run", capture)

    for body in ({"visibility": "section"}, {"visibility": "section", "sectionId": "CS2001-B"}):
        r = client.patch("/api/vault/items/v1/visibility", headers=auth("bob"), json=body)
        assert r.status_code == 400
    assert db.all("vaultItems")["v1"]["visibility"] == "private"

    r = client.patch(
        "/api/vault/items/v1/visibility", headers=auth("bob"), json={"visibility": "section", "sectionId": "CS2001-A"}
    )
    assert r.status_code == 200
    assert "hidden chunk body" in seen[-1]

    run_id = r.json()["runId"]
    client.post(f"/api/agents/runs/{run_id}/undo", headers=auth("bob"))
    item = db.all("vaultItems")["v1"]
    assert item["visibility"] == "private" and item.get("sectionId") is None


# ---------------------------------------------------------------- visibility


def test_posts_respect_visibility_for_other_universities(client, db, stubs):
    uni_post = _post(client, visibility="university")
    public_post = _post(client, visibility="public")

    for action in ("like", "save"):
        assert client.post(f"/api/social/posts/{uni_post}/{action}", headers=auth("carol")).status_code == 404
        assert client.post(f"/api/social/posts/{public_post}/{action}", headers=auth("carol")).status_code == 200
    r = client.post(f"/api/social/posts/{uni_post}/comment", headers=auth("carol"), json={"text": "hi"})
    assert r.status_code == 404

    feed = client.get("/api/social/posts", headers=auth("carol")).json()["posts"]
    assert {p["id"] for p in feed} == {public_post}

    r = client.post(
        "/api/social/posts",
        headers=auth("alice"),
        json={"kind": "resource", "title": "Hi", "content": "Section only", "visibility": "section"},
    )
    assert r.status_code == 422


def _two_sections(db):
    sections = db.collection("universities").document(UNI).collection("sections")
    sections.document("CS2001-A").set({"id": "CS2001-A", "uniId": UNI, "courseId": "CS2001", "members": ["alice"]})
    sections.document("CS2001-B").set({"id": "CS2001-B", "uniId": UNI, "courseId": "CS2001", "members": ["bob"]})
    db.collection("users").document("alice").update({"sectionIds": ["CS2001-A"]})
    db.collection("users").document("bob").update({"sectionIds": ["CS2001-B"]})
    vault = db.collection("vaultItems")
    vault.document("b-section").set(
        {"uid": "bob", "uniId": UNI, "courseId": "CS2001", "sectionId": "CS2001-B",
         "visibility": "section", "title": "B only", "summary": "Section B notes"}
    )
    vault.document("b-uni").set(
        {"uid": "bob", "uniId": UNI, "courseId": "CS2001", "visibility": "university",
         "title": "For everyone", "summary": "University notes"}
    )


def test_section_space_hides_other_sections_items(client, db, stubs):
    _two_sections(db)
    r = client.get("/api/sections/CS2001-A", headers=auth("alice"))
    assert r.status_code == 200
    ids = {i["id"] for i in r.json()["sharedItems"]}
    assert ids == {"b-uni"}

    r = client.get("/api/sections/CS2001-B", headers=auth("bob"))
    assert {i["id"] for i in r.json()["sharedItems"]} == {"b-section", "b-uni"}


def test_retrieval_only_uses_member_sections(db, stubs):
    from app.services import retrieval

    _two_sections(db)
    passages = asyncio.run(
        retrieval.retrieve_study_context(
            db, uid="alice", uni_id=UNI, section_ids=["CS2001-A"], course_id="CS2001", query="notes"
        )
    )
    assert {p["itemId"] for p in passages} == {"b-uni"}


def test_buddy_cards_hide_private_fields(client, db, stubs, monkeypatch):
    from app.agents import study_buddy_match

    db.collection("users").document("carol").update(
        {"name": "Carol", "weakTopics": ["Recursion"], "goals": "Secret goal",
         "privacy": {"profileVisibility": "public"}}
    )
    seen: list[dict] = []

    async def fake_match(profile, candidates, user_id):
        seen.extend(candidates)
        return StudyBuddyMatchResult(suggestions=[])

    monkeypatch.setattr(study_buddy_match, "run", fake_match)
    body = client.get("/api/people/suggestions", headers=auth("alice")).json()
    # Other students' weak topics never reach the agent or its prompt.
    assert seen and all("weakTopics" not in c for c in seen)
    for card in body["peers"] + body["suggestions"]:
        assert "weakTopics" not in card and "privacy" not in card and "email" not in card


# ---------------------------------------------------------------- deadlines and jobs


def _publish(client, uid, path, due, course="CS2001"):
    return client.post(
        f"/api/sections/BSCS-3A-CS2001/deadlines/{path}",
        headers=auth(uid),
        json={"deadlines": [{"title": "Midterm", "type": "midterm", "courseId": course, "dueAt": due}]},
    )


def test_student_cannot_demote_cr_deadline(client, db, tracker_setup):
    r = _publish(client, "alice", "publish", "2026-12-20")
    assert r.status_code == 200
    cr_id = r.json()["deadlines"][0]["id"]

    r = _publish(client, "bob", "propose", "2026-12-01")
    assert r.status_code == 200
    assert len(r.json()["conflicts"]) == 1
    assert db.all("deadlines")[cr_id]["status"] == "confirmed"


def test_deadline_input_validation(client, tracker_setup):
    assert _publish(client, "alice", "publish", "next friday").status_code == 422
    assert _publish(client, "alice", "publish", "2026-12-20", course="CS2005").status_code == 400
    r = client.post("/api/deadlines/x/resolve", headers=auth("alice"), json={"chosenDueAt": "soon"})
    assert r.status_code == 422


def test_cr_role_only_leads_own_section(client, db, tracker_setup):
    db.collection("users").document("bob").update({"role": "cr"})  # CR of some other section
    assert _publish(client, "bob", "publish", "2026-12-20").status_code == 403


def test_scheduler_continues_after_one_user_fails(client, tracker_setup, monkeypatch):
    from app.config import get_settings
    from app.services import tracker_service

    secret = "test-scheduler-secret-0123456789"
    monkeypatch.setattr(get_settings(), "scheduler_secret", secret)
    original = tracker_service.rebuild_plan_for_user

    async def flaky(db, *, uid, **kwargs):
        if uid == "bob":
            raise RuntimeError("Gemini 500")
        return await original(db, uid=uid, **kwargs)

    monkeypatch.setattr(tracker_service, "rebuild_plan_for_user", flaky)
    r = client.post("/api/jobs/planner", headers={"X-Scheduler-Secret": secret})
    assert r.status_code == 200
    assert r.json()["failedUsers"] == 1
    assert r.json()["processedUsers"] >= 2


# ------------------------------------------------- P0: agents/test removal


def test_agents_test_endpoint_is_gone(client):
    """The unauthenticated LLM test route must not exist (quota abuse)."""
    assert client.get("/api/agents/test").status_code == 404
    assert client.get("/api/agents/test", headers=auth("alice")).status_code == 404


# ------------------------------------------------------- P0: CORS allowlist


@pytest.mark.parametrize(
    "origin",
    [
        "https://lockedin-khi.vercel.app",
        "https://lockedin-karachi-2026.web.app",
        "https://lockedin-karachi-2026.firebaseapp.com",
        "http://localhost:5500",
    ],
)
def test_cors_allows_known_origins(client, origin):
    r = client.options(
        "/api/health",
        headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
    )
    assert r.headers.get("access-control-allow-origin") == origin


def test_cors_rejects_unknown_origin_and_never_wildcards(client):
    r = client.options(
        "/api/health",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    allow_origin = r.headers.get("access-control-allow-origin")
    assert allow_origin != "*"
    assert allow_origin != "https://evil.example.com"


# ------------------------------------------------- P0: LLM rate limiting


def test_rate_limiter_allows_under_limit_then_blocks():
    from app.rate_limit import check_rate_limit, reset_rate_limits

    reset_rate_limits()
    assert check_rate_limit("alice", 3, 600, now=1000.0) is None
    assert check_rate_limit("alice", 3, 600, now=1001.0) is None
    assert check_rate_limit("alice", 3, 600, now=1002.0) is None
    retry_after = check_rate_limit("alice", 3, 600, now=1003.0)
    assert retry_after is not None and retry_after > 0
    # A different user has an independent budget.
    assert check_rate_limit("bob", 3, 600, now=1003.0) is None
    reset_rate_limits()


def test_rate_limiter_window_resets():
    from app.rate_limit import check_rate_limit, reset_rate_limits

    reset_rate_limits()
    assert check_rate_limit("alice", 1, 60, now=1000.0) is None
    assert check_rate_limit("alice", 1, 60, now=1030.0) is not None
    # After the window passes, requests are allowed again.
    assert check_rate_limit("alice", 1, 60, now=1061.0) is None
    reset_rate_limits()


def test_rate_limiter_disabled_when_limit_is_zero():
    from app.rate_limit import check_rate_limit, reset_rate_limits

    reset_rate_limits()
    for i in range(50):
        assert check_rate_limit("alice", 0, 600, now=1000.0 + i) is None
    reset_rate_limits()


def test_moderation_budget_returns_429_over_limit(client, monkeypatch):
    # Posts charge the separate moderation budget (alice has no
    # createdAt, so she counts as a new sender and every post gets an
    # LLM check), never her own AI budget: a tiny AI limit must not
    # block posting, and the moderation cap must.
    from app.config import get_settings
    from app.rate_limit import reset_rate_limits

    monkeypatch.setattr(get_settings(), "llm_rate_limit_requests", 1)
    monkeypatch.setattr(get_settings(), "llm_rate_limit_window_seconds", 600)
    monkeypatch.setattr(get_settings(), "moderation_rate_limit_requests", 2)
    monkeypatch.setattr(get_settings(), "moderation_rate_limit_window_seconds", 600)
    reset_rate_limits()
    payload = {
        "kind": "resource",
        "title": "DP Notes",
        "content": "Memoization guide",
        "visibility": "public",
    }
    assert client.post("/api/social/posts", headers=auth("alice"), json=payload).status_code in (200, 201)
    assert client.post("/api/social/posts", headers=auth("alice"), json=payload).status_code in (200, 201)
    blocked = client.post("/api/social/posts", headers=auth("alice"), json=payload)
    assert blocked.status_code == 429
    assert blocked.headers.get("retry-after")
    # Bob is unaffected by Alice hitting her budget.
    assert client.post("/api/social/posts", headers=auth("bob"), json=payload).status_code in (200, 201)
    reset_rate_limits()
