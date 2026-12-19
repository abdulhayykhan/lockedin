import { apiFetch } from "../lib/api.js?v=20261219-13";
import { requireAuth } from "../lib/guard.js?v=20261219-13";
import { bindSafetyActions, safetyButtonsElement } from "../lib/safety.js?v=20261219-13";
import { bindTopbarActions, createEl, initTheme, reportAsyncError, showToast } from "../lib/ui.js?v=20261219-13";

initTheme();
bindTopbarActions();

const postForm = document.getElementById("post-form");
const postsList = document.getElementById("posts-list");
let ctx = null;
let view = "all";

function commentRow(post, comment) {
  const actions = comment.uid === ctx.user.uid
    ? createEl("button", {
        className: "btn btn-ghost",
        text: "Delete",
        dataset: { deleteComment: comment.id, post: post.id },
      })
    : safetyButtonsElement({
        targetType: "comment",
        targetId: comment.id,
        parentId: post.id,
        authorUid: comment.uid,
        currentUid: ctx.user.uid,
      });
  return createEl("small", {}, [
    createEl("strong", { text: `${comment.authorName ?? ""}:` }),
    ` ${comment.text ?? ""} `,
    actions,
  ]);
}

function postCard(p) {
  const saved = (p.saves || []).includes(ctx.user.uid);
  const ownerActions = p.uid === ctx.user.uid
    ? createEl("button", {
        className: "btn btn-ghost",
        text: "Delete",
        dataset: { deletePost: p.id },
      })
    : safetyButtonsElement({
        targetType: "post",
        targetId: p.id,
        authorUid: p.uid,
        currentUid: ctx.user.uid,
      });
  const commentInput = createEl("input", {
    className: "input",
    attrs: { type: "text", placeholder: "Write a comment...", required: true },
    style: { flex: "1" },
  });
  return createEl("article", { className: "card stack" }, [
    createEl(
      "div",
      { className: "nav-actions", style: { justifyContent: "space-between" } },
      [
        createEl("div", {}, [
          createEl("strong", { text: p.title }),
          createEl("br"),
          createEl("small", {
            text: `${p.authorName ?? ""} • ${p.uniName || ""}`,
            style: { color: "var(--muted)" },
          }),
        ]),
        createEl("span", {
          className: "badge",
          text: `${p.kind ?? ""} • ${p.visibility ?? ""}`,
        }),
      ]
    ),
    createEl("p", {
      text: p.content,
      style: { margin: "0", whiteSpace: "pre-wrap" },
    }),
    createEl("div", { className: "nav-actions" }, [
      createEl("button", {
        className: "btn btn-secondary",
        text: `Like (${(p.likes || []).length})`,
        dataset: { like: p.id },
      }),
      createEl("button", {
        className: "btn btn-secondary",
        text: `${saved ? "Saved" : "Save"} (${(p.saves || []).length})`,
        dataset: { save: p.id },
      }),
      ownerActions,
    ]),
    createEl(
      "div",
      {
        className: "stack",
        style: { borderTop: "1px solid var(--border)", paddingTop: "0.75rem" },
      },
      [
        ...(p.comments || []).map((c) => commentRow(p, c)),
        createEl(
          "form",
          { className: "nav-actions", dataset: { commentForm: p.id } },
          [
            commentInput,
            createEl("button", {
              className: "btn btn-ghost",
              text: "Reply",
              attrs: { type: "submit" },
            }),
          ]
        ),
      ]
    ),
  ]);
}

async function loadPosts() {
  const order = document.getElementById("feed-order")?.value || "newest";
  const res = await apiFetch(`/api/social/posts?view=${encodeURIComponent(view)}&order=${encodeURIComponent(order)}`);
  const posts = res.posts || [];
  const orderingEl = document.getElementById("feed-ordering");
  if (orderingEl) orderingEl.textContent = res.ordering || "Newest first. No hidden ranking.";
  if (posts.length) {
    postsList.replaceChildren(...posts.map(postCard));
  } else {
    postsList.replaceChildren(
      createEl("p", {
        className: "status-text",
        text: view === "saved"
          ? "No saved posts yet. Save a post and it will wait for you here."
          : "No posts yet. Share the first one above!",
      })
    );
  }

  const reload = () => loadPosts().catch((err) => showToast(err.message, "error"));
  postsList.querySelectorAll("[data-like]").forEach((b) =>
    b.addEventListener("click", async () => {
      try {
        await apiFetch(`/api/social/posts/${encodeURIComponent(b.dataset.like)}/like`, { method: "POST" });
        await reload();
      } catch (err) { showToast(err.message, "error"); }
    })
  );
  postsList.querySelectorAll("[data-save]").forEach((b) =>
    b.addEventListener("click", async () => {
      try {
        await apiFetch(`/api/social/posts/${encodeURIComponent(b.dataset.save)}/save`, { method: "POST" });
        await reload();
      } catch (err) { showToast(err.message, "error"); }
    })
  );
  postsList.querySelectorAll("[data-delete-post]").forEach((b) =>
    b.addEventListener("click", async () => {
      if (!window.confirm("Delete your post and its comments?")) return;
      try {
        await apiFetch(`/api/social/posts/${encodeURIComponent(b.dataset.deletePost)}`, { method: "DELETE" });
        await reload();
      } catch (err) { showToast(err.message, "error"); }
    })
  );
  postsList.querySelectorAll("[data-delete-comment]").forEach((b) =>
    b.addEventListener("click", async () => {
      try {
        await apiFetch(
          `/api/social/posts/${encodeURIComponent(b.dataset.post)}/comments/${encodeURIComponent(b.dataset.deleteComment)}`,
          { method: "DELETE" }
        );
        await reload();
      } catch (err) { showToast(err.message, "error"); }
    })
  );
  postsList.querySelectorAll("[data-comment-form]").forEach((f) =>
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const input = f.querySelector("input");
      try {
        await apiFetch(`/api/social/posts/${encodeURIComponent(f.dataset.commentForm)}/comment`, {
          method: "POST",
          body: JSON.stringify({ text: input.value.trim() }),
        });
        await reload();
      } catch (err) {
        showToast(err.message, "error");
      }
    })
  );
  bindSafetyActions(postsList, reload);
}

async function init() {
  ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;
  const allBtn = document.getElementById("feed-view-all");
  const savedBtn = document.getElementById("feed-view-saved");
  const setView = (next) => {
    view = next;
    allBtn?.setAttribute("aria-pressed", String(next === "all"));
    savedBtn?.setAttribute("aria-pressed", String(next === "saved"));
    loadPosts().catch((err) => showToast(err.message, "error"));
  };
  allBtn?.addEventListener("click", () => setView("all"));
  savedBtn?.addEventListener("click", () => setView("saved"));
  document.getElementById("feed-order")?.addEventListener("change", () =>
    loadPosts().catch((err) => showToast(err.message, "error"))
  );
  await loadPosts();
}

postForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await apiFetch("/api/social/posts", {
      method: "POST",
      body: JSON.stringify({
        title: document.getElementById("post-title").value.trim(),
        kind: document.getElementById("post-kind").value,
        visibility: document.getElementById("post-visibility").value,
        content: document.getElementById("post-content").value.trim(),
      }),
    });
    postForm.reset();
    showToast("Posted", "success");
    view = "all";
    await loadPosts();
  } catch (err) {
    showToast(err.message, "error");
  }
});

init().catch((err) => {
  postsList.replaceChildren(
    createEl("p", {
      className: "status-text status-error",
      text: `Could not load the feed: ${err.message}. Reload to try again.`,
    })
  );
});
