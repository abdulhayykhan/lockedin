"""DUET-only select-only section catalog."""

from collections import Counter

from app.services.academic import duet_section_catalog_entries
from tests.conftest import auth

DUET = "dawood-uet"


def _seed_duet(db):
    db.collection("universities").document(DUET).set(
        {
            "name": "Dawood University of Engineering & Technology",
            "shortName": "Dawood UET",
            "domains": ["duet.edu.pk"],
            "degrees": ["BSCS", "BSAI", "BSCY", "BSDS"],
            "pilotStatus": "live",
        }
    )
    uni = db.collection("universities").document(DUET)
    uni.collection("courses").document("AI-3202").set(
        {"code": "AI-3202", "title": "Machine Learning", "uniId": DUET, "semester": 5}
    )
    for entry in duet_section_catalog_entries():
        uni.collection("sectionCatalog").document(entry["id"]).set(entry)


def _duet_student(db, uid="duet-new"):
    db.collection("users").document(uid).set(
        {"uid": uid, "email": f"{uid}@students.duet.edu.pk", "role": "student"}
    )
    return uid


def _onboard(client, uid, **overrides):
    payload = {
        "name": "DUET Student",
        "degree": "BSAI",
        "semester": 5,
        "sectionName": "C",
        "courseIds": ["AI-3202"],
    }
    payload.update(overrides)
    return client.post("/api/onboarding/complete", json=payload, headers=auth(uid))


def test_duet_catalog_entries_counts():
    entries = duet_section_catalog_entries()
    assert len(entries) == 104
    assert Counter(e["degree"] for e in entries) == {
        "BSCS": 32,
        "BSAI": 24,
        "BSCY": 24,
        "BSDS": 24,
    }
    assert {e["semester"] for e in entries} == set(range(1, 9))
    assert {e["sectionCode"] for e in entries if e["degree"] == "BSCS"} == {"A", "B", "C", "D"}
    for degree in ("BSAI", "BSCY", "BSDS"):
        assert {e["sectionCode"] for e in entries if e["degree"] == degree} == {"A", "B", "C"}


def test_duet_catalog_lists_selectable_sections(client, db):
    _seed_duet(db)
    uid = _duet_student(db)
    db.collection("users").document(uid).update({"uniId": DUET})
    body = client.get(f"/api/tenants/{DUET}/catalog", headers=auth(uid)).json()
    cohorts = body["sectionCohorts"]
    assert len(cohorts) == 104
    assert all(c["catalog"] for c in cohorts)
    assert {c["name"] for c in cohorts if c["degree"] == "BSAI" and c["semester"] == 5} == {
        "BSAI-5A", "BSAI-5B", "BSAI-5C"
    }


def test_duet_onboarding_selects_catalog_section(client, db):
    _seed_duet(db)
    uid = _duet_student(db)
    res = _onboard(client, uid)
    assert res.status_code == 200, res.text
    assert res.json()["cohortName"] == "BSAI-5C"


def test_duet_onboarding_rejects_manual_section(client, db):
    _seed_duet(db)
    uid = _duet_student(db)
    res = _onboard(client, uid, sectionName="D", confirmNewSection=True)
    assert res.status_code == 400, res.text
    assert res.json()["detail"]["code"] == "section_not_in_catalog"
    assert res.json()["detail"]["availableSections"] == ["BSAI-5A", "BSAI-5B", "BSAI-5C"]


def test_other_university_manual_section_unchanged(client, db):
    db.collection("users").document("erin").set(
        {"uid": "erin", "email": "erin@nu.edu.pk", "role": "student"}
    )
    res = client.post(
        "/api/onboarding/complete",
        json={
            "name": "Erin", "degree": "BSCS", "semester": 3,
            "sectionName": "Z", "confirmNewSection": True,
            "courseIds": ["CS2001"],
        },
        headers=auth("erin"),
    )
    assert res.status_code == 200, res.text
    assert res.json()["cohortName"] == "BSCS-3Z"


def test_admin_can_add_selectable_section(client, db):
    _seed_duet(db)
    db.collection("users").document("admin").set(
        {"uid": "admin", "email": "admin@duet.edu.pk", "role": "platform_admin", "uniId": DUET}
    )
    res = client.post(
        f"/api/admin/universities/{DUET}/section-catalog",
        json={"degree": "BSAI", "semester": 5, "sectionCode": "D"},
        headers=auth("admin"),
    )
    assert res.status_code == 200, res.text
    assert res.json()["sectionCatalogEntry"]["id"] == "BSAI-5D"
    catalog = client.get(f"/api/admin/universities/{DUET}/catalog", headers=auth("admin")).json()
    assert len(catalog["sectionCatalog"]) == 105


def test_duet_legacy_manual_section_cannot_return(client, db):
    """A migrated legacy cohort (BSCY-5A-3) stays rejected for its member."""
    _seed_duet(db)
    uni = db.collection("universities").document(DUET)
    uni.collection("courses").document("CS-3110").set(
        {"code": "CS-3110", "title": "COAL", "uniId": DUET, "semester": 5}
    )
    legacy = "BSCY-5A-3-CS-3110"
    uni.collection("sections").document(legacy).set(
        {
            "id": legacy, "uniId": DUET, "degree": "BSCY", "semester": 5,
            "sectionCode": "A-3", "name": "BSCY-5A-3",
            "courseId": "CS-3110", "members": ["legacy-student"], "crUid": None,
        }
    )
    db.collection("users").document("legacy-student").set(
        {
            "uid": "legacy-student",
            "email": "legacy@students.duet.edu.pk",
            "role": "student", "uniId": DUET, "onboarded": True,
            "degree": "BSCY", "semester": 5, "sectionName": "C",
            "courses": ["CS-3110"], "sectionIds": ["BSCY-5C-CS-3110"],
        }
    )
    res = client.patch(
        "/api/profile/academic",
        headers=auth("legacy-student"),
        json={
            "degree": "BSCY", "semester": 5, "sectionName": "A-3",
            "confirmNewSection": True, "courseIds": ["CS-3110"],
        },
    )
    assert res.status_code == 400, res.text
    assert res.json()["detail"]["code"] == "section_not_in_catalog"
    profile = db.collection("users").document("legacy-student").get().to_dict()
    assert profile["sectionName"] == "C"
    assert profile["sectionIds"] == ["BSCY-5C-CS-3110"]
