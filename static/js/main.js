(() => {
  "use strict";

  const EMAIL_REGEX = /^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$/;
  const PHONE_REGEX = /^[0-9+\-()\s.]{7,25}$/;

  function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text == null ? "" : String(text);
    return div.innerHTML;
  }

  function formatChatText(text) {
    const escaped = escapeHtml(text);
    return escaped
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/\n/g, "<br>");
  }

  // Mobile Menu Toggle
  const mobileMenuBtn = document.getElementById("mobileMenuBtn");
  const navLinks = document.getElementById("navLinks");
  if (mobileMenuBtn && navLinks) {
    mobileMenuBtn.addEventListener("click", () => {
      const isOpen = navLinks.classList.toggle("open");
      mobileMenuBtn.setAttribute("aria-expanded", String(isOpen));
    });
    navLinks.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => {
        navLinks.classList.remove("open");
        mobileMenuBtn.setAttribute("aria-expanded", "false");
      });
    });
  }

  // Lead Capture Form Validation & Submission
  const leadForm = document.getElementById("leadCaptureForm");
  const aiResultCard = document.getElementById("aiResultCard");
  const submitBtn = document.getElementById("submitLeadBtn");
  const formAlert = document.getElementById("formGlobalAlert");
  const submitAnotherBtn = document.getElementById("submitAnotherBtn");

  function setFieldError(fieldName, message) {
    const errEl = document.querySelector(`[data-error-for="${fieldName}"]`);
    const inputEl = leadForm ? leadForm.elements[fieldName] : null;
    if (errEl) errEl.textContent = message || "";
    if (inputEl && inputEl.closest(".field")) {
      inputEl.closest(".field").classList.toggle("has-error", Boolean(message));
    }
  }

  function clearAllErrors() {
    if (!leadForm) return;
    leadForm.querySelectorAll(".field-error").forEach((el) => (el.textContent = ""));
    leadForm.querySelectorAll(".field").forEach((f) => f.classList.remove("has-error"));
    if (formAlert) {
      formAlert.classList.add("hidden");
      formAlert.textContent = "";
    }
  }

  function validateFormValues(data) {
    const errors = {};
    if (!data.name || data.name.length < 2) {
      errors.name = "Please enter your full name (at least 2 characters).";
    }
    if (!data.email || !EMAIL_REGEX.test(data.email)) {
      errors.email = "Please enter a valid work email address.";
    }
    if (data.phone && !PHONE_REGEX.test(data.phone)) {
      errors.phone = "Enter a valid phone number (7–25 digits/symbols).";
    }
    if (!data.message || data.message.length < 10) {
      errors.message = "Please describe your automation goals (at least 10 characters).";
    }
    return errors;
  }

  function setLoading(isLoading) {
    if (!submitBtn) return;
    submitBtn.disabled = isLoading;
    const label = submitBtn.querySelector(".btn-label");
    const spinner = submitBtn.querySelector(".btn-spinner");
    if (label) label.textContent = isLoading ? "Running AI Qualification..." : "Submit & Run AI Qualification";
    if (spinner) spinner.classList.toggle("hidden", !isLoading);
  }

  function renderLeadResult(lead) {
    if (!aiResultCard || !leadForm) return;
    document.getElementById("resultHeadline").textContent = `Welcome, ${lead.name}! Your inquiry is qualified.`;
    const scoreBadge = document.getElementById("resultScoreBadge");
    scoreBadge.textContent = `${lead.ai_score} / 100`;
    scoreBadge.className = "result-score-pill";
    scoreBadge.classList.add(
      lead.temperature === "HOT"
        ? "score-hot"
        : lead.temperature === "WARM"
          ? "score-warm"
          : "score-cold"
    );

    document.getElementById("resultTemp").textContent = lead.temperature;
    document.getElementById("resultStage").textContent = lead.pipeline_stage;
    document.getElementById("resultEngine").textContent = lead.qualification_engine;
    document.getElementById("resultReasoning").textContent = lead.ai_reasoning;
    document.getElementById("resultNextAction").textContent = lead.ai_next_action;
    document.getElementById("resultReplySubject").textContent = lead.auto_reply_subject;
    document.getElementById("resultReplyBody").textContent = lead.auto_reply_body;

    leadForm.classList.add("hidden");
    aiResultCard.classList.remove("hidden");
  }

  if (leadForm) {
    leadForm.querySelectorAll("input, textarea, select").forEach((el) => {
      el.addEventListener("input", () => setFieldError(el.name, ""));
    });

    leadForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      clearAllErrors();

      const formData = new FormData(leadForm);
      const payload = {};
      formData.forEach((value, key) => {
        payload[key] = typeof value === "string" ? value.trim() : value;
      });
      payload.source = "Lead Form";

      const clientErrors = validateFormValues(payload);
      if (Object.keys(clientErrors).length > 0) {
        Object.entries(clientErrors).forEach(([k, msg]) => setFieldError(k, msg));
        return;
      }

      setLoading(true);
      try {
        const res = await fetch("/api/leads", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const body = await res.json();

        if (!res.ok) {
          if (body.field_errors) {
            Object.entries(body.field_errors).forEach(([k, msg]) => setFieldError(k, msg));
          } else if (formAlert) {
            formAlert.textContent = body.error || "Unable to submit lead. Please try again.";
            formAlert.classList.remove("hidden");
          }
          return;
        }

        renderLeadResult(body.lead);
      } catch (_err) {
        if (formAlert) {
          formAlert.textContent = "Network error while contacting LeadPilot AI. Please retry.";
          formAlert.classList.remove("hidden");
        }
      } finally {
        setLoading(false);
      }
    });
  }

  if (submitAnotherBtn && leadForm && aiResultCard) {
    submitAnotherBtn.addEventListener("click", () => {
      leadForm.reset();
      clearAllErrors();
      aiResultCard.classList.add("hidden");
      leadForm.classList.remove("hidden");
    });
  }

  // Chatbot Widget
  const chatLauncher = document.getElementById("chatLauncher");
  const chatWindow = document.getElementById("chatWindow");
  const chatCloseBtn = document.getElementById("chatCloseBtn");
  const navChatBtn = document.getElementById("navChatBtn");
  const heroChatBtn = document.getElementById("heroChatBtn");
  const chatForm = document.getElementById("chatForm");
  const chatInput = document.getElementById("chatInput");
  const chatMessages = document.getElementById("chatMessages");
  const chatSendBtn = document.getElementById("chatSendBtn");
  const chatEngineLabel = document.getElementById("chatEngineLabel");
  const chatSuggestions = document.getElementById("chatSuggestions");

  const chatHistory = [];

  function openChat() {
    if (!chatWindow || !chatLauncher) return;
    chatWindow.classList.remove("hidden");
    chatLauncher.classList.add("hidden");
    chatLauncher.setAttribute("aria-expanded", "true");
    if (chatInput) chatInput.focus();
  }

  function closeChat() {
    if (!chatWindow || !chatLauncher) return;
    chatWindow.classList.add("hidden");
    chatLauncher.classList.remove("hidden");
    chatLauncher.setAttribute("aria-expanded", "false");
  }

  [chatLauncher, navChatBtn, heroChatBtn].forEach((btn) => {
    if (btn) btn.addEventListener("click", openChat);
  });
  if (chatCloseBtn) chatCloseBtn.addEventListener("click", closeChat);

  function appendMessage(role, htmlContent) {
    if (!chatMessages) return null;
    const wrapper = document.createElement("div");
    wrapper.className = `chat-msg ${role === "user" ? "user" : "bot"}`;
    const bubble = document.createElement("div");
    bubble.className = "msg-bubble";
    bubble.innerHTML = htmlContent;
    wrapper.appendChild(bubble);
    chatMessages.appendChild(wrapper);
    chatMessages.scrollTop = chatMessages.scrollHeight;
    return wrapper;
  }

  async function sendChatPrompt(text) {
    const message = text.trim();
    if (!message) return;

    appendMessage("user", escapeHtml(message));
    if (chatInput) chatInput.value = "";
    if (chatSendBtn) chatSendBtn.disabled = true;

    const typingNode = appendMessage("bot", "<em>Thinking...</em>");

    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message,
          history: chatHistory.slice(-8),
        }),
      });
      const data = await res.json();
      if (typingNode) typingNode.remove();

      if (!res.ok) {
        appendMessage("bot", escapeHtml(data.error || "Sorry, I couldn't process that message."));
        return;
      }

      chatHistory.push({ role: "user", content: message });
      chatHistory.push({ role: "assistant", content: data.reply });

      if (chatEngineLabel && data.engine) {
        chatEngineLabel.textContent = data.engine;
      }
      appendMessage("bot", formatChatText(data.reply));
    } catch (_err) {
      if (typingNode) typingNode.remove();
      appendMessage("bot", "Connection error while reaching the AI assistant. Please try again.");
    } finally {
      if (chatSendBtn) chatSendBtn.disabled = false;
      if (chatInput) chatInput.focus();
    }
  }

  if (chatForm) {
    chatForm.addEventListener("submit", (e) => {
      e.preventDefault();
      if (chatInput) sendChatPrompt(chatInput.value);
    });
  }

  if (chatSuggestions) {
    chatSuggestions.querySelectorAll(".chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const prompt = chip.getAttribute("data-prompt");
        if (prompt) sendChatPrompt(prompt);
      });
    });
  }
})();
