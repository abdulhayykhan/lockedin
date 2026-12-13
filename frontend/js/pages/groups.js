import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindTopbarActions, escapeHtml, initTheme, showToast } from "../lib/ui.js";
import { capturePendingInviteFromUrl, clearPendingInvite } from "../lib/invite.js";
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
  groupsListEl.innerHTML = groups.length
    ? groups
        .map(
          (g) => `
            <button type="button" class="card" style="text-align:left;cursor:pointer;background:var(--bg);" data-group-id="${escapeHtml(g.id)}">
              <strong>${escapeHtml(g.name)}</strong><br />
              <small style="color:var(--muted)">${escapeHtml(g.sectionId)} • ${(g.members || []).length} members • Risk: ${escapeHtml(g.riskLevel || "low")}</small>
            </button>
          `
        )
        .join("")
    : `<p class="status-text">No groups yet. Create one above, or open an invite link from a classmate.</p>`;

  groupsListEl.querySelectorAll("[data-group-id]").forEach((btn) => {
    btn.addEventListener("click", () => openGroup(btn.dataset.groupId));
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
      ${members.filter((m) => m.uid !== ctx?.profile?.uid).map((m) => `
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

    <div class="stack">
      ${
        tasks.length
          ? tasks
              .map(
                (t) => `
                  <div class="card" style="background:var(--bg);">
                    <div class="nav-actions" style="justify-content: space-between;">
                      <strong>${escapeHtml(t.title)}</strong>
                      <select data-task-status="${escapeHtml(t.id)}" class="select" style="width:auto;">
                        <option value="todo" ${t.status === "todo" ? "selected" : ""}>To do</option>
                        <option value="in_progress" ${t.status === "in_progress" ? "selected" : ""}>In progress</option>
                        <option value="done" ${t.status === "done" ? "selected" : ""}>Done</option>
                      </select>
                    </div>
                    <small style="color:var(--muted)">Owner: ${escapeHtml(t.ownerName)} • ${escapeHtml(t.estimatedHours)}h</small>
                    <p style="margin:0.35rem 0 0;font-size:0.9rem;">${escapeHtml(t.description || "")}</p>
                  </div>
                `
              )
              .join("")
          : `<p class="status-text">No tasks yet. Paste a brief and click Split Tasks with AI.</p>`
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
    const btn = document.getElementById("split-btn");
    btn.disabled = true;
    try {
      await apiFetch(`/api/groups/${encodeURIComponent(groupId)}/split`, {
        method: "POST",
        body: JSON.stringify({ briefText: document.getElementById("brief-text").value.trim() }),
      });
      showToast("Tasks split between your teammates", "success");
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
  await loadGroups();

  if (inviteToken) {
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
      clearPendingInvite();
      window.history.replaceState({}, document.title, window.location.pathname);
      showToast(err.message, "error");
    }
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

init();
