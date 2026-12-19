import { apiFetch, cachedApiFetch } from "../lib/api.js?v=20261219-19";
import { MAX_UPLOAD_BYTES, uploadStudyFile } from "../lib/upload.js?v=20261219-19";
import { requireAuth } from "../lib/guard.js?v=20261219-19";
import {
  bindTopbarActions,
  createEl,
  createOption,
  initTheme,
  reportAsyncError,
  safeExternalHref,
  showToast,
} from "../lib/ui.js?v=20261219-19";
import { renderAiBudget } from "../lib/quota.js?v=20261219-19";

initTheme();
bindTopbarActions();

const MAX_WEEK = 16;
const LARGE_PDF_PREVIEW_BYTES = 5 * 1024 * 1024;
// Ingest runs the organizer, moderation, and indexing inline, so a large
// scanned PDF can take well over the default 30 second request timeout.
// Give those calls room to finish instead of reporting a false failure
// while the server is still filing the item.
const INGEST_TIMEOUT_MS = 180000;
const signedUrlCache = new Map();
const EXTENSION_MIME = {
  pdf: "application/pdf",
  pptx: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  txt: "text/plain",
  md: "text/markdown",
  png: "image/png",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  webp: "image/webp",
};
const CATEGORY_LABELS = {
  lecture: "Lecture",
  slides: "Slides",
  notes: "Notes",
  outline: "Course outline",
  assignment: "Assignment",
  lab: "Lab",
  past_paper: "Past paper",
  reading: "Reading",
  other: "Other",
};

const state = {
  user: null,
  profile: null,
  items: [],
  courses: [],
  sections: [],
  semester: null,
  // Selected folder: { semester, courseId } where courseId "" = Unsorted, null = whole semester / all.
  selected: { semester: null, courseId: null, week: null },
  openItemId: null,
};

const el = {
  tree: document.getElementById("vault-tree"),
  heading: document.getElementById("folder-heading"),
  hint: document.getElementById("folder-hint"),
  itemsList: document.getElementById("items-list"),
  pendingList: document.getElementById("pending-list"),
  itemsEmpty: document.getElementById("items-empty"),
  itemsCount: document.getElementById("items-count"),
  fileInput: document.getElementById("file-input"),
  dropZone: document.getElementById("drop-zone"),
  linkForm: document.getElementById("link-form"),
  noteForm: document.getElementById("note-form"),
  dialog: document.getElementById("item-dialog"),
  dialogTitle: document.getElementById("dialog-title"),
  dialogMeta: document.getElementById("dialog-meta"),
  dialogPreview: document.getElementById("dialog-preview"),
  dialogDigest: document.getElementById("dialog-digest"),
  moveForm: document.getElementById("move-form"),
  moveCourse: document.getElementById("move-course"),
  moveWeek: document.getElementById("move-week"),
  moveTitle: document.getElementById("move-title"),
  deleteBtn: document.getElementById("delete-btn"),
  confirmDialog: document.getElementById("confirm-dialog"),
  confirmDelete: document.getElementById("confirm-delete"),
  confirmCancel: document.getElementById("confirm-cancel"),
};

// ------------------------------------------------------------------ helpers

function courseLabel(courseId) {
  const course = state.courses.find((c) => c.id === courseId);
  return course ? `${course.code} ${course.title}` : courseId;
}

function filedInLabel(item) {
  if (!item.courseId) return "Unsorted";
  let label = `${item.courseCode || item.courseId} ${item.courseTitle || ""}`.trim();
  if (item.week) label += ` › Week ${item.week}`;
  return label;
}

function formatBytes(bytes) {
  if (!bytes && bytes !== 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDate(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  return Number.isNaN(date.getTime())
    ? ""
    : date.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

function mimeFor(file) {
  if (file.type) return file.type;
  const ext = file.name.split(".").pop()?.toLowerCase() || "";
  return EXTENSION_MIME[ext] || "";
}

function safeFileName(name) {
  const cleaned = name.replace(/[^A-Za-z0-9._-]+/g, "_").replace(/^_+|_+$/g, "");
  return (cleaned || "file").slice(-120);
}

function semesterOf(item) {
  return item.semester ?? state.semester;
}

function itemsInSelection() {
  const { semester, courseId, week } = state.selected;
  return state.items.filter((item) => {
    if (semester !== null && semesterOf(item) !== semester) return false;
    if (courseId === "") return !item.courseId;
    if (courseId !== null && item.courseId !== courseId) return false;
    if (week !== null && item.week !== week) return false;
    return true;
  });
}

// ------------------------------------------------------------------ tree

function treeButton(label, count, selection) {
  const { semester, courseId, week } = state.selected;
  const current =
    selection.semester === semester && selection.courseId === courseId && selection.week === week;
  return createEl(
    "button",
    {
      className: "tree-btn",
      attrs: { type: "button", "aria-current": current ? "true" : null },
      dataset: {
        semester: selection.semester ?? "",
        course: selection.courseId === null ? "__all__" : selection.courseId,
        week: selection.week ?? "",
      },
    },
    [
      createEl("span", { text: label }),
      createEl("span", {
        className: "tree-count",
        text: count,
        attrs: { "aria-label": `${count} item${count === 1 ? "" : "s"}` },
      }),
    ]
  );
}

function renderTree() {
  const semesters = new Set([state.semester, ...state.items.map(semesterOf)].filter((s) => s != null));
  const sorted = [...semesters].sort((a, b) => b - a);

  const nodes = [
    createEl("ul", {}, [
      createEl("li", {}, [
        treeButton("All material", state.items.length, { semester: null, courseId: null, week: null }),
      ]),
    ]),
  ];
  for (const semester of sorted) {
    const semItems = state.items.filter((i) => semesterOf(i) === semester);
    // Enrolled courses first (catalog order), then any older courses found on items.
    const courseIds = new Set(semester === state.semester ? state.courses.map((c) => c.id) : []);
    semItems.forEach((i) => i.courseId && courseIds.add(i.courseId));

    nodes.push(createEl("p", { className: "tree-semester", text: `Semester ${semester}` }));
    const listItems = [
      createEl("li", {}, [
        treeButton("Everything this semester", semItems.length, { semester, courseId: null, week: null }),
      ]),
    ];
    for (const courseId of courseIds) {
      const courseItems = semItems.filter((i) => i.courseId === courseId);
      const weeks = [...new Set(courseItems.map((i) => i.week).filter(Boolean))].sort((a, b) => a - b);
      const courseLi = createEl("li", {}, [
        treeButton(courseLabel(courseId), courseItems.length, { semester, courseId, week: null }),
      ]);
      if (weeks.length) {
        courseLi.appendChild(
          createEl(
            "ul",
            {},
            weeks.map((week) => {
              const count = courseItems.filter((i) => i.week === week).length;
              return createEl("li", {}, [treeButton(`Week ${week}`, count, { semester, courseId, week })]);
            })
          )
        );
      }
      listItems.push(courseLi);
    }
    const unsorted = semItems.filter((i) => !i.courseId).length;
    listItems.push(
      createEl("li", {}, [treeButton("Unsorted", unsorted, { semester, courseId: "", week: null })])
    );
    nodes.push(createEl("ul", {}, listItems));
  }
  el.tree.replaceChildren(...nodes);
}

el.tree.addEventListener("click", (event) => {
  const btn = event.target.closest(".tree-btn");
  if (!btn) return;
  const semester = btn.dataset.semester === "" ? null : Number(btn.dataset.semester);
  const course = btn.dataset.course === "__all__" ? null : btn.dataset.course;
  const week = btn.dataset.week === "" ? null : Number(btn.dataset.week);
  state.selected = { semester, courseId: course, week };
  const searchResults = document.getElementById("vault-search-results");
  if (searchResults) searchResults.replaceChildren();
  const searchInput = document.getElementById("vault-search-q");
  if (searchInput) searchInput.value = "";
  render();
  if (isPhoneTree()) {
    setTreeOpen(false);
    treeToggle.focus();
  } else {
    document.querySelector(".tree-btn[aria-current='true']")?.focus();
  }
});

// On phones the folder tree folds into a "Folder" button so the items come first.
const treeCard = document.querySelector(".vault-tree-card");
const treeToggle = document.getElementById("tree-toggle");
const phoneTree = window.matchMedia("(max-width: 859px)");

function isPhoneTree() {
  return phoneTree.matches;
}

function setTreeOpen(open) {
  treeCard.classList.toggle("is-open", open);
  treeToggle.setAttribute("aria-expanded", String(open));
}

treeToggle.addEventListener("click", () => setTreeOpen(!treeCard.classList.contains("is-open")));

// ------------------------------------------------------------------ list

function folderTitle() {
  const { semester, courseId, week } = state.selected;
  if (semester === null) return "All material";
  if (courseId === "") return `Semester ${semester} › Unsorted`;
  if (courseId === null) return `Semester ${semester}`;
  return week ? `${courseLabel(courseId)} › Week ${week}` : courseLabel(courseId);
}

/** The folder hint sent with new items, so uploads into a course folder stay there. */
function uploadTarget() {
  const { semester, courseId, week } = state.selected;
  const isCurrent = semester === state.semester;
  const enrolled = state.courses.some((c) => c.id === courseId);
  if (!isCurrent || !courseId || !enrolled) return { courseId: null, week: null };
  return { courseId, week };
}

function renderHeading() {
  el.heading.textContent = folderTitle();
  document.getElementById("tree-current").textContent = folderTitle();
  const target = uploadTarget();
  el.hint.textContent = target.courseId
    ? `New items go into ${courseLabel(target.courseId)}${target.week ? ` › Week ${target.week}` : ""}. The Organizer adds a title, tags and a summary.`
    : "New items are filed into the right course and week by the Organizer agent.";
}

function itemRow(item) {
  const category = CATEGORY_LABELS[item.category] || "Other";
  const retryWhen = item.ingestRetry?.nextRetryAt
    ? new Date(item.ingestRetry.nextRetryAt).toLocaleString(undefined, {
        day: "numeric", month: "short", hour: "numeric", minute: "2-digit",
      })
    : "";
  const pills = [];
  if (item.status === "queued_retry") {
    pills.push(
      createEl("span", {
        className: "pill pill-warn",
        text: `Queued for retry${retryWhen ? `, next try ${retryWhen}` : ""}`,
      }),
      createEl("button", {
        className: "btn btn-secondary btn-small",
        text: "Retry now",
        attrs: { type: "button" },
        dataset: { retryIngest: item.id },
      })
    );
  } else if (item.status === "needs_review") {
    pills.push(createEl("span", { className: "pill pill-warn", text: "Needs review" }));
  } else if (item.status === "processing") {
    pills.push(createEl("span", { className: "pill", text: "Processing" }));
  }
  const visibilityLabel =
    item.visibility === "section"
      ? item.sectionScope === "all"
        ? "Shared with all sections of this course"
        : "Shared with my section"
      : item.visibility === "university" || item.visibility === "public"
        ? "Shared with university"
        : "Private";
  if (item.pinned) pills.push(createEl("span", { className: "pill", text: "Pinned by CR" }));
  pills.push(createEl("span", { className: "pill", text: visibilityLabel }));
  if (item.contributorName) {
    pills.push(
      createEl("span", {
        className: "pill",
        text: `${item.visibility === "private" ? "Added by" : "Shared by"} ${item.contributorName}`,
      })
    );
  }
  if (item.semester) pills.push(createEl("span", { className: "pill", text: `Semester ${item.semester}` }));
  if (item.kind === "link" && item.linkStatus === "reference_only") {
    pills.push(
      createEl("span", { className: "pill pill-warn", text: "Reference only, not read by the tutor" })
    );
  } else if (item.kind === "link" && item.linkStatus === "fetched") {
    pills.push(createEl("span", { className: "pill", text: "Link read and summarized" }));
  }
  for (const tag of item.tags || []) {
    pills.push(createEl("span", { className: "pill", text: `#${tag}` }));
  }
  const kind = item.kind === "file" ? formatBytes(item.sizeBytes) : item.kind === "link" ? "Link" : "Note";
  return createEl("li", { className: "vault-item", dataset: { id: item.id } }, [
    createEl("h3", { className: "vault-item-title" }, [
      createEl("button", {
        text: item.title || "Untitled",
        attrs: { type: "button" },
        dataset: { open: item.id },
      }),
    ]),
    createEl("div", {
      className: "vault-item-meta",
      text: `${filedInLabel(item)} · ${category} · ${kind} · ${formatDate(item.createdAt)}`,
    }),
    createEl("div", { className: "pill-list" }, pills),
  ]);
}

function renderList() {
  const items = itemsInSelection();
  el.itemsList.replaceChildren(...items.map(itemRow));
  el.itemsEmpty.hidden = items.length > 0;
  el.itemsCount.textContent = `${items.length} item${items.length === 1 ? "" : "s"}`;
}

function render() {
  renderTree();
  renderHeading();
  renderList();
}

el.itemsList.addEventListener("click", async (event) => {
  const retryBtn = event.target.closest("[data-retry-ingest]");
  if (retryBtn) {
    retryBtn.disabled = true;
    try {
      const result = await apiFetch(
        `/api/vault/items/${encodeURIComponent(retryBtn.dataset.retryIngest)}/retry-ingest`,
        { method: "POST", timeoutMs: INGEST_TIMEOUT_MS }
      );
      state.items = state.items.filter((i) => i.id !== retryBtn.dataset.retryIngest);
      announceFiled(result);
      renderAiBudget().catch(reportAsyncError);
    } catch (err) {
      showToast(err.message, "error");
      retryBtn.disabled = false;
    }
    return;
  }
  const btn = event.target.closest("[data-open]");
  if (btn) openItem(btn.dataset.open);
});

// ------------------------------------------------------------------ data

async function loadItems() {
  const data = await cachedApiFetch("/api/vault/items?limit=500", 30 * 1000);
  state.items = data.items || [];
  state.courses = data.courses || [];
  state.sections = data.sections || [];
  state.semester = data.semester ?? state.profile?.semester ?? null;
  if (state.selected.semester === null && state.selected.courseId === null) {
    // Start in the current semester when there is one.
    state.selected = { semester: state.semester, courseId: null, week: null };
  }
}

function upsertItem(item) {
  const index = state.items.findIndex((i) => i.id === item.id);
  if (index >= 0) state.items[index] = { ...state.items[index], ...item };
  else state.items.unshift(item);
}

function addPending(label) {
  const li = createEl("li", { className: "vault-item is-pending" }, [
    createEl("h3", { className: "vault-item-title", text: label }),
    createEl("div", {
      className: "vault-item-meta",
      text: "Uploading and filing… the Organizer is reading it.",
      attrs: { role: "status" },
    }),
  ]);
  el.pendingList.appendChild(li);
  return () => li.remove();
}

async function undoFiling(runId) {
  try {
    const res = await apiFetch(`/api/agents/runs/${encodeURIComponent(runId)}/undo`, { method: "POST" });
    upsertItem(res.item);
    render();
    showToast(`Undone, moved back to ${res.filedIn}.`, "success");
  } catch (err) {
    showToast(`Could not undo: ${err.message}`, "error");
  }
}

function showUploadNextSteps(result) {
  const panel = document.getElementById("upload-next");
  const text = document.getElementById("upload-next-text");
  const actions = document.getElementById("upload-next-actions");
  if (!panel || !text || !actions) return;
  const item = result.item;
  const courseQuery = item.courseId ? `?course=${encodeURIComponent(item.courseId)}` : "";
  const hasDigest = Boolean(item.summary || item.flashcards?.length);
  text.textContent = hasDigest
    ? `Filed in ${result.filedIn}. Your summary and flashcards are ready, or study it with the tutor and a quiz.`
    : `Filed in ${result.filedIn}. Open it to check it, or study it with the tutor and a quiz.`;
  actions.replaceChildren(
    createEl("button", {
      className: "btn btn-primary",
      text: hasDigest ? "See summary and flashcards" : "Open item",
      attrs: { type: "button" },
      dataset: { uploadOpen: item.id },
    }),
    createEl("a", { className: "btn btn-secondary", text: "Ask the tutor", attrs: { href: `study.html${courseQuery}` } }),
    createEl("a", {
      className: "btn btn-secondary",
      text: "Make a quiz",
      attrs: { href: `study.html${courseQuery}${courseQuery ? "&" : "?"}action=quiz` },
    })
  );
  panel.hidden = false;
  actions.querySelector("[data-upload-open]")?.addEventListener("click", () => openItem(item.id));
}

function announceFiled(result) {
  upsertItem(result.item);
  render();
  showUploadNextSteps(result);
  const failed = result.item.status === "needs_review";
  const queued = result.item.status === "queued_retry";
  const shared = result.sharingStatus === "shared"
    ? ` Shared as ${result.item.visibility === "section" ? (result.item.sectionScope === "all" ? "All sections of this course" : "My section only") : "Public (university)"}.`
    : "";
  const message = result.sharingMessage
    ? `Filed in ${result.filedIn}. ${result.sharingMessage}`
    : queued
      ? `Saved. AI filing is paused, likely quota, so this is queued for retry instead of lost. ${result.item.ingestRetry?.nextRetryAt ? `Next try around ${new Date(result.item.ingestRetry.nextRetryAt).toLocaleString()}.` : ""} You can also choose Retry now on the item.`
      : failed
        ? `Saved to ${result.filedIn}, but the agents could not read it after several tries. Open it to check where it is filed.`
        : `Filed in ${result.filedIn}.${shared}`;
  showToast(message, failed || queued || result.sharingMessage ? "error" : "success", result.undoRunId
    ? { action: { label: "Undo", onClick: () => { undoFiling(result.undoRunId).catch(reportAsyncError); } } }
    : {});
}

async function ingest(payload) {
  return apiFetch("/api/vault/ingest", {
    method: "POST",
    timeoutMs: INGEST_TIMEOUT_MS,
    body: JSON.stringify({
      ...payload,
      ...uploadTarget(),
      visibility: document.querySelector('input[name="add-visibility"]:checked')?.value || "private",
      sectionScope: document.querySelector('input[name="add-section-scope"]:checked')?.value || "own",
    }),
  });
}

async function uploadFile(file) {
  const mimeType = mimeFor(file);
  if (!mimeType || !Object.values(EXTENSION_MIME).includes(mimeType)) {
    showToast(`${file.name}: this file type is not supported.`, "error");
    return;
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    showToast(`${file.name} is larger than 30 MB.`, "error");
    return;
  }

  const done = addPending(file.name);
  try {
    const uploaded = await uploadStudyFile(file, mimeType);
    const result = await ingest({
      kind: "file",
      storagePath: uploaded.storagePath,
      contentHash: uploaded.contentHash,
      fileName: file.name.slice(0, 255),
      mimeType,
      sizeBytes: file.size,
    });
    announceFiled(result);
  } catch (err) {
    if (err.isTimeout) {
      // The server may still be filing it. Reload the list instead of
      // telling the student the upload failed.
      showToast(`${file.name} is still being filed. It will appear in your vault shortly.`, "success");
      loadItems().then(render).catch(reportAsyncError);
    } else {
      showToast(`${file.name}: ${err.message}`, "error");
    }
  } finally {
    done();
  }
}

async function uploadFiles(files) {
  for (const file of files) {
    // One at a time keeps Gemini requests and toasts readable.
    // eslint-disable-next-line no-await-in-loop
    await uploadFile(file);
  }
}

// ------------------------------------------------------------------ add forms

document.querySelectorAll('input[name="add-visibility"]').forEach((radio) => {
  radio.addEventListener("change", () => {
    const field = document.getElementById("add-section-scope-field");
    if (field) field.hidden = radio.value !== "section" || !radio.checked;
  });
});

document.querySelectorAll('input[name="add-kind"]').forEach((radio) => {
  radio.addEventListener("change", () => {
    document.querySelectorAll(".add-panel").forEach((panel) => {
      panel.hidden = panel.dataset.kind !== radio.value;
    });
  });
});

el.fileInput.addEventListener("change", async () => {
  const files = [...el.fileInput.files];
  el.fileInput.value = "";
  await uploadFiles(files);
});

["dragenter", "dragover"].forEach((type) =>
  el.dropZone.addEventListener(type, (event) => {
    event.preventDefault();
    el.dropZone.classList.add("is-dragging");
  })
);
["dragleave", "drop"].forEach((type) =>
  el.dropZone.addEventListener(type, () => el.dropZone.classList.remove("is-dragging"))
);
el.dropZone.addEventListener("drop", async (event) => {
  event.preventDefault();
  await uploadFiles([...(event.dataTransfer?.files || [])]);
});

async function submitSimple(form, payload, label) {
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  const done = addPending(label);
  try {
    announceFiled(await ingest(payload));
    form.reset();
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    done();
    button.disabled = false;
  }
}

el.linkForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const url = document.getElementById("link-url").value.trim();
  const title = document.getElementById("link-title").value.trim();
  submitSimple(el.linkForm, { kind: "link", url, title: title || null }, title || url).catch(reportAsyncError);
});

el.noteForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const text = document.getElementById("note-text").value;
  const title = document.getElementById("note-title").value.trim();
  if (!text.trim()) {
    showToast("Write something in the note first.", "error");
    return;
  }
  submitSimple(el.noteForm, { kind: "note", text, title: title || null }, title || "Note").catch(reportAsyncError);
});

// ------------------------------------------------------------------ details dialog

function list(items) {
  return createEl("ul", {}, items.map((i) => createEl("li", { text: i })));
}

function renderOutline(outline) {
  const parts = [];
  const instructor = outline.instructor || {};
  const info = [instructor.name, instructor.email, instructor.office, instructor.officeHours].filter(Boolean);
  if (info.length) {
    parts.push(createEl("p", {}, [createEl("strong", { text: "Instructor:" }), ` ${info.join(" · ")}`]));
  }
  if (outline.weeklyTopics?.length) {
    parts.push(
      createEl("table", { className: "outline-table" }, [
        createEl("caption", { className: "sr-only", text: "Weekly topics" }),
        createEl("thead", {}, [
          createEl("tr", {}, [
            createEl("th", { text: "Week", attrs: { scope: "col" } }),
            createEl("th", { text: "Topic", attrs: { scope: "col" } }),
          ]),
        ]),
        createEl(
          "tbody",
          {},
          outline.weeklyTopics.map((w) =>
            createEl("tr", {}, [createEl("td", { text: w.week }), createEl("td", { text: w.topic })])
          )
        ),
      ])
    );
  }
  if (outline.gradingWeights?.length) {
    parts.push(
      createEl("h4", { text: "Grading" }),
      list(outline.gradingWeights.map((g) => `${g.component}: ${g.weightPct}%`))
    );
  }
  if (outline.assessments?.length) {
    parts.push(
      createEl("h4", { text: "Assessments" }),
      list(
        outline.assessments.map((a) =>
          [a.title, a.date || (a.week ? `week ${a.week}` : "date not stated"), a.weightPct != null ? `${a.weightPct}%` : ""]
            .filter(Boolean)
            .join(", ")
        )
      )
    );
  }
  if (!parts.length) return null;
  return createEl("section", { className: "stack" }, [
    createEl("h3", { className: "vault-subtitle", text: "Course outline (Outline Parser)" }),
    ...parts,
  ]);
}

function renderDigest(item) {
  const sections = [];
  if (item.summary) {
    const children = [
      createEl("h3", { className: "vault-subtitle", text: "Summary (Lecture Digest)" }),
      createEl("p", { text: item.summary }),
    ];
    if (item.keyPoints?.length) {
      children.push(createEl("h4", { text: "Key points" }), list(item.keyPoints));
    }
    sections.push(createEl("section", { className: "stack" }, children));
  }
  if (item.flashcards?.length) {
    sections.push(
      createEl("section", { className: "stack" }, [
        createEl("h3", { className: "vault-subtitle", text: "Flashcards" }),
        createEl(
          "div",
          { className: "flashcards" },
          item.flashcards.map((f) =>
            createEl("details", {}, [
              createEl("summary", { text: f.question }),
              createEl("p", { text: f.answer }),
            ])
          )
        ),
      ])
    );
  }
  if (item.outline) {
    const outlineSection = renderOutline(item.outline);
    if (outlineSection) sections.push(outlineSection);
  }
  return sections;
}

async function signedFileUrl(item) {
  const cached = signedUrlCache.get(item.id);
  if (cached && cached.expiresAt > Date.now()) return cached.url;
  const { url } = await apiFetch(`/api/vault/items/${encodeURIComponent(item.id)}/download-url`);
  const safeUrl = safeExternalHref(url, "");
  if (!safeUrl) throw new Error("The preview link was not a safe web address.");
  // Signed URLs live for five minutes. Reuse one briefly so closing and
  // reopening an item does not repeat the permission and signing round trip.
  signedUrlCache.set(item.id, { url: safeUrl, expiresAt: Date.now() + 4 * 60 * 1000 });
  return safeUrl;
}

function renderLargePdfPrompt(item) {
  const card = createEl("div", { className: "vault-preview-card stack" });
  card.append(
    createEl("h3", { className: "vault-subtitle", text: "Large PDF" }),
    createEl("p", {
      className: "status-text",
      text: `${formatBytes(item.sizeBytes)} PDF. The preview is not loaded automatically, so this page stays fast. Load it here only when you need it, or open the PDF in a new tab.`,
    })
  );
  const actions = createEl("div", { className: "vault-preview-actions" });
  const loadButton = createEl("button", {
    className: "btn btn-primary",
    text: "Load preview",
    attrs: { type: "button" },
  });
  loadButton.addEventListener("click", () => {
    loadButton.disabled = true;
    renderPreview(item, { force: true }).catch(reportAsyncError);
  });
  const openButton = createEl("button", {
    className: "btn btn-secondary",
    text: "Open PDF",
    attrs: { type: "button" },
  });
  openButton.addEventListener("click", async () => {
    openButton.disabled = true;
    openButton.textContent = "Opening...";
    try {
      const safeUrl = await signedFileUrl(item);
      window.open(safeUrl, "_blank", "noopener,noreferrer");
    } catch (err) {
      showToast(`Could not open the PDF: ${err.message}`, "error");
    } finally {
      openButton.disabled = false;
      openButton.textContent = "Open PDF";
    }
  });
  actions.append(loadButton, openButton);
  card.appendChild(actions);
  el.dialogPreview.appendChild(card);
}

async function renderPreview(item, { force = false } = {}) {
  el.dialogPreview.replaceChildren();
  if (item.kind === "note") {
    const pre = document.createElement("pre");
    pre.textContent = item.text || "";
    el.dialogPreview.appendChild(pre);
    return;
  }
  if (item.kind === "link") {
    const safeUrl = safeExternalHref(item.url, "");
    const para = document.createElement("p");
    if (safeUrl) {
      const link = document.createElement("a");
      link.href = safeUrl;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = item.url;
      para.append(link, document.createTextNode(" (opens in a new tab)"));
    } else {
      para.textContent = "This link cannot be opened safely.";
      para.className = "status-text status-error";
    }
    el.dialogPreview.appendChild(para);
    return;
  }
  if (
    item.mimeType === "application/pdf" &&
    Number(item.sizeBytes || 0) > LARGE_PDF_PREVIEW_BYTES &&
    !force
  ) {
    renderLargePdfPrompt(item);
    return;
  }
  const loading = document.createElement("p");
  loading.className = "status-text";
  loading.textContent = item.sizeBytes ? `Loading preview (${formatBytes(item.sizeBytes)})...` : "Loading preview...";
  el.dialogPreview.appendChild(loading);
  try {
    const safeUrl = await signedFileUrl(item);
    if (state.openItemId !== item.id) return;
    el.dialogPreview.replaceChildren();
    if (item.mimeType === "application/pdf") {
      const status = createEl("p", {
        className: "status-text",
        text: "Loading the first pages...",
      });
      const frame = document.createElement("iframe");
      frame.src = `${safeUrl}#toolbar=1&navpanes=0&view=FitH`;
      frame.title = `Preview of ${item.title || "file"}`;
      frame.loading = "lazy";
      frame.addEventListener("load", () => status.remove(), { once: true });
      el.dialogPreview.append(status, frame);
    } else if (item.mimeType?.startsWith("image/")) {
      const img = document.createElement("img");
      img.src = safeUrl;
      img.alt = item.title || "";
      el.dialogPreview.appendChild(img);
    }
    const para = document.createElement("p");
    const link = document.createElement("a");
    link.href = safeUrl;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = `Open ${item.fileName || "file"}`;
    para.append(link, document.createTextNode(" (opens in a new tab)"));
    el.dialogPreview.appendChild(para);
  } catch (err) {
    el.dialogPreview.replaceChildren();
    const para = document.createElement("p");
    para.className = "status-text status-error";
    para.textContent = `Preview unavailable: ${err.message}`;
    el.dialogPreview.appendChild(para);
  }
}

function fillMoveForm(item) {
  el.moveCourse.replaceChildren(
    createOption("", "Unsorted"),
    ...state.courses.map((c) => createOption(c.id, `${c.code} ${c.title}`))
  );
  el.moveCourse.value = state.courses.some((c) => c.id === item.courseId) ? item.courseId : "";
  el.moveWeek.replaceChildren(
    createOption("", "No week"),
    ...Array.from({ length: MAX_WEEK }, (_, i) => createOption(i + 1, `Week ${i + 1}`))
  );
  el.moveWeek.value = item.week ? String(item.week) : "";
  el.moveTitle.value = item.title || "";
}


function visibilityLabel(item) {
  if (item.visibility === "section") {
    return item.sectionScope === "all"
      ? "Shared with all sections of this course"
      : "Shared with my section";
  }
  if (item.visibility === "public" || item.visibility === "university") {
    return "Shared with university";
  }
  return "Private, only you";
}

function sectionOptionLabel(section) {
  const course = section.courseCode || section.courseId || "";
  const members = section.memberCount != null ? `, ${section.memberCount} member${section.memberCount === 1 ? "" : "s"}` : "";
  return `${section.name || section.id}${course ? ` (${course})` : ""}${members}`;
}

function fillVisibilityForm(item) {
  const current = item.visibility === "university" ? "public" : item.visibility || "private";
  document.querySelectorAll('input[name="item-visibility"]').forEach((radio) => {
    radio.checked = radio.value === current;
  });
  const sectionSelect = document.getElementById("visibility-section");
  const matching = state.sections.filter((s) => !item.courseId || s.courseId === item.courseId);
  const options = matching.length ? matching : state.sections;
  sectionSelect.replaceChildren(
    ...options.map((s) => createOption(s.id, sectionOptionLabel(s)))
  );
  if (item.sectionId && options.some((s) => s.id === item.sectionId)) {
    sectionSelect.value = item.sectionId;
  }
  document.querySelectorAll('input[name="item-section-scope"]').forEach((radio) => {
    radio.checked = radio.value === (item.sectionScope === "all" ? "all" : "own");
  });
  const audience = document.getElementById("visibility-audience");
  const sectionField = document.getElementById("visibility-section-field");
  const updateAudience = () => {
    const chosen = document.querySelector('input[name="item-visibility"]:checked')?.value || "private";
    sectionField.hidden = chosen !== "section";
    if (chosen === "private") {
      audience.textContent = "Only you can see this item. Classmates lose access as soon as you save.";
    } else if (chosen === "section") {
      const section = options.find((s) => s.id === sectionSelect.value);
      const scope = document.querySelector('input[name="item-section-scope"]:checked')?.value || "own";
      audience.textContent = !section
        ? "You have no section for this course yet, so this item cannot be shared with a section."
        : scope === "all"
          ? `Students in all sections of this course in your degree and semester can open and download this item, and study answers can use it for them. Your section is ${sectionOptionLabel(section)}.`
          : `Only members of ${sectionOptionLabel(section)} can open and download this item, and study answers can use it for them.`;
    } else {
      audience.textContent =
        "Every verified student at your university can open and download this item, and study answers can use it for them.";
    }
  };
  document.querySelectorAll('input[name="item-visibility"]').forEach((radio) => {
    radio.onchange = updateAudience;
  });
  sectionSelect.onchange = updateAudience;
  document.querySelectorAll('input[name="item-section-scope"]').forEach((radio) => {
    radio.onchange = updateAudience;
  });
  document.getElementById("visibility-current").textContent =
    `Now: ${visibilityLabel(item)}${item.visibility === "section" && item.sectionId ? ` (${item.sectionId})` : ""}.`;
  document.getElementById("download-btn").hidden = item.kind !== "file";
  updateAudience();
}

function openItem(itemId) {
  const item = state.items.find((i) => i.id === itemId);
  if (!item) return;
  state.openItemId = itemId;
  el.dialogTitle.textContent = item.title || "Untitled";
  const bits = [
    filedInLabel(item),
    CATEGORY_LABELS[item.category] || "Other",
    formatDate(item.createdAt),
    item.kind === "file" ? formatBytes(item.sizeBytes) : "",
    item.pinned ? "Pinned by CR" : "",
    visibilityLabel(item),
    item.contributorName
      ? `${item.visibility === "private" ? "Added by" : "Shared by"} ${item.contributorName}`
      : "",
  ];
  if (item.status === "needs_review") bits.push("needs review");
  if (item.status === "queued_retry") {
    bits.push(`queued for retry${item.ingestRetry?.nextRetryAt ? `, next try ${new Date(item.ingestRetry.nextRetryAt).toLocaleString()}` : ""}`);
  }
  el.dialogMeta.textContent = bits.filter(Boolean).join(" · ");
  el.dialogDigest.replaceChildren(...renderDigest(item));
  fillVisibilityForm(item);
  fillMoveForm(item);
  el.dialog.showModal();
  renderPreview(item).catch(reportAsyncError);
}

document.getElementById("dialog-close").addEventListener("click", () => el.dialog.close());
el.dialog.addEventListener("close", () => {
  state.openItemId = null;
  el.dialogPreview.replaceChildren();
});


document.getElementById("visibility-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const itemId = state.openItemId;
  const item = state.items.find((i) => i.id === itemId);
  if (!item) return;
  const visibility = document.querySelector('input[name="item-visibility"]:checked')?.value || "private";
  const sectionId =
    visibility === "section" ? document.getElementById("visibility-section").value || null : null;
  const sectionScope =
    document.querySelector('input[name="item-section-scope"]:checked')?.value || "own";
  if (visibility === "section" && !sectionId) {
    showToast("You have no section for this course yet. Join one from Profile first.", "error");
    return;
  }
  const submit = event.target.querySelector('button[type="submit"]');
  submit.disabled = true;
  try {
    const res = await apiFetch(`/api/vault/items/${encodeURIComponent(itemId)}/visibility`, {
      method: "PATCH",
      timeoutMs: INGEST_TIMEOUT_MS,
      body: JSON.stringify({ visibility, sectionId, sectionScope }),
    });
    upsertItem(res.item);
    render();
    const updated = state.items.find((i) => i.id === itemId);
    fillVisibilityForm(updated);
    showToast(
      res.visibility === "private"
        ? "Now private. Only you can see this item."
        : res.visibility === "section"
          ? res.sectionScope === "all"
            ? "Shared with all sections of this course. Classmates can open it in Section Space."
            : "Shared with your section only. Classmates can open it in Section Space."
          : "Shared with your university.",
      "success"
    );
  } catch (err) {
    // Moderation fails closed: the item keeps its previous visibility.
    showToast(`Visibility unchanged: ${err.message}`, "error");
    fillVisibilityForm(item);
  } finally {
    submit.disabled = false;
  }
});

document.getElementById("download-btn").addEventListener("click", async () => {
  const itemId = state.openItemId;
  if (!itemId) return;
  try {
    const { url } = await apiFetch(
      `/api/vault/items/${encodeURIComponent(itemId)}/download-url?download=true`
    );
    const safeUrl = safeExternalHref(url, "");
    if (!safeUrl) throw new Error("The download link was not a safe web address.");
    const link = document.createElement("a");
    link.href = safeUrl;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    document.body.appendChild(link);
    link.click();
    link.remove();
  } catch (err) {
    showToast(`Download unavailable: ${err.message}`, "error");
  }
});

el.moveForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const itemId = state.openItemId;
  const submit = el.moveForm.querySelector('button[type="submit"]');
  submit.disabled = true;
  try {
    const res = await apiFetch(`/api/vault/items/${encodeURIComponent(itemId)}`, {
      method: "PATCH",
      body: JSON.stringify({
        courseId: el.moveCourse.value || null,
        week: el.moveWeek.value ? Number(el.moveWeek.value) : null,
        title: el.moveTitle.value.trim(),
      }),
    });
    upsertItem(res.item);
    el.dialog.close();
    render();
    showToast(
      res.sharingRetracted
        ? `Moved to ${res.filedIn}. Section sharing was removed because the course changed. Share it again from Who can see this item.`
        : `Moved to ${res.filedIn}.`,
      "success"
    );
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    submit.disabled = false;
  }
});

el.deleteBtn.addEventListener("click", () => el.confirmDialog.showModal());
el.confirmCancel.addEventListener("click", () => el.confirmDialog.close());
el.confirmDelete.addEventListener("click", async () => {
  const itemId = state.openItemId;
  el.confirmDelete.disabled = true;
  try {
    await apiFetch(`/api/vault/items/${encodeURIComponent(itemId)}`, { method: "DELETE" });
    state.items = state.items.filter((i) => i.id !== itemId);
    el.confirmDialog.close();
    el.dialog.close();
    render();
    showToast("Item deleted.", "success");
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    el.confirmDelete.disabled = false;
  }
});

// ------------------------------------------------------------------ init

async function init() {
  const ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;
  state.user = ctx.user;
  state.profile = ctx.profile;
  try {
    renderAiBudget().catch(reportAsyncError);
    await loadItems();
    render();
    const itemParam = new URLSearchParams(window.location.search).get("item");
    if (itemParam && state.items.some((i) => i.id === itemParam)) openItem(itemParam);
  } catch (err) {
    el.tree.replaceChildren(
      createEl("p", {
        className: "status-text status-error",
        text: `Could not load your vault: ${err.message}`,
      })
    );
  }
}

init().catch(reportAsyncError);


function searchExcerpt(item, query) {
  const words = query.toLowerCase().split(/\W+/).filter((w) => w.length >= 2);
  const haystacks = [item.summary, item.linkSummary, (item.keyPoints || []).join(". "), item.text]
    .filter(Boolean)
    .map(String);
  for (const text of haystacks) {
    const lower = text.toLowerCase();
    const at = words.map((w) => lower.indexOf(w)).filter((i) => i >= 0).sort((a, b) => a - b)[0];
    if (at !== undefined) {
      const from = Math.max(0, at - 80);
      const slice = text.slice(from, at + 160).trim();
      return `${from > 0 ? "…" : ""}${slice}${at + 160 < text.length ? "…" : ""}`;
    }
  }
  return haystacks[0] ? haystacks[0].slice(0, 200) : "";
}

async function downloadSearchItem(itemId, btn) {
  btn.disabled = true;
  try {
    const { url } = await apiFetch(
      `/api/vault/items/${encodeURIComponent(itemId)}/download-url?download=true`
    );
    const safeUrl = safeExternalHref(url, "");
    if (!safeUrl) throw new Error("The download link was not a safe web address.");
    const link = document.createElement("a");
    link.href = safeUrl;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    document.body.appendChild(link);
    link.click();
    link.remove();
  } catch (err) {
    showToast(`Download unavailable: ${err.message}`, "error");
  } finally {
    btn.disabled = false;
  }
}

function initVaultSearch() {
  const form = document.getElementById("vault-search-form");
  if (!form) return;
  const results = document.getElementById("vault-search-results");
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const q = document.getElementById("vault-search-q").value.trim();
    if (!q) return;
    const includeArchive = document.getElementById("vault-search-archive").checked;
    const searching = document.createElement("p");
    searching.className = "status-text";
    searching.textContent = "Searching your material across semesters...";
    results.replaceChildren(searching);
    try {
      const res = await apiFetch(`/api/vault/search?q=${encodeURIComponent(q)}&includeArchive=${includeArchive}`);
      const groups = res.groups || [];
      const resultNodes = [createEl("p", { className: "status-text", text: res.ordering || "" })];
      if (groups.length) {
        for (const g of groups) {
          const item = g.primary || {};
          const excerpt = searchExcerpt(item, q);
          const linkUrl = item.kind === "link" ? safeExternalHref(item.url, "") : "";
          const actions = [
            createEl("button", {
              className: "btn btn-secondary btn-small",
              text: "Open",
              attrs: { type: "button" },
              dataset: { searchOpen: item.id },
            }),
          ];
          if (item.kind === "file") {
            actions.push(
              createEl("button", {
                className: "btn btn-ghost btn-small",
                text: "Download",
                attrs: { type: "button" },
                dataset: { searchDownload: item.id },
              })
            );
          }
          if (linkUrl) {
            actions.push(
              createEl("a", {
                className: "btn btn-ghost btn-small",
                text: "Open link",
                attrs: { href: linkUrl, target: "_blank", rel: "noopener noreferrer" },
              })
            );
          }
          const children = [
            createEl("strong", { text: item.title || "Untitled" }),
            createEl("small", {
              text:
                `${item.courseCode || item.courseId || ""}${item.semester ? `, semester ${item.semester}` : ""} • ` +
                `${visibilityLabel(item)} • shared by ${(g.contributors || []).join(", ") || "you"}` +
                `${g.duplicateCount ? ` • ${g.duplicateCount} older version(s) kept` : ""}`,
            }),
          ];
          if (excerpt) children.push(createEl("p", { className: "status-text", text: excerpt }));
          children.push(createEl("div", { className: "nav-actions" }, actions));
          resultNodes.push(
            createEl("div", { className: "card stack", style: { background: "var(--bg)" } }, children)
          );
        }
      } else {
        resultNodes.push(
          createEl("p", {
            className: "status-text",
            text: "No matches you can access. Private material from other students is never searched.",
          })
        );
      }
      results.replaceChildren(...resultNodes);
      const byId = new Map(groups.map((g) => [g.primary?.id, g.primary]));
      results.querySelectorAll("[data-search-open]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const item = byId.get(btn.dataset.searchOpen);
          if (!item) return;
          // Search can surface archived/shared items outside the loaded
          // list; upsert so the detail dialog can open them.
          upsertItem(item);
          openItem(item.id);
        });
      });
      results.querySelectorAll("[data-search-download]").forEach((btn) => {
        btn.addEventListener("click", () => {
          downloadSearchItem(btn.dataset.searchDownload, btn).catch(reportAsyncError);
        });
      });
    } catch (err) {
      results.replaceChildren(
        createEl("p", {
          className: "status-text status-error",
          text: `Search failed: ${err.message}. Try again.`,
        })
      );
    }
  });
}
initVaultSearch();
