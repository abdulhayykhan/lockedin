"""University waitlist: students at campuses that are not live yet.

A verified student whose university is not ``live`` and who has not
onboarded is waitlisted: one idempotent record, no setup, no app access.
Onboarded students are grandfathered if a campus is later paused.

Reads never write. ``waitlist_state`` only reports: a student with no
record yet is still reported as waitlisted (so access stays blocked),
with ``alreadyJoined`` False and no joined date. The record itself is
created on the sign-in path (OTP verification) or by an explicit
``POST /api/waitlist/join``, both through ``ensure_waitlist_record``.
That keeps GET endpoints, including the auth check that runs before
them, free of write side effects.
"""

from datetime import datetime, timezone
import copy
import time
from typing import Any, Optional

from google.cloud.firestore_v1.base_query import FieldFilter

from app.models.tenant import domain_candidates, email_domain

WAITLIST = "waitlist"
_UNI_CACHE: dict[tuple[int, str], tuple[float, Optional[dict[str, Any]]]] = {}
_UNI_CACHE_TTL = 600.0


def clear_university_cache() -> None:
    _UNI_CACHE.clear()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def resolve_university(db: Any, email: Optional[str], uni_id: Optional[str] = None) -> Optional[dict[str, Any]]:
    # University records change rarely; caching them keeps the auth check
    # for non-onboarded students from spending Firestore reads per request.
    cache_key = (id(db), uni_id or email_domain(email or ""))
    cached = _UNI_CACHE.get(cache_key)
    if cached and cached[0] > time.monotonic():
        return copy.deepcopy(cached[1])
    result: Optional[dict[str, Any]] = None
    if uni_id:
        snap = db.collection("universities").document(uni_id).get()
        if snap.exists:
            result = {"id": snap.id, **(snap.to_dict() or {})}
    if result is None:
        domain = email_domain(email or "")
        if domain:
            for candidate in domain_candidates(domain):
                matches = list(
                    db.collection("universities")
                    .where(filter=FieldFilter("domains", "array_contains", candidate))
                    .limit(1)
                    .stream()
                )
                if matches:
                    result = {"id": matches[0].id, **(matches[0].to_dict() or {})}
                    break
    if len(_UNI_CACHE) > 128:
        _UNI_CACHE.clear()
    _UNI_CACHE[cache_key] = (time.monotonic() + _UNI_CACHE_TTL, copy.deepcopy(result))
    return result


def is_live(uni: Optional[dict[str, Any]]) -> bool:
    return bool(uni) and (uni.get("pilotStatus") or "opening_soon") == "live"


def _state(
    uni: dict[str, Any],
    email: Optional[str],
    record: Optional[dict[str, Any]],
    *,
    already: bool,
) -> dict[str, Any]:
    record = record or {}
    return {
        "waitlisted": True,
        "alreadyJoined": already,
        "uniId": uni["id"],
        "uniName": uni.get("name", ""),
        "shortName": uni.get("shortName") or uni.get("name", ""),
        "email": (email or "").lower(),
        "joinedAt": record.get("joinedAt"),
        "status": record.get("status") or "waiting",
    }


def _waitlist_uni(
    db: Any, email: Optional[str], profile: Optional[dict[str, Any]]
) -> Optional[dict[str, Any]]:
    """The non-live university this student must wait for, else None."""
    profile = profile or {}
    if profile.get("onboarded"):
        return None
    uni = resolve_university(db, email, profile.get("uniId"))
    if uni is None or is_live(uni):
        return None
    return uni


def waitlist_state(
    db: Any,
    *,
    uid: str,
    email: Optional[str],
    profile: Optional[dict[str, Any]],
    create: bool = False,
) -> Optional[dict[str, Any]]:
    """Return waitlist info when this student must wait, else None.

    Read-only by default: safe on GET paths and in the auth check.
    Pass ``create=True`` only from a sign-in or POST path that is
    meant to create the record; that delegates to
    ``ensure_waitlist_record``.
    """
    if create:
        return ensure_waitlist_record(db, uid=uid, email=email, profile=profile)
    uni = _waitlist_uni(db, email, profile)
    if uni is None:
        return None
    snap = db.collection(WAITLIST).document(uid).get()
    if snap.exists:
        return _state(uni, email, snap.to_dict() or {}, already=True)
    return _state(uni, email, None, already=False)


def ensure_waitlist_record(
    db: Any,
    *,
    uid: str,
    email: Optional[str],
    profile: Optional[dict[str, Any]],
) -> Optional[dict[str, Any]]:
    """Create or refresh the waitlist record. Sign-in and POST paths only.

    Idempotent: the original joined date is preserved, and contact
    details are kept current without resetting the spot.
    """
    uni = _waitlist_uni(db, email, profile)
    if uni is None:
        return None
    ref = db.collection(WAITLIST).document(uid)
    snap = ref.get()
    if snap.exists:
        record = snap.to_dict() or {}
        already = True
        updates = {}
        if record.get("email") != (email or "").lower():
            updates["email"] = (email or "").lower()
        if record.get("uniId") != uni["id"]:
            updates.update({"uniId": uni["id"], "uniName": uni.get("name", "")})
        if updates:
            updates["updatedAt"] = _now()
            ref.update(updates)
            record.update(updates)
    else:
        record = {
            "uid": uid,
            "email": (email or "").lower(),
            "uniId": uni["id"],
            "uniName": uni.get("name", ""),
            "status": "waiting",
            "joinedAt": _now(),
            "notifiedAt": None,
            "notifyError": None,
        }
        ref.set(record)
        already = False
    return _state(uni, email, record, already=already)
