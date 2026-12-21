/** Unified HTTP JSON API helpers and authentication/Keychain payload resolvers. */

import { state } from "./state.js";
import { $ } from "./utils.js";

export function getApiToken() {
  const raw = document.querySelector('meta[name="wereview-token"]')?.getAttribute("content") || "";
  return raw && raw !== "__WEREVIEW_AUTH_TOKEN__" ? raw : "";
}

export function getAuthHeaders(extra = {}) {
  const headers = { ...extra };
  const token = getApiToken();
  if (token) {
    headers["X-WeReview-Token"] = token;
  }
  return headers;
}

export async function apiGet(url) {
  const res = await fetch(url, { headers: getAuthHeaders() });
  const json = await res.json().catch(() => ({ ok: false, message: `HTTP ${res.status}`, error: `HTTP ${res.status}` }));
  if (!res.ok || !json.ok) {
    const err = new Error(json.message || json.error || `请求失败 (HTTP ${res.status})`);
    err.code = json.code || "REQUEST_FAILED";
    throw err;
  }
  return json.data;
}

export async function apiPost(url, payload) {
  const res = await fetch(url, {
    method: "POST",
    headers: getAuthHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(payload || {}),
  });
  const json = await res.json().catch(() => ({ ok: false, message: `HTTP ${res.status}`, error: `HTTP ${res.status}` }));
  if (!res.ok || !json.ok) {
    const err = new Error(json.message || json.error || `请求失败 (HTTP ${res.status})`);
    err.code = json.code || "REQUEST_FAILED";
    err.upgradeInfo = json.upgrade_info || null;
    err.shortfalls = json.shortfalls || null;
    throw err;
  }
  return json.data;
}

export async function downloadAuthedFile(url, fallbackName = "download") {
  const res = await fetch(url, { headers: getAuthHeaders() });
  if (!res.ok) {
    const json = await res.json().catch(() => ({ message: `HTTP ${res.status}` }));
    throw new Error(json.message || json.error || `下载失败 (HTTP ${res.status})`);
  }
  const cd = res.headers.get("Content-Disposition") || "";
  const match = cd.match(/filename\*?=(?:UTF-8'')?"?([^";\r\n]+)"?/i);
  const filename = match ? decodeURIComponent(match[1]) : fallbackName;
  const blob = await res.blob();
  const objUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = objUrl;
  link.download = filename;
  link.style.display = "none";
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  window.setTimeout(() => URL.revokeObjectURL(objUrl), 2500);
}

export function getAuthPayload() {
  return {
    wereadApiKey: $("wereadApiKey")?.value.trim() || "",
    useEnvWeReadKey: Boolean($("useEnvWeReadKey")?.checked),
    useKeychain: true,
  };
}

export function hasWeReadAuthConfigured() {
  const explicit = $("wereadApiKey")?.value.trim();
  if (explicit) return true;
  if (state.secretsStatus?.wereadConfigured) return true;
  return Boolean(state.envStatus.hasEnvWeReadKey && $("useEnvWeReadKey")?.checked);
}

export function hasAiConfigured() {
  if ($("mockModeToggle")?.checked) return true;
  if ($("aiApiKey")?.value.trim()) return true;
  if (state.secretsStatus?.aiConfigured) return true;
  return Boolean(state.envStatus.hasEnvAiKey);
}

export function getAiPayload() {
  return {
    mockMode: Boolean($("mockModeToggle")?.checked),
    aiConfig: {
      baseUrl: $("aiBaseUrl")?.value.trim() || "",
      model: $("aiModel")?.value.trim() || "",
      apiKey: $("aiApiKey")?.value.trim() || "",
      useEnvAiKey: true,
      useKeychain: true,
    },
  };
}

export function getAllowedChoiceTypes() {
  const list = ["single_choice"];
  if (state.prefs.enableMultipleChoice) list.push("multiple_choice");
  if (state.prefs.enableIndefiniteChoice) list.push("indefinite_choice");
  return list;
}

export function updateApiStatusPill() {
  const pill = $("apiStatusPill");
  const textEl = $("apiStatusText");
  if (!pill || !textEl) return;
  pill.classList.remove("is-ready", "is-demo");

  const wereadOk = hasWeReadAuthConfigured();
  const isMock = Boolean($("mockModeToggle")?.checked);
  const aiOk = hasAiConfigured();

  if (!wereadOk) {
    textEl.textContent = "待配置微信读书 API";
    return;
  }
  if (isMock) {
    pill.classList.add("is-demo");
    textEl.textContent = "微信读书已就绪 · 演示出题";
    return;
  }
  if (aiOk) {
    pill.classList.add("is-ready");
    textEl.textContent = "API 已就绪";
    return;
  }
  pill.classList.add("is-demo");
  textEl.textContent = "微信读书已就绪 · 待配 AI Key";
}
