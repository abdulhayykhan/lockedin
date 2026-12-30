# lockedin System Architecture

How lockedin is built and how its parts fit together in production. This document describes the live system at a descriptive level. It contains no setup, environment, deployment, or API reference material.

## Document control

| Field | Detail |
| :--- | :--- |
| Document | `docs/ARCHITECTURE.md`, lockedin system architecture |
| Version | 1.1 |
| Status | Living document |
| Owner | [Abdul Hayy Khan](https://abdulhayykhan.dev) |
| Applies to | lockedin production system: webapp frontend, FastAPI backend, agent team, Supabase data layer |
| Last updated | 2026-12-19 |

### Canonical sources

| Area | Source |
| :--- | :--- |
| Live behavior | Production app at https://lockedin-khi.vercel.app, share link https://lockedin-khi.web.app |
| Product definition | [PRD.md](PRD.md) |
| Agent inventory and status | [AI-AGENTS.md](AI-AGENTS.md) |
| Design system | [DESIGN.md](DESIGN.md) |
| Student-facing behavior | [USER-GUIDE.md](USER-GUIDE.md) |

### Document conventions

| Convention | Meaning |
| :--- | :--- |
| Live | Running in production today |
| Roadmap | Specified intent, not yet live |
| Tenant | One university, isolated from every other university |
| Descriptive level | Collections and flows are described by purpose; endpoint and schema references are intentionally out of this document |

## Table of contents

1. [Purpose and scope](#1-purpose-and-scope)
2. [System context](#2-system-context)
3. [High-level architecture](#3-high-level-architecture)
4. [Components](#4-components)
5. [Data flows](#5-data-flows)
6. [Tenancy and security model](#6-tenancy-and-security-model)
7. [Data and files](#7-data-and-files)
8. [Study retrieval](#8-study-retrieval)
9. [Abuse limits and scheduled work](#9-abuse-limits-and-scheduled-work)
10. [Free-tier shape and limits](#10-free-tier-shape-and-limits)
11. [Quality attributes](#11-quality-attributes)
12. [Architecture decisions](#12-architecture-decisions)
13. [Known limitations and technical debt](#13-known-limitations-and-technical-debt)
14. [Related documents](#14-related-documents)
15. [Change log](#15-change-log)

## 1. Purpose and scope

This document records the production architecture of lockedin: the components, how data moves between them, the tenancy and security model, the deliberate free-tier shape, and the decisions and limitations a maintainer must understand before changing anything.

In scope: frontend, backend, agent runtime, data layer, AI providers, email delivery, hosting shape, and quality posture. Out of scope: product requirements ([PRD.md](PRD.md)), visual design ([DESIGN.md](DESIGN.md)), agent-by-agent specification ([AI-AGENTS.md](AI-AGENTS.md)), and any operational runbook material.

## 2. System context

lockedin is a multi-tenant platform for Karachi university students. Thirteen universities are configuration-ready with verified email domains. Dawood University of Engineering and Technology (DUET) is the phase-1 pilot, with a live catalog of 104 selectable DUET sections and 29 BSAI courses for semesters 1 to 5. Production carries real student data only.

| Actor or system | Relationship |
| :--- | :--- |
| Student browser | Runs the webapp; signs in, uploads files directly to storage, calls the backend same-origin |
| Vercel Hobby | Hosts frontend and backend together; backend functions pinned to Mumbai (`bom1`); scheduled jobs for planner and reminders |
| Supabase | Backend session records and Postgres database in `ap-south-1` |
| Supabase Storage | Private bucket for uploaded files |
| Google AI Studio (Gemini) | Primary language models and embeddings on an unbilled key |
| Groq | Fallback language model when Gemini is rate limited |
| Brevo | Transactional email for one-time sign-in codes |
| GitHub | Source repository and continuous integration |

The public share link, https://lockedin-khi.web.app, redirects to the primary app at https://lockedin-khi.vercel.app, preserving the path.

## 3. High-level architecture

Frontend and backend ship together from one origin on Vercel, with backend functions in Mumbai (`bom1`) next to the data layer in `ap-south-1`. Files never pass through the API server; they upload directly from the browser to a private Supabase Storage bucket through signed URLs.

```mermaid
flowchart TB
    subgraph Browser["Student Browser"]
        FE["Vanilla HTML, CSS, ES Modules<br/>zero build step"]
    end
    subgraph Vercel["Vercel Hobby, Mumbai bom1"]
        API["FastAPI backend<br/>auth, tenancy, rate limits"]
        AGENTS["Google ADK agent team<br/>15 agents, schema-validated"]
        API --> AGENTS
    end
    subgraph Supabase["Supabase, ap-south-1"]
        AUTH["Backend session<br/>verified university email + OTP"]
        FS[("Supabase Postgres<br/>tenant-isolated data")]
        VEC["Cosine ranking<br/>768-dim chunk vectors"]
        ST["Supabase Storage<br/>signed uploads, 30 MB"]
    end
    subgraph AI["AI providers, free tier"]
        GEM["Gemini 3.5 Flash and Flash-Lite<br/>embeddings, 768 dims"]
        GROQ["Groq fallback<br/>openai/gpt-oss-20b"]
    end
    FE -->|"same origin"| API
    FE -->|"sign in"| AUTH
    FE -->|"direct upload"| ST
    API --> FS
    API --> VEC
    AGENTS --> GEM
    AGENTS -.->|"fallback"| GROQ
```

**Core principle.** Every change and every AI operation passes through the backend, where identity, university tenancy, section membership, and validation are checked before anything is written. The browser reads what it is allowed to see and uploads files directly to storage, but it cannot write application data on its own.

## 4. Components

| Component | Technology | Responsibility | Status |
| :--- | :--- | :--- | :--- |
| Frontend | Vanilla HTML, CSS, JavaScript ES modules, no auth SDK; stored backend session | All student screens: Home, Vault, Calendar, Study Studio, Section Space, Groups, Feed, People, Rooms, Profile, Activity. Mobile-first shell, light and dark themes | Live |
| Backend API | Python, FastAPI, Pydantic validation | Authentication checks, tenancy, authorization, business rules, agent dispatch, rate limiting | Live |
| Agent runtime | Google ADK with schema-validated outputs | 15 implemented agents: 14 language-model agents plus deterministic Section Sync, coordinated by an Orchestrator | Live |
| Identity | Backend session tokens plus one-time codes by email | Verified university email sign-in; optional password for return visits | Live |
| Database | Supabase Postgres, ap-south-1 | Tenant-isolated application data and 768-dimension study vectors | Live |
| File storage | Supabase Storage, private bucket | Tenant-scoped uploaded files, signed direct browser uploads, 30 MB cap, identical files stored once by content hash | Live |
| Primary AI | Gemini 3.5 Flash and Flash-Lite, Gemini embeddings | Reasoning, filing, digests, extraction, tutoring, quizzes, moderation, embeddings | Live |
| Fallback AI | Groq `openai/gpt-oss-20b` | Keeps agent features working when Gemini is rate limited | Live |
| Email delivery | Brevo SMTP | One-time sign-in codes that reach strict university inboxes | Live |
| Hosting | Vercel Hobby, functions in `bom1`, scheduled jobs | Same-origin frontend and backend, daily planner and reminder jobs | Live |
| Share link | Firebase Hosting redirect (share link only) | `lockedin-khi.web.app` redirects to the Vercel primary | Live |
| Quality gate | the backend test suite, continuous integration, pinned dependencies | Predictable production behavior on every change | Live |

Model assignment follows workload: Gemini 3.5 Flash handles heavier reasoning such as tutoring, planning, and exam prep. Gemini 3.5 Flash-Lite handles fast, high-volume work such as filing, digests, deadline extraction, quizzes, matching, and moderation.

## 5. Data flows

| Flow | Path | Notes |
| :--- | :--- | :--- |
| Sign in | Browser requests a code, Brevo emails it to the university inbox, backend verifies it, backend session begins | Codes are hashed, single-use, short-lived, attempt-limited, with resend cooldown and per-address throttling |
| Upload and file | Browser uploads directly to private storage through a signed URL, backend records the item, Organizer files it, Lecture Digest enriches it, passages are embedded | 30 MB cap, study file types only, no overwrite; filing is reversible from Activity |
| Announcement to calendar | CR or student pastes announcement, Deadline Tracker extracts, review, Section Sync distributes, Planner and Reminder update | Student proposals need classmate or CR confirmation; conflicts are flagged |
| Study question | Backend embeds the question, vector search finds closest passages, permission filter applies, Study Tutor answers with citations | Retrieval details in section 8 |
| Personal AI assistant (BYOK) | Optional final onboarding step or Profile: student connects a Gemini, Groq, OpenAI, or OpenRouter key; backend tests it with one minimal call and stores it AES-256-GCM encrypted; agent runtime tries the student key first and falls back to platform keys | Chat in Study reuses Study retrieval isolation and adds deadlines, courses, and weak topics; Moderation always stays on platform providers; embeddings try a student Gemini key before platform Gemini on the same model |
| Sharing | Student shares beyond private, Moderation checks, item becomes visible at Section or University level | Fail-closed: if the check cannot run, sharing pauses |
| Daily jobs | Scheduled planner and reminder jobs run for active students | Jobs refuse to run without their secret |

## 6. Tenancy and security model

| Control | Behavior |
| :--- | :--- |
| Verified identity only | Every account is tied to a university email address confirmed with a one-time code. Codes are stored hashed, are single-use, and expire quickly |
| Tenant isolation | Every record carries its university identity. Sections, vault items, and communities never leak across campuses |
| No direct client writes | Application data changes only through the backend, where role, membership, and validation are enforced. Database rules and the private bucket enforce the same boundaries at the data layer |
| Role-based access | Students, CRs, university admins, and platform admins have separate powers. CR powers apply only to their own section |
| Fail-closed moderation | Anything shared beyond private is checked before publishing. If the safety check cannot run, sharing stops instead of publishing unchecked content |
| Privacy stripping | A student's private record is readable only by that student. Peer cards omit email, weak topics, section memberships, and privacy settings |
| Auditability and Undo | Every agent run is written to a transparent activity log. Reversible actions such as vault refiling and sharing changes can be undone in one click |
| Cross-origin policy | Explicit allowlist of the production, share-link, and local development origins; no wildcard |
| Upload constraints | Tenant-scoped storage paths, 30 MB cap, study file type allowlist, no overwrite of existing files |
| Personal key custody | A connected student key is encrypted with AES-256-GCM, bound to the student and provider as associated data, with the server encryption key held only in the deployment environment. Row-level security and revoked anon/authenticated grants deny direct client access to the key and chat collections. Only provider, model, last four characters, and status ever leave the backend; the key is absent from logs, Activity, exports, and responses |

## 7. Data and files

Descriptive level only, per document conventions.

| Store | Contents | Notes |
| :--- | :--- | :--- |
| Supabase Postgres | Users and profiles, universities and communities, courses and sections, vault items and their text passages with 768-dimension vectors, deadlines and plans, groups and tasks, feed posts and comments, rooms and messages, agent run log, reports, sign-in code records | Tenant-isolated by university identity on every record; region `ap-south-1` |
| Storage | Uploaded study files under tenant-scoped paths in a private Supabase bucket | Signed direct browser upload bypasses the API body limit; 30 MB cap enforced by the backend and the bucket |
| Browser | Theme preference and session state | No application data is authoritative in the browser |

Production data policy: real student data only. Demo and testing data were removed before the DUET pilot, and new campuses start clean with their own catalog seeding at pilot start.

## 8. Study retrieval

Uploaded material is split into passages and embedded at 768 dimensions. Study answers use cosine ranking over 768-dimension chunk vectors in Supabase Postgres, prefiltered by university, over-fetching candidates and then applying the permission filter: the student's own material, material shared with their section or with all sections of the same course in their degree and semester, and university-shared material. Ranking blends semantic similarity with keyword overlap, and answers cite the retrieved passages.

| Property | Behavior |
| :--- | :--- |
| Embedding model | Gemini embeddings, 768 dimensions |
| Search | Cosine ranking over stored chunk vectors, university prefilter |
| Permission filter | Applied after retrieval against accessible vault items; private material and material outside the chosen section scope never surfaces |
| Fallback | If vector search is unavailable or returns too few accessible candidates, retrieval falls back to an in-memory scan so studying keeps working |
| Answer grounding | Study Tutor answers from retrieved passages with source citations |

## 9. Abuse limits and scheduled work

| Mechanism | Setting | Purpose |
| :--- | :--- | :--- |
| Per-student AI rate limit | 30 requests per 10 minutes on AI routes | Protects the shared free AI quota; returns a clear retry signal |
| BYOK budgets | 120 own-key AI actions per 10 minutes; platform fallback calls are also charged to the 30 per 10 minutes platform budget; 10 key tests per 10 minutes | A personal key spends the student quota, not the platform quota, and a revoked or exhausted key cannot bypass the platform limit |
| Sign-in code limits | Hashed, single-use, short expiry, attempt cap, resend cooldown, per-address throttling | Prevents code guessing and email abuse |
| Email quota awareness | Brevo free tier, 300 emails per day | Bounds new sign-ups and resends per day; monitored as a pilot constraint |
| Scheduled jobs | Daily planner and reminder runs | Refuse to run without their secret |
| Moderation gate | Fail-closed on every share | Unsafe or unchecked content never publishes |

The rate limiter is in-memory per warm server instance, so it is approximate under horizontal scaling. It is a quota-protection measure, not a hard security boundary.

## 10. Free-tier shape and limits

lockedin runs in production with no credit card anywhere: Vercel Hobby, Supabase, Brevo free email, and an unbilled Gemini key with a Groq fallback. This is a deliberate pilot posture, stated honestly.

| Property | Consequence |
| :--- | :--- |
| No billing instrument | The system cannot produce a bill |
| Free quotas are hard limits | If a quota runs out, the affected feature pauses until reset; data stays safe |
| Architecture shaped for quotas | Direct-to-storage uploads, shared section material written once for a whole class, per-student AI rate limits, fast model for high-volume work |
| Known pressure points | Daily email cap bounds sign-ups; database read quota bounds daily active students; storage capacity bounds total uploaded files; AI quota is tightest during exam weeks |
| Upgrade path | Paid tiers are adopted deliberately at the revenue stage, not by accident |

Free tiers do not guarantee uptime. The honest failure mode is pause, not bill, and students are told so in the user guide.

## 11. Quality attributes

| Attribute | Current posture | Evidence or limit |
| :--- | :--- | :--- |
| Security | Strong for pilot scale | Verified identity, tenant isolation, no direct client writes, fail-closed moderation, explicit CORS allowlist |
| Correctness | Guarded | Pydantic validation on requests and agent outputs, the backend test suite, continuous integration, pinned dependencies |
| Scalability | Pilot scale | One section to a department of active students fits free quotas; beyond that, quotas bind before code does |
| Reliability | Honest limits | No uptime guarantee on free tiers; quota exhaustion pauses features; AI fallback reduces provider risk |
| Observability | Gap | Activity log covers agent runs; no error monitoring, alerting, or usage dashboards yet |
| Recoverability | Gap | No automated backups or admin recovery tooling yet |
| Maintainability | Good | Zero-build frontend, typed backend contracts, descriptive documentation set |

## 12. Architecture decisions

| # | Decision | Rationale | Trade-off |
| :---: | :--- | :--- | :--- |
| AD-01 | Frontend and backend same-origin on Vercel | One deployment, no cross-origin friction, functions in Mumbai next to `ap-south-1` data | Hosting is a beta multi-service setup on a hobby plan; commercial scale requires a paid plan |
| AD-02 | Direct browser-to-storage uploads through signed URLs | Bypasses API body limits, keeps PDFs off the backend, works without a billing card | Backend must issue and authorize every upload and download URL |
| AD-03 | No direct client writes | Every change passes identity, tenancy, and validation checks in one place | Backend is on the path for every mutation |
| AD-04 | Tenant isolation by university identity | Campus data never leaks; new universities are configuration, not code | Cross-university features must be designed as explicit exceptions |
| AD-05 | Fail-closed moderation | Unchecked content never publishes, even during AI outages | Sharing pauses when the safety check cannot run |
| AD-06 | Deterministic Section Sync | Deadline distribution and confirmation are rules, not model judgment | Less flexible than an agent; deliberately so |
| AD-07 | Schema-validated agent outputs | Agent results are typed and testable; invalid output is rejected, not stored | Stricter prompts and retry handling |
| AD-08 | Groq fallback model | Study features survive Gemini rate-limit bursts | A second provider to monitor and keep compatible |
| AD-09 | Vector search with in-memory fallback | Semantic retrieval scales with material; fallback keeps studying alive during index or provider issues | Two retrieval paths to maintain |
| AD-10 | Share link redirects to primary | One canonical app origin; the nicer link stays shareable | The share domain is not an independent backup frontend |
| AD-11 | Brevo for sign-in codes | University inboxes quarantined codes from other senders | Daily email cap bounds sign-up rate |
| AD-12 | Pinned dependencies | Production behavior matches tested behavior | Deliberate upgrade work instead of silent drift |

## 13. Known limitations and technical debt

| ID | Limitation | Impact | Planned response |
| :--- | :--- | :--- | :--- |
| ARCH-01 | No error monitoring or alerting | Failures are found by students, not by the team | Add monitoring in the harden stage |
| ARCH-02 | No automated backups | Data loss recovery is manual | Add scheduled exports before wider rollout |
| ARCH-03 | No admin panel | Moderation escalation and catalog work are manual | Build minimal admin tooling with the second campus |
| ARCH-04 | In-memory rate limiting | Limits are approximate across server instances | Move to shared storage when scale requires |
| ARCH-05 | Synchronous vault ingest | Large uploads enrich inline; slow files delay feedback | Queue-based ingest in the harden stage |
| ARCH-06 | No push notifications | Reminders are in-app only | Web push on the product roadmap |
| ARCH-07 | Social reads can be chatty | People and feed sessions cost many database reads against quota | Pagination and read-shape tuning measured from pilot usage |
| ARCH-08 | Free-tier ceilings | Email, reads, storage, and AI quotas bound growth | Monitor headroom; deliberate paid upgrade at revenue stage |
| ARCH-09 | Hobby hosting terms | Commercial use requires a paid hosting plan | Upgrade before monetization |

## 14. Related documents

| Document | Contents |
| :--- | :--- |
| [User Guide](USER-GUIDE.md) | Student-facing guide to using lockedin |
| [Product Requirements](PRD.md) | Problem, vision, personas, modules, pilot strategy, and scope |
| [AI Agents](AI-AGENTS.md) | All 36 specified agents and the 15 implemented |
| [Design](DESIGN.md) | Exact design tokens, components, and style rules from the frontend code |

## 15. Change log

| Version | Date | Change |
| :--- | :--- | :--- |
| 1.0 | 2026-12-11 | Descriptive architecture of the live no-card system: same-origin Vercel hosting, Supabase data layer, agent runtime, security model, free-tier shape |
| 1.1 | 2026-12-11 | Restructured to professional documentation standard: document control, table of contents, numbered sections, component and decision tables, quality attributes, tracked limitations register. Content aligned to DUET phase-1 pilot and current production facts |
