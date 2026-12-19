import { ApiError, apiFetch } from "../lib/api.js?v=20261219-15";
import {
  completeEmailLinkSignIn,
  getUserProfile,
  sendUniversitySignInCode,
  signInWithUniversityPassword,
  verifyUniversitySignInCode,
  waitForAuthState,
} from "../lib/auth.js?v=20261219-15";
import { bindTopbarActions, createEl, initTheme, reportAsyncError, showToast } from "../lib/ui.js?v=20261219-15";
import { pendingInvitePath } from "../lib/invite.js?v=20261219-15";

initTheme();
bindTopbarActions();

const form = document.getElementById("login-form");
const emailInput = document.getElementById("email-input");
const domainHint = document.getElementById("domain-hint");
const statusEl = document.getElementById("login-status");
const submitBtn = document.getElementById("send-link-btn");
const unisList = document.getElementById("supported-unis");

const modeCodeBtn = document.getElementById("mode-code-btn");
const modePasswordBtn = document.getElementById("mode-password-btn");
const codeRequestPanel = document.getElementById("code-request-panel");
const otpStep = document.getElementById("otp-step");
const codeInput = document.getElementById("code-input");
const setupPasswordInput = document.getElementById("setup-password-input");
const verifyCodeBtn = document.getElementById("verify-code-btn");
const resendCodeBtn = document.getElementById("resend-code-btn");

const passwordStep = document.getElementById("password-step");
const loginPasswordInput = document.getElementById("login-password-input");
const passwordSigninBtn = document.getElementById("password-signin-btn");
const useCodeInsteadBtn = document.getElementById("use-code-instead-btn");

let authMode = "code"; // "code" | "password"
let codeTimer = null;

// Optional Cloudflare Turnstile. The widget only appears when a site
// key is provided, by meta tag or by /api/auth/config. With no site
// key nothing loads and sign-in works exactly as before.
const turnstileContainer = document.getElementById("turnstile-container");
let turnstileSiteKey = "";
let turnstileToken = "";
let turnstileWidgetId = null;
let turnstileLoadFailed = false;

async function initTurnstile() {
  const metaKey = document
    .querySelector('meta[name="turnstile-site-key"]')
    ?.getAttribute("content")
    ?.trim();
  turnstileSiteKey = metaKey || "";
  if (!turnstileSiteKey) {
    try {
      const config = await apiFetch("/api/auth/config", { auth: false });
      turnstileSiteKey = config?.turnstileSiteKey || "";
    } catch {
      turnstileSiteKey = "";
    }
  }
  if (!turnstileSiteKey || !turnstileContainer) return;
  try {
    await new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src =
        "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
      script.async = true;
      script.onload = resolve;
      script.onerror = reject;
      document.head.appendChild(script);
    });
    turnstileContainer.hidden = false;
    turnstileWidgetId = window.turnstile.render(turnstileContainer, {
      sitekey: turnstileSiteKey,
      callback: (token) => {
        turnstileToken = token || "";
      },
      "expired-callback": () => {
        turnstileToken = "";
      },
      "error-callback": () => {
        turnstileToken = "";
      },
    });
  } catch {
    turnstileLoadFailed = true;
    turnstileContainer.hidden = true;
  }
}

function resetTurnstile() {
  turnstileToken = "";
  if (turnstileWidgetId !== null && window.turnstile) {
    window.turnstile.reset(turnstileWidgetId);
  }
}

function startCodeCountdown(expiresInSeconds, resendAfterSeconds) {
  const guidance = document.getElementById("code-guidance");
  const expiresAt = Date.now() + (expiresInSeconds || 600) * 1000;
  const resendAt = Date.now() + (resendAfterSeconds || 45) * 1000;
  window.clearInterval(codeTimer);
  const tick = () => {
    const now = Date.now();
    const expiryLeft = Math.max(0, Math.round((expiresAt - now) / 1000));
    const resendLeft = Math.max(0, Math.round((resendAt - now) / 1000));
    const mins = Math.floor(expiryLeft / 60);
    const secs = String(expiryLeft % 60).padStart(2, "0");
    if (guidance) {
      guidance.textContent =
        expiryLeft > 0
          ? `This code expires in ${mins}:${secs}.`
          : "This code has expired. Resend a new code.";
    }
    resendCodeBtn.disabled = resendLeft > 0;
    resendCodeBtn.textContent =
      resendLeft > 0 ? `Resend code (${resendLeft}s)` : "Resend code";
    if (expiryLeft <= 0 && resendLeft <= 0) window.clearInterval(codeTimer);
  };
  tick();
  codeTimer = window.setInterval(tick, 1000);
}

async function redirectIfSignedIn(user) {
  const profile = await getUserProfile(user.uid);
  if (profile?.waitlisted) {
    window.location.replace("/waitlist");
  } else if (profile && profile.onboarded) {
    window.location.replace(pendingInvitePath() || "/dashboard");
  } else {
    window.location.replace("/onboarding");
  }
}

async function loadSupportedUniversities() {
  try {
    const data = await apiFetch("/api/tenants/universities", { auth: false });
    unisList.replaceChildren(
      ...(data.universities || []).map((u) =>
        createEl("li", {}, [
          createEl("strong", { text: u.shortName ?? "" }),
          " ",
          createEl("span", { text: `${(u.domains || []).join(", ")} - ${u.pilotStatus === "live" ? "live now" : "waitlist open"}` }),
        ])
      )
    );
  } catch (err) {
    unisList.replaceChildren(
      createEl("li", { text: `Could not load university list (${err.message})` })
    );
  }
}

function setMode(nextMode) {
  authMode = nextMode;
  const isCode = nextMode === "code";
  modeCodeBtn?.setAttribute("aria-selected", String(isCode));
  modePasswordBtn?.setAttribute("aria-selected", String(!isCode));

  if (isCode) {
    codeRequestPanel.hidden = false;
    passwordStep.hidden = true;
  } else {
    codeRequestPanel.hidden = true;
    otpStep.hidden = true;
    passwordStep.hidden = false;
    loginPasswordInput?.focus();
  }
  clearStatus();
}

async function init() {
  loadSupportedUniversities().catch(reportAsyncError);
  initTurnstile().catch(reportAsyncError);

  // Keep supporting returning from a Firebase email link if one was used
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
  if (existing && existing.emailVerified) {
    await redirectIfSignedIn(existing);
  } else if (existing) {
    const statusEl = document.getElementById("login-status");
    if (statusEl) {
      statusEl.textContent =
        "You are signed in, but your email is not verified yet. Request a fresh code below to finish verifying.";
      statusEl.className = "status-text";
    }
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
    // Only blame the email field for validation errors, not wrong OTP code.
    if ((err.message || "").toLowerCase().includes("code")) return null;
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

function showError(err, fallbackMsg) {
  const problem = emailProblem(err);
  if (problem) {
    clearStatus();
    setEmailHint(problem, "error");
    emailInput.focus();
    return;
  }
  const msg =
    err?.code === "auth/invalid-credential" || err?.code === "auth/wrong-password"
      ? "Incorrect email or password. Try again or use a 6-digit code."
      : err instanceof ApiError
      ? err.message || fallbackMsg
      : err?.name === "TypeError"
      ? "We couldn’t reach lockedin. Try again in a moment."
      : err.message || fallbackMsg;
  statusEl.textContent = msg;
  statusEl.className = "status-text status-error";
  showToast(msg, "error");
}

let checkSeq = 0;

emailInput?.addEventListener("input", () => {
  checkSeq += 1;
  setEmailHint("");
  if (authMode === "code" && !otpStep.hidden) {
    otpStep.hidden = true;
    codeRequestPanel.hidden = false;
    codeInput.value = "";
  }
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
    setEmailHint(problem || "", problem ? "error" : "");
  }
});

modeCodeBtn?.addEventListener("click", () => setMode("code"));
modePasswordBtn?.addEventListener("click", () => setMode("password"));
useCodeInsteadBtn?.addEventListener("click", () => setMode("code"));

async function requestCode() {
  const email = emailInput.value.trim();
  if (!email) return;
  if (turnstileSiteKey && turnstileLoadFailed) {
    statusEl.textContent =
      "The verification check could not load. Refresh the page and try again.";
    statusEl.className = "status-text status-error";
    return;
  }
  if (turnstileSiteKey && !turnstileToken) {
    statusEl.textContent = "Please complete the verification check first.";
    statusEl.className = "status-text status-error";
    return;
  }

  checkSeq += 1;
  submitBtn.disabled = true;
  resendCodeBtn.disabled = true;
  statusEl.textContent = "Sending your 6-digit sign-in code…";
  statusEl.className = "status-text";

  try {
    const res = await sendUniversitySignInCode(email, turnstileToken);
    setEmailHint("");
    if (res.mode === "link") {
      statusEl.textContent = `Sign-in link sent to ${email}. Open it on this device to finish signing in.`;
      statusEl.className = "status-text status-ok";
      showToast("Sign-in link sent", "success");
    } else {
      otpStep.hidden = false;
      codeRequestPanel.hidden = true;
      startCodeCountdown(res.expiresInSeconds, res.resendAfterSeconds);
      statusEl.textContent = `6-digit sign-in code sent to ${email}. Check your inbox (and spam or junk) and enter it below. ${res.guidance || ""}`;
      statusEl.className = "status-text status-ok";
      showToast("Verification code sent", "success");
      codeInput?.focus();
    }
  } catch (err) {
    showError(err, "We couldn’t send the verification code. Try again.");
  } finally {
    // Turnstile tokens are single-use, so a resend needs a fresh one.
    resetTurnstile();
    submitBtn.disabled = false;
    if (otpStep.hidden) resendCodeBtn.disabled = false;
  }
}

async function verifyCode() {
  const email = emailInput.value.trim();
  const code = codeInput.value.trim();
  const password = setupPasswordInput.value;
  if (!email) return;
  if (!code) {
    statusEl.textContent = "Enter the 6-digit verification code from your email.";
    statusEl.className = "status-text status-error";
    codeInput.focus();
    return;
  }
  if (password && password.length < 8) {
    statusEl.textContent = "Optional password must be at least 8 characters (or leave it blank).";
    statusEl.className = "status-text status-error";
    setupPasswordInput.focus();
    return;
  }

  verifyCodeBtn.disabled = true;
  statusEl.textContent = "Verifying code…";
  statusEl.className = "status-text";

  try {
    const user = await verifyUniversitySignInCode(email, code, password);
    statusEl.textContent = "Email verified. Opening your workspace…";
    statusEl.className = "status-text status-ok";
    await redirectIfSignedIn(user);
  } catch (err) {
    showError(err, "Could not verify that code. Check the digits and try again.");
  } finally {
    verifyCodeBtn.disabled = false;
  }
}

async function signInPassword() {
  const email = emailInput.value.trim();
  const password = loginPasswordInput.value;
  if (!email) return;
  if (!password) {
    statusEl.textContent = "Enter your password or switch to a 6-digit email code.";
    statusEl.className = "status-text status-error";
    loginPasswordInput.focus();
    return;
  }

  passwordSigninBtn.disabled = true;
  statusEl.textContent = "Signing in…";
  statusEl.className = "status-text";

  try {
    const user = await signInWithUniversityPassword(email, password);
    statusEl.textContent = "Signed in. Opening your workspace…";
    statusEl.className = "status-text status-ok";
    await redirectIfSignedIn(user);
  } catch (err) {
    showError(err, "Could not sign in with that email and password.");
  } finally {
    passwordSigninBtn.disabled = false;
  }
}

form?.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (authMode === "password") {
    await signInPassword();
  } else if (!otpStep.hidden) {
    await verifyCode();
  } else {
    await requestCode();
  }
});

verifyCodeBtn?.addEventListener("click", () => { verifyCode().catch(reportAsyncError); });
resendCodeBtn?.addEventListener("click", () => { requestCode().catch(reportAsyncError); });

init().catch(reportAsyncError);
