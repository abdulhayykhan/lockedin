import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindTopbarActions, escapeHtml, initTheme, reportAsyncError, showToast } from "../lib/ui.js";
import { capturePendingInviteFromUrl, clearPendingInvite } from "../lib/invite.js";
import { renderAiBudget } from "../lib/quota.js";
import { bindSafetyActions, safetyButtons } from "../lib/safety.js";

initTheme();
bindTopbarActions();

const createForm = document.getElementById("create-group-form");
const sectionSelect = document.getElementById("group-section");
const groupsListEl = document.getElementById("groups-list");
const detailEl = document.getElementById("group-detail");

let ctx = null;
let selectedGroupId = null;

async function loadGroups() {
  const res = await apiFetch("/api/groups");
  const groups = res.groups || [];
  const pendingInvites = res.pendingInvites || [];
  const inviteCards = pendingInvites
    .map(
      (g) => `
            <div class="card stack" style="background:var(--bg);">
              <div>
                <strong>Group invite: ${escapeHtml(g.name)}</strong><br />
                <small style="color:var(--muted)">${escapeHtml(g.createdByName || "A classmate")} invited you • ${escapeHtml(g.sectionId || "")} • ${escapeHtml(g.memberCount ?? 0)} member(s)${g.dueAt ? ` • due ${escapeHtml(String(g.dueAt).slice(0, 10))}` : ""}</small>
              </div>
              <div class="nav-actions">
                <button type="button" class="btn btn-primary" data-accept-invite="${escapeHtml(g.id)}">Accept and join</button>
                <button type="button" class="btn btn-ghost" data-decline-invite="${escapeHtml(g.id)}">Decline</button>
              </div>
            </div>
          `
    )
    .join("");
  groupsListEl.innerHTML = inviteCards + (groups.length
    ? groups
        .map(
          (g) => `
            <button type="button" class="card" style="text-align:left;cursor:pointer;background:var(--bg);" data-group-id="${escapeHtml(g.id)}">
              <strong>${escapeHtml(g.name)}</strong><br />
              <small style="color:var(--muted)">${escapeHtml(g.sectionId)} • ${escapeHtml((g.members || []).length)} members • Risk: ${escapeHtml(g.riskLevel || "low")}</small>
            </button>
          `
        )
        .join("")
    : pendingInvites.length
      ? ""
      : `<p class="status-text">No groups yet. Create one above, or open an invite link from a classmate.</p>`);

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

async function openGroup(groupId) {
  selectedGroupId = groupId;
  const res = await apiFetch(`/api/groups/${encodeURIComponent(groupId)}`);
  const { group, members, tasks } = res;

  detailEl.innerHTML = `
    <div class="nav-actions" style="justify-content: space-between;">
      <strong>${escapeHtml(group.name)}</strong>
      <span class="badge">Risk: ${escapeHtml(group.riskLevel || "low")}</span>
    </div>
    <small style="color:var(--muted)">
      Members: ${members.map((m) => escapeHtml(m.name)).join(", ")}
      ${group.riskReason ? `<br />Risk note: ${escapeHtml(group.riskReason)}` : ""}
      ${group.archived ? `<br />Archived from a previous semester. This workspace is read-only.` : ""}
    </small>
    <div class="nav-actions">${safetyButtons({ targetType: "group", targetId: group.id, authorUid: group.createdBy, authorName: "group creator" })}</div>
    <div class="stack">
      ${members.filter((m) => m.uid !== ctx?.user?.uid).map((m) => `
        <div class="nav-actions" style="justify-content:space-between;">
          <span>${escapeHtml(m.name)}</span>
          ${safetyButtons({ targetType: "profile", targetId: m.uid, authorUid: m.uid, authorName: m.name })}
        </div>`).join("")}
    </div>

    <form id="invite-form" class="nav-actions">
      <input id="invite-email" class="input" type="email" placeholder="Invite classmate email" style="flex:1" required />
      <button class="btn btn-secondary" type="submit">Invite</button>
    </form>
    <div class="stack">
      <div class="nav-actions">
        <button id="copy-invite-link-btn" class="btn btn-secondary" type="button">Copy invite link</button>
        <button id="revoke-invite-links-btn" class="btn btn-ghost" type="button">Revoke invite links</button>
      </div>
      <p class="status-text">Anyone at your university with the invite link can join for 7 days, after signing in with their university email. Revoke links you no longer want used.</p>
      <input id="invite-link-output" class="input" type="text" readonly hidden aria-label="Group invite link" />
    </div>

    <form id="split-form" class="stack">
      <textarea id="brief-text" class="textarea" rows="3" placeholder="Paste assignment brief to split tasks by member skills..." required></textarea>
      <div class="nav-actions">
        <button id="split-btn" class="btn btn-primary" type="submit">Split Tasks with AI</button>
        <button id="nudge-btn" class="btn btn-secondary" type="button">Nudge Inactive</button>
      </div>
    </form>

    <form id="add-task-form" class="stack">
      <strong>Add a task by hand</strong>
      <input id="new-task-title" class="input" type="text" maxlength="160" placeholder="Task title" required />
      <div class="nav-actions">
        <select id="new-task-owner" class="select" aria-label="Task owner">
          ${members.map((m) => `<option value="${escapeHtml(m.uid)}" ${m.uid === ctx.user.uid ? "selected" : ""}>${escapeHtml(m.name)}</option>`).join("")}
        </select>
        <input id="new-task-due" class="input" type="datetime-local" aria-label="Task due date and time" />
        <button class="btn btn-secondary" type="submit">Add task</button>
      </div>
      <small>Group tasks you own also appear in your personal plan and reminders.</small>
    </form>

    <div class="stack">
      ${
        tasks.length
          ? tasks
              .map(
                (t) => `
                  <div class="card stack" style="background:var(--bg);">
                    <div class="nav-actions" style="justify-content: space-between;">
                      <input class="input" type="text" maxlength="160" value="${escapeHtml(t.title)}"
                        data-task-title="${escapeHtml(t.id)}" aria-label="Task title" style="flex:1" />
                      <select data-task-status="${escapeHtml(t.id)}" class="select" style="width:auto;" aria-label="Task status">
                        <option value="todo" ${t.status === "todo" ? "selected" : ""}>To do</option>
                        <option value="in_progress" ${t.status === "in_progress" ? "selected" : ""}>In progress</option>
                        <option value="done" ${t.status === "done" ? "selected" : ""}>Done</option>
                      </select>
                    </div>
                    <div class="nav-actions">
                      <select data-task-owner="${escapeHtml(t.id)}" class="select" aria-label="Task owner">
                        ${members.map((m) => `<option value="${escapeHtml(m.uid)}" ${m.uid === t.ownerUid ? "selected" : ""}>${escapeHtml(m.name)}</option>`).join("")}
                      </select>
                      <input class="input" type="datetime-local" data-task-due="${escapeHtml(t.id)}"
                        value="${escapeHtml(String(t.dueAt || "").slice(0, 16))}" aria-label="Task due date and time" />
                      <button type="button" class="btn btn-secondary btn-small" data-task-save="${escapeHtml(t.id)}">Save</button>
                      ${t.ownerUid === ctx.user.uid || group.createdBy === ctx.user.uid
                        ? `<button type="button" class="btn btn-ghost btn-small" data-task-delete="${escapeHtml(t.id)}">Delete</button>`
                        : ""}
                    </div>
                    <small style="color:var(--muted)">Owner: ${escapeHtml(t.ownerName)} • ${escapeHtml(t.estimatedHours)}h${t.dueAt ? ` • due ${escapeHtml(String(t.dueAt).slice(0, 10))}` : ""}</small>
                    <p style="margin:0.35rem 0 0;font-size:0.9rem;">${escapeHtml(t.description || "")}</p>
                  </div>
                `
              )
              .join("")
          : `<p class="status-text">No tasks yet. Paste a brief and click Split Tasks with AI, or add one by hand above.</p>`
      }
    </div>
  `;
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

  sectionSelect.innerHTML = (ctx.profile.sectionIds || [])
    .map((s) => `<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`)
    .join("");
  renderAiBudget().catch(reportAsyncError);
  await loadGroups();
  const groupParam = new URLSearchParams(window.location.search).get("group");
  if (groupParam && !inviteToken) {
    openGroup(groupParam).catch((err) => {
      detailEl.innerHTML = `<p class="status-text status-error">Could not open that group: ${escapeHtml(err.message)}.</p>`;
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
      detailEl.innerHTML = `<p class="status-text status-error">That invite link did not work: ${escapeHtml(err.message)}. Ask your classmate for a fresh link.</p>`;
      showToast(err.message, "error");
      return;
    }
    // Network or server failure: keep the parked invite and offer a retry
    // instead of silently discarding a still-valid link.
    detailEl.innerHTML = `
      <p class="status-text status-error">Could not accept the group invite yet: ${escapeHtml(err.message)}.</p>
      <div class="nav-actions">
        <button class="btn btn-primary" type="button" data-invite-retry>Try again</button>
        <button class="btn btn-ghost" type="button" data-invite-discard>Discard invite</button>
      </div>`;
    detailEl.querySelector("[data-invite-retry]")?.addEventListener("click", () => {
      acceptInvite(inviteToken).catch(reportAsyncError);
    });
    detailEl.querySelector("[data-invite-discard]")?.addEventListener("click", () => {
      clearPendingInvite();
      window.history.replaceState({}, document.title, window.location.pathname);
      detailEl.innerHTML = `<p class="status-text">Invite discarded. Open a group above or create one.</p>`;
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
