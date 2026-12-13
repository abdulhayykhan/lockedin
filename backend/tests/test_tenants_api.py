"""Regression tests for Phase 1 tenant routes."""

from tests.conftest import UNI, auth


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_universities_listed_sorted(client):
    names = [u["name"] for u in client.get("/api/tenants/universities").json()["universities"]]
    assert names == sorted(names) and len(names) == 2


def test_validate_email_domain(client):
    ok = client.post("/api/tenants/validate-email", json={"email": " Alice@NU.edu.pk "})
    assert ok.status_code == 200 and ok.json()["uniId"] == UNI
    denied = client.post("/api/tenants/validate-email", json={"email": "x@gmail.com"})
    assert denied.status_code == 403
    assert client.post("/api/tenants/validate-email", json={"email": "nope"}).status_code == 422


def test_catalog_is_tenant_scoped(client):
    assert client.get(f"/api/tenants/{UNI}/catalog", headers=auth("alice")).status_code == 200
    assert client.get(f"/api/tenants/{UNI}/catalog", headers=auth("carol")).status_code == 403
    assert client.get(f"/api/tenants/{UNI}/catalog").status_code == 401


def test_onboarding_creates_sections_and_keeps_role(client, db):
    db.collection("users").document("erin").set({"uid": "erin", "email": "erin@nu.edu.pk", "role": "cr"})
    res = client.post(
        "/api/onboarding/complete",
        json={"name": "Erin", "degree": "BSCS", "semester": 3, "sectionName": "a", "confirmNewSection": True, "courseIds": ["CS2001"]},
        headers=auth("erin"),
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["role"] == "cr" and body["sectionIds"] == ["BSCS-3A-CS2001"]
    section = db.collection("universities").document(UNI).collection("sections").document("BSCS-3A-CS2001").get().to_dict()
    assert "erin" in section["members"]
