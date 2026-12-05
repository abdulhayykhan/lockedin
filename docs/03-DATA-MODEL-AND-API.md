# 03 — Firestore Data Model & Backend API Specification

---

## 1. Firestore Data Model & Security Rules

Every document stores `uniId` so Firestore Security Rules (`firebase/firestore.rules`) isolate each university's data. All client writes are denied (`allow write: if false`) except verified university-scoped course creation (`universities/{uniId}/courses`); all other mutations pass through FastAPI.

| Collection | Holds | Who Can Read (Firestore Rules) |
| :--- | :--- | :--- |
| `universities` | `uniId`, `name`, `shortName`, `domains`, `departments`, `degrees`, `minAttendancePct`, `demoSeeded` | Any signed-in user |
| `universities/{uniId}/courses` | `code`, `title`, `department`, `creditHours`, `semester`, `uniId` | Members of that university (`isUniMember(uniId)`) |
| `universities/{uniId}/sections` | `name`, `degree`, `semester`, `courseId`, `courseCode`, `courseTitle`, `crUid`, `members` | Section members or university/platform admins |
| `communities` | Campus communities (`uni-{uniId}`), `type`, `name`, `members` | Members of that university (`isUniMember`) |
| `users` | Profile, `role`, `uniId`, `uniName`, `degree`, `semester`, `sectionName`, `courses`, `sectionIds`, `skills`, `interests`, `goals`, `weakTopics`, `projects`, `privacy`, `onboarded` | Owner only (`request.auth.uid == userId`); backend serves sanitized public cards |
| `vaultItems` | `uid`, `uniId`, `sectionId`, `kind`, `semester`, `courseId`/`courseCode`/`courseTitle`, `week`, `title`, `tags`, `category`, `storagePath`/`url`/`text`, `summary`, `keyPoints`, `flashcards`, `outline`, `visibility` (`private` default), `status`, `chunkCount`, `filedBy`, `pinned` | Owner; `section` items by `isSectionMember`; `university` items by `isUniMember`; `public` items by any onboarded user |
| `chunks` | Text chunks (`text`, `index`) with 768-dim Gemini vector `embedding`, linked to `vaultItem` (`itemId`, `uid`, `uniId`, `courseId`, `week`, `visibility`) | Backend only (Admin SDK; `allow read, write: if false`) |
| `deadlines` | `uniId`, `sectionId`, `courseId`, `title`, `type`, `dueAt`, `topics`, `notes`, `status` (`confirmed`/`unconfirmed`/`conflict`), `confirmations`, `confirmedByCr`, `conflictWith`, `source` | Section members |
| `plans` | `uid`, `uniId`, `summary`, `tasks` (`id`, `date`, `title`, `courseId`, `deadlineId`, `durationMins`, `priority`, `done`) | The owner |
| `notifications` | `uid`, `uniId`, `title`, `body`, `deadlineId`, `urgency`, `read`, `createdAt` | The owner |
| `quizzes`, `quizAttempts` | Quiz questions, options, `correctIndex`, topic tags, attempt scores, `weakTopics`, `breakdown` | The owner |
| `examPlans` | `uid`, `uniId`, `courseId`, `examTitle`, `examDate`, `summary`, `revisionDays`, `dailyQuizId`, `dailyQuiz` | The owner |
| `notesHub` | Shared section notes (`uid`, `authorName`, `uniId`, `sectionId`, `courseId`, `title`, `content`, `topic`, `upvotes`, `pinned`) | Section members (`isSectionMember`) |
| `groups` (+ `tasks` subcollection) | `uniId`, `sectionId`, `courseId`, `name`, `members`, `briefSummary`, `riskLevel`, `riskReason`, `tasks` (`ownerUid`, `ownerName`, `status`, `estimatedHours`) | Group members |
| `connections` | `users`, `fromUid`, `toUid`, `status` (`pending`/`accepted`) | The two connected students |
| `posts` (+ `comments` subcollection) | Feed posts (`kind`, `title`, `content`, `visibility`, `moderationStatus`, `likes`, `saves`, `commentCount`, `comments`) | `public` posts by onboarded users; `university` posts by `isUniMember` |
| `rooms` (+ `messages` subcollection) | Cross-university study rooms (`name`, `topic`, `members`) and live chat messages | Rooms by onboarded users; messages by room members |
| `questions` (+ `answers` subcollection) | Peer Q&A per course (v1.0 schema pre-secured in rules) | Same university or `public` |
| `conversations` (+ `messages` subcollection) | Direct & group messages (v1.0 schema pre-secured in rules) | Participants |
| `reports` | Escalated moderation reports (`uniId`, `uid`, `context`, `itemId`, `excerpt`, `reason`, `status`) | University Admins (same `uniId`) & Platform Admins |
| `agentRuns` | `uid`, `uniId`, `agent`, `trigger`, `inputSummary`, `outputSummary`, `status`, `undoable`, `undone`, `undo`, `parentRunId`, `itemId`, `error`, `createdAt` | Owner; University/Platform Admins (same `uniId`) |

---

## 2. Implemented Backend API Routes (53 Operations)

All routes (except `/api/health`, `/api/agents/test`, `/api/tenants/universities`, `/api/tenants/validate-email`, and `/api/jobs/{name}`) require a valid Firebase ID token in `Authorization: Bearer <token>` with `email_verified === true`.

### Health & Test
| Method & Route | Purpose | Agents / Services |
| :--- | :--- | :--- |
| `GET /api/health` | Cloud Run service health check | None |
| `GET /api/agents/test` | Verify Google ADK Orchestrator response | `Orchestrator` |

### Tenants & Onboarding (`routers/tenants.py`)
| Method & Route | Purpose | Notes |
| :--- | :--- | :--- |
| `GET /api/tenants/universities` | List all 13 v1.0 universities and allowed domains | Unauthenticated |
| `POST /api/tenants/validate-email` | Verify email domain belongs to a listed university (`403` if unlisted) | Unauthenticated |
| `GET /api/tenants/{uni_id}/catalog` | Return university metadata, courses, and sections | Tenant-checked |
| `POST /api/onboarding/complete` | Save profile, create custom courses, join Section Spaces & uni community | Writes `users`, `sections`, `communities`, `agentRuns` |

### Academic Vault (`routers/vault.py`)
| Method & Route | Purpose | Agents / Services |
| :--- | :--- | :--- |
| `POST /api/vault/ingest` | Ingest file (`tenants/{uniId}/users/{uid}/vault/...`), link, or note | `Orchestrator` → `Organizer` → (`Outline Parser` \| `Lecture Digest`) → `Embeddings` |
| `GET /api/vault/items` | List student's vault items, enrolled courses, and semester | Firestore query |
| `PATCH /api/vault/items/{item_id}` | Move (`courseId`/`week`) or rename item; updates `chunks` | None |
| `PATCH /api/vault/items/{item_id}/visibility` | Change visibility (`private`/`section`/`university`/`public`) | `Moderation` (when non-private) + `agentRuns` (`vault.visibility` undo) |
| `DELETE /api/vault/items/{item_id}` | Delete item, chunks, and Storage object | `storage.delete_blob` |

### Smart Tracker & Jobs (`routers/tracker.py`)
| Method & Route | Purpose | Agents / Services |
| :--- | :--- | :--- |
| `POST /api/tracker/extract` | Extract structured deadlines from text, screenshot, or file | `Deadline Tracker` |
| `GET /api/tracker/deadlines` | List deadlines for user's enrolled sections | Firestore query |
| `POST /api/sections/{section_id}/deadlines/publish` | CR publishes confirmed deadlines to section | `Section Sync` → `Planner` → `Reminder` |
| `POST /api/sections/{section_id}/deadlines/propose` | Student proposes unconfirmed deadline (flags conflicts) | `Section Sync` |
| `POST /api/deadlines/{deadline_id}/confirm` | Confirm deadline (3 confirmations or CR confirm promotes to `confirmed`) | `Section Sync` (+ `Planner`/`Reminder` when confirmed) |
| `POST /api/deadlines/{deadline_id}/resolve` | CR resolves a conflicting deadline | `Section Sync` → `Planner` → `Reminder` |
| `GET /api/tracker/plan` | Fetch student's weekly study plan | Firestore query |
| `POST /api/tracker/plan/rebuild` | Rebuild 7-day plan & reminders | `Planner` + `Reminder` |
| `PATCH /api/tracker/plan/tasks/{task_id}` | Toggle completion status of a study plan task | Firestore update |
| `GET /api/tracker/notifications` | List in-app notifications (newest first) | Firestore query |
| `POST /api/tracker/notifications/{notif_id}/read` | Mark notification as read | Firestore update |
| `POST /api/jobs/{name}` | Cloud Scheduler route (`planner` or `reminder`); requires `X-Scheduler-Secret` | `Planner` / `Reminder` across onboarded users |

### Study Studio (`routers/study.py`)
| Method & Route | Purpose | Agents / Services |
| :--- | :--- | :--- |
| `POST /api/study/ask` | Ask grounded question over own + section/uni material with sources | `retrieval` + `Study Tutor` |
| `POST /api/study/quiz` | Generate quiz (`mode="generate"`) or score attempt (`mode="score"`) | `Quiz Generator` + `weakTopics` update |
| `GET /api/study/quizzes` | List generated quizzes and attempts | Firestore query |
| `POST /api/study/exam-prep` | Create/refresh 14-day revision schedule + daily quiz | `Exam Prep` |
| `GET /api/study/exam-prep` | List active exam prep plans | Firestore query |

### Collaboration: Sections & Groups (`routers/sections.py`, `routers/groups.py`)
| Method & Route | Purpose | Agents / Services |
| :--- | :--- | :--- |
| `GET /api/sections` | List Section Spaces user belongs to | Firestore query |
| `GET /api/sections/{section_id}` | Get section metadata, shared material, past papers, and Notes Hub | Firestore query |
| `POST /api/sections/{section_id}/notes` | Share note into section Notes Hub | `Moderation` |
| `POST /api/sections/{section_id}/notes/{note_id}/upvote` | Toggle upvote on Notes Hub entry | Firestore update |
| `POST /api/sections/{section_id}/items/{item_id}/pin` | CR pins/unpins shared item or note | Role/section check |
| `POST /api/groups` | Create group assignment workspace from a section | Firestore write |
| `GET /api/groups` | List user's groups | Firestore query |
| `GET /api/groups/{group_id}` | Get group metadata, members, and tasks | Firestore query |
| `POST /api/groups/{group_id}/invite` | Invite same-university student | Tenant check |
| `POST /api/groups/{group_id}/split` | Split assignment brief into skill-matched tasks & risk level | `Group Project Manager` + notifications |
| `PATCH /api/groups/{group_id}/tasks/{task_id}` | Update group task status (`todo`/`in_progress`/`done`) or owner | Firestore update |
| `POST /api/groups/{group_id}/nudge` | Nudge group members with `todo` tasks | `notifications` + `agentRuns` |

### Social & Study Rooms (`routers/social.py`)
| Method & Route | Purpose | Agents / Services |
| :--- | :--- | :--- |
| `GET /api/social/profile` | Get signed-in student's profile & stats | Firestore query |
| `PATCH /api/social/profile` | Update profile/projects/privacy (`Moderation` runs when public text present) | `Moderation` |
| `GET /api/people/suggestions` | Cross-university peer matching (`?q=` optional search) | `Study Buddy Match` |
| `POST /api/social/connections/request` | Send connection request | Firestore write |
| `POST /api/social/connections/{conn_id}/accept` | Accept incoming connection request | Firestore update |
| `GET /api/social/connections` | List pending & accepted connections | Firestore query |
| `POST /api/social/posts` | Create feed post | `Moderation` |
| `GET /api/social/posts` | List visible posts (`public` or same `uniId`) with comments | Firestore query |
| `POST /api/social/posts/{post_id}/like` | Toggle like (visibility-checked) | Firestore update |
| `POST /api/social/posts/{post_id}/save` | Toggle save (visibility-checked) | Firestore update |
| `POST /api/social/posts/{post_id}/comment` | Add comment (visibility-checked) | `Moderation` |
| `GET /api/social/rooms` | List cross-university study rooms | Firestore query |
| `POST /api/social/rooms` | Create topic study room | `Moderation` |
| `POST /api/social/rooms/{room_id}/join` | Join study room | Firestore update |
| `GET /api/social/rooms/{room_id}/messages` | List room chat messages | Firestore query |
| `POST /api/social/rooms/{room_id}/messages` | Send chat message in study room | `Moderation` |

### Agent Activity Log & Undo (`routers/agents.py`)
| Method & Route | Purpose | Agents / Services |
| :--- | :--- | :--- |
| `GET /api/agents/runs` | Fetch user's `agentRuns` newest-first (`limit` 1–200) | Firestore query |
| `POST /api/agents/runs/{run_id}/undo` | Undo `vault.refile` or `vault.visibility` | `agents.py` undo handlers |
