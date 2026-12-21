/** DOM, sanitization, date formatting, alerts, modal focus management, and clipboard helpers. */

import { state } from "./state.js";

export const $ = (id) => document.getElementById(id);

const modalLastFocus = new Map();

export function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function sanitizeUrl(url, allowedProtocols) {
  const raw = String(url || "").trim();
  if (!raw) return "";
  try {
    const parsed = new URL(raw);
    if (allowedProtocols.includes(parsed.protocol)) {
      return raw;
    }
  } catch {
    return "";
  }
  return "";
}

export function formatLocalDate(dateObj) {
  const y = dateObj.getFullYear();
  const m = String(dateObj.getMonth() + 1).padStart(2, "0");
  const d = String(dateObj.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function computeRangeStrings(days) {
  const end = new Date();
  const start = new Date();
  start.setDate(end.getDate() - Math.max(0, days - 1));
  return {
    startDate: formatLocalDate(start),
    endDate: formatLocalDate(end),
  };
}

export function formatSyncTimeLocal(isoStr) {
  if (!isoStr) return "从未同步";
  const d = new Date(isoStr);
  if (Number.isNaN(d.getTime())) return isoStr;
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function announceA11y(text) {
  const el = $("a11yAnnouncer");
  if (!el || !text) return;
  el.textContent = "";
  window.setTimeout(() => {
    el.textContent = String(text);
  }, 20);
}

export function showAlert(message, type = "error", targetId = "globalAlert") {
  const el = $(targetId);
  if (!el) return;
  if (!message) {
    el.className = "alert hidden";
    el.textContent = "";
    return;
  }
  el.className = `alert alert-${type}`;
  el.textContent = message;
  announceA11y(message);
  el.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

export function clearAlert() {
  showAlert("", "error", "globalAlert");
  showAlert("", "error", "apiModalAlert");
}

export function openModal(modalId) {
  clearAlert();
  const modal = $(modalId);
  if (!modal) return;
  if (document.activeElement instanceof HTMLElement) {
    modalLastFocus.set(modalId, document.activeElement);
  }
  modal.classList.remove("hidden");
  const focusable = modal.querySelector(
    'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
  );
  if (focusable instanceof HTMLElement && state.prefs?.theme !== "__no_focus__") {
    window.setTimeout(() => focusable.focus({ preventScroll: true }), 20);
  }
}

export function closeModal(modalId) {
  const modal = $(modalId);
  if (!modal || modal.classList.contains("hidden")) return;
  modal.classList.add("hidden");
  const prev = modalLastFocus.get(modalId);
  modalLastFocus.delete(modalId);
  if (prev instanceof HTMLElement && prev.isConnected) {
    window.setTimeout(() => prev.focus({ preventScroll: true }), 10);
  }
}

export async function copyTextToClipboard(text, btnEl) {
  const raw = String(text || "");
  if (!raw) return;
  let copied = false;
  if (navigator.clipboard && navigator.clipboard.writeText) {
    try {
      await navigator.clipboard.writeText(raw);
      copied = true;
    } catch {
      copied = false;
    }
  }
  if (!copied) {
    const ta = document.createElement("textarea");
    ta.value = raw;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try {
      copied = document.execCommand("copy");
    } catch {
      copied = false;
    }
    document.body.removeChild(ta);
  }
  if (copied && btnEl) {
    const orig = btnEl.textContent;
    btnEl.textContent = "已复制";
    window.setTimeout(() => {
      btnEl.textContent = orig;
    }, 1600);
  }
}

export function renderSkeleton(variant = "note-card", count = 3) {
  const n = Math.max(1, Math.min(8, Number(count) || 3));
  if (variant === "book-row") {
    return Array.from({ length: n }, () => `
      <div class="skeleton-row" aria-hidden="true">
        <div class="skeleton-block skeleton-cover"></div>
        <div class="skeleton-row-lines">
          <div class="skeleton-line w-80"></div>
          <div class="skeleton-line w-40"></div>
        </div>
        <div class="skeleton-block skeleton-pill"></div>
      </div>
    `).join("");
  }
  if (variant === "kpi") {
    return Array.from({ length: n }, () => `
      <div class="skeleton-kpi-tile" aria-hidden="true">
        <div class="skeleton-line w-40"></div>
        <div class="skeleton-line w-60" style="height:22px"></div>
        <div class="skeleton-line w-80"></div>
      </div>
    `).join("");
  }
  return Array.from({ length: n }, () => `
    <div class="card skeleton-card" aria-hidden="true">
      <div class="skeleton-line w-40"></div>
      <div class="skeleton-line w-95"></div>
      <div class="skeleton-line w-80"></div>
    </div>
  `).join("");
}

export function inlineSpinnerHtml(label = "") {
  return `<span class="inline-loading-row"><span class="inline-spinner" aria-hidden="true"></span><span>${escapeHtml(label)}</span></span>`;
}
