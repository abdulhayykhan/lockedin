"""Tests for Phase 6 Social: profile/privacy, Study Buddy Match, connections, feed, and rooms."""

import pytest

from app.models.social import BuddySuggestion, StudyBuddyMatchResult
from tests.conftest import auth


@pytest.fixture
def social_setup(db, monkeypatch):
    db.collection("users").document("bob").update(
        {
            "name": "Bob FAST",
            "uniName": "FAST NUCES (Karachi)",
            "skills": ["C++", "DSA"],
            "weakTopics": ["Dynamic Programming"],
            "privacy": {"profileVisibility": "public"},
        }
    )
    db.collection("users").document("carol").update(
        {
            "name": "Carol NED",
            "uniName": "NED UET",
            "courses": ["CS2001"],
            "skills": ["Python", "DSA"],
            "weakTopics": ["Dynamic Programming"],
            "privacy": {"profileVisibility": "public"},
        }
    )
    db.collection("users").document("hidden").set(
        {
            "uid": "hidden",
            "email": "hidden@nu.edu.pk",
            "name": "Hidden User",
            "uniId": "fast-nuces",
            "uniName": "FAST NUCES (Karachi)",
            "onboarded": True,
            "privacy": {"profileVisibility": "private"},
        }
    )

    from app.agents import study_buddy_match

    async def fake_match(student_profile, candidates, user_id):
        assert all(c["uid"] != "hidden" for c in candidates)
        return StudyBuddyMatchResult(
            suggestions=[
                BuddySuggestion(
                    uid="carol",
                    reason="Both working on DSA and Dynamic Programming across campuses.",
                    sharedFocus=["DSA", "Dynamic Programming"],
                    score=94,
                )
            ]
        )

    monkeypatch.setattr(study_buddy_match, "run", fake_match)


def test_profile_update_and_cross_uni_buddy_match(client, social_setup):
    r_upd = client.patch(
        "/api/social/profile",
        headers=auth("bob"),
        json={"goals": "Ace ICPC", "privacy": {"profileVisibility": "public", "allowMessages": "verified", "showActivity": True}},
    )
    assert r_upd.status_code == 200
    assert r_upd.json()["profile"]["goals"] == "Ace ICPC"

    r_sug = client.get("/api/people/suggestions", headers=auth("bob"))
    assert r_sug.status_code == 200
    sugs = r_sug.json()["suggestions"]
    assert len(sugs) == 1
    assert sugs[0]["uid"] == "carol"
    assert sugs[0]["uniId"] == "ned-uet"


def test_connections_feed_and_study_rooms(client, social_setup):
    # Cross-university connection request & accept
    r_req = client.post(
        "/api/social/connections/request",
        headers=auth("bob"),
        json={"targetUid": "carol"},
    )
    assert r_req.status_code == 200
    conn_id = r_req.json()["connection"]["id"]

    r_acc = client.post(f"/api/social/connections/{conn_id}/accept", headers=auth("carol"))
    assert r_acc.status_code == 200
    assert r_acc.json()["connection"]["status"] == "accepted"

    # Feed post, like, save, comment
    r_post = client.post(
        "/api/social/posts",
        headers=auth("bob"),
        json={"kind": "resource", "title": "DP Notes", "content": "Memoization guide", "visibility": "public"},
    )
    assert r_post.status_code == 200
    post_id = r_post.json()["post"]["id"]

    assert client.post(f"/api/social/posts/{post_id}/like", headers=auth("carol")).json()["likes"] == ["carol"]
    assert client.post(f"/api/social/posts/{post_id}/save", headers=auth("carol")).json()["saves"] == ["carol"]
    assert client.post(f"/api/social/posts/{post_id}/comment", headers=auth("carol"), json={"text": "Super helpful!"}).status_code == 200

    # Cross-university study room
    r_room = client.post(
        "/api/social/rooms",
        headers=auth("bob"),
        json={"name": "DSA Prep", "topic": "Dynamic Programming"},
    )
    assert r_room.status_code == 200
    room_id = r_room.json()["room"]["id"]

    r_join = client.post(f"/api/social/rooms/{room_id}/join", headers=auth("carol"))
    assert r_join.status_code == 200
    # Room responses carry a member count, never the member uid list.
    assert "members" not in r_join.json()["room"]
    assert r_join.json()["room"]["memberCount"] == 2
    assert r_join.json()["room"]["isMember"] is True

    r_msg = client.post(
        f"/api/social/rooms/{room_id}/messages",
        headers=auth("carol"),
        json={"text": "Ready to solve DP problems!"},
    )
    assert r_msg.status_code == 200
    assert len(client.get(f"/api/social/rooms/{room_id}/messages", headers=auth("bob")).json()["messages"]) == 1
