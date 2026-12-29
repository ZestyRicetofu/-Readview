/** Book-based review view: bookshelf sidebar, chapter picker, and notes selection. */

import { apiPost, getAuthPayload, hasWeReadAuthConfigured } from "../api.js";
import { evaluatePoolSufficiency, refreshPoolStats } from "../builder.js";
import { hooks, state } from "../state.js";
import { $, clearAlert, escapeHtml, renderSkeleton, sanitizeUrl, showAlert } from "../utils.js";
import { openSettingsModal, setView } from "./home.js";
import { iconSvg } from "../icons.js";

export async function enterBookReview() {
  if (!hasWeReadAuthConfigured() && !state.readingSyncStatus.hasData) {
    state.pendingModeAfterApi = "book";
    openSettingsModal("api");
    showAlert("请先配置微信读书 API Key，再读取书架笔记本。", "info", "apiModalAlert");
    return;
  }
  setView("book");
  if (!state.books.length) {
    await fetchNotebooks(false);
  } else if (state.selectedBookId) {
    await refreshPoolStats("book");
  }
}

export async function fetchNotebooks(forceRefresh = false) {
  clearAlert();
  const refreshBtn = $("refreshBooksBtn");
  refreshBtn.disabled = true;
  $("notebooksSummary").textContent = forceRefresh ? "正在同步笔记本…" : "正在读取笔记本…";
  if (!state.books.length) {
    $("booksList").innerHTML = renderSkeleton("book-row", 4);
  }

  try {
    const data = await apiPost("/api/weread/notebooks", {
      ...getAuthPayload(),
      forceRefresh: Boolean(forceRefresh),
    });
    state.books = data.books || [];
    state.filteredBooks = state.books;
    $("notebooksSummary").textContent = `共 ${data.totalBookCount ?? state.books.length} 本有笔记的书 · 累计 ${data.totalNoteCount ?? 0} 条笔记`;
    renderBooksList();
    hooks.loadReadingSyncStatus();

    if (state.books.length > 0 && !state.selectedBookId) {
      await selectBook(state.books[0].bookId);
    } else if (state.books.length === 0) {
      showAlert("当前账号下还没有任何读书笔记或划线。", "info");
    }
    if (data.upgradeInfo?.message) {
      showAlert(data.upgradeInfo.message, "warning");
    }
  } catch (err) {
    $("notebooksSummary").textContent = "读取失败";
    if (!state.books.length) {
      $("booksList").innerHTML = "";
    }
    showAlert(err.message, "error");
  } finally {
    refreshBtn.disabled = false;
  }
}

export function filterBooks() {
  const q = $("bookSearchInput").value.trim().toLowerCase();
  if (!q) {
    state.filteredBooks = state.books;
  } else {
    state.filteredBooks = state.books.filter(
      (b) =>
        (b.title || "").toLowerCase().includes(q) ||
        (b.author || "").toLowerCase().includes(q)
    );
  }
  renderBooksList();
}

export function renderBooksList() {
  const container = $("booksList");
  if (!state.filteredBooks.length) {
    container.innerHTML = `<p class="muted small-text">没有匹配的书籍。</p>`;
    return;
  }

  container.innerHTML = state.filteredBooks
    .map((book) => {
      const selected = book.bookId === state.selectedBookId ? "is-selected" : "";
      const coverUrl = sanitizeUrl(book.cover, ["http:", "https:"]);
      const firstChar = escapeHtml((book.title || "书").slice(0, 1));
      const coverHtml = coverUrl
        ? `<img class="book-cover" src="${escapeHtml(coverUrl)}" alt="" loading="lazy" />`
        : `<div class="book-cover-placeholder">${firstChar}</div>`;

      const dateLabel = book.updatedDate ? ` · ${escapeHtml(book.updatedDate)}` : "";
      return `
        <button type="button" class="book-item ${selected}" data-book-id="${escapeHtml(book.bookId)}">
          ${coverHtml}
          <div class="book-item-body">
            <div class="book-item-title" data-tooltip-full="${escapeHtml(book.title)}" data-tooltip-only-truncated="true">${escapeHtml(book.title)}</div>
            <div class="book-item-author" data-tooltip-full="${escapeHtml(book.author || "未知作者")}" data-tooltip-only-truncated="true">${escapeHtml(book.author || "未知作者")}</div>
            <div class="book-item-stats">
              共 ${book.totalNoteCount} 条（划线 ${book.highlightCount} / 想法 ${book.reviewCount} / 书签 ${book.bookmarkCount}）${dateLabel}
            </div>
          </div>
        </button>
      `;
    })
    .join("");
}

export async function selectBook(bookId) {
  clearAlert();
  state.selectedBookId = bookId;
  renderBooksList();

  $("notesEmptyState").classList.add("hidden");
  $("notesWorkspace").classList.remove("hidden");
  $("chaptersContainer").innerHTML = renderSkeleton("note-card", 2);

  try {
    const data = await apiPost("/api/weread/book-notes", {
      ...getAuthPayload(),
      bookId,
    });
    state.bookData = data;
    state.bookNoteById.clear();
    state.bookSelectedIds.clear();

    const allNotes = [];
    (data.chapters || []).forEach((ch) => {
      (ch.notes || []).forEach((note) => {
        state.bookNoteById.set(note.id, note);
        allNotes.push(note);
      });
    });

    allNotes.slice(0, 10).forEach((n) => state.bookSelectedIds.add(n.id));
    renderBookNotes();
    await refreshPoolStats("book");
    if (data.upgradeInfo?.message) {
      showAlert(data.upgradeInfo.message, "warning");
    }
  } catch (err) {
    $("chaptersContainer").innerHTML = "";
    showAlert(err.message, "error");
  }
}

export function renderBookChapterPicker(chapters) {
  const toggleBtn = $("bookChapterPickerBtn");
  const panel = $("bookChapterPickerPanel");
  const chipsWrap = $("bookChapterPickerChips");
  const metaEl = $("bookChapterPickerMeta");
  if (!toggleBtn || !panel || !chipsWrap || !metaEl) return;

  let fullChs = 0;
  const chipsHtml = (chapters || [])
    .map((ch) => {
      const notes = ch.notes || [];
      const total = notes.length;
      const selected = notes.filter((n) => state.bookSelectedIds.has(n.id)).length;
      let stateCls = "";
      let mark = "○";
      if (total > 0 && selected === total) {
        stateCls = "is-all";
        mark = "✓";
        fullChs += 1;
      } else if (selected > 0) {
        stateCls = "is-partial";
        mark = "−";
      }
      return `
        <button
          type="button"
          class="picker-chip ${stateCls}"
          data-pick-chapter="${escapeHtml(ch.chapterKey)}"
          aria-label="${escapeHtml(ch.title)}：已选 ${selected} / ${total} 条"
          data-tooltip-full="${escapeHtml(ch.title)}"
          data-tooltip-sub="已选 ${selected} / ${total} 条"
          data-tooltip-only-truncated="true"
          data-tooltip-target=".picker-chip-label"
        >
          <span class="picker-chip-mark" aria-hidden="true">${mark}</span>
          <span class="picker-chip-label">${escapeHtml(ch.title)}</span>
          <span class="picker-chip-count">${selected}/${total}</span>
        </button>
      `;
    })
    .join("");

  chipsWrap.innerHTML = chipsHtml;
  metaEl.textContent = `已完整选中 ${fullChs} / ${chapters.length} 章`;
  const isOpen = Boolean(state.bookChapterPickerOpen && chapters.length > 0);
  panel.classList.toggle("hidden", !isOpen);
  toggleBtn.classList.toggle("is-open", isOpen);
  toggleBtn.setAttribute("aria-expanded", isOpen ? "true" : "false");
  toggleBtn.innerHTML = `按章节选取 (${fullChs}/${chapters.length}章) ${iconSvg("ic-action-chevron", { className: isOpen ? "rv-chevron is-up" : "rv-chevron" })}`;
}

export function renderBookNotes() {
  const data = state.bookData;
  if (!data) return;

  const book = data.book || {};
  const stats = data.stats || {};
  $("selectedBookTitle").textContent = book.title || "未知书籍";
  $("selectedBookMeta").textContent =
    `${book.author ? book.author + " · " : ""}可导出 ${stats.totalExportedCount || 0} 条（划线 ${stats.highlightCount || 0} 条，想法/点评 ${stats.thoughtCount || 0} 条）`;

  const safeReaderLink = sanitizeUrl(book.readerLink, ["weread:", "http:", "https:"]);
  const safeDeepLink = sanitizeUrl(book.deepLink, ["weread:", "http:", "https:"]);
  const linkEl = $("selectedBookLink");
  if (safeReaderLink) {
    linkEl.href = safeReaderLink;
    linkEl.textContent = "打开阅读";
    linkEl.classList.remove("hidden");
  } else if (safeDeepLink) {
    linkEl.href = safeDeepLink;
    linkEl.textContent = "查看详情";
    linkEl.classList.remove("hidden");
  } else {
    linkEl.classList.add("hidden");
  }

  const chapters = data.chapters || [];
  renderBookChapterPicker(chapters);
  if (!chapters.length) {
    $("chaptersContainer").innerHTML = `
      <div class="card">
        <p class="muted">这本书暂无可导出的划线或个人想法（仅书签时无法导出内容）。</p>
      </div>
    `;
    updateBookSelectionSummary();
    return;
  }

  $("chaptersContainer").innerHTML = chapters
    .map((ch) => {
      const notes = ch.notes || [];
      const allChecked = notes.length > 0 && notes.every((n) => state.bookSelectedIds.has(n.id));
      const notesHtml = notes
        .map((note) => {
          const checked = state.bookSelectedIds.has(note.id);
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
          const dateHtml = note.date ? `<span>${escapeHtml(note.date)}</span>` : "";

          return `
            <label class="note-item ${checked ? "is-checked" : ""}" data-note-id="${escapeHtml(note.id)}">
              <input type="checkbox" class="note-checkbox" data-note-id="${escapeHtml(note.id)}" ${checked ? "checked" : ""} />
              <div class="note-body">
                <div class="note-meta">
                  <span class="badge ${badgeCls}">${kindLabel}</span>
                  ${dateHtml}
                </div>
                <blockquote class="note-quote">${escapeHtml(note.text)}</blockquote>
                ${thoughtHtml}
              </div>
            </label>
          `;
        })
        .join("");

      return `
        <div class="card chapter-card" data-chapter-key="${escapeHtml(ch.chapterKey)}">
          <div class="chapter-header">
            <label class="chapter-toggle">
              <input type="checkbox" class="chapter-checkbox" data-chapter-key="${escapeHtml(ch.chapterKey)}" ${allChecked ? "checked" : ""} />
              <span>${escapeHtml(ch.title)}</span>
            </label>
            <span class="badge badge-neutral">${notes.length} 条</span>
          </div>
          <div class="note-list">${notesHtml}</div>
        </div>
      `;
    })
    .join("");

  updateBookSelectionSummary();
}

export function updateBookSelectionSummary() {
  let charCount = 0;
  state.bookSelectedIds.forEach((id) => {
    const note = state.bookNoteById.get(id);
    if (note) {
      charCount += (note.text || "").length + (note.thought || "").length;
    }
  });
  $("selectionSummary").textContent = `已选 ${state.bookSelectedIds.size} 条 · 约 ${charCount} 字`;
  evaluatePoolSufficiency("book");
}

export function getSelectedBookNotesArray() {
  const result = [];
  if (!state.bookData) return result;
  (state.bookData.chapters || []).forEach((ch) => {
    (ch.notes || []).forEach((note) => {
      if (state.bookSelectedIds.has(note.id)) {
        result.push(note);
      }
    });
  });
  return result;
}
