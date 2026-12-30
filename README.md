<div align="center">

# 🔒 lockedin

### Your whole semester, locked in.

**An AI academic and social platform for Karachi university students.**
Notes that organize themselves. Deadlines that sync your whole section.
A study tutor that answers from your own material, with sources.

<br>

[![Live App](https://img.shields.io/badge/▶_Live_App-lockedin--khi.vercel.app-6C3CE9?style=for-the-badge)](https://lockedin-khi.vercel.app)
[![Share Link](https://img.shields.io/badge/Share_Link-lockedin--khi.web.app-FFCA28?style=for-the-badge&logo=firebase&logoColor=black)](https://lockedin-khi.web.app)

<br>

![Tests](https://img.shields.io/badge/tests-CI_verified-2EA44F?style=flat-square)
![Agents](https://img.shields.io/badge/AI_agents-15_implemented-6C3CE9?style=flat-square)
![Universities](https://img.shields.io/badge/universities-13_config--ready-0A66C2?style=flat-square)
![Python](https://img.shields.io/badge/Python-FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![Gemini](https://img.shields.io/badge/Google_ADK-Gemini-4285F4?style=flat-square&logo=google&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-Postgres-3ECF8E?style=flat-square&logo=supabase&logoColor=white)
![Vercel](https://img.shields.io/badge/Vercel-Hobby-000000?style=flat-square&logo=vercel&logoColor=white)
![Status](https://img.shields.io/badge/status-live_in_production-EA4AAA?style=flat-square)
![License](https://img.shields.io/badge/license-proprietary-red?style=flat-square)

<br>

**Phase-1 pilot: Dawood University of Engineering & Technology (DUET), Karachi**

</div>

---

## ✨ Why lockedin exists

Every semester, the same chaos repeats. Slides live in one WhatsApp group, past papers in another, deadlines are announced in three places and missed in all of them, and group projects run on guesswork. When the semester ends, everything learned disappears with it.

**lockedin puts the whole degree in one place**, and a team of AI agents keeps it organized, synced, and searchable, so students spend their time studying instead of hunting for material.

| 😩 The problem | 🔒 The lockedin answer |
| :--- | :--- |
| Notes scattered across WhatsApp, Drive, LMS portals, and phones | **Academic Vault** files every upload by course and week, with summaries, key points, and flashcards |
| Quizzes and assignments announced informally, then missed | **Smart Tracker** extracts deadlines from announcements and syncs the whole section calendar |
| Studying means re-reading everything, with no idea what matters | **Study Studio** tutor, quizzes, and exam plans grounded in your own notes, with citations |
| Group projects with unclear tasks and silent teammates | **Group Workspaces** split briefs by member skills and flag deadline risk early |
| Students trapped inside one campus bubble | **Social layer** connects verified students across 13 Karachi universities |

---

## 🚀 What you can do

<table>
<tr>
<td width="50%" valign="top">

### 📚 Academic Vault
Upload PDFs, slides, docs, links, or notes. Agents file each item into the right course and week, write the summary, pull out key points, make flashcards, and index it for search. Share with your section, your university, or keep it private. Every automated filing can be undone.

</td>
<td width="50%" valign="top">

### 🗓️ Smart Tracker
Paste a WhatsApp announcement or screenshot. The deadline is extracted, confirmed by your CR or classmates, and pushed to every section calendar, study plan, and reminder list automatically.

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 🎓 Study Studio
Ask the **Study Tutor** anything and get answers grounded in your vault and shared section material, with source citations. Chat with the **Personal AI assistant**, grounded in your material, deadlines, courses, and weak topics. Optionally connect your own Gemini, Groq, OpenAI, or OpenRouter key in onboarding or Profile, plus an optional fallback key in Profile; routing is automatic: your primary key, then your fallback key, then lockedin platform Gemini, then platform Groq, with no waiting through retries on a failed key; moderation always stays on platform AI. Generate quizzes that track your weak topics, and get a day-by-day **Exam Prep** plan for the final stretch.

</td>
<td width="50%" valign="top">

### 👥 Section Space and Groups
Your section gets a shared home for notes, past papers, and CR-pinned material, with peer upvotes. Group workspaces turn an assignment brief into skill-matched tasks with owners, deadlines, and risk flags.

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 🌐 Social, across campuses
Verified student profiles, AI **Study Buddy Match** across universities, connection requests, a moderated feed, and cross-university study rooms with live chat. Only real students, because every account is tied to a verified university email.

</td>
<td width="50%" valign="top">

### 🛡️ Trust, safety, and trace
Fail-closed moderation checks everything before it is shared. Every agent action is written to a transparent activity log, and reversible actions come with one-click **Undo**. Nothing happens to your material in the dark.

</td>
</tr>
</table>

---

## 🤖 The agent team

Fifteen agents are implemented and live, coordinated by an **Orchestrator** on Google ADK with schema-validated outputs. The wider 36-agent design is the roadmap.

| Agent | What it does |
| :--- | :--- |
| 🧭 **Orchestrator** | Routes every event to the right specialist agent |
| 🗂️ **Organizer** | Files uploads into course, week, category, and tags |
| 📝 **Lecture Digest** | Summaries, key points, and flashcards from study material |
| 🧾 **Outline Parser** | Reads course outlines into structured course plans |
| ⏰ **Deadline Tracker** | Extracts deadlines from announcements and screenshots |
| 🗓️ **Planner** | Builds a prioritized 7-day study plan around your deadlines |
| 🔔 **Reminder** | Keeps the right nudges in front of you at the right time |
| 🎓 **Study Tutor** | Grounded answers with citations from your own material |
| ❓ **Quiz Generator** | Quizzes that find and record your weak topics |
| 🏁 **Exam Prep** | Day-by-day revision schedules with daily practice |
| 🔄 **Section Sync** | CR publishing, student proposals, confirmations, conflict flags |
| 🧩 **Group Project Manager** | Splits briefs into skill-matched tasks and tracks risk |
| 🤝 **Study Buddy Match** | Matches you with peers across Karachi campuses |
| 🛡️ **Moderation** | Fail-closed safety check on everything shared |
| 💬 **Personal AI Assistant** | Grounded chat over your material, deadlines, courses, and weak topics, with optional bring-your-own-key |

<details>
<summary><b>How an upload becomes study material</b></summary>

<br>

1. A student uploads a lecture file. It goes straight from the browser to secure storage.
2. The **Orchestrator** hands it to the **Organizer**, which identifies the course, week, and category.
3. **Lecture Digest** or **Outline Parser** reads it and produces a summary, key points, and flashcards.
4. The text is chunked and embedded at 768 dimensions, ready for vector search.
5. The item lands in the Vault, filed and searchable, with an **Undo** button if the filing is wrong.
6. Later, the **Study Tutor** retrieves the exact passages and answers with citations back to the source.

</details>

<details>
<summary><b>The 36-agent roadmap</b></summary>

<br>

The remaining 21 agents are fully specified in [docs/AI-AGENTS.md](docs/AI-AGENTS.md), covering deeper planning, analytics, career preparation, and campus services. They ship in phases, and the README only claims what is live today: **15 implemented, 21 on the roadmap.**

</details>

---

## 🏗️ Architecture

```mermaid
flowchart TB
    subgraph Browser["🎓 Student Browser"]
        FE["Vanilla HTML, CSS, ES Modules<br/>zero build step"]
    end

    subgraph Vercel["▲ Vercel Hobby, Mumbai bom1"]
        API["FastAPI backend<br/>auth, tenancy, rate limits"]
        AGENTS["Google ADK agent team<br/>15 agents, schema-validated"]
        API --> AGENTS
    end

    subgraph Supabase["Supabase, ap-south-1"]
        AUTH["Auth<br/>verified university email + OTP"]
        FS[("Supabase Postgres<br/>tenant-isolated data")]
        VEC["Vector search<br/>768-dim find_nearest"]
        ST["Supabase Storage<br/>signed uploads, 30 MB"]
    end

    subgraph AI["🧠 AI providers, free tier"]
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

**One origin, close to home.** The frontend and backend ship together on Vercel, with backend functions pinned to Mumbai (`bom1`), right next to Supabase Postgres in `ap-south-1`. Files never pass through the API server. They upload directly from the browser to a private Supabase Storage bucket through short-lived signed URLs the backend issues after auth and tenant checks, which keeps PDFs fast and the backend light. Identical files are stored once by content hash.

---

## 🧰 Tech stack

| Layer | Choice | Why it fits |
| :--- | :--- | :--- |
| **Frontend** | Vanilla HTML, CSS, ES Modules | Zero build step, fast on any phone, simple to host anywhere |
| **Backend** | Python, FastAPI | Async API with clean routers and automatic validation |
| **Agents** | Google ADK, Gemini 3.5 Flash / Flash-Lite | Structured, schema-validated agent outputs |
| **Embeddings** | Gemini Embedding, 768 dimensions | Semantic search over every student's material |
| **Fallback AI** | Groq, openai/gpt-oss-20b | Study features survive Gemini rate-limit bursts |
| **Data and auth** | Backend session tokens, Supabase Postgres, Supabase Storage | Verified identity, tenant isolation, vector search |
| **Email codes** | Brevo SMTP | Sign-in codes that reach strict university inboxes |
| **Hosting** | Vercel Hobby, Firebase Hosting redirect (share link only) | Same-origin app, shareable link, no credit card |
| **Quality** | Backend test suite, GitHub Actions CI | Pinned dependencies, verified on every change |

---

## 🏫 Built for Karachi campuses

Thirteen universities are configuration-ready, each with its verified email domains. **DUET is the phase-1 pilot**, with a live course and section catalog, and production carries real student data only.

| University | Status |
| :--- | :---: |
| Dawood University of Engineering & Technology | 🟢 Phase-1 pilot |
| FAST NUCES Karachi, NED UET, Sir Syed UET, University of Karachi (UBIT) | ⚪ Config ready |
| SZABIST, Bahria, DHA Suffa, MAJU, Iqra, Hamdard, IBA, PNEC NUST | ⚪ Config ready |

Students join with their university email, pick their degree, semester, section, and courses, and land in their section space and campus community automatically. Class representatives get section-level tools to publish confirmed deadlines and pin material for everyone.

---

## 🔐 Security highlights

- ✅ **Verified identity only.** Every account is tied to a university email, confirmed with a one-time code. Codes are stored hashed, single-use, and short-lived.
- ✅ **Tenant isolation.** Every document carries its university identity. Sections, vault items, and communities never leak across campuses.
- ✅ **No direct client writes.** The browser cannot write application data. Every change passes through the backend, where role, membership, and validation are enforced.
- ✅ **Fail-closed moderation.** If the safety check cannot run, sharing stops. Unsafe content never slips through on an error.
- ✅ **Abuse limits.** AI routes are rate limited per student, CORS is an explicit allowlist, and scheduled jobs refuse to run without their secret.
- ✅ **Personal keys stay encrypted.** A connected student AI key is stored AES-256-GCM encrypted, is never returned to the browser or written to logs or Activity, and can be replaced or deleted at any time.
- ✅ **Full traceability.** Every agent run is logged, and reversible actions can be undone.

---

## 💸 Runs on free tiers, honestly

lockedin runs in production with **no credit card anywhere**: Vercel Hobby, Supabase, Brevo free email, and an unbilled Gemini key with a Groq fallback.

The honest trade-off: free quotas are hard limits. If one runs out, the affected feature pauses until the quota resets instead of producing a bill. That is the right failure mode for a student platform, and the architecture is shaped around it, with direct-to-storage uploads, shared section material written once for a whole class, and per-student AI rate limits protecting the shared quota.

---

## 🗺️ Roadmap

- 🟢 **Now:** DUET phase-1 pilot, real students, real courses, 15 live agents
- 🔜 **Next:** Grow section by section, deepen study analytics and weak-topic tracking
- 🔭 **Later:** The remaining 21 roadmap agents, more universities live, career and FYP support

---

## 📖 Documentation

| Document | What is inside |
| :--- | :--- |
| [User Guide](docs/USER-GUIDE.md) | How students use lockedin, step by step |
| [User Flows](docs/USER-FLOWS.md) | Every user journey, current flaws, and the prioritized fix plan |
| [Product Requirements](docs/PRD.md) | Problem, vision, modules, DUET pilot strategy, metrics, and scope |
| [Architecture](docs/ARCHITECTURE.md) | System design, tenancy, security model, decisions, and known limitations |
| [AI Agents](docs/AI-AGENTS.md) | All 36 specified agents, the 15 live, chains, and guardrails |
| [Design](docs/DESIGN.md) | Exact design tokens, components, and style rules from the frontend code |
| [Roadmap](docs/ROADMAP.md) | Pilot-first plan: DUET, hardening, next campuses, remaining agents |
| [Privacy Policy](docs/PRIVACY.md) | What student data is collected, why, and who can see it |
| [Terms of Service](docs/TERMS.md) | Rules for using lockedin, content ownership, and AI disclaimers |
| [Security](docs/SECURITY.md) | How to report a vulnerability, scope, and security measures |
| [Admin and Safety](docs/ADMIN-AND-SAFETY.md) | Admin queue, moderation, CR claims, and push operation |
| [Changelog](docs/CHANGELOG.md) | What has shipped, by date |

---

<div align="center">

[![GitHub](https://img.shields.io/badge/GitHub-abdulhayykhan-181717?style=for-the-badge&logo=github&logoColor=white)](https://github.com/abdulhayykhan)
[![Live App](https://img.shields.io/badge/Try_lockedin-live_now-6C3CE9?style=for-the-badge)](https://lockedin-khi.web.app)

**Your whole semester, locked in.** 🔒

© 2026 [Abdul Hayy Khan](https://abdulhayykhan.dev). All rights reserved. See [LICENSE](LICENSE).

</div>
