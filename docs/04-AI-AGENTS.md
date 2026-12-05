# 04 — AI Agents & Orchestration (35 Agents)

`lockedin` runs **35 AI agents** built with **Google ADK** (`LlmAgent`, `SequentialAgent`, `ParallelAgent`) and **Gemini**. One **Orchestrator** receives every event (an upload, a message, a date trigger, or a user click) and dispatches it to the right agents. Agents can invoke each other in chains without the student asking.

Every agent run records an entry in `agentRuns` (agent, trigger, input summary, output summary, status, timestamp, undo data).

---

## 1. Complete Agent Inventory (35 Agents)

> **MVP Column:** Indicates whether the agent is built in the **Hackathon MVP (Phases 0–8)** (`Yes`) or the **Full v1.0 Roadmap (Phases A–I)** (`No`).

### Core
| # | Agent | Starts When | What It Does | MVP |
| :---: | :--- | :--- | :--- | :---: |
| 1 | **Orchestrator** | Any event in the app | Decides which agents should act, in what order, and records every run in the activity log | **Yes** |

### Group 1: Academic Vault Agents
| # | Agent | Starts When | What It Does | MVP |
| :---: | :--- | :--- | :--- | :---: |
| 2 | **Organizer** | A file, link, or note is added | Reads it, decides the course and week, gives it a title and tags, and files it | **Yes** |
| 3 | **Version Keeper** | An upload looks like an existing item | Merges duplicates and keeps newer versions of the same lecture together | No |
| 4 | **Lecture Digest** | A lecture file, recording, or slide deck is filed | Writes a summary, key points, and flashcards | **Yes** |
| 5 | **Link Curator** | A link is added | Reads the page or video details, summarizes it, and tags it as a video, article, or tool | No |
| 6 | **Outline Parser** | A course outline is uploaded | Pulls out weekly topics, grading weights, assessment dates, and the teacher's details | **Yes** |
| 7 | **Vault Search** | The student searches in plain language | Finds the right files and passages across all semesters | No |

### Group 2: Tracker and Planning Agents
| # | Agent | Starts When | What It Does | MVP |
| :---: | :--- | :--- | :--- | :---: |
| 8 | **Deadline Tracker** | An announcement, screenshot, or message is shared | Finds deadlines, their type, course, and time, and adds them to the calendar | **Yes** |
| 9 | **Planner** | A deadline changes, and every Sunday night | Builds the weekly study plan from deadlines, workload, and weak topics | **Yes** |
| 10 | **Reminder** | Each morning, and before each deadline | Sends reminders at the right time, based on how close and how big the task is | **Yes** |
| 11 | **Clash Detector** | New deadlines arrive | Warns about crowded days and tells the student which task to start early | No |
| 12 | **Attendance Watch** | The student marks attendance | Warns before attendance falls below the university's minimum | No |
| 13 | **GPA Advisor** | The student sets a target GPA or adds marks | Shows the marks needed in each course and where to focus | No |
| 14 | **Semester Wrap-up** | The semester end date passes | Archives the semester and writes a semester report | No |

### Group 3: Study Agents
| # | Agent | Starts When | What It Does | MVP |
| :---: | :--- | :--- | :--- | :---: |
| 15 | **Study Tutor** | The student asks a question | Answers from the student's own and shared material, and shows the sources | **Yes** |
| 16 | **Quiz Generator** | The student asks for a quiz, or the Planner schedules one | Makes quizzes from chosen notes, weeks, or past papers, and marks them | **Yes** |
| 17 | **Exam Prep** | An exam is 14 days away | Builds a revision plan, sends a daily quiz, and changes the plan based on scores | **Yes** |
| 18 | **Weak Topic Finder** | Quiz results are saved | Finds weak topics and passes them to the Planner, Study Tutor, and Study Buddy Match | No |
| 19 | **Past Paper Analyst** | Past papers are uploaded for a course | Finds topics that repeat across years and marks them as high priority | No |

### Group 4: Collaboration Agents
| # | Agent | Starts When | What It Does | MVP |
| :---: | :--- | :--- | :--- | :---: |
| 20 | **Section Sync** | A deadline is posted in a section | Sends it to every section member, collects confirmations, and fixes conflicts between two different reports | **Yes** |
| 21 | **Group Project Manager** | A group assignment brief is added | Breaks it into tasks, assigns tasks by skills, nudges inactive members, and flags risk to the deadline | **Yes** |
| 22 | **Section Digest** | Every evening | Writes a short summary of new material, deadlines, and questions in the section | No |
| 23 | **Doubt Resolver** | A question is not answered by the material | Finds peers who are strong in that topic and sends them the question | No |
| 24 | **Notes Ranker** | Shared notes receive views, votes, or comments | Scores notes for quality and coverage, and builds a "best notes" pack per topic | No |

### Group 5: Social Agents
| # | Agent | Starts When | What It Does | MVP |
| :---: | :--- | :--- | :--- | :---: |
| 25 | **Profile Builder** | The student finishes a project, earns a badge, or shares work | Suggests updates to the profile and portfolio | No |
| 26 | **Study Buddy Match** | A profile is completed, weak topics change, or the student asks | Suggests students with the same course, weak topics, or goals, from any university | **Yes** |
| 27 | **Feed Curator** | The student opens the feed | Orders posts by usefulness to this student's courses and interests | No |
| 28 | **Study Room Host** | A study room session starts | Runs the session: sets the agenda, asks quiz questions, summarizes the talk, and sets the next session | No |
| 29 | **Community Agent** | Topic activity rises across the platform | Spots trending topics and suggests new rooms or communities | No |
| 30 | **Opportunity Scout** | Every day | Matches hackathons, events, and internships to each profile | No |

### Group 6: Trust and Safety Agents
| # | Agent | Starts When | What It Does | MVP |
| :---: | :--- | :--- | :--- | :---: |
| 31 | **Moderation** | Anything is posted beyond Private | Blocks spam, abuse, and off-topic content, and sends unclear cases to people | **Yes** |
| 32 | **Privacy Guard** | A file or post is shared | Finds phone numbers, CNIC numbers, addresses, and faces, and removes or blurs them | No |
| 33 | **Academic Integrity** | Material is shared in a section | Holds solutions to graded work until the deadline has passed | No |

### Group 7: Integration and Insight Agents
| # | Agent | Starts When | What It Does | MVP |
| :---: | :--- | :--- | :--- | :---: |
| 34 | **Inbox Agent** | The student connects Google Classroom or Gmail | Pulls in announcements and material, then passes them to the Organizer and Deadline Tracker | No |
| 35 | **Campus Insights** | Every week, for University Admins | Shows anonymous trends: topics students struggle with, and crowded deadline weeks | No |

**MVP Count:** 14 agents marked `Yes` (#1, #2, #4, #6, #8, #9, #10, #15, #16, #17, #20, #21, #26, #31).

---

## 2. Key Agent Chains

These chains illustrate how agents collaborate automatically on a single event:

1. **Announcement to plan:**  
   `CR posts announcement` → `Deadline Tracker` → `Section Sync` → `Planner` → `Reminder`  
   *Outcome:* Every student in the section receives the deadline, an updated study plan, and scheduled reminders.

2. **Upload to study:**  
   `Student uploads lecture slides` → `Organizer` → `Lecture Digest` → `Moderation` (if shared) → `Quiz Generator`  
   *Outcome:* Slides are filed, summarized, turned into flashcards, and ready for a quiz.

3. **Outline to semester:**  
   `Student uploads course outline` → `Outline Parser` → `Deadline Tracker` → `Planner`  
   *Outcome:* The entire semester's plan for that course is populated.

4. **Exam approach:**  
   `Exam is 14 days away` → `Exam Prep` → `Past Paper Analyst` → `Quiz Generator` → `Weak Topic Finder` → `Planner`  
   *Outcome:* Daily revision plan adjusts dynamically based on quiz scores.

5. **Weak topic to people:**  
   `Weak Topic Finder` → `Study Buddy Match` → `Study Room Host`  
   *Outcome:* Student is matched with peers and a study room focused on that weak topic.

6. **Group brief to delivery:**  
   `Group uploads brief` → `Group Project Manager` → `Planner` (for each member) → `Reminder`  
   *Outcome:* Every member sees their assigned tasks in their personal plan with nudges.

7. **Unanswered question:**  
   `Student asks question` → `Study Tutor` → `Doubt Resolver` → `Peer answers` → `Notes Ranker`  
   *Outcome:* High-quality peer answers are promoted to the topic's "best notes" pack.
