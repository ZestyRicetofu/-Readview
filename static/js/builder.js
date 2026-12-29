/** Collapsible quiz builder drawer, ratio allocator, and pool sufficiency evaluation. */

import { apiPost, getAllowedChoiceTypes } from "./api.js";
import {
  CAT_LABELS,
  CAT_SHORT_LABELS,
  DIFFICULTY_LABELS,
  FALLBACK_INITIAL_SCHEME,
  SOURCE_LABELS,
  allocateCountsByRatio,
  normalizeCounts,
  normalizeSourcesList,
  state,
} from "./state.js";
import { $, escapeHtml } from "./utils.js";
import { iconSvg } from "./icons.js";

export function getAllQuizSchemes() {
  return state.schemes && state.schemes.length ? state.schemes : [FALLBACK_INITIAL_SCHEME];
}

export function getSchemeById(schemeId) {
  return getAllQuizSchemes().find((s) => s.id === schemeId) || null;
}

export function getDefaultQuizScheme() {
  const schemes = getAllQuizSchemes();
  return (
    schemes.find((s) => s.isDefault) ||
    getSchemeById(state.prefs.defaultSchemeId) ||
    schemes[0] ||
    FALLBACK_INITIAL_SCHEME
  );
}

export function formatSchemeSummary(counts, sources, difficulty) {
  const c = counts || {};
  const typeParts = [];
  ["choice", "true_false", "fill_blank", "qa"].forEach((k) => {
    const n = Number(c[k] || 0);
    if (n > 0) typeParts.push(`${CAT_SHORT_LABELS[k]} ${n}`);
  });
  const typeText = typeParts.length ? typeParts.join(" + ") : "未选题型";
  const srcArr = sources instanceof Set ? Array.from(sources) : Array.isArray(sources) ? sources : ["new"];
  const srcText = srcArr.map((s) => SOURCE_LABELS[s] || s).join("/");
  const diffText = DIFFICULTY_LABELS[difficulty] || "理解应用";
  return `${typeText} · ${srcText || "未选来源"} · ${diffText}`;
}

export function suggestSchemeName(builder) {
  if (!builder) return "自定义方案 · 5题";
  const c = builder.counts || {};
  const parts = [];
  ["choice", "true_false", "fill_blank", "qa"].forEach((k) => {
    const n = Number(c[k] || 0);
    if (n > 0) parts.push(`${CAT_SHORT_LABELS[k]}${n}`);
  });
  const total = Number(c.choice || 0) + Number(c.true_false || 0) + Number(c.fill_blank || 0) + Number(c.qa || 0);
  return `${parts.slice(0, 2).join("+") || "自定义"} · ${total}题`;
}

export function syncChoiceModeHints() {
  const isSingleOnly = !state.prefs.enableMultipleChoice && !state.prefs.enableIndefiniteChoice;
  document.querySelectorAll(".choice-single-hint-row").forEach((el) => {
    el.classList.toggle("hidden", !isSingleOnly);
  });
}

export function getDifficultySelectId(mode) {
  return mode === "date"
    ? "dateQuestionDifficulty"
    : mode === "suggest"
    ? "suggestQuestionDifficulty"
    : "questionDifficulty";
}

export function evaluatePoolSufficiency(mode) {
  const b = state.builders[mode];
  if (!b) return false;
  const prefix = mode;
  const banner = $(`${prefix}PoolStatusBanner`);
  const btn = $(
    mode === "date"
      ? "dateGenerateQuizBtn"
      : mode === "suggest"
      ? "suggestGenerateQuizBtn"
      : "generateQuizBtn"
  );
  if (!banner || !btn) return false;

  const totalRequested = b.counts.choice + b.counts.true_false + b.counts.fill_blank + b.counts.qa;
  const hasNotes =
    mode === "date"
      ? state.dateSelectedIds.size > 0
      : mode === "suggest"
      ? state.suggestSelectedIds.size > 0
      : state.bookSelectedIds.size > 0;

  if (totalRequested <= 0) {
    banner.className = "pool-check-banner is-warn";
    banner.textContent = "请至少将一种题型数量设为大于 0";
    btn.disabled = true;
    btn.textContent = "开始答题";
    return false;
  }

  if (b.sources.size === 0) {
    banner.className = "pool-check-banner is-warn";
    banner.textContent = "请至少选择一种问题种类";
    btn.disabled = true;
    btn.textContent = "开始答题";
    return false;
  }

  const histSources = Array.from(b.sources).filter((s) => s !== "new");
  const avail = { choice: 0, true_false: 0, fill_blank: 0, qa: 0 };
  histSources.forEach((s) => {
    const p = b.poolStats[s] || {};
    Object.keys(avail).forEach((cat) => {
      avail[cat] += Number(p[cat] || 0);
    });
  });

  const hasNew = b.sources.has("new");
  if (!hasNew) {
    const shortfalls = [];
    Object.keys(avail).forEach((cat) => {
      const gap = b.counts[cat] - avail[cat];
      if (gap > 0) {
        shortfalls.push(`${CAT_LABELS[cat]}缺 ${gap} 题`);
      }
    });
    if (shortfalls.length > 0) {
      banner.className = "pool-check-banner is-warn";
      banner.textContent = `历史题库不足（${shortfalls.join("、")}），请勾选「新题」或调小数量`;
      btn.disabled = true;
      btn.textContent = "开始答题";
      return false;
    }
    banner.className = "pool-check-banner is-ok";
    banner.textContent = `题量就绪 · 历史题 ${totalRequested} 题`;
    btn.disabled = false;
    btn.textContent = `开始答题（${totalRequested} 题）`;
    return true;
  }

  if (!hasNotes) {
    const anyShortfall = Object.keys(avail).some((cat) => b.counts[cat] > avail[cat]);
    if (anyShortfall) {
      banner.className = "pool-check-banner is-warn";
      banner.textContent = "请先在下方勾选至少一条笔记";
      btn.disabled = true;
      btn.textContent = "开始答题";
      return false;
    }
  }

  banner.className = "pool-check-banner is-ok";
  banner.textContent = `题量就绪 · ${totalRequested} 题`;
  btn.disabled = false;
  btn.textContent = `开始答题（${totalRequested} 题）`;
  return true;
}

export function syncBuilderUi(mode) {
  const b = state.builders[mode];
  if (!b) return;
  const prefix = mode;
  const card = $(`${prefix}QuizBar`);
  const drawer = $(`${prefix}BuilderDrawer`);
  const toggleBtn = $(`${prefix}BuilderToggleBtn`);

  if (card) card.classList.toggle("is-collapsed", !b.expanded);
  if (drawer) drawer.classList.toggle("hidden", !b.expanded);
  if (toggleBtn) {
    toggleBtn.setAttribute("aria-expanded", b.expanded ? "true" : "false");
    toggleBtn.innerHTML = `${b.expanded ? "收起配置" : "调整配置"} ${iconSvg("ic-action-chevron", { className: b.expanded ? "rv-chevron is-up" : "rv-chevron" })}`;
  }

  const total = b.counts.choice + b.counts.true_false + b.counts.fill_blank + b.counts.qa;
  b.totalCount = total;

  const matchedScheme = !b.isDirty && b.schemeId ? getSchemeById(b.schemeId) : null;
  const isDefaultScheme = Boolean(matchedScheme && matchedScheme.id === state.prefs.defaultSchemeId);
  const tagEl = $(`${prefix}SchemeTag`);
  const nameEl = $(`${prefix}SchemeName`);
  const metaEl = $(`${prefix}SchemeMeta`);
  const noteEl = $(`${prefix}SchemeNote`);

  if (tagEl) {
    tagEl.classList.remove("is-once", "is-custom");
    if (matchedScheme) {
      if (isDefaultScheme) {
        tagEl.textContent = "默认方案";
      } else {
        tagEl.textContent = "已存方案";
        tagEl.classList.add("is-custom");
      }
    } else {
      tagEl.textContent = "仅本次";
      tagEl.classList.add("is-once");
    }
  }
  if (nameEl) {
    nameEl.textContent = matchedScheme ? matchedScheme.name : `临时配置 · ${total}题`;
  }
  if (metaEl) {
    metaEl.textContent = formatSchemeSummary(b.counts, b.sources, b.difficulty);
  }
  if (noteEl) {
    const noteText = matchedScheme && matchedScheme.note ? String(matchedScheme.note).trim() : "";
    if (noteText) {
      noteEl.textContent = noteText;
      noteEl.classList.remove("hidden");
      noteEl.dataset.tooltipFull = noteText;
      noteEl.dataset.tooltipOnlyTruncated = "true";
    } else {
      noteEl.textContent = "";
      noteEl.classList.add("hidden");
      delete noteEl.dataset.tooltipFull;
    }
  }

  const schemesGrid = $(`${prefix}SchemesGrid`);
  if (schemesGrid) {
    const schemes = getAllQuizSchemes();
    const canDelete = schemes.length > 1;
    schemesGrid.innerHTML = schemes
      .map((s) => {
        const activeCls = matchedScheme && matchedScheme.id === s.id ? "is-active" : "";
        const isDef = s.id === state.prefs.defaultSchemeId;
        const summary = formatSchemeSummary(s.counts, s.sources, s.difficulty);
        const cardNote = s.note
          ? `<div class="scheme-card-note" data-tooltip-full="${escapeHtml(s.note)}" data-tooltip-only-truncated="true">${escapeHtml(s.note)}</div>`
          : "";
        return `
          <div class="scheme-card ${activeCls}" role="button" tabindex="0" data-scheme-id="${escapeHtml(s.id)}">
            <div class="scheme-card-top">
              <span class="scheme-card-title">${escapeHtml(s.name)}</span>
              <span class="scheme-card-badges">
                ${isDef ? `<span class="scheme-default-pill">默认</span>` : ""}
                ${
                  canDelete
                    ? `<button type="button" class="scheme-delete-btn" data-delete-scheme="${escapeHtml(s.id)}" title="删除方案" aria-label="删除方案">×</button>`
                    : ""
                }
              </span>
            </div>
            <div class="scheme-card-meta">${escapeHtml(summary)}</div>
            ${cardNote}
          </div>
        `;
      })
      .join("");
  }

  if ($(`${prefix}SliderChoice`)) $(`${prefix}SliderChoice`).value = b.counts.choice;
  if ($(`${prefix}SliderTf`)) $(`${prefix}SliderTf`).value = b.counts.true_false;
  if ($(`${prefix}SliderFill`)) $(`${prefix}SliderFill`).value = b.counts.fill_blank;
  if ($(`${prefix}SliderQa`)) $(`${prefix}SliderQa`).value = b.counts.qa;

  if ($(`${prefix}CountChoice`)) $(`${prefix}CountChoice`).textContent = `${b.counts.choice} 题`;
  if ($(`${prefix}CountTf`)) $(`${prefix}CountTf`).textContent = `${b.counts.true_false} 题`;
  if ($(`${prefix}CountFill`)) $(`${prefix}CountFill`).textContent = `${b.counts.fill_blank} 题`;
  if ($(`${prefix}CountQa`)) $(`${prefix}CountQa`).textContent = `${b.counts.qa} 题`;

  const totalInput = $(`${prefix}TotalCountInput`);
  if (totalInput) {
    totalInput.value = String(total > 0 ? total : 1);
  }
  const diffSelect = $(getDifficultySelectId(mode));
  if (diffSelect) {
    diffSelect.value = b.difficulty || "medium";
  }

  document.querySelectorAll(`.source-checkbox[data-mode="${mode}"]`).forEach((cb) => {
    cb.checked = b.sources.has(cb.value);
  });

  if ($(`${prefix}PoolWrong`)) $(`${prefix}PoolWrong`).textContent = String(b.poolStats.wrong?.total || 0);
  if ($(`${prefix}PoolFavorite`)) $(`${prefix}PoolFavorite`).textContent = String(b.poolStats.favorite?.total || 0);
  if ($(`${prefix}PoolExisting`)) $(`${prefix}PoolExisting`).textContent = String(b.poolStats.existing?.total || 0);

  evaluatePoolSufficiency(mode);
}

export function applySchemeToBuilder(mode, scheme, options = {}) {
  const b = state.builders[mode];
  const target = scheme || getDefaultQuizScheme();
  if (!b || !target) return;
  const counts = normalizeCounts(target.counts);
  b.schemeId = target.id;
  b.schemeName = target.name;
  b.schemeNote = target.note || "";
  b.isDirty = false;
  b.counts = counts;
  b.totalCount = counts.choice + counts.true_false + counts.fill_blank + counts.qa;
  b.difficulty = DIFFICULTY_LABELS[target.difficulty] ? target.difficulty : "medium";
  b.sources = new Set(normalizeSourcesList(target.sources));
  if (options.collapse) {
    b.expanded = false;
  }
  syncBuilderUi(mode);
}

export function setBuilderTotalCount(mode, nextTotal) {
  const b = state.builders[mode];
  if (!b) return;
  const safeTotal = Math.max(1, Math.min(20, Math.round(Number(nextTotal) || 1)));
  const currentSum = b.counts.choice + b.counts.true_false + b.counts.fill_blank + b.counts.qa;
  const ratios = currentSum > 0 ? b.counts : FALLBACK_INITIAL_SCHEME.counts;
  b.isDirty = true;
  b.schemeId = "";
  b.totalCount = safeTotal;
  b.counts = allocateCountsByRatio(safeTotal, ratios);
  syncBuilderUi(mode);
}

export function getScopeForMode(mode) {
  if (mode === "date") {
    return {
      mode: "date",
      startDate: $("dateStartInput")?.value.trim() || "",
      endDate: $("dateEndInput")?.value.trim() || "",
    };
  }
  if (mode === "suggest") {
    const active = (state.suggestData?.recommendations || []).find(
      (item) => item.id === state.suggestSelectedId
    );
    if (active?.scope) {
      return {
        mode: "suggest",
        ruleId: active.scope.ruleId || active.ruleId || "",
        bookIds: Array.isArray(active.scope.bookIds) ? [...active.scope.bookIds] : [],
      };
    }
    return {
      mode: "suggest",
      bookIds: [],
    };
  }
  return {
    mode: "book",
    bookId: state.selectedBookId || "",
  };
}

export async function refreshPoolStats(mode) {
  try {
    const data = await apiPost("/api/questions/pool-stats", {
      scope: getScopeForMode(mode),
      allowedChoiceTypes: getAllowedChoiceTypes(),
    });
    state.builders[mode].poolStats = data;
    syncBuilderUi(mode);
  } catch {
    // Keep zero counts on failure without interrupting reading notes.
  }
}
