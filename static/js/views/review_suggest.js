/** Promoted recommendation hub inside Home -> 温习 and single-scope workspace view. */

import { apiPost, getAuthPayload, hasWeReadAuthConfigured } from "../api.js";
import { evaluatePoolSufficiency, refreshPoolStats } from "../builder.js";
import { hooks, state } from "../state.js";
import { $, clearAlert, escapeHtml, renderSkeleton, sanitizeUrl, showAlert } from "../utils.js";
import { setView } from "./home.js";

export function getActiveSuggestion() {
  const list = state.suggestData?.recommendations || [];
  if (!list.length) return null;
  return list.find((item) => item.id === state.suggestSelectedId) || list[0] || null;
}

function renderHomeSuggestAuthPrompt() {
  const listEl = $("homeSuggestList");
  if (!listEl) return;
  listEl.innerHTML = `
    <div class="card home-suggest-placeholder">
      <p class="muted small-text">连接微信读书后，这里会直接展示推荐复习的书目与范围。</p>
      <button type="button" class="btn-primary btn-small home-suggest-config-btn">去配置 API</button>
    </div>
  `;
}

export async function ensureHomeSuggestionsLoaded() {
  if (!hasWeReadAuthConfigured() && !state.readingSyncStatus.hasData) {
    renderHomeSuggestAuthPrompt();
    return;
  }
  if (state.suggestData) {
    renderHomeSuggestList();
    return;
  }
  await fetchReviewRecommendations(false);
}

export async function fetchReviewRecommendations(forceRefresh = false) {
  if (!hasWeReadAuthConfigured() && !state.readingSyncStatus.hasData) {
    renderHomeSuggestAuthPrompt();
    return;
  }
  clearAlert();
  const homeRefreshBtn = $("refreshHomeSuggestBtn");
  const viewRefreshBtn = $("refreshSuggestBtn");
  [homeRefreshBtn, viewRefreshBtn].filter(Boolean).forEach((btn) => {
    btn.disabled = true;
    btn.textContent = "刷新中…";
  });

  const homeListEl = $("homeSuggestList");
  if (homeListEl && !state.suggestData) {
    homeListEl.innerHTML = renderSkeleton("book-row", 2);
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
    renderHomeSuggestList();
    if (state.view === "suggest") {
      syncSuggestWorkspaceHeader();
      renderSuggestNotes();
      await refreshPoolStats("suggest");
    }
    hooks.loadReadingSyncStatus();
    if (data.upgradeInfo?.message) {
      showAlert(data.upgradeInfo.message, "warning");
    }
  } catch (err) {
    if (homeListEl) {
      homeListEl.innerHTML = `
        <div class="card home-suggest-placeholder">
          <p class="muted small-text">推荐加载失败，请稍后重试。</p>
        </div>
      `;
    }
    if (state.view === "suggest" && $("suggestSummary")) {
      $("suggestSummary").textContent = "加载失败，请稍后重试。";
    }
    showAlert(err.message, "error");
  } finally {
    [homeRefreshBtn, viewRefreshBtn].filter(Boolean).forEach((btn) => {
      btn.disabled = false;
      btn.textContent = "刷新";
    });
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

function badgeClassForTone(tone) {
  if (tone === "green") return "badge-green";
  if (tone === "amber") return "badge-amber";
  return "badge-neutral";
}

function syncSuggestWorkspaceHeader() {
  const active = getActiveSuggestion();
  const titleEl = $("suggestActiveTitle");
  const badgeEl = $("suggestActiveBadge");
  const summaryEl = $("suggestSummary");
  if (!titleEl || !badgeEl || !summaryEl) return;

  if (!active) {
    titleEl.textContent = "推荐复习";
    badgeEl.classList.add("hidden");
    summaryEl.textContent = "暂无推荐范围";
    return;
  }

  titleEl.textContent = active.title || "推荐复习";
  if (active.badge) {
    badgeEl.className = `badge ${badgeClassForTone(active.tone)}`;
    badgeEl.textContent = active.badge;
    badgeEl.classList.remove("hidden");
  } else {
    badgeEl.classList.add("hidden");
  }
  summaryEl.textContent = active.scopeSummary || active.reason || "";
}

export async function openSuggestionDetail(recId) {
  if (recId) {
    applySelectedSuggestion(recId);
  }
  setView("suggest");
  syncSuggestWorkspaceHeader();
  renderSuggestNotes();
  await refreshPoolStats("suggest");
}

export async function quickStartSuggestion(recId, startQuizFn) {
  if (!recId) return;
  applySelectedSuggestion(recId);

  const builder = state.builders.suggest;
  const usesHistoryPool = Array.from(builder.sources || []).some((s) => s !== "new");
  if (usesHistoryPool) {
    await refreshPoolStats("suggest");
  }
  if (evaluatePoolSufficiency("suggest") && typeof startQuizFn === "function") {
    await startQuizFn("suggest");
    return;
  }
  await openSuggestionDetail(recId);
}

function renderCoverStack(books) {
  const list = Array.isArray(books) ? books.slice(0, 3) : [];
  if (!list.length) {
    return `<div class="suggest-cover suggest-cover-placeholder">书</div>`;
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

export function renderHomeSuggestList() {
  const listEl = $("homeSuggestList");
  if (!listEl) return;

  if (!hasWeReadAuthConfigured() && !state.readingSyncStatus.hasData) {
    renderHomeSuggestAuthPrompt();
    return;
  }

  const recs = state.suggestData?.recommendations || [];
  if (!recs.length) {
    listEl.innerHTML = `
      <div class="card home-suggest-placeholder">
        <p class="muted small-text">暂无推荐范围，同步更多笔记后会自动生成。</p>
      </div>
    `;
    return;
  }

  listEl.innerHTML = recs
    .map((rec) => {
      const badgeTone = badgeClassForTone(rec.tone);
      const scopeLine = rec.scopeSummary || rec.reason || `${rec.totalNoteCount || 0} 条笔记`;
      return `
        <div
          class="home-suggest-card"
          role="button"
          tabindex="0"
          data-suggest-id="${escapeHtml(rec.id)}"
        >
          <div class="home-suggest-main">
            ${renderCoverStack(rec.books)}
            <div class="home-suggest-info">
              <div class="home-suggest-title-row">
                <span class="home-suggest-title" data-tooltip-full="${escapeHtml(rec.title)}" data-tooltip-only-truncated="true">${escapeHtml(rec.title)}</span>
                ${rec.badge ? `<span class="badge ${badgeTone}">${escapeHtml(rec.badge)}</span>` : ""}
              </div>
              <div class="home-suggest-scope" data-tooltip-full="${escapeHtml(scopeLine)}" data-tooltip-only-truncated="true">${escapeHtml(scopeLine)}</div>
            </div>
          </div>
          <button
            type="button"
            class="btn-primary btn-small home-suggest-start-btn"
            data-suggest-id="${escapeHtml(rec.id)}"
          >开始答题</button>
        </div>
      `;
    })
    .join("");
}

export function renderSuggestNotes() {
  syncSuggestWorkspaceHeader();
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
        <p class="muted">可以返回选择其他推荐范围，或前往「按书目温习」。</p>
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
    : `${active.title} · 笔记（${notes.length} 条）`;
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
