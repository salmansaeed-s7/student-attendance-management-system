/* Shared offline UI utilities for SAMS */

window.SAMS = (function () {
  function escapeHtml(value) {
    if (value === null || value === undefined) return "";
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatRate(rate) {
    if (rate === null || rate === undefined || Number.isNaN(Number(rate))) {
      return "N/A";
    }
    return `${Number(rate).toFixed(1)}%`;
  }

  function statusPill(status) {
    const clean = String(status || "").toLowerCase();
    const label = clean ? clean.charAt(0).toUpperCase() + clean.slice(1) : "Unmarked";
    const cssClass = ["present", "absent", "late", "excused", "pending", "approved", "rejected"].includes(clean)
      ? `pill-${clean}`
      : "pill-neutral";
    return `<span class="pill ${cssClass}">${escapeHtml(label)}</span>`;
  }

  function toast(message, type = "success") {
    const container = document.getElementById("toast-container");
    if (!container) return;

    const el = document.createElement("div");
    el.className = `toast toast-${type}`;
    el.setAttribute("role", "status");
    el.innerHTML = `
      <span>${escapeHtml(message)}</span>
      <button type="button" class="toast-close" aria-label="Dismiss">&times;</button>
    `;

    const dismiss = () => el.remove();
    el.querySelector(".toast-close").addEventListener("click", dismiss);
    container.appendChild(el);
    window.setTimeout(dismiss, 4500);
  }

  async function api(url, options = {}) {
    const config = {
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {}),
      },
      ...options,
    };
    if (config.body && typeof config.body !== "string") {
      config.body = JSON.stringify(config.body);
    }

    const res = await fetch(url, config);
    let data = null;
    const contentType = res.headers.get("content-type") || "";
    if (contentType.includes("application/json")) {
      data = await res.json();
    }

    if (!res.ok) {
      let detail = `Request failed (${res.status})`;
      if (data && data.detail) {
        detail = Array.isArray(data.detail)
          ? data.detail.map((d) => d.msg || String(d)).join("; ")
          : String(data.detail);
      }
      const err = new Error(detail);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function openModal({ title, bodyHtml, submitLabel = "Save", submitClass = "btn-primary", onSubmit, showSubmit = true }) {
    const backdrop = document.getElementById("modal-backdrop");
    const titleEl = document.getElementById("modal-title");
    const bodyEl = document.getElementById("modal-body");
    const footerEl = document.getElementById("modal-footer");

    titleEl.textContent = title;
    bodyEl.innerHTML = bodyHtml;

    footerEl.innerHTML = "";
    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "btn btn-secondary";
    cancelBtn.textContent = showSubmit ? "Cancel" : "Close";
    cancelBtn.addEventListener("click", closeModal);
    footerEl.appendChild(cancelBtn);

    if (showSubmit) {
      const submitBtn = document.createElement("button");
      submitBtn.type = "button";
      submitBtn.className = `btn ${submitClass}`;
      submitBtn.textContent = submitLabel;
      submitBtn.addEventListener("click", async () => {
        const errorBox = bodyEl.querySelector(".modal-error");
        if (errorBox) {
          errorBox.classList.add("hidden");
          errorBox.textContent = "";
        }
        submitBtn.disabled = true;
        try {
          const shouldClose = await onSubmit(bodyEl);
          if (shouldClose !== false) {
            closeModal();
          }
        } catch (err) {
          if (errorBox) {
            errorBox.textContent = err.message || "Operation failed.";
            errorBox.classList.remove("hidden");
          } else {
            toast(err.message || "Operation failed.", "error");
          }
        } finally {
          submitBtn.disabled = false;
        }
      });
      footerEl.appendChild(submitBtn);
    }

    backdrop.classList.remove("hidden");
  }

  function closeModal() {
    const backdrop = document.getElementById("modal-backdrop");
    if (backdrop) {
      backdrop.classList.add("hidden");
    }
  }

  function todayIso() {
    const now = new Date();
    const y = now.getFullYear();
    const m = String(now.getMonth() + 1).padStart(2, "0");
    const d = String(now.getDate()).padStart(2, "0");
    return `${y}-${m}-${d}`;
  }

  function formatDateTime(iso) {
    if (!iso) return "";
    return String(iso).replace("T", " ").slice(0, 16);
  }

  document.addEventListener("DOMContentLoaded", () => {
    const closeBtn = document.getElementById("modal-close-btn");
    const backdrop = document.getElementById("modal-backdrop");
    if (closeBtn) closeBtn.addEventListener("click", closeModal);
    if (backdrop) {
      backdrop.addEventListener("click", (e) => {
        if (e.target === backdrop) closeModal();
      });
    }
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeModal();
    });
  });

  return {
    escapeHtml,
    formatRate,
    statusPill,
    toast,
    api,
    openModal,
    closeModal,
    todayIso,
    formatDateTime,
  };
})();
