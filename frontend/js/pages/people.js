import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindTopbarActions, escapeHtml, initTheme, showToast } from "../lib/ui.js";

initTheme();
bindTopbarActions();

const suggestionsEl = document.getElementById("suggestions-list");
const connectionsEl = document.getElementById("connections-list");
const searchForm = document.getElementById("search-form");
const searchInput = document.getElementById("peer-search");

let ctx = null;

async function loadPeople(query = "") {
  const qs = query ? `?q=${encodeURIComponent(query)}` : "";
  const [sugRes, connRes] = await Promise.all([
    apiFetch(`/api/people/suggestions${qs}`),
    apiFetch("/api/social/connections"),
  ]);

  const suggestions = sugRes.suggestions || [];
  suggestionsEl.innerHTML = suggestions.length
    ? suggestions
        .map(
          (s) => `
            <div class="card stack" style="background:var(--bg);">
              <div class="nav-actions" style="justify-content:space-between;">
                <strong>${escapeHtml(s.name)}</strong>
                <span class="badge">${escapeHtml(s.uniName || s.uniId)}</span>
              </div>
              <small style="color:var(--muted)">${escapeHtml(s.reason || "")}</small>
              <div class="pill-list">
                ${(s.skills || []).map((sk) => `<span class="pill">${escapeHtml(sk)}</span>`).join("")}
              </div>
              <button class="btn btn-primary" data-connect="${escapeHtml(s.uid)}" style="width:fit-content;">Connect</button>
            </div>
          `
        )
        .join("")
    : `<p class="status-text">No study buddy matches yet.</p>`;

  suggestionsEl.querySelectorAll("[data-connect]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiFetch("/api/social/connections/request", {
          method: "POST",
          body: JSON.stringify({ targetUid: btn.dataset.connect }),
        });
        showToast("Connection request sent!", "success");
        await loadPeople(searchInput.value.trim());
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  const conns = connRes.connections || [];
  connectionsEl.innerHTML = conns.length
    ? conns
        .map((c) => {
          const isIncoming = c.toUid === ctx.user.uid && c.status === "pending";
          const otherName = c.fromUid === ctx.user.uid ? c.toName : c.fromName;
          const otherUni = c.fromUid === ctx.user.uid ? c.toUni : c.fromUni;
          return `
            <div class="card" style="background:var(--bg);">
              <div class="nav-actions" style="justify-content:space-between;">
                <div>
                  <strong>${escapeHtml(otherName)}</strong><br />
                  <small style="color:var(--muted)">${escapeHtml(otherUni || "")}</small>
                </div>
                <span class="badge">${escapeHtml(c.status)}</span>
              </div>
              ${
                isIncoming
                  ? `<div style="margin-top:0.5rem;"><button class="btn btn-primary" data-accept="${escapeHtml(c.id)}">Accept</button></div>`
                  : ""
              }
            </div>
          `;
        })
        .join("")
    : `<p class="status-text">No connections yet.</p>`;

  connectionsEl.querySelectorAll("[data-accept]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await apiFetch(`/api/social/connections/${encodeURIComponent(btn.dataset.accept)}/accept`, {
        method: "POST",
      });
      showToast("Connection accepted!", "success");
      await loadPeople(searchInput.value.trim());
    });
  });
}

async function init() {
  ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;
  await loadPeople();
}

searchForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  await loadPeople(searchInput.value.trim());
});

init();
