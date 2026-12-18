import { apiFetch, cachedApiFetch } from "../lib/api.js?v=20261218-11";
import { requireAuth } from "../lib/guard.js?v=20261218-11";
import {
  bindTopbarActions,
  createEl,
  createOption,
  initTheme,
  reportAsyncError,
  safeHref,
  showToast,
} from "../lib/ui.js?v=20261218-11";
import { createSectionPicker, normalizeSectionCode } from "../lib/section-picker.js?v=20261218-11";
import { renderByokPanel } from "../lib/byok.js?v=20261218-11";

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
    if (cohorts.length) {
      el.replaceChildren(
        ...cohorts.map((c) => {
          const children = [
            createEl("strong", { text: c.cohortId }),
            createEl("p", {
              className: "status-text",
              text: c.crUid
                ? `CR: ${c.crName || "a classmate"}${c.isCr ? " (you)" : ""}`
                : "No CR yet. Nobody becomes CR by declaring it: a claim needs 3 classmate approvals or an admin approval.",
            }),
          ];
          for (const claim of c.claims || []) {
            children.push(
              createEl("div", { className: "nav-actions", style: { justifyContent: "space-between" } }, [
                createEl("span", {
                  text: `${claim.claimantName} claimed CR (${claim.approvals} of ${claim.approvalsRequired})`,
                }),
                claim.isMine
                  ? createEl("button", { className: "btn btn-ghost", text: "Withdraw", dataset: { crWithdraw: claim.id } })
                  : claim.approvedByMe
                    ? createEl("span", { className: "badge", text: "You approved" })
                    : createEl("button", {
                        className: "btn btn-primary",
                        text: "Approve as CR",
                        dataset: { crApprove: claim.id },
                      }),
              ])
            );
          }
          children.push(
            createEl("div", { className: "nav-actions" }, [
              c.canClaim
                ? createEl("button", {
                    className: "btn btn-secondary",
                    text: "Claim CR role",
                    dataset: { crClaim: c.cohortId },
                  })
                : null,
              c.isCr
                ? createEl("button", {
                    className: "btn btn-ghost",
                    text: "Resign as CR",
                    dataset: { crResign: c.cohortId },
                  })
                : null,
              createEl("a", {
                className: "btn btn-ghost",
                text: "Open Section Space",
                attrs: {
                  href: `section.html${c.sectionIds?.[0] ? `?section=${encodeURIComponent(c.sectionIds[0])}` : ""}`,
                },
              }),
            ])
          );
          return createEl("div", { className: "card stack", style: { background: "var(--bg)" } }, children);
        })
      );
    } else {
      el.replaceChildren(
        createEl("p", {
          className: "status-text",
          text: "Join a section first; CR claims happen inside your own section.",
        })
      );
    }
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
    el.replaceChildren(createEl("p", { className: "status-text", text: err.message }));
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
  el.replaceChildren(
    ...Object.entries(prefs.categories).map(([category, channels]) =>
      createEl("div", { className: "nav-actions", style: { justifyContent: "space-between" } }, [
        createEl("strong", { text: CATEGORY_LABELS[category] || category }),
        createEl(
          "span",
          { className: "nav-actions" },
          ["inApp", "email", "push"].map((channel) =>
            createEl("label", {}, [
              createEl("input", {
                attrs: { type: "checkbox", checked: Boolean(channels[channel]) },
                dataset: { prefCategory: category, prefChannel: channel },
              }),
              ` ${channel === "inApp" ? "In-app" : channel === "email" ? "Email" : "Push"}`,
            ])
          )
        ),
      ])
    )
  );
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
    pushEl.replaceChildren(
      createEl("p", { className: "status-text", text: res.push.blocker || "Push is not switched on yet." })
    );
  } else {
    pushEl.replaceChildren(
      createEl("p", {
        className: "status-text",
        text: `Push is available. ${res.push.subscriptions} device(s) subscribed. Turn on Push per category above, then enable this device.`,
      }),
      createEl("div", { className: "nav-actions" }, [
        createEl("button", {
          className: "btn btn-secondary",
          text: "Enable push on this device",
          style: { width: "fit-content" },
          attrs: { id: "push-enable", type: "button" },
        }),
        createEl("button", {
          className: "btn btn-ghost",
          text: "Disable push on this device",
          style: { width: "fit-content" },
          attrs: { id: "push-disable", type: "button" },
        }),
      ]),
      createEl("p", {
        className: "status-text",
        attrs: { id: "push-device-status", "aria-live": "polite" },
      })
    );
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
  const rolloverText =
    `You are in semester ${res.semester} section ${res.sectionName || ""}. ` +
    ((res.archivedTerms || []).length
      ? `Archived terms: ${res.archivedTerms.map((t) => `semester ${t.semester}`).join(", ")}. `
      : "") +
    (res.promptSuggested ? `${res.promptReason || ""} ` : "") +
    (res.snoozed ? `Rollover reminder snoozed until ${String(res.snoozedUntil).slice(0, 10)}.` : "");
  el.replaceChildren(createEl("p", { className: "status-text", text: rolloverText.trim() }));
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
    el.replaceChildren(
      createEl("p", {
        className: "status-text status-error",
        text: `Could not load your semester report: ${err.message}.`,
      })
    );
    return;
  }
  const report = res.report;
  if (!report) {
    el.replaceChildren(
      createEl("p", {
        className: "status-text",
        text: "No semester report yet. Reports are queued and rate-aware, and publishing highlights is opt-in.",
      })
    );
    return;
  }
  if (report.status !== "ready") {
    el.replaceChildren(
      createEl("p", {
        className: "status-text",
        text: `Semester ${report.semester} report is ${report.status}.`,
      })
    );
    return;
  }
  const d = report.data || {};
  const reportChildren = [
    createEl("strong", { text: `Semester ${report.semester} report` }),
    createEl("small", {
      text: `${d.materialContributed ?? 0} shared item(s), ${d.upvotesEarned ?? 0} upvote(s), ${d.deadlinesConfirmed ?? 0} of ${d.deadlinesTotal ?? 0} deadlines confirmed, ${d.quizAttempts ?? 0} quiz attempt(s).`,
    }),
  ];
  if ((d.weakTopicsCarried || []).length) {
    reportChildren.push(
      createEl("small", { text: `Weak topics carried forward: ${d.weakTopicsCarried.join(", ")}` })
    );
  }
  for (const suggestion of d.carryForwardSuggestions || []) {
    reportChildren.push(
      createEl("div", { className: "nav-actions", style: { justifyContent: "space-between" } }, [
        createEl("a", { text: suggestion.label, attrs: { href: safeHref(suggestion.href, "/dashboard") } }),
        createEl("button", {
          className: "btn btn-ghost",
          text: "Dismiss",
          dataset: { dismissSuggestion: suggestion.id },
        }),
      ])
    );
  }
  reportChildren.push(
    createEl("label", {}, [
      createEl("input", {
        attrs: { id: "report-publish", type: "checkbox", checked: Boolean(report.publishHighlights) },
      }),
      " Publish highlights on my profile (opt-in)",
    ]),
    createEl("label", {}, [
      "Highlight visibility ",
      createEl("select", { className: "select", attrs: { id: "report-visibility" } }, [
        createOption("private", "Only me", report.visibility === "private"),
        createOption("university", "My university only", report.visibility === "university"),
        createOption("public", "Everyone", report.visibility === "public"),
      ]),
    ])
  );
  el.replaceChildren(
    createEl("div", { className: "card stack", style: { background: "var(--bg)" } }, reportChildren)
  );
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
  if ((blocksRes.blocks || []).length) {
    blocksEl.replaceChildren(
      ...blocksRes.blocks.map((b) =>
        createEl("div", { className: "nav-actions", style: { justifyContent: "space-between" } }, [
          createEl("span", {}, [
            `${b.name} `,
            createEl("small", { text: b.uniName || "", style: { color: "var(--muted)" } }),
          ]),
          createEl("button", { className: "btn btn-ghost", text: "Unblock", dataset: { unblock: b.targetUid } }),
        ])
      )
    );
  } else {
    blocksEl.replaceChildren(
      createEl("p", {
        className: "status-text",
        text: "You have not blocked anyone. Blocking takes effect immediately and can be undone here.",
      })
    );
  }
  if (blocksResult.status === "rejected") {
    blocksEl.replaceChildren(
      createEl("p", {
        className: "status-text status-error",
        text: `Could not load blocked students: ${blocksResult.reason?.message || "request failed"}.`,
      })
    );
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
  if ((reportsRes.reports || []).length) {
    reportsEl.replaceChildren(
      ...reportsRes.reports.map((r) =>
        createEl("p", {
          className: "status-text",
          text:
            `${r.targetType} report, ${r.category}: ${r.status}` +
            (r.responseDueAt ? `, review aimed by ${String(r.responseDueAt).slice(0, 10)}` : ""),
        })
      )
    );
  } else if (reportsResult.status === "rejected") {
    reportsEl.replaceChildren(
      createEl("p", {
        className: "status-text status-error",
        text: `Could not load your reports: ${reportsResult.reason?.message || "request failed"}.`,
      })
    );
  } else {
    reportsEl.replaceChildren(
      createEl("p", {
        className: "status-text",
        text: `No reports yet. ${reportsRes.responseExpectation || ""}`,
      })
    );
  }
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
  document.getElementById("profile-stats").replaceChildren(
    createEl("span", { className: "pill", text: `Vault items: ${stats.vaultItems ?? 0}` }),
    createEl("span", { className: "pill", text: `Feed posts: ${stats.posts ?? 0}` }),
    createEl("span", { className: "pill", text: `Reputation: ${p.reputation ?? 0}` })
  );
  document.getElementById("p-name").value = p.name || "";
  document.getElementById("p-skills").value = (p.skills || []).join(", ");
  document.getElementById("p-interests").value = (p.interests || []).join(", ");
  document.getElementById("p-goals").value = p.goals || "";
  document.getElementById("p-visibility").value = p.privacy?.profileVisibility || "public";
  document.getElementById("p-allow-messages").value = p.privacy?.allowMessages || "connections";
  document.getElementById("p-email-reminders").checked = p.emailDeadlineReminders === true;
  document.getElementById("p-email-conflicts").checked = p.emailConflictAlerts === true;
  document.getElementById("roll-section").value = p.sectionName || "";
  prefillAcademic(p);
  initAcademic(p).catch((err) => {
    const status = document.getElementById("a-status");
    if (status) status.textContent = `Could not load academic details: ${err.message}`;
  });

  document.getElementById("profile-form")?.addEventListener("submit", async (e) => {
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

  document.getElementById("password-form")?.addEventListener("submit", async (e) => {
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

  document.getElementById("quiet-form")?.addEventListener("submit", async (e) => {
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

  document.getElementById("roll-preview-btn")?.addEventListener("click", async () => {
    try {
      rolloverPreview = await apiFetch("/api/rollover/preview", {
        method: "POST", body: JSON.stringify(rolloverPayload()),
      });
      const el = document.getElementById("rollover-preview");
      const previewChildren = [
        createEl("strong", {
          text: `Archive preview: semester ${rolloverPreview.currentSemester} to ${rolloverPreview.newSemester}`,
        }),
        createEl("small", {
          text: `${rolloverPreview.archive.deadlineCount} old deadline(s), ${rolloverPreview.archive.vaultItemCount} vault item(s), ${rolloverPreview.archive.groupCount} group(s) will be archived read-only. Nothing is deleted. Undo is available for ${rolloverPreview.undoWindowDays} days.`,
        }),
        createEl(
          "ul",
          {},
          (rolloverPreview.consequences || []).map((c) => createEl("li", { text: c }))
        ),
      ];
      if ((rolloverPreview.archive.unresolvedConflicts || []).length) {
        previewChildren.push(
          createEl("p", {
            className: "status-text",
            text:
              `Unresolved conflicts: ${rolloverPreview.archive.unresolvedConflicts.map((c) => c.title).join(", ")}. ` +
              (rolloverPreview.requiresConflictHandover
                ? "As outgoing CR you must resolve or hand over each with a note; confirming will ask for the note."
                : ""),
          })
        );
      }
      el.replaceChildren(
        createEl("div", { className: "card stack", style: { background: "var(--bg)" } }, previewChildren)
      );
      document.getElementById("roll-confirm-btn").disabled = false;
    } catch (err) { showToast(err.message, "error"); }
  });

  document.getElementById("roll-confirm-btn")?.addEventListener("click", async () => {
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

  document.getElementById("roll-undo-btn")?.addEventListener("click", async () => {
    if (!window.confirm("Undo the rollover and restore your previous semester scope?")) return;
    try {
      await apiFetch("/api/rollover/undo", { method: "POST" });
      showToast("Rollover undone", "success");
      await loadRollover();
    } catch (err) { showToast(err.message, "error"); }
  });

  document.getElementById("roll-snooze-btn")?.addEventListener("click", async () => {
    try {
      await apiFetch("/api/rollover/snooze", { method: "POST", body: JSON.stringify({ days: 14 }) });
      showToast("Rollover reminder snoozed for 14 days", "success");
      await loadRollover();
    } catch (err) { showToast(err.message, "error"); }
  });

  document.getElementById("report-btn")?.addEventListener("click", async () => {
    try {
      await apiFetch("/api/rollover/report", {
        method: "POST",
        body: JSON.stringify({ semester: profile.semester, publishHighlights: false }),
      });
      showToast("Semester report queued", "success");
      await loadReport();
    } catch (err) { showToast(err.message, "error"); }
  });

  document.getElementById("export-btn")?.addEventListener("click", async () => {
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

  // Secondary panels load when the browser is idle so the profile itself
  // is interactive first; each panel already shows its own loading state.
  const loadSecondary = () => {
    void Promise.allSettled([loadCr(), loadPasswordStatus(), loadPreferences(), loadRollover(), loadReport(), loadSafety()]);
    apiFetch("/api/admin/overview")
      .then((admin) => { if (admin) document.getElementById("admin-card").hidden = false; })
      .catch(() => null); // non-admins get 403: card stays hidden
  };
  if ("requestIdleCallback" in window) requestIdleCallback(loadSecondary, { timeout: 1500 });
  else setTimeout(loadSecondary, 300);
}

function prefillAcademic(profile) {
  const degreeSelect = document.getElementById("a-degree");
  const semesterSelect = document.getElementById("a-semester");
  const saveBtn = document.getElementById("a-save-btn");
  if (degreeSelect && profile.degree) {
    degreeSelect.replaceChildren(createOption(profile.degree, profile.degree));
    degreeSelect.value = profile.degree;
  }
  if (semesterSelect) {
    semesterSelect.value = String(Math.min(8, Math.max(1, profile.semester || 1)));
  }
  if (saveBtn) saveBtn.disabled = true;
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

  // Prefill from the saved profile immediately, so the form never shows an
  // empty degree or semester 1 while the catalog loads, and cannot be saved
  // with wrong defaults if the catalog request fails.
  prefillAcademic(profile);
  const catalog = await cachedApiFetch(`/api/tenants/${encodeURIComponent(profile.uniId)}/catalog`);
  const degrees = catalog.university?.degrees || [profile.degree];
  degreeSelect.replaceChildren(...degrees.map((d) => createOption(d, d)));
  degreeSelect.value = degrees.includes(profile.degree) ? profile.degree : degrees[0];
  semesterSelect.value = String(Math.min(8, Math.max(1, profile.semester || 1)));
  saveBtn.disabled = false;

  const enrolled = new Set(profile.courses || []);
  const allCourses = catalog.courses || [];
  const isDuetBsaiCatalog = () =>
    profile.uniId === "dawood-uet" && degreeSelect.value === "BSAI" &&
    Number(semesterSelect.value) >= 1 && Number(semesterSelect.value) <= 5;
  const renderCourses = () => {
    const selected = new Set(Array.from(document.querySelectorAll('input[name="a-courseIds"]:checked')).map((el) => el.value));
    const courses = allCourses.filter((c) => {
      const degrees = c.degrees || (c.degree ? [c.degree] : []);
      if (isDuetBsaiCatalog()) return degrees.includes("BSAI") && Number(c.semester) === Number(semesterSelect.value);
      return !degrees.length || degrees.includes(degreeSelect.value) || enrolled.has(c.id);
    });
    document.getElementById("a-custom-course-details").hidden = isDuetBsaiCatalog();
    if (isDuetBsaiCatalog()) customCourses.length = 0;
    if (!courses.length) {
      coursesList.replaceChildren(createEl("p", { className: "status-text", text: isDuetBsaiCatalog() ? "No listed courses for this semester yet." : "No preloaded courses yet for this campus. Add yours below." }));
      return;
    }
    coursesList.replaceChildren(
      ...courses.map((c) =>
        createEl("label", { className: "course-check" }, [
          createEl("input", {
            attrs: { type: "checkbox", name: "a-courseIds", value: c.id, checked: selected.size ? selected.has(c.id) : enrolled.has(c.id) },
          }),
          createEl("span", {}, [
            createEl("strong", { text: c.code }),
            ` - ${c.title}`,
            createEl("br"),
            createEl("small", { text: `Sem ${c.semester ?? "-"} - ${c.department ?? ""}` }),
          ]),
        ])
      )
    );
  };
  renderCourses();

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
    consequencesEl.replaceChildren(...lines.map((l) => createEl("li", { text: l })));
  }

  picker = createSectionPicker(document.getElementById("a-section-picker"), {
    cohorts: catalog.sectionCohorts || [],
    selectOnly: profile.uniId === "dawood-uet",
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
  degreeSelect?.addEventListener("change", () => {
    picker.refresh();
    renderCourses();
    renderConsequences();
  });
  semesterSelect?.addEventListener("change", () => {
    picker.refresh();
    renderCourses();
    renderConsequences();
  });
  coursesList?.addEventListener("change", renderConsequences);
  renderConsequences();

  const customList = document.getElementById("a-custom-courses-list");
  function renderCustom() {
    customList.replaceChildren(
      ...customCourses.map((c, idx) =>
        createEl("span", { className: "pill" }, [
          `${c.code} - ${c.title} `,
          createEl("button", {
            className: "pill-remove",
            text: "x",
            attrs: { type: "button", "aria-label": `Remove ${c.code}` },
            dataset: { idx },
          }),
        ])
      )
    );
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

  document.getElementById("academic-form")?.addEventListener("submit", async (e) => {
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

document.getElementById("feedback-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = document.getElementById("feedback-btn");
  const status = document.getElementById("feedback-status");
  btn.disabled = true;
  status.textContent = "Sending...";
  try {
    const res = await apiFetch("/api/feedback", {
      method: "POST",
      body: JSON.stringify({
        type: document.getElementById("feedback-type").value,
        message: document.getElementById("feedback-message").value.trim(),
        page: window.location.pathname,
      }),
    });
    status.textContent = res.message || "Thanks, your report was sent.";
    document.getElementById("feedback-message").value = "";
    showToast(status.textContent, "success");
  } catch (err) {
    status.textContent = err.message || "Could not send your report. Try again.";
    showToast(status.textContent, "error");
  } finally {
    btn.disabled = false;
  }
});
