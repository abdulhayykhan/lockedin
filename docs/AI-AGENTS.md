# lockedin AI Agents and Orchestration

The agent system specification for lockedin: the orchestration model, the complete 36-agent inventory, specifications for the 15 live agents, the 21-agent roadmap, agent chains, and the safety guardrails every run follows.

## Document control

| Field | Detail |
| :--- | :--- |
| Document | `docs/AI-AGENTS.md`, lockedin agent specification |
| Version | 1.2 |
| Status | Living document |
| Owner | [Abdul Hayy Khan](https://abdulhayykhan.dev) |
| Applies to | lockedin agent team on Google ADK, production and roadmap |
| Last updated | 2026-12-19 |

### Canonical sources

| Area | Source |
| :--- | :--- |
| Live behavior | Production app at https://lockedin-khi.vercel.app |
| Product definition | [PRD.md](PRD.md) |
| System design | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Student-facing behavior | [USER-GUIDE.md](USER-GUIDE.md) |

### Document conventions

| Convention | Meaning |
| :--- | :--- |
| Live | Implemented, tested, and running in production today |
| Roadmap | Specified intent, not yet live |
| Not specified | The field is not defined in current product documentation; nothing is invented to fill it |
| Deterministic | Rule-based behavior with no language-model judgment |

## Table of contents

1. [Overview and orchestration model](#1-overview-and-orchestration-model)
2. [Complete agent inventory](#2-complete-agent-inventory)
3. [Live agent specifications](#3-live-agent-specifications)
4. [Roadmap agents](#4-roadmap-agents)
5. [Agent chains](#5-agent-chains)
6. [Safety and guardrails](#6-safety-and-guardrails)
7. [Reversible actions and Undo](#7-reversible-actions-and-undo)
8. [Evaluation and quality](#8-evaluation-and-quality)
9. [Related documents](#9-related-documents)
10. [Change log](#10-change-log)

## 1. Overview and orchestration model

lockedin defines 36 agents built with Google ADK and Gemini. Fifteen are live in production: 14 language-model agents plus Section Sync, which is deterministic by design. The remaining 21 are specified roadmap.

| Property | Behavior |
| :--- | :--- |
| Coordination | One Orchestrator receives events, decides which agents act and in what order, and records every run |
| Output contract | Agent outputs are schema-validated before anything is written; invalid output is rejected |
| Models | Gemini 3.5 Flash for heavier reasoning, Gemini 3.5 Flash-Lite for fast high-volume work, Groq `openai/gpt-oss-20b` as fallback |
| Transparency | Every run is written to the student-visible Activity log |
| Reversibility | Reversible actions carry Undo (section 7) |
| Abuse protection | Per-student AI rate limit of 30 requests per 10 minutes |
| Tenancy | Agents act inside the student's university tenant and permission scope |

## 2. Complete agent inventory

| # | Agent | Group | Status | Purpose |
| :---: | :--- | :--- | :--- | :--- |
| 1 | Orchestrator | Core | Live | Routes every event to the right specialist agents, in order, and records the run |
| 2 | Organizer | Academic Vault | Live | Files uploads into course, week, category, and tags |
| 3 | Version Keeper | Academic Vault | Roadmap | Merges duplicates and keeps newer versions of the same lecture together |
| 4 | Lecture Digest | Academic Vault | Live | Writes summary, key points, and flashcards from study material |
| 5 | Link Curator | Academic Vault | Roadmap | Reads link and video details, summarizes, and tags by type |
| 6 | Outline Parser | Academic Vault | Live | Reads course outlines into structured weekly topics, weights, and dates |
| 7 | Vault Search | Academic Vault | Roadmap | Plain-language search across all semesters as a dedicated surface |
| 8 | Deadline Tracker | Tracker and Planning | Live | Extracts deadlines from announcements, screenshots, and outlines |
| 9 | Planner | Tracker and Planning | Live | Builds a prioritized 7-day study plan around deadlines and weak topics |
| 10 | Reminder | Tracker and Planning | Live | Deterministic reminders from deadlines and today's tasks; no LLM call |
| 11 | Clash Detector | Tracker and Planning | Roadmap | Warns about crowded deadline days and what to start early |
| 12 | Attendance Watch | Tracker and Planning | Roadmap | Warns before attendance falls below the university minimum |
| 13 | GPA Advisor | Tracker and Planning | Roadmap | Shows marks needed per course to reach a target GPA |
| 14 | Semester Wrap-up | Tracker and Planning | Roadmap | Archives the semester and writes a semester report |
| 15 | Study Tutor | Study | Live | Answers from the student's own and shared section material, with citations |
| 16 | Quiz Generator | Study | Live | Generates quizzes from chosen material and records weak topics |
| 17 | Exam Prep | Study | Live | Builds day-by-day revision schedules with daily practice |
| 18 | Weak Topic Finder | Study | Roadmap | Dedicated weak-topic analysis feeding Planner, Tutor, and Buddy Match |
| 19 | Past Paper Analyst | Study | Roadmap | Finds repeating topics across past papers and marks priorities |
| 20 | Section Sync | Collaboration | Live | Deterministic deadline distribution, confirmation tracking, conflict flags |
| 21 | Group Project Manager | Collaboration | Live | Splits briefs into skill-matched tasks, flags deadline risk, nudges members |
| 22 | Section Digest | Collaboration | Roadmap | Daily summary of section material, deadlines, and questions |
| 23 | Doubt Resolver | Collaboration | Roadmap | Routes unanswered questions to peers strong in the topic |
| 24 | Notes Ranker | Collaboration | Roadmap | Scores shared notes and builds best-notes packs per topic |
| 25 | Profile Builder | Social | Roadmap | Suggests profile and portfolio updates from student work |
| 26 | Study Buddy Match | Social | Live | Suggests compatible peers across universities |
| 27 | Feed Curator | Social | Roadmap | Orders feed posts by relevance to courses and interests |
| 28 | Study Room Host | Social | Roadmap | Runs room agenda, quiz prompts, and session summary |
| 29 | Community Agent | Social | Roadmap | Spots trending topics and suggests rooms and communities |
| 30 | Opportunity Scout | Social | Roadmap | Matches hackathons, events, and internships to profiles |
| 31 | Moderation | Trust and Safety | Live | Fail-closed safety check on everything shared beyond private |
| 32 | Privacy Guard | Trust and Safety | Roadmap | Detects and removes personal data in shared files and posts |
| 33 | Academic Integrity | Trust and Safety | Roadmap | Holds graded-work solutions until the deadline passes |
| 34 | Inbox Agent | Integration and Insight | Roadmap | Pulls connected classroom and mail announcements into the vault and tracker |
| 35 | Campus Insights | Integration and Insight | Roadmap | Anonymous campus trends for university admins |
| 36 | Personal AI Assistant | Study | Live | Grounded chat over the student's material, deadlines, courses, and weak topics, with optional bring-your-own-key |

Summary by group:

| Group | Live | Roadmap | Total |
| :--- | :---: | :---: | :---: |
| Core | 1 | 0 | 1 |
| Academic Vault | 3 | 3 | 6 |
| Tracker and Planning | 3 | 4 | 7 |
| Study | 4 | 2 | 6 |
| Collaboration | 2 | 3 | 5 |
| Social | 1 | 5 | 6 |
| Trust and Safety | 1 | 2 | 3 |
| Integration and Insight | 0 | 2 | 2 |
| **Total** | **15** | **21** | **36** |

## 3. Live agent specifications

Specifications use one template: trigger, inputs, outputs, and guardrails. Fields not defined in current product documentation are marked Not specified.

### 3.1 Core

| Agent | Trigger | Inputs | Outputs | Guardrails |
| :--- | :--- | :--- | :--- | :--- |
| Orchestrator | Any event in the app | Event type and context | Ordered dispatch to specialist agents; run record in Activity | Schema-validated outputs; every run logged |

### 3.2 Academic Vault

| Agent | Trigger | Inputs | Outputs | Guardrails |
| :--- | :--- | :--- | :--- | :--- |
| Organizer | A file, link, or note is added | Uploaded item and the student's courses | Course, week, title, tags, and category filing | Undo restores previous filing; Move or rename always available |
| Lecture Digest | A lecture file, recording, or slide deck is filed | Filed material text | Summary, key points, flashcards | Degrades to needs-review state when material cannot be read cleanly |
| Outline Parser | A course outline is uploaded | Outline document | Structured weekly topics, grading weights, assessment dates, instructor details | Parsed dates surface for review before becoming deadlines |

### 3.3 Tracker and Planning

| Agent | Trigger | Inputs | Outputs | Guardrails |
| :--- | :--- | :--- | :--- | :--- |
| Deadline Tracker | Announcement, screenshot, or file is shared | Pasted message, screenshot, or outline text | Deadline type, course, due date and time, topics | Student reviews under Check these before sharing; nothing publishes unreviewed |
| Planner | Deadline changes or scheduled job runs | Deadlines, workload, weak topics | Prioritized 7-day study plan | Rebuildable on demand; plan changes visible in Activity |
| Reminder | Plan rebuilt, section deadline event, or scheduled reminder job runs | Plan and deadline urgency | Prioritized in-app reminders, deduped per deadline per day | Deterministic rules, no LLM; push queued when the student opted in |

### 3.4 Study

| Agent | Trigger | Inputs | Outputs | Guardrails |
| :--- | :--- | :--- | :--- | :--- |
| Study Tutor | The student asks a question | Question, course, retrieved passages the student may see | Grounded answer with source citations | Permission-filtered retrieval; private and other-section material never surfaces |
| Quiz Generator | Student requests a quiz, or Exam Prep schedules one | Chosen notes or weeks, question count | Quiz questions, scoring, weak-topic records | Weak topics feed the plan; answers graded against source material |
| Exam Prep | Target exam date is set | Exam title and date, course material, weak topics | Day-by-day revision schedule and daily practice | Plan adapts to quiz performance |
| Personal AI Assistant | The student chats in Study | Question, retrieved passages the student may see, deadlines, courses, weak topics, optional connected student key | Grounded answer with citations, labeled own key, platform, or platform fallback | Permission-filtered retrieval; moderation always runs on platform AI and fails closed; a connected key is stored encrypted and never returned to the browser |

### 3.5 Collaboration

| Agent | Trigger | Inputs | Outputs | Guardrails |
| :--- | :--- | :--- | :--- | :--- |
| Section Sync | Deadline published or proposed in a section | Deadline record, section membership, confirmations | Distribution to section calendars, confirmation state, conflict flags | Deterministic rules, no model judgment; CR resolves conflicts |
| Group Project Manager | Group assignment brief is added | Brief text, member skills | Skill-matched tasks with owners and deadlines, risk flags, nudges | Group can edit the split; risk flags are advisory |

### 3.6 Social

| Agent | Trigger | Inputs | Outputs | Guardrails |
| :--- | :--- | :--- | :--- | :--- |
| Study Buddy Match | Profile completed, weak topics change, or student opens People | Courses, weak topics, skills, interests, goals | Suggested peers across Karachi universities | Suggestions only; connection requires mutual acceptance; private fields never shown |

### 3.7 Trust and Safety

| Agent | Trigger | Inputs | Outputs | Guardrails |
| :--- | :--- | :--- | :--- | :--- |
| Moderation | Anything shared beyond Private: posts, comments, notes, rooms, messages, profile text, vault shares | Shared content | Allow, block, or escalate for review | Fail-closed: if the check cannot run, sharing pauses and nothing publishes unchecked |

Per-agent model assignment beyond the workload rule in section 1, prompt contents, and token budgets are Not specified in product documentation and are intentionally not recorded here.

## 4. Roadmap agents

The 21 roadmap agents ship in phases as pilot usage justifies them. A fixed phase lettering is Not specified in current product documentation; grouping below follows the functional groups of section 2, which is how the inventory is maintained.

| Group | Roadmap agents | What they add |
| :--- | :--- | :--- |
| Academic Vault | Version Keeper, Link Curator, Vault Search | Duplicate and version handling, richer link material, dedicated plain-language search |
| Tracker and Planning | Clash Detector, Attendance Watch, GPA Advisor, Semester Wrap-up | Crowded-day warnings, attendance and GPA guidance, semester archive and report |
| Study | Weak Topic Finder, Past Paper Analyst | Deeper weak-topic analysis, repeated-topic detection across past papers |
| Collaboration | Section Digest, Doubt Resolver, Notes Ranker | Daily section summary, peer question routing, best-notes packs |
| Social | Profile Builder, Feed Curator, Study Room Host, Community Agent, Opportunity Scout | Portfolio suggestions, ranked feed, hosted rooms, community discovery, opportunity matching |
| Trust and Safety | Privacy Guard, Academic Integrity | Personal-data removal in shares, graded-work holds |
| Integration and Insight | Inbox Agent, Campus Insights | Connected classroom and mail intake, anonymous campus trends |

Roadmap agents inherit the same guardrails as live agents when they ship: schema-validated outputs, Activity logging, Undo where reversible, tenancy and permission scope, and fail-closed behavior for anything that publishes.

## 5. Agent chains

One student action can trigger several agents in sequence. Chains are the unit students actually experience.

| # | Chain | Sequence | Status |
| :---: | :--- | :--- | :--- |
| C1 | Announcement to plan | CR posts announcement, Deadline Tracker extracts, Section Sync distributes, Planner rebuilds, Reminder schedules | Live |
| C2 | Upload to study | Student uploads, Organizer files, Lecture Digest enriches, Moderation checks if shared, Quiz Generator can quiz from it | Live |
| C3 | Outline to semester | Student uploads outline, Outline Parser structures it, deadlines surface for review, Planner incorporates confirmed dates | Live for parsing and review; automatic deadline creation is roadmap |
| C4 | Exam approach | Exam Prep builds the schedule, Quiz Generator runs daily practice, weak topics feed Planner | Live; Past Paper Analyst input is roadmap |
| C5 | Weak topic to people | Quiz attempts record weak topics, Study Buddy Match suggests peers, students meet in study rooms | Live |
| C6 | Group brief to delivery | Group adds brief, Group Project Manager splits tasks, members get tasks and nudges, risk flags surface early | Live |
| C7 | Unanswered question | Study Tutor answers from material; if weak, Doubt Resolver routes to peers, Notes Ranker collects best answers | Roadmap beyond the tutor step |

## 6. Safety and guardrails

| Guardrail | Behavior |
| :--- | :--- |
| Schema-validated outputs | Every agent result is validated against a typed schema before writing; invalid output is rejected |
| Fail-closed moderation | Sharing beyond private requires a passed safety check; on check failure, sharing pauses |
| Permission-scoped retrieval | Study agents only see material the student may see: own, section, and university-shared |
| Tenant isolation | Agents act inside one university tenant; cross-campus features are explicit exceptions such as buddy matching |
| Rate limiting | 30 AI requests per student per 10 minutes protects the shared quota |
| Provider fallback | Groq `openai/gpt-oss-20b` serves when Gemini is rate limited; transient failures retry before falling back |
| Deterministic core rules | Section Sync confirmation and distribution are rules, not model judgment |
| Transparency | Every run appears in Activity with what changed |
| Human confirmation points | Deadline review before sharing, CR conflict resolution, editable task splits and filings |

## 7. Reversible actions and Undo

| Action | Undo behavior |
| :--- | :--- |
| Vault refiling | Restores the previous course and week |
| Vault sharing change | Restores the previous sharing level |

Undo is offered from the Activity log. Actions that publish to other students, such as a shared deadline others have confirmed, are corrected through the CR and confirmation flow rather than silent reversal.

## 8. Evaluation and quality

| Practice | Detail |
| :--- | :--- |
| Backend tests | backend test suite passing, run in continuous integration on every change, with fake data stores and stubbed language models |
| Output validation | Schema checks on every agent output in production, not only in tests |
| Pilot measurement | Undo rate, filing accuracy, and deadline confirmation behavior are tracked as product metrics (see [PRD.md](PRD.md) section 9) |
| Honest limits | Answer quality depends on uploaded material quality; citations let students verify; free-tier AI quotas pause features rather than degrade silently |

Dedicated agent evaluation sets and quality thresholds are Not specified yet and are expected to be defined from pilot usage.

## 9. Related documents

| Document | Contents |
| :--- | :--- |
| [User Guide](USER-GUIDE.md) | Student-facing guide to using lockedin |
| [Product Requirements](PRD.md) | Problem, vision, personas, modules, pilot strategy, and scope |
| [Architecture](ARCHITECTURE.md) | System design, tenancy, and security model |
| [Design](DESIGN.md) | Exact design tokens, components, and style rules from the frontend code |

## 10. Change log

| Version | Date | Change |
| :--- | :--- | :--- |
| 1.0 | 2026-12-11 | Agent inventory: 35 specified agents, 14 implemented, chains, and Undo behavior |
| 1.2 | 2026-12-13 | Personal AI Assistant added as the 15th live agent; inventory is now 36 specified, 15 live, 21 roadmap |
| 1.1 | 2026-12-11 | Restructured to professional documentation standard: document control, table of contents, numbered sections, single inventory table with status, live-agent specification tables, guardrails, and evaluation sections. Roadmap status wording aligned to current product stage |
