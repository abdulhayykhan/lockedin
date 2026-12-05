import { apiFetch } from "../lib/api.js";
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
          `<li><strong>${escapeHtml(u.shortName)}</strong> — ${escapeHtml(
            (u.domains || []).join(", ")
          )}</li>`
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
      statusEl.textContent = "Email verified! Loading your workspace...";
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

emailInput?.addEventListener("blur", async () => {
  const value = emailInput.value.trim();
  if (!value || !value.includes("@")) {
    domainHint.textContent = "";
    return;
  }
  try {
    const res = await apiFetch("/api/tenants/validate-email", {
      method: "POST",
      auth: false,
      body: JSON.stringify({ email: value }),
    });
    domainHint.textContent = `Verified domain: ${res.uniName}`;
    domainHint.className = "status-text status-ok";
  } catch {
    domainHint.textContent = "Domain is not on the supported Karachi universities list.";
    domainHint.className = "status-text status-error";
  }
});

form?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const email = emailInput.value.trim();
  if (!email) return;

  submitBtn.disabled = true;
  statusEl.textContent = "Checking university domain and sending sign-in link...";
  statusEl.className = "status-text";

  try {
    const res = await sendUniversitySignInLink(email);
    statusEl.textContent = `Sign-in link sent to ${email} (${res.uniName}). Check your inbox!`;
    statusEl.className = "status-text status-ok";
    showToast("Verification link sent!", "success");
  } catch (err) {
    let msg = err.message;
    try {
      const parsed = JSON.parse(msg);
      if (parsed.detail) msg = parsed.detail;
    } catch {
      // Keep original message
    }
    statusEl.textContent = msg;
    statusEl.className = "status-text status-error";
    showToast(msg, "error");
  } finally {
    submitBtn.disabled = false;
  }
});

init();
