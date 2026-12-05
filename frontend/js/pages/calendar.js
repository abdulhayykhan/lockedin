import { ref, uploadBytes } from "https://www.gstatic.com/firebasejs/11.0.2/firebase-storage.js";
import { apiFetch } from "../lib/api.js";
import { storage } from "../lib/firebase.js";
import { requireAuth } from "../lib/guard.js";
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

let ctx = null;
let pendingDeadlines = [];

function statusBadgeClass(status) {
  if (status === "confirmed") return "badge badge-confirmed";
  if (status === "conflict") return "badge badge-conflict";
  return "badge badge-unconfirmed";
}

function renderExtracted() {
  if (!pendingDeadlines.length) {
    extractedPreview.classList.add("hidden");
    extractedList.innerHTML = "";
    return;
  }
  extractedPreview.classList.remove("hidden");
  extractedList.innerHTML = pendingDeadlines
    .map(
      (d, idx) => `
        <div class="deadline-card">
          <div class="deadline-top">
            <strong>${escapeHtml(d.title)}</strong>
            <span class="badge">${escapeHtml(d.type)} • ${escapeHtml(d.dueAt)}</span>
          </div>
          <small style="color: var(--muted);">
            Course: ${escapeHtml(d.courseId || d.courseCode || "Select from section")}
            ${d.topics?.length ? `• Topics: ${escapeHtml(d.topics.join(", "))}` : ""}
          </small>
          <div>
            <button type="button" class="btn btn-ghost" data-remove-idx="${idx}">Remove</button>
          </div>
        </div>
      `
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
    deadlinesList.innerHTML = `<p class="status-text">No deadlines yet. Paste an announcement above to extract one.</p>`;
  } else {
    deadlinesList.innerHTML = deadlines
      .map((d) => {
        const canConfirm =
          d.status !== "confirmed" && !(d.confirmations || []).includes(ctx.user.uid);
        return `
          <div class="deadline-card">
            <div class="deadline-top">
              <strong>${escapeHtml(d.title)}</strong>
              <span class="${statusBadgeClass(d.status)}">${escapeHtml(d.status)}</span>
            </div>
            <small style="color: var(--muted);">
              ${escapeHtml(d.courseId)} • ${escapeHtml(d.type)} • Due: ${escapeHtml(d.dueAt)}
              (${(d.confirmations || []).length} confirmation${(d.confirmations || []).length === 1 ? "" : "s"})
            </small>
            ${
              canConfirm
                ? `<div class="nav-actions"><button type="button" class="btn btn-secondary" data-confirm-id="${escapeHtml(d.id)}">Confirm deadline</button></div>`
                : ""
            }
          </div>
        `;
      })
      .join("");

    deadlinesList.querySelectorAll("[data-confirm-id]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        try {
          await apiFetch(`/api/deadlines/${encodeURIComponent(btn.dataset.confirmId)}/confirm`, {
            method: "POST",
          });
          showToast("Deadline confirmed!", "success");
          await loadDeadlinesAndPlan();
        } catch (err) {
          showToast(err.message, "error");
          btn.disabled = false;
        }
      });
    });
  }

  const plan = planRes.plan || { summary: "", tasks: [] };
  planSummary.textContent = plan.summary || "Your 7-day study plan.";
  const tasks = plan.tasks || [];
  if (!tasks.length) {
    planTasks.innerHTML = `<p class="status-text">No tasks yet. Publish a deadline or click Rebuild Weekly Plan.</p>`;
  } else {
    planTasks.innerHTML = tasks
      .map(
        (t) => `
          <label class="task-row ${t.done ? "done" : ""}">
            <input type="checkbox" data-task-id="${escapeHtml(t.id)}" ${t.done ? "checked" : ""} />
            <span>
              <strong>${escapeHtml(t.title)}</strong><br />
              <small style="color: var(--muted);">
                ${escapeHtml(t.date)} • ${escapeHtml(t.durationMins)} mins • ${escapeHtml(t.priority)} priority
              </small>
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
          cb.closest(".task-row")?.classList.toggle("done", cb.checked);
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
  sectionSelect.innerHTML = sections
    .map((s) => `<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`)
    .join("");

  const isCr = ["cr", "university_admin", "platform_admin"].includes(ctx.profile.role);
  publishBtn.textContent = isCr ? "Publish Confirmed to Section" : "Post to Section (Unconfirmed)";

  await loadDeadlinesAndPlan();
}

extractForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const text = announcementInput.value.trim();
  const file = screenshotInput.files?.[0];
  if (!text && !file) {
    showToast("Paste an announcement or choose a screenshot.", "error");
    return;
  }

  extractBtn.disabled = true;
  try {
    let storagePath = null;
    let mimeType = null;
    if (file) {
      const safeName = file.name.replace(/[^a-zA-Z0-9._-]/g, "_");
      storagePath = `tenants/${ctx.profile.uniId}/users/${ctx.user.uid}/vault/tracker_${Date.now()}_${safeName}`;
      mimeType = file.type || "image/png";
      await uploadBytes(ref(storage, storagePath), file);
    }

    const res = await apiFetch("/api/tracker/extract", {
      method: "POST",
      body: JSON.stringify({
        text: text || null,
        storagePath,
        mimeType,
        sectionId: sectionSelect.value || null,
      }),
    });
    pendingDeadlines = res.deadlines || [];
    renderExtracted();
    showToast(`Extracted ${pendingDeadlines.length} deadline(s).`, "success");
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
  const isCr = ["cr", "university_admin", "platform_admin"].includes(ctx.profile.role);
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
    showToast(isCr ? "Published to Section Space & updated plans!" : "Posted for section confirmation!", "success");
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
    showToast("Weekly study plan & reminders updated!", "success");
    await loadDeadlinesAndPlan();
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    rebuildPlanBtn.disabled = false;
  }
});

init();
