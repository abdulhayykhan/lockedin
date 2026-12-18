"""University waitlist: students at campuses that are not live yet.

A verified student whose university is not ``live`` and who has not
onboarded is waitlisted: one idempotent record, no setup, no app access.
Onboarded students are grandfathered if a campus is later paused.
"""

from datetime import datetime, timezone
from typing import Any, Optional

from google.cloud.firestore_v1.base_query import FieldFilter

from app.models.tenant import domain_candidates, email_domain

WAITLIST = "waitlist"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def resolve_university(db: Any, email: Optional[str], uni_id: Optional[str] = None) -> Optional[dict[str, Any]]:
    if uni_id:
        snap = db.collection("universities").document(uni_id).get()
        if snap.exists:
            return {"id": snap.id, **(snap.to_dict() or {})}
    domain = email_domain(email or "")
    if not domain:
        return None
    for candidate in domain_candidates(domain):
        matches = list(
            db.collection("universities")
            .where(filter=FieldFilter("domains", "array_contains", candidate))
            .limit(1)
            .stream()
        )
        if matches:
            return {"id": matches[0].id, **(matches[0].to_dict() or {})}
    return None


def is_live(uni: Optional[dict[str, Any]]) -> bool:
    return bool(uni) and (uni.get("pilotStatus") or "opening_soon") == "live"


def waitlist_state(db: Any, *, uid: str, email: Optional[str], profile: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Return waitlist info when this student must wait, else None.

    Ensures the waitlist record exists (idempotent, original joined date
    preserved) so returning students see the same spot.
    """
    profile = profile or {}
    if profile.get("onboarded"):
        return None
    uni = resolve_university(db, email, profile.get("uniId"))
    if uni is None or is_live(uni):
        return None
    ref = db.collection(WAITLIST).document(uid)
    snap = ref.get()
    if snap.exists:
        record = snap.to_dict() or {}
        already = True
        # Keep contact details current without resetting the spot.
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
