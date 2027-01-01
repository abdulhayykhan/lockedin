"""Finals Prep: BSAI semester 5 only, curated pack, progress, assessment."""

from pathlib import Path

from tests.conftest import auth

ROOT = Path(__file__).resolve().parents[2]


def _user(db, uid, *, degree="BSAI", semester=5, uni="dawood-uet", role="student"):
    db.collection("users").document(uid).set(
        {
            "uid": uid,
            "email": f"{uid}@students.duet.edu.pk",
            "uniId": uni,
            "uniName": "Dawood University of Engineering & Technology (DUET)",
            "name": uid.title(),
            "degree": degree,
            "semester": semester,
            "sectionName": "A",
            "sectionIds": [],
            "courses": [],
            "role": role,
            "onboarded": True,
        }
    )


def test_seed_pack_counts_and_final_ethics():
    from app.services import finals_prep

    pack = finals_prep.seed_pack()
    counts = {c["code"]: (len(c["topics"]), len(c["questions"])) for c in pack["courses"]}
    assert counts == {
        "AI-3202": (22, 20),
        "AI-3203": (16, 20),
        "CS-3110": (40, 20),
        "NS-3012": (21, 20),
        "SS-3012": (29, 20),
        "SS-3014": (32, 20),
    }
    ethics = next(c for c in pack["courses"] if c["code"] == "SS-3014")
    assert ethics["provisional"] is False
    assert ethics["note"] == ""
    assert ethics["topics"][-1]["title"] == "Workplace Ethics"
    for course in pack["courses"]:
        orders = [t["order"] for t in course["topics"]]
        assert orders == sorted(orders)
        for question in course["questions"]:
            assert len(question["options"]) == 4
            assert 0 <= question["answerIndex"] < 4
            assert question["explanation"]


def test_only_bsai_semester5_duet_can_open_pack(client, db):
    _user(db, "bsai5")
    _user(db, "bsai5c", degree="BSAI", semester=5)
    _user(db, "bscs5", degree="BSCS", semester=5)
    _user(db, "bscy5", degree="BSCY", semester=5)
    _user(db, "bsai4", degree="BSAI", semester=4)
    _user(db, "otheruni", degree="BSAI", semester=5, uni="fast-nuces")

    res = client.get("/api/finals-prep", headers=auth("bsai5"))
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["totalTopics"] == 160
    assert data["doneTopics"] == 0
    assert [c["code"] for c in data["courses"]] == [
        "NS-3012", "CS-3110", "SS-3012", "AI-3202", "AI-3203", "SS-3014",
    ]
    assert "29 December 2026 to 9 January 2027" in data["subtitle"]
    # Answers never ship with the pack; they come back after submitting.
    assert all("answerIndex" not in q for c in data["courses"] for q in c["questions"])

    for uid in ("bscs5", "bscy5", "bsai4", "otheruni"):
        assert client.get("/api/finals-prep", headers=auth(uid)).status_code == 403
        summary = client.get("/api/finals-prep/summary", headers=auth(uid))
        assert summary.status_code == 200
        assert summary.json() == {"eligible": False}

    profile = client.get("/api/profile/me", headers=auth("bsai5")).json()["profile"]
    assert profile["finalsPrepEligible"] is True
    profile = client.get("/api/profile/me", headers=auth("bscs5")).json()["profile"]
    assert profile["finalsPrepEligible"] is False


def test_progress_is_per_student_and_persisted(client, db):
    _user(db, "one")
    _user(db, "two")
    res = client.post(
        "/api/finals-prep/topics/ai-3202-t01/toggle",
        headers=auth("one"),
        json={"done": True},
    )
    assert res.status_code == 200, res.text
    assert res.json()["doneTopics"] == 1

    mine = client.get("/api/finals-prep", headers=auth("one")).json()
    theirs = client.get("/api/finals-prep", headers=auth("two")).json()
    assert mine["doneTopics"] == 1
    assert theirs["doneTopics"] == 0
    mine_ml = next(c for c in mine["courses"] if c["code"] == "AI-3202")
    theirs_ml = next(c for c in theirs["courses"] if c["code"] == "AI-3202")
    assert mine_ml["topics"][0]["done"] is True
    assert theirs_ml["topics"][0]["done"] is False

    res = client.post(
        "/api/finals-prep/topics/ai-3202-t01/toggle",
        headers=auth("one"),
        json={"done": False},
    )
    assert res.json()["doneTopics"] == 0
    assert client.post(
        "/api/finals-prep/topics/nope/toggle", headers=auth("one"), json={"done": True}
    ).status_code == 404


def test_quiz_scoring_and_attempt_record(client, db):
    from app.services import finals_prep

    _user(db, "quizzer")
    pack = finals_prep.seed_pack()
    course = next(c for c in pack["courses"] if c["code"] == "AI-3202")
    answers = [q["answerIndex"] for q in course["questions"]]
    answers[0] = (answers[0] + 1) % 4
    res = client.post("/api/finals-prep/quiz/AI-3202", headers=auth("quizzer"), json={"answers": answers})
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["score"] == 19 and data["total"] == 20
    assert data["results"][0]["correct"] is False
    assert data["results"][0]["explanation"]

    view = client.get("/api/finals-prep", headers=auth("quizzer")).json()
    attempt = next(c for c in view["courses"] if c["code"] == "AI-3202")["quizAttempt"]
    assert attempt["score"] == 19 and attempt["bestScore"] == 19 and attempt["attempts"] == 1


def test_quiz_best_score_resets_when_question_count_changes(client, db):
    from app.services import finals_prep

    _user(db, "legacyquizzer")
    db.collection("finalsPrepProgress").document("legacyquizzer").set(
        {
            "uid": "legacyquizzer",
            "doneTopicIds": [],
            "quizAttempts": {
                "AI-3202": {"score": 12, "total": 12, "bestScore": 12, "attempts": 3}
            },
        }
    )
    pack = finals_prep.seed_pack()
    course = next(c for c in pack["courses"] if c["code"] == "AI-3202")
    answers = [q["answerIndex"] for q in course["questions"]]
    answers[:10] = [(answer + 1) % 4 for answer in answers[:10]]
    res = client.post(
        "/api/finals-prep/quiz/AI-3202",
        headers=auth("legacyquizzer"),
        json={"answers": answers},
    )
    assert res.status_code == 200, res.text
    view = client.get("/api/finals-prep", headers=auth("legacyquizzer")).json()
    attempt = next(c for c in view["courses"] if c["code"] == "AI-3202")["quizAttempt"]
    assert attempt["score"] == 10 and attempt["total"] == 20
    assert attempt["bestScore"] == 10 and attempt["attempts"] == 4


def test_material_links_shared_only_and_download_gate(client, db):
    _user(db, "owner")
    _user(db, "classmate")
    db.collection("vaultItems").document("shared-ml").set(
        {
            "uid": "owner", "uniId": "dawood-uet", "courseCode": "AI-3202",
            "title": "SVM Kernels", "fileName": "SVM.pdf", "kind": "file",
            "visibility": "section", "sectionId": "BSAI-5A-AI-3202",
            "storagePath": "tenants/dawood-uet/vault/svm.pdf", "tags": ["svm", "kernels"],
            "summary": "Support vector machine kernels",
        }
    )
    db.collection("vaultItems").document("private-ml").set(
        {
            "uid": "owner", "uniId": "dawood-uet", "courseCode": "AI-3202",
            "title": "Private SVM draft", "fileName": "draft.pdf", "kind": "file",
            "visibility": "private", "storagePath": "tenants/dawood-uet/vault/draft.pdf",
        }
    )
    view = client.get("/api/finals-prep", headers=auth("classmate")).json()
    ml = next(c for c in view["courses"] if c["code"] == "AI-3202")
    assert [m["id"] for m in ml["material"]] == ["shared-ml"]
    svm_topic = next(t for t in ml["topics"] if t["id"] == "ai-3202-t19")
    assert "shared-ml" in svm_topic["materialIds"]

    res = client.get("/api/finals-prep/material/shared-ml/download-url", headers=auth("classmate"))
    assert res.status_code == 200, res.text
    assert res.json()["url"]
    assert client.get(
        "/api/finals-prep/material/private-ml/download-url", headers=auth("classmate")
    ).status_code == 404

    _user(db, "outsider", degree="BSCS", semester=5)
    assert client.get(
        "/api/finals-prep/material/shared-ml/download-url", headers=auth("outsider")
    ).status_code == 403


def test_admin_append_topic_and_seed_idempotent(client, db):
    from app.services import finals_prep

    _user(db, "boss", role="platform_admin")
    _user(db, "student5")
    assert finals_prep.ensure_pack_seeded(db)["seeded"] is True
    assert finals_prep.ensure_pack_seeded(db)["seeded"] is False

    res = client.post(
        "/api/admin/finals-prep/topics",
        headers=auth("boss"),
        json={"courseCode": "SS-3014", "title": "Extra Topic", "detail": "Added after confirmation."},
    )
    assert res.status_code == 200, res.text
    # Re-seeding never wipes the appended topic.
    assert finals_prep.ensure_pack_seeded(db)["seeded"] is False
    view = client.get("/api/finals-prep", headers=auth("student5")).json()
    ethics = next(c for c in view["courses"] if c["code"] == "SS-3014")
    assert ethics["topicCount"] == 33
    assert ethics["topics"][-1]["title"] == "Extra Topic"

    assert client.post(
        "/api/admin/finals-prep/topics",
        headers=auth("student5"),
        json={"courseCode": "SS-3014", "title": "Sneaky Topic"},
    ).status_code == 403


def test_finals_copy_is_neutral():
    from app.services import finals_prep

    finals_js = (ROOT / "frontend/js/pages/finals.js").read_text(encoding="utf-8")
    dashboard_html = (ROOT / "frontend/dashboard.html").read_text(encoding="utf-8")
    assert "${course.questions.length} challenging questions." in finals_js
    for text in (finals_js, dashboard_html, finals_prep.seed_pack()["subtitle"]):
        assert "No AI runs" not in text
        assert "BSAI semester 5" not in text
        assert "prepared once" not in text


def test_dashboard_finals_card_is_interactive():
    dashboard_html = (ROOT / "frontend/dashboard.html").read_text(encoding="utf-8")
    dashboard_js = (ROOT / "frontend/js/pages/dashboard.js").read_text(encoding="utf-8")
    dashboard_css = (ROOT / "frontend/css/pages/dashboard.css").read_text(encoding="utf-8")
    for marker in (
        'id="finals-card-countdown"',
        'id="finals-card-courses"',
        'id="finals-ring-progress"',
        'id="finals-card-bar"',
        'id="finals-card-continue"',
    ):
        assert marker in dashboard_html
    assert "summary.nextPaper" in dashboard_js
    assert "28 December" not in dashboard_js
    assert "summary.courses" in dashboard_js
    assert "/finals#course-" in dashboard_js
    assert ".finals-course-chip:hover" in dashboard_css
    assert "prefers-reduced-motion" in dashboard_css


def test_finals_page_is_interactive():
    finals_html = (ROOT / "frontend/finals.html").read_text(encoding="utf-8")
    finals_js = (ROOT / "frontend/js/pages/finals.js").read_text(encoding="utf-8")
    finals_css = (ROOT / "frontend/css/pages/finals.css").read_text(encoding="utf-8")
    for marker in (
        'id="finals-search"',
        'id="finals-course-tabs"',
        'data-finals-filter="remaining"',
        'id="finals-expand-all"',
        'id="finals-quiz-dialog"',
    ):
        assert marker in finals_html
    for marker in (
        "Jump to next topic",
        "topicMatches",
        "just-ticked",
        "showModal",
        "Question ${index + 1} of",
    ):
        assert marker in finals_js
    assert ".finals-sticky-bar" in finals_css
    assert "position: sticky" in finals_css
    assert "prefers-reduced-motion" in finals_css


def test_finals_sticky_bar_stays_compact():
    # Only search and the All/Remaining/Done filter may stick while
    # scrolling. Course tabs, the result count, and expand or collapse
    # controls live in a separate section that scrolls away, so the
    # sticky block cannot grow back to half the phone screen.
    finals_html = (ROOT / "frontend/finals.html").read_text(encoding="utf-8")
    finals_css = (ROOT / "frontend/css/pages/finals.css").read_text(encoding="utf-8")
    sticky = finals_html.split('id="finals-toolbar"', 1)[1].split("</section>", 1)[0]
    assert 'id="finals-search"' in sticky
    assert 'data-finals-filter="all"' in sticky
    assert 'data-finals-filter="remaining"' in sticky
    assert 'data-finals-filter="done"' in sticky
    for marker in (
        'id="finals-course-tabs"',
        'id="finals-result-count"',
        'id="finals-expand-all"',
        'id="finals-collapse-all"',
    ):
        assert marker not in sticky
        assert marker in finals_html.split('id="finals-toolbar-rest"', 1)[1]
    sticky_rule = finals_css.split(".finals-sticky-bar {", 1)[1].split("}", 1)[0]
    assert "position: sticky" in sticky_rule
    rest_rule = finals_css.split(".finals-toolbar-rest {", 1)[1].split("}", 1)[0]
    assert "sticky" not in rest_rule
    # Phone touch targets stay at least 44px in the compact bar.
    assert ".finals-filter button { min-height: 44px" in finals_css
    assert ".finals-search input { min-height: 44px" in finals_css


def test_finals_mobile_cards_and_chips_stay_compact():
    # Phone density guard: material names clamp to two lines with the
    # full name in the accessible label, chips keep a 44px touch target,
    # and the sticky bar carries no extra padding that would grow it
    # back over the topics.
    finals_js = (ROOT / "frontend/js/pages/finals.js").read_text(encoding="utf-8")
    finals_css = (ROOT / "frontend/css/pages/finals.css").read_text(encoding="utf-8")
    assert 'className: "finals-material-title"' in finals_js
    assert '"aria-label": `Open material: ${item.title}`' in finals_js
    assert "-webkit-line-clamp: 2" in finals_css
    chip_rule = finals_css.split(".finals-material-chip {", 1)[1].split("}", 1)[0]
    assert "min-height: 44px" in chip_rule
    assert "border-radius: 999px" not in chip_rule
    assert ".finals-topic-body { flex: 1; min-width: 0; gap: 0.35rem; }" in finals_css
    assert ".finals-sticky-bar { padding: 0.4rem 0.5rem; }" in finals_css
    assert ".finals-tab span:nth-of-type(1) { display: none; }" in finals_css


def test_topic_material_is_curated_not_keyword_matched(client, db):
    from app.services import finals_prep

    pack = finals_prep.seed_pack()
    topics = [t for c in pack["courses"] for t in c["topics"]]
    assert len(topics) == 160
    assert all(isinstance(t.get("materialTitles"), list) for t in topics)
    excluded = {
        "Machine Learning Practical Lab Manual",
        "Complex Computing Problem - Multi-Model Ensemble",
    }
    assert all(not excluded.intersection(t["materialTitles"]) for t in topics)
    svm_kernel_topics = [t["id"] for t in topics if "SVM Kernels" in t["materialTitles"]]
    assert svm_kernel_topics == ["ai-3202-t19"]
    ann = next(c for c in pack["courses"] if c["code"] == "AI-3203")
    ann_titles = [m for t in ann["topics"] for m in t["materialTitles"]]
    assert ann_titles and all(not m.startswith("Lab ") for m in ann_titles)
    assert "Introduction to Artificial Neural Networks" in ann_titles
    ps = next(c for c in pack["courses"] if c["code"] == "NS-3012")
    assert len(ps["topics"]) == 21
    for topic in ps["topics"]:
        assert "Probability & Statistics Finals Exercise Pages" in topic["materialTitles"]
        assert any(line.startswith("Exercise practice:") for line in topic["detail"]), topic["id"]
    assert "Exercise practice: Ex 4-2 Q2, Q3, Q8, Q10, Q14, Q23, Q26" in ps["topics"][8]["detail"]
    assert "Exercise practice: Theory only, no exercise questions" in ps["topics"][0]["detail"]
    pe = next(c for c in pack["courses"] if c["code"] == "SS-3014")
    assert len(pe["topics"]) == 32
    assert all(t["materialTitles"] == ["Professional Ethics Lecture Slides"] for t in pe["topics"])
    coal = next(c for c in pack["courses"] if c["code"] == "CS-3110")
    coal_titles = [m for t in coal["topics"] for m in t["materialTitles"]]
    assert "8086 Assembly Language Programming Cheat Sheet" not in coal_titles
    assert "A Beginner's Guide to Assembly Language Using emu8086" not in coal_titles

    _user(db, "owner2")
    _user(db, "reader2")
    for doc_id, title in [
        ("types-ml", "Types of Machine Learning"),
        ("concept-ml", "Concept Learning and Candidate Elimination Algorithm"),
        ("svm-kernels", "SVM Kernels"),
        ("ml-lab-manual", "Machine Learning Practical Lab Manual"),
        ("ml-ccp", "Complex Computing Problem - Multi-Model Ensemble"),
    ]:
        db.collection("vaultItems").document(doc_id).set(
            {
                "uid": "owner2", "uniId": "dawood-uet", "courseCode": "AI-3202",
                "title": title, "fileName": f"{doc_id}.pdf", "kind": "file",
                "visibility": "section", "sectionId": "BSAI-5A-AI-3202",
                "storagePath": f"tenants/dawood-uet/vault/{doc_id}.pdf",
                "tags": ["machine learning", "svm", "kernels"],
                "summary": "Machine learning support vector machine kernels",
            }
        )
    view = client.get("/api/finals-prep", headers=auth("reader2")).json()
    ml = next(c for c in view["courses"] if c["code"] == "AI-3202")
    by_id = {t["id"]: t["materialIds"] for t in ml["topics"]}
    assert by_id["ai-3202-t01"] == ["types-ml"]
    assert by_id["ai-3202-t02"] == ["concept-ml"]
    assert by_id["ai-3202-t19"] == ["svm-kernels"]
    linked = {item_id for ids in by_id.values() for item_id in ids}
    assert "ml-lab-manual" not in linked
    assert "ml-ccp" not in linked
    # Both excluded files remain in the course material list.
    assert {"ml-lab-manual", "ml-ccp"}.issubset({m["id"] for m in ml["material"]})


def test_every_topic_has_what_to_cover_bullets(client, db):
    from app.services import finals_prep

    pack = finals_prep.seed_pack()
    topics = [t for c in pack["courses"] for t in c["topics"]]
    assert len(topics) == 160
    for topic in topics:
        detail = topic.get("detail") or []
        assert len(detail) >= 2, topic["id"]
        assert all(isinstance(line, str) and line.strip() for line in detail), topic["id"]

    # A stored live pack with empty bullets is filled from the seed on
    # load, while an admin-appended topic keeps its own bullets.
    _user(db, "reader3")
    stored = finals_prep.seed_pack()
    coal = next(c for c in stored["courses"] if c["code"] == "CS-3110")
    for topic in coal["topics"]:
        topic["detail"] = []
    coal["topics"].append(
        {
            "id": "cs-3110-t41-appended",
            "title": "Appended Topic",
            "detail": ["Keep this bullet."],
            "order": 41,
            "materialTitles": [],
            "appended": True,
        }
    )
    db.collection("finalsPrepPacks").document(finals_prep.PACK_ID).set(stored)

    view = client.get("/api/finals-prep", headers=auth("reader3")).json()
    coal_view = next(c for c in view["courses"] if c["code"] == "CS-3110")
    assert all(len(t["detail"]) >= 2 for t in coal_view["topics"][:40])
    assert coal_view["topics"][-1]["detail"] == ["Keep this bullet."]


def test_private_own_file_not_in_shared_material(client, db):
    _user(db, "bsai5")
    for item_id, visibility in (("shared1", "section"), ("private1", "private")):
        db.collection("vaultItems").document(item_id).set({
            "id": item_id, "uid": "bsai5", "uniId": "dawood-uet",
            "courseCode": "AI-3202", "courseId": "AI-3202",
            "title": f"{visibility} notes", "visibility": visibility,
            "sectionId": "BSAI-5A-AI-3202", "sectionScope": "all",
        })
    data = client.get("/api/finals-prep", headers=auth("bsai5")).json()
    ml = next(c for c in data["courses"] if c["code"] == "AI-3202")
    titles = [m["title"] for m in ml["material"]]
    assert "section notes" in titles
    assert "private notes" not in titles


def test_stored_pack_picks_up_confirmed_ethics_update(client, db):
    from app.services import finals_prep

    _user(db, "reader4")
    stored = finals_prep.seed_pack()
    ethics = next(c for c in stored["courses"] if c["code"] == "SS-3014")
    ethics["topics"] = ethics["topics"][:25]
    ethics["provisional"] = True
    ethics["note"] = "Provisional list"
    ethics["questions"] = ethics["questions"][:1]
    db.collection("finalsPrepPacks").document(finals_prep.PACK_ID).set(stored)
    view = client.get("/api/finals-prep", headers=auth("reader4")).json()
    ethics_view = next(c for c in view["courses"] if c["code"] == "SS-3014")
    assert view["totalTopics"] == 160
    assert ethics_view["topicCount"] == 32
    assert ethics_view["provisional"] is False
    assert ethics_view["note"] == ""
    assert len(ethics_view["questions"]) == 20
    assert "five-tests" in ethics_view["questions"][-1]["question"]


def test_pdf_preview_csp_allows_supabase_objects():
    vercel = (ROOT / "vercel.json").read_text(encoding="utf-8")
    assert "object-src https://*.supabase.co" in vercel
    assert "object-src 'none'" not in vercel


def test_datesheet_paper_order_next_paper_and_states(db):
    from datetime import datetime, timezone

    from app.services import finals_prep

    _user(db, "datesheet")
    profile = db.collection("users").document("datesheet").get().to_dict()

    def at(iso):
        return datetime.fromisoformat(iso).astimezone(timezone.utc)

    # 27 Dec Karachi: first paper is Probability and Statistics in 2 days.
    summary = finals_prep.summary(db, uid="datesheet", profile=profile, now=at("2026-12-27T09:00:00+05:00"))
    assert [c["code"] for c in summary["courses"]] == [
        "NS-3012", "CS-3110", "SS-3012", "AI-3202", "AI-3203", "SS-3014",
    ]
    assert summary["nextPaper"]["courseCode"] == "NS-3012"
    assert summary["nextPaper"]["daysUntil"] == 2
    assert summary["nextPaper"]["remainingTopics"] == 21
    assert summary["nextTopic"]["courseCode"] == "NS-3012"
    assert summary["finalsComplete"] is False
    assert summary["courses"][0]["examAt"] == "2026-12-29T14:00:00+05:00"
    assert summary["courses"][2]["examAt"] == "2027-01-02T12:30:00+05:00"

    # Paper day itself: still the next paper all day, not done.
    summary = finals_prep.summary(db, uid="datesheet", profile=profile, now=at("2026-12-29T18:00:00+05:00"))
    assert summary["nextPaper"]["courseCode"] == "NS-3012"
    assert summary["nextPaper"]["daysUntil"] == 0
    assert summary["courses"][0]["paperDone"] is False

    # Day after: Probability is paper done, focus shifts to COAL.
    view = finals_prep.pack_view(db, uid="datesheet", profile=profile, now=at("2026-12-30T09:00:00+05:00"))
    assert view["courses"][0]["paperDone"] is True
    assert view["nextPaper"]["courseCode"] == "CS-3110"
    assert view["nextPaper"]["daysUntil"] == 1
    assert view["nextTopic"]["courseCode"] == "CS-3110"
    # Paper-done course topics stay accessible and are not auto-ticked.
    assert view["courses"][0]["topicCount"] == 21
    assert view["courses"][0]["doneCount"] == 0
    assert len(view["courses"][0]["questions"]) == 20

    # After the last paper day: finals complete, no next paper or topic.
    summary = finals_prep.summary(db, uid="datesheet", profile=profile, now=at("2027-01-10T09:00:00+05:00"))
    assert summary["nextPaper"] is None
    assert summary["nextTopic"] is None
    assert summary["finalsComplete"] is True
    assert all(c["paperDone"] for c in summary["courses"])


def test_next_topic_skips_fully_ticked_next_paper_course(db):
    from datetime import datetime, timezone

    from app.services import finals_prep

    _user(db, "ticked")
    profile = db.collection("users").document("ticked").get().to_dict()
    pack = finals_prep.seed_pack()
    probability = next(c for c in pack["courses"] if c["code"] == "NS-3012")
    db.collection("finalsPrepProgress").document("ticked").set(
        {"doneTopicIds": [t["id"] for t in probability["topics"]], "quizAttempts": {}}
    )
    now = datetime.fromisoformat("2026-12-27T09:00:00+05:00").astimezone(timezone.utc)
    summary = finals_prep.summary(db, uid="ticked", profile=profile, now=now)
    assert summary["nextPaper"]["courseCode"] == "NS-3012"
    assert summary["nextPaper"]["remainingTopics"] == 0
    assert summary["nextTopic"]["courseCode"] == "CS-3110"
