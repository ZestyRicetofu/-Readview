/** Reading & study mastery statistics dashboard + AI usage telemetry block. */

import { apiPost, getAuthPayload, hasWeReadAuthConfigured } from "../api.js";
import { CAT_LABELS, DIFFICULTY_LABELS, state } from "../state.js";
import { $, escapeHtml, formatLocalDate, renderSkeleton, sanitizeUrl, showAlert } from "../utils.js";
import { openSettingsModal, setView } from "./home.js";
import { applyDateRangeSelection, fetchDateNotes, fetchReadingCalendar } from "./review_date.js";

export async function enterStatsView() {
  setView("stats");
  switchStatsTab(state.statsTab || "reading");
  await fetchStatsOverview(state.statsMode);
}

export function switchStatsTab(tabKey = "reading") {
  const activeTab = tabKey === "quiz" ? "quiz" : "reading";
  state.statsTab = activeTab;
  const isQuiz = activeTab === "quiz";

  document.querySelectorAll(".stats-tab-btn").forEach((btn) => {
    const active = btn.dataset.statsTab === activeTab;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-selected", active ? "true" : "false");
  });

  $("statsReadingPanel").classList.toggle("hidden", isQuiz);
  $("statsQuizPanel").classList.toggle("hidden", !isQuiz);
  $("statsPeriodGroup").classList.toggle("hidden", isQuiz);

  if (state.statsData) {
    updateStatsHeaderSummary();
  }
}

function updateStatsHeaderSummary() {
  const data = state.statsData;
  if (!data) return;
  if (state.statsTab === "quiz") {
    const app = data.appUsage || {};
    const study = data.study || {};
    $("statsHeaderSummary").textContent =
      `书问 Readview 已陪伴 ${app.companionDays || 1} 天（累计活跃 ${app.activeDays || 1} 天）· 累计作答 ${study.totalAttempts || 0} 次 · 题库 ${study.totalQuestions || 0} 题`;
    return;
  }
  const connected = Boolean(data.wereadConnected && data.reading);
  const periodLabels = {
    weekly: "本周",
    monthly: "本月",
    annually: "今年",
    overall: "累计全部",
  };
  const periodName = periodLabels[state.statsMode] || "本月";
  $("statsHeaderSummary").textContent = connected
    ? `${periodName}阅读统计已同步 · 含书架藏书、阅读日历、时长趋势与阅读偏好`
    : "当前尚未连接微信读书 API，可切换「答题统计」查看本地答题与软件使用数据";
}

export async function fetchStatsOverview(mode = state.statsMode) {
  state.statsMode = mode || "monthly";
  document.querySelectorAll(".stats-period-btn").forEach((btn) => {
    btn.classList.toggle("is-active", btn.dataset.statsMode === state.statsMode);
  });

  const refreshBtn = $("refreshStatsBtn");
  if (refreshBtn) {
    refreshBtn.disabled = true;
    refreshBtn.textContent = "同步中…";
  }
  $("statsHeaderSummary").textContent = "正在汇总微信读书统计数据与本机温习记录…";
  if (!state.statsData) {
    if ($("statsKpiGrid")) $("statsKpiGrid").innerHTML = renderSkeleton("kpi", 4);
    if ($("statsLongestList")) $("statsLongestList").innerHTML = renderSkeleton("book-row", 3);
  }

  try {
    const data = await apiPost("/api/stats/overview", {
      ...getAuthPayload(),
      mode: state.statsMode,
      year: state.statsCalYear,
      month: state.statsCalMonth,
    });
    state.statsData = data;
    renderStatsOverview();
    if (data.reading?.upgradeInfo?.message) {
      showAlert(data.reading.upgradeInfo.message, "warning");
    }
  } catch (err) {
    $("statsHeaderSummary").textContent = `阅读统计加载失败：${err.message}`;
    if (!state.statsData) {
      if ($("statsKpiGrid")) $("statsKpiGrid").innerHTML = "";
      if ($("statsLongestList")) $("statsLongestList").innerHTML = "";
    }
    showAlert(err.message, "error");
  } finally {
    if (refreshBtn) {
      refreshBtn.disabled = false;
      refreshBtn.textContent = "刷新";
    }
  }
}

export async function fetchStatsCalendar(year, month) {
  state.statsCalYear = year;
  state.statsCalMonth = month;
  $("statsCalMonthLabel").textContent = `${year} 年 ${month} 月`;
  $("statsCalMonthSummary").textContent = "正在加载阅读日历…";
  try {
    const data = await apiPost("/api/weread/reading-calendar", {
      ...getAuthPayload(),
      year,
      month,
    });
    if (!state.statsData) {
      state.statsData = { wereadConnected: true, reading: { calendar: data }, study: null };
    } else if (state.statsData.reading) {
      state.statsData.reading.calendar = data;
    }
    renderStatsCalendar();
  } catch (err) {
    $("statsCalMonthSummary").textContent = `日历暂不可用：${err.message}`;
    $("statsCalDaysGrid").innerHTML = "";
  }
}

export function renderStatsCalendar() {
  const cal = state.statsData?.reading?.calendar;
  const year = state.statsCalYear;
  const month = state.statsCalMonth;
  $("statsCalMonthLabel").textContent = `${year} 年 ${month} 月`;

  if (!cal) {
    $("statsCalMonthSummary").textContent = state.statsData?.wereadConnected
      ? "暂无本月日历数据"
      : "配置微信读书 API 后显示每日阅读时长打点";
    $("statsCalDaysGrid").innerHTML = "";
    $("statsCalSelectedBar").classList.add("hidden");
    return;
  }

  $("statsCalMonthSummary").textContent =
    `本月有效阅读 ${cal.readDays || 0} 天 · 累计 ${cal.totalReadFormatted || "暂无时长"} · 自然日均 ${cal.dayAverageFormatted || "暂无时长"}`;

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

    const selectedCls = state.statsCalSelectedDate === dateStr ? "is-selected" : "";
    const todayCls = todayStr === dateStr ? "is-today" : "";
    cells.push(`
      <button type="button" class="cal-day-cell ${selectedCls} ${todayCls}" data-stats-cal-date="${escapeHtml(dateStr)}" title="${escapeHtml(dateStr + " · " + formatted)}">
        <span class="cal-day-num">${dayNum}</span>
        <span class="cal-dots-row" aria-hidden="true">${dotsHtml}</span>
      </button>
    `);
  }
  $("statsCalDaysGrid").innerHTML = cells.join("");

  const selBar = $("statsCalSelectedBar");
  if (state.statsCalSelectedDate && state.statsCalSelectedDate.startsWith(`${year}-${String(month).padStart(2, "0")}-`)) {
    const selInfo = daysMap[state.statsCalSelectedDate];
    $("statsCalSelectedText").textContent =
      `${state.statsCalSelectedDate} · 阅读时长：${selInfo ? selInfo.formatted : "暂无记录"}`;
    selBar.classList.remove("hidden");
  } else {
    selBar.classList.add("hidden");
  }
}

export async function jumpToDateFromStats(dateStr) {
  if (!dateStr) return;
  if (!hasWeReadAuthConfigured() && !state.readingSyncStatus.hasData) {
    openSettingsModal("api");
    return;
  }
  state.calendarYear = state.statsCalYear;
  state.calendarMonth = state.statsCalMonth;
  state.calendarSelectedDate = dateStr;
  setView("date");
  applyDateRangeSelection("custom");
  $("dateStartInput").value = dateStr;
  $("dateEndInput").value = dateStr;
  await Promise.all([
    fetchDateNotes(false),
    fetchReadingCalendar(state.calendarYear, state.calendarMonth),
  ]);
}

export function renderStatsOverview() {
  const data = state.statsData;
  if (!data) return;

  const reading = data.reading;
  const study = data.study || {};
  const aiUsage = data.aiUsage || state.aiUsage;
  const connected = Boolean(data.wereadConnected && reading);

  $("statsWeReadBanner").classList.toggle("hidden", connected);

  const periodLabels = {
    weekly: "本周",
    monthly: "本月",
    annually: "今年",
    overall: "累计全部",
  };
  const periodName = periodLabels[state.statsMode] || "本月";
  updateStatsHeaderSummary();

  const sSum = reading?.summary || {};
  const sShelf = reading?.shelf || {};
  let compareText = `有效阅读 ${sSum.readDays || 0} 天 · 日均 ${sSum.dayAverageFormatted || "暂无"}`;
  if (typeof sSum.compare === "number") {
    const pct = Math.round(Math.abs(sSum.compare) * 100);
    const dir = sSum.compare >= 0 ? `较上期 +${pct}%` : `较上期 -${pct}%`;
    compareText = `有效 ${sSum.readDays || 0} 天 · ${dir}`;
  }

  const kpis = [
    {
      label: `${periodName}阅读时长`,
      value: connected ? (sSum.totalReadFormatted || "暂无时长") : "待连接",
      sub: connected ? compareText : "配置微信读书 Key 后可见",
    },
    {
      label: "书架藏书总计",
      value: connected ? `${sShelf.totalItems || 0} 条` : "待连接",
      sub: connected
        ? `电子书 ${sShelf.ebookCount || 0} · 专辑 ${sShelf.albumCount || 0}${sShelf.hasMp ? " · 文章收藏 1" : ""}（已读完 ${sShelf.finishedCount || 0}）`
        : "包含电子书与有声专辑",
    },
    {
      label: "笔记与划线库",
      value: connected ? `${sShelf.totalNoteCount || 0} 条` : "待连接",
      sub: connected
        ? `分布在 ${sShelf.notebookBookCount || 0} 本有笔记书籍中`
        : "同步笔记本统计",
    },
    {
      label: "书问 Readview 温习掌握",
      value: (study.totalAttempts || 0) > 0 ? `${study.accuracyRate || 0}%` : "暂无作答",
      sub: `累计 ${study.totalQuestions || 0} 题 · 笔记覆盖率 ${study.noteCoverageRate || 0}% · 错题 ${study.wrongPoolCount || 0} · 收藏 ${study.favoriteQuestions || 0}`,
    },
  ];

  $("statsKpiGrid").innerHTML = kpis
    .map(
      (k) => `
      <div class="card stats-kpi-card">
        <span class="stats-kpi-label">${escapeHtml(k.label)}</span>
        <strong class="stats-kpi-value">${escapeHtml(k.value)}</strong>
        <span class="stats-kpi-sub">${escapeHtml(k.sub)}</span>
      </div>
    `
    )
    .join("");

  renderStatsCalendar();

  const trend = reading?.trendSeries || [];
  $("statsTrendTitle").textContent = `${periodName}阅读时长趋势`;
  if (!connected || !trend.length) {
    $("statsTrendChart").innerHTML = `<p class="muted small-text" style="margin:auto">暂无该周期的阅读时长序列数据。</p>`;
  } else {
    const maxSec = Math.max(1, ...trend.map((t) => Number(t.seconds || 0)));
    $("statsTrendChart").innerHTML = trend
      .map((pt, idx) => {
        const sec = Number(pt.seconds || 0);
        const pct = Math.round((sec / maxSec) * 100);
        const showLbl = trend.length <= 14 || idx % Math.ceil(trend.length / 10) === 0 || idx === trend.length - 1;
        return `
          <div class="stats-bar-col" title="${escapeHtml(pt.key + " · " + pt.formatted)}">
            <div class="stats-bar-track">
              <div class="stats-bar-fill ${sec <= 0 ? "is-zero" : ""}" style="height:${sec > 0 ? Math.max(4, pct) : 0}%"></div>
            </div>
            <span class="stats-bar-label">${showLbl ? escapeHtml(pt.label) : ""}</span>
          </div>
        `;
      })
      .join("");
  }

  const longest = reading?.readLongest || [];
  if (!connected || !longest.length) {
    $("statsLongestList").innerHTML = `<p class="muted small-text">当前周期暂无超过 5 分钟的书目阅读排行。</p>`;
  } else {
    $("statsLongestList").innerHTML = longest
      .map((item, idx) => {
        const coverUrl = sanitizeUrl(item.cover, ["http:", "https:"]);
        const firstChar = escapeHtml((item.title || "书").slice(0, 1));
        const coverHtml = coverUrl
          ? `<img class="date-book-cover" src="${escapeHtml(coverUrl)}" alt="" loading="lazy" />`
          : `<div class="date-book-placeholder">${firstChar}</div>`;
        const tagsHtml = (item.tags || [])
          .map((t) => `<span class="badge badge-amber">${escapeHtml(t)}</span>`)
          .join("");
        return `
          <div class="stats-longest-item">
            <span class="stats-rank-num">${idx + 1}</span>
            ${coverHtml}
            <div class="date-book-info">
              <div class="date-book-title" data-tooltip-full="${escapeHtml(item.title)}" data-tooltip-only-truncated="true">${escapeHtml(item.title)}</div>
              <div class="date-book-sub">
                <span>${escapeHtml(item.author || (item.isAlbum ? "有声专辑" : "电子书"))}</span>
                ${item.isAlbum ? `<span class="badge badge-neutral">有声</span>` : ""}
                ${tagsHtml}
              </div>
            </div>
            <span class="badge badge-green">${escapeHtml(item.readFormatted)}</span>
          </div>
        `;
      })
      .join("");
  }

  const prefs = reading?.preferences || {};
  const blocks = [];

  if (connected && (prefs.preferCategories || []).length > 0) {
    const cats = prefs.preferCategories.slice(0, 5);
    const maxCatSec = Math.max(1, ...cats.map((c) => Number(c.readingSeconds || 0)));
    const rows = cats
      .map((c) => {
        const pct = Math.max(6, Math.round((Number(c.readingSeconds || 0) / maxCatSec) * 100));
        return `
          <div class="stats-pref-row">
            <div class="stats-pref-meta">
              <span>${escapeHtml(c.categoryTitle)}（${c.readingCount || 0}本）</span>
              <strong class="muted">${escapeHtml(c.readingFormatted)}</strong>
            </div>
            <div class="stats-pref-track"><div class="stats-pref-fill" style="width:${pct}%"></div></div>
          </div>
        `;
      })
      .join("");
    blocks.push(`
      <div>
        <div class="stats-subblock-title">
          <span>偏好阅读分类</span>
          <span class="muted small-text">${escapeHtml(prefs.preferCategoryWord || "")}</span>
        </div>
        <div class="stats-pref-bars">${rows}</div>
      </div>
    `);
  }

  if (connected && (prefs.preferTimeSlots || []).length > 0) {
    const slots = prefs.preferTimeSlots;
    const maxHourSec = Math.max(1, ...slots.map((s) => Number(s.seconds || 0)));
    const cols = slots
      .map((s, idx) => {
        const sec = Number(s.seconds || 0);
        const pct = sec > 0 ? Math.max(8, Math.round((sec / maxHourSec) * 100)) : 4;
        const lbl = idx % 6 === 0 ? `${s.hour}` : "";
        return `
          <div class="stats-hour-col" title="${escapeHtml(s.label + " · " + s.formatted)}">
            <div class="stats-hour-bar" style="height:${pct}%"></div>
            <span class="stats-hour-lbl">${lbl}</span>
          </div>
        `;
      })
      .join("");
    blocks.push(`
      <div>
        <div class="stats-subblock-title">
          <span>24 小时阅读时段（6:00 起）</span>
          <span class="muted small-text">${escapeHtml(prefs.preferTimeWord || "")}</span>
        </div>
        <div class="stats-hourly-chart">${cols}</div>
      </div>
    `);
  }

  if (connected && (prefs.preferAuthors || []).length > 0) {
    const chips = prefs.preferAuthors
      .slice(0, 8)
      .map((a) => {
        const metaText = `${a.count}本${a.readTime ? " · " + escapeHtml(a.readTime) : ""}`;
        return `
          <div
            class="stats-author-card"
            data-tooltip-full="${escapeHtml(a.name)}"
            data-tooltip-sub="${a.count} 本${a.readTime ? " · 阅读 " + escapeHtml(a.readTime) : ""}"
            data-tooltip-only-truncated="true"
            data-tooltip-target=".stats-author-name"
          >
            <span class="stats-author-name">${escapeHtml(a.name)}</span>
            <span class="stats-author-meta">${metaText}</span>
          </div>
        `;
      })
      .join("");
    blocks.push(`
      <div>
        <div class="stats-subblock-title"><span>偏好作者</span></div>
        <div class="stats-author-chips">${chips}</div>
      </div>
    `);
  }

  if (!blocks.length) {
    blocks.push(
      `<p class="muted small-text" style="margin:0">连接微信读书 API 后将展示偏好阅读分类、24 小时阅读时段与偏好作者；本地答题与软件使用足迹可在「答题统计」标签页查看。</p>`
    );
  }

  $("statsInsightsContent").innerHTML = blocks.join("");
  renderQuizStatsPanel();
}

function renderQuizStatsPanel() {
  const data = state.statsData;
  if (!data) return;

  const study = data.study || {};
  const app = data.appUsage || {};
  const aiUsage = data.aiUsage || state.aiUsage;

  // 1. Software usage footprint strip
  const firstDate = app.firstUsedDate || "今天";
  $("statsAppFirstDateBadge").textContent = `首次使用：${firstDate}`;
  $("statsAppUsageSub").textContent =
    `累计启动 ${app.launchCount || 1} 次 · 同步微信读书 ${app.syncCount || 0} 次 · 本地沉淀 ${app.localBookCount || 0} 本书 / ${app.localNoteCount || 0} 条笔记`;

  const appMetrics = [
    {
      label: "陪伴天数",
      value: `${app.companionDays || 1} 天`,
      sub: `始于 ${firstDate}`,
    },
    {
      label: "累计使用天数",
      value: `${app.activeDays || 1} 天`,
      sub: "打开或使用软件的自然日",
    },
    {
      label: "连续使用",
      value: `${app.currentStreakDays || 0} 天`,
      sub: `最长连续 ${app.longestStreakDays || 0} 天`,
    },
    {
      label: "启动次数",
      value: `${app.launchCount || 1} 次`,
      sub: `同步数据 ${app.syncCount || 0} 次`,
    },
    {
      label: "本地笔记沉淀",
      value: `${app.localNoteCount || 0} 条`,
      sub: `覆盖 ${app.localBookCount || 0} 本书 · ${app.schemeCount || 0} 套方案`,
    },
  ];

  $("statsAppUsageGrid").innerHTML = appMetrics
    .map(
      (m) => `
      <div class="stats-app-metric">
        <span class="stats-app-metric-label">${escapeHtml(m.label)}</span>
        <strong class="stats-app-metric-value">${escapeHtml(m.value)}</strong>
        <span class="stats-app-metric-sub">${escapeHtml(m.sub)}</span>
      </div>
    `
    )
    .join("");

  // 2. Core quiz KPIs
  const totalAttempts = Number(study.totalAttempts || 0);
  const quizKpis = [
    {
      label: "累计作答次数",
      value: `${totalAttempts} 次`,
      sub: `共 ${study.totalSessions || 0} 轮测验 · 答题活跃 ${study.studyActiveDays || 0} 天`,
    },
    {
      label: "综合正确率",
      value: totalAttempts > 0 ? `${study.accuracyRate || 0}%` : "暂无作答",
      sub:
        totalAttempts > 0
          ? `平均分 ${Number(study.avgScore || 0).toFixed(1)} · 满分 ${study.fullScoreAttempts || 0} / 未满分 ${study.wrongAttempts || 0}`
          : "完成任意测验后自动统计",
    },
    {
      label: "本地题库沉淀",
      value: `${study.totalQuestions || 0} 题`,
      sub: `笔记覆盖率 ${study.noteCoverageRate || 0}% · 收藏 ${study.favoriteQuestions || 0} · 错题池 ${study.wrongPoolCount || 0}`,
    },
    {
      label: "连续答题天数",
      value: `${study.studyStreakDays || 0} 天`,
      sub: `最长连续 ${study.studyLongestStreakDays || 0} 天 · 申诉 ${study.appealCount || 0} 次`,
    },
  ];

  $("statsQuizKpiGrid").innerHTML = quizKpis
    .map(
      (k) => `
      <div class="card stats-kpi-card">
        <span class="stats-kpi-label">${escapeHtml(k.label)}</span>
        <strong class="stats-kpi-value">${escapeHtml(k.value)}</strong>
        <span class="stats-kpi-sub">${escapeHtml(k.sub)}</span>
      </div>
    `
    )
    .join("");

  // 3. 14-day quiz trend chart
  const trend = study.dailyTrend || [];
  const total14 = trend.reduce((acc, item) => acc + Number(item.attempts || 0), 0);
  const active14 = trend.filter((item) => Number(item.attempts || 0) > 0).length;
  $("statsQuizTrendSub").textContent =
    total14 > 0
      ? `近 14 天共作答 ${total14} 次（活跃 ${active14} 天），悬停柱条查看当日正确率与均分`
      : "近 14 天暂无答题记录，开始一轮温习后将自动生成趋势曲线";

  if (!trend.length) {
    $("statsQuizTrendChart").innerHTML = `<p class="muted small-text" style="margin:auto">暂无近 14 天答题趋势数据。</p>`;
  } else {
    const maxCnt = Math.max(1, ...trend.map((t) => Number(t.attempts || 0)));
    $("statsQuizTrendChart").innerHTML = trend
      .map((pt, idx) => {
        const cnt = Number(pt.attempts || 0);
        const pct = Math.round((cnt / maxCnt) * 100);
        const showLbl = idx % 2 === 0 || idx === trend.length - 1;
        const tip = cnt > 0
          ? `${pt.date} · 作答 ${cnt} 次 · 正确率 ${pt.accuracyRate || 0}% · 均分 ${Number(pt.avgScore || 0).toFixed(1)}`
          : `${pt.date} · 暂无作答`;
        return `
          <div class="stats-bar-col" title="${escapeHtml(tip)}">
            <div class="stats-bar-track">
              <div class="stats-bar-fill is-quiz ${cnt <= 0 ? "is-zero" : ""}" style="height:${cnt > 0 ? Math.max(6, pct) : 0}%"></div>
            </div>
            <span class="stats-bar-label">${showLbl ? escapeHtml(pt.label) : ""}</span>
          </div>
        `;
      })
      .join("");
  }

  // 4. Category, difficulty & AI usage breakdown
  const breakdownBlocks = [];

  const catBreakdown = study.categoryBreakdown || {};
  const catRows = ["choice", "true_false", "fill_blank", "qa"]
    .map((cat) => {
      const c = catBreakdown[cat] || {};
      const tries = Number(c.correctCount || 0) + Number(c.wrongCount || 0);
      const accText = tries > 0 ? `正确率 ${c.accuracyRate}% · 均分 ${Number(c.avgScore || 0).toFixed(1)}` : "暂无作答";
      const pct = tries > 0 ? Number(c.accuracyRate || 0) : 0;
      return `
        <div class="stats-pref-row">
          <div class="stats-pref-meta">
            <span>${CAT_LABELS[cat]}（题库 ${c.total || 0} 题）</span>
            <strong class="muted">${accText}</strong>
          </div>
          <div class="stats-pref-track"><div class="stats-pref-fill" style="width:${pct}%"></div></div>
        </div>
      `;
    })
    .join("");
  breakdownBlocks.push(`
    <div>
      <div class="stats-subblock-title">
        <span>按题型掌握度</span>
        <span class="muted small-text">有效 ${study.totalQuestions || 0} · 作废 ${study.voidedQuestions || 0}</span>
      </div>
      <div class="stats-pref-bars">${catRows}</div>
    </div>
  `);

  const diffBreakdown = study.difficultyBreakdown || {};
  const diffRows = ["basic", "medium", "deep"]
    .map((dKey) => {
      const d = diffBreakdown[dKey] || {};
      const tries = Number(d.correctCount || 0) + Number(d.wrongCount || 0);
      const accText = tries > 0 ? `正确率 ${d.accuracyRate}% · 均分 ${Number(d.avgScore || 0).toFixed(1)}` : "暂无作答";
      const pct = tries > 0 ? Number(d.accuracyRate || 0) : 0;
      return `
        <div class="stats-pref-row">
          <div class="stats-pref-meta">
            <span>${DIFFICULTY_LABELS[dKey] || dKey}（${d.total || 0} 题）</span>
            <strong class="muted">${accText}</strong>
          </div>
          <div class="stats-pref-track"><div class="stats-pref-fill is-diff" style="width:${pct}%"></div></div>
        </div>
      `;
    })
    .join("");
  breakdownBlocks.push(`
    <div>
      <div class="stats-subblock-title">
        <span>按难度表现</span>
        <span class="muted small-text">基础回顾 / 理解应用 / 深度思辨</span>
      </div>
      <div class="stats-pref-bars">${diffRows}</div>
    </div>
  `);

  if (aiUsage) {
    const win = aiUsage.window || {};
    const today = aiUsage.today || {};
    breakdownBlocks.push(`
      <div>
        <div class="stats-subblock-title">
          <span>AI 调用与估算用量（近 ${aiUsage.windowDays || 30} 天）</span>
          <span class="muted small-text">今日实调 ${today.realCalls || 0} 次 · ${(today.realTokens || 0).toLocaleString()} tokens</span>
        </div>
        <p class="muted small-text" style="margin:0">
          总调用 ${win.calls || 0} 次（演示 ${win.mockCalls || 0} 次）· 累计 ${(win.totalTokens || 0).toLocaleString()} tokens · 估算花费 $${Number(win.estimatedCostUsd || 0).toFixed(4)}
        </p>
      </div>
    `);
  }

  $("statsQuizBreakdownContent").innerHTML = breakdownBlocks.join("");

  // 5. Top reviewed books
  const topBooks = study.topReviewedBooks || [];
  if (!topBooks.length) {
    $("statsQuizBooksList").innerHTML = `<p class="muted small-text">暂无书籍答题记录，完成测验后将按书目展示作答与正确率排行。</p>`;
  } else {
    $("statsQuizBooksList").innerHTML = topBooks
      .map((item, idx) => {
        const att = Number(item.attemptCount || 0);
        const accBadge = att > 0
          ? `<span class="badge ${item.accuracyRate >= 80 ? "badge-green" : "badge-amber"}">正确率 ${item.accuracyRate}%</span>`
          : `<span class="badge badge-neutral">未作答</span>`;
        const wrongBadge = Number(item.wrongPoolCount || 0) > 0
          ? `<span class="badge badge-neutral">错题 ${item.wrongPoolCount}</span>`
          : "";
        return `
          <div class="stats-longest-item">
            <span class="stats-rank-num">${idx + 1}</span>
            <div class="date-book-info">
              <div class="date-book-title" data-tooltip-full="${escapeHtml(item.bookTitle)}" data-tooltip-only-truncated="true">${escapeHtml(item.bookTitle)}</div>
              <div class="date-book-sub">
                <span>题库 ${item.questionCount || 0} 题 · 作答 ${att} 次${att > 0 ? ` · 均分 ${Number(item.avgScore || 0).toFixed(1)}` : ""}</span>
              </div>
            </div>
            <div class="stats-book-badges">${wrongBadge}${accBadge}</div>
          </div>
        `;
      })
      .join("");
  }

  // 6. Recent quiz sessions
  const sessions = study.recentSessions || [];
  const sourceLabels = { book: "按书目", date: "按日期", topic: "按主题" };
  if (!sessions.length) {
    $("statsQuizSessionsList").innerHTML = `<p class="muted small-text">暂无历史测验记录，开始你的第一轮温习吧。</p>`;
  } else {
    $("statsQuizSessionsList").innerHTML = sessions
      .map((s) => {
        const srcText = sourceLabels[s.sourceMode] || s.sourceMode || "温习";
        const diffText = DIFFICULTY_LABELS[s.difficulty] || s.difficulty || "";
        const scoreBadge = s.attemptCount > 0
          ? `<span class="badge ${s.avgScore >= 80 ? "badge-green" : "badge-amber"}">均分 ${Number(s.avgScore || 0).toFixed(1)} · ${s.accuracyRate}%</span>`
          : `<span class="badge badge-neutral">未作答</span>`;
        return `
          <div class="stats-session-item">
            <div class="stats-session-main">
              <div class="stats-session-title">
                <strong>${escapeHtml(s.schemeName)}</strong>
                <span class="badge badge-neutral">${escapeHtml(srcText)}</span>
                ${diffText ? `<span class="badge badge-neutral">${escapeHtml(diffText)}</span>` : ""}
                ${s.isMock ? `<span class="badge badge-amber">演示</span>` : ""}
              </div>
              <div class="small-text muted">
                ${escapeHtml(s.date || "")} · 完成 ${s.answeredQuestions || 0} / ${s.totalQuestions || 0} 题
              </div>
            </div>
            ${scoreBadge}
          </div>
        `;
      })
      .join("");
  }
}
