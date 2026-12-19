# lockedin Product Requirements Document

The product definition for lockedin: the problem, the users, the modules, what is live today, and how the product scales from the DUET phase-1 pilot. Feature status in this document distinguishes shipped behavior from roadmap intent; nothing on the roadmap is described as live.

## Document control

| Field | Detail |
| :--- | :--- |
| Document | `docs/PRD.md`, lockedin product requirements |
| Version | 1.1 |
| Status | Living document |
| Owner | [Abdul Hayy Khan](https://abdulhayykhan.dev) |
| Applies to | lockedin webapp, DUET phase-1 pilot and config-ready Karachi universities |
| Last updated | 2026-12-19 |

### Canonical sources

| Area | Source |
| :--- | :--- |
| Shipped behavior | Live product at https://lockedin-khi.vercel.app, share link https://lockedin-khi.web.app |
| Student-facing behavior | [USER-GUIDE.md](USER-GUIDE.md) |
| System design | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Agent inventory and status | [AI-AGENTS.md](AI-AGENTS.md) |
| Design system | [DESIGN.md](DESIGN.md) |

### Document conventions

| Convention | Meaning |
| :--- | :--- |
| Live | Implemented, tested, and available in production today |
| Roadmap | Specified intent, not yet live; never presented as shipped |
| Pilot | The DUET phase-1 rollout described in section 8 |
| Config-ready | University identity and email domains are configured; catalog and community seeding wait for that campus pilot |

## Table of contents

1. [Overview and vision](#1-overview-and-vision)
2. [Problem statement](#2-problem-statement)
3. [Goals and non-goals](#3-goals-and-non-goals)
4. [Users, roles, and personas](#4-users-roles-and-personas)
5. [Product modules](#5-product-modules)
6. [User flows](#6-user-flows)
7. [Trust, safety, and privacy requirements](#7-trust-safety-and-privacy-requirements)
8. [Pilot and scaling strategy](#8-pilot-and-scaling-strategy)
9. [Success metrics](#9-success-metrics)
10. [Risks and mitigations](#10-risks-and-mitigations)
11. [Assumptions and dependencies](#11-assumptions-and-dependencies)
12. [Out of scope](#12-out-of-scope)
13. [Open questions](#13-open-questions)
14. [Related documents](#14-related-documents)
15. [Change log](#15-change-log)

## 1. Overview and vision

lockedin is an AI academic and social platform for Karachi university students. It keeps a student's notes, deadlines, section, and study help in one place, and connects verified students across campuses. A team of 15 live AI agents files material, extracts deadlines, builds study plans, and answers from the student's own notes, so students spend their time studying instead of hunting through chat groups. The wider design specifies 36 agents; the remaining 21 are roadmap (see [AI-AGENTS.md](AI-AGENTS.md)).

| Item | Detail |
| :--- | :--- |
| Product name | lockedin |
| Tagline | Your whole semester, locked in. |
| Platform | Mobile-first web app, no install required |
| Identity | Verified university email with a one-time code |
| Current stage | Live in production; DUET phase-1 pilot |
| Business posture | Proprietary product being scaled with startup intent; all rights reserved |

**Vision.** Every student in Karachi has one place that holds their whole degree and a verified network of peers to learn with.

## 2. Problem statement

| # | Problem | Consequence |
| :---: | :--- | :--- |
| P1 | Course material is scattered across WhatsApp groups, Google Classroom, Google Drive, LMS portals, and personal phones | Students cannot find the right notes when they need them |
| P2 | Deadlines for quizzes, assignments, and presentations are announced in many places | Students miss assessments they never saw announced |
| P3 | When a semester ends, its material is lost | Past material cannot be reused for later courses, exams, or job preparation |
| P4 | Group projects have no clear owner per task | Work falls on one or two members and risks surface too late |
| P5 | Students rarely connect with peers in other sections or universities studying the same subjects | Study help stays trapped inside one classroom |
| P6 | Studying means re-reading everything with no signal about what matters | Revision time is spent evenly instead of on weak topics |

## 3. Goals and non-goals

### 3.1 Goals

| # | Goal | How the product addresses it |
| :---: | :--- | :--- |
| G1 | One home for the semester | Academic Vault files every upload by course and week, with summaries, key points, and flashcards |
| G2 | No missed deadlines | Smart Tracker extracts deadlines from announcements and syncs the whole section calendar |
| G3 | Study from your own material | Study Studio tutor answers with source citations; quizzes track weak topics; exam prep plans revision day by day |
| G4 | Sections coordinate once, not repeatedly | Section Space, CR publishing, student confirmations, and conflict flags replace repeated forwarding |
| G5 | Verified cross-campus community | Profiles, study buddy matching, feed, and study rooms across 13 Karachi universities |
| G6 | Automation students can trust | Every agent action is logged in Activity; reversible actions carry Undo; moderation fails closed |

### 3.2 Non-goals

| Non-goal | Reason |
| :--- | :--- |
| Replacing the university LMS or official records | lockedin is a student layer, not an institutional system of record |
| Anonymous or public-internet access | Verified student identity is the trust foundation |
| Native mobile apps at this stage | The mobile-first web app reaches every phone with no install |
| Open source distribution | The product is proprietary and being scaled as a startup |

## 4. Users, roles, and personas

Every account belongs to a verified student or staff member of a listed university. Sign-in uses the university email address confirmed with a one-time code sent by email; an optional password can be set for faster return sign-ins.

### 4.1 Roles

| Role | Who | Capabilities |
| :--- | :--- | :--- |
| Student | Any verified student | Personal vault, tracker, study tools, section spaces, groups, and social features |
| Class Representative (CR) | A student chosen by the section | Everything a Student can do, plus publish confirmed section deadlines and pin section material |
| University Admin | A society lead or staff member nominated per university | Course catalog, sections, and CR approvals for their university; anonymous campus trends (roadmap) |
| Platform Admin | The lockedin team | Add universities, review escalated reports, manage agent settings |

### 4.2 Personas

Personas are illustrative composites used for product decisions. They are not real users and carry no traction claims.

| Persona | Situation | Primary need |
| :--- | :--- | :--- |
| Ayesha, 3rd-semester BSCS | Six courses, four WhatsApp groups, keeps missing quiz dates | One calendar that fills itself |
| Hamza, CR of his section | Forwards the same announcement repeatedly and answers deadline questions all day | Post once and reach the whole section |
| Sana, final-year BSAI | Preparing for jobs and her final-year project | A profile that shows her work and peers from other universities |
| Ali, 1st-semester BSSE | New on campus, does not know where past papers or good notes live | A ready study plan and seniors to ask |

## 5. Product modules

Status uses the conventions in Document control. Roadmap features are listed so scope stays explicit; they are not live.

### 5.1 Academic Vault

| Feature | Description | Status |
| :--- | :--- | :--- |
| Multi-format upload | PDFs, slides, documents, links, and typed notes, up to 30 MB per file, uploaded directly from the browser to storage | Live |
| Auto-filing | Each item is filed into course, week, category, and tags by the Organizer agent, with Move or rename and Undo | Live |
| AI enrichment | Summary, key points, and flashcards per item; course outlines read into structured weekly topics | Live |
| Sharing levels | Private (default), Section, or University, chosen per item and changeable later | Live |
| Semantic retrieval | Material is chunked and embedded at 768 dimensions; study answers retrieve the closest passages the student may see | Live |
| Duplicate and version handling | Merge duplicates and keep newer versions of the same lecture together | Roadmap |
| Plain-language vault search | Search across semesters in natural language as a dedicated surface | Roadmap |

### 5.2 Smart Tracker

| Feature | Description | Status |
| :--- | :--- | :--- |
| Deadline extraction | Quizzes, assignments, and exams extracted from pasted announcements, screenshots, and outlines, reviewed before sharing | Live |
| Section confirmation | CR publishes confirmed deadlines; student proposals confirm by classmate or CR confirmation; conflicts are flagged for the CR | Live |
| Weekly study plan | Prioritized 7-day plan rebuilt around deadlines and weak topics | Live |
| Reminders | In-app reminders ordered by urgency, refreshed on a daily schedule | Live |
| Clash warnings | Alerts when several deadlines crowd the same days | Roadmap |
| Attendance and GPA tracking | Attendance minimum warnings and target-GPA planning | Roadmap |
| Push notifications | Web push delivery of reminders | Roadmap |

### 5.3 Study Studio

| Feature | Description | Status |
| :--- | :--- | :--- |
| Study Tutor | Answers grounded in the student's vault and shared section material, with source citations | Live |
| Practice quizzes | Generated from chosen material; attempts record weak topics that feed the plan | Live |
| Exam Prep | Day-by-day revision schedule with daily practice for a target exam date | Live |
| Past paper analysis | Repeated-topic detection across past papers | Roadmap |

### 5.4 Collaboration

| Feature | Description | Status |
| :--- | :--- | :--- |
| Section Space | Shared material and past papers per course and section, CR-pinned items on top | Live |
| Notes Hub | Shared class notes with upvotes so helpful notes rise | Live |
| Group Workspaces | Assignment brief split into skill-matched tasks with owners, deadlines, risk flags, and nudges | Live |
| Peer Q&A routing | Unanswered questions routed to strong peers, best answers collected | Roadmap |
| Section digest | Daily summary of section activity | Roadmap |

### 5.5 Social layer

| Feature | Description | Status |
| :--- | :--- | :--- |
| Student profile | University, degree, semester, skills, interests, and goals, with visibility controls | Live |
| Study Buddy Match | Suggested peers across universities by courses, skills, interests, goals, and weak topics | Live |
| Connections | Connection requests and management | Live |
| Feed | Question, Resource, Event, and Achievement posts, scoped to everyone or own university, moderation-checked | Live |
| Study rooms | Topic rooms with live chat across campuses | Live |
| Communities | One community per university, joined automatically at onboarding | Live |
| Interest communities, events board, reputation | Topic communities, hackathon and internship listings, points and leaderboards | Roadmap |

### 5.6 Trust and safety

| Feature | Description | Status |
| :--- | :--- | :--- |
| Fail-closed moderation | Everything shared beyond private is checked before publishing; if the check cannot run, sharing pauses | Live |
| Activity log and Undo | Every agent run is visible; reversible actions can be undone | Live |
| Privacy by default | Private is the default sharing level; email, weak topics, and section memberships are never shown on public profiles | Live |
| Personal-data guard | Automatic detection and removal of personal data in shared files | Roadmap |
| Academic integrity holds | Graded-work solutions held until the deadline passes | Roadmap |

## 6. User flows

The table summarizes the core flows. Student-facing steps live in [USER-GUIDE.md](USER-GUIDE.md); agent chains live in [AI-AGENTS.md](AI-AGENTS.md).

| # | Flow | Summary | Status |
| :---: | :--- | :--- | :--- |
| F1 | Sign in and onboarding | University email, one-time code, degree, semester, section, and courses; lands in section space and campus community | Live |
| F2 | Upload and organize | Upload, Organizer files it, Lecture Digest enriches it, Undo available | Live |
| F3 | Announcement to calendar (CR) | CR pastes announcement, Deadline Tracker extracts, CR publishes, Section Sync distributes, Planner and Reminder update | Live |
| F4 | Announcement to calendar (student) | Student proposes, classmates or CR confirm, conflicts flagged | Live |
| F5 | Daily plan | Home shows deadlines, reminders, and the 7-day plan | Live |
| F6 | Study and quiz | Tutor answers with citations; quiz records weak topics | Live |
| F7 | Exam preparation | Exam date set, revision plan and daily practice generated | Live |
| F8 | Group assignment | Brief split into skill-matched tasks with risk flags | Live |
| F9 | Share notes and past papers | Share to Section or University after moderation check | Live |
| F10 | Connect and study together | Buddy match, connection request, study room chat | Live |
| F11 | Feed and communities | Moderated posts scoped by visibility | Live |
| F12 | Peer Q&A routing | Weak answers routed to strong peers | Roadmap |
| F13 | End of semester | Archive, semester report, next-semester setup | Roadmap |
| F14 | New university joins | Configuration-only onboarding of a campus, no code change | Live for identity; catalog seeding per pilot |

## 7. Trust, safety, and privacy requirements

| Requirement | Product behavior |
| :--- | :--- |
| Verified identity only | Accounts require a university email domain from the configured list, confirmed by one-time code |
| Tenant isolation | Sections, vault items, and communities never leak across universities |
| Private by default | New vault items are Private until the student chooses Section or University |
| Fail-closed sharing | Moderation runs before anything shared becomes visible; on failure, sharing pauses |
| Transparency | Activity shows every agent action; reversible actions carry Undo |
| Minimal public profile | Email, weak topics, and section memberships are never public |
| Honest limits | Upload size, AI fair-use limits, and free-tier pauses are stated plainly to students |

## 8. Pilot and scaling strategy

### 8.1 Current stage

| Item | State |
| :--- | :--- |
| Production | Live, real student data only; all demo and testing data removed |
| Phase-1 pilot | Dawood University of Engineering and Technology (DUET), Karachi |
| DUET catalog | 104 selectable DUET sections and 29 BSAI courses for semesters 1 to 5 live |
| Other universities | 12 further Karachi universities config-ready (13 total) |
| Baseline users | 3 real DUET users at pilot start |

Config-ready universities: FAST NUCES, NED UET, Sir Syed UET, University of Karachi (UBIT), SZABIST, Bahria University, DHA Suffa University, MAJU, Iqra University, Hamdard University, IBA (Computer Science), and PNEC (NUST). Each has verified email domains configured; catalog, sections, and community seeding happen when that campus pilot starts.

### 8.2 Scaling sequence

| Stage | Focus | Exit signal |
| :--- | :--- | :--- |
| 1. DUET pilot | Spread section by section inside DUET; seed real notes and deadlines; measure quota use and onboarding friction | Sections retain weekly active students without manual pushing |
| 2. Harden | Monitoring and alerts, backups, admin and moderation handling, push notifications, queued vault ingest | Operations run without heroics at pilot scale |
| 3. Next campuses | Switch on config-ready universities one at a time, each with its own tenant, catalog, and CRs | A second campus reaches the same retention signal |
| 4. Agent roadmap | Ship the remaining 21 agents in phases as usage justifies them | Each agent moves a metric in section 9 |
| 5. Revenue stage | Deliberate move off free tiers when revenue starts: paid hosting, higher AI quotas, custom domain, Terms and Privacy Policy | Unit economics support the upgrade |

The product is proprietary. The repository is public for viewing and evaluation; licensing and partnership inquiries go to the owner.

## 9. Success metrics

Metrics are defined now and measured from the pilot. No target is claimed as achieved; the baseline is 3 real DUET users with real data only.

| Metric | What it shows | Baseline |
| :--- | :--- | :--- |
| Weekly active students per section | lockedin is becoming the section's primary academic tool | Pilot start |
| Share of deadlines added by agents vs manually | The tracker saves real effort | Pilot start |
| Missed-deadline reports | Fewer missed deadlines over a semester | Pilot start |
| Files filed correctly without manual move | The vault organizes itself | Pilot start |
| Quizzes taken per student per week | Students study inside the app | Pilot start |
| Shared notes and past papers per section | The collaboration loop works | Pilot start |
| Cross-university connections and room sessions | The social layer connects campuses | Pilot start |
| Undo rate on agent actions | Agents make few wrong decisions | Pilot start |
| Quota headroom (email, database reads, AI) | Free-tier limits are understood before they bite | Monitored from pilot start |

## 10. Risks and mitigations

| Risk | Impact | Mitigation |
| :--- | :--- | :--- |
| Agent extracts a wrong deadline | Section plans around a wrong date | Review before sharing, CR confirmation, classmate confirmations, conflict flags, Undo |
| Copyrighted or graded material is shared | Takedown and trust risk | Visibility controls, moderation, reporting; academic integrity agent on roadmap |
| Personal data leaks in shared files | Privacy harm | Private by default, moderation before sharing; personal-data guard on roadmap |
| Low adoption in a section | Empty section, no retention | CRs as champions; seed real notes and deadlines; grow section by section |
| Free-tier quota exhaustion | Features pause until reset | Per-student AI rate limits, shared material written once, honest in-app messaging, monitored headroom |
| AI provider rate limits at peak | Study features slow during exam weeks | Fast model for high-volume work, Groq fallback, fail-closed moderation pauses sharing rather than publishing unchecked |
| University email delivery problems | Students cannot sign in | One-time codes sent through Brevo, chosen because university inboxes quarantined other senders; resend flow with guidance |
| Copying of the product | Startup position weakened | Proprietary license; repository visibility reviewed as traction grows |

## 11. Assumptions and dependencies

| Assumption or dependency | Note |
| :--- | :--- |
| Students have university email addresses | Identity and tenancy depend on verified domains |
| CRs will champion their sections | Section-level adoption is social, not only technical |
| Free tiers remain available at pilot scale | Vercel Hobby, Firebase Spark, Brevo, and unbilled Gemini with Groq fallback; see [ARCHITECTURE.md](ARCHITECTURE.md) |
| Uploaded material quality varies | Tutor and quiz quality depend on the notes behind them; citations let students verify |
| One maintainer at pilot stage | Scope discipline and honest limitations matter more than feature breadth |

## 12. Out of scope

| Out of scope | Note |
| :--- | :--- |
| Native Android and iOS apps | Mobile-first web app covers phones without install |
| Direct LMS or portal integrations | Announcements arrive by paste or screenshot today |
| Grade submission or official university records | lockedin is not a system of record |
| Universities outside Karachi and non-tech degrees | Revisit after Karachi campuses prove retention |
| Paid plans at pilot stage | Revenue stage is stage 5 of the scaling sequence |

## 13. Open questions

| Question | Why it matters |
| :--- | :--- |
| Which DUET sections beyond BSAI-5A and BSCS-5C join first? | Catalog seeding and CR recruitment follow section demand |
| What weekly-active threshold marks a section as retained? | Defines the stage 1 exit signal with real numbers |
| When does the repository move from public to private? | Balances portfolio value against startup protection |
| What is the first revenue surface? | Determines when free tiers are deliberately replaced |

## 14. Related documents

| Document | Contents |
| :--- | :--- |
| [User Guide](USER-GUIDE.md) | Student-facing guide to using lockedin |
| [Architecture](ARCHITECTURE.md) | System design, tenancy, and security model |
| [AI Agents](AI-AGENTS.md) | All 36 specified agents and the 15 implemented |
| [Design](DESIGN.md) | Exact design tokens, components, and style rules from the frontend code |

## 15. Change log

| Version | Date | Change |
| :--- | :--- | :--- |
| 1.0 | 2026-12-05 | Initial product requirements: vision, modules, personas, flows, metrics |
| 1.1 | 2026-12-11 | Restructured to professional documentation standard: document control, table of contents, numbered sections, status-labelled feature tables, pilot and scaling strategy, honest baseline metrics. Corrected stale framing: one-time code sign-in, Private/Section/University sharing, DUET phase-1 pilot, proprietary startup direction |
