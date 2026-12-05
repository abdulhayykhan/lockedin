import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindTopbarActions, escapeHtml, initTheme, showToast } from "../lib/ui.js";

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
    : `<p class="status-text">No groups yet.</p>`;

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
    </small>

    <form id="invite-form" class="nav-actions">
      <input id="invite-email" class="input" type="email" placeholder="Invite classmate email" style="flex:1" required />
      <button class="btn btn-secondary" type="submit">Invite</button>
    </form>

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

  document.getElementById("invite-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch(`/api/groups/${encodeURIComponent(groupId)}/invite`, {
        method: "POST",
        body: JSON.stringify({ email: document.getElementById("invite-email").value.trim() }),
      });
      showToast("Member invited!", "success");
      await openGroup(groupId);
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
      showToast("Group Project Manager split the tasks!", "success");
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
  ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;

  sectionSelect.innerHTML = (ctx.profile.sectionIds || [])
    .map((s) => `<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`)
    .join("");
  await loadGroups();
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
    showToast("Group created!", "success");
    await loadGroups();
    await openGroup(res.group.id);
  } catch (err) {
    showToast(err.message, "error");
  }
});

init();
