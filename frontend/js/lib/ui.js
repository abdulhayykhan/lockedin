import { signOutUser } from "./auth.js?v=20261219-14";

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

let toastDialogObserver = null;

/**
 * Modal dialogs render in the browser top layer, above every z-index on the
 * page, so a toast container on <body> always sits behind an open dialog.
 * Hosting the container inside the open modal dialog puts the toast in that
 * same top layer, above the dialog content and its backdrop.
 */
function topModalDialog() {
  try {
    const dialogs = document.querySelectorAll("dialog:modal");
    return dialogs[dialogs.length - 1] || null;
  } catch {
    const dialogs = document.querySelectorAll("dialog[open]");
    return dialogs[dialogs.length - 1] || null;
  }
}

function placeToastContainer(container) {
  const host = topModalDialog() || document.body;
  if (container.parentElement !== host) host.appendChild(container);
}

/** Follow dialogs opening and closing after a toast already exists. */
function watchToastDialogs() {
  if (toastDialogObserver || typeof MutationObserver !== "function") return;
  toastDialogObserver = new MutationObserver(() => {
    const container = document.getElementById("toast-container");
    if (container) placeToastContainer(container);
  });
  toastDialogObserver.observe(document.documentElement, {
    subtree: true,
    attributes: true,
    attributeFilter: ["open"],
  });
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
  }
  watchToastDialogs();
  placeToastContainer(container);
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

/** Outline navigation icon matching the shared app shell icon style. */
export function createNavIcon(paths) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "2");
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");
  svg.setAttribute("aria-hidden", "true");
  for (const d of paths) {
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", d);
    svg.append(path);
  }
  return svg;
}

export const FINALS_PREP_ICON_PATHS = [
  "M2 9l10-5 10 5-10 5Z",
  "M6 11.5V16c0 1.7 2.7 3 6 3s6-1.3 6-3v-4.5",
  "M22 9v5",
];

export const FEEDBACK_ICON_PATHS = [
  "M21 12a8 8 0 0 1-11.6 7.1L4 20.5l1.4-4.6A8 8 0 1 1 21 12Z",
  "M12 8v4",
  "M12 15.5h.01",
];

function addFeedbackNavLink() {
  const sidebar = document.querySelector(".app-sidebar");
  if (sidebar && !sidebar.querySelector("[data-feedback-link]")) {
    const link = createEl("a", {
      className: "side-link",
      attrs: { href: "/feedback" },
      dataset: { feedbackLink: "" },
    }, [createNavIcon(FEEDBACK_ICON_PATHS), createEl("span", { text: "Report / Feedback" })]);
    if (window.location.pathname.startsWith("/feedback")) {
      link.setAttribute("aria-current", "page");
    }
    const group = createEl("div", { className: "nav-group" }, [
      createEl("p", { className: "nav-group-label", text: "Help" }),
      link,
    ]);
    const foot = sidebar.querySelector(".sidebar-foot");
    if (foot) foot.before(group);
    else sidebar.append(group);
  }
}

const DRIVE_FOLDER_URL =
  "https://drive.google.com/drive/folders/1TsMhbKJCMl02MP4W8P5vHerMsGNgZ4dq?usp=drive_link";

function addDriveNavLink() {
  const attrs = {
    href: DRIVE_FOLDER_URL,
    target: "_blank",
    rel: "noopener noreferrer",
    "aria-label": "Drive (opens in a new tab)",
  };
  const startGroup = document.querySelector(".app-sidebar .nav-group");
  if (startGroup && !startGroup.querySelector("[data-drive-link]")) {
    const link = createEl("a", {
      className: "side-link",
      attrs,
      dataset: { driveLink: "" },
    }, [createNavIcon(["M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"]), createEl("span", { text: "Drive ↗" })]);
    const studyLink = startGroup.querySelector('[href="/study"]');
    if (studyLink) studyLink.after(link);
    else startGroup.append(link);
  }

  const sheetGrid = document.querySelector("#more-sheet .sheet-grid");
  if (sheetGrid && !sheetGrid.querySelector("[data-drive-link]")) {
    const link = createEl("a", {
      className: "sheet-link",
      attrs,
      dataset: { driveLink: "" },
    }, [createNavIcon(["M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"]), createEl("span", { text: "Drive ↗" })]);
    const studyLink = sheetGrid.querySelector('[href="/study"]');
    if (studyLink) studyLink.after(link);
    else sheetGrid.append(link);
  }
}

/** Wire the shared shell: theme switches, sign out, and the phone "More" sheet. */
export function bindTopbarActions() {
  addDriveNavLink();
  addFeedbackNavLink();
  document
    .querySelectorAll("#theme-toggle, [data-theme-toggle]")
    .forEach((btn) => btn.addEventListener("click", toggleTheme));
  document
    .querySelectorAll("#signout-btn, [data-signout]")
    .forEach((btn) => btn.addEventListener("click", () => { signOutUser().catch(reportAsyncError); }));

  const sheet = document.getElementById("more-sheet");
  if (sheet && !sheet.querySelector('[href="/feedback"]')) {
    const nav = sheet.querySelector("nav");
    if (nav) {
      const label = createEl("p", { className: "sheet-group-label", text: "Help" });
      const grid = createEl("div", { className: "sheet-grid" }, [
        createEl("a", { className: "sheet-link", attrs: { href: "/feedback" }, dataset: { feedbackLink: "" } }, [
          createNavIcon(FEEDBACK_ICON_PATHS),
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
