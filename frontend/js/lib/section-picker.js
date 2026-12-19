import { createEl } from "./ui.js?v=20261219-16";

/**
 * Catalog-backed section picker shared by onboarding and Profile.
 *
 * Existing cohorts for the chosen degree and semester are listed with
 * their member count so a student joins the real section instead of
 * typing a near-miss that silently isolates them. Creating a new section
 * is a separate, explicit path: type the code, see near matches with
 * member counts, then tick a confirmation that names the new section.
 * Dawood UET uses selectOnly: catalog sections only, no manual entry.
 * The backend enforces the same rule, this is the readable surface.
 */

let pickerCount = 0;

function flat(value) {
  return String(value || "").replace(/[^A-Za-z0-9]+/g, "").toUpperCase();
}

/** Mirror of the backend normalization: "A", "5A", and "BSAI-5A" are one code. */
export function normalizeSectionCode(raw, degree, semester) {
  let code = flat(raw);
  const degreeFlat = flat(degree);
  if (degreeFlat && code.startsWith(degreeFlat) && code.length > degreeFlat.length) {
    code = code.slice(degreeFlat.length);
  }
  const sem = String(semester);
  if (code.startsWith(sem) && code.length > sem.length && /[A-Z]/.test(code[sem.length])) {
    code = code.slice(sem.length);
  }
  return code;
}

function editDistance(a, b) {
  if (Math.abs(a.length - b.length) > 2) return 3;
  let prev = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i += 1) {
    const cur = [i];
    for (let j = 1; j <= b.length; j += 1) {
      cur.push(Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1)));
    }
    prev = cur;
  }
  return prev[b.length];
}

export function cohortName(degree, semester, code) {
  const degreeLabel = flat(degree) ? String(degree).trim().toUpperCase() : "SECTION";
  const semesterLabel = Number.isFinite(Number(semester)) ? Number(semester) : "";
  return `${degreeLabel}-${semesterLabel}${flat(code)}`;
}

function memberLabel(count) {
  const n = Number(count);
  if (!Number.isFinite(n) || n < 0) return "members not counted yet";
  return n === 1 ? "1 member" : `${n} members`;
}

/** Catalog rows are server data: never render undefined fields. */
function cleanCohort(c) {
  const sectionCode = flat(c?.sectionCode);
  return {
    ...c,
    sectionCode,
    name: String(c?.name || cohortName(c?.degree, c?.semester, sectionCode)),
    memberCount: Number.isFinite(Number(c?.memberCount)) ? Number(c.memberCount) : 0,
  };
}

/**
 * @param {HTMLElement} container element the picker renders into
 * @param {{cohorts: object[], getDegree: () => string, getSemester: () => number,
 *          initialCode?: string, onChange?: () => void}} options
 * @returns {{refresh: () => void, value: () => object}}
 */
export function createSectionPicker(container, options) {
  pickerCount += 1;
  const groupName = `section-picker-${pickerCount}`;
  const state = {
    mode: "existing", // "existing" | "new"
    // Normalize like the backend so "BSAI-5A" matches the listed "A".
    selectedCode: options.initialCode
      ? normalizeSectionCode(options.initialCode, options.getDegree?.(), options.getSemester?.())
      : "",
    typedCode: "",
    confirmed: false,
  };

  function cohortsHere() {
    const degree = flat(options.getDegree());
    const semester = Number(options.getSemester());
    const initial = options.initialCode
      ? normalizeSectionCode(options.initialCode, degree, semester)
      : "";
    return (options.cohorts || [])
      .map(cleanCohort)
      .filter(
        (c) => c.sectionCode && flat(c.degree) === degree && Number(c.semester) === semester
      )
      .filter((c) => !options.selectOnly || c.catalog || c.sectionCode === initial);
  }

  function nearMatches(code) {
    if (!code) return [];
    const degree = flat(options.getDegree());
    const semester = Number(options.getSemester());
    return (options.cohorts || [])
      .map(cleanCohort)
      .filter((c) => c.sectionCode && flat(c.degree) === degree)
      .filter((c) => !(Number(c.semester) === semester && c.sectionCode === code))
      .filter((c) => {
        const close =
          editDistance(c.sectionCode, code) <= 1 ||
          c.sectionCode.startsWith(code) ||
          code.startsWith(c.sectionCode);
        return (
          (Number(c.semester) === semester && close) ||
          (c.sectionCode === code && Math.abs(Number(c.semester) - semester) === 1)
        );
      })
      .slice(0, 5);
  }

  function exactMatch(code) {
    return cohortsHere().find((c) => c.sectionCode === code) || null;
  }

  function render() {
    const degree = options.getDegree();
    const semester = Number(options.getSemester());
    const here = cohortsHere();
    if (state.mode === "existing" && !here.some((c) => c.sectionCode === state.selectedCode)) {
      state.selectedCode = here.length === 1 ? here[0].sectionCode : state.selectedCode;
      if (!here.length && !options.selectOnly) state.mode = "new";
    }

    const code = normalizeSectionCode(state.typedCode, degree, semester);
    const exact = state.mode === "new" && code ? exactMatch(code) : null;
    const near = state.mode === "new" && code && !exact ? nearMatches(code) : [];
    const newName = code ? cohortName(degree, semester, code) : "";

    const children = [];
    if (here.length) {
      for (const c of here) {
        children.push(
          createEl("label", { className: "course-check" }, [
            createEl("input", {
              attrs: {
                type: "radio",
                name: groupName,
                value: c.sectionCode,
                checked: state.mode === "existing" && state.selectedCode === c.sectionCode,
              },
            }),
            createEl("span", {}, [
              createEl("strong", { text: c.name }),
              createEl("br"),
              createEl("small", {
                text: `${memberLabel(c.memberCount)} already here. Shared deadlines and material reach this section.`,
              }),
            ]),
          ])
        );
      }
    } else {
      children.push(
        createEl("p", {
          className: "status-text",
          text: options.selectOnly
            ? `No sections are listed yet for ${degree} semester ${semester}. Ask an admin to add your section, then select it here.`
            : `No sections are listed yet for ${degree} semester ${semester}. You will create the first one below.`,
        })
      );
    }
    if (!options.selectOnly) children.push(
      createEl("label", { className: "course-check" }, [
        createEl("input", {
          attrs: { type: "radio", name: groupName, value: "__new__", checked: state.mode === "new" },
        }),
        createEl("span", {}, [
          createEl("strong", { text: "My section is not listed" }),
          createEl("br"),
          createEl("small", {
            text: "Create a new section. Only do this if none of the sections above is yours.",
          }),
        ]),
      ])
    );
    if (!options.selectOnly && state.mode === "new") {
      const codeInput = createEl("input", {
        className: "input",
        attrs: {
          id: `${groupName}-code`,
          type: "text",
          maxlength: "15",
          placeholder: `A, B or ${semester}A`,
          autocapitalize: "characters",
        },
      });
      codeInput.value = state.typedCode;
      children.push(
        createEl("div", { className: "form-field" }, [
          createEl("label", { text: "New section code", attrs: { for: `${groupName}-code` } }),
          codeInput,
          createEl("p", { className: "form-hint" }, [
            "Your section will be ",
            newName
              ? createEl("strong", { text: newName })
              : "named from your degree, semester, and this code",
            ". Classmates must pick the same section to share deadlines and material with you.",
          ]),
        ])
      );
      if (exact) {
        children.push(
          createEl("p", {
            className: "status-text status-ok",
            text: `${exact.name} already exists with ${memberLabel(exact.memberCount)}. You will join that section, no new section is created.`,
          })
        );
      }
      if (near.length) {
        children.push(
          createEl("p", {
            className: "status-text status-error",
            text: "Similar sections already exist. Check this is not a typo:",
          }),
          createEl(
            "div",
            { className: "pill-list" },
            near.map((c) =>
              createEl("button", {
                className: "btn btn-secondary",
                text: `Use ${c.name} (${memberLabel(c.memberCount)})`,
                attrs: { type: "button" },
                dataset: { useCohort: c.sectionCode, useSemester: c.semester },
              })
            )
          )
        );
      }
      if (code && !exact) {
        children.push(
          createEl("label", { className: "course-check" }, [
            createEl("input", {
              attrs: { type: "checkbox", id: `${groupName}-confirm`, checked: state.confirmed },
            }),
            createEl("span", {}, [
              "Create new section ",
              createEl("strong", { text: newName }),
              ". I checked this is not a typo of a listed section.",
            ]),
          ])
        );
      }
    }
    container.replaceChildren(
      createEl(
        "div",
        { className: "stack", attrs: { role: "radiogroup", "aria-label": "Your section" } },
        children
      )
    );

    container.querySelectorAll(`input[name="${groupName}"]`).forEach((radio) => {
      radio.addEventListener("change", () => {
        if (radio.value === "__new__") {
          state.mode = "new";
        } else {
          state.mode = "existing";
          state.selectedCode = radio.value;
          state.confirmed = false;
        }
        render();
        options.onChange?.();
      });
    });
    const codeInput = container.querySelector(`#${groupName}-code`);
    codeInput?.addEventListener("input", () => {
      state.typedCode = codeInput.value;
      state.confirmed = false;
      const cursor = codeInput.selectionStart;
      render();
      const next = container.querySelector(`#${groupName}-code`);
      next?.focus();
      next?.setSelectionRange(cursor, cursor);
      options.onChange?.();
    });
    container.querySelector(`#${groupName}-confirm`)?.addEventListener("change", (e) => {
      state.confirmed = e.target.checked;
      options.onChange?.();
    });
    container.querySelectorAll("[data-use-cohort]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (Number(btn.dataset.useSemester) !== Number(options.getSemester())) {
          // Neighbouring-semester match: the semester choice is the typo.
          options.onUseCohort?.(btn.dataset.useCohort, Number(btn.dataset.useSemester));
          return;
        }
        state.mode = "existing";
        state.selectedCode = btn.dataset.useCohort;
        state.confirmed = false;
        render();
        options.onChange?.();
      });
    });
  }

  function value() {
    const degree = options.getDegree();
    const semester = Number(options.getSemester());
    if (state.mode === "existing") {
      const cohort = exactMatch(state.selectedCode);
      if (!cohort) {
        return { valid: false, reason: options.selectOnly ? "Select your section from the list." : "Pick your section from the list, or choose My section is not listed." };
      }
      return {
        valid: true,
        sectionName: cohort.sectionCode,
        confirmNewSection: false,
        isNew: false,
        cohortName: cohort.name,
        memberCount: cohort.memberCount,
      };
    }
    const code = normalizeSectionCode(state.typedCode, degree, semester);
    if (!code) {
      return { valid: false, reason: "Enter your section code, for example A or B." };
    }
    const exact = exactMatch(code);
    if (exact) {
      return {
        valid: true,
        sectionName: code,
        confirmNewSection: false,
        isNew: false,
        cohortName: exact.name,
        memberCount: exact.memberCount,
      };
    }
    if (!state.confirmed) {
      return {
        valid: false,
        reason: `Confirm creating new section ${cohortName(degree, semester, code)} after checking the similar sections.`,
      };
    }
    return {
      valid: true,
      sectionName: code,
      confirmNewSection: true,
      isNew: true,
      cohortName: cohortName(degree, semester, code),
      memberCount: 0,
    };
  }

  render();
  return {
    refresh() {
      // Degree or semester changed: keep a typed code, drop stale picks.
      if (state.mode === "existing" && !exactMatch(state.selectedCode)) {
        state.selectedCode = "";
      }
      render();
    },
    value,
  };
}
