"""Authentication routes for 6-digit university email OTP verification."""

import ipaddress
import logging
import secrets
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.auth import get_db
from app.config import get_settings
from app.models.auth import (
    LoginRequest,
    SendCodeRequest,
    SendCodeResponse,
    VerifyCodeRequest,
    VerifyCodeResponse,
)
from app.routers.tenants import resolve_university_by_email
from app.services import waitlist as waitlist_service
from app.rate_limit import check_rate_limit
from app.services import session_auth
from app.services.email_auth import (
    issue_email_otp,
    turnstile_secret,
    turnstile_site_key,
    verify_email_otp,
    verify_turnstile,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _extract_client_ip(request: Request) -> str:
    """Client IP for OTP rate limits, trusting only configured proxy hops.

    Forwarding headers are client-controlled up to the trusted edge:
    with ``trusted_proxy_hops=1`` (Vercel), the real client address is
    the last X-Forwarded-For entry the edge appended, and any entries
    a client prepended to spoof its address are ignored. With 0 hops,
    forwarding headers are ignored entirely. X-Real-IP is never
    trusted on its own.
    """
    settings = get_settings()
    hops = settings.trusted_proxy_hops
    if hops > 0:
        forwarded = (request.headers.get("x-forwarded-for") or "").strip()
        entries = [e.strip() for e in forwarded.split(",") if e.strip()]
        if len(entries) >= hops:
            candidate = entries[-hops]
            try:
                return str(ipaddress.ip_address(candidate))
            except ValueError:
                pass
    return request.client.host if request.client else ""


@router.get("/config")
async def auth_config() -> dict[str, Any]:
    """Public sign-in config for the login page.

    Only the Turnstile site key is exposed, and only when the
    operator configured one. With no site key the login page renders
    no widget and sign-in behaves exactly as before. The secret key
    never leaves the server.
    """
    settings = get_settings()
    site_key = turnstile_site_key(settings)
    return {
        "turnstileSiteKey": site_key or None,
        "turnstileEnabled": bool(site_key and turnstile_secret(settings)),
    }


async def _turnstile_token(request: Request) -> str:
    """Turnstile token from the send-code body, if the client sent one.

    Read from the raw JSON so the request model stays unchanged for
    clients that send no token (the common case when Turnstile is
    not configured).
    """
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001 - body already validated by FastAPI
        return ""
    if not isinstance(body, dict):
        return ""
    return str(
        body.get("turnstileToken") or body.get("cf-turnstile-response") or ""
    )


@router.post("/send-code", response_model=SendCodeResponse)
async def send_verification_code(
    payload: SendCodeRequest,
    request: Request,
    db: Any = Depends(get_db),
) -> SendCodeResponse:
    """Validate university email domain and email a single-use 6-digit sign-in code."""
    settings = get_settings()
    client_ip = _extract_client_ip(request)
    # No-op unless TURNSTILE_SECRET_KEY is set. Checked before the
    # university lookup so bots cannot use this route to probe which
    # domains are supported.
    await verify_turnstile(await _turnstile_token(request), client_ip, settings)
    uni = resolve_university_by_email(db, payload.email)
    ttl = await issue_email_otp(
        db,
        settings,
        payload.email,
        uni,
        client_ip=client_ip,
    )
    return SendCodeResponse(
        sent=True,
        email=payload.email,
        uniId=uni["id"],
        uniName=uni["name"],
        expiresInSeconds=ttl,
        resendAfterSeconds=settings.otp_resend_cooldown_seconds,
    )


@router.post("/verify-code", response_model=VerifyCodeResponse)
async def verify_verification_code(
    payload: VerifyCodeRequest,
    request: Request,
    db: Any = Depends(get_db),
) -> VerifyCodeResponse:
    """Verify the 6-digit email code and mint a backend session token."""
    uni = resolve_university_by_email(db, payload.email)
    settings = get_settings()
    verify_email_otp(db, settings, payload.email, payload.code, client_ip=_extract_client_ip(request))
    try:
        uid, password_set = session_auth.upsert_verified_user(db, payload.email, payload.password)
        token = session_auth.mint_token(db, uid, payload.email)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Verified your code, but could not start your session. Please try again.",
        ) from exc
    try:
        snap = db.collection("users").document(uid).get()
        profile = (snap.to_dict() or {}) if snap.exists else {}
        waitlist_service.ensure_waitlist_record(db, uid=uid, email=payload.email, profile=profile)
    except Exception:
        logger.exception("Could not ensure waitlist record on sign-in for %s", uid)
    return VerifyCodeResponse(
        token=token,
        customToken=token,
        user={"uid": uid, "email": payload.email, "emailVerified": True},
        email=payload.email,
        uniId=uni["id"],
        uniName=uni["name"],
        passwordConfigured=password_set,
    )


@router.post("/login", response_model=VerifyCodeResponse)
async def login_with_password(
    payload: LoginRequest,
    request: Request,
    db: Any = Depends(get_db),
) -> VerifyCodeResponse:
    """Sign in with university email + password set after code verification."""
    uni = resolve_university_by_email(db, payload.email)
    client_ip = _extract_client_ip(request)
    if check_rate_limit(f"login:{payload.email.lower()}:{client_ip}", 10, 900) is not None:
        raise HTTPException(status_code=429, detail="Too many sign-in attempts. Try again later or use a 6-digit code.")
    uid = session_auth.authenticate_password(db, payload.email, payload.password)
    if not uid:
        raise HTTPException(status_code=401, detail="Incorrect email or password. Use a 6-digit code if you have not set a password yet.")
    token = session_auth.mint_token(db, uid, payload.email)
    return VerifyCodeResponse(
        token=token,
        customToken=token,
        user={"uid": uid, "email": payload.email, "emailVerified": True},
        email=payload.email,
        uniId=uni["id"],
        uniName=uni["name"],
        passwordConfigured=True,
    )
