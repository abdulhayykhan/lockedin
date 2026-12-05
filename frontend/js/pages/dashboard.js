import { requireAuth } from "../lib/guard.js";
import { bindTopbarActions, escapeHtml, initTheme } from "../lib/ui.js";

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
  sectionsList.innerHTML = (profile.sectionIds || [])
    .map(
      (secId) =>
        `<div class="pill">${escapeHtml(secId)}</div>`
    )
    .join("") || `<p class="status-text">No sections joined yet.</p>`;

  document.getElementById("community-info").textContent =
    `Joined campus community: ${profile.communityId || `uni-${profile.uniId}`}`;

  const skillsPills = document.getElementById("skills-pills");
  skillsPills.innerHTML = (profile.skills || [])
    .map((s) => `<span class="pill">${escapeHtml(s)}</span>`)
    .join("");
}

init();
