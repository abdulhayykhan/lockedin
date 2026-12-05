import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindTopbarActions, escapeHtml, initTheme, showToast } from "../lib/ui.js";

initTheme();
bindTopbarActions();

async function init() {
  const ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;

  const { profile } = ctx;
  document.getElementById("tenant-badge").textContent = `${profile.uniName} • Role: ${profile.role}`;
  document.getElementById("welcome-heading").textContent = `Welcome, ${profile.name}`;
  document.getElementById("academic-meta").textContent =
    `${profile.degree} • Semester ${profile.semester} • Section ${profile.sectionName}`;

  const sectionsList = document.getElementById("sections-list");
  sectionsList.innerHTML =
    (profile.sectionIds || [])
      .map((secId) => `<div class="pill">${escapeHtml(secId)}</div>`)
      .join("") || `<p class="status-text">No sections joined yet.</p>`;

  document.getElementById("community-info").textContent =
    `Joined campus community: ${profile.communityId || `uni-${profile.uniId}`}`;

  const skillsPills = document.getElementById("skills-pills");
  skillsPills.innerHTML = (profile.skills || [])
    .map((s) => `<span class="pill">${escapeHtml(s)}</span>`)
    .join("");

  try {
    const [dlRes, planRes, notifRes] = await Promise.all([
      apiFetch("/api/tracker/deadlines"),
      apiFetch("/api/tracker/plan"),
      apiFetch("/api/tracker/notifications"),
    ]);

    const todayTasksEl = document.getElementById("today-tasks");
    const tasks = (planRes.plan?.tasks || []).slice(0, 5);
    todayTasksEl.innerHTML = tasks.length
      ? tasks
          .map(
            (t) => `
              <label class="course-check">
                <input type="checkbox" data-dash-task="${escapeHtml(t.id)}" ${t.done ? "checked" : ""} />
                <span><strong>${escapeHtml(t.title)}</strong><br /><small style="color:var(--muted)">${escapeHtml(t.date)} • ${escapeHtml(t.durationMins)}m</small></span>
              </label>
            `
          )
          .join("")
      : `<p class="status-text">No tasks yet.</p>`;

    todayTasksEl.querySelectorAll("[data-dash-task]").forEach((cb) => {
      cb.addEventListener("change", async () => {
        try {
          await apiFetch(`/api/tracker/plan/tasks/${encodeURIComponent(cb.dataset.dashTask)}`, {
            method: "PATCH",
            body: JSON.stringify({ done: cb.checked }),
          });
        } catch (err) {
          showToast(err.message, "error");
          cb.checked = !cb.checked;
        }
      });
    });

    const dlEl = document.getElementById("upcoming-deadlines");
    const deadlines = (dlRes.deadlines || []).slice(0, 5);
    dlEl.innerHTML = deadlines.length
      ? deadlines
          .map(
            (d) => `<div class="pill">${escapeHtml(d.title)} — ${escapeHtml(d.dueAt)} (${escapeHtml(d.status)})</div>`
          )
          .join("")
      : `<p class="status-text">No deadlines yet.</p>`;

    const notifEl = document.getElementById("notifications-list");
    const notifs = (notifRes.notifications || []).slice(0, 5);
    notifEl.innerHTML = notifs.length
      ? notifs
          .map(
            (n) => `<div class="card" style="padding:0.65rem;background:var(--bg)"><strong>${escapeHtml(n.title)}</strong><br /><small style="color:var(--muted)">${escapeHtml(n.body)}</small></div>`
          )
          .join("")
      : `<p class="status-text">No reminders yet.</p>`;
  } catch (err) {
    showToast(`Could not load tracker widgets: ${err.message}`, "error");
  }
}

init();
