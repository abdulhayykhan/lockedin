# 02 - System and Technical Architecture

This document describes how lockedin is built and how its parts fit together. It is a description of the live system, not a setup guide.

---

## 1. High-Level Architecture

lockedin is a multi-tenant platform for Karachi university students. The frontend and backend are served from one origin on Vercel, with backend functions pinned to Mumbai (`bom1`), next to the data layer in `asia-south1`.

```text
+-------------------------------------------------------------------+
|                         Student Browser                           |
|       Vanilla HTML, CSS, ES Modules + Firebase JS SDK             |
+-----------------+----------------------------------+--------------+
                  |                                  |
   Sign in,       |                                  | Same-origin API calls
   direct upload  |                                  | with verified identity
                  v                                  v
+-------------------------------+  +--------------------------------+
|      Firebase Spark           |  |   Vercel Hobby (Mumbai)        |
| - Auth (university email,     |  | - FastAPI backend              |
|   one-time code)              |  | - 14 agents on Google ADK      |
| - Firestore (data + vectors)  |<-| - Fail-closed moderation       |
| - Storage (tenant-isolated)   |  | - Daily planner and reminders  |
+-------------------------------+  +---------------+----------------+
                                                   |
                                                   v
                                    +------------------------------+
                                    | Gemini (primary AI)          |
                                    | Groq (fallback AI)           |
                                    | Brevo (sign-in code email)   |
                                    +------------------------------+
```

**Core principle:** Every change and every AI operation passes through the backend, where identity, university tenancy, section membership, and validation are checked before anything is written. The browser can read what it is allowed to see and upload files directly to storage, but it cannot write application data on its own.

The public share link, https://lockedin-karachi-2026.web.app, redirects to the primary app at https://lockedin-khi.vercel.app.

---

## 2. Frontend

- **Stack:** Vanilla HTML, CSS, and JavaScript ES modules, with no framework and no build step.
- **Screens:** Home dashboard, Academic Vault, Calendar and plan, Study Studio, Section Space, Groups, Feed, People, Rooms, Profile, and Activity.
- **Design:** Mobile-first app shell with a sidebar on desktop and a tab bar on phones, light and dark themes, 44px minimum touch targets, skip links, and accessible toast notifications.
- **Typography:** Atkinson Hyperlegible Next for interface text and Bricolage Grotesque for display headings.

---

## 3. Backend and Agents

- **Stack:** Python and FastAPI, with Pydantic validation on every request and every agent output.
- **Agents:** 14 implemented agents (13 language-model agents plus the deterministic Section Sync) coordinated by an Orchestrator on Google ADK. The wider 35-agent design is described in [04-AI-AGENTS.md](04-AI-AGENTS.md).
- **Models:** Gemini 3.5 Flash for heavier reasoning such as tutoring, planning, and exam prep. Gemini 3.5 Flash-Lite for fast, high-volume work such as filing, digests, deadline extraction, quizzes, matching, and moderation. Groq `openai/gpt-oss-20b` is the fallback when Gemini is rate limited.
- **Study retrieval:** Uploaded material is split into passages and embedded at 768 dimensions. Study answers retrieve the closest passages with Firestore vector search, then filter them against what the student is actually allowed to see: their own material, their section material, and university-shared material. If vector search is unavailable, retrieval falls back to an in-memory scan so studying keeps working.
- **Scheduled work:** The daily planner and reminder jobs run on a schedule and refuse to run without their secret.
- **Abuse limits:** AI routes are rate limited per student (30 requests per 10 minutes), and cross-origin access is an explicit allowlist.

---

## 4. Security and Multi-Tenancy

1. **Verified identity only.** Every account is tied to a university email address, confirmed with a one-time code. Codes are stored hashed, are single-use, and expire quickly.
2. **Tenant isolation.** Every record carries its university identity. Sections, vault items, and communities never leak across campuses.
3. **No direct client writes.** Application data changes only through the backend, where role, membership, and validation are enforced. Database and storage rules enforce the same boundaries at the data layer.
4. **Role-based access.** Students, class representatives (CRs), university admins, and platform admins have separate powers. CR powers apply only to their own section.
5. **Fail-closed moderation.** Anything shared beyond private is checked before it is published. If the safety check cannot run, sharing stops instead of publishing unchecked content.
6. **Privacy stripping.** A student's private record is readable only by that student. Peer cards shown to others omit email, weak topics, section memberships, and privacy settings.
7. **Auditability and Undo.** Every agent run is written to a transparent activity log, and reversible actions such as vault refiling and sharing changes can be undone in one click.

---

## 5. Data and Files

- **Firestore** in `asia-south1` holds tenant-isolated application data and the 768-dimension vectors used for study retrieval.
- **Storage** holds uploaded files under tenant-scoped paths. Files upload directly from the browser to storage, so large PDFs never pass through the API server. Uploads are capped at 10 MB, restricted to study file types, and cannot overwrite existing files.
- **13 universities** are configuration-ready with their verified email domains. Dawood University of Engineering and Technology (DUET) is the phase-1 pilot, with a live course and section catalog. Production carries real student data only.

---

## 6. Free-Tier Shape

lockedin runs in production with no credit card anywhere: Vercel Hobby, Firebase Spark, Brevo free email, and an unbilled Gemini key with a Groq fallback. Free quotas are hard limits, so if one runs out, the affected feature pauses until the quota resets instead of producing a bill. The architecture is shaped around that: direct-to-storage uploads, shared section material written once for a whole class, and per-student AI rate limits protecting the shared quota.

Quality is guarded by 126 backend tests and continuous integration on every change, with pinned dependencies so production behavior stays predictable.
