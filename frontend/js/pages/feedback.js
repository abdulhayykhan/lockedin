import { apiFetch } from "../lib/api.js?v=20261219-17";
import { requireAuth } from "../lib/guard.js?v=20261219-17";
import { bindTopbarActions, initTheme, reportAsyncError, showToast } from "../lib/ui.js?v=20261219-17";

initTheme();
bindTopbarActions();

async function init() {
  const authState = await requireAuth();
  if (!authState) return;

  document.getElementById("feedback-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("feedback-btn");
    const status = document.getElementById("feedback-status");
    btn.disabled = true;
    status.textContent = "Sending...";
    try {
      const res = await apiFetch("/api/feedback", {
        method: "POST",
        body: JSON.stringify({
          type: document.getElementById("feedback-type").value,
          message: document.getElementById("feedback-message").value.trim(),
          page: window.location.pathname,
        }),
      });
      status.textContent = res.message || "Thanks, your report was sent.";
      document.getElementById("feedback-message").value = "";
      showToast(status.textContent, "success");
    } catch (err) {
      status.textContent = err.message || "Could not send your report. Try again.";
      showToast(status.textContent, "error");
    } finally {
      btn.disabled = false;
    }
  });
}

init().catch(reportAsyncError);
