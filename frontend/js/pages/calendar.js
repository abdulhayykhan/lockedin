import { apiFetch } from "../lib/api.js";
import { uploadStudyFile } from "../lib/upload.js";
import { requireAuth } from "../lib/guard.js";
import { deadlineRow, formatDue } from "../lib/format.js";
import { renderAiBudget } from "../lib/quota.js";
import { bindTopbarActions, escapeHtml, initTheme, reportAsyncError, showToast } from "../lib/ui.js";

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

function renderExtracted() {
  if (!pendingDeadlines.length) {
    extractedPreview.classList.add("hidden");
    extractedList.innerHTML = "";
    return;
  }
  extractedPreview.classList.remove("hidden");
  const sourceEl = document.getElementById("extracted-source");
  if (sourceEl) {
    sourceEl.innerHTML = pendingSource
      ? `<strong>Source:</strong> ${escapeHtml(pendingSource)}`
      : "";
  }
  const courses = [...new Set([...(ctx?.profile.courses || []),
    ...pendingDeadlines.map((d) => d.courseId || d.courseCode).filter(Boolean), "GENERAL"])];
  extractedList.innerHTML = pendingDeadlines
    .map((d, idx) => `
      <li class="card stack" style="background: var(--bg);">
        <div class="grid-2">
          <div class="form-field">
            <label for="review-title-${idx}">Title</label>
            <input id="review-title-${idx}" class="input" type="text" maxlength="140"
              data-review-field="title" data-review-idx="${idx}" value="${escapeHtml(d.title || "")}" />
          </div>
          <div class="form-field">
            <label for="review-type-${idx}">Type</label>
            <select id="review-type-${idx}" class="select" data-review-field="type" data-review-idx="${idx}">
              ${DEADLINE_TYPES.map((t) => `<option value="${escapeHtml(t)}" ${d.type === t ? "selected" : ""}>${escapeHtml(t)}</option>`).join("")}
            </select>
          </div>
          <div class="form-field">
            <label for="review-course-${idx}">Course</label>
            <select id="review-course-${idx}" class="select" data-review-field="courseId" data-review-idx="${idx}">
              ${courses.map((c) => `<option value="${escapeHtml(c)}" ${(d.courseId || d.courseCode) === c ? "selected" : ""}>${escapeHtml(c)}</option>`).join("")}
            </select>
          </div>
          <div class="form-field">
            <label for="review-due-${idx}">Due date and time</label>
            <input id="review-due-${idx}" class="input" type="datetime-local"
              data-review-field="dueAt" data-review-idx="${idx}" value="${escapeHtml(dueInputValue(d.dueAt))}" />
          </div>
        </div>
        ${d.sourceText ? `<small>Source: ${escapeHtml(d.sourceText)}</small>` : ""}
        <button type="button" class="btn btn-ghost btn-small" data-remove-idx="${idx}">Remove</button>
      </li>`)
    .join("");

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
  list.innerHTML = conflicts
    .map((c) => `
      <article class="card stack" style="background: var(--bg);">
        <strong>${escapeHtml(c.courseId || "")} ${escapeHtml(c.title || "Deadline")}</strong>
        ${c.hasCr
          ? `<small>Approved CR: ${escapeHtml(c.crName || "your CR")}. ${c.canResolve ? "Pick the official date:" : "Only the CR can pick the official date."}</small>`
          : `<small>${escapeHtml(c.noCrGuidance || "")}</small>`}
        <div class="stack">
          ${(c.options || []).map((o) => `
            <div class="nav-actions" style="justify-content: space-between;">
              <span>${escapeHtml(formatDue(o.dueAt).when)}<br />
                <small>From ${escapeHtml(o.proposerName || "a classmate")}, ${escapeHtml(o.confirmations)} confirmation(s)${o.confirmedByCr ? ", CR confirmed" : ""}</small>
              </span>
              ${c.canResolve
                ? `<button type="button" class="btn btn-primary btn-small"
                    data-resolve-id="${escapeHtml(c.id)}"
                    data-chosen-id="${escapeHtml(o.deadlineId)}"
                    data-chosen-due="${escapeHtml(o.dueAt)}"
                    data-chosen-title="${escapeHtml(o.title || c.title || "")}">Make official</button>`
                : ""}
            </div>`).join("")}
        </div>
      </article>`)
    .join("");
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
  list.innerHTML = warnings
    .map((w) => `<p class="status-text">${escapeHtml(w.message)}</p>`)
    .join("");
}

async function loadDeadlinesAndPlan() {
  const [dlResult, planResult] = await Promise.allSettled([
    apiFetch("/api/tracker/deadlines"),
    apiFetch("/api/tracker/plan"),
  ]);
  if (dlResult.status === "rejected" && planResult.status === "rejected") {
    deadlinesList.innerHTML = `<li class="status-text status-error">Could not load deadlines: ${escapeHtml(dlResult.reason?.message || "request failed")}.</li>`;
    planTasks.innerHTML = `<p class="status-text status-error">Could not load your plan: ${escapeHtml(planResult.reason?.message || "request failed")}.</p>`;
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
  renderClash(dlRes.clashWarnings || planRes.plan?.clashWarnings || []);
  updatePublishLabel();
  const deadlines = dlRes.deadlines || [];
  if (!deadlines.length) {
    deadlinesList.innerHTML = `<li class="status-text">No deadlines yet. Paste a class announcement above to add the first one for your section.</li>`;
  } else {
    deadlinesList.innerHTML = deadlines
      .map((d) => {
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
        const extra = `
          <small>${escapeHtml(statusHelp)} ${count} classmate${count === 1 ? "" : "s"} confirmed</small>
          ${d.sourceText ? `<small>Source: ${escapeHtml(d.sourceText)}</small>` : ""}
          ${canConfirm ? `<button type="button" class="btn btn-secondary btn-small" data-confirm-id="${escapeHtml(d.id)}">This date is right</button>` : ""}`;
        return deadlineRow(d, extra);
      })
      .join("");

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

  const plan = planRes.plan || { summary: "", tasks: [] };
  planSummary.textContent = plan.summary || "";
  const tasks = plan.tasks || [];
  if (!tasks.length) {
    planTasks.innerHTML = `<p class="status-text">No plan yet. Add a deadline above, or choose Rebuild my plan.</p>`;
  } else {
    planTasks.innerHTML = tasks
      .map(
        (t) => `
          <label class="task">
            <input type="checkbox" data-task-id="${escapeHtml(t.id)}" ${t.done ? "checked" : ""} />
            <span class="task-text">
              <strong>${escapeHtml(t.title)}</strong>
              <small>${escapeHtml(formatDue(t.date).when)}, ${escapeHtml(t.durationMins)} min${t.priority === "high" ? ", high priority" : ""}${t.source === "group" ? ", group task" : ""}</small>
            </span>
          </label>
        `
      )
      .join("");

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
  wrap.innerHTML = (ctx.profile.courses || [])
    .map((course) => {
      const row = saved.get(course) || {};
      return `
        <div class="grid-2">
          <div class="form-field">
            <label for="att-attended-${escapeHtml(course)}">${escapeHtml(course)} classes attended</label>
            <input id="att-attended-${escapeHtml(course)}" class="input" type="number" min="0"
              data-att-course="${escapeHtml(course)}" data-att-field="attended" value="${escapeHtml(row.attended ?? "")}" />
          </div>
          <div class="form-field">
            <label for="att-total-${escapeHtml(course)}">${escapeHtml(course)} classes held so far</label>
            <input id="att-total-${escapeHtml(course)}" class="input" type="number" min="0"
              data-att-course="${escapeHtml(course)}" data-att-field="total" value="${escapeHtml(row.total ?? "")}" />
          </div>
        </div>`;
    })
    .join("");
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
    el.innerHTML = `<p class="status-text">No numbers entered yet, so no guidance is shown. Enter your own attendance or GPA numbers above.</p>`;
    return;
  }
  el.innerHTML =
    (result.attendance || []).map((a) => `<p class="status-text">${escapeHtml(a.message)}</p>`).join("") +
    (result.gpa ? `<p class="status-text">${escapeHtml(result.gpa.message)}</p>` : "") +
    `<p class="status-text">${escapeHtml(result.sourceNote || "")}</p>`;
}

async function loadGuidance() {
  const result = await apiFetch("/api/tracker/academic-guidance");
  renderGuidanceForm(result.manual || {});
  renderGuidance(result);
}

async function init() {
  ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;

  const sections = ctx.profile.sectionIds || [];
  const courses = ctx.profile.courses || [];
  const cohortOf = (s) => {
    const course = courses.find((c) => s.endsWith("-" + c));
    return course ? s.slice(0, -course.length - 1) : s;
  };
  const cohorts = [...new Set(sections.map(cohortOf))];
  const courseOfSection = (sectionId) =>
    courses.find((c) => sectionId.endsWith("-" + c)) || "";
  sectionSelect.innerHTML =
    cohorts
      .map(
        (c) =>
          `<option value="whole:${escapeHtml(c)}">Whole section, all courses (${escapeHtml(c)})</option>`
      )
      .join("") +
    sections
      .map((sectionId) => {
        const course = courseOfSection(sectionId);
        const label = course
          ? `One course section, ${course} only (${sectionId})`
          : `One course section (${sectionId})`;
        return `<option value="${escapeHtml(sectionId)}">${escapeHtml(label)}</option>`;
      })
      .join("");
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
    manualCourse.innerHTML = [...courses, "GENERAL"]
      .map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`)
      .join("");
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
