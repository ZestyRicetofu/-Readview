/** Top-level view router, unified topbar navigation stack, home Bento stage switching, and Settings modal navigation. */

import { syncDefaultControlsToViews } from "../schemes.js";
import { hooks, state } from "../state.js";
import { $, clearAlert, openModal } from "../utils.js";

const NAV_LABELS = {
  "home:root": "主页",
  "home:review": "温习",
  "home:more": "更多",
  stats: "个人中心",
  recommend: "荐书",
  search: "检索",
  date: "按日期温习",
  book: "按书目温习",
  suggest: "推荐复习",
  quiz: "答题温习",
  summary: "本轮结算",
};

function navEntryKey(entry) {
  if (!entry || entry.view === "home") {
    return `home:${entry?.homeLevel || "root"}`;
  }
  return entry.view;
}

export function syncNavStack(viewName, homeLevel = "root") {
  const normalizedHomeLevel = viewName === "home" ? homeLevel || "root" : "root";
  if (viewName === "home" && normalizedHomeLevel === "root") {
    state.navStack = [{ view: "home", homeLevel: "root" }];
    return;
  }
  const target = { view: viewName, homeLevel: normalizedHomeLevel };
  const targetKey = navEntryKey(target);
  const stack = Array.isArray(state.navStack) && state.navStack.length
    ? state.navStack
    : [{ view: "home", homeLevel: "root" }];
  const existingIdx = stack.findIndex((item) => navEntryKey(item) === targetKey);
  if (existingIdx !== -1) {
    state.navStack = stack.slice(0, existingIdx + 1);
  } else {
    state.navStack = [...stack, target];
  }
}

export function updateTopbarNav() {
  const stack = Array.isArray(state.navStack) && state.navStack.length
    ? state.navStack
    : [{ view: "home", homeLevel: "root" }];
  const depth = Math.max(0, stack.length - 1);

  $("topbarNavGroup")?.classList.toggle("hidden", depth < 1);
  $("navBackBtn")?.classList.toggle("hidden", depth < 1);
  $("backHomeBtn")?.classList.toggle("hidden", depth < 2);

  const backBtn = $("navBackBtn");
  if (backBtn && depth >= 1) {
    const prev = stack[stack.length - 2];
    const prevLabel = NAV_LABELS[navEntryKey(prev)] || "上一级";
    backBtn.title = `返回上一级（${prevLabel}）`;
    backBtn.setAttribute("aria-label", `返回上一级：${prevLabel}`);
  }
}

export function updateHomeDateCaption() {
  const el = $("homeDateCaption");
  if (!el) return;
  const now = new Date();
  const weekdays = ["星期日", "星期一", "星期二", "星期三", "星期四", "星期五", "星期六"];
  el.textContent = `${now.getFullYear()} 年 ${now.getMonth() + 1} 月 ${now.getDate()} 日 · ${weekdays[now.getDay()]}`;
}

let homeStageTimer = null;

export function applyHomeLevelDom(targetLevel, animateIn = false) {
  state.homeLevel = targetLevel;
  const stageIds = {
    root: "homeLevel1",
    review: "homeLevel2Review",
    more: "homeLevel2More",
  };
  const subNav = $("homeSubNav");
  const subTitle = $("homeSubTitle");
  if (subNav) {
    subNav.classList.toggle("hidden", targetLevel === "root");
  }
  if (subTitle) {
    subTitle.textContent = targetLevel === "review" ? "温习" : "更多";
  }
  Object.entries(stageIds).forEach(([lvl, id]) => {
    const el = $(id);
    if (!el) return;
    el.classList.remove("is-exiting", "is-entering");
    const isTarget = lvl === targetLevel;
    el.classList.toggle("hidden", !isTarget);
    if (isTarget && animateIn) {
      void el.offsetWidth;
      el.classList.add("is-entering");
      window.setTimeout(() => el.classList.remove("is-entering"), 280);
    }
  });
  updateTopbarNav();
  if (targetLevel === "review") {
    hooks.onEnterHomeReview?.();
  }
}

export function switchHomeLevel(targetLevel, animate = true, options = {}) {
  const { fromHistory = false } = options;
  if (!fromHistory) {
    syncNavStack("home", targetLevel);
  }
  updateTopbarNav();

  if (homeStageTimer !== null) {
    window.clearTimeout(homeStageTimer);
    homeStageTimer = null;
  }
  const reduced = Boolean(
    window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
  if (!animate || reduced || state.homeLevel === targetLevel) {
    applyHomeLevelDom(targetLevel, false);
    return;
  }
  const stageIds = {
    root: "homeLevel1",
    review: "homeLevel2Review",
    more: "homeLevel2More",
  };
  const currentEl = $(stageIds[state.homeLevel]);
  if (currentEl && !currentEl.classList.contains("hidden")) {
    currentEl.classList.add("is-exiting");
  }
  homeStageTimer = window.setTimeout(() => {
    homeStageTimer = null;
    applyHomeLevelDom(targetLevel, true);
  }, 170);
}

export function setView(viewName, options = {}) {
  const { homeLevel = "root", fromHistory = false } = options;
  if (!fromHistory) {
    syncNavStack(viewName, viewName === "home" ? homeLevel : "root");
  }
  state.view = viewName;
  const mapping = {
    home: "homeView",
    date: "dateView",
    book: "bookView",
    suggest: "suggestView",
    stats: "statsView",
    recommend: "recommendView",
    search: "searchView",
    quiz: "quizView",
    summary: "summaryView",
  };
  Object.entries(mapping).forEach(([key, id]) => {
    const el = $(id);
    if (!el) return;
    const isTarget = key === viewName;
    el.classList.toggle("hidden", !isTarget);
    if (isTarget) {
      el.classList.remove("view-enter");
      void el.offsetWidth;
      el.classList.add("view-enter");
    }
  });
  if (viewName === "home") {
    updateHomeDateCaption();
    applyHomeLevelDom(homeLevel || "root", false);
  }
  updateTopbarNav();
  clearAlert();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

export function goBackOneLevel() {
  if (!Array.isArray(state.navStack) || state.navStack.length <= 1) return;
  state.navStack.pop();
  const prev = state.navStack[state.navStack.length - 1] || { view: "home", homeLevel: "root" };
  if (state.view === "home" && prev.view === "home") {
    switchHomeLevel(prev.homeLevel || "root", true, { fromHistory: true });
  } else {
    setView(prev.view, { homeLevel: prev.homeLevel || "root", fromHistory: true });
  }
}

export function goHome() {
  if (state.view === "home") {
    if (state.homeLevel !== "root") {
      state.navStack = [{ view: "home", homeLevel: "root" }];
      switchHomeLevel("root", true, { fromHistory: true });
    } else {
      syncNavStack("home", "root");
      updateTopbarNav();
    }
    return;
  }
  setView("home", { homeLevel: "root" });
}

export function switchSettingsTab(tabKey = "api") {
  const valid = ["api", "general", "advanced", "storage", "about"];
  const target = valid.includes(tabKey) ? tabKey : "api";
  state.settingsTab = target;

  document.querySelectorAll(".settings-nav-item").forEach((btn) => {
    const active = btn.dataset.settingsTab === target;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-selected", active ? "true" : "false");
  });
  document.querySelectorAll(".settings-panel").forEach((panel) => {
    panel.classList.toggle("hidden", panel.id !== `settingsPanel-${target}`);
  });

  $("saveApiBtn")?.classList.toggle("hidden", target !== "api");
  $("saveSettingsBtn")?.classList.toggle("hidden", target === "api" || target === "about");
  $("closeAboutBtn")?.classList.toggle("hidden", target !== "about");
}

export function openSettingsModal(tabKey = "general") {
  syncDefaultControlsToViews();
  hooks.loadReadingSyncStatus();
  hooks.onSettingsOpened?.(tabKey);
  switchSettingsTab(tabKey);
  openModal("settingsModal");
}
