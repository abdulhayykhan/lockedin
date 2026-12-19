"""First-day activation and study-coverage helpers built on real vault data.

Everything here is tenant-scoped through the caller's profile: an item only
counts when it is the student's own, shared with one of their sections, or
shared with their whole university, exactly like study retrieval.
"""

import copy
import time
from typing import Any, Optional

from google.cloud.firestore_v1.base_query import FieldFilter

from app.services.vault_store import VAULT, load_user_courses

MAX_ACCESSIBLE_ITEMS = 500
SHARED_VISIBILITIES = ("section", "university", "public")
_ACCESSIBLE_CACHE: dict[tuple, tuple[float, list[dict[str, Any]]]] = {}
_ACCESSIBLE_TTL = 60.0
_ACTIVATION_CACHE: dict[tuple, tuple[float, dict[str, Any]]] = {}
_ACTIVATION_TTL = 120.0


def accessible_vault_items(
    db: Any, *, uid: str, profile: dict[str, Any], limit: int = MAX_ACCESSIBLE_ITEMS
) -> list[dict[str, Any]]:
    """Vault items the student may actually see, newest data as stored."""
    uni_id = profile["uniId"]
    cache_key = (id(db), uid, uni_id, tuple(sorted(profile.get("sectionIds") or [])), limit)
    cached = _ACCESSIBLE_CACHE.get(cache_key)
    if cached and cached[0] > time.monotonic():
        return copy.deepcopy(cached[1])
    from app.agents.section_sync import reconciled_section_ids

    member_sections = set(reconciled_section_ids(db, profile, uid))
    items: list[dict[str, Any]] = []
    # Query own items and shared items separately so other students'
    # private files never spend Firestore reads on dashboard/coverage.
    snap_by_id: dict[str, Any] = {}
    for query in (
        db.collection(VAULT)
        .where(filter=FieldFilter("uniId", "==", uni_id))
        .where(filter=FieldFilter("uid", "==", uid)),
        db.collection(VAULT)
        .where(filter=FieldFilter("uniId", "==", uni_id))
        .where(filter=FieldFilter("visibility", "in", list(SHARED_VISIBILITIES))),
    ):
        for snap in query.limit(limit).stream():
            snap_by_id[snap.id] = snap
    snaps = list(snap_by_id.values())[:limit]
    for snap in snaps:
        data = snap.to_dict() or {}
        visibility = data.get("visibility", "private")
        is_owner = data.get("uid") == uid
        from app.services.sharing import can_access_section_item

        is_section_shared = can_access_section_item(data, member_section_ids=member_sections)
        is_university_shared = visibility in ("university", "public")
        if is_owner or is_section_shared or is_university_shared:
            items.append({"id": snap.id, **data})
    if len(_ACCESSIBLE_CACHE) > 128:
        _ACCESSIBLE_CACHE.clear()
    _ACCESSIBLE_CACHE[cache_key] = (time.monotonic() + _ACCESSIBLE_TTL, copy.deepcopy(items))
    return items


def _contributor_profile(db: Any, uid: str, cache: dict[str, Optional[dict[str, Any]]]) -> Optional[dict[str, Any]]:
    if uid not in cache:
        snap = db.collection("users").document(uid).get()
        cache[uid] = (snap.to_dict() or {}) if snap.exists else None
    return cache[uid]


def contributor_name_for(
    db: Any,
    item: dict[str, Any],
    *,
    viewer_uid: str,
    cache: Optional[dict[str, Optional[dict[str, Any]]]] = None,
) -> Optional[str]:
    """Uploader name, only where sharing and profile privacy allow it.

    The owner always sees their own name. Classmates only see it on items
    shared beyond Private, and never when the contributor set their profile
    visibility to private. A private item belonging to someone else (which
    should never reach this code) gets no name at all.
    """
    owner_uid = item.get("uid") or item.get("contributorUid")
    if not owner_uid:
        return None
    is_owner = owner_uid == viewer_uid
    visibility = item.get("visibility", "private")
    if not is_owner and visibility not in SHARED_VISIBILITIES:
        return None
    profile = _contributor_profile(db, owner_uid, cache if cache is not None else {})
    if not profile:
        return None
    if not is_owner and (profile.get("privacy") or {}).get("profileVisibility") == "private":
        return None
    name = str(profile.get("name") or "").strip()
    return name or None


def with_contributor_names(
    db: Any, items: list[dict[str, Any]], *, viewer_uid: str
) -> list[dict[str, Any]]:
    """Copy items, adding ``contributorName`` only where privacy allows."""
    cache: dict[str, Optional[dict[str, Any]]] = {}
    out = []
    for item in items:
        enriched = dict(item)
        name = contributor_name_for(db, enriched, viewer_uid=viewer_uid, cache=cache)
        if name:
            enriched["contributorName"] = name
        else:
            enriched.pop("contributorName", None)
        out.append(enriched)
    return out


def study_coverage(db: Any, *, uid: str, profile: dict[str, Any]) -> dict[str, Any]:
    """Per-course counts of material the tutor and quiz can actually use."""
    courses = load_user_courses(db, profile)
    items = accessible_vault_items(db, uid=uid, profile=profile)
    by_course: dict[str, dict[str, Any]] = {
        course["id"]: {
            "courseId": course["id"],
            "code": course["code"],
            "title": course["title"],
            "totalItems": 0,
            "ownItems": 0,
            "sharedItems": 0,
            "weeks": set(),
            "categories": set(),
        }
        for course in courses
    }
    unsorted = 0
    for item in items:
        bucket = by_course.get(item.get("courseId") or "")
        if bucket is None:
            if item.get("uid") == uid and not item.get("courseId"):
                unsorted += 1
            continue
        bucket["totalItems"] += 1
        if item.get("uid") == uid:
            bucket["ownItems"] += 1
        else:
            bucket["sharedItems"] += 1
        if isinstance(item.get("week"), int):
            bucket["weeks"].add(item["week"])
        if item.get("category"):
            bucket["categories"].add(item["category"])

    course_rows = []
    for course in courses:
        bucket = by_course[course["id"]]
        course_rows.append(
            {
                "courseId": bucket["courseId"],
                "code": bucket["code"],
                "title": bucket["title"],
                "totalItems": bucket["totalItems"],
                "ownItems": bucket["ownItems"],
                "sharedItems": bucket["sharedItems"],
                "weeksCovered": sorted(bucket["weeks"]),
                "categories": sorted(bucket["categories"]),
                "hasMaterial": bucket["totalItems"] > 0,
            }
        )
    return {
        "courses": course_rows,
        "totalAccessibleItems": sum(row["totalItems"] for row in course_rows),
        "unsortedOwnItems": unsorted,
        "coursesWithMaterial": sum(1 for row in course_rows if row["hasMaterial"]),
        "totalCourses": len(course_rows),
    }


def activation_checklist(
    db: Any,
    *,
    uid: str,
    profile: dict[str, Any],
    deadlines: list[dict[str, Any]],
) -> dict[str, Any]:
    """First-day next-best-action steps, done-ness from real stored data."""
    items = accessible_vault_items(db, uid=uid, profile=profile)
    own_items = [item for item in items if item.get("uid") == uid]
    # Section material is everything shared with the student's section or
    # university that they can see, including files they shared themselves.
    # Counting only classmates' files told the section's main contributor
    # "Nothing shared yet" while their own shared files filled the section.
    shared_items = [
        item for item in items if item.get("visibility") in SHARED_VISIBILITIES
    ]
    classmate_shared = [item for item in shared_items if item.get("uid") != uid]
    own_shared = [item for item in shared_items if item.get("uid") == uid]
    if classmate_shared and own_shared:
        section_detail = (
            f"{len(shared_items)} shared item(s) are ready to study from, "
            f"including {len(own_shared)} you shared with your section."
        )
    elif own_shared:
        section_detail = (
            f"{len(own_shared)} item(s) you shared are ready for your section "
            "to study from."
        )
    elif classmate_shared:
        section_detail = (
            f"{len(classmate_shared)} shared item(s) from classmates are ready "
            "to study from."
        )
    else:
        section_detail = (
            "Nothing shared yet. Add the first file and your section can build on it."
        )

    asked_tutor = False
    for agent_name in ("Study Tutor", "Quiz Generator"):
        query = (
            db.collection("agentRuns")
            .where(filter=FieldFilter("uid", "==", uid))
            .where(filter=FieldFilter("agent", "==", agent_name))
            .limit(20)
        )
        if any((snap.to_dict() or {}).get("status", "completed") == "completed" for snap in query.stream()):
            asked_tutor = True
            break
    byok_snap = db.collection("byokKeys").document(uid).get()
    byok_doc = (byok_snap.to_dict() or {}) if byok_snap.exists else {}
    api_key_connected = bool(byok_doc.get("ciphertext"))
    api_key_provider = str(byok_doc.get("provider") or "").strip()

    steps = [
        {
            "id": "section-material",
            "label": "Check your section material",
            "detail": section_detail,
            "done": bool(shared_items),
            "href": "/section",
            "actionLabel": "Open section material",
        },
        {
            "id": "add-material",
            "label": "Add your first lecture file / notes",
            "detail": (
                f"You have added {len(own_items)} item(s). Add more before each quiz."
                if own_items
                else "Upload a lecture, slides or notes. lockedin files it and makes a summary and flashcards."
            ),
            "done": bool(own_items),
            "href": "/vault",
            "actionLabel": "Add material",
        },
        {
            "id": "ask-tutor",
            "label": "Ask the tutor or make a quiz",
            "detail": (
                "You have studied with your material. Keep going before the next deadline."
                if asked_tutor
                else "Answers and quizzes use your own and your section's material, with sources."
            ),
            "done": asked_tutor,
            "href": "/study",
            "actionLabel": "Ask the tutor",
        },
        {
            "id": "add-api-key",
            "label": "Add your API key",
            "detail": (
                f"Your {api_key_provider} key is connected. Your AI actions use it first."
                if api_key_connected and api_key_provider
                else "Your API key is connected. Your AI actions use it first."
                if api_key_connected
                else "Connect your own Gemini, Groq, OpenAI or OpenRouter key so your AI actions use your quota first."
            ),
            "done": api_key_connected,
            "href": "/profile#ai-assistant",
            "actionLabel": "Manage API key" if api_key_connected else "Add API key",
        },
    ]
    completed = sum(1 for step in steps if step["done"])
    # Section material cannot be completed by the student alone when nobody
    # has shared yet, so the next action is adding material in that case.
    next_step = next(
        (step for step in steps if not step["done"] and step["id"] != "section-material"),
        None,
    )
    if next_step is None and completed < len(steps):
        next_step = next((step for step in steps if not step["done"]), None)
    return {
        "steps": steps,
        "completedCount": completed,
        "totalCount": len(steps),
        "nextStepId": next_step["id"] if next_step else None,
        "counts": {
            "ownItems": len(own_items),
            "sharedItems": len(shared_items),
            "deadlines": len(deadlines),
            "apiKeyConnected": api_key_connected,
        },
        "emailDeadlineReminders": profile.get("emailDeadlineReminders") is True,
    }
