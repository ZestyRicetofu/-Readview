/** Quiz assembly, question card rendering, answering, clarification, appeal, and keyboard shortcuts. */

import { apiPost, getAiPayload, getAllowedChoiceTypes, hasAiConfigured } from "../api.js";
import { evaluatePoolSufficiency, getScopeForMode, refreshPoolStats } from "../builder.js";
import { TYPE_LABELS, hooks, state } from "../state.js";
import { $, announceA11y, clearAlert, escapeHtml, inlineSpinnerHtml, showAlert } from "../utils.js";
import { openSettingsModal, setView } from "./home.js";
import { getSelectedBookNotesArray } from "./review_book.js";
import { getSelectedDateNotesArray } from "./review_date.js";
import { getSelectedTopicNotesArray } from "./review_topic.js";

export async function startQuizFromSource(source) {
  clearAlert();
  hooks.savePreferences();

  const builder = state.builders[source];
  if (!evaluatePoolSufficiency(source)) {
    showAlert("请先调整题型数量、问题种类或勾选足够的笔记。", "warning");
    return;
  }

  let notes = [];
  let bookContext = {};
  let difficulty = "medium";

  if (source === "date") {
    notes = getSelectedDateNotesArray();
    const rangeLabel = state.dateData
      ? `${state.dateData.startDate} ~ ${state.dateData.endDate}`
      : "按日期选摘";
    const bookTitles = Array.from(new Set(notes.map((n) => n.bookTitle).filter(Boolean)));
    bookContext = {
      title: bookTitles.length === 1 ? bookTitles[0] : `${rangeLabel} 跨书笔记`,
      author: bookTitles.length > 1 ? `涵盖 ${bookTitles.length} 本书` : "",
    };
    difficulty = $("dateQuestionDifficulty").value;
  } else if (source === "topic") {
    notes = getSelectedTopicNotesArray();
    const topicParts = [];
    if (state.topicCategory) topicParts.push(state.topicCategory);
    if (state.topicKeyword) topicParts.push(state.topicKeyword);
    const topicTitle = topicParts.join(" · ") || "主题精选";
    const bookTitles = Array.from(new Set(notes.map((n) => n.bookTitle).filter(Boolean)));
    bookContext = {
      title: bookTitles.length === 1 ? bookTitles[0] : `${topicTitle} 跨书主题`,
      author: bookTitles.length > 1 ? `涵盖 ${bookTitles.length} 本书` : "",
    };
    difficulty = $("topicQuestionDifficulty").value;
  } else {
    notes = getSelectedBookNotesArray();
    bookContext = state.bookData?.book || { title: "所选书籍" };
    difficulty = $("questionDifficulty").value;
  }

  const sourcesList = Array.from(builder.sources);
  if (sourcesList.includes("new") && !hasAiConfigured()) {
    openSettingsModal("api");
    showAlert("命制新题需要配置 AI API Key 或开启“免 Key 演示模式”。", "info", "apiModalAlert");
    return;
  }

  state.quizSource = source;
  state.quizBookContext = bookContext;
  state.quizScope = getScopeForMode(source);
  state.quizSourceNotes = notes;

  const bookBtn = $("generateQuizBtn");
  const dateBtn = $("dateGenerateQuizBtn");
  const topicBtn = $("topicGenerateQuizBtn");
  const regenBtn = $("regenerateQuizBtn");
  [bookBtn, dateBtn, topicBtn, regenBtn].filter(Boolean).forEach((b) => (b.disabled = true));
  if (bookBtn) bookBtn.textContent = "正在出题…";
  if (dateBtn) dateBtn.textContent = "正在出题…";
  if (topicBtn) topicBtn.textContent = "正在出题…";
  if (regenBtn) regenBtn.textContent = "组卷中…";

  const overlay = $("quizGeneratingOverlay");
  const stageEl = $("quizGeneratingStage");
  const titleEl = $("quizGeneratingTitle");
  const stages = [
    "正在梳理所选笔记语境…",
    "正在核对历史题库与相似度去重…",
    "AI 正在构思题目与打分依据…",
    "即将完成组卷，请稍候…",
  ];
  let stageIdx = 0;
  if (titleEl) {
    titleEl.textContent = sourcesList.includes("new") ? "正在命制本轮温习题" : "正在从题库抽取温习题";
  }
  if (stageEl) stageEl.textContent = stages[0];
  overlay?.classList.remove("hidden");
  const stageTimer = window.setInterval(() => {
    stageIdx = (stageIdx + 1) % stages.length;
    if (stageEl) stageEl.textContent = stages[stageIdx];
  }, 2200);

  try {
    const data = await apiPost("/api/quiz/assemble", {
      scope: state.quizScope,
      sources: sourcesList,
      typeCounts: builder.counts,
      allowedChoiceTypes: getAllowedChoiceTypes(),
      difficulty,
      schemeId: builder.isDirty ? "" : builder.schemeId || "",
      schemeName: builder.isDirty ? "" : builder.schemeName || "",
      book: bookContext,
      notes,
      ...getAiPayload(),
    });

    state.quiz = data;
    state.quizStartedAt = Date.now();
    state.quizCompletedAt = null;
    state.questionStates.clear();
    (data.questions || []).forEach((q) => {
      state.questionStates.set(q.id, {
        answered: false,
        pendingLetters: new Set(),
        userAnswer: "",
        result: null,
        clarifyText: "",
        clarifyLoading: false,
        appeal: null,
        quoteExpanded: false,
      });
    });

    renderQuiz();
    setView("quiz");
    if (data.dedupSkippedCount > 0) {
      showAlert(`已智能去重过滤 ${data.dedupSkippedCount} 道与历史题目高度相似的题。`, "info");
    }
    await refreshPoolStats(source);
  } catch (err) {
    showAlert(err.message, "error");
  } finally {
    window.clearInterval(stageTimer);
    overlay?.classList.add("hidden");
    evaluatePoolSufficiency("book");
    evaluatePoolSufficiency("date");
    evaluatePoolSufficiency("topic");
    if (regenBtn) {
      regenBtn.disabled = false;
      regenBtn.textContent = "换一批新题";
    }
  }
}

export function renderQuiz() {
  if (!state.quiz) return;
  const label = state.quizBookContext?.title || "读书温习";
  $("quizBookBadge").textContent = state.quizSource === "book" ? `《${label}》` : label;
  $("quizModeBadge").classList.toggle("hidden", !state.quiz.mockMode);
  $("quizSummaryTitle").textContent = state.quiz.summary || "本次温习测验";

  const questions = state.quiz.questions || [];
  $("questionsContainer").innerHTML = questions
    .map((q, index) => renderQuestionCard(q, q.quizNumber || index + 1))
    .join("");

  updateQuizProgress();
}

export function getQuestionById(qid) {
  return (state.quiz?.questions || []).find((item) => item.id === qid) || null;
}

export function rerenderSingleCard(qid) {
  const q = getQuestionById(qid);
  if (!q) return;
  const idx = state.quiz.questions.findIndex((item) => item.id === qid) + 1;
  const card = $(`question-card-${qid}`);
  if (card) {
    card.outerHTML = renderQuestionCard(q, q.quizNumber || idx);
  }
  updateQuizProgress();
}

export function renderQuestionCard(q, displayNum) {
  const qState = state.questionStates.get(q.id) || {};
  const qType = q.questionType || "single_choice";
  const qCat = q.questionCategory || "choice";
  const typeLabel = TYPE_LABELS[qType] || "题目";
  const poolBadge = q.poolTag
    ? `<span class="badge badge-neutral">${escapeHtml(q.poolTag)}</span>`
    : "";
  const chapterText = q.bookTitle && state.quizSource !== "book"
    ? `《${q.bookTitle}》${q.chapterTitle ? " · " + q.chapterTitle : ""}`
    : q.chapterTitle || "";
  const chapterBadge = chapterText
    ? `<span class="badge badge-neutral">${escapeHtml(chapterText)}</span>`
    : "";
  const voidedBadge = q.isVoided
    ? `<span class="badge badge-amber">已作废</span>`
    : "";
  const qScore = typeof q.qualityScore === "number" ? Math.round(q.qualityScore) : null;
  const qualityBadge = qScore !== null
    ? `<span class="quality-badge ${qScore < 60 ? "is-low" : ""}" title="${escapeHtml(q.qualityNotes || "自动质量评估分")}">质量 ${qScore}</span>`
    : "";

  let bodyHtml = "";

  if (qCat === "choice" || qCat === "true_false") {
    const isSingleImmediate = qType === "single_choice" || qType === "true_false";
    const stdSet = new Set(String(q.standardAnswer || "").toUpperCase().split(""));
    const userLetters = qState.answered
      ? new Set(String(qState.result?.normalizedUserAnswer || qState.userAnswer || "").toUpperCase().split(""))
      : qState.pendingLetters || new Set();

    const optsHtml = (q.options || [])
      .map((opt, idx) => {
        const letter = (qCat === "true_false" ? ["A", "B"] : ["A", "B", "C", "D"])[idx] || opt.slice(0, 1);
        let cls = "option-btn";
        let inlineWrongActions = "";

        if (qState.answered) {
          const isStd = stdSet.has(letter);
          const isUserPicked = userLetters.has(letter);
          if (isStd && isUserPicked) {
            cls += " is-correct is-picked";
          } else if (isStd) {
            cls += " is-correct is-missed";
          } else if (isUserPicked) {
            cls += " is-wrong";
            inlineWrongActions = `
              <div class="inline-option-actions">
                <button type="button" class="icon-action-btn is-clarify clarify-btn" data-question-id="${q.id}" title="AI 错题答疑">
                  <span>?</span><span>答疑</span>
                </button>
                <button type="button" class="icon-action-btn is-appeal appeal-btn" data-question-id="${q.id}" title="对本题表述或答案申诉">
                  <span>⚖</span><span>申诉</span>
                </button>
              </div>
            `;
          } else {
            cls += " is-dimmed";
          }
        } else if (userLetters.has(letter)) {
          cls += " is-selected";
        }

        let innerOptHtml = `<span class="option-text">${escapeHtml(opt)}</span>`;
        if (qState.answered) {
          const isStd = stdSet.has(letter);
          const isUserPicked = userLetters.has(letter);
          if (isStd && isUserPicked) {
            innerOptHtml = `
              <span class="option-state-icon is-correct" aria-hidden="true">✓</span>
              <span class="option-text">${escapeHtml(opt)}</span>
              <span class="option-state-tag is-correct">答对了</span>
            `;
          } else if (isStd) {
            innerOptHtml = `
              <span class="option-state-icon is-correct" aria-hidden="true">✓</span>
              <span class="option-text">${escapeHtml(opt)}</span>
              <span class="option-state-tag is-correct">${isSingleImmediate ? "正确答案" : "漏选 · 正确答案"}</span>
            `;
          } else if (isUserPicked) {
            innerOptHtml = `
              <span class="option-state-icon is-wrong" aria-hidden="true">✕</span>
              <span class="option-text">${escapeHtml(opt)}</span>
              <span class="option-state-tag is-wrong">${isSingleImmediate ? "答错了" : "误选"}</span>
            `;
          }
        } else if (userLetters.has(letter)) {
          innerOptHtml = `
            <span class="option-state-icon is-selected" aria-hidden="true">●</span>
            <span class="option-text">${escapeHtml(opt)}</span>
            <span class="option-state-tag is-selected">已选</span>
          `;
        }

        return `
          <div class="option-row">
            <button
              type="button"
              class="${cls}"
              data-question-id="${q.id}"
              data-choice="${escapeHtml(letter)}"
              ${qState.answered || q.isVoided ? "disabled" : ""}
            >
              ${innerOptHtml}
            </button>
            ${inlineWrongActions}
          </div>
        `;
      })
      .join("");

    let submitRowHtml = "";
    if (!isSingleImmediate && !qState.answered && !q.isVoided) {
      const pickedCount = (qState.pendingLetters || new Set()).size;
      submitRowHtml = `
        <div class="choice-submit-row">
          <button type="button" class="btn-primary btn-small submit-multi-btn" data-question-id="${q.id}" ${pickedCount === 0 ? "disabled" : ""}>
            提交本题（已选 ${pickedCount} 项）
          </button>
          <span class="muted small-text">选不全得一半分，错选不得分</span>
        </div>
      `;
    }

    let verdictBannerHtml = "";
    if (qState.answered && qState.result) {
      const r = qState.result;
      const sortedStd = Array.from(stdSet).filter(Boolean).sort();
      const stdDisplay = qCat === "true_false"
        ? sortedStd.map((l) => (l === "A" ? "A（正确）" : l === "B" ? "B（错误）" : l)).join("、")
        : sortedStd.join("、");
      const hasWrongOptionButtons = Array.from(userLetters).some((l) => !stdSet.has(l));
      const inlineActionsHtml = !hasWrongOptionButtons
        ? `
            <div class="inline-option-actions">
              <button type="button" class="icon-action-btn is-clarify clarify-btn" data-question-id="${q.id}" title="AI 答疑">
                <span>?</span><span>答疑</span>
              </button>
              <button type="button" class="icon-action-btn is-appeal appeal-btn" data-question-id="${q.id}" title="申诉">
                <span>⚖</span><span>申诉</span>
              </button>
            </div>
          `
        : "";

      if (r.isFullScore) {
        verdictBannerHtml = `
          <div class="question-verdict-banner is-correct" role="status">
            <div class="verdict-main">
              <span class="verdict-icon is-correct" aria-hidden="true">✓</span>
              <span class="verdict-text"><strong>回答正确</strong> · 满分 ${r.score} / ${r.maxScore} 分</span>
            </div>
          </div>
        `;
      } else if (r.isPartial) {
        verdictBannerHtml = `
          <div class="question-verdict-banner is-partial" role="status">
            <div class="verdict-main">
              <span class="verdict-icon is-partial" aria-hidden="true">◐</span>
              <span class="verdict-text"><strong>部分正确</strong> · ${r.score} / ${r.maxScore} 分（漏选得一半分，正确答案：<strong>${escapeHtml(stdDisplay)}</strong>）</span>
            </div>
            ${inlineActionsHtml}
          </div>
        `;
      } else {
        verdictBannerHtml = `
          <div class="question-verdict-banner is-wrong" role="status">
            <div class="verdict-main">
              <span class="verdict-icon is-wrong" aria-hidden="true">✕</span>
              <span class="verdict-text"><strong>回答错误</strong> · 正确答案：<strong>${escapeHtml(stdDisplay)}</strong></span>
            </div>
            ${inlineActionsHtml}
          </div>
        `;
      }
    }

    bodyHtml = `<div class="options-list">${optsHtml}</div>${submitRowHtml}${verdictBannerHtml}`;
  } else if (qCat === "fill_blank") {
    let resultHtml = "";
    if (qState.answered && qState.result) {
      const r = qState.result;
      if (r.isFullScore) {
        resultHtml = `
          <div class="feedback-box is-correct" role="status">
            <div class="verdict-main">
              <span class="verdict-icon is-correct" aria-hidden="true">✓</span>
              <strong>回答正确 · 100 / 100 分</strong>
            </div>
          </div>
        `;
      } else {
        resultHtml = `
          <div class="feedback-box is-wrong" role="status">
            <div class="wrong-action-bar" style="margin-top:0">
              <div class="verdict-main">
                <span class="verdict-icon is-wrong" aria-hidden="true">✕</span>
                <div>
                  <strong>得分：${r.score} / ${r.maxScore} 分 · ${escapeHtml(r.verdict || "")}</strong>
                  <div class="small-text" style="margin-top:4px">参考答案：<strong>${escapeHtml(q.standardAnswer || "")}</strong></div>
                  ${r.reason ? `<div class="small-text" style="margin-top:4px">${escapeHtml(r.reason)}</div>` : ""}
                </div>
              </div>
              <div class="inline-option-actions">
                <button type="button" class="icon-action-btn is-clarify clarify-btn" data-question-id="${q.id}"><span>?</span><span>答疑</span></button>
                <button type="button" class="icon-action-btn is-appeal appeal-btn" data-question-id="${q.id}"><span>⚖</span><span>申诉</span></button>
              </div>
            </div>
          </div>
        `;
      }
    }

    bodyHtml = `
      <div class="fill-input-row">
        <input
          type="text"
          class="fill-input"
          data-question-id="${q.id}"
          value="${escapeHtml(qState.userAnswer || "")}"
          placeholder="填写你的答案（与参考答案一致直接满分，否则由 AI 判定得分）"
          ${qState.answered || q.isVoided ? "disabled" : ""}
        />
        ${
          !qState.answered && !q.isVoided
            ? `<button type="button" class="btn-primary btn-small submit-fill-btn" data-question-id="${q.id}">提交答案</button>`
            : ""
        }
      </div>
      ${resultHtml}
    `;
  } else {
    let resultHtml = "";
    if (qState.answered && qState.result) {
      const g = qState.result;
      const strengthsHtml = (g.strengths || []).map((s) => `<li>${escapeHtml(s)}</li>`).join("");
      const improveHtml = (g.improvements || []).map((s) => `<li>${escapeHtml(s)}</li>`).join("");
      resultHtml = `
        <div class="feedback-box ${g.isFullScore ? "is-correct" : ""}">
          <div class="score-row">
            <span class="score-pill">${g.score} / ${g.maxScore} 分</span>
            <strong>${escapeHtml(g.verdict || "")}</strong>
          </div>
          ${strengthsHtml ? `<div><strong>亮点：</strong><ul class="feedback-list">${strengthsHtml}</ul></div>` : ""}
          ${improveHtml ? `<div><strong>补充建议：</strong><ul class="feedback-list">${improveHtml}</ul></div>` : ""}
          ${g.key_takeaway ? `<p style="margin:6px 0 0"><strong>核心记忆点：</strong>${escapeHtml(g.key_takeaway)}</p>` : ""}
          <div class="qa-rubric-box"><strong>命题打分依据：</strong>\n${escapeHtml(q.scoringRubric || g.rubricUsed || "")}</div>
        </div>
      `;
    }

    bodyHtml = `
      <div class="open-answer-area">
        <textarea
          rows="3"
          class="open-textarea"
          data-question-id="${q.id}"
          placeholder="先凭记忆作答，AI 将根据预设的打分依据评分…"
          ${qState.answered || q.isVoided ? "disabled" : ""}
        >${escapeHtml(qState.userAnswer || "")}</textarea>
      </div>
      ${
        !qState.answered && !q.isVoided
          ? `<div class="open-actions"><button type="button" class="btn-primary btn-small submit-qa-btn" data-question-id="${q.id}">提交 AI 评分</button></div>`
          : ""
      }
      ${resultHtml}
    `;
  }

  const clarifyHtml = qState.clarifyLoading
    ? `<div class="clarify-box">${inlineSpinnerHtml("AI 正在为你生成错题答疑…")}</div>`
    : qState.clarifyText
    ? `<div class="clarify-box"><strong>AI 答疑：</strong>\n${escapeHtml(qState.clarifyText)}</div>`
    : "";

  let appealHtml = "";
  if (qState.appeal) {
    const ap = qState.appeal;
    if (ap.loading) {
      appealHtml = `<div class="appeal-box">${inlineSpinnerHtml("AI 正在结合原笔记语境核查本题…")}</div>`;
    } else {
      const resolveControls =
        ap.resolved === null
          ? `
            <div class="appeal-resolve-actions">
              <button type="button" class="btn-primary btn-small appeal-accept-btn" data-question-id="${q.id}">
                认可，${qState.answered ? "保留本题" : "继续答题"}
              </button>
              <button type="button" class="btn-ghost btn-small appeal-reject-btn" data-question-id="${q.id}">
                不认可，作废本题
              </button>
            </div>
          `
          : `<p class="small-text" style="margin:8px 0 0"><strong>${ap.accepted ? "你已认可此说明" : "你选择不认可，本题已作废"}</strong></p>`;

      appealHtml = `
        <div class="appeal-box">
          <strong>AI 申诉答疑：</strong>
          <div class="appeal-response-text">${escapeHtml(ap.text || "")}</div>
          ${resolveControls}
        </div>
      `;
    }
  }

  const favCls = q.isFavorite ? "icon-action-btn is-favorited" : "icon-action-btn";
  const footerActionsHtml = q.isVoided
    ? ""
    : `
      <div class="question-footer-bar">
        <button type="button" class="${favCls} fav-btn" data-question-id="${q.id}" title="${q.isFavorite ? "取消收藏" : "收藏本题"}">
          <span>${q.isFavorite ? "★" : "☆"}</span>
          <span>${q.isFavorite ? "已收藏" : "收藏"}</span>
        </button>
        <button type="button" class="icon-action-btn is-appeal appeal-btn" data-question-id="${q.id}" title="对题目表述或选项有疑问？点击申诉">
          <span>⚖</span>
          <span>申诉</span>
        </button>
      </div>
    `;

  const quoteExpanded = Boolean(qState.quoteExpanded);
  const sourceBottomHtml =
    qState.answered && q.source_quote
      ? `
        <div class="question-source-quote ${quoteExpanded ? "is-expanded" : ""}">
          <button
            type="button"
            class="source-quote-toggle-btn"
            data-question-id="${q.id}"
            aria-expanded="${quoteExpanded ? "true" : "false"}"
          >
            <span class="source-quote-toggle-title">引用的笔记原文</span>
            <span class="source-quote-toggle-hint">${quoteExpanded ? "收起 ▴" : "点击展开 ▾"}</span>
          </button>
          ${quoteExpanded ? `<div class="source-quote-box">${escapeHtml(q.source_quote)}</div>` : ""}
        </div>
      `
      : "";

  return `
    <article class="card question-card ${q.isVoided ? "is-voided" : ""}" id="question-card-${q.id}" tabindex="-1">
      <div class="question-meta">
        <span class="badge badge-green">第 ${displayNum} 题 · ${typeLabel}</span>
        ${poolBadge}
        ${chapterBadge}
        ${qualityBadge}
        ${voidedBadge}
      </div>
      <p class="question-stem">${escapeHtml(q.stem || q.question)}</p>
      ${bodyHtml}
      ${clarifyHtml}
      ${appealHtml}
      ${footerActionsHtml}
      ${sourceBottomHtml}
    </article>
  `;
}

export function updateQuizProgress() {
  if (!state.quiz) return;
  const questions = (state.quiz.questions || []).filter((q) => !q.isVoided);
  const total = questions.length;
  let done = 0;
  let totalScore = 0;

  questions.forEach((q) => {
    const qs = state.questionStates.get(q.id);
    if (qs?.answered && qs.result) {
      done += 1;
      totalScore += Number(qs.result.score || 0);
    }
  });

  $("quizProgressLabel").textContent = `${done} / ${total}`;
  const pct = total > 0 ? Math.round((done / total) * 100) : 0;
  $("quizProgressBar").style.width = `${pct}%`;

  const completeEl = $("quizCompletionCard");
  const isCompleted = total > 0 && done === total;
  $("viewSummaryBtn")?.classList.toggle("hidden", !isCompleted);

  if (isCompleted) {
    if (!state.quizCompletedAt) {
      state.quizCompletedAt = Date.now();
    }
    const avg = Math.round(totalScore / total);
    const msg = `已完成全部 ${total} 道有效题目，平均得分 ${avg} / 100 分！可查看本轮结算分析，或对照下方引用的笔记原文。`;
    $("quizCompletionSummary").textContent = msg;
    completeEl.classList.remove("hidden");
    announceA11y(msg);
  } else {
    state.quizCompletedAt = null;
    completeEl.classList.add("hidden");
  }
}

export async function submitQuestionAnswer(qid, userAnswer, triggerBtn = null) {
  clearAlert();
  const q = getQuestionById(qid);
  if (!q || q.isVoided) return;
  const qs = state.questionStates.get(qid) || {};
  if (qs.answered) return;

  if (triggerBtn) {
    triggerBtn.disabled = true;
    triggerBtn.textContent = "评分中…";
  }

  try {
    const data = await apiPost("/api/questions/submit-answer", {
      questionId: qid,
      sessionId: state.quiz?.sessionId || "",
      userAnswer,
      ...getAiPayload(),
    });

    const updatedQ = data.question;
    const idx = state.quiz.questions.findIndex((item) => item.id === qid);
    if (idx !== -1 && updatedQ) {
      updatedQ.quizNumber = state.quiz.questions[idx].quizNumber;
      updatedQ.poolTag = state.quiz.questions[idx].poolTag;
      state.quiz.questions[idx] = updatedQ;
    }

    qs.answered = true;
    qs.userAnswer = userAnswer;
    qs.result = data.result;
    state.questionStates.set(qid, qs);

    const verdictLabel = data.result?.isFullScore
      ? "回答正确"
      : data.result?.isPartial
      ? `部分正确，得分 ${data.result.score} 分`
      : `回答错误，得分 ${data.result?.score ?? 0} 分`;
    announceA11y(verdictLabel);

    rerenderSingleCard(qid);
    await refreshPoolStats(state.quizSource);
  } catch (err) {
    showAlert(err.message, "error");
    if (triggerBtn) {
      triggerBtn.disabled = false;
      triggerBtn.textContent = "重新提交";
    }
  }
}

export async function handleOptionClick(qid, letter) {
  const q = getQuestionById(qid);
  if (!q || q.isVoided) return;
  const qs = state.questionStates.get(qid) || {};
  if (qs.answered) return;

  const qType = q.questionType || "single_choice";
  if (qType === "single_choice" || qType === "true_false") {
    await submitQuestionAnswer(qid, letter);
    return;
  }

  if (!qs.pendingLetters) qs.pendingLetters = new Set();
  if (qs.pendingLetters.has(letter)) {
    qs.pendingLetters.delete(letter);
  } else {
    qs.pendingLetters.add(letter);
  }
  state.questionStates.set(qid, qs);
  rerenderSingleCard(qid);
}

export function handleToggleSourceQuote(qid) {
  const qs = state.questionStates.get(qid);
  if (!qs) return;
  qs.quoteExpanded = !qs.quoteExpanded;
  state.questionStates.set(qid, qs);
  rerenderSingleCard(qid);
}

export async function handleFavoriteClick(qid) {
  const q = getQuestionById(qid);
  if (!q) return;
  try {
    const data = await apiPost("/api/questions/favorite", {
      questionId: qid,
      isFavorite: !q.isFavorite,
    });
    q.isFavorite = Boolean(data.question?.isFavorite);
    rerenderSingleCard(qid);
    await refreshPoolStats(state.quizSource);
  } catch (err) {
    showAlert(err.message, "error");
  }
}

export async function handleClarifyClick(qid) {
  clearAlert();
  const q = getQuestionById(qid);
  if (!q) return;
  const qs = state.questionStates.get(qid) || {};
  if (qs.clarifyLoading) return;

  qs.clarifyLoading = true;
  state.questionStates.set(qid, qs);
  rerenderSingleCard(qid);

  try {
    const data = await apiPost("/api/questions/clarify", {
      questionId: qid,
      userAnswer: qs.userAnswer || "",
      ...getAiPayload(),
    });
    qs.clarifyLoading = false;
    qs.clarifyText = data.explanation || "";
    state.questionStates.set(qid, qs);
    rerenderSingleCard(qid);
  } catch (err) {
    qs.clarifyLoading = false;
    state.questionStates.set(qid, qs);
    rerenderSingleCard(qid);
    showAlert(err.message, "error");
  }
}

export async function handleAppealClick(qid) {
  clearAlert();
  const q = getQuestionById(qid);
  if (!q || q.isVoided) return;
  const qs = state.questionStates.get(qid) || {};

  const fillEl = document.querySelector(`.fill-input[data-question-id="${qid}"]`);
  const qaEl = document.querySelector(`.open-textarea[data-question-id="${qid}"]`);
  const draft = (fillEl ? fillEl.value : qaEl ? qaEl.value : qs.userAnswer || "").trim();
  if (!qs.answered && draft) {
    qs.userAnswer = draft;
  }

  qs.appeal = { id: 0, text: "", loading: true, resolved: null, accepted: null };
  state.questionStates.set(qid, qs);
  rerenderSingleCard(qid);

  try {
    const data = await apiPost("/api/questions/appeal", {
      questionId: qid,
      userAnswer: qs.userAnswer || "",
      message: "",
      ...getAiPayload(),
    });
    qs.appeal = {
      id: data.appealId,
      text: data.response || "",
      loading: false,
      resolved: null,
      accepted: null,
    };
    state.questionStates.set(qid, qs);
    rerenderSingleCard(qid);
  } catch (err) {
    qs.appeal = null;
    state.questionStates.set(qid, qs);
    rerenderSingleCard(qid);
    showAlert(err.message, "error");
  }
}

export async function handleResolveAppeal(qid, accepted) {
  clearAlert();
  const q = getQuestionById(qid);
  const qs = state.questionStates.get(qid) || {};
  if (!q || !qs.appeal) return;

  try {
    const data = await apiPost("/api/questions/appeal/resolve", {
      questionId: qid,
      appealId: qs.appeal.id || 0,
      accepted,
    });
    qs.appeal.resolved = true;
    qs.appeal.accepted = accepted;
    if (!accepted) {
      q.isVoided = true;
      if (data.question) {
        q.voidReason = data.question.voidReason || "";
      }
    }
    state.questionStates.set(qid, qs);
    rerenderSingleCard(qid);
    await refreshPoolStats(state.quizSource);
  } catch (err) {
    showAlert(err.message, "error");
  }
}

export function handleQuizShortcut(e) {
  if (!state.quiz || !(state.quiz.questions || []).length) return false;
  const activeQuestions = state.quiz.questions.filter((q) => !q.isVoided);
  if (!activeQuestions.length) return false;

  const targetQ =
    activeQuestions.find((q) => !state.questionStates.get(q.id)?.answered) ||
    activeQuestions[activeQuestions.length - 1];
  const qs = state.questionStates.get(targetQ.id) || {};

  if (["1", "2", "3", "4"].includes(e.key) && !qs.answered) {
    const idx = Number(e.key) - 1;
    const opts = targetQ.options || [];
    if (idx < opts.length) {
      e.preventDefault();
      const letters = targetQ.questionCategory === "true_false" ? ["A", "B"] : ["A", "B", "C", "D"];
      handleOptionClick(targetQ.id, letters[idx]);
      return true;
    }
  }

  if (e.key === "Enter" && !qs.answered && qs.pendingLetters && qs.pendingLetters.size > 0) {
    e.preventDefault();
    const letters = Array.from(qs.pendingLetters).sort().join("");
    submitQuestionAnswer(targetQ.id, letters);
    return true;
  }

  if (e.key.toLowerCase() === "f") {
    e.preventDefault();
    handleFavoriteClick(targetQ.id);
    return true;
  }

  return false;
}
