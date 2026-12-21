/** Background job submission, polling, progress bar rendering, and cancellation. */

import { apiGet, apiPost, getAuthPayload, hasWeReadAuthConfigured } from "./api.js";
import { hooks, state } from "./state.js";
import { $, announceA11y, clearAlert, escapeHtml, showAlert } from "./utils.js";

let pollTimer = null;

export function renderGlobalJobBanner() {
  const banner = $("globalJobBanner");
  if (!banner) return;
  const job = state.activeJob;
  if (!job || (job.status !== "queued" && job.status !== "running" && job.status !== "cancelling")) {
    banner.classList.add("hidden");
    banner.innerHTML = "";
    return;
  }

  const pct = Math.max(0, Math.min(100, Math.round(Number(job.progress || 0))));
  const typeTitle = job.jobType === "sync" ? "阅读数据后台同步" : "后台智能组卷";
  const detail = escapeHtml(job.detail || "正在执行…");
  const cancelling = job.status === "cancelling";

  banner.classList.remove("hidden");
  banner.innerHTML = `
    <div class="job-banner-top">
      <div class="job-banner-meta">
        <strong>${escapeHtml(typeTitle)}</strong>
        <span class="muted small-text">${detail}</span>
      </div>
      <div class="job-banner-actions">
        <span class="badge badge-neutral">${pct}%</span>
        <button type="button" id="cancelActiveJobBtn" class="btn-ghost btn-small" ${cancelling ? "disabled" : ""}>
          ${cancelling ? "正在取消…" : "取消"}
        </button>
      </div>
    </div>
    <div class="job-progress-track" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100">
      <div class="job-progress-fill" style="width:${pct}%"></div>
    </div>
  `;
}

function stopJobPolling() {
  if (pollTimer !== null) {
    window.clearTimeout(pollTimer);
    pollTimer = null;
  }
}

async function pollJobTick(jobId) {
  stopJobPolling();
  try {
    const job = await apiGet(`/api/jobs/${encodeURIComponent(jobId)}`);
    state.activeJob = job;
    renderGlobalJobBanner();

    if (job.status === "queued" || job.status === "running" || job.status === "cancelling") {
      pollTimer = window.setTimeout(() => pollJobTick(jobId), 700);
      return;
    }

    state.readingSyncStatus.isSyncing = false;
    hooks.renderReadingSyncStatus();

    if (job.status === "completed") {
      const res = job.result || {};
      if (job.jobType === "sync") {
        if (res.status) {
          state.readingSyncStatus = { ...state.readingSyncStatus, ...res.status };
          hooks.renderReadingSyncStatus();
        }
        const info = res.sync || {};
        const warns = Array.isArray(info.warnings) ? info.warnings.filter(Boolean) : [];
        const warnText = warns.length ? `（部分警告：${warns[0]}）` : "";
        const msg = `同步完成：检查 ${info.booksCheckedForNotes || 0} 本书目，更新 ${info.notesUpserted || 0} 条笔记。${warnText}`;
        showAlert(msg, warns.length || info.failedBooks > 0 ? "warning" : "info");
        announceA11y(msg);
        if (res.upgradeInfo?.message) {
          showAlert(res.upgradeInfo.message, "warning");
        }
        await hooks.onSyncJobCompleted();
      }
      state.activeJob = null;
      renderGlobalJobBanner();
      return;
    }

    if (job.status === "cancelled") {
      showAlert("后台任务已取消。", "info");
    } else {
      showAlert(`后台任务失败：${job.errorMessage || "未知错误"}`, "error");
    }
    state.activeJob = null;
    renderGlobalJobBanner();
  } catch (err) {
    state.readingSyncStatus.isSyncing = false;
    hooks.renderReadingSyncStatus();
    state.activeJob = null;
    renderGlobalJobBanner();
    showAlert(`查询任务状态失败：${err.message}`, "error");
  }
}

export async function startSyncJob(forceFull = false) {
  if (!hasWeReadAuthConfigured()) {
    hooks.openSettingsModal("api");
    showAlert("请先配置微信读书 API Key，再同步阅读数据。", "info", "apiModalAlert");
    return;
  }
  if (state.readingSyncStatus.isSyncing) return;

  clearAlert();
  state.readingSyncStatus.isSyncing = true;
  hooks.renderReadingSyncStatus();

  try {
    const job = await apiPost("/api/jobs/sync", {
      ...getAuthPayload(),
      forceFull: Boolean(forceFull),
      year: state.calendarYear,
      month: state.calendarMonth,
    });
    state.activeJob = job;
    renderGlobalJobBanner();
    await pollJobTick(job.jobId);
  } catch (err) {
    state.readingSyncStatus.isSyncing = false;
    hooks.renderReadingSyncStatus();
    showAlert(`启动同步任务失败：${err.message}`, "error");
  }
}

export async function cancelActiveJob() {
  const job = state.activeJob;
  if (!job?.jobId) return;
  try {
    const updated = await apiPost(`/api/jobs/${encodeURIComponent(job.jobId)}/cancel`, {});
    state.activeJob = updated;
    renderGlobalJobBanner();
  } catch (err) {
    showAlert(`取消任务失败：${err.message}`, "error");
  }
}
