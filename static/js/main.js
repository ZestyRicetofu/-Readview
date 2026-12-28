/** Frontend entry point: wires cross-module hooks, DOM listeners, tooltips, and startup sync. */

import { applyTheme, initThemeWatcher, setupGlobalShortcuts } from "./a11y_theme.js";
import { downloadAuthedFile, updateApiStatusPill } from "./api.js";
import { applySchemeToBuilder, getSchemeById, setBuilderTotalCount, syncBuilderUi } from "./builder.js";
import { cancelActiveJob, startSyncJob } from "./jobs.js";
import { deleteSchemeById, loadSchemesFromServer, setDefaultSchemeById, syncDefaultControlsToViews } from "./schemes.js";
import { AI_PRESETS, LEGACY_SCHEMES_STORAGE_KEY, STORAGE_KEY, allocateCountsByRatio, hooks, state } from "./state.js";
import { $, closeModal, copyTextToClipboard, escapeHtml, openModal, showAlert } from "./utils.js";
import {
  closeOnboardingModal,
  handleOnboardingCopySupportLink,
  handleOnboardingEnableMock,
  handleOnboardingGoApi,
  handleOnboardingResetSample,
  handleOnboardingSampleClick,
  handleOnboardingToggleQuote,
  jumpOnboardingStep,
  openOnboardingModal,
  shouldShowOnboarding,
  stepOnboarding,
} from "./views/onboarding.js";
import { goBackOneLevel, goHome, openSettingsModal, setView, switchHomeLevel, switchSettingsTab } from "./views/home.js";
import { handleAppealClick, handleClarifyClick, handleFavoriteClick, handleOptionClick, handleQuizShortcut, handleResolveAppeal, handleToggleSourceQuote, startQuizFromSource, submitQuestionAnswer } from "./views/quiz.js";
import { enterBookReview, fetchNotebooks, filterBooks, renderBookChapterPicker, renderBookNotes, selectBook } from "./views/review_book.js";
import { applyDateRangeSelection, enterDateReview, fetchDateNotes, fetchReadingCalendar, getVisibleDateDays, renderDateBooks, renderDateNotes, renderReadingCalendar } from "./views/review_date.js";
import { ensureHomeSuggestionsLoaded, fetchReviewRecommendations, openSuggestionDetail, quickStartSuggestion, renderSuggestNotes } from "./views/review_suggest.js";
import {
  applyPreset,
  checkAiConnectivity,
  checkAppUpdate,
  checkWeReadConnectivity,
  clearKeychainSecrets,
  clearReadingCache,
  finalizeSaveApi,
  handleConfirmEditorScheme,
  handleConfirmRunCheck,
  handleConfirmSaveScheme,
  handleDbRestoreFile,
  handleImportQuestionsFile,
  handleSaveApiClick,
  handleSaveSettingsModal,
  loadAiUsage,
  loadEnvStatus,
  loadPreferences,
  loadReadingSyncStatus,
  loadRecentLogsPreview,
  migrateLegacyPlaintextKeys,
  openGuideModal,
  openSchemeEditorModal,
  openSchemeNameModal,
  refreshActiveViewData,
  renderReadingSyncStatus,
  resetConnectivity,
  runDbHealthCheck,
  saveAiBudget,
  savePreferences,
  setAiEndpointExpanded,
  switchGuideTab,
  syncAllClearButtons,
  syncClearButtonForInput,
  syncEnvWeReadUi,
  syncMockModeUi,
  syncSchemeEditorUi,
  updateAiEndpointPreview,
  updateWeReadSkills,
} from "./views/settings.js";
import { enterRecommendView, fetchRecommendations, fetchSimilarRecommendations } from "./views/recommend.js";
import { clearSearchHistory, enterSearchView, openBookDetailModal, openSimilarFromSearch, runStoreSearch, setSearchScope } from "./views/search.js";
import { enterStatsView, fetchStatsCalendar, fetchStatsOverview, jumpToDateFromStats, renderStatsCalendar, switchStatsTab } from "./views/stats.js";
import { jumpToQuizQuestion, openQuizSummary } from "./views/summary.js";

function wireHooks() {
  hooks.savePreferences = savePreferences;
  hooks.loadReadingSyncStatus = loadReadingSyncStatus;
  hooks.renderReadingSyncStatus = renderReadingSyncStatus;
  hooks.onSyncJobCompleted = refreshActiveViewData;
  hooks.openSettingsModal = openSettingsModal;
  hooks.enterRecommendView = enterRecommendView;
  hooks.enterSearchView = enterSearchView;
  hooks.onEnterHomeReview = ensureHomeSuggestionsLoaded;
  hooks.handleQuizShortcut = handleQuizShortcut;
  hooks.onSettingsOpened = (tabKey) => {
    if (tabKey === "advanced" || tabKey === "api") {
      loadAiUsage();
    }
  };
}

function bindEvents() {
  $("brandHomeBtn").addEventListener("click", goHome);
  $("navBackBtn").addEventListener("click", goBackOneLevel);
  $("backHomeBtn").addEventListener("click", goHome);
  $("syncReadingBtn").addEventListener("click", () => startSyncJob(false));
  $("apiStatusPill").addEventListener("click", () => {
    state.pendingModeAfterApi = null;
    openSettingsModal("api");
  });
  $("openSettingsModalBtn").addEventListener("click", () => openSettingsModal("general"));
  $("openShortcutsBtn")?.addEventListener("click", () => openModal("shortcutsModal"));
  $("openOnboardingBtn")?.addEventListener("click", () => {
    closeModal("settingsModal");
    openOnboardingModal(0);
  });
  $("onboardingCloseBtn")?.addEventListener("click", () => closeOnboardingModal(true));
  $("onboardingSkipBtn")?.addEventListener("click", () => closeOnboardingModal(true));
  $("onboardingPrevBtn")?.addEventListener("click", () => stepOnboarding(-1));
  $("onboardingNextBtn")?.addEventListener("click", () => stepOnboarding(1));
  $("onboardingStepDots")?.addEventListener("click", (e) => {
    const dot = e.target.closest("[data-onboarding-step]");
    if (dot) jumpOnboardingStep(Number(dot.dataset.onboardingStep));
  });
  $("onboardingBody")?.addEventListener("click", (e) => {
    const choiceBtn = e.target.closest("[data-onboarding-choice]");
    if (choiceBtn) {
      handleOnboardingSampleClick(choiceBtn.dataset.onboardingChoice);
      return;
    }
    if (e.target.closest(".onboarding-reset-sample-btn")) {
      handleOnboardingResetSample();
      return;
    }
    if (e.target.closest(".onboarding-quote-toggle-btn")) {
      handleOnboardingToggleQuote();
      return;
    }
    if (e.target.closest(".onboarding-go-api-btn")) {
      handleOnboardingGoApi();
      return;
    }
    if (e.target.closest(".onboarding-mock-btn")) {
      handleOnboardingEnableMock();
      return;
    }
    const copySupportBtn = e.target.closest(".onboarding-copy-support-btn");
    if (copySupportBtn) {
      handleOnboardingCopySupportLink(copySupportBtn);
    }
  });
  document.querySelectorAll(".open-advanced-settings-btn").forEach((btn) => {
    btn.addEventListener("click", () => openSettingsModal("advanced"));
  });

  $("globalJobBanner")?.addEventListener("click", (e) => {
    if (e.target.closest("#cancelActiveJobBtn")) {
      cancelActiveJob();
    }
  });

  document.addEventListener("click", async (e) => {
    const anchor = e.target instanceof Element ? e.target.closest('a[href^="/api/"]') : null;
    if (!anchor) return;
    e.preventDefault();
    const href = anchor.getAttribute("href");
    if (!href) return;
    const fallbackName = anchor.getAttribute("download") || "readview-export";
    try {
      await downloadAuthedFile(href, fallbackName);
    } catch (err) {
      showAlert(err.message || "导出下载失败", "error");
    }
  });

  document.querySelectorAll(".settings-nav-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tab = btn.dataset.settingsTab || "api";
      switchSettingsTab(tab);
      if (tab === "advanced") loadAiUsage();
    });
  });

  $("openGuideModalBtn").addEventListener("click", () => openGuideModal("weread"));
  document.querySelectorAll("[data-open-guide]").forEach((btn) => {
    btn.addEventListener("click", () => openGuideModal(btn.dataset.openGuide || "weread"));
  });
  document.querySelectorAll(".guide-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchGuideTab(btn.dataset.guideTab));
  });
  document.querySelectorAll(".copy-code-btn").forEach((btn) => {
    btn.addEventListener("click", () => copyTextToClipboard(btn.dataset.copyText, btn));
  });
  document.querySelectorAll(".apply-provider-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const presetKey = btn.dataset.preset;
      if (!presetKey || !AI_PRESETS[presetKey]) return;
      $("mockModeToggle").checked = false;
      $("aiPreset").value = presetKey;
      applyPreset(presetKey);
      syncMockModeUi();
      resetConnectivity("ai");
      closeModal("guideModal");
      switchSettingsTab("api");
      $("aiApiKey").focus();
    });
  });

  // Home Bento navigation
  $("homeL1ReviewBtn").addEventListener("click", () => switchHomeLevel("review", true));
  $("homeL1StatsBtn").addEventListener("click", enterStatsView);
  $("homeL1MoreBtn").addEventListener("click", () => switchHomeLevel("more", true));

  $("enterDateReviewBtn").addEventListener("click", enterDateReview);
  $("enterBookReviewBtn").addEventListener("click", enterBookReview);
  $("refreshHomeSuggestBtn")?.addEventListener("click", () => fetchReviewRecommendations(false));
  $("homeSuggestList")?.addEventListener("click", (e) => {
    const cfgBtn = e.target.closest(".home-suggest-config-btn");
    if (cfgBtn) {
      state.pendingModeAfterApi = "suggest";
      openSettingsModal("api");
      return;
    }
    const startBtn = e.target.closest(".home-suggest-start-btn");
    if (startBtn) {
      e.stopPropagation();
      quickStartSuggestion(startBtn.dataset.suggestId, startQuizFromSource);
      return;
    }
    const card = e.target.closest(".home-suggest-card[data-suggest-id]");
    if (card) {
      openSuggestionDetail(card.dataset.suggestId);
    }
  });
  $("homeSuggestList")?.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    if (e.target.closest(".home-suggest-start-btn") || e.target.closest(".home-suggest-config-btn")) return;
    const card = e.target.closest(".home-suggest-card[data-suggest-id]");
    if (card) {
      e.preventDefault();
      openSuggestionDetail(card.dataset.suggestId);
    }
  });
  $("enterRecommendBtn").addEventListener("click", enterRecommendView);
  $("enterSearchBtn").addEventListener("click", enterSearchView);
  $("storeSearchForm")?.addEventListener("submit", (e) => {
    e.preventDefault();
    runStoreSearch(false);
  });
  $("storeSearchInput")?.addEventListener("input", () => {
    const val = $("storeSearchInput")?.value || "";
    $("storeSearchClearBtn")?.classList.toggle("is-empty", !val);
  });
  $("storeSearchClearBtn")?.addEventListener("click", () => {
    const input = $("storeSearchInput");
    if (!input) return;
    input.value = "";
    $("storeSearchClearBtn")?.classList.add("is-empty");
    input.focus();
  });
  document.querySelectorAll(".search-scope-tab").forEach((btn) => {
    btn.addEventListener("click", () => setSearchScope(btn.dataset.searchScope));
  });
  $("searchHistoryChips")?.addEventListener("click", (e) => {
    const chip = e.target.closest(".search-history-chip[data-history-keyword]");
    if (!chip) return;
    const kw = chip.dataset.historyKeyword || "";
    if ($("storeSearchInput")) {
      $("storeSearchInput").value = kw;
      $("storeSearchClearBtn")?.classList.toggle("is-empty", !kw);
    }
    runStoreSearch(false);
  });
  $("clearSearchHistoryBtn")?.addEventListener("click", clearSearchHistory);
  $("searchLoadMoreBtn")?.addEventListener("click", () => runStoreSearch(true));
  $("searchResultsWrap")?.addEventListener("click", (e) => {
    const detailBtn = e.target.closest(".search-detail-btn");
    if (detailBtn) {
      openBookDetailModal(detailBtn.dataset.bookId, detailBtn.dataset.bookTitle);
      return;
    }
    const simBtn = e.target.closest(".search-similar-btn");
    if (simBtn) {
      openSimilarFromSearch(simBtn.dataset.bookId, simBtn.dataset.bookTitle);
    }
  });
  $("bookDetailFooter")?.addEventListener("click", (e) => {
    const closeBtn = e.target.closest(".modal-close-btn[data-close-modal]");
    if (closeBtn) {
      closeModal(closeBtn.dataset.closeModal);
      return;
    }
    const simBtn = e.target.closest(".book-detail-similar-btn");
    if (simBtn) {
      openSimilarFromSearch(simBtn.dataset.bookId, simBtn.dataset.bookTitle);
    }
  });
  $("refreshRecommendBtn")?.addEventListener("click", () => {
    if (state.recommend.mode === "similar" && state.recommend.sourceBookId) {
      fetchSimilarRecommendations(state.recommend.sourceBookId, state.recommend.sourceBookTitle, false);
    } else {
      fetchRecommendations(false);
    }
  });
  $("recommendBackToPersonalBtn")?.addEventListener("click", () => fetchRecommendations(false));
  $("recommendLoadMoreBtn")?.addEventListener("click", () => {
    if (state.recommend.mode === "similar" && state.recommend.sourceBookId) {
      fetchSimilarRecommendations(state.recommend.sourceBookId, state.recommend.sourceBookTitle, true);
    } else {
      fetchRecommendations(true);
    }
  });
  $("recommendBooksGrid")?.addEventListener("click", (e) => {
    const btn = e.target.closest(".recommend-similar-btn");
    if (!btn) return;
    fetchSimilarRecommendations(btn.dataset.bookId, btn.dataset.bookTitle, false);
  });
  $("enterSettingsFromMoreBtn").addEventListener("click", () => openSettingsModal("general"));
  $("enterAboutBtn").addEventListener("click", () => openSettingsModal("about"));

  // Modals close & visibility toggles
  document.querySelectorAll(".modal-close-btn").forEach((btn) => {
    btn.addEventListener("click", () => closeModal(btn.dataset.closeModal));
  });
  document.querySelectorAll(".modal-backdrop").forEach((backdrop) => {
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) {
        closeModal(backdrop.id);
      }
    });
  });

  document.querySelectorAll(".toggle-visibility").forEach((btn) => {
    btn.addEventListener("click", () => {
      const input = $(btn.dataset.target);
      if (!input) return;
      const isPassword = input.type === "password";
      input.type = isPassword ? "text" : "password";
      btn.textContent = isPassword ? "隐藏" : "显示";
    });
  });

  document.querySelectorAll(".input-clear-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.dataset.clearTarget;
      const input = $(targetId);
      if (!input) return;
      input.value = "";
      syncClearButtonForInput(targetId);
      if (targetId === "wereadApiKey") {
        resetConnectivity("weread");
      } else {
        resetConnectivity("ai");
        updateAiEndpointPreview();
      }
      updateApiStatusPill();
      input.focus();
    });
  });

  // API Modal controls
  $("getAiKeyLink").addEventListener("click", (e) => {
    if ($("getAiKeyLink").dataset.customGuide === "1") {
      e.preventDefault();
      openGuideModal("ai");
    }
  });
  $("aiPreset").addEventListener("change", (e) => {
    applyPreset(e.target.value);
    resetConnectivity("ai");
  });
  $("toggleAiEndpointBtn")?.addEventListener("click", () => {
    const isHidden = $("aiEndpointFields")?.classList.contains("hidden");
    setAiEndpointExpanded(Boolean(isHidden));
  });
  $("mockModeToggle").addEventListener("change", syncMockModeUi);
  $("useEnvWeReadKey").addEventListener("change", () => {
    syncEnvWeReadUi();
    resetConnectivity("weread");
    updateApiStatusPill();
  });
  $("wereadApiKey").addEventListener("input", () => {
    syncClearButtonForInput("wereadApiKey");
    resetConnectivity("weread");
    updateApiStatusPill();
  });
  ["aiBaseUrl", "aiModel", "aiApiKey"].forEach((id) => {
    $(id).addEventListener("input", () => {
      syncClearButtonForInput(id);
      if (id !== "aiApiKey") updateAiEndpointPreview();
      resetConnectivity("ai");
      updateApiStatusPill();
    });
  });

  $("checkWeReadBtn").addEventListener("click", checkWeReadConnectivity);
  $("updateWeReadSkillsBtn")?.addEventListener("click", updateWeReadSkills);
  $("checkAiBtn").addEventListener("click", checkAiConnectivity);
  $("clearKeychainBtn")?.addEventListener("click", clearKeychainSecrets);
  $("saveApiBtn").addEventListener("click", handleSaveApiClick);
  $("confirmSaveDirectBtn").addEventListener("click", finalizeSaveApi);
  $("confirmRunCheckBtn").addEventListener("click", handleConfirmRunCheck);

  // Settings Modal controls
  $("themeModeSelect")?.addEventListener("change", (e) => {
    applyTheme(e.target.value);
    savePreferences();
  });
  $("saveAiBudgetBtn")?.addEventListener("click", saveAiBudget);
  $("settingsSyncIncBtn").addEventListener("click", () => startSyncJob(false));
  $("settingsSyncFullBtn").addEventListener("click", () => startSyncJob(true));
  $("settingsClearReadingCacheBtn").addEventListener("click", clearReadingCache);
  $("dbHealthCheckBtn").addEventListener("click", runDbHealthCheck);
  $("importQuestionsBtn")?.addEventListener("click", () => $("importQuestionsInput")?.click());
  $("importQuestionsInput")?.addEventListener("change", (e) => {
    const f = e.target.files?.[0];
    if (f) handleImportQuestionsFile(f);
    e.target.value = "";
  });
  $("restoreDbBtn")?.addEventListener("click", () => $("restoreDbInput")?.click());
  $("restoreDbInput")?.addEventListener("change", (e) => {
    const f = e.target.files?.[0];
    if (f) handleDbRestoreFile(f);
    e.target.value = "";
  });
  $("refreshLogsBtn")?.addEventListener("click", loadRecentLogsPreview);
  $("checkUpdateBtn")?.addEventListener("click", checkAppUpdate);
  $("saveSettingsBtn").addEventListener("click", handleSaveSettingsModal);
  $("settingsAddSchemeBtn").addEventListener("click", () => openSchemeEditorModal(null));
  $("settingsSchemesList").addEventListener("click", (e) => {
    const setDefBtn = e.target.closest(".settings-set-default-scheme-btn");
    if (setDefBtn) {
      setDefaultSchemeById(setDefBtn.dataset.schemeId);
      return;
    }
    const editBtn = e.target.closest(".settings-edit-scheme-btn");
    if (editBtn) {
      const target = getSchemeById(editBtn.dataset.schemeId);
      if (target) openSchemeEditorModal(target);
      return;
    }
    const delBtn = e.target.closest(".settings-del-scheme-btn");
    if (delBtn && !delBtn.disabled) {
      deleteSchemeById(delBtn.dataset.schemeId);
    }
  });
  $("clearLocalPrefsBtn").addEventListener("click", () => {
    localStorage.removeItem(STORAGE_KEY);
    localStorage.removeItem(LEGACY_SCHEMES_STORAGE_KEY);
    if ($("wereadApiKey")) $("wereadApiKey").value = "";
    if ($("aiApiKey")) $("aiApiKey").value = "";
    syncAllClearButtons();
    syncDefaultControlsToViews();
    resetConnectivity("weread");
    resetConnectivity("ai");
    updateApiStatusPill();
    showAlert("已清除本机浏览器缓存的界面偏好设置。", "info");
    closeModal("settingsModal");
  });

  // Scheme Naming & Editor modals
  $("confirmSaveSchemeBtn").addEventListener("click", handleConfirmSaveScheme);
  $("schemeNameInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      handleConfirmSaveScheme();
    }
  });
  $("schemeNoteInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      handleConfirmSaveScheme();
    }
  });

  $("editorTotalCountInput").addEventListener("change", (e) => {
    const safeTotal = Math.max(1, Math.min(20, Math.round(Number(e.target.value) || 1)));
    const ctx = state.schemeEditorContext;
    const curSum = ctx.counts.choice + ctx.counts.true_false + ctx.counts.fill_blank + ctx.counts.qa;
    ctx.counts = allocateCountsByRatio(safeTotal, curSum > 0 ? ctx.counts : { choice: 5 });
    syncSchemeEditorUi();
  });
  $("editorSchemeDifficulty").addEventListener("change", (e) => {
    state.schemeEditorContext.difficulty = e.target.value || "medium";
  });
  document.querySelectorAll(".editor-slider").forEach((slider) => {
    slider.addEventListener("input", (e) => {
      const cat = e.target.dataset.cat;
      state.schemeEditorContext.counts[cat] = Math.max(0, Math.min(20, Number(e.target.value || 0)));
      syncSchemeEditorUi();
    });
  });
  document.querySelectorAll(".editor-source-checkbox").forEach((cb) => {
    cb.addEventListener("change", (e) => {
      if (e.target.checked) state.schemeEditorContext.sources.add(e.target.value);
      else state.schemeEditorContext.sources.delete(e.target.value);
    });
  });
  $("confirmEditorSchemeBtn").addEventListener("click", handleConfirmEditorScheme);
  $("editorSchemeNameInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      handleConfirmEditorScheme();
    }
  });

  // Builder controls
  document.querySelectorAll(".builder-toggle-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const mode = btn.dataset.mode;
      if (!state.builders[mode]) return;
      state.builders[mode].expanded = !state.builders[mode].expanded;
      syncBuilderUi(mode);
    });
  });

  document.querySelectorAll(".builder-schemes-grid").forEach((grid) => {
    grid.addEventListener("click", (e) => {
      const delBtn = e.target.closest(".scheme-delete-btn");
      if (delBtn) {
        e.stopPropagation();
        deleteSchemeById(delBtn.dataset.deleteScheme);
        return;
      }
      const card = e.target.closest(".scheme-card");
      if (!card) return;
      const mode = grid.dataset.builderMode;
      const scheme = getSchemeById(card.dataset.schemeId);
      if (scheme) applySchemeToBuilder(mode, scheme);
    });
    grid.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      if (e.target.closest(".scheme-delete-btn")) return;
      const card = e.target.closest(".scheme-card");
      if (!card) return;
      e.preventDefault();
      const mode = grid.dataset.builderMode;
      const scheme = getSchemeById(card.dataset.schemeId);
      if (scheme) applySchemeToBuilder(mode, scheme);
    });
  });

  document.querySelectorAll(".builder-total-input").forEach((inputEl) => {
    inputEl.addEventListener("change", (e) => {
      setBuilderTotalCount(e.target.dataset.mode, e.target.value);
    });
  });

  document.querySelectorAll(".builder-diff-select").forEach((sel) => {
    sel.addEventListener("change", (e) => {
      const mode = e.target.dataset.mode;
      const b = state.builders[mode];
      if (!b) return;
      b.difficulty = e.target.value || "medium";
      b.isDirty = true;
      b.schemeId = "";
      syncBuilderUi(mode);
    });
  });

  document.querySelectorAll(".builder-slider").forEach((slider) => {
    slider.addEventListener("input", (e) => {
      const mode = e.target.dataset.mode;
      const cat = e.target.dataset.cat;
      const b = state.builders[mode];
      if (!b) return;
      b.isDirty = true;
      b.schemeId = "";
      b.counts[cat] = Math.max(0, Math.min(20, Number(e.target.value || 0)));
      b.totalCount = b.counts.choice + b.counts.true_false + b.counts.fill_blank + b.counts.qa;
      syncBuilderUi(mode);
    });
  });

  document.querySelectorAll(".source-checkbox").forEach((cb) => {
    cb.addEventListener("change", (e) => {
      const mode = e.target.dataset.mode;
      const src = e.target.value;
      const b = state.builders[mode];
      if (!b) return;
      if (e.target.checked) b.sources.add(src);
      else b.sources.delete(src);
      b.isDirty = true;
      b.schemeId = "";
      syncBuilderUi(mode);
    });
  });

  document.querySelectorAll(".builder-apply-once-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const mode = btn.dataset.mode;
      const b = state.builders[mode];
      if (!b) return;
      b.expanded = false;
      syncBuilderUi(mode);
    });
  });
  document.querySelectorAll(".builder-save-scheme-btn").forEach((btn) => {
    btn.addEventListener("click", () => openSchemeNameModal(btn.dataset.mode, false));
  });
  document.querySelectorAll(".builder-save-default-btn").forEach((btn) => {
    btn.addEventListener("click", () => openSchemeNameModal(btn.dataset.mode, true));
  });

  // Suggested review workspace controls
  $("refreshSuggestBtn").addEventListener("click", () => fetchReviewRecommendations(false));
  $("suggestNotesContainer").addEventListener("change", (e) => {
    if (e.target.classList.contains("suggest-note-checkbox")) {
      const id = e.target.dataset.noteId;
      if (e.target.checked) state.suggestSelectedIds.add(id);
      else state.suggestSelectedIds.delete(id);
      renderSuggestNotes();
    }
  });
  $("suggestSelectAllBtn").addEventListener("click", () => {
    state.suggestNoteById.forEach((_, id) => state.suggestSelectedIds.add(id));
    renderSuggestNotes();
  });
  $("suggestClearBtn").addEventListener("click", () => {
    state.suggestSelectedIds.clear();
    renderSuggestNotes();
  });
  $("suggestRandomBtn").addEventListener("click", () => {
    const ids = Array.from(state.suggestNoteById.keys());
    for (let i = ids.length - 1; i > 0; i -= 1) {
      const j = Math.floor(Math.random() * (i + 1));
      [ids[i], ids[j]] = [ids[j], ids[i]];
    }
    state.suggestSelectedIds = new Set(ids.slice(0, 10));
    renderSuggestNotes();
  });
  $("suggestGenerateQuizBtn").addEventListener("click", () => startQuizFromSource("suggest"));

  // Stats dashboard controls
  document.querySelectorAll(".stats-tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchStatsTab(btn.dataset.statsTab || "reading"));
  });
  document.querySelectorAll(".stats-period-btn").forEach((btn) => {
    btn.addEventListener("click", () => fetchStatsOverview(btn.dataset.statsMode || "monthly"));
  });
  $("refreshStatsBtn").addEventListener("click", () => fetchStatsOverview(state.statsMode));
  $("statsConfigApiBtn").addEventListener("click", () => {
    state.pendingModeAfterApi = "stats";
    openSettingsModal("api");
  });
  $("statsCalPrevBtn").addEventListener("click", async () => {
    let y = state.statsCalYear;
    let m = state.statsCalMonth - 1;
    if (m < 1) { m = 12; y -= 1; }
    await fetchStatsCalendar(y, m);
  });
  $("statsCalNextBtn").addEventListener("click", async () => {
    let y = state.statsCalYear;
    let m = state.statsCalMonth + 1;
    if (m > 12) { m = 1; y += 1; }
    await fetchStatsCalendar(y, m);
  });
  $("statsCalTodayBtn").addEventListener("click", async () => {
    const now = new Date();
    await fetchStatsCalendar(now.getFullYear(), now.getMonth() + 1);
  });
  $("statsCalDaysGrid").addEventListener("click", (e) => {
    const cell = e.target.closest(".cal-day-cell");
    if (!cell) return;
    const d = cell.dataset.statsCalDate;
    if (!d) return;
    state.statsCalSelectedDate = d;
    renderStatsCalendar();
  });
  $("statsCalReviewDayBtn").addEventListener("click", () =>
    jumpToDateFromStats(state.statsCalSelectedDate)
  );

  // Date review controls
  document.querySelectorAll(".range-chip").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const rangeKey = btn.dataset.range || "7";
      state.calendarSelectedDate = null;
      renderReadingCalendar();
      applyDateRangeSelection(rangeKey);
      if (rangeKey !== "custom") {
        await fetchDateNotes(rangeKey === "all");
      }
    });
  });
  $("queryDateNotesBtn").addEventListener("click", async () => {
    state.calendarSelectedDate = null;
    renderReadingCalendar();
    await fetchDateNotes(false);
  });
  $("dateStartInput").addEventListener("change", renderReadingCalendar);
  $("dateEndInput").addEventListener("change", renderReadingCalendar);
  $("dateBooksList").addEventListener("click", (e) => {
    const item = e.target.closest(".date-book-item");
    if (!item) return;
    const bid = item.dataset.dateBookId;
    state.dateSelectedBookFilter = state.dateSelectedBookFilter === bid ? null : bid;
    renderDateBooks();
    renderDateNotes();
  });
  $("clearDateBookFilterBtn").addEventListener("click", () => {
    state.dateSelectedBookFilter = null;
    renderDateBooks();
    renderDateNotes();
  });
  $("calPrevMonthBtn").addEventListener("click", async () => {
    let y = state.calendarYear;
    let m = state.calendarMonth - 1;
    if (m < 1) { m = 12; y -= 1; }
    await fetchReadingCalendar(y, m);
  });
  $("calNextMonthBtn").addEventListener("click", async () => {
    let y = state.calendarYear;
    let m = state.calendarMonth + 1;
    if (m > 12) { m = 1; y += 1; }
    await fetchReadingCalendar(y, m);
  });
  $("calTodayBtn").addEventListener("click", async () => {
    const now = new Date();
    await fetchReadingCalendar(now.getFullYear(), now.getMonth() + 1);
  });
  $("calDaysGrid").addEventListener("click", async (e) => {
    const cell = e.target.closest(".cal-day-cell");
    if (!cell) return;
    const dateStr = cell.dataset.calDate;
    if (!dateStr) return;
    state.calendarSelectedDate = dateStr;
    applyDateRangeSelection("custom");
    $("dateStartInput").value = dateStr;
    $("dateEndInput").value = dateStr;
    renderReadingCalendar();
    await fetchDateNotes(false);
  });
  $("dateNotesContainer").addEventListener("click", async (e) => {
    const expandBtn = e.target.closest(".quick-expand-btn");
    if (expandBtn) {
      const rangeKey = expandBtn.dataset.range || "30";
      applyDateRangeSelection(rangeKey);
      await fetchDateNotes(rangeKey === "all");
    }
  });
  $("dateNotesContainer").addEventListener("change", (e) => {
    const target = e.target;
    if (target.classList.contains("date-note-checkbox")) {
      const id = target.dataset.noteId;
      if (target.checked) state.dateSelectedIds.add(id);
      else state.dateSelectedIds.delete(id);
      renderDateNotes();
    } else if (target.classList.contains("date-group-checkbox")) {
      const dayStr = target.dataset.dateGroup;
      const day = getVisibleDateDays().find((d) => d.date === dayStr);
      if (day) {
        (day.notes || []).forEach((n) => {
          if (target.checked) state.dateSelectedIds.add(n.id);
          else state.dateSelectedIds.delete(n.id);
        });
        renderDateNotes();
      }
    }
  });
  $("dateSelectAllBtn").addEventListener("click", () => {
    getVisibleDateDays().forEach((day) => {
      (day.notes || []).forEach((n) => state.dateSelectedIds.add(n.id));
    });
    renderDateNotes();
  });
  $("dateClearBtn").addEventListener("click", () => {
    state.dateSelectedIds.clear();
    renderDateNotes();
  });
  $("dateRandomBtn").addEventListener("click", () => {
    const ids = [];
    getVisibleDateDays().forEach((day) => {
      (day.notes || []).forEach((n) => ids.push(n.id));
    });
    for (let i = ids.length - 1; i > 0; i -= 1) {
      const j = Math.floor(Math.random() * (i + 1));
      [ids[i], ids[j]] = [ids[j], ids[i]];
    }
    state.dateSelectedIds = new Set(ids.slice(0, 10));
    renderDateNotes();
  });
  $("dateGenerateQuizBtn").addEventListener("click", () => startQuizFromSource("date"));

  // Book review controls
  $("refreshBooksBtn").addEventListener("click", () => fetchNotebooks(true));
  $("bookSearchInput").addEventListener("input", filterBooks);
  $("booksList").addEventListener("click", (e) => {
    const item = e.target.closest(".book-item");
    if (item && item.dataset.bookId) {
      selectBook(item.dataset.bookId);
    }
  });
  $("chaptersContainer").addEventListener("change", (e) => {
    const target = e.target;
    if (target.classList.contains("note-checkbox")) {
      const id = target.dataset.noteId;
      if (target.checked) state.bookSelectedIds.add(id);
      else state.bookSelectedIds.delete(id);
      renderBookNotes();
    } else if (target.classList.contains("chapter-checkbox")) {
      const chKey = target.dataset.chapterKey;
      const ch = (state.bookData?.chapters || []).find((c) => c.chapterKey === chKey);
      if (ch) {
        (ch.notes || []).forEach((n) => {
          if (target.checked) state.bookSelectedIds.add(n.id);
          else state.bookSelectedIds.delete(n.id);
        });
        renderBookNotes();
      }
    }
  });
  $("selectAllNotesBtn").addEventListener("click", () => {
    state.bookNoteById.forEach((_, id) => state.bookSelectedIds.add(id));
    renderBookNotes();
  });
  $("clearNotesBtn").addEventListener("click", () => {
    state.bookSelectedIds.clear();
    renderBookNotes();
  });
  $("randomNotesBtn").addEventListener("click", () => {
    const ids = Array.from(state.bookNoteById.keys());
    for (let i = ids.length - 1; i > 0; i -= 1) {
      const j = Math.floor(Math.random() * (i + 1));
      [ids[i], ids[j]] = [ids[j], ids[i]];
    }
    state.bookSelectedIds = new Set(ids.slice(0, 10));
    renderBookNotes();
  });
  $("bookChapterPickerBtn").addEventListener("click", () => {
    state.bookChapterPickerOpen = !state.bookChapterPickerOpen;
    renderBookChapterPicker(state.bookData?.chapters || []);
  });
  $("bookChapterPickerChips").addEventListener("click", (e) => {
    const chip = e.target.closest(".picker-chip[data-pick-chapter]");
    if (!chip) return;
    const chKey = chip.dataset.pickChapter;
    const ch = (state.bookData?.chapters || []).find((c) => c.chapterKey === chKey);
    if (!ch || !(ch.notes || []).length) return;
    const allChecked = ch.notes.every((n) => state.bookSelectedIds.has(n.id));
    ch.notes.forEach((n) => {
      if (allChecked) state.bookSelectedIds.delete(n.id);
      else state.bookSelectedIds.add(n.id);
    });
    renderBookNotes();
  });
  $("generateQuizBtn").addEventListener("click", () => startQuizFromSource("book"));

  // Quiz & summary controls
  $("regenerateQuizBtn").addEventListener("click", () => startQuizFromSource(state.quizSource));
  $("completionAgainBtn").addEventListener("click", () => startQuizFromSource(state.quizSource));
  $("viewSummaryBtn")?.addEventListener("click", openQuizSummary);
  $("completionViewSummaryBtn")?.addEventListener("click", openQuizSummary);
  $("summaryReviewDetailBtn")?.addEventListener("click", () => setView("quiz"));
  $("summaryAgainBtn")?.addEventListener("click", () => startQuizFromSource(state.quizSource));
  $("summaryInsightsBody")?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-jump-question-id]");
    if (btn) {
      jumpToQuizQuestion(Number(btn.dataset.jumpQuestionId));
    }
  });

  $("questionsContainer").addEventListener("click", (e) => {
    const optBtn = e.target.closest(".option-btn");
    if (optBtn) {
      handleOptionClick(Number(optBtn.dataset.questionId), optBtn.dataset.choice);
      return;
    }
    const submitMultiBtn = e.target.closest(".submit-multi-btn");
    if (submitMultiBtn) {
      const qid = Number(submitMultiBtn.dataset.questionId);
      const qs = state.questionStates.get(qid);
      const letters = Array.from(qs?.pendingLetters || []).sort().join("");
      submitQuestionAnswer(qid, letters, submitMultiBtn);
      return;
    }
    const submitFillBtn = e.target.closest(".submit-fill-btn");
    if (submitFillBtn) {
      const qid = Number(submitFillBtn.dataset.questionId);
      const inputEl = document.querySelector(`.fill-input[data-question-id="${qid}"]`);
      submitQuestionAnswer(qid, inputEl ? inputEl.value : "", submitFillBtn);
      return;
    }
    const submitQaBtn = e.target.closest(".submit-qa-btn");
    if (submitQaBtn) {
      const qid = Number(submitQaBtn.dataset.questionId);
      const taEl = document.querySelector(`.open-textarea[data-question-id="${qid}"]`);
      submitQuestionAnswer(qid, taEl ? taEl.value : "", submitQaBtn);
      return;
    }
    const favBtn = e.target.closest(".fav-btn");
    if (favBtn) {
      handleFavoriteClick(Number(favBtn.dataset.questionId));
      return;
    }
    const clarifyBtn = e.target.closest(".clarify-btn");
    if (clarifyBtn) {
      handleClarifyClick(Number(clarifyBtn.dataset.questionId));
      return;
    }
    const appealBtn = e.target.closest(".appeal-btn");
    if (appealBtn) {
      handleAppealClick(Number(appealBtn.dataset.questionId));
      return;
    }
    const acceptBtn = e.target.closest(".appeal-accept-btn");
    if (acceptBtn) {
      handleResolveAppeal(Number(acceptBtn.dataset.questionId), true);
      return;
    }
    const rejectBtn = e.target.closest(".appeal-reject-btn");
    if (rejectBtn) {
      handleResolveAppeal(Number(rejectBtn.dataset.questionId), false);
      return;
    }
    const toggleQuoteBtn = e.target.closest(".source-quote-toggle-btn");
    if (toggleQuoteBtn) {
      handleToggleSourceQuote(Number(toggleQuoteBtn.dataset.questionId));
    }
  });

  $("questionsContainer").addEventListener("input", (e) => {
    if (e.target.classList.contains("open-textarea") || e.target.classList.contains("fill-input")) {
      const qid = Number(e.target.dataset.questionId);
      const qs = state.questionStates.get(qid);
      if (qs) qs.userAnswer = e.target.value;
    }
  });
}

function setupHoverTooltips() {
  const tip = $("hoverTooltip");
  if (!tip) return;
  let activeTrigger = null;

  function hideTooltip() {
    activeTrigger = null;
    tip.classList.remove("is-visible");
    tip.classList.add("hidden");
    tip.setAttribute("aria-hidden", "true");
  }

  function showTooltipFor(trigger) {
    const fullText = (trigger.dataset.tooltipFull || "").trim();
    if (!fullText) {
      hideTooltip();
      return;
    }
    if (trigger.dataset.tooltipOnlyTruncated === "true") {
      const targetSel = trigger.dataset.tooltipTarget;
      const measureEl = targetSel ? trigger.querySelector(targetSel) : trigger;
      if (!measureEl || measureEl.scrollWidth <= measureEl.clientWidth + 1) {
        hideTooltip();
        return;
      }
    }
    activeTrigger = trigger;
    const subText = (trigger.dataset.tooltipSub || "").trim();
    tip.innerHTML = subText
      ? `<span>${escapeHtml(fullText)}</span><span class="app-hover-tooltip-sub">${escapeHtml(subText)}</span>`
      : `<span>${escapeHtml(fullText)}</span>`;
    tip.classList.remove("hidden", "is-visible");
    tip.setAttribute("aria-hidden", "false");
    tip.style.left = "0px";
    tip.style.top = "0px";

    const rect = trigger.getBoundingClientRect();
    const tipRect = tip.getBoundingClientRect();
    const margin = 12;
    let left = rect.left + rect.width / 2 - tipRect.width / 2;
    left = Math.max(margin, Math.min(left, window.innerWidth - tipRect.width - margin));
    let top = rect.top - tipRect.height - 8;
    if (top < margin) {
      top = Math.min(window.innerHeight - tipRect.height - margin, rect.bottom + 8);
    }
    tip.style.left = `${Math.round(left)}px`;
    tip.style.top = `${Math.round(top)}px`;
    tip.classList.add("is-visible");
  }

  document.addEventListener("mouseover", (e) => {
    const el = e.target instanceof Element ? e.target : null;
    const trigger = el ? el.closest("[data-tooltip-full]") : null;
    if (!trigger) {
      if (activeTrigger) hideTooltip();
      return;
    }
    if (trigger === activeTrigger && !tip.classList.contains("hidden")) return;
    showTooltipFor(trigger);
  });

  document.addEventListener("mouseout", (e) => {
    if (!activeTrigger) return;
    const rel = e.relatedTarget instanceof Element ? e.relatedTarget : null;
    if (rel && activeTrigger.contains(rel)) return;
    const nextTrigger = rel ? rel.closest("[data-tooltip-full]") : null;
    if (!nextTrigger) hideTooltip();
  });

  document.addEventListener("focusin", (e) => {
    const el = e.target instanceof Element ? e.target : null;
    const trigger = el ? el.closest("[data-tooltip-full]") : null;
    if (trigger) showTooltipFor(trigger);
  });

  document.addEventListener("focusout", (e) => {
    if (!activeTrigger) return;
    const rel = e.relatedTarget instanceof Element ? e.relatedTarget : null;
    if (!rel || !activeTrigger.contains(rel)) hideTooltip();
  });

  document.addEventListener("pointerdown", hideTooltip);
  window.addEventListener("scroll", hideTooltip, true);
  window.addEventListener("resize", hideTooltip);
}

async function init() {
  wireHooks();
  loadPreferences();
  initThemeWatcher();
  setupGlobalShortcuts();
  bindEvents();
  setupHoverTooltips();
  await migrateLegacyPlaintextKeys();
  await Promise.all([loadEnvStatus(), loadSchemesFromServer(), loadReadingSyncStatus(), loadAiUsage()]);
  setView("home");
  if (shouldShowOnboarding()) {
    openOnboardingModal(0);
  }
}

init();
