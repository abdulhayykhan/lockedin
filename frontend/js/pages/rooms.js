import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindTopbarActions, escapeHtml, initTheme, showToast } from "../lib/ui.js";

initTheme();
bindTopbarActions();

const roomForm = document.getElementById("room-form");
const roomsList = document.getElementById("rooms-list");
const roomChat = document.getElementById("room-chat");

let activeRoomId = null;

async function loadRooms() {
  const res = await apiFetch("/api/social/rooms");
  const rooms = res.rooms || [];
  roomsList.innerHTML = rooms.length
    ? rooms
        .map(
          (r) => `
            <div class="card" style="background:var(--bg);">
              <div class="nav-actions" style="justify-content:space-between;">
                <strong>${escapeHtml(r.name)}</strong>
                <span class="badge">${escapeHtml(r.topic)}</span>
              </div>
              <small style="color:var(--muted)">${(r.members || []).length} member(s)</small>
              <div style="margin-top:0.5rem;">
                <button class="btn btn-secondary" data-join-room="${escapeHtml(r.id)}">Join &amp; Open Chat</button>
              </div>
            </div>
          `
        )
        .join("")
    : `<p class="status-text">No study rooms yet.</p>`;

  roomsList.querySelectorAll("[data-join-room]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await apiFetch(`/api/social/rooms/${encodeURIComponent(btn.dataset.joinRoom)}/join`, {
        method: "POST",
      });
      await openRoom(btn.dataset.joinRoom);
      await loadRooms();
    });
  });
}

async function openRoom(roomId) {
  activeRoomId = roomId;
  const res = await apiFetch(`/api/social/rooms/${encodeURIComponent(roomId)}/messages`);
  const msgs = res.messages || [];
  roomChat.innerHTML = `
    <div class="nav-actions" style="justify-content:space-between;">
      <strong>Room Messages</strong>
      <button id="refresh-chat-btn" class="btn btn-ghost" type="button">Refresh</button>
    </div>
    <div class="stack" style="max-height:360px;overflow:auto;">
      ${
        msgs.length
          ? msgs
              .map(
                (m) => `
                  <div class="card" style="padding:0.65rem;background:var(--bg);">
                    <small><strong>${escapeHtml(m.authorName)}</strong> (${escapeHtml(m.uniName || "")})</small>
                    <div>${escapeHtml(m.text)}</div>
                  </div>
                `
              )
              .join("")
          : `<p class="status-text">Say hello to start studying together!</p>`
      }
    </div>
    <form id="chat-send-form" class="nav-actions">
      <input id="chat-msg-input" class="input" type="text" placeholder="Type a message..." style="flex:1" required />
      <button class="btn btn-primary" type="submit">Send</button>
    </form>
  `;

  document.getElementById("refresh-chat-btn")?.addEventListener("click", () => openRoom(roomId));
  document.getElementById("chat-send-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = document.getElementById("chat-msg-input");
    await apiFetch(`/api/social/rooms/${encodeURIComponent(roomId)}/messages`, {
      method: "POST",
      body: JSON.stringify({ text: input.value.trim() }),
    });
    await openRoom(roomId);
  });
}

async function init() {
  const ctx = await requireAuth({ requireOnboarding: true });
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
      }),
    });
    roomForm.reset();
    showToast("Study room created!", "success");
    await loadRooms();
    await openRoom(res.room.id);
  } catch (err) {
    showToast(err.message, "error");
  }
});

init();
