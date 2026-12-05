# lockedin

> **Your degree, locked in.**

An AI-powered academic and social platform that organizes a student's entire degree in one place, tracks every deadline automatically, and connects students across Karachi's tech universities to study together — powered by a coordinated team of **35 AI agents** built with **Google ADK** and **Gemini**.

---

## Documentation Index

| Document | Description |
| :--- | :--- |
| [01 — Product Requirements Document (PRD)](docs/01-PRD.md) | Problem, solution, vision, v1.0 scope (13 Karachi universities), roles, personas, 5 product modules, 14 user flows, success metrics, risks, and out-of-scope items. |
| [02 — System & Technical Architecture](docs/02-ARCHITECTURE.md) | Frontend, backend, Firebase, Cloud Run, Google ADK, Gemini, multi-tenancy, security model, repository blueprint, and environment configuration. |
| [03 — Data Model & API Specification](docs/03-DATA-MODEL-AND-API.md) | Complete Firestore collections, access rules, tenant isolation (`uniId`), and backend FastAPI routes. |
| [04 — AI Agents & Orchestration](docs/04-AI-AGENTS.md) | Full specification of all 35 agents across 7 functional groups (+ Core Orchestrator), MVP flags, and the 7 key agent chains. |
| [05 — Build Plan & Demo Script](docs/05-BUILD-PLAN.md) | Engineering rules, Hackathon MVP (Phases 0–8), 7-step Demo Script, and Full v1.0 Roadmap (Phases A–I). |

---

## Fit with DevFest Theme (Build, Secure, Scale)

| Theme | How `lockedin` meets it |
| :--- | :--- |
| **Build** | A multi-agent system built with Google ADK and Gemini, with event-driven agent chains and retrieval over each student's own material. |
| **Secure** | Verified university emails, role-based access (`Student`, `CR`, `University Admin`, `Platform Admin`), per-item visibility controls (`Private`, `Section`, `University`, `Public`), and safety agents (`Moderation`, `Privacy Guard`, `Academic Integrity`) that check content before it is shared. |
| **Scale** | Each university is a separate tenant (`uniId`), so new universities are added by configuration on serverless Google Cloud services (Cloud Run + Firebase). |

---

## Project Status

- **Completed:** Hackathon MVP Phases 0–8 (Setup, Tenants/Onboarding, Vault, Smart Tracker, Study Studio, Collaboration & Groups, Social Layer, Safety & Moderation, Cloud Run + Firebase Hosting Deployment, Demo Seed & End-to-End Demo)
- **Live Frontend (Firebase Hosting):** `https://lockedin-karachi-2026.web.app`
- **Live Backend (Cloud Run):** `https://lockedin-api-537643790748.asia-south1.run.app`
- **GCP / Firebase Project:** `lockedin-karachi-2026`
- **Source Specification:** `lockedin - PRD & Build Plan.pdf`
- **Repository:** `https://github.com/amnananaa/lockedin`

---

## Local Development Setup

### 1. Backend (Python FastAPI + Google ADK)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env with your GOOGLE_API_KEY and Firebase project settings
uvicorn app.main:app --reload --port 8000
```

Verify:
- Health check: `GET http://localhost:8000/api/health`
- Test ADK agent: `GET http://localhost:8000/api/agents/test`

### 2. Frontend (Vanilla HTML/CSS/JS — No Build Step)

```powershell
cd frontend
python -m http.server 5500
```

Open `http://localhost:5500` in your browser.


### 3. Tests

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m pytest
```

The suite uses in-memory Firestore and Storage fakes, stubbed agents, and a fake ADK model, so it needs no Firebase credentials or Gemini key.

### 4. Browser test harness (no Firebase project needed)

```powershell
cd backend
.\.venv\Scripts\python.exe -m tests.e2e.server
```

Open `http://localhost:8000/vault.html`. The harness serves the real frontend and API with fake Firebase modules, an in-memory database seeded with demo students (`alice`, `bob`, `carol`; switch with `localStorage.e2e_uid`), and deterministic agents. It trusts the user id in the bearer token, so it is for local testing only and must never be deployed.

### 5. Deploy rules and indexes

Phase 2 adds vault rules (`firebase/firestore.rules`, `firebase/storage.rules`) and the `chunks` vector indexes (`firebase/firestore.indexes.json`, 768 dimensions to match `EMBED_DIMENSIONS`). Deploy them with the Firebase CLI from the `firebase` folder:

```powershell
firebase deploy --only firestore:rules,firestore:indexes,storage
```
