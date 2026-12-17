"""Authentication routes for 6-digit university email OTP verification."""

import ipaddress
import secrets
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from firebase_admin import auth as fb_auth

from app.auth import get_db, init_firebase
from app.config import get_settings
from app.models.auth import (
    SendCodeRequest,
    SendCodeResponse,
    VerifyCodeRequest,
    VerifyCodeResponse,
)
from app.routers.tenants import resolve_university_by_email
from app.services.email_auth import issue_email_otp, verify_email_otp

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _upsert_verified_firebase_user(email: str, password: str | None) -> tuple[str, bool]:
    """Ensure the Firebase Auth user exists, is marked email_verified, and optionally set password."""
    init_firebase()
    try:
        user_record = fb_auth.get_user_by_email(email)
        updates: dict[str, Any] = {}
        untrusted = not user_record.email_verified
        if untrusted:
            # Pre-registered unverified record: anyone could have created
            # it with their own password/providers before the owner proved
            # the inbox. Discard every existing credential.
            extra_providers = [
                getattr(pr, "provider_id", None)
                for pr in (getattr(user_record, "provider_data", None) or [])
                if getattr(pr, "provider_id", None) not in (None, "password")
            ]
            if extra_providers:
                # Admin SDK cannot unlink providers. An unverified record
                # cannot have onboarded (verified email is required), so
                # delete and recreate it clean rather than trusting any
                # credential an attacker may have attached.
                fb_auth.delete_user(user_record.uid)
                create_kwargs = {"email": email, "email_verified": True}
                if password:
                    create_kwargs["password"] = password
                fresh = fb_auth.create_user(**create_kwargs)
                return fresh.uid, bool(password)
            updates["email_verified"] = True
            updates["password"] = password or secrets.token_urlsafe(32)
        elif password:
            updates["password"] = password
        if updates:
            user_record = fb_auth.update_user(user_record.uid, **updates)
        if password or untrusted:
            fb_auth.revoke_refresh_tokens(user_record.uid)
        return user_record.uid, bool(password)
    except fb_auth.UserNotFoundError:
        create_kwargs: dict[str, Any] = {
            "email": email,
            "email_verified": True,
        }
        if password:
            create_kwargs["password"] = password
        user_record = fb_auth.create_user(**create_kwargs)
        return user_record.uid, bool(password)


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


@router.post("/send-code", response_model=SendCodeResponse)
async def send_verification_code(
    payload: SendCodeRequest,
    request: Request,
    db: Any = Depends(get_db),
) -> SendCodeResponse:
    """Validate university email domain and email a single-use 6-digit sign-in code."""
    uni = resolve_university_by_email(db, payload.email)
    settings = get_settings()
    ttl = await issue_email_otp(
        db,
        settings,
        payload.email,
        uni,
        client_ip=_extract_client_ip(request),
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
    """Verify the 6-digit email code, mark user email_verified=True, and mint a Firebase custom token."""
    uni = resolve_university_by_email(db, payload.email)
    settings = get_settings()
    verify_email_otp(db, settings, payload.email, payload.code, client_ip=_extract_client_ip(request))

    try:
        uid, password_set = _upsert_verified_firebase_user(payload.email, payload.password)
        raw_token = fb_auth.create_custom_token(uid)
        custom_token = raw_token.decode("utf-8") if isinstance(raw_token, bytes) else str(raw_token)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Verified your code, but could not start your session. Please try again.",
        ) from exc

    return VerifyCodeResponse(
        customToken=custom_token,
        email=payload.email,
        uniId=uni["id"],
        uniName=uni["name"],
        passwordConfigured=password_set,
    )
