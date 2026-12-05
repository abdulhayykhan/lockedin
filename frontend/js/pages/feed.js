import { apiFetch } from "../lib/api.js";
import { requireAuth } from "../lib/guard.js";
import { bindTopbarActions, escapeHtml, initTheme, showToast } from "../lib/ui.js";

initTheme();
bindTopbarActions();

const postForm = document.getElementById("post-form");
const postsList = document.getElementById("posts-list");

async function loadPosts() {
  const res = await apiFetch("/api/social/posts");
  const posts = res.posts || [];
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
                <button class="btn btn-secondary" data-like="${escapeHtml(p.id)}">Like (${(p.likes || []).length})</button>
                <button class="btn btn-secondary" data-save="${escapeHtml(p.id)}">Save (${(p.saves || []).length})</button>
              </div>
              <div class="stack" style="border-top:1px solid var(--border);padding-top:0.75rem;">
                ${(p.comments || [])
                  .map((c) => `<small><strong>${escapeHtml(c.authorName)}:</strong> ${escapeHtml(c.text)}</small>`)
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
    : `<p class="status-text">No posts yet. Share the first one above!</p>`;

  postsList.querySelectorAll("[data-like]").forEach((b) =>
    b.addEventListener("click", async () => {
      await apiFetch(`/api/social/posts/${encodeURIComponent(b.dataset.like)}/like`, { method: "POST" });
      await loadPosts();
    })
  );
  postsList.querySelectorAll("[data-save]").forEach((b) =>
    b.addEventListener("click", async () => {
      await apiFetch(`/api/social/posts/${encodeURIComponent(b.dataset.save)}/save`, { method: "POST" });
      await loadPosts();
    })
  );
  postsList.querySelectorAll("[data-comment-form]").forEach((f) =>
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const input = f.querySelector("input");
      await apiFetch(`/api/social/posts/${encodeURIComponent(f.dataset.commentForm)}/comment`, {
        method: "POST",
        body: JSON.stringify({ text: input.value.trim() }),
      });
      await loadPosts();
    })
  );
}

async function init() {
  const ctx = await requireAuth({ requireOnboarding: true });
  if (!ctx) return;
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
    showToast("Post published!", "success");
    await loadPosts();
  } catch (err) {
    showToast(err.message, "error");
  }
});

init();
