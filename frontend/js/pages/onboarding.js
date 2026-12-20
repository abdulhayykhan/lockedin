import { apiFetch, cachedApiFetch } from "../lib/api.js?v=20261220-3";
import { requireAuth } from "../lib/guard.js?v=20261220-3";
import {
  bindTopbarActions,
  createEl,
  createOption,
  initTheme,
  reportAsyncError,
  showToast,
} from "../lib/ui.js?v=20261220-3";
import { pendingInvitePath } from "../lib/invite.js?v=20261220-3";
import { createSectionPicker } from "../lib/section-picker.js?v=20261220-3";
import { renderByokPanel } from "../lib/byok.js?v=20261220-3";

initTheme();
bindTopbarActions();

const uniBadge = document.getElementById("uni-badge");
const degreeSelect = document.getElementById("degree-select");
const coursesList = document.getElementById("courses-list");
const customCoursesList = document.getElementById("custom-courses-list");
const addCourseBtn = document.getElementById("add-course-btn");
const customCodeInput = document.getElementById("custom-code");
const customTitleInput = document.getElementById("custom-title");
const form = document.getElementById("onboarding-form");
const statusEl = document.getElementById("onboarding-status");
const saveBtn = document.getElementById("save-onboarding-btn");

const customCourses = [];
let sectionPicker = null;

function renderCustomCourses() {
  customCoursesList.replaceChildren(
    ...customCourses.map((c, idx) =>
      createEl("span", { className: "pill" }, [
        `${c.code}, ${c.title} `,
        createEl("button", {
          className: "pill-remove",
          text: "×",
          attrs: { type: "button", "aria-label": `Remove ${c.code}` },
          dataset: { idx },
        }),
      ])
    )
  );

  customCoursesList.querySelectorAll("button[data-idx]").forEach((btn) => {
    btn.addEventListener("click", () => {
      customCourses.splice(Number(btn.dataset.idx), 1);
      renderCustomCourses();
    });
  });
}

async function init() {
  const ctx = await requireAuth({ requireOnboarding: false });
  if (!ctx) return;

  const { user, profile } = ctx;
  if (profile?.waitlisted) {
    window.location.replace("/waitlist");
    return;
  }
  if (profile?.onboarded) {
    window.location.replace(pendingInvitePath() || "/dashboard");
    return;
  }
  // Render the optional BYOK panel only for students actually onboarding,
  // after the redirect check, so it never flashes or calls the API for
  // students who are about to leave this page.
  renderByokPanel(document.getElementById("byok-panel"), { onboarding: true }).catch(reportAsyncError);

  try {
    const uniInfo = await apiFetch("/api/tenants/validate-email", {
      method: "POST",
      auth: false,
      body: JSON.stringify({ email: user.email }),
    });
    uniBadge.textContent = `${uniInfo.uniName} (${uniInfo.domain})`;

    const catalog = await cachedApiFetch(`/api/tenants/${encodeURIComponent(uniInfo.uniId)}/catalog`);
    const degrees = catalog.university?.degrees || ["BSCS", "BSSE", "BSAI"];
    degreeSelect.replaceChildren(...degrees.map((d) => createOption(d, d)));

    const semesterSelect = document.getElementById("semester-select");
    sectionPicker = createSectionPicker(document.getElementById("section-picker"), {
      cohorts: catalog.sectionCohorts || [],
      selectOnly: uniInfo.uniId === "dawood-uet",
      getDegree: () => degreeSelect.value,
      getSemester: () => Number(semesterSelect.value),
      onUseCohort: (code, semester) => {
        semesterSelect.value = String(semester);
        sectionPicker.refresh();
      },
    });
    saveBtn.disabled = false;
    const allCourses = catalog.courses || [];
    const isDuetBsaiCatalog = () =>
      uniInfo.uniId === "dawood-uet" && degreeSelect.value === "BSAI" &&
      Number(semesterSelect.value) >= 1 && Number(semesterSelect.value) <= 5;
    const renderCourses = () => {
      const selected = new Set(Array.from(document.querySelectorAll('input[name="courseIds"]:checked')).map((el) => el.value));
      const courses = allCourses.filter((c) => {
        const degrees = c.degrees || (c.degree ? [c.degree] : []);
        if (isDuetBsaiCatalog()) return degrees.includes("BSAI") && Number(c.semester) === Number(semesterSelect.value);
        return !degrees.length || degrees.includes(degreeSelect.value);
      });
      document.getElementById("custom-course-details").hidden = isDuetBsaiCatalog();
      if (isDuetBsaiCatalog()) { customCourses.length = 0; renderCustomCourses(); }
      if (courses.length === 0) {
        coursesList.replaceChildren(createEl("p", { className: "status-text", text: isDuetBsaiCatalog() ? "No listed courses for this semester yet." : "No preloaded courses yet for this campus, add yours below!" }));
        return;
      }
      coursesList.replaceChildren(
        ...courses.map((c) =>
          createEl("label", { className: "course-check" }, [
            createEl("input", { attrs: { type: "checkbox", name: "courseIds", value: c.id, checked: selected.has(c.id) } }),
            createEl("span", {}, [
              createEl("strong", { text: c.code }),
              `, ${c.title}`,
              createEl("br"),
              createEl("small", {
                text: `Sem ${c.semester ?? "-"} • ${c.department ?? ""}`,
                style: { color: "var(--muted)" },
              }),
            ]),
          ])
        )
      );
    };
    degreeSelect.addEventListener("change", () => { sectionPicker.refresh(); renderCourses(); });
    semesterSelect.addEventListener("change", () => { sectionPicker.refresh(); renderCourses(); });
    renderCourses();
  } catch (err) {
    statusEl.replaceChildren(
      `Could not load your university catalog: ${String(err.message).replace(/\.+$/, "")}. `,
      createEl("button", {
        className: "btn btn-secondary btn-small",
        text: "Try again",
        attrs: { type: "button" },
        dataset: { onboardingRetry: "" },
      })
    );
    statusEl.className = "status-text status-error";
    statusEl.querySelector("[data-onboarding-retry]")?.addEventListener("click", () => {
      statusEl.textContent = "Loading your university catalog…";
      statusEl.className = "status-text";
      init().catch(reportAsyncError);
    });
    saveBtn.disabled = true;
  }
}

addCourseBtn?.addEventListener("click", () => {
  const code = customCodeInput.value.trim().toUpperCase();
  const title = customTitleInput.value.trim();
  if (!code || !title) {
    showToast("Enter both course code and title.", "error");
    return;
  }
  customCourses.push({ code, title, department: "Computer Science", creditHours: 3 });
  customCodeInput.value = "";
  customTitleInput.value = "";
  renderCustomCourses();
});

form?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const selectedIds = Array.from(
    document.querySelectorAll('input[name="courseIds"]:checked')
  ).map((el) => el.value);

  if (selectedIds.length === 0 && customCourses.length === 0) {
    showToast("Pick at least one course or add a custom course.", "error");
    return;
  }

  const section = sectionPicker?.value();
  if (!section?.valid) {
    showToast(section?.reason || "Pick your section.", "error");
    document.getElementById("section-picker")?.scrollIntoView({ behavior: "smooth", block: "center" });
    return;
  }

  saveBtn.disabled = true;
  statusEl.textContent = "Saving profile and joining your Section Spaces...";
  statusEl.className = "status-text";

  const splitCsv = (val) =>
    val
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);

  try {
    await apiFetch("/api/onboarding/complete", {
      method: "POST",
      body: JSON.stringify({
        name: document.getElementById("name-input").value.trim(),
        degree: degreeSelect.value,
        semester: Number(document.getElementById("semester-select").value),
        sectionName: section.sectionName,
        confirmNewSection: section.confirmNewSection,
        courseIds: selectedIds,
        customCourses,
        skills: splitCsv(document.getElementById("skills-input").value),
        interests: splitCsv(document.getElementById("interests-input").value),
        goals: document.getElementById("goals-input").value.trim(),
      }),
    });

    const invitePath = pendingInvitePath();
    if (invitePath) {
      showToast("You're all set. Joining your group…", "success");
      window.location.replace(invitePath);
      return;
    }
    // First-day next action instead of dropping a new student on Home cold.
    statusEl.replaceChildren(
      "You're in. Next: ",
      createEl("a", { text: "add your first lecture file", attrs: { href: "/vault" } }),
      ", ",
      createEl("a", { text: "check your section material", attrs: { href: "/section" } }),
      ", or ",
      createEl("a", { text: "open Home", attrs: { href: "/dashboard" } }),
      " for your getting-started checklist."
    );
    statusEl.className = "status-text status-ok";
    showToast("You're all set", "success");
    saveBtn.textContent = "Saved";
  } catch (err) {
    // A double submit, refresh, or second tab can land here after the
    // first request already saved the profile. That is success, not an
    // error to show the student.
    if (/already onboarded/i.test(err.message || "")) {
      showToast("You're all set", "success");
      window.location.replace("/dashboard");
      return;
    }
    let message = err.message;
    try {
      const detail = JSON.parse(err.body || "{}").detail;
      if (detail?.code === "new_section_confirmation_required") {
        const near = (detail.nearMatches || [])
          .map((c) => `${c.name} (${c.memberCount} member${c.memberCount === 1 ? "" : "s"})`)
          .join(", ");
        message = near
          ? `${detail.message} Similar sections: ${near}.`
          : detail.message;
      }
    } catch {
      // Keep the plain message.
    }
    statusEl.textContent = message;
    statusEl.className = "status-text status-error";
    showToast(message, "error");
    saveBtn.disabled = false;
  }
});

init().catch(reportAsyncError);
