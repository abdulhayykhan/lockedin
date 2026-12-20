"""Schemas for 6-digit university email OTP authentication."""

import re
from typing import Optional
from pydantic import BaseModel, Field, field_validator

from app.models.tenant import EmailValidateRequest

_OTP_PATTERN = re.compile(r"^\d{6}$")


class SendCodeRequest(EmailValidateRequest):
    """Request to email a 6-digit sign-in code to a supported university address."""


class SendCodeResponse(BaseModel):
    """Confirmation that a verification code was dispatched."""

    sent: bool
    email: str
    uniId: str
    uniName: str
    expiresInSeconds: int
    resendAfterSeconds: int = 45
    guidance: str = (
        "Codes expire quickly and only the newest code works. Check Junk/Spam "
        "first, search for lockedin, mark the email Not junk, and give your "
        "university inbox a minute before resending."
    )


class VerifyCodeRequest(EmailValidateRequest):
    """Request to verify a 6-digit sign-in code and optionally set a password."""

    code: str = Field(..., min_length=6, max_length=12)
    password: Optional[str] = Field(default=None, max_length=128)

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: str) -> str:
        digits = re.sub(r"\s+", "", value or "")
        if not _OTP_PATTERN.match(digits):
            raise ValueError("Enter the 6-digit verification code.")
        return digits

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: Optional[str]) -> Optional[str]:
        if value is None or value == "":
            return None
        if len(value) < 8:
            raise ValueError("Password must be at least 8 characters.")
        return value


class SessionUser(BaseModel):
    uid: str
    email: str
    emailVerified: bool = True


class VerifyCodeResponse(BaseModel):
    """Backend session token and tenant info after verifying the email code."""

    token: str
    # Kept for older clients during migration; same value as token.
    customToken: str = ""
    user: SessionUser
    email: str
    uniId: str
    uniName: str
    passwordConfigured: bool = False


class LoginRequest(EmailValidateRequest):
    password: str = Field(..., min_length=1, max_length=256)
