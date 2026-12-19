import { apiFetch } from "../lib/api.js?v=20261219-1";
import { requireAuth } from "../lib/guard.js?v=20261219-1";
import { bindTopbarActions, createEl, initTheme, showToast } from "../lib/ui.js?v=20261219-1";

initTheme();
bindTopbarActions();

function progressBar(done, total, label) {
  const pct = total ? Math.round((done / total) * 100) : 0;
  return createEl("div", { className: "finals-progress" }, [
    createEl("div", {
      className: "finals-progress-track",
      attrs: { role: "progressbar", "aria-label": label, "aria-valuenow": String(pct), "aria-valuemin": "0", "aria-valuemax": "100" },
    }, [createEl("div", { className: "finals-progress-fill", style: { width: `${pct}%` } })]),
    createEl("span", { className: "status-text", text: `${done} of ${total} topics done (${pct}%)` }),
  ]);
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
    className: "btn btn-secondary btn-small finals-material-btn",
    text: item.title,
    attrs: { type: "button", title: item.fileName || item.title },
  });
  btn.addEventListener("click", () => openMaterial(item.id));
  return btn;
}

function topicRow(topic, materialById, onToggle) {
  const checkbox = createEl("input", {
    attrs: { type: "checkbox", "aria-label": `Mark done: ${topic.title}` },
  });
  checkbox.checked = Boolean(topic.done);
  checkbox.addEventListener("change", () => onToggle(topic, checkbox));

  const body = [
    createEl("span", { className: topic.done ? "finals-topic-title finals-done" : "finals-topic-title", text: `${topic.order}. ${topic.title}` }),
  ];
  if (topic.section) body.push(createEl("span", { className: "badge", text: topic.section }));
  if (topic.detail?.length) {
    const details = createEl("details", { className: "finals-topic-detail" }, [
      createEl("summary", { text: "What to cover" }),
      createEl("ul", {}, topic.detail.map((line) => createEl("li", { text: line }))),
    ]);
    body.push(details);
  }
  const linked = (topic.materialIds || []).map((id) => materialById.get(id)).filter(Boolean);
  if (linked.length) {
    body.push(createEl("div", { className: "finals-topic-material" }, [
      createEl("span", { className: "status-text", text: "Material: " }),
      ...linked.map(materialButton),
    ]));
  }
  return createEl("li", { className: "finals-topic" }, [
    createEl("label", { className: "finals-topic-label" }, [checkbox]),
    createEl("div", { className: "stack finals-topic-body" }, body),
  ]);
}

function quizSection(course) {
  const wrap = createEl("div", { className: "stack finals-quiz" });
  const attempt = course.quizAttempt;
  const status = createEl("p", {
    className: "status-text",
    text: attempt
      ? `Last score: ${attempt.score} of ${attempt.total}. Best: ${attempt.bestScore} of ${attempt.total}. Attempts: ${attempt.attempts}.`
      : `${course.questions.length} questions, prepared once for every BSAI semester 5 student. No AI runs when you take it.`,
  });
  const startBtn = createEl("button", { className: "btn btn-primary btn-small", text: attempt ? "Retake assessment" : "Start assessment", attrs: { type: "button" } });
  const stage = createEl("div", { className: "stack" });
  wrap.append(createEl("h3", { text: "Assessment" }), status, startBtn, stage);

  startBtn.addEventListener("click", () => {
    startBtn.hidden = true;
    const answers = new Array(course.questions.length).fill(null);
    const resultBox = createEl("div", { className: "stack" });
    const submitBtn = createEl("button", { className: "btn btn-primary", text: "Submit assessment", attrs: { type: "button" } });
    const questionEls = course.questions.map((question, qi) => {
      const options = question.options.map((option, oi) => {
        const radio = createEl("input", { attrs: { type: "radio", name: `${course.code}-q${qi}`, value: String(oi) } });
        radio.addEventListener("change", () => { answers[qi] = oi; });
        return createEl("label", { className: "finals-option" }, [radio, createEl("span", { text: option })]);
      });
      return createEl("fieldset", { className: "finals-question" }, [
        createEl("legend", { text: `${qi + 1}. ${question.question}` }),
        ...options,
        createEl("p", { className: "status-text finals-explanation", attrs: { hidden: "" } }),
      ]);
    });
    submitBtn.addEventListener("click", async () => {
      submitBtn.disabled = true;
      try {
        const result = await apiFetch(`/api/finals-prep/quiz/${encodeURIComponent(course.code)}`, {
          method: "POST",
          body: JSON.stringify({ answers }),
        });
        result.results.forEach((entry, qi) => {
          const explanation = questionEls[qi].querySelector(".finals-explanation");
          explanation.hidden = false;
          explanation.textContent = `${entry.correct ? "Correct." : `Correct answer: ${course.questions[qi].options[entry.answerIndex]}.`} ${entry.explanation}`;
          questionEls[qi].classList.add(entry.correct ? "finals-correct" : "finals-wrong");
        });
        resultBox.replaceChildren(
          createEl("p", { className: "finals-score", text: `Score: ${result.score} of ${result.total}` }),
        );
        status.textContent = `Last score: ${result.score} of ${result.total}.`;
        showToast(`Assessment scored: ${result.score} of ${result.total}.`);
      } catch (err) {
        showToast(err?.message || "Could not score the assessment.", "error");
        submitBtn.disabled = false;
      }
    });
    stage.replaceChildren(...questionEls, submitBtn, resultBox);
  });
  return wrap;
}

function courseCard(course, refresh) {
  const materialById = new Map(course.material.map((item) => [item.id, item]));
  const header = [
    createEl("h2", { text: `${course.code} - ${course.title}` }),
  ];
  if (course.provisional) header.push(createEl("span", { className: "badge", text: "Provisional list" }));
  const children = [
    createEl("div", { className: "finals-course-head" }, header),
    createEl("p", { className: "status-text", text: course.note }),
    progressBar(course.doneCount, course.topicCount, `${course.code} progress`),
  ];
  if (course.material.length) {
    children.push(createEl("div", { className: "stack" }, [
      createEl("h3", { text: `Shared material (${course.material.length})` }),
      createEl("div", { className: "finals-material-list" }, course.material.map(materialButton)),
    ]));
  } else {
    children.push(createEl("p", { className: "status-text", text: "No shared material for this course yet. Topics below still show what to prepare." }));
  }
  children.push(createEl("h3", { text: "Topics in order" }));
  children.push(createEl("ol", { className: "finals-topics" },
    course.topics.map((topic) => topicRow(topic, materialById, async (t, checkbox) => {
      checkbox.disabled = true;
      try {
        await apiFetch(`/api/finals-prep/topics/${encodeURIComponent(t.id)}/toggle`, {
          method: "POST",
          body: JSON.stringify({ done: checkbox.checked }),
        });
        await refresh();
      } catch (err) {
        checkbox.checked = !checkbox.checked;
        checkbox.disabled = false;
        showToast(err?.message || "Could not save that tick.", "error");
      }
    }))));
  children.push(quizSection(course));
  return createEl("section", { className: "card stack", attrs: { id: `course-${course.code}` } }, children);
}

async function load() {
  const subtitle = document.getElementById("finals-subtitle");
  const overall = document.getElementById("finals-overall");
  const coursesBox = document.getElementById("finals-courses");
  let data;
  try {
    data = await apiFetch("/api/finals-prep");
  } catch (err) {
    subtitle.textContent = err?.message || "Finals Prep could not be loaded.";
    coursesBox.replaceChildren(createEl("section", { className: "card stack" }, [
      createEl("p", { className: "status-text", text: "Finals Prep is prepared for DUET BSAI semester 5 students. If that is you and this looks wrong, check your degree and semester in Profile." }),
      createEl("a", { className: "btn btn-secondary", text: "Open Profile", attrs: { href: "/profile" } }),
    ]));
    return;
  }
  subtitle.textContent = data.subtitle;
  const overallChildren = [progressBar(data.doneTopics, data.totalTopics, "Overall Finals Prep progress")];
  if (data.nextTopic) {
    overallChildren.push(createEl("p", { className: "status-text" }, [
      "Next topic: ",
      createEl("a", {
        text: `${data.nextTopic.courseCode} - ${data.nextTopic.topicTitle}`,
        attrs: { href: `#course-${data.nextTopic.courseCode}` },
      }),
    ]));
  } else {
    overallChildren.push(createEl("p", { className: "status-text", text: "Every topic is ticked. Revise with the assessments below." }));
  }
  overall.replaceChildren(...overallChildren);
  coursesBox.replaceChildren(...data.courses.map((course) => courseCard(course, load)));
}

async function init() {
  const ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;
  await load();
}

void init();
