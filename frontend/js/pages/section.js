import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindSafetyActions, safetyButtons } from "../lib/safety.js";
import { bindTopbarActions, escapeHtml, initTheme, showToast } from "../lib/ui.js";

initTheme();
bindTopbarActions();

const sectionSelect = document.getElementById("section-select");
const sectionMeta = document.getElementById("section-meta");
const crPanel = document.getElementById("cr-panel");
const sharedItemsEl = document.getElementById("shared-items");
const notesListEl = document.getElementById("notes-list");
const noteForm = document.getElementById("note-form");
let ctx = null;

function cohortOf(sectionId, courseId) {
  if (courseId && sectionId.endsWith("-" + courseId)) {
    return sectionId.slice(0, -courseId.length - 1);
  }
  return sectionId;
}

async function loadCrPanel(section) {
  if (!crPanel) return;
  try {
    const res = await apiFetch("/api/cr/status");
    const cohortId = cohortOf(section.id, section.courseId);
    const cohort = (res.cohorts || []).find((c) => c.cohortId === cohortId);
    if (!cohort) {
      crPanel.innerHTML = section.crName
        ? `<p class="status-text">Your CR is <strong>${escapeHtml(section.crName)}</strong>.</p>`
        : `<p class="status-text">This section has no CR yet.</p>`;
      return;
    }
    const claims = cohort.claims || [];
    crPanel.innerHTML = `
      <div class="card stack" style="background:var(--bg);">
        <strong>Class representative (CR)</strong>
        ${cohort.crUid
          ? `<p class="status-text">Your CR is <strong>${escapeHtml(cohort.crName || "a classmate")}</strong>${cohort.isCr ? " (you)" : ""}. The CR publishes confirmed deadlines and pins material.</p>`
          : `<p class="status-text">This section has no CR yet. ${escapeHtml(cohort.howItWorks)}</p>`}
        ${claims.map((claim) => `
          <div class="nav-actions" style="justify-content:space-between;">
            <span>${escapeHtml(claim.claimantName)} claimed CR (${claim.approvals} of ${claim.approvalsRequired} approvals)</span>
            ${claim.isMine
              ? `<button class="btn btn-ghost" data-cr-withdraw="${escapeHtml(claim.id)}">Withdraw claim</button>`
              : claim.approvedByMe
                ? `<span class="badge">You approved</span>`
                : `<button class="btn btn-primary" data-cr-approve="${escapeHtml(claim.id)}">Approve as CR</button>`}
          </div>`).join("")}
        <div class="nav-actions">
          ${cohort.canClaim ? `<button class="btn btn-secondary" data-cr-claim="${escapeHtml(cohort.cohortId)}">Claim CR role</button>` : ""}
          ${cohort.isCr ? `<button class="btn btn-ghost" data-cr-resign="${escapeHtml(cohort.cohortId)}">Resign as CR</button>` : ""}
        </div>
        ${cohort.isCr ? `<p class="status-text">To hand over, resign and let your successor claim, or ask an admin to transfer.</p>` : ""}
      </div>`;
    crPanel.querySelectorAll("[data-cr-claim]").forEach((b) =>
      b.addEventListener("click", async () => {
        try {
          await apiFetch("/api/cr/claims", {
            method: "POST", body: JSON.stringify({ cohortId: b.dataset.crClaim }),
          });
          showToast("Claim sent. Classmates can approve it here. You are not CR yet.", "success");
          await loadSection(sectionSelect.value);
        } catch (err) { showToast(err.message, "error"); }
      }));
    crPanel.querySelectorAll("[data-cr-approve]").forEach((b) =>
      b.addEventListener("click", async () => {
        try {
          const out = await apiFetch(`/api/cr/claims/${encodeURIComponent(b.dataset.crApprove)}/approve`, { method: "POST" });
          showToast(out.isCrNow ? "Approved. They are now CR." : "Approval recorded.", "success");
          await loadSection(sectionSelect.value);
        } catch (err) { showToast(err.message, "error"); }
      }));
    crPanel.querySelectorAll("[data-cr-withdraw]").forEach((b) =>
      b.addEventListener("click", async () => {
        await apiFetch(`/api/cr/claims/${encodeURIComponent(b.dataset.crWithdraw)}/withdraw`, { method: "POST" });
        await loadSection(sectionSelect.value);
      }));
    crPanel.querySelectorAll("[data-cr-resign]").forEach((b) =>
      b.addEventListener("click", async () => {
        if (!window.confirm("Resign as CR? Your section will have no CR until a claim is approved.")) return;
        await apiFetch("/api/cr/resign", {
          method: "POST", body: JSON.stringify({ cohortId: b.dataset.crResign }),
        });
        showToast("Resigned as CR", "success");
        await loadSection(sectionSelect.value);
      }));
  } catch (err) {
    crPanel.innerHTML = `<p class="status-text">CR status unavailable: ${escapeHtml(err.message)}</p>`;
  }
}

async function loadSection(sectionId) {
  if (!sectionId) return;
  const res = await apiFetch(`/api/sections/${encodeURIComponent(sectionId)}`);
  const sec = res.section;
  // CR authority is the recorded crUid (approved claim) or an admin role.
  // A profile label alone grants nothing.
  const role = ctx.profile.role;
  const isCr =
    ["university_admin", "platform_admin"].includes(role) ||
    (Boolean(sec.crUid) && sec.crUid === ctx.user.uid);
  const readOnly = Boolean(sec.readOnly);
  sectionMeta.textContent =
    `${sec.name || sec.id} - ${sec.courseCode || sec.courseId} ${sec.courseTitle || ""} - ${sec.memberCount ?? (sec.members || []).length} member(s)` +
    (sec.crName ? ` - CR: ${sec.crName}` : " - No CR yet") +
    (readOnly ? " - Archived semester, read-only" : "");
  await loadCrPanel(sec);

  const shared = res.sharedItems || [];
  sharedItemsEl.innerHTML = shared.length
    ? shared.map((item) => `
            <div class="card" style="background: var(--bg);">
              <div class="nav-actions" style="justify-content: space-between;">
                <strong>${escapeHtml(item.title)}</strong>
                <span class="badge">${escapeHtml(item.category || "material")}</span>
              </div>
              <div class="pill-list">
                ${item.pinned ? `<span class="pill">Pinned by CR</span>` : ""}
                <span class="pill">${item.visibility === "section" ? "Shared with section" : "Shared with university"}</span>
                ${item.contributorName ? `<span class="pill">Shared by ${escapeHtml(item.contributorName)}</span>` : ""}
                ${item.linkStatus === "reference_only" ? `<span class="pill">Reference-only link</span>` : ""}
                ${item.semester ? `<span class="pill">Semester ${escapeHtml(item.semester)}</span>` : ""}
              </div>
              <small style="color:var(--muted)">${escapeHtml(item.summary || item.linkSummary || "")}</small>
              <div class="nav-actions" style="margin-top:0.5rem;">
                ${
                  item.kind === "link" && item.url
                    ? `<a class="btn btn-secondary" href="${escapeHtml(/^https?:\/\//i.test(item.url) ? item.url : "#")}" target="_blank" rel="noopener noreferrer">Open link</a>`
                    : item.kind === "note"
                      ? `<button class="btn btn-secondary" data-open-note="${escapeHtml(item.id)}">Read note</button>`
                      : `<button class="btn btn-secondary" data-open-item="${escapeHtml(item.id)}">Open</button>
                         <button class="btn btn-ghost" data-download-item="${escapeHtml(item.id)}">Download</button>`
                }
              </div>
              <div data-note-body="${escapeHtml(item.id)}" hidden>
                <p style="margin:0.4rem 0; white-space:pre-wrap;">${escapeHtml(item.text || item.summary || "")}</p>
              </div>
              <div class="nav-actions" style="margin-top:0.5rem;">${safetyButtons({ targetType: "vault_item", targetId: item.id, authorUid: item.uid, currentUid: ctx.user.uid })}</div>
              ${
                isCr && !readOnly
                  ? `<div style="margin-top:0.5rem;"><button class="btn btn-ghost" data-pin-id="${escapeHtml(item.id)}" data-pinned="${item.pinned ? "false" : "true"}">${item.pinned ? "Unpin" : "Pin"}</button></div>`
                  : ""
              }
            </div>
          `
        )
        .join("")
    : `<p class="status-text">No shared material yet. <a href="vault.html">Add a file to your Vault</a> and share it with your section, or check back after a classmate shares.</p>`;


  async function signedUrl(itemId, download) {
    const res = await apiFetch(
      `/api/vault/items/${encodeURIComponent(itemId)}/download-url${download ? "?download=true" : ""}`
    );
    return res.url;
  }
  sharedItemsEl.querySelectorAll("[data-open-item]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      // Open the tab first so popup blockers allow it, then point it at
      // the short-lived signed URL the permission check issued.
      const tab = window.open("", "_blank");
      try {
        const url = await signedUrl(btn.dataset.openItem, false);
        if (tab) tab.location = url;
        else window.location.href = url;
      } catch (err) {
        tab?.close();
        showToast(`Could not open this item: ${err.message}`, "error");
      }
    });
  });
  sharedItemsEl.querySelectorAll("[data-download-item]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const url = await signedUrl(btn.dataset.downloadItem, true);
        const link = document.createElement("a");
        link.href = url;
        link.rel = "noopener noreferrer";
        document.body.appendChild(link);
        link.click();
        link.remove();
      } catch (err) {
        showToast(`Download unavailable: ${err.message}`, "error");
      }
    });
  });
  sharedItemsEl.querySelectorAll("[data-open-note]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const body = sharedItemsEl.querySelector(
        `[data-note-body="${CSS.escape(btn.dataset.openNote)}"]`
      );
      if (body) {
        body.hidden = !body.hidden;
        btn.textContent = body.hidden ? "Read note" : "Hide note";
      }
    });
  });
  sharedItemsEl.querySelectorAll("[data-pin-id]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiFetch(`/api/sections/${encodeURIComponent(sectionId)}/items/${encodeURIComponent(btn.dataset.pinId)}/pin`, {
          method: "POST", body: JSON.stringify({ pinned: btn.dataset.pinned === "true" }),
        });
        await loadSection(sectionId);
      } catch (err) { showToast(err.message, "error"); }
    });
  });
  bindSafetyActions(sharedItemsEl, () => loadSection(sectionId));

  const notes = res.notes || [];
  notesListEl.innerHTML = notes.length
    ? notes.map((n) => `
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
                <span class="nav-actions">
                  <button class="btn btn-secondary" data-upvote-id="${escapeHtml(n.id)}" ${readOnly ? "disabled" : ""}>
                    Upvote (${(n.upvotes || []).length})
                  </button>
                  ${safetyButtons({ targetType: "section_note", targetId: n.id, authorUid: n.uid, currentUid: ctx.user.uid })}
                </span>
              </div>
            </div>`).join("")
    : `<p class="status-text">No shared notes yet. Share the first note above so your section can study from it.</p>`;
  notesListEl.querySelectorAll("[data-upvote-id]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiFetch(`/api/sections/${encodeURIComponent(sectionId)}/notes/${encodeURIComponent(btn.dataset.upvoteId)}/upvote`, { method: "POST" });
        await loadSection(sectionId);
      } catch (err) { showToast(err.message, "error"); }
    });
  });
  bindSafetyActions(notesListEl, () => loadSection(sectionId));
  const shareBtn = document.getElementById("share-note-btn");
  if (shareBtn) shareBtn.disabled = readOnly;
}

async function init() {
  ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;
  const res = await apiFetch("/api/sections");
  const sections = res.sections || [];
  sectionSelect.innerHTML = sections
    .map(
      (s) =>
        `<option value="${escapeHtml(s.id)}">${escapeHtml(s.name || s.id)} - ${escapeHtml(s.courseCode || s.courseId || "")} ${escapeHtml(s.courseTitle || "")} (${s.memberCount ?? (s.members || []).length} members)</option>`
    )
    .join("");
  if (sections.length) await loadSection(sections[0].id);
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
  } catch (err) { showToast(err.message, "error"); }
});

init();
