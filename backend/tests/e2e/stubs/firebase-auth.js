// Test stub for the Firebase Auth SDK (e2e harness only).
// The signed-in user comes from localStorage "e2e_uid" (default "alice"); the
// ID token is the uid, which the harness backend accepts as a bearer token.
const uid = window.localStorage.getItem("e2e_uid") || "alice";
const signedOut = window.localStorage.getItem("e2e_signed_out") === "1";

const user = signedOut
  ? null
  : { uid, email: `${uid}@nu.edu.pk`, getIdToken: async () => uid };

export function getAuth() {
  return { currentUser: user };
}

export function onAuthStateChanged(_auth, callback) {
  const timer = setTimeout(() => callback(user), 0);
  return () => clearTimeout(timer);
}

export function isSignInWithEmailLink() {
  return false;
}

export async function sendSignInLinkToEmail() {}

export async function signInWithEmailLink() {
  return { user };
}

export async function signInWithCustomToken() {
  return { user };
}

export async function signInWithEmailAndPassword() {
  return { user: user ? { ...user, emailVerified: true } : null };
}

export async function signOut() {
  window.localStorage.setItem("e2e_signed_out", "1");
}
