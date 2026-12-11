# 05 — Build Plan & Demo Script

The project is built in two stages: the **Hackathon MVP (Phases 0–8 — Complete & Deployed)** followed by the **Full v1.0 Roadmap (Phases A–I)**. Each phase ends with a runnable, verifiable increment.

> Historical note: the demo seed content described in this plan was removed on 2026-12-11. Production now starts clean with no demo students or sample content, all 13 universities are config-ready, and Dawood University of Engineering & Technology (DUET) is the phase-1 pilot university.

---

## 1. Engineering Rules

- **Frontend:** Vanilla HTML, CSS, and JavaScript only. No frameworks, no build step, no `npm` on the frontend.
- **Modules & SDK:** Use ES modules and load the Firebase JavaScript SDK from the official CDN.
- **Page Structure:** One HTML page per screen, one JS module per page, shared utilities in `frontend/js/lib/`.
- **Backend:** Python with FastAPI and Google ADK. All agent logic lives in the backend.
- **Security Boundary:** The frontend never calls Gemini directly; it calls the FastAPI backend with the user's verified Firebase ID token.
- **Observability:** Every agent run writes one record to `agentRuns` (`agent`, `inputSummary`, `outputSummary`, `status`, `createdAt`, `undo`).
- **Secrets:** Stored in environment variables only. Commit `.env.example`, never `.env`.
- **Multi-Tenancy:** Every university's data is always read and written under its `uniId`.

---

## 2. Hackathon MVP (Phases 0–8) — Complete

### Phase 0: Setup
- [x] Create the repository structure with `README.md`.
- [x] Set up the Firebase project: Authentication, Firestore, Storage, Hosting, and Cloud Messaging.
- [x] Set up the FastAPI app with `/api/health`, CORS for the frontend, and Firebase Admin SDK.
- [x] Add Google ADK and the Gemini API key; run one test agent.
- [x] Add `.env.example` and run instructions for frontend and backend.

### Phase 1: Sign Up, Tenants & Onboarding
- [x] Create `seed/universities.json` with all 13 v1.0 universities and their email domains.
- [x] Seed 2 universities fully for the demo: departments, degrees, courses, and sections.
- [x] Implement email-link sign-up; reject domains not in the list.
- [x] Build `onboarding.html`: degree, semester, section, courses, profile basics.
- [x] Auto-join the user to Section Spaces and their university community.
- [x] Write initial Firestore and Storage security rules (tenant and section checks).

### Phase 2: Vault & First Agents
- [x] Build `vault.html`: `semester → course → week` tree, upload, preview, move, delete.
- [x] Upload files to Firebase Storage, then call `POST /api/vault/ingest`.
- [x] Implement `Orchestrator` with `agentRuns` activity logging.
- [x] Implement `Organizer`, `Lecture Digest`, and `Outline Parser` agents.
- [x] Split text into chunks, generate Gemini embeddings, and store in `chunks` for search.
- [x] Display *"Filed in …"* toast/banner with an **Undo** action.

### Phase 3: Tracker
- [x] Implement `Deadline Tracker` (text, screenshot, or file in → structured deadlines out).
- [x] Implement `Section Sync` (CR publish, 3-student confirm, conflict flag).
- [x] Implement `Planner` (weekly plan from deadlines and workload).
- [x] Implement `Reminder` (web push and in-app notifications).
- [x] Build `calendar.html` and dashboard widgets (`dashboard.html`).

### Phase 4: Study
- [x] Implement `Study Tutor` (answers with source citations from student's & section's material).
- [x] Implement `Quiz Generator` (create, take, and score a quiz).
- [x] Implement `Exam Prep` (revision plan and daily quiz for an exam date).

### Phase 5: Collaboration
- [x] Build `section.html`: shared material, pinned items, Notes Hub with upvotes.
- [x] Build `groups.html`: create group, invite members, upload brief.
- [x] Implement `Group Project Manager`: task split, owners, nudges, risk flag.

### Phase 6: Social
- [x] Build `profile.html`: details, skills, projects, badges, stats, privacy settings.
- [x] Implement Connections: request, accept, list.
- [x] Build `feed.html`: post, like, comment, save.
- [x] Implement `Study Buddy Match` on `people.html`.
- [x] Build `rooms.html`: cross-university study rooms with live chat.

### Phase 7: Safety & Trace
- [x] Enforce `Moderation` agent on every shared item and post.
- [x] Build `activity.html`: display `agentRuns` log with **Undo** where possible.
- [x] Final pass on Firestore and Storage security rules for every collection.

### Phase 8: Deploy & Demo
- [x] Deploy backend to Google Cloud Run and frontend to Firebase Hosting.
- [x] Build `seed/demo_seed.py`: 2 universities, 3 students (2 in the same section, 1 at the other university), sample files, and past papers.
- [x] Run the full 7-step demo script end-to-end on the deployed app (`seed/verify_deployed_demo.py`).

### Post-Phase 8 Security & UI Polish (Commits `9828b07`, `1fdae2a`)
- [x] Enforce `email_verified === True` in `backend/app/auth.py` and fail-closed `Moderation` across comments, rooms, room messages, profile text, notes, posts, and vault shares.
- [x] Harden Firestore rules (`users` owner-only read, `isSectionMember` checks on `vaultItems` and `notesHub`), deadline date validation, section-scoped CR checks, and `SCHEDULER_SECRET` enforcement.
- [x] Upgrade UI to mobile-first Ink/Paper/Highlighter/Indigo design system with 3D SaaS landing page (`index.html`).
- [x] Full regression suite passing (`82` tests in `backend/tests/`).

---

## 3. Hackathon Demo Script (7 Steps)

Automated verification: `python seed/verify_deployed_demo.py` against `https://lockedin-karachi-2026.web.app` and `https://lockedin-api-537643790748.asia-south1.run.app`.

1. **Log in as Student A (CR — `hamza.cr@nu.edu.pk`):** Upload lecture slides; show them automatically filed, summarized, and turned into flashcards.
2. **Paste a WhatsApp announcement:** Show the extracted deadlines and tap **Publish**.
3. **Switch to Student B (`ayesha.student@nu.edu.pk`, same section):** Verify the deadline appears on Student B's calendar and their weekly plan has updated.
4. **Study & Quiz (Student B):** Ask `Study Tutor` a question and show the answer with source citations; take a 10-question quiz.
5. **Group Work:** Create a group, upload/paste an assignment brief, and show `Group Project Manager`'s task split.
6. **Cross-University Social:** Open `Study Buddy Match`, connect with **Student C (`sana.ned@neduet.edu.pk`)** from NED UET, and join `Karachi DSA Prep Room`.
7. **Agent Traceability:** Open `activity.html` to show every agent run behind the demo.

---

## 4. Full v1.0 Roadmap (Phases A–I)

- **Phase A — Vault, complete:** `Version Keeper`, `Link Curator`, `Vault Search` agents; audio/video lecture support; past semester archive.
- **Phase B — Tracker, complete:** `Clash Detector`, `Attendance Watch`, `GPA Advisor`, `Semester Wrap-up` agents; semester report page.
- **Phase C — Study, complete:** `Weak Topic Finder`, `Past Paper Analyst` agents; Past Papers Bank with topic frequency.
- **Phase D — Collaboration, complete:** `Section Digest`, `Doubt Resolver`, `Notes Ranker` agents; Peer Q&A (`course.html`) with best answers and topic packs.
- **Phase E — Social, complete:** `Profile Builder`, `Feed Curator`, `Study Room Host`, `Community Agent`, `Opportunity Scout` agents; direct messaging (`messages.html`), communities, events board, reputation & leaderboards.
- **Phase F — Trust and safety, complete:** `Privacy Guard` and `Academic Integrity` agents; reporting UI flow to University Admin and Platform Admin; data export and account deletion.
- **Phase G — Integrations:** `Inbox Agent` with Google Classroom and Gmail; two-way Google Calendar sync.
- **Phase H — All universities:** Admin console (`admin.html`) for catalogs, sections, and CR approvals; onboard all 13 v1.0 universities; `Campus Insights` agent for University Admins.
- **Phase I — Launch readiness:** Load testing, monitoring, error alerts; per-user cost limits for agent runs; mobile layout check on every page; installable web app (PWA).
