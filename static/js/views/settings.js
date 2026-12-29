/** Settings modal, Keychain credential management, DB diagnostics/restore, AI usage/budget, export/import & updates. */

import { applyTheme } from "../a11y_theme.js";
import { apiGet, apiPost, getAiPayload, getAuthHeaders, getAuthPayload, hasWeReadAuthConfigured, updateApiStatusPill } from "../api.js";
import {
  applySchemeToBuilder,
  formatSchemeSummary,
  getDefaultQuizScheme,
  getSchemeById,
  refreshPoolStats,
  suggestSchemeName,
  syncBuilderUi,
} from "../builder.js";
import { applySchemesSnapshot, syncDefaultControlsToViews } from "../schemes.js";
import {
  AI_PRESETS,
  DIFFICULTY_LABELS,
  FALLBACK_INITIAL_SCHEME,
  LEGACY_SCHEMES_STORAGE_KEY,
  STORAGE_KEY,
  normalizeCounts,
  normalizeSourcesList,
  state,
} from "../state.js";
import { $, closeModal, escapeHtml, formatSyncTimeLocal, openModal, showAlert } from "../utils.js";
import { openSettingsModal, switchHomeLevel, switchSettingsTab } from "./home.js";
import { enterBookReview, fetchNotebooks, selectBook } from "./review_book.js";
import { enterDateReview, fetchDateNotes, fetchReadingCalendar } from "./review_date.js";
import { ensureHomeSuggestionsLoaded, fetchReviewRecommendations } from "./review_suggest.js";
import { enterStatsView, fetchStatsOverview } from "./stats.js";
import { iconSvg } from "../icons.js";

export function updateAiEndpointPreview() {
  const el = $("aiEndpointPreview");
  if (!el) return;
  const model = $("aiModel")?.value.trim() || "";
  const rawUrl = $("aiBaseUrl")?.value.trim() || "";
  let hostPart = rawUrl;
  try {
    hostPart = new URL(rawUrl).host || rawUrl;
  } catch {
    hostPart = rawUrl;
  }
  el.textContent = [model || "未设模型", hostPart].filter(Boolean).join(" · ");
}

export function setAiEndpointExpanded(expanded) {
  const box = $("aiEndpointFields");
  const btn = $("toggleAiEndpointBtn");
  const open = Boolean(expanded);
  box?.classList.toggle("hidden", !open);
  if (btn) {
    btn.innerHTML = `${open ? "收起 Base URL / 模型" : "自定义 Base URL / 模型"} ${iconSvg("ic-action-chevron", { className: open ? "rv-chevron is-up" : "rv-chevron" })}`;
    btn.setAttribute("aria-expanded", open ? "true" : "false");
  }
}

export function syncEnvWeReadUi() {
  const hasEnv = Boolean(state.envStatus.hasEnvWeReadKey);
  const useEnv = Boolean($("useEnvWeReadKey")?.checked);
  $("wereadApiKeyRow")?.classList.toggle("hidden", hasEnv && useEnv);
}

export function applyPreset(presetKey) {
  const preset = AI_PRESETS[presetKey];
  if (!preset) return;
  if (presetKey !== "custom") {
    $("aiBaseUrl").value = preset.baseUrl;
    $("aiModel").value = preset.model;
  } else {
    setAiEndpointExpanded(true);
  }
  updateAiEndpointPreview();
  syncAiGetKeyLink();
  syncAllClearButtons();
}

export function syncAiGetKeyLink() {
  const presetKey = $("aiPreset")?.value || "deepseek";
  const preset = AI_PRESETS[presetKey];
  const linkEl = $("getAiKeyLink");
  if (!linkEl) return;
  if (preset && preset.keyUrl) {
    linkEl.href = preset.keyUrl;
    linkEl.dataset.customGuide = "0";
  } else {
    linkEl.href = "#guideModal";
    linkEl.dataset.customGuide = "1";
  }
}

export function syncClearButtonForInput(inputId) {
  const input = $(inputId);
  const btn = document.querySelector(`.input-clear-btn[data-clear-target="${inputId}"]`);
  if (!input || !btn) return;
  btn.classList.toggle("is-empty", !input.value);
}

export function syncAllClearButtons() {
  ["wereadApiKey", "aiBaseUrl", "aiModel", "aiApiKey"].forEach(syncClearButtonForInput);
}

export function renderConnectivityStatus(kind) {
  const entry = state.connectivity[kind];
  const el = $(kind === "weread" ? "wereadCheckStatus" : "aiCheckStatus");
  if (!el || !entry) return;
  el.className = `conn-status is-${entry.status}`;
  el.textContent = entry.detail;
  el.title = entry.tooltip || "";
}

export function setConnectivityStatus(kind, status, detail, tooltip = "") {
  state.connectivity[kind] = { status, detail, tooltip };
  renderConnectivityStatus(kind);
}

export function resetConnectivity(kind) {
  setConnectivityStatus(kind, "idle", "未检查");
}

export function syncMockModeUi() {
  const isMock = Boolean($("mockModeToggle")?.checked);
  $("aiConfigFields")?.classList.toggle("hidden", isMock);
  if (isMock) {
    setConnectivityStatus("ai", "idle", "演示模式（未检查）");
  } else {
    resetConnectivity("ai");
  }
  updateApiStatusPill();
}

export function renderSecretsStatus() {
  const s = state.secretsStatus || {};
  const backendLabel =
    s.backend === "macos_keychain"
      ? "macOS 系统钥匙串"
      : s.backend === "windows_dpapi"
      ? "Windows 系统加密凭据 (DPAPI)"
      : s.isSystemKeychain
      ? "系统安全凭证库"
      : "安全内存凭证库";
  if ($("wereadKeychainBadge")) {
    $("wereadKeychainBadge").textContent = s.wereadConfigured
      ? `已安全存储于${backendLabel} (${s.wereadHint})`
      : "未存入钥匙串";
    $("wereadKeychainBadge").className = `badge ${s.wereadConfigured ? "badge-green" : "badge-neutral"}`;
  }
  if ($("aiKeychainBadge")) {
    $("aiKeychainBadge").textContent = s.aiConfigured
      ? `已安全存储于${backendLabel} (${s.aiHint})`
      : "未存入钥匙串";
    $("aiKeychainBadge").className = `badge ${s.aiConfigured ? "badge-green" : "badge-neutral"}`;
  }
}

export function savePreferences() {
  if (!$("rememberConfig")?.checked) {
    localStorage.removeItem(STORAGE_KEY);
    updateApiStatusPill();
    return;
  }
  // Security: never persist plaintext API keys in localStorage; keys are saved to system Keychain.
  const payload = {
    preset: $("aiPreset")?.value || "deepseek",
    baseUrl: $("aiBaseUrl")?.value.trim() || "",
    model: $("aiModel")?.value.trim() || "",
    mockMode: Boolean($("mockModeToggle")?.checked),
    useEnvWeReadKey: Boolean($("useEnvWeReadKey")?.checked),
    prefs: {
      defaultSchemeId: state.prefs.defaultSchemeId,
      defaultDateDays: state.prefs.defaultDateDays,
      enableMultipleChoice: Boolean(state.prefs.enableMultipleChoice),
      enableIndefiniteChoice: Boolean(state.prefs.enableIndefiniteChoice),
      theme: state.prefs.theme || "system",
    },
  };
  localStorage.setItem(STORAGE_KEY, JSON.stringify(payload));
  updateApiStatusPill();
}

export async function migrateLegacyPlaintextKeys() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return;
    const saved = JSON.parse(raw);
    const oldWr = String(saved?.wereadApiKey || "").trim();
    const oldAi = String(saved?.aiApiKey || "").trim();
    if (oldWr || oldAi) {
      const payload = {};
      if (oldWr) payload.wereadApiKey = oldWr;
      if (oldAi) payload.aiApiKey = oldAi;
      const status = await apiPost("/api/secrets/save", payload);
      state.secretsStatus = status;
      renderSecretsStatus();
      delete saved.wereadApiKey;
      delete saved.aiApiKey;
      delete saved.rememberKeys;
      localStorage.setItem(STORAGE_KEY, JSON.stringify(saved));
      updateApiStatusPill();
    }
  } catch {
    // Ignore malformed legacy storage or offline error.
  }
}

export function loadPreferences() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) {
      applyPreset("deepseek");
      const defScheme = getDefaultQuizScheme();
      ["date", "book", "suggest"].forEach((m) => applySchemeToBuilder(m, defScheme, { collapse: true }));
      syncDefaultControlsToViews();
      return;
    }
    const saved = JSON.parse(raw);
    if (saved.preset && AI_PRESETS[saved.preset]) {
      $("aiPreset").value = saved.preset;
    }
    $("aiBaseUrl").value = saved.baseUrl || AI_PRESETS[$("aiPreset").value].baseUrl;
    $("aiModel").value = saved.model || AI_PRESETS[$("aiPreset").value].model;
    $("mockModeToggle").checked = Boolean(saved.mockMode);
    if (typeof saved.useEnvWeReadKey === "boolean") {
      $("useEnvWeReadKey").checked = saved.useEnvWeReadKey;
    }
    if (saved.prefs && typeof saved.prefs === "object") {
      state.prefs = {
        defaultSchemeId: saved.prefs.defaultSchemeId || FALLBACK_INITIAL_SCHEME.id,
        defaultDateDays: saved.prefs.defaultDateDays || "7",
        enableMultipleChoice: Boolean(saved.prefs.enableMultipleChoice),
        enableIndefiniteChoice: Boolean(saved.prefs.enableIndefiniteChoice),
        theme: saved.prefs.theme || "system",
      };
    }
    const defScheme = getDefaultQuizScheme();
    state.prefs.defaultSchemeId = defScheme.id;
    ["date", "book", "suggest"].forEach((m) => applySchemeToBuilder(m, defScheme, { collapse: true }));
    syncDefaultControlsToViews();
    syncMockModeUi();
    syncEnvWeReadUi();
    updateAiEndpointPreview();
    syncAiGetKeyLink();
    syncAllClearButtons();
  } catch {
    applyPreset("deepseek");
    const defScheme = getDefaultQuizScheme();
    ["date", "book", "suggest"].forEach((m) => applySchemeToBuilder(m, defScheme, { collapse: true }));
    syncDefaultControlsToViews();
    syncEnvWeReadUi();
    updateAiEndpointPreview();
    syncAiGetKeyLink();
    syncAllClearButtons();
  }
}

export async function loadEnvStatus() {
  try {
    const data = await apiGet("/api/config/status");
    state.envStatus = data;
    if (data.hasEnvWeReadKey) {
      $("envWeReadNotice")?.classList.remove("hidden");
    }
    syncEnvWeReadUi();
    if (data.hasEnvAiKey) {
      $("envAiNotice")?.classList.remove("hidden");
    }
    if (data.dbPath && $("dbPathDisplay")) {
      $("dbPathDisplay").textContent = `本地题库文件：${data.dbPath}`;
    }
    if (data.secrets) {
      state.secretsStatus = data.secrets;
      renderSecretsStatus();
    }
    if (data.appVersion && $("aboutVersionText")) {
      $("aboutVersionText").textContent = `来自书中的问题，书写新的问题 · v${data.appVersion}`;
    }
    if (data.wereadSkill && $("wereadSkillsStatus")) {
      const sk = data.wereadSkill;
      const syncTime = sk.updatedAt ? ` · 上次更新 ${formatSyncTimeLocal(sk.updatedAt)}` : "";
      $("wereadSkillsStatus").textContent = `当前版本 v${sk.version || "1.0.6"}${syncTime}`;
    }
  } catch {
    // Ignore probe failure.
  }
  updateApiStatusPill();
}

export async function clearKeychainSecrets() {
  try {
    const status = await apiPost("/api/secrets/clear", {});
    state.secretsStatus = status;
    renderSecretsStatus();
    if ($("wereadApiKey")) $("wereadApiKey").value = "";
    if ($("aiApiKey")) $("aiApiKey").value = "";
    syncAllClearButtons();
    resetConnectivity("weread");
    resetConnectivity("ai");
    updateApiStatusPill();
    showAlert("已从系统钥匙串中移除保存的 API Key。", "info", "apiModalAlert");
  } catch (err) {
    showAlert(`清除钥匙串失败：${err.message}`, "error", "apiModalAlert");
  }
}

export function renderReadingSyncStatus() {
  const s = state.readingSyncStatus;
  const topBtn = $("syncReadingBtn");
  const statusTextEl = $("readingSyncStatusText");
  const summaryText = s.hasData
    ? `已缓存 ${s.bookCount} 本书、${s.noteCount} 条笔记、${s.dailyStatDays} 天阅读记录 · 上次同步：${formatSyncTimeLocal(s.lastSyncedAt)}`
    : "尚未同步";

  if (statusTextEl) statusTextEl.textContent = summaryText;
  if (topBtn) {
    topBtn.classList.toggle("is-syncing", Boolean(s.isSyncing));
    topBtn.disabled = Boolean(s.isSyncing);
    topBtn.innerHTML = `${iconSvg("ic-action-sync", { className: "rv-icon-sync" })} <span>${s.isSyncing ? "同步中…" : "同步"}</span>`;
    topBtn.title = summaryText;
  }
  if ($("settingsSyncIncBtn")) $("settingsSyncIncBtn").disabled = Boolean(s.isSyncing);
  if ($("settingsSyncFullBtn")) $("settingsSyncFullBtn").disabled = Boolean(s.isSyncing);
}

export async function loadReadingSyncStatus() {
  try {
    const data = await apiGet("/api/reading/sync-status");
    state.readingSyncStatus = { ...state.readingSyncStatus, ...data };
    renderReadingSyncStatus();
  } catch {
    // Ignore probe failure.
  }
}

export async function refreshActiveViewData() {
  if (state.view === "date") {
    await Promise.all([
      fetchDateNotes(state.dateRangeMode === "all"),
      fetchReadingCalendar(state.calendarYear, state.calendarMonth),
    ]);
  } else if (state.view === "book") {
    await fetchNotebooks(false);
    if (state.selectedBookId) await selectBook(state.selectedBookId);
  } else if (state.view === "suggest" || (state.view === "home" && state.homeLevel === "review")) {
    await fetchReviewRecommendations(false);
  } else if (state.view === "stats") {
    await fetchStatsOverview(state.statsMode);
  }
}

export async function runReadingSync(forceFull = false) {
  if (!hasWeReadAuthConfigured()) {
    openSettingsModal("api");
    showAlert("请先配置微信读书 API Key，再同步阅读数据。", "info", "apiModalAlert");
    return;
  }
  if (state.readingSyncStatus.isSyncing) return;

  state.readingSyncStatus.isSyncing = true;
  renderReadingSyncStatus();

  try {
    const res = await apiPost("/api/reading/sync", {
      ...getAuthPayload(),
      forceFull: Boolean(forceFull),
      year: state.calendarYear,
      month: state.calendarMonth,
    });
    if (res.status) {
      state.readingSyncStatus = { ...state.readingSyncStatus, ...res.status };
    }
    const info = res.sync || {};
    const msg = forceFull
      ? `全量重建完成：同步 ${info.booksSynced || 0} 本书、${info.notesUpserted || 0} 条笔记。`
      : `同步完成：检查 ${info.booksCheckedForNotes || 0} 本书，更新 ${info.notesUpserted || 0} 条笔记。`;
    showAlert(msg, "info");
    if (res.upgradeInfo?.message) {
      showAlert(res.upgradeInfo.message, "warning");
    }
    await refreshActiveViewData();
  } catch (err) {
    showAlert(`同步失败：${err.message}`, "error");
  } finally {
    state.readingSyncStatus.isSyncing = false;
    renderReadingSyncStatus();
  }
}

export async function clearReadingCache() {
  try {
    const res = await apiPost("/api/reading/clear-cache", {});
    if (res.status) {
      state.readingSyncStatus = { ...state.readingSyncStatus, ...res.status };
    }
    state.books = [];
    state.filteredBooks = [];
    state.selectedBookId = null;
    state.bookData = null;
    state.dateData = null;
    state.suggestData = null;
    state.suggestSelectedId = null;
    state.calendarData = null;
    renderReadingSyncStatus();
    if (state.view === "home" && state.homeLevel === "review") {
      ensureHomeSuggestionsLoaded();
    }
    showAlert("已清空本地阅读缓存（题库、错题与答题方案已保留）。", "info");
  } catch (err) {
    showAlert(err.message, "error");
  }
}

export async function runDbHealthCheck() {
  const btn = $("dbHealthCheckBtn");
  const summaryEl = $("dbHealthSummary");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "检查中…";
  }
  try {
    const h = await apiGet("/api/db/health");
    const c = h.counts || {};
    const okStr = h.integrityOk && h.foreignKeysOk ? "正常" : "异常";
    const text = `Schema v${h.schemaVersion} · ${(h.journalMode || "").toUpperCase()} · 完整性${okStr} · ${c.books || 0} 书 / ${c.activeNotes || 0} 笔记 / ${c.questions || 0} 题 / ${c.quiz_sessions || 0} 次测验`;
    if (summaryEl) summaryEl.textContent = text;
    loadReadingSyncStatus();
  } catch (err) {
    if (summaryEl) summaryEl.textContent = `检查失败：${err.message}`;
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "健康检查与校准";
    }
  }
}

export async function loadAiUsage() {
  try {
    const data = await apiGet("/api/ai/usage?days=30");
    state.aiUsage = data;
    const today = data.today || {};
    const win = data.window || {};
    const budget = data.budget || {};
    if ($("aiUsageSummaryText")) {
      $("aiUsageSummaryText").textContent =
        `今日实调 ${today.realCalls || 0} 次 · ${(today.realTokens || 0).toLocaleString()} tokens ($${Number(today.realCostUsd || 0).toFixed(4)}) ｜ 近30天 ${(win.totalTokens || 0).toLocaleString()} tokens`;
    }
    if ($("aiDailyTokenLimit")) $("aiDailyTokenLimit").value = String(budget.dailyTokenLimit || 0);
    if ($("aiDailyCostLimit")) $("aiDailyCostLimit").value = String(budget.dailyCostLimitUsd || 0);
    if ($("aiDailyCallLimit")) $("aiDailyCallLimit").value = String(budget.dailyCallLimit || 0);
  } catch {
    // Ignore probe failure.
  }
}

export async function saveAiBudget() {
  const btn = $("saveAiBudgetBtn");
  if (btn) btn.disabled = true;
  try {
    const data = await apiPost("/api/ai/budget", {
      dailyTokenLimit: Number($("aiDailyTokenLimit")?.value || 0),
      dailyCostLimitUsd: Number($("aiDailyCostLimit")?.value || 0),
      dailyCallLimit: Number($("aiDailyCallLimit")?.value || 0),
    });
    await loadAiUsage();
    showAlert(
      `预算阈值已保存：每日 Token 上限 ${data.dailyTokenLimit || "不限"}，费用上限 ${data.dailyCostLimitUsd ? "$" + data.dailyCostLimitUsd : "不限"}。`,
      "info"
    );
  } catch (err) {
    showAlert(`保存预算失败：${err.message}`, "error");
  } finally {
    if (btn) btn.disabled = false;
  }
}

export async function handleImportQuestionsFile(file) {
  if (!file) return;
  try {
    const text = await file.text();
    const json = JSON.parse(text);
    const res = await apiPost("/api/import/questions", json);
    showAlert(
      `导入完成：新增 ${res.imported || 0} 道题目、${res.schemesImported || 0} 套方案（跳过重复 ${res.skipped || 0} 条）。`,
      "info"
    );
    const schemesData = await apiGet("/api/schemes");
    applySchemesSnapshot(schemesData, { syncMatched: true });
    await runDbHealthCheck();
  } catch (err) {
    showAlert(`导入题库失败：${err.message}`, "error");
  }
}

export async function handleDbRestoreFile(file) {
  if (!file) return;
  const summaryEl = $("dbHealthSummary");
  if (summaryEl) summaryEl.textContent = "正在校验并恢复数据库备份…";
  try {
    const buf = await file.arrayBuffer();
    const res = await fetch("/api/db/restore", {
      method: "POST",
      headers: getAuthHeaders({
        "Content-Type": "application/octet-stream",
        "X-ReadView-Confirm": "restore",
      }),
      body: buf,
    });
    const json = await res.json().catch(() => ({ ok: false, message: `HTTP ${res.status}` }));
    if (!res.ok || !json.ok) {
      throw new Error(json.message || json.error || `恢复失败 (${res.status})`);
    }
    const schemesData = await apiGet("/api/schemes");
    applySchemesSnapshot(schemesData, { forceDefault: true, collapse: true });
    await loadReadingSyncStatus();
    await runDbHealthCheck();
    showAlert("数据库已成功恢复，并保留了恢复前自动备份。", "info");
  } catch (err) {
    if (summaryEl) summaryEl.textContent = `恢复失败：${err.message}`;
    showAlert(`数据库恢复失败：${err.message}`, "error");
  }
}

export async function loadRecentLogsPreview() {
  const box = $("logsPreviewBox");
  const btn = $("refreshLogsBtn");
  if (btn) btn.disabled = true;
  try {
    const data = await apiGet("/api/logs?lines=80");
    if (box) {
      box.classList.remove("hidden");
      box.textContent = (data.lines || []).join("\n") || "（暂无日志记录）";
    }
  } catch (err) {
    if (box) {
      box.classList.remove("hidden");
      box.textContent = `读取日志失败：${err.message}`;
    }
  } finally {
    if (btn) btn.disabled = false;
  }
}

export async function checkAppUpdate() {
  const btn = $("checkUpdateBtn");
  const statusEl = $("updateStatusText");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "检查中…";
  }
  if (statusEl) statusEl.textContent = "正在连接更新源…";
  try {
    const info = await apiPost("/api/app/check-update", {});
    if (info.hasUpdate) {
      if (statusEl) {
        statusEl.innerHTML = `发现新版本 <strong>v${escapeHtml(info.latestVersion)}</strong>（当前 v${escapeHtml(info.currentVersion)}）${info.downloadUrl ? ` · <a href="${escapeHtml(info.downloadUrl)}" target="_blank" rel="noopener noreferrer">前往下载 ${iconSvg("ic-action-external", { className: "rv-icon-inline" })}</a>` : ""}`;
      }
    } else if (statusEl) {
      statusEl.textContent = `当前已是最新版本（v${info.currentVersion}）`;
    }
  } catch (err) {
    if (statusEl) statusEl.textContent = `检查失败：${err.message}`;
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "检查更新";
    }
  }
}

export async function updateWeReadSkills() {
  const btn = $("updateWeReadSkillsBtn");
  const statusEl = $("wereadSkillsStatus");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "更新中…";
  }
  try {
    const res = await apiPost("/api/weread/skills/update", {});
    if (statusEl) {
      statusEl.textContent = res.updated
        ? `已升级至 v${res.currentVersion}`
        : `当前版本 v${res.currentVersion} · 已是最新`;
    }
    showAlert(res.message || `微信读书 Skills 已就绪（v${res.currentVersion}）。`, "info", "apiModalAlert");
  } catch (err) {
    showAlert(`更新微信读书 Skills 失败：${err.message}`, "error", "apiModalAlert");
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "更新微信读书 Skills";
    }
  }
}

export async function checkWeReadConnectivity() {
  const btn = $("checkWeReadBtn");
  btn.disabled = true;
  setConnectivityStatus("weread", "loading", "检查中…");
  try {
    const data = await apiPost("/api/weread/test-connection", getAuthPayload());
    const ms = typeof data.latencyMs === "number" ? ` · ${data.latencyMs}ms` : "";
    const booksText = typeof data.totalBookCount === "number" ? `${data.totalBookCount} 本笔记本${ms}` : "";
    setConnectivityStatus("weread", "ok", "连通成功", booksText);
    if (data.upgradeInfo?.message) {
      showAlert(data.upgradeInfo.message, "warning", "apiModalAlert");
    }
    return true;
  } catch (err) {
    setConnectivityStatus("weread", "fail", "连通失败", err.message);
    showAlert(`微信读书连通失败：${err.message}`, "error", "apiModalAlert");
    return false;
  } finally {
    btn.disabled = false;
  }
}

export async function checkAiConnectivity() {
  const btn = $("checkAiBtn");
  btn.disabled = true;
  setConnectivityStatus("ai", "loading", "检查中…");
  try {
    const data = await apiPost("/api/ai/test-connection", getAiPayload());
    if (data.mockMode) {
      setConnectivityStatus("ai", "ok", "连通成功", "演示模式");
    } else {
      const ms = typeof data.latencyMs === "number" ? ` · ${data.latencyMs}ms` : "";
      setConnectivityStatus("ai", "ok", "连通成功", `${data.model || "已连接"}${ms}`);
    }
    return true;
  } catch (err) {
    setConnectivityStatus("ai", "fail", "连通失败", err.message);
    showAlert(`AI 模型连通失败：${err.message}`, "error", "apiModalAlert");
    return false;
  } finally {
    btn.disabled = false;
  }
}

export async function finalizeSaveApi() {
  showAlert("", "error", "apiModalAlert");

  const rawWrKey = $("wereadApiKey")?.value.trim() || "";
  const rawAiKey = $("aiApiKey")?.value.trim() || "";
  const saveToKeychain = $("saveKeysToKeychain") ? $("saveKeysToKeychain").checked : true;

  if (saveToKeychain && (rawWrKey || rawAiKey)) {
    try {
      const secretPayload = {};
      if (rawWrKey) secretPayload.wereadApiKey = rawWrKey;
      if (rawAiKey) secretPayload.aiApiKey = rawAiKey;
      const status = await apiPost("/api/secrets/save", secretPayload);
      state.secretsStatus = status;
      renderSecretsStatus();
      if (rawWrKey && $("wereadApiKey")) $("wereadApiKey").value = "";
      if (rawAiKey && $("aiApiKey")) $("aiApiKey").value = "";
      syncAllClearButtons();
    } catch (err) {
      showAlert(`保存至钥匙串失败（已临时保留于当前会话）：${err.message}`, "warning", "apiModalAlert");
    }
  }

  savePreferences();
  updateApiStatusPill();
  closeModal("checkConfirmModal");
  closeModal("settingsModal");

  const pending = state.pendingModeAfterApi;
  state.pendingModeAfterApi = null;
  if (pending === "date" && hasWeReadAuthConfigured()) {
    await enterDateReview();
  } else if (pending === "book" && hasWeReadAuthConfigured()) {
    await enterBookReview();
  } else if (pending === "suggest" && hasWeReadAuthConfigured()) {
    switchHomeLevel("review", false);
    await fetchReviewRecommendations(false);
  } else if (pending === "stats") {
    await enterStatsView();
  } else if (pending === "recommend" && hasWeReadAuthConfigured()) {
    await hooks.enterRecommendView();
  } else if (pending === "search" && hasWeReadAuthConfigured()) {
    await hooks.enterSearchView();
  } else {
    if (state.view === "stats") {
      await fetchStatsOverview(state.statsMode);
    }
    showAlert("API 配置已保存。", "info");
  }
}

export function openCheckConfirmModal() {
  const items = [
    { label: "微信读书 API", entry: state.connectivity.weread },
    { label: "AI 模型 API", entry: state.connectivity.ai },
  ];
  $("confirmCheckSummary").innerHTML = items
    .map(
      ({ label, entry }) => `
      <div class="confirm-status-item">
        <strong>${escapeHtml(label)}</strong>
        <span class="conn-status is-${escapeHtml(entry.status)}">${escapeHtml(entry.detail)}</span>
      </div>
    `
    )
    .join("");
  $("checkConfirmModal").classList.remove("hidden");
}

export async function handleSaveApiClick() {
  showAlert("", "error", "apiModalAlert");
  const wereadReady = state.connectivity.weread.status === "ok";
  const aiReady = state.connectivity.ai.status === "ok";
  if (wereadReady && aiReady) {
    await finalizeSaveApi();
    return;
  }
  openCheckConfirmModal();
}

export async function handleConfirmRunCheck() {
  closeModal("checkConfirmModal");
  const weReadOk =
    state.connectivity.weread.status === "ok" ? true : await checkWeReadConnectivity();
  const aiOk =
    state.connectivity.ai.status === "ok" ? true : await checkAiConnectivity();
  if (weReadOk && aiOk) {
    await finalizeSaveApi();
  } else {
    showAlert("部分接口未连通，请检查配置后重试，或选择直接保存。", "warning", "apiModalAlert");
  }
}

export function openGuideModal(tabKey = "weread") {
  switchGuideTab(tabKey);
  openModal("guideModal");
}

export function switchGuideTab(tabKey) {
  document.querySelectorAll(".guide-tab").forEach((btn) => {
    const active = btn.dataset.guideTab === tabKey;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-selected", active ? "true" : "false");
  });
  document.querySelectorAll(".guide-panel").forEach((panel) => {
    panel.classList.toggle("hidden", panel.id !== `guidePanel-${tabKey}`);
  });
}

export function openSchemeNameModal(mode, makeDefault) {
  const b = state.builders[mode];
  if (!b) return;
  const total = b.counts.choice + b.counts.true_false + b.counts.fill_blank + b.counts.qa;
  if (total <= 0) {
    showAlert("请至少将一种题型数量设为大于 0。", "warning");
    return;
  }
  if (b.sources.size === 0) {
    showAlert("请至少勾选一种问题种类。", "warning");
    return;
  }
  state.schemeModalContext = { mode, makeDefault: Boolean(makeDefault) };
  $("schemeNameModalTitle").textContent = makeDefault ? "配置为默认方案" : "配置为方案";
  $("schemeNameModalSummary").textContent = formatSchemeSummary(b.counts, b.sources, b.difficulty);
  const existing = b.schemeId ? getSchemeById(b.schemeId) : null;
  $("schemeNameInput").value = existing ? existing.name : suggestSchemeName(b);
  $("schemeNoteInput").value = existing ? existing.note || "" : "";
  $("schemeNameError").classList.add("hidden");
  $("confirmSaveSchemeBtn").textContent = makeDefault ? "保存并设为默认" : "保存方案";
  openModal("schemeNameModal");
  window.setTimeout(() => {
    $("schemeNameInput")?.focus();
    $("schemeNameInput")?.select();
  }, 30);
}

export async function handleConfirmSaveScheme() {
  const { mode, makeDefault } = state.schemeModalContext || {};
  const b = state.builders[mode];
  if (!b) {
    closeModal("schemeNameModal");
    return;
  }
  const name = ($("schemeNameInput")?.value || "").trim();
  const note = ($("schemeNoteInput")?.value || "").trim();
  if (!name) {
    $("schemeNameError").textContent = "请输入方案名称";
    $("schemeNameError").classList.remove("hidden");
    $("schemeNameInput")?.focus();
    return;
  }
  const btn = $("confirmSaveSchemeBtn");
  btn.disabled = true;
  try {
    const counts = normalizeCounts(b.counts);
    const data = await apiPost("/api/schemes", {
      name: name.slice(0, 40),
      note: note.slice(0, 120),
      counts,
      sources: normalizeSourcesList(Array.from(b.sources)),
      difficulty: DIFFICULTY_LABELS[b.difficulty] ? b.difficulty : "medium",
      isDefault: Boolean(makeDefault),
    });
    applySchemesSnapshot(data, {
      applyMode: mode,
      appliedScheme: data.scheme,
      collapse: true,
      syncMatched: Boolean(makeDefault),
      forceDefault: Boolean(makeDefault),
    });
    savePreferences();
    closeModal("schemeNameModal");
    showAlert(
      makeDefault
        ? `已保存「${data.scheme.name}」并设为默认方案。`
        : `已保存方案「${data.scheme.name}」。`,
      "info"
    );
  } catch (err) {
    $("schemeNameError").textContent = err.message;
    $("schemeNameError").classList.remove("hidden");
  } finally {
    btn.disabled = false;
  }
}

export function syncSchemeEditorUi() {
  const ctx = state.schemeEditorContext;
  const c = ctx.counts;
  const total = c.choice + c.true_false + c.fill_blank + c.qa;

  $("editorSliderChoice").value = c.choice;
  $("editorSliderTf").value = c.true_false;
  $("editorSliderFill").value = c.fill_blank;
  $("editorSliderQa").value = c.qa;

  $("editorCountChoice").textContent = `${c.choice} 题`;
  $("editorCountTf").textContent = `${c.true_false} 题`;
  $("editorCountFill").textContent = `${c.fill_blank} 题`;
  $("editorCountQa").textContent = `${c.qa} 题`;
  $("editorTotalCountInput").value = String(total > 0 ? total : 1);
  $("editorSchemeDifficulty").value = ctx.difficulty || "medium";

  document.querySelectorAll(".editor-source-checkbox").forEach((cb) => {
    cb.checked = ctx.sources.has(cb.value);
  });
}

export function openSchemeEditorModal(scheme = null) {
  if (scheme) {
    state.schemeEditorContext = {
      mode: "edit",
      schemeId: scheme.id,
      counts: normalizeCounts(scheme.counts),
      sources: new Set(normalizeSourcesList(scheme.sources)),
      difficulty: DIFFICULTY_LABELS[scheme.difficulty] ? scheme.difficulty : "medium",
    };
    $("schemeEditorTitle").textContent = "编辑答题方案";
    $("editorSchemeNameInput").value = scheme.name || "";
    $("editorSchemeNoteInput").value = scheme.note || "";
    $("editorSchemeIsDefault").checked = Boolean(scheme.isDefault || scheme.id === state.prefs.defaultSchemeId);
    $("confirmEditorSchemeBtn").textContent = "保存修改";
  } else {
    state.schemeEditorContext = {
      mode: "create",
      schemeId: null,
      counts: { choice: 5, true_false: 0, fill_blank: 0, qa: 0 },
      sources: new Set(["new"]),
      difficulty: "medium",
    };
    $("schemeEditorTitle").textContent = "新增答题方案";
    $("editorSchemeNameInput").value = "";
    $("editorSchemeNoteInput").value = "";
    $("editorSchemeIsDefault").checked = false;
    $("confirmEditorSchemeBtn").textContent = "创建方案";
  }

  $("editorSchemeError").classList.add("hidden");
  syncSchemeEditorUi();
  openModal("schemeEditorModal");
  window.setTimeout(() => {
    $("editorSchemeNameInput")?.focus();
  }, 30);
}

export async function handleConfirmEditorScheme() {
  const ctx = state.schemeEditorContext;
  const name = ($("editorSchemeNameInput")?.value || "").trim();
  const note = ($("editorSchemeNoteInput")?.value || "").trim();
  const errEl = $("editorSchemeError");
  const c = ctx.counts;
  const total = c.choice + c.true_false + c.fill_blank + c.qa;

  if (!name) {
    errEl.textContent = "请输入方案名称";
    errEl.classList.remove("hidden");
    $("editorSchemeNameInput")?.focus();
    return;
  }
  if (total < 1 || total > 20) {
    errEl.textContent = "总题量需在 1–20 题之间";
    errEl.classList.remove("hidden");
    return;
  }
  if (ctx.sources.size === 0) {
    errEl.textContent = "请至少选择一种问题种类";
    errEl.classList.remove("hidden");
    return;
  }

  const isDefault = Boolean($("editorSchemeIsDefault")?.checked);
  const btn = $("confirmEditorSchemeBtn");
  btn.disabled = true;
  errEl.classList.add("hidden");

  try {
    const payload = {
      name: name.slice(0, 40),
      note: note.slice(0, 120),
      counts: { ...c },
      sources: Array.from(ctx.sources),
      difficulty: ctx.difficulty || "medium",
      isDefault,
    };
    let data;
    if (ctx.mode === "edit" && ctx.schemeId) {
      data = await apiPost("/api/schemes/update", { id: ctx.schemeId, ...payload });
    } else {
      data = await apiPost("/api/schemes", payload);
    }

    applySchemesSnapshot(data, {
      updatedId: data.scheme?.id,
      syncMatched: true,
      forceDefault: isDefault,
    });
    savePreferences();
    closeModal("schemeEditorModal");
    showAlert(ctx.mode === "edit" ? `已更新方案「${name}」。` : `已新增方案「${name}」。`, "info");
  } catch (err) {
    errEl.textContent = err.message;
    errEl.classList.remove("hidden");
  } finally {
    btn.disabled = false;
  }
}

export async function handleSaveSettingsModal() {
  const prevMulti = state.prefs.enableMultipleChoice;
  const prevIndef = state.prefs.enableIndefiniteChoice;
  const prevSchemeId = state.prefs.defaultSchemeId;
  const nextSchemeId = $("defaultSchemeSelect")?.value || getDefaultQuizScheme().id;
  const nextTheme = $("themeModeSelect")?.value || "system";

  state.prefs = {
    defaultSchemeId: nextSchemeId,
    defaultDateDays: $("defaultDateDaysSelect").value,
    enableMultipleChoice: $("enableMultipleChoice").checked,
    enableIndefiniteChoice: $("enableIndefiniteChoice").checked,
    theme: nextTheme,
  };
  applyTheme(nextTheme);

  if (nextSchemeId && nextSchemeId !== prevSchemeId) {
    try {
      const data = await apiPost("/api/schemes/set-default", { id: nextSchemeId });
      applySchemesSnapshot(data, { forceDefault: true, collapse: true });
    } catch (err) {
      showAlert(err.message, "error");
      return;
    }
  }
  syncDefaultControlsToViews();
  savePreferences();
  closeModal("settingsModal");

  if (
    prevMulti !== state.prefs.enableMultipleChoice ||
    prevIndef !== state.prefs.enableIndefiniteChoice
  ) {
    if (state.view === "date") await refreshPoolStats("date");
    if (state.view === "book" && state.selectedBookId) await refreshPoolStats("book");
    if (state.view === "suggest") await refreshPoolStats("suggest");
  }
  showAlert("设置已保存。", "info");
}
