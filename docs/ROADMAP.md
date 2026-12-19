# lockedin Roadmap

Where lockedin is, what happens next, and in what order. Pilot first, then scale campus by campus. No dates are promised; sequence and honesty matter more than a calendar.

## Document control

| Field | Detail |
| :--- | :--- |
| Document | `docs/ROADMAP.md`, lockedin product roadmap |
| Version | 1.0 |
| Status | Living document |
| Owner | [Abdul Hayy Khan](https://abdulhayykhan.dev) |
| Applies to | lockedin webapp, DUET phase-1 pilot and scaling plan |
| Last updated | 2026-12-19 |

## Table of contents

1. [Where lockedin stands](#1-where-lockedin-stands)
2. [Now, next, later](#2-now-next-later)
3. [Phase 1: DUET pilot](#3-phase-1-duet-pilot)
4. [Phase 2: Harden](#4-phase-2-harden)
5. [Phase 3: Next campuses](#5-phase-3-next-campuses)
6. [Phase 4: The remaining agents](#6-phase-4-the-remaining-agents)
7. [Phase 5: Business and upgrade path](#7-phase-5-business-and-upgrade-path)
8. [Principles](#8-principles)
9. [Related documents](#9-related-documents)
10. [Change log](#10-change-log)

## 1. Where lockedin stands

| Fact | Status |
| :--- | :--- |
| Live in production | Yes, share link [lockedin-khi.web.app](https://lockedin-khi.web.app), primary [lockedin-khi.vercel.app](https://lockedin-khi.vercel.app) |
| Phase-1 pilot | DUET, Karachi, live catalog of 104 selectable DUET sections and 29 BSAI courses for semesters 1 to 5 |
| Universities configuration-ready | 13 Karachi universities |
| Real users | 3 real DUET students; production data is real only, all demo and testing data removed |
| AI agents | 15 live of a 36-agent design |
| Backend tests | passing, run in continuous integration |
| Stack | Vercel Hobby (Mumbai, bom1), Firebase Spark (asia-south1), Supabase Storage for uploads, Brevo sign-in codes, Gemini with Groq fallback, no credit card anywhere |
| License posture | Proprietary, all rights reserved; startup scaling under consideration |

## 2. Now, next, later

| Horizon | Focus | Status |
| :--- | :--- | :--- |
| Now | DUET pilot, section by section, real notes and deadlines | In progress |
| Next | Harden reliability, safety operations, and legal readiness | Planned |
| Next | Open config-ready campuses one at a time | Planned |
| Later | The remaining 21 roadmap agents, in functional groups | Planned |
| Later | Paid infrastructure and business setup when revenue starts | Planned |

## 3. Phase 1: DUET pilot

Goal: prove that one real section keeps coming back, before scaling anywhere else.

| Work | Status | Why |
| :--- | :--- | :--- |
| Spread section by section in BSAI and BSCS | In progress | A full section makes deadlines, notes, and sync valuable; an empty one does not retain anyone |
| Seed real section material with CRs | In progress | The vault is only useful when real notes, slides, and past papers are inside |
| Measure quota use | In progress | Sign-in codes (300 emails per day), database reads, storage, and AI quotas decide how far free tiers stretch |
| Collect friction from the first students | In progress | Onboarding, code delivery to university inboxes, and upload flow decide first impressions |
| Keep production data real only | Live | No demo accounts or seeded content; trust starts with honest data |

Exit signal: a section that relies on lockedin for deadlines and material without being reminded, and quota headroom understood from real numbers.

## 4. Phase 2: Harden

Goal: make the pilot safe to grow. These are the known production gaps, tracked in [ARCHITECTURE.md](ARCHITECTURE.md).

| Work | Status | Why |
| :--- | :--- | :--- |
| Monitoring, alerting, and error tracking | Planned | Today a failure is found by a student, not by the system |
| Automated backups and restore drill | Planned | Student material must survive accidents |
| Admin and moderation queue | Planned | Held content and reports need a real review surface |
| Push notifications | Planned | Deadline reminders only work if they reach students in time |
| Queued vault ingest | Planned | Large uploads should not block on synchronous AI processing |
| Pagination and read efficiency | Planned | Social and people reads must stay inside database quotas as usage grows |
| Data export, self-service | Shipped | Students can download their data as JSON from Profile |
| Account deletion | Manual request | Not self-service in the app by product decision; requests go through the Privacy policy contact and are handled manually during the pilot |
| Legal review of [PRIVACY.md](PRIVACY.md) and [TERMS.md](TERMS.md) | Planned | Pilot drafts must become counsel-reviewed before scale or charging |

## 5. Phase 3: Next campuses

Goal: repeat the DUET playbook, one university at a time.

| Work | Status | Why |
| :--- | :--- | :--- |
| Open config-ready universities one at a time | Planned | Each campus needs its own course and section catalog, CRs, and seed material |
| Per-campus launch checklist | Planned | Catalog, CR onboarding, first section, quota watch, support contact |
| Cross-university social growth | Planned | Study buddy matching and rooms get better with every campus added |
| University partnerships | Planned | A department or university endorsement turns a pilot into infrastructure |

Thirteen universities are already configuration-ready with verified email domains. Opening one is a catalog and community task, not a code task.

## 6. Phase 4: The remaining agents

Fifteen agents are live. The remaining 21 are specified in [AI-AGENTS.md](AI-AGENTS.md) and ship in functional groups, ordered by student value, not by novelty.

| Group | Direction | Status |
| :--- | :--- | :--- |
| Academic Vault | Deeper organization, versioning, richer material types | Planned |
| Tracker and planning | Smarter planning, clash and workload awareness | Planned |
| Study | Weak-topic depth, past-paper intelligence, revision analytics | Planned |
| Collaboration | Stronger group coordination and accountability | Planned |
| Social | Better matching, feed quality, community health | Planned |
| Trust and safety | Privacy and integrity depth beyond fail-closed moderation | Planned |
| Integration and insight | Campus services and personal analytics | Planned |

Every new agent ships under the same guardrails as the live fourteen: schema-validated output, permission-scoped data, Activity log, Undo where reversible, and rate limits.

## 7. Phase 5: Business and upgrade path

lockedin runs with no credit card today, and free quotas pause features instead of producing bills. That is the right failure mode for a pilot. When revenue starts, upgrades happen deliberately, in this order of need.

| Trigger | Upgrade |
| :--- | :--- |
| Commercial use or team growth | Vercel Pro, since Hobby terms are for personal use |
| Quota pressure from real usage | Firebase Blaze with budget alerts, higher email and AI quotas |
| Brand trust | Custom domain for the app and email |
| Startup formalization | Registered entity, trademark for the lockedin name, counsel-reviewed terms and privacy |
| Code protection at traction | Consider moving the repository private; the proprietary license already reserves all rights |

No funding, revenue, or user targets are claimed here. The pilot earns the right to those conversations by retaining real sections first.

## 8. Principles

| Principle | Meaning |
| :--- | :--- |
| Pilot first | One section retained beats thirteen campuses opened empty |
| Real data only | No demo accounts, no inflated numbers, in product or in documents |
| Honest limits | Free-tier ceilings and known gaps are stated plainly, with the upgrade path named |
| Safety before sharing | Fail-closed moderation and tenant isolation are never traded for growth |
| Students own their content | Sharing levels and Undo keep control with the student |

## 9. Related documents

| Document | What is inside |
| :--- | :--- |
| [PRD.md](PRD.md) | Product definition, pilot strategy, metrics, and scope |
| [AI-AGENTS.md](AI-AGENTS.md) | All 36 specified agents, the 15 live, chains, and guardrails |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Decisions and the known limitations register |
| [CHANGELOG.md](CHANGELOG.md) | What has shipped, by date |
| [PRIVACY.md](PRIVACY.md) | Privacy policy, including hardening commitments |

## 10. Change log

| Version | Date | Change |
| :--- | :--- | :--- |
| 1.0 | 2026-12-11 | Initial pilot-first roadmap |
