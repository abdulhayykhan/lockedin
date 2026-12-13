"""Regression tests from the 2026-12-14 end-to-end audit fix loop."""

from tests.conftest import UNI, auth


def _seed_section(db):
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
    db.collection("users").document("alice").update({"sectionIds": ["BSCS-3A-CS2001"]})


def test_group_create_rejects_invalid_due_at(client, db):
    _seed_section(db)
    res = client.post(
        "/api/groups",
        headers=auth("alice"),
        json={
            "name": "Date Team",
            "sectionId": "BSCS-3A-CS2001",
            "memberEmails": ["bob@nu.edu.pk"],
            "dueAt": "not-a-date",
        },
    )
    assert res.status_code == 400


def test_quiet_hours_rejects_invalid_timezone(client):
    res = client.patch(
        "/api/notifications/preferences",
        headers=auth("alice"),
        json={
            "quietHours": {
                "enabled": True,
                "start": "22:00",
                "end": "07:00",
                "timezone": "Not/AZone",
            }
        },
    )
    assert res.status_code == 400


def test_people_suggestions_fall_back_when_ai_unavailable(client, monkeypatch):
    from app.agents import study_buddy_match
    from app.services.gemini import GeminiUnavailableError

    async def unavailable(profile, candidates, user_id):
        raise GeminiUnavailableError("quota exhausted")

    monkeypatch.setattr(study_buddy_match, "run", unavailable)
    res = client.get("/api/people/suggestions", headers=auth("alice"))
    assert res.status_code == 200
    body = res.json()
    assert any(s["uid"] == "bob" for s in body["suggestions"])


def test_api_responses_are_not_shared_cacheable(client):
    res = client.get("/api/people/suggestions", headers=auth("alice"))
    assert res.headers.get("cache-control") == "private, no-store"
    health = client.get("/api/health")
    assert health.headers.get("cache-control") != "private, no-store"
