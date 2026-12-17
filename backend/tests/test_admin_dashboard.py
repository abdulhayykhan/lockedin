"""Advanced admin dashboard: stats, users, activity, content, safe actions."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from tests.conftest import UNI, auth

ROOT = Path(__file__).resolve().parents[2]


def _admin(db, uid="admin", role="platform_admin", uni=UNI):
    db.collection("users").document(uid).set({
        "uid": uid, "name": "Admin", "email": f"{uid}@nu.edu.pk",
        "role": role, "uniId": uni, "degree": "BSCS", "semester": 5,
        "sectionName": "A", "onboarded": True,
        "createdAt": datetime.now(timezone.utc).isoformat(),
    })
    return uid


def _seed(db):
    _admin(db)
    now = datetime.now(timezone.utc)
    db.collection("users").document("alice").update({
        "name": "Alice Student", "degree": "BSCS", "semester": 5,
        "sectionName": "A", "createdAt": (now - timedelta(days=2)).isoformat(),
    })
    db.collection("users").document("bob").update({
        "name": "Bob Student", "degree": "BSAI", "semester": 3,
        "sectionName": "B", "createdAt": (now - timedelta(days=20)).isoformat(),
    })
    db.collection("vaultItems").document("v1").set({
        "uid": "alice", "uniId": UNI, "title": "ML notes", "courseCode": "AI-3202",
        "visibility": "section", "status": "ready", "sizeBytes": 2048,
        "createdAt": now.isoformat(),
    })
    db.collection("vaultItems").document("v2").set({
        "uid": "bob", "uniId": UNI, "title": "Private notes", "courseCode": "CS-1101",
        "visibility": "private", "status": "ready", "sizeBytes": 1024,
        "createdAt": now.isoformat(),
    })
    db.collection("agentRuns").document("r1").set({
        "uid": "alice", "uniId": UNI, "agent": "tutor", "trigger": "study.ask",
        "inputSummary": "Explain SVM", "outputSummary": "Explained SVM",
        "status": "completed", "createdAt": now.isoformat(),
    })
    db.collection("byokKeys").document("alice").set({
        "uid": "alice", "provider": "gemini", "ciphertext": "SECRET-CIPHERTEXT",
        "fallback": {"provider": "groq", "ciphertext": "SECRET-FALLBACK"},
    })
    db.collection("pushSubscriptions").document("p1").set({"uid": "alice", "endpoint": "https://example.invalid/push"})
    db.collection("feedbackReports").document("f1").set({
        "uid": "alice", "uniId": UNI, "type": "issue", "message": "Vault slow",
        "name": "Alice Student", "email": "alice@nu.edu.pk", "status": "new",
        "createdAt": now.isoformat(),
    })
    db.collection("deadlines").document("d1").set({
        "uniId": UNI, "title": "Quiz", "courseCode": "AI-3202",
        "dueAt": (now + timedelta(days=1)).isoformat(), "status": "confirmed",
        "createdAt": now.isoformat(),
    })


def test_dashboard_stats_and_no_byok_secret(client, db):
    _seed(db)
    res = client.get(f"/api/admin/dashboard?uniId={UNI}", headers=auth("admin"))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["summary"]["users"] == 3
    assert body["summary"]["vaultItems"] == 2
    assert body["summary"]["sharedItems"] == 1
    assert body["summary"]["byokConnected"] == 1
    assert body["summary"]["byokFallback"] == 1
    assert body["summary"]["pushSubscriptions"] == 1
    assert body["summary"]["newFeedback"] == 1
    assert len(body["trend14d"]) == 14
    assert "SECRET" not in res.text


def test_users_search_filters_and_actions(client, db):
    _seed(db)
    res = client.get(f"/api/admin/users?uniId={UNI}&q=alice&degree=BSCS&semester=5", headers=auth("admin"))
    assert res.status_code == 200, res.text
    assert res.json()["total"] == 1
    row = res.json()["users"][0]
    assert row["email"] == "alice@nu.edu.pk"
    assert row["vaultCount"] == 1
    assert row["byok"]["providers"] == ["gemini", "groq"]
    assert "SECRET" not in res.text

    res = client.patch("/api/admin/users/bob", headers=auth("admin"), json={
        "role": "university_admin", "sharingRestricted": True, "reason": "test",
    })
    assert res.status_code == 200, res.text
    bob = db.collection("users").document("bob").get().to_dict()
    assert bob["role"] == "university_admin"
    assert bob["sharingRestricted"] is True
    audit = [d.to_dict() for d in db.collection("adminAuditLog").stream()]
    assert any(item["action"] == "admin.user_update" for item in audit)


def test_activity_and_content(client, db):
    _seed(db)
    res = client.get(f"/api/admin/activity?uniId={UNI}&kind=agent&q=SVM", headers=auth("admin"))
    assert res.status_code == 200, res.text
    assert res.json()["total"] == 1
    assert res.json()["activity"][0]["actorName"] == "Alice Student"

    res = client.get(f"/api/admin/content?uniId={UNI}", headers=auth("admin"))
    assert res.status_code == 200, res.text
    assert res.json()["counts"]["vaultItems"] == 2
    assert res.json()["counts"]["deadlines"] == 1
    assert res.json()["recentVault"][0]["ownerName"] in {"Alice Student", "Bob Student"}


def test_non_admin_and_tenant_scope(client, db):
    _seed(db)
    for path in ("/api/admin/dashboard", "/api/admin/users", "/api/admin/activity", "/api/admin/content"):
        assert client.get(path, headers=auth("alice")).status_code == 403
    _admin(db, uid="uniadmin", role="university_admin", uni=UNI)
    assert client.get("/api/admin/dashboard?uniId=ned-uet", headers=auth("uniadmin")).status_code == 403
    res = client.get("/api/admin/users", headers=auth("uniadmin"))
    assert res.status_code == 200
    assert all(row["uniId"] == UNI for row in res.json()["users"])
    # University admin cannot grant platform admin.
    res = client.patch("/api/admin/users/bob", headers=auth("uniadmin"), json={"role": "platform_admin"})
    assert res.status_code == 403


def test_admin_page_is_organized_and_plain():
    html = (ROOT / "frontend/admin.html").read_text()
    js = (ROOT / "frontend/js/pages/admin.js").read_text()
    for label in ("Overview", "Users", "Activity", "Content", "Moderation", "Feedback", "Catalog", "Jobs &amp; system"):
        assert label in html
    for text in ("Aaj ki summary", "Saare users", "Recent activity", "Student feedback", "System health"):
        assert text in html
    assert "/api/admin/dashboard" in js
    assert "/api/admin/users" in js
    assert "innerHTML" not in js
