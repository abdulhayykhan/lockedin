"""Phase 4 Study routes: Study Tutor, Quiz Generator + scoring, and Exam Prep."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from app.services.document_store import FieldFilter

from app.agents import exam_prep, quiz_generator, study_tutor
from app.agents.runs import record_run, utc_now
from app.auth import CurrentUser, get_current_user, get_db
from app.models.study import AskRequest, ExamPrepRequest, QuizRequest, RevisionDayToggleRequest
from app.services import finals_prep, flow_b, retrieval, tracker_service
from app.services.vault_store import load_profile, load_user_courses
from app.rate_limit import enforce_llm_rate_limit, write_rate_limit
from app.services.user_flow import contributor_name_for, study_coverage

router = APIRouter(prefix="/api/study", tags=["study"])


def _reconciled(db, profile, uid):
    from app.agents.section_sync import reconciled_section_ids

    return reconciled_section_ids(db, profile, uid)


@router.post("/ask", dependencies=[Depends(enforce_llm_rate_limit)])
async def ask_study_tutor(
    req: AskRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Answer a student's question grounded in personal & shared section material."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    passages = await retrieval.retrieve_study_context(
        db,
        uid=user.uid,
        uni_id=uni_id,
        section_ids=_reconciled(db, profile, user.uid),
        course_id=req.courseId,
        week=req.week,
        query=req.question,
        limit=8,
        current_semester=profile.get("semester"),
        include_archive=req.includeArchive,
    )
    tutor_res = await study_tutor.run(req.question, passages, user.uid)

    by_id: dict[str, dict[str, Any]] = {}
    for p in passages:
        by_id.setdefault(p["itemId"], p)

    cited_ids = [iid for iid in tutor_res.usedItemIds if iid in by_id] or list(by_id.keys())[:3]
    cache: dict = {}
    sources = []
    for iid in cited_ids:
        if iid not in by_id:
            continue
        passage = by_id[iid]
        source = {
            "itemId": iid,
            "title": passage["title"],
            "courseId": passage.get("courseId"),
            "week": passage.get("week"),
            "excerpt": passage["text"][:220],
            "visibility": passage.get("visibility", "private"),
            "sectionScope": passage.get("sectionScope"),
        }
        name = contributor_name_for(
            db,
            {"uid": passage.get("contributorUid"), "visibility": source["visibility"]},
            viewer_uid=user.uid,
            cache=cache,
        )
        if name:
            source["contributorName"] = name
        sources.append(source)

    record_run(
        db,
        uid=user.uid,
        uni_id=uni_id,
        agent="Study Tutor",
        trigger="study.ask",
        input_summary=req.question,
        output_summary=f"Answered ({tutor_res.confidence} confidence) with {len(sources)} source(s)",
    )
    return {
        "answer": tutor_res.answer,
        "confidence": tutor_res.confidence,
        "sources": sources,
    }


@router.post("/quiz", dependencies=[Depends(write_rate_limit("quiz", 240, 3600))])
async def handle_quiz(
    req: QuizRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Create a quiz (mode='generate') or score an attempt (mode='score')."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]

    if req.mode == "score":
        if not req.quizId:
            raise HTTPException(status_code=400, detail="quizId is required to score a quiz.")
        q_snap = db.collection("quizzes").document(req.quizId).get()
        quiz = q_snap.to_dict() if q_snap.exists else None
        if not quiz or quiz.get("uid") != user.uid:
            raise HTTPException(status_code=404, detail="Quiz not found.")

        questions = quiz.get("questions") or []
        correct_count = 0
        weak_topics: list[str] = []
        breakdown: list[dict[str, Any]] = []
        for idx, q in enumerate(questions):
            chosen = req.answers[idx] if idx < len(req.answers) else -1
            is_correct = chosen == q.get("correctIndex")
            if is_correct:
                correct_count += 1
            else:
                topic = q.get("topic") or "General"
                if topic not in weak_topics:
                    weak_topics.append(topic)
            breakdown.append(
                {
                    "questionId": q.get("id"),
                    "chosenIndex": chosen,
                    "correctIndex": q.get("correctIndex"),
                    "correct": is_correct,
                    "topic": q.get("topic"),
                    "explanation": q.get("explanation", ""),
                }
            )

        total = len(questions) or 1
        score_pct = round((correct_count / total) * 100, 1)
        attempt_ref = db.collection("quizAttempts").document()
        now = utc_now()
        attempt_doc = {
            "id": attempt_ref.id,
            "uid": user.uid,
            "uniId": uni_id,
            "quizId": req.quizId,
            "courseId": quiz.get("courseId"),
            "correctCount": correct_count,
            "totalQuestions": len(questions),
            "scorePct": score_pct,
            "weakTopics": weak_topics,
            "breakdown": breakdown,
            "createdAt": now,
        }
        attempt_ref.set(attempt_doc)

        if weak_topics:
            merged_weak = list(dict.fromkeys([*(profile.get("weakTopics") or []), *weak_topics]))[:12]
            history = list(profile.get("weakTopicHistory") or [])
            for topic in weak_topics:
                entry = {
                    "topic": topic,
                    "courseId": quiz.get("courseId"),
                    "semester": profile.get("semester"),
                    "seenAt": now,
                }
                if entry not in history:
                    history.append(entry)
            db.collection("users").document(user.uid).update(
                {"weakTopics": merged_weak, "weakTopicHistory": history[-50:]}
            )

        record_run(
            db,
            uid=user.uid,
            uni_id=uni_id,
            agent="Quiz Generator",
            trigger="study.quiz.score",
            input_summary=f"Scored quiz {quiz.get('title')}",
            output_summary=f"Score {correct_count}/{len(questions)} ({score_pct}%); weak: {', '.join(weak_topics) or 'none'}",
        )
        return {"attempt": attempt_doc}

    # mode == "generate" (scoring above is deterministic and never
    # charges the AI budget; only generation does)
    await enforce_llm_rate_limit(user, db)
    courses = load_user_courses(db, profile)
    course = next((c for c in courses if c["id"] == req.courseId), None) if req.courseId else None
    course_label = f"{course['code']} {course['title']}" if course else "Enrolled Courses"

    passages = await retrieval.retrieve_study_context(
        db,
        uid=user.uid,
        uni_id=uni_id,
        section_ids=_reconciled(db, profile, user.uid),
        course_id=req.courseId,
        week=req.week,
        query=req.topic or course_label,
        limit=10,
        current_semester=profile.get("semester"),
        include_archive=req.includeArchive,
    )
    gen = await quiz_generator.run(
        passages,
        num_questions=req.numQuestions,
        course_label=course_label,
        topic=req.topic,
        user_id=user.uid,
    )
    quiz_ref = db.collection("quizzes").document()
    now = utc_now()
    quiz_doc = {
        "id": quiz_ref.id,
        "uid": user.uid,
        "uniId": uni_id,
        "courseId": req.courseId,
        "week": req.week,
        "title": gen.title,
        "questions": [q.model_dump() for q in gen.questions],
        "createdAt": now,
    }
    quiz_ref.set(quiz_doc)

    record_run(
        db,
        uid=user.uid,
        uni_id=uni_id,
        agent="Quiz Generator",
        trigger="study.quiz.generate",
        input_summary=f"{course_label} ({req.numQuestions} questions)",
        output_summary=f"Generated quiz '{gen.title}' with {len(gen.questions)} questions",
    )
    return {"quiz": quiz_doc}


@router.get("/quizzes")
async def list_quizzes(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """List the student's generated quizzes and recent attempts."""
    load_profile(db, user.uid)
    quizzes = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection("quizzes")
        .where(filter=FieldFilter("uid", "==", user.uid))
        .limit(50)
        .stream()
    ]
    attempts = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection("quizAttempts")
        .where(filter=FieldFilter("uid", "==", user.uid))
        .limit(50)
        .stream()
    ]
    quizzes.sort(key=lambda x: x.get("createdAt") or "", reverse=True)
    attempts.sort(key=lambda x: x.get("createdAt") or "", reverse=True)
    return {"quizzes": quizzes[:20], "attempts": attempts[:20]}


@router.get("/weak-topics")
async def get_weak_topics(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Weak topics per course from the student's own quiz attempts."""
    profile = load_profile(db, user.uid)
    if finals_prep.automatic_sections_paused(profile):
        return {"courses": [], "paused": True}
    attempts = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection("quizAttempts")
        .where(filter=FieldFilter("uid", "==", user.uid))
        .limit(200)
        .stream()
        if (s.to_dict() or {}).get("uniId") in (None, profile["uniId"])
    ]
    return {"courses": flow_b.weak_topics_by_course(attempts)}


def _confirmed_exams(db: Any, profile: dict[str, Any]) -> list[dict[str, Any]]:
    """Confirmed Calendar exams the student can prefill exam prep from."""
    enrolled = set(profile.get("courses") or [])
    exams = []
    for d in tracker_service.list_user_deadlines(db, profile):
        if d.get("status") != "confirmed" or d.get("type") not in ("midterm", "final"):
            continue
        if enrolled and d.get("courseId") not in enrolled:
            continue
        exams.append(
            {
                "deadlineId": d.get("id"),
                "courseId": d.get("courseId"),
                "title": d.get("title"),
                "type": d.get("type"),
                "examDate": str(d.get("dueAt") or "")[:10],
                "dueAt": d.get("dueAt"),
            }
        )
    exams.sort(key=lambda e: e["examDate"])
    return exams


@router.post("/exam-prep", dependencies=[Depends(enforce_llm_rate_limit)])
async def start_exam_prep(
    req: ExamPrepRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Start or refresh an Exam Prep revision plan and daily quiz for an exam date."""
    profile = load_profile(db, user.uid)
    if finals_prep.automatic_sections_paused(profile):
        raise HTTPException(
            status_code=409,
            detail="Exam prep plans will be available next semester.",
        )
    uni_id = profile["uniId"]
    courses = load_user_courses(db, profile)
    course = next((c for c in courses if c["id"] == req.courseId), None)
    if not course:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You are not enrolled in that course.",
        )

    from datetime import date, timedelta

    try:
        exam_day = date.fromisoformat(req.examDate[:10])
    except ValueError:
        raise HTTPException(status_code=400, detail="Use an exam date like 2026-12-19.")
    # One day of slack for timezone differences between phone and server.
    if exam_day < date.fromisoformat(tracker_service.today_iso()) - timedelta(days=1):
        raise HTTPException(
            status_code=400,
            detail="That exam date is in the past. Pick the confirmed Calendar exam or a future date.",
        )
    if req.deadlineId:
        match = next(
            (e for e in _confirmed_exams(db, profile) if e["deadlineId"] == req.deadlineId),
            None,
        )
        if match is None:
            raise HTTPException(
                status_code=400,
                detail="That Calendar exam is not a confirmed exam for your sections.",
            )
        if match["courseId"] != req.courseId or match["examDate"] != req.examDate[:10]:
            raise HTTPException(
                status_code=400,
                detail="The course and date must match the confirmed Calendar exam you picked.",
            )

    course_label = f"{course['code']} {course['title']}"
    passages = await retrieval.retrieve_study_context(
        db,
        uid=user.uid,
        uni_id=uni_id,
        section_ids=_reconciled(db, profile, user.uid),
        course_id=req.courseId,
        query=req.examTitle,
        limit=10,
        current_semester=profile.get("semester"),
        include_archive=req.includeArchive,
    )
    prep = await exam_prep.run(
        course_label=course_label,
        exam_title=req.examTitle,
        exam_date=req.examDate,
        today_iso=tracker_service.today_iso(),
        passages=passages,
        weak_topics=list(profile.get("weakTopics") or []),
        user_id=user.uid,
    )

    now = utc_now()
    # Save daily quiz as a scorable quiz too so the student can take and score it!
    daily_quiz_id = None
    if prep.dailyQuiz:
        dq_ref = db.collection("quizzes").document()
        daily_quiz_id = dq_ref.id
        dq_ref.set(
            {
                "id": daily_quiz_id,
                "uid": user.uid,
                "uniId": uni_id,
                "courseId": req.courseId,
                "title": f"{req.examTitle} - Daily Prep Quiz",
                "questions": [q.model_dump() for q in prep.dailyQuiz],
                "createdAt": now,
            }
        )

    ep_ref = db.collection("examPlans").document(f"{user.uid}_{req.courseId}")
    previous = ep_ref.get()
    previous_done = {}
    if previous.exists:
        prev_doc = previous.to_dict() or {}
        if prev_doc.get("examDate") == req.examDate:
            previous_done = {
                d.get("date"): bool(d.get("done"))
                for d in prev_doc.get("revisionDays") or []
            }
    revision_days = []
    for d in prep.revisionDays:
        day_doc = d.model_dump()
        day_doc["done"] = previous_done.get(day_doc.get("date"), bool(day_doc.get("done")))
        revision_days.append(day_doc)
    ep_doc = {
        "id": ep_ref.id,
        "uid": user.uid,
        "uniId": uni_id,
        "courseId": req.courseId,
        "courseLabel": course_label,
        "examTitle": req.examTitle,
        "examDate": req.examDate,
        "summary": prep.summary,
        "revisionDays": revision_days,
        "deadlineId": req.deadlineId,
        "completedDays": sum(1 for d in revision_days if d.get("done")),
        "dailyQuizId": daily_quiz_id,
        "dailyQuiz": [q.model_dump() for q in prep.dailyQuiz],
        "updatedAt": now,
    }
    ep_ref.set(ep_doc)

    record_run(
        db,
        uid=user.uid,
        uni_id=uni_id,
        agent="Exam Prep",
        trigger="study.exam_prep",
        input_summary=f"{course_label} - {req.examTitle} ({req.examDate})",
        output_summary=f"Built {len(ep_doc['revisionDays'])}-day revision plan and daily quiz",
    )
    return {"examPlan": ep_doc}


@router.get("/exam-prep")
async def list_exam_prep(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """List the student's active Exam Prep plans."""
    profile = load_profile(db, user.uid)
    if finals_prep.automatic_sections_paused(profile):
        return {"examPlans": [], "confirmedExams": [], "paused": True}
    plans = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection("examPlans")
        .where(filter=FieldFilter("uid", "==", user.uid))
        .limit(50)
        .stream()
    ]
    plans.sort(key=lambda p: p.get("examDate") or "")
    for plan in plans:
        days = plan.get("revisionDays") or []
        plan["completedDays"] = sum(1 for d in days if d.get("done"))
        plan["totalDays"] = len(days)
    return {"examPlans": plans, "confirmedExams": _confirmed_exams(db, profile)}


@router.patch("/exam-prep/{plan_id}/days/{day}")
async def toggle_revision_day(
    plan_id: str,
    day: int,
    req: RevisionDayToggleRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Mark one revision day done or not done. Own plan only."""
    profile = load_profile(db, user.uid)
    ref = db.collection("examPlans").document(plan_id)
    snap = ref.get()
    plan = snap.to_dict() if snap.exists else None
    if not plan or plan.get("uid") != user.uid or plan.get("uniId") != profile["uniId"]:
        raise HTTPException(status_code=404, detail="Exam plan not found.")
    days = list(plan.get("revisionDays") or [])
    matched = False
    for entry in days:
        if entry.get("day") == day:
            entry["done"] = req.done
            matched = True
    if not matched:
        raise HTTPException(status_code=404, detail="Revision day not found.")
    completed = sum(1 for d in days if d.get("done"))
    ref.update({"revisionDays": days, "completedDays": completed, "updatedAt": utc_now()})
    plan["revisionDays"] = days
    plan["completedDays"] = completed
    plan["totalDays"] = len(days)
    return {"examPlan": {"id": snap.id, **plan}}


@router.get("/coverage")
async def get_study_coverage(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Accessible material per enrolled course, before asking or quizzing."""
    profile = load_profile(db, user.uid)
    return study_coverage(db, uid=user.uid, profile=profile)
