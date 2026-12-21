"""OpenAI-compatible LLM HTTP transport, token/cost telemetry, and daily budget enforcement."""

from __future__ import annotations

import json
import random
import re
import threading
import time
from typing import Any
import uuid

from application.context import ports
from application.ports import HttpConnectionError, HttpError
from domain.errors import AIBudgetExceededError, AIError, AppError


# Conservative fallback USD price table per 1M tokens: (prompt_usd_per_1m, completion_usd_per_1m)
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "deepseek-chat": (0.27, 1.10),
    "deepseek-reasoner": (0.55, 2.19),
    "moonshot-v1": (0.80, 1.60),
    "qwen-plus": (0.40, 1.20),
    "gemini": (0.15, 0.60),
    "claude-3-5-sonnet": (3.00, 15.00),
}


def estimate_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """Estimate USD cost for an LLM call from model name and token counts."""
    m = str(model or "").lower()
    in_price, out_price = (0.30, 1.20)
    for key, pair in MODEL_PRICING_PER_1M.items():
        if key in m:
            in_price, out_price = pair
            break
    cost = (max(0, prompt_tokens) * in_price + max(0, completion_tokens) * out_price) / 1_000_000.0
    return round(cost, 6)


def _approx_tokens(text: str) -> int:
    raw = str(text or "")
    if not raw:
        return 0
    return max(1, int(round(len(raw) / 2.2)))


def normalize_chat_url(base_url: str) -> str:
    """Normalize an OpenAI-compatible base URL into a chat completions endpoint."""
    cleaned = (base_url or "").strip().rstrip("/")
    if not cleaned:
        raise AIError("请填写 AI API Base URL。")
    if cleaned.endswith("/chat/completions"):
        return cleaned
    return f"{cleaned}/chat/completions"


def extract_json_object(text: str) -> dict[str, Any]:
    """Extract a JSON object from raw model output, supporting code fences and prose."""
    raw = (text or "").strip()
    if not raw:
        raise AIError("AI 返回内容为空，无法解析结果。")

    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return parsed
    except ValueError:
        pass

    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.DOTALL | re.IGNORECASE)
    if fence_match:
        try:
            parsed = json.loads(fence_match.group(1))
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            pass

    start = raw.find("{")
    end = raw.rfind("}")
    if start != -1 and end > start:
        candidate = raw[start : end + 1]
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            pass

    raise AIError("AI 返回的内容不是合法的 JSON 对象，请重试或更换模型。")


_BUDGET_LOCK = threading.Lock()
_INFLIGHT_RESERVATIONS: dict[str, tuple[int, int, float]] = {}
_TRANSIENT_HTTP_CODES = frozenset({429, 502, 503, 504})
_MAX_TRANSIENT_RETRIES = 2


def _check_budget_locked() -> None:
    budget = ports().usage.get_ai_budget_config()
    call_limit = int(budget.get("dailyCallLimit") or 0)
    token_limit = int(budget.get("dailyTokenLimit") or 0)
    cost_limit = float(budget.get("dailyCostLimitUsd") or 0.0)
    if call_limit <= 0 and token_limit <= 0 and cost_limit <= 0.0:
        return

    today = ports().usage.get_today_ai_usage()
    res_calls = sum(v[0] for v in _INFLIGHT_RESERVATIONS.values())
    res_tokens = sum(v[1] for v in _INFLIGHT_RESERVATIONS.values())
    res_cost = sum(v[2] for v in _INFLIGHT_RESERVATIONS.values())

    effective_calls = int(today["realCalls"]) + res_calls
    effective_tokens = int(today["realTokens"]) + res_tokens
    effective_cost = float(today["realCostUsd"]) + res_cost

    if call_limit > 0 and effective_calls >= call_limit:
        raise AIBudgetExceededError(
            f"已达到今日 AI 调用次数上限（{effective_calls}/{call_limit}），可在设置中调整预算阈值或启用演示模式。"
        )
    if token_limit > 0 and effective_tokens >= token_limit:
        raise AIBudgetExceededError(
            f"已达到今日 AI Token 上限（{effective_tokens}/{token_limit}），可在设置中调整预算阈值或启用演示模式。"
        )
    if cost_limit > 0.0 and effective_cost >= cost_limit:
        raise AIBudgetExceededError(
            f"已达到今日 AI 费用上限（${effective_cost:.4f}/${cost_limit:.4f}），可在设置中调整预算阈值或启用演示模式。"
        )


def enforce_ai_budget() -> None:
    """Block real AI calls if configured daily call, token, or USD cost budgets are reached."""
    with _BUDGET_LOCK:
        _check_budget_locked()


def _reserve_ai_budget(est_tokens: int, est_cost: float) -> str:
    """Atomically reserve one in-flight call slot & estimated usage under _BUDGET_LOCK."""
    with _BUDGET_LOCK:
        _check_budget_locked()
        res_id = uuid.uuid4().hex
        _INFLIGHT_RESERVATIONS[res_id] = (1, max(0, int(est_tokens)), max(0.0, float(est_cost)))
        return res_id


def _release_ai_reservation(res_id: str) -> None:
    with _BUDGET_LOCK:
        _INFLIGHT_RESERVATIONS.pop(res_id, None)


def _retry_delay(attempt: int, retry_after_hdr: str | None = None) -> float:
    if retry_after_hdr:
        try:
            parsed = float(retry_after_hdr.strip())
            if parsed > 0:
                return min(8.0, parsed)
        except ValueError:
            pass
    return min(8.0, (0.6 * (2 ** attempt)) + random.uniform(0.05, 0.25))


def _wait_backoff(delay: float, cancel_event: threading.Event | None) -> None:
    if cancel_event is not None:
        if cancel_event.wait(delay):
            raise AIError("AI 调用在重试等待期间被取消。")
    else:
        time.sleep(delay)


def record_mock_usage(operation: str, text_len: int = 0) -> None:
    """Record zero-cost telemetry for local mock AI invocations."""
    try:
        ports().usage.record_ai_usage(
            operation=operation,
            model="mock-local",
            provider_url="local://mock",
            is_mock=True,
            prompt_tokens=0,
            completion_tokens=max(0, int(text_len // 3)),
            total_tokens=max(0, int(text_len // 3)),
            estimated_cost_usd=0.0,
            duration_ms=1,
            success=True,
        )
    except Exception:
        pass


def call_chat_completion(
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, str]],
    temperature: float = 0.6,
    timeout: int = 90,
    operation: str = "chat",
    cancel_event: threading.Event | None = None,
) -> str:
    """Call `/chat/completions` with atomic budget reservation, transient retries, and telemetry."""
    url = normalize_chat_url(base_url)
    cleaned_key = (api_key or "").strip()
    cleaned_model = (model or "").strip()

    if not cleaned_key:
        raise AIError("请提供 AI API Key，或开启“免 Key 演示模式”。")
    if not cleaned_model:
        raise AIError("请提供 AI 模型名称（例如 deepseek-chat、gpt-4o-mini）。")

    prompt_text = "\n".join(str(m.get("content") or "") for m in messages)
    est_prompt_tok = _approx_tokens(prompt_text)
    est_cost = estimate_cost_usd(cleaned_model, est_prompt_tok, 300)
    res_id = _reserve_ai_budget(est_prompt_tok + 300, est_cost)

    headers = {
        "Authorization": f"Bearer {cleaned_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": cleaned_model,
        "messages": messages,
        "temperature": temperature,
    }

    started = time.perf_counter()
    resp: Any = None

    try:
        for attempt in range(_MAX_TRANSIENT_RETRIES + 1):
            if cancel_event is not None and cancel_event.is_set():
                raise AIError("AI 调用已被用户取消。")
            try:
                resp = ports().http.post_json(url, json=payload, headers=headers, timeout=timeout)
            except HttpConnectionError as exc:
                if attempt < _MAX_TRANSIENT_RETRIES:
                    _wait_backoff(_retry_delay(attempt), cancel_event)
                    continue
                elapsed = int(round((time.perf_counter() - started) * 1000))
                try:
                    ports().usage.record_ai_usage(
                        operation=operation,
                        model=cleaned_model,
                        provider_url=url,
                        is_mock=False,
                        duration_ms=elapsed,
                        success=False,
                        error_code="AI_NETWORK_ERROR",
                    )
                except Exception:
                    pass
                raise AIError(f"请求 AI 接口失败：{exc}") from exc
            except HttpError as exc:
                elapsed = int(round((time.perf_counter() - started) * 1000))
                try:
                    ports().usage.record_ai_usage(
                        operation=operation,
                        model=cleaned_model,
                        provider_url=url,
                        is_mock=False,
                        duration_ms=elapsed,
                        success=False,
                        error_code="AI_NETWORK_ERROR",
                    )
                except Exception:
                    pass
                raise AIError(f"请求 AI 接口失败：{exc}") from exc

            if not resp.ok and resp.status_code in _TRANSIENT_HTTP_CODES and attempt < _MAX_TRANSIENT_RETRIES:
                _wait_backoff(_retry_delay(attempt, resp.headers.get("Retry-After")), cancel_event)
                continue
            break

        assert resp is not None
        elapsed = int(round((time.perf_counter() - started) * 1000))

        try:
            data = resp.json()
        except ValueError:
            data = None

        if not resp.ok:
            detail = ""
            if isinstance(data, dict):
                err_obj = data.get("error")
                if isinstance(err_obj, dict):
                    detail = err_obj.get("message") or ""
                elif isinstance(err_obj, str):
                    detail = err_obj
                detail = detail or data.get("message") or ""
            try:
                ports().usage.record_ai_usage(
                    operation=operation,
                    model=cleaned_model,
                    provider_url=url,
                    is_mock=False,
                    duration_ms=elapsed,
                    success=False,
                    error_code=f"HTTP_{resp.status_code}",
                )
            except Exception:
                pass
            raise AIError(
                f"AI 接口返回错误 (HTTP {resp.status_code})" + (f"：{detail}" if detail else "")
            )

        if not isinstance(data, dict):
            raise AIError("AI 接口返回了非 JSON 格式内容。")

        choices = data.get("choices") or []
        if not choices:
            raise AIError("AI 接口未返回 choices 结果。")

        message = choices[0].get("message") or {}
        content = message.get("content")
        if isinstance(content, list):
            content = "".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        if not isinstance(content, str) or not content.strip():
            raise AIError("AI 接口返回的文本内容为空。")

        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        p_tok = int(usage.get("prompt_tokens") or 0) or _approx_tokens(prompt_text)
        c_tok = int(usage.get("completion_tokens") or 0) or _approx_tokens(content)
        t_tok = int(usage.get("total_tokens") or 0) or (p_tok + c_tok)
        cost_usd = estimate_cost_usd(cleaned_model, p_tok, c_tok)

        try:
            ports().usage.record_ai_usage(
                operation=operation,
                model=cleaned_model,
                provider_url=url,
                is_mock=False,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                total_tokens=t_tok,
                estimated_cost_usd=cost_usd,
                duration_ms=elapsed,
                success=True,
            )
        except Exception:
            pass

        return content
    finally:
        _release_ai_reservation(res_id)


def test_connection(
    ai_config: dict[str, Any] | None = None,
    mock_mode: bool = False,
) -> dict[str, Any]:
    """Verify OpenAI-compatible AI endpoint connectivity with a minimal chat probe."""
    if mock_mode:
        return {
            "connected": True,
            "mockMode": True,
            "model": "mock-local",
            "latencyMs": 0,
            "message": "免 Key 演示模式已就绪",
        }

    cfg = ai_config or {}
    model = str(cfg.get("model") or "").strip()
    started = time.perf_counter()
    reply = call_chat_completion(
        base_url=str(cfg.get("baseUrl") or ""),
        api_key=str(cfg.get("apiKey") or ""),
        model=model,
        messages=[{"role": "user", "content": "请只回复OK"}],
        temperature=0.0,
        timeout=20,
        operation="test_connection",
    )
    latency_ms = int(round((time.perf_counter() - started) * 1000))
    return {
        "connected": True,
        "mockMode": False,
        "model": model,
        "reply": reply.strip()[:40],
        "latencyMs": latency_ms,
    }
