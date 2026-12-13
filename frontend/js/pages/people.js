import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindSafetyActions, safetyButtons } from "../lib/safety.js";
import { bindTopbarActions, escapeHtml, initTheme, reportAsyncError, showToast } from "../lib/ui.js";

initTheme();
bindTopbarActions();

const suggestionsEl = document.getElementById("suggestions-list");
const connectionsEl = document.getElementById("connections-list");
const threadsEl = document.getElementById("threads-list");
const dmPanel = document.getElementById("dm-panel");
const searchForm = document.getElementById("search-form");
const searchInput = document.getElementById("peer-search");
let ctx = null;
let activeOtherUid = null;

async function loadPeople(query = "") {
  const qs = query ? `?q=${encodeURIComponent(query)}` : "";
  const [sugResult, connResult] = await Promise.allSettled([
    apiFetch(`/api/people/suggestions${qs}`),
    apiFetch("/api/social/connections"),
  ]);
  const sugRes = sugResult.status === "fulfilled" ? sugResult.value : { suggestions: [] };
  const connRes = connResult.status === "fulfilled" ? connResult.value : { connections: [] };
  if (sugResult.status === "rejected") {
    suggestionsEl.innerHTML = `<p class="status-text status-error">Could not load study buddy suggestions: ${escapeHtml(sugResult.reason?.message || "request failed")}.</p>`;
  }
  if (connResult.status === "rejected") {
    connectionsEl.innerHTML = `<p class="status-text status-error">Could not load connections: ${escapeHtml(connResult.reason?.message || "request failed")}.</p>`;
  }
  const suggestions = sugRes.suggestions || [];
  if (sugResult.status === "fulfilled") suggestionsEl.innerHTML = suggestions.length
    ? suggestions.map((s) => `
            <div class="card stack" style="background:var(--bg);">
              <div class="nav-actions" style="justify-content:space-between;">
                <strong>${escapeHtml(s.name)}</strong>
                <span class="badge">${escapeHtml(s.uniName || s.uniId)}</span>
              </div>
              <small style="color:var(--muted)">${escapeHtml(s.reason || "")}</small>
              ${s.semesterHighlights ? `<small>Semester ${escapeHtml(s.semesterHighlights.semester)}: ${escapeHtml(s.semesterHighlights.materialContributed ?? 0)} shared item(s), ${escapeHtml(s.semesterHighlights.upvotesEarned ?? 0)} upvote(s)</small>` : ""}
              <div class="pill-list">
                ${(s.skills || []).map((sk) => `<span class="pill">${escapeHtml(sk)}</span>`).join("")}
              </div>
              <div class="nav-actions">
                <button class="btn btn-primary" data-connect="${escapeHtml(s.uid)}">Connect</button>
                ${safetyButtons({ targetType: "profile", targetId: s.uid, authorUid: s.uid, currentUid: ctx.user.uid })}
              </div>
            </div>`).join("")
    : `<p class="status-text">No study buddy matches yet.</p>`;
  suggestionsEl.querySelectorAll("[data-connect]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiFetch("/api/social/connections/request", {
          method: "POST", body: JSON.stringify({ targetUid: btn.dataset.connect }),
        });
        showToast("Request sent", "success");
        await loadPeople(searchInput.value.trim());
      } catch (err) { showToast(err.message, "error"); }
    });
  });
  bindSafetyActions(suggestionsEl, () => loadPeople(searchInput.value.trim()));

  const conns = connRes.connections || [];
  if (connResult.status === "fulfilled") connectionsEl.innerHTML = conns.length
    ? conns.map((c) => {
          const otherUid = c.fromUid === ctx.user.uid ? c.toUid : c.fromUid;
          const otherName = c.fromUid === ctx.user.uid ? c.toName : c.fromName;
          const otherUni = c.fromUid === ctx.user.uid ? c.toUni : c.fromUni;
          const isIncoming = c.toUid === ctx.user.uid && c.status === "pending";
          const isOutgoing = c.fromUid === ctx.user.uid && c.status === "pending";
          return `
            <div class="card" style="background:var(--bg);">
              <div class="nav-actions" style="justify-content:space-between;">
                <div>
                  <strong>${escapeHtml(otherName)}</strong><br />
                  <small style="color:var(--muted)">${escapeHtml(otherUni || "")}</small>
                </div>
                <span class="badge">${escapeHtml(c.status)}</span>
              </div>
              <div class="nav-actions" style="margin-top:0.5rem;">
                ${isIncoming ? `<button class="btn btn-primary" data-accept="${escapeHtml(c.id)}">Accept</button>
                                <button class="btn btn-ghost" data-decline="${escapeHtml(c.id)}">Decline</button>` : ""}
                ${isOutgoing ? `<button class="btn btn-ghost" data-withdraw="${escapeHtml(c.id)}">Withdraw</button>` : ""}
                ${c.status === "accepted" ? `<button class="btn btn-secondary" data-message="${escapeHtml(otherUid)}">Message</button>
                                <a class="btn btn-ghost" href="groups.html">Invite to a group</a>
                                <a class="btn btn-ghost" href="rooms.html">Meet in a room</a>
                                <button class="btn btn-ghost" data-remove="${escapeHtml(c.id)}">Remove</button>` : ""}
                ${safetyButtons({ targetType: "profile", targetId: otherUid, authorUid: otherUid, currentUid: ctx.user.uid })}
              </div>
            </div>`;
        }).join("")
    : `<p class="status-text">No connections yet. Accepting a connection unlocks direct messages here.</p>`;

  const act = async (path) => {
    try {
      await apiFetch(path, { method: "POST" });
      await loadPeople(searchInput.value.trim());
      await loadThreads();
    } catch (err) { showToast(err.message, "error"); }
  };
  connectionsEl.querySelectorAll("[data-accept]").forEach((b) =>
    b.addEventListener("click", () => { act(`/api/social/connections/${encodeURIComponent(b.dataset.accept)}/accept`).catch(reportAsyncError); }));
  connectionsEl.querySelectorAll("[data-decline]").forEach((b) =>
    b.addEventListener("click", () => { act(`/api/social/connections/${encodeURIComponent(b.dataset.decline)}/decline`).catch(reportAsyncError); }));
  connectionsEl.querySelectorAll("[data-withdraw]").forEach((b) =>
    b.addEventListener("click", () => { act(`/api/social/connections/${encodeURIComponent(b.dataset.withdraw)}/withdraw`).catch(reportAsyncError); }));
  connectionsEl.querySelectorAll("[data-remove]").forEach((b) =>
    b.addEventListener("click", () => {
      if (window.confirm("Remove this connection? Direct messages between you will stop.")) {
        act(`/api/social/connections/${encodeURIComponent(b.dataset.remove)}/remove`).catch(reportAsyncError);
      }
    }));
  connectionsEl.querySelectorAll("[data-message]").forEach((b) =>
    b.addEventListener("click", () => { openDm(b.dataset.message).catch(reportAsyncError); }));
  bindSafetyActions(connectionsEl, () => loadPeople(searchInput.value.trim()));
}

async function loadThreads() {
  if (!threadsEl) return;
  const res = await apiFetch("/api/messages/threads");
  const threads = res.threads || [];
  threadsEl.innerHTML = threads.length
    ? threads.map((t) => `
        <div class="card nav-actions" style="background:var(--bg);justify-content:space-between;">
          <span><strong>${escapeHtml(t.otherName)}</strong> <small style="color:var(--muted)">${escapeHtml(t.otherUniName || "")}</small></span>
          <button class="btn btn-secondary" data-thread="${escapeHtml(t.otherUid)}">Open${t.unread ? ` (${escapeHtml(t.unread)} unread)` : ""}</button>
        </div>`).join("")
    : `<p class="status-text">No message threads yet. Connect with a study buddy first.</p>`;
  threadsEl.querySelectorAll("[data-thread]").forEach((b) =>
    b.addEventListener("click", () => { openDm(b.dataset.thread).catch(reportAsyncError); }));
}

async function openDm(otherUid) {
  activeOtherUid = otherUid;
  const res = await apiFetch(`/api/messages/${encodeURIComponent(otherUid)}`);
  try {
    await apiFetch(`/api/messages/${encodeURIComponent(otherUid)}/read`, { method: "POST" });
    await loadThreads();
  } catch (err) {
    showToast(`Messages opened, but marking them read failed: ${err.message}`, "error");
  }
  const messages = res.messages || [];
  dmPanel.innerHTML = `
    <strong>Messages with ${escapeHtml(res.otherName)}</strong>
    <div class="stack" style="max-height:320px;overflow:auto;">
      ${messages.length ? messages.map((m) => `
        <div class="card" style="padding:0.65rem;background:var(--bg);">
          <small><strong>${escapeHtml(m.authorName)}</strong></small>
          <div>${escapeHtml(m.text)}</div>
          ${m.uid !== ctx.user.uid ? safetyButtons({ targetType: "direct_message", targetId: m.id, parentId: res.threadId, authorUid: m.uid, currentUid: ctx.user.uid }) : ""}
        </div>`).join("") : `<p class="status-text">Say hello. Messages are safety-checked before sending.</p>`}
    </div>
    <form id="dm-form" class="nav-actions">
      <input id="dm-input" class="input" type="text" placeholder="Type a message..." style="flex:1" required maxlength="2000" />
      <button class="btn btn-primary" type="submit">Send</button>
    </form>`;
  document.getElementById("dm-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = document.getElementById("dm-input");
    try {
      await apiFetch(`/api/messages/${encodeURIComponent(otherUid)}`, {
        method: "POST", body: JSON.stringify({ text: input.value.trim() }),
      });
      await openDm(otherUid);
      await loadThreads();
    } catch (err) { showToast(err.message, "error"); }
  });
  bindSafetyActions(dmPanel, async () => {
    dmPanel.innerHTML = "";
    await loadPeople(searchInput.value.trim());
    await loadThreads();
  });
}

searchForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await loadPeople(searchInput.value.trim());
  } catch (err) { showToast(err.message, "error"); }
});

async function init() {
  ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;
  const results = await Promise.allSettled([loadPeople(), loadThreads()]);
  for (const result of results) {
    if (result.status === "rejected") reportAsyncError(result.reason);
  }
}

init().catch(reportAsyncError);
