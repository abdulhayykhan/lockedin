"""Re-review fixes: email budget split, trusted OTP recipients,
optional Turnstile, chat prefilter sampling, global AI ceiling, and
read-only waitlist status.
"""

import asyncio
import time

import pytest
from fastapi import HTTPException

from tests.conftest import UNI, auth


def _settings(**overrides):
    from app.config import Settings

    values = {
        "smtp_host": "smtp.example.com",
        "smtp_user": "sender@example.com",
        "smtp_password": "not-a-real-password",
        "otp_resend_cooldown_seconds": 0,
    }
    values.update(overrides)
    return Settings(**values)


@pytest.fixture
def sent_codes(db, monkeypatch):
    from app.services import email_auth

    sent = []
    monkeypatch.setattr(
        email_auth,
        "_send_via_smtp_sync",
        lambda settings, recipient, code, uni: sent.append((recipient, code)),
    )
    return sent


def _issue(db, settings, email, ip="1.2.3.4"):
    from app.services import email_auth

    return asyncio.run(
        email_auth.issue_email_otp(
            db, settings, email, {"id": UNI, "name": "FAST"}, client_ip=ip
        )
    )


# ------------------------------------------------------------ F7: email


def test_reminder_reserve_survives_otp_flood(db, sent_codes, monkeypatch):
    from app.services import email_auth

    monkeypatch.setenv("EMAIL_REMINDER_RESERVE_DAILY", "4")
    settings = _settings(email_global_daily_limit=12)
    assert email_auth.reminder_email_reserve(12) == 4
    assert email_auth.email_category_cap(12, "otp") == 8
    assert email_auth.email_category_cap(12, "reminder") == 12

    for i in range(8):
        _issue(db, settings, f"student{i}@nu.edu.pk", ip=f"1.2.3.{i}")
    with pytest.raises(HTTPException) as exc:
        _issue(db, settings, "student9@nu.edu.pk", ip="9.9.9.9")
    assert exc.value.status_code == 503
    assert len(sent_codes) == 8

    # The reserved tail is still there for reminders, and only them.
    days = [email_auth.reserve_global_email(db, settings) for _ in range(4)]
    assert all(days)
    assert email_auth.reserve_global_email(db, settings) is None
    assert (
        email_auth.reserve_global_email(db, settings, category="other") is None
    )
    email_auth.release_global_email(db, settings, days[0])
    assert email_auth.reserve_global_email(db, settings) == days[0]

    budget = list(db.all(email_auth.EMAIL_BUDGET_COLLECTION).values())[0]
    assert budget["count"] == 12
    assert budget["otpCount"] == 8
    assert budget["reminderCount"] == 4


def test_default_reminder_reserve_scales_with_limit(monkeypatch):
    from app.services import email_auth

    monkeypatch.delenv("EMAIL_REMINDER_RESERVE_DAILY", raising=False)
    assert email_auth.reminder_email_reserve(240) == 40
    assert email_auth.reminder_email_reserve(2) == 0
    assert email_auth.reminder_email_reserve(0) == 0


def test_trusted_recipient_caps_are_softened(db, sent_codes, monkeypatch):
    from app.services import email_auth

    monkeypatch.delenv("OTP_TRUSTED_RECIPIENT_DAYS", raising=False)
    monkeypatch.delenv("OTP_TRUSTED_RECIPIENT_CAP_MULTIPLIER", raising=False)
    settings = _settings()
    now = time.time()
    ref = db.collection(email_auth.RECIPIENT_RATE_COLLECTION).document(
        email_auth.otp_doc_id("recipient:owner@nu.edu.pk")
    )
    # Attacker already burned the normal hour cap of 5.
    ref.set(
        {
            "sentAtEpochs": [now - 60 * i for i in range(5)],
            "lastVerifiedAtEpoch": now - 86400,
        }
    )
    hour_cap, day_cap, trusted = email_auth.recipient_otp_caps(
        settings, ref.get().to_dict(), now
    )
    assert (hour_cap, day_cap, trusted) == (15, 30, True)
    # The owner can still get a code.
    _issue(db, settings, "owner@nu.edu.pk", ip="9.9.9.9")
    assert sent_codes[-1][0] == "owner@nu.edu.pk"
    # The trusted marker survives the issue write.
    assert ref.get().to_dict()["lastVerifiedAtEpoch"] == now - 86400

    # A stale verification does not soften anything.
    ref.set(
        {
            "sentAtEpochs": [now - 60 * i for i in range(5)],
            "lastVerifiedAtEpoch": now - 90 * 86400,
        }
    )
    with pytest.raises(HTTPException) as exc:
        _issue(db, settings, "owner@nu.edu.pk", ip="9.9.9.8")
    assert exc.value.status_code == 429


def test_successful_verify_stamps_trusted_recipient(db, sent_codes):
    from app.services import email_auth

    settings = _settings()
    _issue(db, settings, "owner@nu.edu.pk")
    code = sent_codes[-1][1]
    email_auth.verify_email_otp(db, settings, "owner@nu.edu.pk", code)
    ref = db.collection(email_auth.RECIPIENT_RATE_COLLECTION).document(
        email_auth.otp_doc_id("recipient:owner@nu.edu.pk")
    )
    data = ref.get().to_dict()
    assert data["lastVerifiedAtEpoch"] > 0
    _hour, _day, trusted = email_auth.recipient_otp_caps(
        settings, data, time.time()
    )
    assert trusted is True


def test_turnstile_is_optional_and_fails_closed_when_set(monkeypatch):
    from app.services import email_auth

    monkeypatch.delenv("TURNSTILE_SECRET_KEY", raising=False)
    # No secret: no-op even with no token.
    asyncio.run(email_auth.verify_turnstile(""))

    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "test-secret")
    with pytest.raises(HTTPException) as exc:
        asyncio.run(email_auth.verify_turnstile(""))
    assert exc.value.status_code == 400

    async def ok(secret, token, ip):
        assert secret == "test-secret" and token == "good"
        return {"success": True}

    monkeypatch.setattr(email_auth, "_turnstile_siteverify", ok)
    asyncio.run(email_auth.verify_turnstile("good", "1.2.3.4"))

    async def rejected(secret, token, ip):
        return {"success": False, "error-codes": ["invalid-input-response"]}

    monkeypatch.setattr(email_auth, "_turnstile_siteverify", rejected)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(email_auth.verify_turnstile("bad"))
    assert exc.value.status_code == 400

    async def down(secret, token, ip):
        raise RuntimeError("network down")

    monkeypatch.setattr(email_auth, "_turnstile_siteverify", down)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(email_auth.verify_turnstile("good"))
    assert exc.value.status_code == 503


def test_auth_config_exposes_only_site_key(client, monkeypatch):
    monkeypatch.delenv("TURNSTILE_SITE_KEY", raising=False)
    monkeypatch.delenv("TURNSTILE_SECRET_KEY", raising=False)
    res = client.get("/api/auth/config")
    assert res.status_code == 200, res.text
    assert res.json() == {"turnstileSiteKey": None, "turnstileEnabled": False}

    monkeypatch.setenv("TURNSTILE_SITE_KEY", "site-key-123")
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "secret-key-456")
    res = client.get("/api/auth/config")
    assert res.json() == {
        "turnstileSiteKey": "site-key-123",
        "turnstileEnabled": True,
    }
    assert "secret-key-456" not in res.text


def test_login_page_turnstile_is_optional():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    page = (root / "frontend" / "login.html").read_text(encoding="utf-8")
    script = (root / "frontend" / "js" / "pages" / "login.js").read_text(
        encoding="utf-8"
    )
    assert 'name="turnstile-site-key" content=""' in page
    assert 'id="turnstile-container"' in page
    assert "/api/auth/config" in script
    assert "Please complete the verification check first." in script


# ------------------------------------------------------- F4: prefilter


def test_chat_prefilter_urdu_script_terms():
    from app.services import safety

    assert safety.chat_prefilter_flags("تم بالکل حرامی ہو") == ["flagged_term"]
    assert safety.chat_prefilter_flags("مادر چود") == ["flagged_term"]
    # Arabic keyboard variants fold to the Urdu forms.
    assert safety.chat_prefilter_flags("حرامي") == ["flagged_term"]
    assert safety.chat_prefilter_flags("اپنا او ٹی پی بھیجو") == ["scam_term"]
    assert safety.chat_prefilter_flags("کل کا لیکچر کب ہے؟") == []
    assert safety.chat_prefilter_flags("See you at the library at 5") == []


def test_chat_prefilter_spaced_out_terms():
    from app.services import safety

    assert safety.chat_prefilter_flags("f u c k you") == ["flagged_term"]
    assert safety.chat_prefilter_flags("f.u.c.k") == ["flagged_term"]
    assert safety.chat_prefilter_flags("m-a-d-a-r-c-h-o-d") == ["flagged_term"]
    assert safety.chat_prefilter_flags("م ا د ر چ و د") == ["flagged_term"]
    assert safety.chat_prefilter_flags("s e x chat?") == ["flagged_term"]
    # Ordinary spaced letters in class discussion stay clean.
    assert safety.chat_prefilter_flags("options a b c d, which one?") == []


def test_clean_chat_sampling_is_deterministic_and_small(monkeypatch):
    from app.services import safety

    monkeypatch.delenv("MODERATION_CLEAN_SAMPLE_PERCENT", raising=False)
    assert safety.clean_chat_sample_percent() == 5.0
    first = safety.moderation_sample_selected("alice", "hello class", "room.message")
    for _ in range(5):
        assert (
            safety.moderation_sample_selected("alice", "hello class", "room.message")
            is first
        )
    assert not safety.moderation_sample_selected(
        "alice", "hello", rate_percent=0
    )
    assert safety.moderation_sample_selected("alice", "hello", rate_percent=100)

    sampled = sum(
        safety.moderation_sample_selected(f"user{i}", f"message number {i}")
        for i in range(2000)
    )
    assert 40 <= sampled <= 180  # about 5 percent, never everything

    # Flagged text and new senders take their own LLM path already.
    assert not safety.should_sample_clean_chat(
        "alice", "hello", flags=["flagged_term"]
    )
    assert not safety.should_sample_clean_chat(
        "alice", "hello", established=False
    )
    route, flags = safety.chat_moderation_route("alice", "تم حرامی ہو")
    assert route == "llm" and flags == ["flagged_term"]
    route, flags = safety.chat_moderation_route(
        "alice", "hello", established=False
    )
    assert route == "llm" and flags == ["new_sender"]


# --------------------------------------------------- F9: global ceiling


def test_global_ai_ceiling_split_and_degradation(db, monkeypatch):
    from app import rate_limit

    monkeypatch.setenv("AI_GLOBAL_DAILY_LIMIT", "10")
    monkeypatch.setenv("MODERATION_GLOBAL_DAILY_RESERVE", "2")
    assert rate_limit.global_ai_category_cap(10, "ai") == 8
    assert rate_limit.global_ai_category_cap(10, "moderation") == 10

    for _ in range(8):
        assert rate_limit.reserve_global_ai(db, "ai")
    assert rate_limit.reserve_global_ai(db, "ai") is None
    # Moderation still has its reserved share.
    assert rate_limit.reserve_global_ai(db, "moderation")
    assert rate_limit.reserve_global_ai(db, "moderation")
    assert rate_limit.reserve_global_ai(db, "moderation") is None

    with pytest.raises(HTTPException) as exc:
        rate_limit.enforce_global_ai_ceiling(db, "ai")
    assert exc.value.status_code == 429
    assert "Daily AI limit reached" in exc.value.detail
    assert exc.value.headers.get("Retry-After")
    with pytest.raises(HTTPException) as exc:
        rate_limit.enforce_global_ai_ceiling(db, "moderation")
    assert "safety check limit" in exc.value.detail

    day = rate_limit._ai_budget_day(time.time())
    rate_limit.release_global_ai(db, day, "moderation")
    assert rate_limit.reserve_global_ai(db, "moderation") == day
    # Ordinary AI stays capped while the total is in the reserve tail.
    assert rate_limit.reserve_global_ai(db, "ai") is None

    monkeypatch.setenv("AI_GLOBAL_DAILY_LIMIT", "0")
    rate_limit.enforce_global_ai_ceiling(db, "ai")  # disabled: no raise


def test_runtime_charges_ceiling_and_byok_is_exempt(db, monkeypatch):
    from google.genai import types
    from pydantic import BaseModel

    from app import auth as auth_module
    from app.agents import runtime

    class Out(BaseModel):
        ok: bool = True

    monkeypatch.setenv("AI_GLOBAL_DAILY_LIMIT", "1")
    monkeypatch.setenv("MODERATION_GLOBAL_DAILY_RESERVE", "0")
    monkeypatch.setattr(auth_module, "get_db", lambda: db)
    from app import rate_limit

    assert rate_limit.reserve_global_ai(db, "ai")  # ceiling now spent

    agent = runtime.build_structured_agent(
        name="organizer",
        model="gemini-test-model",
        description="test",
        instruction="test",
        output_schema=Out,
    )
    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            runtime.run_structured_agent(
                agent, [types.Part(text="x")], Out, "alice"
            )
        )
    assert exc.value.status_code == 429
    assert "Daily AI limit reached" in exc.value.detail

    # A call served by the student's own key never reaches the ceiling.
    async def fake_byok(agent_, parts, schema, user_id):
        return True, Out(ok=True)

    monkeypatch.setattr(runtime, "_try_byok", fake_byok)
    result = asyncio.run(
        runtime.run_structured_agent(agent, [types.Part(text="x")], Out, "alice")
    )
    assert result.ok is True


# ------------------------------------------------------------ waitlist


def _opening(db):
    db.collection("universities").document(UNI).update(
        {"pilotStatus": "opening_soon"}
    )
    db.collection("users").document("waiter").set(
        {
            "uid": "waiter",
            "email": "waiter@nu.edu.pk",
            "uniId": UNI,
            "onboarded": False,
        }
    )


def test_waitlist_status_get_does_not_write(client, db):
    _opening(db)
    res = client.get("/api/waitlist/status", headers=auth("waiter"))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["waitlisted"] is True
    assert body["alreadyJoined"] is False
    assert body["joinedAt"] is None
    assert db.all("waitlist") == {}

    # Creation happens on the explicit POST path, idempotently.
    res = client.post("/api/waitlist/join", headers=auth("waiter"))
    assert res.status_code == 200, res.text
    assert res.json()["alreadyJoined"] is False
    joined_at = res.json()["joinedAt"]
    assert joined_at
    res = client.post("/api/waitlist/join", headers=auth("waiter"))
    assert res.json()["alreadyJoined"] is True
    assert res.json()["joinedAt"] == joined_at
    assert len(db.all("waitlist")) == 1

    before = db.all("waitlist")
    res = client.get("/api/waitlist/status", headers=auth("waiter"))
    assert res.json()["alreadyJoined"] is True
    assert res.json()["joinedAt"] == joined_at
    assert db.all("waitlist") == before


def test_waitlist_state_read_only_by_default(db):
    from app.services import waitlist

    _opening(db)
    state = waitlist.waitlist_state(
        db, uid="waiter", email="waiter@nu.edu.pk", profile={}
    )
    assert state["waitlisted"] is True and state["alreadyJoined"] is False
    assert db.all("waitlist") == {}

    created = waitlist.ensure_waitlist_record(
        db, uid="waiter", email="waiter@nu.edu.pk", profile={}
    )
    assert created["alreadyJoined"] is False and created["joinedAt"]
    again = waitlist.waitlist_state(
        db, uid="waiter", email="waiter@nu.edu.pk", profile={}
    )
    assert again["alreadyJoined"] is True
    assert again["joinedAt"] == created["joinedAt"]
