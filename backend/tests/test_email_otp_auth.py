"""Tests for 6-digit university email OTP authentication routes and service."""

from types import SimpleNamespace

import pytest
from firebase_admin import auth as fb_auth

from app.config import get_settings
from app.routers import auth as auth_router
from app.services import email_auth
from tests.conftest import seed_basic


@pytest.fixture(autouse=True)
def _reset_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _configure_smtp(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "465")
    monkeypatch.setenv("SMTP_SECURITY", "ssl")
    monkeypatch.setenv("SMTP_USER", "sender@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "app-password-secret")
    monkeypatch.setenv("OTP_RESEND_COOLDOWN_SECONDS", "45")
    get_settings.cache_clear()


def test_send_code_rejects_unlisted_domain(client, db, monkeypatch):
    _configure_smtp(monkeypatch)
    r = client.post("/api/auth/send-code", json={"email": "student@gmail.com"})
    assert r.status_code == 403


def test_send_code_returns_503_when_smtp_unconfigured(client, db, monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "")
    monkeypatch.setenv("SMTP_USER", "")
    monkeypatch.setenv("SMTP_PASSWORD", "")
    get_settings.cache_clear()

    r = client.post("/api/auth/send-code", json={"email": "k231234@nu.edu.pk"})
    assert r.status_code == 503


def test_send_code_reports_502_on_smtp_failure(client, db, monkeypatch):
    _configure_smtp(monkeypatch)

    def _boom(*_args, **_kwargs):
        raise OSError("SMTP unreachable")

    monkeypatch.setattr(email_auth, "_send_via_smtp_sync", _boom)
    r = client.post("/api/auth/send-code", json={"email": "k231234@nu.edu.pk"})
    assert r.status_code == 502
    assert db.all(email_auth.OTP_COLLECTION) == {}


def test_otp_send_verify_creates_verified_user_and_custom_token(client, db, monkeypatch):
    _configure_smtp(monkeypatch)
    db.collection("universities").document("dawood-uet").set(
        {"name": "Dawood UET", "shortName": "DUET", "domains": ["duet.edu.pk"]}
    )

    sent_payloads = []

    def _capture_send(settings, recipient, code, uni_name):
        sent_payloads.append((recipient, code, uni_name))

    monkeypatch.setattr(email_auth, "_send_via_smtp_sync", _capture_send)

    r1 = client.post("/api/auth/send-code", json={"email": "24f-ai-051@students.duet.edu.pk"})
    assert r1.status_code == 200, r1.text
    body = r1.json()
    assert body["sent"] is True
    assert body["uniId"] == "dawood-uet"
    assert len(sent_payloads) == 1
    recipient, code, uni_name = sent_payloads[0]
    assert recipient == "24f-ai-051@students.duet.edu.pk"
    assert len(code) == 6 and code.isdigit()
    assert uni_name == "Dawood UET"

    # Stored OTP must be salted+hashed, never plaintext.
    stored = list(db.all(email_auth.OTP_COLLECTION).values())[0]
    assert stored["codeHash"] != code
    assert code not in str(stored)

    # Cooldown prevents immediate resend spam.
    r_cool = client.post("/api/auth/send-code", json={"email": "24f-ai-051@students.duet.edu.pk"})
    assert r_cool.status_code == 429

    # Wrong code decrements remaining attempts without issuing a token.
    wrong = "000000" if code != "000000" else "999999"
    r_bad = client.post("/api/auth/verify-code", json={"email": "24f-ai-051@students.duet.edu.pk", "code": wrong})
    assert r_bad.status_code == 400

    # Correct code verifies user and mints custom token.
    created_users = []
    monkeypatch.setattr(auth_router, "init_firebase", lambda: None)

    def _missing_user(_email):
        raise fb_auth.UserNotFoundError("not found")

    def _create_user(**kwargs):
        created_users.append(kwargs)
        return SimpleNamespace(uid="uid-duet-051", email=kwargs["email"], email_verified=kwargs["email_verified"])

    monkeypatch.setattr(auth_router.fb_auth, "get_user_by_email", _missing_user)
    monkeypatch.setattr(auth_router.fb_auth, "create_user", _create_user)
    monkeypatch.setattr(auth_router.fb_auth, "create_custom_token", lambda uid: b"custom-tok-" + uid.encode())

    r_ok = client.post(
        "/api/auth/verify-code",
        json={
            "email": "24F-AI-051@students.duet.edu.pk",
            "code": f" {code[:3]} {code[3:]} ",
            "password": "StrongPassword123",
        },
    )
    assert r_ok.status_code == 200, r_ok.text
    res = r_ok.json()
    assert res["customToken"] == "custom-tok-uid-duet-051"
    assert res["uniId"] == "dawood-uet"
    assert res["passwordConfigured"] is True
    assert created_users[0]["email_verified"] is True
    assert created_users[0]["password"] == "StrongPassword123"
    # OTP is single-use and deleted after verification.
    assert db.all(email_auth.OTP_COLLECTION) == {}


def test_verify_code_locks_after_max_attempts(client, db, monkeypatch):
    _configure_smtp(monkeypatch)
    monkeypatch.setenv("OTP_MAX_ATTEMPTS", "2")
    get_settings.cache_clear()
    seed_basic(db)

    monkeypatch.setattr(email_auth, "_send_via_smtp_sync", lambda *_: None)
    assert client.post("/api/auth/send-code", json={"email": "alice@nu.edu.pk"}).status_code == 200

    # Set a deterministic OTP by updating hash directly via stored doc or using invalid attempts.
    doc = list(db.all(email_auth.OTP_COLLECTION).values())[0]
    for candidate in ("000000", "111111"):
        if email_auth.hash_otp(doc["salt"], candidate) != doc["codeHash"]:
            wrong = candidate
            break

    r1 = client.post("/api/auth/verify-code", json={"email": "alice@nu.edu.pk", "code": wrong})
    assert r1.status_code == 400
    r2 = client.post("/api/auth/verify-code", json={"email": "alice@nu.edu.pk", "code": wrong})
    assert r2.status_code == 429
    assert db.all(email_auth.OTP_COLLECTION) == {}


def test_send_code_enforces_per_ip_rate_limit(client, db, monkeypatch):
    _configure_smtp(monkeypatch)
    monkeypatch.setenv("OTP_IP_MAX_PER_HOUR", "2")
    get_settings.cache_clear()
    seed_basic(db)
    monkeypatch.setattr(email_auth, "_send_via_smtp_sync", lambda *_: None)

    # Spoofed first entry differs per request in real attacks; the
    # trusted edge appends the real client IP last, which is what counts.
    headers = {"X-Forwarded-For": "1.2.3.4, 203.0.113.10"}
    r1 = client.post("/api/auth/send-code", json={"email": "s1@nu.edu.pk"}, headers=headers)
    r2 = client.post("/api/auth/send-code", json={"email": "s2@nu.edu.pk"}, headers=headers)
    r3 = client.post("/api/auth/send-code", json={"email": "s3@nu.edu.pk"}, headers=headers)
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r3.status_code == 429

    # Different IP is unaffected.
    r_other = client.post("/api/auth/send-code", json={"email": "s4@nu.edu.pk"}, headers={"X-Forwarded-For": "203.0.113.99"})
    assert r_other.status_code == 200


def test_universities_endpoint_sets_cdn_cache_headers(client, db):
    seed_basic(db)
    r = client.get("/api/tenants/universities")
    assert r.status_code == 200
    cc = r.headers.get("cache-control", "")
    assert "s-maxage=3600" in cc and "public" in cc
