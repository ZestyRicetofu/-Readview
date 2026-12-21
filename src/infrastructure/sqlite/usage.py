"""AI call telemetry, token/cost usage logs, and daily budget enforcement storage."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .core import _connect, _utc_now_iso, get_meta, init_db, set_meta


DEFAULT_DAILY_TOKEN_LIMIT = 0
DEFAULT_DAILY_COST_LIMIT_USD = 5.0
DEFAULT_DAILY_CALL_LIMIT = 200
_UNSET = "__UNSET__"


def record_ai_usage(
    *,
    operation: str,
    model: str = "",
    provider_url: str = "",
    is_mock: bool = False,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    total_tokens: int = 0,
    estimated_cost_usd: float = 0.0,
    duration_ms: int = 0,
    success: bool = True,
    error_code: str = "",
) -> int:
    """Persist an AI invocation metric record and return its row id."""
    init_db()
    now = _utc_now_iso()
    p_tok = max(0, int(prompt_tokens or 0))
    c_tok = max(0, int(completion_tokens or 0))
    t_tok = max(p_tok + c_tok, int(total_tokens or 0))
    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO ai_usage_logs (
                operation, model, provider_url, is_mock,
                prompt_tokens, completion_tokens, total_tokens,
                estimated_cost_usd, duration_ms, success, error_code, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(operation or "chat"),
                str(model or ""),
                str(provider_url or ""),
                1 if is_mock else 0,
                p_tok,
                c_tok,
                t_tok,
                round(max(0.0, float(estimated_cost_usd or 0.0)), 6),
                max(0, int(duration_ms or 0)),
                1 if success else 0,
                str(error_code or ""),
                now,
            ),
        )
        return int(cur.lastrowid)


def get_ai_budget_config() -> dict[str, Any]:
    """Read daily AI token/cost/call budget limits from `app_meta` (0 = unlimited; safe defaults when unset)."""
    init_db()

    def _to_int(key: str, default_val: int) -> int:
        raw = get_meta(key, _UNSET)
        if raw == _UNSET or str(raw).strip() == "":
            return default_val
        try:
            return max(0, int(float(raw or 0)))
        except (TypeError, ValueError):
            return default_val

    def _to_float(key: str, default_val: float) -> float:
        raw = get_meta(key, _UNSET)
        if raw == _UNSET or str(raw).strip() == "":
            return default_val
        try:
            return round(max(0.0, float(raw or 0.0)), 4)
        except (TypeError, ValueError):
            return default_val

    return {
        "dailyTokenLimit": _to_int("ai_daily_token_limit", DEFAULT_DAILY_TOKEN_LIMIT),
        "dailyCostLimitUsd": _to_float("ai_daily_cost_limit_usd", DEFAULT_DAILY_COST_LIMIT_USD),
        "dailyCallLimit": _to_int("ai_daily_call_limit", DEFAULT_DAILY_CALL_LIMIT),
    }


def set_ai_budget_config(
    *,
    daily_token_limit: int = 0,
    daily_cost_limit_usd: float = 0.0,
    daily_call_limit: int = 0,
) -> dict[str, Any]:
    """Update daily AI usage budget thresholds in `app_meta`."""
    init_db()
    tok_limit = max(0, int(daily_token_limit or 0))
    cost_limit = round(max(0.0, float(daily_cost_limit_usd or 0.0)), 4)
    call_limit = max(0, int(daily_call_limit or 0))
    set_meta("ai_daily_token_limit", str(tok_limit))
    set_meta("ai_daily_cost_limit_usd", str(cost_limit))
    set_meta("ai_daily_call_limit", str(call_limit))
    return get_ai_budget_config()


def get_today_ai_usage() -> dict[str, Any]:
    """Return today's non-mock AI token, cost, and call count totals in local timezone."""
    init_db()
    local_now = datetime.now().astimezone()
    local_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    local_end = local_start + timedelta(days=1)
    start_utc = local_start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    end_utc = local_end.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    local_date_str = local_start.strftime("%Y-%m-%d")

    with _connect() as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_calls,
                SUM(CASE WHEN is_mock = 0 THEN 1 ELSE 0 END) AS real_calls,
                SUM(CASE WHEN is_mock = 0 THEN total_tokens ELSE 0 END) AS real_tokens,
                SUM(CASE WHEN is_mock = 0 THEN estimated_cost_usd ELSE 0.0 END) AS real_cost_usd
            FROM ai_usage_logs
            WHERE created_at >= ? AND created_at < ?
            """,
            (start_utc, end_utc),
        ).fetchone()
    return {
        "date": local_date_str,
        "totalCalls": int((row["total_calls"] if row else 0) or 0),
        "realCalls": int((row["real_calls"] if row else 0) or 0),
        "realTokens": int((row["real_tokens"] if row else 0) or 0),
        "realCostUsd": round(float((row["real_cost_usd"] if row else 0.0) or 0.0), 6),
    }


def get_ai_usage_summary(days: int = 30) -> dict[str, Any]:
    """Return aggregated AI usage metrics, breakdown by operation/model, and recent logs."""
    init_db()
    win_days = max(1, min(365, int(days or 30)))
    since_iso = (datetime.now(timezone.utc) - timedelta(days=win_days - 1)).strftime(
        "%Y-%m-%dT00:00:00Z"
    )
    today = get_today_ai_usage()
    budget = get_ai_budget_config()

    with _connect() as conn:
        agg = conn.execute(
            """
            SELECT
                COUNT(*) AS calls,
                SUM(CASE WHEN is_mock = 1 THEN 1 ELSE 0 END) AS mock_calls,
                SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END) AS failed_calls,
                SUM(prompt_tokens) AS prompt_tokens,
                SUM(completion_tokens) AS completion_tokens,
                SUM(total_tokens) AS total_tokens,
                SUM(estimated_cost_usd) AS cost_usd
            FROM ai_usage_logs
            WHERE created_at >= ?
            """,
            (since_iso,),
        ).fetchone()

        op_rows = conn.execute(
            """
            SELECT
                operation,
                COUNT(*) AS calls,
                SUM(total_tokens) AS total_tokens,
                SUM(estimated_cost_usd) AS cost_usd
            FROM ai_usage_logs
            WHERE created_at >= ?
            GROUP BY operation
            ORDER BY total_tokens DESC, calls DESC
            """,
            (since_iso,),
        ).fetchall()

        model_rows = conn.execute(
            """
            SELECT
                CASE WHEN model = '' THEN '(mock/default)' ELSE model END AS model_name,
                COUNT(*) AS calls,
                SUM(total_tokens) AS total_tokens,
                SUM(estimated_cost_usd) AS cost_usd
            FROM ai_usage_logs
            WHERE created_at >= ?
            GROUP BY model_name
            ORDER BY total_tokens DESC, calls DESC
            """,
            (since_iso,),
        ).fetchall()

        recent_rows = conn.execute(
            """
            SELECT id, operation, model, is_mock, prompt_tokens, completion_tokens,
                   total_tokens, estimated_cost_usd, duration_ms, success, error_code, created_at
            FROM ai_usage_logs
            ORDER BY id DESC
            LIMIT 15
            """
        ).fetchall()

    return {
        "windowDays": win_days,
        "today": today,
        "budget": budget,
        "window": {
            "calls": int((agg["calls"] if agg else 0) or 0),
            "mockCalls": int((agg["mock_calls"] if agg else 0) or 0),
            "failedCalls": int((agg["failed_calls"] if agg else 0) or 0),
            "promptTokens": int((agg["prompt_tokens"] if agg else 0) or 0),
            "completionTokens": int((agg["completion_tokens"] if agg else 0) or 0),
            "totalTokens": int((agg["total_tokens"] if agg else 0) or 0),
            "estimatedCostUsd": round(float((agg["cost_usd"] if agg else 0.0) or 0.0), 6),
        },
        "byOperation": [
            {
                "operation": r["operation"],
                "calls": int(r["calls"] or 0),
                "totalTokens": int(r["total_tokens"] or 0),
                "estimatedCostUsd": round(float(r["cost_usd"] or 0.0), 6),
            }
            for r in op_rows
        ],
        "byModel": [
            {
                "model": r["model_name"],
                "calls": int(r["calls"] or 0),
                "totalTokens": int(r["total_tokens"] or 0),
                "estimatedCostUsd": round(float(r["cost_usd"] or 0.0), 6),
            }
            for r in model_rows
        ],
        "recentLogs": [
            {
                "id": r["id"],
                "operation": r["operation"],
                "model": r["model"],
                "isMock": bool(r["is_mock"]),
                "promptTokens": int(r["prompt_tokens"] or 0),
                "completionTokens": int(r["completion_tokens"] or 0),
                "totalTokens": int(r["total_tokens"] or 0),
                "estimatedCostUsd": round(float(r["estimated_cost_usd"] or 0.0), 6),
                "durationMs": int(r["duration_ms"] or 0),
                "success": bool(r["success"]),
                "errorCode": r["error_code"],
                "createdAt": r["created_at"],
            }
            for r in recent_rows
        ],
    }
