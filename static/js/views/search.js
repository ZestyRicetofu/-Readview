/** WeRead store search view (`/store/search` V3) and book detail modal (`/book/info`). */

import { apiPost, getAuthPayload, hasWeReadAuthConfigured } from "../api.js";
import { state } from "../state.js";
import { $, clearAlert, closeModal, escapeHtml, openModal, renderSkeleton, sanitizeUrl, showAlert } from "../utils.js";
import { openSettingsModal, setView } from "./home.js";
import { fetchSimilarRecommendations } from "./recommend.js";
import { illuSvg } from "../icons.js";

const SEARCH_HISTORY_KEY = "readview_search_history_v1";
const MAX_HISTORY_ITEMS = 8;

const SCOPE_LABELS = {
  0: "全部",
  10: "电子书",
  16: "网文小说",
  14: "微信听书",
  6: "作者",
  12: "全文",
  13: "书单",
  2: "公众号",
  4: "文章",
};

function loadSearchHistory() {
  try {
    const raw = localStorage.getItem(SEARCH_HISTORY_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed)
      ? parsed.map((x) => String(x || "").trim()).filter(Boolean).slice(0, MAX_HISTORY_ITEMS)
      : [];
  } catch {
    return [];
  }
}

function saveSearchHistoryItem(keyword) {
  const kw = String(keyword || "").trim();
  if (!kw) return;
  try {
    const prev = loadSearchHistory().filter((item) => item !== kw);
    const next = [kw, ...prev].slice(0, MAX_HISTORY_ITEMS);
    localStorage.setItem(SEARCH_HISTORY_KEY, JSON.stringify(next));
  } catch {
    // Ignore storage quota errors
  }
}

export function clearSearchHistory() {
  try {
    localStorage.removeItem(SEARCH_HISTORY_KEY);
  } catch {
    // Ignore storage errors
  }
  renderSearchHistory();
}

export function renderSearchHistory() {
  const row = $("searchHistoryRow");
  const chips = $("searchHistoryChips");
  if (!row || !chips) return;
  const items = loadSearchHistory();
  if (!items.length) {
    row.classList.add("hidden");
    chips.innerHTML = "";
    return;
  }
  row.classList.remove("hidden");
  chips.innerHTML = items
    .map(
      (kw) =>
        `<button type="button" class="search-history-chip" data-history-keyword="${escapeHtml(kw)}">${escapeHtml(kw)}</button>`
    )
    .join("");
}

function syncSearchClearBtn() {
  const input = $("storeSearchInput");
  const btn = $("storeSearchClearBtn");
  if (!input || !btn) return;
  btn.classList.toggle("is-empty", !input.value);
}

function formatRating(item) {
  const val = Number(item?.newRating || 0);
  if (val <= 0) return "";
  const pct = val > 10 ? val.toFixed(0) : val.toFixed(1);
  return item.ratingTitle ? `${pct}% · ${item.ratingTitle}` : `${pct}%`;
}

function formatReadingCount(count) {
  const num = Number(count || 0);
  if (num <= 0) return "";
  if (num >= 10000) return `${(num / 10000).toFixed(1)} 万人在读`;
  return `${num.toLocaleString()} 人在读`;
}

function formatWordCount(count) {
  const num = Number(count || 0);
  if (num <= 0) return "";
  if (num >= 10000) return `${(num / 10000).toFixed(1)} 万字`;
  return `${num.toLocaleString()} 字`;
}

function syncScopeTabsUi() {
  const activeScope = Number(state.search.scope);
  document.querySelectorAll(".search-scope-tab").forEach((btn) => {
    const active = Number(btn.dataset.searchScope) === activeScope;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-selected", active ? "true" : "false");
  });
}

export async function enterSearchView() {
  if (!hasWeReadAuthConfigured()) {
    state.pendingModeAfterApi = "search";
    openSettingsModal("api");
    showAlert("请先配置微信读书 API Key。", "info", "apiModalAlert");
    return;
  }
  setView("search");
  syncScopeTabsUi();
  syncSearchClearBtn();
  renderSearchHistory();
  if (!state.search.hasSearched) {
    renderSearchEmptyState();
    window.setTimeout(() => $("storeSearchInput")?.focus(), 40);
  } else {
    renderSearchResults();
  }
}

export async function setSearchScope(scope) {
  const num = Number(scope);
  if (!Number.isFinite(num)) return;
  if (state.search.scope === num && state.search.hasSearched) return;
  state.search.scope = num;
  syncScopeTabsUi();
  const currentKw = ($("storeSearchInput")?.value || state.search.keyword || "").trim();
  if (currentKw) {
    state.search.keyword = currentKw;
    await runStoreSearch(false);
  }
}

function countLoadedItems(groups) {
  return (groups || []).reduce((acc, g) => acc + (g.items || []).length, 0);
}

function itemDedupeKey(item) {
  return item.bookId ? `b:${item.bookId}` : `g:${item.title}:${item.author}:${item.searchIdx}`;
}

export async function runStoreSearch(append = false) {
  const inputEl = $("storeSearchInput");
  const keyword = (append ? state.search.keyword : (inputEl?.value ?? state.search.keyword) || "").trim();
  syncSearchClearBtn();
  if (!keyword) {
    if (inputEl) inputEl.focus();
    return;
  }
  if (!hasWeReadAuthConfigured()) {
    state.pendingModeAfterApi = "search";
    openSettingsModal("api");
    showAlert("请先配置微信读书 API Key。", "info", "apiModalAlert");
    return;
  }

  const s = state.search;
  if (s.loading) return;
  clearAlert();
  s.loading = true;
  s.keyword = keyword;
  if (inputEl && inputEl.value !== keyword) {
    inputEl.value = keyword;
    syncSearchClearBtn();
  }

  const searchBtn = $("storeSearchBtn");
  const loadMoreBtn = $("searchLoadMoreBtn");
  if (searchBtn) searchBtn.disabled = true;
  if (loadMoreBtn) loadMoreBtn.disabled = true;

  if (!append) {
    s.nextMaxIdx = 0;
    s.hasMore = false;
    s.hasSearched = true;
    saveSearchHistoryItem(keyword);
    renderSearchHistory();
    $("searchStatusText").textContent = "检索中…";
    $("searchResultsWrap").innerHTML = `<div class="search-results-grid">${renderSkeleton("note-card", 6)}</div>`;
    $("searchMoreWrap")?.classList.add("hidden");
  }

  const scopeLabel = SCOPE_LABELS[s.scope] || "电子书";
  try {
    const data = await apiPost("/api/weread/search", {
      ...getAuthPayload(),
      keyword,
      scope: s.scope,
      context: `在${scopeLabel}中搜索「${keyword}」`,
      maxIdx: append ? s.nextMaxIdx : 0,
    });
    const incomingGroups = Array.isArray(data.groups) ? data.groups : [];
    if (append) {
      const existingByTitle = new Map(s.groups.map((g) => [g.title, g]));
      const seenKeys = new Set();
      s.groups.forEach((g) => (g.items || []).forEach((it) => seenKeys.add(itemDedupeKey(it))));
      incomingGroups.forEach((grp) => {
        const fresh = (grp.items || []).filter((it) => {
          const k = itemDedupeKey(it);
          if (seenKeys.has(k)) return false;
          seenKeys.add(k);
          return true;
        });
        if (!fresh.length) return;
        const target = existingByTitle.get(grp.title);
        if (target) {
          target.items.push(...fresh);
          target.currentCount = target.items.length;
        } else {
          const created = { ...grp, items: fresh, currentCount: fresh.length };
          s.groups.push(created);
          existingByTitle.set(grp.title, created);
        }
      });
    } else {
      s.groups = incomingGroups;
    }

    s.nextMaxIdx = Number(data.nextMaxIdx || 0);
    s.hasMore = Boolean(data.hasMore && incomingGroups.length > 0);
    renderSearchResults();
    if (data.upgradeInfo?.message) {
      showAlert(data.upgradeInfo.message, "warning");
    }
  } catch (err) {
    if (!append) {
      s.groups = [];
      $("searchResultsWrap").innerHTML = `
        <div class="card empty-panel search-empty">
          <div class="empty-icon" aria-hidden="true">${illuSvg("illu-empty-error")}</div>
          <h3>搜索服务暂时不可用</h3>
          <p class="muted small-text">请稍后再试，或换个关键词。</p>
        </div>
      `;
    }
    $("searchStatusText").textContent = "检索失败";
    showAlert(err.message || "搜索服务暂时不可用，请稍后再试。", "error");
  } finally {
    s.loading = false;
    if (searchBtn) searchBtn.disabled = false;
    if (loadMoreBtn) loadMoreBtn.disabled = false;
  }
}

function renderSearchEmptyState() {
  $("searchStatusText").textContent = "";
  $("searchMoreWrap")?.classList.add("hidden");
  $("searchResultsWrap").innerHTML = `
    <div class="card empty-panel search-empty">
      <div class="empty-icon" aria-hidden="true">${illuSvg("illu-empty-search")}</div>
      <h3>在书城检索</h3>
      <p class="muted small-text">支持电子书、网文、听书、作者、书单、公众号、文章与全文。</p>
    </div>
  `;
}

function renderBookSearchCard(item) {
  const coverUrl = sanitizeUrl(item.cover, ["http:", "https:"]);
  const firstChar = escapeHtml((item.title || "书").slice(0, 1));
  const coverHtml = coverUrl
    ? `<img class="search-book-cover" src="${escapeHtml(coverUrl)}" alt="" loading="lazy" />`
    : `<div class="search-book-cover search-book-placeholder">${firstChar}</div>`;

  const ratingText = formatRating(item);
  const readText = formatReadingCount(item.readingCount);
  const readerUrl = sanitizeUrl(item.readerLink, ["weread:", "http:", "https:"]);
  const deepUrl = sanitizeUrl(item.deepLink, ["weread:", "http:", "https:"]);
  const authorLine = [item.author, item.publisher].filter(Boolean).join(" · ");

  let primaryAction = "";
  if (readerUrl) {
    primaryAction = `<a class="btn-primary btn-small" href="${escapeHtml(readerUrl)}" target="_blank" rel="noopener noreferrer">打开阅读</a>`;
  } else if (deepUrl) {
    primaryAction = `<a class="btn-ghost btn-small" href="${escapeHtml(deepUrl)}" target="_blank" rel="noopener noreferrer">查看详情</a>`;
  }

  const detailBtn = item.bookId
    ? `<button type="button" class="btn-ghost btn-small search-detail-btn" data-book-id="${escapeHtml(item.bookId)}" data-book-title="${escapeHtml(item.title)}">详情</button>`
    : "";
  const similarBtn = item.bookId
    ? `<button type="button" class="btn-ghost btn-small search-similar-btn" data-book-id="${escapeHtml(item.bookId)}" data-book-title="${escapeHtml(item.title)}">相似好书</button>`
    : "";

  return `
    <article class="card search-book-card ${item.soldout ? "is-soldout" : ""}">
      <div class="search-book-top">
        ${coverHtml}
        <div class="search-book-meta">
          <div class="search-book-title-row">
            <h3 class="search-book-title" data-tooltip-full="${escapeHtml(item.title)}" data-tooltip-only-truncated="true">${escapeHtml(item.title)}</h3>
            ${item.soldout ? `<span class="badge badge-neutral search-soldout-badge">已下架</span>` : ""}
          </div>
          ${authorLine ? `<p class="search-book-author" data-tooltip-full="${escapeHtml(authorLine)}" data-tooltip-only-truncated="true">${escapeHtml(authorLine)}</p>` : ""}
          <div class="search-book-badges">
            ${item.category ? `<span class="badge badge-neutral">${escapeHtml(item.category)}</span>` : ""}
            ${ratingText ? `<span class="badge badge-amber">${escapeHtml(ratingText)}</span>` : ""}
          </div>
          ${readText ? `<span class="search-book-readers">${escapeHtml(readText)}</span>` : ""}
        </div>
      </div>
      ${item.intro ? `<p class="search-book-intro">${escapeHtml(item.intro)}</p>` : ""}
      <div class="search-book-actions">
        ${primaryAction}
        ${detailBtn}
        ${similarBtn}
      </div>
    </article>
  `;
}

function renderGenericSearchCard(item) {
  const readerUrl = sanitizeUrl(item.readerLink, ["weread:", "http:", "https:"]);
  const deepUrl = sanitizeUrl(item.deepLink, ["weread:", "http:", "https:"]);
  const targetUrl = readerUrl || deepUrl;
  const linkLabel = readerUrl ? "打开阅读" : "查看详情";
  const sub = [item.author, item.category, formatReadingCount(item.readingCount)].filter(Boolean).join(" · ");

  return `
    <article class="card search-generic-card">
      <div class="search-generic-body">
        <div class="search-generic-head">
          <h3 class="search-generic-title">${escapeHtml(item.title)}</h3>
          ${item.soldout ? `<span class="badge badge-neutral">已下架</span>` : ""}
        </div>
        ${sub ? `<p class="muted small-text search-generic-sub">${escapeHtml(sub)}</p>` : ""}
        ${item.intro ? `<p class="search-book-intro">${escapeHtml(item.intro)}</p>` : ""}
      </div>
      ${
        targetUrl
          ? `<a class="btn-ghost btn-small search-generic-link" href="${escapeHtml(targetUrl)}" target="_blank" rel="noopener noreferrer">${linkLabel}</a>`
          : ""
      }
    </article>
  `;
}

export function renderSearchResults() {
  const s = state.search;
  const wrap = $("searchResultsWrap");
  const statusEl = $("searchStatusText");
  const moreWrap = $("searchMoreWrap");
  if (!wrap || !statusEl || !moreWrap) return;

  const totalLoaded = countLoadedItems(s.groups);
  if (!totalLoaded) {
    statusEl.textContent = s.keyword ? `未找到与「${s.keyword}」相关的结果` : "";
    moreWrap.classList.add("hidden");
    wrap.innerHTML = `
      <div class="card empty-panel search-empty">
        <div class="empty-icon" aria-hidden="true">${illuSvg("illu-empty-search")}</div>
        <h3>没有找到与「${escapeHtml(s.keyword)}」相关的结果</h3>
        <p class="muted small-text">可以换个关键词、检查错别字，或切换顶部分类。</p>
      </div>
    `;
    return;
  }

  statusEl.textContent = `为您找到相关结果 · 已加载 ${totalLoaded} 条`;
  moreWrap.classList.toggle("hidden", !s.hasMore);

  const showGroupHead = s.groups.length > 1 || Number(s.scope) === 0;
  wrap.innerHTML = s.groups
    .map((grp) => {
      const items = grp.items || [];
      const allGeneric = items.every((it) => it.itemType !== "book");
      const gridCls = allGeneric ? "search-generic-list" : "search-results-grid";
      const cardsHtml = items
        .map((it) => (it.itemType === "book" ? renderBookSearchCard(it) : renderGenericSearchCard(it)))
        .join("");
      const headHtml = showGroupHead
        ? `
          <div class="search-group-head">
            <h3>${escapeHtml(grp.title || "相关结果")}</h3>
            <span class="muted small-text">已显示 ${items.length} 条</span>
          </div>
        `
        : "";
      return `<section class="search-group">${headHtml}<div class="${gridCls}">${cardsHtml}</div></section>`;
    })
    .join("");
}

export async function openBookDetailModal(bookId, fallbackTitle = "书籍详情") {
  const bid = String(bookId || "").trim();
  if (!bid) return;
  const titleEl = $("bookDetailTitle");
  const bodyEl = $("bookDetailBody");
  const footerEl = $("bookDetailFooter");
  if (!titleEl || !bodyEl || !footerEl) return;

  titleEl.textContent = fallbackTitle || "书籍详情";
  bodyEl.innerHTML = renderSkeleton("note-card", 2);
  footerEl.innerHTML = `<button type="button" class="btn-ghost modal-close-btn" data-close-modal="bookDetailModal">关闭</button>`;
  openModal("bookDetailModal");

  try {
    const info = await apiPost("/api/weread/book-info", {
      ...getAuthPayload(),
      bookId: bid,
    });
    titleEl.textContent = info.title || fallbackTitle || "书籍详情";
    const coverUrl = sanitizeUrl(info.cover, ["http:", "https:"]);
    const firstChar = escapeHtml((info.title || "书").slice(0, 1));
    const coverHtml = coverUrl
      ? `<img class="book-detail-cover" src="${escapeHtml(coverUrl)}" alt="" />`
      : `<div class="book-detail-cover search-book-placeholder">${firstChar}</div>`;

    const ratingText = formatRating(info);
    const metaRows = [
      info.author ? { k: "作者", v: info.author } : null,
      info.translator ? { k: "译者", v: info.translator } : null,
      info.publisher ? { k: "出版社", v: info.publisher } : null,
      info.publishTime ? { k: "出版时间", v: info.publishTime } : null,
      info.wordCount > 0 ? { k: "字数", v: formatWordCount(info.wordCount) } : null,
      info.category ? { k: "分类", v: info.category } : null,
      info.isbn ? { k: "ISBN", v: info.isbn } : null,
    ].filter(Boolean);

    const metaGridHtml = metaRows.length
      ? `<dl class="book-detail-meta-grid">${metaRows
          .map((m) => `<div><dt>${escapeHtml(m.k)}</dt><dd>${escapeHtml(m.v)}</dd></div>`)
          .join("")}</dl>`
      : "";

    const ratingSub = info.newRatingCount > 0 ? `${info.newRatingCount.toLocaleString()} 人评分` : "";
    bodyEl.innerHTML = `
      <div class="book-detail-hero">
        ${coverHtml}
        <div class="book-detail-summary">
          <h4 class="book-detail-book-title">${escapeHtml(info.title)}</h4>
          ${
            ratingText
              ? `<div class="book-detail-rating-row"><span class="badge badge-amber">${escapeHtml(ratingText)}</span>${ratingSub ? `<span class="muted small-text">${escapeHtml(ratingSub)}</span>` : ""}</div>`
              : ""
          }
          ${metaGridHtml}
        </div>
      </div>
      ${
        info.intro
          ? `<div class="book-detail-intro-wrap"><h5>内容简介</h5><p class="book-detail-intro">${escapeHtml(info.intro)}</p></div>`
          : ""
      }
    `;

    const readerUrl = sanitizeUrl(info.readerLink, ["weread:", "http:", "https:"]);
    const deepUrl = sanitizeUrl(info.deepLink, ["weread:", "http:", "https:"]);
    let openLinkHtml = "";
    if (readerUrl) {
      openLinkHtml = `<a class="btn-primary btn-small" href="${escapeHtml(readerUrl)}" target="_blank" rel="noopener noreferrer">打开阅读</a>`;
    } else if (deepUrl) {
      openLinkHtml = `<a class="btn-primary btn-small" href="${escapeHtml(deepUrl)}" target="_blank" rel="noopener noreferrer">查看详情</a>`;
    }
    footerEl.innerHTML = `
      <div class="book-detail-footer-left">
        <button type="button" class="btn-ghost btn-small book-detail-similar-btn" data-book-id="${escapeHtml(info.bookId)}" data-book-title="${escapeHtml(info.title)}">相似好书</button>
      </div>
      <div class="book-detail-footer-right">
        <button type="button" class="btn-ghost btn-small modal-close-btn" data-close-modal="bookDetailModal">关闭</button>
        ${openLinkHtml}
      </div>
    `;
  } catch (err) {
    bodyEl.innerHTML = `<p class="muted small-text" style="margin:0">暂时无法获取书籍信息，请稍后再试。</p>`;
    showAlert(err.message || "暂时无法获取书籍信息。", "error");
  }
}

export async function openSimilarFromSearch(bookId, bookTitle) {
  closeModal("bookDetailModal");
  setView("recommend");
  await fetchSimilarRecommendations(bookId, bookTitle, false);
}
