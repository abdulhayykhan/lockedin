import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindTopbarActions, escapeHtml, initTheme, showToast } from "../lib/ui.js";
import { pendingInvitePath } from "../lib/invite.js";

initTheme();
bindTopbarActions();

const uniBadge = document.getElementById("uni-badge");
const degreeSelect = document.getElementById("degree-select");
const coursesList = document.getElementById("courses-list");
const customCoursesList = document.getElementById("custom-courses-list");
const addCourseBtn = document.getElementById("add-course-btn");
const customCodeInput = document.getElementById("custom-code");
const customTitleInput = document.getElementById("custom-title");
const form = document.getElementById("onboarding-form");
const statusEl = document.getElementById("onboarding-status");
const saveBtn = document.getElementById("save-onboarding-btn");

const customCourses = [];

function renderCustomCourses() {
  customCoursesList.innerHTML = customCourses
    .map(
      (c, idx) =>
        `<span class="pill">${escapeHtml(c.code)} — ${escapeHtml(c.title)} <button type="button" data-idx="${idx}" class="pill-remove" aria-label="Remove ${escapeHtml(c.code)}">×</button></span>`
    )
    .join("");

  customCoursesList.querySelectorAll("button[data-idx]").forEach((btn) => {
    btn.addEventListener("click", () => {
      customCourses.splice(Number(btn.dataset.idx), 1);
      renderCustomCourses();
    });
  });
}

async function init() {
  const ctx = await requireAuth({ requireOnboarding: false });
  if (!ctx) return;

  const { user, profile } = ctx;
  if (profile?.onboarded) {
    window.location.replace(pendingInvitePath() || "dashboard.html");
    return;
  }

  try {
    const uniInfo = await apiFetch("/api/tenants/validate-email", {
      method: "POST",
      auth: false,
      body: JSON.stringify({ email: user.email }),
    });
    uniBadge.textContent = `${uniInfo.uniName} (${uniInfo.domain})`;

    const catalog = await apiFetch(`/api/tenants/${encodeURIComponent(uniInfo.uniId)}/catalog`);
    const degrees = catalog.university?.degrees || ["BSCS", "BSSE", "BSAI"];
    degreeSelect.innerHTML = degrees
      .map((d) => `<option value="${escapeHtml(d)}">${escapeHtml(d)}</option>`)
      .join("");

    const courses = catalog.courses || [];
    if (courses.length === 0) {
      coursesList.innerHTML = `<p class="status-text">No preloaded courses yet for this campus — add yours below!</p>`;
    } else {
      coursesList.innerHTML = courses
        .map(
          (c) => `
            <label class="course-check">
              <input type="checkbox" name="courseIds" value="${escapeHtml(c.id)}" />
              <span>
                <strong>${escapeHtml(c.code)}</strong> — ${escapeHtml(c.title)}<br />
                <small style="color: var(--muted);">Sem ${escapeHtml(c.semester ?? "-")} • ${escapeHtml(c.department ?? "")}</small>
              </span>
            </label>
          `
        )
        .join("");
    }
  } catch (err) {
    statusEl.textContent = err.message;
    statusEl.className = "status-text status-error";
  }
}

addCourseBtn?.addEventListener("click", () => {
  const code = customCodeInput.value.trim().toUpperCase();
  const title = customTitleInput.value.trim();
  if (!code || !title) {
    showToast("Enter both course code and title.", "error");
    return;
  }
  customCourses.push({ code, title, department: "Computer Science", creditHours: 3 });
  customCodeInput.value = "";
  customTitleInput.value = "";
  renderCustomCourses();
});

form?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const selectedIds = Array.from(
    document.querySelectorAll('input[name="courseIds"]:checked')
  ).map((el) => el.value);

  if (selectedIds.length === 0 && customCourses.length === 0) {
    showToast("Pick at least one course or add a custom course.", "error");
    return;
  }

  saveBtn.disabled = true;
  statusEl.textContent = "Saving profile and joining your Section Spaces...";
  statusEl.className = "status-text";

  const splitCsv = (val) =>
    val
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);

  try {
    await apiFetch("/api/onboarding/complete", {
      method: "POST",
      body: JSON.stringify({
        name: document.getElementById("name-input").value.trim(),
        degree: degreeSelect.value,
        semester: Number(document.getElementById("semester-select").value),
        sectionName: document.getElementById("section-input").value.trim(),
        courseIds: selectedIds,
        customCourses,
        skills: splitCsv(document.getElementById("skills-input").value),
        interests: splitCsv(document.getElementById("interests-input").value),
        goals: document.getElementById("goals-input").value.trim(),
      }),
    });

    const invitePath = pendingInvitePath();
    if (invitePath) {
      showToast("You're all set. Joining your group…", "success");
      window.location.replace(invitePath);
      return;
    }
    // First-day next action instead of dropping a new student on Home cold.
    statusEl.innerHTML =
      `You're in. Next: <a href="vault.html">add your first lecture file</a>, ` +
      `<a href="section.html">check your section material</a>, or ` +
      `<a href="dashboard.html">open Home</a> for your getting-started checklist.`;
    statusEl.className = "status-text status-ok";
    showToast("You're all set", "success");
    saveBtn.textContent = "Saved";
  } catch (err) {
    statusEl.textContent = err.message;
    statusEl.className = "status-text status-error";
    showToast(err.message, "error");
    saveBtn.disabled = false;
  }
});

init();
