import { apiFetch } from "./api.js?v=20261217-6";
import { createEl, createOption, showToast } from "./ui.js?v=20261217-6";

/**
 * "Connect your AI assistant" panel, shared by onboarding and Profile.
 *
 * Optional and skippable, never required. Profile offers a primary key
 * and an optional fallback key; onboarding offers the primary key only.
 * Keys are sent only to the lockedin backend, which tests each one and
 * stores it encrypted. The browser only ever sees provider, model and
 * the last four characters. Routing is primary, then fallback, then
 * lockedin platform AI.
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

function connectedLine(slot, slotStatus) {
  const label = slot === "primary" ? "Primary key connected: " : "Fallback key connected: ";
  const routing =
    slot === "primary"
      ? ". Your AI actions use this key first, then your fallback key if you add one, then lockedin platform AI."
      : ". This key answers only when your primary key cannot, before lockedin platform AI.";
  return createEl("p", { className: "status-text" }, [
    label,
    createEl("strong", { text: slotStatus.providerLabel || slotStatus.provider || "" }),
    ", model ",
    createEl("strong", { text: slotStatus.model || "" }),
    ", key ending ",
    createEl("strong", { text: slotStatus.last4 || "" }),
    routing,
  ]);
}

function keyForm(container, status, onboarding, slot) {
  const slotStatus = slot === "primary" ? status : status.fallback || {};
  const connected = Boolean(slotStatus.connected);
  const providers = status.providers || [];
  const firstProvider =
    providers.find((p) => p.id === slotStatus.provider) || providers[0] || {};
  const prefix = `byok-${slot}`;

  const heading =
    slot === "primary"
      ? null
      : createEl("h3", { text: connected ? "Fallback key" : "Add a fallback key" });
  const intro = connected
    ? connectedLine(slot, slotStatus)
    : createEl("p", {
        className: "status-text",
        text:
          slot === "primary"
            ? "Optional. Connect your own Gemini, Groq, OpenAI or OpenRouter key and your " +
              "AI actions use your provider quota first, then your fallback key if you add " +
              "one, then lockedin platform AI. Skipping is fine, everything still works."
            : "Optional. Add a second key, from the same or a different provider, and it " +
              "answers when your primary key fails or runs out of quota, before lockedin " +
              "platform AI takes over.",
      });

  const providerSelect = createEl(
    "select",
    { className: "select", attrs: { id: `${prefix}-provider` } },
    providers.map((p) => createOption(p.id, p.label, p.id === slotStatus.provider))
  );
  const modelSelect = createEl("select", {
    className: "select",
    attrs: { id: `${prefix}-model` },
  });
  const keyInput = createEl("input", {
    className: "input",
    attrs: {
      id: `${prefix}-key`,
      type: "password",
      autocomplete: "off",
      autocapitalize: "off",
      spellcheck: "false",
      placeholder: firstProvider.keyHint || "Paste your API key",
    },
  });
  const hint = createEl("p", {
    className: "form-hint",
    text:
      `${firstProvider.keyHint || ""} ` +
      "The key is tested once, stored encrypted on the server, and never shown again.",
  });
  const statusEl = createEl("p", {
    className: "status-text",
    attrs: { "aria-live": "polite" },
  });
  const connectBtn = createEl("button", {
    className: "btn btn-primary",
    text: connected
      ? `Test and replace ${slot} key`
      : slot === "primary"
        ? "Test and connect"
        : "Test and add fallback key",
    attrs: { type: "button" },
  });
  const deleteBtn = connected
    ? createEl("button", {
        className: "btn btn-secondary",
        text: `Delete ${slot} key`,
        attrs: { type: "button" },
      })
    : null;

  const form = createEl("div", { className: "stack" }, [
    heading,
    intro,
    createEl("div", { className: "grid-2" }, [
      createEl("div", { className: "form-field" }, [
        createEl("label", { text: "Provider", attrs: { for: `${prefix}-provider` } }),
        providerSelect,
      ]),
      createEl("div", { className: "form-field" }, [
        createEl("label", { text: "Model", attrs: { for: `${prefix}-model` } }),
        modelSelect,
      ]),
    ]),
    createEl("div", { className: "form-field" }, [
      createEl("label", {
        text: connected
          ? `Replace your ${slot} API key`
          : slot === "primary"
            ? "Your API key"
            : "Your fallback API key",
        attrs: { for: `${prefix}-key` },
      }),
      keyInput,
      hint,
    ]),
    createEl("div", { className: "nav-actions" }, [
      connectBtn,
      deleteBtn,
      onboarding && slot === "primary" && !connected ? skipButton() : null,
    ]),
    statusEl,
  ]);

  function syncModels() {
    const provider = providers.find((p) => p.id === providerSelect.value) || {};
    const selectedModel = slotStatus.provider === provider.id ? slotStatus.model : provider.defaultModel;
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

  connectBtn.addEventListener("click", async () => {
    const apiKey = keyInput.value.trim();
    if (!apiKey) {
      showToast("Paste your API key first, or skip this step.", "error");
      keyInput.focus();
      return;
    }
    connectBtn.disabled = true;
    statusEl.textContent = "Testing your key with the provider...";
    statusEl.className = "status-text";
    try {
      const saved = await apiFetch("/api/assistant/key", {
        method: "PUT",
        body: JSON.stringify({
          provider: providerSelect.value,
          model: modelSelect.value,
          apiKey,
          slot,
        }),
      });
      keyInput.value = "";
      showToast(
        slot === "primary" ? "Your AI assistant is connected" : "Your fallback key is connected",
        "success"
      );
      draw(container, saved, onboarding);
    } catch (err) {
      keyInput.value = "";
      statusEl.textContent = err.message;
      statusEl.className = "status-text status-error";
      showToast(err.message, "error");
      connectBtn.disabled = false;
    }
  });

  deleteBtn?.addEventListener("click", async () => {
    deleteBtn.disabled = true;
    try {
      const saved = await apiFetch(`/api/assistant/key?slot=${slot}`, { method: "DELETE" });
      showToast(
        slot === "primary"
          ? "Your primary key was deleted. Your fallback key and platform AI remain."
          : "Your fallback key was deleted. Your primary key remains.",
        "success"
      );
      draw(container, saved, onboarding);
    } catch (err) {
      showToast(err.message, "error");
      deleteBtn.disabled = false;
    }
  });

  return form;
}

function draw(container, status, onboarding) {
  if (!status.encryptionConfigured) {
    const children = [
      status.connected ? connectedLine("primary", status) : null,
      status.fallbackConnected ? connectedLine("fallback", status.fallback) : null,
      createEl("p", {
        className: "status-text",
        text: "Connecting your own key is not available right now. lockedin platform AI still works.",
      }),
      onboarding && !status.anyConnected
        ? createEl("div", { className: "nav-actions" }, [skipButton()])
        : null,
    ];
    container.replaceChildren(createEl("div", { className: "stack" }, children));
    bindSkip(container);
    return;
  }

  const children = [
    keyForm(container, status, onboarding, "primary"),
    createEl("p", { className: "form-hint", text: status.costNote || "" }),
    createEl("p", { className: "form-hint", text: status.privacyNote || "" }),
  ];

  if (onboarding) {
    children.push(
      createEl("p", { className: "form-hint" }, [
        "You can also add a fallback key later in ",
        createEl("a", { text: "Profile", attrs: { href: "profile.html#ai-assistant" } }),
        ", so a second provider answers when your primary key cannot.",
      ])
    );
  } else {
    children.push(keyForm(container, status, onboarding, "fallback"));
  }
  children.push(
    createEl("p", { className: "form-hint" }, [
      "Then chat with it in ",
      createEl("a", { text: "Study, Personal AI assistant", attrs: { href: "study.html#assistant" } }),
      ".",
    ])
  );
  container.replaceChildren(createEl("div", { className: "stack" }, children));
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
