// Shared, plain-language formatting for deadlines and plans.
import { escapeHtml } from "./ui.js";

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
  const s = status || "unconfirmed";
  return `<span class="status-pill status-${escapeHtml(s)}">${escapeHtml(STATUS_LABELS[s] || s)}</span>`;
}

/** Calendar date block plus title, course and status; `extra` is appended inside the text column. */
export function deadlineRow(d, extra = "") {
  const due = formatDue(d.dueAt);
  return `
    <li class="deadline-row">
      <span class="date-block" aria-hidden="true"><b>${escapeHtml(due.day)}</b>${escapeHtml(due.month)}</span>
      <span class="deadline-text">
        <strong>${escapeHtml(d.title)}</strong>
        <small>${escapeHtml([d.courseId, typeLabel(d.type), due.when].filter(Boolean).join(", "))}</small>
        ${d.status ? statusPill(d.status) : ""}
        ${extra}
      </span>
    </li>`;
}
