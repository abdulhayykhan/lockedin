"""SMTP delivery and hashed 6-digit OTP verification for university sign-in."""

import asyncio
import hashlib
import hmac
import logging
import os
import secrets
import smtplib
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, parseaddr
from html import escape
from typing import Any, Optional

from fastapi import HTTPException, status

from app.config import Settings
from app.services.txn import run_transaction

logger = logging.getLogger(__name__)

OTP_COLLECTION = "_auth_otps"
IP_RATE_COLLECTION = "_auth_ip_limits"
RECIPIENT_RATE_COLLECTION = "_auth_recipient_limits"
EMAIL_BUDGET_COLLECTION = "_email_budget"

# Email budget categories. "reminder" mail (deadline reminders and CR
# conflict alerts) may spend the reserved tail of the daily budget;
# "otp" and "other" mail may not, so an OTP flood cannot starve
# reminders that students opted into. Existing callers of
# reserve_global_email that pass no category are treated as reminder
# mail, which preserves their previous access to the full budget.
EMAIL_CATEGORIES = ("otp", "reminder", "other")


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        logger.warning("Ignoring non-integer %s value.", name)
        return default


def _setting_or_env(settings: Optional[Settings], attr: str, env_name: str) -> str:
    value = str(getattr(settings, attr, "") or "").strip() if settings else ""
    return value or (os.environ.get(env_name) or "").strip()


def reminder_email_reserve(limit: int) -> int:
    """Slots of the daily email budget reserved for reminder mail.

    ``EMAIL_REMINDER_RESERVE_DAILY`` overrides the default of one
    sixth of the limit, capped at 40 (so the default 240 limit keeps
    40 slots for reminders and lets OTP use 200). A small limit keeps
    a proportionally small reserve instead of reserving everything.
    """
    if limit <= 0:
        return 0
    if os.environ.get("EMAIL_REMINDER_RESERVE_DAILY", "").strip():
        reserve = _env_int("EMAIL_REMINDER_RESERVE_DAILY", 0)
    else:
        reserve = min(40, limit // 6)
    return max(0, min(reserve, limit))


def email_category_cap(limit: int, category: str) -> int:
    """Highest daily count ``category`` mail may reach under ``limit``."""
    if limit <= 0:
        return 0
    if category == "reminder":
        return limit
    return max(0, limit - reminder_email_reserve(limit))


def _email_category(category: str) -> str:
    return category if category in EMAIL_CATEGORIES else "other"


# ---------------------------------------------------------------- Turnstile


def turnstile_secret(settings: Optional[Settings] = None) -> str:
    """Server secret for Cloudflare Turnstile, or "" when not configured."""
    return _setting_or_env(settings, "turnstile_secret_key", "TURNSTILE_SECRET_KEY")


def turnstile_site_key(settings: Optional[Settings] = None) -> str:
    """Public Turnstile site key for the login widget, or "" when unset."""
    return _setting_or_env(settings, "turnstile_site_key", "TURNSTILE_SITE_KEY")


async def _turnstile_siteverify(secret: str, token: str, client_ip: str) -> dict[str, Any]:
    """POST one token to Cloudflare siteverify. Seam for tests."""
    import httpx

    data = {"secret": secret, "response": token}
    if client_ip:
        data["remoteip"] = client_ip
    async with httpx.AsyncClient(timeout=5.0) as client:
        response = await client.post(
            "https://challenges.cloudflare.com/turnstile/v0/siteverify", data=data
        )
        response.raise_for_status()
        return response.json()


async def verify_turnstile(
    token: str, client_ip: str = "", settings: Optional[Settings] = None
) -> None:
    """Verify a Turnstile token when a secret is configured.

    With no ``TURNSTILE_SECRET_KEY`` this is a no-op, so sign-in works
    exactly as before. With a secret set it fails closed: a missing or
    rejected token is a 400 the student can retry, and an unreachable
    verifier is a 503 rather than silently skipping the check the
    operator turned on.
    """
    secret = turnstile_secret(settings)
    if not secret:
        return
    if not (token or "").strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please complete the verification check and try again.",
        )
    try:
        result = await _turnstile_siteverify(secret, token.strip(), client_ip)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - verifier down: fail closed, say so
        logger.warning("Turnstile siteverify unavailable: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The verification check is unavailable right now. Please try again shortly.",
        ) from exc
    if not result.get("success"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The verification check did not pass. Please try again.",
        )


def sender_header(sender: str) -> str:
    """Return a recognizable lockedin display name for transactional mail.

    Brevo may use a technical login/sender address. A stable display name
    helps students recognize the message in Inbox, Junk, or Spam and mark
    it as not junk. An explicitly configured display name is preserved.
    """
    name, address = parseaddr((sender or "").strip())
    if not address:
        return (sender or "").strip()
    return formataddr((name or "lockedin", address))


def smtp_is_configured(settings: Settings) -> bool:
    """Return True when direct SMTP delivery is configured."""
    return bool(settings.smtp_host and settings.smtp_user and settings.smtp_password)


def otp_doc_id(email: str) -> str:
    """Stable document key for a normalized email address."""
    return hashlib.sha256(email.encode("utf-8")).hexdigest()


def _otp_secret(settings: Settings) -> str:
    """Server-only secret keying OTP HMACs, or "" when none is configured."""
    for value in (
        settings.otp_hmac_secret,
        settings.smtp_password,
        settings.scheduler_secret,
        settings.cron_secret,
        settings.byok_encryption_key,
    ):
        if value:
            return value
    return ""


def hash_otp(salt: str, code: str, email: str = "", secret: str = "") -> str:
    """HMAC-SHA256 of a 6-digit OTP, bound to salt and email.

    Keyed with a server secret so a leaked OTP document cannot be
    brute-forced offline over the 900k code space. Without a secret
    this falls back to a plain salted digest for direct unit use only;
    issue/verify always pass the configured secret and refuse to run
    without one.
    """
    message = f"{salt}:{email.strip().lower()}:{code}".encode("utf-8")
    if secret:
        return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return hashlib.sha256(message).hexdigest()


def build_otp_message(sender: str, recipient: str, code: str, uni_name: str, ttl_minutes: int) -> EmailMessage:
    """Build a clean plain-text + HTML email without action links that trigger M365 filters."""
    msg = EmailMessage()
    msg["Subject"] = "lockedin sign-in code"
    msg["From"] = sender_header(sender)
    msg["To"] = recipient
    msg["Reply-To"] = sender_header(sender)
    msg["Auto-Submitted"] = "auto-generated"
    msg["X-Auto-Response-Suppress"] = "All"

    msg.set_content(
        f"Your lockedin sign-in code is: {code}\n\n"
        f"University: {uni_name}\n"
        f"Enter this 6-digit code on the lockedin sign-in page. "
        f"It expires in {ttl_minutes} minutes.\n\n"
        "If this email landed in Junk or Spam, please mark it as Not junk "
        "or Not spam so future lockedin codes reach your inbox.\n\n"
        f"If you did not request this code, you can ignore this email.\n"
    )
    msg.add_alternative(
        f"""\
<div style="font-family:Arial,sans-serif;max-width:480px;margin:0 auto;color:#17153b;">
  <h2 style="margin-bottom:8px;">Sign in to lockedin</h2>
  <p style="color:#4b5563;margin-top:0;">Use this 6-digit verification code for {escape(uni_name)}:</p>
  <div style="font-size:32px;font-weight:700;letter-spacing:6px;padding:14px 18px;
              background:#f3f4f6;border-radius:10px;display:inline-block;margin:12px 0;">
    {code}
  </div>
  <p style="color:#4b5563;font-size:14px;">This code expires in {ttl_minutes} minutes.</p>
  <p style="color:#4b5563;font-size:14px;">If this email landed in Junk or Spam, please mark it as Not junk or Not spam so future lockedin codes reach your inbox.</p>
  <p style="color:#6b7280;font-size:12px;">If you did not request this code, you can safely ignore this email.</p>
</div>
""",
        subtype="html",
    )
    return msg


def build_deadline_reminder_message(
    sender: str, recipient: str, name: str, deadlines: list[dict[str, Any]]
) -> EmailMessage:
    """One plain digest of confirmed deadlines due soon; no tracking links."""
    msg = EmailMessage()
    count = len(deadlines)
    msg["Subject"] = f"lockedin: {count} deadline{'s' if count != 1 else ''} due in the next 3 days"
    msg["From"] = sender_header(sender)
    msg["To"] = recipient
    lines = []
    for deadline in deadlines:
        course = deadline.get("courseId") or ""
        lines.append(
            f"- {deadline.get('title') or 'Deadline'}"
            f"{f' ({course})' if course else ''}, due {deadline.get('dueAt') or ''}"
        )
    first_name = (name or "").strip().split(" ")[0]
    greeting = f"Hi {first_name}," if first_name else "Hi,"
    msg.set_content(
        f"{greeting}\n\n"
        "These confirmed deadlines are due in the next 3 days:\n\n"
        + "\n".join(lines)
        + "\n\nOpen lockedin Calendar for your study plan.\n"
        "You are getting this because you turned on email deadline reminders "
        "in your lockedin profile. Turn it off there any time.\n"
    )
    return msg


def _send_message_via_smtp_sync(settings: Settings, message: EmailMessage) -> None:
    password = settings.smtp_password.strip()
    mode = (settings.smtp_security or "ssl").strip().lower()

    if mode == "ssl" or settings.smtp_port == 465:
        with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            server.login(settings.smtp_user, password)
            server.send_message(message)
        return

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
        server.ehlo()
        server.starttls()
        server.ehlo()
        server.login(settings.smtp_user, password)
        server.send_message(message)


def _send_via_smtp_sync(settings: Settings, recipient: str, code: str, uni_name: str) -> None:
    """OTP delivery over the shared SMTP relay (kept as the OTP entry point)."""
    sender = (settings.smtp_from or settings.smtp_user).strip()
    ttl_minutes = max(1, settings.otp_ttl_seconds // 60)
    message = build_otp_message(sender, recipient, code, uni_name, ttl_minutes)
    _send_message_via_smtp_sync(settings, message)


async def send_otp_email(settings: Settings, recipient: str, code: str, uni_name: str) -> None:
    """Deliver a 6-digit verification code synchronously so delivery failures surface clearly."""
    try:
        await asyncio.to_thread(_send_via_smtp_sync, settings, recipient, code, uni_name)
    except Exception as exc:
        logger.exception("SMTP verification email delivery failed for %s", recipient)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not deliver verification email right now. Please try again shortly.",
        ) from exc


def build_conflict_alert_message(
    sender: str, recipient: str, name: str, conflicts: list[dict[str, Any]]
) -> EmailMessage:
    """CR alert that competing dates wait for a decision. Opt-in only."""
    msg = EmailMessage()
    count = len(conflicts)
    msg["Subject"] = f"lockedin: {count} deadline date{'s' if count != 1 else ''} {'need' if count != 1 else 'needs'} your decision"
    msg["From"] = sender_header(sender)
    msg["To"] = recipient
    lines = []
    for conflict in conflicts:
        options = ", ".join(
            f"{o.get('dueAt') or ''} (from {o.get('proposerName') or 'a classmate'})"
            for o in conflict.get("options") or []
        )
        lines.append(
            f"- {conflict.get('title') or 'Deadline'}"
            f"{f' ({conflict.get('courseId')})' if conflict.get('courseId') else ''}: {options}"
        )
    first_name = (name or "").strip().split(" ")[0]
    greeting = f"Hi {first_name}," if first_name else "Hi,"
    msg.set_content(
        f"{greeting}\n\n"
        "Classmates shared different dates and, as the approved CR, you pick "
        "the official one:\n\n"
        + "\n".join(lines)
        + "\n\nOpen lockedin Calendar and use the conflict queue to choose. "
        "Until you do, the disputed date stays out of everyone's plan.\n"
        "You are getting this because you turned on CR conflict email alerts "
        "in your lockedin profile. Turn it off there any time.\n"
    )
    return msg


async def send_conflict_alert_email(
    settings: Settings, recipient: str, name: str, conflicts: list[dict[str, Any]]
) -> None:
    sender = (settings.smtp_from or settings.smtp_user).strip()
    message = build_conflict_alert_message(sender, recipient, name, conflicts)
    await asyncio.to_thread(_send_message_via_smtp_sync, settings, message)


async def send_deadline_reminder_email(
    settings: Settings, recipient: str, name: str, deadlines: list[dict[str, Any]]
) -> None:
    """Deliver an opt-in deadline digest through the same SMTP relay as OTP."""
    sender = (settings.smtp_from or settings.smtp_user).strip()
    message = build_deadline_reminder_message(sender, recipient, name, deadlines)
    await asyncio.to_thread(_send_message_via_smtp_sync, settings, message)


def _ip_limit_outcome(
    txn: Any, ref: Any, *, limit: int, window_seconds: int, now: float
) -> bool:
    """Atomically count one hit in a fixed window. True when over limit."""
    snap = txn.get(ref)
    data = snap.to_dict() if snap.exists else None
    if not data or now - float(data.get("windowStartEpoch") or 0) >= window_seconds:
        txn.set(ref, {"windowStartEpoch": now, "count": 1})
        return False
    count = int(data.get("count") or 0)
    if count >= limit:
        return True
    txn.update(ref, {"count": count + 1})
    return False


def _email_budget_day(now: float) -> str:
    return datetime.fromtimestamp(now, timezone.utc).date().isoformat()


def _seconds_to_utc_midnight(now: float) -> int:
    current = datetime.fromtimestamp(now, timezone.utc)
    midnight = (current + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return max(1, int((midnight - current).total_seconds()))


def reserve_global_email(
    db: Any,
    settings: Settings,
    now: Optional[float] = None,
    category: str = "reminder",
) -> Optional[str]:
    """Reserve one slot in today's global email budget.

    Returns the UTC day key reserved against (pass it, with the same
    category, to ``release_global_email`` if delivery fails), or None
    when this category has reached its cap. Reminder mail may use the
    whole daily limit; OTP and other mail stop at the limit minus
    the reminder reserve, so sign-in code floods cannot consume the
    slots deadline reminders need. A limit of 0 disables the breaker
    and always reserves. Tripping logs an error so the operator sees
    it in function logs, not just in user reports.
    """
    limit = settings.email_global_daily_limit
    moment = time.time() if now is None else now
    day = _email_budget_day(moment)
    if limit <= 0:
        return day
    kind = _email_category(category)
    cap = email_category_cap(limit, kind)
    ref = db.collection(EMAIL_BUDGET_COLLECTION).document(day)

    def _reserve(txn: Any) -> bool:
        snap = txn.get(ref)
        data = (snap.to_dict() or {}) if snap.exists else {}
        count = int(data.get("count") or 0)
        if count >= cap:
            return False
        txn.set(
            ref,
            {
                "date": day,
                "count": count + 1,
                f"{kind}Count": int(data.get(f"{kind}Count") or 0) + 1,
                "limit": limit,
                "reminderReserve": reminder_email_reserve(limit),
                "updatedAtEpoch": moment,
            },
            merge=True,
        )
        return True

    if run_transaction(db, _reserve):
        return day
    logger.error(
        "Global daily email circuit breaker tripped for %s mail: cap %d "
        "reached on %s (UTC), limit %d, reminder reserve %d. Further %s "
        "email is paused until tomorrow.",
        kind,
        cap,
        day,
        limit,
        reminder_email_reserve(limit),
        kind,
    )
    return None


def release_global_email(
    db: Any, settings: Settings, day: Optional[str], category: str = "reminder"
) -> None:
    """Give back a reserved email slot after a failed delivery."""
    if not day or settings.email_global_daily_limit <= 0:
        return
    kind = _email_category(category)
    ref = db.collection(EMAIL_BUDGET_COLLECTION).document(day)

    def _release(txn: Any) -> None:
        snap = txn.get(ref)
        if not snap.exists:
            return
        data = snap.to_dict() or {}
        txn.update(
            ref,
            {
                "count": max(0, int(data.get("count") or 0) - 1),
                f"{kind}Count": max(0, int(data.get(f"{kind}Count") or 0) - 1),
                "updatedAtEpoch": time.time(),
            },
        )

    run_transaction(db, _release)


def recipient_otp_caps(
    settings: Settings, recipient_data: Optional[dict[str, Any]], now: float
) -> tuple[int, int, bool]:
    """Per-recipient OTP caps, softened for a recently verified owner.

    Returns (per-hour cap, per-day cap, trusted). A recipient who
    completed a sign-in within ``OTP_TRUSTED_RECIPIENT_DAYS`` (default
    30) gets caps multiplied by
    ``OTP_TRUSTED_RECIPIENT_CAP_MULTIPLIER`` (default 3). Without
    this, anyone who knows a student's email could request codes
    until the recipient cap trips and lock the owner out of sign-in
    for an hour or a day. The trade-off is honest: a trusted inbox
    can receive more unwanted codes before the cap trips, bounded by
    the per-IP cap, the resend cooldown, and the global OTP budget.
    """
    hour_cap = settings.otp_recipient_max_per_hour
    day_cap = settings.otp_recipient_max_per_day
    trusted_days = _env_int("OTP_TRUSTED_RECIPIENT_DAYS", 30)
    last_verified = float((recipient_data or {}).get("lastVerifiedAtEpoch") or 0)
    trusted = bool(
        trusted_days > 0
        and last_verified > 0
        and now - last_verified < trusted_days * 86400
    )
    if trusted:
        multiplier = max(
            1, min(_env_int("OTP_TRUSTED_RECIPIENT_CAP_MULTIPLIER", 3), 10)
        )
        hour_cap = hour_cap * multiplier if hour_cap > 0 else hour_cap
        day_cap = day_cap * multiplier if day_cap > 0 else day_cap
    return hour_cap, day_cap, trusted


async def issue_email_otp(
    db: Any,
    settings: Settings,
    email: str,
    uni: dict[str, Any],
    client_ip: str = "",
) -> int:
    """Generate, store, and send a hashed single-use 6-digit OTP.

    Cooldown, per-IP cap, per-recipient caps (5 per rolling hour, 10
    per rolling day by default, softened for a recipient with a
    recent successful sign-in so an attacker cannot lock the owner
    out, see recipient_otp_caps), the OTP share of the global daily
    email budget (the reminder reserve is not spendable here), and
    the OTP
    document itself are all decided in one transaction before sending:
    every counter is read first and written only when the code will
    actually be issued, so a rejected request burns nobody's quota.
    If delivery then fails, the reservation is rolled back (OTP doc,
    recipient slot and global slot) so the student can retry at once.
    """
    if not smtp_is_configured(settings):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Direct email code delivery is not configured.",
        )
    secret = _otp_secret(settings)
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Direct email code delivery is not configured.",
        )

    now = time.time()
    code = f"{secrets.randbelow(900000) + 100000:06d}"
    salt = secrets.token_hex(16)
    code_hash = hash_otp(salt, code, email, secret)
    doc_ref = db.collection(OTP_COLLECTION).document(otp_doc_id(email))
    ip_ref = (
        db.collection(IP_RATE_COLLECTION).document(otp_doc_id(f"ip:{client_ip}"))
        if client_ip and settings.otp_ip_max_per_hour > 0
        else None
    )
    recipient_ref = db.collection(RECIPIENT_RATE_COLLECTION).document(
        otp_doc_id(f"recipient:{email.strip().lower()}")
    )
    budget_day = _email_budget_day(now)
    budget_ref = db.collection(EMAIL_BUDGET_COLLECTION).document(budget_day)

    def _reserve(txn: Any) -> Optional[tuple[str, int]]:
        # Read everything before writing anything (transaction rule, and
        # it keeps rejected requests from consuming any counter).
        snap = txn.get(doc_ref)
        recipient_snap = txn.get(recipient_ref)
        ip_snap = txn.get(ip_ref) if ip_ref is not None else None
        budget_snap = txn.get(budget_ref)

        if snap.exists:
            data = snap.to_dict() or {}
            elapsed = now - float(data.get("lastSentAtEpoch") or 0)
            if elapsed < settings.otp_resend_cooldown_seconds:
                wait = max(1, int(settings.otp_resend_cooldown_seconds - elapsed))
                return ("cooldown", wait)

        recipient_data = (recipient_snap.to_dict() or {}) if recipient_snap.exists else {}
        sent_epochs = [
            float(t)
            for t in (recipient_data.get("sentAtEpochs") or [])
            if now - float(t) < 86400
        ]
        hour_epochs = [t for t in sent_epochs if now - t < 3600]
        hour_cap, day_cap, _trusted = recipient_otp_caps(settings, recipient_data, now)
        if hour_cap > 0 and len(hour_epochs) >= hour_cap:
            wait = max(1, int(3600 - (now - min(hour_epochs))))
            return ("recipient_hour", wait)
        if day_cap > 0 and len(sent_epochs) >= day_cap:
            wait = max(1, int(86400 - (now - min(sent_epochs))))
            return ("recipient_day", wait)

        ip_write = None
        if ip_ref is not None:
            ip_data = (ip_snap.to_dict() or {}) if ip_snap is not None and ip_snap.exists else None
            if not ip_data or now - float(ip_data.get("windowStartEpoch") or 0) >= settings.otp_ip_window_seconds:
                ip_write = {"windowStartEpoch": now, "count": 1}
            elif int(ip_data.get("count") or 0) >= settings.otp_ip_max_per_hour:
                return ("ip", 0)
            else:
                ip_write = {
                    "windowStartEpoch": ip_data["windowStartEpoch"],
                    "count": int(ip_data.get("count") or 0) + 1,
                }

        budget_data = (budget_snap.to_dict() or {}) if budget_snap.exists else {}
        budget_count = int(budget_data.get("count") or 0)
        otp_cap = email_category_cap(settings.email_global_daily_limit, "otp")
        if settings.email_global_daily_limit > 0 and budget_count >= otp_cap:
            return ("global", _seconds_to_utc_midnight(now))

        if ip_ref is not None and ip_write is not None:
            txn.set(ip_ref, ip_write)
        # Merge, so lastVerifiedAtEpoch (the trusted marker) survives.
        txn.set(recipient_ref, {"sentAtEpochs": sent_epochs + [now]}, merge=True)
        if settings.email_global_daily_limit > 0:
            txn.set(
                budget_ref,
                {
                    "date": budget_day,
                    "count": budget_count + 1,
                    "otpCount": int(budget_data.get("otpCount") or 0) + 1,
                    "limit": settings.email_global_daily_limit,
                    "reminderReserve": reminder_email_reserve(
                        settings.email_global_daily_limit
                    ),
                    "updatedAtEpoch": now,
                },
                merge=True,
            )
        txn.set(
            doc_ref,
            {
                "email": email,
                "uniId": uni["id"],
                "salt": salt,
                "codeHash": code_hash,
                "attempts": 0,
                "lastSentAtEpoch": now,
                "expiresAtEpoch": now + settings.otp_ttl_seconds,
            },
        )
        return None

    outcome = run_transaction(db, _reserve)
    if outcome is not None:
        kind, wait = outcome
        if kind == "cooldown":
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Please wait {wait}s before requesting another code.",
                headers={"Retry-After": str(wait)},
            )
        if kind == "recipient_hour":
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    "Too many sign-in codes sent to this email in the last "
                    f"hour. Try again in about {max(1, wait // 60)} minutes."
                ),
                headers={"Retry-After": str(wait)},
            )
        if kind == "recipient_day":
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    "Too many sign-in codes sent to this email today. "
                    "Try again tomorrow."
                ),
                headers={"Retry-After": str(wait)},
            )
        if kind == "global":
            logger.error(
                "Global daily email circuit breaker tripped on OTP issue: "
                "OTP cap %d of limit %d reached for %s (UTC), reminder "
                "reserve %d kept for reminder mail. Sign-in codes are "
                "paused until tomorrow.",
                email_category_cap(settings.email_global_daily_limit, "otp"),
                settings.email_global_daily_limit,
                budget_day,
                reminder_email_reserve(settings.email_global_daily_limit),
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Daily email limit reached, so sign-in codes are paused "
                    "until tomorrow (UTC). Please try again later."
                ),
                headers={"Retry-After": str(wait)},
            )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many verification code requests from this network. Try again later.",
        )
    try:
        await send_otp_email(settings, email, code, uni.get("name", "your university"))
    except Exception:
        def _rollback(txn: Any) -> None:
            snap = txn.get(doc_ref)
            recipient_snap = txn.get(recipient_ref)
            budget_snap = txn.get(budget_ref)
            data = snap.to_dict() if snap.exists else None
            if data and data.get("codeHash") == code_hash:
                txn.delete(doc_ref)
            if recipient_snap.exists:
                epochs = [
                    float(t)
                    for t in ((recipient_snap.to_dict() or {}).get("sentAtEpochs") or [])
                ]
                if now in epochs:
                    epochs.remove(now)
                    txn.set(recipient_ref, {"sentAtEpochs": epochs}, merge=True)
            if budget_snap.exists and settings.email_global_daily_limit > 0:
                budget_data = budget_snap.to_dict() or {}
                txn.update(
                    budget_ref,
                    {
                        "count": max(0, int(budget_data.get("count") or 0) - 1),
                        "otpCount": max(
                            0, int(budget_data.get("otpCount") or 0) - 1
                        ),
                    },
                )

        run_transaction(db, _rollback)
        raise
    return settings.otp_ttl_seconds


def verify_email_otp(
    db: Any, settings: Settings, email: str, code: str, client_ip: str = ""
) -> None:
    """Verify and consume a single-use 6-digit OTP.

    Attempt counting, expiry, consumption, and the per-IP verify cap
    all happen in one transaction, so parallel guesses cannot exceed
    the attempt limit. The outcome is raised only after commit. A
    success stamps the recipient record as recently verified, which
    softens the recipient send caps (see recipient_otp_caps).
    """
    secret = _otp_secret(settings)
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Direct email code delivery is not configured.",
        )
    now = time.time()
    doc_ref = db.collection(OTP_COLLECTION).document(otp_doc_id(email))
    ip_ref = (
        db.collection(IP_RATE_COLLECTION).document(otp_doc_id(f"verify-ip:{client_ip}"))
        if client_ip and settings.otp_verify_ip_max_per_hour > 0
        else None
    )
    recipient_ref = db.collection(RECIPIENT_RATE_COLLECTION).document(
        otp_doc_id(f"recipient:{email.strip().lower()}")
    )

    def _verify(txn: Any) -> tuple[int, str]:
        # Read before any write (transaction rule).
        recipient_snap = txn.get(recipient_ref)
        recipient_data = (
            (recipient_snap.to_dict() or {}) if recipient_snap.exists else {}
        )
        # Read the OTP document before _ip_limit_outcome writes its
        # counter: transactions reject reads after writes.
        snap = txn.get(doc_ref)
        if ip_ref is not None and _ip_limit_outcome(
            txn,
            ip_ref,
            limit=settings.otp_verify_ip_max_per_hour,
            window_seconds=settings.otp_ip_window_seconds,
            now=now,
        ):
            return (429, "Too many verification attempts from this network. Try again later.")
        if not snap.exists:
            return (400, "No active code found for this email. Request a new sign-in code.")
        data = snap.to_dict() or {}
        if now > float(data.get("expiresAtEpoch") or 0):
            txn.delete(doc_ref)
            return (400, "This verification code has expired. Request a new code.")
        attempts = int(data.get("attempts") or 0)
        if attempts >= settings.otp_max_attempts:
            txn.delete(doc_ref)
            return (429, "Too many incorrect attempts. Request a new verification code.")
        expected = str(data.get("codeHash") or "")
        actual = hash_otp(str(data.get("salt") or ""), code, email, secret)
        if not hmac.compare_digest(expected, actual):
            next_attempts = attempts + 1
            if next_attempts >= settings.otp_max_attempts:
                txn.delete(doc_ref)
                return (429, "Too many incorrect attempts. Request a new verification code.")
            txn.update(doc_ref, {"attempts": next_attempts})
            remaining = settings.otp_max_attempts - next_attempts
            return (400, f"Incorrect verification code ({remaining} attempts left).")
        txn.delete(doc_ref)
        txn.set(
            recipient_ref,
            {
                "sentAtEpochs": [
                    float(t)
                    for t in (recipient_data.get("sentAtEpochs") or [])
                    if now - float(t) < 86400
                ],
                "lastVerifiedAtEpoch": now,
            },
            merge=True,
        )
        return (200, "")

    status_code, detail = run_transaction(db, _verify)
    if status_code != 200:
        raise HTTPException(status_code=status_code, detail=detail)


FEEDBACK_RECIPIENT = "24f-ai-051@students.duet.edu.pk"


def build_feedback_message(sender: str, feedback: dict[str, Any]) -> EmailMessage:
    msg = EmailMessage()
    kind = "Issue" if feedback.get("type") == "issue" else "Suggestion"
    msg["Subject"] = f"lockedin {kind.lower()} report from {feedback.get('name') or 'a student'}"
    msg["From"] = sender_header(sender)
    msg["To"] = FEEDBACK_RECIPIENT
    if feedback.get("email"):
        msg["Reply-To"] = str(feedback["email"])
    msg.set_content(
        f"Type: {kind}\n"
        f"From: {feedback.get('name') or ''} <{feedback.get('email') or ''}>\n"
        f"University: {feedback.get('uniId') or ''}\n"
        f"Degree/semester/section: {feedback.get('degree') or ''} / {feedback.get('semester') or ''} / {feedback.get('sectionName') or ''}\n"
        f"Page: {feedback.get('page') or ''}\n"
        f"Feedback ID: {feedback.get('id') or ''}\n\n"
        f"{feedback.get('message') or ''}\n"
    )
    return msg


async def send_feedback_email(settings: Settings, feedback: dict[str, Any]) -> None:
    sender = (settings.smtp_from or settings.smtp_user).strip()
    message = build_feedback_message(sender, feedback)
    await asyncio.to_thread(_send_message_via_smtp_sync, settings, message)


def build_waitlist_launch_message(sender: str, record: dict[str, Any]) -> EmailMessage:
    msg = EmailMessage()
    uni_name = record.get("uniName") or "your university"
    msg["Subject"] = f"lockedin is now live at {uni_name}"
    msg["From"] = sender_header(sender)
    msg["To"] = str(record.get("email") or "")
    msg.set_content(
        f"Good news. lockedin is now live at {uni_name}.\n\n"
        "Sign in with your university email to complete your setup, "
        "join your section, and start using your vault, calendar, and study tools.\n\n"
        "Open lockedin: https://lockedin-khi.web.app\n"
    )
    return msg


async def send_waitlist_launch_email(settings: Settings, record: dict[str, Any]) -> None:
    sender = (settings.smtp_from or settings.smtp_user).strip()
    message = build_waitlist_launch_message(sender, record)
    await asyncio.to_thread(_send_message_via_smtp_sync, settings, message)
