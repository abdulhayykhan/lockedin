# Admin, Safety, and Operations

Operator guide for the lockedin admin surface, moderation queue, CR
assignments, semester rollover, account data rights, link curation, and
Web Push. Written for the pilot operator. Student-facing behavior is in
[USER-GUIDE.md](USER-GUIDE.md).

## Who is an admin

There is no public admin access. A signed-in student is an admin only if
one of these is true:

- Their Supabase Postgres profile role is `platform_admin` or `university_admin`.
- Their verified university email is listed in the deployment environment:
  `PLATFORM_ADMIN_EMAILS` or `UNIVERSITY_ADMIN_EMAILS`
  (comma-separated, see `backend/.env.example`).

Platform admins can act across universities. University admins are
confined to their own university for reports, catalog, sections, CR
assignments, launch checklist, and audit entries. Students cannot grant
themselves a role: onboarding preserves an existing role and profile
updates cannot set one.

The admin page is `admin.html`. Profile only links to it when the
overview endpoint confirms admin access, and every admin API route
re-checks scope server-side. Every admin action writes an entry to the
`adminAuditLog` collection, visible in the admin audit log.

## Advanced dashboard

The admin page starts with a plain-language summary, then organized tabs:
Overview, Users, Activity, Content, Moderation, Feedback, Catalog, and
Jobs and system. Overview shows total and active users, new users, Vault
files and sharing, storage estimate, deadlines, pending reports and CR
claims, new feedback, BYOK connected counts, push subscriptions, a
14-day trend, and breakdowns by degree, semester, section, course,
visibility, and agent. Users can be searched and filtered by degree,
semester, section, and role; each row shows university email, joined and
last-active times, file counts, push count, and BYOK connected status.
BYOK key material is never returned. Role changes and sharing
restrictions require confirmation in the UI and write audit entries.
Activity combines student and AI runs, admin changes, and feedback with
type, search, and time filters. Content shows recent files, deadlines,
groups, posts, and rooms. System shows email quota, storage, AI activity,
background job runs, and whether any bounded aggregate scan hit its safe
cap. University admins only see their tenant; platform admins can filter
by university.

## Moderation queue

Student reports from every shared surface (posts, comments, rooms, room
messages, profiles, shared vault items, section notes, direct messages,
deadlines, groups) and automatic moderation escalations land in one
queue, urgent first.

- Urgent categories (harassment, hate, sexual content, violence, personal
  data) carry a 24-hour review expectation. Other reports carry 72
  hours. Both are shown to the reporter and in the queue, and are
  configurable with `MODERATION_URGENT_RESPONSE_HOURS` and
  `MODERATION_RESPONSE_HOURS`.
- Resolution actions: dismiss, remove content, warn, restrict sharing,
  unrestrict sharing. Removing a shared vault item unshares it to
  private instead of deleting the owner's material. Rooms and groups are
  closed or archived. A reported profile is set private.
- Blocking is separate and immediate. A blocked student cannot message,
  connect, like, comment, upvote, or download the blocker's shared
  material, and blocked content is filtered from feed, rooms, section
  space, suggestions, and connections. Unblocking is in Profile.

## CR claims and assignments

Nobody becomes CR by declaring it, and a bare `role: "cr"` label grants
nothing. Authority comes only from the recorded `crUid` on the cohort's
course sections, or an admin scope.

1. A student may claim CR only for their own cohort and only when no CR
   exists. The claim is visible to section members and grants nothing.
2. The claimant becomes CR after 3 classmate approvals or one
   university or platform admin approval. Self-approval is denied.
3. One CR per cohort, propagated to every course section in the cohort.
4. The CR can transfer to a cohort member or resign. Admins can approve
   or reject claims, assign a CR directly, and revoke.
5. Claims, approvals, transfers, resignations, and admin overrides are
   audited.
6. The admin stale review lists CRs who are missing or not onboarded,
   not section members, in a different semester, from another
   university, still attached to an archived section, plus legacy
   role-only labels that need a claim.

Live data check on 2026-12-13 (read-only): 5 users, all with role
`student`, and 0 of 22 sections had a `crUid`. Tightening the old
role-only rule therefore changed nobody's access, and nobody was made CR
automatically.

## Catalog, sections, and campus launch

Admins can load a university catalog, add or update courses and
sections, and work the campus launch checklist. The checklist computes
catalog seeded, sections seeded, CR assigned, moderation owner named,
and support contact named from live data. Quota watch, seed material,
and privacy/terms reviewed are manual confirmations. Only a platform
admin can mark a campus `live`; other pilot statuses are `opening_soon`
and `paused`, and the university list exposes the status to students.

## Semester rollover and reports

Rollover is non-destructive. Preview states archive counts, unresolved
deadline conflicts, CR cohorts, carry-forward, consequences, and the
undo window (`ROLLOVER_UNDO_DAYS`, default 14) before anything changes.
Confirming joins or creates the new course sections with no CR, archives
the old term read-only for the student, ends outgoing CR authority,
keeps weak topics, connections, profile, and quiz history, resets the
plan without an AI call, and sends no email. An outgoing CR with
unresolved conflicts must resolve them or hand each over with a note.
Undo restores the previous scope inside the window.

Semester reports are queued, deduplicated per semester, and rate-aware
(3 per day). Generation is deterministic from real data, so a queued
report is produced on first read or by the `semester-reports` scheduler
job. Publishing highlights is opt-in with a visibility choice, and
carry-forward suggestions are dismissible.

## Account export and deletion

Students can export their data as JSON from Profile and delete their
account with email confirmation, typing DELETE, and a recent sign-in.
The stated shared-contribution rule:

- Private data is deleted.
- Shared vault items, section notes, feed posts and comments, and room
  and direct messages are removed from shared surfaces.
- Deadlines and group tasks the section still needs stay, anonymized so
  they no longer name the student.
- Moderation reports and audit entries are kept anonymized for safety.
- Push subscriptions and endpoints are never included in the export.
  Uploaded file binaries are not embedded; metadata and extracted text
  are, and the export says so.

Blocker: Privacy and Terms still need review by legal counsel before
scaling or charging. The technical export and deletion paths are
implemented and tested, but counsel review cannot be done in code and
remains an operator responsibility. Do not present the pilot drafts as
legal advice.

## Link curation

Shared links are fetched server-side only under SSRF protections:
http/https only, no embedded credentials, default ports only, localhost
and private suffixes blocked, every resolved IP must be globally
routable, the connection is pinned to the validated IP with TLS
verification against the original hostname, redirects are followed
manually with each hop revalidated, and timeout, size, and content-type
limits apply (`LINK_FETCH_*`). Fetched text is treated as untrusted in
prompts, summarized, chunked, and retrievable; shared links still pass
the moderation gate. Any failure leaves the link explicitly
reference-only, labeled in the UI, never silently treated as read.
Set `LINK_FETCH_ENABLED=false` to disable fetching entirely.

## Notifications and Web Push

The preference center is per category (deadlines, messages,
connections, section, groups, moderation, semester) across in-app,
email, and push. In-app defaults on; email and push default off. Quiet
hours pause email and push, never the in-app list. Email deadline
reminders keep their existing opt-in and are additionally narrowed by
the preference center and quiet hours.

Web Push is implemented with VAPID (RFC 8291 payload encryption,
RFC 8292 authorization, subscription endpoint allowlist for known push
services, daily cap `PUSH_MAX_PER_USER_PER_DAY`, quiet-hours hold, and
expired subscription cleanup). It is off until an operator provisions
keys. Nothing is faked: Profile states the blocker while keys are
unset, and subscribing is refused.

Provisioning:

1. From `backend/`, generate a keypair:
   `python -c "from app.services.web_push import generate_vapid_keypair; print(generate_vapid_keypair())"`
2. Set `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, and `VAPID_SUBJECT`
   (a `mailto:` or `https:` contact) in the deployment environment.
   The private key is server-side only and must never be committed.
3. Schedule the outbox and report jobs with the scheduler secret:
   `POST /api/jobs/push` and `POST /api/jobs/semester-reports`, the
   same way the planner and reminder jobs are scheduled. On a plan
   with limited cron slots, an external scheduler calling these
   endpoints with the secret works too. Push delivery waits for the
   outbox job, so schedule it at the cadence students should expect.
4. Verify with a real browser: enable push in Profile, turn on a
   category, trigger a notification, and confirm delivery and the
   service worker (`frontend/sw.js`) click behavior before announcing
   push to students.

Until step 4 is done on the live deployment, push is code-complete but
not live. In-app and email preferences work regardless.

## Scheduled jobs

Planner and reminder jobs page through onboarded users in user-id
order and loop page after page inside one scheduled call until every
student is processed or `JOB_TIME_BUDGET_SECONDS` (default 240) is
spent, so one daily run covers the whole campus, not one page of it.
Page size is only the query batch: `JOB_PAGE_SIZE` (default 25) for
the planner, whose changed plans cost an LLM call each, and
`JOB_REMINDER_PAGE_SIZE` (default 200) for deterministic reminders.
The cursor is checkpointed to Supabase Postgres `jobState/{job}` after each
page, so a run that dies or spends its budget resumes where it
stopped on the next call; the response carries `pagesProcessed`,
`hasMore` and `nextCursor`. Every job run writes a `jobRuns` document before it
starts and closes it with counts and status (`completed`, `partial`,
`failed`); a run stuck in `running` timed out or died. Platform
admins read both at `GET /api/admin/jobs`.

Reminders are deterministic (no LLM). The Planner skips students
whose plan inputs are unchanged today, so the reminder job after the
planner job costs no LLM calls. A CR publish, deadline confirmation
or conflict resolution only marks member plans stale and sends
deterministic notifications inline; each plan rebuilds lazily and
synchronously on that student's next dashboard or plan fetch, bounded
by `LAZY_PLAN_REBUILD_TIMEOUT_SECONDS`; a rebuild never continues in
a background thread after the response, because a serverless instance
may freeze once the response is sent, so on timeout the stale plan is
returned and the rebuild finishes in the background or on the next
fetch.

Moderation of chat, DMs, comments and posts starts with a
deterministic prefilter: clean text from an established sender
usually needs no LLM call. Flagged text, links, contact details and
new senders (`MODERATION_NEW_SENDER_DAYS`) go to the LLM on a
separate moderation budget (`MODERATION_RATE_LIMIT_REQUESTS`), never
the student's AI budget. Shared documents always get the LLM check
and fail closed. The prefilter term lists include Urdu-script abuse
and scam terms and spaced-out spellings such as letters separated by
spaces or punctuation, in both scripts.

The trade-off is stated plainly: most clean chat from an established
sender still skips the LLM, because checking every message would
spend the shared moderation budget on ordinary conversation and add
latency to every send. To keep that honest, a small deterministic
sample of clean established chat still gets the LLM check
(`MODERATION_CLEAN_SAMPLE_PERCENT`, default 5). The sample decision
is a hash of sender, context and message, so retries make the same
decision and no per-message state is stored. Sampling is an audit
and a deterrent, not a guarantee: an abusive message that matches
no known term and is not sampled will be delivered, and student
reports plus blocking remain the backstop. Raise the sample rate if
the moderation budget allows it.

Platform AI has a global daily ceiling (`AI_GLOBAL_DAILY_LIMIT`,
default 1000 structured agent turns per UTC day, counted in
Supabase Postgres) on top of the per-user budgets, so a busy campus degrades
with a clear paused message instead of hitting the provider hard
stop. Moderation keeps a reserved share of the ceiling
(`MODERATION_GLOBAL_DAILY_RESERVE`, default one fifth capped at
200), so ordinary AI cannot starve safety checks. Calls served by a
student's own connected key do not count against the ceiling;
fallback to platform keys does. Counting is per agent turn, not per
provider request, and embeddings are not counted, so keep headroom
when setting the limit. Set the limit to 0 to disable the ceiling.

Email has a global daily circuit breaker (`EMAIL_GLOBAL_DAILY_LIMIT`,
default 240 per UTC day) covering OTP codes, deadline reminders and
CR conflict alerts, plus per-recipient OTP caps
(`OTP_RECIPIENT_MAX_PER_HOUR`, `OTP_RECIPIENT_MAX_PER_DAY`). The
breaker is split: reminder mail keeps a reserved tail of the budget
(`EMAIL_REMINDER_RESERVE_DAILY`, default one sixth capped at 40)
that OTP and other mail cannot spend, so a sign-in code flood cannot
starve deadline reminders. A tripped breaker logs an error and
pauses that category of email until the next UTC day; deadline and
conflict markers are released so the next run retries.

Per-recipient OTP caps are softened for a recipient with a recent
successful sign-in (`OTP_TRUSTED_RECIPIENT_DAYS`, default 30, caps
multiplied by `OTP_TRUSTED_RECIPIENT_CAP_MULTIPLIER`, default 3), so
someone who knows a student's email cannot request codes until the
cap trips and lock the owner out. The cost is that a trusted inbox
can receive more unwanted codes before the cap trips, bounded by
the per-IP cap, the resend cooldown, and the global OTP budget.

Sign-in code requests can also require Cloudflare Turnstile. Set
both `TURNSTILE_SECRET_KEY` (server only) and
`TURNSTILE_SITE_KEY` (served to the login page by
`GET /api/auth/config`) to enable it; with neither set, no widget
loads and sign-in is unchanged. With the secret set, verification
fails closed. The deployment Content Security Policy must allow
`https://challenges.cloudflare.com` in `script-src`, `frame-src`
and `connect-src` for the widget to load.

Waitlist status reads never write. A verified student at a campus
that is not live gets their waitlist record on the sign-in path, or
by an explicit `POST /api/waitlist/join`; `GET /api/waitlist/status`
only reports, and a student with no record yet is still reported as
waitlisted so access stays blocked.

## Known limits

- Several admin and safety queries stream a collection and filter in
  Python to avoid composite indexes. That is fine at pilot scale and
  should be revisited with indexes before large campuses.
- Link fetching is synchronous during ingest, bounded by the configured
  timeout. A slow page delays that one ingest, nothing else.
- Quiet-hours push is held and retried by the outbox rather than
  scheduled for the exact quiet-hours end.
