"""Firebase Admin initialization and Firebase ID token verification."""

import json
from dataclasses import dataclass
from typing import Optional

import firebase_admin
from firebase_admin import auth as fb_auth
from firebase_admin import credentials, firestore
from fastapi import Header, HTTPException, status

from app.config import get_settings


def init_firebase() -> None:
    """Initialize Firebase Admin SDK once using service-account JSON or ADC."""
    if firebase_admin._apps:
        return
    settings = get_settings()
    options = {"projectId": settings.firebase_project_id}
    if settings.storage_bucket:
        options["storageBucket"] = settings.storage_bucket
    if settings.firebase_service_account_json:
        cred = credentials.Certificate(json.loads(settings.firebase_service_account_json))
        firebase_admin.initialize_app(cred, options)
        return
    try:
        cred = credentials.ApplicationDefault()
        firebase_admin.initialize_app(cred, options)
    except Exception:
        # Allows local health/agent checks when ADC is not configured yet.
        firebase_admin.initialize_app(options=options)


def get_db() -> firestore.Client:
    """Return the Firestore client."""
    init_firebase()
    return firestore.client()


@dataclass
class CurrentUser:
    """Authenticated user context extracted from Firebase ID token + Firestore."""

    uid: str
    email: Optional[str]
    role: str = "student"
    uni_id: Optional[str] = None
    # Firebase auth_time (epoch seconds) for recent-sign-in checks on
    # sensitive actions such as password change and account deletion.
    auth_time: Optional[int] = None


def get_current_user(
    authorization: Optional[str] = Header(default=None),
) -> CurrentUser:
    """Verify Firebase Bearer token and load user role and tenant (uniId)."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization header",
        )
    token = authorization.removeprefix("Bearer ").strip()
    init_firebase()
    try:
        # check_revoked: a password change / sign-out-everywhere must kill
        # already-issued ID tokens, not just refresh tokens.
        decoded = fb_auth.verify_id_token(token, check_revoked=True)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired Firebase ID token",
        ) from exc

    uid = decoded["uid"]
    email = decoded.get("email")
    # The university tenant comes from the email domain, so the address must be proven:
    # email-link sign-in verifies it; unverified password sign-ups must not get in.
    if not email or decoded.get("email_verified") is not True:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Verify your university email before using lockedin.",
        )

    role = "student"
    uni_id = None
    deleted = False
    try:
        user_doc = get_db().collection("users").document(uid).get()
        if user_doc.exists:
            data = user_doc.to_dict() or {}
            deleted = bool(data.get("deleted"))
            role = data.get("role", "student")
            uni_id = data.get("uniId")
    except Exception:
        # User profile may not exist yet during onboarding.
        pass
    if deleted:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deleted.",
        )

    return CurrentUser(uid=uid, email=email, role=role, uni_id=uni_id, auth_time=decoded.get("auth_time"))
