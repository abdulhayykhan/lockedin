# 03 — Firestore Data Model & Backend API Specification

---

## 1. Firestore Data Model

Every document stores `uniId` so Firestore Security Rules can isolate each university's data.

| Collection | Holds | Who Can Read |
| :--- | :--- | :--- |
| `universities` | Name, email domains, departments, degrees | Any signed-in user |
| `universities/{uniId}/courses` | Course catalog for that university | Members of that university (`uniId`) |
| `universities/{uniId}/sections` | Course, semester, CR, member list | Section members |
| `users` | Profile, role, university (`uniId`), degree, semester, sections, privacy settings | The owner; others according to privacy settings |
| `vaultItems` | File, link, or note; course, week, tags, summary, flashcards, visibility (`Private` default) | The owner, then by visibility (`Section`, `University`, `Public`) |
| `chunks` | Text chunks with Gemini vector embeddings, linked to a `vaultItem` | Backend only (Admin SDK) |
| `deadlines` | Type, course, section, due time, status (`Unconfirmed`/`Confirmed`), confirmations, source | Section members |
| `plans` | Weekly study plan and daily tasks | The owner |
| `quizzes`, `quizAttempts` | Questions, answers, scores, weak topics | The owner |
| `groups` (+ `tasks` subcollection) | Members, brief, tasks, owners, progress | Group members |
| `questions` (+ `answers` subcollection) | Peer Q&A per course | By visibility |
| `posts` (+ `comments` subcollection) | Feed posts, likes, saves | By visibility |
| `connections` | Connection requests and accepted connections | The two students |
| `rooms` (+ `messages` subcollection) | Cross-university study rooms and live chat | Room members |
| `conversations` (+ `messages` subcollection) | Direct (1-to-1) and group chat messages | Participants |
| `notifications` | In-app notifications | The owner |
| `reports` | Moderation & trust/safety reports | University Admins and Platform Admins |
| `agentRuns` | Agent name, trigger, input summary, output summary, status, timestamp, undo data | The owner; admins |

---

## 2. Backend API Routes (FastAPI)

All routes (except `/api/health` and `/api/jobs/{name}`) require a valid Firebase ID token in `Authorization: Bearer <token>`.

| Method & Route | Purpose | Agents / Services Invoked |
| :--- | :--- | :--- |
| `POST /api/vault/ingest` | File, link, or note added; classifies, summarizes, generates flashcards, chunks & embeds | `Orchestrator` → `Organizer`, `Lecture Digest`, `Outline Parser` (if outline), `Embeddings` |
| `POST /api/tracker/extract` | Accepts text, screenshot, or file; returns structured deadlines | `Deadline Tracker` |
| `POST /api/sections/{id}/deadlines/publish` | CR publishes confirmed deadlines to section | `Section Sync` → `Planner` → `Reminder` |
| `POST /api/deadlines/{id}/confirm` | A student confirms an unconfirmed deadline (3 confirmations = Confirmed) | `Section Sync` |
| `POST /api/study/ask` | Student asks a question grounded in personal & shared course material | `Study Tutor` (+ `Doubt Resolver` if weak) |
| `POST /api/study/quiz` | Generate a new quiz or score a completed quiz attempt | `Quiz Generator` (+ `Weak Topic Finder`) |
| `POST /api/study/exam-prep` | Start or update an Exam Prep revision plan for a target exam date | `Exam Prep` (+ `Past Paper Analyst`) |
| `POST /api/groups/{id}/split` | Split an uploaded group assignment brief into tasks with suggested owners | `Group Project Manager` → `Planner` → `Reminder` |
| `GET /api/people/suggestions` | Retrieve cross-university Study Buddy Match suggestions | `Study Buddy Match` |
| `POST /api/social/posts` | Create a feed post after automated safety checks | `Moderation` (+ `Privacy Guard`) |
| `GET /api/agents/runs` | Fetch the user's AI agent activity log (`agentRuns`) | Firestore query |
| `POST /api/agents/runs/{id}/undo` | Undo a reversible agent action using stored undo metadata | Agent undo handler |
| `POST /api/jobs/{name}` | Execute scheduled agent runs (`planner`, `reminder`, `digest`, `scout`, `insights`); protected by `SCHEDULER_SECRET` | Cloud Scheduler → `Planner`, `Reminder`, `Section Digest`, `Opportunity Scout`, `Campus Insights` |
| `GET /api/health` | Service health check for Cloud Run | None |
