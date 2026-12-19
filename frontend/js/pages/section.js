import { apiFetch } from "../lib/api.js?v=20261219-16";
import { requireAuth } from "../lib/guard.js?v=20261219-16";
import { bindSafetyActions, safetyButtonsElement } from "../lib/safety.js?v=20261219-16";
import {
  bindTopbarActions,
  createEl,
  createOption,
  initTheme,
  reportAsyncError,
  safeExternalHref,
  showToast,
} from "../lib/ui.js?v=20261219-16";

initTheme();
bindTopbarActions();

const sectionSelect = document.getElementById("section-select");
const sectionMeta = document.getElementById("section-meta");
const crPanel = document.getElementById("cr-panel");
const sharedItemsEl = document.getElementById("shared-items");
const notesListEl = document.getElementById("notes-list");
const noteForm = document.getElementById("note-form");
let ctx = null;

function cohortOf(sectionId, courseId) {
  if (courseId && sectionId.endsWith("-" + courseId)) {
    return sectionId.slice(0, -courseId.length - 1);
  }
  return sectionId;
}

async function loadCrPanel(section) {
  if (!crPanel) return;
  try {
    const res = await apiFetch("/api/cr/status");
    const cohortId = cohortOf(section.id, section.courseId);
    const cohort = (res.cohorts || []).find((c) => c.cohortId === cohortId);
    if (!cohort) {
      crPanel.replaceChildren(
        section.crName
          ? createEl("p", { className: "status-text" }, [
              "Your CR is ",
              createEl("strong", { text: section.crName }),
              ".",
            ])
          : createEl("p", { className: "status-text", text: "This section has no CR yet." })
      );
      return;
    }
    const claims = cohort.claims || [];
    const crChildren = [
      createEl("strong", { text: "Class representative (CR)" }),
      cohort.crUid
        ? createEl("p", { className: "status-text" }, [
            "Your CR is ",
            createEl("strong", { text: cohort.crName || "a classmate" }),
            `${cohort.isCr ? " (you)" : ""}. The CR publishes confirmed deadlines and pins material.`,
          ])
        : createEl("p", {
            className: "status-text",
            text: `This section has no CR yet. ${cohort.howItWorks}`,
          }),
    ];
    for (const claim of claims) {
      crChildren.push(
        createEl("div", { className: "nav-actions", style: { justifyContent: "space-between" } }, [
          createEl("span", {
            text: `${claim.claimantName} claimed CR (${claim.approvals} of ${claim.approvalsRequired} approvals)`,
          }),
          claim.isMine
            ? createEl("button", {
                className: "btn btn-ghost",
                text: "Withdraw claim",
                dataset: { crWithdraw: claim.id },
              })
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
    crChildren.push(
      createEl("div", { className: "nav-actions" }, [
        cohort.canClaim
          ? createEl("button", {
              className: "btn btn-secondary",
              text: "Claim CR role",
              dataset: { crClaim: cohort.cohortId },
            })
          : null,
        cohort.isCr
          ? createEl("button", {
              className: "btn btn-ghost",
              text: "Resign as CR",
              dataset: { crResign: cohort.cohortId },
            })
          : null,
      ])
    );
    if (cohort.isCr) {
      crChildren.push(
        createEl("div", { className: "stack", dataset: { crTransfer: "" } }, [
          createEl("label", { text: "Hand over CR to a classmate", attrs: { for: "cr-transfer-target" } }),
          createEl("div", { className: "nav-actions" }, [
            createEl(
              "select",
              { className: "select", style: { flex: "1" }, attrs: { id: "cr-transfer-target" } },
              [createOption("", "Loading classmates…")]
            ),
            createEl("button", {
              className: "btn btn-secondary",
              text: "Transfer CR",
              attrs: { type: "button", disabled: true },
              dataset: { crTransferBtn: "" },
            }),
          ]),
          createEl("p", {
            className: "status-text",
            text: "Transfer takes effect immediately. Only classmates in this section can receive it.",
          }),
        ])
      );
    }
    crPanel.replaceChildren(
      createEl("div", { className: "card stack", style: { background: "var(--bg)" } }, crChildren)
    );
    crPanel.querySelectorAll("[data-cr-claim]").forEach((b) =>
      b.addEventListener("click", async () => {
        try {
          await apiFetch("/api/cr/claims", {
            method: "POST", body: JSON.stringify({ cohortId: b.dataset.crClaim }),
          });
          showToast("Claim sent. Classmates can approve it here. You are not CR yet.", "success");
          await loadSection(sectionSelect.value);
        } catch (err) { showToast(err.message, "error"); }
      }));
    crPanel.querySelectorAll("[data-cr-approve]").forEach((b) =>
      b.addEventListener("click", async () => {
        try {
          const out = await apiFetch(`/api/cr/claims/${encodeURIComponent(b.dataset.crApprove)}/approve`, { method: "POST" });
          showToast(out.isCrNow ? "Approved. They are now CR." : "Approval recorded.", "success");
          await loadSection(sectionSelect.value);
        } catch (err) { showToast(err.message, "error"); }
      }));
    crPanel.querySelectorAll("[data-cr-withdraw]").forEach((b) =>
      b.addEventListener("click", async () => {
        try {
          await apiFetch(`/api/cr/claims/${encodeURIComponent(b.dataset.crWithdraw)}/withdraw`, { method: "POST" });
          await loadSection(sectionSelect.value);
        } catch (err) { showToast(err.message, "error"); }
      }));
    crPanel.querySelectorAll("[data-cr-resign]").forEach((b) =>
      b.addEventListener("click", async () => {
        if (!window.confirm("Resign as CR? Your section will have no CR until a claim is approved.")) return;
        try {
          await apiFetch("/api/cr/resign", {
            method: "POST", body: JSON.stringify({ cohortId: b.dataset.crResign }),
          });
          showToast("Resigned as CR", "success");
          await loadSection(sectionSelect.value);
        } catch (err) { showToast(err.message, "error"); }
      }));
    if (cohort.isCr) bindCrTransfer(section, cohort, claims).catch(reportAsyncError);
  } catch (err) {
    crPanel.replaceChildren(
      createEl("p", { className: "status-text status-error" }, [
        `CR status unavailable: ${err.message}. `,
        createEl("button", {
          className: "btn btn-secondary btn-small",
          text: "Try again",
          attrs: { type: "button" },
          dataset: { crRetry: "" },
        }),
      ])
    );
    crPanel.querySelector("[data-cr-retry]")?.addEventListener("click", () => {
      loadSection(sectionSelect.value).catch(reportAsyncError);
    });
  }
}

async function bindCrTransfer(section, cohort, claims) {
  const select = crPanel.querySelector("#cr-transfer-target");
  const btn = crPanel.querySelector("[data-cr-transfer-btn]");
  if (!select || !btn) return;
  // Named candidates: pending claimants, any member list the API provides,
  // and accepted connections who are members of this section. Uids alone
  // are never shown as if they were names.
  const candidates = new Map();
  for (const claim of claims) {
    if (claim.claimantUid && claim.claimantUid !== ctx.user.uid) {
      candidates.set(claim.claimantUid, claim.claimantName || "Classmate");
    }
  }
  for (const member of cohort.members || section.membersDetailed || []) {
    const uid = member.uid || member.id;
    if (uid && uid !== ctx.user.uid) candidates.set(uid, member.name || "Classmate");
  }
  try {
    const res = await apiFetch("/api/social/connections");
    const memberUids = new Set(section.members || []);
    for (const c of res.connections || []) {
      if (c.status !== "accepted") continue;
      const otherUid = c.fromUid === ctx.user.uid ? c.toUid : c.fromUid;
      const otherName = c.fromUid === ctx.user.uid ? c.toName : c.fromName;
      if (memberUids.has(otherUid) && otherUid !== ctx.user.uid) {
        candidates.set(otherUid, otherName || "Classmate");
      }
    }
  } catch {
    // Claimants above may still be enough; the empty state explains.
  }
  if (!candidates.size) {
    select.replaceChildren(createOption("", "No named classmates available yet"));
    select.disabled = true;
    btn.disabled = true;
    const note = document.createElement("p");
    note.className = "status-text";
    note.textContent = "Connect with your successor in People first, or ask an admin to transfer. You can also resign and let them claim.";
    select.closest("[data-cr-transfer]")?.appendChild(note);
    return;
  }
  select.replaceChildren(
    ...[...candidates.entries()].map(([uid, name]) => {
      const option = document.createElement("option");
      option.value = uid;
      option.textContent = name;
      return option;
    })
  );
  btn.disabled = false;
  btn.addEventListener("click", async () => {
    const targetUid = select.value;
    const targetName = select.selectedOptions[0]?.textContent || "your classmate";
    if (!targetUid) return;
    if (!window.confirm(`Transfer CR to ${targetName}? This takes effect immediately and you will no longer be CR.`)) return;
    btn.disabled = true;
    try {
      await apiFetch("/api/cr/transfer", {
        method: "POST",
        body: JSON.stringify({ cohortId: cohort.cohortId, targetUid }),
      });
      showToast(`CR transferred to ${targetName}`, "success");
      await loadSection(sectionSelect.value);
    } catch (err) {
      btn.disabled = false;
      showToast(err.message, "error");
    }
  });
}

async function loadSection(sectionId) {
  if (!sectionId) return;
  sectionMeta.textContent = "Loading section...";
  sharedItemsEl.replaceChildren(createEl("p", { className: "status-text", text: "Loading shared material..." }));
  notesListEl.replaceChildren();
  const res = await apiFetch(`/api/sections/${encodeURIComponent(sectionId)}`);
  const sec = res.section;
  // CR authority is the recorded crUid (approved claim) or an admin role.
  // A profile label alone grants nothing.
  const role = ctx.profile.role;
  const isCr =
    ["university_admin", "platform_admin"].includes(role) ||
    (Boolean(sec.crUid) && sec.crUid === ctx.user.uid);
  const readOnly = Boolean(sec.readOnly);
  sectionMeta.textContent =
    `${sec.name || sec.id} - ${sec.courseCode || sec.courseId} ${sec.courseTitle || ""} - ${sec.memberCount ?? (sec.members || []).length} member${(sec.memberCount ?? (sec.members || []).length) === 1 ? "" : "s"}` +
    (sec.crName ? ` - CR: ${sec.crName}` : " - No CR yet") +
    (readOnly ? " - Archived semester, read-only" : "");
  await loadCrPanel(sec);

  const shared = res.sharedItems || [];
  if (shared.length) {
    sharedItemsEl.replaceChildren(
      ...shared.map((item) => {
        const pills = [];
        if (item.pinned) pills.push(createEl("span", { className: "pill", text: "Pinned by CR" }));
        pills.push(
          createEl("span", {
            className: "pill",
            text: item.visibility === "section" ? (item.sectionScope === "all" ? "Shared with all sections of this course" : "Shared with my section") : "Shared with university",
          })
        );
        if (item.contributorName) {
          pills.push(createEl("span", { className: "pill", text: `Shared by ${item.contributorName}` }));
        }
        if (item.linkStatus === "reference_only") {
          pills.push(createEl("span", { className: "pill", text: "Reference-only link" }));
        }
        if (item.semester) {
          pills.push(createEl("span", { className: "pill", text: `Semester ${item.semester}` }));
        }
        const actions =
          item.kind === "link" && item.url
            ? [
                createEl("a", {
                  className: "btn btn-secondary",
                  text: "Open link",
                  attrs: {
                    href: safeExternalHref(item.url),
                    target: "_blank",
                    rel: "noopener noreferrer",
                  },
                }),
              ]
            : item.kind === "note"
              ? [
                  createEl("button", {
                    className: "btn btn-secondary",
                    text: "Read note",
                    dataset: { openNote: item.id },
                  }),
                ]
              : [
                  createEl("button", {
                    className: "btn btn-secondary",
                    text: "Open",
                    dataset: { openItem: item.id },
                  }),
                  createEl("button", {
                    className: "btn btn-ghost",
                    text: "Download",
                    dataset: { downloadItem: item.id },
                  }),
                ];
        const children = [
          createEl("div", { className: "nav-actions", style: { justifyContent: "space-between" } }, [
            createEl("strong", { text: item.title }),
            createEl("span", { className: "badge", text: item.category || "material" }),
          ]),
          createEl("div", { className: "pill-list" }, pills),
          createEl("small", {
            text: item.summary || item.linkSummary || "",
            style: { color: "var(--muted)" },
          }),
          createEl("div", { className: "nav-actions", style: { marginTop: "0.5rem" } }, actions),
          createEl("div", { attrs: { hidden: true }, dataset: { noteBody: item.id } }, [
            createEl("p", {
              text: item.text || item.summary || "",
              style: { margin: "0.4rem 0", whiteSpace: "pre-wrap" },
            }),
          ]),
          createEl("div", { className: "nav-actions", style: { marginTop: "0.5rem" } }, [
            safetyButtonsElement({
              targetType: "vault_item",
              targetId: item.id,
              authorUid: item.uid,
              currentUid: ctx.user.uid,
            }),
          ]),
        ];
        if (isCr && !readOnly) {
          children.push(
            createEl("div", { style: { marginTop: "0.5rem" } }, [
              createEl("button", {
                className: "btn btn-ghost",
                text: item.pinned ? "Unpin" : "Pin",
                dataset: { pinId: item.id, pinned: item.pinned ? "false" : "true" },
              }),
            ])
          );
        }
        return createEl("div", { className: "card", style: { background: "var(--bg)" } }, children);
      })
    );
  } else {
    sharedItemsEl.replaceChildren(
      createEl("p", { className: "status-text" }, [
        "No shared material yet. ",
        createEl("a", { text: "Add a file to your Vault", attrs: { href: "/vault" } }),
        " and share it with your section, or check back after a classmate shares.",
      ])
    );
  }

  async function signedUrl(itemId, download) {
    const res = await apiFetch(
      `/api/vault/items/${encodeURIComponent(itemId)}/download-url${download ? "?download=true" : ""}`
    );
    return res.url;
  }
  sharedItemsEl.querySelectorAll("[data-open-item]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      // Open the tab first so popup blockers allow it, then point it at
      // the short-lived signed URL the permission check issued.
      const tab = window.open("", "_blank");
      if (tab) tab.opener = null;
      try {
        const url = safeExternalHref(await signedUrl(btn.dataset.openItem, false), "");
        if (!url) throw new Error("The item link was not a safe web address.");
        if (tab) tab.location = url;
        else window.location.href = url;
      } catch (err) {
        tab?.close();
        showToast(`Could not open this item: ${err.message}`, "error");
      }
    });
  });
  sharedItemsEl.querySelectorAll("[data-download-item]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const url = safeExternalHref(await signedUrl(btn.dataset.downloadItem, true), "");
        if (!url) throw new Error("The download link was not a safe web address.");
        const link = document.createElement("a");
        link.href = url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        document.body.appendChild(link);
        link.click();
        link.remove();
      } catch (err) {
        showToast(`Download unavailable: ${err.message}`, "error");
      }
    });
  });
  sharedItemsEl.querySelectorAll("[data-open-note]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const body = sharedItemsEl.querySelector(
        `[data-note-body="${CSS.escape(btn.dataset.openNote)}"]`
      );
      if (body) {
        body.hidden = !body.hidden;
        btn.textContent = body.hidden ? "Read note" : "Hide note";
      }
    });
  });
  sharedItemsEl.querySelectorAll("[data-pin-id]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiFetch(`/api/sections/${encodeURIComponent(sectionId)}/items/${encodeURIComponent(btn.dataset.pinId)}/pin`, {
          method: "POST", body: JSON.stringify({ pinned: btn.dataset.pinned === "true" }),
        });
        await loadSection(sectionId);
      } catch (err) { showToast(err.message, "error"); }
    });
  });
  bindSafetyActions(sharedItemsEl, () => loadSection(sectionId));

  const notes = res.notes || [];
  if (notes.length) {
    notesListEl.replaceChildren(
      ...notes.map((n) => {
        const pills = [];
        if (n.pinned) pills.push(createEl("span", { className: "pill", text: "Pinned by CR" }));
        pills.push(createEl("span", { className: "pill", text: "Shared with section" }));
        if (n.contributorName || n.authorName) {
          pills.push(
            createEl("span", {
              className: "pill",
              text: `Shared by ${n.contributorName || n.authorName}`,
            })
          );
        }
        return createEl("div", { className: "card", style: { background: "var(--bg)" } }, [
          createEl("div", { className: "nav-actions", style: { justifyContent: "space-between" } }, [
            createEl("strong", { text: n.title }),
            createEl("span", { className: "badge", text: n.topic }),
          ]),
          createEl("div", { className: "pill-list" }, pills),
          createEl("p", { text: n.content, style: { margin: "0.4rem 0" } }),
          createEl("div", { className: "nav-actions", style: { justifyContent: "space-between" } }, [
            createEl("small", { text: n.topic || "", style: { color: "var(--muted)" } }),
            createEl("span", { className: "nav-actions" }, [
              createEl("button", {
                className: "btn btn-secondary",
                text: `Upvote (${(n.upvotes || []).length})`,
                attrs: { disabled: readOnly },
                dataset: { upvoteId: n.id },
              }),
              safetyButtonsElement({
                targetType: "section_note",
                targetId: n.id,
                authorUid: n.uid,
                currentUid: ctx.user.uid,
              }),
            ]),
          ]),
        ]);
      })
    );
  } else {
    notesListEl.replaceChildren(
      createEl("p", {
        className: "status-text",
        text: "No shared notes yet. Share the first note above so your section can study from it.",
      })
    );
  }
  notesListEl.querySelectorAll("[data-upvote-id]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiFetch(`/api/sections/${encodeURIComponent(sectionId)}/notes/${encodeURIComponent(btn.dataset.upvoteId)}/upvote`, { method: "POST" });
        await loadSection(sectionId);
      } catch (err) { showToast(err.message, "error"); }
    });
  });
  bindSafetyActions(notesListEl, () => loadSection(sectionId));
  const shareBtn = document.getElementById("share-note-btn");
  if (shareBtn) shareBtn.disabled = readOnly;
}

async function init() {
  ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;
  const res = await apiFetch("/api/sections");
  const sections = res.sections || [];
  sectionSelect.replaceChildren(
    ...sections.map((s) =>
      createOption(
        s.id,
        `${s.name || s.id} - ${s.courseCode || s.courseId || ""} ${s.courseTitle || ""} (${s.memberCount ?? (s.members || []).length} member${(s.memberCount ?? (s.members || []).length) === 1 ? "" : "s"})`
      )
    )
  );
  if (!sections.length) {
    sectionMeta.textContent = "You have not joined a section yet. Add your courses and section in Profile.";
    sharedItemsEl.replaceChildren(
      createEl("p", { className: "status-text" }, [
        "No section space yet. ",
        createEl("a", { text: "Fix your academic details in Profile", attrs: { href: "/profile" } }),
        ".",
      ])
    );
    notesListEl.replaceChildren();
    return;
  }
  const wanted = new URLSearchParams(window.location.search).get("section");
  const initial = sections.some((s) => s.id === wanted) ? wanted : sections[0].id;
  sectionSelect.value = initial;
  await loadSection(initial);
}

sectionSelect?.addEventListener("change", () => {
  const url = new URL(window.location.href);
  url.searchParams.set("section", sectionSelect.value);
  window.history.replaceState({}, document.title, url);
  loadSection(sectionSelect.value).catch(reportAsyncError);
});

noteForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const sectionId = sectionSelect.value;
  if (!sectionId) return;
  try {
    await apiFetch(`/api/sections/${encodeURIComponent(sectionId)}/notes`, {
      method: "POST",
      body: JSON.stringify({
        title: document.getElementById("note-title").value.trim(),
        topic: document.getElementById("note-topic").value.trim(),
        content: document.getElementById("note-content").value.trim(),
      }),
    });
    noteForm.reset();
    showToast("Shared with your section", "success");
    await loadSection(sectionId);
  } catch (err) { showToast(err.message, "error"); }
});

init().catch((err) => {
  sectionMeta.textContent = `Could not load your section: ${err.message}. Reload to try again.`;
  reportAsyncError(err);
});
