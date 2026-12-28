"""Local-first WeRead reading data query and sync orchestration service."""

from __future__ import annotations

from datetime import date, timedelta
import os
from pathlib import Path
from typing import Any

from application.context import ports
from domain.errors import AuthMissingError, ValidationError
from domain.review_recommendations import (
    evaluate_review_recommendations,
    load_review_recommendation_rules,
)
from .sync_service import get_or_sync_calendar, sync_reading_data, sync_single_book


def _require_key(api_key: str, message: str = "请先配置微信读书 WEREAD_API_KEY，或开启“使用本机环境变量”。") -> str:
    cleaned = str(api_key or "").strip()
    if not cleaned:
        raise AuthMissingError(message)
    return cleaned


def clear_reading_cache() -> dict[str, Any]:
    """Clear local mirrored reading tables while preserving question bank."""
    status = ports().reading.clear_reading_cache()
    return {"status": status}


def get_notebooks(*, api_key: str, force_refresh: bool = False) -> dict[str, Any]:
    """Return notebooks from local SQLite or trigger sync first when missing/forced."""
    if not force_refresh and ports().reading.has_synced_reading_data():
        return ports().reading.query_notebooks()
    key = _require_key(api_key, "请先输入微信读书 WEREAD_API_KEY，或开启“使用本机环境变量”。")
    sync_res = sync_reading_data(key, force_full=force_refresh)
    result = ports().reading.query_notebooks()
    if "upgradeInfo" in sync_res:
        result["upgradeInfo"] = sync_res["upgradeInfo"]
    return result


def get_book_notes(*, book_id: str, api_key: str, force_refresh: bool = False) -> dict[str, Any]:
    """Return book chapters and notes from SQLite or sync the single book from gateway."""
    bid = str(book_id or "").strip()
    if not bid:
        raise ValidationError("缺少 bookId 参数。")
    if not force_refresh and ports().reading.is_book_notes_synced(bid):
        return ports().reading.query_book_notes(bid)
    key = _require_key(api_key, "请先提供微信读书 WEREAD_API_KEY。")
    return sync_single_book(key, bid)


def get_reading_calendar(
    *,
    year: int | None,
    month: int | None,
    api_key: str,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Return monthly reading calendar stats from local SQLite or gateway."""
    today = date.today()
    y = int(year or today.year)
    m = int(month or today.month)
    if not force_refresh and ports().reading.is_calendar_month_synced(y, m):
        return ports().reading.query_reading_calendar(y, m)
    key = _require_key(api_key)
    return get_or_sync_calendar(key, y, m, force_refresh=force_refresh)


def get_notes_by_topic(
    *,
    keyword: str,
    category: str,
    api_key: str,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Search synced local notes by FTS5 keyword & primary category, syncing first if empty/forced."""
    kw = str(keyword or "").strip()
    cat = str(category or "").strip()
    if force_refresh or not ports().reading.has_synced_reading_data():
        key = _require_key(api_key)
        sync_res = sync_reading_data(key, force_full=force_refresh)
        result = ports().reading.query_notes_by_topic(keyword=kw, category=cat)
        if "upgradeInfo" in sync_res:
            result["upgradeInfo"] = sync_res["upgradeInfo"]
        return result
    return ports().reading.query_notes_by_topic(keyword=kw, category=cat)


def get_notes_by_date(
    *,
    start_date: str | None,
    end_date: str | None,
    all_notes: bool,
    api_key: str,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Query synced local notes grouped by date range, syncing first if empty/forced."""
    today = date.today()
    s_date = str(start_date or (today - timedelta(days=6)).isoformat()).strip()
    e_date = str(end_date or today.isoformat()).strip()
    if force_refresh or not ports().reading.has_synced_reading_data():
        key = _require_key(api_key)
        sync_res = sync_reading_data(key, force_full=force_refresh)
        result = ports().reading.query_notes_by_date(s_date, e_date, all_notes=bool(all_notes))
        if "upgradeInfo" in sync_res:
            result["upgradeInfo"] = sync_res["upgradeInfo"]
        return result
    return ports().reading.query_notes_by_date(s_date, e_date, all_notes=bool(all_notes))


def get_review_recommendations(
    *,
    api_key: str,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Recommend review scopes from local synced reading history using externalized JSON rules."""
    upgrade_info: dict[str, Any] | None = None
    if force_refresh or not ports().reading.has_synced_reading_data():
        key = _require_key(api_key)
        sync_res = sync_reading_data(key, force_full=force_refresh)
        if isinstance(sync_res.get("upgradeInfo"), dict):
            upgrade_info = sync_res["upgradeInfo"]

    inputs = ports().reading.query_review_recommendation_inputs()
    env_override = (os.environ.get("READVIEW_REVIEW_RULES_PATH") or "").strip()
    override_path = (
        Path(env_override).expanduser()
        if env_override
        else ports().system.get_db_path().parent / "review_recommendation_rules.json"
    )
    rules_config, rules_path = load_review_recommendation_rules(override_path)
    recs = evaluate_review_recommendations(inputs.get("books") or [], rules_config)

    result: dict[str, Any] = {
        "recommendations": recs,
        "totalCount": len(recs),
        "rulesVersion": str(rules_config.get("version") or "1.0"),
        "rulesPath": rules_path,
        "fromLocalDb": True,
        "lastSyncedAt": str(inputs.get("lastSyncedAt") or ""),
    }
    if upgrade_info is not None:
        result["upgradeInfo"] = upgrade_info
    return result


def get_book_recommendations(
    *,
    api_key: str,
    context: str = "",
    count: int = 12,
    max_idx: int = 0,
) -> dict[str, Any]:
    """Fetch personalized WeRead book recommendations using the official gateway."""
    key = _require_key(api_key)
    return ports().weread.fetch_book_recommendations(
        key,
        context=str(context or "").strip(),
        count=int(count or 12),
        max_idx=int(max_idx or 0),
    )


def get_similar_books(
    *,
    book_id: str,
    api_key: str,
    context: str = "",
    count: int = 12,
    max_idx: int = 0,
    session_id: str = "",
) -> dict[str, Any]:
    """Fetch similar WeRead books for a given `book_id` using the official gateway."""
    bid = str(book_id or "").strip()
    if not bid:
        raise ValidationError("缺少 bookId 参数。")
    key = _require_key(api_key)
    return ports().weread.fetch_similar_books(
        key,
        bid,
        context=str(context or "").strip(),
        count=int(count or 12),
        max_idx=int(max_idx or 0),
        session_id=str(session_id or "").strip(),
    )


def search_store(
    *,
    api_key: str,
    keyword: str,
    scope: int = 10,
    context: str = "",
    max_idx: int = 0,
    count: int | None = None,
) -> dict[str, Any]:
    """Search the WeRead store via `/store/search`."""
    kw = str(keyword or "").strip()
    if not kw:
        raise ValidationError("请输入搜索关键词。")
    key = _require_key(api_key)
    safe_count = int(count) if count is not None and int(count) > 0 else None
    return ports().weread.search_store(
        key,
        kw,
        scope=int(scope),
        context=str(context or "").strip(),
        max_idx=int(max_idx or 0),
        count=safe_count,
    )


def get_book_info(*, api_key: str, book_id: str) -> dict[str, Any]:
    """Fetch book metadata from WeRead `/book/info`."""
    bid = str(book_id or "").strip()
    if not bid:
        raise ValidationError("缺少 bookId 参数。")
    key = _require_key(api_key)
    return ports().weread.fetch_book_info(key, bid)
