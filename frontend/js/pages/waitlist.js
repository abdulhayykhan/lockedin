import { apiFetch } from "../lib/api.js?v=20261219-12";
import { signOutUser, waitForAuthState } from "../lib/auth.js?v=20261219-12";
import { bindTopbarActions, createEl, initTheme, reportAsyncError } from "../lib/ui.js?v=20261219-12";

initTheme();
bindTopbarActions();

const title = document.getElementById("waitlist-title");
const message = document.getElementById("waitlist-message");
const details = document.getElementById("waitlist-details");
document.getElementById("waitlist-signout")?.addEventListener("click", () => {
  signOutUser().catch(reportAsyncError);
});

function formatDate(value) {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleDateString("en-GB", {
    day: "numeric", month: "long", year: "numeric",
  });
}

async function init() {
  const user = await waitForAuthState();
  if (!user) {
    window.location.replace("/login");
    return;
  }
  const state = await apiFetch("/api/waitlist/status");
  if (!state.waitlisted) {
    window.location.replace(state.onboarded ? "/dashboard" : "/onboarding");
    return;
  }
  title.textContent = state.alreadyJoined
    ? "You have already joined the waitlist"
    : "You are on the waitlist";
  message.textContent =
    `lockedin is not live at ${state.uniName} yet. We will email ${state.email} ` +
    "when your university opens. Then you can complete your setup and enter your section.";
  details.replaceChildren(
    createEl("p", { className: "status-text", text: `University: ${state.uniName}` }),
    createEl("p", {
      className: "status-text",
      text: `Waitlist joined: ${formatDate(state.joinedAt)}`,
    }),
  );
}

init().catch((err) => {
  message.textContent = `We could not check your waitlist status. ${err.message || "Try again shortly."}`;
});
