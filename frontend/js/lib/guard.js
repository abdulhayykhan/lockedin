import { getUserProfile, waitForAuthState } from "./auth.js";

/**
 * Guard a page: redirect signed-out users to login.html and
 * non-onboarded users to onboarding.html.
 * @param {{ requireOnboarding?: boolean }} [options]
 */
export async function requireAuth({ requireOnboarding = true } = {}) {
  const user = await waitForAuthState();
  if (!user) {
    window.location.replace("login.html");
    return null;
  }

  const profile = await getUserProfile(user.uid);
  if (requireOnboarding && (!profile || !profile.onboarded)) {
    window.location.replace("onboarding.html");
    return null;
  }

  return { user, profile };
}
