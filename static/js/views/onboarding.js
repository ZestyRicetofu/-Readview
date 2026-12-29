/** First-time onboarding walkthrough with an interactive built-in sample question and API setup guide. */

import { hasAiConfigured, hasWeReadAuthConfigured } from "../api.js";
import { state } from "../state.js";
import { $, closeModal, copyTextToClipboard, escapeHtml, openModal, showAlert } from "../utils.js";
import { openSettingsModal } from "./home.js";
import { savePreferences, syncMockModeUi } from "./settings.js";
import { iconSvg } from "../icons.js";

export const ONBOARDING_STORAGE_KEY = "readview_onboarding_v1";
export const STUDENT_AUTH_REFERRAL_URL =
  "https://weread.qq.com/misc-next/student-auth?fromVid=522405021&fromExtInfo=Ekd1GAEtN0xf4Da660CTn5AQ3UbBzXGE0CncDtt3Uj6k54Un3117I38Kn99n9IM1OO6dU7Iw";

const TOTAL_STEPS = 5;

const SAMPLE_QUESTION = {
  bookTitle: "思考，快与慢",
  chapterTitle: "第 1 章 · 一张人物表",
  quote:
    "系统 1 的运行是无意识且快速的，不怎么费脑力，没有感觉，完全处于自主控制状态；系统 2 将注意力转移到需要费脑力的大脑活动上来，例如复杂的运算。",
  stem: "根据上述划线内容，当你走在熟悉的小区路上边走边听播客，几乎不需要思考下一步迈哪只脚时，主要是由哪个系统在主导？",
  options: [
    { key: "A", text: "A. 系统 1：无意识、快速且几乎不消耗注意力" },
    { key: "B", text: "B. 系统 2：需要主动集中注意力才能维持步行" },
    { key: "C", text: "C. 两者均未参与，完全属于机械反射" },
    { key: "D", text: "D. 必须由系统 2 实时计算每一步重心后才能迈出" },
  ],
  answer: "A",
  explanation: "日常熟悉的动作与直觉反应由「系统 1」自动接管，只有遇到陌生或需要精细计算的情境才会唤醒「系统 2」。",
};

const onboardingState = {
  step: 0,
  sampleChoice: null,
  sampleQuoteExpanded: false,
};

const BRAND_MARK_SVG = `
  <svg class="onboarding-brand-svg" viewBox="0 0 512 512" fill="none" aria-hidden="true">
    <path d="M332 80H136C118.327 80 104 94.327 104 112V400C104 417.673 118.327 432 136 432H376C393.673 432 408 417.673 408 400V176" stroke="#FAF8F3" stroke-width="26" stroke-linecap="butt" stroke-linejoin="round" />
    <path d="M368 80H376C393.673 80 408 94.327 408 112V144" stroke="#FAF8F3" stroke-width="26" stroke-linecap="butt" stroke-linejoin="round" />
    <line x1="166" y1="80" x2="166" y2="432" stroke="#FAF8F3" stroke-width="26" />
    <line x1="220" y1="192" x2="352" y2="192" stroke="#FAF8F3" stroke-width="24" />
    <line x1="220" y1="244" x2="352" y2="244" stroke="#D4862F" stroke-width="24" />
    <line x1="220" y1="296" x2="312" y2="296" stroke="#FAF8F3" stroke-width="24" />
  </svg>
`;

export function shouldShowOnboarding() {
  try {
    if (localStorage.getItem(ONBOARDING_STORAGE_KEY)) {
      return false;
    }
    const isExistingUser =
      hasWeReadAuthConfigured() ||
      hasAiConfigured() ||
      Boolean(state.readingSyncStatus?.hasData);
    if (isExistingUser) {
      localStorage.setItem(ONBOARDING_STORAGE_KEY, "auto_existing");
      return false;
    }
    return true;
  } catch {
    return false;
  }
}

function markOnboardingDone(reason = "completed") {
  try {
    localStorage.setItem(ONBOARDING_STORAGE_KEY, reason);
  } catch {
    // Ignore storage quota / privacy errors
  }
}

export function openOnboardingModal(startStep = 0) {
  onboardingState.step = Math.max(0, Math.min(TOTAL_STEPS - 1, Number(startStep) || 0));
  if (startStep === 0) {
    onboardingState.sampleChoice = null;
    onboardingState.sampleQuoteExpanded = false;
  }
  renderOnboardingStep();
  openModal("onboardingModal");
}

export function closeOnboardingModal(markDone = true) {
  if (markDone) {
    markOnboardingDone("completed");
  }
  closeModal("onboardingModal");
}

export function stepOnboarding(delta) {
  const next = onboardingState.step + Number(delta || 0);
  if (next < 0) return;
  if (next >= TOTAL_STEPS) {
    closeOnboardingModal(true);
    return;
  }
  onboardingState.step = next;
  renderOnboardingStep();
}

export function jumpOnboardingStep(stepIndex) {
  const target = Math.max(0, Math.min(TOTAL_STEPS - 1, Number(stepIndex) || 0));
  onboardingState.step = target;
  renderOnboardingStep();
}

export function handleOnboardingSampleClick(letter) {
  if (!letter) return;
  onboardingState.sampleChoice = String(letter).toUpperCase();
  renderOnboardingStep();
}

export function handleOnboardingResetSample() {
  onboardingState.sampleChoice = null;
  onboardingState.sampleQuoteExpanded = false;
  renderOnboardingStep();
}

export function handleOnboardingToggleQuote() {
  onboardingState.sampleQuoteExpanded = !onboardingState.sampleQuoteExpanded;
  renderOnboardingStep();
}

export function handleOnboardingGoApi() {
  closeOnboardingModal(true);
  openSettingsModal("api");
}

export function handleOnboardingEnableMock() {
  const toggle = $("mockModeToggle");
  if (toggle) {
    toggle.checked = true;
    syncMockModeUi();
    savePreferences();
  }
  closeOnboardingModal(true);
  showAlert("已为你开启「免 Key 演示模式」，可先体验出题与答题流程，随时可在设置中接入真实 API。", "info");
}

function renderStepWelcome() {
  return `
    <div class="onboarding-hero">
      <div class="onboarding-brand-tile">${BRAND_MARK_SVG}</div>
      <div class="onboarding-eyebrow">欢迎使用</div>
      <h3 class="onboarding-title">书问 Readview</h3>
      <p class="onboarding-lead">来自书中的问题，书写新的问题。将你在微信读书中的划线与想法，转化为温和、有启发的主动回忆练习。</p>
    </div>
    <div class="onboarding-mini-grid">
      <div class="onboarding-mini-card">
        <span class="onboarding-mini-icon" aria-hidden="true">${iconSvg("ic-review-book")}</span>
        <strong>同步阅读与笔记</strong>
        <p class="muted small-text">将书架、划线与想法同步至本地。</p>
      </div>
      <div class="onboarding-mini-card">
        <span class="onboarding-mini-icon" aria-hidden="true">${iconSvg("ic-nav-review")}</span>
        <strong>AI 辅助温习</strong>
        <p class="muted small-text">围绕笔记生成测验，支持答疑与申诉。</p>
      </div>
      <div class="onboarding-mini-card">
        <span class="onboarding-mini-icon" aria-hidden="true">${iconSvg("ic-nav-profile")}</span>
        <strong>阅读与答题统计</strong>
        <p class="muted small-text">回顾阅读日历、答题表现与积累。</p>
      </div>
    </div>
  `;
}

function renderStepSample() {
  const picked = onboardingState.sampleChoice;
  const answered = Boolean(picked);
  const isCorrect = picked === SAMPLE_QUESTION.answer;
  const quoteExpanded = onboardingState.sampleQuoteExpanded;

  const optsHtml = SAMPLE_QUESTION.options
    .map((opt) => {
      let cls = "option-btn onboarding-sample-opt";
      let inner = `<span class="option-text">${escapeHtml(opt.text)}</span>`;
      if (answered) {
        const isStd = opt.key === SAMPLE_QUESTION.answer;
        const isUser = opt.key === picked;
        if (isStd && isUser) {
          cls += " is-correct is-picked";
          inner = `
            <span class="option-state-icon is-correct" aria-hidden="true">${iconSvg("ic-status-correct")}</span>
            <span class="option-text">${escapeHtml(opt.text)}</span>
            <span class="option-state-tag is-correct">答对了</span>
          `;
        } else if (isStd) {
          cls += " is-correct is-missed";
          inner = `
            <span class="option-state-icon is-correct" aria-hidden="true">${iconSvg("ic-status-correct")}</span>
            <span class="option-text">${escapeHtml(opt.text)}</span>
            <span class="option-state-tag is-correct">正确答案</span>
          `;
        } else if (isUser) {
          cls += " is-wrong";
          inner = `
            <span class="option-state-icon is-wrong" aria-hidden="true">${iconSvg("ic-status-wrong")}</span>
            <span class="option-text">${escapeHtml(opt.text)}</span>
            <span class="option-state-tag is-wrong">答错了</span>
          `;
        } else {
          cls += " is-dimmed";
        }
      }
      return `
        <button
          type="button"
          class="${cls}"
          data-onboarding-choice="${opt.key}"
          ${answered ? "disabled" : ""}
        >${inner}</button>
      `;
    })
    .join("");

  const verdictHtml = answered
    ? `
      <div class="question-verdict-banner ${isCorrect ? "is-correct" : "is-wrong"}" role="status">
        <div class="verdict-main">
          <span class="verdict-icon ${isCorrect ? "is-correct" : "is-wrong"}" aria-hidden="true">${iconSvg(isCorrect ? "ic-status-correct" : "ic-status-wrong")}</span>
          <span class="verdict-text">
            <strong>${isCorrect ? "回答正确" : "回答有误 · 正确答案：A"}</strong>
            — ${escapeHtml(SAMPLE_QUESTION.explanation)}
          </span>
        </div>
        <button type="button" class="btn-ghost btn-small onboarding-reset-sample-btn">再试一次</button>
      </div>
    `
    : `<p class="muted small-text" style="margin:10px 0 0">试着选一个答案看看反馈。</p>`;

  return `
    <div class="onboarding-step-head">
      <div class="onboarding-eyebrow">内置样例试玩</div>
      <h3 class="onboarding-title">一道划线，变成一次主动思考</h3>
    </div>
    <div class="onboarding-sample-card">
      <div class="question-meta">
        <span class="badge badge-green">样例 · 单选题</span>
        <span class="badge badge-neutral">《${escapeHtml(SAMPLE_QUESTION.bookTitle)}》 · ${escapeHtml(SAMPLE_QUESTION.chapterTitle)}</span>
      </div>
      <p class="question-stem" style="margin-bottom:12px">${escapeHtml(SAMPLE_QUESTION.stem)}</p>
      <div class="options-list">${optsHtml}</div>
      ${verdictHtml}
      <div class="question-source-quote ${quoteExpanded ? "is-expanded" : ""}">
        <button
          type="button"
          class="source-quote-toggle-btn onboarding-quote-toggle-btn"
          aria-expanded="${quoteExpanded ? "true" : "false"}"
        >
          <span class="source-quote-toggle-title">引用的笔记原文</span>
          <span class="source-quote-toggle-hint">${quoteExpanded ? "收起" : "展开"} ${iconSvg("ic-action-chevron", { className: quoteExpanded ? "rv-chevron is-up" : "rv-chevron" })}</span>
        </button>
        ${quoteExpanded ? `<div class="source-quote-box">${escapeHtml(SAMPLE_QUESTION.quote)}</div>` : ""}
      </div>
    </div>
  `;
}

function renderStepFeatures() {
  return `
    <div class="onboarding-step-head">
      <div class="onboarding-eyebrow">核心功能地图</div>
      <h3 class="onboarding-title">围绕阅读习惯设计的三大板块</h3>
    </div>
    <div class="onboarding-feature-grid">
      <div class="onboarding-feature-card">
        <div class="onboarding-feature-tag">01 · 温习</div>
        <h4>三种入口 + 自定义方案库</h4>
        <p class="muted small-text">按日期、书目或推荐范围挑选笔记，常用题型组合可存为方案。</p>
      </div>
      <div class="onboarding-feature-card">
        <div class="onboarding-feature-tag">02 · 个人中心</div>
        <h4>阅读统计与答题记录</h4>
        <p class="muted small-text">查看阅读日历、时长趋势、各书目掌握度与历史测验。</p>
      </div>
      <div class="onboarding-feature-card">
        <div class="onboarding-feature-tag">03 · 安全隐私</div>
        <h4>数据保存在本地</h4>
        <p class="muted small-text">笔记、题库与密钥仅存于本机，支持备份与 Anki、CSV 等格式导出。</p>
      </div>
    </div>
  `;
}

function renderStepApi() {
  return `
    <div class="onboarding-step-head">
      <div class="onboarding-eyebrow">第 4 步 · 连接 API</div>
      <h3 class="onboarding-title">准备两把密钥，开启你的私人书房</h3>
      <p class="muted small-text" style="margin:6px 0 0">填入自己的密钥即可使用，请求从本机直连对应接口。</p>
    </div>
    <div class="onboarding-api-cards">
      <div class="onboarding-api-card">
        <div class="onboarding-api-head">
          <span class="badge badge-green">数据源</span>
          <strong>微信读书 API Key</strong>
        </div>
        <p class="muted small-text">读取书架、阅读时长、划线与想法。</p>
      </div>
      <div class="onboarding-api-card">
        <div class="onboarding-api-head">
          <span class="badge badge-amber">命题与判分</span>
          <strong>AI 模型 API Key</strong>
        </div>
        <p class="muted small-text">兼容 DeepSeek、OpenAI、通义千问、Kimi、Gemini 等主流接口。</p>
      </div>
    </div>
    <div class="onboarding-api-actions">
      <button type="button" id="onboardingGoApiBtn" class="btn-primary onboarding-go-api-btn">前往配置 API ${iconSvg("ic-action-arrow-right", { className: "rv-icon-inline" })}</button>
      <button type="button" id="onboardingEnableMockBtn" class="btn-ghost onboarding-mock-btn">先开启免 Key 演示模式体验</button>
    </div>
  `;
}

export function handleOnboardingCopySupportLink(btn) {
  copyTextToClipboard(STUDENT_AUTH_REFERRAL_URL, btn);
  const hint = btn?.closest(".onboarding-support-card")?.querySelector(".onboarding-copy-hint");
  if (hint) {
    hint.textContent = "链接已复制。请打开微信，粘贴发送至「文件传输助手」或任意聊天窗口后点击打开。";
    hint.classList.remove("hidden");
  }
}

function renderStepSupportMe() {
  return `
    <div class="onboarding-step-head">
      <div class="onboarding-eyebrow">最后一步 · Support Me</div>
      <h3 class="onboarding-title">如果你是在校大学生，可以零成本支持这个项目</h3>
      <p class="muted small-text" style="margin:6px 0 0">书问 Readview 是免费开源的本地客户端。微信读书目前提供大学生认证与邀请活动，由于该活动页面仅支持在微信内打开，请按以下步骤操作：</p>
    </div>
    <div class="onboarding-support-card">
      <div class="onboarding-support-benefits">
        <div class="onboarding-support-benefit">
          <span class="badge badge-green">你将获得</span>
          <strong>30 天微信读书付费会员</strong>
          <p class="muted small-text">在微信中打开链接并完成在校大学生身份核验即可领取。</p>
        </div>
        <div class="onboarding-support-benefit">
          <span class="badge badge-amber">作者将获得</span>
          <strong>10 天会员权益</strong>
          <p class="muted small-text">无需额外花费，也能支持项目的持续维护与更新。</p>
        </div>
      </div>
      <ol class="onboarding-support-steps small-text">
        <li>点击下方按钮复制专属认证链接</li>
        <li>打开微信，粘贴发送至「文件传输助手」或任意聊天窗口</li>
        <li>在微信内点击该链接，完成在校大学生身份认证</li>
      </ol>
      <div class="onboarding-support-link-box">
        <code class="onboarding-support-url">${escapeHtml(STUDENT_AUTH_REFERRAL_URL)}</code>
        <button type="button" class="btn-primary btn-small onboarding-copy-support-btn">复制微信认证链接</button>
      </div>
      <p class="onboarding-copy-hint small-text hidden" role="status"></p>
      <p class="muted small-text onboarding-support-note">完全自愿；若你非在校学生或已完成认证，直接忽略并开始使用即可。</p>
    </div>
    <div class="onboarding-api-actions">
      <button type="button" class="btn-ghost onboarding-go-api-btn">前往配置 API</button>
      <button type="button" class="btn-ghost onboarding-mock-btn">开启免 Key 演示模式</button>
    </div>
  `;
}

export function renderOnboardingStep() {
  const body = $("onboardingBody");
  const dotsWrap = $("onboardingStepDots");
  const prevBtn = $("onboardingPrevBtn");
  const nextBtn = $("onboardingNextBtn");
  const skipBtn = $("onboardingSkipBtn");
  if (!body || !dotsWrap || !prevBtn || !nextBtn || !skipBtn) return;

  const stepLabels = ["欢迎", "样例试玩", "核心功能", "配置 API", "支持作者"];
  dotsWrap.innerHTML = stepLabels
    .map(
      (label, idx) => `
      <button
        type="button"
        class="onboarding-step-dot ${idx === onboardingState.step ? "is-active" : idx < onboardingState.step ? "is-done" : ""}"
        data-onboarding-step="${idx}"
        aria-current="${idx === onboardingState.step ? "step" : "false"}"
      >
        <span class="onboarding-dot-num">${idx < onboardingState.step ? "✓" : idx + 1}</span>
        <span>${label}</span>
      </button>
    `
    )
    .join("");

  if (onboardingState.step === 0) body.innerHTML = renderStepWelcome();
  else if (onboardingState.step === 1) body.innerHTML = renderStepSample();
  else if (onboardingState.step === 2) body.innerHTML = renderStepFeatures();
  else if (onboardingState.step === 3) body.innerHTML = renderStepApi();
  else body.innerHTML = renderStepSupportMe();

  prevBtn.classList.toggle("hidden", onboardingState.step === 0);
  const isLast = onboardingState.step === TOTAL_STEPS - 1;
  nextBtn.classList.toggle("hidden", isLast);
  nextBtn.innerHTML = `${onboardingState.step === 0 ? "体验一下样例" : "下一步"} ${iconSvg("ic-action-arrow-right", { className: "rv-icon-inline" })}`;
  skipBtn.textContent = isLast ? "进入主页" : "跳过引导";
}
