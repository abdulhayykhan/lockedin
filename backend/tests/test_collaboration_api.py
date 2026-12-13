"""Tests for Phase 5 Collaboration: Section Space, Notes Hub, Groups, and Group Project Manager."""

import pytest

from app.models.collaboration import GroupSplitResult, PlannedGroupTask
from tests.conftest import UNI, auth


@pytest.fixture
def collab_setup(db, monkeypatch):
    db.collection("users").document("alice").update(
        {"role": "cr", "name": "Alice CR", "skills": ["Python", "Backend"], "sectionIds": ["BSCS-3A-CS2001"]}
    )
    db.collection("users").document("bob").update(
        {"role": "student", "name": "Bob Student", "skills": ["Frontend", "CSS"], "sectionIds": ["BSCS-3A-CS2001"]}
    )
    db.collection("universities").document(UNI).collection("sections").document(
        "BSCS-3A-CS2001"
    ).set(
        {
            "id": "BSCS-3A-CS2001",
            "uniId": UNI,
            "courseId": "CS2001",
            "courseCode": "CS2001",
            "courseTitle": "Data Structures",
            "crUid": "alice",
            "members": ["alice", "bob"],
        }
    )
    db.collection("vaultItems").document("shared-1").set(
        {
            "uid": "alice",
            "uniId": UNI,
            "courseId": "CS2001",
            "sectionId": "BSCS-3A-CS2001",
            "title": "Week 5 AVL Slides",
            "category": "slides",
            "visibility": "section",
            "summary": "Balanced BST rotations",
        }
    )

    from app.agents import group_project_manager

    async def fake_split(parts, *, members, due_at, today_iso, user_id):
        return GroupSplitResult(
            summary="Split into backend graph engine and frontend UI.",
            riskLevel="medium",
            riskReason="Tight 5-day deadline",
            tasks=[
                PlannedGroupTask(
                    id="gt-1",
                    title="Build Dijkstra engine",
                    description="Implement shortest path in Python",
                    ownerUid="alice",
                    ownerName="Alice CR",
                    dueAt=due_at,
                    estimatedHours=4.0,
                ),
                PlannedGroupTask(
                    id="gt-2",
                    title="Design visualizer UI",
                    description="Interactive canvas",
                    ownerUid="bob",
                    ownerName="Bob Student",
                    dueAt=due_at,
                    estimatedHours=4.0,
                ),
            ],
        )

    monkeypatch.setattr(group_project_manager, "run", fake_split)


def test_section_space_notes_hub_and_cr_pin(client, collab_setup):
    r_sec = client.get("/api/sections/BSCS-3A-CS2001", headers=auth("bob"))
    assert r_sec.status_code == 200
    assert len(r_sec.json()["sharedItems"]) == 1

    # Bob shares a note, Alice upvotes it and pins shared item
    r_note = client.post(
        "/api/sections/BSCS-3A-CS2001/notes",
        headers=auth("bob"),
        json={"title": "AVL Cheat Sheet", "topic": "AVL Trees", "content": "LL -> right rotate"},
    )
    assert r_note.status_code == 200
    note_id = r_note.json()["note"]["id"]

    r_up = client.post(
        f"/api/sections/BSCS-3A-CS2001/notes/{note_id}/upvote",
        headers=auth("alice"),
    )
    assert r_up.status_code == 200
    assert len(r_up.json()["note"]["upvotes"]) == 2

    # Non-CR cannot pin
    assert (
        client.post(
            "/api/sections/BSCS-3A-CS2001/items/shared-1/pin",
            headers=auth("bob"),
            json={"pinned": True},
        ).status_code
        == 403
    )
    # CR pins
    assert (
        client.post(
            "/api/sections/BSCS-3A-CS2001/items/shared-1/pin",
            headers=auth("alice"),
            json={"pinned": True},
        ).status_code
        == 200
    )


def test_group_workspace_split_update_and_nudge(client, db, collab_setup):
    r_grp = client.post(
        "/api/groups",
        headers=auth("alice"),
        json={
            "name": "DSA Project Team",
            "sectionId": "BSCS-3A-CS2001",
            "memberEmails": ["bob@nu.edu.pk"],
            "dueAt": "2026-12-18",
        },
    )
    assert r_grp.status_code == 200
    gid = r_grp.json()["group"]["id"]
    # Consent: bob is invited, not added, until he accepts.
    assert set(r_grp.json()["group"]["members"]) == {"alice"}
    assert r_grp.json()["group"]["pendingInvites"] == ["bob"]
    accepted = client.post(f"/api/groups/{gid}/invite/accept", headers=auth("bob"))
    assert accepted.status_code == 200
    assert set(accepted.json()["group"]["members"]) == {"alice", "bob"}

    # Cross-uni invite blocked
    assert (
        client.post(
            f"/api/groups/{gid}/invite",
            headers=auth("alice"),
            json={"email": "carol@neduet.edu.pk"},
        ).status_code
        == 403
    )

    # Split brief with Group Project Manager
    r_split = client.post(
        f"/api/groups/{gid}/split",
        headers=auth("alice"),
        json={"briefText": "Build a graph shortest-path visualizer in Python + HTML/CSS."},
    )
    assert r_split.status_code == 200
    assert len(r_split.json()["tasks"]) == 2
    assert r_split.json()["group"]["riskLevel"] == "medium"

    # Alice completes her task; Bob stays todo -> nudge nudges Bob only
    assert (
        client.patch(
            f"/api/groups/{gid}/tasks/gt-1",
            headers=auth("alice"),
            json={"status": "done"},
        ).status_code
        == 200
    )
    r_nudge = client.post(f"/api/groups/{gid}/nudge", headers=auth("alice"))
    assert r_nudge.status_code == 200
    assert r_nudge.json()["nudgedUids"] == ["bob"]
