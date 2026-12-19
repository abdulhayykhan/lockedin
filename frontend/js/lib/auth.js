import {
  isSignInWithEmailLink,
  onAuthStateChanged,
  sendSignInLinkToEmail,
  signInWithCustomToken,
  signInWithEmailAndPassword,
  signInWithEmailLink,
  signOut,
} from "https://www.gstatic.com/firebasejs/11.0.2/firebase-auth.js";
import { auth } from "./firebase.js?v=20261219-19";
import { ApiError, apiFetch } from "./api.js?v=20261219-19";

const EMAIL_STORAGE_KEY = "lockedin_email_for_signin";

/**
 * Validate email against the university domain allowlist and send Firebase email link.
 * @param {string} email
 */
export async function sendUniversitySignInLink(email) {
  const cleanEmail = email.trim().toLowerCase();
  const validation = await apiFetch("/api/tenants/validate-email", {
    method: "POST",
    auth: false,
    body: JSON.stringify({ email: cleanEmail }),
  });

  const actionCodeSettings = {
    url: `${window.location.origin}/login.html`,
    handleCodeInApp: true,
  };

  await sendSignInLinkToEmail(auth, cleanEmail, actionCodeSettings);
  window.localStorage.setItem(EMAIL_STORAGE_KEY, cleanEmail);
  return validation;
}

/**
 * Send a 6-digit verification code via the backend; falls back to Firebase email link if SMTP is unconfigured (503).
 * @param {string} email
 */
export async function sendUniversitySignInCode(email, turnstileToken = "") {
  const cleanEmail = email.trim().toLowerCase();
  const payload = { email: cleanEmail };
  if (turnstileToken) {
    payload.turnstileToken = turnstileToken;
  }
  try {
    const res = await apiFetch("/api/auth/send-code", {
      method: "POST",
      auth: false,
      body: JSON.stringify(payload),
    });
    return { ...res, mode: "code" };
  } catch (err) {
    // Only the unconfigured-SMTP 503 falls back to an email link. A
    // daily-limit or verification-check 503 must not bypass those
    // protections by switching delivery channels.
    if (
      err instanceof ApiError &&
      err.status === 503 &&
      (err.message || "").includes("not configured")
    ) {
      const validation = await sendUniversitySignInLink(cleanEmail);
      return { ...validation, email: cleanEmail, mode: "link" };
    }
    throw err;
  }
}

/**
 * Verify a 6-digit university email code, optionally save a password, and sign in via Firebase Custom Token.
 * @param {string} email
 * @param {string} code
 * @param {string} [password]
 */
export async function verifyUniversitySignInCode(email, code, password = "") {
  const cleanEmail = email.trim().toLowerCase();
  const payload = { email: cleanEmail, code: code.trim() };
  if (password) {
    payload.password = password;
  }
  const data = await apiFetch("/api/auth/verify-code", {
    method: "POST",
    auth: false,
    body: JSON.stringify(payload),
  });
  const result = await signInWithCustomToken(auth, data.customToken);
  window.localStorage.removeItem(EMAIL_STORAGE_KEY);
  return result.user;
}

/**
 * Sign in an already-verified university student with email + password.
 * @param {string} email
 * @param {string} password
 */
export async function signInWithUniversityPassword(email, password) {
  const cleanEmail = email.trim().toLowerCase();
  await apiFetch("/api/tenants/validate-email", {
    method: "POST",
    auth: false,
    body: JSON.stringify({ email: cleanEmail }),
  });

  const result = await signInWithEmailAndPassword(auth, cleanEmail, password);
  if (!result.user?.emailVerified) {
    await signOut(auth);
    throw new Error("Verify your university email with a 6-digit code before signing in with a password.");
  }
  return result.user;
}

/**
 * Complete email-link sign-in if the current URL is a Firebase sign-in link.
 * @param {string} [fallbackEmail]
 */
export async function completeEmailLinkSignIn(fallbackEmail) {
  if (!isSignInWithEmailLink(auth, window.location.href)) {
    return null;
  }

  let email = window.localStorage.getItem(EMAIL_STORAGE_KEY) || fallbackEmail || "";
  if (!email) {
    email = window.prompt("Confirm your university email to finish signing in:") || "";
  }
  email = email.trim().toLowerCase();
  if (!email) {
    throw new Error("University email is required to complete sign-in.");
  }

  // Re-verify university domain before completing sign-in
  await apiFetch("/api/tenants/validate-email", {
    method: "POST",
    auth: false,
    body: JSON.stringify({ email }),
  });

  const result = await signInWithEmailLink(auth, email, window.location.href);
  window.localStorage.removeItem(EMAIL_STORAGE_KEY);
  window.history.replaceState({}, document.title, window.location.pathname);
  return result.user;
}

/**
 * Resolve the current Firebase Auth user once SDK initializes.
 */
export function waitForAuthState() {
  return new Promise((resolve, reject) => {
    const timer = window.setTimeout(() => {
      unsub();
      reject(new Error("Sign-in check timed out. Check your connection and reload."));
    }, 15000);
    const unsub = onAuthStateChanged(
      auth,
      (user) => {
        window.clearTimeout(timer);
        unsub();
        resolve(user);
      },
      (err) => {
        window.clearTimeout(timer);
        unsub();
        reject(err);
      }
    );
  });
}

/**
 * Load the signed-in student's profile from the API.
 * @param {string} uid
 */
let profileMemo = null;

export async function getUserProfile(uid) {
  // One profile fetch per page load, shared by guard and page code, plus a
  // two-minute session cache so moving between pages does not spend a
  // Firestore read on every navigation. Sign-out clears it.
  if (profileMemo && profileMemo.uid === uid) return profileMemo.promise;
  const cacheKey = `lockedin_profile:${uid}`;
  try {
    const raw = window.sessionStorage.getItem(cacheKey);
    if (raw) {
      const { at, profile } = JSON.parse(raw);
      if (Date.now() - at < 2 * 60 * 1000) return profile;
    }
  } catch { /* storage unavailable: fall through to network */ }
  const promise = apiFetch("/api/profile/me")
    .then((data) => {
      const profile = data.profile || null;
      try {
        window.sessionStorage.setItem(cacheKey, JSON.stringify({ at: Date.now(), profile }));
      } catch { /* best effort */ }
      return profile;
    })
    .catch((err) => {
      profileMemo = null;
      throw err;
    });
  profileMemo = { uid, promise };
  return promise;
}

export async function signOutUser() {
  profileMemo = null;
  try {
    Object.keys(window.sessionStorage)
      .filter((key) => key.startsWith("lockedin_profile:") || key.startsWith("lockedin_cache:"))
      .forEach((key) => window.sessionStorage.removeItem(key));
  } catch { /* storage unavailable */ }
  // A parked group invite belongs to the signed-in session; never carry it
  // into the next account that signs in on this device.
  try {
    window.localStorage.removeItem("lockedin_pending_group_invite");
  } catch {
    // Storage unavailable: nothing parked to clear.
  }
  await signOut(auth);
  window.location.href = "/login";
}
