import { apiFetch } from "../lib/api.js";
import { uploadStudyFile } from "../lib/upload.js";
import { requireAuth } from "../lib/guard.js";
import { deadlineRow, formatDue } from "../lib/format.js";
import { bindTopbarActions, escapeHtml, initTheme, showToast } from "../lib/ui.js";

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

function renderExtracted() {
  if (!pendingDeadlines.length) {
    extractedPreview.classList.add("hidden");
    extractedList.innerHTML = "";
    return;
  }
  extractedPreview.classList.remove("hidden");
  extractedList.innerHTML = pendingDeadlines
    .map((d, idx) =>
      deadlineRow(
        { ...d, courseId: d.courseId || d.courseCode, status: null },
        `<button type="button" class="btn btn-ghost btn-small" data-remove-idx="${idx}">Remove</button>`
      )
    )
    .join("");

  extractedList.querySelectorAll("[data-remove-idx]").forEach((btn) => {
    btn.addEventListener("click", () => {
      pendingDeadlines.splice(Number(btn.dataset.removeIdx), 1);
      renderExtracted();
    });
  });
}

async function loadDeadlinesAndPlan() {
  const [dlRes, planRes] = await Promise.all([
    apiFetch("/api/tracker/deadlines"),
    apiFetch("/api/tracker/plan"),
  ]);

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
              <small>${escapeHtml(formatDue(t.date).when)}, ${escapeHtml(t.durationMins)} min${t.priority === "high" ? ", high priority" : ""}</small>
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
  } catch { /* role label alone never grants CR */ }
  ctx.isCr = isCr;
  publishBtn.textContent = isCr ? "Share as confirmed" : "Share for classmates to confirm";
  const updateAudienceHelp = () => {
    const value = sectionSelect.value || "";
    const who = value.startsWith("whole:")
      ? `Everyone in ${value.slice("whole:".length)}, across all courses, will see this.`
      : `Only your ${courseOfSection(value) || "course"} section (${value}) will see this.`;
    const trust = isCr
      ? "As CR, your dates are shared as confirmed."
      : "Your dates start as not confirmed yet. They become confirmed when 3 classmates or your CR confirm them.";
    if (audienceHelp) audienceHelp.textContent = `${who} ${trust}`;
  };
  sectionSelect.addEventListener("change", updateAudienceHelp);
  updateAudienceHelp();
  ctx.updateAudienceHelp = updateAudienceHelp;

  await loadDeadlinesAndPlan();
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
    pendingDeadlines = res.deadlines || [];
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
  const isCr = ctx.isCr === true;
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
        })),
      }),
    });
    pendingDeadlines = [];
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
  renderExtracted();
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

init();
