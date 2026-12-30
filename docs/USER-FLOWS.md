# lockedin User Flows

The complete flow reference for lockedin: every user journey from discovery to semester rollover, what the shipped product does today, where each flow breaks or confuses, and the prioritized plan to fix it. Current behavior and Target behavior are kept strictly separate throughout. All P0, P1, and P2 fixes shipped on 2026-12-13 and are marked Shipped in section 23, with two stated exceptions: Privacy and Terms still need legal counsel review (UF-P1-13), and live browser push delivery is not yet verified on a real device even though VAPID keys are provisioned (UF-P2-07). Flow sections written before that ship keep their Current and Target wording as the design record; section 23 is the authoritative shipped status.

## Document control

| Field | Detail |
| :--- | :--- |
| Document | `docs/USER-FLOWS.md`, lockedin user flow reference and flow fix plan |
| Version | 1.3 |
| Status | Living document |
| Owner | [Abdul Hayy Khan](https://abdulhayykhan.dev) |
| Applies to | lockedin webapp, DUET phase-1 pilot and config-ready Karachi universities |
| Last updated | 2026-12-19 |

### Canonical sources

| Area | Source |
| :--- | :--- |
| Shipped screens and labels | `frontend/*.html` and `frontend/js/pages/*.js` |
| Shipped behavior and permissions | `backend/app/routers/`, `backend/app/models/`, `backend/app/agents/`, `backend/app/services/` |
| Student-facing behavior | [USER-GUIDE.md](USER-GUIDE.md) |
| Product definition and module status | [PRD.md](PRD.md) |
| Agent inventory and status | [AI-AGENTS.md](AI-AGENTS.md) |
| Sequence and scaling intent | [ROADMAP.md](ROADMAP.md) |
| Design system and content standard | [DESIGN.md](DESIGN.md) |

Where a document and the shipped code disagree, this document follows the code and records the disagreement as a flaw in the affected flow.

### Document conventions

| Convention | Meaning |
| :--- | :--- |
| Current | Implemented and reachable in the shipped frontend and backend today |
| Target | Planned behavior. Not live. Fixes shipped on 2026-12-13 are marked Shipped in section 23, not Target |
| Actor | The person or role performing the flow |
| Entry | The screen, control, or event that starts the flow |
| Decision | A branch the user, the system, or an agent must resolve inside the flow |
| Failure / empty | Error states, blocked states, and first-run empty states |
| Current flaw | A grounded defect, gap, or confusion in the Current flow, with the evidence named |
| Planned fix | The Target change that closes the flaw |
| P0 | Fix before wider pilot spread. Blocks activation, trust, or the core deadline and material loop |
| P1 | Fix in the next hardening pass. Important, but the pilot can run without it |
| P2 | Later. Valuable depth, scale, or polish after P0 and P1 land |

### Flow template

Every flow in sections 3 to 21 uses the same fields, in the same order: actor, goal, entry, steps, decisions, success, failure / empty, current flaw, planned fix, and priority. Short flows compress the fields into fewer lines, but no field is dropped.

## Table of contents

1. [Overview and actors](#1-overview-and-actors)
2. [Flow map](#2-flow-map)
3. [Discovery and landing](#3-discovery-and-landing)
4. [Sign-in](#4-sign-in)
5. [Onboarding](#5-onboarding)
6. [First-day activation](#6-first-day-activation)
7. [Dashboard](#7-dashboard)
8. [Academic Vault](#8-academic-vault)
9. [Calendar, deadlines, plan, and reminders](#9-calendar-deadlines-plan-and-reminders)
10. [Study Studio](#10-study-studio)
11. [Section Space](#11-section-space)
12. [Groups](#12-groups)
13. [People, study buddies, connections, and messages](#13-people-study-buddies-connections-and-messages)
14. [Feed](#14-feed)
15. [Study rooms](#15-study-rooms)
16. [Profile and privacy](#16-profile-and-privacy)
17. [Activity and Undo](#17-activity-and-undo)
18. [Safety, moderation, and reporting](#18-safety-moderation-and-reporting)
19. [Limits and quota](#19-limits-and-quota)
20. [Semester rollover and archive](#20-semester-rollover-and-archive)
21. [Admin and CR operations](#21-admin-and-cr-operations)
22. [Current versus Target summary](#22-current-versus-target-summary)
23. [Prioritized fix plan](#23-prioritized-fix-plan)
24. [Related documents](#24-related-documents)
25. [Change log](#25-change-log)

## 1. Overview and actors

lockedin is a mobile-first web app for verified Karachi university students. The core loop is academic: material goes into the Vault, deadlines come out of class announcements, the plan and reminders keep the week in order, and Study Studio answers and quizzes from the student's own material. Section Space and Groups coordinate the class. People, Feed, and Rooms form a secondary social layer across campuses.

### 1.1 Actors

| Actor | Who | Flow-relevant capabilities |
| :--- | :--- | :--- |
| Visitor | Anyone on the public landing page | Read the pitch, supported universities, privacy summary, and FAQ; start sign-in |
| Student | Verified student who finished onboarding | Vault, Calendar, Study, Section Space, Groups, People, Feed, Rooms, Profile, Activity |
| Class Representative (CR) | Student recorded as `crUid` for the cohort after an approved claim, transfer, or admin assignment; a self-declared `cr` role grants nothing | Everything a Student can do, plus publish deadlines as confirmed and pin section material |
| University Admin | `university_admin` role for one university tenant | Admin queue, CR claim decisions, and catalog duties through the shipped admin surface (`frontend/admin.html`); see section 23 for shipped status |
| Platform Admin | `platform_admin` role | Admin queue and operations through the shipped admin surface; university setup remains a manual operation; see section 23 for shipped status |
| Agents | The 15 live agents in [AI-AGENTS.md](AI-AGENTS.md) | File and enrich uploads, extract deadlines, build plans and reminders, answer and quiz, split group work, match buddies, moderate shares. Every run is logged in Activity |

### 1.2 Surfaces and navigation

| Surface | File | Primary job |
| :--- | :--- | :--- |
| Landing | `frontend/index.html` | Discovery, trust, sign-in entry |
| Sign in | `frontend/login.html` | One-time code and password sign-in |
| Set up your profile | `frontend/onboarding.html` | Degree, semester, section, courses, matching inputs |
| Home | `frontend/dashboard.html` | Today, Coming up, Reminders, Your sections, quick actions |
| Vault | `frontend/vault.html` | Add, browse, preview, move, rename, delete material |
| Calendar | `frontend/calendar.html` | Add deadlines from a message, Upcoming deadlines, This week's plan |
| Study | `frontend/study.html` | Personal AI assistant chat, Ask the tutor, Practice quiz, Exam prep |
| Admin | `frontend/admin.html` | Admin queue, reports, CR claims (admin roles only) |
| Section Space | `frontend/section.html` | Shared material and past papers, Class notes |
| Groups | `frontend/groups.html` | Group projects, Your groups, Tasks |
| People | `frontend/people.html` | Find study buddies, Suggested for you, Connections |
| Feed | `frontend/feed.html` | Moderated cross-campus posts |
| Study rooms | `frontend/rooms.html` | Rooms list and Chat |
| Profile | `frontend/profile.html` | Student Profile, Edit profile |
| Activity | `frontend/activity.html` | Agent run log with Undo |

Signed-in navigation groups pages as Plan (Home, Calendar, Study), Material (Vault, Section, Groups), Connect (Feed, People, Rooms), and You (Profile, Activity). On phones a tab bar carries Home, Vault, Calendar, Study, and More, and More opens the full grouped list. Navigation was regrouped on 2026-12-13 so the academic core leads and social surfaces sit last under Connect.

### 1.3 Reading rules

| Rule | Detail |
| :--- | :--- |
| Labels are quoted | Control and heading text in bold is the shipped label, for example **Find deadlines** or **Check these before sharing** |
| Current before Target | Each flow describes Current behavior first. Planned fixes never rewrite the Current steps |
| Parallel P0 work | Nine P0 fixes shipped on 2026-12-13: first-day checklist, contributor credit with upload benefit call to action, deadline simplification with CR explanation, opt-in email deadline reminders, study coverage signal, social de-emphasis, group invite link, and trust labels. They are marked Shipped in the affected flows, section 22, and section 23 |
| Evidence over intent | If the backend supports an action but no shipped screen exposes it, the flow says so. A reachable API is not a user flow |

## 2. Flow map

The map shows the Current core loop including the P0 fixes shipped on 2026-12-13. Dashed nodes are Target or roadmap, not live.

```mermaid
flowchart TD
    A[Visitor on landing page] --> B[Sign in: 6-digit code or password]
    B --> C{Profile complete?}
    C -- No --> D[Onboarding: degree, semester, section, courses]
    C -- Yes --> E[Home dashboard]
    D --> E
    E -.-> F[First-day checklist]
    F -.-> G
    F -.-> H
    E --> G[Vault: upload, link, note]
    G --> G1[Organizer files by course and week]
    G1 --> G2[Digest: summary, key points, flashcards]
    G --> G3{Visibility}
    G3 -- Private --> G4[Only the owner]
    G3 -- Section or Public university --> G5[Moderation check, fail closed]
    G5 -- Allow --> G6[Section Space and study retrieval]
    G5 -- Block or unavailable --> G4
    E --> H[Calendar: paste announcement or screenshot]
    H --> H1[Find deadlines: extraction]
    H1 --> H2[Check these before sharing: review]
    H2 --> H3{Actor}
    H3 -- CR --> H4[Share as confirmed]
    H3 -- Student --> H5[Share for classmates to confirm]
    H5 --> H6[Classmates: This date is right]
    H6 --> H7{3 confirmations or CR confirm}
    H7 -- Yes --> H8[Confirmed deadline]
    H5 --> H9{Dates disagree: conflict}
    H9 -.-> H10[Target P1: CR resolve in UI]
    H4 --> H8
    H8 --> I[Planner: 7-day plan]
    I --> J[Reminders in app]
    J -.-> J1[Opt-in email reminders]
    G6 --> K[Study: tutor, quiz, exam prep]
    K --> K1[Weak topics recorded]
    K1 --> I
    K -.-> K2[Study coverage signal]
    E --> L[Section Space: notes, upvote, CR pin]
    E --> M[Groups: create, invite, brief, tasks, risk, nudge]
    M -.-> M1[Group invite link]
    E --> N[People, Feed, Rooms: social layer]
    N -.-> N1[Social de-emphasis]
    E --> O[Profile and privacy]
    E --> P[Activity and Undo]
    G6 -.-> Q[Contributor credit and trust labels]
    E -.-> R[Target P1 and P2: semester rollover and archive]
    R -.-> D
```

## 3. Discovery and landing

### 3.1 Landing page to sign-in

| Field | Detail |
| :--- | :--- |
| Actor | Visitor, usually arriving from a shared link, a CR message, or a campus post |
| Goal | Decide in under a minute whether lockedin is for them and start sign-in |
| Entry | `frontend/index.html`, share link https://lockedin-khi.web.app |
| Priority | P0 for trust-label accuracy, P1 for pilot-state honesty |

Steps (Current):

1. The hero states the tagline, "Your whole semester, locked in.", the audience line "For students at 13 Karachi tech universities", and a three-part promise: upload a lecture and it lands in the right course and week, paste a WhatsApp announcement and the deadline reaches the whole section, and lockedin plans the week and quizzes before the exam.
2. A product mock shows a sample student home with Today tasks, Vault items, a deadline marked "Confirmed by CR", an Organizer filing line with **Undo**, and a readiness percentage.
3. **Sign in with university email** is the primary action. **See how a week works** scrolls to the week narrative.
4. "One week with lockedin" walks Monday to Thursday: upload the lecture once, catch every deadline, know what to study today, walk into the quiz ready.
5. "Everything your degree needs, in one place" presents Academic Vault, Smart Tracker, Study Tutor and exam prep, Section Space and groups, and study buddies across campuses.
6. "Your notes stay yours" covers students only, per-item visibility choice, safety check before sharing, and the activity log.
7. FAQ answers who can use it, cost, whether classmates can see uploads, wrong filing, and phone support.
8. The closing call to action, "Start this semester locked in.", sets a two-minute setup expectation and repeats **Sign in with university email**.

Decisions: sign in now, keep reading, or leave. There is no guest preview, no sample section, and no way to check whether the visitor's own section is already active before signing in.

Success: the visitor understands the verified-email requirement and reaches sign-in with the correct expectation that material starts private.

Failure / empty: a student from a config-ready university whose pilot has not started can sign in and onboard, then find an empty course catalog and empty social surfaces. The landing page does not distinguish the live DUET pilot from config-ready campuses. A visitor without a university email discovers the hard gate only at sign-in.

Current flaw: three trust mismatches. First, the trust section and FAQ say visibility can be "Private, your section, your university or public", but the shipped Vault offers only **Private**, **Section**, and **Public (university)**; there is no open-internet public option, and the copy overpromises in the direction students fear most. Second, the hero mock implies a populated, confirmed, ready state that a first student in an empty section will not see. Third, "13 Karachi tech universities" reads as 13 live campuses, while only DUET has a live catalog and sections.

Planned fix (Target): trust labels that match shipped behavior exactly, a pilot-state line that names DUET as the live pilot and other campuses as opening in sequence, and first-run expectation copy tied to the first-day checklist in section 6. Part of the shipped P0 trust-label work.


## 4. Sign-in

Identity is a verified university email. The backend validates the domain against the configured university list, including student subdomains such as `name@students.duet.edu.pk`, and the university tenant is derived from the email, never chosen by the student.

### 4.1 Sign in with a 6-digit code

| Field | Detail |
| :--- | :--- |
| Actor | New or returning student without a password, or any student recovering access |
| Goal | Prove control of the university inbox and enter the app |
| Entry | **Sign in** or **Sign in with university email** on the landing page, then the **6-digit code** tab on `frontend/login.html` |
| Priority | P1 |

Steps (Current):

1. The student enters the **University email** and chooses **Email me a sign-in code**.
2. The backend validates the domain, generates a single-use 6-digit code, stores it hashed with an expiry, and sends it by email through Brevo.
3. The student enters the **6-digit verification code**, optionally sets a password of at least 8 characters under "Set a password for faster sign-in next time (optional)", and chooses **Verify & sign in**.
4. On success the code is consumed, the session starts, and the student is routed to onboarding if the profile is incomplete or to Home if it is complete.
5. **Resend code** issues a fresh code. Only the newest code works.

Decisions: set a password now or stay code-only; resend or wait for a slow university inbox; correct the email address and restart.

Success: verified session with the correct university tenant, and a password set if the student chose one.

Failure / empty: unsupported domain is rejected with guidance to use the address the university issued. Wrong, expired, or already-used codes are rejected with a request for a new code. Code delivery can be delayed or filtered by university mail servers; the user guide advises checking spam, but the sign-in screen itself carries no spam or delay guidance. Send attempts are rate limited per address and per network address, and the shared email quota is 300 messages per day, so heavy resending can pause sign-in for everyone.

Current flaw: the code expiry is enforced by the backend but never stated on screen, so a student cannot tell whether to wait or resend. There is no visible resend cooldown or attempt count. The optional password field appears inside the code step, where first-time students may read it as required despite the optional label.

Planned fix (Target): state the expiry and resend timing on screen, add spam and university-inbox delay guidance beside **Resend code**, and visually separate the optional password from the required code. P1.

### 4.2 Sign in with password

| Field | Detail |
| :--- | :--- |
| Actor | Returning student who set a password during a code sign-in |
| Goal | Enter without waiting for email delivery |
| Entry | **Password** tab on the sign-in screen |
| Priority | P1 |

Steps (Current):

1. The student enters the university email and password and chooses **Sign in with password**.
2. On success the student is routed to onboarding or Home exactly as in the code flow.
3. "Forgot password or first time? Use a 6-digit code" switches back to the code tab, which is also the only recovery path.

Decisions: retry the password, or fall back to a code and set a new password during verification.

Success: session started with no email round trip.

Failure / empty: incorrect credentials return a combined email-or-password error that points to the code fallback. A student who never set a password gets the same error with no hint that a code is required first.

Current flaw: there is no change-password or set-password surface after sign-in, so the password can only be set or reset during a code verification. Password rules beyond the 8-character minimum are not stated.

Planned fix (Target): password management in Profile, with the code flow kept as recovery. P1.

### 4.3 Supported university check

| Field | Detail |
| :--- | :--- |
| Actor | Visitor or student unsure whether their campus is supported |
| Goal | Confirm eligibility before attempting sign-in |
| Entry | "Which universities are supported?" on the sign-in screen |
| Priority | P1 |

Steps (Current): the sign-in screen loads the configured university list from the backend and names all 13, with a note that student subdomain addresses work.

Decisions: proceed with the university address, or stop because only a personal address is available.

Success: the student uses the correct address on the first attempt.

Failure / empty: if the list fails to load, the screen shows a load error in place of the list, and the student must guess. The list does not say which campuses have a live catalog.

Current flaw: eligibility and pilot readiness are conflated, the same flaw as section 3.1.

Planned fix (Target): label each university as live pilot or opening soon, consistent with the landing page. P1, with the wording covered by the P0 trust-label pass.

## 5. Onboarding

### 5.1 Set up your profile

| Field | Detail |
| :--- | :--- |
| Actor | Newly verified student with an incomplete profile |
| Goal | Join the right section spaces with the right courses so deadlines, shared material, and study answers are scoped correctly |
| Entry | Automatic redirect after first sign-in, `frontend/onboarding.html`, heading **Set up your profile** |
| Priority | P0 for section correctness, P1 for the rest |

Steps (Current):

1. The screen confirms the university comes from the verified email and loads that university catalog.
2. Under **About you**, the student enters **Full name**, selects **Degree** and **Semester** (1 to 8), and types **Section**, for example BSAI-5A.
3. Under **This semester's courses**, the student ticks every course being taken. Each ticked course joins the student to that course's section space.
4. If a course is missing, **A course is missing** and **Add course** accept a custom course code and title. At least one catalog or custom course is required.
5. Under "Help us match you with study buddies", optional **Skills**, **Interests**, and **Goals this semester** feed buddy matching.
6. **Finish setup** saves the profile, creates or joins the section spaces, joins the campus community, preserves any pre-assigned elevated role, and lands the student on Home.

Decisions: which courses to tick, whether a missing course is truly missing or listed under another code, how much optional matching detail to provide, and the exact spelling of the section name.

Success: profile complete, correct tenant, section memberships created, Home reachable on every later sign-in without repeating setup.

Failure / empty: a config-ready campus with no catalog shows "No preloaded courses yet for this campus" and pushes the student to custom courses. Submitting with no course is blocked with a prompt to pick or add one. A custom course needs both code and title. There is no duplicate warning when a custom course matches a catalog course under a slightly different code.

Current flaw: **Section** is free text while everything downstream, whole-section deadlines, shared material, CR identity, depends on students typing the identical cohort name. One typo silently creates a separate cohort that receives no shared deadlines. Degree and semester are not validated against the catalog or the section name. The user guide says the student lands in the section space, but the shipped flow lands on Home, which for a new student is mostly empty widgets. After onboarding there is no shipped way to correct degree, semester, section, or courses, because Profile editing covers only name, visibility, skills, interests, and goals (section 16).

Planned fix (Target): section picker backed by the catalog with a guarded create path, duplicate detection for custom courses, an academic-details edit surface in Profile, and landing into the first-day checklist instead of a bare Home. Section correctness is P0, the rest P1.

## 6. First-day activation

### 6.1 First session after onboarding

| Field | Detail |
| :--- | :--- |
| Actor | New student, often the first or one of the first in their section |
| Goal | Reach one real win on day one: material filed, a deadline confirmed, or a study answer with sources |
| Entry | Home immediately after **Finish setup**, and every return until the section is active |
| Priority | P0 |

Steps (Current):

1. Home shows **Today**, **Coming up**, **Reminders**, and **Your sections**, with quick actions **Upload lecture**, **Add a deadline**, **Ask the tutor**, and **My section**.
2. With no deadlines, no plan, and no reminders, each widget shows its own empty line and points at Calendar or at adding material.
3. The student must infer the right order alone: upload material so Study has sources, paste an announcement so the plan exists, share something so the section space is not empty, and invite classmates through channels outside the app because no invite flow exists for a section.

Decisions: which quick action first, whether to upload private or shared, whether to propose a deadline without knowing the confirmation rules, and whether the empty social surfaces mean the product is unused.

Success (Current, when it happens): one upload filed with a summary, or one deadline proposed, and a reason to return tomorrow.

Failure / empty: the empty state is the default state. Feed, People, and Rooms are empty at pilot scale, Study answers are thin with no material behind them, and nothing explains that the section fills up as classmates join and contribute. The student can complete onboarding, see four empty widgets and three empty social surfaces, and conclude the app has nothing in it.

Current flaw: there is no guided first-day path, no progress signal, no contributor incentive, and no explanation of the cold-start bargain. Navigation gives Feed, People, and Rooms equal weight with Vault, Calendar, and Study, so the emptiest surfaces are as prominent as the core loop. This is the highest-risk flow in the pilot: activation depends on a student self-directing through empty screens.

Shipped 2026-12-13: a first-day checklist on Home that sequences the first wins, for example add one lecture, paste one announcement, share one item with the section, and invite classmates, with each step deep-linking to the exact control and checking off from real state. Contributor credit and an upload benefit call to action show what sharing earns. Social surfaces are de-emphasized in navigation and Home until they have content. Trust labels state plainly what is private, what is shared, and what an empty section means. Acceptance criteria are in section 23.

## 7. Dashboard

### 7.1 Daily Home review

| Field | Detail |
| :--- | :--- |
| Actor | Returning student, typically on a phone between classes |
| Goal | See what needs attention today and act in one tap |
| Entry | Home tab, sidebar **Home**, or post-sign-in landing |
| Priority | P0 for reminder prominence, P1 for the rest |

Steps (Current):

1. A time-aware greeting and **Today** list the current plan tasks with checkboxes. Ticking a task updates the plan immediately and reverts if the save fails.
2. **Coming up** lists the nearest deadlines with course, due time, and status. **All deadlines** opens Calendar.
3. **Reminders** lists in-app notifications newest first. **Full plan** opens Calendar.
4. **Your sections** lists section memberships, and quick actions jump to upload, deadline entry, tutor, and section.
5. Profile summary and skills are shown for orientation.

Decisions: do a task now, open Calendar for the full plan, add material or a deadline, or ask the tutor.

Success: the student knows the next deadline, today's tasks, and the one action worth taking.

Failure / empty: each widget fails and empties independently. A tracker load failure shows one error toast while the rest of Home still renders. Empty deadlines, empty plan, and empty reminders each carry a next-step line, but together they read as a blank product on day one (section 6).

Current flaw: reminders are passive. They sit in a list with no unread emphasis, no mark-read control on Home, and no delivery outside the app, so a student who does not open lockedin is never reminded. There is no study coverage signal, no contributor credit, and no indication of whether a deadline is confirmed, unconfirmed, or in conflict beyond the status pill.

Shipped 2026-12-13: email reminders if they can be sent safely inside quota and consent rules, otherwise materially greater reminder prominence on Home with unread state. Trust labels on deadline status. First-day checklist above the widgets until activation completes.


## 8. Academic Vault

The Vault is the personal library, organized as a folder tree by semester, course, and week, with **All material** as the root. New items are filed by the Organizer agent into course, week, category, and tags, then enriched by Lecture Digest with a summary, key points, and flashcards. Course outlines are parsed into structured weekly topics, grading weights, and assessment dates. Identical files are stored once by content hash and linked to each owner's vault. The add panel offers three kinds, **Upload file**, **Add link**, and **Write note**, and one visibility choice for new items (section 8.4).

### 8.1 Upload a file

| Field | Detail |
| :--- | :--- |
| Actor | Student with a lecture PDF, slides, document, image, or text file |
| Goal | Get the file filed, summarized, and searchable with no manual organization |
| Entry | Vault add panel, **Drop files here or choose files**, or **Upload lecture** on Home |
| Priority | P0 for contributor credit and benefit framing, P1 for ingest robustness |

Steps (Current):

1. The student picks the visibility for new items, then drops or chooses one or more files. Supported types are PDF, PPTX, DOCX, TXT, MD, PNG, JPG, JPEG, and WEBP, up to 30 MB each.
2. Each file uploads directly from the browser to private storage through a signed URL. If the identical file is already stored, the upload is skipped and the stored copy is linked.
3. A pending row shows "Uploading and filing" while the backend extracts text, chunks and embeds it for retrieval, and runs Organizer and Lecture Digest.
4. A toast confirms the result, for example "Filed in" a course and week, with an **Undo** action for the filing. Shared items also report their sharing outcome (section 8.4).
5. The item appears in the tree and list with category, kind or size, date, tags, and a **Needs review** or **Processing** pill when applicable.

Decisions: visibility before the filing is known, which files to batch, and whether to undo or move a filing that looks wrong.

Success: item filed in the correct course and week with summary, key points, flashcards, and retrieval index, visible to exactly the chosen audience.

Failure / empty: unsupported type and over-30-MB files are rejected per file with the file name in the message, and the rest of a batch continues. A file the agents cannot read is saved with a **Needs review** state and a message to open it and check the filing; scanned images with no readable text produce limited summaries and search. Ingest is synchronous, so a large or slow file holds the pending row with no progress percentage and no cancel. AI quota exhaustion surfaces as a failed or degraded ingest rather than a queued retry.

Current flaw: visibility is chosen before the Organizer decides which course the item belongs to, so **Section** can mean a different course section than the student expected, with no pre-share confirmation naming the audience. There is no contributor credit anywhere on the item, in Section Space, or on Home, and no statement of the benefit of sharing, so the rational default is Private and sections stay empty. The item row does not show its current visibility at all.

Shipped 2026-12-13: contributor credit on shared items and section listings, an upload benefit call to action that states what sharing returns to the contributor and the section, a visibility badge on every item row, and a post-filing audience confirmation when Section or Public (university) was chosen. Queued ingest with progress is P1.

### 8.2 Add a link

| Field | Detail |
| :--- | :--- |
| Actor | Student with a useful web page or video |
| Goal | Keep the link filed beside the course material it supports |
| Entry | Vault add panel, **Add link** |
| Priority | P2 |

Steps (Current): the student pastes the **Link**, optionally adds a **Title (optional)**, and chooses **Add link**. The item is filed and listed as a link, and its preview shows the address as an external link opening in a new tab.

Decisions: title or no title, and the same visibility choice as uploads.

Success: link filed under a course and week, reachable from the item dialog.

Failure / empty: an invalid address is rejected by form validation. Link content is not fetched, summarized, or indexed for study answers in the Current flow; the Link Curator agent is roadmap.

Current flaw: a link looks like first-class material in the list but contributes nothing to tutor answers, quizzes, or search, and nothing tells the student that.

Planned fix (Target): label link items as reference-only until Link Curator ships, then fetch and summarize within the same moderation rules. P2.

### 8.3 Write a note

| Field | Detail |
| :--- | :--- |
| Actor | Student with typed or pasted notes |
| Goal | Save notes as filed, searchable material without a file |
| Entry | Vault add panel, **Write note** |
| Priority | P1 |

Steps (Current): the student adds an optional title, writes the **Note** (up to 50,000 characters), and chooses **Save note**. Empty notes are blocked with a prompt to write something first. The note is filed, enriched, and previewed as text.

Decisions: title, visibility, and whether the note belongs in the Vault or as a Section Space class note (section 11.2), two overlapping paths with different audiences.

Success: note filed and retrievable by Study like any other material.

Failure / empty: very long pasted notes hit the character cap with no counter shown. There is no edit path for a saved note; correction means delete and re-add, or move and rename only.

Current flaw: Vault notes and Section Space class notes are easy to confuse, and neither surface explains the difference at the point of writing.

Planned fix (Target): one-line audience explanation on both note forms, character counter, and note editing. P1.

### 8.4 Visibility, sharing, and moderation

| Field | Detail |
| :--- | :--- |
| Actor | Item owner choosing an audience; Moderation agent as gatekeeper |
| Goal | Share with exactly the intended audience, never wider, never unchecked |
| Entry | **Who can see new items** in the Vault add panel: **Private**, **Section**, **Public (university)** |
| Priority | P0 |

Steps (Current):

1. **Private** is the default and keeps the item owner-only. The hint text states each level plainly: Private is only you, Section shares with your section for that course, Public (university) shares with verified students at your university, and shared items pass a safety check first.
2. On ingest with Section or Public (university), Moderation checks the content before it becomes visible to anyone else. Allow publishes at the chosen level. Block or an unavailable check keeps the item private and the toast explains the sharing outcome.
3. Shared items surface in Section Space (Section level) and in permission-filtered study retrieval for the entitled audience. Private items and other sections' material never surface to others.
4. The backend also exposes a visibility-change endpoint with the same moderation gate and an Undo record.

Decisions: audience per batch of new items, and whether to retry sharing after a moderation pause.

Success: the item is visible to the chosen audience only, after a passed safety check, with the outcome stated to the owner.

Failure / empty: moderation failure fails closed, which is correct for safety but reads as a broken share if the toast is missed. Escalated content is recorded as a report for admin review with no student-visible state beyond the sharing message.

Current flaw: the shipped Vault dialog offers **Move or rename** and **Delete item** only. There is no control to change an existing item's visibility, widen a private item to the section, or take a shared item back, even though the backend endpoint, the Undo support, the landing page, and the user guide all promise change-any-time sharing. The only Current workaround is delete and re-add. Combined with the missing visibility badge (section 8.1), a student cannot audit who can see what.

Planned fix (Target): visibility control in the item dialog with the same hint text and moderation gate, current-visibility badge on rows and in the dialog, and a clear shared, held, or private state after every change. The trust-label wording is shipped P0 work; the control itself is P1 and should be promoted to P0 if it is not promoted.

### 8.5 Filing, move or rename, Undo, and delete

| Field | Detail |
| :--- | :--- |
| Actor | Item owner correcting agent work |
| Goal | Keep the tree trustworthy with minimal effort |
| Entry | Item dialog **Move or rename**, filing toast **Undo**, Activity **Undo**, item dialog **Delete item** |
| Priority | P1 |

Steps (Current):

1. The Organizer files by semester, course, week, category, and tags. Items it cannot place sit under **Unsorted**.
2. **Move or rename** lets the owner set **Course**, **Week**, and **Title** and **Save**. A toast confirms the new filing.
3. **Undo** on the filing toast or in Activity restores the previous course and week.
4. **Delete item** asks for confirmation, stating the file, summary, and search index are removed and the action cannot be undone, then deletes.

Decisions: accept the agent filing, move it, undo it, or delete the item.

Success: tree matches the student's mental model, with every agent filing reversible.

Failure / empty: an empty folder shows "Nothing here yet. Add a file, link or note above." A failed move or delete reports the error and leaves the item unchanged. Delete has no Undo and no trash.

Current flaw: no bulk move, no category or tag editing, and no way to re-run enrichment on a **Needs review** item after fixing its filing, so a misread file can stay unenriched.

Planned fix (Target): re-run digest action on needs-review items, bulk move for a week of uploads. P1 and P2 respectively.

### 8.6 Preview, download, and share out

| Field | Detail |
| :--- | :--- |
| Actor | Owner, or a section classmate opening shared material |
| Goal | Read the material, keep a copy, or pass it on |
| Entry | Item title in Vault; shared item card in Section Space |
| Priority | P1 |

Steps (Current):

1. Opening a Vault item shows metadata, a preview, and the digest. PDFs preview in an embedded frame and images inline, both through a short-lived signed download URL with owner and visibility checks. Notes preview as text and links as an external address.
2. Section Space shared items show title, category, summary, and a **Pinned** marker, with pin controls for the CR.

Decisions: read in place, or look for a download or share action.

Success: readable preview with summary, key points, and flashcards beside it.

Failure / empty: file types without an inline preview render an empty preview area. A failed preview shows "Preview unavailable" with the reason.

Current flaw: there is no explicit **Download** button anywhere, even though signed download URLs exist, and no copy-link or share-out action for an item. Section Space cards cannot be opened at all, so a classmate can see that material exists and read its summary but cannot read or download the material itself from the section surface. This breaks the central sharing loop at its last step.

Planned fix (Target): open and download actions on Vault items and Section Space cards through the existing signed-URL endpoint, with contributor credit on the card. Download and open are P1; contributor credit is shipped P0 work.

## 9. Calendar, deadlines, plan, and reminders

Calendar carries **Add deadlines from a message**, **Upcoming deadlines**, and **This week's plan**, plus **Rebuild my plan**. Deadline types are quiz, assignment, presentation, lab, midterm, final, and other. Statuses are confirmed, unconfirmed, and conflict, shown as **Confirmed**, **Not confirmed yet**, and **Dates disagree**.

### 9.1 Paste an announcement or add a screenshot

| Field | Detail |
| :--- | :--- |
| Actor | Student or CR holding a class announcement from WhatsApp, a portal, or a notice board |
| Goal | Turn an unstructured announcement into structured deadlines without retyping |
| Entry | Calendar, **Add deadlines from a message**; also **Add a deadline** on Home |
| Priority | P0 for simplification |

Steps (Current):

1. The student chooses the audience in the section selector (section 9.3), pastes text under **Paste a class announcement**, or adds an image under **Or add a screenshot**, or both.
2. **Find deadlines** uploads the screenshot if present and sends text, image reference, and section context to the Deadline Tracker agent.
3. Extraction returns zero or more deadlines with title, type, course, due date and time, topics, and notes.

Decisions: paste, screenshot, or both; which audience the extraction is for.

Success: extracted deadlines appear for review under **Check these before sharing**, with a count toast.

Failure / empty: submitting with neither text nor screenshot is blocked with a prompt. An announcement with no deadline returns an empty result with no guidance on rephrasing or cropping. Screenshot quality, relative dates such as "next Thursday", and multi-course notices are the common extraction risks, and the review step is the only guard.

Current flaw: the audience selector must be understood before extraction, before the student has seen what was found, and its options mix whole-cohort and per-course section identifiers with no explanation (section 9.3). There is no manual add-a-deadline form, so a single known date still requires the extraction path or nothing.

Shipped 2026-12-13: deadline simplification that asks for the announcement first, infers and confirms audience in plain language during review, and explains the CR path at the point of sharing. Manual single-deadline entry is P1.

### 9.2 Review extracted deadlines

| Field | Detail |
| :--- | :--- |
| Actor | The student or CR who ran extraction |
| Goal | Catch extraction errors before the section plans around them |
| Entry | **Check these before sharing** list after **Find deadlines** |
| Priority | P0 for simplification, P1 for editing |

Steps (Current):

1. Each extracted deadline renders as a date block with title, course, and due time.
2. **Remove** drops an individual wrong or duplicate entry.
3. **Discard** clears the whole batch. The share button (section 9.4) publishes what remains.

Decisions: keep, remove, or discard each extracted deadline. Nothing is published unreviewed.

Success: only correct deadlines proceed to sharing.

Failure / empty: removing every entry hides the review panel. There is no way to fix a wrong date, time, course, or title in place; the student must discard, edit the announcement text, and re-extract, or share a known-wrong date and rely on confirmations and conflict handling to catch it.

Current flaw: review is remove-only. The most common extraction errors, a shifted date or wrong course, are exactly the ones the reviewer cannot correct, which pushes errors into the shared calendar or forces a full retry.

Planned fix (Target): inline edit of title, type, course, and due date and time in the review list, with the extracted source text visible for comparison. Editing is P1; clearer review framing is part of the shipped P0 deadline simplification.

### 9.3 Whole section versus course section audience

| Field | Detail |
| :--- | :--- |
| Actor | Student or CR sharing a deadline |
| Goal | Reach everyone the notice applies to, and no one it does not |
| Entry | Section selector in **Add deadlines from a message** |
| Priority | P0 |

Steps (Current):

1. The selector lists **Whole section (cohort)** options first, derived from the student's section memberships, then each per-course section identifier.
2. Whole section targets the union of members across the cohort's course sections, for notices that apply across all courses, such as a holiday, a room change with an assessment, or a section-wide submission.
3. A per-course section targets only that course's section, for a course-specific quiz or assignment.
4. The chosen audience scopes extraction context, publishing, confirmation, conflict detection, and plan sync.

Decisions: whole cohort or one course section. The same announcement can need both readings for different extracted items, but the selector applies to the whole batch.

Success: every affected classmate receives the deadline and unaffected sections do not.

Failure / empty: a student whose onboarding section spelling differs from classmates (section 5.1) shares into a cohort of one and sees a success toast while nobody else receives anything.

Current flaw: the distinction is load-bearing and unexplained on screen. Option labels expose raw identifiers, the whole-section consequence is not stated, and a wrong choice either spams the cohort or hides a deadline from most of it. The user guide explains the choice, but the flow itself does not.

Shipped 2026-12-13: plain-language audience choice with consequence text, for example everyone in the section across all courses versus only this course's section, defaulted from the extracted course and confirmed during review.

### 9.4 CR publish versus student propose

| Field | Detail |
| :--- | :--- |
| Actor | CR publishing officially, or student proposing for confirmation |
| Goal | Get the deadline onto section calendars at the right trust level |
| Entry | Share button under **Check these before sharing** |
| Priority | P0 for explanation |

Steps (Current):

1. For a CR, university admin, or platform admin, the button reads **Share as confirmed**. Publishing writes confirmed deadlines, then Section Sync distributes them and Planner and Reminder update every member.
2. For a student, the button reads **Share for classmates to confirm**. Proposing writes unconfirmed deadlines, or conflict status if a different date already exists (section 9.6).
3. Toasts state the outcome: the CR path confirms everyone's plan is updated; the student path says classmates can now confirm the date.

Decisions: the actor's role decides the path; the student does not choose a trust level.

Success: confirmed deadlines immediately drive plans and reminders; proposed deadlines are visible with **Not confirmed yet** status and a confirmation count.

Failure / empty: publishing with an empty review list does nothing. A student who believes they are the CR but has no CR role or recorded `crUid` silently gets the propose path, with no explanation of who the CR is or how confirmation completes.

Current flaw: the two trust levels are real and well designed in the backend, but the interface explains neither. A student does not learn that 3 classmate confirmations or one CR confirmation makes a proposal official, and a CR does not see that publishing overwrites the confirmation process entirely.

Shipped 2026-12-13: CR explanation at the share step and on deadline rows, naming the section CR where known, the confirmation threshold, and what confirmed status changes.

### 9.5 Classmate confirmation

| Field | Detail |
| :--- | :--- |
| Actor | Section classmate who knows the correct date |
| Goal | Promote a proposed deadline to confirmed, or withhold confirmation from a wrong one |
| Entry | **Upcoming deadlines** on Calendar, **This date is right** button |
| Priority | P1 |

Steps (Current):

1. Each unconfirmed deadline shows how many classmates have confirmed and, for students who have not, a **This date is right** button.
2. Confirming records the student once. At 3 confirmations, or immediately on a CR confirmation, the deadline becomes confirmed and member plans and reminders sync.
3. A toast thanks the student and the list refreshes with the new count and status.

Decisions: confirm, ignore, or propose a competing date, which creates a conflict (section 9.6).

Success: correct proposals become official without waiting for the CR.

Failure / empty: there is no "this date is wrong" action, no comment, and no source attached to the proposal, so a classmate who disagrees can only stay silent or create a conflict. Confirmed deadlines cannot be un-confirmed or corrected from the interface.

Current flaw: confirmation is one-directional and context-free. The threshold of 3 is invisible, so early confirmers cannot tell whether their tap mattered.

Planned fix (Target): progress wording such as 2 of 3 confirmations, a disagree path that routes to conflict or CR review, and source text on proposals. P1, with threshold wording covered by the shipped P0 CR explanation.

### 9.6 Conflict and resolution

| Field | Detail |
| :--- | :--- |
| Actor | CR resolving; students who proposed competing dates |
| Goal | One official date per assessment, decided visibly |
| Entry | **Upcoming deadlines** row marked **Dates disagree** |
| Priority | P1 |

Steps (Current):

1. When a student proposes a deadline whose section, course, and type match an existing deadline with a similar title but a different date, Section Sync marks the new proposal as conflict instead of unconfirmed.
2. Conflict deadlines are excluded from plan building, so nobody plans around a disputed date.
3. The backend provides a CR-only resolve action that sets the official date, marks it confirmed by CR, and resyncs member plans and reminders.

Decisions: which date is official. Only the CR or an admin can decide.

Success (backend): one confirmed date, plans rebuilt, conflict cleared.

Failure / empty: in the shipped frontend there is no resolve control, no side-by-side comparison of the competing dates, and no notification to the CR that a conflict waits. The row shows **Dates disagree** and the confirmation count, and the flow ends there for every actor, including the CR.

Current flaw: conflict detection is live and resolution is unreachable. A single wrong proposal can park a real deadline outside everyone's plan indefinitely.

Planned fix (Target): CR conflict card on Calendar and Home with both dates, proposers, and one-tap official-date choice wired to the existing resolve endpoint, plus a CR notification on conflict creation. P1, first in its tier.

### 9.7 Weekly plan

| Field | Detail |
| :--- | :--- |
| Actor | Student following the plan; Planner agent maintaining it |
| Goal | A prioritized 7-day study plan that reflects deadlines and weak topics |
| Entry | **This week's plan** on Calendar, **Today** and **Full plan** on Home, **Rebuild my plan** |
| Priority | P1 |

Steps (Current):

1. The Planner builds prioritized tasks with date, duration in minutes, and priority from confirmed deadlines, workload, and weak topics. Conflict deadlines are excluded.
2. Tasks render as checkboxes on Home and Calendar. Ticking persists immediately.
3. **Rebuild my plan** regenerates the plan and reminders on demand. Deadline confirmation and CR publishing also resync member plans automatically, and a scheduled job refreshes plans daily.

Decisions: follow, tick off, or rebuild after a change. Task titles, dates, and durations are not editable.

Success: today's work is explicit, sized in minutes, and ordered by urgency.

Failure / empty: with no deadlines the plan is empty and the empty line points at adding one. A rebuild during AI quota exhaustion fails with an error and keeps the previous plan.

Current flaw: the plan cannot be adjusted by hand, carries no link back to the material or deadline behind a task, and does not warn when several deadlines crowd the same days. Clash Detector is roadmap.

Planned fix (Target): task-to-source links, manual task add and reschedule, and clash warnings. P1 for links, P2 for clash detection.

### 9.8 Reminders and notifications

| Field | Detail |
| :--- | :--- |
| Actor | Student who must not miss a deadline; Reminder agent |
| Goal | Urgent work surfaces before it is due, without opening the app on faith |
| Entry | **Reminders** on Home; notifications list behind it |
| Priority | P0 |

Steps (Current):

1. When a plan is built or rebuilt, the Reminder agent writes up to 5 prioritized in-app reminders for the most urgent deadlines and today's tasks as notification records.
2. Deadline events also write direct notifications to section members.
3. Home lists the newest 30 notifications. The backend supports marking one read.

Decisions: act on a reminder, or dismiss it by ignoring it. There is no snooze, no per-deadline reminder setting, and no channel choice.

Success (Current, partial): a student who opens Home sees urgent work first.

Failure / empty: reminders never leave the app. No email, no web push, and no unread badge in navigation, so the students most at risk of missing a deadline, the ones not opening lockedin, receive nothing. Mark-read exists in the backend with no shipped control, so read state is meaningless in the interface.

Current flaw: the reminder promise on the landing page and in the module name exceeds the delivery mechanism. In-app-only reminders are a list, not a reminder system.

Shipped 2026-12-13: email reminders for confirmed deadlines if they can be sent safely within the 300-per-day email quota, with consent, frequency caps, and per-student opt-out; if that safety bar cannot be met, materially greater in-app prominence with unread state and mark-read controls. Web push remains roadmap. The decision record and quota math belong in the fix, not after it.


## 10. Study Studio

Study answers and quizzes only from material the student may see: own Vault items plus section and university shared material, retrieved by semantic search over embedded chunks. Nothing is answered from the open internet.

### 10.1 Ask the tutor

| Field | Detail |
| :--- | :--- |
| Actor | Student stuck on a concept before a quiz or exam |
| Goal | A grounded answer with sources that can be checked |
| Entry | Study, **Ask the tutor**; **Ask the tutor** quick action on Home |
| Priority | P0 for coverage signal |

Steps (Current):

1. The student selects a **Course**, optionally a **Week (optional)**, types a question, and chooses **Ask**.
2. The Study Tutor retrieves the closest permitted passages and answers with a **Sources** list naming the material used. The result model also carries a confidence level.
3. The answer renders in place with its sources for verification against the original material.

Decisions: course and week scope, and how specific to make the question.

Success: an answer traceable to named lectures or notes the student actually has.

Failure / empty: with no material for the course, retrieval finds little or nothing and the answer is thin or refuses, with no upfront warning that the course is uncovered. A missing course selection is blocked with a prompt. Quota exhaustion fails the ask with an error toast.

Current flaw: coverage is invisible before the ask. The student cannot tell whether the course has 20 filed items or zero, so a thin answer reads as a weak tutor instead of missing material, and the fix, upload the lecture, is never suggested at the moment it matters. Confidence is computed but not presented as a student-facing signal.

Shipped 2026-12-13: study coverage signal per course, for example items filed, weeks covered, and last addition, shown before asking and beside thin answers, with an upload call to action when coverage is low. Confidence wording in plain language. P0.

### 10.2 Practice quiz and weak topics

| Field | Detail |
| :--- | :--- |
| Actor | Student revising a course or week |
| Goal | Test recall from own material and learn exactly what is weak |
| Entry | Study, **Practice quiz**, **Make a quiz** |
| Priority | P1 |

Steps (Current):

1. The student selects course and week scope and **Questions per quiz**, then chooses **Make a quiz**.
2. The Quiz Generator builds questions from the chosen material. The student answers in place and submits for scoring.
3. The result shows correct count, percentage, and **Weak topics**, or "None" on a clean run. Weak topics are recorded and feed the Planner and buddy matching.
4. Past quizzes are loaded when Study opens.

Decisions: scope and length; whether to re-quiz the weak topics or move on.

Success: a score, named weak topics, and a plan that now weights those topics.

Failure / empty: thin material produces thin or repetitive questions with the same invisible-coverage problem as section 10.1. There is no dedicated weak-topic surface, history trend, or one-tap re-quiz of weak topics; weak topics appear in the score block and then disappear into the plan. Weak Topic Finder is roadmap.

Current flaw: the most valuable output, what to fix next, has no home. A student cannot review weak topics across courses or watch them clear over time.

Planned fix (Target): weak-topics panel on Study and Home with per-topic re-quiz and plan links, built on the recorded attempts. P1. Coverage signal from section 10.1 applies before generation.

### 10.3 Exam prep

| Field | Detail |
| :--- | :--- |
| Actor | Student with a dated midterm or final |
| Goal | A day-by-day revision schedule that ends ready, not cramming |
| Entry | Study, **Exam prep**, **Make my revision plan** |
| Priority | P1 |

Steps (Current):

1. The student selects the course, enters **Exam title** and **Exam date**, and chooses **Make my revision plan**.
2. Exam Prep builds a day-by-day schedule with daily practice, informed by course material and weak topics.
3. Saved exam plans load when Study opens, and a toast confirms readiness.

Decisions: exam date and title; how the revision days trade off against the weekly plan.

Success: a dated revision path with practice built in, visible on return visits.

Failure / empty: a past or unrealistic date, or a course with no material, produces a generic schedule with no coverage warning. The exam date entered here does not create or link a Calendar deadline, so the plan, reminders, and exam schedule can disagree.

Current flaw: exam prep is an island. It does not read confirmed exam deadlines from Calendar, does not write back, and daily practice is not tracked to completion in the interface.

Planned fix (Target): prefill from confirmed Calendar exam deadlines, coverage signal before generation, and completion tracking per revision day. P1.

## 11. Section Space

Each course section has a space with **Shared material and past papers** and **Class notes**. A selector switches between the student's sections.

### 11.1 Browse shared material

| Field | Detail |
| :--- | :--- |
| Actor | Section member looking for notes or past papers |
| Goal | Find what classmates shared, best and pinned first |
| Entry | Section in navigation, **My section** on Home |
| Priority | P0 for contributor credit, P1 for open and download |

Steps (Current):

1. The student picks a section from the selector. The header shows course code, course title, and member count.
2. Shared items render as cards with title, category badge, summary, and a **Pinned** marker where set, pinned material first.
3. The CR sees **Pin** and **Unpin** controls on each card (section 11.3).

Decisions: which section to view. There is no search, filter by week or category, or sort control.

Success: the student sees what the section has and what the CR endorsed.

Failure / empty: an empty section shows "No shared material yet. Set a Vault item's visibility to Section." That instruction depends on the visibility-change control that the Vault dialog does not ship (section 8.4), so a student following it literally cannot complete it for an existing item. Cards cannot be opened or downloaded (section 8.6).

Current flaw: no contributor name on shared items, so sharing earns no credit and asking a follow-up is impossible; no open or download; raw section identifiers in the selector; no search as material grows.

Planned fix (Target): contributor credit on every card as shipped P0 work, open and download through signed URLs, plain-language section labels, and week and category filters. Credit P0, the rest P1.

### 11.2 Share and upvote class notes

| Field | Detail |
| :--- | :--- |
| Actor | Student sharing a note; classmates judging usefulness |
| Goal | Class notes that rise by proven usefulness, not by posting order |
| Entry | Section Space, **Class notes**, **Share with section** form |
| Priority | P1 |

Steps (Current):

1. The student writes a note title, topic, and content and shares it with the section.
2. Moderation checks the note before it appears. A toast confirms sharing, or the error explains the block.
3. Notes render with title, topic badge, content, author name, and an **Upvote** button with the current count. Upvoting refreshes the list.

Decisions: share as a class note here or as a Vault note with Section visibility (section 8.3); upvote or scroll past.

Success: helpful notes accumulate upvotes and authors are credited by name.

Failure / empty: an empty notes list shows "No shared notes yet." There is no edit or delete for an own note, no downvote, no report, and no indication whether the student already upvoted beyond the count. Notes Ranker and best-notes packs are roadmap.

Current flaw: two note paths with different credit, audience, and retrieval behavior, unexplained at either form. Upvote state and ranking effect are opaque.

Planned fix (Target): explain the two paths in one line each, show own-upvote state, allow author edit and delete, and sort by upvotes with recency as tiebreak, stated on screen. P1.

### 11.3 CR pinning

| Field | Detail |
| :--- | :--- |
| Actor | CR, university admin, or platform admin; also a `cr` role holder where no `crUid` is recorded |
| Goal | Keep the authoritative material at the top of the section |
| Entry | **Pin** and **Unpin** on shared item cards |
| Priority | P2 |

Steps (Current): the CR pins or unpins a shared item, the list reloads, and pinned items render first with a **Pinned** marker for every member.

Decisions: what deserves pinning, and when to unpin stale material.

Success: the section's canonical notes and past papers are the first thing seen.

Failure / empty: pinning is silent. Members are not notified, the pinner is not named, and there is no pin limit or expiry, so pins can accumulate into noise.

Current flaw: endorsement without attribution or lifecycle.

Planned fix (Target): pinned-by label, sensible pin cap with oldest-pin review prompt. P2.

## 12. Groups

### 12.1 Create a group and invite teammates

| Field | Detail |
| :--- | :--- |
| Actor | Student starting a group assignment |
| Goal | Assemble the exact teammates in one workspace |
| Entry | Groups, **Create group** form with **Project name**, **Section**, and **Teammates' university emails** |
| Priority | P0 for invite link |

Steps (Current):

1. The creator names the project, picks the section, enters teammates' university emails, and creates the group. A toast confirms creation.
2. Inside the group, **Invite classmate email** with **Invite** adds one more member at a time by exact university email. A toast confirms the invite was sent.
3. **Your groups** lists each group with section, member count, and risk level. Opening a group shows members, brief form, tasks, and risk.

Decisions: project name, section, and who to invite. Membership is by known email only.

Success: all teammates are members and can see tasks.

Failure / empty: an empty list shows "No groups yet." A mistyped email, a teammate who has not signed up, or a teammate from another university has no visible pending state, no resend, and no way to share a join link through the class group where the team actually coordinates. There is no leave, remove-member, or delete-group control.

Current flaw: invite depends on knowing and correctly typing every teammate's university email, the exact friction that keeps group work in chat threads. No pending-invite visibility means the creator cannot tell who is still missing.

Shipped 2026-12-13: group invite link that a verified student can open to join, with expiry and creator revocation, plus pending-invite state for email invites. Membership controls are P1.

### 12.2 Split the brief into tasks

| Field | Detail |
| :--- | :--- |
| Actor | Any group member holding the assignment brief |
| Goal | Fair, owned, dated tasks without a negotiation meeting |
| Entry | Group detail, brief text area, split action |
| Priority | P1 |

Steps (Current):

1. A member pastes the assignment brief and runs the split.
2. The Group Project Manager divides the brief into tasks matched to member skills from profiles, with owners and deadlines, and sets a group risk level with a reason.
3. Tasks render with owner, due information, and a status selector: **To do**, **In progress**, **Done**. A toast confirms the split.

Decisions: accept the split or re-run it with a clearer brief. Individual task titles, owners, and dates are not editable in the interface, despite the agent specification promising an editable split.

Success: every part of the brief has an owner and a date, and the split reflects member skills.

Failure / empty: with no brief split yet, the task area prompts to paste a brief. Members with empty skill profiles weaken skill matching with no warning. Re-splitting replaces the task set, with no stated protection for tasks already marked done.

Current flaw: an uneditable automated split asks for trust it does not earn, and re-split behavior around completed work is undefined in the interface.

Planned fix (Target): edit task title, owner, and date; add and delete tasks; preserve done tasks across re-splits with a confirmation. P1.

### 12.3 Tasks, risk, and nudge

| Field | Detail |
| :--- | :--- |
| Actor | Group members doing the work; any member chasing progress |
| Goal | See slippage early and prompt the right people |
| Entry | Group detail **Tasks**, risk badge and risk note, **Nudge Inactive** |
| Priority | P1 |

Steps (Current):

1. Members move their tasks through **To do**, **In progress**, and **Done**. Each change saves immediately with a confirmation toast.
2. The group shows **Risk: low, medium, or high** with a risk note when the agent flags one, in both the list and the detail.
3. **Nudge Inactive** notifies members with pending tasks and reports how many were nudged.

Decisions: update status honestly, nudge now or wait, escalate outside the app if risk stays high.

Success: progress is visible, risk is named early, and nudges reach members as in-app notifications.

Failure / empty: nudges are in-app only, with the same delivery limit as reminders (section 9.8). There is no group chat, file area, comment thread, or deadline sync into personal Calendar plans, so coordination still leaks back to chat. Risk recomputation timing is not stated.

Current flaw: the workspace tracks tasks but holds none of the conversation or artifacts of the work, and its only escalation channel is a notification the inactive member may never open.

Planned fix (Target): group tasks reflected in personal plans and reminders, email nudge under the same safety rules as section 9.8, and a stated risk-refresh rule. P1. Group chat is P2 and should not precede task and deadline integration.

## 13. People, study buddies, connections, and messages

### 13.1 Find study buddies

| Field | Detail |
| :--- | :--- |
| Actor | Student looking for peers in the same courses, including other campuses |
| Goal | Meet compatible study partners beyond one classroom |
| Entry | People, **Find study buddies**, **Suggested for you**, **Search** |
| Priority | P0 for de-emphasis, P1 for the rest |

Steps (Current):

1. Study Buddy Match suggests peers across Karachi universities from courses, skills, interests, goals, and weak topics. Each suggestion shows profile summary and a match reason.
2. **Search** narrows suggestions by text.
3. **Connect** sends a connection request, confirmed by toast.

Decisions: connect, search more narrowly, or ignore. Suggestions only; connection requires mutual acceptance.

Success: a request reaches a relevant peer, with private fields such as email, weak topics, and section memberships never shown.

Failure / empty: at pilot scale the honest state is "No study buddy matches yet." Empty skills, interests, and goals from onboarding weaken matching with no prompt to complete them.

Current flaw: an empty social surface carries top-level navigation weight equal to Vault and Calendar, teaching new students that the product is empty before they reach the academic loop.

Shipped 2026-12-13: social de-emphasis in navigation and Home until density justifies prominence, with buddy matching surfaced contextually, for example after a quiz exposes weak topics, instead of as a standing empty destination.

### 13.2 Connections

| Field | Detail |
| :--- | :--- |
| Actor | Student managing requests sent and received |
| Goal | A small, mutual, verified peer network |
| Entry | People, **Connections** |
| Priority | P1 |

Steps (Current):

1. **Connections** lists pending and accepted connections with the other student's summary.
2. Incoming requests carry **Accept**. Accepting confirms with a toast and the connection becomes mutual.
3. Outgoing requests show as pending until accepted.

Decisions: accept or leave pending. There is no decline, withdraw, remove, or block.

Success: mutual connections exist for future collaboration surfaces.

Failure / empty: "No connections yet." is the pilot default. A request from an unwanted sender can only be ignored forever, with no decline or block and no report path.

Current flaw: connection is a dead end today. Accepting unlocks no messaging, no shared workspace, and no visible next step, so the flow collects graph edges with no user value and no safety exits.

Planned fix (Target): decline, withdraw, remove, and block; a stated next step after connecting, such as invite to a group or room. P1.

### 13.3 Messages

| Field | Detail |
| :--- | :--- |
| Actor | Connected students wanting to talk |
| Goal | Coordinate study without leaving the verified network |
| Entry | None. There is no direct-message surface |
| Priority | P2 |

Steps (Current): none. The profile model carries an `allowMessages` setting with verified, connections, and none values, and moderation covers messages in its specification, but no shipped screen sends or reads a direct message. The only chat is topic-based study rooms (section 15).

Decisions: take the conversation to an external app, or meet in a room.

Success: not applicable in Current.

Failure / empty: students who connect must exchange contact details elsewhere, which works against the verified-network trust story.

Current flaw: a privacy setting for a feature that does not exist, and a connection flow with no communication payoff.

Planned fix (Target): either ship connection-scoped messaging under the existing moderation and `allowMessages` rules, or remove the setting and set expectations honestly. Decide after P0 activation work; P2 either way.

## 14. Feed

### 14.1 Post, read, like, save, and comment

| Field | Detail |
| :--- | :--- |
| Actor | Student sharing or browsing across campuses |
| Goal | Surface questions, resources, events, and achievements to verified peers |
| Entry | Feed in navigation |
| Priority | P0 for de-emphasis, P1 for safety exits |

Steps (Current):

1. The composer takes a title, a kind (**Resource**, **Question**, **Achievement**, **Event**), visibility (**Everyone, all universities** or **My university only**), and body text. **Post** submits.
2. Moderation checks the post before it appears. A toast confirms posting, or the error explains the block.
3. Posts list newest first with author, kind, and visibility. **Like** and **Save** toggle counts. A comment form per post adds moderation-checked comments.

Decisions: kind, audience, and whether a post is worth cross-campus attention.

Success: a checked post reaches the chosen audience, and discussion stays inside verified identity.

Failure / empty: "No posts yet. Share the first one above!" is the pilot default. Saved posts have counts but no saved-items view, so **Save** writes into a void. There is no edit, delete, report, or block, and no ranking; Feed Curator is roadmap.

Current flaw: a general social feed is the weakest fit for an academic pilot and the most likely empty first impression, yet it leads the Connect group in navigation.

Shipped 2026-12-13: social de-emphasis, with Feed reachable but not promoted until posting density exists. Report, delete-own, and a saved view are P1.

## 15. Study rooms

### 15.1 Create, join, and chat

| Field | Detail |
| :--- | :--- |
| Actor | Student wanting live topic discussion across campuses |
| Goal | Talk through a topic with peers studying the same thing |
| Entry | Rooms in navigation, **Create room**, room **Join**, **Chat** |
| Priority | P0 for de-emphasis, P1 for safety exits |

Steps (Current):

1. **Rooms** lists topic rooms, for example a data-structures prep night, with member information.
2. **Create room** takes a topic and creates the room after a moderation check. **Join** enters an existing room.
3. **Chat** shows messages for the joined room. Sending a message posts it after moderation. Joining a room is required before chatting.

Decisions: create or join, topic wording, and how long to stay.

Success: a moderated, verified, cross-campus conversation on one topic.

Failure / empty: "No study rooms yet." and "Join a room to start chatting." are the defaults. There is no leave, delete-own-message, report, block, presence list, or stated message refresh behavior, and no room agenda or summary; Study Room Host is roadmap.

Current flaw: rooms need simultaneous density that a pilot does not have, and chat safety exits are missing for when they do.

Shipped 2026-12-13: social de-emphasis with rooms surfaced around exam periods and weak topics rather than as a standing destination. Report, block, and leave are P1.


## 16. Profile and privacy

### 16.1 Edit profile and visibility

| Field | Detail |
| :--- | :--- |
| Actor | Student controlling how they appear to peers |
| Goal | An accurate profile with a deliberate audience |
| Entry | Profile in navigation, **Edit profile**, **Save changes** |
| Priority | P0 for trust labels, P1 for academic correction |

Steps (Current):

1. The profile header shows name, university, degree, semester, and activity stats.
2. **Edit profile** covers **Full name**, **Profile visibility**, **Skills**, **Interests**, and **Goals**.
3. Visibility options are **Everyone** (verified students across universities), **My university only**, and **Only me**. Saving confirms with a toast, and profile text passes moderation.

Decisions: audience, and how much matching detail to publish.

Success: peers see exactly the intended profile. Email address, weak topics, and section memberships are never on the public profile.

Failure / empty: there is no preview of the profile as others see it, no photo control in the shipped form, and no explanation of what **Everyone** includes beyond the label.

Current flaw: academic identity is frozen. Degree, semester, section, and courses cannot be corrected after onboarding, so one onboarding typo (section 5.1) permanently mis-scopes deadlines and shared material. There is no password management (section 4.2), no data export, and no account deletion; the roadmap records self-service export and deletion as planned hardening.

Planned fix (Target): academic-details editing with section-change consequences stated before saving, profile preview per visibility level, password management, and self-service export and deletion. Trust-label wording for visibility is shipped P0 work; the controls are P1, export and deletion P1 with legal review.

## 17. Activity and Undo

### 17.1 Review agent actions and undo

| Field | Detail |
| :--- | :--- |
| Actor | Student auditing what the agents did |
| Goal | Trust through transparency, and one-tap reversal of mistakes |
| Entry | Activity in navigation, **Refresh**; **Undo** on filing toasts |
| Priority | P1 |

Steps (Current):

1. Activity lists the newest 100 agent runs, newest first, under "Everything lockedin did for you, newest first. Undo anything that looks wrong."
2. Each run names the agent and summarizes what changed, for example a filing, a deadline extraction, a plan rebuild, or reminder creation.
3. Reversible runs carry **Undo**. Vault refiling restores the previous course and week. A vault sharing change restores the previous visibility. Undo confirms by toast and refreshes the list.

Decisions: accept the action, undo it, or correct it at the source surface.

Success: no agent action is invisible, and the common mistakes are reversible in place.

Failure / empty: a new student sees an empty or near-empty log with no explanation of what will appear. Runs beyond the newest 100 are unreachable. There is no filter by agent or type, and actions that publish to others, such as a shared deadline classmates confirmed, are corrected through CR and confirmation flows rather than Undo, which the log does not explain.

Current flaw: transparency exists but is hard to use at volume, and the boundary of Undo is unstated, so a missing Undo button can read as a bug.

Planned fix (Target): filter by agent and action type, plain-language non-reversible reasons, and deep links from a run to the affected item, deadline, or plan. P1.

## 18. Safety, moderation, and reporting

### 18.1 Moderated sharing

| Field | Detail |
| :--- | :--- |
| Actor | Any student sharing beyond Private; Moderation agent as gatekeeper |
| Goal | Nothing abusive, spammy, or unsafe reaches other students, and nothing publishes unchecked |
| Entry | Every share action: Vault Section or Public (university), section notes, feed posts and comments, rooms and room messages, profile text |
| Priority | P0 for trust labels, P1 for reporting |

Steps (Current):

1. Content is checked before it becomes visible. The decision is allow, block, or escalate.
2. Allow publishes. Block rejects with a reason. Escalate withholds publication and records a report for admin review.
3. If the check cannot run, sharing pauses instead of publishing. Private material is never moderated because it is never shared.

Decisions: the agent decides; the student decides whether to revise and retry.

Success: shared surfaces stay usable, and a quota or provider failure degrades to paused sharing rather than unchecked content.

Failure / empty: a blocked student gets a reason in an error toast and no appeal path. An escalated item waits for an admin surface that does not ship (section 21), so escalation is currently a silent hold.

Current flaw: moderation is strong at the gate and absent after it. There is no report button on any post, comment, note, room, message, profile, or shared item, no block control, and no visible review queue, so harm that passes the check has no student-initiated remedy. Personal-data detection in shared files and academic-integrity holds are roadmap agents, not Current protection.

Planned fix (Target): report and block on every shared surface, an admin review queue for escalations and reports with a stated response expectation, and trust labels that say what is checked, when, and what happens on a hold. Trust labels are shipped P0 work; report, block, and queue are P1 and gate any wider campus spread.

## 19. Limits and quota

### 19.1 Hitting a limit

| Field | Detail |
| :--- | :--- |
| Actor | Student at a size, rate, or quota boundary |
| Goal | Understand the limit, keep data safe, and know when to retry |
| Entry | Upload, any AI action, sign-in code request, sharing during a moderation outage |
| Priority | P1 |

Steps (Current):

1. Uploads are capped at 30 MB per file with supported types named in the drop zone. Oversize and unsupported files are rejected by name.
2. AI-backed actions share a per-student budget of 30 requests per 10 minutes. Exceeding it returns a rate-limit error.
3. Sign-in codes share a 300-email-per-day sending quota, with per-address and per-network throttles.
4. The product runs on free tiers with no credit card. When a daily quota runs out, the affected feature pauses until reset. Data already stored stays stored.
5. Identical files are stored once by content hash, which stretches storage across a section uploading the same lecture.

Decisions: wait and retry, shrink or split a file, or continue with non-AI surfaces.

Success: the student knows what paused, that nothing was lost, and roughly when to return.

Failure / empty: limit errors are accurate but terse. The AI budget is not shown before it is hit, quota pauses do not state a reset time, and a synchronous ingest that fails on quota leaves a needs-review item rather than a queued retry (section 8.1).

Current flaw: honest limits are a stated product principle, but the interface states them only at the moment of failure.

Planned fix (Target): remaining-budget hints on heavy AI actions, reset-time wording on quota pauses, and queued ingest retry. P1. Email reminder volume must be budgeted against the same 300-per-day quota before that P0 fix ships (section 9.8).

## 20. Semester rollover and archive

No rollover flow ships today. Semester is a profile field set at onboarding, section and course memberships persist, deadlines and plans age in place, and the Semester Wrap-up agent that would archive the semester and write a report is roadmap. The Vault tree is already organized by semester, which is the foundation the Target flow builds on. This section is entirely Target, split into a P1 core that makes rollover safe and a P2 layer that makes it valuable. Nothing here is live.

### 20.1 Current state at semester end

| Field | Detail |
| :--- | :--- |
| Actor | Student finishing a semester; CR finishing a section term |
| Goal | Start the next semester clean without losing the last one |
| Entry | None. No prompt, no archive action, no next-semester setup |
| Priority | P1 |

Steps (Current): the student manually lives with stale state. Last semester's deadlines remain in **Upcoming deadlines** until they pass, the plan keeps rebuilding around old work, section memberships still point at finished courses, and the only correction path for semester, section, and courses does not exist in Profile (section 16). Vault material remains browsable by semester, which is the one part that already works.

Decisions: none offered. The student decides alone whether to keep using a workspace scoped to a finished semester.

Success: not achievable cleanly in Current.

Failure / empty: a returning student in a new semester sees an old plan, old sections, and study scope pointed at finished courses. Shared material from the old section stays visible to that section with no archival state. Group workspaces and rooms linger with no closure.

Current flaw: the product promises a whole degree in one place, but the semester boundary, the moment that promise is tested, has no flow at all. Every retained student hits this flaw on a fixed calendar date.

Planned fix (Target): the phased rollover in sections 20.2 to 20.5.

### 20.2 P1: Rollover prompt and next-semester setup

| Field | Detail |
| :--- | :--- |
| Actor | Student at a semester boundary |
| Goal | Confirm the new semester, section, and courses in one guided pass |
| Entry | Target: Home prompt when the profile semester is stale against the university calendar, plus a permanent Profile action |
| Priority | P1 |

Steps (Target):

1. A prompt states the current semester on file and asks whether the new semester has started, with **Start next semester**, **Not yet**, and **Remind me later** choices. Dismissal snoozes, never blocks the app.
2. Setup reuses the onboarding pattern: degree carried forward, semester advanced by one and editable, new section picked from the catalog with the guarded create path from section 5.1, and new courses ticked from the catalog or added as custom courses.
3. A confirmation screen states consequences before saving: old sections become read-only archive, old deadlines leave the active calendar, the plan rebuilds empty, Vault material stays under its semester, and connections, profile, and weak-topic history carry forward.
4. Saving creates new section memberships, marks the old term archived, and lands on the first-day checklist variant for a returning student: add the first lecture, paste the first announcement, confirm the CR.

Decisions: start now or snooze; new section and courses; whether to carry any course forward for a repeat or backlog subject.

Success: active scope matches the new semester in one pass, with no data deleted and no old deadline driving the new plan.

Failure / empty: a campus with no new catalog yet falls back to custom courses exactly as onboarding does. A wrong rollover is reversible for a stated window, restoring prior memberships and active scope.

Current flaw: no prompt, no setup, no reversal. Planned fix: this section. Priority P1, scheduled before the first pilot semester boundary.

### 20.3 P1: Archive semantics for academic data

| Field | Detail |
| :--- | :--- |
| Actor | System applying rollover; student browsing the archive |
| Goal | Old material stays findable and creditable, old obligations stop acting like current ones |
| Entry | Target: rollover confirmation in section 20.2; archive browsing in Vault and Section Space |
| Priority | P1 |

Steps (Target):

1. Vault items keep their semester, course, week, visibility, contributor credit, and retrieval index. Archive browsing uses the existing semester tree. Study scope defaults to the current semester, with an explicit include-archive choice for revision and job preparation.
2. Deadlines from the archived term leave **Upcoming deadlines**, the plan, and reminders, and remain viewable in a past-deadlines view with their confirmed or conflict outcome intact.
3. Section Spaces from the archived term become read-only: shared material, notes, upvotes, pins, and contributor credit stay visible to members, and no new posts, notes, or deadline proposals are accepted.
4. Group workspaces from the archived term close with tasks frozen at their final status. Rooms persist as social surfaces and are not archived by term.
5. Weak topics, quiz history, exam plans, connections, and profile carry forward, because they describe the student, not the term. Weak topics are labeled with the course and semester they came from.

Decisions: include-archive study scope per ask or quiz; whether a repeated course reuses the old section archive as reference.

Success: nothing is lost, nothing stale acts, and the archive is visibly an archive rather than a confusing second present.

Failure / empty: storage and retrieval cost grow every semester. Archive items must stay inside the same visibility and tenant rules, and dedupe by content hash must keep working across terms.

Current flaw: no archive state exists, so old and current data are indistinguishable to plans, reminders, and study scope. Planned fix: this section. Priority P1.

### 20.4 P1: CR and section handover

| Field | Detail |
| :--- | :--- |
| Actor | Outgoing CR, incoming CR, university admin |
| Goal | Section authority moves cleanly to the new term |
| Entry | Target: rollover prompt for CR accounts; admin section view |
| Priority | P1 |

Steps (Target):

1. An outgoing CR rolling over sees their sections listed with member counts, pinned items, and any unresolved deadline conflicts, and is asked to resolve or explicitly hand over each conflict.
2. New-term sections start with no CR until one is recorded through the admin path in section 21. Until then, student proposals and the 3-confirmation rule carry the calendar, and the interface says so.
3. Contributor credit and pin attribution in the archived section remain attached to the students who earned them.

Decisions: resolve conflicts now or hand over with a note; who the incoming CR is.

Success: no conflict is orphaned by rollover, and no section silently keeps a graduated or moved-on CR with publish rights over a term they are not in.

Failure / empty: a section whose CR never rolls over keeps stale authority until an admin intervenes, so the admin path must list stale CR assignments by term.

Current flaw: CR authority has no term boundary and no handover. Planned fix: this section with section 21. Priority P1.

### 20.5 P2: Semester report and carry-forward value

| Field | Detail |
| :--- | :--- |
| Actor | Student reflecting and preparing; Semester Wrap-up agent |
| Goal | Turn a finished semester into a record and a head start |
| Entry | Target: rollover completion and Profile |
| Priority | P2 |

Steps (Target):

1. The Semester Wrap-up agent writes a semester report: courses completed, material contributed and upvotes earned, deadlines met, quiz trend, weak topics cleared and carried, and groups delivered.
2. The student chooses what, if anything, from the report appears on the public profile, under the same visibility rules as section 16.
3. Carry-forward suggestions seed the new term: weak topics worth revisiting, archive material relevant to new courses, and study buddies from shared courses.
4. Past-paper and archive search across semesters, the roadmap Vault Search surface, becomes the retrieval layer for the growing archive.

Decisions: publish report highlights or keep them private; accept or dismiss carry-forward suggestions.

Success: rollover feels like progress, and the archive compounds in value each semester instead of becoming storage cost.

Failure / empty: report generation is an AI cost spike at a fixed calendar moment for every student at once, so it must be queued, rate aware, and skippable without blocking rollover itself.

Current flaw: no report, no carry-forward, no cross-semester search. Planned fix: this section. Priority P2, after the P1 archive is safe.

### 20.6 Rollover acceptance criteria

| # | Criterion |
| :---: | :--- |
| R1 | A student can complete rollover in one guided pass and land in correct new section spaces, with reversal available for a stated window |
| R2 | No archived deadline appears in Upcoming deadlines, the plan, or reminders after rollover |
| R3 | Archived Vault items remain browsable by semester, keep visibility and contributor credit, and are excluded from default study scope |
| R4 | Archived Section Spaces are read-only for every member including the former CR |
| R5 | Weak topics, quiz history, connections, and profile survive rollover with term labels where relevant |
| R6 | Unresolved conflicts are resolved or explicitly handed over, never silently dropped |
| R7 | Rollover sends no email and runs no bulk AI job by default, so quota is not spent on the boundary itself |

## 21. Admin and CR operations

### 21.1 CR duties in the product

| Field | Detail |
| :--- | :--- |
| Actor | CR of a section |
| Goal | Keep the section calendar official and the best material visible |
| Entry | Calendar share button, Section Space pin controls |
| Priority | P0 for explanation, P1 for tooling |

Steps (Current): the CR publishes deadlines as confirmed (section 9.4), confirms student proposals with immediate effect (section 9.5), and pins shared material (section 11.3). Conflict resolution exists in the backend only (section 9.6).

Decisions: publish directly or let confirmations run; what to pin; which conflicting date is official.

Success: the section trusts one calendar and finds canonical material first.

Failure / empty: the CR has no dashboard of pending proposals, conflicts, unconfirmed deadlines, or section activity, and no notification when a conflict or proposal needs them. CR identity is not shown to the section, so students cannot tell who holds the role.

Current flaw: the role carries responsibility without tooling or visibility, which makes CR recruitment and retention harder than the pilot can afford.

Planned fix (Target): CR explanation and identity labels as shipped P0 work; a CR queue for proposals and conflicts with notifications, and the conflict resolve control, as P1.

### 21.2 University and platform administration

| Field | Detail |
| :--- | :--- |
| Actor | University Admin; Platform Admin |
| Goal | Catalog, sections, CR assignments, moderation outcomes, and campus launch under control |
| Entry | None. No admin surface ships |
| Priority | P1 |

Steps (Current): roles exist in data and grant CR-level deadline and pin rights. Everything else is manual: course catalog and section seeding, CR assignment, escalated report review, quota monitoring, and opening a config-ready campus. The roadmap records an admin and moderation queue, monitoring, and backups as Phase 2 hardening.

Decisions: operational, made outside the product today.

Success: the DUET pilot runs because manual effort substitutes for tooling at small scale.

Failure / empty: an escalated moderation report waits with no queue, no owner, and no response-time expectation. A wrong CR assignment cannot be corrected in the product. A new campus launch depends on undocumented manual steps.

Current flaw: administration is invisible work with no audit surface, which caps safe growth beyond one pilot campus.

Planned fix (Target): admin surface covering catalog and sections, CR assignment and stale-CR review, moderation and report queue with audit log, and a per-campus launch checklist, sequenced with roadmap Phase 2 and Phase 3. P1, gating wider campus spread.


## 22. Current versus Target summary

This table is the pre-fix snapshot that produced the section 23 plan. Where it disagrees with section 23, section 23 is authoritative for what is shipped today.

| Area | Current | Target |
| :--- | :--- | :--- |
| Discovery | Landing page with week narrative, trust section, FAQ | Trust labels matching shipped visibility, pilot-state honesty per campus (P0 wording) |
| Sign-in | University email, 6-digit single-use code, optional password, password sign-in, code recovery | Expiry and resend timing on screen, spam guidance, profile password management (P1) |
| Onboarding | Degree, semester, free-text section, catalog and custom courses, optional matching inputs | Catalog-backed section picker, duplicate detection, academic correction in Profile (P0 section correctness, P1 rest) |
| First day | Get started checklist from real data, contributor credit, upload benefit call to action, social de-emphasis | Checklist retirement polish and invite classmates step (P1) |
| Dashboard | Get started checklist, Today, Coming up, Reminders with email opt-in explanation, Your sections | Unread reminder state and mark-read (P1) |
| Vault add | File, link, and note ingest, Organizer filing, contributor credit, Use what you just added panel | Visibility badge on every row, queued ingest (P1) |
| Vault sharing | Visibility chosen at add time, moderation fail closed, backend visibility change with no shipped control | Visibility control in item dialog, shared or held state, open and download from Vault and Section Space (P0 labels, P1 controls) |
| Deadlines | Paste or screenshot extraction, plain-language audience choice, CR and confirmation explanation, trust labels | Inline review editing, manual entry (P1) |
| Conflict | Detection live, conflict excluded from plans, backend CR resolve with no shipped control | CR conflict card with resolve control and notification (P1, first in tier) |
| Plan and reminders | 7-day plan, in-app reminders, opt-in email digest for confirmed deadlines due within 3 days | Task source links, unread state (P1) |
| Study | Material the tutor can use coverage card, tutor with sources, quizzes, exam prep | Weak-topics home, exam deadline linking (P1) |
| Section Space | Shared cards with contributor and trust labels, class notes, CR pin | Open and download, filters, note edit and delete (P1) |
| Groups | Create, exact-email invite, 7-day revocable invite link, brief split, tasks, risk, nudge | Pending invites, editable tasks, plan integration (P1) |
| People and connections | Buddy suggestions, search, connect, accept | Decline, withdraw, remove, block, next step after connecting, de-emphasis until density (P0 de-emphasis, P1 safety) |
| Messages | No direct messages; room chat only; unused `allowMessages` setting | Ship connection messaging under moderation, or remove the setting (P2 decision) |
| Feed and Rooms | Moderated posts, likes, saves, comments; topic rooms with chat | De-emphasis until density, report and block, saved view, leave controls (P0 de-emphasis, P1 safety) |
| Profile and privacy | Name, visibility, skills, interests, goals; email, weak topics, sections never public | Academic correction, visibility preview, password management, export and deletion (P1) |
| Activity and Undo | Newest 100 agent runs, Undo for refiling and sharing change | Filters, non-reversible reasons, deep links (P1) |
| Safety | Fail-closed moderation with allow, block, escalate; no report, block, or review queue | Report and block everywhere shared, admin queue with audit (P1, gates spread) |
| Limits | 30 MB uploads, 30 AI requests per 10 minutes, 300 sign-in emails per day, free-tier pauses | Budget hints, reset-time wording, queued retry (P1) |
| Semester rollover | No flow; stale scope, archive only as Vault semester folders | Guided rollover, archive semantics, CR handover (P1); semester report and carry-forward (P2) |
| Admin and CR | CR publish, confirm, pin; roles in data; administration manual | CR queue and identity, admin surface for catalog, CR assignment, moderation queue, campus launch (P1) |

## 23. Prioritized fix plan

Priority means sequence, not importance in the abstract. P0 items protect activation and trust during the DUET pilot. Every item below shipped on 2026-12-13 except the two blockers named in the introduction: legal counsel review for Privacy and Terms (part of UF-P1-13) and real-device push delivery verification (UF-P2-07, keys provisioned, code live).

### 23.1 P0: Before wider pilot spread

| ID | Fix | Flows | Rationale | Acceptance criteria |
| :--- | :--- | :--- | :--- | :--- |
| UF-P0-01 | First-day checklist on Home (Shipped 2026-12-13) | 5, 6, 7 | Empty first session is the top activation risk; students need a sequenced path to first value | Checklist appears after onboarding, each step deep-links to the exact control, completion reads from real state such as first upload and first deadline, checklist retires after activation and can be dismissed without penalty |
| UF-P0-02 | Contributor credit and upload benefit call to action (Shipped 2026-12-13) | 6, 8, 11 | Sections fill only if sharing earns visible credit and the benefit is stated before the visibility choice | Shared items and section cards name the contributor, upload panel states what sharing returns, credit respects profile visibility and never exposes email or section membership beyond the entitled audience |
| UF-P0-03 | Deadline simplification and CR explanation (Shipped 2026-12-13) | 9.1 to 9.5, 21.1 | Audience choice and trust levels decide whether the calendar is believed; both are currently unexplained at the point of action | Audience is chosen in plain language with consequences stated, CR identity and the 3-confirmation rule are explained at share time and on deadline rows, no raw section identifier is the only label |
| UF-P0-04 | Email reminders if safe, otherwise reminder prominence (Shipped 2026-12-13) | 7, 9.8, 12.3 | In-app-only reminders never reach the students most likely to miss a deadline | Either email reminders ship with consent, opt-out, frequency caps, and a written quota budget against 300 emails per day shared with sign-in codes, or Home reminders gain unread state, mark-read, and prominence that survives an empty-state review; the chosen path and its safety reasoning are recorded |
| UF-P0-05 | Study coverage signal (Shipped 2026-12-13) | 10.1 to 10.3 | Thin answers from missing material currently read as a weak tutor and kill study trust | Each course shows material coverage before ask, quiz, and exam prep; low coverage offers an upload action; thin answers name coverage as the likely cause |
| UF-P0-06 | Social de-emphasis (Shipped 2026-12-13) | 1.2, 6, 13, 14, 15 | Empty Feed, People, and Rooms at equal navigation weight teach new students the product is empty | Academic loop leads navigation and Home; social surfaces remain reachable, are promoted contextually such as after weak topics appear, and no social empty state is a first-session landing |
| UF-P0-07 | Group invite link (Shipped 2026-12-13) | 12.1 | Exact-email invites are the friction that keeps group work in chat threads | Creator can copy an invite link, a verified student opening it joins the intended group, links expire and can be revoked, join events are visible to members, tenant rules are enforced |
| UF-P0-08 | Trust labels (Shipped 2026-12-13) | 3, 8.4, 9.4, 16, 18 | Copy currently overpromises visibility options and understates moderation and confirmation behavior | Landing, Vault, Calendar, Profile, and sharing states use one label set that matches shipped behavior exactly, including Public (university) scope, fail-closed holds, and confirmed versus proposed deadlines |
| UF-P0-09 | Section correctness at onboarding (Shipped 2026-12-13) | 5.1, 9.3 | A free-text section typo silently isolates a student from every shared deadline and note | Section is picked from the catalog where one exists, creating a new section requires explicit confirmation with near-match warnings, and a student can see member count before joining |

### 23.2 P1: Next hardening pass

| ID | Fix | Flows | Rationale | Acceptance criteria |
| :--- | :--- | :--- | :--- | :--- |
| UF-P1-01 | CR conflict resolve control and queue (Shipped 2026-12-13) | 9.6, 21.1 | Conflict detection without reachable resolution parks real deadlines outside every plan | CR sees competing dates with proposers, resolves in one action through the existing endpoint, members resync, CR is notified on conflict creation |
| UF-P1-02 | Vault visibility control, badge, open, and download (Shipped 2026-12-13) | 8.4, 8.6, 11.1 | Promised share-any-time behavior is unreachable, and shared material cannot be opened from Section Space | Owner can widen, narrow, and retract visibility with moderation on widening; every row and card shows visibility and contributor; open and download work through signed URLs with permission checks |
| UF-P1-03 | Inline deadline review editing and manual entry (Shipped 2026-12-13) | 9.1, 9.2 | Remove-only review pushes known extraction errors into the shared calendar | Title, type, course, and due date and time are editable in review with source text visible; a single deadline can be added manually into the same confirmation flow |
| UF-P1-04 | Academic correction in Profile (Shipped 2026-12-13) | 5.1, 16.1 | One onboarding typo currently mis-scopes a student permanently | Degree, semester, section, and courses are editable with consequences stated before saving and memberships updated atomically |
| UF-P1-05 | Report, block, and moderation queue (Shipped 2026-12-13) | 13.2, 14, 15, 18, 21.2 | Content that passes the gate has no student remedy and escalations have no owner | Report and block exist on every shared surface, escalations and reports enter an admin queue with audit log and a stated response expectation |
| UF-P1-06 | Semester rollover core (Shipped 2026-12-13) | 20.2 to 20.4 | Every retained student hits the semester boundary on a fixed date | Criteria R1 to R7 in section 20.6 pass before the first pilot semester boundary |
| UF-P1-07 | Weak-topics home and exam linking (Shipped 2026-12-13) | 10.2, 10.3 | Weak topics are the highest-value study output and currently have no surface | Weak topics list per course with re-quiz and plan links; exam prep prefills from confirmed Calendar exams and tracks revision completion |
| UF-P1-08 | Group task editing and plan integration (Shipped 2026-12-13) | 12.2, 12.3 | An uneditable automated split and invisible group deadlines leak work back to chat | Tasks are editable with done-state preserved across re-splits; group deadlines appear in personal plans and reminders |
| UF-P1-09 | Sign-in and password completion (Shipped 2026-12-13) | 4.1, 4.2, 16.1 | Expiry silence and code-only password management create avoidable lockout support | Code expiry, resend timing, and spam guidance are on screen; password can be set and changed in Profile |
| UF-P1-10 | Admin surface for catalog, CR assignment, and campus launch (Shipped 2026-12-13) | 21.2 | Manual invisible administration caps safe growth beyond one campus | Catalog, sections, CR assignment with stale review, and a per-campus launch checklist are operable in product with an audit log |
| UF-P1-11 | Activity filters and Undo boundary (Shipped 2026-12-13) | 17.1 | Transparency that cannot be searched stops being trusted at volume | Runs filter by agent and type, non-reversible runs state why, and runs deep-link to affected objects |
| UF-P1-12 | Limit and quota communication (Shipped 2026-12-13) | 8.1, 19.1 | Limits stated only at failure read as breakage | Heavy AI actions hint remaining budget, quota pauses state reset timing, failed ingest queues for retry instead of ending as needs-review |
| UF-P1-13 | Self-service export shipped 2026-12-13; self-service account deletion removed 2026-12-17 by product decision, deletion is by manual request; legal review still pending | 16.1 | Students can take their data out at any time, while account deletion stays a reviewed manual request during the pilot | Export completes self-service from Profile with no delete-account control or route, manual deletion removes or anonymizes shared contributions under a stated rule, Privacy and Terms are counsel-reviewed |

### 23.3 P2: Later depth

| ID | Fix | Flows | Rationale | Acceptance criteria |
| :--- | :--- | :--- | :--- | :--- |
| UF-P2-01 | Semester report and carry-forward (Shipped 2026-12-13) | 20.5 | Archive value compounds once rollover is safe | Report generates queued and rate aware, publication is opt-in per visibility, carry-forward suggestions are dismissible |
| UF-P2-02 | Cross-semester Vault search and version handling (Shipped 2026-12-13) | 8.1, 8.5, 20.3 | Plain-language search and duplicate versions matter as archives grow | Search spans semesters within visibility rules; duplicate and newer-version handling merges without losing contributor credit |
| UF-P2-03 | Link curation (Shipped 2026-12-13) | 8.2 | Links currently contribute nothing to study retrieval | Link content is fetched, summarized, moderated, and retrievable, or links stay explicitly reference-only |
| UF-P2-04 | Clash warnings, attendance, and GPA guidance (Shipped 2026-12-13) | 9.7 | Planning depth after deadline trust is established | Crowded-day warnings name what to start early; attendance and GPA surfaces state their data sources and limits |
| UF-P2-05 | Direct messaging decision (Shipped 2026-12-13) | 13.2, 13.3 | Connections need a payoff, but messaging is a safety surface that must not be rushed | Either connection-scoped messaging ships under moderation and `allowMessages`, or the setting is removed and expectations are stated |
| UF-P2-06 | Feed and room depth (Shipped 2026-12-13) | 14, 15 | Ranking, saved views, and hosted rooms matter only with density | Saved view exists, feed ordering is stated, rooms gain agenda or summary only when session density justifies it |
| UF-P2-07 | Push notifications shipped 2026-12-13, VAPID keys provisioned; real-device delivery not yet verified | 9.8 | Email or prominence first; push adds permission and platform cost | Push ships with per-category consent, quiet rules, and the same quota and safety accounting as email |

### 23.4 Sequencing rules

| Rule | Detail |
| :--- | :--- |
| Verify before relabeling | A shipped P0 item moves from Target to Current only after the live product is checked against its acceptance criteria, and the flow text, section 22, and this table are updated together |
| Safety gates spread | Report, block, and the moderation queue (UF-P1-05) and the admin surface (UF-P1-10) gate opening further campuses, regardless of activation metrics |
| Calendar gates retention | Rollover core (UF-P1-06) is scheduled against the academic calendar, not against feature convenience |
| Quota is a design input | Email reminders, semester reports, and push are budgeted against shared free-tier quotas before build, not measured after launch |

### 23.5 CR claim flow and vault visibility (shipped detail)

CR authority comes only from an approved claim recorded as `crUid` on the cohort sections, or from an admin. A self-declared `cr` role grants nothing. A student can claim CR only when the cohort has no CR; the claim needs 3 classmate approvals (no self-approval) or an admin decision. Transfer, resign, and admin revoke are supported, and every step writes an audit record. The claim panel lives in Section Space and Profile, and Calendar publishing checks the approved CR status per audience.

Vault item detail shows **Who can see this item** with Private, Section, and Public (university) choices. Widening visibility runs moderation first and stays private if the check cannot approve it. Narrowing and retracting take effect immediately, including for signed download URLs, which re-check permission on every request.

### 23.6 Performance pass (2026-12-13)

Bottlenecks found in the merged code: per-course and per-section single-document Firestore reads on the Vault list path, profile stats streaming every vault item and post to count them, a sequential rollover request before the Dashboard parallel block, a sequential admin check after the Profile parallel block, uncompressed JSON list payloads, and no pagination contract on the Vault list. No page load calls an LLM; heavy AI actions stay behind explicit buttons with rate limits.

Shipped optimizations: batched `get_all` reads for courses and sections with a per-document fallback, Firestore count aggregation for profile stats with a capped-stream fallback, rollover and admin requests folded into the existing parallel blocks, gzip compression for JSON responses over 1 KB, Vault list pagination (`limit` default and maximum 500, `offset`, `hasMore`) ordered by creation date with a new `uid` plus `createdAt` composite index and an in-memory-sort fallback while the index builds, and a no-cache header for the service worker so push updates are never stale. Static CSS and JS already carried one-hour cache with stale-while-revalidate, and HTML already revalidated through the CDN, so those were left unchanged. Tenant, privacy, and moderation checks were not relaxed.

Measured with curl total time from the build machine. The baseline is a single run per page before integration; the after numbers are the median of 5 runs after deployment, so small differences are network variance, not proof of change. Health is a backend cold-start-sensitive route on the free tier and varies most.

| Page | Before (s) | After median (s) |
| :--- | ---: | ---: |
| Home `/` | 0.37 | 0.56 |
| Dashboard | 0.47 | 0.39 |
| Vault | 0.65 | 0.49 |
| Calendar | 0.40 | 0.50 |
| Study | 0.65 | 0.39 |
| Section | 0.64 | 0.47 |
| API health | 0.71 | 0.68 |

The wins that matter for signed-in use are not visible in these anonymous page timings: fewer Firestore round trips per Vault and Profile load, smaller compressed payloads, and one less sequential request on Dashboard and Profile. Free-tier cold starts remain the floor; the first request after idle can take noticeably longer than these warm medians, and quota exhaustion pauses service rather than billing.

### 23.7 Personal AI Assistant and BYOK (shipped)

Onboarding ends with an optional **Connect your AI assistant** step for a primary key, and Profile carries the same panel plus an optional **Add a fallback key** section with its own provider and model choice. A student may connect a Gemini, Groq, OpenAI, or OpenRouter key in either slot, or skip; skipping never blocks setup and platform AI keeps working. The backend tests each key with one minimal provider call before saving, stores it AES-256-GCM encrypted bound to the student, provider, and slot, and only ever shows provider, model, last four characters, and status. Replace and delete are available per slot at any time in Profile, deleting the primary leaves the fallback working, and a manual account deletion request removes both stored keys.

Agent calls for that student use the primary key first, then the fallback key. Auth, quota, provider, or validation failure on both falls back to the platform keys, charged to the normal platform AI budget, and Activity plus chat answers label your primary key, your fallback key, platform, or lockedin fallback. Own-key actions carry a higher safety budget because they spend the student provider quota. Moderation always runs on platform AI and fails closed, so a personal key cannot bypass a safety check. Search embeddings follow the same automatic order when a student key is a Gemini key, using the same embedding model and dimensions on every key so the index stays consistent; Groq keys are skipped for embeddings because Groq cannot embed in lockedin. Text-only providers cannot read file parts in lockedin, so a file turn on a Groq, OpenAI, or OpenRouter key moves to the next key in routing order for that turn; a Gemini key keeps file and image parts.

Study gains a **Personal AI assistant** chat grounded in the same retrieval isolation as the Study Tutor, plus the student deadlines, courses, and weak topics, with citations, suggested prompts, saved per-user conversations, and delete one or delete all history controls. Cost and privacy notes in the panel state that usage counts against the student provider account and that prompts and needed study material go to the chosen provider.

## 24. Related documents

| Document | Contents |
| :--- | :--- |
| [User Guide](USER-GUIDE.md) | Student-facing guide to using lockedin |
| [Product Requirements](PRD.md) | Problem, vision, personas, modules, pilot strategy, and scope |
| [AI Agents](AI-AGENTS.md) | All 36 specified agents and the 15 implemented |
| [Architecture](ARCHITECTURE.md) | System design, tenancy, and security model |
| [Design](DESIGN.md) | Exact design tokens, components, and style rules from the frontend code |
| [Roadmap](ROADMAP.md) | Pilot-first sequence, hardening, and campus scaling |
| [Privacy](PRIVACY.md) | Privacy policy, including hardening commitments |
| [Terms](TERMS.md) | Terms of use for the pilot |
| [Security](SECURITY.md) | Security model and reporting |
| [Admin and Safety](ADMIN-AND-SAFETY.md) | Admin queue, moderation, CR claims, push operation |
| [Change Log](CHANGELOG.md) | What has shipped, by date |

## 25. Change log

| Version | Date | Change |
| :--- | :--- | :--- |
| 1.2 | 2026-12-13 | Personal AI Assistant and BYOK shipped detail in section 23.7 |
| 1.3 | 2026-12-13 | Consistency pass: document version aligned with the change log, 15 live agents, CR authority wording aligned with the approved-claim rule, shipped admin surface and Personal AI assistant listed as surfaces, nine P0 fixes, section 22 marked as the pre-fix snapshot |
| 1.1 | 2026-12-13 | All P0, P1, and P2 fixes marked shipped with legal-review and push-delivery blockers named; CR claim and vault visibility detail; performance pass results |
| 1.0 | 2026-12-13 | Initial user flow reference: every shipped flow from discovery to admin operations with actor, goal, entry, steps, decisions, success, failure and empty states, current flaws, and planned fixes; mermaid flow map; Current versus Target separation with the shipped P0 fixes recorded as Target; detailed P1 and P2 semester rollover and archive plan; prioritized P0, P1, and P2 fix plan with rationale and acceptance criteria |
