/* Offline AI Assistant Slide-Over Drawer & HITL Confirmation UI */

window.SAMSAgent = (function () {
  const PROMPT_CHIPS = {
    admin: [
      "Who is below 75%?",
      "Show pending review requests",
      "Show Alice's attendance in CS302",
      "Mark everyone present in CS301 today except Bob",
    ],
    staff: [
      "Who is below 75% in my courses?",
      "Show CS301 attendance today",
      "Mark everyone present in CS301 today except Bob",
    ],
    student: [
      "How many classes do I need to reach 75%?",
      "Show my attendance summary",
      "What is the status of my review requests?",
    ],
  };

  let initialized = false;
  let drawer = null;
  let fab = null;
  let messagesEl = null;
  let inputEl = null;
  let sendBtn = null;
  let badgeEl = null;

  function setDrawerOpen(isOpen) {
    if (!drawer || !fab) return;
    drawer.classList.toggle("hidden", !isOpen);
    fab.setAttribute("aria-expanded", String(isOpen));
    if (isOpen && inputEl) {
      inputEl.focus();
    }
  }

  function appendMessage(text, who = "bot") {
    if (!messagesEl) return;
    const div = document.createElement("div");
    div.className = `agent-msg agent-msg-${who}`;
    div.textContent = String(text || "");
    messagesEl.appendChild(div);
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function renderHitlCard(pendingAction) {
    if (!messagesEl || !pendingAction) return;
    const payload = pendingAction.payload || {};
    const changes = Array.isArray(payload.changes) ? payload.changes : [];

    const card = document.createElement("div");
    card.className = "hitl-card";
    card.dataset.actionId = pendingAction.action_id;

    const rowsHtml = changes
      .map(
        (ch) => `
        <tr>
          <td><strong>${SAMS.escapeHtml(ch.student_name)}</strong></td>
          <td>${ch.previous_status ? SAMS.statusPill(ch.previous_status) : `<span class="pill pill-neutral">Unmarked</span>`}</td>
          <td>&rarr;</td>
          <td>${SAMS.statusPill(ch.new_status)}</td>
        </tr>`
      )
      .join("");

    card.innerHTML = `
      <p class="hitl-title">Confirmation Required: ${SAMS.escapeHtml(pendingAction.summary)}</p>
      <div class="form-hint" style="margin-bottom:0.45rem;">
        ${SAMS.escapeHtml(payload.course_code || "")} &mdash; ${SAMS.escapeHtml(payload.date || "")}.
        No database changes are saved until you click Confirm.
      </div>
      <table class="hitl-table">
        <thead>
          <tr><th>Student</th><th>Before</th><th></th><th>After</th></tr>
        </thead>
        <tbody>${rowsHtml}</tbody>
      </table>
      <div class="hitl-actions">
        <button type="button" class="btn btn-success btn-sm" data-hitl-confirm>Confirm Changes</button>
        <button type="button" class="btn btn-secondary btn-sm" data-hitl-cancel>Cancel</button>
      </div>
    `;

    const confirmBtn = card.querySelector("[data-hitl-confirm]");
    const cancelBtn = card.querySelector("[data-hitl-cancel]");
    const actionsEl = card.querySelector(".hitl-actions");

    confirmBtn.addEventListener("click", async () => {
      confirmBtn.disabled = true;
      cancelBtn.disabled = true;
      try {
        const res = await SAMS.api(`/api/agent/confirm/${encodeURIComponent(pendingAction.action_id)}`, {
          method: "POST",
        });
        card.classList.add("hitl-confirmed");
        actionsEl.innerHTML = `<span class="pill pill-approved">Confirmed &amp; Saved</span>`;
        appendMessage(res.message || "Attendance updates confirmed and saved.", "bot");
        SAMS.toast(res.message || "Attendance updated.");
        document.dispatchEvent(new CustomEvent("sams:data-updated"));
      } catch (err) {
        confirmBtn.disabled = false;
        cancelBtn.disabled = false;
        SAMS.toast(err.message || "Unable to confirm action.", "error");
        appendMessage(`Error confirming action: ${err.message}`, "bot");
      }
    });

    cancelBtn.addEventListener("click", async () => {
      confirmBtn.disabled = true;
      cancelBtn.disabled = true;
      try {
        const res = await SAMS.api(`/api/agent/cancel/${encodeURIComponent(pendingAction.action_id)}`, {
          method: "POST",
        });
        card.classList.add("hitl-cancelled");
        actionsEl.innerHTML = `<span class="pill pill-neutral">Cancelled</span>`;
        appendMessage(res.message || "Pending action cancelled.", "bot");
        SAMS.toast("Proposed action cancelled.", "info");
      } catch (err) {
        confirmBtn.disabled = false;
        cancelBtn.disabled = false;
        SAMS.toast(err.message || "Unable to cancel action.", "error");
      }
    });

    messagesEl.appendChild(card);
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  async function loadStatus() {
    if (!badgeEl) return;
    try {
      const status = await SAMS.api("/api/agent/status");
      badgeEl.textContent = status.display_label || (status.mode === "ollama" ? "Local LLM (Ollama)" : "Offline Rule Engine");
      badgeEl.classList.remove("mode-ollama", "mode-fallback");
      badgeEl.classList.add(status.mode === "ollama" ? "mode-ollama" : "mode-fallback");
      badgeEl.title = `Model: ${status.model || "unknown"}`;
    } catch (_) {
      badgeEl.textContent = "Offline Rule Engine";
      badgeEl.classList.add("mode-fallback");
    }
  }

  async function sendMessage(rawText) {
    const text = String(rawText || "").trim();
    if (!text) return;
    setDrawerOpen(true);
    appendMessage(text, "user");
    if (inputEl) inputEl.value = "";
    if (sendBtn) sendBtn.disabled = true;

    try {
      const res = await SAMS.api("/api/agent/chat", {
        method: "POST",
        body: { message: text },
      });
      appendMessage(res.reply || "Done.", "bot");
      if (res.pending_action) {
        renderHitlCard(res.pending_action);
      }
    } catch (err) {
      appendMessage(`Sorry, something went wrong: ${err.message}`, "bot");
      SAMS.toast(err.message || "AI request failed.", "error");
    } finally {
      if (sendBtn) sendBtn.disabled = false;
    }
  }

  function init() {
    if (initialized) return;
    drawer = document.getElementById("agent-drawer");
    fab = document.getElementById("agent-fab");
    if (!drawer || !fab) return;

    initialized = true;
    messagesEl = document.getElementById("agent-messages");
    inputEl = document.getElementById("agent-input");
    sendBtn = document.getElementById("agent-send-btn");
    badgeEl = document.getElementById("agent-mode-badge");
    const closeBtn = document.getElementById("agent-close-btn");
    const chipsEl = document.getElementById("agent-prompt-chips");
    const formEl = document.getElementById("agent-form");

    const role = drawer.dataset.userRole || "student";
    const chips = PROMPT_CHIPS[role] || PROMPT_CHIPS.student;
    chipsEl.innerHTML = chips
      .map((prompt) => `<button type="button" class="agent-chip" data-prompt="${SAMS.escapeHtml(prompt)}">${SAMS.escapeHtml(prompt)}</button>`)
      .join("");

    chipsEl.querySelectorAll(".agent-chip").forEach((chip) => {
      chip.addEventListener("click", () => sendMessage(chip.dataset.prompt));
    });

    fab.addEventListener("click", () => {
      const opening = drawer.classList.contains("hidden");
      setDrawerOpen(opening);
    });
    closeBtn.addEventListener("click", () => setDrawerOpen(false));

    formEl.addEventListener("submit", (e) => {
      e.preventDefault();
      sendMessage(inputEl.value);
    });

    appendMessage(
      `Hello! I'm your role-scoped offline SAMS assistant (${role} view). ` +
      `Ask a question or pick a quick prompt above.`,
      "bot"
    );
    loadStatus();
  }

  document.addEventListener("DOMContentLoaded", init);

  return {
    open: () => setDrawerOpen(true),
    ask: (prompt) => sendMessage(prompt),
  };
})();
