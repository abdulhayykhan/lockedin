import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindTopbarActions, escapeHtml, initTheme, reportAsyncError, safeHref, showToast } from "../lib/ui.js";
import { renderAiBudget } from "../lib/quota.js";

initTheme();
bindTopbarActions();

const courseSelect = document.getElementById("study-course");
const weekInput = document.getElementById("study-week");
const quizCountInput = document.getElementById("quiz-count");
const tutorForm = document.getElementById("tutor-form");
const tutorQuestion = document.getElementById("tutor-question");
const askBtn = document.getElementById("ask-btn");
const tutorResponse = document.getElementById("tutor-response");
const tutorAnswer = document.getElementById("tutor-answer");
const tutorSources = document.getElementById("tutor-sources");
const genQuizBtn = document.getElementById("gen-quiz-btn");
const quizTopic = document.getElementById("quiz-topic");
const quizStage = document.getElementById("quiz-stage");
const examForm = document.getElementById("exam-form");
const examTitle = document.getElementById("exam-title");
const examDate = document.getElementById("exam-date");
const examBtn = document.getElementById("exam-btn");
const examPlansEl = document.getElementById("exam-plans");

let ctx = null;
let activeQuiz = null;
let coverageByCourse = new Map();
let confirmedExams = [];

function renderCoverageError(err) {
  const summary = document.getElementById("coverage-summary");
  const list = document.getElementById("coverage-list");
  if (!summary || !list) return;
  coverageByCourse = new Map();
  summary.textContent = `Could not check your material coverage: ${err?.message || "request failed"}. The tutor may still work, but this check did not load.`;
  summary.className = "status-text status-error";
  list.innerHTML = `<button class="btn btn-secondary btn-small" type="button" data-coverage-retry>Try again</button>`;
  list.querySelector("[data-coverage-retry]")?.addEventListener("click", () => {
    loadCoverage().catch(reportAsyncError);
  });
}

async function loadCoverage() {
  try {
    renderCoverage(await apiFetch("/api/study/coverage"));
  } catch (err) {
    renderCoverageError(err);
  }
}

function renderCoverage(coverage) {
  const summary = document.getElementById("coverage-summary");
  const list = document.getElementById("coverage-list");
  if (!summary || !list) return;
  summary.className = "status-text";
  coverageByCourse = new Map((coverage.courses || []).map((c) => [c.courseId, c]));
  summary.textContent = coverage.totalCourses
    ? `${coverage.coursesWithMaterial} of ${coverage.totalCourses} courses have material. The tutor and quizzes answer from this material and show their sources.`
    : "Add your courses in Profile, then add material for them.";
  list.innerHTML = (coverage.courses || [])
    .map((c) => {
      const weeks = c.weeksCovered?.length ? `, weeks ${c.weeksCovered.join(", ")}` : "";
      const detail = c.hasMaterial
        ? `${c.totalItems} item(s) you can study from (${c.ownItems} yours, ${c.sharedItems} shared)${weeks}.`
        : "No material yet, so answers and quizzes for this course have nothing to use.";
      return `
        <div class="source-chip">
          <strong>${escapeHtml(c.code)} ${escapeHtml(c.title)}</strong>
          <span class="badge">${c.hasMaterial ? `${escapeHtml(c.totalItems)} item(s)` : "No material yet"}</span><br />
          <small style="color:var(--muted)">${escapeHtml(detail)}</small>
          ${c.hasMaterial ? "" : `<br /><a href="vault.html">Upload material for ${escapeHtml(c.code)}</a>`}
        </div>`;
    })
    .join("");
}

function selectedCourseCoverage() {
  return courseSelect.value ? coverageByCourse.get(courseSelect.value) : null;
}

function warnIfNoMaterial(action) {
  const coverage = selectedCourseCoverage();
  if (coverage && !coverage.hasMaterial) {
    showToast(
      `No material for ${coverage.code} yet. Add a lecture file first so ${action} can use it.`,
      "error"
    );
    return true;
  }
  return false;
}

function renderQuiz(quiz) {
  activeQuiz = quiz;
  if (!quiz) {
    quizStage.innerHTML = `<p class="status-text">Generate a quiz to test your understanding.</p>`;
    return;
  }
  const qs = quiz.questions || [];
  quizStage.innerHTML = `
    <div class="stack">
      <strong>${escapeHtml(quiz.title)} (${qs.length} questions)</strong>
      ${qs
        .map(
          (q, qIdx) => `
          <div class="quiz-question">
            <div><strong>Q${qIdx + 1}.</strong> ${escapeHtml(q.question)}</div>
            ${(q.options || [])
              .map(
                (opt, oIdx) => `
                <label class="quiz-option">
                  <input type="radio" name="q_${qIdx}" value="${oIdx}" />
                  <span>${escapeHtml(opt)}</span>
                </label>
              `
              )
              .join("")}
          </div>
        `
        )
        .join("")}
      <button id="submit-quiz-btn" class="btn btn-primary" type="button">Submit &amp; Score Quiz</button>
      <div id="quiz-result"></div>
    </div>
  `;

  document.getElementById("submit-quiz-btn")?.addEventListener("click", async () => {
    const answers = qs.map((_, qIdx) => {
      const checked = document.querySelector(`input[name="q_${qIdx}"]:checked`);
      return checked ? Number(checked.value) : -1;
    });
    try {
      const res = await apiFetch("/api/study/quiz", {
        method: "POST",
        body: JSON.stringify({ mode: "score", quizId: quiz.id, answers }),
      });
      const attempt = res.attempt;
      const resultEl = document.getElementById("quiz-result");
      resultEl.innerHTML = `
        <div class="card" style="background: var(--bg);">
          <strong>Score: ${escapeHtml(attempt.correctCount)}/${escapeHtml(attempt.totalQuestions)} (${escapeHtml(attempt.scorePct)}%)</strong><br />
          <small style="color: var(--muted);">Weak topics: ${escapeHtml((attempt.weakTopics || []).join(", ") || "None!")}</small>
        </div>
      `;
      showToast(`You scored ${attempt.scorePct}%`, "success");
      loadWeakTopics().catch(reportAsyncError);
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

function renderWeakTopics(courses) {
  const el = document.getElementById("weak-topics");
  if (!el) return;
  el.innerHTML = courses.length
    ? courses.map((course) => `
        <div>
          <strong>${escapeHtml(course.courseId)}</strong>
          ${(course.topics || []).map((t) => `
            <div class="nav-actions" style="justify-content: space-between;">
              <span>${escapeHtml(t.topic)} <small>(${escapeHtml(t.misses)} miss${t.misses === 1 ? "" : "es"})</small></span>
              <span>
                <button type="button" class="btn btn-secondary btn-small"
                  data-requiz-course="${escapeHtml(course.courseId)}"
                  data-requiz-topic="${escapeHtml(t.topic)}">Re-quiz</button>
                <a class="btn btn-ghost btn-small" href="${escapeHtml(safeHref(t.planHref, "study.html"))}">Plan</a>
              </span>
            </div>`).join("")}
        </div>`).join("")
    : `<p class="status-text">No weak topics yet. Make a quiz below and anything you miss will show up here.</p>`;
  el.querySelectorAll("[data-requiz-topic]").forEach((btn) => {
    btn.addEventListener("click", () => {
      courseSelect.value = btn.dataset.requizCourse;
      quizTopic.value = btn.dataset.requizTopic;
      genQuizBtn.focus();
      genQuizBtn.click();
    });
  });
}

async function loadWeakTopics() {
  const res = await apiFetch("/api/study/weak-topics");
  renderWeakTopics(res.courses || []);
}

async function loadExamPlans() {
  const res = await apiFetch("/api/study/exam-prep");
  confirmedExams = res.confirmedExams || [];
  const prefill = document.getElementById("exam-prefill");
  if (prefill) {
    const selected = prefill.value;
    prefill.innerHTML = `<option value="">No confirmed exam selected</option>` +
      confirmedExams.map((e) =>
        `<option value="${escapeHtml(e.deadlineId)}">${escapeHtml(e.courseId)} ${escapeHtml(e.title)} (${escapeHtml(e.examDate)})</option>`
      ).join("");
    prefill.value = selected;
    document.getElementById("exam-prefill-help").textContent = confirmedExams.length
      ? "Picking one fills the course, title and date from the confirmed Calendar deadline."
      : "No confirmed midterm or final deadlines in your Calendar yet. Add one in Calendar, or type the exam below.";
  }
  const plans = res.examPlans || [];
  if (!plans.length) {
    examPlansEl.innerHTML = `<p class="status-text">No exam prep plans yet. Pick a course above and make your revision plan.</p>`;
    return;
  }
  examPlansEl.innerHTML = plans
    .map(
      (p) => `
        <div class="card stack" style="background: var(--bg);">
          <div class="nav-actions" style="justify-content: space-between;">
            <strong>${escapeHtml(p.courseLabel)}, ${escapeHtml(p.examTitle)}</strong>
            <span class="badge">Exam: ${escapeHtml(p.examDate)}</span>
          </div>
          <p style="margin:0;color:var(--muted);">${escapeHtml(p.summary)}</p>
          <p class="status-text">Revision progress: ${escapeHtml(p.completedDays ?? (p.revisionDays || []).filter((d) => d.done).length)} of ${escapeHtml(p.totalDays ?? (p.revisionDays || []).length)} day(s) done${p.deadlineId ? ", linked to a confirmed Calendar exam" : ""}.</p>
          <div class="stack">
            ${(p.revisionDays || [])
              .map(
                (d) => `
                <label class="task">
                  <input type="checkbox" data-revision-plan="${escapeHtml(p.id)}" data-revision-day="${escapeHtml(d.day)}" ${d.done ? "checked" : ""} />
                  <span class="task-text">
                    <strong>Day ${escapeHtml(d.day)} (${escapeHtml(d.date)}): ${escapeHtml(d.focusTopic)}</strong>
                    <small>${escapeHtml((d.activities || []).join(", "))}</small>
                  </span>
                </label>
              `
              )
              .join("")}
          </div>
        </div>
      `
    )
    .join("");
  examPlansEl.querySelectorAll("[data-revision-plan]").forEach((cb) => {
    cb.addEventListener("change", async () => {
      const planId = cb.dataset.revisionPlan;
      const day = cb.dataset.revisionDay;
      cb.disabled = true;
      try {
        await apiFetch(
          `/api/study/exam-prep/${encodeURIComponent(planId)}/days/${encodeURIComponent(day)}`,
          { method: "PATCH", body: JSON.stringify({ done: cb.checked }) }
        );
        showToast(cb.checked ? "Revision day done" : "Revision day reopened", "success");
        await loadExamPlans();
      } catch (err) {
        cb.checked = !cb.checked;
        showToast(`Could not save revision progress: ${err.message}`, "error");
        cb.disabled = false;
      }
    });
  });
}

async function init() {
  ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;

  const courses = ctx.profile.courses || [];
  courseSelect.innerHTML =
    `<option value="">All enrolled courses</option>` +
    courses.map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("");
  const params = new URLSearchParams(window.location.search);
  const preselect = params.get("course");
  if (preselect && courses.includes(preselect)) courseSelect.value = preselect;
  if (params.get("topic")) quizTopic.value = params.get("topic");
  if (params.get("action") === "quiz") {
    document.getElementById("gen-quiz-btn")?.focus();
  }
  renderAiBudget().catch(reportAsyncError);
  loadWeakTopics().catch(reportAsyncError);

  const twoWeeksOut = new Date(Date.now() + 14 * 86400 * 1000).toISOString().slice(0, 10);
  examDate.value = twoWeeksOut;

  const [quizResult, coverageResult, plansResult] = await Promise.allSettled([
    apiFetch("/api/study/quizzes"),
    apiFetch("/api/study/coverage"),
    loadExamPlans(),
  ]);
  if (coverageResult.status === "fulfilled") renderCoverage(coverageResult.value);
  else renderCoverageError(coverageResult.reason);
  if (quizResult.status === "fulfilled") {
    renderQuiz((quizResult.value.quizzes || [])[0] || null);
  } else {
    quizStage.innerHTML = `<p class="status-text status-error">Could not load your quizzes: ${escapeHtml(quizResult.reason?.message || "request failed")}. <button class="btn btn-secondary btn-small" type="button" data-quiz-retry>Try again</button></p>`;
    quizStage.querySelector("[data-quiz-retry]")?.addEventListener("click", () => {
      init().catch(reportAsyncError);
    });
  }
  if (plansResult.status === "rejected") {
    examPlansEl.innerHTML = `<p class="status-text status-error">Could not load your revision plans: ${escapeHtml(plansResult.reason?.message || "request failed")}. <button class="btn btn-secondary btn-small" type="button" data-plans-retry>Try again</button></p>`;
    examPlansEl.querySelector("[data-plans-retry]")?.addEventListener("click", () => {
      loadExamPlans().catch(reportAsyncError);
    });
  }
}

tutorForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = tutorQuestion.value.trim();
  if (!q) return;
  if (warnIfNoMaterial("the tutor")) return;
  askBtn.disabled = true;
  try {
    const res = await apiFetch("/api/study/ask", {
      method: "POST",
      body: JSON.stringify({
        question: q,
        courseId: courseSelect.value || null,
        week: weekInput.value ? Number(weekInput.value) : null,
        includeArchive: document.getElementById("include-archive")?.checked === true,
      }),
    });
    tutorResponse.classList.remove("hidden");
    tutorAnswer.textContent = res.answer;
    tutorSources.innerHTML = (res.sources || []).length
      ? `<strong>Sources:</strong>` +
        res.sources
          .map(
            (s) =>
              `<div class="source-chip"><strong>${escapeHtml(s.title)}</strong> (${escapeHtml(s.courseId || "")}${s.week ? ` • Week ${escapeHtml(s.week)}` : ""})<br /><span class="pill-list"><span class="pill">Source</span>${s.contributorName && s.visibility !== "private" ? `<span class="pill">Shared by ${escapeHtml(s.contributorName)}</span>` : ""}<span class="pill">${s.visibility === "section" ? "Shared with section" : s.visibility === "university" || s.visibility === "public" ? "Shared with university" : "Your material"}</span></span><br /><small style="color:var(--muted)">${escapeHtml(s.excerpt)}</small></div>`
          )
          .join("")
      : `<small class="status-text">No specific vault sources matched. <a href="vault.html">Add material</a> for this course and ask again.</small>`;
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    askBtn.disabled = false;
  }
});

genQuizBtn?.addEventListener("click", async () => {
  if (warnIfNoMaterial("the quiz")) return;
  genQuizBtn.disabled = true;
  try {
    const res = await apiFetch("/api/study/quiz", {
      method: "POST",
      body: JSON.stringify({
        mode: "generate",
        courseId: courseSelect.value || null,
        week: weekInput.value ? Number(weekInput.value) : null,
        numQuestions: Number(quizCountInput.value) || 10,
        topic: quizTopic.value.trim() || null,
        includeArchive: document.getElementById("include-archive")?.checked === true,
      }),
    });
    renderQuiz(res.quiz);
    showToast("Your quiz is ready", "success");
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    genQuizBtn.disabled = false;
  }
});

document.getElementById("exam-prefill")?.addEventListener("change", (e) => {
  const exam = confirmedExams.find((x) => x.deadlineId === e.target.value);
  if (!exam) return;
  courseSelect.value = exam.courseId;
  examTitle.value = exam.title;
  examDate.value = exam.examDate;
  showToast("Filled from your confirmed Calendar exam", "success");
});

examForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const courseId = courseSelect.value || ctx.profile.courses?.[0];
  if (!courseId) {
    showToast("Select a course first.", "error");
    return;
  }
  examBtn.disabled = true;
  try {
    await apiFetch("/api/study/exam-prep", {
      method: "POST",
      body: JSON.stringify({
        courseId,
        examTitle: examTitle.value.trim(),
        examDate: examDate.value,
        deadlineId: document.getElementById("exam-prefill")?.value || null,
        includeArchive: document.getElementById("include-archive")?.checked === true,
      }),
    });
    showToast("Your revision plan is ready", "success");
    await loadExamPlans();
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    examBtn.disabled = false;
  }
});

// ---- Personal AI assistant chat -------------------------------------------

const assistantKeyStatus = document.getElementById("assistant-key-status");
const assistantPrompts = document.getElementById("assistant-prompts");
const assistantConversations = document.getElementById("assistant-conversations");
const assistantMessages = document.getElementById("assistant-messages");
const assistantForm = document.getElementById("assistant-form");
const assistantInput = document.getElementById("assistant-input");
const assistantSend = document.getElementById("assistant-send");
const assistantDelete = document.getElementById("assistant-delete");
const assistantClear = document.getElementById("assistant-clear");
let assistantConversationId = null;

function llmSourceLabel(source, provider, model) {
  if (source === "own_key") return `Your ${provider || "AI"} key${model ? `, ${model}` : ""}`;
  if (source === "platform_fallback") return "Platform fallback, your key could not be used";
  return "lockedin platform AI";
}

function renderAssistantKeyStatus(status) {
  if (!assistantKeyStatus || !status) return;
  assistantKeyStatus.textContent = status.connected
    ? `Your ${status.providerLabel || status.provider} key ending ${status.last4} (${status.model}) answers first. If it fails, lockedin platform AI is the fallback. Usage counts against your provider account.`
    : "lockedin platform AI answers. Connect your own key in Profile to use your provider quota first.";
  if (assistantPrompts && status.suggestedPrompts) {
    assistantPrompts.innerHTML = status.suggestedPrompts
      .map((prompt) => `<button type="button" class="btn btn-secondary btn-small" data-assistant-prompt="${escapeHtml(prompt)}">${escapeHtml(prompt)}</button>`)
      .join("");
    assistantPrompts.querySelectorAll("[data-assistant-prompt]").forEach((btn) => {
      btn.addEventListener("click", () => {
        assistantInput.value = btn.dataset.assistantPrompt;
        assistantInput.focus();
      });
    });
  }
}

function renderAssistantMessages(messages) {
  if (!assistantMessages) return;
  if (!messages?.length) {
    assistantMessages.innerHTML = `<p class="status-text">Ask about your material, deadlines or what to study first.</p>`;
    return;
  }
  assistantMessages.innerHTML = messages
    .map((m) => {
      const sources = (m.sources || [])
        .map(
          (s) =>
            `<div class="source-chip"><strong>${escapeHtml(s.title)}</strong> (${escapeHtml(s.courseId || "")}${s.week ? `, Week ${escapeHtml(s.week)}` : ""})<br /><small>${escapeHtml(s.excerpt || "")}</small></div>`
        )
        .join("");
      const badge =
        m.role === "assistant" && m.llmSource
          ? `<br /><span class="pill">${escapeHtml(llmSourceLabel(m.llmSource, m.llmProvider, m.llmModel))}</span>`
          : "";
      return `<div class="assistant-message ${m.role === "user" ? "is-user" : "is-assistant"}"><strong>${m.role === "user" ? "You" : "Assistant"}</strong><br />${escapeHtml(m.content)}${badge}${sources}</div>`;
    })
    .join("");
  assistantMessages.scrollTop = assistantMessages.scrollHeight;
}

async function loadAssistantConversations(selectId = assistantConversationId) {
  if (!assistantConversations) return;
  let res;
  try {
    res = await apiFetch("/api/assistant/conversations");
  } catch (err) {
    showToast(`Could not load assistant conversations: ${err.message}`, "error");
    res = { conversations: [] };
  }
  assistantConversations.innerHTML =
    `<option value="">New conversation</option>` +
    (res.conversations || [])
      .map(
        (c) =>
          `<option value="${escapeHtml(c.id)}">${escapeHtml(c.title)} (${escapeHtml(c.messageCount)} messages)</option>`
      )
      .join("");
  assistantConversations.value = selectId || "";
  assistantDelete.disabled = !assistantConversations.value;
}

async function initAssistant() {
  if (!assistantForm) return;
  let status = null;
  try {
    status = await apiFetch("/api/assistant/status");
  } catch (err) {
    if (assistantKeyStatus) {
      assistantKeyStatus.textContent = `Could not check which AI key will answer: ${err.message}`;
      assistantKeyStatus.className = "status-text status-error";
    }
  }
  renderAssistantKeyStatus(status);
  await loadAssistantConversations(null);
  renderAssistantMessages([]);
}

assistantConversations?.addEventListener("change", async () => {
  assistantConversationId = assistantConversations.value || null;
  assistantDelete.disabled = !assistantConversationId;
  if (!assistantConversationId) {
    renderAssistantMessages([]);
    return;
  }
  try {
    const res = await apiFetch(`/api/assistant/conversations/${encodeURIComponent(assistantConversationId)}`);
    renderAssistantMessages(res.conversation.messages || []);
  } catch (err) {
    showToast(err.message, "error");
  }
});

assistantDelete?.addEventListener("click", async () => {
  if (!assistantConversationId) return;
  try {
    await apiFetch(`/api/assistant/conversations/${encodeURIComponent(assistantConversationId)}`, {
      method: "DELETE",
    });
    assistantConversationId = null;
    renderAssistantMessages([]);
    await loadAssistantConversations(null);
    showToast("Conversation deleted", "success");
  } catch (err) {
    showToast(err.message, "error");
  }
});

assistantClear?.addEventListener("click", async () => {
  try {
    await apiFetch("/api/assistant/conversations", { method: "DELETE" });
    assistantConversationId = null;
    renderAssistantMessages([]);
    await loadAssistantConversations(null);
    showToast("Assistant history deleted", "success");
  } catch (err) {
    showToast(err.message, "error");
  }
});

assistantForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const message = assistantInput.value.trim();
  if (!message) return;
  assistantSend.disabled = true;
  const pending = document.createElement("div");
  pending.className = "assistant-message is-user";
  pending.textContent = message;
  if (assistantMessages.querySelector(".status-text")) assistantMessages.innerHTML = "";
  assistantMessages.appendChild(pending);
  try {
    const res = await apiFetch("/api/assistant/chat", {
      method: "POST",
      body: JSON.stringify({
        message,
        conversationId: assistantConversationId,
        courseId: courseSelect.value || null,
        includeArchive: document.getElementById("include-archive")?.checked === true,
      }),
    });
    assistantConversationId = res.conversationId;
    assistantInput.value = "";
    renderAssistantKeyStatus(res.keyStatus);
    const followUps = (res.suggestedFollowUps || [])
      .map((prompt) => `<button type="button" class="btn btn-secondary btn-small" data-assistant-prompt="${escapeHtml(prompt)}">${escapeHtml(prompt)}</button>`)
      .join("");
    if (followUps && assistantPrompts) {
      assistantPrompts.innerHTML = followUps;
      assistantPrompts.querySelectorAll("[data-assistant-prompt]").forEach((btn) => {
        btn.addEventListener("click", () => {
          assistantInput.value = btn.dataset.assistantPrompt;
          assistantInput.focus();
        });
      });
    }
    const saved = await apiFetch(`/api/assistant/conversations/${encodeURIComponent(assistantConversationId)}`);
    renderAssistantMessages(saved.conversation.messages || []);
    await loadAssistantConversations(assistantConversationId);
  } catch (err) {
    pending.remove();
    showToast(err.message, "error");
  } finally {
    assistantSend.disabled = false;
  }
});

init().then(() => initAssistant()).catch(reportAsyncError);
