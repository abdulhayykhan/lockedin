"""Feedback reports: stored, emailed to operator, admin visible."""

from pathlib import Path

from app.routers import feedback as feedback_router
from app.services.email_auth import FEEDBACK_RECIPIENT, build_feedback_message
from tests.conftest import auth


def _student(db, uid="fb-student"):
    db.collection("users").document(uid).set({
        "uid": uid, "email": f"{uid}@students.duet.edu.pk", "role": "student",
        "uniId": "dawood-uet", "name": "Feedback Student", "degree": "BSAI",
        "semester": 5, "sectionName": "A", "onboarded": True,
    })
    return uid


def test_feedback_email_recipient():
    msg = build_feedback_message("lockedin@example.com", {
        "type": "issue", "name": "Feedback Student",
        "email": "fb-student@students.duet.edu.pk", "message": "Vault search broke",
        "page": "/vault", "id": "abc",
    })
    assert msg["To"] == FEEDBACK_RECIPIENT == "24f-ai-051@students.duet.edu.pk"
    assert "Vault search broke" in msg.get_content()


def test_feedback_stored_and_emailed(client, db, monkeypatch):
    uid = _student(db)
    sent = {}

    async def fake_send(settings, record):
        sent.update(record)

    monkeypatch.setattr(feedback_router.email_auth, "smtp_is_configured", lambda settings: True)
    monkeypatch.setattr(feedback_router.email_auth, "reserve_global_email", lambda db, settings, category="reminder": "2026-12-18")
    monkeypatch.setattr(feedback_router.email_auth, "send_feedback_email", fake_send)
    res = client.post("/api/feedback", headers=auth(uid), json={
        "type": "suggestion", "message": "Add timetable import", "page": "/profile",
    })
    assert res.status_code == 200, res.text
    assert res.json()["emailSent"] is True
    assert sent["name"] == "Feedback Student"
    rows = list(db.collection("feedbackReports").stream())
    assert len(rows) == 1
    assert rows[0].to_dict()["emailStatus"] == "sent"


def test_feedback_saved_honestly_when_email_paused(client, db, monkeypatch):
    uid = _student(db)
    monkeypatch.setattr(feedback_router.email_auth, "smtp_is_configured", lambda settings: False)
    res = client.post("/api/feedback", headers=auth(uid), json={
        "type": "issue", "message": "Calendar did not load", "page": "/calendar",
    })
    assert res.status_code == 200
    assert res.json()["emailSent"] is False
    assert "saved" in res.json()["message"]
    assert len(list(db.collection("feedbackReports").stream())) == 1


def test_feedback_requires_auth(client):
    assert client.post("/api/feedback", json={"type": "issue", "message": "broken page"}).status_code == 401


def test_admin_can_list_feedback(client, db):
    _student(db)
    db.collection("feedbackReports").document("r1").set({
        "id": "r1", "type": "issue", "message": "broken", "createdAt": "2026-12-18T00:00:00Z",
    })
    db.collection("users").document("admin").set({
        "uid": "admin", "email": "admin@duet.edu.pk", "role": "platform_admin", "uniId": "dawood-uet",
    })
    res = client.get("/api/admin/feedback", headers=auth("admin"))
    assert res.status_code == 200, res.text
    assert res.json()["feedback"][0]["message"] == "broken"


def test_feedback_has_sidebar_page_and_is_removed_from_profile():
    root = Path(__file__).resolve().parents[2]
    ui = (root / "frontend/js/lib/ui.js").read_text(encoding="utf-8")
    profile = (root / "frontend/profile.html").read_text(encoding="utf-8")
    profile_js = (root / "frontend/js/pages/profile.js").read_text(encoding="utf-8")
    feedback = (root / "frontend/feedback.html").read_text(encoding="utf-8")
    feedback_js = (root / "frontend/js/pages/feedback.js").read_text(encoding="utf-8")
    vercel = (root / "vercel.json").read_text(encoding="utf-8")

    assert "FEEDBACK_ICON_PATHS" in ui
    assert "addFeedbackNavLink();" in ui
    assert 'document.querySelector(".app-sidebar")' in ui
    assert 'text: "Help"' in ui
    assert ui.count('text: "Report / Feedback"') == 2
    assert ui.count("createNavIcon(FEEDBACK_ICON_PATHS)") == 2
    assert 'href: "/feedback"' in ui
    assert "/profile#feedback" not in ui
    assert 'id="feedback"' not in profile
    assert "feedback-form" not in profile
    assert "feedback-form" not in profile_js
    assert "Report an issue or suggest something" in feedback
    assert 'src="js/pages/feedback.js' in feedback
    assert 'apiFetch("/api/feedback"' in feedback_js
    assert '"source": "/feedback"' in vercel
    assert '"destination": "/feedback.html"' in vercel
