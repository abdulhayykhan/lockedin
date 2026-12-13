"""SMTP delivery and hashed 6-digit OTP verification for university sign-in."""

import asyncio
import hashlib
import hmac
import logging
import secrets
import smtplib
import time
from email.message import EmailMessage
from typing import Any

from fastapi import HTTPException, status

from app.config import Settings

logger = logging.getLogger(__name__)

OTP_COLLECTION = "_auth_otps"
IP_RATE_COLLECTION = "_auth_ip_limits"


def smtp_is_configured(settings: Settings) -> bool:
    """Return True when direct SMTP delivery is configured."""
    return bool(settings.smtp_host and settings.smtp_user and settings.smtp_password)


def otp_doc_id(email: str) -> str:
    """Stable Firestore document key for a normalized email address."""
    return hashlib.sha256(email.encode("utf-8")).hexdigest()


def hash_otp(salt: str, code: str) -> str:
    """Compute a salted SHA-256 digest of a 6-digit OTP."""
    return hashlib.sha256(f"{salt}:{code}".encode("utf-8")).hexdigest()


def build_otp_message(sender: str, recipient: str, code: str, uni_name: str, ttl_minutes: int) -> EmailMessage:
    """Build a clean plain-text + HTML email without action links that trigger M365 filters."""
    msg = EmailMessage()
    msg["Subject"] = f"{code} is your lockedin sign-in code"
    msg["From"] = sender
    msg["To"] = recipient

    msg.set_content(
        f"Your lockedin sign-in code is: {code}\n\n"
        f"University: {uni_name}\n"
        f"Enter this 6-digit code on the lockedin sign-in page. "
        f"It expires in {ttl_minutes} minutes.\n\n"
        f"If you did not request this code, you can ignore this email.\n"
    )
    msg.add_alternative(
        f"""\
<div style="font-family:Arial,sans-serif;max-width:480px;margin:0 auto;color:#17153b;">
  <h2 style="margin-bottom:8px;">Sign in to lockedin</h2>
  <p style="color:#4b5563;margin-top:0;">Use this 6-digit verification code for {uni_name}:</p>
  <div style="font-size:32px;font-weight:700;letter-spacing:6px;padding:14px 18px;
              background:#f3f4f6;border-radius:10px;display:inline-block;margin:12px 0;">
    {code}
  </div>
  <p style="color:#4b5563;font-size:14px;">This code expires in {ttl_minutes} minutes.</p>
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
    msg["From"] = sender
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
    msg["From"] = sender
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


def _enforce_ip_rate_limit(db: Any, settings: Settings, client_ip: str, now: float) -> None:
    """Cap total OTP dispatches per source IP within a rolling window."""
    if not client_ip or settings.otp_ip_max_per_hour <= 0:
        return
    ref = db.collection(IP_RATE_COLLECTION).document(otp_doc_id(f"ip:{client_ip}"))
    snap = ref.get()
    if not snap.exists:
        ref.set({"windowStartEpoch": now, "count": 1})
        return
    data = snap.to_dict() or {}
    window_start = float(data.get("windowStartEpoch") or 0)
    count = int(data.get("count") or 0)
    if now - window_start >= settings.otp_ip_window_seconds:
        ref.set({"windowStartEpoch": now, "count": 1})
        return
    if count >= settings.otp_ip_max_per_hour:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many verification code requests from this network. Try again later.",
        )
    ref.update({"count": count + 1})


async def issue_email_otp(
    db: Any,
    settings: Settings,
    email: str,
    uni: dict[str, Any],
    client_ip: str = "",
) -> int:
    """Generate, send, and store a hashed single-use 6-digit OTP for a validated university email."""
    if not smtp_is_configured(settings):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Direct email code delivery is not configured.",
        )

    now = time.time()
    doc_ref = db.collection(OTP_COLLECTION).document(otp_doc_id(email))
    existing = doc_ref.get()
    if existing.exists:
        data = existing.to_dict() or {}
        last_sent = float(data.get("lastSentAtEpoch") or 0)
        elapsed = now - last_sent
        if elapsed < settings.otp_resend_cooldown_seconds:
            wait_sec = max(1, int(settings.otp_resend_cooldown_seconds - elapsed))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Please wait {wait_sec}s before requesting another code.",
            )

    _enforce_ip_rate_limit(db, settings, client_ip, now)
    code = f"{secrets.randbelow(900000) + 100000:06d}"
    salt = secrets.token_hex(16)
    await send_otp_email(settings, email, code, uni.get("name", "your university"))

    doc_ref.set(
        {
            "email": email,
            "uniId": uni["id"],
            "salt": salt,
            "codeHash": hash_otp(salt, code),
            "attempts": 0,
            "lastSentAtEpoch": now,
            "expiresAtEpoch": now + settings.otp_ttl_seconds,
        }
    )
    return settings.otp_ttl_seconds


def verify_email_otp(db: Any, settings: Settings, email: str, code: str) -> None:
    """Verify and consume a single-use 6-digit OTP; raises HTTPException on mismatch/expiry."""
    now = time.time()
    doc_ref = db.collection(OTP_COLLECTION).document(otp_doc_id(email))
    snap = doc_ref.get()
    if not snap.exists:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active code found for this email. Request a new sign-in code.",
        )

    data = snap.to_dict() or {}
    if now > float(data.get("expiresAtEpoch") or 0):
        doc_ref.delete()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This verification code has expired. Request a new code.",
        )

    attempts = int(data.get("attempts") or 0)
    if attempts >= settings.otp_max_attempts:
        doc_ref.delete()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many incorrect attempts. Request a new verification code.",
        )

    expected = str(data.get("codeHash") or "")
    actual = hash_otp(str(data.get("salt") or ""), code)
    if not hmac.compare_digest(expected, actual):
        next_attempts = attempts + 1
        if next_attempts >= settings.otp_max_attempts:
            doc_ref.delete()
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many incorrect attempts. Request a new verification code.",
            )
        doc_ref.update({"attempts": next_attempts})
        remaining = settings.otp_max_attempts - next_attempts
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Incorrect verification code ({remaining} attempts left).",
        )

    doc_ref.delete()
