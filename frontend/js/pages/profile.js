import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindTopbarActions, escapeHtml, initTheme, showToast } from "../lib/ui.js";

initTheme();
bindTopbarActions();

async function init() {
  const ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;

  const res = await apiFetch("/api/social/profile");
  const p = res.profile;
  const stats = res.stats || {};

  document.getElementById("profile-badge").textContent = `${p.uniName} • ${p.role}`;
  document.getElementById("profile-name").textContent = p.name || p.email;
  document.getElementById("profile-meta").textContent = `${p.degree} • Semester ${p.semester} • Section ${p.sectionName}`;
  document.getElementById("profile-stats").innerHTML = `
    <span class="pill">Vault items: ${escapeHtml(stats.vaultItems ?? 0)}</span>
    <span class="pill">Feed posts: ${escapeHtml(stats.posts ?? 0)}</span>
    <span class="pill">Reputation: ${escapeHtml(p.reputation ?? 0)}</span>
  `;

  document.getElementById("p-name").value = p.name || "";
  document.getElementById("p-skills").value = (p.skills || []).join(", ");
  document.getElementById("p-interests").value = (p.interests || []).join(", ");
  document.getElementById("p-goals").value = p.goals || "";
  document.getElementById("p-visibility").value = p.privacy?.profileVisibility || "public";
  document.getElementById("p-email-reminders").checked = p.emailDeadlineReminders === true;
  document.getElementById("p-email-conflicts").checked = p.emailConflictAlerts === true;

  document.getElementById("profile-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const csv = (v) => v.split(",").map((s) => s.trim()).filter(Boolean);
    try {
      await apiFetch("/api/social/profile", {
        method: "PATCH",
        body: JSON.stringify({
          name: document.getElementById("p-name").value.trim(),
          skills: csv(document.getElementById("p-skills").value),
          interests: csv(document.getElementById("p-interests").value),
          goals: document.getElementById("p-goals").value.trim(),
          emailDeadlineReminders: document.getElementById("p-email-reminders").checked,
          emailConflictAlerts: document.getElementById("p-email-conflicts").checked,
          privacy: {
            profileVisibility: document.getElementById("p-visibility").value,
            allowMessages: "verified",
            showActivity: true,
          },
        }),
      });
      showToast("Changes saved", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

init();
