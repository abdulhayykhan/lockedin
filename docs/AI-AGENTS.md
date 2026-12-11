# 04 - AI Agents and Orchestration (35 Agents)

`lockedin` defines **35 AI agents** built with **Google ADK** and **Gemini**. One **Orchestrator** coordinates events and dispatches specialized agents, and every run is recorded in the student-visible activity log.

All **14 MVP agents** are implemented, tested, and live in production. The remaining 21 are specified as roadmap.

---

## 1. Complete Agent Inventory (35 Agents)

> **Status column:** `Yes (Implemented)` means the agent is live today. `No (v1.0)` means it is part of the roadmap and not yet live.

### Core
| # | Agent | Starts When | What It Does | Live |
| :---: | :--- | :--- | :--- | :---: |
| 1 | **Orchestrator** | Any event in the app | Decides which agents act, in what order, and records every run in the activity log | **Yes (Implemented)** |

### Group 1: Academic Vault Agents
| # | Agent | Starts When | What It Does | Live |
| :---: | :--- | :--- | :--- | :---: |
| 2 | **Organizer** | A file, link, or note is added | Reads it, decides course and week, assigns title/tags/category, and files it | **Yes (Implemented)** |
| 3 | **Version Keeper** | An upload looks like an existing item | Merges duplicates and keeps newer versions of the same lecture together | No (v1.0) |
| 4 | **Lecture Digest** | A lecture file, recording, or slide deck is filed | Writes summary, key points, and flashcards | **Yes (Implemented)** |
| 5 | **Link Curator** | A link is added | Reads page/video details, summarizes it, and tags it as video/article/tool | No (v1.0) |
| 6 | **Outline Parser** | A course outline is uploaded | Extracts weekly topics, grading weights, assessment dates, and instructor details | **Yes (Implemented)** |
| 7 | **Vault Search** | The student searches in plain language | Finds the right files and passages across all semesters | No (v1.0) |

### Group 2: Tracker and Planning Agents
| # | Agent | Starts When | What It Does | Live |
| :---: | :--- | :--- | :--- | :---: |
| 8 | **Deadline Tracker** | Announcement, screenshot, or file is shared | Extracts deadlines, type, course, dueAt, and topics | **Yes (Implemented)** |
| 9 | **Planner** | Deadline changes or scheduled job runs | Builds a 7-day study plan from deadlines, workload, and weak topics | **Yes (Implemented)** |
| 10 | **Reminder** | Plan rebuilt or scheduled reminder job runs | Generates prioritized in-app reminders based on urgency and workload | **Yes (Implemented)** |
| 11 | **Clash Detector** | New deadlines arrive | Warns about crowded days and tells the student which task to start early | No (v1.0) |
| 12 | **Attendance Watch** | The student marks attendance | Warns before attendance falls below the university's minimum | No (v1.0) |
| 13 | **GPA Advisor** | Student sets a target GPA or adds marks | Shows marks needed in each course and where to focus | No (v1.0) |
| 14 | **Semester Wrap-up** | Semester end date passes | Archives the semester and writes a semester report | No (v1.0) |

### Group 3: Study Agents
| # | Agent | Starts When | What It Does | Live |
| :---: | :--- | :--- | :--- | :---: |
| 15 | **Study Tutor** | The student asks a question | Answers from student's own & shared section material with cited sources | **Yes (Implemented)** |
| 16 | **Quiz Generator** | Student requests a quiz (or Exam Prep) | Generates MCQs from chosen notes/weeks and scores attempts | **Yes (Implemented)** |
| 17 | **Exam Prep** | Target exam date is set (up to 14 days) | Builds day-by-day revision schedule and daily prep quiz | **Yes (Implemented)** |
| 18 | **Weak Topic Finder** | Quiz results are saved | Finds weak topics and passes them to Planner, Study Tutor, and Buddy Match | No (v1.0) |
| 19 | **Past Paper Analyst** | Past papers uploaded for a course | Finds repeating topics across years and marks high-priority topics | No (v1.0) |

### Group 4: Collaboration Agents
| # | Agent | Starts When | What It Does | Live |
| :---: | :--- | :--- | :--- | :---: |
| 20 | **Section Sync** | Deadline published or proposed in a section | Distributes to section members, tracks 3-person confirmation, flags conflicts | **Yes (Implemented)** |
| 21 | **Group Project Manager** | Group assignment brief is added | Splits brief into skill-matched tasks, flags deadline risk, nudges inactive members | **Yes (Implemented)** |
| 22 | **Section Digest** | Every evening | Summarizes new material, deadlines, and questions in the section | No (v1.0) |
| 23 | **Doubt Resolver** | Question unanswered by material | Routes question to peers strong in that topic | No (v1.0) |
| 24 | **Notes Ranker** | Shared notes receive views/votes/comments | Scores notes and builds a "best notes" pack per topic | No (v1.0) |

### Group 5: Social Agents
| # | Agent | Starts When | What It Does | Live |
| :---: | :--- | :--- | :--- | :---: |
| 25 | **Profile Builder** | Student finishes project/badge/share | Suggests profile & portfolio updates | No (v1.0) |
| 26 | **Study Buddy Match** | Profile completed, weak topics change, or user opens People | Suggests compatible peers across Karachi universities by courses, weak topics, skills, goals | **Yes (Implemented)** |
| 27 | **Feed Curator** | Student opens the feed | Orders posts by relevance to courses & interests | No (v1.0) |
| 28 | **Study Room Host** | Study room session starts | Runs agenda, quiz prompts, and session summary | No (v1.0) |
| 29 | **Community Agent** | Topic activity rises | Spots trending topics and suggests rooms/communities | No (v1.0) |
| 30 | **Opportunity Scout** | Every day | Matches hackathons, events, and internships to profiles | No (v1.0) |

### Group 6: Trust and Safety Agents
| # | Agent | Starts When | What It Does | Live |
| :---: | :--- | :--- | :--- | :---: |
| 31 | **Moderation** | Anything shared beyond Private | Fail-closed safety check (allow, block, or escalate for review) across posts, comments, notes, rooms, messages, profile text, and vault shares | **Yes (Implemented)** |
| 32 | **Privacy Guard** | File or post is shared | Detects & removes/blurs phone numbers, CNICs, addresses, faces | No (v1.0) |
| 33 | **Academic Integrity** | Material shared in section | Holds solutions to graded work until deadline passes | No (v1.0) |

### Group 7: Integration and Insight Agents
| # | Agent | Starts When | What It Does | Live |
| :---: | :--- | :--- | :--- | :---: |
| 34 | **Inbox Agent** | Google Classroom or Gmail connected | Pulls announcements and materials into Organizer & Deadline Tracker | No (v1.0) |
| 35 | **Campus Insights** | Weekly for University Admins | Anonymous campus trends on hard topics and crowded deadline weeks | No (v1.0) |

---

## 2. Reversible Actions and Undo

- **Vault refiling:** When the Organizer files an item into a different course or week than the student suggested, Undo restores the previous course and week.
- **Vault sharing:** When a vault item is shared or unshared, Undo restores the previous sharing level.

---

## 3. Key Agent Chains

1. **Announcement to plan (Implemented):**  
   `CR posts announcement` → `Deadline Tracker` → `Section Sync` → `Planner` → `Reminder`
2. **Upload to study (Implemented):**  
   `Student uploads slides/note` → `Organizer` → `Lecture Digest` → `Moderation` (when shared) → `Quiz Generator`
3. **Outline to semester (Implemented for outline parsing; automatic deadline creation on the roadmap):**  
   `Student uploads course outline` → `Outline Parser` → `Deadline Tracker` → `Planner`
4. **Exam approach (Implemented in Study Studio):**  
   `Exam Prep` → (`Past Paper Analyst` (roadmap)) → `Quiz Generator` → weak topics → `Planner`
5. **Weak topic to people (Implemented via weak topics + `Study Buddy Match`):**  
   `Quiz attempt weak topics` → `Study Buddy Match` → `Study Rooms`
6. **Group brief to delivery (Implemented):**  
   `Group uploads/pastes brief` → `Group Project Manager` → Member notifications & tasks
7. **Unanswered question (v1.0 Roadmap):**  
   `Student asks question` → `Study Tutor` → `Doubt Resolver` → `Peer answers` → `Notes Ranker`
