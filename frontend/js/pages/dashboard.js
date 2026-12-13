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
      .join("") ||
    `<p class="status-text">You haven't joined a section yet. <a href="profile.html">Add your courses in Profile</a>.</p>`;

  document.getElementById("community-info").textContent = profile.skills?.length ? "Your skills" : "";

  const skillsPills = document.getElementById("skills-pills");
  skillsPills.innerHTML = (profile.skills || [])
    .map((s) => `<span class="pill">${escapeHtml(s)}</span>`)
    .join("");

  try {
    const rollover = await apiFetch("/api/rollover/status").catch(() => null);
    if (rollover?.promptSuggested) {
      const banner = document.createElement("section");
      banner.className = "card stack";
      banner.innerHTML = `<h2>New semester?</h2>
        <p class="status-text">${escapeHtml(rollover.promptReason || "")} Starting a new semester archives this term read-only and never deletes your material.</p>
        <div class="nav-actions">
          <a class="btn btn-primary" href="profile.html#rollover-status">Start next semester</a>
          <button class="btn btn-ghost" type="button" data-rollover-snooze>Remind me later</button>
        </div>`;
      document.querySelector(".page-main")?.prepend(banner);
      banner.querySelector("[data-rollover-snooze]")?.addEventListener("click", async () => {
        await apiFetch("/api/rollover/snooze", { method: "POST", body: JSON.stringify({ days: 14 }) });
        banner.remove();
        showToast("We will remind you in 14 days", "success");
      });
    }
    const [dlRes, planRes, notifRes, activationRes, weakRes] = await Promise.all([
      apiFetch("/api/tracker/deadlines"),
      apiFetch("/api/tracker/plan"),
      apiFetch("/api/tracker/notifications"),
      apiFetch("/api/dashboard/activation").catch(() => null),
      apiFetch("/api/study/weak-topics").catch(() => ({ courses: [] })),
    ]);

    const conflicts = dlRes.conflicts || [];
    const conflictCard = document.getElementById("conflict-card");
    if (conflictCard) {
      conflictCard.hidden = !conflicts.length;
      document.getElementById("conflict-summary").innerHTML = conflicts
        .map((c) => `<p class="status-text"><strong>${escapeHtml(c.courseId || "")} ${escapeHtml(c.title || "")}</strong>: ${(c.options || []).map((o) => escapeHtml(String(o.dueAt || "").slice(0, 10))).join(" or ")}. ${c.canResolve ? "You are the approved CR. Pick the official date in Calendar." : c.hasCr ? `Waiting for ${escapeHtml(c.crName || "your CR")} to pick the official date.` : escapeHtml(c.noCrGuidance || "")}</p>`)
        .join("");
    }

    const weakEl = document.getElementById("weak-topics");
    const weakCourses = weakRes.courses || [];
    weakEl.innerHTML = weakCourses.length
      ? weakCourses.map((course) => `
          <div>
            <strong>${escapeHtml(course.courseId)}</strong>
            ${(course.topics || []).map((t) => `
              <div class="nav-actions" style="justify-content: space-between;">
                <span>${escapeHtml(t.topic)} <small>(${escapeHtml(t.misses)} miss${t.misses === 1 ? "" : "es"})</small></span>
                <span>
                  <a class="btn btn-secondary btn-small" href="${escapeHtml(t.requizHref)}">Re-quiz</a>
                  <a class="btn btn-ghost btn-small" href="${escapeHtml(t.planHref)}">Plan</a>
                </span>
              </div>`).join("")}
          </div>`).join("")
      : `<p class="status-text">No weak topics yet. <a href="study.html?action=quiz">Make a quiz</a> and anything you miss will show up here.</p>`;

    const clash = (dlRes.clashWarnings || [])[0];
    if (clash) {
      weakEl.insertAdjacentHTML("beforeend", `<p class="status-text">${escapeHtml(clash.message)}</p>`);
    }

    const steps = activationRes?.steps || [];
    const nextStep = steps.find((step) => step.id === activationRes?.nextStepId);
    document.getElementById("activation-progress").textContent = activationRes
      ? `${activationRes.completedCount} of ${activationRes.totalCount} done`
      : "Start here";
    document.getElementById("activation-next").innerHTML = nextStep
      ? `Next: <strong>${escapeHtml(nextStep.label)}</strong>. ${escapeHtml(nextStep.detail)}`
      : `You're set up. <a href="study.html">Ask the tutor or make a quiz</a> from your material.`;
    document.getElementById("activation-steps").innerHTML = steps
      .map(
        (step) => `
          <li class="activation-step${step.id === activationRes?.nextStepId ? " is-next" : ""}">
            <span class="activation-check" aria-hidden="true">${step.done ? "✓" : "○"}</span>
            <span class="activation-step-text">
              <strong>${escapeHtml(step.label)}${step.done ? " (done)" : step.id === activationRes?.nextStepId ? " (next)" : ""}</strong>
              <small>${escapeHtml(step.detail)}</small>
            </span>
            <a class="btn ${step.id === activationRes?.nextStepId ? "btn-primary" : "btn-secondary"} btn-small" href="${escapeHtml(step.href)}">${escapeHtml(step.actionLabel)}</a>
          </li>`
      )
      .join("");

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
      : `<p class="status-text">Nothing planned for today. <a href="calendar.html">Add a deadline</a> and your plan builds itself.</p>`;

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
      : `<li class="status-text">No deadlines yet. <a href="calendar.html">Add one from a class announcement</a>.</li>`;

    const notifEl = document.getElementById("notifications-list");
    const notifs = (notifRes.notifications || []).slice(0, 5);
    notifEl.innerHTML = notifs.length
      ? notifs
          .map(
            (n) => `<div class="reminder"><strong>${escapeHtml(n.title)}</strong><p>${escapeHtml(n.body)}</p></div>`
          )
          .join("")
      : `<p class="status-text">You're all caught up. <a href="vault.html">Add material</a> or <a href="study.html">ask the tutor</a> to keep going.</p>`;
  } catch (err) {
    showToast(`Could not load tracker widgets: ${err.message}`, "error");
  }
}

init();
