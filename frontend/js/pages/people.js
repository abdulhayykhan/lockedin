import { apiFetch } from "../lib/api.js?v=20261219-12";
import { requireAuth } from "../lib/guard.js?v=20261219-12";
import { bindSafetyActions, safetyButtonsElement } from "../lib/safety.js?v=20261219-12";
import { bindTopbarActions, createEl, initTheme, reportAsyncError, showToast } from "../lib/ui.js?v=20261219-12";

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
    suggestionsEl.replaceChildren(
      createEl("p", {
        className: "status-text status-error",
        text: `Could not load study buddy suggestions: ${sugResult.reason?.message || "request failed"}.`,
      })
    );
  }
  if (connResult.status === "rejected") {
    connectionsEl.replaceChildren(
      createEl("p", {
        className: "status-text status-error",
        text: `Could not load connections: ${connResult.reason?.message || "request failed"}.`,
      })
    );
  }
  const connsForState = connRes.connections || [];
  const stateByUid = new Map();
  for (const c of connsForState) {
    const other = c.fromUid === ctx.user.uid ? c.toUid : c.fromUid;
    if (c.status === "accepted") stateByUid.set(other, "accepted");
    else if (c.status === "pending") stateByUid.set(other, c.fromUid === ctx.user.uid ? "pending_outgoing" : "pending_incoming");
  }
  const suggestions = (sugRes.suggestions || []).map((s) => ({
    ...s,
    connectionStatus: stateByUid.get(s.uid) || s.connectionStatus || "none",
  }));
  if (sugResult.status === "fulfilled") {
    suggestionsEl.replaceChildren(
      ...(suggestions.length
        ? suggestions.map((s) =>
            createEl("div", { className: "card stack", style: { background: "var(--bg)" } }, [
              createEl(
                "div",
                { className: "nav-actions", style: { justifyContent: "space-between" } },
                [
                  createEl("strong", { text: s.name }),
                  createEl("span", { className: "badge", text: s.uniName || s.uniId }),
                ]
              ),
              createEl("small", { text: s.reason || "", style: { color: "var(--muted)" } }),
              s.semesterHighlights
                ? createEl("small", {
                    text: `Semester ${s.semesterHighlights.semester}: ${s.semesterHighlights.materialContributed ?? 0} shared item(s), ${s.semesterHighlights.upvotesEarned ?? 0} upvote(s)`,
                  })
                : null,
              createEl(
                "div",
                { className: "pill-list" },
                (s.skills || []).map((sk) => createEl("span", { className: "pill", text: sk }))
              ),
              createEl("div", { className: "nav-actions" }, [
                s.connectionStatus === "accepted"
                  ? createEl("button", { className: "btn btn-secondary", text: "Connected", attrs: { disabled: true } })
                  : s.connectionStatus === "pending_outgoing"
                    ? createEl("button", { className: "btn btn-secondary", text: "Request pending", attrs: { disabled: true } })
                    : s.connectionStatus === "pending_incoming"
                      ? createEl("span", { className: "badge", text: "Request received, respond below" })
                      : createEl("button", {
                          className: "btn btn-primary",
                          text: "Connect",
                          dataset: { connect: s.uid },
                        }),
                safetyButtonsElement({
                  targetType: "profile",
                  targetId: s.uid,
                  authorUid: s.uid,
                  currentUid: ctx.user.uid,
                }),
              ]),
            ])
          )
        : [createEl("p", { className: "status-text", text: "No study buddy matches yet." })])
    );
  }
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
  if (connResult.status === "fulfilled") {
    connectionsEl.replaceChildren(
      ...(conns.length
        ? conns.map((c) => {
            const otherUid = c.fromUid === ctx.user.uid ? c.toUid : c.fromUid;
            const otherName = c.fromUid === ctx.user.uid ? c.toName : c.fromName;
            const otherUni = c.fromUid === ctx.user.uid ? c.toUni : c.fromUni;
            const isIncoming = c.toUid === ctx.user.uid && c.status === "pending";
            const isOutgoing = c.fromUid === ctx.user.uid && c.status === "pending";
            const actions = [];
            if (isIncoming) {
              actions.push(
                createEl("button", { className: "btn btn-primary", text: "Accept", dataset: { accept: c.id } }),
                createEl("button", { className: "btn btn-ghost", text: "Decline", dataset: { decline: c.id } })
              );
            }
            if (isOutgoing) {
              actions.push(
                createEl("button", { className: "btn btn-ghost", text: "Withdraw", dataset: { withdraw: c.id } })
              );
            }
            if (c.status === "accepted") {
              actions.push(
                createEl("button", {
                  className: "btn btn-secondary",
                  text: "Message",
                  dataset: { message: otherUid },
                }),
                createEl("a", { className: "btn btn-ghost", text: "Invite to a group", attrs: { href: "/groups" } }),
                createEl("a", { className: "btn btn-ghost", text: "Meet in a room", attrs: { href: "/rooms" } }),
                createEl("button", { className: "btn btn-ghost", text: "Remove", dataset: { remove: c.id } })
              );
            }
            actions.push(
              safetyButtonsElement({
                targetType: "profile",
                targetId: otherUid,
                authorUid: otherUid,
                currentUid: ctx.user.uid,
              })
            );
            return createEl("div", { className: "card", style: { background: "var(--bg)" } }, [
              createEl(
                "div",
                { className: "nav-actions", style: { justifyContent: "space-between" } },
                [
                  createEl("div", {}, [
                    createEl("strong", { text: otherName }),
                    createEl("br"),
                    createEl("small", { text: otherUni || "", style: { color: "var(--muted)" } }),
                  ]),
                  createEl("span", { className: "badge", text: c.status }),
                ]
              ),
              createEl("div", { className: "nav-actions", style: { marginTop: "0.5rem" } }, actions),
            ]);
          })
        : [
            createEl("p", {
              className: "status-text",
              text: "No connections yet. Accepting a connection unlocks direct messages here.",
            }),
          ])
    );
  }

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
  threadsEl.replaceChildren(
    ...(threads.length
      ? threads.map((t) =>
          createEl(
            "div",
            {
              className: "card nav-actions",
              style: { background: "var(--bg)", justifyContent: "space-between" },
            },
            [
              createEl("span", {}, [
                createEl("strong", { text: t.otherName }),
                " ",
                createEl("small", { text: t.otherUniName || "", style: { color: "var(--muted)" } }),
              ]),
              createEl("button", {
                className: "btn btn-secondary",
                text: `Open${t.unread ? ` (${t.unread} unread)` : ""}`,
                dataset: { thread: t.otherUid },
              }),
            ]
          )
        )
      : [
          createEl("p", {
            className: "status-text",
            text: "No message threads yet. Connect with a study buddy first.",
          }),
        ])
  );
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
  dmPanel.replaceChildren(
    createEl("strong", { text: `Messages with ${res.otherName}` }),
    createEl(
      "div",
      { className: "stack", style: { maxHeight: "320px", overflow: "auto" } },
      messages.length
        ? messages.map((m) =>
            createEl(
              "div",
              { className: "card", style: { padding: "0.65rem", background: "var(--bg)" } },
              [
                createEl("small", {}, [createEl("strong", { text: m.authorName })]),
                createEl("div", { text: m.text }),
                m.uid !== ctx.user.uid
                  ? safetyButtonsElement({
                      targetType: "direct_message",
                      targetId: m.id,
                      parentId: res.threadId,
                      authorUid: m.uid,
                      currentUid: ctx.user.uid,
                    })
                  : null,
              ]
            )
          )
        : [
            createEl("p", {
              className: "status-text",
              text: "Say hello. Messages are safety-checked before sending.",
            }),
          ]
    ),
    createEl("form", { className: "nav-actions", attrs: { id: "dm-form" } }, [
      createEl("input", {
        className: "input",
        style: { flex: "1" },
        attrs: {
          id: "dm-input",
          type: "text",
          placeholder: "Type a message...",
          required: true,
          maxlength: "2000",
        },
      }),
      createEl("button", { className: "btn btn-primary", text: "Send", attrs: { type: "submit" } }),
    ])
  );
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
    dmPanel.replaceChildren();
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
