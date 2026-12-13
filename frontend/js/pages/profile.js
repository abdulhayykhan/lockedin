import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindTopbarActions, escapeHtml, initTheme, reportAsyncError, safeHref, showToast } from "../lib/ui.js";
import { createSectionPicker, normalizeSectionCode } from "../lib/section-picker.js";
import { renderByokPanel } from "../lib/byok.js";

initTheme();
bindTopbarActions();

const CATEGORY_LABELS = {
  deadlines: "Deadlines and reminders",
  messages: "Direct messages",
  connections: "Connections",
  section: "Section and CR",
  groups: "Groups",
  moderation: "Moderation notices",
  semester: "Semester rollover and reports",
};

let profile = null;
let rolloverPreview = null;

async function loadCr() {
  const el = document.getElementById("cr-status");
  try {
    const res = await apiFetch("/api/cr/status");
    const cohorts = res.cohorts || [];
    el.innerHTML = cohorts.length
      ? cohorts.map((c) => `
          <div class="card stack" style="background:var(--bg);">
            <strong>${escapeHtml(c.cohortId)}</strong>
            <p class="status-text">${c.crUid
              ? `CR: ${escapeHtml(c.crName || "a classmate")}${c.isCr ? " (you)" : ""}`
              : "No CR yet. Nobody becomes CR by declaring it: a claim needs 3 classmate approvals or an admin approval."}</p>
            ${(c.claims || []).map((claim) => `
              <div class="nav-actions" style="justify-content:space-between;">
                <span>${escapeHtml(claim.claimantName)} claimed CR (${escapeHtml(claim.approvals)} of ${escapeHtml(claim.approvalsRequired)})</span>
                ${claim.isMine
                  ? `<button class="btn btn-ghost" data-cr-withdraw="${escapeHtml(claim.id)}">Withdraw</button>`
                  : claim.approvedByMe
                    ? `<span class="badge">You approved</span>`
                    : `<button class="btn btn-primary" data-cr-approve="${escapeHtml(claim.id)}">Approve as CR</button>`}
              </div>`).join("")}
            <div class="nav-actions">
              ${c.canClaim ? `<button class="btn btn-secondary" data-cr-claim="${escapeHtml(c.cohortId)}">Claim CR role</button>` : ""}
              ${c.isCr ? `<button class="btn btn-ghost" data-cr-resign="${escapeHtml(c.cohortId)}">Resign as CR</button>` : ""}
              <a class="btn btn-ghost" href="section.html${c.sectionIds?.[0] ? `?section=${encodeURIComponent(c.sectionIds[0])}` : ""}">Open Section Space</a>
            </div>
          </div>`).join("")
      : `<p class="status-text">Join a section first; CR claims happen inside your own section.</p>`;
    el.querySelectorAll("[data-cr-claim]").forEach((b) =>
      b.addEventListener("click", async () => {
        try {
          await apiFetch("/api/cr/claims", { method: "POST", body: JSON.stringify({ cohortId: b.dataset.crClaim }) });
          showToast("Claim sent for classmate approval. You are not CR yet.", "success");
          await loadCr();
        } catch (err) { showToast(err.message, "error"); }
      }));
    el.querySelectorAll("[data-cr-approve]").forEach((b) =>
      b.addEventListener("click", async () => {
        try {
          const out = await apiFetch(`/api/cr/claims/${encodeURIComponent(b.dataset.crApprove)}/approve`, { method: "POST" });
          showToast(out.isCrNow ? "Approved. They are now CR." : "Approval recorded.", "success");
          await loadCr();
        } catch (err) { showToast(err.message, "error"); }
      }));
    el.querySelectorAll("[data-cr-withdraw]").forEach((b) =>
      b.addEventListener("click", async () => {
        try {
          await apiFetch(`/api/cr/claims/${encodeURIComponent(b.dataset.crWithdraw)}/withdraw`, { method: "POST" });
          await loadCr();
        } catch (err) { showToast(err.message, "error"); }
      }));
    el.querySelectorAll("[data-cr-resign]").forEach((b) =>
      b.addEventListener("click", async () => {
        if (!window.confirm("Resign as CR?")) return;
        try {
          await apiFetch("/api/cr/resign", { method: "POST", body: JSON.stringify({ cohortId: b.dataset.crResign }) });
          await loadCr();
        } catch (err) { showToast(err.message, "error"); }
      }));
  } catch (err) {
    el.innerHTML = `<p class="status-text">${escapeHtml(err.message)}</p>`;
  }
}

async function loadPasswordStatus() {
  const el = document.getElementById("password-status");
  try {
    const res = await apiFetch("/api/auth/password/status");
    el.textContent =
      res.hasPassword === true
        ? "A password is set. You can change it here."
        : res.hasPassword === false
          ? "No password yet. Set one here for faster sign-in."
          : "Set or change your password here.";
    el.textContent += ` ${res.rule || ""}`;
  } catch (err) {
    el.textContent = `Set or change your password here (at least 8 characters). Current status could not be checked: ${err.message}`;
  }
}

async function loadPreferences() {
  const res = await apiFetch("/api/notifications/preferences");
  const prefs = res.preferences;
  const el = document.getElementById("notification-prefs");
  el.innerHTML = Object.entries(prefs.categories).map(([category, channels]) => `
    <div class="nav-actions" style="justify-content:space-between;">
      <strong>${escapeHtml(CATEGORY_LABELS[category] || category)}</strong>
      <span class="nav-actions">
        ${["inApp", "email", "push"].map((channel) => `
          <label><input type="checkbox" data-pref-category="${escapeHtml(category)}" data-pref-channel="${channel}" ${channels[channel] ? "checked" : ""} />
          ${channel === "inApp" ? "In-app" : channel === "email" ? "Email" : "Push"}</label>`).join("")}
      </span>
    </div>`).join("");
  el.querySelectorAll("[data-pref-category]").forEach((box) =>
    box.addEventListener("change", async () => {
      try {
        await apiFetch("/api/notifications/preferences", {
          method: "PATCH",
          body: JSON.stringify({
            categories: { [box.dataset.prefCategory]: { [box.dataset.prefChannel]: box.checked } },
          }),
        });
        showToast("Notification preference saved", "success");
      } catch (err) {
        box.checked = !box.checked;
        showToast(err.message, "error");
      }
    }));
  document.getElementById("quiet-enabled").checked = Boolean(prefs.quietHours.enabled);
  document.getElementById("quiet-start").value = prefs.quietHours.start || "22:00";
  document.getElementById("quiet-end").value = prefs.quietHours.end || "07:00";

  const pushEl = document.getElementById("push-panel");
  if (!res.push.configured) {
    pushEl.innerHTML = `<p class="status-text">${escapeHtml(res.push.blocker || "Push is not switched on yet.")}</p>`;
  } else {
    pushEl.innerHTML = `
      <p class="status-text">Push is available. ${escapeHtml(res.push.subscriptions)} device(s) subscribed. Turn on Push per category above, then enable this device.</p>
      <div class="nav-actions">
        <button id="push-enable" class="btn btn-secondary" type="button" style="width:fit-content;">Enable push on this device</button>
        <button id="push-disable" class="btn btn-ghost" type="button" style="width:fit-content;">Disable push on this device</button>
      </div>
      <p class="status-text" id="push-device-status" aria-live="polite"></p>`;
    document.getElementById("push-disable")?.addEventListener("click", async (event) => {
      const btn = event.currentTarget;
      btn.disabled = true;
      try {
        if (!("serviceWorker" in navigator) || !("PushManager" in window)) {
          throw new Error("This browser does not support Web Push, so there is nothing to disable here.");
        }
        const registration = await navigator.serviceWorker.getRegistration("sw.js")
          || await navigator.serviceWorker.ready;
        const subscription = await registration.pushManager.getSubscription();
        if (!subscription) {
          showToast("Push is not enabled on this device", "info");
          return;
        }
        const json = subscription.toJSON();
        await apiFetch("/api/notifications/push/unsubscribe", {
          method: "POST",
          body: JSON.stringify({ endpoint: json.endpoint, keys: json.keys }),
        });
        await subscription.unsubscribe();
        showToast("Push disabled on this device", "success");
        await loadPreferences();
      } catch (err) {
        showToast(err.message, "error");
      } finally {
        btn.disabled = false;
      }
    });
    document.getElementById("push-enable")?.addEventListener("click", async () => {
      try {
        if (!("serviceWorker" in navigator) || !("PushManager" in window)) {
          throw new Error("This browser does not support Web Push.");
        }
        const permission = await Notification.requestPermission();
        if (permission !== "granted") throw new Error("Notification permission was not granted.");
        const registration = await navigator.serviceWorker.register("sw.js");
        const key = Uint8Array.from(
          atob(res.push.publicKey.replaceAll("-", "+").replaceAll("_", "/").padEnd(Math.ceil(res.push.publicKey.length / 4) * 4, "=")),
          (c) => c.charCodeAt(0)
        );
        const subscription = await registration.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: key,
        });
        const json = subscription.toJSON();
        await apiFetch("/api/notifications/push/subscribe", {
          method: "POST",
          body: JSON.stringify({ endpoint: json.endpoint, keys: json.keys }),
        });
        showToast("Push enabled on this device", "success");
        await loadPreferences();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  }
}

async function loadRollover() {
  const res = await apiFetch("/api/rollover/status");
  const el = document.getElementById("rollover-status");
  el.innerHTML = `
    <p class="status-text">You are in semester ${escapeHtml(res.semester)} section ${escapeHtml(res.sectionName || "")}.
    ${(res.archivedTerms || []).length ? `Archived terms: ${res.archivedTerms.map((t) => `semester ${escapeHtml(t.semester)}`).join(", ")}.` : ""}
    ${res.promptSuggested ? escapeHtml(res.promptReason || "") : ""}
    ${res.snoozed ? `Rollover reminder snoozed until ${escapeHtml(String(res.snoozedUntil).slice(0, 10))}.` : ""}</p>`;
  document.getElementById("roll-semester").value = (res.semester || 1) + 1;
  const undoBtn = document.getElementById("roll-undo-btn");
  undoBtn.hidden = !res.canUndo;
  if (res.canUndo) undoBtn.textContent = `Undo rollover (until ${String(res.undoUntil).slice(0, 10)})`;
}

function rolloverPayload() {
  return {
    semester: Number(document.getElementById("roll-semester").value),
    sectionName: document.getElementById("roll-section").value.trim(),
    courseIds: document.getElementById("roll-courses").value.split(",").map((s) => s.trim().toUpperCase()).filter(Boolean),
  };
}

async function loadReport() {
  const el = document.getElementById("semester-report");
  let res;
  try {
    res = await apiFetch("/api/rollover/report");
  } catch (err) {
    el.innerHTML = `<p class="status-text status-error">Could not load your semester report: ${escapeHtml(err.message)}.</p>`;
    return;
  }
  const report = res.report;
  if (!report) {
    el.innerHTML = `<p class="status-text">No semester report yet. Reports are queued and rate-aware, and publishing highlights is opt-in.</p>`;
    return;
  }
  if (report.status !== "ready") {
    el.innerHTML = `<p class="status-text">Semester ${escapeHtml(report.semester)} report is ${escapeHtml(report.status)}.</p>`;
    return;
  }
  const d = report.data || {};
  el.innerHTML = `
    <div class="card stack" style="background:var(--bg);">
      <strong>Semester ${escapeHtml(report.semester)} report</strong>
      <small>${escapeHtml(d.materialContributed ?? 0)} shared item(s), ${escapeHtml(d.upvotesEarned ?? 0)} upvote(s), ${escapeHtml(d.deadlinesConfirmed ?? 0)} of ${escapeHtml(d.deadlinesTotal ?? 0)} deadlines confirmed, ${escapeHtml(d.quizAttempts ?? 0)} quiz attempt(s).</small>
      ${(d.weakTopicsCarried || []).length ? `<small>Weak topics carried forward: ${escapeHtml(d.weakTopicsCarried.join(", "))}</small>` : ""}
      ${(d.carryForwardSuggestions || []).map((s) => `
        <div class="nav-actions" style="justify-content:space-between;">
          <a href="${escapeHtml(safeHref(s.href, "dashboard.html"))}">${escapeHtml(s.label)}</a>
          <button class="btn btn-ghost" data-dismiss-suggestion="${escapeHtml(s.id)}">Dismiss</button>
        </div>`).join("")}
      <label><input id="report-publish" type="checkbox" ${report.publishHighlights ? "checked" : ""} />
        Publish highlights on my profile (opt-in)</label>
      <label>Highlight visibility
        <select id="report-visibility" class="select">
          <option value="private" ${report.visibility === "private" ? "selected" : ""}>Only me</option>
          <option value="university" ${report.visibility === "university" ? "selected" : ""}>My university only</option>
          <option value="public" ${report.visibility === "public" ? "selected" : ""}>Everyone</option>
        </select></label>
    </div>`;
  el.querySelectorAll("[data-dismiss-suggestion]").forEach((b) =>
    b.addEventListener("click", async () => {
      try {
        await apiFetch(`/api/rollover/report/${encodeURIComponent(report.id)}`, {
          method: "PATCH", body: JSON.stringify({ dismissSuggestionId: b.dataset.dismissSuggestion }),
        });
        await loadReport();
      } catch (err) { showToast(err.message, "error"); }
    }));
  const savePublish = async () => {
    try {
      await apiFetch(`/api/rollover/report/${encodeURIComponent(report.id)}`, {
        method: "PATCH",
        body: JSON.stringify({
          publishHighlights: document.getElementById("report-publish").checked,
          visibility: document.getElementById("report-visibility").value,
        }),
      });
      showToast("Report sharing saved", "success");
    } catch (err) {
      showToast(err.message, "error");
      await loadReport();
    }
  };
  document.getElementById("report-publish")?.addEventListener("change", () => { savePublish().catch(reportAsyncError); });
  document.getElementById("report-visibility")?.addEventListener("change", () => { savePublish().catch(reportAsyncError); });
}

async function loadSafety() {
  const [blocksResult, reportsResult] = await Promise.allSettled([
    apiFetch("/api/safety/blocks"),
    apiFetch("/api/safety/reports/mine"),
  ]);
  const blocksRes = blocksResult.status === "fulfilled" ? blocksResult.value : { blocks: [] };
  const reportsRes = reportsResult.status === "fulfilled" ? reportsResult.value : { reports: [] };
  const blocksEl = document.getElementById("blocked-list");
  blocksEl.innerHTML = (blocksRes.blocks || []).length
    ? blocksRes.blocks.map((b) => `
        <div class="nav-actions" style="justify-content:space-between;">
          <span>${escapeHtml(b.name)} <small style="color:var(--muted)">${escapeHtml(b.uniName || "")}</small></span>
          <button class="btn btn-ghost" data-unblock="${escapeHtml(b.targetUid)}">Unblock</button>
        </div>`).join("")
    : `<p class="status-text">You have not blocked anyone. Blocking takes effect immediately and can be undone here.</p>`;
  if (blocksResult.status === "rejected") {
    blocksEl.innerHTML = `<p class="status-text status-error">Could not load blocked students: ${escapeHtml(blocksResult.reason?.message || "request failed")}.</p>`;
  }
  blocksEl.querySelectorAll("[data-unblock]").forEach((b) =>
    b.addEventListener("click", async () => {
      try {
        await apiFetch(`/api/safety/blocks/${encodeURIComponent(b.dataset.unblock)}`, { method: "DELETE" });
        showToast("Unblocked", "success");
        await loadSafety();
      } catch (err) { showToast(err.message, "error"); }
    }));
  const reportsEl = document.getElementById("my-reports");
  reportsEl.innerHTML = (reportsRes.reports || []).length
    ? reportsRes.reports.map((r) => `
        <p class="status-text">${escapeHtml(r.targetType)} report, ${escapeHtml(r.category)}: ${escapeHtml(r.status)}${r.responseDueAt ? `, review aimed by ${escapeHtml(String(r.responseDueAt).slice(0, 10))}` : ""}</p>`).join("")
    : reportsResult.status === "rejected"
      ? `<p class="status-text status-error">Could not load your reports: ${escapeHtml(reportsResult.reason?.message || "request failed")}.</p>`
      : `<p class="status-text">No reports yet. ${escapeHtml(reportsRes.responseExpectation || "")}</p>`;
}

async function init() {
  const ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;
  const res = await apiFetch("/api/social/profile");
  renderByokPanel(document.getElementById("byok-panel")).catch(reportAsyncError);
  profile = res.profile;
  const p = profile;
  const stats = res.stats || {};
  document.getElementById("profile-badge").textContent = `${p.uniName} • ${p.role}`;
  document.getElementById("profile-name").textContent = p.name || p.email;
  document.getElementById("profile-meta").textContent = `${p.degree} • Semester ${p.semester} • Section ${p.sectionName}`;
  document.getElementById("profile-stats").innerHTML = `
    <span class="pill">Vault items: ${escapeHtml(stats.vaultItems ?? 0)}</span>
    <span class="pill">Feed posts: ${escapeHtml(stats.posts ?? 0)}</span>
    <span class="pill">Reputation: ${escapeHtml(p.reputation ?? 0)}</span>`;
  document.getElementById("p-name").value = p.name || "";
  document.getElementById("p-skills").value = (p.skills || []).join(", ");
  document.getElementById("p-interests").value = (p.interests || []).join(", ");
  document.getElementById("p-goals").value = p.goals || "";
  document.getElementById("p-visibility").value = p.privacy?.profileVisibility || "public";
  document.getElementById("p-allow-messages").value = p.privacy?.allowMessages || "connections";
  document.getElementById("p-email-reminders").checked = p.emailDeadlineReminders === true;
  document.getElementById("p-email-conflicts").checked = p.emailConflictAlerts === true;
  document.getElementById("roll-section").value = p.sectionName || "";

  document.getElementById("profile-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const csv = (v) => v.split(",").map((s) => s.trim()).filter(Boolean);
    try {
      await apiFetch("/api/social/profile", {
        method: "PATCH",
        body: JSON.stringify({
          name: document.getElementById("p-name").value.trim(),
          skills: csv(document.getElementById("p-skills").value),
          interests: csv(document.getElementById("p-interests").value),
          goals: document.getElementById("p-goals").value.trim(),
          emailDeadlineReminders: document.getElementById("p-email-reminders").checked,
          emailConflictAlerts: document.getElementById("p-email-conflicts").checked,
          privacy: {
            profileVisibility: document.getElementById("p-visibility").value,
            allowMessages: document.getElementById("p-allow-messages").value,
            showActivity: p.privacy?.showActivity !== false,
          },
        }),
      });
      showToast("Changes saved", "success");
    } catch (err) { showToast(err.message, "error"); }
  });

  document.getElementById("password-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/auth/password", {
        method: "POST",
        body: JSON.stringify({ newPassword: document.getElementById("p-new-password").value }),
      });
      document.getElementById("p-new-password").value = "";
      showToast("Password saved", "success");
      await loadPasswordStatus();
    } catch (err) { showToast(err.message, "error"); }
  });

  document.getElementById("quiet-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/notifications/preferences", {
        method: "PATCH",
        body: JSON.stringify({
          quietHours: {
            enabled: document.getElementById("quiet-enabled").checked,
            start: document.getElementById("quiet-start").value,
            end: document.getElementById("quiet-end").value,
            timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Karachi",
          },
        }),
      });
      showToast("Quiet hours saved", "success");
    } catch (err) { showToast(err.message, "error"); }
  });

  document.getElementById("roll-preview-btn").addEventListener("click", async () => {
    try {
      rolloverPreview = await apiFetch("/api/rollover/preview", {
        method: "POST", body: JSON.stringify(rolloverPayload()),
      });
      const el = document.getElementById("rollover-preview");
      el.innerHTML = `
        <div class="card stack" style="background:var(--bg);">
          <strong>Archive preview: semester ${escapeHtml(rolloverPreview.currentSemester)} to ${escapeHtml(rolloverPreview.newSemester)}</strong>
          <small>${escapeHtml(rolloverPreview.archive.deadlineCount)} old deadline(s), ${escapeHtml(rolloverPreview.archive.vaultItemCount)} vault item(s), ${escapeHtml(rolloverPreview.archive.groupCount)} group(s) will be archived read-only. Nothing is deleted. Undo is available for ${escapeHtml(rolloverPreview.undoWindowDays)} days.</small>
          <ul>${(rolloverPreview.consequences || []).map((c) => `<li>${escapeHtml(c)}</li>`).join("")}</ul>
          ${(rolloverPreview.archive.unresolvedConflicts || []).length
            ? `<p class="status-text">Unresolved conflicts: ${rolloverPreview.archive.unresolvedConflicts.map((c) => escapeHtml(c.title)).join(", ")}. ${rolloverPreview.requiresConflictHandover ? "As outgoing CR you must resolve or hand over each with a note; confirming will ask for the note." : ""}</p>`
            : ""}
        </div>`;
      document.getElementById("roll-confirm-btn").disabled = false;
    } catch (err) { showToast(err.message, "error"); }
  });

  document.getElementById("roll-confirm-btn").addEventListener("click", async () => {
    if (!rolloverPreview) return;
    const handovers = [];
    if (rolloverPreview.requiresConflictHandover) {
      for (const conflict of rolloverPreview.archive.unresolvedConflicts || []) {
        const note = window.prompt(`Handover note for unresolved conflict "${conflict.title}":`, "");
        if (!note) { showToast("Each conflict needs a handover note.", "error"); return; }
        handovers.push({ deadlineId: conflict.id, note });
      }
    }
    if (!window.confirm("Start the new semester? Your old term becomes a read-only archive and you can undo within the stated window.")) return;
    try {
      const out = await apiFetch("/api/rollover/confirm", {
        method: "POST",
        body: JSON.stringify({ ...rolloverPayload(), confirm: true, conflictHandovers: handovers }),
      });
      showToast(`Semester ${out.semester} started. Next: ${out.nextSteps.join("; ")}`, "success");
      rolloverPreview = null;
      document.getElementById("roll-confirm-btn").disabled = true;
      await loadRollover();
      await loadCr();
    } catch (err) { showToast(err.message, "error"); }
  });

  document.getElementById("roll-undo-btn").addEventListener("click", async () => {
    if (!window.confirm("Undo the rollover and restore your previous semester scope?")) return;
    try {
      await apiFetch("/api/rollover/undo", { method: "POST" });
      showToast("Rollover undone", "success");
      await loadRollover();
    } catch (err) { showToast(err.message, "error"); }
  });

  document.getElementById("roll-snooze-btn").addEventListener("click", async () => {
    try {
      await apiFetch("/api/rollover/snooze", { method: "POST", body: JSON.stringify({ days: 14 }) });
      showToast("Rollover reminder snoozed for 14 days", "success");
      await loadRollover();
    } catch (err) { showToast(err.message, "error"); }
  });

  document.getElementById("report-btn").addEventListener("click", async () => {
    try {
      await apiFetch("/api/rollover/report", {
        method: "POST",
        body: JSON.stringify({ semester: profile.semester, publishHighlights: false }),
      });
      showToast("Semester report queued", "success");
      await loadReport();
    } catch (err) { showToast(err.message, "error"); }
  });

  document.getElementById("export-btn").addEventListener("click", async () => {
    try {
      const data = await apiFetch("/api/account/export");
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "lockedin-my-data.json";
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) { showToast(err.message, "error"); }
  });

  document.getElementById("delete-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!window.confirm("Delete your account? Private data is deleted and shared contributions are removed or anonymized under the stated rule. This cannot be undone.")) return;
    try {
      await apiFetch("/api/account/delete", {
        method: "POST",
        body: JSON.stringify({
          email: document.getElementById("delete-email").value.trim(),
          confirm: document.getElementById("delete-confirm").value.trim(),
        }),
      });
      showToast("Account deleted", "success");
      window.location.href = "login.html";
    } catch (err) { showToast(err.message, "error"); }
  });

  const [, admin] = await Promise.all([
    Promise.allSettled([loadCr(), loadPasswordStatus(), loadPreferences(), loadRollover(), loadReport(), loadSafety()]),
    apiFetch("/api/admin/overview").catch(() => null), // non-admins get 403: card stays hidden
  ]);
  if (admin) document.getElementById("admin-card").hidden = false;
  try {
    await initAcademic(p);
  } catch (err) {
    document.getElementById("a-status").textContent =
      `Could not load academic details: ${err.message}`;
  }
}

async function initAcademic(profile) {
  const degreeSelect = document.getElementById("a-degree");
  const semesterSelect = document.getElementById("a-semester");
  const coursesList = document.getElementById("a-courses-list");
  const consequencesEl = document.getElementById("a-consequences");
  const statusEl = document.getElementById("a-status");
  const saveBtn = document.getElementById("a-save-btn");
  const customCourses = [];
  let baseline = { ...profile };
  let picker = null;

  const catalog = await apiFetch(`/api/tenants/${encodeURIComponent(profile.uniId)}/catalog`);
  const degrees = catalog.university?.degrees || [profile.degree];
  degreeSelect.innerHTML = degrees
    .map((d) => `<option value="${escapeHtml(d)}">${escapeHtml(d)}</option>`)
    .join("");
  degreeSelect.value = degrees.includes(profile.degree) ? profile.degree : degrees[0];
  semesterSelect.value = String(Math.min(8, Math.max(1, profile.semester || 1)));

  const enrolled = new Set(profile.courses || []);
  const courses = catalog.courses || [];
  coursesList.innerHTML = courses.length
    ? courses
        .map(
          (c) => `
            <label class="course-check">
              <input type="checkbox" name="a-courseIds" value="${escapeHtml(c.id)}" ${enrolled.has(c.id) ? "checked" : ""} />
              <span><strong>${escapeHtml(c.code)}</strong> - ${escapeHtml(c.title)}<br />
              <small>Sem ${escapeHtml(c.semester ?? "-")} - ${escapeHtml(c.department ?? "")}</small></span>
            </label>`
        )
        .join("")
    : `<p class="status-text">No preloaded courses yet for this campus. Add yours below.</p>`;

  function selectedCourseIds() {
    return Array.from(document.querySelectorAll('input[name="a-courseIds"]:checked')).map(
      (el) => el.value
    );
  }

  function renderConsequences() {
    const section = picker?.value();
    const oldCode = normalizeSectionCode(baseline.sectionName, baseline.degree, baseline.semester);
    const oldCohort = `${String(baseline.degree || "").toUpperCase()}-${baseline.semester}${oldCode}`;
    const lines = [];
    if (section?.valid && section.cohortName !== oldCohort) {
      lines.push(
        `You leave ${oldCohort} and join ${section.cohortName}${section.isNew ? " (a new section with no members yet)" : ` (${section.memberCount} member${section.memberCount === 1 ? "" : "s"} already there)`}.`
      );
      lines.push(
        `Shared deadlines and material from ${oldCohort} stop reaching you. Deadlines you already confirmed stay on record.`
      );
      lines.push(
        "Material you shared with your old section stays shared there until you change its visibility in your Vault. Nothing is shown to the new section automatically."
      );
      lines.push(
        "If you are CR of a section you leave, that section will need a new CR. CR authority does not carry to the new section."
      );
    } else if (section?.valid) {
      lines.push(`You stay in ${oldCohort}. Only your course sections change below.`);
    } else {
      lines.push(section?.reason || "Pick your section to see what changes.");
    }
    const before = new Set(baseline.courses || []);
    const after = new Set([...selectedCourseIds(), ...customCourses.map((c) => c.code)]);
    const added = [...after].filter((c) => !before.has(c));
    const removed = [...before].filter((c) => !after.has(c));
    if (added.length) lines.push(`You join the section space for: ${added.join(", ")}.`);
    if (removed.length) {
      lines.push(
        `You leave the section space for: ${removed.join(", ")}. Your Vault items for those courses stay yours.`
      );
    }
    lines.push("Your Vault, groups, and profile visibility do not change.");
    consequencesEl.innerHTML = lines.map((l) => `<li>${escapeHtml(l)}</li>`).join("");
  }

  picker = createSectionPicker(document.getElementById("a-section-picker"), {
    cohorts: catalog.sectionCohorts || [],
    getDegree: () => degreeSelect.value,
    getSemester: () => Number(semesterSelect.value),
    initialCode: profile.sectionName,
    onChange: renderConsequences,
    onUseCohort: (code, semester) => {
      semesterSelect.value = String(semester);
      picker.refresh();
      renderConsequences();
    },
  });
  degreeSelect.addEventListener("change", () => {
    picker.refresh();
    renderConsequences();
  });
  semesterSelect.addEventListener("change", () => {
    picker.refresh();
    renderConsequences();
  });
  coursesList.addEventListener("change", renderConsequences);
  renderConsequences();

  const customList = document.getElementById("a-custom-courses-list");
  function renderCustom() {
    customList.innerHTML = customCourses
      .map(
        (c, idx) =>
          `<span class="pill">${escapeHtml(c.code)} - ${escapeHtml(c.title)} <button type="button" data-idx="${idx}" class="pill-remove" aria-label="Remove ${escapeHtml(c.code)}">x</button></span>`
      )
      .join("");
    customList.querySelectorAll("button[data-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        customCourses.splice(Number(btn.dataset.idx), 1);
        renderCustom();
        renderConsequences();
      });
    });
  }
  document.getElementById("a-add-course-btn")?.addEventListener("click", () => {
    const code = document.getElementById("a-custom-code").value.trim().toUpperCase();
    const title = document.getElementById("a-custom-title").value.trim();
    if (!code || !title) {
      showToast("Enter both course code and title.", "error");
      return;
    }
    customCourses.push({ code, title, department: "Computer Science", creditHours: 3 });
    document.getElementById("a-custom-code").value = "";
    document.getElementById("a-custom-title").value = "";
    renderCustom();
    renderConsequences();
  });

  document.getElementById("academic-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const section = picker.value();
    if (!section.valid) {
      showToast(section.reason, "error");
      return;
    }
    const courseIds = selectedCourseIds();
    if (!courseIds.length && !customCourses.length) {
      showToast("Pick at least one course or add a custom course.", "error");
      return;
    }
    saveBtn.disabled = true;
    statusEl.textContent = "Saving academic details and moving your section memberships...";
    statusEl.className = "status-text";
    try {
      const res = await apiFetch("/api/profile/academic", {
        method: "PATCH",
        body: JSON.stringify({
          degree: degreeSelect.value,
          semester: Number(semesterSelect.value),
          sectionName: section.sectionName,
          confirmNewSection: section.confirmNewSection,
          courseIds,
          customCourses,
        }),
      });
      baseline = {
        ...baseline,
        degree: res.degree,
        semester: res.semester,
        sectionName: res.sectionName,
        courses: res.courses,
        sectionIds: res.sectionIds,
        role: res.role,
      };
      document.getElementById("profile-meta").textContent =
        `${res.degree} - Semester ${res.semester} - Section ${res.sectionName}`;
      const moved = res.leftSectionIds.length || res.joinedSectionIds.length;
      statusEl.textContent = moved
        ? `Saved. You are now in ${res.cohortName}: joined ${res.joinedSectionIds.length} section space(s), left ${res.leftSectionIds.length}.`
        : `Saved. You are in ${res.cohortName}.`;
      statusEl.className = "status-text status-ok";
      showToast("Academic details saved", "success");
      renderConsequences();
    } catch (err) {
      let message = err.message;
      try {
        const detail = JSON.parse(err.body || "{}").detail;
        if (detail?.code === "new_section_confirmation_required") {
          const near = (detail.nearMatches || [])
            .map((c) => `${c.name} (${c.memberCount} member${c.memberCount === 1 ? "" : "s"})`)
            .join(", ");
          message = near ? `${detail.message} Similar sections: ${near}.` : detail.message;
        }
      } catch {
        // Keep the plain message.
      }
      statusEl.textContent = message;
      statusEl.className = "status-text status-error";
      showToast(message, "error");
    } finally {
      saveBtn.disabled = false;
    }
  });
}

init().catch(reportAsyncError);
