// Homepage: theme switch, the hero's pointer tilt, and the service status check.
// Kept free of Firebase so the landing page loads fast.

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
    const { apiFetch } = await import("../lib/api.js");
    const data = await apiFetch("/api/health", { auth: false });
    healthStatus.textContent = `All systems running (${data.service}).`;
  } catch (err) {
    healthStatus.textContent = `The service is not responding right now: ${err.message}`;
  }
});
