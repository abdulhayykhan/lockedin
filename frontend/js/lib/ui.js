import { signOutUser } from "./auth.js?v=20261218-10";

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
    .forEach((btn) => btn.addEventListener("click", () => { signOutUser().catch(reportAsyncError); }));

  const sheet = document.getElementById("more-sheet");
  if (sheet && !sheet.querySelector('[href="/profile#feedback"]')) {
    const nav = sheet.querySelector("nav");
    if (nav) {
      const label = createEl("p", { className: "sheet-group-label", text: "Help" });
      const grid = createEl("div", { className: "sheet-grid" }, [
        createEl("a", { className: "sheet-link", attrs: { href: "/profile#feedback" } }, [
          createEl("span", { text: "Report / Feedback" }),
        ]),
      ]);
      nav.append(label, grid);
    }
  }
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

/**
 * Build an element without parsing markup. Server and user values only ever
 * reach the page as text nodes, attribute values, or dataset values through
 * this helper, never as HTML, so they cannot inject elements or handlers.
 * @param {string} tag
 * @param {{ className?: string, text?: unknown, attrs?: Record<string, unknown>,
 *   dataset?: Record<string, unknown>, style?: Record<string, string> }} [options]
 * @param {Array<Node|string|null|undefined|false>} [children]
 */
export function createEl(tag, options = {}, children = []) {
  const el = document.createElement(tag);
  if (options.className) el.className = options.className;
  if (options.text !== undefined && options.text !== null) {
    el.textContent = String(options.text);
  }
  for (const [name, value] of Object.entries(options.attrs || {})) {
    if (value !== undefined && value !== null && value !== false) {
      el.setAttribute(name, value === true ? "" : String(value));
    }
  }
  for (const [name, value] of Object.entries(options.dataset || {})) {
    if (value !== undefined && value !== null) el.dataset[name] = String(value);
  }
  for (const [name, value] of Object.entries(options.style || {})) {
    el.style[name] = value;
  }
  for (const child of children) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

/** An <option> whose value and label are set as data, never parsed as markup. */
export function createOption(value, label, selected = false) {
  const option = document.createElement("option");
  option.value = String(value ?? "");
  option.textContent = String(label ?? "");
  option.selected = Boolean(selected);
  return option;
}

/**
 * A href that is safe to put in markup: same-origin relative paths and
 * http(s) URLs only. Anything else (javascript:, data:, protocol-relative
 * //host, backslash tricks, control characters) becomes the fallback.
 * Server-provided deep links must go through this, never straight into href.
 */
export function safeHref(value, fallback = "#") {
  const raw = String(value ?? "").trim();
  if (!raw || /[\u0000-\u0020\\]/.test(raw)) return fallback;
  if (/^https?:\/\//i.test(raw)) {
    try {
      const url = new URL(raw);
      return url.protocol === "http:" || url.protocol === "https:" ? url.href : fallback;
    } catch {
      return fallback;
    }
  }
  if (/^[a-z][a-z0-9+.-]*:/i.test(raw) || raw.startsWith("//")) return fallback;
  return raw;
}

/** External link href: http(s) only, else the fallback. */
export function safeExternalHref(value, fallback = "#") {
  const raw = String(value ?? "").trim();
  if (!/^https?:\/\//i.test(raw) || /[\u0000-\u0020\\]/.test(raw)) return fallback;
  try {
    const url = new URL(raw);
    return url.protocol === "http:" || url.protocol === "https:" ? url.href : fallback;
  } catch {
    return fallback;
  }
}

/**
 * Catch handler for fire-and-forget promises: the failure is shown to the
 * student instead of vanishing or surfacing as an unhandled rejection.
 * Usage: someAsyncCall().catch(reportAsyncError);
 */
export function reportAsyncError(err) {
  showToast(err?.message || "Something went wrong. Try again.", "error");
}
