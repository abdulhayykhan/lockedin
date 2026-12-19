import { apiFetch } from "../lib/api.js?v=20261219-17";
import { uploadStudyFile } from "../lib/upload.js?v=20261219-17";
import { requireAuth } from "../lib/guard.js?v=20261219-17";
import { deadlineRowElement, formatDue } from "../lib/format.js?v=20261219-17";
import { renderAiBudget } from "../lib/quota.js?v=20261219-17";
import { bindTopbarActions, createEl, createOption, initTheme, reportAsyncError, showToast } from "../lib/ui.js?v=20261219-17";

initTheme();
bindTopbarActions();

const extractForm = document.getElementById("extract-form");
const announcementInput = document.getElementById("announcement-input");
const screenshotInput = document.getElementById("screenshot-input");
const sectionSelect = document.getElementById("section-select");
const extractBtn = document.getElementById("extract-btn");
const extractedPreview = document.getElementById("extracted-preview");
const extractedList = document.getElementById("extracted-list");
const publishBtn = document.getElementById("publish-btn");
const clearExtractBtn = document.getElementById("clear-extract-btn");
const deadlinesList = document.getElementById("deadlines-list");
const planSummary = document.getElementById("plan-summary");
const planTasks = document.getElementById("plan-tasks");
const rebuildPlanBtn = document.getElementById("rebuild-plan-btn");
const audienceHelp = document.getElementById("audience-help");

let ctx = null;
let pendingDeadlines = [];
let pendingSource = "";
let audiences = [];
let automaticPaused = true;

function setPlanPaused(paused) {
  automaticPaused = Boolean(paused);
  document.getElementById("plan")?.classList.toggle("is-paused-blank", automaticPaused);
  if (rebuildPlanBtn) rebuildPlanBtn.hidden = automaticPaused;
  if (automaticPaused) {
    document.getElementById("clash-card").hidden = true;
    planSummary.textContent = "";
    planTasks.replaceChildren();
  }
}

const DEADLINE_TYPES = ["quiz", "assignment", "presentation", "lab", "midterm", "final", "other"];

function audienceFor(value) {
  return audiences.find((a) => a.audienceKey === value) || null;
}

function canPublishSelected() {
  // Only the approved crUid (or an admin) publishes as confirmed. The server
  // reports this per audience; a self-declared cr role is not enough.
  return Boolean(audienceFor(sectionSelect.value)?.canPublish);
}

function dueInputValue(dueAt) {
  const value = String(dueAt || "");
  if (value.length === 10) return `${value}T09:00`;
  return value.slice(0, 16);
}

const PLAN_RANGE_RE = /\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{1,2}\s+(?:to|through|-|–|—)\s+(?:(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+)?\d{1,2}\b/i;
const PLAN_COUNT_RE = /\b\d+\s+items?\b/i;
const PLAN_DAY_WORDS = String.raw`(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen)`;
const PLAN_DAY_ADJECTIVE_RE = new RegExp(String.raw`\b${PLAN_DAY_WORDS}-day\b`, "gi");
const PLAN_DAY_PLAN_RE = new RegExp(
  String.raw`\b${PLAN_DAY_WORDS}\s+days?(?=\s+(?:study\s+|revision\s+)?plan\b)`,
  "gi"
);
const PLAN_NEXT_DAYS_RE = new RegExp(
  String.raw`\b(next|coming|following)\s+${PLAN_DAY_WORDS}\s+days?\b`,
  "gi"
);
const PLAN_PREFIX_RE = /^(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{1,2}(?:\s+to\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{1,2})?\s*[•·|]\s*\d+\s+items?\.?\s*/i;

function planDateLabel(isoDate) {
  return new Date(`${isoDate}T00:00:00Z`).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
}

function rewritePlanDayCount(text, dayCount) {
  if (dayCount === null) {
    return text
      .replace(PLAN_DAY_ADJECTIVE_RE, "")
      .replace(PLAN_DAY_PLAN_RE, "")
      .replace(PLAN_NEXT_DAYS_RE, "$1 few days")
      .replace(/\s{2,}/g, " ")
      .trim();
  }
  const dayLabel = `${dayCount} day${dayCount === 1 ? "" : "s"}`;
  return text
    .replace(PLAN_DAY_ADJECTIVE_RE, `${dayCount}-day`)
    .replace(PLAN_DAY_PLAN_RE, dayLabel)
    .replace(PLAN_NEXT_DAYS_RE, `$1 ${dayLabel}`);
}

// The stored summary was written when the plan was built. Derive its
// range, day count, and item count from the tasks still shown after
// past days are hidden locally, so a plan built Dec 17 whose first
// remaining task is Dec 18 reads "Dec 18 to Dec 23" and "6-day", not
// the stale 7-day build window.
function planSummaryText(summary, tasks) {
  let text = String(summary || "").trim();
  const dates = tasks
    .map((t) => String(t.date || "").slice(0, 10))
    .filter((d) => /^\d{4}-\d{2}-\d{2}$/.test(d))
    .sort();
  if (!dates.length) {
    text = rewritePlanDayCount(text, null);
    if (!tasks.length) {
      text = text.replace(PLAN_RANGE_RE, "").replace(PLAN_COUNT_RE, "");
      text = text.replace(/\s*[•·|,-]\s*(?=[•·|,.]|$)/g, "").replace(/\s{2,}/g, " ").trim();
      return text.replace(/^[•·|,\s.-]+|[•·|,\s-]+$/g, "") || "No upcoming plan tasks.";
    }
    return text;
  }
  const start = dates[0];
  const end = dates[dates.length - 1];
  const rangeLabel = start === end
    ? planDateLabel(start)
    : `${planDateLabel(start)} to ${planDateLabel(end)}`;
  const countLabel = `${tasks.length} item${tasks.length === 1 ? "" : "s"}`;
  const hadPrefix = PLAN_PREFIX_RE.test(text);
  text = text.replace(PLAN_PREFIX_RE, "");
  if (PLAN_RANGE_RE.test(text)) {
    text = text.replace(PLAN_RANGE_RE, rangeLabel);
  } else if (hadPrefix || !text || text === "No plan generated yet.") {
    text = `${rangeLabel} • ${countLabel}.${text && text !== "No plan generated yet." ? ` ${text}` : ""}`;
  }
  if (PLAN_COUNT_RE.test(text)) text = text.replace(PLAN_COUNT_RE, countLabel);
  const dayCount = Math.round(
    (Date.parse(`${end}T00:00:00Z`) - Date.parse(`${start}T00:00:00Z`)) / 86400000
  ) + 1;
  return rewritePlanDayCount(text, dayCount);
}

function renderExtracted() {
  if (!pendingDeadlines.length) {
    extractedPreview.classList.add("hidden");
    extractedList.replaceChildren();
    return;
  }
  extractedPreview.classList.remove("hidden");
  const sourceEl = document.getElementById("extracted-source");
  if (sourceEl) {
    sourceEl.replaceChildren(
      ...(pendingSource
        ? [createEl("strong", { text: "Source:" }), ` ${pendingSource}`]
        : [])
    );
  }
  const courses = [...new Set([...(ctx?.profile.courses || []),
    ...pendingDeadlines.map((d) => d.courseId || d.courseCode).filter(Boolean), "GENERAL"])];
  const field = (labelText, control) => createEl("div", { className: "form-field" }, [
    createEl("label", { text: labelText, attrs: { for: control.id } }),
    control,
  ]);
  extractedList.replaceChildren(...pendingDeadlines.map((d, idx) => {
    const titleInput = createEl("input", {
      className: "input",
      attrs: { id: `review-title-${idx}`, type: "text", maxlength: "140" },
      dataset: { reviewField: "title", reviewIdx: idx },
    });
    titleInput.value = d.title || "";
    const typeSelect = createEl("select", {
      className: "select",
      attrs: { id: `review-type-${idx}` },
      dataset: { reviewField: "type", reviewIdx: idx },
    }, DEADLINE_TYPES.map((t) => createOption(t, t, d.type === t)));
    const courseSelect = createEl("select", {
      className: "select",
      attrs: { id: `review-course-${idx}` },
      dataset: { reviewField: "courseId", reviewIdx: idx },
    }, courses.map((c) => createOption(c, c, (d.courseId || d.courseCode) === c)));
    const dueInput = createEl("input", {
      className: "input",
      attrs: { id: `review-due-${idx}`, type: "datetime-local" },
      dataset: { reviewField: "dueAt", reviewIdx: idx },
    });
    dueInput.value = dueInputValue(d.dueAt);
    return createEl("li", { className: "card stack", style: { background: "var(--bg)" } }, [
      createEl("div", { className: "grid-2" }, [
        field("Title", titleInput),
        field("Type", typeSelect),
        field("Course", courseSelect),
        field("Due date and time", dueInput),
      ]),
      d.sourceText ? createEl("small", { text: `Source: ${d.sourceText}` }) : null,
      createEl("button", {
        className: "btn btn-ghost btn-small",
        text: "Remove",
        attrs: { type: "button" },
        dataset: { removeIdx: idx },
      }),
    ]);
  }));

  extractedList.querySelectorAll("[data-review-field]").forEach((input) => {
    input.addEventListener("input", () => {
      const item = pendingDeadlines[Number(input.dataset.reviewIdx)];
      if (!item) return;
      item[input.dataset.reviewField] = input.value;
      if (input.dataset.reviewField === "courseId") item.courseCode = input.value;
    });
    input.addEventListener("change", () => {
      const item = pendingDeadlines[Number(input.dataset.reviewIdx)];
      if (item) item[input.dataset.reviewField] = input.value;
    });
  });
  extractedList.querySelectorAll("[data-remove-idx]").forEach((btn) => {
    btn.addEventListener("click", () => {
      pendingDeadlines.splice(Number(btn.dataset.removeIdx), 1);
      renderExtracted();
    });
  });
}

function renderConflicts(conflicts) {
  const card = document.getElementById("conflict-queue-card");
  const list = document.getElementById("conflict-queue");
  if (!card || !list) return;
  card.hidden = !conflicts.length;
  list.replaceChildren(...conflicts.map((c) => createEl(
    "article",
    { className: "card stack", style: { background: "var(--bg)" } },
    [
      createEl("strong", { text: `${c.courseId || ""} ${c.title || "Deadline"}` }),
      createEl("small", {
        text: c.hasCr
          ? `Approved CR: ${c.crName || "your CR"}. ${c.canResolve ? "Pick the official date:" : "Only the CR can pick the official date."}`
          : (c.noCrGuidance || ""),
      }),
      createEl("div", { className: "stack" }, (c.options || []).map((o) =>
        createEl("div", { className: "nav-actions", style: { justifyContent: "space-between" } }, [
          createEl("span", {}, [
            formatDue(o.dueAt).when,
            createEl("br"),
            createEl("small", {
              text: `From ${o.proposerName || "a classmate"}, ${o.confirmations} confirmation(s)${o.confirmedByCr ? ", CR confirmed" : ""}`,
            }),
          ]),
          c.canResolve
            ? createEl("button", {
                className: "btn btn-primary btn-small",
                text: "Make official",
                attrs: { type: "button" },
                dataset: {
                  resolveId: c.id,
                  chosenId: o.deadlineId,
                  chosenDue: o.dueAt,
                  chosenTitle: o.title || c.title || "",
                },
              })
            : null,
        ]))),
    ]
  )));
  list.querySelectorAll("[data-resolve-id]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        const res = await apiFetch(`/api/deadlines/${encodeURIComponent(btn.dataset.resolveId)}/resolve`, {
          method: "POST",
          body: JSON.stringify({
            chosenDueAt: btn.dataset.chosenDue,
            chosenTitle: btn.dataset.chosenTitle,
            chosenDeadlineId: btn.dataset.chosenId,
          }),
        });
        showToast(`Official date set. ${res.membersSynced ?? 0} classmate plan(s) updated.`, "success");
        await loadDeadlinesAndPlan();
      } catch (err) {
        showToast(err.message, "error");
        btn.disabled = false;
      }
    });
  });
}

function renderClash(warnings) {
  const card = document.getElementById("clash-card");
  const list = document.getElementById("clash-warnings");
  if (!card || !list) return;
  card.hidden = !warnings.length;
  list.replaceChildren(...warnings.map((w) =>
    createEl("p", { className: "status-text", text: w.message })));
}

async function loadDeadlinesAndPlan() {
  // Manual deadlines stay available; the automatic weekly plan is
  // not even fetched while paused.
  const [dlResult, planResult] = await Promise.allSettled([
    apiFetch("/api/tracker/deadlines"),
    automaticPaused
      ? Promise.resolve({ plan: { summary: "", tasks: [] }, paused: true })
      : apiFetch("/api/tracker/plan"),
  ]);
  if (dlResult.status === "rejected" && planResult.status === "rejected") {
    deadlinesList.replaceChildren(createEl("li", {
      className: "status-text status-error",
      text: `Could not load deadlines: ${dlResult.reason?.message || "request failed"}.`,
    }));
    planTasks.replaceChildren(createEl("p", {
      className: "status-text status-error",
      text: `Could not load your plan: ${planResult.reason?.message || "request failed"}.`,
    }));
    return;
  }
  const dlRes = dlResult.status === "fulfilled" ? dlResult.value : { deadlines: [], conflicts: [], clashWarnings: [] };
  const planRes = planResult.status === "fulfilled" ? planResult.value : { plan: { summary: "", tasks: [] } };
  if (dlResult.status === "rejected") {
    showToast(`Could not load deadlines: ${dlResult.reason?.message || "request failed"}`, "error");
  }
  if (planResult.status === "rejected") {
    showToast(`Could not load your plan: ${planResult.reason?.message || "request failed"}`, "error");
  }

  audiences = dlRes.audiences || audiences;
  renderConflicts(dlRes.conflicts || []);
  renderClash(automaticPaused ? [] : dlRes.clashWarnings || planRes.plan?.clashWarnings || []);
  updatePublishLabel();
  const deadlines = dlRes.deadlines || [];
  if (!deadlines.length) {
    deadlinesList.replaceChildren(createEl("li", {
      className: "status-text",
      text: "No deadlines yet. Paste a class announcement above to add the first one for your section.",
    }));
  } else {
    deadlinesList.replaceChildren(...deadlines.map((d) => {
      const count = (d.confirmations || []).length;
      const canConfirm = d.status !== "confirmed" && !(d.confirmations || []).includes(ctx.user.uid);
      const statusHelp =
        d.status === "confirmed"
          ? d.confirmedByCr
            ? "Confirmed by your CR."
            : "Confirmed by classmates."
          : d.status === "conflict"
            ? "Two different dates were shared. Your CR picks the right one."
            : "Needs 3 classmates, or your CR, to confirm this date.";
      const extra = [
        createEl("small", {
          text: `${statusHelp} ${count} classmate${count === 1 ? "" : "s"} confirmed`,
        }),
        d.sourceText ? createEl("small", { text: `Source: ${d.sourceText}` }) : null,
        canConfirm
          ? createEl("button", {
              className: "btn btn-secondary btn-small",
              text: "This date is right",
              attrs: { type: "button" },
              dataset: { confirmId: d.id },
            })
          : null,
      ];
      return deadlineRowElement(d, extra);
    }));

    deadlinesList.querySelectorAll("[data-confirm-id]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        try {
          await apiFetch(`/api/deadlines/${encodeURIComponent(btn.dataset.confirmId)}/confirm`, {
            method: "POST",
          });
          showToast("Thanks, your confirmation is counted", "success");
          await loadDeadlinesAndPlan();
        } catch (err) {
          showToast(err.message, "error");
          btn.disabled = false;
        }
      });
    });
  }

  if (automaticPaused) return;
  const plan = planRes.plan || { summary: "", tasks: [] };
  const todayKey = new Date().toLocaleDateString("en-CA");
  const tasks = (plan.tasks || []).filter((t) => !t.date || String(t.date).slice(0, 10) >= todayKey);
  planSummary.textContent = planSummaryText(plan.summary, tasks);
  if (!tasks.length) {
    planTasks.replaceChildren(createEl("p", {
      className: "status-text",
      text: "No plan yet. Add a deadline above, or choose Rebuild my plan.",
    }));
  } else {
    planTasks.replaceChildren(...tasks.map((t) => {
      const checkbox = createEl("input", {
        attrs: { type: "checkbox" },
        dataset: { taskId: t.id },
      });
      checkbox.checked = Boolean(t.done);
      return createEl("label", { className: "task" }, [
        checkbox,
        createEl("span", { className: "task-text" }, [
          createEl("strong", { text: t.title }),
          createEl("small", {
            text: `${formatDue(t.date).when}, ${t.durationMins} min${t.priority === "high" ? ", high priority" : ""}${t.source === "group" ? ", group task" : ""}`,
          }),
        ]),
      ]);
    }));

    planTasks.querySelectorAll("[data-task-id]").forEach((cb) => {
      cb.addEventListener("change", async () => {
        try {
          await apiFetch(`/api/tracker/plan/tasks/${encodeURIComponent(cb.dataset.taskId)}`, {
            method: "PATCH",
            body: JSON.stringify({ done: cb.checked }),
          });
        } catch (err) {
          showToast(err.message, "error");
          cb.checked = !cb.checked;
        }
      });
    });
  }
}

function updatePublishLabel() {
  publishBtn.textContent = canPublishSelected()
    ? "Share as confirmed"
    : "Share for classmates to confirm";
}

function renderGuidanceForm(manual = {}) {
  const wrap = document.getElementById("guidance-attendance");
  if (!wrap || !ctx) return;
  const saved = new Map((manual.attendance || []).map((r) => [r.courseId, r]));
  const attendanceField = (course, row, fieldName, labelText) => {
    const input = createEl("input", {
      className: "input",
      attrs: { id: `att-${fieldName}-${course}`, type: "number", min: "0" },
      dataset: { attCourse: course, attField: fieldName },
    });
    input.value = row[fieldName] ?? "";
    return createEl("div", { className: "form-field" }, [
      createEl("label", { text: labelText, attrs: { for: input.id } }),
      input,
    ]);
  };
  wrap.replaceChildren(...(ctx.profile.courses || []).map((course) => {
    const row = saved.get(course) || {};
    return createEl("div", { className: "grid-2" }, [
      attendanceField(course, row, "attended", `${course} classes attended`),
      attendanceField(course, row, "total", `${course} classes held so far`),
    ]);
  }));
  const gpa = manual.gpa || {};
  const set = (id, value) => {
    const el = document.getElementById(id);
    if (el && value !== undefined && value !== null) el.value = value;
  };
  set("gpa-current", gpa.current);
  set("gpa-target", gpa.target);
  set("gpa-credits-done", gpa.creditsDone);
  set("gpa-credits-next", gpa.creditsNext);
}

function renderGuidance(result) {
  const el = document.getElementById("guidance-result");
  if (!el) return;
  if (!result?.hasData) {
    el.replaceChildren(createEl("p", {
      className: "status-text",
      text: "No numbers entered yet, so no guidance is shown. Enter your own attendance or GPA numbers above.",
    }));
    return;
  }
  el.replaceChildren(
    ...(result.attendance || []).map((a) =>
      createEl("p", { className: "status-text", text: a.message })),
    ...(result.gpa
      ? [createEl("p", { className: "status-text", text: result.gpa.message })]
      : []),
    createEl("p", { className: "status-text", text: result.sourceNote || "" })
  );
}

async function loadGuidance() {
  const result = await apiFetch("/api/tracker/academic-guidance");
  renderGuidanceForm(result.manual || {});
  renderGuidance(result);
}

async function init() {
  ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;
  setPlanPaused(Boolean(ctx.profile.automaticSectionsPaused));

  const sections = ctx.profile.sectionIds || [];
  const courses = ctx.profile.courses || [];
  const cohortOf = (s) => {
    const course = courses.find((c) => s.endsWith("-" + c));
    return course ? s.slice(0, -course.length - 1) : s;
  };
  const cohorts = [...new Set(sections.map(cohortOf))];
  const courseOfSection = (sectionId) =>
    courses.find((c) => sectionId.endsWith("-" + c)) || "";
  sectionSelect.replaceChildren(
    ...cohorts.map((c) =>
      createOption(`whole:${c}`, `Whole section, all courses (${c})`)),
    ...sections.map((sectionId) => {
      const course = courseOfSection(sectionId);
      const label = course
        ? `One course section, ${course} only (${sectionId})`
        : `One course section (${sectionId})`;
      return createOption(sectionId, label);
    })
  );
  // Sensible default: whole section until the announcement names one course.
  if (cohorts.length) sectionSelect.value = `whole:${cohorts[0]}`;

  let isCr = ["university_admin", "platform_admin"].includes(ctx.profile.role);
  try {
    const crStatus = await apiFetch("/api/cr/status");
    isCr = isCr || (crStatus.cohorts || []).some((c) => c.isCr);
  } catch (err) {
    // Role label alone never grants CR; say the check failed instead of
    // silently showing the non-CR label as if it were confirmed.
    showToast(`Could not check CR status: ${err.message}`, "error");
  }
  ctx.isCr = isCr;
  publishBtn.textContent = isCr ? "Share as confirmed" : "Share for classmates to confirm";
  const updateAudienceHelp = () => {
    const value = sectionSelect.value || "";
    const who = value.startsWith("whole:")
      ? `Everyone in ${value.slice("whole:".length)}, across all courses, will see this.`
      : `Only your ${courseOfSection(value) || "course"} section (${value}) will see this.`;
    const audience = audienceFor(value);
    const trust = canPublishSelected()
      ? "As the approved CR, your dates are shared as confirmed."
      : audience && !audience.hasCr
        ? `Your dates start as not confirmed yet. ${audience.noCrGuidance || ""}`
        : "Your dates start as not confirmed yet. They become confirmed when 3 classmates or your CR confirm them.";
    if (audienceHelp) audienceHelp.textContent = `${who} ${trust}`;
    updatePublishLabel();
  };
  ctx.updateAudienceHelp = updateAudienceHelp;
  sectionSelect.addEventListener("change", updateAudienceHelp);
  updateAudienceHelp();

  const manualCourse = document.getElementById("manual-course");
  if (manualCourse) {
    manualCourse.replaceChildren(
      ...[...courses, "GENERAL"].map((c) => createOption(c, c))
    );
  }
  renderGuidanceForm();
  loadGuidance().catch((err) => showToast(`Could not load attendance and GPA guidance: ${err.message}`, "error"));
  renderAiBudget().catch(reportAsyncError);
  await loadDeadlinesAndPlan();
  updateAudienceHelp();
}

extractForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const text = announcementInput.value.trim();
  const file = screenshotInput.files?.[0];
  if (!text && !file) {
    showToast("Paste an announcement or add a screenshot first.", "error");
    return;
  }

  extractBtn.disabled = true;
  try {
    let storagePath = null;
    let contentHash = null;
    let mimeType = null;
    if (file) {
      mimeType = file.type || "image/png";
      const uploaded = await uploadStudyFile(file, mimeType);
      storagePath = uploaded.storagePath;
      contentHash = uploaded.contentHash;
    }

    const res = await apiFetch("/api/tracker/extract", {
      method: "POST",
      body: JSON.stringify({
        text: text || null,
        storagePath,
        contentHash,
        mimeType,
        sectionId: sectionSelect.value?.startsWith("whole:") ? null : sectionSelect.value || null,
      }),
    });
    pendingSource = res.sourceText || text || "";
    pendingDeadlines = (res.deadlines || []).map((d) => ({ ...d, sourceText: pendingSource }));
    renderAiBudget().catch(reportAsyncError);
    const foundCourses = [...new Set(pendingDeadlines.map((d) => d.courseId).filter(Boolean))];
    if (foundCourses.length === 1) {
      const match = (ctx.profile.sectionIds || []).find((sectionId) =>
        sectionId.endsWith("-" + foundCourses[0])
      );
      if (match) {
        sectionSelect.value = match;
        ctx.updateAudienceHelp?.();
      }
    }
    renderExtracted();
    showToast(`Found ${pendingDeadlines.length} deadline${pendingDeadlines.length === 1 ? "" : "s"}. Check them before sharing.`, "success");
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    extractBtn.disabled = false;
  }
});

publishBtn?.addEventListener("click", async () => {
  const sectionId = sectionSelect.value;
  if (!sectionId || !pendingDeadlines.length) return;
  const fallbackCourse = ctx.profile.courses?.[0] || "GENERAL";
  const isCr = canPublishSelected();
  const invalid = pendingDeadlines.find(
    (d) => !String(d.title || "").trim() || !d.dueAt || !(d.courseId || d.courseCode)
  );
  if (invalid) {
    showToast("Every deadline needs a title, course and due date and time before sharing.", "error");
    return;
  }
  const endpoint = isCr
    ? `/api/sections/${encodeURIComponent(sectionId)}/deadlines/publish`
    : `/api/sections/${encodeURIComponent(sectionId)}/deadlines/propose`;

  publishBtn.disabled = true;
  try {
    await apiFetch(endpoint, {
      method: "POST",
      body: JSON.stringify({
        deadlines: pendingDeadlines.map((d) => ({
          title: d.title,
          type: d.type,
          courseId: d.courseId || fallbackCourse,
          dueAt: d.dueAt,
          topics: d.topics || [],
          notes: d.notes || "",
          sourceText: d.sourceText || pendingSource || "",
        })),
      }),
    });
    pendingDeadlines = [];
    pendingSource = "";
    renderExtracted();
    announcementInput.value = "";
    screenshotInput.value = "";
    showToast(isCr ? "Shared with your section. Everyone's plan is updated." : "Shared. Classmates can now confirm the date.", "success");
    await loadDeadlinesAndPlan();
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    publishBtn.disabled = false;
  }
});

clearExtractBtn?.addEventListener("click", () => {
  pendingDeadlines = [];
  pendingSource = "";
  renderExtracted();
});

document.getElementById("manual-form")?.addEventListener("submit", (e) => {
  e.preventDefault();
  const title = document.getElementById("manual-title").value.trim();
  const dueAt = document.getElementById("manual-due").value;
  if (!title || !dueAt) {
    showToast("Add a title and a due date and time first.", "error");
    return;
  }
  pendingDeadlines.push({
    title,
    type: document.getElementById("manual-type").value,
    courseId: document.getElementById("manual-course").value,
    dueAt,
    topics: [],
    notes: "",
    sourceText: "Added by hand.",
  });
  if (!pendingSource) pendingSource = "Added by hand. Check it before sharing.";
  renderExtracted();
  document.getElementById("extracted-preview")?.scrollIntoView({ behavior: "smooth" });
  showToast("Added to review. Check it, then share.", "success");
});

document.getElementById("guidance-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const attendance = [];
  document.querySelectorAll("[data-att-course]").forEach((input) => {
    let row = attendance.find((r) => r.courseId === input.dataset.attCourse);
    if (!row) {
      row = { courseId: input.dataset.attCourse, attended: 0, total: 0, targetPct: 75 };
      attendance.push(row);
    }
    row[input.dataset.attField] = Number(input.value) || 0;
  });
  const num = (id) => {
    const value = document.getElementById(id)?.value;
    return value === "" || value === undefined ? null : Number(value);
  };
  const current = num("gpa-current");
  const target = num("gpa-target");
  try {
    const result = await apiFetch("/api/tracker/academic-guidance", {
      method: "PUT",
      body: JSON.stringify({
        attendance: attendance.filter((r) => r.total > 0),
        gpa: current !== null && target !== null
          ? {
              current,
              target,
              creditsDone: num("gpa-credits-done") || 0,
              creditsNext: num("gpa-credits-next") || 0,
            }
          : null,
      }),
    });
    renderGuidance(result);
    showToast("Your numbers are saved", "success");
  } catch (err) {
    showToast(err.message, "error");
  }
});

rebuildPlanBtn?.addEventListener("click", async () => {
  if (automaticPaused) return;
  rebuildPlanBtn.disabled = true;
  try {
    await apiFetch("/api/tracker/plan/rebuild", { method: "POST" });
    showToast("Your plan is rebuilt", "success");
    await loadDeadlinesAndPlan();
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    rebuildPlanBtn.disabled = false;
  }
});

init().catch(reportAsyncError);
