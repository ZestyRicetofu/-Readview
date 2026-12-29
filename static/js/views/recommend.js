/** Basic WeRead official book recommendations view (`/book/recommend` & `/book/similar`). */

import { apiPost, getAuthPayload, hasWeReadAuthConfigured } from "../api.js";
import { state } from "../state.js";
import { $, clearAlert, escapeHtml, renderSkeleton, sanitizeUrl, showAlert } from "../utils.js";
import { openSettingsModal, setView } from "./home.js";
import { illuSvg } from "../icons.js";

function formatRating(book) {
  const val = Number(book?.newRating || 0);
  if (val <= 0) return "";
  const pct = val > 10 ? val.toFixed(0) : val.toFixed(1);
  return book.ratingTitle ? `${pct}% · ${book.ratingTitle}` : `评分 ${pct}`;
}

export async function enterRecommendView() {
  if (!hasWeReadAuthConfigured()) {
    state.pendingModeAfterApi = "recommend";
    openSettingsModal("api");
    showAlert("请先配置微信读书 API Key。", "info", "apiModalAlert");
    return;
  }
  setView("recommend");
  if (!state.recommend.books.length) {
    await fetchRecommendations(false);
  } else {
    renderRecommendBooks();
  }
}

export async function fetchRecommendations(append = false) {
  clearAlert();
  const rec = state.recommend;
  if (rec.loading) return;
  rec.loading = true;

  const refreshBtn = $("refreshRecommendBtn");
  const loadMoreBtn = $("recommendLoadMoreBtn");
  if (refreshBtn) refreshBtn.disabled = true;
  if (loadMoreBtn) loadMoreBtn.disabled = true;

  if (!append) {
    rec.mode = "recommend";
    rec.sourceBookId = "";
    rec.sourceBookTitle = "";
    rec.nextMaxIdx = 0;
    rec.sessionId = "";
    $("recommendSummary").textContent = "正在获取推荐书目…";
    $("recommendBooksGrid").innerHTML = renderSkeleton("note-card", 6);
  }

  try {
    const data = await apiPost("/api/weread/recommend", {
      ...getAuthPayload(),
      context: "为当前用户推荐微信读书好书",
      count: 12,
      maxIdx: append ? rec.nextMaxIdx : 0,
    });
    const incoming = Array.isArray(data.books) ? data.books : [];
    if (append) {
      const seen = new Set(rec.books.map((b) => b.bookId).filter(Boolean));
      incoming.forEach((b) => {
        if (!b.bookId || !seen.has(b.bookId)) {
          rec.books.push(b);
          if (b.bookId) seen.add(b.bookId);
        }
      });
    } else {
      rec.books = incoming;
    }
    rec.nextMaxIdx = Number(data.nextMaxIdx || 0);
    rec.hasMore = Boolean(data.hasMore && incoming.length > 0);
    renderRecommendBooks();
    if (data.upgradeInfo?.message) {
      showAlert(data.upgradeInfo.message, "warning");
    }
  } catch (err) {
    if (!append) $("recommendBooksGrid").innerHTML = "";
    $("recommendSummary").textContent = "推荐数据获取失败，请稍后再试。";
    showAlert(err.message || "推荐数据获取失败，请稍后再试。", "error");
  } finally {
    rec.loading = false;
    if (refreshBtn) refreshBtn.disabled = false;
    if (loadMoreBtn) loadMoreBtn.disabled = false;
  }
}

export async function fetchSimilarRecommendations(bookId, bookTitle = "", append = false) {
  const bid = String(bookId || "").trim();
  if (!bid) return;
  clearAlert();
  const rec = state.recommend;
  if (rec.loading) return;
  rec.loading = true;

  const refreshBtn = $("refreshRecommendBtn");
  const loadMoreBtn = $("recommendLoadMoreBtn");
  if (refreshBtn) refreshBtn.disabled = true;
  if (loadMoreBtn) loadMoreBtn.disabled = true;

  const titleLabel = String(bookTitle || rec.sourceBookTitle || "所选书籍").trim();
  if (!append) {
    rec.mode = "similar";
    rec.sourceBookId = bid;
    rec.sourceBookTitle = titleLabel;
    rec.nextMaxIdx = 0;
    rec.sessionId = "";
    $("recommendSummary").textContent = `正在查找与《${titleLabel}》相似的推荐书籍…`;
    $("recommendBooksGrid").innerHTML = renderSkeleton("note-card", 6);
  }

  try {
    const data = await apiPost("/api/weread/similar", {
      ...getAuthPayload(),
      bookId: bid,
      context: `查找与《${titleLabel}》相似的好书`,
      count: 12,
      maxIdx: append ? rec.nextMaxIdx : 0,
      sessionId: append ? rec.sessionId : "",
    });
    const incoming = Array.isArray(data.books) ? data.books : [];
    if (append) {
      const seen = new Set(rec.books.map((b) => b.bookId).filter(Boolean));
      incoming.forEach((b) => {
        if (!b.bookId || !seen.has(b.bookId)) {
          rec.books.push(b);
          if (b.bookId) seen.add(b.bookId);
        }
      });
    } else {
      rec.books = incoming;
    }
    rec.sessionId = String(data.sessionId || "");
    rec.nextMaxIdx = Number(data.nextMaxIdx || 0);
    rec.hasMore = Boolean(data.hasMore && incoming.length > 0);
    renderRecommendBooks();
    if (data.upgradeInfo?.message) {
      showAlert(data.upgradeInfo.message, "warning");
    }
  } catch (err) {
    if (!append) $("recommendBooksGrid").innerHTML = "";
    $("recommendSummary").textContent = "相似推荐获取失败，请稍后再试。";
    showAlert(err.message || "相似推荐获取失败，请稍后再试。", "error");
  } finally {
    rec.loading = false;
    if (refreshBtn) refreshBtn.disabled = false;
    if (loadMoreBtn) loadMoreBtn.disabled = false;
  }
}

export function renderRecommendBooks() {
  const rec = state.recommend;
  const isSimilar = rec.mode === "similar";
  $("recommendSourceBar")?.classList.toggle("hidden", !isSimilar);
  if (isSimilar) {
    $("recommendSourceLabel").textContent = `当前查看与《${rec.sourceBookTitle || "所选书籍"}》相似的书籍`;
  }

  const books = rec.books || [];
  $("recommendSummary").textContent = books.length
    ? (isSimilar
        ? `共找到 ${books.length} 本相似推荐书籍`
        : `为你推荐 · ${books.length} 本`)
    : "暂时没有找到合适的推荐，可稍后刷新再试。";

  $("recommendMoreWrap")?.classList.toggle("hidden", !rec.hasMore || !books.length);

  if (!books.length) {
    $("recommendBooksGrid").innerHTML = `
      <div class="card empty-panel recommend-empty">
        <div class="empty-icon" aria-hidden="true">${illuSvg("illu-empty-recommend")}</div>
        <h3>暂时没有找到合适的推荐</h3>
        <p class="muted small-text">稍后可刷新重试。</p>
      </div>
    `;
    return;
  }

  $("recommendBooksGrid").innerHTML = books
    .map((book) => {
      const coverUrl = sanitizeUrl(book.cover, ["http:", "https:"]);
      const firstChar = escapeHtml((book.title || "书").slice(0, 1));
      const coverHtml = coverUrl
        ? `<img class="recommend-book-cover" src="${escapeHtml(coverUrl)}" alt="" loading="lazy" />`
        : `<div class="recommend-book-cover recommend-book-placeholder">${firstChar}</div>`;

      const ratingText = formatRating(book);
      const readingText = book.readingCount > 0 ? `${book.readingCount.toLocaleString()} 人在读` : "";
      const readerUrl = sanitizeUrl(book.readerLink, ["weread:", "http:", "https:"]);
      const deepUrl = sanitizeUrl(book.deepLink, ["weread:", "http:", "https:"]);
      let linkHtml = "";
      if (readerUrl) {
        linkHtml = `<a class="btn-primary btn-small" href="${escapeHtml(readerUrl)}" target="_blank" rel="noopener noreferrer">打开阅读</a>`;
      } else if (deepUrl) {
        linkHtml = `<a class="btn-ghost btn-small" href="${escapeHtml(deepUrl)}" target="_blank" rel="noopener noreferrer">查看详情</a>`;
      }

      const similarBtn = book.bookId
        ? `<button type="button" class="btn-ghost btn-small recommend-similar-btn" data-book-id="${escapeHtml(book.bookId)}" data-book-title="${escapeHtml(book.title)}">相似好书</button>`
        : "";

      return `
        <article class="card recommend-book-card">
          <div class="recommend-book-top">
            ${coverHtml}
            <div class="recommend-book-meta">
              <h3 class="recommend-book-title" data-tooltip-full="${escapeHtml(book.title)}" data-tooltip-only-truncated="true">${escapeHtml(book.title)}</h3>
              <p class="recommend-book-author muted small-text">${escapeHtml(book.author || "未知作者")}</p>
              <div class="recommend-book-badges">
                ${book.category ? `<span class="badge badge-neutral">${escapeHtml(book.category)}</span>` : ""}
                ${ratingText ? `<span class="badge badge-amber">${escapeHtml(ratingText)}</span>` : ""}
              </div>
              ${readingText ? `<span class="recommend-book-readers muted">${escapeHtml(readingText)}</span>` : ""}
            </div>
          </div>
          ${book.reason ? `<p class="recommend-book-reason">${escapeHtml(book.reason)}</p>` : ""}
          ${book.intro ? `<p class="recommend-book-intro muted small-text">${escapeHtml(book.intro)}</p>` : ""}
          <div class="recommend-book-actions">
            ${linkHtml}
            ${similarBtn}
          </div>
        </article>
      `;
    })
    .join("");
}
