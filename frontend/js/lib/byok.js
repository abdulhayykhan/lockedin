import { apiFetch } from "./api.js";
import { createEl, createOption, showToast } from "./ui.js";

/**
 * "Connect your AI assistant" panel, shared by onboarding and Profile.
 *
 * Optional and skippable, never required. The key is sent only to the
 * lockedin backend, which tests it and stores it encrypted. The browser
 * only ever sees provider, model and the last four characters.
 */
export async function renderByokPanel(container, { onboarding = false } = {}) {
  if (!container) return;
  container.replaceChildren(
    createEl("p", { className: "status-text", text: "Checking your AI assistant connection..." })
  );
  let status;
  try {
    status = await apiFetch("/api/assistant/status");
  } catch (err) {
    container.replaceChildren(
      createEl("p", {
        className: "status-text status-error",
        text: `Could not check your AI assistant connection: ${err.message}`,
      }),
      createEl("div", { className: "nav-actions" }, [
        createEl("button", {
          className: "btn btn-secondary",
          text: "Try again",
          attrs: { type: "button" },
          dataset: { byokRetry: "" },
        }),
        onboarding
          ? createEl("button", {
              className: "btn btn-ghost",
              text: "Skip for now",
              attrs: { type: "button" },
              dataset: { byokSkip: "" },
            })
          : null,
      ])
    );
    container.querySelector("[data-byok-retry]")?.addEventListener("click", () => {
      renderByokPanel(container, { onboarding }).catch(() => {
        container.replaceChildren(
          createEl("p", {
            className: "status-text status-error",
            text: "Still could not check the connection. lockedin platform AI works meanwhile.",
          })
        );
      });
    });
    bindSkip(container);
    return;
  }
  draw(container, status, onboarding);
}

function skipButton() {
  return createEl("button", {
    className: "btn btn-ghost",
    text: "Skip for now",
    attrs: { id: "byok-skip", type: "button" },
  });
}

function connectedLine(status) {
  return createEl("p", { className: "status-text" }, [
    "Connected: ",
    createEl("strong", { text: status.providerLabel || status.provider || "" }),
    ", model ",
    createEl("strong", { text: status.model || "" }),
    ", key ending ",
    createEl("strong", { text: status.last4 || "" }),
    ". Your AI actions use your key first, with lockedin platform AI as fallback.",
  ]);
}

function draw(container, status, onboarding) {
  const connected = status.connected;
  const firstProvider = (status.providers || []).find((p) => p.id === status.provider) || (status.providers || [])[0] || {};

  const intro = connected
    ? connectedLine(status)
    : createEl("p", {
        className: "status-text",
        text:
          "Optional. Connect your own Gemini, Groq, OpenAI or OpenRouter key and your " +
          "AI actions use your provider quota first, with lockedin platform AI as " +
          "fallback. Skipping is fine, everything still works.",
      });

  const children = [
    intro,
    createEl("p", { className: "form-hint", text: status.costNote || "" }),
    createEl("p", { className: "form-hint", text: status.privacyNote || "" }),
  ];

  if (!status.encryptionConfigured) {
    children.push(
      createEl("p", {
        className: "status-text",
        text: "Connecting your own key is not available right now. lockedin platform AI still works.",
      })
    );
    if (onboarding && !connected) {
      children.push(createEl("div", { className: "nav-actions" }, [skipButton()]));
    }
    container.replaceChildren(createEl("div", { className: "stack" }, children));
    bindSkip(container);
    return;
  }

  const providerSelect = createEl(
    "select",
    { className: "select", attrs: { id: "byok-provider" } },
    (status.providers || []).map((p) => createOption(p.id, p.label, p.id === status.provider))
  );
  const modelSelect = createEl("select", { className: "select", attrs: { id: "byok-model" } });
  const keyInput = createEl("input", {
    className: "input",
    attrs: {
      id: "byok-key",
      type: "password",
      autocomplete: "off",
      autocapitalize: "off",
      spellcheck: "false",
      placeholder: firstProvider.keyHint || "Paste your API key",
    },
  });
  const hint = createEl("p", {
    className: "form-hint",
    attrs: { id: "byok-key-hint" },
    text:
      `${firstProvider.keyHint || ""} ` +
      "The key is tested once, stored encrypted on the server, and never shown again.",
  });
  const statusEl = createEl("p", {
    className: "status-text",
    attrs: { id: "byok-status", "aria-live": "polite" },
  });

  children.push(
    createEl("div", { className: "grid-2" }, [
      createEl("div", { className: "form-field" }, [
        createEl("label", { text: "Provider", attrs: { for: "byok-provider" } }),
        providerSelect,
      ]),
      createEl("div", { className: "form-field" }, [
        createEl("label", { text: "Model", attrs: { for: "byok-model" } }),
        modelSelect,
      ]),
    ]),
    createEl("div", { className: "form-field" }, [
      createEl("label", {
        text: connected ? "Replace your API key" : "Your API key",
        attrs: { for: "byok-key" },
      }),
      keyInput,
      hint,
    ]),
    createEl("div", { className: "nav-actions" }, [
      createEl("button", {
        className: "btn btn-primary",
        text: connected ? "Test and replace key" : "Test and connect",
        attrs: { id: "byok-connect", type: "button" },
      }),
      connected
        ? createEl("button", {
            className: "btn btn-secondary",
            text: "Delete my key",
            attrs: { id: "byok-delete", type: "button" },
          })
        : null,
      onboarding && !connected ? skipButton() : null,
    ]),
    statusEl,
    createEl("p", { className: "form-hint" }, [
      "Then chat with it in ",
      createEl("a", { text: "Study, Personal AI assistant", attrs: { href: "study.html#assistant" } }),
      ".",
    ])
  );
  container.replaceChildren(createEl("div", { className: "stack" }, children));

  function syncModels() {
    const provider = (status.providers || []).find((p) => p.id === providerSelect.value) || {};
    const selectedModel = status.provider === provider.id ? status.model : provider.defaultModel;
    modelSelect.replaceChildren(
      ...(provider.models || []).map((m) =>
        createOption(
          m,
          `${m}${m === provider.defaultModel ? " (default, lowest cost)" : ""}`,
          m === selectedModel
        )
      )
    );
    if (provider.keyHint) {
      hint.textContent = `${provider.keyHint} The key is tested once, stored encrypted on the server, and never shown again.`;
      keyInput.placeholder = provider.keyHint;
    }
  }
  providerSelect.addEventListener("change", () => {
    // A key pasted for one provider must not be sent to another.
    keyInput.value = "";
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
    container.replaceChildren(
      createEl("p", { className: "status-text" }, [
        "Skipped. You can connect your AI assistant any time in ",
        createEl("a", { text: "Profile", attrs: { href: "profile.html#ai-assistant" } }),
        ". lockedin platform AI works meanwhile.",
      ])
    );
    document.getElementById("save-onboarding-btn")?.focus();
  };
  container.querySelector("#byok-skip")?.addEventListener("click", skip);
  container.querySelector("[data-byok-skip]")?.addEventListener("click", skip);
}
