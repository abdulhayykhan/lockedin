import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindTopbarActions, escapeHtml, initTheme, showToast } from "../lib/ui.js";

initTheme();
bindTopbarActions();

const sectionSelect = document.getElementById("section-select");
const sectionMeta = document.getElementById("section-meta");
const sharedItemsEl = document.getElementById("shared-items");
const notesListEl = document.getElementById("notes-list");
const noteForm = document.getElementById("note-form");

let ctx = null;

async function loadSection(sectionId) {
  if (!sectionId) return;
  const res = await apiFetch(`/api/sections/${encodeURIComponent(sectionId)}`);
  const sec = res.section;
  // Mirrors section_sync.is_section_cr: only the approved crUid, or an
  // admin. A self-declared cr role grants nothing.
  const role = ctx.profile.role;
  const isCr =
    ["university_admin", "platform_admin"].includes(role) ||
    (Boolean(sec.crUid) && sec.crUid === ctx.user.uid);

  sectionMeta.textContent = `${sec.courseCode || sec.courseId} — ${sec.courseTitle || ""} • ${(sec.members || []).length} member(s)`;

  const shared = res.sharedItems || [];
  sharedItemsEl.innerHTML = shared.length
    ? shared
        .map(
          (item) => `
            <div class="card" style="background: var(--bg);">
              <div class="nav-actions" style="justify-content: space-between;">
                <strong>${escapeHtml(item.title)}</strong>
                <span class="badge">${escapeHtml(item.category || "material")}</span>
              </div>
              <div class="pill-list">
                ${item.pinned ? `<span class="pill">Pinned by CR</span>` : ""}
                <span class="pill">${item.visibility === "section" ? "Shared with section" : "Shared with university"}</span>
                ${item.contributorName ? `<span class="pill">Shared by ${escapeHtml(item.contributorName)}</span>` : ""}
              </div>
              <small style="color:var(--muted)">${escapeHtml(item.summary || "")}</small>
              ${
                isCr
                  ? `<div style="margin-top:0.5rem;"><button class="btn btn-ghost" data-pin-id="${escapeHtml(item.id)}" data-pinned="${item.pinned ? "false" : "true"}">${item.pinned ? "Unpin" : "Pin"}</button></div>`
                  : ""
              }
            </div>
          `
        )
        .join("")
    : `<p class="status-text">No shared material yet. <a href="vault.html">Add a file to your Vault</a> and share it with your section, or check back after a classmate shares.</p>`;

  sharedItemsEl.querySelectorAll("[data-pin-id]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiFetch(`/api/sections/${encodeURIComponent(sectionId)}/items/${encodeURIComponent(btn.dataset.pinId)}/pin`, {
          method: "POST",
          body: JSON.stringify({ pinned: btn.dataset.pinned === "true" }),
        });
        await loadSection(sectionId);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  const notes = res.notes || [];
  notesListEl.innerHTML = notes.length
    ? notes
        .map(
          (n) => `
            <div class="card" style="background: var(--bg);">
              <div class="nav-actions" style="justify-content: space-between;">
                <strong>${escapeHtml(n.title)}</strong>
                <span class="badge">${escapeHtml(n.topic)}</span>
              </div>
              <div class="pill-list">
                ${n.pinned ? `<span class="pill">Pinned by CR</span>` : ""}
                <span class="pill">Shared with section</span>
                ${n.contributorName || n.authorName ? `<span class="pill">Shared by ${escapeHtml(n.contributorName || n.authorName)}</span>` : ""}
              </div>
              <p style="margin:0.4rem 0;">${escapeHtml(n.content)}</p>
              <div class="nav-actions" style="justify-content: space-between;">
                <small style="color:var(--muted)">${escapeHtml(n.topic || "")}</small>
                <button class="btn btn-secondary" data-upvote-id="${escapeHtml(n.id)}">
                  Upvote (${(n.upvotes || []).length})
                </button>
              </div>
            </div>
          `
        )
        .join("")
    : `<p class="status-text">No shared notes yet. Share the first note above so your section can study from it.</p>`;

  notesListEl.querySelectorAll("[data-upvote-id]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiFetch(`/api/sections/${encodeURIComponent(sectionId)}/notes/${encodeURIComponent(btn.dataset.upvoteId)}/upvote`, {
          method: "POST",
        });
        await loadSection(sectionId);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
}

async function init() {
  ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;

  const res = await apiFetch("/api/sections");
  const sections = res.sections || [];
  sectionSelect.innerHTML = sections
    .map((s) => `<option value="${escapeHtml(s.id)}">${escapeHtml(s.id)} — ${escapeHtml(s.courseTitle || "")}</option>`)
    .join("");
  if (sections.length) {
    await loadSection(sections[0].id);
  }
}

sectionSelect?.addEventListener("change", () => loadSection(sectionSelect.value));

noteForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const sectionId = sectionSelect.value;
  if (!sectionId) return;
  try {
    await apiFetch(`/api/sections/${encodeURIComponent(sectionId)}/notes`, {
      method: "POST",
      body: JSON.stringify({
        title: document.getElementById("note-title").value.trim(),
        topic: document.getElementById("note-topic").value.trim(),
        content: document.getElementById("note-content").value.trim(),
      }),
    });
    noteForm.reset();
    showToast("Shared with your section", "success");
    await loadSection(sectionId);
  } catch (err) {
    showToast(err.message, "error");
  }
});

init();
