// Remaining AI budget hints on heavy AI actions, so limits are visible
// before they are hit instead of only at failure.
import { apiFetch } from "./api.js?v=20261219-12";

export async function renderAiBudget() {
  const targets = document.querySelectorAll("[data-ai-budget]");
  if (!targets.length) return;
  try {
    const res = await apiFetch("/api/limits/ai");
    const note = res.aiBudget?.note || "";
    targets.forEach((el) => {
      el.textContent = note;
      el.hidden = !note;
    });
  } catch {
    targets.forEach((el) => {
      el.hidden = true;
    });
  }
}
