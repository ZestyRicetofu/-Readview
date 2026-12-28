/** Quiz scheme repository client, Settings scheme table renderer, and CRUD actions. */

import { apiGet, apiPost } from "./api.js";
import {
  applySchemeToBuilder,
  formatSchemeSummary,
  getAllQuizSchemes,
  getDefaultQuizScheme,
  getSchemeById,
  syncBuilderUi,
  syncChoiceModeHints,
} from "./builder.js";
import {
  DIFFICULTY_LABELS,
  FALLBACK_INITIAL_SCHEME,
  LEGACY_SCHEMES_STORAGE_KEY,
  hooks,
  normalizeCounts,
  normalizeSourcesList,
  state,
} from "./state.js";
import { $, escapeHtml, showAlert } from "./utils.js";

export function renderSettingsSchemes() {
  const selectEl = $("defaultSchemeSelect");
  const listEl = $("settingsSchemesList");
  const schemes = getAllQuizSchemes();
  const defScheme = getDefaultQuizScheme();
  state.prefs.defaultSchemeId = defScheme.id;

  if (selectEl) {
    selectEl.innerHTML = schemes
      .map((s) => `<option value="${escapeHtml(s.id)}">${escapeHtml(s.name)}</option>`)
      .join("");
    selectEl.value = defScheme.id;
  }

  if (listEl) {
    const canDelete = schemes.length > 1;
    listEl.innerHTML = schemes
      .map((s) => {
        const isDef = s.id === defScheme.id;
        const summary = formatSchemeSummary(s.counts, s.sources, s.difficulty);
        const usageText = s.usageCount > 0 ? `已使用 ${s.usageCount} 次` : "";
        const noteHtml = s.note
          ? `<div class="settings-scheme-note" data-tooltip-full="${escapeHtml(s.note)}" data-tooltip-only-truncated="true">${escapeHtml(s.note)}</div>`
          : "";
        return `
          <div class="settings-scheme-item">
            <div class="settings-scheme-info">
              <div class="settings-scheme-title">
                <span>${escapeHtml(s.name)}</span>
                ${isDef ? `<span class="scheme-default-pill">默认</span>` : ""}
              </div>
              ${noteHtml}
              <div class="settings-scheme-sub">${escapeHtml(summary)}${usageText ? " · " + escapeHtml(usageText) : ""}</div>
            </div>
            <div class="settings-scheme-actions">
              ${
                isDef
                  ? ""
                  : `<button type="button" class="btn-ghost btn-small settings-set-default-scheme-btn" data-scheme-id="${escapeHtml(s.id)}">设为默认</button>`
              }
              <button type="button" class="btn-ghost btn-small settings-edit-scheme-btn" data-scheme-id="${escapeHtml(s.id)}">编辑</button>
              <button
                type="button"
                class="btn-ghost btn-small settings-del-scheme-btn"
                data-scheme-id="${escapeHtml(s.id)}"
                ${canDelete ? "" : 'disabled title="至少保留一个方案"'}
              >删除</button>
            </div>
          </div>
        `;
      })
      .join("");
  }
}

export function syncDefaultControlsToViews() {
  renderSettingsSchemes();
  if ($("defaultDateDaysSelect")) $("defaultDateDaysSelect").value = state.prefs.defaultDateDays;
  if ($("themeModeSelect")) $("themeModeSelect").value = state.prefs.theme || "system";
  if ($("enableMultipleChoice")) $("enableMultipleChoice").checked = Boolean(state.prefs.enableMultipleChoice);
  if ($("enableIndefiniteChoice")) $("enableIndefiniteChoice").checked = Boolean(state.prefs.enableIndefiniteChoice);

  syncChoiceModeHints();
  syncBuilderUi("date");
  syncBuilderUi("book");
  syncBuilderUi("suggest");
}

export function applySchemesSnapshot(data, options = {}) {
  const list = Array.isArray(data?.schemes) && data.schemes.length ? data.schemes : [FALLBACK_INITIAL_SCHEME];
  state.schemes = list;
  const defId = data?.defaultSchemeId || list.find((s) => s.isDefault)?.id || list[0].id;
  state.prefs.defaultSchemeId = defId;
  const defScheme = getDefaultQuizScheme();

  ["date", "book", "suggest"].forEach((m) => {
    const b = state.builders[m];
    if (options.applyMode === m && options.appliedScheme) {
      applySchemeToBuilder(m, options.appliedScheme, { collapse: Boolean(options.collapse) });
      return;
    }
    if (b.isDirty && !options.forceDefault) {
      syncBuilderUi(m);
      return;
    }
    const matched = b.schemeId ? getSchemeById(b.schemeId) : null;
    if (options.forceDefault) {
      applySchemeToBuilder(m, defScheme, { collapse: options.collapse ?? !b.expanded });
    } else if (matched && (options.syncMatched || matched.id === options.updatedId)) {
      applySchemeToBuilder(m, matched, { collapse: !b.expanded });
    } else if (!matched) {
      applySchemeToBuilder(m, defScheme, { collapse: !b.expanded });
    } else {
      syncBuilderUi(m);
    }
  });

  renderSettingsSchemes();
}

export async function loadSchemesFromServer() {
  try {
    const legacyRaw = localStorage.getItem(LEGACY_SCHEMES_STORAGE_KEY);
    if (legacyRaw) {
      try {
        const parsed = JSON.parse(legacyRaw);
        if (Array.isArray(parsed) && parsed.length) {
          for (const item of parsed) {
            if (!item || !item.name) continue;
            await apiPost("/api/schemes", {
              name: String(item.name).slice(0, 40),
              note: String(item.note || "").slice(0, 120),
              counts: normalizeCounts(item.counts),
              sources: normalizeSourcesList(item.sources),
              difficulty: DIFFICULTY_LABELS[item.difficulty] ? item.difficulty : "medium",
              isDefault: false,
            }).catch(() => null);
          }
        }
      } catch {
        // Ignore malformed legacy payload.
      }
      localStorage.removeItem(LEGACY_SCHEMES_STORAGE_KEY);
    }

    const data = await apiGet("/api/schemes");
    applySchemesSnapshot(data, { forceDefault: true, collapse: true });
  } catch {
    renderSettingsSchemes();
  }
}

export async function deleteSchemeById(schemeId) {
  if (getAllQuizSchemes().length <= 1) {
    showAlert("至少需要保留一个答题方案。", "warning");
    return;
  }
  try {
    const data = await apiPost("/api/schemes/delete", { id: schemeId });
    applySchemesSnapshot(data, { syncMatched: true });
  } catch (err) {
    showAlert(err.message, "error");
  }
}

export async function setDefaultSchemeById(schemeId) {
  try {
    const data = await apiPost("/api/schemes/set-default", { id: schemeId });
    applySchemesSnapshot(data, { forceDefault: true });
    hooks.savePreferences();
  } catch (err) {
    showAlert(err.message, "error");
  }
}
