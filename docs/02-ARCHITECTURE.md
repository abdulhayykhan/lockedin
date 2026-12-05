# 02 — System & Technical Architecture

---

## 1. High-Level Architecture

`lockedin` uses a serverless, multi-tenant architecture on **Google Cloud** and **Firebase**:

```text
+-------------------------------------------------------------------+
|                         Student Browser                           |
|       Vanilla HTML, CSS, ES Modules + Firebase JS SDK v11.0.2     |
+-----------------+----------------------------------+--------------+
                  |                                  |
   Sign in,       |                                  | HTTPS API calls with
   Storage upload |                                  | verified Firebase ID token
                  v                                  v
+-------------------------------+  +--------------------------------+
|           Firebase            |  |   Cloud Run (FastAPI + ADK)    |
| - Auth (email-link verified)  |  | - auth.py (token + email_ver)  |
| - Firestore (data + vectors)  |<-| - 8 domain routers (53 ops)    |
| - Storage (tenant-isolated)   |->| - Orchestrator + 13 MVP agents |
| - Hosting (37 static assets)  |  | - Fail-closed Moderation       |
+-------------------------------+  +---------------+----------------+
                                                   |
                                                   | Prompts & embeddings
                  +----------------+               v
                  | Cloud Scheduler|-----> +------------------------+
                  | (Daily/Weekly) |       |       Gemini API       |
                  +----------------+       | Fast / Pro / Embed     |
                                           +------------------------+
```

**Core Principle:** All mutations and AI operations flow through the Cloud Run FastAPI backend (`auth.py` + Pydantic validation + Google ADK agents + `Moderation`), while Firestore and Storage Security Rules enforce tenant (`uniId`), section membership, and read-only client boundaries directly at the database and storage layer.

---

## 2. Frontend Architecture & Design System

- **Stack:** Vanilla HTML, CSS, and JavaScript (ES Modules) — **no frameworks, no build step, no `npm` on the frontend**.
- **Hosting:** Firebase Hosting (`https://lockedin-karachi-2026.web.app`, 37 files deployed from `frontend/`).
- **SDK:** Firebase JavaScript SDK v11.0.2 loaded from `https://www.gstatic.com/firebasejs/11.0.2/...` for Authentication, Firestore, and Storage.
- **Design System (`frontend/css/base.css`, `components.css`, `pages/*.css`):**
  - **Typography:** `Atkinson Hyperlegible Next` (UI) and `Bricolage Grotesque` (display headings).
  - **Palette:** Ink (`#17153B`), Paper (`#F4F5FA`), Highlighter (`#FFD43B`), and Indigo (`#4F46E5`), with light and dark theme switching (`data-theme="dark"` persisted in `localStorage`).
  - **Mobile-First:** Single-column mobile base scaling into responsive desktop app shell (sidebar + mobile tab bar), 44px minimum touch targets, skip links, and accessible toast notifications.
- **Shared Frontend Modules (`frontend/js/lib/`):**
  - `firebase.js` — Public Firebase config and `API_BASE_URL` (`http://localhost:8000` locally, `https://lockedin-api-537643790748.asia-south1.run.app` in production).
  - `auth.js` — University domain pre-check + passwordless email-link sign-in/sign-out helpers.
  - `api.js` — Attaches `Authorization: Bearer <Firebase ID Token>` to every backend call.
  - `format.js` — Date, label, and safe formatting helpers.
  - `ui.js` — Theme toggle, toasts with optional Undo action buttons, app shell navigation, HTML escaping.
  - `guard.js` — Route guard redirecting signed-out users to `login.html` and non-onboarded users to `onboarding.html`.

---

## 3. Backend Architecture

- **Stack:** Python 3.12+ and FastAPI (`backend/app/main.py`) deployed on **Google Cloud Run** (`asia-south1`).
- **Authentication & Verified Email Enforcement (`backend/app/auth.py`):**
  - Verifies each request's Firebase ID token via `firebase_admin.auth.verify_id_token`.
  - Requires `email` and `email_verified === True` (`HTTP 403` if unverified).
  - Loads `role` and `uniId` from `users/{uid}`.
- **Agent Framework (Google ADK — `backend/app/agents/runtime.py`):**
  - Each AI agent is built with `build_structured_agent(...)` (`LlmAgent` with `output_schema` and `output_key="result"`) and executed via `run_structured_agent(...)` with `InMemorySessionService` + `Runner`.
  - All agent outputs are validated against **Pydantic schemas** before anything is written to Firestore.
- **Multimodal & Vector Search (`backend/app/services/`):**
  - `text_extract.py` extracts text from PDF (`pypdf`), DOCX (`python-docx`), PPTX (`python-pptx`), and plain text; `gemini.py` & ADK pass supported PDFs and images inline to Gemini.
  - `chunking.py` splits text with overlap caps; `embeddings.py` generates **768-dimension** vectors via `gemini-embedding-001` matching `firebase/firestore.indexes.json`.
  - `retrieval.py` queries accessible personal + section/university items (strictly checking `sectionId in user.sectionIds`) using cosine similarity + keyword scoring.
- **Model Routing (`backend/app/config.py`):**
  - `GEMINI_FAST_MODEL` (`gemini-3.5-flash-lite`) for filing, digesting, outline parsing, deadline extraction, quiz generation, buddy matching, and moderation.
  - `GEMINI_PRO_MODEL` (`gemini-3.5-flash`) for weekly planning, grounded tutoring, exam prep, and group task splitting.
- **Scheduled Jobs:** `POST /api/jobs/{name}` (`planner`, `reminder`) authenticated via constant-time `X-Scheduler-Secret` check (refuses all requests while `SCHEDULER_SECRET` is unset).

---

## 4. Security & Multi-Tenancy Model

1. **Tenant Isolation:** Every Firestore document stores `uniId`. Security rules (`firebase/firestore.rules`) and FastAPI route guards isolate tenants and verify section membership (`isSectionMember(uniId, sectionId)`).
2. **Email Domain Verification:** Sign-up validates domains against the `universities` collection (`seed/universities.json`) and enforces `email_verified === True` in `auth.py`.
3. **Role-Based Access Control (RBAC):** `student`, `cr`, `university_admin`, `platform_admin`. CR powers are scoped strictly to sections where the user is `crUid`.
4. **Fail-Closed Moderation (`backend/app/agents/moderation.py`):** Every item shared beyond `private` (vault share, feed post, comment, section note, study room, room message, public profile text) runs `Moderation` before persistence. `block` returns `400`, `escalate` logs a `reports` doc and returns `409`, and agent outages return `503` without publishing.
5. **Privacy Stripping:** `users/{uid}` is readable only by its owner in Firestore; cross-user peer cards omit `email`, `weakTopics`, `sectionIds`, and `privacy`.
6. **Auditability & Undo (`backend/app/agents/runs.py`):** Every agent execution records an `agentRuns` entry; `vault.refile` and `vault.visibility` support one-click Undo.

---

## 5. Actual Repository Structure

```text
lockedin/
├── .firebaserc
├── firebase.json
├── .gitignore
├── README.md
├── lockedin - PRD & Build Plan.pdf
├── docs/
│   ├── 01-PRD.md
│   ├── 02-ARCHITECTURE.md
│   ├── 03-DATA-MODEL-AND-API.md
│   ├── 04-AI-AGENTS.md
│   └── 05-BUILD-PLAN.md
├── firebase/
│   ├── .firebaserc
│   ├── firebase.json
│   ├── firestore.rules
│   ├── firestore.indexes.json
│   └── storage.rules
├── seed/
│   ├── universities.json
│   ├── seed_tenants.py
│   ├── demo_seed.py
│   └── verify_deployed_demo.py
├── frontend/
│   ├── index.html, login.html, onboarding.html, dashboard.html
│   ├── vault.html, calendar.html, section.html, groups.html
│   ├── study.html, feed.html, people.html, rooms.html
│   ├── profile.html, activity.html
│   ├── css/ (base.css, components.css, pages/{auth,calendar,dashboard,home,study,vault}.css)
│   └── js/
│       ├── lib/ (api.js, auth.js, firebase.js, format.js, guard.js, ui.js)
│       └── pages/ (14 page modules matching the 14 HTML screens)
└── backend/
    ├── Dockerfile, .gcloudignore, .env.example, pytest.ini
    ├── requirements.txt, requirements-dev.txt
    ├── app/
    │   ├── main.py, config.py, auth.py
    │   ├── agents/ (orchestrator, runtime, runs, organizer, lecture_digest, outline_parser,
    │   │            deadline_tracker, section_sync, planner, reminder, study_tutor,
    │   │            quiz_generator, exam_prep, group_project_manager, study_buddy_match, moderation)
    │   ├── models/ (tenant, vault, tracker, study, collaboration, social)
    │   ├── routers/ (tenants, vault, tracker, study, sections, groups, social, agents)
    │   └── services/ (gemini, embeddings, chunking, text_extract, storage, vault_store, retrieval, tracker_service)
    └── tests/ (conftest.py, fakes.py, pdf_fixture.py, e2e/, 10 pytest test suites)
```

*Planned v1.0 screens not yet needed in MVP (`course.html`, `messages.html`, `admin.html`) remain in the v1.0 roadmap (`docs/05-BUILD-PLAN.md`).*

---

## 6. Configuration & Environment Variables

### Backend (`backend/.env` — never committed; template in `backend/.env.example`)
| Variable | Default / Example | Purpose |
| :--- | :--- | :--- |
| `GOOGLE_API_KEY` | — | Gemini Developer API key for ADK & embeddings |
| `GEMINI_FAST_MODEL` | `gemini-3.5-flash-lite` | Fast Gemini model ID |
| `GEMINI_PRO_MODEL` | `gemini-3.5-flash` | Pro/reasoning Gemini model ID |
| `GEMINI_EMBED_MODEL` | `gemini-embedding-001` | Embedding model ID |
| `EMBED_DIMENSIONS` | `768` | Vector size matching `firestore.indexes.json` |
| `MAX_UPLOAD_MB` | `20` | Maximum uploaded file size processed by backend |
| `FIREBASE_PROJECT_ID` | `lockedin-karachi-2026` | Firebase / GCP project ID |
| `STORAGE_BUCKET` | `lockedin-karachi-2026.firebasestorage.app` | Cloud Storage bucket name |
| `FRONTEND_ORIGIN` | `http://localhost:5500` | Allowed CORS origins (comma-separated) |
| `SCHEDULER_SECRET` | — | 16+ char secret for `/api/jobs/{name}` (jobs refused while unset) |

### Frontend (`frontend/js/lib/firebase.js`)
- Public Firebase config (`apiKey`, `authDomain`, `projectId`, `storageBucket`, `messagingSenderId`, `appId`) and `API_BASE_URL` pointing to `http://localhost:8000` locally or `https://lockedin-api-537643790748.asia-south1.run.app` on Firebase Hosting.
