"""Advanced admin dashboard aggregates.

Plain, bounded read models for the operator dashboard. Every scan has a
hard cap and reports truncation instead of silently pretending a partial
scan is complete. No secret material is ever copied into these payloads:
BYOK is reduced to connected/not-connected plus provider names only.
"""

from collections import Counter
import copy
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from app.config import get_settings
from app.services import safety
from app.services.email_auth import EMAIL_BUDGET_COLLECTION

CAPS = {
    "users": 2000,
    "vaultItems": 3000,
    "agentRuns": 3000,
    "deadlines": 2000,
    "groups": 1000,
    "posts": 2000,
    "rooms": 1000,
    "directThreads": 2000,
    "feedbackReports": 500,
    "reports": 500,
    "crClaims": 500,
    "byokKeys": 2000,
    "pushSubscriptions": 2000,
    "notifications": 2000,
    "jobRuns": 200,
    "adminAuditLog": 500,
}

# Collection scans are the scarce resource. Admin tabs used to scan
# every collection on every click; each tab now loads only what it shows
# and reuses that bounded snapshot briefly within a warm instance.
_LOAD_CACHE: dict[tuple[int, Any, tuple[str, ...]], tuple[float, dict[str, Any]]] = {}
_LOAD_CACHE_TTL = 15.0


def _rows(db: Any, collection: str, cap: Optional[int] = None) -> tuple[list[dict[str, Any]], bool]:
    limit = cap or CAPS.get(collection, 1000)
    snaps = list(db.collection(collection).limit(limit + 1).stream())
    truncated = len(snaps) > limit
    return ([{"id": s.id, **(s.to_dict() or {})} for s in snaps[:limit]], truncated)


def _parse_time(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)) and value > 0:
        # Stored timestamps in this app are ISO strings; epochs appear in
        # a few operational docs. Values above this are milliseconds.
        seconds = value / 1000 if value > 10_000_000_000 else value
        try:
            return datetime.fromtimestamp(seconds, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _iso(value: Any) -> Optional[str]:
    parsed = _parse_time(value)
    return parsed.isoformat() if parsed else (str(value) if value else None)


def _in_scope(row: dict[str, Any], uni_id: Optional[str]) -> bool:
    return uni_id is None or row.get("uniId") == uni_id


def _counter(rows: list[dict[str, Any]], field: str, fallback: str = "Not set") -> list[dict[str, Any]]:
    counts = Counter(str(row.get(field) or fallback) for row in rows)
    return [
        {"label": label, "count": count}
        for label, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]


def _section_label(user: dict[str, Any]) -> str:
    degree = str(user.get("degree") or "").strip()
    semester = user.get("semester")
    section = str(user.get("sectionName") or "").strip()
    if degree and semester and section:
        return f"{degree}-{semester}{section}"
    return section or "Not set"


def _byok_status(doc: Optional[dict[str, Any]]) -> dict[str, Any]:
    if not doc:
        return {"connected": False, "primary": False, "fallback": False, "providers": []}
    fallback = doc.get("fallback") if isinstance(doc.get("fallback"), dict) else {}
    primary = bool(doc.get("ciphertext"))
    fallback_connected = bool(fallback.get("ciphertext"))
    providers = []
    if primary and doc.get("provider"):
        providers.append(str(doc["provider"]))
    if fallback_connected and fallback.get("provider"):
        providers.append(str(fallback["provider"]))
    return {
        "connected": primary or fallback_connected,
        "primary": primary,
        "fallback": fallback_connected,
        "providers": providers,
    }


def _load(
    db: Any,
    uni_id: Optional[str],
    collections: Optional[tuple[str, ...]] = None,
) -> dict[str, Any]:
    wanted = collections or tuple(CAPS)
    cache_key = (id(db), uni_id, wanted)
    cached = _LOAD_CACHE.get(cache_key)
    if cached and cached[0] > time.monotonic():
        return copy.deepcopy(cached[1])
    data: dict[str, Any] = {collection: [] for collection in CAPS}
    truncated: dict[str, bool] = {}
    for collection in wanted:
        rows, was_truncated = _rows(db, collection)
        truncated[collection] = was_truncated
        if collection in {"byokKeys", "pushSubscriptions", "jobRuns"}:
            # These may not carry uniId. They are filtered through users
            # below where a tenant filter is active; job runs are global.
            data[collection] = rows
        else:
            data[collection] = [row for row in rows if _in_scope(row, uni_id)]
    users_by_id = {row["id"]: row for row in data["users"]}
    if uni_id:
        data["byokKeys"] = [r for r in data["byokKeys"] if r["id"] in users_by_id]
        data["pushSubscriptions"] = [
            r for r in data["pushSubscriptions"] if r.get("uid") in users_by_id
        ]
    data["_truncated"] = truncated
    data["_usersById"] = users_by_id
    if len(_LOAD_CACHE) > 32:
        _LOAD_CACHE.clear()
    _LOAD_CACHE[cache_key] = (time.monotonic() + _LOAD_CACHE_TTL, copy.deepcopy(data))
    return data


def clear_load_cache() -> None:
    _LOAD_CACHE.clear()


def dashboard(db: Any, scope: dict[str, Any], uni_id: Optional[str]) -> dict[str, Any]:
    data = _load(db, uni_id, (
        "users", "vaultItems", "agentRuns", "deadlines", "groups", "posts",
        "rooms", "directThreads", "feedbackReports", "reports", "crClaims",
        "byokKeys", "pushSubscriptions", "notifications", "jobRuns",
    ))
    users = data["users"]
    vault = data["vaultItems"]
    runs = data["agentRuns"]
    now = datetime.now(timezone.utc)
    today = now.date()

    def recent(rows: list[dict[str, Any]], days: int, field: str = "createdAt") -> list[dict[str, Any]]:
        cutoff = now - timedelta(days=days)
        return [r for r in rows if (_parse_time(r.get(field)) or datetime.min.replace(tzinfo=timezone.utc)) >= cutoff]

    def active_users(days: int) -> int:
        cutoff = now - timedelta(days=days)
        return len({
            r.get("uid") for r in runs
            if r.get("uid") and (_parse_time(r.get("createdAt")) or datetime.min.replace(tzinfo=timezone.utc)) >= cutoff
        })

    trend = []
    for offset in range(13, -1, -1):
        day = today - timedelta(days=offset)
        trend.append({
            "date": day.isoformat(),
            "newUsers": sum(1 for u in users if (_parse_time(u.get("createdAt")) and _parse_time(u.get("createdAt")).date() == day)),
            "activity": sum(1 for r in runs if (_parse_time(r.get("createdAt")) and _parse_time(r.get("createdAt")).date() == day)),
            "uploads": sum(1 for v in vault if (_parse_time(v.get("createdAt")) and _parse_time(v.get("createdAt")).date() == day)),
        })

    byok = [_byok_status(row) for row in data["byokKeys"]]
    settings = get_settings()
    email_day = now.strftime("%Y-%m-%d")
    email_snap = db.collection(EMAIL_BUDGET_COLLECTION).document(email_day).get()
    email_used = int(((email_snap.to_dict() or {}).get("count") or 0)) if email_snap.exists else 0
    storage_bytes = sum(int(v.get("sizeBytes") or 0) for v in vault)
    pending_reports = [r for r in data["reports"] if r.get("status") in ("pending", "pending_university_admin")]
    pending_claims = [r for r in data["crClaims"] if r.get("status") == "pending"]
    new_feedback = [r for r in data["feedbackReports"] if (r.get("status") or "new") == "new"]
    jobs = sorted(data["jobRuns"], key=lambda r: str(r.get("startedAt") or ""), reverse=True)

    return {
        "scope": scope,
        "uniId": uni_id,
        "generatedAt": now.isoformat(),
        "summary": {
            "users": len(users),
            "onboardedUsers": sum(1 for u in users if u.get("onboarded")),
            "activeToday": active_users(1),
            "active7d": active_users(7),
            "active30d": active_users(30),
            "newUsers7d": len(recent(users, 7)),
            "vaultItems": len(vault),
            "sharedItems": sum(1 for v in vault if v.get("visibility") in ("section", "public", "university")),
            "storageBytes": storage_bytes,
            "deadlines": len(data["deadlines"]),
            "groups": len(data["groups"]),
            "posts": len(data["posts"]),
            "rooms": len(data["rooms"]),
            "messageThreads": len(data["directThreads"]),
            "agentRunsToday": len(recent(runs, 1)),
            "agentRuns7d": len(recent(runs, 7)),
            "pendingReports": len(pending_reports),
            "pendingCrClaims": len(pending_claims),
            "newFeedback": len(new_feedback),
            "byokConnected": sum(1 for item in byok if item["connected"]),
            "byokFallback": sum(1 for item in byok if item["fallback"]),
            "pushSubscriptions": len(data["pushSubscriptions"]),
            "notifications": len(data["notifications"]),
        },
        "breakdowns": {
            "usersByUniversity": _counter(users, "uniId"),
            "usersByDegree": _counter(users, "degree"),
            "usersBySemester": _counter(users, "semester"),
            "usersBySection": [
                {"label": label, "count": count}
                for label, count in sorted(Counter(_section_label(u) for u in users).items(), key=lambda x: (-x[1], x[0]))
            ],
            "usersByRole": _counter(users, "role", "student"),
            "vaultByVisibility": _counter(vault, "visibility", "private"),
            "vaultByCourse": _counter(vault, "courseCode", "Unsorted"),
            "vaultByStatus": _counter(vault, "status", "ready"),
            "activityByAgent": _counter(recent(runs, 7), "agent"),
            "activityByStatus": _counter(recent(runs, 7), "status", "completed"),
        },
        "trend14d": trend,
        "system": {
            "emailToday": email_used,
            "emailDailyLimit": settings.email_global_daily_limit,
            "emailRemaining": max(0, settings.email_global_daily_limit - email_used) if settings.email_global_daily_limit else None,
            "storageBytes": storage_bytes,
            "latestJobs": [
                {
                    "id": j["id"], "job": j.get("job") or j.get("name") or j["id"],
                    "status": j.get("status"), "startedAt": _iso(j.get("startedAt")),
                    "finishedAt": _iso(j.get("finishedAt") or j.get("completedAt")),
                    "processed": j.get("processedUsers"), "failed": j.get("failedUsers"), "skipped": j.get("skippedUsers"),
                    "failures": j.get("failures") or [],
                }
                for j in jobs[:8]
            ],
            "truncated": {k: v for k, v in data["_truncated"].items() if v},
            "scanCaps": CAPS,
        },
    }


def users(
    db: Any,
    uni_id: Optional[str],
    *,
    query: str = "",
    degree: str = "",
    semester: Optional[int] = None,
    section: str = "",
    role: str = "",
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    data = _load(db, uni_id, ("users", "vaultItems", "agentRuns", "byokKeys", "pushSubscriptions"))
    vault_counts = Counter(v.get("uid") for v in data["vaultItems"])
    shared_counts = Counter(
        v.get("uid") for v in data["vaultItems"] if v.get("visibility") in ("section", "public", "university")
    )
    last_activity: dict[str, datetime] = {}
    activity_counts: Counter = Counter()
    for run in data["agentRuns"]:
        uid = run.get("uid")
        if not uid:
            continue
        activity_counts[uid] += 1
        when = _parse_time(run.get("createdAt"))
        if when and when > last_activity.get(uid, datetime.min.replace(tzinfo=timezone.utc)):
            last_activity[uid] = when
    byok_by_uid = {row["id"]: _byok_status(row) for row in data["byokKeys"]}
    push_counts = Counter(r.get("uid") for r in data["pushSubscriptions"])
    cr_uids: set[str] = set()
    uni_ids = [uni_id] if uni_id else sorted({u.get("uniId") for u in data["users"] if u.get("uniId")})
    for current_uni in uni_ids:
        for snap in db.collection("universities").document(current_uni).collection("sections").limit(2000).stream():
            cr_uid = (snap.to_dict() or {}).get("crUid")
            if cr_uid:
                cr_uids.add(cr_uid)

    rows = []
    for user in data["users"]:
        row = {
            "uid": user["id"],
            "name": user.get("name") or "No name yet",
            "email": user.get("email") or "",
            "uniId": user.get("uniId"),
            "degree": user.get("degree") or "",
            "semester": user.get("semester"),
            "section": _section_label(user),
            "sectionName": user.get("sectionName") or "",
            "role": user.get("role") or "student",
            "isCr": user["id"] in cr_uids,
            "onboarded": bool(user.get("onboarded")),
            "joinedAt": _iso(user.get("createdAt")),
            "lastActivityAt": last_activity[user["id"]].isoformat() if user["id"] in last_activity else None,
            "activityCount": activity_counts[user["id"]],
            "vaultCount": vault_counts[user["id"]],
            "sharedCount": shared_counts[user["id"]],
            "byok": byok_by_uid.get(user["id"], _byok_status(None)),
            "pushCount": push_counts[user["id"]],
            "sharingRestricted": bool(user.get("sharingRestricted")),
            "courses": user.get("courses") or [],
        }
        haystack = " ".join(str(row[k]) for k in ("name", "email", "uid", "degree", "section", "role")).lower()
        if query and query.lower() not in haystack:
            continue
        if degree and row["degree"].lower() != degree.lower():
            continue
        if semester is not None and row["semester"] != semester:
            continue
        if section and section.lower() not in row["section"].lower():
            continue
        if role and row["role"] != role:
            continue
        rows.append(row)
    rows.sort(key=lambda r: (r["lastActivityAt"] or r["joinedAt"] or ""), reverse=True)
    all_users = data["users"]
    return {
        "users": rows[offset:offset + limit],
        "total": len(rows),
        "limit": limit,
        "offset": offset,
        "facets": {
            "degrees": _counter(all_users, "degree"),
            "semesters": _counter(all_users, "semester"),
            "sections": [
                {"label": label, "count": count}
                for label, count in sorted(Counter(_section_label(u) for u in all_users).items())
            ],
            "roles": _counter(all_users, "role", "student"),
        },
        "truncated": {k: v for k, v in data["_truncated"].items() if v},
    }


def activity(
    db: Any,
    uni_id: Optional[str],
    *,
    kind: str = "all",
    uid: str = "",
    query: str = "",
    days: int = 30,
    limit: int = 100,
) -> dict[str, Any]:
    data = _load(db, uni_id, ("users", "agentRuns", "adminAuditLog", "feedbackReports"))
    users_by_id = data["_usersById"]
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    rows: list[dict[str, Any]] = []

    def add(row: dict[str, Any]) -> None:
        when = _parse_time(row.get("createdAt"))
        if when and when < cutoff:
            return
        if uid and row.get("uid") != uid and row.get("actorUid") != uid:
            return
        haystack = " ".join(str(row.get(k) or "") for k in ("title", "summary", "actorName", "type", "status")).lower()
        if query and query.lower() not in haystack:
            return
        rows.append(row)

    if kind in ("all", "agent"):
        for run in data["agentRuns"]:
            actor = users_by_id.get(run.get("uid") or "", {})
            add({
                "id": run["id"], "kind": "agent", "uid": run.get("uid"),
                "actorName": actor.get("name") or run.get("uid") or "System",
                "type": run.get("agent") or "Agent activity",
                "title": run.get("outputSummary") or run.get("inputSummary") or "Agent activity",
                "summary": run.get("inputSummary") or "",
                "status": run.get("status") or "completed",
                "trigger": run.get("trigger"),
                "llmSource": run.get("llmSource"),
                "createdAt": _iso(run.get("createdAt")),
            })
    if kind in ("all", "admin"):
        for entry in data["adminAuditLog"]:
            actor = users_by_id.get(entry.get("actorUid") or "", {})
            add({
                "id": entry["id"], "kind": "admin", "uid": entry.get("actorUid"),
                "actorUid": entry.get("actorUid"),
                "actorName": actor.get("name") or entry.get("actorUid") or "Admin",
                "type": entry.get("action") or "Admin action",
                "title": f"{entry.get('action') or 'Admin action'} {entry.get('targetType') or ''} {entry.get('targetId') or ''}".strip(),
                "summary": "",
                "status": "recorded",
                "createdAt": _iso(entry.get("createdAt")),
            })
    if kind in ("all", "feedback"):
        for item in data["feedbackReports"]:
            add({
                "id": item["id"], "kind": "feedback", "uid": item.get("uid"),
                "actorName": item.get("name") or item.get("email") or "Student",
                "type": item.get("type") or "feedback",
                "title": item.get("message") or "Feedback",
                "summary": item.get("page") or "",
                "status": item.get("status") or "new",
                "createdAt": _iso(item.get("createdAt")),
            })
    rows.sort(key=lambda r: r.get("createdAt") or "", reverse=True)
    return {"activity": rows[:limit], "total": len(rows), "days": days}


def content(db: Any, uni_id: Optional[str]) -> dict[str, Any]:
    data = _load(db, uni_id, ("users", "vaultItems", "deadlines", "groups", "posts", "rooms", "directThreads", "notifications"))
    users_by_id = data["_usersById"]

    def recent(rows: list[dict[str, Any]], fields: tuple[str, ...], limit: int = 12) -> list[dict[str, Any]]:
        ordered = sorted(rows, key=lambda r: str(r.get("createdAt") or ""), reverse=True)
        out = []
        for row in ordered[:limit]:
            item = {field: row.get(field) for field in fields}
            item["id"] = row["id"]
            item["createdAt"] = _iso(row.get("createdAt"))
            owner = users_by_id.get(row.get("uid") or row.get("ownerUid") or row.get("createdBy") or "", {})
            item["ownerName"] = owner.get("name")
            out.append(item)
        return out

    return {
        "counts": {
            "vaultItems": len(data["vaultItems"]),
            "deadlines": len(data["deadlines"]),
            "groups": len(data["groups"]),
            "posts": len(data["posts"]),
            "rooms": len(data["rooms"]),
            "messageThreads": len(data["directThreads"]),
            "notifications": len(data["notifications"]),
        },
        "vaultByVisibility": _counter(data["vaultItems"], "visibility", "private"),
        "vaultByCourse": _counter(data["vaultItems"], "courseCode", "Unsorted"),
        "recentVault": recent(data["vaultItems"], ("title", "courseCode", "visibility", "status", "sizeBytes", "uid")),
        "recentDeadlines": recent(data["deadlines"], ("title", "courseCode", "dueAt", "status", "audienceType")),
        "recentGroups": recent(data["groups"], ("name", "title", "memberCount", "archived")),
        "recentPosts": recent(data["posts"], ("title", "body", "text", "uid")),
        "recentRooms": recent(data["rooms"], ("name", "title", "topic", "archived", "memberCount")),
        "truncated": {k: v for k, v in data["_truncated"].items() if v},
    }
