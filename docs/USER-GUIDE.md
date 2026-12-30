# 🔒 lockedin User Guide

**Your whole semester, locked in.**

lockedin keeps your notes, deadlines, section, and study help in one place, so you spend your time studying instead of hunting through WhatsApp groups. This guide is for students. No technical knowledge needed.

| | |
| :--- | :--- |
| 🌐 **Open lockedin** | https://lockedin-khi.web.app |
| 🏫 **Phase-1 pilot** | Dawood University of Engineering and Technology (DUET), Karachi |
| 🎓 **Who can join** | Students with a verified university email from 13 Karachi universities |

| Guide version | Last updated | Applies to |
| :--- | :--- | :--- |
| 1.3 | 2026-12-13 | DUET phase-1 pilot, and config-ready Karachi universities as their pilots start |

## 📑 Contents

- [Getting started](#-getting-started)
- [Home](#-home)
- [Academic Vault](#-academic-vault)
- [Calendar, deadlines, and your plan](#-calendar-deadlines-and-your-plan)
- [Study Studio](#-study-studio)
- [Section Space](#-section-space)
- [Groups](#-groups)
- [People, Feed, and Rooms](#-people-feed-and-rooms)
- [Profile and privacy](#-profile-and-privacy)
- [Activity and Undo](#-activity-and-undo)
- [Safety](#-safety)
- [Limits, honestly](#-limits-honestly)
- [FAQ and troubleshooting](#-faq-and-troubleshooting)
- [More help](#-more-help)
- [Change log](#-change-log)

---

## 🚀 Getting started

### 1. Sign in with your university email

1. Open lockedin and choose **Sign in**.
2. Enter your **university email** (for example, your `@students.duet.edu.pk` address). Personal emails like Gmail will not work, because lockedin is only for verified students.
3. A one-time code is sent to that inbox. Enter the code to sign in.
4. You may optionally set a password (at least 8 characters) so future sign-ins are quicker. **Sign in with password** is available on the sign-in screen.
5. If your university is not live on lockedin yet, verifying your email joins its waitlist. You will see only the waitlist page, and we will email you when your university opens. Signing in again shows that you have already joined.

> 💡 **Code not arriving?** Check your Junk or Spam folder first, search for **lockedin**, and mark the email as **Not junk**, and give the university inbox a minute, university mail servers can be slow. Then use **Resend code**. Codes expire quickly and can only be used once, so always enter the newest code.

### 2. Set up your profile

On **Set up your profile**, tell lockedin:

- **Full name**
- **Degree** and **Semester**
- **Section** (for example, BSAI-5A). Dawood UET students select from the listed sections for their degree and semester; there is no manual section entry.
- **Courses** you are taking this semester. If a course is missing from the list, use **Add course** with its code and title.
- **Skills**, **Interests**, and **Goals this semester** (optional, but they help match you with study buddies)
- **Connect your AI assistant** (optional, at the end of setup). You can connect your own Gemini, Groq, OpenAI, or OpenRouter API key, or choose **Skip for now**. Skipping is fine and everything still works on lockedin platform AI. You can connect, replace, or delete a key later in **Profile**.

Then choose **Finish setup**. You land in your section space and campus community automatically.

> ⚠️ Pick your real section and courses. Your deadlines, shared notes, and study answers are all based on them.

---

## 🏠 Home

Your dashboard shows what needs attention first: **Coming up** deadlines, **Reminders**, your study plan, and quick actions like **Add a deadline** and **Ask the tutor**.

---

## 📚 Academic Vault

The Vault is your personal library. Everything you add is filed for you.

### Add material

- **Drop files here or choose files** to upload PDFs, slides, and documents (up to **30 MB** each).
- **Add link** for a useful web page or video.
- **Note** to type or paste your own notes.

Before adding, choose who can see new items: **Private** (only you), **Section** (your section only, or all sections of the same course in your degree and semester), or **Public (university)** (verified students at your university, never the open internet). Private is the default. Shared items pass a safety check first; if the check cannot approve an item, it stays private and lockedin tells you.

After upload, lockedin reads the material, files it into the right **Course** and week, and writes a summary, key points, and flashcards. Course outlines are read into structured weekly topics.

### Search and links

**Search all your material** in the Vault searches across semesters, including archived terms if you ask. Duplicate versions are grouped with the newest first, and every contributor is credited. When you add a link, lockedin safely reads the page and summarizes it so the tutor can use it. If a page cannot be read safely, the link stays **reference only** and is labeled that way; it is never silently treated as read.

### Sharing levels

Every item has a sharing level. You choose it, and you can change it later:

| Level | Who can see it |
| :--- | :--- |
| 🔒 **Private** | Only you |
| 👥 **Section** | Your section only, or all sections of the same course in your degree and semester, as you choose |
| 🏫 **Public (university)** | Verified students at your university, never the open internet |

If lockedin files something in the wrong course or week, use **Move or rename**, or undo the filing from **Activity**. Shared material is checked by moderation before it becomes visible to others.

---

## 🗓️ Calendar, deadlines, and your plan

### Add deadlines from a message

1. Open **Calendar** and choose **Add deadlines from a message**.
2. **Paste a class announcement**, or add a screenshot of it.
3. Choose **Find deadlines**. lockedin extracts the quiz, assignment, or exam, with its course and due date.
4. Review under **Check these before sharing**. Fix anything that looks wrong.
5. **Share with section** so your whole section gets the same deadline, or keep it only for yourself. Choose **Whole section** for notices that apply to everyone in your section across all courses, or pick a course section for a course-specific deadline.

### How section deadlines become official

- Your **CR** (class representative) can publish confirmed deadlines for the whole section.
- Students can propose a deadline. It becomes confirmed after **3 classmates confirm it**, or immediately when the CR confirms it.
- If two different dates are proposed for the same thing, lockedin flags the conflict and the CR decides. No more confusion about when a quiz is due.

### Plan and reminders

Your **Plan** is a prioritized 7-day study plan built around your deadlines and weak topics. Use **Rebuild my plan** after big changes. **Reminders** keep the most urgent work in front of you, in the app.

---

## 🎓 Study Studio

Study uses your **current semester** by default. Tick **Include archived semesters** when you want revision material from past terms in the tutor, quiz, or exam prep.

Study Studio answers from your own material, not from the open internet.

### Personal AI assistant

At the top of Study, **Personal AI assistant** is a chat grounded in your vault and section material, your deadlines, your courses, and your weak topics. Try a suggested prompt such as "What should I study first this week?", or ask your own question. Answers cite the material they used, and each answer shows whether your connected key or lockedin platform AI answered. Your conversations are saved per account; you can reopen one, delete one conversation, or delete all assistant history.

If you connected your own key, usage counts against your provider account and its quota or billing. lockedin picks a low-cost default model for each provider: Gemini `gemini-3.5-flash-lite`, Groq `openai/gpt-oss-20b`, OpenAI `gpt-4o-mini`, and OpenRouter `openai/gpt-4o-mini`. In Profile you can also add an optional **fallback key**, from the same or a different provider, with its own model choice. Routing is automatic and always in this order: your primary key, your fallback key, lockedin platform Gemini, then platform Groq within the normal platform budget, with no long retries on a failed key, and each answer is labelled with the key that served it. Either key can be replaced or deleted on its own, and deleting the primary leaves the fallback working. Moderation always runs on lockedin platform AI, so a personal key can never bypass a safety check.

### Ask the tutor

Choose a **Course**, type your question under **Ask the tutor**, and get an answer grounded in your vault and shared section material, **with source citations** so you can check where it came from.

> 💡 The tutor is only as good as the notes behind it. If a lecture is missing from your vault and section, upload it first, then ask.

### Practice quiz

Under **Make a quiz**, pick the course and **Questions per quiz**. Quizzes are generated from your material and track your **weak topics**, so later quizzes and your plan focus where you actually need work.

### Exam prep

Under **Exam prep**, enter the **Exam title** and **Exam date**, then **Make my revision plan**. You get a day-by-day revision schedule with daily practice for the final stretch.

---

## 👥 Section Space

Your **Section Space** is your class home:

- **Shared material and past papers** from your section
- **Class notes** in the Notes Hub. Upvote the notes that actually helped, so the best ones rise.
- Material **pinned by your CR** stays at the top, where everyone can find it.

Share your own notes with **Share with section**. Everything shared here is moderation-checked first.

### Your section CR

Section Space and your Profile show who your CR is. Nobody becomes CR by declaring it:

1. If your section has no CR, any member of the section can **Claim CR role** in Section Space or Profile. The claim is visible to your section members and gives no powers by itself.
2. The claimant becomes CR only after **3 classmates approve** the claim, or a university or platform admin approves it. You cannot approve your own claim.
3. There is one CR per cohort, and the same CR covers all your course sections.
4. Only the current CR can **transfer** the role, and only to a member of the same cohort; the transfer takes effect immediately and the previous CR loses CR powers at once. A CR can also **resign**, which leaves the cohort with no CR until a new claim is approved. An admin can also assign or revoke a CR, for example after verifying with the department.
5. Every claim, approval, transfer, and admin change is written to an audit log.

Only the recorded CR can pin material and share deadlines as confirmed. A profile label alone never grants CR powers.

---

## 🧩 Groups

For group assignments, open **Groups** and choose **Create group**.

1. Give the **Project name** and invite your group members from your university.
2. Add the assignment brief. lockedin splits it into tasks matched to each member's skills, with owners and deadlines.
3. Watch the **Tasks** list and the risk flags. If work is falling behind, lockedin flags it early and can nudge members with pending tasks.

---

## 🌐 People, Feed, and Rooms

- **People:** Use **Find study buddies** to see **Suggested for you** matches across Karachi universities, based on courses, skills, interests, goals, and weak topics. Send a connection request, and manage **Connections** from the same page.
- **Feed:** Post a **Question**, **Resource**, **Event**, or **Achievement**. Choose **Everyone** or **My university only**. Posts and comments are moderation-checked before they appear.
- **Rooms:** **Create room** for a topic, for example "DSA prep night", or join an existing study room and use the **Chat** with students from other campuses too. Rooms can carry an **agenda**, the creator can save a session summary, and anyone can generate a deterministic summary of agenda, participants, and top terms. You can leave a room and delete your own messages.
- **Feed views:** Switch between **All** and **Saved**, and order by **Newest first** or **Most liked and saved**. The ordering is stated on the page; there is no hidden ranking. You can delete your own posts and comments.
- **Direct messages:** Messages are for **accepted connections only**. Set **Who can message me** in Profile to narrow that further, including **Nobody**. Messages are moderation-checked, and blocking someone stops messages immediately.

---

## 👤 Profile and privacy

Under **Profile** and **Edit profile** you can update your name, skills, interests, and goals, and set **Profile visibility**:

| Visibility | Who sees your profile |
| :--- | :--- |
| **Everyone** | Verified students across universities |
| **My university only** | Students at your university |
| **Only me** | Nobody else |

In Profile you can also:

- **Set or change your password** (at least 8 characters). For safety this works within 10 minutes of signing in; sign in again with a code if it asks.
- **Choose notifications per category** (deadlines, messages, connections, section, groups, moderation, semester) across in-app, email, and push, and set **quiet hours**. In-app is on by default; email and push are opt-in. Push is switched on for the deployment; enable it on your device in Profile and allow notifications in your browser. If your browser blocks it, Profile says so honestly and in-app and email still work.
- **Start a new semester** with a preview of what will be archived, an undo window, and a semester report you can publish highlights from only if you opt in.
- **Download your data** as JSON from **Your data** in Profile. Account deletion is not self-service in the app; to request deletion of your account and data, contact the maintainer through GitHub as described in the Privacy policy, and the request is handled manually during the pilot.

Your email address, weak topics, and section memberships are never shown on your public profile. Your private vault items stay private, and nothing from your section or university leaks to another campus. Every account belongs to a verified student, so there are no anonymous strangers.

---

## 🕘 Activity and Undo

**Activity** is a transparent log of everything the agents did for you: filing an upload, extracting a deadline, rebuilding your plan, matching a study buddy. Reversible actions, like a vault refiling or a sharing change, come with **Undo**. Nothing happens to your material in the dark.

---

## 🛡️ Safety

Everything you share beyond private, including vault shares, section notes, feed posts, comments, rooms, and messages, passes a safety check before it is published. If the check cannot run, sharing pauses instead of publishing unchecked content. Keep shared material respectful and your own work.

Every shared surface has **Report** and **Block**:

- **Report** sends the item to a moderation queue. A moderator aims to review urgent reports (harassment, hate, sexual content, violence, personal data) within **24 hours** and other reports within **72 hours**. Your reports and their status are listed in Profile.
- **Block** takes effect immediately: a blocked student cannot message you, connect with you, or interact with your posts, notes, and shared material, and you stop seeing theirs. Blocking also removes any connection. You can unblock anytime in Profile.

---

## ⚖️ Limits, honestly

- **Uploads:** up to **30 MB** per file. If a classmate already uploaded the identical file, it is stored once and linked to your vault.
- **AI usage:** fair-use limits per student protect the shared quota for everyone. If you hit a limit, wait a few minutes and try again.
- **Free service:** lockedin runs on free tiers with no credit card. If a daily quota runs out, the affected feature pauses until it resets. Your data stays safe, and features come back on their own.

---

## ❓ FAQ and troubleshooting

**My sign-in code never arrived.**
Codes expire after 10 minutes, and the sign-in page shows a countdown plus how long to wait before resending. Check Junk or Spam, search for **lockedin**, mark the email as **Not junk**, confirm you typed your university email correctly, wait a minute for the university mail server, then choose **Resend code**. Use only the newest code. A password is optional: you can set or change one later in **Profile**, and a 6-digit code always works as recovery.

**My university email is rejected.**
lockedin accepts verified email domains from 13 Karachi universities. Make sure you are using your official student address, not a personal one. DUET is the phase-1 pilot, so other campuses may have an empty catalog until their pilot starts.

**I picked the wrong section or courses.**
Update them from your profile setup. Your section space, deadlines, and shared material follow your section, so fix this before sharing anything.

**My upload failed.**
Check the file is under 30 MB and is a study file such as a PDF, slide deck, or document. On a weak connection, retry once. If the file is a scanned image with no readable text, summaries and search may be limited.

**The tutor's answer looks wrong or thin.**
The tutor answers from your vault and shared section material. Upload the missing lecture, check the cited sources, and ask a more specific question. Treat answers as study help, and verify against your course material before an exam.

**A deadline date is wrong.**
Do not share it yet. Correct it under **Check these before sharing**. If a wrong date is already shared, tell your CR, who can resolve conflicting deadlines for the section.

**Sharing was blocked or paused.**
Either the safety check flagged the content, or it could not run at that moment. Review the content, remove anything personal or inappropriate, and try again in a few minutes.

**A feature stopped working for everyone.**
That is usually a free daily quota pausing until it resets. Your notes and deadlines are safe. Try again later.

---

## 🤝 More help

| Need | Where to go |
| :--- | :--- |
| Open the app | https://lockedin-khi.web.app |
| What lockedin is and where it is heading | [Product Requirements](PRD.md) |
| How your data is kept safe and separate | [Architecture](ARCHITECTURE.md) |
| The agents working for you | [AI Agents](AI-AGENTS.md) |
| How lockedin looks and feels | [Design](DESIGN.md) |

Still stuck? Ask your CR first for section questions, like a wrong deadline or a missing course. For account problems, double-check you are using your official university email.

---

## 📝 Change log

| Version | Date | Change |
| :--- | :--- | :--- |
| 1.0 | 2026-12-11 | First student user guide: sign-in, vault, calendar, study, section, groups, social, privacy, limits, and FAQ |
| 1.2 | 2026-12-13 | Added guide version, contents, and help links. Content checked against the live DUET pilot: one-time code sign-in, Private/Section/University sharing, 30 MB uploads |
| 1.3 | 2026-12-13 | Corrected the upload cap to 30 MB everywhere, stated the 3-classmate deadline confirmation rule, and clarified CR transfer and resignation |

---

<div align="center">

**Your whole semester, locked in.** 🔒

[Open lockedin](https://lockedin-khi.web.app)

</div>
