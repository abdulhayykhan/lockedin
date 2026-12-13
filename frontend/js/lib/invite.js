// A group invite link must survive the login and onboarding redirects, so
// the token is parked in localStorage until the student is verified and
// onboarded, then groups.js accepts it and clears it.
const PENDING_INVITE_KEY = "lockedin_pending_group_invite";

export function capturePendingInviteFromUrl() {
  const token = new URLSearchParams(window.location.search).get("invite");
  if (token) window.localStorage.setItem(PENDING_INVITE_KEY, token);
  return token || window.localStorage.getItem(PENDING_INVITE_KEY);
}

export function pendingInviteToken() {
  return window.localStorage.getItem(PENDING_INVITE_KEY);
}

export function clearPendingInvite() {
  window.localStorage.removeItem(PENDING_INVITE_KEY);
}

/** Where to send a signed-in student: the pending invite, else Home. */
export function pendingInvitePath() {
  const token = pendingInviteToken();
  return token ? `groups.html?invite=${encodeURIComponent(token)}` : null;
}
