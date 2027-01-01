import { apiFetch } from "../lib/api.js?v=20270101-2";
import { requireAuth } from "../lib/guard.js?v=20270101-2";
import { bindTopbarActions, createEl, createOption, initTheme, reportAsyncError, showToast } from "../lib/ui.js?v=20270101-2";

initTheme();
bindTopbarActions();

let overview = null;
let activeAdminTab = "overview";
const loadedAdminTabs = new Set();

function statusText(text, className = "status-text") {
  return createEl("p", { className, text });
}

// "1 user" / "5 users"; pass pluralForm for irregular nouns (activity).
function plural(count, singular, pluralForm = `${singular}s`) {
  return `${formatNumber(count)} ${Number(count) === 1 ? singular : pluralForm}`;
}
function verbFor(count, singular, pluralForm) {
  return Number(count) === 1 ? singular : pluralForm;
}

async function loadReports() {
  const res = await apiFetch("/api/admin/reports?status=pending");
  document.getElementById("queue-expectation").textContent =
    res.queueExpectation || res.responseExpectation || "";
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
              text: `${c.claimantName} for ${c.cohortId} (${c.uniId}), ${c.approvals} of ${plural(c.approvalsRequired, "approval")}`,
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
            text: `${plural(u.launchChecklist.courseCount, "course")}, ${plural(u.launchChecklist.selectableSectionCount ?? 0, "selectable cohort section")}, ${plural(u.launchChecklist.courseSectionCount ?? u.launchChecklist.sectionCount ?? 0, "course section")}, ${plural(u.launchChecklist.sectionsWithCr, "course section")} with CR`,
          }),
          createEl("ul", {}, Object.entries(items).map(([key, done]) =>
            createEl("li", { text: `${done ? "Done" : "Missing"}: ${({
              catalogSeeded: "Course catalog seeded",
              sectionsSeeded: "Selectable or course sections seeded",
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
    createEl("h3", { text: `Selectable cohort sections (${(res.sectionCatalog || []).length})` }),
    ...(res.sectionCatalog || []).map((c) => statusText(
      `${c.id}${c.active === false ? " (inactive)" : ""}`
    )),
    createEl("h3", { text: `Course sections (${res.sections.length})` }),
    ...res.sections.map((s) => statusText(
      `${s.id} • ${plural(s.memberCount, "member")} • CR: ${s.crName || "none"}${s.archived ? " • archived" : ""}`
    ))
  );
}

const ADMIN_TAB_LOADERS = {
  overview: [["kpi-grid", "overview", () => loadDashboard()], ["launch-list", "launch checklist", () => loadLaunch()]],
  users: [["users-list", "users", () => loadUsers()]],
  activity: [["activity-list", "activity", () => loadActivity()], ["audit-list", "audit log", () => loadAudit()]],
  content: [["content-kpis", "content", () => loadContent()]],
  moderation: [["reports-list", "moderation queue", () => loadReports()], ["cr-admin", "CR claims", () => loadCrAdmin()]],
  feedback: [["feedback-list", "feedback", () => loadFeedback()]],
  waitlist: [["waitlist-list", "waitlist", () => loadWaitlist()]],
  catalog: [],
  system: [["jobs-list", "background jobs", () => loadJobs()]],
};

async function loadAdminTab(tab, { force = false } = {}) {
  if (!force && loadedAdminTabs.has(tab)) return;
  const panels = ADMIN_TAB_LOADERS[tab] || [];
  const results = await Promise.allSettled(panels.map(([, , load]) => load()));
  let ok = true;
  results.forEach((result, i) => {
    if (result.status === "rejected") {
      ok = false;
      const [id, label] = panels[i];
      document.getElementById(id).replaceChildren(statusText(
        `Could not load ${label}: ${result.reason?.message || "request failed"}. Reload to try again.`,
        "status-text status-error"
      ));
    }
  });
  if (ok) loadedAdminTabs.add(tab);
}

async function loadAll() {
  // Lazy by tab: opening Admin loads only Overview. Other tabs load on
  // first click, so an admin visit no longer scans every collection.
  overview = await apiFetch("/api/admin/overview");
  document.getElementById("admin-status").replaceChildren(statusText(
    `Scope: ${overview.scope.scope}${overview.scope.uniId ? ` (${overview.scope.uniId})` : ""}. ${plural(overview.pendingReports, "pending report")}.`
  ));
  loadedAdminTabs.delete(activeAdminTab);
  await loadAdminTab(activeAdminTab, { force: true });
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
    document.querySelectorAll("[data-admin-panel]").forEach((panel) => { panel.hidden = true; });
    document.querySelector(".admin-tabs")?.setAttribute("hidden", "");
    return;
  }
  bindAdminTabs();
  document.getElementById("catalog-uni").value = selectedUni() || "dawood-uet";
  document.getElementById("cr-uni").value = selectedUni() || "dawood-uet";
  document.getElementById("admin-refresh").addEventListener("click", async () => {
    try { await loadAll(); showToast("Admin data refreshed", "success"); }
    catch (err) { showToast(err.message, "error"); }
  });
  document.getElementById("waitlist-filter-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    try { await loadWaitlist(); } catch (err) { showToast(err.message, "error"); }
  });
  document.getElementById("admin-uni-filter").addEventListener("change", async () => {
    document.getElementById("catalog-uni").value = selectedUni();
    document.getElementById("cr-uni").value = selectedUni();
    try { await loadAll(); } catch (err) { showToast(err.message, "error"); }
  });
  document.getElementById("users-filter-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try { await loadUsers(); } catch (err) { showToast(err.message, "error"); }
  });
  document.getElementById("activity-filter-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try { await loadActivity(); } catch (err) { showToast(err.message, "error"); }
  });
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

// ---------------------------------------------------------- advanced dashboard
let dashboardData = null;
let usersData = null;

function selectedUni() {
  return document.getElementById("admin-uni-filter")?.value || "";
}
function uniQuery() {
  const uni = selectedUni();
  return uni ? `?uniId=${encodeURIComponent(uni)}` : "";
}
function formatNumber(value) {
  return new Intl.NumberFormat("en-PK").format(Number(value || 0));
}
function formatBytes(bytes) {
  const value = Number(bytes || 0);
  if (value < 1024) return `${value} B`;
  if (value < 1024 ** 2) return `${(value / 1024).toFixed(1)} KB`;
  if (value < 1024 ** 3) return `${(value / 1024 ** 2).toFixed(1)} MB`;
  return `${(value / 1024 ** 3).toFixed(2)} GB`;
}
function formatDate(value) {
  if (!value) return "Not recorded";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value).slice(0, 10) : date.toLocaleString("en-PK", { dateStyle: "medium", timeStyle: "short" });
}
function emptyState(text) {
  return createEl("div", { className: "admin-empty", text });
}
function kpi(value, label, help) {
  return createEl("div", { className: "admin-kpi", attrs: { title: help } }, [
    createEl("strong", { text: typeof value === "number" ? formatNumber(value) : String(value) }),
    createEl("span", { text: label }),
    createEl("small", { text: help }),
  ]);
}
function renderBars(id, rows, emptyText) {
  const el = document.getElementById(id);
  if (!rows?.length) { el.replaceChildren(emptyState(emptyText)); return; }
  const max = Math.max(...rows.map((r) => r.count), 1);
  el.replaceChildren(...rows.slice(0, 12).map((row) => createEl("div", { className: "admin-bar-row" }, [
    createEl("span", { text: String(row.label) }),
    createEl("div", { className: "admin-bar-track" }, [
      createEl("div", { className: "admin-bar-fill", style: { width: `${Math.max(3, row.count / max * 100)}%` } }),
    ]),
    createEl("strong", { text: formatNumber(row.count) }),
  ])));
}
function renderDashboard() {
  const s = dashboardData.summary;
  document.getElementById("overview-updated").textContent = `Updated ${formatDate(dashboardData.generatedAt)}`;
  document.getElementById("kpi-grid").replaceChildren(
    kpi(s.users, "Total users", `${plural(s.onboardedUsers, "user")} ${verbFor(s.onboardedUsers, "has", "have")} completed setup.`),
    kpi(s.activeToday, "Active today", "Students active in the app today."),
    kpi(s.active7d, "Active last 7 days", "Students active in the last 7 days."),
    kpi(s.newUsers7d, "New users, 7 days", "Students who joined in the last 7 days."),
    kpi(s.vaultItems, "Vault files", `${plural(s.sharedItems, "file")} ${verbFor(s.sharedItems, "is", "are")} shared with a section or the university.`),
    kpi(formatBytes(s.storageBytes), "Storage used", "Estimated total size of uploaded files, including duplicates."),
    kpi(s.deadlines, "Deadlines", "Deadlines added in Calendar."),
    kpi(s.pendingReports, "Reports to review", "Reports waiting in the moderation queue."),
    kpi(s.pendingCrClaims, "CR claims pending", "Pending requests to become CR."),
    kpi(s.newFeedback, "New feedback", "New issue or suggestion reports from students."),
    kpi(s.byokConnected, "Own AI key connected", `${plural(s.byokFallback, "student")} also ${verbFor(s.byokFallback, "has", "have")} a fallback key. Keys are never shown here.`),
    kpi(s.pushSubscriptions, "Push notifications on", "Devices with a push subscription."),
  );
  const trend = dashboardData.trend14d || [];
  const maxTrend = Math.max(1, ...trend.flatMap((d) => [d.newUsers, d.activity, d.uploads]));
  document.getElementById("trend-chart").replaceChildren(...trend.map((day) => createEl("div", {
    className: "admin-trend-day",
    attrs: { title: `${day.date}: ${plural(day.newUsers, "new user")}, ${plural(day.activity, "activity", "activities")}, ${plural(day.uploads, "upload")}` },
  }, [
    createEl("div", { className: "admin-trend-bars" }, [
      createEl("div", { className: "admin-trend-bar", style: { height: `${Math.max(3, day.newUsers / maxTrend * 100)}%` } }),
      createEl("div", { className: "admin-trend-bar activity", style: { height: `${Math.max(3, day.activity / maxTrend * 100)}%` } }),
      createEl("div", { className: "admin-trend-bar uploads", style: { height: `${Math.max(3, day.uploads / maxTrend * 100)}%` } }),
    ]),
    createEl("span", { text: day.date.slice(5) }),
  ])));
  renderBars("breakdown-degree", dashboardData.breakdowns.usersByDegree, "No users with a degree yet.");
  renderBars("breakdown-semester", dashboardData.breakdowns.usersBySemester, "No semester data yet.");
  renderBars("breakdown-section", dashboardData.breakdowns.usersBySection, "No section data yet.");
  renderBars("breakdown-course", dashboardData.breakdowns.vaultByCourse, "No files uploaded yet.");
  renderBars("breakdown-visibility", dashboardData.breakdowns.vaultByVisibility, "No files yet.");
  renderBars("breakdown-agent", dashboardData.breakdowns.activityByAgent, "No AI activity in the last 7 days.");
  const system = dashboardData.system;
  document.getElementById("system-kpis").replaceChildren(
    kpi(`${system.emailToday} / ${system.emailDailyLimit || "no limit"}`, "Emails sent today", "OTP, reminder, and feedback emails. Email can pause near the limit."),
    kpi(system.emailRemaining ?? "No limit", "Emails left today", "Email quota remaining for today."),
    kpi(formatBytes(system.storageBytes), "Storage used", "Estimated total size of Vault files."),
    kpi(s.agentRunsToday, "AI activity today", "Agent runs today."),
    kpi(s.agentRuns7d, "AI activity, 7 days", "Agent runs in the last 7 days."),
    kpi(s.notifications, "Notifications created", "Notifications created in the app."),
  );
  const truncated = Object.keys(system.truncated || {});
  document.getElementById("system-notes").replaceChildren(
    truncated.length
      ? statusText(`Note: ${truncated.join(", ")} ${verbFor(truncated.length, "has", "have")} a large amount of data, so the dashboard scanned up to a safe limit. Numbers cover that limit.`, "status-text status-error")
      : statusText("All data was scanned. No safe limit was reached.", "status-text status-ok")
  );
}
async function loadDashboard() {
  dashboardData = await apiFetch(`/api/admin/dashboard${uniQuery()}`);
  renderDashboard();
}
function fillSelect(id, rows, allLabel) {
  const select = document.getElementById(id);
  const current = select.value;
  select.replaceChildren(createOption("", allLabel, !current), ...(rows || []).map((row) =>
    createOption(String(row.label), `${row.label} (${row.count})`, current === String(row.label))));
}
async function loadUsers() {
  const params = new URLSearchParams();
  if (selectedUni()) params.set("uniId", selectedUni());
  const q = document.getElementById("users-q").value.trim();
  const degree = document.getElementById("users-degree").value;
  const semester = document.getElementById("users-semester").value;
  const section = document.getElementById("users-section").value.trim();
  const role = document.getElementById("users-role").value;
  if (q) params.set("q", q);
  if (degree) params.set("degree", degree);
  if (semester) params.set("semester", semester);
  if (section) params.set("section", section);
  if (role) params.set("role", role);
  usersData = await apiFetch(`/api/admin/users?${params.toString()}`);
  fillSelect("users-degree", usersData.facets.degrees, "All degrees");
  fillSelect("users-semester", usersData.facets.semesters, "All semesters");
  document.getElementById("users-count").textContent = `${plural(usersData.total, "user")} found`;
  const el = document.getElementById("users-list");
  if (!usersData.users.length) {
    el.replaceChildren(emptyState("No user matched this search. Clear the search and try again."));
    return;
  }
  const table = createEl("table", { className: "admin-table" });
  const head = createEl("thead", {}, [createEl("tr", {}, ["Student", "Degree / section", "Role", "Joined", "Last active", "Files", "Own AI key", "Actions"].map((label) => createEl("th", { text: label })))]);
  const body = createEl("tbody");
  for (const user of usersData.users) {
    const roleSelect = createEl("select", { className: "select", dataset: { userRole: user.uid }, attrs: { "aria-label": `Role for ${user.name}` } },
      [["student", "Student"], ["university_admin", "University admin"], ["platform_admin", "Platform admin"]].map(([value, label]) => createOption(value, label, user.role === value)));
    const sharingBtn = createEl("button", {
      className: "btn btn-secondary", type: "button",
      text: user.sharingRestricted ? "Allow sharing" : "Restrict sharing",
      dataset: { userSharing: user.uid, restricted: String(!user.sharingRestricted), name: user.name },
    });
    body.append(createEl("tr", {}, [
      createEl("td", {}, [createEl("div", { className: "admin-user-name", text: user.name }), createEl("div", { className: "admin-muted", text: user.email || user.uid })]),
      createEl("td", { text: `${user.degree || "No degree"} • Semester ${user.semester || "-"} • ${user.section}` }),
      createEl("td", {}, [createEl("span", { className: "badge", text: user.role.replaceAll("_", " ") }), user.isCr ? createEl("span", { className: "badge", text: "CR" }) : null, !user.onboarded ? createEl("div", { className: "admin-muted", text: "Setup incomplete" }) : null]),
      createEl("td", { text: formatDate(user.joinedAt) }),
      createEl("td", {}, [createEl("div", { text: formatDate(user.lastActivityAt) }), createEl("div", { className: "admin-muted", text: plural(user.activityCount, "activity", "activities") })]),
      createEl("td", { text: `${user.vaultCount} total, ${user.sharedCount} shared` }),
      createEl("td", { text: user.byok.connected ? `Connected (${user.byok.providers.join(", ") || "provider hidden"})` : "Not connected" }),
      createEl("td", {}, [createEl("div", { className: "admin-actions" }, [roleSelect, sharingBtn])]),
    ]));
  }
  table.append(head, body);
  el.replaceChildren(createEl("div", { className: "admin-table-wrap" }, [table]));
  el.querySelectorAll("[data-user-role]").forEach((select) => select.addEventListener("change", async () => {
    if (!window.confirm(`Change this role? This user will become ${select.value.replaceAll("_", " ")}.`)) { await loadUsers(); return; }
    try {
      await apiFetch(`/api/admin/users/${encodeURIComponent(select.dataset.userRole)}`, { method: "PATCH", body: JSON.stringify({ role: select.value, reason: "Admin dashboard" }) });
      showToast("Role saved", "success"); await loadAll();
    } catch (err) { showToast(err.message, "error"); await loadUsers(); }
  }));
  el.querySelectorAll("[data-user-sharing]").forEach((button) => button.addEventListener("click", async () => {
    const restrict = button.dataset.restricted === "true";
    if (!window.confirm(restrict ? `Restrict sharing for ${button.dataset.name}?` : `Allow sharing again for ${button.dataset.name}?`)) return;
    try {
      await apiFetch(`/api/admin/users/${encodeURIComponent(button.dataset.userSharing)}`, { method: "PATCH", body: JSON.stringify({ sharingRestricted: restrict, reason: "Admin dashboard" }) });
      showToast("Sharing setting saved", "success"); await loadAll();
    } catch (err) { showToast(err.message, "error"); }
  }));
}
async function loadActivity() {
  const params = new URLSearchParams({ kind: document.getElementById("activity-kind").value, days: document.getElementById("activity-days").value, limit: "50" });
  if (selectedUni()) params.set("uniId", selectedUni());
  const q = document.getElementById("activity-q").value.trim();
  if (q) params.set("q", q);
  const res = await apiFetch(`/api/admin/activity?${params.toString()}`);
  document.getElementById("activity-count").textContent = `Showing ${res.activity.length} of ${plural(res.total, "activity item")}`;
  const el = document.getElementById("activity-list");
  if (!res.activity.length) { el.replaceChildren(emptyState("No activity found in this period. Widen the time range or clear the search.")); return; }
  el.replaceChildren(...res.activity.map((item) => createEl("div", { className: "admin-list-row" }, [
    createEl("div", {}, [
      createEl("strong", { text: item.title || item.type }),
      createEl("div", { className: "admin-muted", text: `${item.actorName} • ${item.type} • ${item.status}` }),
      item.summary ? createEl("div", { className: "admin-muted", text: item.summary }) : null,
    ]),
    createEl("span", { className: "badge", text: formatDate(item.createdAt) }),
  ])));
}
function simpleRows(id, rows, title, meta, emptyText) {
  const el = document.getElementById(id);
  if (!rows?.length) { el.replaceChildren(emptyState(emptyText)); return; }
  el.replaceChildren(...rows.map((row) => createEl("div", { className: "admin-list-row" }, [
    createEl("div", {}, [createEl("strong", { text: title(row) }), createEl("div", { className: "admin-muted", text: meta(row) })]),
    createEl("span", { className: "badge", text: formatDate(row.createdAt) }),
  ])));
}
async function loadContent() {
  const res = await apiFetch(`/api/admin/content${uniQuery()}`);
  const c = res.counts;
  document.getElementById("content-kpis").replaceChildren(
    kpi(c.vaultItems, "Files and notes", "Total items in the Vault."),
    kpi(c.deadlines, "Deadlines", "Calendar deadlines."),
    kpi(c.groups, "Groups", "Study/project groups."),
    kpi(c.posts, "Posts", "Feed posts."),
    kpi(c.rooms, "Study rooms", "Live or older rooms."),
    kpi(c.messageThreads, "Message threads", "Direct message conversations."),
  );
  simpleRows("content-vault", res.recentVault, (r) => r.title || "Untitled file", (r) => `${r.courseCode || "Unsorted"} • ${r.visibility || "private"} • ${r.ownerName || "Unknown student"} • ${formatBytes(r.sizeBytes)}`, "No files uploaded yet.");
  simpleRows("content-deadlines", res.recentDeadlines, (r) => r.title || "Deadline", (r) => `${r.courseCode || "Course not set"} • due ${formatDate(r.dueAt)} • ${r.status || "status not set"}`, "No deadlines added yet.");
  simpleRows("content-groups", res.recentGroups, (r) => r.name || r.title || "Group", (r) => r.archived ? "Closed" : "Open", "No groups created yet.");
  simpleRows("content-posts", res.recentPosts, (r) => r.title || r.body || r.text || "Post", (r) => r.ownerName || "Student post", "No posts yet.");
  simpleRows("content-rooms", res.recentRooms, (r) => r.name || r.title || "Study room", (r) => r.archived ? "Closed" : (r.topic || "Open room"), "No study rooms created yet.");
  renderBars("content-courses", res.vaultByCourse, "No files uploaded yet.");
}
async function loadFeedback() {
  const res = await apiFetch("/api/admin/feedback");
  const rows = (res.feedback || []).filter((r) => !selectedUni() || r.uniId === selectedUni());
  document.getElementById("feedback-count").textContent = plural(rows.length, "report");
  const el = document.getElementById("feedback-list");
  if (!rows.length) { el.replaceChildren(emptyState("No feedback yet. When a student sends a report, it will appear here.")); return; }
  el.replaceChildren(...rows.map((r) => createEl("div", { className: "card stack", style: { background: "var(--bg)" } }, [
    createEl("div", { className: "admin-section-head" }, [createEl("strong", { text: `${r.type || "feedback"}: ${r.name || r.email || "Student"}` }), createEl("span", { className: "badge", text: formatDate(r.createdAt) })]),
    statusText(r.message || ""),
    createEl("small", { text: `${r.email || ""} • ${r.degree || ""} semester ${r.semester || "-"} section ${r.sectionName || "-"} • page ${r.page || "-"} • email ${r.emailStatus || "unknown"}` }),
  ])));
}

async function loadWaitlist() {
  const q = document.getElementById("waitlist-q")?.value?.trim() || "";
  const params = new URLSearchParams();
  if (q) params.set("q", q);
  const res = await apiFetch(`/api/admin/waitlist?${params.toString()}`);
  document.getElementById("waitlist-count").textContent = plural(res.total, "student");
  const counts = Object.entries(res.countsByUniversity || {});
  document.getElementById("waitlist-summary").replaceChildren(
    ...(counts.length
      ? counts.map(([uniId, count]) => statusText(`${uniId}: ${plural(count, "student")} waiting`))
      : [emptyState("No students are waiting yet. They will appear here after verifying a non-live university email.")])
  );
  const el = document.getElementById("waitlist-list");
  if (!res.waitlist?.length) { el.replaceChildren(emptyState("No waitlisted students match this view.")); return; }
  el.replaceChildren(...res.waitlist.map((r) => createEl("div", { className: "admin-list-row" }, [
    createEl("div", {}, [
      createEl("strong", { text: r.email || "Student" }),
      createEl("div", { className: "admin-muted", text: `${r.uniName || r.uniId || ""} - ${r.status || "waiting"}${r.notifiedAt ? ` - emailed ${formatDate(r.notifiedAt)}` : ""}` }),
    ]),
    createEl("span", { className: "badge", text: formatDate(r.joinedAt) }),
  ])));
}
async function loadJobs() {
  const el = document.getElementById("jobs-list");
  try {
    const res = await apiFetch("/api/admin/jobs?limit=50");
    if (!res.runs?.length) { el.replaceChildren(emptyState("No background job records yet. They will appear after the first scheduled job runs.")); return; }
    el.replaceChildren(...res.runs.map((job) => createEl("div", { className: "admin-list-row" }, [
      createEl("div", {}, [createEl("strong", { text: job.job || job.name || job.id }), createEl("div", { className: "admin-muted", text: `${job.status || "unknown"} • processed ${job.processedUsers ?? "-"} • failed ${job.failedUsers ?? "-"} • skipped ${job.skippedUsers ?? "-"}` }), ...(job.failures || []).map((f) => createEl("div", { className: "admin-muted", text: `Failed: ${f.rollPrefix || f.uid} (${f.errorType}: ${f.error})` }))]),
      createEl("span", { className: "badge", text: formatDate(job.startedAt) }),
    ])));
  } catch (err) {
    el.replaceChildren(emptyState(`Jobs are visible to platform admins only. ${err.message}`));
  }
}
function bindAdminTabs() {
  document.querySelectorAll("[data-admin-tab]").forEach((button) => button.addEventListener("click", () => {
    activeAdminTab = button.dataset.adminTab;
    document.querySelectorAll("[data-admin-tab]").forEach((tab) => tab.setAttribute("aria-selected", String(tab === button)));
    document.querySelectorAll("[data-admin-panel]").forEach((panel) => { panel.hidden = panel.dataset.adminPanel !== button.dataset.adminTab; });
    loadAdminTab(activeAdminTab).catch(reportAsyncError);
  }));
}
