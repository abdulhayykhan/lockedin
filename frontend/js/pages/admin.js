import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindTopbarActions, escapeHtml, initTheme, reportAsyncError, showToast } from "../lib/ui.js";

initTheme();
bindTopbarActions();

let overview = null;

async function loadReports() {
  const res = await apiFetch("/api/admin/reports?status=pending");
  document.getElementById("queue-expectation").textContent =
    `${res.responseExpectation} ${res.urgentResponseExpectation}`;
  const el = document.getElementById("reports-list");
  el.innerHTML = (res.reports || []).length
    ? res.reports.map((r) => `
        <div class="card stack" style="background:var(--bg);">
          <div class="nav-actions" style="justify-content:space-between;">
            <strong>${escapeHtml(r.targetType)} report (${escapeHtml(r.category)})</strong>
            <span class="badge">${escapeHtml(r.priority)}${r.responseDueAt ? `, due ${escapeHtml(String(r.responseDueAt).slice(0, 10))}` : ""}</span>
          </div>
          <small>${escapeHtml(r.uniId || "")} • ${escapeHtml(r.source)} • ${escapeHtml(String(r.createdAt || "").slice(0, 10))}</small>
          ${r.excerpt ? `<p class="status-text">${escapeHtml(r.excerpt)}</p>` : ""}
          ${r.details ? `<p class="status-text">${escapeHtml(r.details)}</p>` : ""}
          <div class="nav-actions">
            ${["dismiss", "remove_content", "warn", "restrict_sharing"].map((action) => `
              <button class="btn ${action === "remove_content" ? "btn-danger" : "btn-secondary"}" data-resolve="${escapeHtml(r.id)}" data-action="${escapeHtml(action)}" aria-label="${escapeHtml(action.replaceAll("_", " "))} for ${escapeHtml(r.targetType)} report (${escapeHtml(r.category)})">
                ${escapeHtml(action.replaceAll("_", " "))}
              </button>`).join("")}
          </div>
        </div>`).join("")
    : `<p class="status-text">Queue is clear. Escalations and student reports will appear here.</p>`;
  el.querySelectorAll("[data-resolve]").forEach((b) =>
    b.addEventListener("click", async () => {
      const note = window.prompt("Resolution note (optional):", "") || "";
      try {
        const out = await apiFetch(`/api/admin/reports/${encodeURIComponent(b.dataset.resolve)}/resolve`, {
          method: "POST", body: JSON.stringify({ action: b.dataset.action, note }),
        });
        showToast(out.report.resolution.outcome, "success");
        await loadAll();
      } catch (err) { showToast(err.message, "error"); }
    }));
}

async function loadCrAdmin() {
  const [claimsResult, staleResult] = await Promise.allSettled([
    apiFetch("/api/admin/cr/claims"),
    apiFetch("/api/admin/cr/stale"),
  ]);
  if (claimsResult.status === "rejected" && staleResult.status === "rejected") {
    throw claimsResult.reason;
  }
  const claimsRes = claimsResult.status === "fulfilled" ? claimsResult.value : { claims: [] };
  const staleRes = staleResult.status === "fulfilled" ? staleResult.value : { stale: [], legacyRoleOnly: [] };
  const el = document.getElementById("cr-admin");
  el.innerHTML = `
    <h3>Pending claims</h3>
    ${(claimsRes.claims || []).length
      ? claimsRes.claims.map((c) => `
          <div class="nav-actions" style="justify-content:space-between;">
            <span>${escapeHtml(c.claimantName)} for ${escapeHtml(c.cohortId)} (${escapeHtml(c.uniId)}), ${c.approvals} of ${c.approvalsRequired} approvals</span>
            <span class="nav-actions">
              <button class="btn btn-primary" data-cr-approve="${escapeHtml(c.id)}" aria-label="Approve CR claim by ${escapeHtml(c.claimantName)} for ${escapeHtml(c.cohortId)}">Approve</button>
              <button class="btn btn-ghost" data-cr-reject="${escapeHtml(c.id)}" aria-label="Reject CR claim by ${escapeHtml(c.claimantName)} for ${escapeHtml(c.cohortId)}">Reject</button>
            </span>
          </div>`).join("")
      : `<p class="status-text">No pending CR claims.</p>`}
    <h3>Stale CR review</h3>
    ${(staleRes.stale || []).length
      ? staleRes.stale.map((s) => `<p class="status-text">${escapeHtml(s.cohortId)} (${escapeHtml(s.uniId)}), CR ${escapeHtml(s.crName || s.crUid || "")}: ${escapeHtml(s.reasons.join("; "))}</p>`).join("")
      : `<p class="status-text">No stale CR assignments.</p>`}
    ${(staleRes.legacyRoleOnly || []).map((s) => `<p class="status-text">Legacy label: ${escapeHtml(s.name || s.uid)} (${escapeHtml(s.uniId || "")}) - ${escapeHtml(s.reason)}</p>`).join("")}`;
  el.querySelectorAll("[data-cr-approve]").forEach((b) =>
    b.addEventListener("click", async () => {
      try {
        await apiFetch(`/api/admin/cr/claims/${encodeURIComponent(b.dataset.crApprove)}/approve`, { method: "POST" });
        showToast("CR claim approved", "success");
        await loadAll();
      } catch (err) { showToast(err.message, "error"); }
    }));
  el.querySelectorAll("[data-cr-reject]").forEach((b) =>
    b.addEventListener("click", async () => {
      try {
        await apiFetch(`/api/admin/cr/claims/${encodeURIComponent(b.dataset.crReject)}/reject`, { method: "POST" });
        await loadAll();
      } catch (err) { showToast(err.message, "error"); }
    }));
}

async function loadLaunch() {
  const el = document.getElementById("launch-list");
  el.innerHTML = (overview.universities || []).map((u) => {
    const items = u.launchChecklist.items || {};
    return `
      <div class="card stack" style="background:var(--bg);">
        <div class="nav-actions" style="justify-content:space-between;">
          <strong>${escapeHtml(u.name || u.id)}</strong>
          <span class="badge">${escapeHtml(u.pilotStatus)}</span>
        </div>
        <small>${escapeHtml(u.launchChecklist.courseCount)} course(s), ${escapeHtml(u.launchChecklist.sectionCount)} section(s), ${escapeHtml(u.launchChecklist.sectionsWithCr)} with CR</small>
        <ul>
          ${Object.entries(items).map(([key, done]) => `<li>${done ? "Done" : "Missing"}: ${escapeHtml(key)}</li>`).join("")}
        </ul>
        <div class="nav-actions">
          ${[["quotaWatch", "Quota watch"], ["seedMaterial", "Seed material"], ["privacyTermsReviewed", "Privacy and terms reviewed"]].map(([key, label]) => `
            <label><input type="checkbox" data-launch-uni="${escapeHtml(u.id)}" data-launch-key="${escapeHtml(key)}" ${items[key] ? "checked" : ""} aria-label="${escapeHtml(label)} for ${escapeHtml(u.name || u.id)}" /> ${escapeHtml(label)}</label>`).join("")}
          <select class="select" data-pilot-uni="${escapeHtml(u.id)}" aria-label="Pilot status for ${escapeHtml(u.name || u.id)}">
            ${["opening_soon", "live", "paused"].map((status) => `<option value="${escapeHtml(status)}" ${u.pilotStatus === status ? "selected" : ""}>${escapeHtml(status.replaceAll("_", " "))}</option>`).join("")}
          </select>
        </div>
      </div>`;
  }).join("") || `<p class="status-text">No universities in your admin scope.</p>`;
  el.querySelectorAll("[data-launch-key]").forEach((box) =>
    box.addEventListener("change", async () => {
      try {
        await apiFetch(`/api/admin/universities/${encodeURIComponent(box.dataset.launchUni)}/launch-checklist`, {
          method: "PATCH", body: JSON.stringify({ checklist: { [box.dataset.launchKey]: box.checked } }),
        });
        showToast("Launch checklist saved", "success");
        await loadAll();
      } catch (err) {
        box.checked = !box.checked;
        showToast(err.message, "error");
      }
    }));
  el.querySelectorAll("[data-pilot-uni]").forEach((select) =>
    select.addEventListener("change", async () => {
      try {
        await apiFetch(`/api/admin/universities/${encodeURIComponent(select.dataset.pilotUni)}/launch-checklist`, {
          method: "PATCH", body: JSON.stringify({ pilotStatus: select.value }),
        });
        showToast("Pilot status saved", "success");
        await loadAll();
      } catch (err) { showToast(err.message, "error"); await loadAll(); }
    }));
}

async function loadAudit() {
  const res = await apiFetch("/api/admin/audit?limit=50");
  document.getElementById("audit-list").innerHTML = (res.entries || []).length
    ? res.entries.map((e) => `<p class="status-text">${escapeHtml(String(e.createdAt || "").slice(0, 19))} • ${escapeHtml(e.action)} • ${escapeHtml(e.targetType || "")} ${escapeHtml(e.targetId || "")} • by ${escapeHtml(e.actorUid)}</p>`).join("")
    : `<p class="status-text">No audit entries yet.</p>`;
}

async function loadCatalog(uniId) {
  const res = await apiFetch(`/api/admin/universities/${encodeURIComponent(uniId)}/catalog`);
  document.getElementById("catalog-list").innerHTML = `
    <h3>Courses (${escapeHtml(res.courses.length)})</h3>
    ${res.courses.map((c) => `<p class="status-text">${escapeHtml(c.code)} ${escapeHtml(c.title)}${c.active === false ? " (inactive)" : ""}</p>`).join("")}
    <h3>Sections (${escapeHtml(res.sections.length)})</h3>
    ${res.sections.map((s) => `<p class="status-text">${escapeHtml(s.id)} • ${escapeHtml(s.memberCount)} member(s) • CR: ${escapeHtml(s.crName || "none")}${s.archived ? " • archived" : ""}</p>`).join("")}`;
}

async function loadAll() {
  overview = await apiFetch("/api/admin/overview");
  document.getElementById("admin-status").innerHTML =
    `<p class="status-text">Scope: ${escapeHtml(overview.scope.scope)}${overview.scope.uniId ? ` (${escapeHtml(overview.scope.uniId)})` : ""}. ${escapeHtml(overview.pendingReports)} pending report(s).</p>`;
  const panels = [
    ["reports-list", "moderation queue", loadReports()],
    ["cr-admin", "CR claims", loadCrAdmin()],
    ["launch-list", "launch checklist", loadLaunch()],
    ["audit-list", "audit log", loadAudit()],
  ];
  const results = await Promise.allSettled(panels.map(([, , promise]) => promise));
  results.forEach((result, i) => {
    if (result.status === "rejected") {
      const [id, label] = panels[i];
      document.getElementById(id).innerHTML =
        `<p class="status-text status-error">Could not load ${escapeHtml(label)}: ${escapeHtml(result.reason?.message || "request failed")}. Reload to try again.</p>`;
    }
  });
}

async function init() {
  const ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;
  try {
    await loadAll();
  } catch (err) {
    document.getElementById("admin-status").innerHTML =
      `<p class="status-text">Admin access denied. This surface is for authorized lockedin admins only.</p>`;
    return;
  }
  document.getElementById("catalog-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try { await loadCatalog(document.getElementById("catalog-uni").value.trim()); }
    catch (err) { showToast(err.message, "error"); }
  });
  document.getElementById("course-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const uniId = document.getElementById("catalog-uni").value.trim();
    if (!uniId) { showToast("Load a university catalog first.", "error"); return; }
    try {
    await apiFetch(`/api/admin/universities/${encodeURIComponent(uniId)}/courses`, {
      method: "POST",
      body: JSON.stringify({
        code: document.getElementById("course-code").value.trim(),
        title: document.getElementById("course-title").value.trim(),
      }),
    });
    showToast("Course saved", "success");
    await loadCatalog(uniId);
    await loadAll();
    } catch (err) { showToast(err.message, "error"); }
  });
  document.getElementById("section-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const uniId = document.getElementById("catalog-uni").value.trim();
    if (!uniId) { showToast("Load a university catalog first.", "error"); return; }
    try {
    await apiFetch(`/api/admin/universities/${encodeURIComponent(uniId)}/sections`, {
      method: "POST",
      body: JSON.stringify({
        name: document.getElementById("section-name").value.trim(),
        courseId: document.getElementById("section-course").value.trim(),
      }),
    });
    showToast("Section saved", "success");
    await loadCatalog(uniId);
    await loadAll();
    } catch (err) { showToast(err.message, "error"); }
  });
  document.getElementById("cr-override-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/admin/cr", {
        method: "POST",
        body: JSON.stringify({
          uniId: document.getElementById("cr-uni").value.trim(),
          cohortId: document.getElementById("cr-cohort").value.trim(),
          crUid: document.getElementById("cr-uid").value.trim() || null,
          reason: "Admin surface",
        }),
      });
      showToast("CR assignment saved", "success");
      await loadAll();
    } catch (err) { showToast(err.message, "error"); }
  });
}

init().catch(reportAsyncError);
