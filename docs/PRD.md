# 01 - Product Requirements Document (PRD)

**Product Name:** `lockedin`  
**Tagline:** *Your degree, locked in.*  
**Author:** Amna  
**Date:** Dec 5, 2026  

---

## 1. Overview & Vision

### Overview
`lockedin` is an AI-powered academic and social platform. It organizes a student's whole degree in one place, tracks every deadline automatically, and connects students across Karachi's tech universities to study together. A team of **35 AI agents** handles tracking, planning, and organizing so students can focus on learning.

### Vision
Every student in Karachi has one place that holds their whole degree and a network of peers to learn with.

---

## 2. Problem Statement

1. **Scattered Material:** Course material is scattered across WhatsApp groups, Google Classroom, Google Drive, LMS portals, and personal phones.
2. **Missed Deadlines:** Deadlines for quizzes, assignments, and presentations are announced in many places, causing students to miss them.
3. **Lost Knowledge:** When a semester ends, its material is lost and cannot be reused for later courses, exams, or job preparation.
4. **Unfair Group Work:** Group projects have no clear owner per task, so work falls on one or two members.
5. **Campus Isolation:** Students rarely connect with peers in other sections or universities who study the same subjects.

---

## 3. Solution Summary

- **Academic Vault:** Every file, lecture, slide, link, and note organized by `University → Degree → Semester → Course → Week`.
- **Smart Tracker:** Deadlines are extracted automatically from announcements and outlines, then turned into a dynamic weekly study plan with reminders.
- **Collaboration:** Each class section shares material, deadlines, notes, past papers, and group work.
- **Social Layer:** Student profiles, connections, a feed, study buddy matching, and cross-university study rooms.
- **AI Agents:** 35 agents work in the background and in event-driven chains; one student action can trigger several agents without the student asking.

---

## 4. Scope for v1.0

v1.0 covers tech and computing students at **13 Karachi universities**:
1. FAST NUCES
2. NED UET
3. Dawood UET
4. Sir Syed UET
5. University of Karachi (UBIT)
6. SZABIST
7. Bahria University
8. DHA Suffa University
9. MAJU
10. Iqra University
11. Hamdard University
12. IBA (Computer Science)
13. PNEC (NUST)

---

## 5. Users, Roles & Personas

### Roles
Every user is a verified student or staff member of a listed university.

| Role | Who | Permissions & Capabilities |
| :--- | :--- | :--- |
| **Student** | Any verified student | Personal vault, tracker, study tools, section spaces, groups, and all social features. |
| **Class Representative (CR)** | A student chosen by the section, approved by the University Admin | Everything a Student can do, plus post official section announcements, confirm deadlines, and pin material. |
| **University Admin** | A society lead or staff member nominated per university | Manage the course catalog, sections, and CR approvals; view anonymous trends for their university. |
| **Platform Admin** | The `lockedin` team | Add universities, review escalated reports, manage agent settings. |

### Personas
- **Ayesha (3rd-semester BSCS, FAST):** Has 6 courses and is in 4 WhatsApp groups. Keeps missing quiz dates. Needs one calendar that fills itself.
- **Hamza (CR of his section, NED):** Forwards the same announcement 3 times a week and answers *"kab hai quiz?"* all day. Needs to post once and have it reach everyone.
- **Sana (Final-year BSAI, Dawood UET):** Preparing for jobs and her FYP. Needs a profile showcasing her projects and peers from other universities to work with.
- **Ali (1st-semester BSSE, SZABIST):** New and doesn't know where to find past papers or good notes. Needs a ready study plan and seniors to ask.

---

## 6. Product Modules & Features

The product has **5 modules** (4 user-facing modules + Trust & Safety working behind all of them):

### Module 1: Academic Vault (Personal)
- **Hierarchy:** `University → Degree → Semester → Course → Week`
- **Multi-format Upload:** PDF, slides, Word files, whiteboard images, lecture audio/video, links, and typed notes.
- **Auto-Filing:** Each upload is automatically filed into the right course and week (with an Undo/move option if the guess is wrong).
- **AI Enrichment:** Every file gets an AI summary, key points, and flashcards.
- **Natural Language Search:** Search across the whole degree in plain language (e.g., *"Dijkstra notes from 3rd semester"*).
- **Archive:** Past semesters remain archived, searchable, and reusable.
- **Granular Visibility:** Per-item visibility: `Private` (default), `Section`, `University`, or `Public`.

### Module 2: Smart Tracker
- **Unified Calendar:** One calendar for quizzes, assignments, presentations, labs, mids, and finals.
- **Automated Extraction:** Deadlines parsed from course outlines, announcements, screenshots, and pasted messages.
- **Dynamic Weekly Study Plan:** Updates automatically when new deadlines arrive.
- **Smart Reminders:** Web push and in-app notifications.
- **Clash Warnings:** Alerts when several deadlines fall within the same few days.
- **Attendance Tracking:** Tracks attendance and warns before dropping below the university's minimum.
- **GPA Tracking & Advisor:** Tracks semester GPA and calculates marks needed to reach a target GPA.
- **End-of-Semester Report:** Summarizes what was covered, grades, and what to revise later.

### Module 3: Collaboration
- **Section Space:** Shared material for one class section, with items pinned by the CR.
- **Shared Deadlines:** One announcement reaches the whole section's calendars; students confirm deadlines to catch wrong dates.
- **Notes Hub:** Shared notes with upvotes so the best notes per topic rise to the top.
- **Past Papers Bank:** Past papers per course with topic tags and topic frequency analysis.
- **Group Assignment Workspace:** Tasks, owners, due dates, files, and progress tracking for each group project.
- **Peer Q&A:** Course-specific questions where AI answers first from shared material, and peers add to or correct the answer.
- **Section Digest:** A daily summary of what happened in the section.

### Module 4: Social Layer
- **Student Profile:** Photo, university, degree, semester, skills, interests, projects, badges, and contribution stats.
- **Connections:** Follow or connect with students from any listed university.
- **Feed:** Posts from connections, courses, and communities (shared notes, resources, questions, achievements, events).
- **Study Buddy Match:** Suggestions of students with the same course, weak topics, or goals.
- **Cross-University Study Rooms:** Topic rooms (e.g., *"DSA prep"*, *"ML basics"*) open to all universities with live chat and quizzes.
- **Communities:** One per university, plus interest communities (AI, Web, Competitive Programming, Cybersecurity).
- **Messaging:** One-to-one and group chat.
- **Events Board:** Hackathons, GDG events, university events, and internships.
- **Reputation:** Points and badges for helpful contributions, with monthly leaderboards per university and across Karachi.

### Module 5: Trust and Safety
- **Pre-Share Content Checks:** Automated moderation before anything is shared beyond the owner.
- **PII Protection:** Personal information (phone numbers, CNIC numbers, addresses, faces) removed or blurred before sharing.
- **Escalation Path:** User reports route to University Admin, then Platform Admin.
- **Agent Activity Log:** Transparent log of every agent action so students can inspect and undo agent decisions.

---

## 7. Complete User Flows (14 Flows)

1. **Flow 1: Sign up and onboarding**
   - Student signs up with university email (e.g., `name@nu.edu.pk`).
   - App validates email domain against university list and sends verification link.
   - University is set from email; student selects degree, current semester, section, and courses (or adds a missing course).
   - Student is added to each course's Section Space and university community.
   - Student optionally uploads course outlines → `Outline Parser` populates the calendar.
   - Student fills short profile (skills, interests, goals, photo) → `Study Buddy Match` suggests 5 peers → Home dashboard opens.

2. **Flow 2: Upload and organize material**
   - Student drops/shares a file, photo, link, or note into the vault.
   - `Organizer` classifies course, week, and title; `Version Keeper` merges duplicates.
   - `Lecture Digest` generates summary, key points, and flashcards.
   - Student sees *"Filed in Data Structures → Week 6"* with an **Undo** button.
   - If shared to section, `Privacy Guard` and `Moderation` check it first.

3. **Flow 3: Announcement to calendar (CR)**
   - CR pastes a WhatsApp announcement or uploads a screenshot in Section Space.
   - `Deadline Tracker` extracts type, course, date, time, and topics.
   - CR reviews and taps **Publish** → `Section Sync` pushes to all section calendars → `Planner` updates plans → `Reminder` schedules alerts.

4. **Flow 4: Announcement to calendar (Student, not CR)**
   - Student posts a deadline they heard about → appears as **Unconfirmed** in the section.
   - Becomes **Confirmed** for all when 3 students confirm or the CR confirms.
   - If two students post conflicting dates, `Section Sync` flags a conflict and asks the CR to decide.

5. **Flow 5: Daily use and weekly plan**
   - Home dashboard displays today's tasks, upcoming deadlines, next class, and section updates.
   - Sunday night: `Planner` builds next week's plan.
   - Every morning: `Reminder` sends the day's plan; `Clash Detector` warns of crowded days.
   - Student ticks off tasks; unfinished tasks roll over to the next day.

6. **Flow 6: Study and quiz**
   - Student opens a course and asks a question or taps *"Quiz me on Week 6"*.
   - `Study Tutor` answers from student's material with source citations.
   - `Quiz Generator` creates 10 questions and grades answers.
   - `Weak Topic Finder` saves weak topics → `Planner` schedules revision.

7. **Flow 7: Exam preparation**
   - Triggered automatically 14 days before an exam (`Exam Prep`).
   - `Past Paper Analyst` highlights most-repeated topics.
   - `Exam Prep` builds a day-by-day revision plan, sends daily short quizzes, adapts based on scores, and delivers a one-page key-points summary the night before.

8. **Flow 8: Group assignment**
   - Member creates a group from Section Space, invites members, and uploads assignment brief.
   - `Group Project Manager` splits brief into tasks and suggests owners based on skills; group accepts or edits.
   - Tasks appear in each member's personal plan.
   - Agent nudges inactive members and flags deadline risks; files/final work stay in group space and copy to each member's vault after submission.

9. **Flow 9: Peer Q&A**
   - Student asks a course question → `Study Tutor` answers from shared material with sources.
   - If the answer is weak, `Doubt Resolver` routes the question to strong peers.
   - Peers answer, others upvote, asker marks best answer → `Notes Ranker` adds good answers to the topic's *"best notes"* pack.

10. **Flow 10: Share notes and past papers**
    - Student shares notes/past paper to Section, University, or Public.
    - `Privacy Guard`, `Academic Integrity`, and `Moderation` check it.
    - Item appears in Notes Hub / Past Papers Bank and followers' feeds; student earns reputation points on saves/upvotes.

11. **Flow 11: Connect and study together**
    - Student views `Study Buddy Match` suggestions or searches by course, skill, or university.
    - Sends connection request → accepted → chat or join/create a topic study room.
    - `Study Room Host` runs the session (agenda, quiz questions, end-of-session summary saved to each member's vault).

12. **Flow 12: Feed and communities**
    - Student posts a resource, question, achievement, or event → `Moderation` checks it.
    - `Feed Curator` surfaces it to relevant connections and community members for likes, comments, saves, and shares.

13. **Flow 13: End of semester**
    - After last exam, `Semester Wrap-up` archives the semester and generates a semester report (courses, grades, GPA, topics covered, weak areas).
    - Student advances to the next semester and picks new courses; `Profile Builder` suggests portfolio updates from semester projects.

14. **Flow 14: A new university joins**
    - Platform Admin adds university (name, email domains, departments).
    - University Admin uploads course catalog and sections.
    - Students from that university can sign up immediately with **no code change**.

---

## 8. Success Metrics, Risks & Out of Scope

### Success Metrics
| Metric | What it shows |
| :--- | :--- |
| Weekly active students per university | Students use `lockedin` as their primary academic tool |
| Share of deadlines added by agents vs. manually | The tracker saves real effort |
| Missed-deadline reports from students | Fewer missed deadlines over a semester |
| Files filed correctly by Organizer without manual move | The vault organizes itself |
| Quizzes taken per student per week | Students study inside the app |
| Shared notes and past papers per section | The collaboration loop is working |
| Cross-university connections and study room sessions | The social layer connects campuses |
| Undo rate on agent actions | Agents make few wrong decisions |

### Risks & Mitigations
| Risk | Response |
| :--- | :--- |
| Agent extracts a wrong deadline | CR confirmation, student confirmations (3-person rule), conflict flags, and Undo |
| Copyrighted or graded material is shared | `Academic Integrity` agent, visibility controls, and reporting |
| Personal data leaks in shared files | `Privacy Guard` agent and `Private` as default visibility |
| Low adoption in a section | CRs as champions: one post reaches the whole section |
| AI cost grows with users | Fast Gemini model for simple tasks, one summary per shared file, per-user limits |
| University uses an unlisted email domain | University Admin can add domains; manual review fallback |

### Out of Scope for v1.0
- Native Android and iOS apps (v1.0 is a mobile-friendly web app / PWA).
- Direct links to each university's LMS or portal, other than Google Classroom.
- Grade submission or any official university record.
- Universities outside Karachi and non-tech degrees.
- Paid plans.
