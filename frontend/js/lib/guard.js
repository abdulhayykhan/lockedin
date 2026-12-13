import { getUserProfile, waitForAuthState } from "./auth.js";
import { escapeHtml } from "./ui.js";

/**
 * Guard a page: redirect signed-out users to login.html and
 * non-onboarded users to onboarding.html.
 *
 * A failed auth/profile check is NOT treated as signed out: the page shows
 * a retry state instead of bouncing a signed-in student to login or
 * leaving a silent blank screen.
 * @param {{ requireOnboarding?: boolean }} [options]
 */
export async function requireAuth({ requireOnboarding = true } = {}) {
  let user;
  try {
    user = await waitForAuthState();
  } catch (err) {
    showGuardFailure(err);
    return null;
  }
  if (!user) {
    window.location.replace("login.html");
    return null;
  }

  let profile;
  try {
    profile = await getUserProfile(user.uid);
  } catch (err) {
    showGuardFailure(err);
    return null;
  }
  if (requireOnboarding && (!profile || !profile.onboarded)) {
    window.location.replace("onboarding.html");
    return null;
  }

  return { user, profile };
}

function showGuardFailure(err) {
  const main = document.getElementById("main") || document.body;
  const section = document.createElement("section");
  section.className = "card stack";
  section.setAttribute("role", "alert");
  section.innerHTML = `
    <h1>We could not check your sign-in</h1>
    <p class="status-text">${escapeHtml(err?.message || "The check failed.")}</p>
    <p class="status-text">You have not been signed out. Check your connection and try again.</p>
    <div class="nav-actions">
      <button class="btn btn-primary" type="button" data-guard-retry>Try again</button>
      <a class="btn btn-secondary" href="login.html">Go to sign in</a>
    </div>`;
  section.querySelector("[data-guard-retry]")?.addEventListener("click", () => {
    window.location.reload();
  });
  main.prepend(section);
}
