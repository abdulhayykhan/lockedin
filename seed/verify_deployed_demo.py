"""End-to-end 7-step demo verification against the deployed Cloud Run + Firebase Hosting app."""

import os

import httpx

HOSTING_URL = "https://lockedin-karachi-2026.web.app"
API_URL = "https://lockedin-api-537643790748.asia-south1.run.app"
WEB_API_KEY = "AIzaSyD00g4BTWq584mE3KhIwLZ0fVUR75GY6R4"
DEMO_PW = os.environ.get("DEMO_USER_PASSWORD", "")


def sign_in(client: httpx.Client, email: str) -> str:
    res = client.post(
        f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={WEB_API_KEY}",
        json={"email": email, "password": DEMO_PW, "returnSecureToken": True},
    )
    assert res.status_code == 200, f"Login failed for {email}: {res.text}"
    return res.json()["idToken"]


def run_demo() -> None:
    if not DEMO_PW:
        raise SystemExit("Set DEMO_USER_PASSWORD to the demo accounts' password first.")
    with httpx.Client(timeout=60.0) as client:
        # 0. Verify Hosting pages & Cloud Run health + CORS
        for page in [
            "/", "/login.html", "/onboarding.html", "/dashboard.html", "/vault.html",
            "/calendar.html", "/section.html", "/groups.html", "/study.html",
            "/feed.html", "/people.html", "/rooms.html", "/profile.html", "/activity.html",
        ]:
            r = client.get(f"{HOSTING_URL}{page}")
            assert r.status_code == 200, f"Hosting {page} -> {r.status_code}"
        print("STEP_0_HOSTING_OK: all 14 frontend pages returned 200")

        r_h = client.get(f"{API_URL}/api/health", headers={"Origin": HOSTING_URL})
        assert r_h.status_code == 200 and r_h.headers.get("access-control-allow-origin") == HOSTING_URL, r_h.text
        print("STEP_0_CLOUD_RUN_HEALTH_OK:", r_h.json())

        tok_a = sign_in(client, "hamza.cr@nu.edu.pk")
        tok_b = sign_in(client, "ayesha.student@nu.edu.pk")
        tok_c = sign_in(client, "sana.ned@neduet.edu.pk")
        h_a = {"Authorization": f"Bearer {tok_a}"}
        h_b = {"Authorization": f"Bearer {tok_b}"}
        h_c = {"Authorization": f"Bearer {tok_c}"}
        print("AUTH_DEMO_USERS_OK: Student A (CR), Student B, Student C (NED)")

        # Step 1: Student A (CR) ingests lecture material
        r_ing = client.post(
            f"{API_URL}/api/vault/ingest",
            headers=h_a,
            json={
                "kind": "note",
                "title": "Week 6 Graph Traversal & Dijkstra Lecture",
                "text": (
                    "Dijkstra's shortest path algorithm finds shortest paths from a source vertex "
                    "to all vertices in a graph with non-negative edge weights using a min-heap priority queue."
                ),
            },
        )
        assert r_ing.status_code == 200, f"Step 1 ingest failed: {r_ing.text}"
        ing_data = r_ing.json()
        print("STEP_1_VAULT_INGEST_OK:", ing_data["filedIn"], ing_data["agents"])

        # Step 2: Student A (CR) pastes WhatsApp announcement -> extract -> publish
        r_ext = client.post(
            f"{API_URL}/api/tracker/extract",
            headers=h_a,
            json={
                "text": "Assalam o alaikum BCS-3A! CS2001 Data Structures Quiz 2 is scheduled for 2026-12-12 at 10:00 AM on Dijkstra and AVL trees.",
                "sectionId": "BSCS-3A-CS2001",
            },
        )
        assert r_ext.status_code == 200 and r_ext.json()["deadlines"], f"Step 2 extract failed: {r_ext.text}"
        dl = r_ext.json()["deadlines"][0]

        r_pub = client.post(
            f"{API_URL}/api/sections/BSCS-3A-CS2001/deadlines/publish",
            headers=h_a,
            json={
                "deadlines": [
                    {
                        "title": dl["title"],
                        "type": dl["type"],
                        "courseId": dl.get("courseId") or "CS2001",
                        "dueAt": dl["dueAt"],
                        "topics": dl.get("topics") or ["Dijkstra", "AVL"],
                    }
                ]
            },
        )
        assert r_pub.status_code == 200 and r_pub.json()["membersSynced"] >= 2, f"Step 2 publish failed: {r_pub.text}"
        print("STEP_2_CR_PUBLISH_OK: synced members =", r_pub.json()["membersSynced"])

        # Step 3: Student B checks calendar deadlines and weekly plan
        r_dl_b = client.get(f"{API_URL}/api/tracker/deadlines", headers=h_b)
        r_pl_b = client.get(f"{API_URL}/api/tracker/plan", headers=h_b)
        assert r_dl_b.status_code == 200 and len(r_dl_b.json()["deadlines"]) >= 1
        assert r_pl_b.status_code == 200 and len(r_pl_b.json()["plan"]["tasks"]) >= 1
        print("STEP_3_STUDENT_B_SYNC_OK:", len(r_dl_b.json()["deadlines"]), "deadlines,", len(r_pl_b.json()["plan"]["tasks"]), "tasks")

        # Step 4: Student B asks Study Tutor + takes 10-question quiz
        r_ask = client.post(
            f"{API_URL}/api/study/ask",
            headers=h_b,
            json={"question": "How do AVL rotations work?", "courseId": "CS2001"},
        )
        assert r_ask.status_code == 200 and r_ask.json()["sources"], f"Step 4 ask failed: {r_ask.text}"
        print("STEP_4A_TUTOR_OK: sources =", [s["title"] for s in r_ask.json()["sources"]])

        r_quiz = client.post(
            f"{API_URL}/api/study/quiz",
            headers=h_b,
            json={"mode": "generate", "courseId": "CS2001", "numQuestions": 10},
        )
        assert r_quiz.status_code == 200 and len(r_quiz.json()["quiz"]["questions"]) == 10, f"Step 4 quiz failed: {r_quiz.text}"
        quiz_id = r_quiz.json()["quiz"]["id"]
        r_score = client.post(
            f"{API_URL}/api/study/quiz",
            headers=h_b,
            json={"mode": "score", "quizId": quiz_id, "answers": [0] * 10},
        )
        assert r_score.status_code == 200
        print("STEP_4B_QUIZ_OK: 10 questions scored ->", r_score.json()["attempt"]["scorePct"], "%")

        # Step 5: Create group + Group Project Manager task split
        r_grp = client.post(
            f"{API_URL}/api/groups",
            headers=h_a,
            json={
                "name": "Demo Graph Visualizer",
                "sectionId": "BSCS-3A-CS2001",
                "memberEmails": ["ayesha.student@nu.edu.pk"],
                "dueAt": "2026-12-18",
            },
        )
        assert r_grp.status_code == 200, f"Step 5 group create failed: {r_grp.text}"
        gid = r_grp.json()["group"]["id"]
        r_split = client.post(
            f"{API_URL}/api/groups/{gid}/split",
            headers=h_a,
            json={"briefText": "Build a Python + HTML/CSS Dijkstra graph visualizer with step-by-step animation and test suite."},
        )
        assert r_split.status_code == 200 and len(r_split.json()["tasks"]) >= 2, f"Step 5 split failed: {r_split.text}"
        print("STEP_5_GROUP_SPLIT_OK:", len(r_split.json()["tasks"]), "tasks, risk =", r_split.json()["group"]["riskLevel"])

        # Step 6: Study Buddy Match + Connect with Student C (NED) + Study Room
        r_sug = client.get(f"{API_URL}/api/people/suggestions", headers=h_b)
        assert r_sug.status_code == 200 and len(r_sug.json()["suggestions"]) >= 1, f"Step 6 buddy failed: {r_sug.text}"
        r_conn = client.post(
            f"{API_URL}/api/social/connections/request",
            headers=h_b,
            json={"targetUid": "demo-student-c-ned"},
        )
        assert r_conn.status_code == 200
        conn_id = r_conn.json()["connection"]["id"]
        client.post(f"{API_URL}/api/social/connections/{conn_id}/accept", headers=h_c)
        r_join = client.post(f"{API_URL}/api/social/rooms/demo-dsa-prep/join", headers=h_b)
        assert r_join.status_code == 200
        r_msg = client.post(
            f"{API_URL}/api/social/rooms/demo-dsa-prep/messages",
            headers=h_b,
            json={"text": "Hey Sana! Ready to practice AVL & Dijkstra together!"},
        )
        assert r_msg.status_code == 200
        print("STEP_6_SOCIAL_ROOM_OK: connected FAST <-> NED and posted in study room")

        # Step 7: Activity Log shows agent runs
        runs_a = client.get(f"{API_URL}/api/agents/runs?limit=50", headers=h_a).json()["runs"]
        runs_b = client.get(f"{API_URL}/api/agents/runs?limit=50", headers=h_b).json()["runs"]
        agents_seen = {r["agent"] for r in (runs_a + runs_b)}
        print("STEP_7_ACTIVITY_LOG_OK: agents recorded =", sorted(agents_seen))
        assert len(agents_seen) >= 6


if __name__ == "__main__":
    run_demo()
    print("FULL_7_STEP_DEPLOYED_DEMO_PASSED")
