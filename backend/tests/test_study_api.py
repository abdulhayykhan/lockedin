"""Tests for Phase 4 Study: Study Tutor with sources, Quiz Generator + scoring, and Exam Prep."""

import pytest

from app.models.study import (
    ExamPrepDay,
    ExamPrepResult,
    QuizGenerateResult,
    QuizQuestion,
    StudyTutorResult,
)
from tests.conftest import UNI, auth


@pytest.fixture
def study_setup(db, monkeypatch):
    """Seed vault items + chunks (own + shared section) and stub study agents."""
    db.collection("users").document("alice").update({"sectionIds": ["BSCS-3A-CS2001"]})
    db.collection("users").document("bob").update({"sectionIds": ["BSCS-3A-CS2001"]})
    # Reconciled membership: roster agrees with both profiles.
    db.collection("universities").document(UNI).collection("sections").document(
        "BSCS-3A-CS2001"
    ).set({"id": "BSCS-3A-CS2001", "uniId": UNI, "courseId": "CS2001",
           "members": ["alice", "bob"]})

    # Shared section lecture uploaded by alice
    db.collection("vaultItems").document("item-avl").set(
        {
            "uid": "alice",
            "uniId": UNI,
            "courseId": "CS2001",
            "week": 5,
            "title": "AVL Trees Lecture",
            "visibility": "section",
            "sectionId": "BSCS-3A-CS2001",
            "sectionScope": "all",
            "summary": "AVL trees maintain balance factor in {-1, 0, 1}.",
        }
    )
    db.collection("chunks").document("item-avl_0000").set(
        {
            "uid": "alice",
            "uniId": UNI,
            "itemId": "item-avl",
            "courseId": "CS2001",
            "week": 5,
            "text": "AVL trees use LL, RR, LR, and RL rotations to maintain height balance.",
            "embedding": [0.5, 0.5, 0.0],
        }
    )
    # Other university item (must never leak to FAST students)
    db.collection("vaultItems").document("item-ned").set(
        {
            "uid": "carol",
            "uniId": "ned-uet",
            "courseId": "CS2001",
            "title": "NED Private Notes",
            "visibility": "university",
            "summary": "Secret NED content",
        }
    )

    from app.agents import exam_prep, quiz_generator, study_tutor

    async def fake_tutor(question, passages, user_id):
        assert all(p["itemId"] != "item-ned" for p in passages)
        return StudyTutorResult(
            answer="AVL trees maintain balance using LL, RR, LR, and RL rotations.",
            usedItemIds=[p["itemId"] for p in passages[:1]],
            confidence="high",
        )

    async def fake_quiz(passages, *, num_questions, course_label, topic, user_id):
        qs = [
            QuizQuestion(
                id=f"q-{i}",
                question=f"AVL Question {i}?",
                options=["LL/RR", "BFS", "DFS", "Heapify"],
                correctIndex=0,
                topic="AVL Rotations" if i % 2 == 0 else "Balance Factor",
                explanation="Rotations restore AVL balance.",
            )
            for i in range(1, num_questions + 1)
        ]
        return QuizGenerateResult(title=f"{course_label} Quiz", questions=qs)

    async def fake_exam_prep(*, course_label, exam_title, exam_date, today_iso, passages, weak_topics, user_id):
        return ExamPrepResult(
            summary=f"14-day plan for {exam_title}",
            revisionDays=[
                ExamPrepDay(day=1, date=today_iso, focusTopic="AVL Rotations", activities=["Review slides", "Solve 5 problems"])
            ],
            dailyQuiz=[
                QuizQuestion(
                    id="ep-1",
                    question="What is the balance factor range of an AVL tree?",
                    options=["-1 to 1", "0 to 2", "-2 to 2", "Any"],
                    correctIndex=0,
                    topic="AVL Trees",
                    explanation="Heights of subtrees differ by at most 1.",
                )
            ],
        )

    monkeypatch.setattr(study_tutor, "run", fake_tutor)
    monkeypatch.setattr(quiz_generator, "run", fake_quiz)
    monkeypatch.setattr(exam_prep, "run", fake_exam_prep)


def test_study_tutor_cites_section_material_and_isolates_tenant(client, study_setup):
    res = client.post(
        "/api/study/ask",
        headers=auth("bob"),
        json={"question": "How do AVL rotations work?", "courseId": "CS2001"},
    )
    assert res.status_code == 200
    data = res.json()
    assert "AVL" in data["answer"]
    assert len(data["sources"]) == 1
    assert data["sources"][0]["itemId"] == "item-avl"
    assert data["sources"][0]["sectionScope"] == "all"


def test_quiz_generate_and_score_updates_weak_topics(client, db, study_setup):
    r_gen = client.post(
        "/api/study/quiz",
        headers=auth("bob"),
        json={"mode": "generate", "courseId": "CS2001", "numQuestions": 4},
    )
    assert r_gen.status_code == 200
    quiz = r_gen.json()["quiz"]
    assert len(quiz["questions"]) == 4

    # Answer 2 right, 2 wrong -> weak topics recorded on user profile
    r_score = client.post(
        "/api/study/quiz",
        headers=auth("bob"),
        json={"mode": "score", "quizId": quiz["id"], "answers": [0, 1, 0, 2]},
    )
    assert r_score.status_code == 200
    attempt = r_score.json()["attempt"]
    assert attempt["correctCount"] == 2
    assert attempt["scorePct"] == 50.0
    assert "AVL Rotations" in attempt["weakTopics"]

    bob_doc = db.collection("users").document("bob").get().to_dict()
    assert "AVL Rotations" in bob_doc.get("weakTopics", [])


def test_exam_prep_creates_plan_and_daily_quiz(client, study_setup):
    res = client.post(
        "/api/study/exam-prep",
        headers=auth("bob"),
        json={"courseId": "CS2001", "examTitle": "CS2001 Midterm", "examDate": "2026-12-19"},
    )
    assert res.status_code == 200
    plan = res.json()["examPlan"]
    assert plan["courseId"] == "CS2001"
    assert len(plan["revisionDays"]) == 1
    assert plan["dailyQuizId"] is not None

    r_list = client.get("/api/study/exam-prep", headers=auth("bob"))
    assert r_list.status_code == 200
    assert len(r_list.json()["examPlans"]) == 1
