// Homepage: theme switch, the hero's pointer tilt, the service status check,
// and auth-aware calls to action. Firebase loads lazily in the background so
// the landing page still paints fast, but a signed-in student sees a way
// back into the app instead of a Sign in button.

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
    const { apiFetch } = await import("../lib/api.js?v=20261219-10");
    const data = await apiFetch("/api/health", { auth: false });
    healthStatus.textContent = `All systems running (${data.service}).`;
  } catch (err) {
    healthStatus.textContent = `The service is not responding right now: ${err.message}`;
  }
});

// Auth-aware CTAs: signed-out students get Sign in, onboarded students get
// their dashboard, and signed-in students who still owe onboarding go there.
// The listener stays attached so signing out in another tab updates this page.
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
  Promise.all([
    import("https://www.gstatic.com/firebasejs/11.0.2/firebase-auth.js"),
    import("../lib/firebase.js?v=20261219-10"),
    import("../lib/auth.js?v=20261219-10"),
  ])
    .then(([{ onAuthStateChanged }, { auth }, { getUserProfile }]) => {
      onAuthStateChanged(auth, (user) => {
        window.clearTimeout(fallback);
        applyAuthState(user, getUserProfile).catch(showSignedOutCtas);
      });
    })
    .catch(() => {
      window.clearTimeout(fallback);
      showSignedOutCtas();
    });
}
