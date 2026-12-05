import { ApiError, apiFetch } from "../lib/api.js";
import {
  completeEmailLinkSignIn,
  getUserProfile,
  sendUniversitySignInLink,
  waitForAuthState,
} from "../lib/auth.js";
import { bindTopbarActions, escapeHtml, initTheme, showToast } from "../lib/ui.js";

initTheme();
bindTopbarActions();

const form = document.getElementById("login-form");
const emailInput = document.getElementById("email-input");
const domainHint = document.getElementById("domain-hint");
const statusEl = document.getElementById("login-status");
const submitBtn = document.getElementById("send-link-btn");
const unisList = document.getElementById("supported-unis");

async function redirectIfSignedIn(user) {
  const profile = await getUserProfile(user.uid);
  if (profile && profile.onboarded) {
    window.location.replace("dashboard.html");
  } else {
    window.location.replace("onboarding.html");
  }
}

async function loadSupportedUniversities() {
  try {
    const data = await apiFetch("/api/tenants/universities", { auth: false });
    unisList.innerHTML = (data.universities || [])
      .map(
        (u) =>
          `<li><strong>${escapeHtml(u.shortName)}</strong> <span>${escapeHtml(
            (u.domains || []).join(", ")
          )}</span></li>`
      )
      .join("");
  } catch (err) {
    unisList.innerHTML = `<li>Could not load university list (${escapeHtml(err.message)})</li>`;
  }
}

async function init() {
  loadSupportedUniversities();

  // Handle returning from Firebase email link
  try {
    const linkUser = await completeEmailLinkSignIn();
    if (linkUser) {
      statusEl.textContent = "Email verified. Opening your workspace…";
      statusEl.className = "status-text status-ok";
      await redirectIfSignedIn(linkUser);
      return;
    }
  } catch (err) {
    statusEl.textContent = err.message;
    statusEl.className = "status-text status-error";
    showToast(err.message, "error");
  }

  const existing = await waitForAuthState();
  if (existing) {
    await redirectIfSignedIn(existing);
  }
}

/**
 * The message for an email the server refused, or null when the failure was something
 * else (network down, API paused, Firebase error), which must not be blamed on the email.
 */
function emailProblem(err) {
  if (!(err instanceof ApiError)) return null;
  if (err.status === 403) {
    return "This email isn’t from a supported university. Use the address your university gave you.";
  }
  if (err.status === 422 || err.status === 400) {
    return "Enter a full email address, like k231234@nu.edu.pk.";
  }
  return null;
}

/** Email feedback lives in one place: the hint under the field. */
function setEmailHint(text, kind = "") {
  domainHint.textContent = text;
  domainHint.className = kind ? `status-text status-${kind}` : "status-text";
  if (kind === "error") emailInput.setAttribute("aria-invalid", "true");
  else emailInput.removeAttribute("aria-invalid");
}

function clearStatus() {
  statusEl.textContent = "";
  statusEl.className = "status-text";
}

let checkSeq = 0;

emailInput?.addEventListener("input", () => {
  // A stale verdict about the previous text is misleading while the student types.
  checkSeq += 1;
  setEmailHint("");
  if (statusEl.classList.contains("status-error")) clearStatus();
});

emailInput?.addEventListener("blur", async () => {
  const value = emailInput.value.trim();
  if (!value || !value.includes("@")) {
    setEmailHint("");
    return;
  }
  const seq = ++checkSeq;
  try {
    const res = await apiFetch("/api/tenants/validate-email", {
      method: "POST",
      auth: false,
      body: JSON.stringify({ email: value }),
    });
    if (seq === checkSeq) setEmailHint(`${res.uniName} email`, "ok");
  } catch (err) {
    if (seq !== checkSeq) return;
    const problem = emailProblem(err);
    // Only the server's verdict marks the email wrong; a failed check says nothing about it.
    setEmailHint(problem || "", problem ? "error" : "");
  }
});

form?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const email = emailInput.value.trim();
  if (!email) return;

  checkSeq += 1;
  submitBtn.disabled = true;
  statusEl.textContent = "Sending your sign-in link…";
  statusEl.className = "status-text";

  try {
    await sendUniversitySignInLink(email);
    setEmailHint("");
    statusEl.textContent = `Sign-in link sent to ${email}. Open it on this device to finish signing in.`;
    statusEl.className = "status-text status-ok";
    showToast("Sign-in link sent", "success");
  } catch (err) {
    const problem = emailProblem(err);
    if (problem) {
      clearStatus();
      setEmailHint(problem, "error");
      emailInput.focus();
    } else {
      const msg =
        err instanceof ApiError || err?.name === "TypeError"
          ? "We couldn’t reach lockedin to send the link. Try again in a moment."
          : err.message || "We couldn’t send the sign-in link. Try again.";
      statusEl.textContent = msg;
      statusEl.className = "status-text status-error";
      showToast(msg, "error");
    }
  } finally {
    submitBtn.disabled = false;
  }
});

init();
