import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindTopbarActions, escapeHtml, initTheme, showToast } from "../lib/ui.js";
import { createSectionPicker, normalizeSectionCode } from "../lib/section-picker.js";

initTheme();
bindTopbarActions();

async function init() {
  const ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;

  const res = await apiFetch("/api/social/profile");
  const p = res.profile;
  const stats = res.stats || {};

  document.getElementById("profile-badge").textContent = `${p.uniName} • ${p.role}`;
  document.getElementById("profile-name").textContent = p.name || p.email;
  document.getElementById("profile-meta").textContent = `${p.degree} • Semester ${p.semester} • Section ${p.sectionName}`;
  document.getElementById("profile-stats").innerHTML = `
    <span class="pill">Vault items: ${escapeHtml(stats.vaultItems ?? 0)}</span>
    <span class="pill">Feed posts: ${escapeHtml(stats.posts ?? 0)}</span>
    <span class="pill">Reputation: ${escapeHtml(p.reputation ?? 0)}</span>
  `;

  document.getElementById("p-name").value = p.name || "";
  document.getElementById("p-skills").value = (p.skills || []).join(", ");
  document.getElementById("p-interests").value = (p.interests || []).join(", ");
  document.getElementById("p-goals").value = p.goals || "";
  document.getElementById("p-visibility").value = p.privacy?.profileVisibility || "public";
  document.getElementById("p-email-reminders").checked = p.emailDeadlineReminders === true;
  document.getElementById("p-email-conflicts").checked = p.emailConflictAlerts === true;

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
            allowMessages: "verified",
            showActivity: true,
          },
        }),
      });
      showToast("Changes saved", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  });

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

init();
