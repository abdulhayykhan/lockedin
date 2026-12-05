import {
  isSignInWithEmailLink,
  onAuthStateChanged,
  sendSignInLinkToEmail,
  signInWithEmailLink,
  signOut,
} from "https://www.gstatic.com/firebasejs/11.0.2/firebase-auth.js";
import { doc, getDoc } from "https://www.gstatic.com/firebasejs/11.0.2/firebase-firestore.js";
import { auth, db } from "./firebase.js";
import { apiFetch } from "./api.js";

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
  return new Promise((resolve) => {
    const unsub = onAuthStateChanged(auth, (user) => {
      unsub();
      resolve(user);
    });
  });
}

/**
 * Load the user's Firestore profile document from `users/{uid}`.
 * @param {string} uid
 */
export async function getUserProfile(uid) {
  const snap = await getDoc(doc(db, "users", uid));
  return snap.exists() ? snap.data() : null;
}

export async function signOutUser() {
  await signOut(auth);
  window.location.href = "login.html";
}
