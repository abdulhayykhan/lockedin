import { apiFetch } from "../lib/api.js?v=20261218-6";
import { requireAuth } from "../lib/guard.js?v=20261218-6";
import { bindTopbarActions, createEl, createOption, initTheme, reportAsyncError, showToast } from "../lib/ui.js?v=20261218-6";

initTheme();
bindTopbarActions();

let overview = null;

function statusText(text, className = "status-text") {
  return createEl("p", { className, text });
}

async function loadReports() {
  const res = await apiFetch("/api/admin/reports?status=pending");
  document.getElementById("queue-expectation").textContent =
    `${res.responseExpectation} ${res.urgentResponseExpectation}`;
  const el = document.getElementById("reports-list");
  const reports = res.reports || [];
  if (!reports.length) {
    el.replaceChildren(statusText("Queue is clear. Escalations and student reports will appear here."));
  } else {
    el.replaceChildren(...reports.map((r) => createEl(
      "div",
      { className: "card stack", style: { background: "var(--bg)" } },
      [
        createEl("div", { className: "nav-actions", style: { justifyContent: "space-between" } }, [
          createEl("strong", { text: `${r.targetType} report (${r.category})` }),
          createEl("span", {
            className: "badge",
            text: `${r.priority}${r.responseDueAt ? `, due ${String(r.responseDueAt).slice(0, 10)}` : ""}`,
          }),
        ]),
        createEl("small", {
          text: `${r.uniId || ""} • ${r.source} • ${String(r.createdAt || "").slice(0, 10)}`,
        }),
        r.excerpt ? statusText(r.excerpt) : null,
        r.details ? statusText(r.details) : null,
        createEl("div", { className: "nav-actions" },
          ["dismiss", "remove_content", "warn", "restrict_sharing"].map((action) => {
            const label = action.replaceAll("_", " ");
            return createEl("button", {
              className: `btn ${action === "remove_content" ? "btn-danger" : "btn-secondary"}`,
              text: label,
              dataset: { resolve: r.id, action },
              attrs: { "aria-label": `${label} for ${r.targetType} report (${r.category})` },
            });
          })),
      ]
    )));
  }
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
  const claims = claimsRes.claims || [];
  const stale = staleRes.stale || [];
  el.replaceChildren(
    createEl("h3", { text: "Pending claims" }),
    ...(claims.length
      ? claims.map((c) => createEl(
          "div",
          { className: "nav-actions", style: { justifyContent: "space-between" } },
          [
            createEl("span", {
              text: `${c.claimantName} for ${c.cohortId} (${c.uniId}), ${c.approvals} of ${c.approvalsRequired} approvals`,
            }),
            createEl("span", { className: "nav-actions" }, [
              createEl("button", {
                className: "btn btn-primary",
                text: "Approve",
                dataset: { crApprove: c.id },
                attrs: { "aria-label": `Approve CR claim by ${c.claimantName} for ${c.cohortId}` },
              }),
              createEl("button", {
                className: "btn btn-ghost",
                text: "Reject",
                dataset: { crReject: c.id },
                attrs: { "aria-label": `Reject CR claim by ${c.claimantName} for ${c.cohortId}` },
              }),
            ]),
          ]
        ))
      : [statusText("No pending CR claims.")]),
    createEl("h3", { text: "Stale CR review" }),
    ...(stale.length
      ? stale.map((s) => statusText(
          `${s.cohortId} (${s.uniId}), CR ${s.crName || s.crUid || ""}: ${s.reasons.join("; ")}`
        ))
      : [statusText("No stale CR assignments.")]),
    ...(staleRes.legacyRoleOnly || []).map((s) => statusText(
      `Legacy label: ${s.name || s.uid} (${s.uniId || ""}) - ${s.reason}`
    ))
  );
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
  const universities = overview.universities || [];
  if (!universities.length) {
    el.replaceChildren(statusText("No universities in your admin scope."));
  } else {
    el.replaceChildren(...universities.map((u) => {
      const items = u.launchChecklist.items || {};
      const name = u.name || u.id;
      const pilotSelect = createEl("select", {
        className: "select",
        dataset: { pilotUni: u.id },
        attrs: { "aria-label": `Pilot status for ${name}` },
      }, ["opening_soon", "live", "paused"].map((status) =>
        createOption(status, status.replaceAll("_", " "), u.pilotStatus === status)));
      return createEl(
        "div",
        { className: "card stack", style: { background: "var(--bg)" } },
        [
          createEl("div", { className: "nav-actions", style: { justifyContent: "space-between" } }, [
            createEl("strong", { text: name }),
            createEl("span", { className: "badge", text: String(u.pilotStatus || "").replaceAll("_", " ") }),
          ]),
          createEl("small", {
            text: `${u.launchChecklist.courseCount} course(s), ${u.launchChecklist.sectionCount} section(s), ${u.launchChecklist.sectionsWithCr} with CR`,
          }),
          createEl("ul", {}, Object.entries(items).map(([key, done]) =>
            createEl("li", { text: `${done ? "Done" : "Missing"}: ${({
              catalogSeeded: "Course catalog seeded",
              sectionsSeeded: "Sections seeded",
              crAssigned: "CR assigned",
              moderationOwnerNamed: "Moderation owner named",
              supportContactNamed: "Support contact named",
              quotaWatch: "Quota watch",
              seedMaterial: "Seed material",
              privacyTermsReviewed: "Privacy and terms reviewed",
            })[key] || key}` }))),
          createEl("div", { className: "nav-actions" }, [
            ...[["quotaWatch", "Quota watch"], ["seedMaterial", "Seed material"], ["privacyTermsReviewed", "Privacy and terms reviewed"]]
              .map(([key, label]) => {
                const box = createEl("input", {
                  dataset: { launchUni: u.id, launchKey: key },
                  attrs: { type: "checkbox", "aria-label": `${label} for ${name}` },
                });
                box.checked = Boolean(items[key]);
                return createEl("label", {}, [box, ` ${label}`]);
              }),
            pilotSelect,
          ]),
        ]
      );
    }));
  }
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
  const entries = res.entries || [];
  document.getElementById("audit-list").replaceChildren(
    ...(entries.length
      ? entries.map((e) => statusText(
          `${String(e.createdAt || "").slice(0, 19)} • ${e.action} • ${e.targetType || ""} ${e.targetId || ""} • by ${e.actorUid}`
        ))
      : [statusText("No audit entries yet.")])
  );
}

async function loadCatalog(uniId) {
  const res = await apiFetch(`/api/admin/universities/${encodeURIComponent(uniId)}/catalog`);
  document.getElementById("catalog-list").replaceChildren(
    createEl("h3", { text: `Courses (${res.courses.length})` }),
    ...res.courses.map((c) => statusText(
      `${c.code} ${c.title}${c.active === false ? " (inactive)" : ""}`
    )),
    createEl("h3", { text: `Selectable sections (${(res.sectionCatalog || []).length})` }),
    ...(res.sectionCatalog || []).map((c) => statusText(
      `${c.id}${c.active === false ? " (inactive)" : ""}`
    )),
    createEl("h3", { text: `Course sections (${res.sections.length})` }),
    ...res.sections.map((s) => statusText(
      `${s.id} • ${s.memberCount} member(s) • CR: ${s.crName || "none"}${s.archived ? " • archived" : ""}`
    ))
  );
}

async function loadAll() {
  overview = await apiFetch("/api/admin/overview");
  document.getElementById("admin-status").replaceChildren(statusText(
    `Scope: ${overview.scope.scope}${overview.scope.uniId ? ` (${overview.scope.uniId})` : ""}. ${overview.pendingReports} pending report(s).`
  ));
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
      document.getElementById(id).replaceChildren(statusText(
        `Could not load ${label}: ${result.reason?.message || "request failed"}. Reload to try again.`,
        "status-text status-error"
      ));
    }
  });
}

async function init() {
  const ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;
  try {
    await loadAll();
  } catch (err) {
    document.getElementById("admin-status").replaceChildren(
      statusText("Admin access denied. This surface is for authorized lockedin admins only.")
    );
    document.querySelectorAll("main section.card").forEach((section, index) => {
      if (index > 0) section.hidden = true;
    });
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
  document.getElementById("section-catalog-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const uniId = document.getElementById("catalog-uni").value.trim();
    if (!uniId) { showToast("Load a university catalog first.", "error"); return; }
    try {
      await apiFetch(`/api/admin/universities/${encodeURIComponent(uniId)}/section-catalog`, {
        method: "POST",
        body: JSON.stringify({
          degree: document.getElementById("catalog-degree").value.trim(),
          semester: Number(document.getElementById("catalog-semester").value),
          sectionCode: document.getElementById("catalog-section-code").value.trim(),
        }),
      });
      showToast("Selectable section saved", "success");
      await loadCatalog(uniId);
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
