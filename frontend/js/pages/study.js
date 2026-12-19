import { apiFetch, cachedApiFetch } from "../lib/api.js?v=20261219-19";
import { requireAuth } from "../lib/guard.js?v=20261219-19";
import {
  bindTopbarActions,
  createEl,
  createOption,
  initTheme,
  reportAsyncError,
  safeHref,
  showToast,
} from "../lib/ui.js?v=20261219-19";
import { renderAiBudget } from "../lib/quota.js?v=20261219-19";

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
let automaticPaused = true;

function setAutomaticPaused(paused) {
  automaticPaused = Boolean(paused);
  for (const id of ["weak-card", "exam-prep-card"]) {
    document.getElementById(id)?.classList.toggle("is-paused-blank", automaticPaused);
  }
}

function renderCoverageError(err) {
  const summary = document.getElementById("coverage-summary");
  const list = document.getElementById("coverage-list");
  if (!summary || !list) return;
  coverageByCourse = new Map();
  summary.textContent = `Could not check your material coverage: ${err?.message || "request failed"}. The tutor may still work, but this check did not load.`;
  summary.className = "status-text status-error";
  list.replaceChildren(
    createEl("button", {
      className: "btn btn-secondary btn-small",
      text: "Try again",
      attrs: { type: "button" },
      dataset: { coverageRetry: "" },
    })
  );
  list.querySelector("[data-coverage-retry]")?.addEventListener("click", () => {
    loadCoverage().catch(reportAsyncError);
  });
}

async function loadCoverage() {
  try {
    renderCoverage(await cachedApiFetch("/api/study/coverage", 60 * 1000));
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
  list.replaceChildren(
    ...(coverage.courses || []).map((c) => {
      const weeks = c.weeksCovered?.length ? `, weeks ${c.weeksCovered.join(", ")}` : "";
      const detail = c.hasMaterial
        ? `${c.totalItems} item(s) you can study from (${c.ownItems} yours, ${c.sharedItems} shared)${weeks}.`
        : "No material yet, so answers and quizzes for this course have nothing to use.";
      const children = [
        createEl("strong", { text: `${c.code} ${c.title}` }),
        " ",
        createEl("span", {
          className: "badge",
          text: c.hasMaterial ? `${c.totalItems} item(s)` : "No material yet",
        }),
        createEl("br"),
        createEl("small", { text: detail, style: { color: "var(--muted)" } }),
      ];
      if (!c.hasMaterial) {
        children.push(
          createEl("br"),
          createEl("a", { text: `Upload material for ${c.code}`, attrs: { href: "/vault" } })
        );
      }
      return createEl("div", { className: "source-chip" }, children);
    })
  );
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
    quizStage.replaceChildren(
      createEl("p", { className: "status-text", text: "Generate a quiz to test your understanding." })
    );
    return;
  }
  const qs = quiz.questions || [];
  const children = [createEl("strong", { text: `${quiz.title} (${qs.length} questions)` })];
  qs.forEach((q, qIdx) => {
    children.push(
      createEl("div", { className: "quiz-question" }, [
        createEl("div", {}, [createEl("strong", { text: `Q${qIdx + 1}.` }), ` ${q.question}`]),
        ...(q.options || []).map((opt, oIdx) =>
          createEl("label", { className: "quiz-option" }, [
            createEl("input", { attrs: { type: "radio", name: `q_${qIdx}`, value: oIdx } }),
            createEl("span", { text: opt }),
          ])
        ),
      ])
    );
  });
  children.push(
    createEl("button", {
      className: "btn btn-primary",
      text: "Submit & Score Quiz",
      attrs: { id: "submit-quiz-btn", type: "button" },
    }),
    createEl("div", { attrs: { id: "quiz-result" } })
  );
  quizStage.replaceChildren(createEl("div", { className: "stack" }, children));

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
      resultEl.replaceChildren(
        createEl("div", { className: "card", style: { background: "var(--bg)" } }, [
          createEl("strong", {
            text: `Score: ${attempt.correctCount}/${attempt.totalQuestions} (${attempt.scorePct}%)`,
          }),
          createEl("br"),
          createEl("small", {
            text: `Weak topics: ${(attempt.weakTopics || []).join(", ") || "None!"}`,
            style: { color: "var(--muted)" },
          }),
        ])
      );
      showToast(`You scored ${attempt.scorePct}%`, "success");
      if (!automaticPaused) loadWeakTopics().catch(reportAsyncError);
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

function renderWeakTopics(courses) {
  const el = document.getElementById("weak-topics");
  if (!el) return;
  if (courses.length) {
    el.replaceChildren(
      ...courses.map((course) =>
        createEl("div", {}, [
          createEl("strong", { text: course.courseId }),
          ...(course.topics || []).map((t) =>
            createEl("div", { className: "nav-actions", style: { justifyContent: "space-between" } }, [
              createEl("span", {}, [
                `${t.topic} `,
                createEl("small", { text: `(${t.misses} miss${t.misses === 1 ? "" : "es"})` }),
              ]),
              createEl("span", {}, [
                createEl("button", {
                  className: "btn btn-secondary btn-small",
                  text: "Re-quiz",
                  attrs: { type: "button" },
                  dataset: { requizCourse: course.courseId, requizTopic: t.topic },
                }),
                " ",
                createEl("a", {
                  className: "btn btn-ghost btn-small",
                  text: "Plan",
                  attrs: { href: safeHref(t.planHref, "/study") },
                }),
              ]),
            ])
          ),
        ])
      )
    );
  } else {
    el.replaceChildren(
      createEl("p", {
        className: "status-text",
        text: "No weak topics yet. Make a quiz below and anything you miss will show up here.",
      })
    );
  }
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
  if (automaticPaused) return;
  const res = await apiFetch("/api/study/weak-topics");
  renderWeakTopics(res.courses || []);
}

async function loadExamPlans() {
  if (automaticPaused) return;
  const res = await apiFetch("/api/study/exam-prep");
  confirmedExams = res.confirmedExams || [];
  const prefill = document.getElementById("exam-prefill");
  if (prefill) {
    const selected = prefill.value;
    prefill.replaceChildren(
      createOption("", "No confirmed exam selected"),
      ...confirmedExams.map((e) =>
        createOption(e.deadlineId, `${e.courseId} ${e.title} (${e.examDate})`)
      )
    );
    prefill.value = selected;
    document.getElementById("exam-prefill-help").textContent = confirmedExams.length
      ? "Picking one fills the course, title and date from the confirmed Calendar deadline."
      : "No confirmed midterm or final deadlines in your Calendar yet. Add one in Calendar, or type the exam below.";
  }
  const plans = res.examPlans || [];
  if (!plans.length) {
    examPlansEl.replaceChildren(
      createEl("p", {
        className: "status-text",
        text: "No exam prep plans yet. Pick a course above and make your revision plan.",
      })
    );
    return;
  }
  examPlansEl.replaceChildren(
    ...plans.map((p) =>
      createEl("div", { className: "card stack", style: { background: "var(--bg)" } }, [
        createEl("div", { className: "nav-actions", style: { justifyContent: "space-between" } }, [
          createEl("strong", { text: `${p.courseLabel}, ${p.examTitle}` }),
          createEl("span", { className: "badge", text: `Exam: ${p.examDate}` }),
        ]),
        createEl("p", { text: p.summary, style: { margin: "0", color: "var(--muted)" } }),
        createEl("p", {
          className: "status-text",
          text:
            `Revision progress: ${p.completedDays ?? (p.revisionDays || []).filter((d) => d.done).length} of ` +
            `${p.totalDays ?? (p.revisionDays || []).length} day(s) done` +
            `${p.deadlineId ? ", linked to a confirmed Calendar exam" : ""}.`,
        }),
        createEl(
          "div",
          { className: "stack" },
          (p.revisionDays || []).map((d) =>
            createEl("label", { className: "task" }, [
              createEl("input", {
                attrs: { type: "checkbox", checked: Boolean(d.done) },
                dataset: { revisionPlan: p.id, revisionDay: d.day },
              }),
              createEl("span", { className: "task-text" }, [
                createEl("strong", { text: `Day ${d.day} (${d.date}): ${d.focusTopic}` }),
                createEl("small", { text: (d.activities || []).join(", ") }),
              ]),
            ])
          )
        ),
      ])
    )
  );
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
  setAutomaticPaused(Boolean(ctx.profile.automaticSectionsPaused));

  const courses = ctx.profile.courses || [];
  courseSelect.replaceChildren(
    createOption("", "All enrolled courses"),
    ...courses.map((c) => createOption(c, c))
  );
  const params = new URLSearchParams(window.location.search);
  const preselect = params.get("course");
  if (preselect && courses.includes(preselect)) courseSelect.value = preselect;
  if (params.get("topic")) quizTopic.value = params.get("topic");
  if (params.get("action") === "quiz") {
    document.getElementById("gen-quiz-btn")?.focus();
  }
  renderAiBudget().catch(reportAsyncError);
  if (!automaticPaused) loadWeakTopics().catch(reportAsyncError);

  const twoWeeksOut = new Date(Date.now() + 14 * 86400 * 1000).toISOString().slice(0, 10);
  examDate.value = twoWeeksOut;

  const [quizResult, coverageResult, plansResult] = await Promise.allSettled([
    apiFetch("/api/study/quizzes"),
    cachedApiFetch("/api/study/coverage", 60 * 1000),
    loadExamPlans(),
  ]);
  if (coverageResult.status === "fulfilled") renderCoverage(coverageResult.value);
  else renderCoverageError(coverageResult.reason);
  if (quizResult.status === "fulfilled") {
    renderQuiz((quizResult.value.quizzes || [])[0] || null);
  } else {
    quizStage.replaceChildren(
      createEl("p", { className: "status-text status-error" }, [
        `Could not load your quizzes: ${quizResult.reason?.message || "request failed"}. `,
        createEl("button", {
          className: "btn btn-secondary btn-small",
          text: "Try again",
          attrs: { type: "button" },
          dataset: { quizRetry: "" },
        }),
      ])
    );
    quizStage.querySelector("[data-quiz-retry]")?.addEventListener("click", () => {
      init().catch(reportAsyncError);
    });
  }
  if (plansResult.status === "rejected") {
    examPlansEl.replaceChildren(
      createEl("p", { className: "status-text status-error" }, [
        `Could not load your revision plans: ${plansResult.reason?.message || "request failed"}. `,
        createEl("button", {
          className: "btn btn-secondary btn-small",
          text: "Try again",
          attrs: { type: "button" },
          dataset: { plansRetry: "" },
        }),
      ])
    );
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
    if ((res.sources || []).length) {
      tutorSources.replaceChildren(
        createEl("strong", { text: "Sources:" }),
        ...res.sources.map((s) => {
          const pills = [createEl("span", { className: "pill", text: "Source" })];
          if (s.contributorName && s.visibility !== "private") {
            pills.push(createEl("span", { className: "pill", text: `Shared by ${s.contributorName}` }));
          }
          pills.push(
            createEl("span", {
              className: "pill",
              text:
                s.visibility === "section"
                  ? s.sectionScope === "all"
                    ? "Shared with all sections of this course"
                    : "Shared with my section"
                  : s.visibility === "university" || s.visibility === "public"
                    ? "Shared with university"
                    : "Your material",
            })
          );
          return createEl("div", { className: "source-chip" }, [
            createEl("strong", { text: s.title }),
            ` (${s.courseId || ""}${s.week ? ` • Week ${s.week}` : ""})`,
            createEl("br"),
            createEl("span", { className: "pill-list" }, pills),
            createEl("br"),
            createEl("small", { text: s.excerpt, style: { color: "var(--muted)" } }),
          ]);
        })
      );
    } else {
      tutorSources.replaceChildren(
        createEl("small", { className: "status-text" }, [
          "No specific vault sources matched. ",
          createEl("a", { text: "Add material", attrs: { href: "/vault" } }),
          " for this course and ask again.",
        ])
      );
    }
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
  if (source === "own_primary_key" || source === "own_key") return `Your primary ${provider || "AI"} key${model ? `, ${model}` : ""}`;
  if (source === "own_fallback_key") return `Your fallback ${provider || "AI"} key${model ? `, ${model}` : ""}`;
  if (source === "platform_privacy") return "lockedin platform AI, used for privacy with other students' data";
  if (source === "platform_fallback") return "lockedin fallback, your keys could not be used";
  return "lockedin platform AI";
}

function renderAssistantKeyStatus(status) {
  if (!assistantKeyStatus || !status) return;
  const primary = status.connected
    ? `Your primary ${status.providerLabel || status.provider} key ending ${status.last4} (${status.model}) answers first.`
    : "";
  const fallback = status.fallbackConnected
    ? ` Your fallback ${status.fallback.providerLabel || status.fallback.provider} key ending ${status.fallback.last4} (${status.fallback.model}) answers if the primary cannot.`
    : "";
  assistantKeyStatus.textContent = status.anyConnected
    ? `${primary}${fallback} lockedin platform AI is the last fallback. Usage counts against your provider accounts.`
    : "lockedin platform AI answers. Connect your own key in Profile to use your provider quota first.";
  if (assistantPrompts && status.suggestedPrompts) {
    renderAssistantPrompts(status.suggestedPrompts);
  }
}

function renderAssistantPrompts(prompts) {
  if (!assistantPrompts) return;
  assistantPrompts.replaceChildren(
    ...prompts.map((prompt) =>
      createEl("button", {
        className: "btn btn-secondary btn-small",
        text: prompt,
        attrs: { type: "button" },
        dataset: { assistantPrompt: prompt },
      })
    )
  );
  assistantPrompts.querySelectorAll("[data-assistant-prompt]").forEach((btn) => {
    btn.addEventListener("click", () => {
      assistantInput.value = btn.dataset.assistantPrompt;
      assistantInput.focus();
    });
  });
}

function renderAssistantMessages(messages) {
  if (!assistantMessages) return;
  if (!messages?.length) {
    assistantMessages.replaceChildren(
      createEl("p", {
        className: "status-text",
        text: "Ask about your material, deadlines or what to study first.",
      })
    );
    return;
  }
  assistantMessages.replaceChildren(
    ...messages.map((m) => {
      const children = [
        createEl("strong", { text: m.role === "user" ? "You" : "Assistant" }),
        createEl("br"),
        String(m.content ?? ""),
      ];
      if (m.role === "assistant" && m.llmSource) {
        children.push(
          createEl("br"),
          createEl("span", {
            className: "pill",
            text: llmSourceLabel(m.llmSource, m.llmProvider, m.llmModel),
          })
        );
      }
      for (const src of m.sources || []) {
        children.push(
          createEl("div", { className: "source-chip" }, [
            createEl("strong", { text: src.title }),
            ` (${src.courseId || ""}${src.week ? `, Week ${src.week}` : ""})`,
            createEl("br"),
            createEl("small", { text: src.excerpt || "" }),
          ])
        );
      }
      return createEl(
        "div",
        { className: `assistant-message ${m.role === "user" ? "is-user" : "is-assistant"}` },
        children
      );
    })
  );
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
  assistantConversations.replaceChildren(
    createOption("", "New conversation"),
    ...(res.conversations || []).map((c) =>
      createOption(c.id, `${c.title} (${c.messageCount} messages)`)
    )
  );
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
  if (assistantMessages.querySelector(".status-text")) assistantMessages.replaceChildren();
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
    if ((res.suggestedFollowUps || []).length && assistantPrompts) {
      renderAssistantPrompts(res.suggestedFollowUps);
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
