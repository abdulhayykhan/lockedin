import { apiFetch } from "../lib/api.js?v=20261218-10";
import { requireAuth } from "../lib/guard.js?v=20261218-10";
import { bindTopbarActions, createEl, createOption, initTheme, reportAsyncError, showToast } from "../lib/ui.js?v=20261218-10";
import { capturePendingInviteFromUrl, clearPendingInvite } from "../lib/invite.js?v=20261218-10";
import { renderAiBudget } from "../lib/quota.js?v=20261218-10";
import { bindSafetyActions, safetyButtonsElement } from "../lib/safety.js?v=20261218-10";

initTheme();
bindTopbarActions();

const createForm = document.getElementById("create-group-form");
const sectionSelect = document.getElementById("group-section");
const groupsListEl = document.getElementById("groups-list");
const detailEl = document.getElementById("group-detail");

let ctx = null;
let selectedGroupId = null;

function statusText(text, className = "status-text") {
  return createEl("p", { className, text });
}

function mutedSmall(text) {
  return createEl("small", { text, style: { color: "var(--muted)" } });
}

function inviteCard(g) {
  const meta =
    `${g.createdByName || "A classmate"} invited you • ${g.sectionId || ""} • ` +
    `${g.memberCount ?? 0} member(s)${g.dueAt ? ` • due ${String(g.dueAt).slice(0, 10)}` : ""}`;
  return createEl("div", { className: "card stack", style: { background: "var(--bg)" } }, [
    createEl("div", {}, [
      createEl("strong", { text: `Group invite: ${g.name ?? ""}` }),
      createEl("br"),
      mutedSmall(meta),
    ]),
    createEl("div", { className: "nav-actions" }, [
      createEl("button", {
        className: "btn btn-primary",
        text: "Accept and join",
        attrs: { type: "button" },
        dataset: { acceptInvite: g.id },
      }),
      createEl("button", {
        className: "btn btn-ghost",
        text: "Decline",
        attrs: { type: "button" },
        dataset: { declineInvite: g.id },
      }),
    ]),
  ]);
}

function groupCard(g) {
  return createEl(
    "button",
    {
      className: "card",
      attrs: { type: "button" },
      dataset: { groupId: g.id },
      style: { textAlign: "left", cursor: "pointer", background: "var(--bg)" },
    },
    [
      createEl("strong", { text: g.name ?? "" }),
      createEl("br"),
      mutedSmall(
        `${g.sectionId ?? ""} • ${(g.members || []).length} member${(g.members || []).length === 1 ? "" : "s"} • Risk: ${g.riskLevel || "low"}`
      ),
    ]
  );
}

async function loadGroups() {
  const res = await apiFetch("/api/groups");
  const groups = res.groups || [];
  const pendingInvites = res.pendingInvites || [];
  const nodes = [...pendingInvites.map(inviteCard), ...groups.map(groupCard)];
  if (!nodes.length) {
    nodes.push(
      statusText("No groups yet. Create one above, or open an invite link from a classmate.")
    );
  }
  groupsListEl.replaceChildren(...nodes);

  groupsListEl.querySelectorAll("[data-group-id]").forEach((btn) => {
    btn.addEventListener("click", () => openGroup(btn.dataset.groupId));
  });
  groupsListEl.querySelectorAll("[data-accept-invite]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        const res = await apiFetch(
          `/api/groups/${encodeURIComponent(btn.dataset.acceptInvite)}/invite/accept`,
          { method: "POST" }
        );
        showToast(`You joined ${res.group.name}.`, "success");
        await loadGroups();
        await openGroup(res.group.id);
      } catch (err) {
        showToast(err.message, "error");
        btn.disabled = false;
      }
    });
  });
  groupsListEl.querySelectorAll("[data-decline-invite]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        await apiFetch(
          `/api/groups/${encodeURIComponent(btn.dataset.declineInvite)}/invite/decline`,
          { method: "POST" }
        );
        showToast("Invite declined.", "info");
        await loadGroups();
      } catch (err) {
        showToast(err.message, "error");
        btn.disabled = false;
      }
    });
  });
}

function memberOptions(members, selectedUid) {
  return members.map((m) => createOption(m.uid, m.name, m.uid === selectedUid));
}

function taskCard(t, group, members) {
  const titleInput = createEl("input", {
    className: "input",
    attrs: { type: "text", maxlength: "160", "aria-label": "Task title" },
    dataset: { taskTitle: t.id },
    style: { flex: "1" },
  });
  titleInput.value = String(t.title ?? "");

  const statusSelect = createEl(
    "select",
    {
      className: "select",
      attrs: { "aria-label": "Task status" },
      dataset: { taskStatus: t.id },
      style: { width: "auto" },
    },
    [
      createOption("todo", "To do", t.status === "todo"),
      createOption("in_progress", "In progress", t.status === "in_progress"),
      createOption("done", "Done", t.status === "done"),
    ]
  );

  const ownerSelect = createEl(
    "select",
    { className: "select", attrs: { "aria-label": "Task owner" }, dataset: { taskOwner: t.id } },
    memberOptions(members, t.ownerUid)
  );

  const dueInput = createEl("input", {
    className: "input",
    attrs: { type: "datetime-local", "aria-label": "Task due date and time" },
    dataset: { taskDue: t.id },
  });
  dueInput.value = String(t.dueAt || "").slice(0, 16);

  const canDelete = t.ownerUid === ctx.user.uid || group.createdBy === ctx.user.uid;
  return createEl("div", { className: "card stack", style: { background: "var(--bg)" } }, [
    createEl("div", { className: "nav-actions", style: { justifyContent: "space-between" } }, [
      titleInput,
      statusSelect,
    ]),
    createEl("div", { className: "nav-actions" }, [
      ownerSelect,
      dueInput,
      createEl("button", {
        className: "btn btn-secondary btn-small",
        text: "Save",
        attrs: { type: "button" },
        dataset: { taskSave: t.id },
      }),
      canDelete
        ? createEl("button", {
            className: "btn btn-ghost btn-small",
            text: "Delete",
            attrs: { type: "button" },
            dataset: { taskDelete: t.id },
          })
        : null,
    ]),
    mutedSmall(
      `Owner: ${t.ownerName ?? ""} • ${t.estimatedHours ?? ""}h` +
        (t.dueAt ? ` • due ${String(t.dueAt).slice(0, 10)}` : "")
    ),
    createEl("p", {
      text: t.description || "",
      style: { margin: "0.35rem 0 0", fontSize: "0.9rem" },
    }),
  ]);
}

function groupDetailNodes(group, members, tasks) {
  const memberLine = createEl("small", { style: { color: "var(--muted)" } }, [
    `Members: ${members.map((m) => m.name ?? "").join(", ")}`,
    group.riskReason ? createEl("br") : null,
    group.riskReason ? `Risk note: ${group.riskReason}` : null,
    group.archived ? createEl("br") : null,
    group.archived ? "Archived from a previous semester. This workspace is read-only." : null,
  ]);

  const inviteLinkOutput = createEl("input", {
    className: "input",
    attrs: {
      id: "invite-link-output",
      type: "text",
      readonly: true,
      hidden: true,
      "aria-label": "Group invite link",
    },
  });

  return [
    createEl("div", { className: "nav-actions", style: { justifyContent: "space-between" } }, [
      createEl("strong", { text: group.name ?? "" }),
      createEl("span", { className: "badge", text: `Risk: ${group.riskLevel || "low"}` }),
    ]),
    memberLine,
    createEl("div", { className: "nav-actions" }, [
      safetyButtonsElement({ targetType: "group", targetId: group.id, authorUid: group.createdBy }),
    ]),
    createEl(
      "div",
      { className: "stack" },
      members
        .filter((m) => m.uid !== ctx?.user?.uid)
        .map((m) =>
          createEl("div", { className: "nav-actions", style: { justifyContent: "space-between" } }, [
            createEl("span", { text: m.name ?? "" }),
            safetyButtonsElement({ targetType: "profile", targetId: m.uid, authorUid: m.uid }),
          ])
        )
    ),
    createEl("form", { className: "nav-actions", attrs: { id: "invite-form" } }, [
      createEl("input", {
        className: "input",
        attrs: {
          id: "invite-email",
          type: "email",
          placeholder: "Invite classmate email",
          required: true,
        },
        style: { flex: "1" },
      }),
      createEl("button", { className: "btn btn-secondary", text: "Invite", attrs: { type: "submit" } }),
    ]),
    createEl("div", { className: "stack" }, [
      createEl("div", { className: "nav-actions" }, [
        createEl("button", {
          className: "btn btn-secondary",
          text: "Copy invite link",
          attrs: { id: "copy-invite-link-btn", type: "button" },
        }),
        createEl("button", {
          className: "btn btn-ghost",
          text: "Revoke invite links",
          attrs: { id: "revoke-invite-links-btn", type: "button" },
        }),
      ]),
      statusText(
        "Anyone at your university with the invite link can join for 7 days, after signing in with their university email. Revoke links you no longer want used."
      ),
      inviteLinkOutput,
    ]),
    createEl("form", { className: "stack group-ai-actions", attrs: { id: "split-form" } }, [
      createEl("strong", { text: "Split work with AI" }),
      createEl("small", { text: "Paste the brief, then split it by member skills. Re-splitting keeps done tasks.", style: { color: "var(--muted)" } }),
      createEl("textarea", {
        className: "textarea",
        attrs: {
          id: "brief-text",
          rows: "3",
          placeholder: "Paste assignment brief to split tasks by member skills...",
          required: true,
        },
      }),
      createEl("div", { className: "nav-actions" }, [
        createEl("button", {
          className: "btn btn-primary",
          text: "Split Tasks with AI",
          attrs: { id: "split-btn", type: "submit" },
        }),
        createEl("button", {
          className: "btn btn-secondary",
          text: "Nudge Inactive",
          attrs: { id: "nudge-btn", type: "button" },
        }),
      ]),
    ]),
    createEl("form", { className: "stack", attrs: { id: "add-task-form" } }, [
      createEl("strong", { text: "Add a task by hand" }),
      createEl("input", {
        className: "input",
        attrs: {
          id: "new-task-title",
          type: "text",
          maxlength: "160",
          placeholder: "Task title",
          required: true,
        },
      }),
      createEl("div", { className: "nav-actions" }, [
        createEl(
          "select",
          { className: "select", attrs: { id: "new-task-owner", "aria-label": "Task owner" } },
          memberOptions(members, ctx.user.uid)
        ),
        createEl("input", {
          className: "input",
          attrs: { id: "new-task-due", type: "datetime-local", "aria-label": "Task due date and time" },
        }),
        createEl("button", { className: "btn btn-secondary", text: "Add task", attrs: { type: "submit" } }),
      ]),
      createEl("small", { text: "Group tasks you own also appear in your personal plan and reminders." }),
    ]),
    createEl(
      "div",
      { className: "stack" },
      tasks.length
        ? tasks.map((t) => taskCard(t, group, members))
        : [
            statusText(
              "No tasks yet. Paste a brief and click Split Tasks with AI, or add one by hand above."
            ),
          ]
    ),
  ];
}

async function openGroup(groupId) {
  selectedGroupId = groupId;
  const res = await apiFetch(`/api/groups/${encodeURIComponent(groupId)}`);
  const { group, members, tasks } = res;

  detailEl.replaceChildren(...groupDetailNodes(group, members, tasks));
  bindSafetyActions(detailEl, () => loadGroups());

  document.getElementById("invite-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch(`/api/groups/${encodeURIComponent(groupId)}/invite`, {
        method: "POST",
        body: JSON.stringify({ email: document.getElementById("invite-email").value.trim() }),
      });
      showToast("Invite sent", "success");
      await openGroup(groupId);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("copy-invite-link-btn")?.addEventListener("click", async () => {
    try {
      const res = await apiFetch(`/api/groups/${encodeURIComponent(groupId)}/invite-link`, {
        method: "POST",
      });
      const url = new URL(res.invitePath, window.location.href).href;
      const output = document.getElementById("invite-link-output");
      output.value = url;
      output.hidden = false;
      try {
        await navigator.clipboard.writeText(url);
        showToast("Invite link copied. It works for 7 days.", "success");
      } catch {
        output.select();
        showToast("Copy the invite link below. It works for 7 days.", "info");
      }
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("revoke-invite-links-btn")?.addEventListener("click", async () => {
    try {
      const res = await apiFetch(
        `/api/groups/${encodeURIComponent(groupId)}/invite-link/revoke`,
        { method: "POST", body: JSON.stringify({}) }
      );
      showToast(
        res.revoked ? `Revoked ${res.revoked} invite link(s).` : "No active invite links to revoke.",
        "success"
      );
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("split-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const doneCount = tasks.filter((t) => t.status === "done").length;
    if (doneCount && !window.confirm(
      `Re-splitting keeps your ${doneCount} done task(s) and replaces the rest. Continue?`
    )) return;
    const btn = document.getElementById("split-btn");
    btn.disabled = true;
    try {
      const res = await apiFetch(`/api/groups/${encodeURIComponent(groupId)}/split`, {
        method: "POST",
        body: JSON.stringify({ briefText: document.getElementById("brief-text").value.trim() }),
      });
      showToast(
        res.preservedDone
          ? `Tasks split. ${res.preservedDone} done task(s) kept.`
          : "Tasks split between your teammates",
        "success"
      );
      renderAiBudget().catch(reportAsyncError);
      await openGroup(groupId);
      await loadGroups();
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      btn.disabled = false;
    }
  });

  document.getElementById("nudge-btn")?.addEventListener("click", async () => {
    try {
      const r = await apiFetch(`/api/groups/${encodeURIComponent(groupId)}/nudge`, { method: "POST" });
      showToast(`Nudged ${(r.nudgedUids || []).length} member(s).`, "info");
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("add-task-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch(`/api/groups/${encodeURIComponent(groupId)}/tasks`, {
        method: "POST",
        body: JSON.stringify({
          title: document.getElementById("new-task-title").value.trim(),
          ownerUid: document.getElementById("new-task-owner").value,
          dueAt: document.getElementById("new-task-due").value || null,
        }),
      });
      showToast("Task added. It will appear in the owner's plan and reminders.", "success");
      await openGroup(groupId);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  detailEl.querySelectorAll("[data-task-save]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const taskId = btn.dataset.taskSave;
      btn.disabled = true;
      try {
        await apiFetch(`/api/groups/${encodeURIComponent(groupId)}/tasks/${encodeURIComponent(taskId)}`, {
          method: "PATCH",
          body: JSON.stringify({
            title: detailEl.querySelector(`[data-task-title="${CSS.escape(taskId)}"]`)?.value.trim(),
            ownerUid: detailEl.querySelector(`[data-task-owner="${CSS.escape(taskId)}"]`)?.value,
            dueAt: detailEl.querySelector(`[data-task-due="${CSS.escape(taskId)}"]`)?.value || null,
          }),
        });
        showToast("Task saved", "success");
        await openGroup(groupId);
      } catch (err) {
        showToast(err.message, "error");
        btn.disabled = false;
      }
    });
  });

  detailEl.querySelectorAll("[data-task-delete]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!window.confirm("Delete this task?")) return;
      try {
        await apiFetch(`/api/groups/${encodeURIComponent(groupId)}/tasks/${encodeURIComponent(btn.dataset.taskDelete)}`, {
          method: "DELETE",
        });
        showToast("Task deleted", "success");
        await openGroup(groupId);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  detailEl.querySelectorAll("[data-task-status]").forEach((sel) => {
    sel.addEventListener("change", async () => {
      try {
        await apiFetch(`/api/groups/${encodeURIComponent(groupId)}/tasks/${encodeURIComponent(sel.dataset.taskStatus)}`, {
          method: "PATCH",
          body: JSON.stringify({ status: sel.value }),
        });
        showToast("Task updated.", "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
}

async function init() {
  // Park the token first: signed-out visitors go to login, then onboarding,
  // and only join once their university email is verified.
  const inviteToken = capturePendingInviteFromUrl();
  ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;

  sectionSelect.replaceChildren(
    ...(ctx.profile.sectionIds || []).map((s) => createOption(s, s))
  );
  renderAiBudget().catch(reportAsyncError);
  await loadGroups();
  const groupParam = new URLSearchParams(window.location.search).get("group");
  if (groupParam && !inviteToken) {
    openGroup(groupParam).catch((err) => {
      detailEl.replaceChildren(
        statusText(`Could not open that group: ${err.message}.`, "status-text status-error")
      );
    });
  }

  if (inviteToken) {
    await acceptInvite(inviteToken);
  }
}

async function acceptInvite(inviteToken) {
  try {
    const res = await apiFetch("/api/groups/invite/accept", {
      method: "POST",
      body: JSON.stringify({ token: inviteToken }),
    });
    clearPendingInvite();
    window.history.replaceState({}, document.title, window.location.pathname);
    showToast(
      res.alreadyMember
        ? `You are already in ${res.group.name}.`
        : `You joined ${res.group.name}.`,
      "success"
    );
    await loadGroups();
    await openGroup(res.group.id);
  } catch (err) {
    const definitive = [400, 403, 404, 410].includes(err.status);
    if (definitive) {
      // Expired, revoked, or wrong-university link: retrying cannot help.
      clearPendingInvite();
      window.history.replaceState({}, document.title, window.location.pathname);
      detailEl.replaceChildren(
        statusText(
          `That invite link did not work: ${err.message}. Ask your classmate for a fresh link.`,
          "status-text status-error"
        )
      );
      showToast(err.message, "error");
      return;
    }
    // Network or server failure: keep the parked invite and offer a retry
    // instead of silently discarding a still-valid link.
    detailEl.replaceChildren(
      statusText(
        `Could not accept the group invite yet: ${err.message}.`,
        "status-text status-error"
      ),
      createEl("div", { className: "nav-actions" }, [
        createEl("button", {
          className: "btn btn-primary",
          text: "Try again",
          attrs: { type: "button" },
          dataset: { inviteRetry: "" },
        }),
        createEl("button", {
          className: "btn btn-ghost",
          text: "Discard invite",
          attrs: { type: "button" },
          dataset: { inviteDiscard: "" },
        }),
      ])
    );
    detailEl.querySelector("[data-invite-retry]")?.addEventListener("click", () => {
      acceptInvite(inviteToken).catch(reportAsyncError);
    });
    detailEl.querySelector("[data-invite-discard]")?.addEventListener("click", () => {
      clearPendingInvite();
      window.history.replaceState({}, document.title, window.location.pathname);
      detailEl.replaceChildren(
        statusText("Invite discarded. Open a group above or create one.")
      );
    });
    showToast(err.message, "error");
  }
}

createForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const emails = document
    .getElementById("group-emails")
    .value.split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  try {
    const res = await apiFetch("/api/groups", {
      method: "POST",
      body: JSON.stringify({
        name: document.getElementById("group-name").value.trim(),
        sectionId: sectionSelect.value,
        memberEmails: emails,
      }),
    });
    createForm.reset();
    showToast("Group created", "success");
    await loadGroups();
    await openGroup(res.group.id);
  } catch (err) {
    showToast(err.message, "error");
  }
});

init().catch(reportAsyncError);
