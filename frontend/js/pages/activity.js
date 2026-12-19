import { apiFetch } from "../lib/api.js?v=20261219-19";
import { requireAuth } from "../lib/guard.js?v=20261219-19";
import { bindTopbarActions, createEl, createOption, initTheme, reportAsyncError, safeHref, showToast } from "../lib/ui.js?v=20261219-19";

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
  select.replaceChildren(
    createOption("", allLabel),
    ...values.map((v) => createOption(v, v))
  );
  select.value = values.includes(current) ? current : "";
}

function llmSourceLabel(r) {
  if (r.llmSource === "own_primary_key" || r.llmSource === "own_key") {
    return `Your primary ${r.llmProvider || "AI"} key${r.llmModel ? `, ${r.llmModel}` : ""}`;
  }
  if (r.llmSource === "own_fallback_key") {
    return `Your fallback ${r.llmProvider || "AI"} key${r.llmModel ? `, ${r.llmModel}` : ""}`;
  }
  if (r.llmSource === "platform_privacy") {
    return "lockedin platform AI, used for privacy with other students' data";
  }
  if (r.llmSource === "platform_fallback") {
    return "lockedin fallback, your keys could not be used";
  }
  return "lockedin platform AI";
}

function runCard(r) {
  const failed = r.status === "failed" || /\b(fail|failed|error|needs review)\b/i.test(`${r.outputSummary || ""} ${r.inputSummary || ""}`);
  let statusClass = "status-confirmed";
  let statusLabel = "Done";
  if (r.status === "skipped") { statusClass = "status-unconfirmed"; statusLabel = "Skipped"; }
  if (failed) { statusClass = "status-conflict"; statusLabel = "Needs attention"; }
  if (r.undone) { statusClass = "status-unconfirmed"; statusLabel = "Undone"; }
  const actions = [];
  if (r.undoable && !r.undone) {
    actions.push(createEl("button", {
      className: "btn btn-secondary btn-small",
      text: "Undo",
      dataset: { undoRun: r.id },
    }));
  }
  if (r.deepLink) {
    actions.push(createEl("a", {
      className: "btn btn-ghost btn-small",
      text: r.deepLink.label,
      attrs: { href: safeHref(r.deepLink.href, "/dashboard") },
    }));
  }
  return createEl("article", { className: `card run${r.undone ? " is-undone" : ""}` }, [
    createEl("div", { className: "run-head" }, [
      createEl("strong", { text: r.agent }),
      createEl("span", { className: `status-pill ${statusClass}`, text: statusLabel }),
    ]),
    createEl("p", { className: "run-what", text: r.outputSummary }),
    createEl("p", { className: "run-meta", text: r.inputSummary }),
    createEl("p", {
      className: "run-meta",
      text: `${when(r.createdAt)}${r.actionType ? `, ${r.actionType}` : ""}`,
    }),
    r.llmSource
      ? createEl("p", { className: "run-meta" }, [
          createEl("span", { className: "pill", text: llmSourceLabel(r) }),
        ])
      : null,
    r.nonReversibleReason
      ? createEl("p", { className: "run-meta", text: r.nonReversibleReason })
      : null,
    createEl("div", { className: "nav-actions" }, actions),
  ]);
}

async function loadRuns() {
  const params = new URLSearchParams({ limit: "100" });
  if (filterAgent?.value) params.set("agent", filterAgent.value);
  if (filterType?.value) params.set("type", filterType.value);
  const res = await apiFetch(`/api/agents/runs?${params.toString()}`);
  fillFilter(filterAgent, res.agents || [], "All agents");
  fillFilter(filterType, res.types || [], "All types");
  const runs = res.runs || [];
  if (runs.length) {
    runsList.replaceChildren(...runs.map(runCard));
  } else {
    runsList.replaceChildren(
      createEl("p", { className: "status-text" }, [
        "Nothing matches. Clear the filters, or ",
        createEl("a", { text: "add your first lecture file", attrs: { href: "/vault" } }),
        " and it will show up here.",
      ])
    );
  }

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
    const retryBtn = createEl("button", {
      className: "btn btn-secondary btn-small",
      text: "Try again",
      attrs: { type: "button" },
      dataset: { runsRetry: "" },
    });
    runsList.replaceChildren(
      createEl("p", { className: "status-text status-error" }, [
        `Could not load your activity: ${err.message}. `,
        retryBtn,
      ])
    );
    retryBtn.addEventListener("click", () => {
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
