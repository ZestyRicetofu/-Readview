"""Aggregated reading, study mastery, and AI usage statistics service."""

from __future__ import annotations

from datetime import date
from typing import Any

from application.context import ports


def get_stats_overview(
    *,
    api_key: str,
    mode: str = "monthly",
    year: int | None = None,
    month: int | None = None,
) -> dict[str, Any]:
    """Aggregate local study metrics, software usage metrics, AI usage metrics, and optional live WeRead overview."""
    ports().system.record_app_activity(increment_launch=False)
    app_usage = ports().system.get_app_usage_stats()
    study_stats = ports().questions.get_study_stats()
    ai_usage = ports().usage.get_ai_usage_summary(30)
    cleaned_key = str(api_key or "").strip()

    if not cleaned_key:
        return {
            "wereadConnected": False,
            "reading": None,
            "study": study_stats,
            "aiUsage": ai_usage,
            "appUsage": app_usage,
        }

    today = date.today()
    y = int(year or today.year)
    m = int(month or today.month)
    reading_stats = ports().weread.fetch_reading_stats_overview(
        cleaned_key,
        mode=str(mode or "monthly").strip(),
        year=y,
        month=m,
    )
    cal_days = ((reading_stats.get("calendar") or {}).get("days")) or {}
    if cal_days:
        ports().reading.upsert_daily_reading_stats(y, m, cal_days)

    return {
        "wereadConnected": True,
        "reading": reading_stats,
        "study": study_stats,
        "aiUsage": ai_usage,
        "appUsage": app_usage,
    }
