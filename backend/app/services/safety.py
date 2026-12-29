"""Safety primitives: blocks, reports, admin scope, audit, notification prefs.

Tenant rules: a university admin only ever sees or acts on their own
university; a platform admin sees every tenant. Admin scope comes from the
existing profile role (``platform_admin`` / ``university_admin``) or from
the operator-managed email allowlists in the deployment environment
(``PLATFORM_ADMIN_EMAILS`` / ``UNIVERSITY_ADMIN_EMAILS``). Students cannot
grant themselves either: onboarding preserves an existing role and profile
updates cannot set one.
"""

import hashlib
import os
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import HTTPException, status
from app.services.document_store import FieldFilter

from app.agents.runs import utc_now
from app.config import get_settings
from app.services import finals_prep

BLOCKS = "blocks"
REPORTS = "reports"
AUDIT_LOG = "adminAuditLog"
PUSH_SUBSCRIPTIONS = "pushSubscriptions"
PUSH_OUTBOX = "pushOutbox"

REPORT_CATEGORIES = (
    "harassment",
    "hate",
    "spam",
    "scam",
    "sexual",
    "violence",
    "personal_data",
    "academic_integrity",
    "other",
)
URGENT_CATEGORIES = {"harassment", "hate", "sexual", "violence", "personal_data"}

NOTIFICATION_CATEGORIES = (
    "deadlines",
    "messages",
    "connections",
    "section",
    "groups",
    "moderation",
    "semester",
)


def response_expectation(urgent: bool = False) -> str:
    settings = get_settings()
    hours = (
        settings.moderation_urgent_response_hours
        if urgent
        else settings.moderation_response_hours
    )
    return (
        f"A moderator aims to review {'urgent ' if urgent else ''}reports "
        f"within {hours} hours. Blocking takes effect immediately, so you do "
        "not have to wait for review to stop contact."
    )


def queue_expectation() -> str:
    """One combined paragraph for the admin moderation queue.

    The queue used to concatenate the normal and urgent
    response_expectation() sentences, which repeated the same
    "A moderator aims to review... Blocking takes effect immediately"
    text twice with only the hours changed.
    """
    settings = get_settings()
    return (
        "A moderator aims to review reports within "
        f"{settings.moderation_response_hours} hours, and urgent reports "
        f"within {settings.moderation_urgent_response_hours} hours. "
        "Blocking takes effect immediately, so students do not have to "
        "wait for review to stop contact."
    )


def response_due_at(urgent: bool = False) -> str:
    settings = get_settings()
    hours = (
        settings.moderation_urgent_response_hours
        if urgent
        else settings.moderation_response_hours
    )
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()


# --------------------------------------------------------------------- admin


def _allowlist(env_name: str, settings_value: str) -> set[str]:
    raw = os.environ.get(env_name)
    if raw is None:
        raw = settings_value or ""
    return {part.strip().lower() for part in raw.split(",") if part.strip()}


def admin_scope(db: Any, user: Any) -> Optional[dict[str, Any]]:
    """Return {'scope': 'platform'|'university', 'uniId': ...} or None."""
    settings = get_settings()
    email = (getattr(user, "email", None) or "").strip().lower()
    role = getattr(user, "role", "student") or "student"
    uni_id = getattr(user, "uni_id", None)
    if not uni_id:
        snap = db.collection("users").document(user.uid).get()
        data = snap.to_dict() if snap.exists else {}
        uni_id = (data or {}).get("uniId")
        role = (data or {}).get("role", role)
    if role == "platform_admin" or (
        email and email in _allowlist("PLATFORM_ADMIN_EMAILS", settings.platform_admin_emails)
    ):
        return {"scope": "platform", "uniId": uni_id}
    if role == "university_admin" or (
        email
        and email in _allowlist("UNIVERSITY_ADMIN_EMAILS", settings.university_admin_emails)
    ):
        if not uni_id:
            return None
        return {"scope": "university", "uniId": uni_id}
    return None


def require_admin(
    db: Any, user: Any, uni_id: Optional[str] = None
) -> dict[str, Any]:
    """Require admin scope, optionally for one tenant. 403 for everyone else."""
    scope = admin_scope(db, user)
    if scope is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This surface is for authorized lockedin admins only.",
        )
    if uni_id and scope["scope"] == "university" and scope["uniId"] != uni_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="University admins can only act on their own university.",
        )
    return scope


def audit(
    db: Any,
    *,
    actor_uid: str,
    action: str,
    uni_id: Optional[str] = None,
    target_type: Optional[str] = None,
    target_id: Optional[str] = None,
    details: Optional[dict[str, Any]] = None,
) -> str:
    """Append one immutable audit entry and return its id."""
    ref = db.collection(AUDIT_LOG).document()
    ref.set(
        {
            "id": ref.id,
            "actorUid": actor_uid,
            "action": action,
            "uniId": uni_id,
            "targetType": target_type,
            "targetId": target_id,
            "details": details or {},
            "createdAt": utc_now(),
        }
    )
    return ref.id


# -------------------------------------------------------------------- blocks


def block_doc_id(blocker_uid: str, blocked_uid: str) -> str:
    return f"{blocker_uid}__{blocked_uid}"


def blocked_uids(db: Any, uid: str) -> set[str]:
    """Everyone in a block relationship with ``uid``, in either direction.

    Blocking is mutual for interaction purposes: if either student blocked
    the other, neither can message, connect with, or interact with the
    other, and each stops seeing the other's shared social content.
    """
    out: set[str] = set()
    for field, other in (("blockerUid", "blockedUid"), ("blockedUid", "blockerUid")):
        snaps = (
            db.collection(BLOCKS)
            .where(filter=FieldFilter(field, "==", uid))
            .stream()
        )
        for snap in snaps:
            data = snap.to_dict() or {}
            if data.get(other):
                out.add(data[other])
    return out


def is_blocked_either(db: Any, uid_a: str, uid_b: str) -> bool:
    if not uid_a or not uid_b or uid_a == uid_b:
        return False
    for blocker, blocked in ((uid_a, uid_b), (uid_b, uid_a)):
        snap = db.collection(BLOCKS).document(block_doc_id(blocker, blocked)).get()
        if snap.exists:
            return True
    return False


def assert_not_blocked(db: Any, uid_a: str, uid_b: str) -> None:
    if is_blocked_either(db, uid_a, uid_b):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot interact with this student.",
        )


def sharing_restricted(db: Any, uid: str) -> bool:
    snap = db.collection("users").document(uid).get()
    data = snap.to_dict() if snap.exists else {}
    return bool((data or {}).get("sharingRestricted"))


# ------------------------------------------------------- notification prefs


def default_notification_preferences(profile: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """Per-category channel consent plus quiet hours.

    In-app defaults on, email defaults off (deadline email keeps its own
    long-standing opt-in as a second gate), push defaults off until the
    student subscribes a device and turns a category on.
    """
    stored = (profile or {}).get("notificationPreferences") or {}
    categories: dict[str, dict[str, bool]] = {}
    for category in NOTIFICATION_CATEGORIES:
        saved = (stored.get("categories") or {}).get(category) or {}
        categories[category] = {
            "inApp": bool(saved.get("inApp", True)),
            "email": bool(saved.get("email", False)),
            "push": bool(saved.get("push", False)),
        }
    quiet = stored.get("quietHours") or {}
    return {
        "categories": categories,
        "quietHours": {
            "enabled": bool(quiet.get("enabled", False)),
            "start": quiet.get("start") or "22:00",
            "end": quiet.get("end") or "07:00",
            "timezone": quiet.get("timezone") or "Asia/Karachi",
        },
    }


def _minutes(hhmm: str) -> Optional[int]:
    try:
        hours, minutes = str(hhmm).split(":")
        value = int(hours) * 60 + int(minutes)
    except (ValueError, AttributeError):
        return None
    return value if 0 <= value < 24 * 60 else None


def in_quiet_hours(prefs: dict[str, Any], now: Optional[datetime] = None) -> bool:
    quiet = prefs.get("quietHours") or {}
    if not quiet.get("enabled"):
        return False
    start = _minutes(quiet.get("start") or "")
    end = _minutes(quiet.get("end") or "")
    if start is None or end is None or start == end:
        return False
    moment = now or datetime.now(timezone.utc)
    try:
        from zoneinfo import ZoneInfo

        moment = moment.astimezone(ZoneInfo(quiet.get("timezone") or "Asia/Karachi"))
    except Exception:  # noqa: BLE001 - unknown zone: fall back to UTC clock
        pass
    current = moment.hour * 60 + moment.minute
    if start < end:
        return start <= current < end
    return current >= start or current < end


def channel_allowed(
    profile: Optional[dict[str, Any]],
    category: str,
    channel: str,
    *,
    now: Optional[datetime] = None,
    respect_quiet: bool = True,
) -> bool:
    prefs = default_notification_preferences(profile)
    cat = prefs["categories"].get(category)
    if cat is None or not cat.get(channel):
        return False
    # Quiet hours pause interruptive channels (push and email), never the
    # in-app list the student opens on purpose.
    if respect_quiet and channel in ("push", "email") and in_quiet_hours(prefs, now):
        return False
    return True


def queue_push(db, *, uid, uni_id, category, title, body):
    """Queue a push when consent, subscription, and quiet rules allow it.

    Quiet hours hold the push instead of dropping it. Delivery itself is
    scheduler-driven (process_push_outbox) with a per-user daily cap.
    """
    from app.services import web_push

    if not web_push.push_configured():
        return False
    snap = db.collection("users").document(uid).get()
    profile = snap.to_dict() if snap.exists else None
    if not profile:
        return False
    if category in ("deadlines", "section") and finals_prep.automatic_sections_paused(profile):
        return False
    prefs = default_notification_preferences(profile)
    if not prefs["categories"].get(category, {}).get("push"):
        return False
    has_subscription = any(
        True
        for _ in db.collection(PUSH_SUBSCRIPTIONS)
        .where(filter=FieldFilter("uid", "==", uid))
        .limit(1)
        .stream()
    )
    if not has_subscription:
        return False
    queued_count = len(
        list(
            db.collection(PUSH_OUTBOX)
            .where(filter=FieldFilter("uid", "==", uid))
            .where(filter=FieldFilter("status", "==", "queued"))
            .limit(50)
            .stream()
        )
    )
    if queued_count >= 50:
        return False  # outbox cap: never grow unbounded per user
    deliver_after = None
    if in_quiet_hours(prefs):
        deliver_after = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    ref = db.collection(PUSH_OUTBOX).document()
    ref.set(
        {
            "id": ref.id,
            "uid": uid,
            "uniId": uni_id,
            "category": category,
            "title": str(title)[:120],
            "body": str(body)[:300],
            "status": "queued",
            "deliverAfter": deliver_after,
            "createdAt": utc_now(),
        }
    )
    return True


def process_push_outbox(db, *, limit=50):
    """Deliver queued pushes with per-user daily caps. Scheduler-driven.

    Each item is claimed in a transaction (queued -> sending) before any
    send, so two scheduler runs cannot deliver the same push twice.
    Consent and quiet hours are rechecked at delivery time, not only at
    queue time: turning a category off or entering quiet hours after
    queueing still stops/defer the push. A claim older than 15 minutes
    is reclaimable (crashed worker).
    """
    from app.services import web_push
    from app.services.firestore_txn import run_transaction

    if not web_push.push_configured():
        return {"sent": 0, "skipped": 0, "reason": "push_not_configured"}
    settings = get_settings()
    limit = max(1, min(int(limit), 200))
    today = datetime.now(timezone.utc).date().isoformat()
    sent = skipped = 0
    queued = [
        {"id": s.id, "ref": s.reference, **(s.to_dict() or {})}
        for s in db.collection(PUSH_OUTBOX)
        .where(filter=FieldFilter("status", "in", ["queued", "sending"]))
        .limit(limit)
        .stream()
    ]
    for item in queued:
        if item.get("deliverAfter") and item["deliverAfter"] > utc_now():
            skipped += 1
            continue

        def _claim(txn: Any, item: dict[str, Any] = item) -> bool:
            snap = txn.get(item["ref"])
            data = snap.to_dict() if snap.exists else None
            if not data:
                return False
            if data.get("status") == "sending":
                claimed_raw = str(data.get("claimedAt") or "")
                try:
                    claimed = datetime.fromisoformat(claimed_raw)
                except ValueError:
                    claimed = None
                if claimed is not None and claimed > datetime.now(
                    timezone.utc
                ) - timedelta(minutes=15):
                    return False
            elif data.get("status") != "queued":
                return False
            txn.update(
                item["ref"],
                {
                    "status": "sending",
                    "claimedAt": utc_now(),
                    "attempts": int(data.get("attempts") or 0) + 1,
                },
            )
            return True

        if not run_transaction(db, _claim):
            skipped += 1
            continue

        # Recheck consent + quiet hours at delivery.
        user_snap = db.collection("users").document(item["uid"]).get()
        profile = user_snap.to_dict() if user_snap.exists else None
        if not profile or profile.get("deleted"):
            item["ref"].update({"status": "dropped_no_user"})
            skipped += 1
            continue
        if item.get("category") in ("deadlines", "section") and finals_prep.automatic_sections_paused(profile):
            # Defer, never drop: delivery resumes after the pause.
            item["ref"].update(
                {
                    "status": "queued",
                    "deliverAfter": (
                        datetime.now(timezone.utc) + timedelta(days=1)
                    ).isoformat(),
                }
            )
            skipped += 1
            continue
        prefs = default_notification_preferences(profile)
        if not prefs["categories"].get(item.get("category"), {}).get("push"):
            item["ref"].update({"status": "dropped_opted_out"})
            skipped += 1
            continue
        if in_quiet_hours(prefs):
            item["ref"].update(
                {
                    "status": "queued",
                    "deliverAfter": (
                        datetime.now(timezone.utc) + timedelta(hours=1)
                    ).isoformat(),
                }
            )
            skipped += 1
            continue

        sent_today = len(
            [
                s
                for s in db.collection(PUSH_OUTBOX)
                .where(filter=FieldFilter("uid", "==", item["uid"]))
                .where(filter=FieldFilter("status", "==", "sent"))
                .limit(settings.push_max_per_user_per_day + 1)
                .stream()
                if str((s.to_dict() or {}).get("sentAt") or "").startswith(today)
            ]
        )
        if sent_today >= settings.push_max_per_user_per_day:
            item["ref"].update({"status": "dropped_rate_cap"})
            skipped += 1
            continue
        delivered = False
        for snap in (
            db.collection(PUSH_SUBSCRIPTIONS)
            .where(filter=FieldFilter("uid", "==", item["uid"]))
            .limit(5)
            .stream()
        ):
            sub = snap.to_dict() or {}
            try:
                status_code = web_push.send_push(
                    {"endpoint": sub.get("endpoint"), "keys": sub.get("keys") or {}},
                    {"title": item.get("title"), "body": item.get("body")},
                )
            except Exception:
                continue
            if status_code in (404, 410):
                snap.reference.delete()
            elif 200 <= status_code < 300:
                delivered = True
        item["ref"].update(
            {
                "status": "sent" if delivered else "failed",
                "sentAt": utc_now() if delivered else None,
            }
        )
        if delivered:
            sent += 1
        else:
            skipped += 1
    return {"sent": sent, "skipped": skipped}


# ------------------------------------------------------- chat prefilter
#
# Deterministic first pass for chat-like text, plus sampling of clean
# established chat into LLM moderation. A flag here only routes text
# to the LLM, which makes the real decision, so the term lists favour
# recall over precision.
#
# Honest trade-off: most clean chat from an established sender still
# skips the LLM entirely, because checking every message would spend
# the shared moderation budget on ordinary conversation and add
# latency to every send. The deterministic lists catch known abuse
# terms, including Urdu-script spellings and spaced-out spellings,
# and a small deterministic sample of the remaining clean messages
# still gets the LLM check. That sample is an audit and a deterrent,
# not a guarantee: an abusive message that matches no term and is
# not sampled will be delivered, and reports plus blocking remain
# the backstop. Raise MODERATION_CLEAN_SAMPLE_PERCENT if the
# moderation budget allows it.


# Urdu-script abuse terms. Roman Urdu equivalents already live in the
# moderation agent list; these cover students typing in Urdu script.
_URDU_FLAGGED_TERMS = (
    "مادرچود", "مادر چود", "بہن چود", "بہنچود", "چوتیا", "حرامی",
    "گانڈو", "رنڈی", "کنجر", "کمینہ", "کمینے", "ذلیل", "لعنت",
    "بے غیرت", "بے شرم", "کتا", "کتے", "کتیا", "سور", "حرام زادہ",
    "حرامزادہ", "خود کو مار ڈالو", "خودکشی کر لو", "مر جاؤ", "مر جا",
    "میں تمہیں مار دوں گا", "میں تمہیں مار دوں گی", "تمہیں مار دوں گا",
    "ننگی تصویریں", "ننگی تصویر بھیجو", "سیکس چیٹ",
)
_URDU_SCAM_TERMS = (
    "پیسے کماؤ", "آن لائن کمائی", "ڈبل پیسے", "مفت ریچارج",
    "اپنا او ٹی پی بھیجو", "او ٹی پی بھیجو", "پاس ورڈ بھیجو",
    "روزانہ منافع", "گارنٹی شدہ منافع", "سرمایہ کاری سے منافع",
)
# Latin-script terms mirrored here so spaced-out detection has the
# same vocabulary as the moderation agent prefilter.
_LATIN_FLAGGED_TERMS = (
    "fuck", "shit", "bitch", "bastard", "asshole", "dick", "pussy",
    "whore", "slut", "retard", "chutiya", "madarchod", "bhenchod",
    "harami", "gaandu", "randi", "kanjar", "kill yourself", "kys",
    "send nudes", "nude pics", "sex chat",
)
_LATIN_SCAM_TERMS = (
    "earn money online", "double your money", "free recharge",
    "paisa kamao", "send your otp", "share your otp",
    "share your password", "guaranteed profit", "daily profit",
)

_LEET = str.maketrans(
    {"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "@": "a", "$": "s"}
)
# Arabic-script letter variants students may type on different
# keyboards, folded to the Urdu forms used in the term lists.
_ARABIC_FOLD = str.maketrans(
    {
        "ي": "ی",  # Arabic yeh to Urdu yeh
        "ك": "ک",  # Arabic kaf to Urdu kaf
        "ة": "ہ",  # teh marbuta to heh goal
        "ؤ": "و",
        "إ": "ا",
        "أ": "ا",
        "آ": "ا",
        "ٰ": "",
        "ـ": "",  # tatweel
        "‌": " ",  # zero width non-joiner
        "‍": "",  # zero width joiner
    }
)
_DIACRITICS_RE = re.compile(r"[ً-ٰٟ]")
_SEPARATORS_RE = re.compile(r"[\s.\-_*~|/\\]+")


def _normalize_chat_text(text: str) -> str:
    normalized = unicodedata.normalize("NFC", text or "")
    normalized = _DIACRITICS_RE.sub("", normalized.translate(_ARABIC_FOLD))
    lowered = normalized.lower().translate(_LEET)
    # Collapse stretched letters (fuuuck) so term matching still hits.
    return re.sub(r"(.)\1{2,}", r"\1\1", lowered)


def _squeezed(text: str) -> str:
    return re.sub(r"(.)\1+", r"\1", text)


def _contains_chat_term(normalized: str, terms: tuple[str, ...]) -> bool:
    squeezed = _squeezed(normalized)
    for term in terms:
        folded = _normalize_chat_text(term)
        if re.search(r"(?<!\w)" + re.escape(folded) + r"(?!\w)", normalized):
            return True
        if re.search(
            r"(?<!\w)" + re.escape(_squeezed(folded)) + r"(?!\w)", squeezed
        ):
            return True
    return False


def _despaced(text: str) -> str:
    """Join spaced-out spellings: 'f u c k', 'f.u.c.k', 'f-u-c-k'.

    Runs of single-character tokens separated by spaces or
    punctuation are joined into one token. Ordinary words are left
    alone, so normal sentences keep their word boundaries.
    """
    tokens = _SEPARATORS_RE.split(text)
    out: list[str] = []
    run: list[str] = []

    def flush() -> None:
        if len(run) >= 3:
            out.append("".join(run))
        else:
            out.extend(run)
        run.clear()

    for token in tokens:
        if len(token) == 1:
            run.append(token)
        else:
            flush()
            if token:
                out.append(token)
    flush()
    return " ".join(out)


def chat_prefilter_flags(text: str) -> list[str]:
    """Deterministic abuse and scam flags for chat-like text.

    Covers Urdu-script terms and spaced-out spellings in both
    scripts. Empty means no known term matched; it does not mean the
    message is safe, which is why clean established chat is also
    sampled into LLM moderation (see should_sample_clean_chat).
    """
    normalized = _normalize_chat_text(text)
    despaced = _despaced(normalized)
    flags: list[str] = []
    if _contains_chat_term(normalized, _URDU_FLAGGED_TERMS) or _contains_chat_term(
        despaced, _LATIN_FLAGGED_TERMS + _URDU_FLAGGED_TERMS
    ):
        flags.append("flagged_term")
    if _contains_chat_term(normalized, _URDU_SCAM_TERMS) or _contains_chat_term(
        despaced, _LATIN_SCAM_TERMS + _URDU_SCAM_TERMS
    ):
        flags.append("scam_term")
    return sorted(set(flags))


def clean_chat_sample_percent() -> float:
    """Share of clean established chat sampled into LLM moderation."""
    raw = os.environ.get("MODERATION_CLEAN_SAMPLE_PERCENT", "").strip()
    if not raw:
        return 5.0
    try:
        value = float(raw)
    except ValueError:
        return 5.0
    return max(0.0, min(value, 100.0))


def moderation_sample_selected(
    uid: str,
    text: str,
    context: str = "",
    *,
    rate_percent: Optional[float] = None,
) -> bool:
    """Deterministic hash sampling for one clean chat message.

    The same sender, context and message always make the same
    decision, so retries and duplicate sends do not flip between
    checked and unchecked, and no per-message state is stored.
    """
    rate = clean_chat_sample_percent() if rate_percent is None else rate_percent
    rate = max(0.0, min(float(rate), 100.0))
    if rate <= 0:
        return False
    if rate >= 100:
        return True
    digest = hashlib.sha256(
        f"{uid}\0{context}\0{_normalize_chat_text(text)}".encode("utf-8")
    ).digest()
    bucket = int.from_bytes(digest[:8], "big") % 10000
    return bucket < rate * 100


def should_sample_clean_chat(
    uid: str,
    text: str,
    context: str = "",
    *,
    established: bool = True,
    flags: Optional[list[str]] = None,
) -> bool:
    """True when clean established chat should still get the LLM check.

    Flagged text and new senders already go to the LLM on their own
    path, so sampling only applies to the messages the prefilter
    would otherwise allow unchecked.
    """
    if not established or flags:
        return False
    return moderation_sample_selected(uid, text, context)


def chat_moderation_route(
    uid: str,
    text: str,
    context: str = "",
    *,
    established: bool = True,
    extra_flags: Optional[list[str]] = None,
) -> tuple[str, list[str]]:
    """Route one chat message: 'llm' or 'allow_prefilter', with flags.

    Convenience for the moderation agent wiring: flagged text, new
    senders, and the sampled share of clean established chat go to
    the LLM; the rest is allowed by the deterministic prefilter.
    """
    flags = sorted(set(chat_prefilter_flags(text)) | set(extra_flags or []))
    if not established:
        flags = sorted(set(flags) | {"new_sender"})
    if flags:
        return "llm", flags
    if should_sample_clean_chat(uid, text, context, established=established):
        return "llm", ["clean_sample"]
    return "allow_prefilter", []
