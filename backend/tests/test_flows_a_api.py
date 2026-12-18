"""Chunk A user-flow fixes: UF-P0-09 section correctness at onboarding,
UF-P1-02 vault visibility control with open/download, UF-P1-04 academic
correction in Profile."""

from tests.conftest import UNI, auth
from tests.pdf_fixture import make_pdf

SECTION_A = "BSCS-3A-CS2001"
SECTION_A_DB = "BSCS-3A-CS2005"


def _seed_cohort(db, members=("alice", "bob")):
    sections = db.collection("universities").document(UNI).collection("sections")
    sections.document(SECTION_A).set(
        {
            "id": SECTION_A, "uniId": UNI, "name": "BSCS-3A", "sectionCode": "A",
            "degree": "BSCS", "semester": 3, "courseId": "CS2001",
            "courseCode": "CS2001", "courseTitle": "Data Structures",
            "crUid": "alice", "members": list(members),
        }
    )
    sections.document(SECTION_A_DB).set(
        {
            "id": SECTION_A_DB, "uniId": UNI, "name": "BSCS-3A", "sectionCode": "A",
            "degree": "BSCS", "semester": 3, "courseId": "CS2005",
            "courseCode": "CS2005", "courseTitle": "Database Systems",
            "crUid": "alice", "members": ["alice"],
        }
    )
    for uid in members:
        db.collection("users").document(uid).update(
            {
                "name": uid.title(), "degree": "BSCS", "semester": 3,
                "sectionName": "A",
                "sectionIds": [SECTION_A, SECTION_A_DB] if uid == "alice" else [SECTION_A],
            }
        )


def _section_doc(db, section_id):
    return (
        db.collection("universities").document(UNI).collection("sections")
        .document(section_id).get().to_dict()
    )


def _new_student(db, uid="erin"):
    db.collection("users").document(uid).set(
        {"uid": uid, "email": f"{uid}@nu.edu.pk", "role": "student"}
    )


def _onboard(client, uid="erin", **overrides):
    payload = {
        "name": "Erin", "degree": "BSCS", "semester": 3,
        "sectionName": "A", "courseIds": ["CS2001"],
    }
    payload.update(overrides)
    return client.post("/api/onboarding/complete", json=payload, headers=auth(uid))


# ------------------------------------------------------------- UF-P0-09


def test_catalog_cohorts_show_member_count_without_roster(client, db):
    _seed_cohort(db)
    body = client.get(f"/api/tenants/{UNI}/catalog", headers=auth("alice")).json()
    cohorts = body["sectionCohorts"]
    assert len(cohorts) == 1
    cohort = cohorts[0]
    assert cohort["name"] == "BSCS-3A"
    assert cohort["memberCount"] == 2  # union across course sections
    assert cohort["courseIds"] == ["CS2001", "CS2005"]
    for section in body["sections"]:
        assert "members" not in section and "crUid" not in section
        assert section["memberCount"] >= 1


def test_onboarding_joins_existing_section_without_confirmation(client, db):
    _seed_cohort(db)
    _new_student(db)
    # Full cohort name as printed on a timetable lands in the same section.
    res = _onboard(client, sectionName="BSCS-3A")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["cohortName"] == "BSCS-3A"
    assert body["sectionMemberCount"] == 2
    assert body["createdNewSection"] is False
    assert "erin" in _section_doc(db, SECTION_A)["members"]


def test_onboarding_new_section_needs_explicit_confirmation(client, db):
    _seed_cohort(db)
    _new_student(db)
    res = _onboard(client, sectionName="B")
    assert res.status_code == 409, res.text
    detail = res.json()["detail"]
    assert detail["code"] == "new_section_confirmation_required"
    assert detail["cohort"]["name"] == "BSCS-3B"
    near = {c["name"]: c["memberCount"] for c in detail["nearMatches"]}
    assert near == {"BSCS-3A": 2}
    # Nothing was written: no section, no onboarded profile.
    assert _section_doc(db, "BSCS-3B-CS2001") is None
    assert not db.collection("users").document("erin").get().to_dict().get("onboarded")

    res = _onboard(client, sectionName="3B", confirmNewSection=True)
    assert res.status_code == 200, res.text
    assert res.json()["createdNewSection"] is True
    assert res.json()["sectionName"] == "B"
    assert _section_doc(db, "BSCS-3B-CS2001")["members"] == ["erin"]


def test_onboarding_validates_degree_and_courses(client, db):
    _seed_cohort(db)
    _new_student(db)
    assert _onboard(client, degree="BSSE").status_code == 400  # not in catalog
    assert _onboard(client, courseIds=["XX9999"]).status_code == 400
    # A course that exists only in another tenant is unknown here.
    db.collection("universities").document("ned-uet").collection("courses").document(
        "NED101"
    ).set({"code": "NED101", "title": "Other tenant course", "uniId": "ned-uet"})
    assert _onboard(client, courseIds=["NED101"]).status_code == 400


def test_onboarding_custom_course_matching_catalog_reuses_it(client, db):
    _seed_cohort(db)
    _new_student(db)
    res = _onboard(
        client,
        courseIds=[],
        customCourses=[{"code": "cs2001", "title": "Hijacked title"}],
    )
    assert res.status_code == 200, res.text
    assert res.json()["courses"] == ["CS2001"]
    course = (
        db.collection("universities").document(UNI).collection("courses")
        .document("CS2001").get().to_dict()
    )
    assert course["title"] == "Data Structures"


# ------------------------------------------------------------- UF-P1-04


def test_academic_correction_moves_memberships_and_clears_cr(client, db):
    _seed_cohort(db)
    db.collection("users").document("alice").update({"role": "cr"})
    res = client.patch(
        "/api/profile/academic",
        headers=auth("alice"),
        json={
            "degree": "BSCS", "semester": 3, "sectionName": "B",
            "confirmNewSection": True, "courseIds": ["CS2001"],
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["cohortName"] == "BSCS-3B"
    assert body["joinedSectionIds"] == ["BSCS-3B-CS2001"]
    assert set(body["leftSectionIds"]) == {SECTION_A, SECTION_A_DB}
    assert set(body["crSectionsLeft"]) == {SECTION_A, SECTION_A_DB}
    assert body["role"] == "student"
    old = _section_doc(db, SECTION_A)
    assert "alice" not in old["members"] and old["crUid"] is None
    assert _section_doc(db, "BSCS-3B-CS2001")["members"] == ["alice"]
    profile = db.collection("users").document("alice").get().to_dict()
    assert profile["sectionName"] == "B"
    assert profile["courses"] == ["CS2001"]
    assert profile["sectionIds"] == ["BSCS-3B-CS2001"]


def test_academic_correction_without_confirmation_changes_nothing(client, db):
    _seed_cohort(db)
    res = client.patch(
        "/api/profile/academic",
        headers=auth("alice"),
        json={
            "degree": "BSCS", "semester": 3, "sectionName": "Z",
            "courseIds": ["CS2001"],
        },
    )
    assert res.status_code == 409, res.text
    assert "alice" in _section_doc(db, SECTION_A)["members"]
    profile = db.collection("users").document("alice").get().to_dict()
    assert profile["sectionName"] == "A"


def test_academic_course_only_change_keeps_legacy_membership(client, db):
    _seed_cohort(db)
    legacy = "BSCS-3A-LEGACY1"
    db.collection("universities").document(UNI).collection("sections").document(
        legacy
    ).set({"id": legacy, "uniId": UNI, "courseId": "LEGACY1", "members": ["alice"]})
    db.collection("users").document("alice").update(
        {"sectionIds": [SECTION_A, SECTION_A_DB, legacy]}
    )
    res = client.patch(
        "/api/profile/academic",
        headers=auth("alice"),
        json={
            "degree": "BSCS", "semester": 3, "sectionName": "A",
            "courseIds": ["CS2001"],
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["leftSectionIds"] == [SECTION_A_DB]
    assert legacy in body["sectionIds"]
    assert "alice" in _section_doc(db, legacy)["members"]
    assert "alice" not in _section_doc(db, SECTION_A_DB)["members"]


def test_academic_correction_requires_onboarding(client, db):
    _new_student(db)
    res = client.patch(
        "/api/profile/academic",
        headers=auth("erin"),
        json={"degree": "BSCS", "semester": 3, "sectionName": "A", "courseIds": ["CS2001"]},
    )
    assert res.status_code == 403


# ------------------------------------------------------------- UF-P1-02


def _vault_item(db, item_id="item-1", *, uid="alice", visibility="private",
                section_id=None, course_id="CS2001", pinned=False, storage=None):
    if storage is not None:
        storage.blobs[f"tenants/{UNI}/users/{uid}/vault/x/avl.pdf"] = make_pdf("AVL trees.")
    db.collection("vaultItems").document(item_id).set(
        {
            "id": item_id, "uid": uid, "uniId": UNI, "kind": "file",
            "courseId": course_id, "title": "AVL notes", "category": "notes",
            "visibility": visibility, "sectionId": section_id, "pinned": pinned,
            "fileName": "avl.pdf", "mimeType": "application/pdf",
            "storagePath": f"tenants/{UNI}/users/{uid}/vault/x/avl.pdf",
            "summary": "AVL trees.", "createdAt": "2026-12-01T00:00:00+00:00",
        }
    )
    db.collection("chunks").document(f"{item_id}-chunk").set(
        {
            "itemId": item_id, "uid": uid, "uniId": UNI, "index": 0,
            "text": "AVL trees.", "visibility": visibility, "sectionId": section_id,
            "courseId": course_id,
        }
    )


def _chunk(db, item_id="item-1"):
    return db.collection("chunks").document(f"{item_id}-chunk").get().to_dict()


def _item(db, item_id="item-1"):
    return db.collection("vaultItems").document(item_id).get().to_dict()


def _set_visibility(client, payload, uid="alice", item_id="item-1"):
    return client.patch(
        f"/api/vault/items/{item_id}/visibility", headers=auth(uid), json=payload
    )


def test_widen_to_section_moderates_and_syncs_chunks(client, db, stubs, fake_storage):
    _seed_cohort(db)
    _vault_item(db, storage=fake_storage)
    res = _set_visibility(client, {"visibility": "section"})
    assert res.status_code == 200, res.text
    assert res.json()["moderated"] is True
    assert res.json()["item"]["sectionId"] == SECTION_A
    assert _chunk(db)["visibility"] == "section"
    assert _chunk(db)["sectionId"] == SECTION_A
    # Classmate in the section can now open and download.
    assert client.get("/api/vault/items/item-1/download-url", headers=auth("bob")).status_code == 200
    dl = client.get(
        "/api/vault/items/item-1/download-url?download=true", headers=auth("bob")
    )
    assert dl.status_code == 200
    assert "download=avl.pdf" in dl.json()["url"]
    assert dl.json()["fileName"] == "avl.pdf"


def test_widen_blocked_or_unavailable_fails_closed(client, db, stubs, monkeypatch, fake_storage):
    _seed_cohort(db)
    _vault_item(db, storage=fake_storage)
    from app.agents.moderation import ModerationResult

    stubs.moderation = ModerationResult(decision="block", reason="Spam.")
    res = _set_visibility(client, {"visibility": "public"})
    assert res.status_code == 400
    assert _item(db)["visibility"] == "private"
    assert _chunk(db)["visibility"] == "private"

    from app.agents import moderation

    async def unavailable(text, *, context, user_id):
        raise RuntimeError("quota")

    monkeypatch.setattr(moderation, "run", unavailable)
    res = _set_visibility(client, {"visibility": "section"})
    assert res.status_code == 503
    assert _item(db)["visibility"] == "private"
    assert _item(db)["sectionId"] is None


def test_narrow_and_retract_skip_moderation(client, db, stubs):
    _seed_cohort(db)
    _vault_item(db, visibility="public", pinned=True)
    calls_before = stubs.calls.count("moderation")
    res = _set_visibility(client, {"visibility": "section", "sectionId": SECTION_A})
    assert res.status_code == 200, res.text
    assert res.json()["moderated"] is False

    res = _set_visibility(client, {"visibility": "private"})
    assert res.status_code == 200, res.text
    assert stubs.calls.count("moderation") == calls_before
    item = _item(db)
    assert item["visibility"] == "private"
    assert item["sectionId"] is None
    assert item["pinned"] is False
    assert _chunk(db)["visibility"] == "private"
    # Retracted: classmate access is gone.
    assert client.get("/api/vault/items/item-1/download-url", headers=auth("bob")).status_code == 404


def test_section_to_other_section_is_widening(client, db, stubs, fake_storage):
    _seed_cohort(db)
    other = "BSCS-3B-CS2001"
    db.collection("universities").document(UNI).collection("sections").document(
        other
    ).set(
        {
            "id": other, "uniId": UNI, "name": "BSCS-3B", "sectionCode": "B",
            "degree": "BSCS", "semester": 3, "courseId": "CS2001",
            "members": ["alice"],
        }
    )
    db.collection("users").document("alice").update(
        {"sectionIds": [SECTION_A, SECTION_A_DB, other]}
    )
    _vault_item(db, visibility="section", section_id=SECTION_A, storage=fake_storage)
    from app.agents.moderation import ModerationResult

    stubs.moderation = ModerationResult(decision="escalate", reason="Borderline.")
    res = _set_visibility(client, {"visibility": "section", "sectionId": other})
    assert res.status_code == 409
    assert _item(db)["sectionId"] == SECTION_A


def test_visibility_validation_and_ownership(client, db, stubs, fake_storage):
    _seed_cohort(db)
    _vault_item(db, storage=fake_storage)
    # Not the owner.
    assert _set_visibility(client, {"visibility": "public"}, uid="bob").status_code == 404
    # A section the owner does not belong to.
    res = _set_visibility(client, {"visibility": "section", "sectionId": "BSCS-3B-CS2001"})
    assert res.status_code == 400
    # Own section, wrong course for the item.
    res = _set_visibility(client, {"visibility": "section", "sectionId": SECTION_A_DB})
    assert res.status_code == 400
    # University alias canonicalizes to the stored public value.
    res = _set_visibility(client, {"visibility": "university"})
    assert res.status_code == 200, res.text
    assert _item(db)["visibility"] == "public"
    assert _item(db)["sectionId"] is None
    # Cross-tenant student still cannot download a university item.
    assert client.get("/api/vault/items/item-1/download-url", headers=auth("carol")).status_code == 404


def test_move_to_other_course_retracts_section_sharing(client, db, stubs, fake_storage):
    _seed_cohort(db)
    _vault_item(db, visibility="section", section_id=SECTION_A, pinned=True, storage=fake_storage)
    res = client.patch(
        "/api/vault/items/item-1",
        headers=auth("alice"),
        json={"courseId": "CS2005", "week": 2, "title": "AVL notes"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["sharingRetracted"] is True
    assert _item(db)["visibility"] == "private"
    assert _chunk(db)["visibility"] == "private"


def test_undo_visibility_retracts_chunks(client, db, stubs, fake_storage):
    _seed_cohort(db)
    _vault_item(db, storage=fake_storage)
    res = _set_visibility(client, {"visibility": "section"})
    run_id = res.json()["runId"]
    res = client.post(f"/api/agents/runs/{run_id}/undo", headers=auth("alice"))
    assert res.status_code == 200, res.text
    assert _item(db)["visibility"] == "private"
    assert _chunk(db)["visibility"] == "private"
    assert _chunk(db)["sectionId"] is None


def test_section_space_cards_hide_owner_uid_and_pin_is_scoped(client, db):
    _seed_cohort(db)
    _vault_item(db, uid="bob", visibility="section", section_id=SECTION_A)
    body = client.get(f"/api/sections/{SECTION_A}", headers=auth("alice")).json()
    item = body["sharedItems"][0]
    assert item["visibility"] == "section"
    assert item["contributorName"] == "Bob"
    assert "uid" not in item
    assert body["section"]["memberCount"] == 2

    # Alice is CR, but cannot pin a private item or another section's item.
    _vault_item(db, "private-1", uid="bob", visibility="private")
    res = client.post(
        f"/api/sections/{SECTION_A}/items/private-1/pin",
        headers=auth("alice"), json={"pinned": True},
    )
    assert res.status_code == 404
    res = client.post(
        f"/api/sections/{SECTION_A}/items/item-1/pin",
        headers=auth("alice"), json={"pinned": True},
    )
    assert res.status_code == 200, res.text
