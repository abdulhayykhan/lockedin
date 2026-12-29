import { apiFetch, cachedApiFetch } from "../lib/api.js?v=20261229-1";
import { requireAuth } from "../lib/guard.js?v=20261229-1";
import { deadlineRowElement } from "../lib/format.js?v=20261229-1";
import { bindTopbarActions, createEl, initTheme, reportAsyncError, safeHref, showToast } from "../lib/ui.js?v=20261229-1";

initTheme();
bindTopbarActions();

function widgetError(label, err) {
  return createEl("p", {
    className: "status-text status-error",
    text: `Could not load ${label}: ${err?.message || "request failed"}. Reload to try again.`,
  });
}

function statusText(children) {
  return createEl("p", { className: "status-text" }, children);
}

const AUTOMATIC_CARD_IDS = ["weak-card", "today-card", "deadlines-card", "reminders-card"];

function setAutomaticSectionsBlank(blank) {
  for (const id of AUTOMATIC_CARD_IDS) {
    const card = document.getElementById(id);
    if (!card) continue;
    card.hidden = false;
    card.classList.toggle("is-paused-blank", blank);
    if (blank) {
      card.setAttribute("aria-disabled", "true");
    } else {
      card.removeAttribute("aria-disabled");
    }
  }
}

async function init() {
  // Start blank so paused students never see a flash of automatic
  // content; restored below for everyone else.
  setAutomaticSectionsBlank(true);
  const ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;

  const { profile, user } = ctx;
  const hour = new Date().getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  const fullName = (profile.name || "").trim();
  document.getElementById("tenant-badge").textContent = profile.uniName || "Your university";
  document.getElementById("welcome-heading").textContent = fullName ? `${greeting}, ${fullName}` : greeting;
  document.getElementById("academic-meta").textContent =
    `${profile.degree}, semester ${profile.semester}, section ${profile.sectionName}`;

  // Temporary finals pause: keep the automatic sections visible
  // with their headings and a short placeholder line, but no
  // automatic items or links. Nothing is removed; the content
  // returns on its own after finals
  // or a semester change, with existing data untouched.
  setAutomaticSectionsBlank(Boolean(profile.automaticSectionsPaused));

  const sectionsList = document.getElementById("sections-list");
  if ((profile.sectionIds || []).length) {
    sectionsList.replaceChildren(
      ...profile.sectionIds.map((secId) =>
        createEl("a", {
          className: "pill pill-link",
          text: secId,
          attrs: { href: `section.html?section=${encodeURIComponent(secId)}` },
        })
      )
    );
  } else {
    sectionsList.replaceChildren(
      statusText([
        "You haven't joined a section yet. ",
        createEl("a", { text: "Add your courses in Profile", attrs: { href: "/profile" } }),
        ".",
      ])
    );
  }


function finalsExamLabel(course) {
  if (!course?.examAt) return "";
  const when = new Date(course.examAt);
  const date = new Intl.DateTimeFormat("en-GB", {
    weekday: "short", day: "numeric", month: "short", timeZone: "Asia/Karachi",
  }).format(when);
  const time = new Intl.DateTimeFormat("en-US", {
    hour: "numeric", minute: "2-digit", hour12: true, timeZone: "Asia/Karachi",
  }).format(when);
  return `${date}, ${time}`;
}

  if (profile.finalsPrepEligible) {
    cachedApiFetch("/api/finals-prep/summary", 60 * 1000).then((summary) => {
      if (!summary?.eligible) return;
      const card = document.getElementById("finals-card");
      if (!card) return;

      const total = Math.max(0, Number(summary.totalTopics) || 0);
      const done = Math.min(total, Math.max(0, Number(summary.doneTopics) || 0));
      const remaining = total - done;
      const percent = total ? Math.round((done / total) * 100) : 0;

      const paper = summary.nextPaper;
      const countdown = document.getElementById("finals-card-countdown");
      if (!paper) {
        countdown.textContent = "Finals complete";
      } else if (paper.daysUntil === 0) {
        countdown.textContent = `${paper.courseTitle} paper today`;
      } else if (paper.daysUntil === 1) {
        countdown.textContent = `${paper.courseTitle} tomorrow`;
      } else {
        countdown.textContent = `${paper.courseTitle} in ${paper.daysUntil} days`;
      }

      document.getElementById("finals-card-next-label").textContent =
        remaining === 0 ? "All topics done" : done === 0 ? "Start here" : "Up next";
      document.getElementById("finals-card-next").textContent = summary.nextTopic
        ? `${summary.nextTopic.courseCode} - ${summary.nextTopic.topicTitle}`
        : "Revise with the course assessments.";

      const pace = document.getElementById("finals-card-pace");
      if (!paper) {
        pace.textContent = "Every paper is done. Keep the material for revision.";
      } else if (paper.remainingTopics === 0) {
        pace.textContent = `${paper.courseTitle} topics are all ticked. Revise with its assessment before the paper on ${finalsExamLabel(paper)}.`;
      } else if (paper.daysUntil === 0) {
        pace.textContent = `Paper today at ${finalsExamLabel(paper)}. Revise your ${paper.remainingTopics} remaining ${paper.courseTitle} topics and take its assessment.`;
      } else {
        const perDay = Math.ceil(paper.remainingTopics / paper.daysUntil);
        pace.textContent = `${paper.remainingTopics} ${paper.courseTitle} topics left before the paper on ${finalsExamLabel(paper)}. About ${perDay} a day gets you there.`;
      }

      const continueLink = document.getElementById("finals-card-continue");
      continueLink.textContent = remaining === 0 ? "Revise now" : done === 0 ? "Start Finals Prep" : "Continue";
      continueLink.href = summary.nextTopic?.courseCode
        ? `/finals#course-${encodeURIComponent(summary.nextTopic.courseCode)}`
        : "/finals";

      const chips = document.getElementById("finals-card-courses");
      chips.replaceChildren(
        ...(summary.courses || []).map((course) => {
          const courseTotal = Math.max(0, Number(course.topicCount) || 0);
          const courseDone = Math.min(courseTotal, Math.max(0, Number(course.doneCount) || 0));
          const coursePercent = courseTotal ? Math.round((courseDone / courseTotal) * 100) : 0;
          const chip = createEl(
            "a",
            {
              className: `finals-course-chip${coursePercent === 100 ? " is-complete" : ""}${course.paperDone ? " is-paper-done" : ""}${paper?.courseCode === course.code ? " is-next-paper" : ""}`,
              attrs: {
                href: `/finals#course-${encodeURIComponent(course.code)}`,
                "aria-label": `${course.code} ${course.title}: ${courseDone} of ${courseTotal} topics done. Paper ${finalsExamLabel(course)}${course.paperDone ? ". Paper done" : ""}`,
                title: `${course.title}. Paper ${finalsExamLabel(course)}`,
              },
            },
            [
              createEl("span", { className: "finals-chip-top" }, [
                createEl("strong", { text: course.code }),
                createEl("span", { text: `${courseDone}/${courseTotal}` }),
              ]),
              createEl("span", {
                className: "finals-chip-exam",
                text: course.paperDone ? "Paper done" : finalsExamLabel(course),
              }),
              createEl("span", { className: "finals-chip-track", attrs: { "aria-hidden": "true" } }, [
                createEl("span", {
                  className: "finals-chip-fill",
                  style: { width: `${coursePercent}%` },
                }),
              ]),
            ]
          );
          return chip;
        })
      );

      document.getElementById("finals-card-percent").textContent = `${percent}%`;
      document.getElementById("finals-card-progress").textContent = `${done} of ${total} topics`;
      document.getElementById("finals-ring-label").textContent =
        `Finals Prep progress: ${done} of ${total} topics done, ${percent} percent`;

      const ring = document.getElementById("finals-ring-progress");
      const circumference = 2 * Math.PI * 52;
      ring.style.strokeDasharray = String(circumference);
      ring.style.strokeDashoffset = String(circumference);
      const bar = document.getElementById("finals-card-bar");
      bar.setAttribute("aria-valuenow", String(percent));
      const fill = document.getElementById("finals-card-bar-fill");

      card.hidden = false;
      // Let the card paint once at zero so the ring and bar animate in.
      requestAnimationFrame(() => {
        requestAnimationFrame(() => {
          ring.style.strokeDashoffset = String(circumference * (1 - percent / 100));
          fill.style.width = `${percent}%`;
          card.classList.add("is-ready");
        });
      });
    }).catch(() => {});
  }

  document.getElementById("community-info").textContent = profile.skills?.length ? "Your skills" : "";

  const skillsPills = document.getElementById("skills-pills");
  skillsPills.replaceChildren(
    ...(profile.skills || []).map((s) => createEl("span", { className: "pill", text: s }))
  );

  try {
    // One aggregated request instead of six: the server runs the same
    // handlers in parallel and isolates per-panel errors.
    const boot = await cachedApiFetch("/api/dashboard/bootstrap", 60 * 1000, { timeoutMs: 15000 }).catch((err) => {
      const error = { error: err?.message || "request failed" };
      return { deadlines: error, plan: error, notifications: error, activation: error, weakTopics: error, rollover: error };
    });
    const panel = (value, fallback) =>
      value && !value.error ? value : fallback;
    const dlRes = panel(boot.deadlines, { deadlines: [], conflicts: [], clashWarnings: [] });
    const planRes = panel(boot.plan, { plan: { tasks: [] } });
    const notifRes = panel(boot.notifications, { notifications: [] });
    const activationRes = panel(boot.activation, null);
    const weakRes = panel(boot.weakTopics, { courses: [] });
    const rollover = panel(boot.rollover, null);
    if (boot.rollover?.error) {
      showToast(`Could not check semester rollover: ${boot.rollover.error}`, "error");
    }
    if (rollover?.promptSuggested) {
      const snoozeBtn = createEl("button", {
        className: "btn btn-ghost",
        text: "Remind me later",
        attrs: { type: "button" },
        dataset: { rolloverSnooze: "" },
      });
      const banner = createEl("section", { className: "card stack" }, [
        createEl("h2", { text: "New semester?" }),
        statusText([
          `${rollover.promptReason || ""} Starting a new semester archives this term read-only and never deletes your material.`,
        ]),
        createEl("div", { className: "nav-actions" }, [
          createEl("a", {
            className: "btn btn-primary",
            text: "Start next semester",
            attrs: { href: "/profile#rollover-status" },
          }),
          snoozeBtn,
        ]),
      ]);
      document.querySelector(".page-main")?.prepend(banner);
      snoozeBtn.addEventListener("click", async (event) => {
        event.currentTarget.disabled = true;
        try {
          await apiFetch("/api/rollover/snooze", { method: "POST", body: JSON.stringify({ days: 14 }) });
          banner.remove();
          showToast("We will remind you in 14 days", "success");
        } catch (err) {
          event.currentTarget.disabled = false;
          showToast(err.message, "error");
        }
      });
    }

    const conflicts = dlRes.conflicts || [];
    const conflictCard = document.getElementById("conflict-card");
    if (conflictCard) {
      conflictCard.hidden = !conflicts.length;
      document.getElementById("conflict-summary").replaceChildren(
        ...conflicts.map((c) => {
          const guidance = c.canResolve
            ? "You are the approved CR. Pick the official date in Calendar."
            : c.hasCr
              ? `Waiting for ${c.crName || "your CR"} to pick the official date.`
              : c.noCrGuidance || "";
          const dates = (c.options || [])
            .map((o) => String(o.dueAt || "").slice(0, 10))
            .join(" or ");
          return statusText([
            createEl("strong", { text: `${c.courseId || ""} ${c.title || ""}` }),
            `: ${dates}. ${guidance}`,
          ]);
        })
      );
    }

    const weakEl = document.getElementById("weak-topics");
    const weakCourses = weakRes.courses || [];
    if (boot.weakTopics?.error) {
      weakEl.replaceChildren(widgetError("weak topics", new Error(boot.weakTopics.error)));
    } else if (weakCourses.length) {
      weakEl.replaceChildren(
        ...weakCourses.map((course) =>
          createEl("div", {}, [
            createEl("strong", { text: course.courseId }),
            ...(course.topics || []).map((t) =>
              createEl(
                "div",
                { className: "nav-actions", style: { justifyContent: "space-between" } },
                [
                  createEl("span", {}, [
                    `${t.topic} `,
                    createEl("small", {
                      text: `(${t.misses} miss${t.misses === 1 ? "" : "es"})`,
                    }),
                  ]),
                  createEl("span", {}, [
                    createEl("a", {
                      className: "btn btn-secondary btn-small",
                      text: "Re-quiz",
                      attrs: { href: safeHref(t.requizHref, "/study?action=quiz") },
                    }),
                    " ",
                    createEl("a", {
                      className: "btn btn-ghost btn-small",
                      text: "Plan",
                      attrs: { href: safeHref(t.planHref, "/study") },
                    }),
                  ]),
                ]
              )
            ),
          ])
        )
      );
    } else {
      weakEl.replaceChildren(
        statusText([
          "No weak topics yet. ",
          createEl("a", { text: "Make a quiz", attrs: { href: "/study?action=quiz" } }),
          " and anything you miss will show up here.",
        ])
      );
    }

    const clash = (dlRes.clashWarnings || [])[0];
    if (clash) {
      weakEl.append(statusText([clash.message]));
    }

    // Get started: retire once complete, dismissible per student, and
    // honest for the first student in a section (nothing shared yet is
    // not a step they failed). Step links deep-link to the exact panel.
    const activationCard = document.getElementById("activation-card");
    const dismissKey = `lockedin_activation_dismissed_${user.uid}`;
    let dismissed = false;
    try { dismissed = window.localStorage.getItem(dismissKey) === "1"; } catch { dismissed = false; }
    const deepLinks = {
      "section-material": profile.sectionIds?.[0]
        ? `section.html?section=${encodeURIComponent(profile.sectionIds[0])}`
        : "/section",
      "add-material": "/vault#file-form",
      "add-api-key": "/profile#ai-assistant",
      "ask-tutor": "/study#assistant",
    };
    if (!activationRes) {
      document.getElementById("activation-progress").textContent = "Unavailable";
      const activationNext = document.getElementById("activation-next");
      activationNext.classList.add("status-error");
      activationNext.textContent =
        `Could not load your getting-started checklist: ${boot.activation?.error || "request failed"}. Reload to try again.`;
      document.getElementById("activation-steps").replaceChildren();
    } else if (dismissed || activationRes.completedCount >= activationRes.totalCount) {
      // Retired: finished or dismissed checklists stop taking Home space.
      if (activationCard) activationCard.hidden = true;
    } else {
      const counts = activationRes.counts || {};
      const firstInSection = !counts.sharedItems && !counts.ownItems;
      const steps = (activationRes.steps || []).map((step) =>
        step.id === "section-material" && firstInSection
          ? { ...step, detail: "You may be the first from your section here. Add the first file below and share it with your section to start the space." }
          : step
      );
      const nextStep = steps.find((step) => step.id === activationRes?.nextStepId);
      document.getElementById("activation-progress").textContent =
        `${activationRes.completedCount} of ${activationRes.totalCount} done`;
      const activationNext = document.getElementById("activation-next");
      if (nextStep) {
        activationNext.replaceChildren(
          "Next: ",
          createEl("strong", { text: nextStep.label }),
          `. ${nextStep.detail}`
        );
      } else {
        activationNext.replaceChildren(
          "You're set up. ",
          createEl("a", {
            text: "Ask the tutor or make a quiz",
            attrs: { href: "/study#assistant" },
          }),
          " from your material."
        );
      }
      document.getElementById("activation-steps").replaceChildren(
        ...steps.map((step) => {
          const isNext = step.id === activationRes?.nextStepId;
          return createEl(
            "li",
            { className: `activation-step${isNext ? " is-next" : ""}` },
            [
              createEl("span", {
                className: "activation-check",
                text: step.done ? "✓" : "○",
                attrs: { "aria-hidden": "true" },
              }),
              createEl("span", { className: "activation-step-text" }, [
                createEl("strong", {
                  text: `${step.label}${step.done ? " (done)" : isNext ? " (next)" : ""}`,
                }),
                createEl("small", { text: step.detail }),
              ]),
              createEl("a", {
                className: `btn ${isNext ? "btn-primary" : "btn-secondary"} btn-small`,
                text: step.actionLabel,
                attrs: { href: safeHref(deepLinks[step.id] || step.href, "/dashboard") },
              }),
            ]
          );
        })
      );
      const dismissBtn = document.getElementById("activation-dismiss");
      if (dismissBtn) {
        dismissBtn.hidden = false;
        dismissBtn.addEventListener("click", () => {
          try { window.localStorage.setItem(dismissKey, "1"); } catch { /* hide for this visit anyway */ }
          if (activationCard) activationCard.hidden = true;
          showToast("Getting-started checklist dismissed", "info");
        });
      }
    }

    const todayTasksEl = document.getElementById("today-tasks");
    const tasks = (planRes.plan?.tasks || []).slice(0, 5);
    if (boot.plan?.error) {
      todayTasksEl.replaceChildren(widgetError("today's plan", new Error(boot.plan.error)));
    } else if (tasks.length) {
      todayTasksEl.replaceChildren(
        ...tasks.map((t) => {
          const checkbox = createEl("input", {
            attrs: { type: "checkbox" },
            dataset: { dashTask: t.id },
          });
          checkbox.checked = Boolean(t.done);
          return createEl("label", { className: "task" }, [
            checkbox,
            createEl("span", { className: "task-text" }, [
              createEl("strong", { text: t.title }),
              createEl("small", {
                text: `${t.durationMins} min${t.courseId ? `, ${t.courseId}` : ""}`,
              }),
            ]),
          ]);
        })
      );
    } else {
      todayTasksEl.replaceChildren(
        statusText([
          "Nothing planned for today. ",
          createEl("a", { text: "Add a deadline", attrs: { href: "/calendar" } }),
          " and your plan builds itself.",
        ])
      );
    }

    todayTasksEl.querySelectorAll("[data-dash-task]").forEach((cb) => {
      cb.addEventListener("change", async () => {
        try {
          await apiFetch(`/api/tracker/plan/tasks/${encodeURIComponent(cb.dataset.dashTask)}`, {
            method: "PATCH",
            body: JSON.stringify({ done: cb.checked }),
          });
        } catch (err) {
          showToast(err.message, "error");
          cb.checked = !cb.checked;
        }
      });
    });

    const dlEl = document.getElementById("upcoming-deadlines");
    const deadlines = (dlRes.deadlines || []).slice(0, 5);
    if (boot.deadlines?.error) {
      dlEl.replaceChildren(
        createEl("li", {}, [widgetError("deadlines", new Error(boot.deadlines.error))])
      );
    } else if (deadlines.length) {
      dlEl.replaceChildren(...deadlines.map((d) => deadlineRowElement(d)));
    } else {
      dlEl.replaceChildren(
        createEl("li", { className: "status-text" }, [
          "No deadlines yet. ",
          createEl("a", {
            text: "Add one from a class announcement",
            attrs: { href: "/calendar" },
          }),
          ".",
        ])
      );
    }

    const notifEl = document.getElementById("notifications-list");
    const notifs = (notifRes.notifications || []).slice(0, 5);
    if (boot.notifications?.error) {
      notifEl.replaceChildren(widgetError("reminders", new Error(boot.notifications.error)));
    } else if (notifs.length) {
      notifEl.replaceChildren(
        ...notifs.map((n) =>
          createEl("div", { className: "reminder" }, [
            createEl("strong", { text: n.title }),
            createEl("p", { text: n.body }),
            n.read
              ? createEl("span", { className: "badge", text: "Read" })
              : createEl("button", {
                  className: "btn btn-ghost btn-small",
                  text: "Mark as read",
                  attrs: { type: "button" },
                  dataset: { markRead: n.id },
                }),
          ])
        )
      );
    } else {
      notifEl.replaceChildren(
        statusText([
          "You're all caught up. ",
          createEl("a", { text: "Add material", attrs: { href: "/vault" } }),
          " or ",
          createEl("a", { text: "ask the tutor", attrs: { href: "/study" } }),
          " to keep going.",
        ])
      );
    }
    notifEl.querySelectorAll("[data-mark-read]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        try {
          await apiFetch(`/api/tracker/notifications/${encodeURIComponent(btn.dataset.markRead)}/read`, { method: "POST" });
          btn.replaceWith(createEl("span", { className: "badge", text: "Read" }));
        } catch (err) {
          btn.disabled = false;
          showToast(err.message, "error");
        }
      });
    });
  } catch (err) {
    showToast(`Could not load tracker widgets: ${err.message}`, "error");
  }
}

init().catch(reportAsyncError);
