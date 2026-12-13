import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindSafetyActions, safetyButtons } from "../lib/safety.js";
import { bindTopbarActions, escapeHtml, initTheme, reportAsyncError, showToast } from "../lib/ui.js";

initTheme();
bindTopbarActions();

const roomForm = document.getElementById("room-form");
const roomsList = document.getElementById("rooms-list");
const roomChat = document.getElementById("room-chat");
let ctx = null;
let activeRoom = null;

async function loadRooms() {
  const res = await apiFetch("/api/social/rooms");
  const rooms = (res.rooms || []).filter((r) => !r.archived);
  roomsList.innerHTML = rooms.length
    ? rooms.map((r) => `
            <div class="card" style="background:var(--bg);">
              <div class="nav-actions" style="justify-content:space-between;">
                <strong>${escapeHtml(r.name)}</strong>
                <span class="badge">${escapeHtml(r.topic)}</span>
              </div>
              <small style="color:var(--muted)">${escapeHtml((r.members || []).length)} member(s)</small>
              ${r.agenda ? `<p class="status-text">Agenda: ${escapeHtml(r.agenda)}</p>` : ""}
              ${r.summary ? `<p class="status-text">Summary: ${escapeHtml(r.summary)}</p>` : ""}
              <div class="nav-actions" style="margin-top:0.5rem;">
                <button class="btn btn-secondary" data-join-room="${escapeHtml(r.id)}">Join &amp; Open Chat</button>
                ${(r.members || []).includes(ctx.user.uid) ? `<button class="btn btn-ghost" data-leave-room="${escapeHtml(r.id)}">Leave</button>` : ""}
                ${safetyButtons({ targetType: "room", targetId: r.id, authorUid: r.createdBy, currentUid: ctx.user.uid })}
              </div>
            </div>`).join("")
    : `<p class="status-text">No study rooms yet.</p>`;
  roomsList.querySelectorAll("[data-join-room]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiFetch(`/api/social/rooms/${encodeURIComponent(btn.dataset.joinRoom)}/join`, { method: "POST" });
        await openRoom(btn.dataset.joinRoom);
        await loadRooms();
      } catch (err) { showToast(err.message, "error"); }
    });
  });
  roomsList.querySelectorAll("[data-leave-room]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiFetch(`/api/social/rooms/${encodeURIComponent(btn.dataset.leaveRoom)}/leave`, { method: "POST" });
        showToast("Left the room", "success");
        roomChat.innerHTML = `<h2>Chat</h2><p class="status-text">Join a room to start chatting.</p>`;
        await loadRooms();
      } catch (err) { showToast(err.message, "error"); }
    });
  });
  bindSafetyActions(roomsList, loadRooms);
}

async function openRoom(roomId) {
  const res = await apiFetch(`/api/social/rooms/${encodeURIComponent(roomId)}/messages`);
  const msgs = res.messages || [];
  activeRoom = res.room || {};
  const isCreator = activeRoom.createdBy === ctx.user.uid;
  roomChat.innerHTML = `
    <div class="nav-actions" style="justify-content:space-between;">
      <strong>${escapeHtml(activeRoom.name || "Room Messages")}</strong>
      <span class="nav-actions">
        <button id="room-summary-btn" class="btn btn-ghost" type="button">Session summary</button>
        <button id="refresh-chat-btn" class="btn btn-ghost" type="button">Refresh</button>
      </span>
    </div>
    ${activeRoom.agenda ? `<p class="status-text">Agenda: ${escapeHtml(activeRoom.agenda)}</p>` : ""}
    ${activeRoom.summary ? `<p class="status-text">Summary: ${escapeHtml(activeRoom.summary)}</p>` : ""}
    <p class="status-text">${escapeHtml(res.refresh || "")}</p>
    <div id="room-summary-out" class="stack"></div>
    <div class="stack" style="max-height:360px;overflow:auto;">
      ${msgs.length ? msgs.map((m) => `
                  <div class="card" style="padding:0.65rem;background:var(--bg);">
                    <small><strong>${escapeHtml(m.authorName)}</strong> (${escapeHtml(m.uniName || "")})</small>
                    <div>${escapeHtml(m.text)}</div>
                    ${m.uid === ctx.user.uid
                      ? `<button class="btn btn-ghost" data-delete-msg="${escapeHtml(m.id)}">Delete</button>`
                      : safetyButtons({ targetType: "room_message", targetId: m.id, parentId: roomId, authorUid: m.uid, currentUid: ctx.user.uid })}
                  </div>`).join("")
        : `<p class="status-text">Say hello to start studying together!</p>`}
    </div>
    <form id="chat-send-form" class="nav-actions">
      <input id="chat-msg-input" class="input" type="text" placeholder="Type a message..." style="flex:1" required />
      <button class="btn btn-primary" type="submit">Send</button>
    </form>
    ${isCreator ? `<form id="agenda-form" class="stack">
             <label>Agenda <input id="agenda-input" class="input" type="text" maxlength="1000" value="${escapeHtml(activeRoom.agenda || "")}" /></label>
             <label>Summary after the session <textarea id="summary-input" class="textarea" rows="2" maxlength="2000">${escapeHtml(activeRoom.summary || "")}</textarea></label>
             <button class="btn btn-secondary" type="submit" style="width:fit-content;">Save agenda and summary</button>
           </form>` : ""}`;
  document.getElementById("refresh-chat-btn")?.addEventListener("click", () => { openRoom(roomId).catch(reportAsyncError); });
  document.getElementById("room-summary-btn")?.addEventListener("click", async () => {
    const out = document.getElementById("room-summary-out");
    try {
      const data = await apiFetch(`/api/social/rooms/${encodeURIComponent(roomId)}/summary`, { method: "POST" });
      const s = data.summary || {};
      out.innerHTML = `<div class="card stack" style="background:var(--bg);">
        <strong>Session summary</strong>
        <small>${escapeHtml(s.messageCount ?? 0)} message(s) from ${escapeHtml((s.participants || []).join(", ") || "nobody yet")}</small>
        ${s.agenda ? `<small>Agenda: ${escapeHtml(s.agenda)}</small>` : ""}
        ${s.creatorSummary ? `<small>${escapeHtml(s.creatorSummary)}</small>` : ""}
        ${(s.topTerms || []).length ? `<small>Top terms: ${escapeHtml(s.topTerms.join(", "))}</small>` : ""}
      </div>`;
    } catch (err) { showToast(err.message, "error"); }
  });
  document.getElementById("chat-send-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = document.getElementById("chat-msg-input");
    try {
      await apiFetch(`/api/social/rooms/${encodeURIComponent(roomId)}/messages`, {
        method: "POST", body: JSON.stringify({ text: input.value.trim() }),
      });
      await openRoom(roomId);
    } catch (err) { showToast(err.message, "error"); }
  });
  document.getElementById("agenda-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch(`/api/social/rooms/${encodeURIComponent(roomId)}/agenda`, {
        method: "PATCH",
        body: JSON.stringify({
          agenda: document.getElementById("agenda-input").value.trim(),
          summary: document.getElementById("summary-input").value.trim(),
        }),
      });
      showToast("Agenda saved", "success");
      await openRoom(roomId);
      await loadRooms();
    } catch (err) { showToast(err.message, "error"); }
  });
  roomChat.querySelectorAll("[data-delete-msg]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      try {
        await apiFetch(`/api/social/rooms/${encodeURIComponent(roomId)}/messages/${encodeURIComponent(btn.dataset.deleteMsg)}`, { method: "DELETE" });
        await openRoom(roomId);
      } catch (err) { showToast(err.message, "error"); }
    })
  );
  bindSafetyActions(roomChat, () => openRoom(roomId));
}

async function init() {
  ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;
  await loadRooms();
}

roomForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const res = await apiFetch("/api/social/rooms", {
      method: "POST",
      body: JSON.stringify({
        name: document.getElementById("room-name").value.trim(),
        topic: document.getElementById("room-topic").value.trim(),
        agenda: document.getElementById("room-agenda")?.value.trim() || "",
      }),
    });
    roomForm.reset();
    showToast("Room created", "success");
    await loadRooms();
    await openRoom(res.room.id);
  } catch (err) { showToast(err.message, "error"); }
});

init().catch((err) => {
  roomsList.innerHTML = `<p class="status-text status-error">Could not load study rooms: ${escapeHtml(err.message)}. Reload to try again.</p>`;
});
