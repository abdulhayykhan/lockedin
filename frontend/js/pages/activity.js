import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindTopbarActions, escapeHtml, initTheme, showToast } from "../lib/ui.js";

initTheme();
bindTopbarActions();

const runsList = document.getElementById("runs-list");
const refreshBtn = document.getElementById("refresh-runs-btn");

async function loadRuns() {
  const res = await apiFetch("/api/agents/runs?limit=100");
  const runs = res.runs || [];
  runsList.innerHTML = runs.length
    ? runs
        .map(
          (r) => `
            <article class="card stack">
              <div class="nav-actions" style="justify-content: space-between;">
                <div>
                  <strong>${escapeHtml(r.agent)}</strong>
                  <small style="color:var(--muted)"> • ${escapeHtml(r.trigger)}</small>
                </div>
                <span class="badge">${escapeHtml(r.undone ? "undone" : r.status)}</span>
              </div>
              <div style="font-size:0.95rem;">
                <div><strong>Input:</strong> ${escapeHtml(r.inputSummary)}</div>
                <div><strong>Output:</strong> ${escapeHtml(r.outputSummary)}</div>
                <small style="color:var(--muted)">${escapeHtml(r.createdAt || "")}</small>
              </div>
              ${
                r.undoable && !r.undone
                  ? `<div><button class="btn btn-secondary" data-undo-run="${escapeHtml(r.id)}">Undo action</button></div>`
                  : ""
              }
            </article>
          `
        )
        .join("")
    : `<p class="status-text">No agent runs recorded yet.</p>`;

  runsList.querySelectorAll("[data-undo-run]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        await apiFetch(`/api/agents/runs/${encodeURIComponent(btn.dataset.undoRun)}/undo`, {
          method: "POST",
        });
        showToast("Agent action undone!", "success");
        await loadRuns();
      } catch (err) {
        showToast(err.message, "error");
        btn.disabled = false;
      }
    });
  });
}

async function init() {
  const ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;
  await loadRuns();
}

refreshBtn?.addEventListener("click", loadRuns);

init();
