"""Curated Finals Prep pack for DUET BSAI semester 5.

The pack is prepared once (topics, order, assessment questions) and served
identically to every eligible student. No agent or LLM runs per account, so
opening Finals Prep never spends AI quota. Progress and quiz attempts are
per student. New topics can be appended by an admin to the stored pack
document without a code change; the bundled seed JSON is the starting point
and the fallback before the pack is seeded.
"""

import copy
import json
import re
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from app.services.document_store import FieldFilter

from app.agents.runs import utc_now

PACK_ID = "duet-bsai-5-finals"
PACK_UNI_ID = "dawood-uet"
PACK_DEGREE = "BSAI"
PACK_SEMESTER = 5
# Finals run through 9 January 2027 (Asia/Karachi). Until then, the
# automatic dashboard sections and scheduled planner/reminder work are
# temporarily hidden/paused for these students. Nothing is removed:
# the sections, code, plans, deadlines, and notifications all stay in
# place and return on their own after this date, or sooner if the
# student moves to a new semester.
AUTOMATIC_PAUSE_END = date(2027, 1, 9)
_KARACHI = ZoneInfo("Asia/Karachi")
_SEED_PATH = Path(__file__).resolve().parent.parent / "data" / "finals_prep_bsai5.json"
_seed_cache: Optional[dict[str, Any]] = None
_pack_cache: dict[int, tuple[float, dict[str, Any]]] = {}
_PACK_CACHE_TTL = 600.0
_material_cache: dict[int, tuple[float, list[tuple[str, dict[str, Any]]]]] = {}
_MATERIAL_TTL = 120.0

# These files stay in the course material list but are never linked under a
# topic: a whole lab manual and a project report do not belong to one topic.
TOPIC_MATERIAL_EXCLUDED_TITLES = {
    "machine learning practical lab manual",
    "complex computing problem - multi-model ensemble",
}


def eligible(profile: Optional[dict[str, Any]]) -> bool:
    """Only onboarded DUET BSAI semester 5 students get Finals Prep."""
    if not profile or not profile.get("onboarded"):
        return False
    degree = re.sub(r"[^A-Z]", "", str(profile.get("degree") or "").upper())
    try:
        semester = int(profile.get("semester") or 0)
    except (TypeError, ValueError):
        semester = 0
    return (
        profile.get("uniId") == PACK_UNI_ID
        and degree == PACK_DEGREE
        and semester == PACK_SEMESTER
    )


def automatic_sections_paused(
    profile: Optional[dict[str, Any]], *, now: Optional[datetime] = None
) -> bool:
    """True while automatic sections/work pause for Finals Prep students.

    Applies only to the same DUET BSAI semester 5 cohort, through
    9 January 2027 in Asia/Karachi. A semester change ends the pause
    immediately because ``eligible`` no longer matches.
    """
    if not eligible(profile):
        return False
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return current.astimezone(_KARACHI).date() <= AUTOMATIC_PAUSE_END


def require_eligible(profile: Optional[dict[str, Any]]) -> None:
    if not eligible(profile):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Finals Prep is not available for your account.",
        )


def seed_pack() -> dict[str, Any]:
    global _seed_cache
    if _seed_cache is None:
        _seed_cache = json.loads(_SEED_PATH.read_text(encoding="utf-8"))
    return json.loads(json.dumps(_seed_cache))


def load_pack(db: Any) -> dict[str, Any]:
    """Stored pack if seeded (admin appends live there), else the seed.

    Curated seed courses always win over the stored copy, so a confirmed
    topic list, material link, what-to-cover or assessment update in the
    seed takes effect without rewriting the live pack. Admin-appended
    topics are not in the seed, so they are kept after the curated topics
    with their own bullets.
    """
    cached = _pack_cache.get(id(db))
    if cached and cached[0] > time.monotonic():
        return copy.deepcopy(cached[1])
    try:
        snap = db.collection("finalsPrepPacks").document(PACK_ID).get()
    except Exception:  # noqa: BLE001 - seed fallback keeps the page working
        snap = None
    if snap is not None and snap.exists:
        data = snap.to_dict() or {}
        if data.get("courses"):
            seed = seed_pack()
            data["subtitle"] = seed.get("subtitle", data.get("subtitle", ""))
            # Curated seed courses win (topics, note, provisional flag and
            # assessment), so a confirmed topic list update reaches the
            # live pack. Admin-appended topics, whose ids are not in the
            # seed, are kept after the curated topics.
            stored_courses = {c.get("code"): c for c in data.get("courses", [])}
            merged = []
            for seed_course in seed.get("courses", []):
                stored = stored_courses.pop(seed_course.get("code"), {})
                seed_ids = {t.get("id") for t in seed_course.get("topics", [])}
                appended = [
                    t for t in stored.get("topics", []) if t.get("id") not in seed_ids
                ]
                course = copy.deepcopy(seed_course)
                course["topics"] = copy.deepcopy(seed_course.get("topics", [])) + appended
                merged.append(course)
            merged.extend(stored_courses.values())
            data["courses"] = merged
            data["version"] = seed.get("version", data.get("version"))
            _pack_cache[id(db)] = (time.monotonic() + _PACK_CACHE_TTL, copy.deepcopy(data))
            return data
    pack = seed_pack()
    _pack_cache[id(db)] = (time.monotonic() + _PACK_CACHE_TTL, copy.deepcopy(pack))
    return pack


def ensure_pack_seeded(db: Any) -> dict[str, Any]:
    """Write the seed pack to Supabase Postgres once. Idempotent.

    An existing pack is never overwritten, so topics an admin appended
    later survive re-seeding.
    """
    _pack_cache.pop(id(db), None)
    ref = db.collection("finalsPrepPacks").document(PACK_ID)
    snap = ref.get()
    if snap.exists and (snap.to_dict() or {}).get("courses"):
        return {"seeded": False, "packId": PACK_ID}
    pack = seed_pack()
    pack["seededAt"] = utc_now()
    ref.set(pack)
    return {"seeded": True, "packId": PACK_ID}


def append_topic(db: Any, *, course_code: str, title: str, detail: str = "") -> dict[str, Any]:
    """Append one topic to a course in the live pack (admin action)."""
    ensure_pack_seeded(db)
    ref = db.collection("finalsPrepPacks").document(PACK_ID)
    pack = (ref.get().to_dict() or {})
    for course in pack.get("courses", []):
        if course.get("code") == course_code:
            topics = course.setdefault("topics", [])
            topic = {
                "id": f"{course_code.lower()}-t{len(topics) + 1:02d}-{re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')[:40]}",
                "title": title,
                "detail": [detail] if detail else [],
                "order": len(topics) + 1,
                "materialTitles": [],
                "appended": True,
            }
            if any(t.get("id") == topic["id"] for t in topics):
                raise HTTPException(status_code=409, detail="That topic is already in the pack.")
            topics.append(topic)
            pack["updatedAt"] = utc_now()
            ref.set(pack)
            _pack_cache.pop(id(db), None)
            return topic
    raise HTTPException(status_code=404, detail="Course not found in the Finals Prep pack.")


def _progress_ref(db: Any, uid: str):
    return db.collection("finalsPrepProgress").document(uid)


def load_progress(db: Any, uid: str) -> dict[str, Any]:
    snap = _progress_ref(db, uid).get()
    data = (snap.to_dict() or {}) if snap.exists else {}
    return {
        "doneTopicIds": list(data.get("doneTopicIds") or []),
        "quizAttempts": dict(data.get("quizAttempts") or {}),
    }


def set_topic_done(db: Any, uid: str, topic_id: str, done: bool) -> dict[str, Any]:
    progress = load_progress(db, uid)
    done_ids = set(progress["doneTopicIds"])
    if done:
        done_ids.add(topic_id)
    else:
        done_ids.discard(topic_id)
    progress["doneTopicIds"] = sorted(done_ids)
    _progress_ref(db, uid).set({**progress, "uid": uid, "updatedAt": utc_now()})
    return progress


def record_quiz_attempt(db: Any, uid: str, course_code: str, result: dict[str, Any]) -> None:
    progress = load_progress(db, uid)
    previous = progress["quizAttempts"].get(course_code) or {}
    # A best score is only comparable within the same assessment size.
    # When the curated assessment grows, start its best score again
    # instead of presenting an old score as if it were out of the new total.
    previous_best = (
        int(previous.get("bestScore") or 0)
        if int(previous.get("total") or 0) == int(result["total"])
        else 0
    )
    progress["quizAttempts"][course_code] = {
        **result,
        "attempts": int(previous.get("attempts") or 0) + 1,
        "bestScore": max(previous_best, int(result["score"])),
        "attemptedAt": utc_now(),
    }
    _progress_ref(db, uid).set({**progress, "uid": uid, "updatedAt": utc_now()})


def _material_key(title: Any) -> str:
    return re.sub(r"\s+", " ", str(title or "")).strip().lower()


def course_material(
    db: Any,
    *,
    uid: str,
    course_codes: set[str],
    profile: Optional[dict[str, Any]] = None,
) -> dict[str, list[dict[str, Any]]]:
    """Shared vault material for the pack courses, grouped by course code.

    Only material the owner already shared (section or university) is
    listed. Private items never appear, including the viewer's own.
    Explicit own-section items list only
    for exact section members; all-sections and legacy pack items list
    for eligible students across sections. Private items of other
    students never appear. Per-topic links come only from the curated materialTitles in
    the seed pack, matched by exact title. There is no keyword matching,
    so an unrelated file can never appear under a topic.
    """
    grouped: dict[str, list[dict[str, Any]]] = {code: [] for code in course_codes}
    member_section_ids: list[str] = []
    from app.services.safety import blocked_uids

    blocked = blocked_uids(db, uid)
    if profile:
        from app.agents.section_sync import reconciled_section_ids

        member_section_ids = reconciled_section_ids(db, profile, uid)
    cached = _material_cache.get(id(db))
    if cached and cached[0] > time.monotonic():
        raw_items = copy.deepcopy(cached[1])
    else:
        try:
            snaps = list(
                db.collection("vaultItems")
                .where(filter=FieldFilter("uniId", "==", PACK_UNI_ID))
                .where(filter=FieldFilter("visibility", "in", ["section", "university", "public"]))
                .limit(500)
                .stream()
            )
        except Exception:  # noqa: BLE001 - material is an extra, never fatal
            return grouped
        raw_items = [(snap.id, snap.to_dict() or {}) for snap in snaps]
        _material_cache[id(db)] = (time.monotonic() + _MATERIAL_TTL, copy.deepcopy(raw_items))
    for snap_id, data in raw_items:
        code = str(data.get("courseCode") or "")
        if code not in grouped:
            course_id = str(data.get("courseId") or "")
            code = next((c for c in course_codes if course_id.endswith(c)), "")
        if not code:
            continue
        visibility = data.get("visibility", "private")
        if visibility not in ("section", "university", "public"):
            continue
        if data.get("uid") != uid and visibility == "section":
            from app.services.sharing import can_access_finals_material

            if not can_access_finals_material(data, member_section_ids=member_section_ids):
                continue
        if data.get("mergedInto"):
            continue
        if data.get("uid") != uid and data.get("uid") in blocked:
            continue
        grouped[code].append(
            {
                "id": snap_id,
                "title": data.get("title") or data.get("fileName") or "Untitled material",
                "fileName": data.get("fileName") or "",
                "kind": data.get("kind") or "file",
                "visibility": visibility,
                "sectionScope": data.get("sectionScope"),
                "sharedByYou": data.get("uid") == uid,
            }
        )
    for items in grouped.values():
        items.sort(key=lambda i: str(i["title"]).lower())
    return grouped


def _exam_at(course: dict[str, Any]) -> Optional[datetime]:
    raw = course.get("examAt")
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(str(raw))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_KARACHI)
    return parsed.astimezone(_KARACHI)


def _ordered_courses(pack: dict[str, Any]) -> list[dict[str, Any]]:
    """Courses in official paper order; undated courses keep their place last."""
    dated = [c for c in pack.get("courses", []) if _exam_at(c) is not None]
    undated = [c for c in pack.get("courses", []) if _exam_at(c) is None]
    return sorted(dated, key=lambda c: _exam_at(c)) + undated


def _paper_fields(course: dict[str, Any], today: date) -> dict[str, Any]:
    """Paper state for one course, by Asia/Karachi calendar day.

    The datesheet gives a start time and onwards, with no end time, so a
    paper counts as done only from the next Karachi day. On the paper day
    itself it stays the next paper all day.
    """
    exam = _exam_at(course)
    if exam is None:
        return {"examAt": None, "daysUntil": None, "paperDone": False}
    days = (exam.date() - today).days
    return {
        "examAt": exam.isoformat(),
        "daysUntil": days,
        "paperDone": days < 0,
    }


def _karachi_today(now: Optional[datetime]) -> date:
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return current.astimezone(_KARACHI).date()


def _next_paper(courses: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """First course whose paper day has not passed, in paper order."""
    for course in courses:
        if course.get("examAt") and not course.get("paperDone"):
            return {
                "courseCode": course["code"],
                "courseTitle": course["title"],
                "examAt": course["examAt"],
                "daysUntil": course["daysUntil"],
                "topicCount": course["topicCount"],
                "doneCount": course["doneCount"],
                "remainingTopics": course["topicCount"] - course["doneCount"],
            }
    return None


def _next_topic(courses: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """First incomplete topic of the nearest upcoming paper.

    Courses whose paper day has passed are skipped, so focus moves to the
    next paper on its own. If that course is fully ticked, the following
    upcoming course supplies the next topic.
    """
    for course in courses:
        if course.get("paperDone"):
            continue
        for topic in course.get("topics", []):
            if not topic.get("done"):
                return {
                    "courseCode": course["code"],
                    "courseTitle": course["title"],
                    "topicId": topic["id"],
                    "topicTitle": topic["title"],
                }
    return None


def pack_view(db: Any, *, uid: str, profile: dict[str, Any], now: Optional[datetime] = None) -> dict[str, Any]:
    """Full Finals Prep payload for one eligible student."""
    require_eligible(profile)
    pack = load_pack(db)
    progress = load_progress(db, uid)
    done_ids = set(progress["doneTopicIds"])
    codes = {c["code"] for c in pack.get("courses", [])}
    material = course_material(db, uid=uid, course_codes=codes, profile=profile)

    today = _karachi_today(now)
    courses = []
    total_topics = 0
    total_done = 0
    for course in _ordered_courses(pack):
        items = material.get(course["code"], [])
        topics = []
        done_count = 0
        by_title = {_material_key(item["title"]): item["id"] for item in items}
        for topic in sorted(course.get("topics", []), key=lambda t: t.get("order", 0)):
            done = topic["id"] in done_ids
            done_count += int(done)
            material_ids = [
                by_title[key]
                for title in topic.get("materialTitles", [])
                if (key := _material_key(title)) in by_title
                and key not in TOPIC_MATERIAL_EXCLUDED_TITLES
            ]
            topics.append(
                {
                    **{k: v for k, v in topic.items() if k != "materialTitles"},
                    "done": done,
                    "materialIds": material_ids,
                }
            )
        questions = [
            {
                "id": q["id"],
                "question": q["question"],
                "options": q["options"],
                "topic": q.get("topic", ""),
            }
            for q in course.get("questions", [])
        ]
        attempt = progress["quizAttempts"].get(course["code"])
        courses.append(
            {
                "code": course["code"],
                "title": course["title"],
                "note": course.get("note", ""),
                "provisional": bool(course.get("provisional")),
                "topics": topics,
                "topicCount": len(topics),
                "doneCount": done_count,
                "material": items,
                "questions": questions,
                "quizAttempt": attempt,
                **_paper_fields(course, today),
            }
        )
        total_topics += len(topics)
        total_done += done_count

    next_paper = _next_paper(courses)
    next_topic = _next_topic(courses)
    return {
        "eligible": True,
        "packId": PACK_ID,
        "title": pack.get("title", "Finals Prep"),
        "subtitle": pack.get("subtitle", ""),
        "courses": courses,
        "totalTopics": total_topics,
        "doneTopics": total_done,
        "nextTopic": next_topic,
        "nextPaper": next_paper,
        "finalsComplete": next_paper is None and bool(courses),
    }


def summary(db: Any, *, uid: str, profile: Optional[dict[str, Any]], now: Optional[datetime] = None) -> dict[str, Any]:
    """Dashboard card payload. Ineligible students simply get eligible false."""
    if not eligible(profile):
        return {"eligible": False}
    # Dashboard summary needs progress only. Building the full pack view
    # here scanned every shared vault item on each dashboard load.
    pack = load_pack(db)
    progress = load_progress(db, uid)
    done_ids = set(progress["doneTopicIds"])
    today = _karachi_today(now)
    courses = []
    total_topics = 0
    done_topics = 0
    view_courses = []
    for course in _ordered_courses(pack):
        topics = sorted(course.get("topics", []), key=lambda t: t.get("order", 0))
        done_count = sum(1 for topic in topics if topic["id"] in done_ids)
        total_topics += len(topics)
        done_topics += done_count
        entry = {
            "code": course["code"],
            "title": course["title"],
            "topicCount": len(topics),
            "doneCount": done_count,
            **_paper_fields(course, today),
        }
        courses.append(entry)
        view_courses.append({
            **entry,
            "topics": [
                {"id": t["id"], "title": t["title"], "done": t["id"] in done_ids}
                for t in topics
            ],
        })
    next_paper = _next_paper(courses)
    return {
        "eligible": True,
        "title": pack.get("title", "Finals Prep"),
        "totalTopics": total_topics,
        "doneTopics": done_topics,
        "nextTopic": _next_topic(view_courses),
        "nextPaper": next_paper,
        "finalsComplete": next_paper is None and bool(courses),
        "courses": courses,
    }


def score_quiz(db: Any, *, uid: str, profile: dict[str, Any], course_code: str, answers: list) -> dict[str, Any]:
    require_eligible(profile)
    pack = load_pack(db)
    course = next((c for c in pack.get("courses", []) if c.get("code") == course_code), None)
    if course is None:
        raise HTTPException(status_code=404, detail="Course not found in the Finals Prep pack.")
    questions = course.get("questions", [])
    results = []
    score = 0
    for index, question in enumerate(questions):
        chosen = answers[index] if index < len(answers) else None
        correct = chosen == question.get("answerIndex")
        score += int(correct)
        results.append(
            {
                "id": question["id"],
                "correct": correct,
                "chosenIndex": chosen,
                "answerIndex": question.get("answerIndex"),
                "explanation": question.get("explanation", ""),
            }
        )
    result = {"score": score, "total": len(questions), "results": results}
    record_quiz_attempt(
        db, uid, course_code, {"score": score, "total": len(questions)}
    )
    return result
