// Shared, plain-language formatting for deadlines and plans.
import { createEl, escapeHtml } from "./ui.js";

export const STATUS_LABELS = {
  confirmed: "Confirmed",
  unconfirmed: "Not confirmed yet",
  conflict: "Dates disagree",
};

const TYPE_LABELS = {
  quiz: "Quiz",
  assignment: "Assignment",
  presentation: "Presentation",
  lab: "Lab",
  midterm: "Midterm",
  final: "Final exam",
  other: "Deadline",
};

export function typeLabel(type) {
  return TYPE_LABELS[type] || "Deadline";
}

/** "Thursday 11 Dec, 10:00 am" from an ISO date or datetime; the raw text if it can't be read. */
export function formatDue(dueAt) {
  const value = String(dueAt || "");
  const due = new Date(value.length === 10 ? `${value}T00:00:00` : value);
  if (Number.isNaN(due.getTime())) return { day: "?", month: "", when: value };
  const date = due.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "short" });
  const time = value.length > 10 ? `, ${due.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}` : "";
  return {
    day: due.toLocaleDateString(undefined, { day: "numeric" }),
    month: due.toLocaleDateString(undefined, { month: "short" }),
    when: `${date}${time}`,
  };
}

export function statusPill(status) {
  const s = Object.hasOwn(STATUS_LABELS, status) ? status : "unconfirmed";
  return `<span class="status-pill status-${escapeHtml(s)}">${escapeHtml(STATUS_LABELS[s])}</span>`;
}

const SOURCE_LABELS = {
  cr: "From CR",
  student: "From a classmate",
  outline: "From course outline",
  agent: "Found by lockedin",
};

/** Trust labels for a deadline: who it is for, where it came from, CR state. */
export function deadlineTrustLabels(d) {
  const labels = [];
  if (d.audienceType === "whole_section") labels.push("Whole section");
  else if (d.audienceType === "course_section" || d.sectionId) labels.push("One course section");
  if (SOURCE_LABELS[d.source]) labels.push(SOURCE_LABELS[d.source]);
  if (d.confirmedByCr) labels.push("CR confirmed");
  return labels;
}

/** Calendar date block plus title, course and status; `extra` is trusted markup built by the caller with escapeHtml on every server value. */
export function deadlineRow(d, extra = "") {
  const due = formatDue(d.dueAt);
  return `
    <li class="deadline-row">
      <span class="date-block" aria-hidden="true"><b>${escapeHtml(due.day)}</b>${escapeHtml(due.month)}</span>
      <span class="deadline-text">
        <strong>${escapeHtml(d.title)}</strong>
        <small>${escapeHtml([d.courseId, typeLabel(d.type), due.when].filter(Boolean).join(", "))}</small>
        ${d.status ? statusPill(d.status) : ""}
        ${deadlineTrustLabels(d).length ? `<span class="pill-list">${deadlineTrustLabels(d).map((label) => `<span class="pill">${escapeHtml(label)}</span>`).join("")}</span>` : ""}
        ${extra}
      </span>
    </li>`;
}

/**
 * Same deadline row as deadlineRow, built as DOM nodes so server values are
 * only ever text. `extraNodes` are elements built by the caller the same way.
 */
export function deadlineRowElement(d, extraNodes = []) {
  const due = formatDue(d.dueAt);
  const labels = deadlineTrustLabels(d);
  const status = d.status
    ? (Object.hasOwn(STATUS_LABELS, d.status) ? d.status : "unconfirmed")
    : null;
  return createEl("li", { className: "deadline-row" }, [
    createEl("span", { className: "date-block", attrs: { "aria-hidden": "true" } }, [
      createEl("b", { text: due.day }),
      due.month,
    ]),
    createEl("span", { className: "deadline-text" }, [
      createEl("strong", { text: d.title }),
      createEl("small", {
        text: [d.courseId, typeLabel(d.type), due.when].filter(Boolean).join(", "),
      }),
      status
        ? createEl("span", {
            className: `status-pill status-${status}`,
            text: STATUS_LABELS[status],
          })
        : null,
      labels.length
        ? createEl("span", { className: "pill-list" },
            labels.map((label) => createEl("span", { className: "pill", text: label })))
        : null,
      ...extraNodes,
    ]),
  ]);
}
