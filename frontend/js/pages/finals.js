import { apiFetch, cachedApiFetch } from "../lib/api.js?v=20270101-2";
import { requireAuth } from "../lib/guard.js?v=20270101-2";
import { bindTopbarActions, createEl, initTheme, showToast } from "../lib/ui.js?v=20270101-2";

initTheme();
bindTopbarActions();

const state = {
  data: null,
  search: "",
  filter: "all",
  course: "all",
  expanded: new Set(),
  lastTicked: null,
};

function percent(done, total) {
  return total ? Math.round((done / total) * 100) : 0;
}

function examLabel(course) {
  if (!course?.examAt) return "";
  const when = new Date(course.examAt);
  const date = new Intl.DateTimeFormat("en-GB", {
    weekday: "short", day: "numeric", month: "short", timeZone: "Asia/Karachi",
  }).format(when);
  const time = new Intl.DateTimeFormat("en-US", {
    hour: "numeric", minute: "2-digit", hour12: true, timeZone: "Asia/Karachi",
  }).format(when);
  return `${date}, ${time}`;
}

function paperBadge(course) {
  if (!course?.examAt) return "";
  if (course.paperDone) return "Paper done";
  if (course.daysUntil === 0) return "Paper today";
  if (course.daysUntil === 1) return "Tomorrow";
  return `In ${course.daysUntil} days`;
}

function countdownText(data) {
  const paper = data.nextPaper;
  if (!paper) return "Finals complete";
  if (paper.daysUntil === 0) return `${paper.courseTitle} paper today`;
  if (paper.daysUntil === 1) return `${paper.courseTitle} tomorrow`;
  return `${paper.courseTitle} in ${paper.daysUntil} days`;
}

function paceText(data) {
  const paper = data.nextPaper;
  if (!paper) return "Every paper is done. Keep the material for revision.";
  if (paper.remainingTopics === 0) {
    return `${paper.courseTitle} topics are all ticked. Revise with its assessment before the paper.`;
  }
  if (paper.daysUntil === 0) {
    return `Paper today. Revise your ${paper.remainingTopics} remaining ${paper.courseTitle} topics and take its assessment.`;
  }
  const perDay = Math.ceil(paper.remainingTopics / paper.daysUntil);
  return `${paper.remainingTopics} ${paper.courseTitle} topics left before the paper. About ${perDay} a day gets you there.`;
}

function progressBar(done, total, label) {
  const pct = percent(done, total);
  return createEl("div", { className: "finals-progress" }, [
    createEl("div", {
      className: "finals-progress-track",
      attrs: { role: "progressbar", "aria-label": label, "aria-valuenow": String(pct), "aria-valuemin": "0", "aria-valuemax": "100" },
    }, [createEl("div", { className: "finals-progress-fill", style: { width: `${pct}%` } })]),
    createEl("span", { className: "status-text", text: `${done}/${total} (${pct}%)` }),
  ]);
}

function miniRing(done, total, label) {
  const pct = percent(done, total);
  return createEl("span", {
    className: "finals-mini-ring",
    attrs: { role: "img", "aria-label": `${label}: ${pct} percent done` },
    style: { background: `conic-gradient(var(--accent) ${pct * 3.6}deg, var(--surface-2) 0deg)` },
  }, [createEl("span", { text: `${pct}%` })]);
}

async function openMaterial(itemId) {
  try {
    const data = await apiFetch(`/api/finals-prep/material/${encodeURIComponent(itemId)}/download-url`);
    window.open(data.url, "_blank", "noopener");
  } catch (err) {
    showToast(err?.message || "Could not open that material.", "error");
  }
}

function materialButton(item) {
  const btn = createEl("button", {
    className: "finals-material-chip",
    attrs: {
      type: "button",
      title: item.fileName || item.title,
      "aria-label": `Open material: ${item.title}`,
    },
  }, [
    createEl("span", { className: "finals-material-icon", text: "Open", attrs: { "aria-hidden": "true" } }),
    createEl("span", { className: "finals-material-title", text: item.title }),
  ]);
  btn.addEventListener("click", () => void openMaterial(item.id));
  return btn;
}

function recompute() {
  const data = state.data;
  data.doneTopics = 0;
  data.totalTopics = 0;
  data.nextTopic = null;
  for (const course of data.courses) {
    course.doneCount = course.topics.filter((topic) => topic.done).length;
    course.topicCount = course.topics.length;
    data.doneTopics += course.doneCount;
    data.totalTopics += course.topicCount;
    if (!data.nextTopic && !course.paperDone) {
      const next = course.topics.find((topic) => !topic.done);
      if (next) {
        data.nextTopic = {
          courseCode: course.code,
          courseTitle: course.title,
          topicId: next.id,
          topicTitle: next.title,
        };
      }
    }
  }
  const upcoming = data.courses.find((course) => course.examAt && !course.paperDone);
  data.nextPaper = upcoming
    ? {
        courseCode: upcoming.code,
        courseTitle: upcoming.title,
        examAt: upcoming.examAt,
        daysUntil: upcoming.daysUntil,
        topicCount: upcoming.topicCount,
        doneCount: upcoming.doneCount,
        remainingTopics: upcoming.topicCount - upcoming.doneCount,
      }
    : null;
  data.finalsComplete = !upcoming && data.courses.length > 0;
}

function topicMatches(topic) {
  if (state.filter === "remaining" && topic.done) return false;
  if (state.filter === "done" && !topic.done) return false;
  if (!state.search) return true;
  const haystack = `${topic.title} ${topic.section || ""} ${(topic.detail || []).join(" ")}`.toLowerCase();
  return state.search.split(/\s+/).every((word) => haystack.includes(word));
}

function jumpToNext() {
  const next = state.data?.nextTopic;
  if (!next) return;
  state.course = "all";
  state.filter = "all";
  state.search = "";
  const searchInput = document.getElementById("finals-search");
  if (searchInput) searchInput.value = "";
  state.expanded.add(next.courseCode);
  renderAll();
  requestAnimationFrame(() => {
    const row = document.getElementById(`topic-${next.topicId}`);
    if (!row) return;
    row.scrollIntoView({ behavior: "smooth", block: "center" });
    row.classList.add("is-highlighted");
    row.querySelector("input[type='checkbox']")?.focus({ preventScroll: true });
    window.setTimeout(() => row.classList.remove("is-highlighted"), 2200);
  });
}

function renderHero() {
  const data = state.data;
  const overall = document.getElementById("finals-overall");
  const pct = percent(data.doneTopics, data.totalTopics);
  const countdown = countdownText(data);
  const remaining = data.totalTopics - data.doneTopics;

  const nextBtn = createEl("button", {
    className: "btn btn-primary",
    text: data.nextTopic ? "Jump to next topic" : "Revise assessments",
    attrs: { type: "button" },
  });
  nextBtn.addEventListener("click", () => {
    if (data.nextTopic) jumpToNext();
    else document.getElementById("finals-courses")?.scrollIntoView({ behavior: "smooth" });
  });

  overall.replaceChildren(
    createEl("div", { className: "finals-hero" }, [
      createEl("div", {
        className: "finals-hero-ring",
        attrs: { role: "img", "aria-label": `Overall progress ${pct} percent, ${data.doneTopics} of ${data.totalTopics} topics done` },
        style: { background: `conic-gradient(var(--accent) ${pct * 3.6}deg, var(--surface-2) 0deg)` },
      }, [
        createEl("div", { className: "finals-hero-ring-center" }, [
          createEl("strong", { text: `${pct}%` }),
          createEl("span", { text: `${data.doneTopics} of ${data.totalTopics}` }),
        ]),
      ]),
      createEl("div", { className: "finals-hero-copy" }, [
        createEl("span", { className: "finals-countdown", text: countdown }),
        createEl("p", { className: "finals-hero-next" }, [
          data.nextTopic
            ? `Next: ${data.nextTopic.courseCode} - ${data.nextTopic.topicTitle}`
            : "Every topic is ticked. Revise with the assessments.",
        ]),
        createEl("p", { className: "status-text", text: paceText(data) }),
        createEl("p", {
          className: "status-text",
          text: remaining
            ? `${remaining} topics left across ${data.courses.length} courses.`
            : "All topics complete.",
        }),
        progressBar(data.doneTopics, data.totalTopics, "Overall Finals Prep progress"),
      ]),
      nextBtn,
    ])
  );
}

function renderToolbar() {
  const tabs = document.getElementById("finals-course-tabs");
  const allBtn = createEl("button", {
    className: `finals-tab${state.course === "all" ? " is-active" : ""}`,
    text: "All courses",
    attrs: { type: "button", "aria-pressed": String(state.course === "all") },
  });
  allBtn.addEventListener("click", () => { state.course = "all"; renderAll(); });
  tabs.replaceChildren(
    allBtn,
    ...state.data.courses.map((course) => {
      const btn = createEl("button", {
        className: `finals-tab${state.course === course.code ? " is-active" : ""}${course.paperDone ? " is-paper-done" : ""}${state.data.nextPaper?.courseCode === course.code ? " is-next-paper" : ""}`,
        attrs: { type: "button", "aria-pressed": String(state.course === course.code), title: `${course.title}. Paper ${examLabel(course)}. ${paperBadge(course)}` },
      }, [
        createEl("strong", { text: course.code }),
        createEl("span", { text: examLabel(course) }),
        createEl("span", { text: course.paperDone ? "Paper done" : `${percent(course.doneCount, course.topicCount)}%` }),
      ]);
      btn.addEventListener("click", () => {
        state.course = course.code;
        state.expanded.add(course.code);
        renderAll();
        document.getElementById(`course-${course.code}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
      });
      return btn;
    })
  );

  document.querySelectorAll("[data-finals-filter]").forEach((btn) => {
    const active = btn.dataset.finalsFilter === state.filter;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-pressed", String(active));
  });
}

function topicRow(course, topic, materialById) {
  const checkbox = createEl("input", {
    attrs: { type: "checkbox", "aria-label": `Mark done: ${topic.title}` },
  });
  checkbox.checked = Boolean(topic.done);
  checkbox.addEventListener("change", async () => {
    const wanted = checkbox.checked;
    checkbox.disabled = true;
    try {
      await apiFetch(`/api/finals-prep/topics/${encodeURIComponent(topic.id)}/toggle`, {
        method: "POST",
        body: JSON.stringify({ done: wanted }),
      });
      topic.done = wanted;
      state.lastTicked = topic.id;
      recompute();
      const scrollY = window.scrollY;
      renderAll();
      window.scrollTo({ top: scrollY });
      document.querySelector(`#topic-${CSS.escape(topic.id)} input[type='checkbox']`)?.focus({ preventScroll: true });
      if (wanted) showToast("Topic done. Keep going.");
    } catch (err) {
      checkbox.checked = !wanted;
      checkbox.disabled = false;
      showToast(err?.message || "Could not save that tick.", "error");
    }
  });

  const body = [
    createEl("span", {
      className: topic.done ? "finals-topic-title finals-done" : "finals-topic-title",
      text: `${topic.order}. ${topic.title}`,
    }),
  ];
  if (topic.section) body.push(createEl("span", { className: "badge", text: topic.section }));
  if (topic.detail?.length) {
    body.push(createEl("details", { className: "finals-topic-detail" }, [
      createEl("summary", { text: `What to cover (${topic.detail.length} points)` }),
      createEl("ul", {}, topic.detail.map((line) => createEl("li", { text: line }))),
    ]));
  }
  const linked = (topic.materialIds || []).map((id) => materialById.get(id)).filter(Boolean);
  if (linked.length) {
    body.push(createEl("div", { className: "finals-topic-material" }, [
      createEl("span", { className: "status-text finals-material-label", text: "Material" }),
      ...linked.map(materialButton),
    ]));
  }

  return createEl("li", {
    className: `finals-topic${topic.done ? " is-done" : ""}${state.lastTicked === topic.id ? " just-ticked" : ""}`,
    attrs: { id: `topic-${topic.id}` },
  }, [
    createEl("label", { className: "finals-topic-label" }, [checkbox]),
    createEl("div", { className: "stack finals-topic-body" }, body),
    createEl("span", { className: "finals-topic-check", text: topic.done ? "Done" : "", attrs: { "aria-hidden": "true" } }),
  ]);
}

function openQuiz(course) {
  const dialog = document.getElementById("finals-quiz-dialog");
  const box = document.getElementById("finals-quiz-content");
  const answers = new Array(course.questions.length).fill(null);
  let index = 0;
  let submitted = null;

  function renderQuestion() {
    const question = course.questions[index];
    const answered = answers.filter((answer) => answer !== null).length;
    const options = question.options.map((option, optionIndex) => {
      const radio = createEl("input", {
        attrs: { type: "radio", name: "finals-quiz-option", value: String(optionIndex) },
      });
      radio.checked = answers[index] === optionIndex;
      radio.addEventListener("change", () => { answers[index] = optionIndex; renderQuestion(); });
      return createEl("label", {
        className: `finals-quiz-option${answers[index] === optionIndex ? " is-selected" : ""}`,
      }, [radio, createEl("span", { text: option })]);
    });

    const prevBtn = createEl("button", { className: "btn btn-secondary", text: "Previous", attrs: { type: "button" } });
    prevBtn.disabled = index === 0;
    prevBtn.addEventListener("click", () => { index -= 1; renderQuestion(); });

    const isLast = index === course.questions.length - 1;
    const nextBtn = createEl("button", {
      className: "btn btn-primary",
      text: isLast ? "Submit assessment" : "Next",
      attrs: { type: "button" },
    });
    nextBtn.addEventListener("click", async () => {
      if (!isLast) { index += 1; renderQuestion(); return; }
      nextBtn.disabled = true;
      nextBtn.textContent = "Scoring...";
      try {
        submitted = await apiFetch(`/api/finals-prep/quiz/${encodeURIComponent(course.code)}`, {
          method: "POST",
          body: JSON.stringify({ answers }),
        });
        course.quizAttempt = {
          score: submitted.score,
          total: submitted.total,
          bestScore: Math.max(course.quizAttempt?.bestScore || 0, submitted.score),
          attempts: (course.quizAttempt?.attempts || 0) + 1,
        };
        renderResults();
        renderCourses();
      } catch (err) {
        showToast(err?.message || "Could not score the assessment.", "error");
        nextBtn.disabled = false;
        nextBtn.textContent = "Submit assessment";
      }
    });

    const closeBtn = createEl("button", { className: "btn btn-ghost btn-small", text: "Close", attrs: { type: "button" } });
    closeBtn.addEventListener("click", () => dialog.close());

    box.replaceChildren(
      createEl("div", { className: "finals-quiz-head" }, [
        createEl("div", {}, [
          createEl("p", { className: "finals-quiz-kicker", text: `${course.code} assessment` }),
          createEl("h2", { text: `Question ${index + 1} of ${course.questions.length}` }),
        ]),
        closeBtn,
      ]),
      createEl("div", { className: "finals-progress-track", attrs: { role: "progressbar", "aria-label": "Assessment progress", "aria-valuenow": String(Math.round(((index + 1) / course.questions.length) * 100)), "aria-valuemin": "0", "aria-valuemax": "100" } }, [
        createEl("div", { className: "finals-progress-fill", style: { width: `${((index + 1) / course.questions.length) * 100}%` } }),
      ]),
      createEl("p", { className: "status-text", text: `${answered} of ${course.questions.length} answered. You can go back and change answers.` }),
      createEl("fieldset", { className: "finals-question" }, [
        createEl("legend", { text: question.question }),
        ...options,
      ]),
      createEl("div", { className: "finals-quiz-actions" }, [prevBtn, nextBtn])
    );
  }

  function renderResults() {
    const closeBtn = createEl("button", { className: "btn btn-primary", text: "Done", attrs: { type: "button" } });
    closeBtn.addEventListener("click", () => dialog.close());
    const retryBtn = createEl("button", { className: "btn btn-secondary", text: "Retake", attrs: { type: "button" } });
    retryBtn.addEventListener("click", () => openQuiz(course));
    box.replaceChildren(
      createEl("p", { className: "finals-quiz-kicker", text: `${course.code} assessment` }),
      createEl("h2", { className: "finals-score", text: `Score: ${submitted.score} of ${submitted.total}` }),
      createEl("div", { className: "stack finals-quiz-results" },
        submitted.results.map((entry, qi) => createEl("div", {
          className: `finals-result ${entry.correct ? "finals-correct" : "finals-wrong"}`,
        }, [
          createEl("strong", { text: `${qi + 1}. ${entry.correct ? "Correct" : "Not quite"}` }),
          createEl("p", { text: course.questions[qi].question }),
          createEl("p", {
            className: "status-text",
            text: `${entry.correct ? "" : `Correct answer: ${course.questions[qi].options[entry.answerIndex]}. `}${entry.explanation}`,
          }),
        ]))
      ),
      createEl("div", { className: "finals-quiz-actions" }, [retryBtn, closeBtn])
    );
    box.scrollTop = 0;
  }

  renderQuestion();
  if (!dialog.open) dialog.showModal();
}

function quizSection(course) {
  const attempt = course.quizAttempt;
  const startBtn = createEl("button", {
    className: "btn btn-primary btn-small",
    text: attempt ? "Retake assessment" : "Start assessment",
    attrs: { type: "button" },
  });
  startBtn.addEventListener("click", () => openQuiz(course));
  return createEl("div", { className: "finals-quiz" }, [
    createEl("div", {}, [
      createEl("h3", { text: "Assessment" }),
      createEl("p", {
        className: "status-text",
        text: attempt
          ? `${course.questions.length} challenging questions. Last score: ${attempt.score} of ${attempt.total}. Best: ${attempt.bestScore} of ${attempt.total}. Attempts: ${attempt.attempts}.`
          : `${course.questions.length} challenging questions.`,
      }),
    ]),
    startBtn,
  ]);
}

function courseCard(course) {
  const materialById = new Map(course.material.map((item) => [item.id, item]));
  const visibleTopics = course.topics.filter(topicMatches);
  const searching = Boolean(state.search) || state.filter !== "all";
  const expanded = searching ? visibleTopics.length > 0 : state.expanded.has(course.code);

  const toggleBtn = createEl("button", {
    className: "finals-course-toggle",
    attrs: {
      type: "button",
      "aria-expanded": String(expanded),
      "aria-label": `${expanded ? "Collapse" : "Expand"} ${course.code}`,
    },
    text: expanded ? "Collapse" : "Expand",
  });
  toggleBtn.addEventListener("click", () => {
    if (state.expanded.has(course.code)) state.expanded.delete(course.code);
    else state.expanded.add(course.code);
    renderCourses();
  });

  const headerChildren = [
    miniRing(course.doneCount, course.topicCount, course.code),
    createEl("div", { className: "finals-course-title" }, [
      createEl("h2", { text: `${course.code} - ${course.title}` }),
      createEl("p", { className: "status-text", text: `${course.doneCount} of ${course.topicCount} topics done` }),
      course.examAt
        ? createEl("p", { className: "finals-exam-line" }, [
            createEl("span", { className: `badge finals-exam-badge${course.paperDone ? " is-paper-done" : ""}`, text: paperBadge(course) }),
            createEl("span", { text: `Paper ${examLabel(course)}` }),
          ])
        : createEl("span", {}),
    ]),
  ];
  if (course.provisional) headerChildren.push(createEl("span", { className: "badge", text: "Provisional list" }));
  headerChildren.push(toggleBtn);

  const children = [
    createEl("div", { className: "finals-course-head" }, headerChildren),
    progressBar(course.doneCount, course.topicCount, `${course.code} progress`),
  ];

  if (expanded) {
    const body = [];
    if (course.note) body.push(createEl("p", { className: "status-text", text: course.note }));
    if (course.material.length) {
      body.push(createEl("div", { className: "stack" }, [
        createEl("h3", { text: `Shared material (${course.material.length})` }),
        createEl("div", { className: "finals-material-list" }, course.material.map(materialButton)),
      ]));
    } else {
      body.push(createEl("p", { className: "status-text", text: "No shared material for this course yet. Topics below still show what to prepare." }));
    }
    body.push(createEl("h3", { text: searching ? `Matching topics (${visibleTopics.length})` : "Topics in order" }));
    if (visibleTopics.length) {
      body.push(createEl("ol", { className: "finals-topics" },
        visibleTopics.map((topic) => topicRow(course, topic, materialById))));
    } else {
      body.push(createEl("p", { className: "status-text", text: "No topics match here." }));
    }
    body.push(quizSection(course));
    children.push(createEl("div", { className: "stack finals-course-body" }, body));
  }

  return createEl("section", {
    className: `card stack finals-course${expanded ? " is-expanded" : ""}${course.paperDone ? " is-paper-done" : ""}${state.data.nextPaper?.courseCode === course.code ? " is-next-paper" : ""}`,
    attrs: { id: `course-${course.code}` },
  }, children);
}

function renderCourses() {
  const coursesBox = document.getElementById("finals-courses");
  const visibleCourses = state.data.courses.filter((course) => {
    if (state.course !== "all" && course.code !== state.course) return false;
    if ((state.search || state.filter !== "all") && !course.topics.some(topicMatches)) return false;
    return true;
  });
  const count = document.getElementById("finals-result-count");
  if (state.search || state.filter !== "all" || state.course !== "all") {
    const topicCount = visibleCourses.reduce(
      (sum, course) => sum + course.topics.filter(topicMatches).length, 0
    );
    count.textContent = `${topicCount} topic${topicCount === 1 ? "" : "s"} shown`;
  } else {
    count.textContent = `${state.data.totalTopics} topics, ${state.data.courses.length} courses`;
  }

  if (!visibleCourses.length) {
    const clearBtn = createEl("button", { className: "btn btn-secondary", text: "Clear search and filters", attrs: { type: "button" } });
    clearBtn.addEventListener("click", clearFilters);
    coursesBox.replaceChildren(createEl("section", { className: "card stack finals-empty" }, [
      createEl("h2", { text: "Nothing matches" }),
      createEl("p", { className: "status-text", text: "Try a shorter search, or clear the filters to see every topic." }),
      clearBtn,
    ]));
    return;
  }
  coursesBox.replaceChildren(...visibleCourses.map(courseCard));
}

function clearFilters() {
  state.search = "";
  state.filter = "all";
  state.course = "all";
  const searchInput = document.getElementById("finals-search");
  if (searchInput) searchInput.value = "";
  renderAll();
}

function renderAll() {
  renderHero();
  renderToolbar();
  renderCourses();
}

function bindToolbar() {
  const searchInput = document.getElementById("finals-search");
  searchInput?.addEventListener("input", () => {
    state.search = searchInput.value.trim().toLowerCase();
    renderToolbar();
    renderCourses();
  });
  document.querySelectorAll("[data-finals-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.filter = btn.dataset.finalsFilter;
      renderAll();
    });
  });
  document.getElementById("finals-expand-all")?.addEventListener("click", () => {
    state.data.courses.forEach((course) => state.expanded.add(course.code));
    renderCourses();
  });
  document.getElementById("finals-collapse-all")?.addEventListener("click", () => {
    state.expanded.clear();
    renderCourses();
  });
  const dialog = document.getElementById("finals-quiz-dialog");
  dialog?.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
}

async function load() {
  const subtitle = document.getElementById("finals-subtitle");
  const coursesBox = document.getElementById("finals-courses");
  try {
    state.data = await cachedApiFetch("/api/finals-prep", 60 * 1000);
  } catch (err) {
    subtitle.textContent = err?.message || "Finals Prep could not be loaded.";
    document.getElementById("finals-toolbar")?.setAttribute("hidden", "");
    document.getElementById("finals-toolbar-rest")?.setAttribute("hidden", "");
    coursesBox.replaceChildren(createEl("section", { className: "card stack" }, [
      createEl("p", { className: "status-text", text: "Finals Prep is not available for your account. If this looks wrong, check your degree and semester in Profile." }),
      createEl("a", { className: "btn btn-secondary", text: "Open Profile", attrs: { href: "/profile" } }),
    ]));
    return;
  }
  subtitle.textContent = state.data.subtitle;
  recompute();
  const hashCourse = decodeURIComponent(window.location.hash.replace("#course-", ""));
  if (state.data.courses.some((course) => course.code === hashCourse)) {
    state.expanded.add(hashCourse);
  } else if (state.data.nextTopic) {
    state.expanded.add(state.data.nextTopic.courseCode);
  } else if (state.data.courses[0]) {
    state.expanded.add(state.data.courses[0].code);
  }
  renderAll();
  if (hashCourse) {
    requestAnimationFrame(() => {
      document.getElementById(`course-${hashCourse}`)?.scrollIntoView({ block: "start" });
    });
  }
}

async function init() {
  const ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;
  bindToolbar();
  await load();
}

void init();
