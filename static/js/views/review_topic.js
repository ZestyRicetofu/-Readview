/** Topic-based review view: primary category chips & FTS5 keyword search. */

import { apiPost, getAuthPayload, hasWeReadAuthConfigured } from "../api.js";
import { evaluatePoolSufficiency, refreshPoolStats } from "../builder.js";
import { state } from "../state.js";
import { $, clearAlert, escapeHtml, renderSkeleton, showAlert } from "../utils.js";
import { openSettingsModal, setView } from "./home.js";

export async function enterTopicReview() {
  if (!hasWeReadAuthConfigured() && !state.readingSyncStatus.hasData) {
    state.pendingModeAfterApi = "topic";
    openSettingsModal("api");
    showAlert("请先配置微信读书 API Key，再按主题检索笔记。", "info", "apiModalAlert");
    return;
  }
  setView("topic");
  if (!state.topicData) {
    await fetchTopicNotes("", "");
  } else {
    await refreshPoolStats("topic");
  }
}

export async function fetchTopicNotes(keyword = state.topicKeyword, category = state.topicCategory) {
  clearAlert();
  state.topicKeyword = String(keyword || "").trim();
  state.topicCategory = String(category || "").trim();
  if ($("topicKeywordInput") && $("topicKeywordInput").value.trim() !== state.topicKeyword) {
    $("topicKeywordInput").value = state.topicKeyword;
  }

  const searchBtn = $("topicSearchBtn");
  searchBtn.disabled = true;
  searchBtn.textContent = "检索中…";
  $("topicNotesContainer").innerHTML = renderSkeleton("note-card", 2);

  try {
    const data = await apiPost("/api/weread/notes-by-topic", {
      ...getAuthPayload(),
      keyword: state.topicKeyword,
      category: state.topicCategory,
    });
    state.topicData = data;
    state.topicCategories = data.categories || [];
    state.topicNoteById.clear();
    state.topicSelectedIds.clear();

    const notes = data.notes || [];
    notes.forEach((n) => state.topicNoteById.set(n.id, n));
    notes.slice(0, 10).forEach((n) => state.topicSelectedIds.add(n.id));

    renderTopicCategories();
    renderTopicNotes();
    await refreshPoolStats("topic");
    if (data.upgradeInfo?.message) {
      showAlert(data.upgradeInfo.message, "warning");
    }
  } catch (err) {
    $("topicNotesContainer").innerHTML = "";
    showAlert(err.message, "error");
  } finally {
    searchBtn.disabled = false;
    searchBtn.textContent = "检索主题笔记";
  }
}

export function renderTopicCategories() {
  const wrap = $("topicCategoriesWrap");
  if (!wrap) return;
  const cats = state.topicCategories || [];
  const allChip = `
    <button type="button" class="btn-ghost btn-small topic-cat-chip ${!state.topicCategory ? "is-active" : ""}" data-topic-cat="">
      <span class="topic-cat-name">全部分类</span>
      <span class="topic-cat-meta">${cats.length} 类</span>
    </button>
  `;
  const chips = cats.slice(0, 18).map((c) => {
    const active = state.topicCategory === c.name ? "is-active" : "";
    return `
      <button
        type="button"
        class="btn-ghost btn-small topic-cat-chip ${active}"
        data-topic-cat="${escapeHtml(c.name)}"
        data-tooltip-full="${escapeHtml(c.name)}"
        data-tooltip-sub="${c.bookCount} 本书 · ${c.totalNoteCount} 条笔记"
        data-tooltip-only-truncated="true"
        data-tooltip-target=".topic-cat-name"
      >
        <span class="topic-cat-name">${escapeHtml(c.name)}</span>
        <span class="topic-cat-meta">${c.bookCount}本·${c.totalNoteCount}条</span>
      </button>
    `;
  });
  wrap.innerHTML = allChip + chips.join("");
}

export function renderTopicNotes() {
  const data = state.topicData;
  if (!data) return;

  if (data.requiresQuery) {
    $("topicQuerySummary").textContent = "请选择上方书籍分类，或输入主题关键词后点击「检索主题笔记」。";
    $("topicToolbarWrap").classList.add("hidden");
    $("topicQuizBar").classList.remove("hidden");
    $("topicNotesContainer").innerHTML = `
      <div class="card empty-panel">
        <div class="empty-icon" aria-hidden="true">🏷️</div>
        <h3>从关键词或分类切入跨书主题温习</h3>
        <p class="muted">支持输入概念词（如“复利 决策”“认知偏误”），或直接点击上方书籍分类汇聚同类笔记。</p>
      </div>
    `;
    updateTopicSelectionSummary();
    return;
  }

  const parts = [];
  if (data.category) parts.push(`分类「${data.category}」`);
  if (data.keyword) parts.push(`关键词「${data.keyword}」`);
  const label = parts.join(" · ") || "主题检索";
  const truncTip = data.truncated ? `（已扫描前 ${data.scannedBooks} 本相关书目）` : "";
  $("topicQuerySummary").textContent = `${label} · 扫描 ${data.scannedBooks} 本书，命中 ${data.totalNoteCount} 条笔记${truncTip}`;

  const notes = data.notes || [];
  const hasNotes = notes.length > 0;
  $("topicToolbarWrap").classList.toggle("hidden", !hasNotes);
  $("topicQuizBar").classList.remove("hidden");

  if (!hasNotes) {
    $("topicNotesContainer").innerHTML = `
      <div class="card empty-panel">
        <div class="empty-icon" aria-hidden="true">🔍</div>
        <h3>${escapeHtml(label)} 暂无匹配笔记</h3>
        <p class="muted">试试缩短关键词、切换“全部分类”，或在上方「调整配置」勾选历史错题/收藏直接复习。</p>
      </div>
    `;
    updateTopicSelectionSummary();
    return;
  }

  const notesHtml = notes
    .map((note) => {
      const checked = state.topicSelectedIds.has(note.id);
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
      const chapterText = note.chapterTitle ? `<span>${escapeHtml(note.chapterTitle)}</span>` : "";
      const catBadge = note.category ? `<span class="badge badge-neutral">${escapeHtml(note.category)}</span>` : "";

      return `
        <label class="note-item ${checked ? "is-checked" : ""}" data-note-id="${escapeHtml(note.id)}">
          <input type="checkbox" class="topic-note-checkbox" data-note-id="${escapeHtml(note.id)}" ${checked ? "checked" : ""} />
          <div class="note-body">
            <div class="note-meta">
              <span class="badge ${badgeCls}">${kindLabel}</span>
              <span class="badge badge-neutral">《${escapeHtml(note.bookTitle || "未知书籍")}》</span>
              ${catBadge}
              ${chapterText}
            </div>
            <blockquote class="note-quote">${escapeHtml(note.text)}</blockquote>
            ${thoughtHtml}
          </div>
        </label>
      `;
    })
    .join("");

  $("topicNotesContainer").innerHTML = `
    <div class="card chapter-card">
      <div class="chapter-header">
        <strong>匹配笔记（${notes.length} 条）</strong>
        <span class="badge badge-neutral">${(data.books || []).length} 本书</span>
      </div>
      <div class="note-list">${notesHtml}</div>
    </div>
  `;
  updateTopicSelectionSummary();
}

export function updateTopicSelectionSummary() {
  let charCount = 0;
  state.topicSelectedIds.forEach((id) => {
    const note = state.topicNoteById.get(id);
    if (note) {
      charCount += (note.text || "").length + (note.thought || "").length;
    }
  });
  $("topicSelectionSummary").textContent = `已选 ${state.topicSelectedIds.size} 条 · 约 ${charCount} 字`;
  evaluatePoolSufficiency("topic");
}

export function getSelectedTopicNotesArray() {
  const result = [];
  if (!state.topicData) return result;
  (state.topicData.notes || []).forEach((note) => {
    if (state.topicSelectedIds.has(note.id)) {
      result.push(note);
    }
  });
  return result;
}
