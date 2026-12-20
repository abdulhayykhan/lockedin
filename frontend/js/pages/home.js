// Homepage: theme switch, hero tilt, service status, auth-aware CTAs.

const THEME_KEY = "lockedin_theme";

function currentTheme() {
  const set = document.documentElement.dataset.theme;
  if (set === "dark" || set === "light") return set;
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

document.querySelectorAll("[data-theme-toggle]").forEach((btn) =>
  btn.addEventListener("click", () => {
    const next = currentTheme() === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    window.localStorage.setItem(THEME_KEY, next);
  })
);

// Tilt the semester stack toward the pointer (mouse and pen only; never with reduced motion).
const rig = document.getElementById("rig");
const hero = document.querySelector(".hero");
const canTilt =
  rig &&
  hero &&
  window.matchMedia("(hover: hover) and (pointer: fine)").matches &&
  !window.matchMedia("(prefers-reduced-motion: reduce)").matches;

if (canTilt) {
  let frame = 0;
  hero.addEventListener("pointermove", (e) => {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      const r = hero.getBoundingClientRect();
      const x = (e.clientX - r.left) / r.width - 0.5;
      const y = (e.clientY - r.top) / r.height - 0.5;
      rig.style.setProperty("--ry", `${-24 + x * 16}deg`);
      rig.style.setProperty("--rx", `${16 - y * 12}deg`);
    });
  });
  hero.addEventListener("pointerleave", () => {
    rig.style.removeProperty("--ry");
    rig.style.removeProperty("--rx");
  });
}

const healthBtn = document.getElementById("check-health-btn");
const healthStatus = document.getElementById("health-status");
healthBtn?.addEventListener("click", async () => {
  healthStatus.textContent = "Checking…";
  try {
    const { apiFetch } = await import("../lib/api.js?v=20261220-3");
    const data = await apiFetch("/api/health", { auth: false });
    healthStatus.textContent = `All systems running (${data.service}).`;
  } catch (err) {
    healthStatus.textContent = `The service is not responding right now: ${err.message}`;
  }
});

// Auth-aware CTAs from the stored backend session; storage events keep
// this page in sync when another tab signs out.
const authCtas = document.querySelectorAll("[data-auth-cta]");
const authNote = document.querySelector("[data-auth-note]");
const SIGN_IN_NOTE = "Free for students. Sign in with a verified email from your university.";

function setAuthCtas({ href, navLabel, heroLabel, note }) {
  authCtas.forEach((cta) => {
    cta.href = href;
    cta.textContent = cta.dataset.authCta === "nav" ? navLabel : heroLabel;
    cta.removeAttribute("aria-busy");
  });
  if (authNote) authNote.textContent = note;
}

function showSignedOutCtas() {
  setAuthCtas({
    href: "/login",
    navLabel: "Sign in",
    heroLabel: "Sign in with university email",
    note: SIGN_IN_NOTE,
  });
}

async function applyAuthState(user, getUserProfile) {
  if (!user) {
    showSignedOutCtas();
    return;
  }
  let profile = null;
  let profileLoaded = false;
  try {
    profile = await getUserProfile(user.uid);
    profileLoaded = true;
  } catch {
    // Profile check failed, not a sign-out: send them to the dashboard and
    // let its guard show the retry state instead of a misleading Sign in.
  }
  if (profileLoaded && profile?.waitlisted) {
    setAuthCtas({
      href: "/waitlist",
      navLabel: "Waitlist",
      heroLabel: "View your waitlist status",
      note: "You are on the waitlist. We will email you when lockedin opens at your university.",
    });
    return;
  }
  if (profileLoaded && !profile?.onboarded) {
    setAuthCtas({
      href: "/onboarding",
      navLabel: "Finish setup",
      heroLabel: "Finish setting up your profile",
      note: "You are signed in. One short setup step left before your dashboard.",
    });
    return;
  }
  const fullName = (profile?.name || "").trim();
  setAuthCtas({
    href: "/dashboard",
    navLabel: "Open app",
    heroLabel: "Open your dashboard",
    note: fullName
      ? `Welcome back, ${fullName}. Your semester is waiting.`
      : "Welcome back. Your semester is waiting.",
  });
}

if (authCtas.length) {
  authCtas.forEach((cta) => cta.setAttribute("aria-busy", "true"));
  // If auth never resolves, fall back to the signed-out CTAs already in the
  // HTML rather than leaving them dimmed forever.
  const fallback = window.setTimeout(showSignedOutCtas, 8000);
  import("../lib/auth.js?v=20261220-3")
    .then(async ({ getUserProfile, waitForAuthState }) => {
      const render = async () => {
        window.clearTimeout(fallback);
        applyAuthState(await waitForAuthState(), getUserProfile).catch(showSignedOutCtas);
      };
      window.addEventListener("storage", (event) => {
        if (event.key === "lockedin_auth_token") render().catch(showSignedOutCtas);
      });
      await render();
    })
    .catch(() => {
      window.clearTimeout(fallback);
      showSignedOutCtas();
    });
}
