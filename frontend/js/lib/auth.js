import { apiFetch } from "./api.js?v=20261220-1";
import { clearSession, getStoredUser, getToken, storeSession, tokenExpiry } from "./session.js?v=20261220-1";

export async function sendUniversitySignInCode(email, turnstileToken = "") {
  const cleanEmail = email.trim().toLowerCase();
  const payload = { email: cleanEmail };
  if (turnstileToken) payload.turnstileToken = turnstileToken;
  const res = await apiFetch("/api/auth/send-code", {
    method: "POST",
    auth: false,
    body: JSON.stringify(payload),
  });
  return { ...res, mode: "code" };
}

export async function verifyUniversitySignInCode(email, code, password = "") {
  const cleanEmail = email.trim().toLowerCase();
  const payload = { email: cleanEmail, code: code.trim() };
  if (password) payload.password = password;
  const data = await apiFetch("/api/auth/verify-code", {
    method: "POST",
    auth: false,
    body: JSON.stringify(payload),
  });
  const user = data.user || { uid: data.uid, email: cleanEmail, emailVerified: true };
  storeSession(data.token || data.customToken, user);
  return user;
}

export async function signInWithUniversityPassword(email, password) {
  const cleanEmail = email.trim().toLowerCase();
  const data = await apiFetch("/api/auth/login", {
    method: "POST",
    auth: false,
    body: JSON.stringify({ email: cleanEmail, password }),
  });
  const user = data.user || { uid: data.uid, email: cleanEmail, emailVerified: true };
  storeSession(data.token || data.customToken, user);
  return user;
}

export async function waitForAuthState() {
  const token = getToken();
  const user = getStoredUser();
  if (!token || !user?.uid) return null;
  if (tokenExpiry(token) && tokenExpiry(token) < Date.now()) {
    clearSession();
    return null;
  }
  return { ...user, emailVerified: true };
}

let profileMemo = null;

export async function getUserProfile(uid) {
  if (profileMemo && profileMemo.uid === uid) return profileMemo.promise;
  const cacheKey = `lockedin_profile:${uid}`;
  try {
    const raw = window.sessionStorage.getItem(cacheKey);
    if (raw) {
      const { at, profile } = JSON.parse(raw);
      if (Date.now() - at < 2 * 60 * 1000) return profile;
    }
  } catch { /* storage unavailable */ }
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
  try {
    window.localStorage.removeItem("lockedin_pending_group_invite");
  } catch { /* storage unavailable */ }
  clearSession();
  window.location.href = "/login";
}
