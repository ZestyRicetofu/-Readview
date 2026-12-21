/** Quiz completion settlement & lightweight performance summary view (v1). */

import { CAT_LABELS, TYPE_LABELS, state } from "../state.js";
import { $, announceA11y, escapeHtml } from "../utils.js";
import { setView } from "./home.js";

const RING_CIRCUMFERENCE = 2 * Math.PI * 46;
const CATEGORY_ORDER = ["choice", "true_false", "fill_blank", "qa"];

export function formatDurationZh(ms) {
  if (!Number.isFinite(ms) || ms < 0) return "—";
  const totalSec = Math.max(1, Math.round(ms / 1000));
  const mins = Math.floor(totalSec / 60);
  const secs = totalSec % 60;
  if (mins <= 0) return `${secs} 秒`;
  return secs > 0 ? `${mins} 分 ${secs} 秒` : `${mins} 分钟`;
}

export function computeQuizSummary() {
  const allQuestions = state.quiz?.questions || [];
  const validQuestions = allQuestions.filter((q) => !q.isVoided);
  const voidedCount = allQuestions.length - validQuestions.length;

  let answeredCount = 0;
  let fullScoreCount = 0;
  let partialCount = 0;
  let wrongCount = 0;
  let favoriteCount = 0;
  let totalScore = 0;

  const catBuckets = new Map();
  CATEGORY_ORDER.forEach((cat) => {
    catBuckets.set(cat, { category: cat, label: CAT_LABELS[cat] || cat, total: 0, answered: 0, fullCount: 0, scoreSum: 0 });
  });

  const weakItems = [];

  validQuestions.forEach((q, idx) => {
    const qs = state.questionStates.get(q.id);
    const cat = CATEGORY_ORDER.includes(q.questionCategory) ? q.questionCategory : "choice";
    const bucket = catBuckets.get(cat);
    bucket.total += 1;
    if (q.isFavorite) favoriteCount += 1;

    if (qs?.answered && qs.result) {
      const score = Number(qs.result.score || 0);
      const maxScore = Number(qs.result.maxScore || 100);
      answeredCount += 1;
      totalScore += score;
      bucket.answered += 1;
      bucket.scoreSum += score;

      if (qs.result.isFullScore) {
        fullScoreCount += 1;
        bucket.fullCount += 1;
      } else {
        if (qs.result.isPartial || score > 0) partialCount += 1;
        else wrongCount += 1;
        weakItems.push({
          id: q.id,
          displayNum: q.quizNumber || idx + 1,
          typeLabel: TYPE_LABELS[q.questionType] || CAT_LABELS[cat] || "题目",
          stem: q.stem || q.question || "",
          score,
          maxScore,
          isPartial: Boolean(qs.result.isPartial),
        });
      }
    }
  });

  const avgScore = answeredCount > 0 ? Math.round(totalScore / answeredCount) : 0;
  const durationMs =
    state.quizStartedAt && (state.quizCompletedAt || Date.now()) >= state.quizStartedAt
      ? (state.quizCompletedAt || Date.now()) - state.quizStartedAt
      : null;

  const typeBreakdown = CATEGORY_ORDER.map((cat) => catBuckets.get(cat))
    .filter((b) => b.total > 0)
    .map((b) => ({
      ...b,
      avgScore: b.answered > 0 ? Math.round(b.scoreSum / b.answered) : 0,
    }));

  weakItems.sort((a, b) => a.score - b.score || a.displayNum - b.displayNum);

  let level = { label: "建议巩固", tone: "amber", ringCls: "is-low" };
  if (avgScore >= 85) {
    level = { label: "掌握扎实", tone: "green", ringCls: "is-high" };
  } else if (avgScore >= 60) {
    level = { label: "理解良好", tone: "neutral", ringCls: "is-mid" };
  }

  const tips = [];
  if (answeredCount > 0 && weakItems.length === 0) {
    tips.push("本轮有效题目全部满分，建议间隔 3–7 天再次抽检巩固长期记忆。");
  } else {
    const answeredCats = typeBreakdown.filter((b) => b.answered > 0);
    if (answeredCats.length > 1) {
      const weakest = [...answeredCats].sort((a, b) => a.avgScore - b.avgScore)[0];
      if (weakest && weakest.avgScore < 85) {
        tips.push(`本轮「${weakest.label}」平均得分 ${weakest.avgScore} 分相对偏低，可优先点击下方薄弱题复盘。`);
      }
    }
    if (weakItems.length > 0) {
      tips.push("点击下方任意待巩固题目可直达原题与笔记原文，必要时可调用「AI 答疑」加深理解。");
    }
  }
  if (favoriteCount > 0) {
    tips.push(`本轮已收藏 ${favoriteCount} 题，下次出题时勾选「收藏」即可定向复测。`);
  }

  return {
    validCount: validQuestions.length,
    voidedCount,
    answeredCount,
    fullScoreCount,
    partialCount,
    wrongCount,
    favoriteCount,
    avgScore,
    durationMs,
    typeBreakdown,
    weakItems,
    level,
    tips: tips.slice(0, 2),
  };
}

export function renderQuizSummary() {
  const stats = computeQuizSummary();
  const label = state.quizBookContext?.title || "读书温习";
  const scopeLabel = state.quizSource === "book" ? `《${label}》` : label;

  if ($("summaryAvgScore")) $("summaryAvgScore").textContent = String(stats.avgScore);

  const ringEl = $("summaryRingProgress");
  if (ringEl) {
    ringEl.classList.remove("is-high", "is-mid", "is-low");
    ringEl.classList.add(stats.level.ringCls);
    const offset = RING_CIRCUMFERENCE * (1 - Math.max(0, Math.min(100, stats.avgScore)) / 100);
    ringEl.style.strokeDasharray = `${RING_CIRCUMFERENCE.toFixed(2)}`;
    ringEl.style.strokeDashoffset = `${offset.toFixed(2)}`;
  }

  if ($("summaryScopeBadge")) $("summaryScopeBadge").textContent = scopeLabel;
  const levelBadge = $("summaryLevelBadge");
  if (levelBadge) {
    levelBadge.className = `badge badge-${stats.level.tone}`;
    levelBadge.textContent = stats.level.label;
  }

  if ($("summarySubtitle")) {
    const voidTip = stats.voidedCount > 0 ? `（另有 ${stats.voidedCount} 题经申诉已作废）` : "";
    $("summarySubtitle").textContent = `已完成 ${stats.answeredCount} / ${stats.validCount} 道有效题目，平均得分 ${stats.avgScore} 分${voidTip}`;
  }

  const needReviewCount = stats.partialCount + stats.wrongCount;
  if ($("summaryKpiRow")) {
    $("summaryKpiRow").innerHTML = `
      <div class="summary-kpi-tile">
        <span class="summary-kpi-label">有效题数</span>
        <span class="summary-kpi-value">${stats.validCount} 题</span>
        <span class="summary-kpi-note">${stats.voidedCount > 0 ? `已作废 ${stats.voidedCount} 题` : "全部计入结算"}</span>
      </div>
      <div class="summary-kpi-tile">
        <span class="summary-kpi-label">满分通过</span>
        <span class="summary-kpi-value">${stats.fullScoreCount} 题</span>
        <span class="summary-kpi-note">${stats.validCount > 0 ? Math.round((stats.fullScoreCount / stats.validCount) * 100) : 0}% 满分率</span>
      </div>
      <div class="summary-kpi-tile">
        <span class="summary-kpi-label">待巩固题目</span>
        <span class="summary-kpi-value">${needReviewCount} 题</span>
        <span class="summary-kpi-note">${stats.partialCount > 0 ? `含部分得分 ${stats.partialCount} 题` : needReviewCount === 0 ? "本轮无失分" : "建议对照原文"}</span>
      </div>
      <div class="summary-kpi-tile">
        <span class="summary-kpi-label">本轮用时</span>
        <span class="summary-kpi-value">${escapeHtml(formatDurationZh(stats.durationMs))}</span>
        <span class="summary-kpi-note">${stats.favoriteCount > 0 ? `已收藏 ${stats.favoriteCount} 题` : "含阅读与作答"}</span>
      </div>
    `;
  }

  const breakdownEl = $("summaryTypeBreakdown");
  if (breakdownEl) {
    if (!stats.typeBreakdown.length) {
      breakdownEl.innerHTML = `<p class="muted small-text">暂无题型统计数据。</p>`;
    } else {
      breakdownEl.innerHTML = stats.typeBreakdown
        .map((item) => {
          const barCls = item.avgScore >= 85 ? "is-high" : item.avgScore < 60 ? "is-low" : "";
          return `
            <div class="summary-type-row">
              <div class="summary-type-meta">
                <strong>${escapeHtml(item.label)}</strong>
                <span class="muted small-text">${item.total} 题 · 满分 ${item.fullCount} · 均分 ${item.avgScore}</span>
              </div>
              <div class="summary-bar-track" aria-hidden="true">
                <div class="summary-bar-fill ${barCls}" style="width: ${Math.max(4, Math.min(100, item.avgScore))}%"></div>
              </div>
            </div>
          `;
        })
        .join("");
    }
  }

  const insightsEl = $("summaryInsightsBody");
  if (insightsEl) {
    const tipsHtml = stats.tips.length
      ? `
        <div class="summary-tips-box">
          <strong>复习建议</strong>
          <ul>${stats.tips.map((t) => `<li>${escapeHtml(t)}</li>`).join("")}</ul>
        </div>
      `
      : "";

    let weakHtml = "";
    if (!stats.weakItems.length) {
      weakHtml = `
        <div class="summary-perfect-box">
          <strong>本轮表现出色</strong>：全部题目均拿到满分，记忆提取很稳固！你可以随时回看原文或再练一批新题。
        </div>
      `;
    } else {
      weakHtml = `
        <div class="summary-weak-list">
          ${stats.weakItems
            .map(
              (item) => `
              <button type="button" class="summary-weak-item" data-jump-question-id="${item.id}">
                <div class="summary-weak-top">
                  <span>第 ${item.displayNum} 题 · ${escapeHtml(item.typeLabel)}</span>
                  <span class="badge ${item.isPartial ? "badge-amber" : "badge-neutral"}">${item.score} / ${item.maxScore} 分</span>
                </div>
                <div class="summary-weak-stem">${escapeHtml(item.stem)}</div>
              </button>
            `
            )
            .join("")}
        </div>
      `;
    }
    insightsEl.innerHTML = tipsHtml + weakHtml;
  }

  return stats;
}

export function openQuizSummary() {
  if (!state.quiz) return;
  const stats = renderQuizSummary();
  setView("summary");
  announceA11y(`已进入本轮温习结算页面，平均得分 ${stats.avgScore} 分。`);
}

export function jumpToQuizQuestion(qid) {
  if (!state.quiz) return;
  setView("quiz");
  window.setTimeout(() => {
    const card = $(`question-card-${qid}`);
    if (!card) return;
    card.scrollIntoView({ behavior: "smooth", block: "center" });
    card.focus({ preventScroll: true });
    card.classList.add("is-jump-highlight");
    window.setTimeout(() => card.classList.remove("is-jump-highlight"), 1400);
  }, 80);
}
