# lockedin

> **Your degree, locked in.**

`lockedin` is an AI-powered, multi-tenant academic and social platform built for tech and computing students across Karachi's universities. It organizes a student's entire degree in one place, extracts and syncs every deadline automatically, powers grounded AI studying and group project coordination, and connects students across campuses — coordinated by an **Orchestrator** and a Google ADK + Gemini agent architecture. **14 MVP agents are implemented** (13 `LlmAgent` workflows plus the deterministic `Section Sync`); the wider 35-agent design in `docs/04-AI-AGENTS.md` is the roadmap, not shipped code.

---

## Live Deployment

| Component | Endpoint / Location |
| :--- | :--- |
| **Production app (Vercel Hobby)** | https://lockedin-khi.vercel.app (vanilla frontend + FastAPI backend, same origin, via Vercel Services) |
| **Health Check** | `GET https://lockedin-khi.vercel.app/api/health` |
| **Share link (Firebase Hosting redirect)** | https://lockedin-karachi-2026.web.app (redirects to the Vercel primary, same path preserved) |
| **Firebase Project (Spark free tier)** | `lockedin-karachi-2026` (Auth, Firestore, Storage) |
| **Source Repository** | https://github.com/abdulhayykhan/lockedin |
| **Current Build Status** | Hackathon MVP Complete (Phases 0-8 verified & deployed), `126` passing automated tests |

Production runs entirely on free tiers with no credit card: Vercel Hobby hosts the frontend and backend, Firebase Spark provides Auth, Firestore and Storage (files upload directly from the browser to Storage, 10 MB rules), Brevo SMTP sends the 6-digit sign-in codes, and Gemini runs on an unbilled Google AI Studio key with a Groq free-tier fallback. Cloud Run is retired (GCP billing is disabled) and Render is no longer used.

Honest free-tier limits: no card means no bill, not guaranteed uptime. If a quota runs out (Vercel Hobby usage, Firestore Spark reads/writes, Gemini rate limits, Brevo 300 emails/day), the affected feature stops until the quota resets instead of charging anything. LLM-backed routes are also rate limited per user (default 30 requests per 10 minutes) so one account cannot burn the shared free quota.

---

## Table of Contents

1. [Documentation Index](#documentation-index)
2. [Problem & Solution](#problem--solution)
3. [Fit with DevFest Theme (Build, Secure, Scale)](#fit-with-devfest-theme-build-secure-scale)
4. [Scope: 13 Supported Karachi Universities (v1.0)](#scope-13-supported-karachi-universities-v10)
5. [User Roles & Personas](#user-roles--personas)
6. [Product Modules & Implemented Features](#product-modules--implemented-features)
7. [AI Agents & Multi-Agent Chains](#ai-agents--multi-agent-chains)
8. [System Architecture & Security Model](#system-architecture--security-model)
9. [Repository Structure](#repository-structure)
10. [Complete Backend API Reference](#complete-backend-api-reference)
11. [Firestore Data Model & Security Rules](#firestore-data-model--security-rules)
12. [Environment & Configuration](#environment--configuration)
13. [Local Development, Testing & E2E Harness](#local-development-testing--e2e-harness)
14. [Deployment & Seeding](#deployment--seeding)
15. [7-Step Hackathon Demo Walkthrough](#7-step-hackathon-demo-walkthrough)

---

## Documentation Index

| Document | Contents |
| :--- | :--- |
| [docs/01-PRD.md](docs/01-PRD.md) | Complete Product Requirements Document: problem, vision, 13 universities, roles, personas, 5 product modules, 14 user flows, success metrics, risks, and v1.0 out-of-scope boundaries. |
| [docs/02-ARCHITECTURE.md](docs/02-ARCHITECTURE.md) | System architecture, frontend design system & ES module layout, FastAPI + Google ADK runtime, multi-tenancy, fail-closed security hardening, actual repository tree, and configuration. |
| [docs/03-DATA-MODEL-AND-API.md](docs/03-DATA-MODEL-AND-API.md) | Exhaustive Firestore collection schema, Firestore Security Rules summary, vector indexes, and all 53 implemented FastAPI endpoints. |
| [docs/04-AI-AGENTS.md](docs/04-AI-AGENTS.md) | Specification for all 35 AI agents across Core + 7 functional groups, mapping of all 14 implemented MVP agents to source files/schemas, and the 7 key agent chains. |
| [docs/05-BUILD-PLAN.md](docs/05-BUILD-PLAN.md) | Engineering rules, completed Hackathon MVP Phases 0–8 checklists, 7-step Demo Script, and Full v1.0 Roadmap (Phases A–I). |

---

## Problem & Solution

### The Problem
- **Scattered course material:** Slides, PDFs, whiteboard photos, notes, and past papers live across WhatsApp groups, Google Classroom, Drive, LMS portals, and personal phones.
- **Missed deadlines:** Quizzes, assignments, labs, and presentations are announced informally in multiple places.
- **Lost semester knowledge:** Material disappears when a semester ends instead of staying searchable for future courses, exams, or job prep.
- **Uneven group projects:** Assignment briefs lack clear task breakdowns and ownership.
- **Campus silos:** Students rarely connect with peers studying the same subjects in other sections or across Karachi universities.

### The `lockedin` Solution
- **Academic Vault:** Files, links, and notes organized by `University → Degree → Semester → Course → Week`, auto-filed with AI summaries, key points, flashcards, and 768-dimension Gemini embeddings.
- **Smart Tracker:** Deadlines extracted automatically from WhatsApp announcements, text, or screenshots into a shared section calendar, generating dynamic weekly study plans and reminders.
- **Study Studio:** Grounded `Study Tutor` with source citations, interactive `Quiz Generator` (with weak-topic tracking), and 14-day `Exam Prep` revision schedules.
- **Collaboration & Groups:** Section Spaces, Notes Hub with upvotes, Past Papers, and Group Assignment Workspaces with AI task splitting, skill-based ownership, risk flags, and nudges.
- **Social Layer:** Verified cross-university profiles, `Study Buddy Match`, connection requests, moderated feed, and cross-university topic study rooms with live chat.
- **Trust, Safety & Trace:** Domain-verified email-link auth, strict `uniId` tenant isolation, fail-closed `Moderation` on all shared content, and a transparent `agentRuns` activity log with **Undo**.

---

## Fit with DevFest Theme (Build, Secure, Scale)

| Theme | How `lockedin` delivers it |
| :--- | :--- |
| **Build** | Multi-agent system built with **Google ADK** (`LlmAgent`) and **Gemini** (`gemini-3.5-flash-lite`, `gemini-3.5-flash`, `gemini-embedding-001`), using Pydantic-validated structured outputs, event-driven chains, and retrieval over personal + shared section material. |
| **Secure** | Passwordless university email-link authentication (`email_verified == true` enforced in FastAPI), allowlisted university domains, 4-tier RBAC (`student`, `cr`, `university_admin`, `platform_admin`), strict Firestore & Storage security rules, fail-closed `Moderation` before anything leaves `Private`, and full `agentRuns` auditability with Undo. |
| **Scale** | Configuration-driven multi-tenancy (`uniId` on every document + `seed/universities.json`), serverless **Vercel** backend (same origin as the frontend) + **Firebase Spark** (Auth, Firestore, Storage, Hosting mirror), and shared section summaries written once for the entire class. |

---

## Scope: 13 Supported Karachi Universities (v1.0)

Defined in [`seed/universities.json`](seed/universities.json):

| ID | University | Allowed Email Domains | Demo Catalog Seeded |
| :--- | :--- | :--- | :---: |
| `fast-nuces` | FAST NUCES (Karachi) | `nu.edu.pk`, `khi.nu.edu.pk` | Yes |
| `ned-uet` | NED University of Engineering & Technology | `neduet.edu.pk`, `cloud.neduet.edu.pk` | Yes |
| `dawood-uet` | Dawood University of Engineering & Technology | `duet.edu.pk` | Config ready |
| `sir-syed-uet` | Sir Syed University of Engineering & Technology | `ssuet.edu.pk` | Config ready |
| `uok-ubit` | University of Karachi (UBIT) | `uok.edu.pk`, `ubit.edu.pk` | Config ready |
| `szabist` | SZABIST Karachi | `szabist.edu.pk`, `szabist.pk` | Config ready |
| `bahria-karachi` | Bahria University (Karachi Campus) | `bahria.edu.pk`, `student.bahria.edu.pk` | Config ready |
| `dha-suffa` | DHA Suffa University | `dsu.edu.pk` | Config ready |
| `maju` | Mohammad Ali Jinnah University (MAJU) | `jinnah.edu` | Config ready |
| `iqra` | Iqra University | `iqra.edu.pk`, `iuk.edu.pk` | Config ready |
| `hamdard` | Hamdard University | `hamdard.edu.pk` | Config ready |
| `iba-cs` | Institute of Business Administration (IBA CS) | `iba.edu.pk`, `khi.iba.edu.pk` | Config ready |
| `pnec-nust` | Pakistan Navy Engineering College (PNEC NUST) | `pnec.nust.edu.pk`, `nust.edu.pk` | Config ready |

Subdomains of an allowed domain are accepted too, so `name@students.duet.edu.pk` signs in to Dawood UET. Matching is on whole labels (`evilduet.edu.pk` does not match `duet.edu.pk`), and when two listed domains both fit, the most specific one decides the university.

---

## User Roles & Personas

### Roles
- **`student`:** Verified university student; owns personal vault, tracker, study tools, group workspaces, section participation, and social features.
- **`cr` (Class Representative):** Section lead; everything a student can do plus publishing confirmed section deadlines (`POST /api/sections/{section_id}/deadlines/publish`), resolving deadline conflicts, and pinning items in Section Space. Section-scoped: a CR only leads sections where they are `crUid` (or explicitly authorized).
- **`university_admin`:** Campus lead/staff; manages university catalog, sections, CR approvals, and university-level reports.
- **`platform_admin`:** `lockedin` team; adds universities, reviews escalated reports, and oversees platform-wide settings.

### Core Personas
- **Ayesha (3rd-sem BSCS, FAST):** Needs one calendar that fills itself from scattered WhatsApp announcements and notes.
- **Hamza (CR, NED):** Needs to paste an announcement once and push confirmed deadlines to every classmate's calendar and study plan.
- **Sana (Final-year BSAI, Dawood UET):** Needs a portfolio profile and cross-university peers for FYP and interview prep.
- **Ali (1st-sem BSSE, SZABIST):** Needs past papers, top-upvoted notes, and a structured study plan.

---

## Product Modules & Implemented Features

1. **Onboarding & Multi-Tenant Identity (`login.html`, `onboarding.html`, `dashboard.html`):**
   - Passwordless Firebase email-link sign-in gated by university domain allowlist (`POST /api/tenants/validate-email`).
   - Guided onboarding: degree, semester, section, course enrollment from the university catalog, inline custom course creation, and profile basics.
   - Automatic enrollment into course `Section Spaces` and the campus community (`uni-{uniId}`).

2. **Academic Vault (`vault.html`):**
   - Upload files (PDF, DOCX, PPTX, TXT, images) to tenant-scoped Cloud Storage (`tenants/{uniId}/users/{uid}/vault/...`), or add links and notes.
   - Runs the **Vault Ingest Chain**: `Orchestrator` → `Organizer` (course, week, title, tags, category) → `Outline Parser` (if course outline) or `Lecture Digest` (summary, key points, flashcards) → text extraction (`pypdf`, `python-docx`, `python-pptx`, inline Gemini multimodal) → chunking → 768-dim Gemini embeddings (`chunks`).
   - Tree browser (`Semester → Course → Week`), preview, move/rename, delete (cascading to chunks + Storage blob), visibility sharing (`private`, `section`, `university`, `public`), and **"Filed in …" Undo**.

3. **Smart Tracker (`calendar.html`, `dashboard.html`):**
   - `Deadline Tracker` extracts structured deadlines from pasted WhatsApp messages, files, or screenshots (`POST /api/tracker/extract`).
   - `Section Sync` supports CR direct publishing (`confirmed`), student deadline proposals (`unconfirmed`), **3-student confirmation promotion**, and automatic **date conflict flagging** + CR resolution.
   - `Planner` generates a 7-day actionable study plan prioritized by deadlines and `weakTopics`, with interactive task completion toggles.
   - `Reminder` creates prioritized in-app notifications; protected `POST /api/jobs/{name}` supports Cloud Scheduler runs (`planner`, `reminder`).

4. **Study Studio (`study.html`):**
   - `Study Tutor`: Grounded Q&A retrieving relevant passages across the student's vault and shared section/university material, returning answers with source citations (`itemId`, `title`, `courseId`, `week`, `excerpt`).
   - `Quiz Generator`: Generates multiple-choice quizzes (3–20 questions) and scores attempts, automatically recording weak topics (`<100%` missed topics) onto `users/{uid}.weakTopics`.
   - `Exam Prep`: Generates a day-by-day revision schedule (up to 14 days) plus a scorable 5-question daily prep quiz.

5. **Collaboration & Group Workspaces (`section.html`, `groups.html`):**
   - **Section Space:** Displays section-shared vault items, past papers, CR-pinned items, and **Notes Hub** with peer upvoting.
   - **Group Workspace:** Create teams, invite same-university classmates, upload or paste an assignment brief, split tasks by member skills (`Group Project Manager`), track deadline risk (`low`/`medium`/`high`), update task statuses (`todo`/`in_progress`/`done`), and nudge inactive members.

6. **Social Layer (`profile.html`, `people.html`, `feed.html`, `rooms.html`):**
   - **Profile:** Manage bio, skills, interests, goals, portfolio projects, and granular privacy (`public` / `university` / `private`).
   - **Study Buddy Match:** Cross-university AI matching respecting profile visibility and stripping private fields (`email`, `weakTopics`, `privacy`) from returned peer cards.
   - **Connections:** Send and accept connection requests across universities.
   - **Feed:** Create posts (`resource`, `question`, `achievement`, `event`), like, save, and comment.
   - **Study Rooms:** Create and join cross-university topic rooms with live chat.

7. **Trust, Safety & Trace (`activity.html`):**
   - **Fail-Closed `Moderation`:** Evaluates shared posts, comments, section notes, study rooms, room messages, public profile text, and vault shares beyond `private`:
     - `allow` → publishes item and logs run
     - `block` → rejects with `HTTP 400` and logs run
     - `escalate` → writes to `reports` for admin review and rejects with `HTTP 409`
     - Agent/API failure → fails closed with `HTTP 503` (nothing shared) and logs `status="failed"`
   - **Activity Log & Undo:** `activity.html` displays every `agentRuns` record with reversible actions (`vault.refile`, `vault.visibility`) via `POST /api/agents/runs/{run_id}/undo`.

---

## AI Agents & Multi-Agent Chains

All agents run in the FastAPI backend using **Google ADK (`LlmAgent`)** with strict **Pydantic `output_schema`** validation (`backend/app/agents/runtime.py`).

### Implemented MVP Agents (14 / 14)

| # | Agent | Module / File | Model Tier | Trigger |
| :---: | :--- | :--- | :--- | :--- |
| 1 | **Orchestrator** | `backend/app/agents/orchestrator.py` | `GEMINI_FAST_MODEL` | Vault ingest & event dispatch |
| 2 | **Organizer** | `backend/app/agents/organizer.py` | `GEMINI_FAST_MODEL` | File, link, or note ingested |
| 4 | **Lecture Digest** | `backend/app/agents/lecture_digest.py` | `GEMINI_FAST_MODEL` | Study material filed |
| 6 | **Outline Parser** | `backend/app/agents/outline_parser.py` | `GEMINI_FAST_MODEL` | Course outline uploaded |
| 8 | **Deadline Tracker** | `backend/app/agents/deadline_tracker.py` | `GEMINI_FAST_MODEL` | Announcement text / screenshot |
| 9 | **Planner** | `backend/app/agents/planner.py` | `GEMINI_PRO_MODEL` | Deadline synced / manual rebuild / job |
| 10 | **Reminder** | `backend/app/agents/reminder.py` | `GEMINI_FAST_MODEL` | Plan rebuilt / reminder job |
| 15 | **Study Tutor** | `backend/app/agents/study_tutor.py` | `GEMINI_PRO_MODEL` | Question asked in Study Studio |
| 16 | **Quiz Generator** | `backend/app/agents/quiz_generator.py` | `GEMINI_FAST_MODEL` | Quiz requested or Exam Prep |
| 17 | **Exam Prep** | `backend/app/agents/exam_prep.py` | `GEMINI_PRO_MODEL` | Target exam date set |
| 20 | **Section Sync** | `backend/app/agents/section_sync.py` | Deterministic + Rules | CR publish / student propose / confirm |
| 21 | **Group Project Manager** | `backend/app/agents/group_project_manager.py` | `GEMINI_PRO_MODEL` | Assignment brief split / nudge |
| 26 | **Study Buddy Match** | `backend/app/agents/study_buddy_match.py` | `GEMINI_FAST_MODEL` | `GET /api/people/suggestions` |
| 31 | **Moderation** | `backend/app/agents/moderation.py` | `GEMINI_FAST_MODEL` | Any share/post/comment/room/profile text |

*Agents #3, #5, #7, #11–#14, #18–#19, #22–#25, #27–#30, and #32–#35 are specified in [`docs/04-AI-AGENTS.md`](docs/04-AI-AGENTS.md) for the v1.0 roadmap (Phases A–I).*

---

## System Architecture & Security Model

```text
+-------------------------------------------------------------------+
|                         Student Browser                           |
|  Vanilla HTML, CSS, ES Modules + Firebase JS SDK v11.0.2 (CDN)    |
+-----------------+----------------------------------+--------------+
                  |                                  |
    Auth, Storage |                                  | HTTPS + Bearer
    uploads       |                                  | Firebase ID Token
                  v                                  v
+-------------------------------+  +--------------------------------+
|        Firebase (Spark)       |  |    Vercel (FastAPI + ADK)      |
| - Auth (Email-link verified)  |  | - auth.py (token + email_ver)  |
| - Firestore (asia-south1)     |<-| - 10 FastAPI routers (53 ops)  |
| - Vector Search (768-dim)     |->| - Orchestrator + 14 MVP agents |
| - Storage (tenant-isolated)   |  | - Fail-closed Moderation       |
| - Hosting (37 static assets)  |  +---------------+----------------+
+-------------------------------+                  |
                                                   | Prompts & Embeddings
                  +----------------+               v
                  | Vercel Schedules|-----> +------------------------+
                  | (X-Scheduler-  |       |       Gemini API       |
                  |  Secret)       |       | Fast / Pro / Embed     |
                  +----------------+       +------------------------+
```

### Key Security Guarantees
- **Verified Email Enforcement (`backend/app/auth.py`):** Every authenticated API request requires a valid Firebase ID token with `email` present and `email_verified === True` (`HTTP 403` otherwise).
- **Zero Client-Side Writes (`firebase/firestore.rules`):** All application collections disallow direct client writes; mutations pass through FastAPI where role, section membership, `uniId`, Pydantic validation, and `Moderation` are enforced.
- **Section & Tenant Isolation:** `vaultItems` with `visibility == "section"` and `notesHub` entries check `isSectionMember(uniId, sectionId)`; cross-university endpoints strictly scope queries to `userUniId()` unless explicitly `public`.
- **Safe Scheduled Jobs (`POST /api/jobs/{name}`):** Jobs refuse execution (`HTTP 403`) whenever `SCHEDULER_SECRET` is unset/short or mismatched, and continue processing remaining users if a single user fails (`failedUsers` + `processedUsers` reported).

---

## Repository Structure

```text
lockedin/
├── .firebaserc                         # Root Firebase project alias (lockedin-karachi-2026)
├── firebase.json                       # Root Firebase Hosting, Firestore, and Storage config
├── .gitignore                          # Excludes .env, .venv, caches, and admin keys
├── README.md                           # This comprehensive project guide
├── docs/
│   ├── 01-PRD.md                       # Product Requirements Document
│   ├── 02-ARCHITECTURE.md              # Technical & Security Architecture
│   ├── 03-DATA-MODEL-AND-API.md        # Firestore Data Model & API Reference
│   ├── 04-AI-AGENTS.md                 # 35 AI Agents & 7 Key Chains
│   └── 05-BUILD-PLAN.md                # Phases 0–8 (Done) & v1.0 Roadmap A–I
├── firebase/
│   ├── .firebaserc
│   ├── firebase.json
│   ├── firestore.rules                 # Multi-tenant & section-isolated security rules
│   ├── firestore.indexes.json          # 768-dim vector indexes for `chunks`
│   └── storage.rules                   # Tenant-scoped Cloud Storage upload rules
├── seed/
│   ├── universities.json               # All 13 Karachi v1.0 universities & domains
│   ├── seed_tenants.py                 # Seeds 13 unis + FAST/NED demo catalogs
│   ├── demo_seed.py                    # Seeds 3 demo students, sample files, room
│   └── verify_deployed_demo.py         # End-to-end 7-step live deployment verifier
├── frontend/
│   ├── index.html                      # SaaS homepage with 3D semester stack hero
│   ├── login.html                      # University email-link sign-in
│   ├── onboarding.html                 # Degree, semester, section, courses, profile
│   ├── dashboard.html                  # Today's tasks, deadlines, reminders, courses
│   ├── vault.html                      # Academic Vault tree, upload, preview, Undo
│   ├── calendar.html                   # Deadline extraction, CR publish, 7-day plan
│   ├── section.html                    # Section Space, shared material, Notes Hub
│   ├── groups.html                     # Group assignment workspace & AI task split
│   ├── study.html                      # Study Tutor, Quiz Generator, Exam Prep
│   ├── feed.html                       # Moderated social feed + comments
│   ├── people.html                     # Cross-uni Study Buddy Match & connections
│   ├── rooms.html                      # Cross-uni topic study rooms & live chat
│   ├── profile.html                    # Student profile, projects & privacy controls
│   ├── activity.html                   # Agent Activity Log (`agentRuns`) + Undo
│   ├── css/
│   │   ├── base.css                    # Ink/Paper/Highlighter/Indigo tokens + dark mode
│   │   ├── components.css              # App shell, cards, nav, forms, toasts, modals
│   │   └── pages/
│   │       ├── auth.css
│   │       ├── calendar.css
│   │       ├── dashboard.css
│   │       ├── home.css
│   │       ├── study.css
│   │       └── vault.css
│   └── js/
│       ├── lib/
│       │   ├── api.js                  # Authenticated fetch wrapper
│       │   ├── auth.js                 # Email-link sign-in & domain check
│       │   ├── firebase.js             # Firebase CDN init & API_BASE_URL
│       │   ├── format.js               # Safe date, label, and text formatting helpers
│       │   ├── guard.js                # Auth & onboarding route guard
│       │   └── ui.js                   # Theme switcher, toasts, app shell helpers
│       └── pages/
│           ├── activity.js
│           ├── calendar.js
│           ├── dashboard.js
│           ├── feed.js
│           ├── groups.js
│           ├── home.js
│           ├── login.js
│           ├── onboarding.js
│           ├── people.js
│           ├── profile.js
│           ├── rooms.js
│           ├── section.js
│           ├── study.js
│           └── vault.js
└── backend/
    ├── Dockerfile                      # Container image (legacy, not used in production)
    ├── .gcloudignore                   # Excludes .venv, .env, tests from Cloud Build
    ├── .env.example                    # Environment variable template
    ├── pytest.ini
    ├── requirements.txt
    ├── requirements-dev.txt
    ├── app/
    │   ├── main.py                     # FastAPI app, CORS allowlist, router mounting, health
    │   ├── config.py                   # Pydantic Settings
    │   ├── auth.py                     # Firebase ID token + email_verified + role/uniId
    │   ├── agents/                     # Orchestrator, runtime, runs + 13 MVP agent modules
    │   ├── models/                     # Pydantic schemas (tenant, vault, tracker, study, collaboration, social)
    │   ├── routers/                    # tenants, vault, tracker, study, sections, groups, social, agents
    │   └── services/                   # gemini, embeddings, chunking, text_extract, storage, vault_store, retrieval, tracker_service
    └── tests/
        ├── conftest.py                 # FastAPI TestClient + FakeFirestore + FakeStorage + stubs
        ├── fakes.py                    # In-memory Firestore & Storage implementations
        ├── pdf_fixture.py
        ├── e2e/                        # Local browser E2E harness with stubbed Firebase CDN
        ├── test_adk_runtime.py
        ├── test_collaboration_api.py
        ├── test_safety_api.py
        ├── test_security_fixes.py
        ├── test_services.py
        ├── test_social_api.py
        ├── test_study_api.py
        ├── test_tenants_api.py
        ├── test_tracker_api.py
        └── test_vault_api.py
```

---

## Complete Backend API Reference

All routes except `GET /api/health`, `GET /api/tenants/universities`, `POST /api/tenants/validate-email`, and `POST /api/jobs/{name}` require `Authorization: Bearer <Firebase ID Token>` with a verified university email.

### Health & Tenants & Onboarding
- `GET /api/health` - Health check
- `GET /api/tenants/universities` — List all 13 supported Karachi universities
- `POST /api/tenants/validate-email` — Validate email domain against university allowlist
- `GET /api/tenants/{uni_id}/catalog` — Get university metadata, courses, and sections (tenant-checked)
- `POST /api/onboarding/complete` — Save profile, create custom courses, join Section Spaces & uni community

### Academic Vault
- `POST /api/vault/ingest` — Run `Orchestrator` → `Organizer` → (`Outline Parser` | `Lecture Digest`) → chunk + embed
- `GET /api/vault/items` — List owned vault items, enrolled courses, and current semester
- `PATCH /api/vault/items/{item_id}` — Move (`courseId`/`week`) or rename item (syncs `chunks`)
- `PATCH /api/vault/items/{item_id}/visibility` — Share/unshare item (`private`/`section`/`university`/`public`); runs `Moderation` and logs undoable run
- `DELETE /api/vault/items/{item_id}` — Delete item, chunks, and Storage object

### Smart Tracker & Scheduled Jobs
- `POST /api/tracker/extract` — Extract structured deadlines from text, screenshot, or file (`Deadline Tracker`)
- `GET /api/tracker/deadlines` — List deadlines across user's enrolled sections
- `POST /api/sections/{section_id}/deadlines/publish` — CR publishes confirmed deadlines (`Section Sync` → `Planner` → `Reminder`)
- `POST /api/sections/{section_id}/deadlines/propose` — Student proposes unconfirmed deadline (flags conflicts)
- `POST /api/deadlines/{deadline_id}/confirm` — Confirm deadline (3 confirmations or CR confirm promotes to `confirmed`)
- `POST /api/deadlines/{deadline_id}/resolve` — CR resolves conflicting deadline
- `GET /api/tracker/plan` — Fetch weekly study plan
- `POST /api/tracker/plan/rebuild` — Rebuild weekly study plan & reminders (`Planner` + `Reminder`)
- `PATCH /api/tracker/plan/tasks/{task_id}` — Toggle task completion
- `GET /api/tracker/notifications` — List in-app reminders/notifications
- `POST /api/tracker/notifications/{notif_id}/read` — Mark notification as read
- `POST /api/jobs/{name}` - Protected scheduled job (`planner` | `reminder`, Vercel Schedules, header `X-Scheduler-Secret` or `Authorization: Bearer <CRON_SECRET>`)

### Study Studio
- `POST /api/study/ask` — Grounded Q&A with source citations (`Study Tutor`)
- `POST /api/study/quiz` — Generate quiz (`mode="generate"`) or score attempt (`mode="score"`) (`Quiz Generator`)
- `GET /api/study/quizzes` — List quizzes and recent attempts
- `POST /api/study/exam-prep` — Generate 14-day revision schedule + daily quiz (`Exam Prep`)
- `GET /api/study/exam-prep` — List active exam prep plans

### Collaboration (Section Space & Groups)
- `GET /api/sections` — List user's Section Spaces
- `GET /api/sections/{section_id}` — Get section metadata, shared material, past papers, and Notes Hub
- `POST /api/sections/{section_id}/notes` — Post to Notes Hub (moderated)
- `POST /api/sections/{section_id}/notes/{note_id}/upvote` — Toggle upvote on a note
- `POST /api/sections/{section_id}/items/{item_id}/pin` — CR pin/unpin shared item or note
- `POST /api/groups` — Create group workspace
- `GET /api/groups` — List user's groups
- `GET /api/groups/{group_id}` — Get group details, members, and tasks
- `POST /api/groups/{group_id}/invite` — Invite same-university student
- `POST /api/groups/{group_id}/split` — Split assignment brief into tasks (`Group Project Manager`)
- `PATCH /api/groups/{group_id}/tasks/{task_id}` — Update group task status or owner
- `POST /api/groups/{group_id}/nudge` — Nudge members with pending `todo` tasks

### Social & Study Rooms
- `GET /api/social/profile` — Get profile & contribution stats
- `PATCH /api/social/profile` — Update profile/projects/privacy (public text moderated)
- `GET /api/people/suggestions` — Cross-university `Study Buddy Match` suggestions (`?q=` search supported)
- `POST /api/social/connections/request` — Send connection request
- `POST /api/social/connections/{conn_id}/accept` — Accept connection request
- `GET /api/social/connections` — List connections
- `POST /api/social/posts` — Create moderated feed post
- `GET /api/social/posts` — List visible feed posts + comments
- `POST /api/social/posts/{post_id}/like` — Toggle like
- `POST /api/social/posts/{post_id}/save` — Toggle save
- `POST /api/social/posts/{post_id}/comment` — Add moderated comment
- `GET /api/social/rooms` — List cross-university study rooms
- `POST /api/social/rooms` — Create moderated study room
- `POST /api/social/rooms/{room_id}/join` — Join study room
- `GET /api/social/rooms/{room_id}/messages` — List room messages
- `POST /api/social/rooms/{room_id}/messages` — Post moderated room message

### Agent Activity Log & Undo
- `GET /api/agents/runs` — List user's `agentRuns` newest-first
- `POST /api/agents/runs/{run_id}/undo` — Undo `vault.refile` or `vault.visibility`

---

## Firestore Data Model & Security Rules

See [`docs/03-DATA-MODEL-AND-API.md`](docs/03-DATA-MODEL-AND-API.md) and [`firebase/firestore.rules`](firebase/firestore.rules) for the complete schema. Key collections:
- `universities`, `universities/{uniId}/courses`, `universities/{uniId}/sections`, `communities`
- `users`, `vaultItems`, `chunks` (768-dim vector indexed via [`firebase/firestore.indexes.json`](firebase/firestore.indexes.json))
- `deadlines`, `plans`, `notifications`
- `quizzes`, `quizAttempts`, `examPlans`
- `notesHub`, `groups` (+ `tasks`), `connections`, `posts` (+ `comments`), `rooms` (+ `messages`)
- `questions` (+ `answers`), `conversations` (+ `messages`), `reports`, `agentRuns`

---

## Environment & Configuration

### Backend (`backend/.env.example`)
| Variable | Default / Example | Description |
| :--- | :--- | :--- |
| `GOOGLE_API_KEY` | — | Gemini Developer API key (never committed) |
| `GEMINI_FAST_MODEL` | `gemini-3.5-flash-lite` | Fast model for filing, extraction, moderation, quizzes |
| `GEMINI_PRO_MODEL` | `gemini-3.5-flash` | Stronger model for planning, tutoring, exam prep, task splitting |
| `GEMINI_EMBED_MODEL` | `gemini-embedding-001` | Embedding model for vector search |
| `EMBED_DIMENSIONS` | `768` | Must match `firebase/firestore.indexes.json` |
| `MAX_UPLOAD_MB` | `10` | Max vault upload size read by backend (matches Storage rules) |
| `FIREBASE_PROJECT_ID` | `lockedin-karachi-2026` | Firebase / GCP project ID |
| `STORAGE_BUCKET` | `lockedin-karachi-2026.firebasestorage.app` | Cloud Storage bucket |
| `FRONTEND_ORIGIN` | `http://localhost:5500` | Extra comma-separated CORS origins, added to the built-in allowlist (production Vercel domain, Firebase mirror, localhost). Wildcards are ignored. |
| `LLM_RATE_LIMIT_REQUESTS` | `30` | Per-user budget for LLM-backed routes per window (`0` disables) |
| `LLM_RATE_LIMIT_WINDOW_SECONDS` | `600` | Rate-limit window in seconds |
| `SCHEDULER_SECRET` | — | 16+ char secret for `/api/jobs/{name}` (jobs refused if unset) |

### Frontend (`frontend/js/lib/firebase.js`)
- Public Firebase Web App config for `lockedin-karachi-2026` and `API_BASE_URL` switching automatically between `http://localhost:8000` (local), same-origin on Vercel production, and `https://lockedin-khi.vercel.app` from the Firebase Hosting mirror.

---

## Local Development, Testing & E2E Harness

### 1. Run Backend Locally
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Populate GOOGLE_API_KEY and SCHEDULER_SECRET in backend/.env
uvicorn app.main:app --reload --port 8000
```

### 2. Run Frontend Locally (No Build Step)
```powershell
cd frontend
python -m http.server 5500
```
Open `http://localhost:5500`.

### 3. Run Automated Test Suite (`126` tests)
```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m pytest -v
```
Tests run cleanly offline using in-memory `FakeFirestore`, `FakeStorage`, stubbed agents, and a fake ADK runtime (`backend/tests/conftest.py`, `backend/tests/fakes.py`).

### 4. Local Browser E2E Harness
```powershell
cd backend
.\.venv\Scripts\python.exe -m tests.e2e.server
```
Serves the real frontend + FastAPI backend on `http://localhost:8000` with stubbed Firebase JS modules (`alice`, `bob`, `carol` switchable via `localStorage.e2e_uid`). *For local testing only.*

---

## Deployment & Seeding

### Seed Tenants & Demo Data
```powershell
# Seed all 13 Karachi universities + FAST/NED demo catalogs
.\backend\.venv\Scripts\python.exe .\seed\seed_tenants.py

# Seed 3 demo students (CR, classmate, NED peer), sample notes, past papers, and study room
.\backend\.venv\Scripts\python.exe .\seed\demo_seed.py
```

### Deploy App (Vercel)
Production deploys automatically from the `main` branch through Vercel Git Integration (project `lockedin-app`, https://lockedin-khi.vercel.app). The frontend and FastAPI backend are hosted together via Vercel Services, and daily planner/reminder jobs run through Vercel Schedules. Backend functions are pinned to the `bom1` (Mumbai) region in `vercel.json`, next to Firestore in `asia-south1`. Required environment variables are set in the Vercel project (see `backend/.env.example`); never commit them.

### Deploy Frontend Mirror, Rules & Vector Indexes (Firebase)
```powershell
firebase deploy --only firestore:rules,firestore:indexes,storage,hosting --project lockedin-karachi-2026
```

---

## 7-Step Hackathon Demo Walkthrough

Automated verification script: [`seed/verify_deployed_demo.py`](seed/verify_deployed_demo.py)

1. **Student A (CR — `hamza.cr@nu.edu.pk`):** Ingests lecture material → `Organizer` + `Lecture Digest` file it into `CS2001 Data Structures › Week 6`, summarize, generate flashcards, and index chunks.
2. **CR Announcement → Calendar:** Pastes a WhatsApp announcement → `Deadline Tracker` extracts the deadline → CR publishes → `Section Sync`, `Planner`, and `Reminder` update the whole section.
3. **Student B (Same Section — `ayesha.student@nu.edu.pk`):** Sees the confirmed deadline on her calendar and an updated 7-day study plan.
4. **Study Tutor & 10-Question Quiz:** Student B asks `Study Tutor` a question (receives grounded answer with vault/section source citations) and takes + scores a 10-question quiz.
5. **Group Assignment Workspace:** Student A creates a group with Student B and splits an assignment brief via `Group Project Manager` into skill-matched tasks with risk assessment.
6. **Cross-University Social & Study Room:** Student B discovers Student C (`sana.ned@neduet.edu.pk`, NED UET) via `Study Buddy Match`, connects across campuses, and chats in the `Karachi DSA Prep Room`.
7. **Agent Activity Log:** Opening `activity.html` displays the full `agentRuns` audit trail across all triggered agents with one-click Undo on reversible actions.
