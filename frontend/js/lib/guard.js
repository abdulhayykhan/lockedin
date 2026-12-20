import { getUserProfile, waitForAuthState } from "./auth.js?v=20261220-2";
import { clearSession } from "./session.js?v=20261220-2";
import { createEl, createNavIcon, FINALS_PREP_ICON_PATHS } from "./ui.js?v=20261220-2";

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
    window.location.replace("/login");
    return null;
  }

  let profile;
  try {
    profile = await getUserProfile(user.uid);
  } catch (err) {
    if (err?.status === 401) {
      clearSession();
      window.location.replace("/login");
      return null;
    }
    showGuardFailure(err);
    return null;
  }
  if (profile?.waitlisted) {
    window.location.replace("/waitlist");
    return null;
  }
  if (requireOnboarding && (!profile || !profile.onboarded)) {
    window.location.replace("/onboarding");
    return null;
  }

  if (profile?.finalsPrepEligible) {
    const startGroup = document.querySelector(".app-sidebar .nav-group");
    if (startGroup && !startGroup.querySelector("[data-finals-link]")) {
      const link = createEl("a", {
        className: "side-link",
        attrs: { href: "/finals" },
        dataset: { finalsLink: "" },
      }, [createNavIcon(FINALS_PREP_ICON_PATHS), createEl("span", { text: "Finals Prep" })]);
      if (window.location.pathname.startsWith("/finals")) link.setAttribute("aria-current", "page");
      startGroup.append(link);
    }
    const sheetGrid = document.querySelector("#more-sheet .sheet-grid");
    if (sheetGrid && !sheetGrid.querySelector("[data-finals-link]")) {
      sheetGrid.append(createEl("a", {
        className: "sheet-link",
        attrs: { href: "/finals" },
        dataset: { finalsLink: "" },
      }, [createNavIcon(FINALS_PREP_ICON_PATHS), createEl("span", { text: "Finals Prep" })]));
    }
  }

  if (profile?.isAdmin) {
    const sheetNav = document.querySelector("#more-sheet nav");
    if (sheetNav && !sheetNav.querySelector("[data-admin-link]")) {
      const label = createEl("p", { className: "sheet-group-label", text: "Admin" });
      const grid = createEl("div", { className: "sheet-grid" }, [
        createEl("a", {
          className: "sheet-link",
          text: "Admin",
          attrs: { href: "/admin" },
          dataset: { adminLink: "" },
        }),
      ]);
      sheetNav.append(label, grid);
    }
  }
  return { user, profile };
}

function showGuardFailure(err) {
  const main = document.getElementById("main") || document.body;
  const section = createEl("section", { className: "card stack", attrs: { role: "alert" } }, [
    createEl("h1", { text: "We could not check your sign-in" }),
    createEl("p", { className: "status-text", text: err?.message || "The check failed." }),
    createEl("p", {
      className: "status-text",
      text: "You have not been signed out. Check your connection and try again.",
    }),
    createEl("div", { className: "nav-actions" }, [
      createEl("button", {
        className: "btn btn-primary",
        text: "Try again",
        attrs: { type: "button" },
        dataset: { guardRetry: "" },
      }),
      createEl("a", { className: "btn btn-secondary", text: "Go to sign in", attrs: { href: "/login" } }),
    ]),
  ]);
  section.querySelector("[data-guard-retry]")?.addEventListener("click", () => {
    window.location.reload();
  });
  main.prepend(section);
}
