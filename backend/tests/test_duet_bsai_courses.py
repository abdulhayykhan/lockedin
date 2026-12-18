"""DUET BSAI semester 1-5 select-only course catalog."""

from collections import Counter

from app.services.academic import duet_bsai_course_catalog_entries, duet_section_catalog_entries
from tests.conftest import auth

DUET = "dawood-uet"


def _seed(db):
    db.collection("universities").document(DUET).set({
        "name": "Dawood University of Engineering & Technology",
        "shortName": "Dawood UET",
        "domains": ["duet.edu.pk"],
        "degrees": ["BSCS", "BSAI", "BSCY", "BSDS"], "pilotStatus": "live",
    })
    uni = db.collection("universities").document(DUET)
    for entry in duet_section_catalog_entries():
        uni.collection("sectionCatalog").document(entry["id"]).set(entry)
    for entry in duet_bsai_course_catalog_entries():
        uni.collection("courses").document(entry["id"]).set(entry)


def _student(db, uid="bsai-new"):
    db.collection("users").document(uid).set(
        {"uid": uid, "email": f"{uid}@students.duet.edu.pk", "role": "student", "uniId": DUET}
    )
    return uid


def test_bsai_course_counts():
    entries = duet_bsai_course_catalog_entries()
    assert len(entries) == 29
    assert Counter(e["semester"] for e in entries) == {1: 5, 2: 6, 3: 6, 4: 6, 5: 6}
    assert len({e["code"] for e in entries}) == 29
    assert all(e["degrees"] == ["BSAI"] for e in entries)


def test_catalog_has_bsai_courses(client, db):
    _seed(db)
    uid = _student(db)
    body = client.get(f"/api/tenants/{DUET}/catalog", headers=auth(uid)).json()
    bsai = [c for c in body["courses"] if c.get("degrees") == ["BSAI"]]
    assert len(bsai) == 29
    assert {c["code"] for c in bsai if c["semester"] == 1} == {
        "CS-1101", "HS-1003", "IT-1501", "NS-1001", "NS-1008"
    }


def test_bsai_onboarding_selects_semester_courses(client, db):
    _seed(db)
    uid = _student(db)
    res = client.post("/api/onboarding/complete", headers=auth(uid), json={
        "name": "BSAI Student", "degree": "BSAI", "semester": 1,
        "sectionName": "A", "courseIds": ["CS-1101", "NS-1008"],
    })
    assert res.status_code == 200, res.text
    assert res.json()["courses"] == ["CS-1101", "NS-1008"]


def test_bsai_rejects_wrong_semester_and_manual_course(client, db):
    _seed(db)
    uid = _student(db)
    wrong = client.post("/api/onboarding/complete", headers=auth(uid), json={
        "name": "BSAI Student", "degree": "BSAI", "semester": 1,
        "sectionName": "A", "courseIds": ["AI-3202"],
    })
    assert wrong.status_code == 400
    manual = client.post("/api/onboarding/complete", headers=auth(uid), json={
        "name": "BSAI Student", "degree": "BSAI", "semester": 1,
        "sectionName": "A", "courseIds": ["CS-1101"],
        "customCourses": [{"code": "XX-1001", "title": "Manual", "department": "AI", "creditHours": 3}],
    })
    assert manual.status_code == 400
    assert "Manual course entry" in manual.text
