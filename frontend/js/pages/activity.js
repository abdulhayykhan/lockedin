import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindTopbarActions, escapeHtml, initTheme, showToast } from "../lib/ui.js";

initTheme();
bindTopbarActions();

const runsList = document.getElementById("runs-list");
const refreshBtn = document.getElementById("refresh-runs-btn");

/** "5 Dec, 7:42 pm" in the student's own locale. */
function when(iso) {
  const d = new Date(iso || "");
  return Number.isNaN(d.getTime())
    ? ""
    : d.toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

async function loadRuns() {
  const res = await apiFetch("/api/agents/runs?limit=100");
  const runs = res.runs || [];
  runsList.innerHTML = runs.length
    ? runs
        .map(
          (r) => `
            <article class="card run${r.undone ? " is-undone" : ""}">
              <div class="run-head">
                <strong>${escapeHtml(r.agent)}</strong>
                <span class="status-pill ${r.status === "failed" ? "status-conflict" : r.undone ? "status-unconfirmed" : "status-confirmed"}">${escapeHtml(r.undone ? "Undone" : r.status === "failed" ? "Failed" : "Done")}</span>
              </div>
              <p class="run-what">${escapeHtml(r.outputSummary)}</p>
              <p class="run-meta">${escapeHtml(r.inputSummary)}</p>
              <p class="run-meta">${escapeHtml(when(r.createdAt))}</p>
              ${
                r.undoable && !r.undone
                  ? `<button class="btn btn-secondary btn-small" data-undo-run="${escapeHtml(r.id)}">Undo</button>`
                  : ""
              }
            </article>
          `
        )
        .join("")
    : `<p class="status-text">Nothing yet. <a href="vault.html">Add your first lecture file</a> and it will show up here.</p>`;

  runsList.querySelectorAll("[data-undo-run]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        await apiFetch(`/api/agents/runs/${encodeURIComponent(btn.dataset.undoRun)}/undo`, {
          method: "POST",
        });
        showToast("Undone", "success");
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
