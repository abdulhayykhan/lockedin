import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindSafetyActions, safetyButtons } from "../lib/safety.js";
import { bindTopbarActions, escapeHtml, initTheme, reportAsyncError, showToast } from "../lib/ui.js";

initTheme();
bindTopbarActions();

const postForm = document.getElementById("post-form");
const postsList = document.getElementById("posts-list");
let ctx = null;
let view = "all";

async function loadPosts() {
  const order = document.getElementById("feed-order")?.value || "newest";
  const res = await apiFetch(`/api/social/posts?view=${encodeURIComponent(view)}&order=${encodeURIComponent(order)}`);
  const posts = res.posts || [];
  const orderingEl = document.getElementById("feed-ordering");
  if (orderingEl) orderingEl.textContent = res.ordering || "Newest first. No hidden ranking.";
  postsList.innerHTML = posts.length
    ? posts
        .map(
          (p) => `
            <article class="card stack">
              <div class="nav-actions" style="justify-content:space-between;">
                <div>
                  <strong>${escapeHtml(p.title)}</strong><br />
                  <small style="color:var(--muted)">${escapeHtml(p.authorName)} • ${escapeHtml(p.uniName || "")}</small>
                </div>
                <span class="badge">${escapeHtml(p.kind)} • ${escapeHtml(p.visibility)}</span>
              </div>
              <p style="margin:0;white-space:pre-wrap;">${escapeHtml(p.content)}</p>
              <div class="nav-actions">
                <button class="btn btn-secondary" data-like="${escapeHtml(p.id)}">Like (${escapeHtml((p.likes || []).length)})</button>
                <button class="btn btn-secondary" data-save="${escapeHtml(p.id)}">${(p.saves || []).includes(ctx.user.uid) ? "Saved" : "Save"} (${escapeHtml((p.saves || []).length)})</button>
                ${
                  p.uid === ctx.user.uid
                    ? `<button class="btn btn-ghost" data-delete-post="${escapeHtml(p.id)}">Delete</button>`
                    : safetyButtons({ targetType: "post", targetId: p.id, authorUid: p.uid, currentUid: ctx.user.uid })
                }
              </div>
              <div class="stack" style="border-top:1px solid var(--border);padding-top:0.75rem;">
                ${(p.comments || [])
                  .map(
                    (c) => `<small><strong>${escapeHtml(c.authorName)}:</strong> ${escapeHtml(c.text)}
                      ${
                        c.uid === ctx.user.uid
                          ? `<button class="btn btn-ghost" data-delete-comment="${escapeHtml(c.id)}" data-post="${escapeHtml(p.id)}">Delete</button>`
                          : safetyButtons({ targetType: "comment", targetId: c.id, parentId: p.id, authorUid: c.uid, currentUid: ctx.user.uid })
                      }</small>`
                  )
                  .join("")}
                <form data-comment-form="${escapeHtml(p.id)}" class="nav-actions">
                  <input class="input" type="text" placeholder="Write a comment..." style="flex:1" required />
                  <button class="btn btn-ghost" type="submit">Reply</button>
                </form>
              </div>
            </article>
          `
        )
        .join("")
    : `<p class="status-text">${view === "saved" ? "No saved posts yet. Save a post and it will wait for you here." : "No posts yet. Share the first one above!"}</p>`;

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
  postsList.innerHTML = `<p class="status-text status-error">Could not load the feed: ${escapeHtml(err.message)}. Reload to try again.</p>`;
});
