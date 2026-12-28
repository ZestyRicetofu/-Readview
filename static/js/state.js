/** Shared application constants, state store, ratio helpers, and lightweight cross-module hooks. */

export const AI_PRESETS = {
  deepseek: {
    baseUrl: "https://api.deepseek.com/v1",
    model: "deepseek-chat",
    keyUrl: "https://platform.deepseek.com/api_keys",
  },
  openai: {
    baseUrl: "https://api.openai.com/v1",
    model: "gpt-4o-mini",
    keyUrl: "https://platform.openai.com/api-keys",
  },
  qwen: {
    baseUrl: "https://dashscope.aliyuncs.com/compatible-mode/v1",
    model: "qwen-plus",
    keyUrl: "https://bailian.console.aliyun.com/",
  },
  moonshot: {
    baseUrl: "https://api.moonshot.cn/v1",
    model: "moonshot-v1-8k",
    keyUrl: "https://platform.moonshot.cn/console/api-keys",
  },
  gemini: {
    baseUrl: "https://generativelanguage.googleapis.com/v1beta/openai",
    model: "gemini-2.5-flash",
    keyUrl: "https://aistudio.google.com/apikey",
  },
  openrouter: {
    baseUrl: "https://openrouter.ai/api/v1",
    model: "openai/gpt-4o-mini",
    keyUrl: "https://openrouter.ai/keys",
  },
  custom: {
    baseUrl: "",
    model: "",
    keyUrl: "",
  },
};

export const FALLBACK_INITIAL_SCHEME = {
  id: "scheme_all_choice",
  name: "全选择题 · 5题",
  note: "",
  totalCount: 5,
  counts: { choice: 5, true_false: 0, fill_blank: 0, qa: 0 },
  sources: ["new"],
  difficulty: "medium",
  isDefault: true,
};

export const TYPE_LABELS = {
  single_choice: "单选题",
  multiple_choice: "多选题",
  indefinite_choice: "不定项选择",
  true_false: "判断题",
  fill_blank: "填空题",
  qa: "问答题",
};

export const CAT_LABELS = {
  choice: "选择题",
  true_false: "判断题",
  fill_blank: "填空题",
  qa: "问答题",
};

export const CAT_SHORT_LABELS = {
  choice: "选择",
  true_false: "判断",
  fill_blank: "填空",
  qa: "问答",
};

export const SOURCE_LABELS = {
  new: "新题",
  wrong: "错题",
  favorite: "收藏",
  existing: "原题",
};

export const DIFFICULTY_LABELS = {
  basic: "基础回顾",
  medium: "理解应用",
  deep: "深度思辨",
};

export const STORAGE_KEY = "readview_prefs_v3";
export const LEGACY_SCHEMES_STORAGE_KEY = "readview_quiz_schemes_v1";

export function allocateCountsByRatio(totalCount, ratios) {
  const total = Math.max(1, Math.min(20, Math.round(Number(totalCount) || 5)));
  const cats = ["choice", "true_false", "fill_blank", "qa"];
  const active = cats.filter((c) => Number(ratios?.[c] || 0) > 0);
  if (!active.length) {
    return { choice: total, true_false: 0, fill_blank: 0, qa: 0 };
  }
  const sumRatios = active.reduce((acc, c) => acc + Number(ratios[c] || 0), 0);
  const exact = {};
  const result = { choice: 0, true_false: 0, fill_blank: 0, qa: 0 };
  let allocated = 0;
  active.forEach((c) => {
    const raw = (total * Number(ratios[c] || 0)) / sumRatios;
    exact[c] = raw;
    result[c] = Math.floor(raw);
    allocated += result[c];
  });
  let rem = total - allocated;
  const byRemainder = [...active].sort((a, b) => (exact[b] - result[b]) - (exact[a] - result[a]));
  let idx = 0;
  while (rem > 0) {
    result[byRemainder[idx % byRemainder.length]] += 1;
    rem -= 1;
    idx += 1;
  }
  return result;
}

export function normalizeCounts(rawCounts) {
  const c = rawCounts || {};
  return {
    choice: Math.max(0, Math.min(20, Math.round(Number(c.choice) || 0))),
    true_false: Math.max(0, Math.min(20, Math.round(Number(c.true_false) || 0))),
    fill_blank: Math.max(0, Math.min(20, Math.round(Number(c.fill_blank) || 0))),
    qa: Math.max(0, Math.min(20, Math.round(Number(c.qa) || 0))),
  };
}

export function normalizeSourcesList(rawSources) {
  const valid = new Set(["new", "wrong", "favorite", "existing"]);
  const arr = Array.isArray(rawSources) ? rawSources.filter((s) => valid.has(s)) : [];
  return arr.length ? Array.from(new Set(arr)) : ["new"];
}

export function createBuilderStateFromScheme(scheme) {
  const s = scheme || FALLBACK_INITIAL_SCHEME;
  const counts = normalizeCounts(s.counts);
  const totalCount = counts.choice + counts.true_false + counts.fill_blank + counts.qa;
  return {
    schemeId: s.id,
    schemeName: s.name,
    schemeNote: s.note || "",
    expanded: false,
    isDirty: false,
    totalCount,
    counts,
    difficulty: DIFFICULTY_LABELS[s.difficulty] ? s.difficulty : "medium",
    sources: new Set(normalizeSourcesList(s.sources)),
    poolStats: {
      wrong: { choice: 0, true_false: 0, fill_blank: 0, qa: 0, total: 0 },
      favorite: { choice: 0, true_false: 0, fill_blank: 0, qa: 0, total: 0 },
      existing: { choice: 0, true_false: 0, fill_blank: 0, qa: 0, total: 0 },
    },
  };
}

export const state = {
  view: "home", // "home" | "date" | "book" | "suggest" | "stats" | "recommend" | "search" | "quiz" | "summary"
  homeLevel: "root", // "root" | "review" | "more"
  navStack: [{ view: "home", homeLevel: "root" }],
  settingsTab: "api", // "api" | "general" | "advanced" | "storage" | "about"
  pendingModeAfterApi: null,
  envStatus: {
    appVersion: "0.3.0",
    hasEnvWeReadKey: false,
    hasEnvAiKey: false,
    dbPath: "",
  },
  secretsStatus: {
    backend: "memory",
    isSystemKeychain: false,
    wereadConfigured: false,
    wereadHint: "",
    aiConfigured: false,
    aiHint: "",
  },
  connectivity: {
    weread: { status: "idle", detail: "未检查" },
    ai: { status: "idle", detail: "未检查" },
  },
  readingSyncStatus: {
    hasData: false,
    lastSyncedAt: "",
    bookCount: 0,
    syncedBookCount: 0,
    noteCount: 0,
    dailyStatDays: 0,
    isSyncing: false,
  },
  activeJob: null,
  aiUsage: null,
  schemes: [FALLBACK_INITIAL_SCHEME],
  prefs: {
    defaultSchemeId: "scheme_all_choice",
    defaultDateDays: "7",
    enableMultipleChoice: false,
    enableIndefiniteChoice: false,
    theme: "system", // "system" | "light" | "dark"
  },
  schemeModalContext: {
    mode: null,
    makeDefault: false,
  },
  schemeEditorContext: {
    mode: "create",
    schemeId: null,
    counts: { choice: 5, true_false: 0, fill_blank: 0, qa: 0 },
    sources: new Set(["new"]),
    difficulty: "medium",
  },
  builders: {
    date: createBuilderStateFromScheme(FALLBACK_INITIAL_SCHEME),
    book: createBuilderStateFromScheme(FALLBACK_INITIAL_SCHEME),
    suggest: createBuilderStateFromScheme(FALLBACK_INITIAL_SCHEME),
  },
  books: [],
  filteredBooks: [],
  selectedBookId: null,
  bookData: null,
  bookNoteById: new Map(),
  bookSelectedIds: new Set(),
  bookChapterPickerOpen: true,
  dateRangeMode: "7",
  dateSelectedBookFilter: null,
  dateData: null,
  dateNoteById: new Map(),
  dateSelectedIds: new Set(),
  calendarYear: new Date().getFullYear(),
  calendarMonth: new Date().getMonth() + 1,
  calendarData: null,
  calendarSelectedDate: null,
  suggestData: null,
  suggestSelectedId: null,
  suggestNoteById: new Map(),
  suggestSelectedIds: new Set(),
  statsTab: "reading",
  statsMode: "monthly",
  statsCalYear: new Date().getFullYear(),
  statsCalMonth: new Date().getMonth() + 1,
  statsCalSelectedDate: null,
  statsData: null,
  recommend: {
    mode: "recommend",
    sourceBookId: "",
    sourceBookTitle: "",
    books: [],
    nextMaxIdx: 0,
    sessionId: "",
    hasMore: false,
    loading: false,
  },
  search: {
    keyword: "",
    scope: 10,
    groups: [],
    nextMaxIdx: 0,
    hasMore: false,
    loading: false,
    hasSearched: false,
  },
  quizSource: "book",
  quizBookContext: null,
  quizScope: null,
  quizSourceNotes: [],
  quiz: null,
  quizStartedAt: null,
  quizCompletedAt: null,
  questionStates: new Map(),
};

/** Callback hooks wired by `main.js` so lower modules stay cycle-free. */
export const hooks = {
  savePreferences: () => {},
  loadReadingSyncStatus: () => {},
  renderReadingSyncStatus: () => {},
  onSyncJobCompleted: async () => {},
  openSettingsModal: (_tab) => {},
  enterRecommendView: async () => {},
  enterSearchView: async () => {},
  onEnterHomeReview: () => {},
  handleQuizShortcut: (_event) => false,
  refreshSelectedCounts: {
    date: () => state.dateSelectedIds.size > 0,
    suggest: () => state.suggestSelectedIds.size > 0,
    book: () => state.bookSelectedIds.size > 0,
  },
};
