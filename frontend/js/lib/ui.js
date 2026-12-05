import { signOutUser } from "./auth.js";

const THEME_KEY = "lockedin_theme";

export function initTheme() {
  const saved = window.localStorage.getItem(THEME_KEY);
  if (saved === "dark" || saved === "light") {
    document.documentElement.dataset.theme = saved;
  }
}

/** The theme on screen: an explicit choice, or the device setting. */
function currentTheme() {
  const set = document.documentElement.dataset.theme;
  if (set === "dark" || set === "light") return set;
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function toggleTheme() {
  const next = currentTheme() === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  window.localStorage.setItem(THEME_KEY, next);
}

/**
 * Show a toast. Pass `action` to add a button (e.g. Undo); the toast then stays
 * longer so keyboard and screen-reader users can reach it.
 * @param {string} message
 * @param {"info"|"success"|"error"} [type]
 * @param {{ action?: { label: string, onClick: () => void }, duration?: number }} [options]
 */
export function showToast(message, type = "info", options = {}) {
  let container = document.getElementById("toast-container");
  if (!container) {
    container = document.createElement("div");
    container.id = "toast-container";
    container.className = "toast-container";
    container.setAttribute("role", "status");
    container.setAttribute("aria-live", "polite");
    document.body.appendChild(container);
  }
  const el = document.createElement("div");
  el.className = `toast toast-${type}`;
  const text = document.createElement("span");
  text.textContent = message;
  el.appendChild(text);

  const { action, duration = action ? 10000 : 4500 } = options;
  if (action) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "toast-action";
    btn.textContent = action.label;
    btn.addEventListener("click", () => {
      el.remove();
      action.onClick();
    });
    el.appendChild(btn);
  }
  container.appendChild(el);
  window.setTimeout(() => el.remove(), duration);
  return el;
}

/** Wire the shared shell: theme switches, sign out, and the phone "More" sheet. */
export function bindTopbarActions() {
  document
    .querySelectorAll("#theme-toggle, [data-theme-toggle]")
    .forEach((btn) => btn.addEventListener("click", toggleTheme));
  document
    .querySelectorAll("#signout-btn, [data-signout]")
    .forEach((btn) => btn.addEventListener("click", signOutUser));

  const sheet = document.getElementById("more-sheet");
  const opener = document.querySelector("[data-more-open]");
  if (sheet && opener && typeof sheet.showModal === "function") {
    opener.addEventListener("click", () => {
      sheet.showModal();
      opener.setAttribute("aria-expanded", "true");
    });
    sheet.addEventListener("close", () => opener.setAttribute("aria-expanded", "false"));
    sheet.querySelector("[data-more-close]")?.addEventListener("click", () => sheet.close());
    // Tapping the dimmed backdrop closes the sheet.
    sheet.addEventListener("click", (e) => {
      if (e.target === sheet) sheet.close();
    });
  }
}

export function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}
