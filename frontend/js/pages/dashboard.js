import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { deadlineRow } from "../lib/format.js";
import { bindTopbarActions, escapeHtml, initTheme, showToast } from "../lib/ui.js";

initTheme();
bindTopbarActions();

async function init() {
  const ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;

  const { profile } = ctx;
  const hour = new Date().getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  const firstName = (profile.name || "").split(" ")[0];
  document.getElementById("tenant-badge").textContent = profile.uniName || "Your university";
  document.getElementById("welcome-heading").textContent = firstName ? `${greeting}, ${firstName}` : greeting;
  document.getElementById("academic-meta").textContent =
    `${profile.degree}, semester ${profile.semester}, section ${profile.sectionName}`;

  const sectionsList = document.getElementById("sections-list");
  sectionsList.innerHTML =
    (profile.sectionIds || [])
      .map((secId) => `<a class="pill pill-link" href="section.html">${escapeHtml(secId)}</a>`)
      .join("") || `<p class="status-text">You haven't joined a section yet. Add your courses in Profile.</p>`;

  document.getElementById("community-info").textContent = profile.skills?.length ? "Your skills" : "";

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
              <label class="task">
                <input type="checkbox" data-dash-task="${escapeHtml(t.id)}" ${t.done ? "checked" : ""} />
                <span class="task-text"><strong>${escapeHtml(t.title)}</strong><small>${escapeHtml(t.durationMins)} min${t.courseId ? `, ${escapeHtml(t.courseId)}` : ""}</small></span>
              </label>
            `
          )
          .join("")
      : `<p class="status-text">Nothing planned for today. Add a deadline and your plan builds itself.</p>`;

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
      ? deadlines.map((d) => deadlineRow(d)).join("")
      : `<li class="status-text">No deadlines yet. Add one from Calendar or paste a class announcement.</li>`;

    const notifEl = document.getElementById("notifications-list");
    const notifs = (notifRes.notifications || []).slice(0, 5);
    notifEl.innerHTML = notifs.length
      ? notifs
          .map(
            (n) => `<div class="reminder"><strong>${escapeHtml(n.title)}</strong><p>${escapeHtml(n.body)}</p></div>`
          )
          .join("")
      : `<p class="status-text">You're all caught up.</p>`;
  } catch (err) {
    showToast(`Could not load tracker widgets: ${err.message}`, "error");
  }
}

init();
