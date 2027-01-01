# lockedin Changelog

What has shipped in lockedin, newest first. Entries describe the live production service; nothing is listed here until it is deployed and verified.

## Document control

| Field | Detail |
| :--- | :--- |
| Document | `docs/CHANGELOG.md`, lockedin release history |
| Version | 1.0 |
| Status | Living document |
| Owner | [Abdul Hayy Khan](https://abdulhayykhan.dev) |
| Applies to | lockedin webapp, DUET phase-1 pilot |
| Last updated | 2027-01-01 |

## Conventions

| Convention | Meaning |
| :--- | :--- |
| Date-based entries | Until lockedin adopts public version numbers, releases are grouped by ship date |
| Categories | Added, Changed, Fixed, Removed, Security, following the Keep a Changelog convention |
| Unreleased | Work merged and awaiting the next production verification; empty when production is current |
| Verified | Every entry was checked on the live service, not only in code |

## Unreleased

### Changed

- Finals Prep mobile density pass (2027-01-01): topic cards, material chips, the hero, course cards, course tabs, and the assessment block are more compact on phones. Material names show at most two lines with the full name kept in the button label, the sticky search and filter bar is shorter, and every touch target stays at least 44px.
- Finals Prep compact sticky bar (2027-01-01): while scrolling on phones, only the search box and the All, Remaining, and Done filter stay pinned at the top in a compact bar. Course tabs, the topic count, and Expand all or Collapse all now scroll away with the page, so topics keep most of the screen instead of the toolbar taking about half of it.

- Automatic AI key routing (2026-12-30): every AI call now routes on its own in one locked order, student primary key, student fallback key, platform Gemini, then platform Groq, with per-step timeouts and no same-key retries on quota or auth errors, so a failed key hands over immediately and an error only shows when every step has failed. Search embeddings follow the same order for Gemini keys on the same model and dimensions; Groq is skipped for embeddings because it cannot embed. Moderation always stays on platform AI and fails closed.

### Fixed

- Finals Prep mobile overflow (2026-12-30): the next-paper pill on the Finals page and dashboard card now wraps inside the card on phones instead of forcing the hero column wider than the screen, so long course names and the pace line stay fully visible at mobile widths.
- Daily job failures and moderation false positives (2026-12-29): a slow Planner model call now times out inside the plan rebuild so the deterministic fallback plan and reminders still land instead of the whole student failing, and job records now store which student failed and why. Chat moderation no longer escalates everyday slang or a complaint about a blocked message when there is no clear policy signal, while real violations stay fail-closed. The admin moderation queue shows one combined response-time paragraph instead of the same text twice. Ready vault files that lost search indexing or their summary during a provider outage are now repaired in place by the nightly ingest-retry job, keeping the same item, title and sharing.

### Changed

- Finals Prep datesheet update (2026-12-27): courses now follow the official paper order from 29 December 2026 to 9 January 2027, every course card, tab and dashboard chip shows its paper date and time, the countdown and daily pace target the next paper instead of finals as a whole, the next topic always comes from the nearest upcoming paper, and a course shows Paper done and steps back once its paper day has passed. Topics, material and assessments stay accessible after the paper.

### Fixed

- Sign-in code delivery (2026-12-21): the sign-in page now warns before and after requesting a code that it often lands in Junk or Spam, tells students to search for lockedin, and asks them to mark the email Not junk. Transactional email now uses a recognizable lockedin sender name, a clear sign-in subject without the code, matching plain-text and HTML bodies, and Not junk guidance in the email itself.
- Production log review (2026-12-20): a failed Planner model call now falls back to a simple deterministic weekly plan so reminders still run, an upload whose search indexing fails queues for retry instead of staying ready but unsearchable, onboarding double submits no longer show an "already onboarded" error, and the Profile page no longer probes the admin API for every student.

### Changed

- Finals Prep assessments (2026-12-20): every course assessment now has 20 challenging questions, replacing the earlier 12-question sets. Questions use scenarios, calculations, code tracing, and close distractors across the confirmed topic lists, with explanations after submission. Best scores restart for the new assessment size so an old score is never shown as if it were out of 20.
- Professional Ethics Finals Prep (2026-12-20): the confirmed final topic list now has 32 topics, ending with Workplace Ethics and the five-tests ethics toolkit, and every topic links the updated Professional Ethics Lecture Slides. The assessment now covers the new topics. The pack now has 160 topics in total.
- PDF preview (2026-12-20): the content security policy now allows PDF objects from Supabase Storage, so inline previews are no longer blocked in the browser.

### Changed

- Supabase migration (2026-12-20): Auth and application data moved from Firebase Auth and Firestore to backend-issued session tokens and Supabase Postgres after the Firestore free daily read quota stopped sign-in checks during finals sharing. Uploaded files were already in Supabase Storage. Firebase remains only for the share-link hosting redirect. Students sign in once with a fresh 6-digit code and may set a password again, because Firebase passwords cannot be exported.

### Fixed

- Firestore read quota (2026-12-19): admin tabs now load only the collections they show and reuse that snapshot briefly instead of scanning every collection on each click, the dashboard Finals Prep summary no longer scans shared material it does not return, profile and university lookups are reused briefly, and accessible-material queries skip other students' private files. If the free daily data limit is still reached, the app says so plainly with the reset time in PKT instead of a generic sign-in check failure.

### Changed

- Mobile compact layout (2026-12-19): on phones the app now uses smaller text, cards, icons and spacing so more content fits on one screen, while buttons and inputs keep 44px touch targets. Desktop layout is unchanged.

### Added

- Report / Feedback navigation (2026-12-19): Report / Feedback now has its own sidebar section and page, and it is also available in the phone More menu. The feedback form was removed from Profile and uses the same stored report and email flow.

- Section sharing scope (2026-12-19): Section visibility now asks whether to share with **My section only** or **All sections of this course** (the same degree, semester, and course). The choice is available on upload and in Who can see this item, is enforced for downloads, Section Space, study retrieval, and Finals Prep material, and widening from my section to all sections runs the safety check first. Items shared before this choice keep their original section audience, except existing Finals Prep pack material, which keeps the cross-section access it already had until its owner chooses My section only.

- Drive navigation link (2026-12-19): the app sidebar and phone More menu now include a Drive option that opens the shared Drive folder in a new tab. The Finals Prep navigation link now carries a graduation cap icon in the same outline style as the other navigation icons.

### Changed

- Page load performance (2026-12-19): app pages now preload the shared sign-in and interface modules in parallel with the page module, instead of discovering them one import at a time. Assets stay immutable and versioned.

- Probability and Statistics Finals Prep (2026-12-19): every topic now lists its exercise and question numbers under What to cover, and the Probability & Statistics Finals Exercise Pages file is linked as material on all 21 topics. The Professional Ethics Course Slides file is linked as material on all 25 Professional Ethics topics.

- COAL Finals Prep material (2026-12-19): the 8086 Assembly Language Programming Cheat Sheet and A Beginner's Guide to Assembly Language Using emu8086 files no longer appear as topic material for Computer Organization and Assembly Language topics. The course material list is unchanged.

- ANN Finals Prep material (2026-12-19): lab files no longer appear as topic material for Artificial Neural Networks and Deep Learning topics. Theory files stay linked, and the course material list is unchanged.

- Get started checklist (2026-12-19): the Add a deadline step was replaced. Ask the tutor or make a quiz is now the third step, and Add your API key is the fourth, linking to the Connect your AI assistant panel on Profile and showing done once a primary key is connected.

### Fixed

- Sign-in code verification (2026-12-19): verifying a 6-digit code no longer fails with a server error. The verification transaction now reads the code record before writing the per-network attempt counter, as Firestore transactions require, and the test double now rejects reads after writes so this cannot regress silently.

- Signed-in audit fixes (2026-12-19): private files no longer appear in Finals Prep shared material, the Calendar rebuild button stays hidden during the finals pause, Profile email and privacy settings load back correctly, People search understands DUET, Feed posts default to my university, Drive is marked as an external link, stale scheduled jobs show as interrupted in Admin, and mobile content clears the bottom bar.

- Final audit fixes (2026-12-19): the Study tutor stays available during the temporary finals pause, while creating an Exam Prep plan is paused with the automatic sections. A corrupt section sharing scope now fails closed instead of being treated as a legacy share.

- Vault upload timeout (2026-12-19): filing a large scanned PDF runs the organizer, safety check, and indexing inline and can take about a minute, but the upload request used the default 30 second timeout, so the student saw "The request took too long" while the server finished filing the item anyway. Ingest, retry, and visibility changes now get a three minute budget, and a timeout reloads the vault list with a still-filing message instead of a false failure.

- Toasts above dialogs (2026-12-19): side notifications no longer hide behind an open dialog. Modal dialogs render in the browser top layer where no z-index can reach them, so the toast container is now hosted inside the open modal dialog on every page and returns to the page when the dialog closes.

- Large PDF preview (2026-12-19): PDFs larger than 5 MB no longer load automatically inside the Vault item dialog. The summary and file size show first, with Load preview and Open PDF actions, so opening a large scanned PDF stays fast. Signed preview links are reused briefly when an item is reopened.

- Large PDF sharing (2026-12-19): sharing a PDF larger than the inline safety-check cap, such as a 22 MB notes file, no longer stays private for having too much embedded media. The file is split into page-range batches and every batch is safety-checked in order, so all pages are inspected and the file shares only when every batch passes. Office embedded images are batched the same way.

- Finals Prep what-to-cover bullets (2026-12-19): every one of the 153 topics now carries concise what-to-cover points, including all 40 Computer Organization and Assembly Language topics and the Probability and Statistics table-method topic that were empty. The curated bullets are overlaid onto the live pack on load, so appended topics keep their own points.

- Vault upload error (2026-12-19): the first upload after storage quota reservations shipped failed with an internal server error because Firestore transaction reads return a generator of snapshots in production while the code expected a single snapshot. Both transaction helpers now normalize that read for every caller, and the test fake yields snapshots like production so the whole suite covers it.

- Re-review fixes (2026-12-18): scheduled planner and reminder jobs now loop through every page of students in one daily run instead of stopping after the first page, and stale study plans rebuild synchronously on fetch instead of in a background thread. Sharing a file now moderates embedded images in PDFs and Office documents, and files with no readable text that cannot be inspected stay private. Sign-in codes reserve part of the daily email budget for deadline reminders, a recently verified student cannot be locked out by someone else requesting codes for their address, and an optional Turnstile bot check can be enabled. A small sample of clean chat is safety-checked, Urdu-script and spaced-out abuse terms are flagged, and a global daily AI ceiling degrades gracefully. Production deploys are gated on tests: pushes to main no longer deploy by themselves.

- Legacy DUET section corrected (2026-12-18): the manually entered BSCY-5A-3 cohort was migrated to the listed BSCY-5C section everywhere, including the student's profile and course sections, and manually entered legacy section codes are now rejected for DUET so they cannot return.

### Added

- Finals Prep for DUET BSAI semester 5 (2026-12-19): a curated pack prepared once for every BSAI semester 5 student, with topics in order for all six courses (153 topics), the shared course material linked per course and topic, per-student topic ticks and progress, and a 12-question assessment per course with explanations. No agent runs per account, so opening Finals Prep spends no AI quota. The Professional Ethics list is provisional from the available slides and is labelled as such. Other degrees, semesters, and universities do not see it, and the backend enforces that. Admins can append new topics to the live pack without a code change.

- University waitlist (2026-12-18): students who verify an email from a university that is not live yet join that university's waitlist automatically and see only the waitlist page, with no setup or dashboard access. Returning students see that they have already joined. Admins see waitlist counts and students by university, and marking a university live emails its waitlisted students.

### Changed

- Temporary finals pause (2026-12-19): for DUET BSAI semester 5 students, the automatic Home sections (Weak topics, Today, Coming up, and Reminders) stay visible with their headings and a short placeholder line saying the section will be available next semester, with no automatic items or links inside. The Calendar weekly plan and the Study Weak topics and Exam prep sections show the same placeholder instead of automatic plan items, while manual deadlines, the tutor, quizzes, and the assistant stay available, and scheduled planner, reminder, email, and deadline push work is paused through 9 January 2027, so Finals Prep is the focus during finals. Nothing is removed: the sections, code, plans, deadlines, and notifications stay in place and return on their own after finals or when the student moves to a new semester. Other students are unchanged.

- Finals Prep dashboard card (2026-12-19): the Home card now shows an animated progress ring and bar, a countdown to finals, a daily pace line, tappable per-course progress chips that jump to that course, and a Continue button that opens the next topic's course. The Finals Prep page now has a sticky search, remaining and done filters, course tabs, expand and collapse controls, per-course progress rings, a jump to the next unfinished topic, animated topic ticks that keep your place, material chips, and a one-question-at-a-time assessment dialog with results and explanations.

- Finals Prep topic material curated by hand (2026-12-19): each topic now links only the files checked for that topic, with no keyword matching. The Machine Learning Practical Lab Manual and the Complex Computing Problem file stay in the course material list but appear under no topic.

- Finals Prep copy simplified (2026-12-19): the assessment line now reads "12 questions." and the Finals Prep page, dashboard card, and pack subtitle no longer call out the degree, semester, or how the pack was prepared.

- Website copy is English only (2026-12-18): admin dashboard labels, helper text, empty states, and confirmations were translated from Roman Urdu to clear English, with a regression test scanning website pages and scripts.

### Added

- Advanced admin dashboard (2026-12-18): the admin page is organized into Overview, Users, Activity, Content, Moderation, Feedback, Catalog, and Jobs and system tabs with plain labels and helper text. Overview shows user, activity, Vault, storage, deadline, report, CR, feedback, BYOK, and push summary cards, a 14-day trend, and degree, semester, section, course, visibility, and agent breakdowns. Users can be searched and filtered by degree, semester, section, and role, with joined and last-active times, file counts, BYOK status without key material, audited role changes, and sharing restriction controls. Activity combines student and AI activity, admin changes, and feedback with type, search, and time filters. Content, feedback, catalog, launch checklist, background jobs, email quota, storage, and audit views are grouped in the same dashboard. University admins stay inside their tenant and non-admins receive 403 from every advanced admin API.


- Report / Feedback (2026-12-18): signed-in students can send an issue or suggestion from Profile or the More menu. Reports are stored for admins and emailed to the operator through the existing SMTP relay, with rate limits and the global email quota breaker; if email is paused the report is still saved and the student is told honestly.

- Dashboard and landing greetings now use the student full profile name instead of only the first name.

- Dawood UET BSAI courses (2026-12-18): the confirmed 29 courses for BSAI semesters 1 to 5 are pre-seeded in the catalog, theory and lab as one course. Onboarding and Profile show only the selected degree and semester courses, and manual course entry is hidden and rejected by the backend for BSAI semesters 1 to 5. Existing users, Vault files and course sections are preserved.

- Dawood UET select-only sections (2026-12-18): 104 selectable cohorts are pre-seeded for semesters 1 to 8, BSCS sections A to D and BSAI, BSCY and BSDS sections A to C. DUET onboarding and Profile show only listed sections, the backend rejects a non-catalog DUET section, and admins can add selectable sections without inventing courses. Other universities keep their existing section flow.

### Security

- Codebase analysis fixes (2026-12-18): an unverified pre-registered Firebase record no longer keeps an attacker-chosen password or provider after OTP verification (credential reset, sessions revoked, extra-provider records recreated); Undo of a visibility narrowing re-runs moderation and membership checks; failed ingest cleanup never deletes a deduplicated object other students reference; re-running onboarding returns 409 instead of leaking old section memberships; the auth guard fails closed with 503 on a Firestore error; images and scanned PDFs with no extracted text are sent to multimodal moderation and stay private when they cannot be inspected; OTP sends have per-recipient caps and a global daily email circuit breaker; chat moderation uses a deterministic prefilter and its own budget while shared documents always get the full check; reminders and section plan sync are deterministic and non-blocking with lazy plan rebuilds, cron pagination, and job run records visible to admins.

### Fixed

- Final signed-in retest fixes (2026-12-18): internal links now use clean URLs consistently while .html URLs keep working; Study Buddy Match and other multi-student agents are labelled as platform AI used for privacy instead of a key failure, since other students' data is never sent to a personal provider; People suggestions show pending or connected state instead of a duplicate Connect button; changing Vault folder clears stale search results; Calendar and plan responses hide past tasks and the plan summary date range, day count, and item count are derived from the remaining tasks, so a plan built on Dec 17 whose first remaining task is Dec 18 reads Dec 18 to Dec 23 and 6-day instead of advertising the stale 7-day build window; member grammar, Groups AI action layout, and Profile reminder copy are corrected; admins get an Admin link in the More menu; campus launch checklist labels are human-readable.

### Changed

- Deploy and operations honesty: the Firebase CI step is named for what it does (Hosting redirect sites only), Firestore rules and indexes deploy in their own step with a locked Firebase CLI when the service account secret is set and skip with a clear notice when it is not, and the workflow documents that Vercel Git Integration deploys are not gated by CI until an operator enables the Vercel secrets and disables Git Integration auto-deploys for main. Firebase Storage rules are deny-all and firebase.json carries no storage block, since files live in Supabase Storage. Upload orphan cleanup queries by expiry so unexpired reservations cannot hide expired ones, the ingest-retry job processes a batch of 100 due items, retrieval fallback scan caps are raised so a growing vault does not silently drop accessible material, extensionless page routes are frontend service rewrites so the clean URL stays in the address bar, and scripts/version_assets.py bumps the shared asset version across HTML and JS imports.

- Dashboard bootstrap hardening: each panel has a server-side timeout with timing logs, the browser request times out instead of leaving panels on Loading, and stale panel-error references left by the aggregation change were removed.
- Performance pass: pages no longer download the Firestore JS SDK (profile loads through the API), dashboard first load is one aggregated request instead of six, versioned JS and CSS are cached immutably, the university catalog is cached for the session, and Profile secondary panels load when the browser is idle.


### Removed

- Self-service account deletion: Profile no longer shows a Delete my account control and the account deletion route is gone. **Download my data** export stays in Profile. Account and data deletion is requested through the Privacy policy contact and handled manually during the pilot; legal review of Privacy and Terms remains pending.

### Security

- SonarCloud vulnerability fixes: the whole frontend (Activity, Admin, Calendar, Groups, Home, Login, Onboarding, People, Profile, Rooms, Section, Study, Vault, the bring-your-own-key panel, the section picker, and Feed) now builds dynamic content as DOM nodes with text content instead of markup strings, with no innerHTML anywhere in the frontend JavaScript, so server and student values are never parsed as HTML; the API client only accepts `/api/` paths and rebuilds each request URL by assigning validated, encoded segments as the pathname of a fixed-base URL object (the configured API origin, or the page origin when same-origin), so a caller value cannot steer an authenticated request to another origin; Python dependencies install in CI and Docker only from hashed lockfiles (`requirements-lock.txt`, `requirements-dev-lock.txt`, `requirements-tools-lock.txt`) with `--require-hashes` and binary-only wheels; and the Vercel CLI deploys from a locked npm package under `.github/vercel-cli` installed with `npm ci`, with no on-demand package fetching in CI.

### Added

- Documentation and CI hardening: agent inventory corrected to 15 live agents including the Personal AI Assistant (36 specified, 21 roadmap), volatile test counts removed from current-state docs, user guide upload cap and CR and deadline rules corrected, GitHub Actions pinned by commit SHA with least-privilege permissions, binary-only pinned Python installs, frontend JavaScript syntax checks, dependency and secret scanning in CI, exact Vercel CLI version, and a non-root digest-pinned backend Dockerfile.

- Personal AI Assistant with bring your own key (BYOK): an optional, skippable **Connect your AI assistant** step at the end of onboarding and in Profile for Gemini (`gemini-3.5-flash-lite` default), Groq (`openai/gpt-oss-20b`), OpenAI (`gpt-4o-mini`), and OpenRouter (`openai/gpt-4o-mini`). Keys are tested with one minimal provider call, stored AES-256-GCM encrypted with a server-side encryption key, and never returned to the browser, logged, or exported; only provider, model, last four characters, and status are shown, and the key can be replaced or deleted at any time. Agent calls use the student key first and fall back to platform keys within the platform rate budget on auth, quota, or provider failure; Activity and chat answers label own key versus platform fallback. Moderation always runs on platform AI and fails closed, and embeddings stay on the platform model. Study gains a Personal AI assistant chat grounded in vault and section material, deadlines, courses, and weak topics, with citations, suggested prompts, per-user conversation history, and delete controls.

- All remaining USER-FLOWS fixes: catalog section picker with near-match warnings, vault visibility control in item detail (Who can see this item: Private, Section, Public (university)), academic correction in Profile, CR conflict queue, inline deadline editing and manual entry, weak topics on Home with exam linking, editable group tasks, activity filters, AI budget hints with queued ingest retry, report and block with an admin moderation queue, CR claim flow (3 classmate approvals or admin, no self-approval, transfer, resign, revoke, audit), semester rollover with preview, confirm, and undo, password set and change, admin surface, self-service data export and account deletion, semester report, cross-semester vault search with version handling, SSRF-guarded link curation, clash warnings with attendance and GPA guidance, connection-scoped direct messages, feed saved view and room depth, and Web Push with per-category consent and quiet hours. VAPID keys and the platform admin allowlist are provisioned in production; real-device push delivery and legal counsel review of Privacy and Terms remain open.
- Daily schedules for the push outbox and semester reports, alongside the existing planner, reminder, and ingest-retry schedules.
- Audit integration: group invites now appear on the Groups page with Accept and Decline (invited students are listed separately from members and never see member uid lists), study rooms use member count and membership flags instead of member uid lists, and the daily upload-orphans schedule sweeps expired upload reservations.

### Changed

- Performance pass: batched Firestore reads for courses and sections, count aggregation for profile stats, parallel Dashboard and Profile requests, gzip JSON responses, and Vault list pagination with a new composite index. Warm page medians and method are recorded in docs/USER-FLOWS.md section 23.6.


- User Flows documentation and P0 flow fixes: Get started activation checklist, contributor credit, upload benefit panel, clearer deadline audience and CR states, opt-in email deadline reminders, study material coverage, academic-first navigation, group invite links, and trust labels.

- Whole-section deadline sharing: Calendar now offers Whole section (for example BSAI-5A) alongside course sections, for notices that apply across all courses.
- Upload sharing choice in the Vault: Private (default), Section, or Public (university), applied to files, links, and notes at add time. Shared items pass moderation first and stay private if the check cannot approve them.


- Per-file upload cap raised from 5 MB to 30 MB end to end, so full textbooks fit. Large PDFs are read from extracted text instead of inline bytes, with search indexing capped at 200 chunks per item.

### Fixed

- Optional BYOK fallback key in Profile: a second Gemini, Groq, OpenAI, or OpenRouter key with its own provider and model, tested before saving and stored encrypted like the primary. Routing is primary key, then fallback key, then lockedin platform AI, with Activity and chat labels naming the key that served each call. Either key can be replaced or deleted independently, and moderation always stays on platform AI.

- Extensionless page routes work: /dashboard, /vault, /calendar and every other page route now serve the matching page at the clean URL instead of returning a 404, while .html URLs keep working. The dashboard Get started checklist now counts files the student shared with their own section as section material, instead of telling the section's main contributor that nothing was shared yet.

- Vault uploads work again. Firebase Cloud Storage now requires the Blaze plan, so uploaded files moved to a private Supabase Storage bucket with signed upload and download URLs issued by the backend after auth and tenant checks. The per-file cap is now 5 MB, identical files are stored once by content hash, and extracted text and search chunks remain in Firestore.

- Short share link [lockedin-khi.web.app](https://lockedin-khi.web.app), an additional Firebase Hosting site redirecting to the primary app. The original share link keeps working.

## 2026-12-11

Production hardening, pilot readiness, and the professional documentation suite.

### Added

- Per-student AI rate limiting, 30 requests per 10 minutes, protecting shared free quotas.
- Firestore vector search for study retrieval, 768-dimension embeddings with an in-memory fallback, so tutor answers stay grounded as material grows.
- Backend functions pinned to Mumbai (bom1), next to the database in asia-south1, for lower latency from Karachi.
- Student [User Guide](USER-GUIDE.md), [Design System](DESIGN.md) reference with exact values from the frontend code, and this documentation suite: [Privacy Policy](PRIVACY.md), [Terms of Service](TERMS.md), [Security Policy](SECURITY.md), and [Roadmap](ROADMAP.md).
- Repository description, topics, and homepage, so the project explains itself at first glance.

### Changed

- README rebuilt as a visual product showcase with live links, feature grid, agent table, and architecture diagram, with no setup instructions.
- All documentation upgraded to a professional standard: document control, tables of contents, numbered sections, decision and limitation registers, and change logs.
- Share link [lockedin-karachi-2026.web.app](https://lockedin-karachi-2026.web.app) now redirects to the primary app at [lockedin-khi.vercel.app](https://lockedin-khi.vercel.app), one origin for frontend and backend.
- Backend dependencies pinned to tested versions; 126 backend tests passing in continuous integration.

### Removed

- All demo and testing data from production, including demo students, seeded notes, groups, deadlines, and agent run records. Production now carries real student data only.
- FAST and NED demo catalogs. DUET is the phase-1 pilot with a live catalog of 6 courses and 12 sections; the other 12 universities are configuration-ready.
- Retired deployment paths and duplicate configuration, leaving one canonical no-card stack: Vercel Hobby, Firebase Spark, Brevo sign-in codes, Gemini with Groq fallback.
- Instruction and build-plan documentation, replaced by product, architecture, agent, design, and user documentation.

### Security

- Removed an unauthenticated agent test endpoint; it now returns 404.
- CORS tightened to an explicit allowlist with no wildcard fallback.
- Proprietary license added: copyright [Abdul Hayy Khan](https://abdulhayykhan.dev), all rights reserved, repository public for viewing and evaluation only.

## December 2026, initial release

The DevFest MVP that lockedin grew from.

### Added

- AI academic and social platform for Karachi university students: Academic Vault, Smart Tracker, Study Studio, Section Space and group workspaces, and a social layer across campuses.
- Fourteen live AI agents on Google ADK with Gemini, including the Orchestrator, Organizer, Lecture Digest, Deadline Tracker, Planner, Study Tutor, Quiz Generator, Exam Prep, deterministic Section Sync, and fail-closed Moderation, from a 35-agent design.
- Verified university email sign in with one-time codes, tenant isolation across 13 configuration-ready Karachi universities, sharing levels of Private, Section, and University, an Activity log with Undo, and direct browser-to-storage uploads up to 10 MB.
- No-card production stack from day one: free tiers everywhere, with quota exhaustion pausing features instead of producing bills.

## Related documents

| Document | What is inside |
| :--- | :--- |
| [ROADMAP.md](ROADMAP.md) | What ships next, and in what order |
| [SECURITY.md](SECURITY.md) | Security policy, including fix credit |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Decisions and known limitations behind these changes |

## Change log

| Version | Date | Change |
| :--- | :--- | :--- |
| 1.0 | 2026-12-11 | Initial changelog, covering the December 2026 MVP and the 2026-12-11 hardening release |
