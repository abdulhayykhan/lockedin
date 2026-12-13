// A group invite link must survive the login and onboarding redirects, so
// the token is parked in localStorage until the student is verified and
// onboarded, then groups.js accepts it and clears it.
//
// The parked copy expires with the link itself (7 days, matching the
// server) and is cleared on sign-out, so a stale or someone else's invite
// is never accepted silently on a shared device.
const PENDING_INVITE_KEY = "lockedin_pending_group_invite";
const PENDING_INVITE_TTL_MS = 7 * 24 * 60 * 60 * 1000;

function readParked() {
  try {
    const raw = window.localStorage.getItem(PENDING_INVITE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (typeof parsed?.token !== "string" || !parsed.token) {
      // Legacy plain-token value from before expiry was recorded: treat it
      // as expired rather than trusting an undated token forever.
      window.localStorage.removeItem(PENDING_INVITE_KEY);
      return null;
    }
    if (Date.now() - Number(parsed.savedAt || 0) > PENDING_INVITE_TTL_MS) {
      window.localStorage.removeItem(PENDING_INVITE_KEY);
      return null;
    }
    return parsed.token;
  } catch {
    return null;
  }
}

export function capturePendingInviteFromUrl() {
  const token = new URLSearchParams(window.location.search).get("invite");
  if (token) {
    try {
      window.localStorage.setItem(
        PENDING_INVITE_KEY,
        JSON.stringify({ token, savedAt: Date.now() })
      );
    } catch {
      // Storage unavailable: the URL token still works for this visit.
    }
    return token;
  }
  return readParked();
}

export function pendingInviteToken() {
  return readParked();
}

export function clearPendingInvite() {
  try {
    window.localStorage.removeItem(PENDING_INVITE_KEY);
  } catch {
    // Nothing to clear.
  }
}

/** Where to send a signed-in student: the pending invite, else Home. */
export function pendingInvitePath() {
  const token = pendingInviteToken();
  return token ? `groups.html?invite=${encodeURIComponent(token)}` : null;
}
