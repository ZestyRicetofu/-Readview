/** Theme management (system/light/dark), focus accessibility, and keyboard shortcuts. */

import { hooks, state } from "./state.js";
import { $, announceA11y, closeModal, openModal } from "./utils.js";

function resolveEffectiveTheme(mode) {
  if (mode === "dark" || mode === "light") return mode;
  if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
    return "dark";
  }
  return "light";
}

export function applyTheme(mode = state.prefs.theme || "system") {
  const safeMode = mode === "dark" || mode === "light" ? mode : "system";
  state.prefs.theme = safeMode;
  const resolved = resolveEffectiveTheme(safeMode);
  document.documentElement.dataset.theme = resolved;
  document.documentElement.dataset.themeMode = safeMode;
  const sel = $("themeModeSelect");
  if (sel && sel.value !== safeMode) {
    sel.value = safeMode;
  }
}

export function initThemeWatcher() {
  applyTheme(state.prefs.theme || "system");
  if (window.matchMedia) {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const listener = () => {
      if ((state.prefs.theme || "system") === "system") {
        applyTheme("system");
      }
    };
    if (typeof mq.addEventListener === "function") {
      mq.addEventListener("change", listener);
    }
  }
}

function isEditableElement(el) {
  if (!(el instanceof Element)) return false;
  const tag = el.tagName.toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select") return true;
  return Boolean(el.closest("[contenteditable='true']"));
}

function anyModalOpen() {
  return Boolean(document.querySelector(".modal-backdrop:not(.hidden)"));
}

export function setupGlobalShortcuts() {
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      const order = [
        "shortcutsModal",
        "bookDetailModal",
        "schemeEditorModal",
        "schemeNameModal",
        "checkConfirmModal",
        "guideModal",
        "settingsModal",
      ];
      for (const id of order) {
        const el = $(id);
        if (el && !el.classList.contains("hidden")) {
          closeModal(id);
          return;
        }
      }
      return;
    }

    if ((e.metaKey || e.ctrlKey) && e.key === ",") {
      e.preventDefault();
      hooks.openSettingsModal("general");
      return;
    }

    if (anyModalOpen() || isEditableElement(e.target)) {
      return;
    }

    if (e.key === "?" || (e.shiftKey && e.key === "/")) {
      e.preventDefault();
      openModal("shortcutsModal");
      announceA11y("已打开快捷键说明窗口");
      return;
    }

    if (state.view === "quiz" && hooks.handleQuizShortcut(e)) {
      return;
    }
  });
}
