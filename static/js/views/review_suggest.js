/** Recommended review view: rule-based review scopes derived from synced reading history. */

import { apiPost, getAuthPayload, hasWeReadAuthConfigured } from "../api.js";
import { evaluatePoolSufficiency, refreshPoolStats } from "../builder.js";
import { hooks, state } from "../state.js";
import { $, clearAlert, escapeHtml, renderSkeleton, sanitizeUrl, showAlert } from "../utils.js";
import { openSettingsModal, setView } from "./home.js";

export function getActiveSuggestion() {
  const list = state.suggestData?.recommendations || [];
  if (!list.length) return null;
  return list.find((item) => item.id === state.suggestSelectedId) || list[0] || null;
}

export async function enterSuggestReview() {
  if (!hasWeReadAuthConfigured() && !state.readingSyncStatus.hasData) {
    state.pendingModeAfterApi = "suggest";
    openSettingsModal("api");
    showAlert("请先配置微信读书 API Key。", "info", "apiModalAlert");
    return;
  }
  setView("suggest");
  if (!state.suggestData) {
    await fetchReviewRecommendations(false);
  } else {
    renderSuggestCards();
    renderSuggestNotes();
    await refreshPoolStats("suggest");
  }
}

export async function fetchReviewRecommendations(forceRefresh = false) {
  clearAlert();
  const refreshBtn = $("refreshSuggestBtn");
  if (refreshBtn) {
    refreshBtn.disabled = true;
    refreshBtn.textContent = "刷新中…";
  }
  $("suggestSummary").textContent = "正在整理推荐范围…";
  $("suggestCardsGrid").innerHTML = renderSkeleton("note-card", 4);
  if (!state.suggestData) {
    $("suggestNotesContainer").innerHTML = "";
  }

  try {
    const data = await apiPost("/api/review/recommendations", {
      ...getAuthPayload(),
      forceRefresh: Boolean(forceRefresh),
    });
    state.suggestData = data;
    const recs = data.recommendations || [];
    const prevStillExists = recs.some((r) => r.id === state.suggestSelectedId);
    const activeId = prevStillExists ? state.suggestSelectedId : recs[0]?.id || null;
    if (activeId) {
      applySelectedSuggestion(activeId);
    } else {
      state.suggestSelectedId = null;
      state.suggestNoteById.clear();
      state.suggestSelectedIds.clear();
    }
    renderSuggestCards();
    renderSuggestNotes();
    hooks.loadReadingSyncStatus();
    await refreshPoolStats("suggest");
    if (data.upgradeInfo?.message) {
      showAlert(data.upgradeInfo.message, "warning");
    }
  } catch (err) {
    $("suggestCardsGrid").innerHTML = "";
    $("suggestNotesContainer").innerHTML = "";
    $("suggestSummary").textContent = "推荐加载失败，请稍后重试。";
    showAlert(err.message, "error");
  } finally {
    if (refreshBtn) {
      refreshBtn.disabled = false;
      refreshBtn.textContent = "刷新";
    }
  }
}

function applySelectedSuggestion(recId) {
  const recs = state.suggestData?.recommendations || [];
  const rec = recs.find((item) => item.id === recId) || null;
  state.suggestSelectedId = rec ? rec.id : null;
  state.suggestNoteById.clear();
  state.suggestSelectedIds.clear();
  if (!rec) return;

  const notes = rec.notes || [];
  notes.forEach((n) => state.suggestNoteById.set(n.id, n));
  const defaultCap = Math.max(0, Number(rec.defaultSelectedCount ?? 10));
  notes.slice(0, defaultCap).forEach((n) => state.suggestSelectedIds.add(n.id));
}

export async function selectSuggestion(recId) {
  if (!recId) return;
  applySelectedSuggestion(recId);
  renderSuggestCards();
  renderSuggestNotes();
  await refreshPoolStats("suggest");
}

function renderCoverStack(books) {
  const list = Array.isArray(books) ? books.slice(0, 3) : [];
  if (!list.length) {
    return `<div class="suggest-cover-placeholder">书</div>`;
  }
  const items = list
    .map((book, idx) => {
      const url = sanitizeUrl(book.cover, ["http:", "https:"]);
      const ch = escapeHtml((book.title || "书").slice(0, 1));
      const offsetCls = idx > 0 ? "is-stacked" : "";
      return url
        ? `<img class="suggest-cover ${offsetCls}" src="${escapeHtml(url)}" alt="" loading="lazy" />`
        : `<div class="suggest-cover suggest-cover-placeholder ${offsetCls}">${ch}</div>`;
    })
    .join("");
  return `<div class="suggest-cover-stack ${list.length > 1 ? "is-multi" : ""}">${items}</div>`;
}

export function renderSuggestCards() {
  const recs = state.suggestData?.recommendations || [];
  const summaryEl = $("suggestSummary");
  const gridEl = $("suggestCardsGrid");
  if (!summaryEl || !gridEl) return;

  if (!recs.length) {
    summaryEl.textContent = "暂无可推荐的复习范围";
    gridEl.innerHTML = `
      <div class="card empty-panel suggest-empty">
        <div class="empty-icon" aria-hidden="true">🔖</div>
        <h3>暂无推荐范围</h3>
        <p class="muted">同步更多读书笔记后，这里会生成适合温习的书目与范围。</p>
      </div>
    `;
    return;
  }

  summaryEl.textContent = `为你整理了 ${recs.length} 个复习范围`;
  gridEl.innerHTML = recs
    .map((rec) => {
      const selected = rec.id === state.suggestSelectedId;
      const badgeTone =
        rec.tone === "green"
          ? "badge-green"
          : rec.tone === "amber"
          ? "badge-amber"
          : "badge-neutral";
      const bookCount = (rec.books || []).length;
      const countText = bookCount > 1 ? `${bookCount} 本 · ${rec.totalNoteCount} 条` : `${rec.totalNoteCount} 条笔记`;
      return `
        <button
          type="button"
          class="card suggest-card ${selected ? "is-selected" : ""}"
          data-suggest-id="${escapeHtml(rec.id)}"
          aria-pressed="${selected ? "true" : "false"}"
        >
          <div class="suggest-card-top">
            <span class="badge ${badgeTone}">${escapeHtml(rec.badge || "推荐")}</span>
            <span class="suggest-card-count">${escapeHtml(countText)}</span>
          </div>
          <div class="suggest-card-main">
            ${renderCoverStack(rec.books)}
            <div class="suggest-card-info">
              <div class="suggest-card-title" data-tooltip-full="${escapeHtml(rec.title)}" data-tooltip-only-truncated="true">${escapeHtml(rec.title)}</div>
              <div class="suggest-card-reason">${escapeHtml(rec.reason || "")}</div>
            </div>
          </div>
        </button>
      `;
    })
    .join("");
}

export function renderSuggestNotes() {
  const active = getActiveSuggestion();
  const toolbarEl = $("suggestToolbarWrap");
  const quizBarEl = $("suggestQuizBar");
  const containerEl = $("suggestNotesContainer");
  if (!toolbarEl || !quizBarEl || !containerEl) return;

  if (!active) {
    toolbarEl.classList.add("hidden");
    quizBarEl.classList.add("hidden");
    containerEl.innerHTML = "";
    updateSuggestSelectionSummary();
    return;
  }

  quizBarEl.classList.remove("hidden");
  const notes = active.notes || [];
  const hasNotes = notes.length > 0;
  toolbarEl.classList.toggle("hidden", !hasNotes);

  if (!hasNotes) {
    containerEl.innerHTML = `
      <div class="card empty-panel">
        <h3>该范围暂无可导出的笔记</h3>
        <p class="muted">可以尝试切换其他推荐范围，或前往「按书目温习」。</p>
      </div>
    `;
    updateSuggestSelectionSummary();
    return;
  }

  const isMultiBook = (active.books || []).length > 1;
  const notesHtml = notes
    .map((note) => {
      const checked = state.suggestSelectedIds.has(note.id);
      const kindLabel =
        note.kind === "book_review"
          ? "整书评"
          : note.kind === "thought"
          ? "想法"
          : "划线";
      const badgeCls = note.kind === "highlight" ? "badge-green" : "badge-amber";
      const thoughtHtml = note.thought
        ? `<div class="note-thought"><strong>想法：</strong>${escapeHtml(note.thought)}</div>`
        : "";
      const bookBadge = isMultiBook
        ? `<span class="badge badge-neutral">《${escapeHtml(note.bookTitle || "未知书籍")}》</span>`
        : "";
      const chapterText = note.chapterTitle ? `<span>${escapeHtml(note.chapterTitle)}</span>` : "";

      return `
        <label class="note-item ${checked ? "is-checked" : ""}" data-note-id="${escapeHtml(note.id)}">
          <input type="checkbox" class="suggest-note-checkbox" data-note-id="${escapeHtml(note.id)}" ${checked ? "checked" : ""} />
          <div class="note-body">
            <div class="note-meta">
              <span class="badge ${badgeCls}">${kindLabel}</span>
              ${bookBadge}
              ${chapterText}
            </div>
            <blockquote class="note-quote">${escapeHtml(note.text)}</blockquote>
            ${thoughtHtml}
          </div>
        </label>
      `;
    })
    .join("");

  const headerTitle = isMultiBook
    ? `${active.title}（${notes.length} 条）`
    : `${active.title} · 精选笔记（${notes.length} 条）`;
  const sideLabel = isMultiBook
    ? `${(active.books || []).length} 本书`
    : active.books?.[0]?.category || "";

  containerEl.innerHTML = `
    <div class="card chapter-card">
      <div class="chapter-header">
        <strong>${escapeHtml(headerTitle)}</strong>
        ${sideLabel ? `<span class="badge badge-neutral">${escapeHtml(sideLabel)}</span>` : ""}
      </div>
      <div class="note-list">${notesHtml}</div>
    </div>
  `;
  updateSuggestSelectionSummary();
}

export function updateSuggestSelectionSummary() {
  let charCount = 0;
  state.suggestSelectedIds.forEach((id) => {
    const note = state.suggestNoteById.get(id);
    if (note) {
      charCount += (note.text || "").length + (note.thought || "").length;
    }
  });
  const el = $("suggestSelectionSummary");
  if (el) {
    el.textContent = `已选 ${state.suggestSelectedIds.size} 条 · 约 ${charCount} 字`;
  }
  evaluatePoolSufficiency("suggest");
}

export function getSelectedSuggestNotesArray() {
  const active = getActiveSuggestion();
  if (!active) return [];
  return (active.notes || []).filter((note) => state.suggestSelectedIds.has(note.id));
}
