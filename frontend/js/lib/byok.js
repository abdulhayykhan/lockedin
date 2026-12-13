import { apiFetch } from "./api.js";
import { escapeHtml, showToast } from "./ui.js";

/**
 * "Connect your AI assistant" panel, shared by onboarding and Profile.
 *
 * Optional and skippable, never required. The key is sent only to the
 * lockedin backend, which tests it and stores it encrypted. The browser
 * only ever sees provider, model and the last four characters.
 */
export async function renderByokPanel(container, { onboarding = false } = {}) {
  if (!container) return;
  container.innerHTML = `<p class="status-text">Checking your AI assistant connection...</p>`;
  let status;
  try {
    status = await apiFetch("/api/assistant/status");
  } catch (err) {
    container.innerHTML = `
      <p class="status-text status-error">Could not check your AI assistant connection: ${escapeHtml(err.message)}</p>
      <div class="nav-actions">
        <button class="btn btn-secondary" type="button" data-byok-retry>Try again</button>
        ${onboarding ? `<button class="btn btn-ghost" type="button" data-byok-skip>Skip for now</button>` : ""}
      </div>`;
    container.querySelector("[data-byok-retry]")?.addEventListener("click", () => {
      renderByokPanel(container, { onboarding }).catch(() => {
        container.innerHTML = `<p class="status-text status-error">Still could not check the connection. lockedin platform AI works meanwhile.</p>`;
      });
    });
    bindSkip(container);
    return;
  }
  draw(container, status, onboarding);
}

function providerOptions(status) {
  return (status.providers || [])
    .map(
      (p) =>
        `<option value="${escapeHtml(p.id)}" ${p.id === status.provider ? "selected" : ""}>${escapeHtml(p.label)}</option>`
    )
    .join("");
}

function draw(container, status, onboarding) {
  const connected = status.connected;
  const firstProvider = (status.providers || []).find((p) => p.id === status.provider) || (status.providers || [])[0] || {};
  container.innerHTML = `
    <div class="stack">
      <p class="status-text">
        ${
          connected
            ? `Connected: <strong>${escapeHtml(status.providerLabel || status.provider)}</strong>,
               model <strong>${escapeHtml(status.model)}</strong>, key ending
               <strong>${escapeHtml(status.last4)}</strong>. Your AI actions use your key
               first, with lockedin platform AI as fallback.`
            : `Optional. Connect your own Gemini, Groq, OpenAI or OpenRouter key and your
               AI actions use your provider quota first, with lockedin platform AI as
               fallback. Skipping is fine, everything still works.`
        }
      </p>
      <p class="form-hint">${escapeHtml(status.costNote || "")}</p>
      <p class="form-hint">${escapeHtml(status.privacyNote || "")}</p>
      ${
        status.encryptionConfigured
          ? `
      <div class="grid-2">
        <div class="form-field">
          <label for="byok-provider">Provider</label>
          <select id="byok-provider" class="select">${providerOptions(status)}</select>
        </div>
        <div class="form-field">
          <label for="byok-model">Model</label>
          <select id="byok-model" class="select"></select>
        </div>
      </div>
      <div class="form-field">
        <label for="byok-key">${connected ? "Replace your API key" : "Your API key"}</label>
        <input id="byok-key" class="input" type="password" autocomplete="off"
          autocapitalize="off" spellcheck="false"
          placeholder="${escapeHtml(firstProvider.keyHint || "Paste your API key")}" />
        <p class="form-hint" id="byok-key-hint">${escapeHtml(firstProvider.keyHint || "")}
          The key is tested once, stored encrypted on the server, and never shown again.</p>
      </div>
      <div class="nav-actions">
        <button id="byok-connect" class="btn btn-primary" type="button">
          ${connected ? "Test and replace key" : "Test and connect"}
        </button>
        ${connected ? `<button id="byok-delete" class="btn btn-secondary" type="button">Delete my key</button>` : ""}
        ${onboarding && !connected ? `<button id="byok-skip" class="btn btn-ghost" type="button">Skip for now</button>` : ""}
      </div>
      <p id="byok-status" class="status-text" aria-live="polite"></p>
      <p class="form-hint">Then chat with it in <a href="study.html#assistant">Study, Personal AI assistant</a>.</p>`
          : `<p class="status-text">Connecting your own key is not available right now. lockedin platform AI still works.</p>
             ${onboarding && !connected ? `<div class="nav-actions"><button id="byok-skip" class="btn btn-ghost" type="button">Skip for now</button></div>` : ""}`
      }
    </div>`;

  if (!status.encryptionConfigured) {
    bindSkip(container);
    return;
  }

  const providerSelect = container.querySelector("#byok-provider");
  const modelSelect = container.querySelector("#byok-model");
  const keyInput = container.querySelector("#byok-key");
  const hint = container.querySelector("#byok-key-hint");
  const statusEl = container.querySelector("#byok-status");

  function syncModels() {
    const provider = (status.providers || []).find((p) => p.id === providerSelect.value) || {};
    modelSelect.innerHTML = (provider.models || [])
      .map(
        (m) =>
          `<option value="${escapeHtml(m)}" ${m === (status.provider === provider.id ? status.model : provider.defaultModel) ? "selected" : ""}>${escapeHtml(m)}${m === provider.defaultModel ? " (default, lowest cost)" : ""}</option>`
      )
      .join("");
    if (hint && provider.keyHint) {
      hint.textContent = `${provider.keyHint} The key is tested once, stored encrypted on the server, and never shown again.`;
    }
    if (keyInput && provider.keyHint) keyInput.placeholder = provider.keyHint;
  }
  providerSelect.addEventListener("change", () => {
    // A key pasted for one provider must not be sent to another.
    if (keyInput) keyInput.value = "";
    syncModels();
  });
  syncModels();

  container.querySelector("#byok-connect")?.addEventListener("click", async (event) => {
    const apiKey = keyInput.value.trim();
    if (!apiKey) {
      showToast("Paste your API key first, or skip this step.", "error");
      keyInput.focus();
      return;
    }
    const btn = event.currentTarget;
    btn.disabled = true;
    statusEl.textContent = "Testing your key with the provider...";
    statusEl.className = "status-text";
    try {
      const saved = await apiFetch("/api/assistant/key", {
        method: "PUT",
        body: JSON.stringify({
          provider: providerSelect.value,
          model: modelSelect.value,
          apiKey,
        }),
      });
      keyInput.value = "";
      showToast("Your AI assistant is connected", "success");
      draw(container, saved, onboarding);
    } catch (err) {
      keyInput.value = "";
      statusEl.textContent = err.message;
      statusEl.className = "status-text status-error";
      showToast(err.message, "error");
      btn.disabled = false;
    }
  });

  container.querySelector("#byok-delete")?.addEventListener("click", async (event) => {
    const btn = event.currentTarget;
    btn.disabled = true;
    try {
      const saved = await apiFetch("/api/assistant/key", { method: "DELETE" });
      showToast("Your key was deleted. Platform AI is used again.", "success");
      draw(container, saved, onboarding);
    } catch (err) {
      showToast(err.message, "error");
      btn.disabled = false;
    }
  });

  bindSkip(container);
}

function bindSkip(container) {
  const skip = () => {
    container.innerHTML = `
      <p class="status-text">Skipped. You can connect your AI assistant any time in
      <a href="profile.html#ai-assistant">Profile</a>. lockedin platform AI works meanwhile.</p>`;
    document.getElementById("save-onboarding-btn")?.focus();
  };
  container.querySelector("#byok-skip")?.addEventListener("click", skip);
  container.querySelector("[data-byok-skip]")?.addEventListener("click", skip);
}
