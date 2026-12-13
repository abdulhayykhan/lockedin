# lockedin Security Policy

How to report a security vulnerability in lockedin, what is in scope, and the security measures the pilot runs with.

## Document control

| Field | Detail |
| :--- | :--- |
| Document | `docs/SECURITY.md`, lockedin security policy |
| Version | 1.0 |
| Status | Living document |
| Owner | [Abdul Hayy Khan](https://abdulhayykhan.dev) |
| Applies to | lockedin webapp and backend, DUET phase-1 pilot |
| Last updated | 2026-12-11 |

## Table of contents

1. [Supported versions](#1-supported-versions)
2. [Reporting a vulnerability](#2-reporting-a-vulnerability)
3. [Scope](#3-scope)
4. [Safe harbor](#4-safe-harbor)
5. [Security measures](#5-security-measures)
6. [Disclosure process](#6-disclosure-process)
7. [Related documents](#7-related-documents)
8. [Change log](#8-change-log)

## 1. Supported versions

| Version | Supported |
| :--- | :--- |
| Live production pilot at [lockedin-khi.vercel.app](https://lockedin-khi.vercel.app) | Yes |
| Share link at [lockedin-khi.web.app](https://lockedin-khi.web.app) | Yes, redirects to production |
| Older deployments, forks, and local copies | No |

lockedin ships continuously from the main branch. Security fixes go to production directly; there are no long-lived release branches to patch.

## 2. Reporting a vulnerability

Please report security issues privately. Do not open a public issue, post, or message describing a vulnerability before it is fixed.

| Step | Detail |
| :--- | :--- |
| Contact | The owner, [Abdul Hayy Khan](https://abdulhayykhan.dev), through GitHub at [github.com/abdulhayykhan](https://github.com/abdulhayykhan), marked clearly as a lockedin security report |
| Include | What you found, where, the impact you believe it has, and the smallest steps needed to reproduce it with your own account |
| Avoid | Accessing, changing, or downloading other students' data; if you reach another student's data by accident, stop, note what happened, and report it |
| Response | This is a student-run pilot, so response is best effort. Expect an acknowledgement as soon as practical, and a fix prioritized by severity. There is no bug bounty program |

Reports that help most: tenant isolation breaks between universities, sharing-level leaks (Private or Section material visible beyond its audience), authentication or one-time code bypasses, moderation bypasses, and ways to write data the backend should reject.

## 3. Scope

| In scope | Out of scope |
| :--- | :--- |
| The production webapp and its backend | Third-party providers themselves (Firebase, Vercel, Brevo, Google, Groq); report those to the provider |
| Authentication and one-time code flow | Social engineering of students or the owner |
| Tenant isolation and sharing levels | Denial of service and load testing against production |
| Moderation and rate limits | Spam, content reports, and account disputes; use the contact in [TERMS.md](TERMS.md) |
| The public repository, for exposed secrets or unsafe configuration | Vulnerabilities in forks or modified copies |

## 4. Safe harbor

Good-faith security research that follows this policy is welcome. If a researcher reports privately, uses only their own account and data, avoids harming the service or other students, and gives reasonable time for a fix before any disclosure, the owner will treat the research as authorized and will not pursue action over it.

This safe harbor does not cover accessing other students' private material, disrupting the pilot for real students, or extortion. When in doubt, ask first through the reporting contact.

## 5. Security measures

| Measure | Detail |
| :--- | :--- |
| Verified identity | University email plus one-time code; codes stored hashed, single-use, short-lived, with attempt and resend limits |
| Tenant isolation | Every record carries its university identity; sections, vault items, and communities never leak across campuses |
| No direct client writes | The browser cannot write application data; every change passes through the backend with authentication, role, and membership checks |
| File storage | Uploads go to a private Supabase Storage bucket through short-lived signed URLs issued only after backend auth and tenant checks, capped at 30 MB, restricted by file type, and cannot overwrite existing files. Downloads use signed URLs issued only to viewers the sharing level allows |
| Fail-closed moderation | Shared content is checked before it appears; if the check cannot run, sharing stops |
| Abuse limits | Per-student AI rate limits (30 requests per 10 minutes) and an explicit CORS allowlist with no wildcard |
| Traceability | Every agent action is logged in the Activity log, and reversible actions can be undone |
| Supply chain | Backend dependencies pinned to tested versions and installed in CI and Docker only from hashed lockfiles with hash verification and binary-only wheels; the Vercel CLI is installed in CI from a locked npm package, never fetched on demand; the backend test suite and a dependency audit run in continuous integration on every change |
| Secrets | Credentials live in provider environment configuration, never in the repository |

Known pilot limitations are tracked honestly in [ARCHITECTURE.md](ARCHITECTURE.md), including no monitoring or alerting yet, no automated backups, and in-memory rate limiting. Reports that find a practical exploit of a known limitation are still welcome.

## 6. Disclosure process

| Stage | What happens |
| :--- | :--- |
| Report | Researcher reports privately with reproduction steps |
| Triage | Owner confirms the issue and assesses severity and affected data |
| Fix | Fix is developed, tested, and deployed to production |
| Verify | Researcher is invited to confirm the fix |
| Credit | With the researcher's permission, credit is noted in [CHANGELOG.md](CHANGELOG.md) |

Please allow reasonable time between report and any public disclosure, matched to severity. If student data was exposed, affected students will be informed honestly about what happened.

## 7. Related documents

| Document | What is inside |
| :--- | :--- |
| [PRIVACY.md](PRIVACY.md) | Privacy policy, including security summary |
| [TERMS.md](TERMS.md) | Terms of service, including platform abuse rules |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Security model, decisions, and known limitations |
| [CHANGELOG.md](CHANGELOG.md) | Release history and security fix credit |

## 8. Change log

| Version | Date | Change |
| :--- | :--- | :--- |
| 1.0 | 2026-12-11 | Initial security policy for the DUET phase-1 pilot |
