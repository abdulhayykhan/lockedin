import { apiFetch } from "../lib/api.js?v=20261219-11";
import { requireAuth } from "../lib/guard.js?v=20261219-11";
import { bindSafetyActions, safetyButtonsElement } from "../lib/safety.js?v=20261219-11";
import { bindTopbarActions, createEl, initTheme, reportAsyncError, showToast } from "../lib/ui.js?v=20261219-11";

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
  roomsList.replaceChildren(
    ...(rooms.length
      ? rooms.map((r) =>
          createEl("div", { className: "card", style: { background: "var(--bg)" } }, [
            createEl("div", { className: "nav-actions", style: { justifyContent: "space-between" } }, [
              createEl("strong", { text: r.name }),
              createEl("span", { className: "badge", text: r.topic }),
            ]),
            createEl("small", {
              text: `${r.memberCount ?? 0} member(s)${r.isMember ? " • you are in this room" : ""}`,
              style: { color: "var(--muted)" },
            }),
            r.agenda ? createEl("p", { className: "status-text", text: `Agenda: ${r.agenda}` }) : null,
            r.summary ? createEl("p", { className: "status-text", text: `Summary: ${r.summary}` }) : null,
            createEl("div", { className: "nav-actions", style: { marginTop: "0.5rem" } }, [
              createEl("button", {
                className: "btn btn-secondary",
                text: "Join & Open Chat",
                dataset: { joinRoom: r.id },
              }),
              r.isMember
                ? createEl("button", { className: "btn btn-ghost", text: "Leave", dataset: { leaveRoom: r.id } })
                : null,
              r.isCreator
                ? null
                : safetyButtonsElement({ targetType: "room", targetId: r.id, currentUid: ctx.user.uid }),
            ]),
          ])
        )
      : [createEl("p", { className: "status-text", text: "No study rooms yet." })])
  );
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
        roomChat.replaceChildren(
          createEl("h2", { text: "Chat" }),
          createEl("p", { className: "status-text", text: "Join a room to start chatting." })
        );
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
  const isCreator = Boolean(activeRoom.isCreator);
  const agendaInput = createEl("input", {
    className: "input",
    attrs: { id: "agenda-input", type: "text", maxlength: "1000" },
  });
  agendaInput.value = activeRoom.agenda || "";
  const summaryInput = createEl("textarea", {
    className: "textarea",
    attrs: { id: "summary-input", rows: "2", maxlength: "2000" },
  });
  summaryInput.value = activeRoom.summary || "";
  roomChat.replaceChildren(
    ...[
    createEl("div", { className: "nav-actions", style: { justifyContent: "space-between" } }, [
      createEl("strong", { text: activeRoom.name || "Room Messages" }),
      createEl("span", { className: "nav-actions" }, [
        createEl("button", {
          className: "btn btn-ghost",
          text: "Session summary",
          attrs: { id: "room-summary-btn", type: "button" },
        }),
        createEl("button", {
          className: "btn btn-ghost",
          text: "Refresh",
          attrs: { id: "refresh-chat-btn", type: "button" },
        }),
      ]),
    ]),
    activeRoom.agenda
      ? createEl("p", { className: "status-text", text: `Agenda: ${activeRoom.agenda}` })
      : null,
    activeRoom.summary
      ? createEl("p", { className: "status-text", text: `Summary: ${activeRoom.summary}` })
      : null,
    createEl("p", { className: "status-text", text: res.refresh || "" }),
    createEl("div", { className: "stack", attrs: { id: "room-summary-out" } }),
    createEl(
      "div",
      { className: "stack", style: { maxHeight: "360px", overflow: "auto" } },
      msgs.length
        ? msgs.map((m) =>
            createEl("div", { className: "card", style: { padding: "0.65rem", background: "var(--bg)" } }, [
              createEl("small", {}, [
                createEl("strong", { text: m.authorName }),
                ` (${m.uniName || ""})`,
              ]),
              createEl("div", { text: m.text }),
              m.uid === ctx.user.uid
                ? createEl("button", {
                    className: "btn btn-ghost",
                    text: "Delete",
                    dataset: { deleteMsg: m.id },
                  })
                : safetyButtonsElement({
                    targetType: "room_message",
                    targetId: m.id,
                    parentId: roomId,
                    authorUid: m.uid,
                    currentUid: ctx.user.uid,
                  }),
            ])
          )
        : [createEl("p", { className: "status-text", text: "Say hello to start studying together!" })]
    ),
    createEl("form", { className: "nav-actions", attrs: { id: "chat-send-form" } }, [
      createEl("input", {
        className: "input",
        style: { flex: "1" },
        attrs: { id: "chat-msg-input", type: "text", placeholder: "Type a message...", required: true },
      }),
      createEl("button", { className: "btn btn-primary", text: "Send", attrs: { type: "submit" } }),
    ]),
    isCreator
      ? createEl("form", { className: "stack", attrs: { id: "agenda-form" } }, [
          createEl("label", {}, ["Agenda ", agendaInput]),
          createEl("label", {}, ["Summary after the session ", summaryInput]),
          createEl("button", {
            className: "btn btn-secondary",
            text: "Save agenda and summary",
            style: { width: "fit-content" },
            attrs: { type: "submit" },
          }),
        ])
      : null,
    ].filter(Boolean)
  );
  document.getElementById("refresh-chat-btn")?.addEventListener("click", () => { openRoom(roomId).catch(reportAsyncError); });
  document.getElementById("room-summary-btn")?.addEventListener("click", async () => {
    const out = document.getElementById("room-summary-out");
    try {
      const data = await apiFetch(`/api/social/rooms/${encodeURIComponent(roomId)}/summary`, { method: "POST" });
      const s = data.summary || {};
      out.replaceChildren(
        createEl("div", { className: "card stack", style: { background: "var(--bg)" } }, [
          createEl("strong", { text: "Session summary" }),
          createEl("small", {
            text: `${s.messageCount ?? 0} message(s) from ${(s.participants || []).join(", ") || "nobody yet"}`,
          }),
          s.agenda ? createEl("small", { text: `Agenda: ${s.agenda}` }) : null,
          s.creatorSummary ? createEl("small", { text: s.creatorSummary }) : null,
          (s.topTerms || []).length
            ? createEl("small", { text: `Top terms: ${s.topTerms.join(", ")}` })
            : null,
        ])
      );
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
  roomsList.replaceChildren(
    createEl("p", {
      className: "status-text status-error",
      text: `Could not load study rooms: ${err.message}. Reload to try again.`,
    })
  );
});
