import { apiFetch } from "./api.js";
import { createEl, escapeHtml, showToast } from "./ui.js";

/**
 * Report and block controls for every shared surface.
 *
 * Buttons carry data attributes; `bindSafetyActions` wires them once per
 * rendered list. Reporting asks for a category, sends the report to the
 * moderation queue, and states the response expectation. Blocking takes
 * effect immediately.
 */

const CATEGORIES = [
  "harassment",
  "hate",
  "spam",
  "scam",
  "sexual",
  "violence",
  "personal_data",
  "academic_integrity",
  "other",
];

export function safetyButtons({ targetType, targetId, parentId = "", authorUid = "", currentUid = "" }) {
  if (!targetId || (authorUid && authorUid === currentUid)) return "";
  return `
    <span class="nav-actions">
      <button class="btn btn-ghost" type="button"
        data-report-type="${escapeHtml(targetType)}"
        data-report-id="${escapeHtml(targetId)}"
        data-report-parent="${escapeHtml(parentId)}">Report</button>
      ${
        authorUid
          ? `<button class="btn btn-ghost" type="button" data-block-uid="${escapeHtml(authorUid)}">Block</button>`
          : ""
      }
    </span>`;
}

/**
 * Same report and block controls as safetyButtons, built as DOM nodes so
 * ids only ever reach the page as dataset values, never as markup.
 * Returns null when there is nothing to report or block.
 */
export function safetyButtonsElement({ targetType, targetId, parentId = "", authorUid = "", currentUid = "" }) {
  if (!targetId || (authorUid && authorUid === currentUid)) return null;
  return createEl("span", { className: "nav-actions" }, [
    createEl("button", {
      className: "btn btn-ghost",
      text: "Report",
      attrs: { type: "button" },
      dataset: { reportType: targetType, reportId: targetId, reportParent: parentId },
    }),
    authorUid
      ? createEl("button", {
          className: "btn btn-ghost",
          text: "Block",
          attrs: { type: "button" },
          dataset: { blockUid: authorUid },
        })
      : null,
  ]);
}

export async function reportContent(targetType, targetId, parentId = "") {
  const category = window.prompt(
    `Why are you reporting this? Type one of: ${CATEGORIES.join(", ")}`,
    "other"
  );
  if (category === null) return false;
  const clean = CATEGORIES.includes(category.trim().toLowerCase())
    ? category.trim().toLowerCase()
    : "other";
  const details = window.prompt("Anything the moderator should know? (optional)", "") || "";
  const res = await apiFetch("/api/safety/reports", {
    method: "POST",
    body: JSON.stringify({ targetType, targetId, parentId: parentId || null, category: clean, details }),
  });
  showToast(res.responseExpectation || "Report sent for review.", "success");
  return true;
}

export async function blockStudent(targetUid) {
  if (!window.confirm("Block this student? They will no longer be able to message or connect with you, and you will stop seeing each other's posts and messages. You can unblock in Profile.")) {
    return false;
  }
  const res = await apiFetch("/api/safety/blocks", {
    method: "POST",
    body: JSON.stringify({ targetUid }),
  });
  showToast(res.effect || "Blocked.", "success");
  return true;
}

export function bindSafetyActions(container, onChange) {
  if (!container) return;
  container.querySelectorAll("[data-report-id]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await reportContent(btn.dataset.reportType, btn.dataset.reportId, btn.dataset.reportParent || "");
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
  container.querySelectorAll("[data-block-uid]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        if (await blockStudent(btn.dataset.blockUid)) await onChange?.();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
}
