import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindTopbarActions, escapeHtml, initTheme, reportAsyncError, safeHref, showToast } from "../lib/ui.js";

initTheme();
bindTopbarActions();

const runsList = document.getElementById("runs-list");
const refreshBtn = document.getElementById("refresh-runs-btn");
const filterAgent = document.getElementById("filter-agent");
const filterType = document.getElementById("filter-type");

/** "5 Dec, 7:42 pm" in the student's own locale. */
function when(iso) {
  const d = new Date(iso || "");
  return Number.isNaN(d.getTime())
    ? ""
    : d.toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

function fillFilter(select, values, allLabel) {
  if (!select) return;
  const current = select.value;
  select.innerHTML = `<option value="">${escapeHtml(allLabel)}</option>` +
    values.map((v) => `<option value="${escapeHtml(v)}">${escapeHtml(v)}</option>`).join("");
  select.value = values.includes(current) ? current : "";
}

async function loadRuns() {
  const params = new URLSearchParams({ limit: "100" });
  if (filterAgent?.value) params.set("agent", filterAgent.value);
  if (filterType?.value) params.set("type", filterType.value);
  const res = await apiFetch(`/api/agents/runs?${params.toString()}`);
  fillFilter(filterAgent, res.agents || [], "All agents");
  fillFilter(filterType, res.types || [], "All types");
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
              <p class="run-meta">${escapeHtml(when(r.createdAt))}${r.actionType ? `, ${escapeHtml(r.actionType)}` : ""}</p>
              ${r.llmSource ? `<p class="run-meta"><span class="pill">${escapeHtml(r.llmSource === "own_key" ? `Your ${r.llmProvider || "AI"} key${r.llmModel ? `, ${r.llmModel}` : ""}` : r.llmSource === "platform_fallback" ? "Platform fallback, your key could not be used" : "lockedin platform AI")}</span></p>` : ""}
              ${r.nonReversibleReason ? `<p class="run-meta">${escapeHtml(r.nonReversibleReason)}</p>` : ""}
              <div class="nav-actions">
                ${
                  r.undoable && !r.undone
                    ? `<button class="btn btn-secondary btn-small" data-undo-run="${escapeHtml(r.id)}">Undo</button>`
                    : ""
                }
                ${r.deepLink ? `<a class="btn btn-ghost btn-small" href="${escapeHtml(safeHref(r.deepLink.href, "dashboard.html"))}">${escapeHtml(r.deepLink.label)}</a>` : ""}
              </div>
            </article>
          `
        )
        .join("")
    : `<p class="status-text">Nothing matches. Clear the filters, or <a href="vault.html">add your first lecture file</a> and it will show up here.</p>`;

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

async function loadRunsWithState() {
  try {
    await loadRuns();
  } catch (err) {
    runsList.innerHTML = `<p class="status-text status-error">Could not load your activity: ${escapeHtml(err.message)}. <button class="btn btn-secondary btn-small" type="button" data-runs-retry>Try again</button></p>`;
    runsList.querySelector("[data-runs-retry]")?.addEventListener("click", () => {
      loadRunsWithState().catch(reportAsyncError);
    });
  }
}

async function init() {
  const ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;
  await loadRunsWithState();
}

refreshBtn?.addEventListener("click", () => { loadRunsWithState().catch(reportAsyncError); });
filterAgent?.addEventListener("change", () => { loadRunsWithState().catch(reportAsyncError); });
filterType?.addEventListener("change", () => { loadRunsWithState().catch(reportAsyncError); });

init().catch(reportAsyncError);
