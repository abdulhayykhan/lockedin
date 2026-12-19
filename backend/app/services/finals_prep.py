"""Curated Finals Prep pack for DUET BSAI semester 5.

The pack is prepared once (topics, order, assessment questions) and served
identically to every eligible student. No agent or LLM runs per account, so
opening Finals Prep never spends AI quota. Progress and quiz attempts are
per student. New topics can be appended by an admin to the Firestore pack
document without a code change; the bundled seed JSON is the starting point
and the fallback before the pack is seeded.
"""

import json
import re
from pathlib import Path
from typing import Any, Optional

from fastapi import HTTPException, status
from google.cloud.firestore_v1.base_query import FieldFilter

from app.agents.runs import utc_now

PACK_ID = "duet-bsai-5-finals"
PACK_UNI_ID = "dawood-uet"
PACK_DEGREE = "BSAI"
PACK_SEMESTER = 5
_SEED_PATH = Path(__file__).resolve().parent.parent / "data" / "finals_prep_bsai5.json"
_seed_cache: Optional[dict[str, Any]] = None

STOPWORDS = {
    "the", "and", "for", "with", "from", "into", "using", "used", "use",
    "types", "type", "introduction", "basics", "basic", "example", "examples",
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


def require_eligible(profile: Optional[dict[str, Any]]) -> None:
    if not eligible(profile):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Finals Prep is available for DUET BSAI semester 5 students only.",
        )


def seed_pack() -> dict[str, Any]:
    global _seed_cache
    if _seed_cache is None:
        _seed_cache = json.loads(_SEED_PATH.read_text(encoding="utf-8"))
    return json.loads(json.dumps(_seed_cache))


def load_pack(db: Any) -> dict[str, Any]:
    """Firestore pack if seeded (admin appends live there), else the seed."""
    try:
        snap = db.collection("finalsPrepPacks").document(PACK_ID).get()
    except Exception:  # noqa: BLE001 - seed fallback keeps the page working
        snap = None
    if snap is not None and snap.exists:
        data = snap.to_dict() or {}
        if data.get("courses"):
            return data
    return seed_pack()


def ensure_pack_seeded(db: Any) -> dict[str, Any]:
    """Write the seed pack to Firestore once. Idempotent.

    An existing pack is never overwritten, so topics an admin appended
    later survive re-seeding.
    """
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
                "appended": True,
            }
            if any(t.get("id") == topic["id"] for t in topics):
                raise HTTPException(status_code=409, detail="That topic is already in the pack.")
            topics.append(topic)
            pack["updatedAt"] = utc_now()
            ref.set(pack)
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
    progress["quizAttempts"][course_code] = {
        **result,
        "attempts": int(previous.get("attempts") or 0) + 1,
        "bestScore": max(int(previous.get("bestScore") or 0), int(result["score"])),
        "attemptedAt": utc_now(),
    }
    _progress_ref(db, uid).set({**progress, "uid": uid, "updatedAt": utc_now()})


def _tokens(text: str) -> set[str]:
    return {
        t for t in re.findall(r"[a-z0-9]+", str(text).lower())
        if len(t) > 2 and t not in STOPWORDS
    }


def course_material(db: Any, *, uid: str, course_codes: set[str]) -> dict[str, list[dict[str, Any]]]:
    """Shared vault material for the pack courses, grouped by course code.

    Only material the owner already shared (section or university) or the
    viewer's own items are listed. Private items of other students never
    appear. Matching is deterministic: course code first, then topic
    keyword overlap for the per-topic links.
    """
    grouped: dict[str, list[dict[str, Any]]] = {code: [] for code in course_codes}
    try:
        snaps = list(
            db.collection("vaultItems")
            .where(filter=FieldFilter("uniId", "==", PACK_UNI_ID))
            .limit(500)
            .stream()
        )
    except Exception:  # noqa: BLE001 - material is an extra, never fatal
        return grouped
    for snap in snaps:
        data = snap.to_dict() or {}
        code = str(data.get("courseCode") or "")
        if code not in grouped:
            course_id = str(data.get("courseId") or "")
            code = next((c for c in course_codes if course_id.endswith(c)), "")
        if not code:
            continue
        visibility = data.get("visibility", "private")
        if data.get("uid") != uid and visibility not in ("section", "university", "public"):
            continue
        if data.get("mergedInto"):
            continue
        grouped[code].append(
            {
                "id": snap.id,
                "title": data.get("title") or data.get("fileName") or "Untitled material",
                "fileName": data.get("fileName") or "",
                "kind": data.get("kind") or "file",
                "visibility": visibility,
                "sharedByYou": data.get("uid") == uid,
                "_search": " ".join(
                    str(data.get(k) or "") for k in ("title", "fileName", "summary")
                )
                + " "
                + " ".join(str(t) for t in (data.get("tags") or [])),
            }
        )
    for items in grouped.values():
        items.sort(key=lambda i: str(i["title"]).lower())
    return grouped


def pack_view(db: Any, *, uid: str, profile: dict[str, Any]) -> dict[str, Any]:
    """Full Finals Prep payload for one eligible student."""
    require_eligible(profile)
    pack = load_pack(db)
    progress = load_progress(db, uid)
    done_ids = set(progress["doneTopicIds"])
    codes = {c["code"] for c in pack.get("courses", [])}
    material = course_material(db, uid=uid, course_codes=codes)

    courses = []
    total_topics = 0
    total_done = 0
    next_topic = None
    for course in pack.get("courses", []):
        items = material.get(course["code"], [])
        topics = []
        done_count = 0
        for topic in sorted(course.get("topics", []), key=lambda t: t.get("order", 0)):
            done = topic["id"] in done_ids
            done_count += int(done)
            topic_tokens = _tokens(topic.get("title", ""))
            scored = []
            for item in items:
                overlap = len(topic_tokens & _tokens(item["_search"]))
                if overlap:
                    scored.append((overlap, item["id"]))
            scored.sort(reverse=True)
            topics.append(
                {
                    **topic,
                    "done": done,
                    "materialIds": [item_id for _, item_id in scored[:3]],
                }
            )
            if next_topic is None and not done:
                next_topic = {
                    "courseCode": course["code"],
                    "courseTitle": course["title"],
                    "topicId": topic["id"],
                    "topicTitle": topic["title"],
                }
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
                "material": [{k: v for k, v in i.items() if not k.startswith("_")} for i in items],
                "questions": questions,
                "quizAttempt": attempt,
            }
        )
        total_topics += len(topics)
        total_done += done_count

    return {
        "eligible": True,
        "packId": PACK_ID,
        "title": pack.get("title", "Finals Prep"),
        "subtitle": pack.get("subtitle", ""),
        "courses": courses,
        "totalTopics": total_topics,
        "doneTopics": total_done,
        "nextTopic": next_topic,
    }


def summary(db: Any, *, uid: str, profile: Optional[dict[str, Any]]) -> dict[str, Any]:
    """Dashboard card payload. Ineligible students simply get eligible false."""
    if not eligible(profile):
        return {"eligible": False}
    view = pack_view(db, uid=uid, profile=profile or {})
    return {
        "eligible": True,
        "title": view["title"],
        "totalTopics": view["totalTopics"],
        "doneTopics": view["doneTopics"],
        "nextTopic": view["nextTopic"],
        "courses": [
            {
                "code": c["code"],
                "title": c["title"],
                "topicCount": c["topicCount"],
                "doneCount": c["doneCount"],
            }
            for c in view["courses"]
        ],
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
