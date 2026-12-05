import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindTopbarActions, escapeHtml, initTheme, showToast } from "../lib/ui.js";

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
          <strong>Score: ${attempt.correctCount}/${attempt.totalQuestions} (${attempt.scorePct}%)</strong><br />
          <small style="color: var(--muted);">Weak topics: ${escapeHtml((attempt.weakTopics || []).join(", ") || "None!")}</small>
        </div>
      `;
      showToast(`You scored ${attempt.scorePct}%`, "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

async function loadExamPlans() {
  const res = await apiFetch("/api/study/exam-prep");
  const plans = res.examPlans || [];
  if (!plans.length) {
    examPlansEl.innerHTML = `<p class="status-text">No exam prep plans yet.</p>`;
    return;
  }
  examPlansEl.innerHTML = plans
    .map(
      (p) => `
        <div class="card stack" style="background: var(--bg);">
          <div class="nav-actions" style="justify-content: space-between;">
            <strong>${escapeHtml(p.courseLabel)} — ${escapeHtml(p.examTitle)}</strong>
            <span class="badge">Exam: ${escapeHtml(p.examDate)}</span>
          </div>
          <p style="margin:0;color:var(--muted);">${escapeHtml(p.summary)}</p>
          <div class="grid-3">
            ${(p.revisionDays || [])
              .slice(0, 6)
              .map(
                (d) => `
                <div class="source-chip">
                  <strong>Day ${escapeHtml(d.day)} (${escapeHtml(d.date)})</strong><br />
                  <span>${escapeHtml(d.focusTopic)}</span>
                </div>
              `
              )
              .join("")}
          </div>
        </div>
      `
    )
    .join("");
}

async function init() {
  ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;

  const courses = ctx.profile.courses || [];
  courseSelect.innerHTML =
    `<option value="">All enrolled courses</option>` +
    courses.map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("");

  const twoWeeksOut = new Date(Date.now() + 14 * 86400 * 1000).toISOString().slice(0, 10);
  examDate.value = twoWeeksOut;

  const [quizRes] = await Promise.all([apiFetch("/api/study/quizzes"), loadExamPlans()]);
  renderQuiz((quizRes.quizzes || [])[0] || null);
}

tutorForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = tutorQuestion.value.trim();
  if (!q) return;
  askBtn.disabled = true;
  try {
    const res = await apiFetch("/api/study/ask", {
      method: "POST",
      body: JSON.stringify({
        question: q,
        courseId: courseSelect.value || null,
        week: weekInput.value ? Number(weekInput.value) : null,
      }),
    });
    tutorResponse.classList.remove("hidden");
    tutorAnswer.textContent = res.answer;
    tutorSources.innerHTML = (res.sources || []).length
      ? `<strong>Sources:</strong>` +
        res.sources
          .map(
            (s) =>
              `<div class="source-chip"><strong>${escapeHtml(s.title)}</strong> (${escapeHtml(s.courseId || "")}${s.week ? ` • Week ${escapeHtml(s.week)}` : ""})<br /><small style="color:var(--muted)">${escapeHtml(s.excerpt)}</small></div>`
          )
          .join("")
      : `<small class="status-text">No specific vault sources matched.</small>`;
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    askBtn.disabled = false;
  }
});

genQuizBtn?.addEventListener("click", async () => {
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

init();
