# 02 — System & Technical Architecture

---

## 1. High-Level Architecture

`lockedin` uses a serverless, multi-tenant architecture on **Google Cloud** and **Firebase**:

```text
+-------------------------------------------------------------------+
|                         Student Browser                           |
|       Vanilla HTML, CSS, ES Modules + Firebase JS SDK (CDN)       |
+-----------------+----------------------------------+--------------+
                  |                                  |
   Sign in, CRUD, |                                  | API calls with
   realtime, push |                                  | Firebase ID token
                  v                                  v
+-------------------------------+  +--------------------------------+
|           Firebase            |  |   Cloud Run (FastAPI + ADK)    |
| - Auth (email link sign-in)   |  | - Token check (role & tenant)  |
| - Firestore (data + vectors)  |<-| - API routes                   |
| - Storage (uploaded files)    |->| - Orchestrator agent           |
| - Cloud Messaging (web push)  |  | - 35 agents in 7 groups        |
| - Hosting (frontend pages)    |  +---------------+----------------+
+-------------------------------+                  |
                                                   | Prompts & tool calls
                  +----------------+               v
                  | Cloud Scheduler|-----> +------------------------+
                  | (Daily/Weekly) |       |       Gemini API       |
                  +----------------+       | Fast & Pro & Embed     |
                                           +------------------------+
```

**Core Principle:** The browser reads and writes everyday data in Firebase directly under Firestore/Storage security rules. Anything requiring AI goes to the Cloud Run FastAPI backend, where Google ADK agents read and write Firebase through their tools.

---

## 2. Frontend Architecture

- **Stack:** Vanilla HTML, CSS, and JavaScript (ES Modules) — **no frameworks, no build step, no `npm` on the frontend**.
- **Hosting:** Firebase Hosting.
- **SDK:** Firebase JavaScript SDK loaded from the official CDN for Authentication, Firestore reads/writes, realtime listeners, Storage uploads, and Cloud Messaging (web push).
- **Page Structure:** One HTML page per screen, one JS module per page, and shared utilities in `frontend/js/lib/`:
  - `firebase.js` — Public Firebase config and `API_BASE_URL`.
  - `auth.js` — Email link sign-in/sign-out helpers.
  - `api.js` — Attaches the user's Firebase ID token (`Authorization: Bearer <token>`) to every backend request.
  - `ui.js` — Shared UI components, toasts, modals, theme toggle.
  - `guard.js` — Route guard redirecting signed-out users to `login.html` and incomplete profiles to `onboarding.html`.
- **Styling:** Mobile-first layout using CSS Grid and Flexbox; light and dark themes via CSS variables (`base.css`, `components.css`, `pages/`).

---

## 3. Backend Architecture

- **Stack:** Python + FastAPI deployed on **Google Cloud Run**.
- **Authentication & Tenant Context:** `auth.py` verifies each request's Firebase ID token via Firebase Admin SDK and loads the user's `role` and `uniId` (tenant).
- **Agent Framework (Google ADK):**
  - Every agent is an `LlmAgent` with dedicated instructions and tools.
  - The **Orchestrator** is the root agent; multi-step chains use `SequentialAgent` and `ParallelAgent`.
  - All agent outputs are validated against **Pydantic schemas** before saving to Firestore.
- **Multimodal & Search:**
  - **Gemini** reads PDFs, slides, and images directly (no separate OCR pipeline required).
  - **Semantic Search** uses Gemini embeddings stored in Firestore with Firestore Vector Search (`chunks` collection).
- **Model Routing:** Configurable model selection per task — a fast Gemini model (`GEMINI_FAST_MODEL`) for filing, tagging, and moderation; a stronger model (`GEMINI_PRO_MODEL`) for planning, tutoring, and exam prep.
- **Scheduled Jobs:** **Google Cloud Scheduler** calls protected `/api/jobs/{name}` routes (authenticated via `SCHEDULER_SECRET`) for daily and weekly runs (`Planner`, `Reminder`, `Section Digest`, `Opportunity Scout`, `Campus Insights`).

---

## 4. Security & Multi-Tenancy Model

1. **Tenant Isolation:** Every Firestore document stores `uniId`. Security rules enforce that users only read/write data within their university tenant and only access sections they belong to.
2. **Email Domain Verification:** Sign-up via Firebase email link checks the domain against `universities.json` / `universities` collection; unlisted domains are rejected.
3. **Role-Based Access Control (RBAC):** `Student`, `CR`, `University Admin`, and `Platform Admin` permissions enforced in both Firestore rules and FastAPI dependencies.
4. **Visibility Controls:** Every `vaultItem` and shared item defaults to `Private` (`Private | Section | University | Public`).
5. **Human-in-the-Loop:** Agents suggest actions (extracted deadlines, group task splits, profile updates); students/CRs confirm before publishing to others.
6. **Auditability & Undo:** Every agent run writes a record to `agentRuns` with input/output summaries and undo metadata.
7. **Data Control:** Students can export or delete all their data.

---

## 5. Repository Structure Blueprint

```text
lockedin/
├── frontend/
│   ├── index.html              # Landing page
│   ├── login.html              # Sign up and sign in
│   ├── onboarding.html         # Degree, semester, section, courses, profile
│   ├── dashboard.html          # Today, deadlines, updates
│   ├── vault.html              # Semesters, courses, weeks, files
│   ├── course.html             # Course page: material, deadlines, Q&A, study
│   ├── calendar.html           # Unified academic calendar
│   ├── section.html            # Section space, notes hub, past papers
│   ├── groups.html             # Group assignment workspace
│   ├── study.html              # Tutor chat, quizzes, exam prep
│   ├── feed.html               # Social & community feed
│   ├── profile.html            # Student profile & portfolio
│   ├── people.html             # Search, study buddy suggestions, connections
│   ├── rooms.html              # Cross-university study rooms
│   ├── messages.html           # 1-to-1 and group chat
│   ├── activity.html           # Agent activity log + Undo
│   ├── admin.html              # University and Platform Admin console
│   ├── css/
│   │   ├── base.css
│   │   ├── components.css
│   │   └── pages/
│   └── js/
│       ├── lib/
│       │   ├── firebase.js
│       │   ├── auth.js
│       │   ├── api.js
│       │   ├── ui.js
│       │   └── guard.js
│       └── pages/
├── backend/
│   ├── app/
│   │   ├── main.py             # FastAPI app, CORS, router mounting
│   │   ├── auth.py             # Firebase ID token verification, role & tenant loader
│   │   ├── routers/            # vault, tracker, study, sections, groups, social, admin, agents
│   │   ├── agents/             # orchestrator.py and one file per agent
│   │   ├── tools/              # Firestore, Storage, calendar, notification, search tools
│   │   ├── services/           # gemini.py, embeddings.py, notify.py, scheduler.py
│   │   └── models/             # Pydantic schemas
│   ├── Dockerfile
│   ├── requirements.txt
│   └── .env.example
├── firebase/
│   ├── firebase.json
│   ├── firestore.rules
│   ├── storage.rules
│   └── firestore.indexes.json
├── seed/
│   ├── universities.json       # All 13 v1.0 universities & email domains
│   └── demo_seed.py            # Demo seed script (2 unis, 3 students, sample files)
└── README.md
```

---

## 6. Configuration & Environment Variables

### Backend (`backend/.env` — never committed; template in `backend/.env.example`)
| Variable | Purpose |
| :--- | :--- |
| `GOOGLE_API_KEY` | Gemini API key used by Google ADK and embedding services |
| `GEMINI_FAST_MODEL` | Fast Gemini model ID (filing, tagging, moderation) |
| `GEMINI_PRO_MODEL` | Stronger Gemini model ID (planning, tutoring, exam prep) |
| `GEMINI_EMBED_MODEL` | Gemini embedding model ID for vector search |
| `FIREBASE_PROJECT_ID` | Target Firebase / GCP project ID |
| `STORAGE_BUCKET` | Firebase Cloud Storage bucket name |
| `FRONTEND_ORIGIN` | Allowed CORS origin for the Firebase Hosting frontend |
| `SCHEDULER_SECRET` | Shared secret header for Cloud Scheduler `/api/jobs/{name}` calls |

### Frontend (`frontend/js/lib/firebase.js`)
- Holds the public Firebase web app configuration (`apiKey`, `authDomain`, `projectId`, `storageBucket`, `messagingSenderId`, `appId`) and `API_BASE_URL` pointing to the Cloud Run service.
