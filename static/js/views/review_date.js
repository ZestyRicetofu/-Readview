/** Date-based review view and synchronized reading calendar widget. */

import { apiPost, getAuthPayload, hasWeReadAuthConfigured } from "../api.js";
import { evaluatePoolSufficiency, refreshPoolStats } from "../builder.js";
import { hooks, state } from "../state.js";
import { $, clearAlert, computeRangeStrings, escapeHtml, formatLocalDate, renderSkeleton, sanitizeUrl, showAlert } from "../utils.js";
import { openSettingsModal, setView } from "./home.js";
import { illuSvg } from "../icons.js";

export async function enterDateReview() {
  if (!hasWeReadAuthConfigured() && !state.readingSyncStatus.hasData) {
    state.pendingModeAfterApi = "date";
    openSettingsModal("api");
    showAlert("请先配置微信读书 API Key，再进入按日期温习。", "info", "apiModalAlert");
    return;
  }
  setView("date");
  const defaultRange = String(state.prefs.defaultDateDays || "7");
  if (!state.dateData) {
    applyDateRangeSelection(defaultRange);
    await Promise.all([
      fetchDateNotes(defaultRange === "all"),
      fetchReadingCalendar(state.calendarYear, state.calendarMonth),
    ]);
  } else {
    await Promise.all([
      refreshPoolStats("date"),
      state.calendarData ? Promise.resolve() : fetchReadingCalendar(state.calendarYear, state.calendarMonth),
    ]);
  }
}

export function applyDateRangeSelection(rangeKey) {
  state.dateRangeMode = rangeKey;
  document.querySelectorAll(".range-chip").forEach((btn) => {
    btn.classList.toggle("is-active", btn.dataset.range === String(rangeKey));
  });

  const isCustom = rangeKey === "custom";
  $("customDateRow")?.classList.toggle("hidden", !isCustom);

  if (rangeKey === "all") {
    const today = formatLocalDate(new Date());
    $("dateStartInput").value = "1970-01-01";
    $("dateEndInput").value = today;
    renderReadingCalendar();
    return;
  }
  if (!isCustom) {
    const days = Number(rangeKey || 7);
    const { startDate, endDate } = computeRangeStrings(days);
    $("dateStartInput").value = startDate;
    $("dateEndInput").value = endDate;
  }
  renderReadingCalendar();
}

export function getActiveDateHighlightRange() {
  if (state.dateRangeMode === "all") {
    return { all: true, startDate: "", endDate: "" };
  }
  const startDate = $("dateStartInput")?.value.trim() || "";
  const endDate = $("dateEndInput")?.value.trim() || "";
  if (!startDate || !endDate) {
    return { all: false, startDate: "", endDate: "" };
  }
  return startDate <= endDate
    ? { all: false, startDate, endDate }
    : { all: false, startDate: endDate, endDate: startDate };
}

export async function fetchReadingCalendar(year, month) {
  state.calendarYear = year;
  state.calendarMonth = month;
  $("calMonthLabel").textContent = `${year} 年 ${month} 月`;
  $("calendarMonthSummary").textContent = "正在加载阅读日历…";

  try {
    const data = await apiPost("/api/weread/reading-calendar", {
      ...getAuthPayload(),
      year,
      month,
    });
    state.calendarData = data;
    renderReadingCalendar();
  } catch (err) {
    $("calendarMonthSummary").textContent = `日历暂不可用：${err.message}`;
    $("calDaysGrid").innerHTML = "";
  }
}

export function renderReadingCalendar() {
  const year = state.calendarYear;
  const month = state.calendarMonth;
  if ($("calMonthLabel")) $("calMonthLabel").textContent = `${year} 年 ${month} 月`;

  const cal = state.calendarData;
  if (!cal) return;

  $("calendarMonthSummary").textContent =
    `本月有效阅读 ${cal.readDays || 0} 天 · 累计 ${cal.totalReadFormatted || "暂无时长"}`;

  const firstDay = new Date(year, month - 1, 1);
  const totalDays = new Date(year, month, 0).getDate();
  const startOffset = (firstDay.getDay() + 6) % 7;
  const todayStr = formatLocalDate(new Date());
  const daysMap = cal.days || {};

  const cells = [];
  for (let i = 0; i < startOffset; i += 1) {
    cells.push(`<div class="cal-day-spacer" aria-hidden="true"></div>`);
  }

  for (let dayNum = 1; dayNum <= totalDays; dayNum += 1) {
    const dateStr = `${year}-${String(month).padStart(2, "0")}-${String(dayNum).padStart(2, "0")}`;
    const info = daysMap[dateStr];
    const level = info ? Number(info.level || 0) : 0;
    const formatted = info ? info.formatted : "无阅读记录";

    let dotsHtml = "";
    if (level === 1) dotsHtml = `<i class="cal-dot level-1"></i>`;
    else if (level === 2) dotsHtml = `<i class="cal-dot level-2"></i><i class="cal-dot level-2"></i>`;
    else if (level === 3) dotsHtml = `<i class="cal-dot level-3"></i><i class="cal-dot level-3"></i><i class="cal-dot level-3"></i>`;
    else if (level >= 4) dotsHtml = `<i class="cal-dot level-4"></i><i class="cal-dot level-4"></i><i class="cal-dot level-4"></i>`;

    const selectedCls = state.calendarSelectedDate === dateStr ? "is-selected" : "";
    const activeRange = getActiveDateHighlightRange();
    const inRange =
      activeRange.all ||
      (activeRange.startDate &&
        activeRange.endDate &&
        dateStr >= activeRange.startDate &&
        dateStr <= activeRange.endDate);
    const isRangeStart = !activeRange.all && activeRange.startDate === dateStr;
    const isRangeEnd = !activeRange.all && activeRange.endDate === dateStr;
    const rangeCls = [
      inRange ? "is-in-range" : "",
      isRangeStart ? "is-range-start" : "",
      isRangeEnd ? "is-range-end" : "",
    ]
      .filter(Boolean)
      .join(" ");
    const todayCls = todayStr === dateStr ? "is-today" : "";
    const tip = `${dateStr} · ${formatted}`;

    cells.push(`
      <button
        type="button"
        class="cal-day-cell ${rangeCls} ${selectedCls} ${todayCls}"
        data-cal-date="${escapeHtml(dateStr)}"
        title="${escapeHtml(tip)}"
      >
        <span class="cal-day-num">${dayNum}</span>
        <span class="cal-dots-row" aria-hidden="true">${dotsHtml}</span>
      </button>
    `);
  }

  $("calDaysGrid").innerHTML = cells.join("");
}

export async function fetchDateNotes(allNotes = false) {
  clearAlert();
  const startDate = $("dateStartInput").value.trim();
  const endDate = $("dateEndInput").value.trim();
  if (!allNotes && (!startDate || !endDate)) {
    showAlert("请选择完整的开始和结束日期。", "warning");
    return;
  }

  const queryBtn = $("queryDateNotesBtn");
  queryBtn.disabled = true;
  queryBtn.textContent = "查询中…";
  $("dateBooksList").innerHTML = renderSkeleton("book-row", 3);
  $("dateNotesContainer").innerHTML = renderSkeleton("note-card", 2);

  try {
    const data = await apiPost("/api/weread/notes-by-date", {
      ...getAuthPayload(),
      startDate,
      endDate,
      allNotes,
    });
    state.dateData = data;
    state.dateSelectedBookFilter = null;
    state.dateNoteById.clear();
    state.dateSelectedIds.clear();

    const allItems = [];
    (data.days || []).forEach((day) => {
      (day.notes || []).forEach((note) => {
        state.dateNoteById.set(note.id, note);
        allItems.push(note);
      });
    });

    allItems.slice(0, 10).forEach((n) => state.dateSelectedIds.add(n.id));
    renderDateBooks();
    renderDateNotes();
    hooks.loadReadingSyncStatus();
    await refreshPoolStats("date");
    if (data.upgradeInfo?.message) {
      showAlert(data.upgradeInfo.message, "warning");
    }
  } catch (err) {
    $("dateBooksList").innerHTML = "";
    $("dateNotesContainer").innerHTML = "";
    showAlert(err.message, "error");
  } finally {
    queryBtn.disabled = false;
    queryBtn.textContent = "查询";
  }
}

export function renderDateBooks() {
  const data = state.dateData;
  if (!data) return;
  const rawBooks = [...(data.books || [])];

  rawBooks.sort((a, b) => {
    return (
      (b.readTimeSeconds || 0) - (a.readTimeSeconds || 0) ||
      (b.noteCountInRange || 0) - (a.noteCountInRange || 0)
    );
  });

  $("dateBooksCountText").textContent = rawBooks.length
    ? `共 ${rawBooks.length} 本`
    : "当前区间暂无阅读记录";

  const filterBar = $("dateBookFilterBar");
  if (state.dateSelectedBookFilter) {
    const matchedBook = rawBooks.find((b) => b.bookId === state.dateSelectedBookFilter);
    $("dateBookFilterName").textContent = matchedBook ? `《${matchedBook.title}》` : "已选书籍";
    filterBar.classList.remove("hidden");
  } else {
    filterBar.classList.add("hidden");
  }

  if (!rawBooks.length) {
    $("dateBooksList").innerHTML = `<div class="date-books-empty">当前时间范围内暂无读书记录。</div>`;
    return;
  }

  $("dateBooksList").innerHTML = rawBooks
    .map((book) => {
      const selected = state.dateSelectedBookFilter === book.bookId ? "is-selected" : "";
      const coverUrl = sanitizeUrl(book.cover, ["http:", "https:"]);
      const firstChar = escapeHtml((book.title || "书").slice(0, 1));
      const coverHtml = coverUrl
        ? `<img class="date-book-cover" src="${escapeHtml(coverUrl)}" alt="" loading="lazy" />`
        : `<div class="date-book-placeholder">${firstChar}</div>`;
      const timeLabel = book.readTimeSeconds > 0 ? book.readTimeFormatted : "暂无时长";

      return `
        <button type="button" class="date-book-item ${selected}" data-date-book-id="${escapeHtml(book.bookId)}">
          ${coverHtml}
          <div class="date-book-info">
            <div class="date-book-title" data-tooltip-full="${escapeHtml(book.title)}" data-tooltip-only-truncated="true">${escapeHtml(book.title)}</div>
            <div class="date-book-author" data-tooltip-full="${escapeHtml(book.author || "未知作者")}" data-tooltip-only-truncated="true">${escapeHtml(book.author || "未知作者")}</div>
          </div>
          <div class="date-book-metrics">
            <span class="badge badge-green">${escapeHtml(timeLabel)}</span>
          </div>
        </button>
      `;
    })
    .join("");
}

export function getVisibleDateDays() {
  const rawDays = state.dateData?.days || [];
  const filterBid = state.dateSelectedBookFilter;
  if (!filterBid) return rawDays;
  return rawDays
    .map((day) => ({
      date: day.date,
      notes: (day.notes || []).filter((n) => n.bookId === filterBid),
    }))
    .filter((day) => day.notes.length > 0);
}

export function renderDateNotes() {
  const data = state.dateData;
  if (!data) return;

  const rangeText = data.allNotes ? "全部笔记" : `${data.startDate} 至 ${data.endDate}`;
  const truncTip = data.truncated ? `（已扫描最近活跃的 ${data.scannedBooks} 本书）` : "";
  $("dateQuerySummary").textContent =
    `${rangeText} · 共扫描 ${data.scannedBooks} 本书，命中 ${data.totalNoteCount} 条笔记${truncTip}`;

  const days = getVisibleDateDays();
  const hasNotes = days.length > 0;
  $("dateToolbarWrap").classList.toggle("hidden", !hasNotes);
  $("dateQuizBar").classList.remove("hidden");

  if (!hasNotes) {
    $("dateNotesContainer").innerHTML = `
      <div class="card empty-panel">
        <div class="empty-icon" aria-hidden="true">${illuSvg("illu-empty-calendar")}</div>
        <h3>${escapeHtml(rangeText)} 暂无匹配笔记</h3>
        <p class="muted">可扩大时间范围，或从历史错题与收藏中出题。</p>
        <div class="completion-actions">
          <button type="button" class="btn-ghost btn-small quick-expand-btn" data-range="30">查看最近 30 天</button>
          <button type="button" class="btn-primary btn-small quick-expand-btn" data-range="all">查看全部笔记</button>
        </div>
      </div>
    `;
    updateDateSelectionSummary();
    return;
  }

  $("dateNotesContainer").innerHTML = days
    .map((day) => {
      const notes = day.notes || [];
      const allChecked = notes.length > 0 && notes.every((n) => state.dateSelectedIds.has(n.id));
      const notesHtml = notes
        .map((note) => {
          const checked = state.dateSelectedIds.has(note.id);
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

          return `
            <label class="note-item ${checked ? "is-checked" : ""}" data-note-id="${escapeHtml(note.id)}">
              <input type="checkbox" class="date-note-checkbox" data-note-id="${escapeHtml(note.id)}" ${checked ? "checked" : ""} />
              <div class="note-body">
                <div class="note-meta">
                  <span class="badge ${badgeCls}">${kindLabel}</span>
                  <span class="badge badge-neutral">《${escapeHtml(note.bookTitle || "未知书籍")}》</span>
                  ${chapterText}
                </div>
                <blockquote class="note-quote">${escapeHtml(note.text)}</blockquote>
                ${thoughtHtml}
              </div>
            </label>
          `;
        })
        .join("");

      return `
        <div class="card chapter-card" data-date-group="${escapeHtml(day.date)}">
          <div class="chapter-header">
            <label class="chapter-toggle">
              <input type="checkbox" class="date-group-checkbox" data-date-group="${escapeHtml(day.date)}" ${allChecked ? "checked" : ""} />
              <span>${escapeHtml(day.date)}</span>
            </label>
            <span class="badge badge-neutral">${notes.length} 条</span>
          </div>
          <div class="note-list">${notesHtml}</div>
        </div>
      `;
    })
    .join("");

  updateDateSelectionSummary();
}

export function updateDateSelectionSummary() {
  let charCount = 0;
  state.dateSelectedIds.forEach((id) => {
    const note = state.dateNoteById.get(id);
    if (note) {
      charCount += (note.text || "").length + (note.thought || "").length;
    }
  });
  $("dateSelectionSummary").textContent = `已选 ${state.dateSelectedIds.size} 条 · 约 ${charCount} 字`;
  evaluatePoolSufficiency("date");
}

export function getSelectedDateNotesArray() {
  const result = [];
  if (!state.dateData) return result;
  (state.dateData.days || []).forEach((day) => {
    (day.notes || []).forEach((note) => {
      if (state.dateSelectedIds.has(note.id)) {
        result.push(note);
      }
    });
  });
  return result;
}
