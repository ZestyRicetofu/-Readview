"""WeRead Agent API Gateway client for notebooks, highlights, and personal reviews."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import os
import random
import re
import threading
import time
from typing import Any

import requests

from domain.errors import WeReadError

GATEWAY_URL = "https://i.weread.qq.com/api/agent/gateway"
SKILL_VERSION = os.environ.get("READVIEW_WEREAD_SKILL_VERSION", "1.0.6")
_SKILL_VERSION_LOCK = threading.Lock()


def get_skill_version() -> str:
    """Return active WeRead skill version (env override takes precedence)."""
    env_ver = (os.environ.get("READVIEW_WEREAD_SKILL_VERSION") or "").strip()
    if env_ver:
        return env_ver
    with _SKILL_VERSION_LOCK:
        return str(SKILL_VERSION or "1.0.6").strip()


def set_skill_version(version: str) -> str:
    """Update runtime WeRead skill version reported to the gateway."""
    global SKILL_VERSION
    cleaned = str(version or "").strip()
    if not cleaned:
        return get_skill_version()
    with _SKILL_VERSION_LOCK:
        SKILL_VERSION = cleaned
    return get_skill_version()
MAX_GATEWAY_CONCURRENCY = 4
SYNC_OVERVIEW_WORKERS = 3
SYNC_BOOK_NOTES_WORKERS = 4
SYNC_READTIME_WORKERS = 3
_TRANSIENT_HTTP_CODES = frozenset({429, 502, 503, 504})
_MAX_GATEWAY_RETRIES = 2

_GATEWAY_SEMAPHORE = threading.BoundedSemaphore(MAX_GATEWAY_CONCURRENCY)
_RATE_LOCK = threading.Lock()
_LAST_REQUEST_MONOTONIC = 0.0


def format_duration(seconds: Any) -> str:
    """Convert reading duration in seconds to human-readable Chinese string."""
    try:
        sec = int(float(seconds or 0))
    except (TypeError, ValueError):
        sec = 0
    if sec <= 0:
        return "暂无时长"
    if sec < 60:
        return "不足1分钟"
    total_mins = sec // 60
    hours = total_mins // 60
    mins = total_mins % 60
    if hours > 0:
        return f"{hours}小时{mins}分钟"
    return f"{mins}分钟"


def format_timestamp(ts: Any) -> str:
    """Convert a Unix timestamp (seconds) to YYYY-MM-DD, or empty string if invalid."""
    if ts is None or ts == "":
        return ""
    try:
        value = float(ts)
    except (TypeError, ValueError):
        return ""
    if value <= 0:
        return ""
    # Normalize millisecond timestamps defensively if ever returned.
    if value > 1e12:
        value /= 1000.0
    try:
        return datetime.fromtimestamp(value).strftime("%Y-%m-%d")
    except (OverflowError, OSError, ValueError):
        return ""


def _throttle_gateway_if_live() -> None:
    """Apply a gentle minimum interval between live outbound gateway requests."""
    if hasattr(requests.post, "assert_called"):
        return
    try:
        interval = max(0.0, float(os.environ.get("READVIEW_WEREAD_MIN_INTERVAL", "0.05")))
    except ValueError:
        interval = 0.05
    if interval <= 0.0:
        return
    global _LAST_REQUEST_MONOTONIC
    with _RATE_LOCK:
        now = time.monotonic()
        wait = (_LAST_REQUEST_MONOTONIC + interval) - now
        if wait > 0:
            time.sleep(wait)
        _LAST_REQUEST_MONOTONIC = time.monotonic()


def call_gateway(
    api_key: str,
    api_name: str,
    payload: dict[str, Any] | None = None,
    timeout: int = 20,
) -> dict[str, Any]:
    """Call the WeRead Agent API Gateway with concurrency cap, gentle rate limit, and transient retries."""
    cleaned_key = (api_key or "").strip()
    if not cleaned_key:
        raise WeReadError("请先提供有效的微信读书 WEREAD_API_KEY。")

    body: dict[str, Any] = {
        "api_name": api_name,
        "skill_version": get_skill_version(),
    }
    if payload:
        body.update(payload)

    headers = {
        "Authorization": f"Bearer {cleaned_key}",
        "Content-Type": "application/json",
    }

    resp: requests.Response | None = None
    for attempt in range(_MAX_GATEWAY_RETRIES + 1):
        try:
            with _GATEWAY_SEMAPHORE:
                _throttle_gateway_if_live()
                resp = requests.post(GATEWAY_URL, json=body, headers=headers, timeout=timeout)
        except (requests.Timeout, requests.ConnectionError) as exc:
            if attempt < _MAX_GATEWAY_RETRIES:
                delay = min(6.0, (0.4 * (2 ** attempt)) + random.uniform(0.05, 0.2))
                time.sleep(delay)
                continue
            raise WeReadError(f"连接微信读书接口失败：{exc}") from exc
        except requests.RequestException as exc:
            raise WeReadError(f"连接微信读书接口失败：{exc}") from exc

        if not resp.ok and resp.status_code in _TRANSIENT_HTTP_CODES and attempt < _MAX_GATEWAY_RETRIES:
            delay = min(6.0, (0.4 * (2 ** attempt)) + random.uniform(0.05, 0.2))
            retry_after = resp.headers.get("Retry-After") if hasattr(resp, "headers") else None
            if retry_after:
                try:
                    ra = float(str(retry_after).strip())
                    if ra > 0:
                        delay = min(6.0, ra)
                except ValueError:
                    pass
            time.sleep(delay)
            continue
        break

    assert resp is not None

    try:
        data = resp.json()
    except ValueError as exc:
        raise WeReadError(
            f"微信读书接口返回了非 JSON 响应 (HTTP {resp.status_code})"
        ) from exc

    if not isinstance(data, dict):
        raise WeReadError("微信读书接口返回格式异常。")

    errcode = data.get("errcode")
    if errcode is not None and errcode != 0:
        errmsg = data.get("errmsg") or data.get("msg") or f"微信读书接口错误 (errcode={errcode})"
        if errcode in (-2012, -2010, 401):
            errmsg = f"微信读书鉴权失败，请检查 WEREAD_API_KEY 是否有效 ({errmsg})"
        raise WeReadError(errmsg, errcode=errcode, upgrade_info=data.get("upgrade_info"))

    if not resp.ok:
        raise WeReadError(f"微信读书接口请求失败 (HTTP {resp.status_code})")

    return data


def fetch_notebooks(
    api_key: str,
    page_size: int = 50,
    max_pages: int = 20,
) -> dict[str, Any]:
    """Fetch all user notebooks via cursor pagination (`count` + `lastSort`)."""
    books_by_id: dict[str, dict[str, Any]] = {}
    ordered_ids: list[str] = []
    last_sort: int | None = None
    reported_total_books: int | None = None
    reported_total_notes: int | None = None
    upgrade_info: dict[str, Any] | None = None

    for page in range(max_pages):
        params: dict[str, Any] = {"count": page_size}
        if last_sort is not None:
            params["lastSort"] = last_sort

        data = call_gateway(api_key, "/user/notebooks", params)
        if upgrade_info is None and isinstance(data.get("upgrade_info"), dict):
            upgrade_info = data["upgrade_info"]
        if page == 0:
            if data.get("totalBookCount") is not None:
                reported_total_books = int(data["totalBookCount"])
            if data.get("totalNoteCount") is not None:
                reported_total_notes = int(data["totalNoteCount"])

        items = data.get("books") or []
        if not items:
            break

        for item in items:
            book_id = str(item.get("bookId") or "").strip()
            if not book_id:
                continue
            book_meta = item.get("book") or {}
            highlight_count = int(item.get("noteCount") or 0)
            review_count = int(item.get("reviewCount") or 0)
            bookmark_count = int(item.get("bookmarkCount") or 0)
            total_note_count = highlight_count + review_count + bookmark_count
            sort_val = item.get("sort")

            entry = {
                "bookId": book_id,
                "title": book_meta.get("title") or "未命名书籍",
                "author": book_meta.get("author") or "未知作者",
                "cover": book_meta.get("cover") or "",
                "readerLink": book_meta.get("readerLink") or item.get("readerLink") or "",
                "deepLink": book_meta.get("deepLink") or item.get("deepLink") or "",
                "highlightCount": highlight_count,
                "reviewCount": review_count,
                "bookmarkCount": bookmark_count,
                "totalNoteCount": total_note_count,
                "readingProgress": item.get("readingProgress", 0),
                "markedStatus": item.get("markedStatus", 0),
                "sort": sort_val,
                "updatedDate": format_timestamp(sort_val),
            }

            if book_id not in books_by_id:
                ordered_ids.append(book_id)
            books_by_id[book_id] = entry

        has_more = data.get("hasMore")
        next_sort = items[-1].get("sort")
        if has_more != 1 or next_sort is None or next_sort == last_sort:
            break
        last_sort = next_sort

    books = [books_by_id[bid] for bid in ordered_ids]
    computed_total_notes = sum(b["totalNoteCount"] for b in books)

    result: dict[str, Any] = {
        "totalBookCount": reported_total_books if reported_total_books is not None else len(books),
        "totalNoteCount": reported_total_notes if reported_total_notes is not None else computed_total_notes,
        "books": books,
    }
    if upgrade_info is not None:
        result["upgradeInfo"] = upgrade_info
    return result


def test_connection(api_key: str) -> dict[str, Any]:
    """Verify WeRead API key connectivity via a lightweight `/user/notebooks` call."""
    started = time.perf_counter()
    data = call_gateway(api_key, "/user/notebooks", {"count": 1}, timeout=15)
    latency_ms = int(round((time.perf_counter() - started) * 1000))
    result: dict[str, Any] = {
        "connected": True,
        "totalBookCount": int(data.get("totalBookCount") or len(data.get("books") or [])),
        "totalNoteCount": int(data.get("totalNoteCount") or 0),
        "latencyMs": latency_ms,
    }
    if isinstance(data.get("upgrade_info"), dict):
        result["upgradeInfo"] = data["upgrade_info"]
    return result


def _extract_book_meta(bookmark_data: dict[str, Any], book_id: str) -> dict[str, Any]:
    raw_book = bookmark_data.get("book") or {}
    return {
        "bookId": str(raw_book.get("bookId") or book_id),
        "title": raw_book.get("title") or "未知书籍",
        "author": raw_book.get("author") or "",
        "cover": raw_book.get("cover") or "",
        "readerLink": raw_book.get("readerLink") or "",
        "deepLink": raw_book.get("deepLink") or "",
    }


def fetch_book_notes(
    api_key: str,
    book_id: str,
    max_review_pages: int = 20,
) -> dict[str, Any]:
    """Fetch highlights and personal thoughts/reviews for a book, grouped by chapter."""
    cleaned_book_id = str(book_id or "").strip()
    if not cleaned_book_id:
        raise WeReadError("缺少 bookId 参数。")

    bookmark_data = call_gateway(api_key, "/book/bookmarklist", {"bookId": cleaned_book_id})
    upgrade_info: dict[str, Any] | None = (
        bookmark_data["upgrade_info"] if isinstance(bookmark_data.get("upgrade_info"), dict) else None
    )

    # `/review/list/mine` uses lowercase `bookid`.
    reviews_raw: list[dict[str, Any]] = []
    synckey = 0
    for _ in range(max_review_pages):
        review_data = call_gateway(
            api_key,
            "/review/list/mine",
            {"bookid": cleaned_book_id, "synckey": synckey, "count": 50},
        )
        if upgrade_info is None and isinstance(review_data.get("upgrade_info"), dict):
            upgrade_info = review_data["upgrade_info"]
        batch = review_data.get("reviews") or []
        reviews_raw.extend(batch)
        has_more = review_data.get("hasMore")
        next_synckey = review_data.get("synckey")
        if has_more != 1 or next_synckey is None or next_synckey == synckey:
            break
        synckey = next_synckey

    chapter_meta_map: dict[Any, dict[str, Any]] = {}
    for idx, ch in enumerate(bookmark_data.get("chapters") or []):
        uid = ch.get("chapterUid")
        if uid is None:
            continue
        chapter_meta_map[uid] = {
            "chapterUid": uid,
            "chapterIdx": ch.get("chapterIdx", idx),
            "title": ch.get("title") or f"第 {idx + 1} 章",
        }

    highlights: list[dict[str, Any]] = []
    by_uid_range: dict[tuple[Any, str], dict[str, Any]] = {}
    by_uid_text: dict[tuple[Any, str], dict[str, Any]] = {}
    by_text: dict[str, dict[str, Any]] = {}

    for i, item in enumerate(bookmark_data.get("updated") or []):
        uid = item.get("chapterUid")
        ch_info = chapter_meta_map.get(uid)
        ch_title = ch_info["title"] if ch_info else "未归类章节"
        text = (item.get("markText") or "").strip()
        range_str = str(item.get("range") or "").strip()
        create_time = item.get("createTime") or 0

        note_item = {
            "id": str(item.get("bookmarkId") or f"hl_{i}_{uid}_{range_str}"),
            "kind": "highlight",
            "chapterUid": uid,
            "chapterTitle": ch_title,
            "text": text,
            "thought": "",
            "thoughts": [],
            "range": range_str,
            "createTime": create_time,
            "date": format_timestamp(create_time),
            "star": None,
        }
        highlights.append(note_item)
        if uid is not None and range_str:
            by_uid_range[(uid, range_str)] = note_item
        if uid is not None and text:
            by_uid_text[(uid, text)] = note_item
        if text and text not in by_text:
            by_text[text] = note_item

    standalone_thoughts: list[dict[str, Any]] = []
    seen_review_ids: set[str] = set()
    thought_count = 0

    for i, wrapper in enumerate(reviews_raw):
        review = wrapper.get("review") if isinstance(wrapper, dict) and "review" in wrapper else wrapper
        if not isinstance(review, dict):
            continue

        review_id = str(review.get("reviewId") or wrapper.get("reviewId") or f"rv_{i}")
        if review_id in seen_review_ids:
            continue
        seen_review_ids.add(review_id)

        content = (review.get("content") or "").strip()
        abstract = (review.get("abstract") or "").strip()
        if not content and not abstract:
            continue

        thought_count += 1
        uid = review.get("chapterUid")
        range_str = str(review.get("range") or "").strip()
        create_time = review.get("createTime") or 0
        date_str = format_timestamp(create_time)
        star = review.get("star")
        if star == -1:
            star = None

        matched: dict[str, Any] | None = None
        if uid is not None and range_str:
            matched = by_uid_range.get((uid, range_str))
        if matched is None and uid is not None and abstract:
            matched = by_uid_text.get((uid, abstract))
        if matched is None and abstract:
            matched = by_text.get(abstract)

        if matched is not None and content:
            matched["thoughts"].append(
                {
                    "reviewId": review_id,
                    "content": content,
                    "date": date_str,
                    "star": star,
                }
            )
            matched["thought"] = "\n".join(t["content"] for t in matched["thoughts"])
            continue

        ch_info = chapter_meta_map.get(uid) if uid is not None else None
        chapter_name = (review.get("chapterName") or "").strip()
        if ch_info:
            ch_title = ch_info["title"]
        elif chapter_name:
            ch_title = chapter_name
            if uid is not None and uid not in chapter_meta_map:
                chapter_meta_map[uid] = {
                    "chapterUid": uid,
                    "chapterIdx": review.get("chapterIdx", 999999),
                    "title": chapter_name,
                }
        else:
            ch_title = "整书评 / 未归类"

        kind = "thought" if (abstract or uid is not None or chapter_name) else "book_review"
        standalone_thoughts.append(
            {
                "id": review_id,
                "kind": kind,
                "chapterUid": uid,
                "chapterTitle": ch_title,
                "text": abstract or content,
                "thought": content if abstract else "",
                "thoughts": (
                    [
                        {
                            "reviewId": review_id,
                            "content": content,
                            "date": date_str,
                            "star": star,
                        }
                    ]
                    if (abstract and content)
                    else []
                ),
                "range": range_str,
                "createTime": create_time,
                "date": date_str,
                "star": star,
            }
        )

    all_notes = highlights + standalone_thoughts

    grouped: dict[str, dict[str, Any]] = {}
    for note in all_notes:
        uid = note["chapterUid"]
        ch_info = chapter_meta_map.get(uid) if uid is not None else None
        if ch_info:
            group_key = f"uid:{uid}"
            order_idx = ch_info.get("chapterIdx", 999999)
            title = ch_info["title"]
        elif note["chapterTitle"] != "整书评 / 未归类":
            group_key = f"title:{note['chapterTitle']}"
            order_idx = 999998
            title = note["chapterTitle"]
        else:
            group_key = "__book_reviews__"
            order_idx = 10**9
            title = "整书评 / 未归类"

        if group_key not in grouped:
            grouped[group_key] = {
                "chapterKey": group_key,
                "chapterUid": uid,
                "chapterIdx": order_idx,
                "title": title,
                "notes": [],
            }
        grouped[group_key]["notes"].append(note)

    chapters_list = sorted(grouped.values(), key=lambda c: (c["chapterIdx"], c["title"]))
    for ch in chapters_list:
        ch["notes"].sort(key=lambda n: n.get("createTime") or 0)

    result: dict[str, Any] = {
        "book": _extract_book_meta(bookmark_data, cleaned_book_id),
        "chapters": chapters_list,
        "stats": {
            "highlightCount": len(highlights),
            "thoughtCount": thought_count,
            "totalExportedCount": len(all_notes),
        },
    }
    if upgrade_info is not None:
        result["upgradeInfo"] = upgrade_info
    return result


def _parse_date_bounds(start_date: str, end_date: str) -> tuple[str, str, int]:
    """Validate YYYY-MM-DD bounds, swap if reversed, and return start timestamp with 1-day buffer."""
    raw_start = (start_date or "").strip()
    raw_end = (end_date or "").strip()
    if not raw_start or not raw_end:
        raise WeReadError("日期格式应为 YYYY-MM-DD")
    try:
        dt_start = datetime.strptime(raw_start, "%Y-%m-%d")
        dt_end = datetime.strptime(raw_end, "%Y-%m-%d")
    except ValueError as exc:
        raise WeReadError("日期格式应为 YYYY-MM-DD") from exc

    if dt_start > dt_end:
        dt_start, dt_end = dt_end, dt_start

    start_str = dt_start.strftime("%Y-%m-%d")
    end_str = dt_end.strftime("%Y-%m-%d")
    start_ts_buffered = int(dt_start.timestamp()) - 86400
    return start_str, end_str, start_ts_buffered


def _parse_reading_calendar_data(
    data: dict[str, Any],
    safe_year: int,
    safe_month: int,
) -> dict[str, Any]:
    """Parse `/readdata/detail` monthly payload into daily calendar buckets."""
    month_prefix = f"{safe_year:04d}-{safe_month:02d}-"
    days_map: dict[str, dict[str, Any]] = {}
    for ts_key, raw_sec in (data.get("readTimes") or {}).items():
        date_str = format_timestamp(ts_key)
        if not date_str or not date_str.startswith(month_prefix):
            continue
        try:
            sec = max(0, int(float(raw_sec or 0)))
        except (TypeError, ValueError):
            sec = 0

        if sec <= 0:
            level = 0
        elif sec < 600:
            level = 1
        elif sec < 1800:
            level = 2
        elif sec < 3600:
            level = 3
        else:
            level = 4

        days_map[date_str] = {
            "date": date_str,
            "seconds": sec,
            "formatted": format_duration(sec),
            "level": level,
        }

    total_sec = int(float(data.get("totalReadTime") or 0))
    day_avg_sec = int(float(data.get("dayAverageReadTime") or 0))
    read_days = int(data.get("readDays") or sum(1 for v in days_map.values() if v["seconds"] > 0))

    result: dict[str, Any] = {
        "year": safe_year,
        "month": safe_month,
        "totalReadSeconds": total_sec,
        "totalReadFormatted": format_duration(total_sec),
        "readDays": read_days,
        "dayAverageSeconds": day_avg_sec,
        "dayAverageFormatted": format_duration(day_avg_sec),
        "days": days_map,
    }
    if isinstance(data.get("upgrade_info"), dict):
        result["upgradeInfo"] = data["upgrade_info"]
    return result


def fetch_reading_calendar(
    api_key: str,
    year: int,
    month: int,
) -> dict[str, Any]:
    """Fetch daily reading durations for a given year/month from `/readdata/detail`."""
    safe_year = max(2010, min(2100, int(year)))
    safe_month = max(1, min(12, int(month)))
    base_ts = int(datetime(safe_year, safe_month, 15, 12, 0, 0).timestamp())

    data = call_gateway(
        api_key,
        "/readdata/detail",
        {"mode": "monthly", "baseTime": base_ts},
    )
    return _parse_reading_calendar_data(data, safe_year, safe_month)


def _normalize_ts_float(ts: Any) -> float:
    try:
        val = float(ts)
    except (TypeError, ValueError):
        return 0.0
    if val > 1e12:
        val /= 1000.0
    return val


def fetch_reading_stats_overview(
    api_key: str,
    mode: str = "monthly",
    year: int | None = None,
    month: int | None = None,
) -> dict[str, Any]:
    """Fetch systematic reading statistics, shelf counts, preferences, and monthly calendar."""
    safe_mode = mode if mode in ("weekly", "monthly", "annually", "overall") else "monthly"
    now = datetime.now()
    cal_year = max(2010, min(2100, int(year or now.year)))
    cal_month = max(1, min(12, int(month or now.month)))
    need_separate_calendar = not (
        safe_mode == "monthly" and cal_year == now.year and cal_month == now.month
    )

    def _safe_readdata() -> dict[str, Any]:
        return call_gateway(api_key, "/readdata/detail", {"mode": safe_mode, "baseTime": 0})

    def _safe_shelf() -> dict[str, Any]:
        try:
            return call_gateway(api_key, "/shelf/sync")
        except WeReadError:
            return {}

    def _safe_notebooks() -> dict[str, Any]:
        try:
            return fetch_notebooks(api_key)
        except WeReadError:
            return {}

    def _safe_calendar() -> dict[str, Any] | None:
        if not need_separate_calendar:
            return None
        try:
            return fetch_reading_calendar(api_key, cal_year, cal_month)
        except WeReadError:
            return None

    with ThreadPoolExecutor(max_workers=SYNC_OVERVIEW_WORKERS) as pool:
        rd_fut = pool.submit(_safe_readdata)
        sh_fut = pool.submit(_safe_shelf)
        nb_fut = pool.submit(_safe_notebooks)
        cal_fut = pool.submit(_safe_calendar)

        readdata_res = rd_fut.result()
        shelf_res = sh_fut.result()
        notebooks_res = nb_fut.result()
        calendar_res = cal_fut.result()

    if calendar_res is None:
        calendar_res = _parse_reading_calendar_data(readdata_res, cal_year, cal_month)

    upgrade_info: dict[str, Any] | None = None
    for candidate in (
        readdata_res.get("upgrade_info"),
        shelf_res.get("upgrade_info"),
        notebooks_res.get("upgradeInfo"),
        calendar_res.get("upgradeInfo"),
    ):
        if isinstance(candidate, dict):
            upgrade_info = candidate
            break

    total_read_sec = int(float(readdata_res.get("totalReadTime") or 0))
    day_avg_sec = int(float(readdata_res.get("dayAverageReadTime") or 0))
    read_days = int(readdata_res.get("readDays") or 0)

    compare_raw = readdata_res.get("compare")
    compare_val: float | None = None
    if compare_raw is not None and compare_raw != "":
        try:
            compare_val = float(compare_raw)
        except (TypeError, ValueError):
            compare_val = None

    raw_times = readdata_res.get("readTimes") or {}
    sortable_buckets: list[tuple[float, int]] = []
    for ts_key, raw_sec in raw_times.items():
        ts_val = _normalize_ts_float(ts_key)
        if ts_val <= 0:
            continue
        try:
            sec = max(0, int(float(raw_sec or 0)))
        except (TypeError, ValueError):
            sec = 0
        sortable_buckets.append((ts_val, sec))
    sortable_buckets.sort(key=lambda item: item[0])

    trend_series: list[dict[str, Any]] = []
    for ts_val, sec in sortable_buckets:
        try:
            dt = datetime.fromtimestamp(ts_val)
        except (OverflowError, OSError, ValueError):
            continue
        if safe_mode in ("weekly", "monthly"):
            key = dt.strftime("%Y-%m-%d")
            label = f"{dt.month}/{dt.day}"
        elif safe_mode == "annually":
            key = dt.strftime("%Y-%m")
            label = f"{dt.month}月"
        else:
            key = dt.strftime("%Y")
            label = f"{dt.year}年"
        trend_series.append(
            {
                "key": key,
                "label": label,
                "seconds": sec,
                "formatted": format_duration(sec),
            }
        )

    read_longest: list[dict[str, Any]] = []
    for entry in readdata_res.get("readLongest") or []:
        if not isinstance(entry, dict):
            continue
        sec = max(0, int(float(entry.get("readTime") or 0)))
        tags = [str(t) for t in (entry.get("tags") or []) if t]
        if isinstance(entry.get("book"), dict) and entry["book"]:
            b = entry["book"]
            read_longest.append(
                {
                    "bookId": str(b.get("bookId") or ""),
                    "title": b.get("title") or "未知书籍",
                    "author": b.get("author") or "",
                    "cover": b.get("cover") or "",
                    "isAlbum": False,
                    "readSeconds": sec,
                    "readFormatted": format_duration(sec),
                    "tags": tags,
                    "readerLink": b.get("readerLink") or "",
                    "deepLink": b.get("deepLink") or "",
                }
            )
        elif isinstance(entry.get("albumInfo"), dict) and entry["albumInfo"]:
            a = entry["albumInfo"]
            read_longest.append(
                {
                    "bookId": str(a.get("albumId") or ""),
                    "title": a.get("name") or a.get("title") or "有声专辑",
                    "author": a.get("authorName") or "",
                    "cover": a.get("cover") or "",
                    "isAlbum": True,
                    "readSeconds": sec,
                    "readFormatted": format_duration(sec),
                    "tags": tags,
                    "readerLink": "",
                    "deepLink": "",
                }
            )

    prefer_categories: list[dict[str, Any]] = []
    for cat in readdata_res.get("preferCategory") or []:
        if not isinstance(cat, dict):
            continue
        sec = max(0, int(float(cat.get("readingTime") or 0)))
        prefer_categories.append(
            {
                "categoryId": cat.get("categoryId"),
                "categoryTitle": cat.get("categoryTitle") or "未分类",
                "parentCategoryTitle": cat.get("parentCategoryTitle") or "",
                "readingSeconds": sec,
                "readingFormatted": format_duration(sec),
                "readingCount": int(cat.get("readingCount") or 0),
                "val": float(cat.get("val") or 0),
            }
        )

    prefer_time_slots: list[dict[str, Any]] = []
    raw_prefer_time = readdata_res.get("preferTime") or []
    for idx in range(min(24, len(raw_prefer_time))):
        hour = (6 + idx) % 24
        try:
            sec = max(0, int(float(raw_prefer_time[idx] or 0)))
        except (TypeError, ValueError):
            sec = 0
        prefer_time_slots.append(
            {
                "hour": hour,
                "label": f"{hour:02d}:00",
                "seconds": sec,
                "formatted": format_duration(sec),
            }
        )

    prefer_authors: list[dict[str, Any]] = []
    for auth in readdata_res.get("preferAuthor") or []:
        if not isinstance(auth, dict):
            continue
        prefer_authors.append(
            {
                "name": auth.get("name") or "未知作者",
                "count": int(auth.get("count") or 0),
                "readTime": str(auth.get("readTime") or ""),
            }
        )

    read_stat = [
        {"stat": str(item.get("stat") or ""), "counts": str(item.get("counts") or "")}
        for item in (readdata_res.get("readStat") or [])
        if isinstance(item, dict)
    ]

    wr_read_sec = max(0, int(float(readdata_res.get("wrReadTime") or 0)))
    wr_listen_sec = max(0, int(float(readdata_res.get("wrListenTime") or 0)))

    shelf_books = shelf_res.get("books") or []
    shelf_albums = shelf_res.get("albums") or []
    has_mp = bool(shelf_res.get("mp"))
    shelf_total = len(shelf_books) + len(shelf_albums) + (1 if has_mp else 0)
    finished_count = sum(1 for b in shelf_books if int(b.get("finishReading") or 0) == 1)
    public_count = sum(1 for b in shelf_books if int(b.get("secret") or 0) == 0) + sum(
        1 for a in shelf_albums if int((a.get("albumInfoExtra") or {}).get("secret") or 0) == 0
    )
    private_count = (
        sum(1 for b in shelf_books if int(b.get("secret") or 0) == 1)
        + sum(1 for a in shelf_albums if int((a.get("albumInfoExtra") or {}).get("secret") or 0) == 1)
        + (1 if has_mp else 0)
    )

    result: dict[str, Any] = {
        "mode": safe_mode,
        "summary": {
            "totalReadSeconds": total_read_sec,
            "totalReadFormatted": format_duration(total_read_sec),
            "readDays": read_days,
            "dayAverageSeconds": day_avg_sec,
            "dayAverageFormatted": format_duration(day_avg_sec),
            "compare": compare_val,
            "readStat": read_stat,
            "rankText": str((readdata_res.get("rank") or {}).get("text") or ""),
        },
        "shelf": {
            "totalItems": shelf_total,
            "ebookCount": len(shelf_books),
            "albumCount": len(shelf_albums),
            "hasMp": has_mp,
            "finishedCount": finished_count,
            "publicCount": public_count,
            "privateCount": private_count,
            "notebookBookCount": int(notebooks_res.get("totalBookCount") or len(notebooks_res.get("books") or [])),
            "totalNoteCount": int(notebooks_res.get("totalNoteCount") or 0),
        },
        "trendSeries": trend_series,
        "readLongest": read_longest,
        "preferences": {
            "preferCategoryWord": str(readdata_res.get("preferCategoryWord") or ""),
            "preferCategories": prefer_categories,
            "preferTimeWord": str(readdata_res.get("preferTimeWord") or ""),
            "preferTimeSlots": prefer_time_slots,
            "preferAuthors": prefer_authors,
            "readRate": readdata_res.get("readRate"),
            "wrReadSeconds": wr_read_sec,
            "wrReadFormatted": format_duration(wr_read_sec),
            "wrListenSeconds": wr_listen_sec,
            "wrListenFormatted": format_duration(wr_listen_sec),
        },
        "calendar": calendar_res,
    }
    if upgrade_info is not None:
        result["upgradeInfo"] = upgrade_info
    return result


def extract_primary_category(raw_category: Any) -> str:
    """Normalize a WeRead category string (e.g. '历史-中国古代') to its top-level category."""
    raw = str(raw_category or "").strip()
    if not raw:
        return "未分类"
    primary = re.split(r"[-—/>·]", raw, maxsplit=1)[0].strip()
    return primary or "未分类"


def fetch_notes_by_topic(
    api_key: str,
    keyword: str = "",
    category: str = "",
    max_books: int = 35,
) -> dict[str, Any]:
    """Aggregate notebook primary categories and search cross-book notes by topic or category."""
    cleaned_keyword = (keyword or "").strip()
    cleaned_category = extract_primary_category(category) if (category or "").strip() else ""
    safe_max_books = max(1, min(40, int(max_books or 35)))

    def _safe_shelf() -> dict[str, Any]:
        try:
            return call_gateway(api_key, "/shelf/sync")
        except WeReadError:
            return {}

    with ThreadPoolExecutor(max_workers=SYNC_OVERVIEW_WORKERS) as pool:
        nb_fut = pool.submit(fetch_notebooks, api_key)
        sh_fut = pool.submit(_safe_shelf)
        notebooks = nb_fut.result()
        shelf_res = sh_fut.result()

    upgrade_info: dict[str, Any] | None = (
        notebooks["upgradeInfo"] if isinstance(notebooks.get("upgradeInfo"), dict) else None
    )
    books = notebooks.get("books") or []

    primary_category_by_book: dict[str, str] = {}
    raw_category_by_book: dict[str, str] = {}
    for sb in shelf_res.get("books") or []:
        bid = str(sb.get("bookId") or "").strip()
        if bid:
            raw_cat = str(sb.get("category") or "").strip()
            raw_category_by_book[bid] = raw_cat
            primary_category_by_book[bid] = extract_primary_category(raw_cat)

    category_stats: dict[str, dict[str, Any]] = {}
    for b in books:
        bid = str(b.get("bookId") or "")
        cat = primary_category_by_book.get(bid) or "未分类"
        entry = category_stats.setdefault(
            cat, {"name": cat, "bookCount": 0, "totalNoteCount": 0}
        )
        entry["bookCount"] += 1
        entry["totalNoteCount"] += int(b.get("totalNoteCount") or 0)

    categories_list = sorted(
        category_stats.values(),
        key=lambda item: (item["totalNoteCount"], item["bookCount"]),
        reverse=True,
    )

    if not cleaned_keyword and not cleaned_category:
        res: dict[str, Any] = {
            "categories": categories_list,
            "keyword": "",
            "category": "",
            "scannedBooks": 0,
            "truncated": False,
            "totalNoteCount": 0,
            "requiresQuery": True,
            "books": [],
            "notes": [],
        }
        if upgrade_info is not None:
            res["upgradeInfo"] = upgrade_info
        return res

    if cleaned_category:
        eligible = [
            b
            for b in books
            if (primary_category_by_book.get(str(b.get("bookId") or "")) or "未分类") == cleaned_category
        ]
    else:
        eligible = list(books)

    truncated = len(eligible) > safe_max_books
    candidates = eligible[:safe_max_books]
    tokens = [tok.lower() for tok in cleaned_keyword.split() if tok.strip()]

    def _load_one(book_entry: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        return book_entry, fetch_book_notes(api_key, book_entry["bookId"])

    loaded: list[tuple[dict[str, Any], dict[str, Any]]] = []
    if candidates:
        with ThreadPoolExecutor(max_workers=SYNC_BOOK_NOTES_WORKERS) as pool:
            loaded = list(pool.map(_load_one, candidates))

    matched_notes: list[dict[str, Any]] = []
    matched_books_map: dict[str, dict[str, Any]] = {}

    for book_entry, book_notes_data in loaded:
        if upgrade_info is None and isinstance(book_notes_data.get("upgradeInfo"), dict):
            upgrade_info = book_notes_data["upgradeInfo"]
        book_meta = book_notes_data.get("book") or {}
        bid = str(book_meta.get("bookId") or book_entry.get("bookId") or "")
        b_title = book_meta.get("title") or book_entry.get("title") or "未知书籍"
        b_author = book_meta.get("author") or book_entry.get("author") or ""
        b_cover = book_meta.get("cover") or book_entry.get("cover") or ""
        b_reader = book_meta.get("readerLink") or book_entry.get("readerLink") or ""
        b_deep = book_meta.get("deepLink") or book_entry.get("deepLink") or ""
        b_cat = primary_category_by_book.get(bid) or "未分类"
        b_raw_cat = raw_category_by_book.get(bid) or ""

        for ch in book_notes_data.get("chapters") or []:
            for note in ch.get("notes") or []:
                haystack = " ".join(
                    [
                        str(note.get("text") or ""),
                        str(note.get("thought") or ""),
                        str(note.get("chapterTitle") or ""),
                        b_title,
                        b_cat,
                        b_raw_cat,
                    ]
                ).lower()
                if tokens and not all(tok in haystack for tok in tokens):
                    continue

                enriched = dict(note)
                enriched["id"] = f"{bid}:{note.get('id', '')}"
                enriched["bookId"] = bid
                enriched["bookTitle"] = b_title
                enriched["bookAuthor"] = b_author
                enriched["bookReaderLink"] = b_reader
                enriched["bookDeepLink"] = b_deep
                enriched["category"] = b_cat
                matched_notes.append(enriched)

                b_summary = matched_books_map.setdefault(
                    bid,
                    {
                        "bookId": bid,
                        "title": b_title,
                        "author": b_author,
                        "cover": b_cover,
                        "category": b_cat,
                        "matchedNoteCount": 0,
                    },
                )
                b_summary["matchedNoteCount"] += 1

    matched_notes.sort(key=lambda n: n.get("createTime") or 0, reverse=True)
    matched_books = sorted(
        matched_books_map.values(),
        key=lambda item: item["matchedNoteCount"],
        reverse=True,
    )

    result: dict[str, Any] = {
        "categories": categories_list,
        "keyword": cleaned_keyword,
        "category": cleaned_category,
        "scannedBooks": len(candidates),
        "truncated": truncated,
        "totalNoteCount": len(matched_notes),
        "requiresQuery": False,
        "books": matched_books,
        "notes": matched_notes,
    }
    if upgrade_info is not None:
        result["upgradeInfo"] = upgrade_info
    return result


def fetch_notes_by_date(
    api_key: str,
    start_date: str,
    end_date: str,
    all_notes: bool = False,
    max_books: int = 30,
) -> dict[str, Any]:
    """Aggregate cross-book notes and read books within [start_date, end_date] (or all notes)."""
    if all_notes:
        today_str = datetime.now().strftime("%Y-%m-%d")
        start_str = "1970-01-01"
        end_str = end_date.strip() if (end_date or "").strip() else today_str
        start_ts_buffered = 0
        safe_max_books = max(1, min(50, int(max_books or 50)))
    else:
        start_str, end_str, start_ts_buffered = _parse_date_bounds(start_date, end_date)
        safe_max_books = max(1, min(50, int(max_books or 30)))

    notebooks = fetch_notebooks(api_key)
    books = notebooks.get("books") or []
    upgrade_info: dict[str, Any] | None = (
        notebooks["upgradeInfo"] if isinstance(notebooks.get("upgradeInfo"), dict) else None
    )

    # Collect up to 12 distinct recent active dates from notebooks (descending).
    active_dates_set: set[str] = set()
    for b in books:
        d = (b.get("updatedDate") or "").strip()
        if d:
            active_dates_set.add(d)
    recent_active_dates = sorted(active_dates_set, reverse=True)[:12]

    # Prune books whose latest note timestamp (`sort`) is strictly older than start_ts - 1 day.
    if all_notes:
        eligible = list(books)
    else:
        eligible = []
        for b in books:
            sort_val = b.get("sort")
            if sort_val is None or sort_val == "":
                eligible.append(b)
                continue
            try:
                s_num = float(sort_val)
                if s_num > 1e12:
                    s_num /= 1000.0
                if s_num >= start_ts_buffered:
                    eligible.append(b)
            except (TypeError, ValueError):
                eligible.append(b)

    truncated = len(eligible) > safe_max_books
    candidates = eligible[:safe_max_books]

    def _load_one(book_entry: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        return book_entry, fetch_book_notes(api_key, book_entry["bookId"])

    def _safe_readdata() -> dict[str, Any]:
        try:
            if all_notes:
                return call_gateway(api_key, "/readdata/detail", {"mode": "overall", "baseTime": 0})
            if start_str[:7] == end_str[:7]:
                mid_ts = int(datetime.strptime(start_str, "%Y-%m-%d").timestamp()) + 43200
                return call_gateway(api_key, "/readdata/detail", {"mode": "monthly", "baseTime": mid_ts})
            if start_str[:4] == end_str[:4]:
                mid_ts = int(datetime.strptime(start_str, "%Y-%m-%d").timestamp()) + 43200
                return call_gateway(api_key, "/readdata/detail", {"mode": "annually", "baseTime": mid_ts})
            return call_gateway(api_key, "/readdata/detail", {"mode": "overall", "baseTime": 0})
        except WeReadError:
            return {}

    def _safe_shelf() -> dict[str, Any]:
        try:
            return call_gateway(api_key, "/shelf/sync")
        except WeReadError:
            return {}

    loaded: list[tuple[dict[str, Any], dict[str, Any]]] = []
    readdata_res: dict[str, Any] = {}
    shelf_res: dict[str, Any] = {}

    with ThreadPoolExecutor(max_workers=SYNC_BOOK_NOTES_WORKERS) as pool:
        rd_fut = pool.submit(_safe_readdata)
        sh_fut = pool.submit(_safe_shelf)
        note_futs = [pool.submit(_load_one, entry) for entry in candidates]
        for fut in note_futs:
            loaded.append(fut.result())
        readdata_res = rd_fut.result()
        shelf_res = sh_fut.result()

    # Period reading times from /readdata/detail -> readLongest[]
    period_read_times: dict[str, int] = {}
    readdata_books_meta: dict[str, dict[str, Any]] = {}
    for entry in readdata_res.get("readLongest") or []:
        b_info = entry.get("book") or {}
        bid = str(b_info.get("bookId") or "").strip()
        if not bid:
            continue
        sec = int(float(entry.get("readTime") or 0))
        period_read_times[bid] = sec
        readdata_books_meta[bid] = b_info

    days_map: dict[str, list[dict[str, Any]]] = {}
    total_matched = 0
    books_summary_map: dict[str, dict[str, Any]] = {}
    notebooks_by_id = {str(b.get("bookId") or ""): b for b in books}

    def _ensure_book_summary(
        bid: str,
        title: str,
        author: str,
        cover: str,
        reader_link: str,
        deep_link: str,
    ) -> dict[str, Any]:
        if bid not in books_summary_map:
            nb = notebooks_by_id.get(bid) or {}
            books_summary_map[bid] = {
                "bookId": bid,
                "title": title or nb.get("title") or "未知书籍",
                "author": author or nb.get("author") or "",
                "cover": cover or nb.get("cover") or "",
                "readerLink": reader_link or nb.get("readerLink") or "",
                "deepLink": deep_link or nb.get("deepLink") or "",
                "noteCountInRange": 0,
                "totalNoteCount": int(nb.get("totalNoteCount") or 0),
                "readTimeSeconds": period_read_times.get(bid, 0),
                "readTimeFormatted": format_duration(period_read_times.get(bid, 0)),
                "readTimeSource": "period" if bid in period_read_times else "none",
                "lastActiveDate": "",
                "noteIds": [],
            }
        return books_summary_map[bid]

    for book_entry, book_notes_data in loaded:
        if upgrade_info is None and isinstance(book_notes_data.get("upgradeInfo"), dict):
            upgrade_info = book_notes_data["upgradeInfo"]
        book_meta = book_notes_data.get("book") or {}
        book_id = str(book_meta.get("bookId") or book_entry.get("bookId") or "")
        book_title = book_meta.get("title") or book_entry.get("title") or "未知书籍"
        book_author = book_meta.get("author") or book_entry.get("author") or ""
        book_cover = book_meta.get("cover") or book_entry.get("cover") or ""
        book_reader_link = book_meta.get("readerLink") or book_entry.get("readerLink") or ""
        book_deep_link = book_meta.get("deepLink") or book_entry.get("deepLink") or ""

        for ch in book_notes_data.get("chapters") or []:
            for note in ch.get("notes") or []:
                note_date = (note.get("date") or "").strip()
                matched_date = ""
                if all_notes:
                    matched_date = note_date or (book_entry.get("updatedDate") or "未知日期")
                elif note_date and start_str <= note_date <= end_str:
                    matched_date = note_date
                else:
                    matching_thought_dates = [
                        (t.get("date") or "").strip()
                        for t in (note.get("thoughts") or [])
                        if (t.get("date") or "").strip()
                        and start_str <= (t.get("date") or "").strip() <= end_str
                    ]
                    if matching_thought_dates:
                        matched_date = max(matching_thought_dates)

                if not matched_date:
                    continue

                enriched = dict(note)
                enriched_id = f"{book_id}:{note.get('id', '')}"
                enriched["id"] = enriched_id
                enriched["bookId"] = book_id
                enriched["bookTitle"] = book_title
                enriched["bookAuthor"] = book_author
                enriched["bookReaderLink"] = book_reader_link
                enriched["bookDeepLink"] = book_deep_link
                enriched["matchedDate"] = matched_date
                enriched["date"] = matched_date

                days_map.setdefault(matched_date, []).append(enriched)
                total_matched += 1

                bs = _ensure_book_summary(
                    book_id,
                    book_title,
                    book_author,
                    book_cover,
                    book_reader_link,
                    book_deep_link,
                )
                bs["noteCountInRange"] += 1
                bs["noteIds"].append(enriched_id)
                if matched_date != "未知日期" and (
                    not bs["lastActiveDate"] or matched_date > bs["lastActiveDate"]
                ):
                    bs["lastActiveDate"] = matched_date

    # Include shelf books that were read during [start_str, end_str] even without notes in range
    for sb in shelf_res.get("books") or []:
        read_date = format_timestamp(sb.get("readUpdateTime"))
        if not read_date:
            continue
        if all_notes or (start_str <= read_date <= end_str):
            bid = str(sb.get("bookId") or "").strip()
            if not bid:
                continue
            bs = _ensure_book_summary(
                bid,
                sb.get("title") or "",
                sb.get("author") or "",
                sb.get("cover") or "",
                sb.get("readerLink") or "",
                sb.get("deepLink") or "",
            )
            if not bs["lastActiveDate"] or read_date > bs["lastActiveDate"]:
                bs["lastActiveDate"] = read_date

    # Enrich books missing period reading time with cumulative reading time from /book/getprogress
    need_progress_ids = [
        bid for bid, bs in books_summary_map.items() if bs["readTimeSeconds"] <= 0
    ][:12]

    def _safe_progress(bid: str) -> tuple[str, int]:
        try:
            p = call_gateway(api_key, "/book/getprogress", {"bookId": bid}, timeout=10)
            sec = int(float((p.get("book") or {}).get("recordReadingTime") or 0))
            return bid, sec
        except WeReadError:
            return bid, 0

    if need_progress_ids:
        with ThreadPoolExecutor(max_workers=SYNC_READTIME_WORKERS) as pool:
            for bid, sec in pool.map(_safe_progress, need_progress_ids):
                if sec > 0 and bid in books_summary_map:
                    books_summary_map[bid]["readTimeSeconds"] = sec
                    books_summary_map[bid]["readTimeFormatted"] = format_duration(sec)
                    books_summary_map[bid]["readTimeSource"] = "total"

    books_summary = sorted(
        books_summary_map.values(),
        key=lambda item: (item["readTimeSeconds"], item["noteCountInRange"], item["lastActiveDate"]),
        reverse=True,
    )

    days_list = []
    for day_str in sorted(days_map.keys(), reverse=True):
        day_notes = sorted(
            days_map[day_str],
            key=lambda n: n.get("createTime") or 0,
            reverse=True,
        )
        days_list.append({"date": day_str, "notes": day_notes})

    result: dict[str, Any] = {
        "startDate": start_str,
        "endDate": end_str,
        "allNotes": bool(all_notes),
        "scannedBooks": len(candidates),
        "truncated": truncated,
        "totalNoteCount": total_matched,
        "recentActiveDates": recent_active_dates,
        "books": books_summary,
        "days": days_list,
    }
    if upgrade_info is not None:
        result["upgradeInfo"] = upgrade_info
    return result


def _safe_int(val: Any) -> int:
    try:
        return int(float(val or 0))
    except (TypeError, ValueError):
        return 0


def _normalize_recommend_book(raw: dict[str, Any], *, idx: int = 0) -> dict[str, Any]:
    """Normalize a book record from `/book/recommend` or `/book/similar` without fabricating links."""
    rating_detail = raw.get("newRatingDetail")
    rating_title = ""
    if isinstance(rating_detail, dict):
        rating_title = str(rating_detail.get("title") or "").strip()

    raw_rating = raw.get("newRating")
    try:
        rating_val = float(raw_rating) if raw_rating is not None and raw_rating != "" else 0.0
    except (TypeError, ValueError):
        rating_val = 0.0

    return {
        "bookId": str(raw.get("bookId") or "").strip(),
        "title": str(raw.get("title") or "未知书目").strip(),
        "author": str(raw.get("author") or "未知作者").strip(),
        "cover": str(raw.get("cover") or "").strip(),
        "intro": str(raw.get("intro") or "").strip(),
        "category": str(raw.get("category") or "").strip(),
        "reason": str(raw.get("reason") or "").strip(),
        "readingCount": _safe_int(raw.get("readingCount")),
        "searchIdx": _safe_int(raw.get("searchIdx") if raw.get("searchIdx") is not None else idx),
        "newRating": rating_val,
        "newRatingCount": _safe_int(raw.get("newRatingCount")),
        "ratingTitle": rating_title,
        "readerLink": str(raw.get("readerLink") or "").strip(),
        "deepLink": str(raw.get("deepLink") or "").strip(),
    }


def fetch_book_recommendations(
    api_key: str,
    *,
    context: str = "",
    count: int = 12,
    max_idx: int = 0,
) -> dict[str, Any]:
    """Fetch personalized book recommendations via WeRead `/book/recommend`."""
    safe_count = max(1, min(30, int(count or 12)))
    safe_max_idx = max(0, int(max_idx or 0))
    cleaned_ctx = str(context or "").strip() or "为当前用户推荐微信读书好书"

    data = call_gateway(
        api_key,
        "/book/recommend",
        {
            "context": cleaned_ctx,
            "count": safe_count,
            "maxIdx": safe_max_idx,
        },
    )
    raw_books = data.get("books") if isinstance(data.get("books"), list) else []
    books: list[dict[str, Any]] = []
    for pos, item in enumerate(raw_books, start=1):
        if not isinstance(item, dict):
            continue
        norm = _normalize_recommend_book(item, idx=safe_max_idx + pos)
        if norm["bookId"] or norm["title"]:
            books.append(norm)

    last_search_idx = max((b["searchIdx"] for b in books), default=safe_max_idx)
    next_max_idx = last_search_idx if last_search_idx > safe_max_idx else safe_max_idx + len(books)
    result: dict[str, Any] = {
        "mode": "recommend",
        "books": books,
        "nextMaxIdx": next_max_idx,
        "hasMore": len(books) > 0,
    }
    upgrade_info = data.get("upgrade_info")
    if upgrade_info is not None:
        result["upgradeInfo"] = upgrade_info
    return result


def fetch_similar_books(
    api_key: str,
    book_id: str,
    *,
    context: str = "",
    count: int = 12,
    max_idx: int = 0,
    session_id: str = "",
) -> dict[str, Any]:
    """Fetch similar book recommendations via WeRead `/book/similar` (explicit count & maxIdx)."""
    bid = str(book_id or "").strip()
    if not bid:
        raise WeReadError("缺少 bookId 参数，无法获取相似书推荐。")
    safe_count = max(1, min(30, int(count or 12)))
    safe_max_idx = max(0, int(max_idx or 0))
    cleaned_ctx = str(context or "").strip() or f"查找与 bookId={bid} 相似的书籍"

    payload: dict[str, Any] = {
        "bookId": bid,
        "context": cleaned_ctx,
        "count": safe_count,
        "maxIdx": safe_max_idx,
    }
    cleaned_sid = str(session_id or "").strip()
    if cleaned_sid:
        payload["sessionId"] = cleaned_sid

    data = call_gateway(api_key, "/book/similar", payload)
    similar_block = data.get("booksimilar") if isinstance(data.get("booksimilar"), dict) else {}
    raw_items = similar_block.get("books") if isinstance(similar_block.get("books"), list) else []
    next_sid = str(similar_block.get("sessionId") or cleaned_sid or "").strip()

    books: list[dict[str, Any]] = []
    last_idx = safe_max_idx
    for pos, entry in enumerate(raw_items, start=1):
        if not isinstance(entry, dict):
            continue
        raw_idx = entry.get("idx")
        try:
            entry_idx = int(float(raw_idx)) if raw_idx is not None else safe_max_idx + pos
        except (TypeError, ValueError):
            entry_idx = safe_max_idx + pos
        last_idx = max(last_idx, entry_idx)

        book_wrap = entry.get("book") if isinstance(entry.get("book"), dict) else entry
        info = book_wrap.get("bookInfo") if isinstance(book_wrap.get("bookInfo"), dict) else book_wrap
        if not isinstance(info, dict):
            continue
        norm = _normalize_recommend_book(info, idx=entry_idx)
        norm["searchIdx"] = entry_idx
        if norm["bookId"] or norm["title"]:
            books.append(norm)

    result: dict[str, Any] = {
        "mode": "similar",
        "sourceBookId": bid,
        "sessionId": next_sid,
        "books": books,
        "nextMaxIdx": last_idx if last_idx > safe_max_idx else safe_max_idx + len(books),
        "hasMore": len(books) > 0,
    }
    upgrade_info = data.get("upgrade_info")
    if upgrade_info is not None:
        result["upgradeInfo"] = upgrade_info
    return result


VALID_SEARCH_SCOPES = (0, 2, 4, 6, 10, 12, 13, 14, 16)


def _format_publish_date(raw: Any) -> str:
    if raw is None or raw == "":
        return ""
    if isinstance(raw, (int, float)):
        return format_timestamp(raw)
    text = str(raw).strip()
    if text.isdigit():
        return format_timestamp(int(text))
    return text[:10] if len(text) >= 10 else text


def _normalize_search_item(entry: dict[str, Any], idx: int) -> dict[str, Any]:
    raw_idx = entry.get("searchIdx")
    try:
        search_idx = int(float(raw_idx)) if raw_idx is not None else idx
    except (TypeError, ValueError):
        search_idx = idx

    book_info = entry.get("bookInfo") if isinstance(entry.get("bookInfo"), dict) else entry
    title = str(book_info.get("title") or book_info.get("name") or entry.get("title") or "").strip()
    book_id = str(book_info.get("bookId") or entry.get("bookId") or "").strip()
    cover = str(book_info.get("cover") or entry.get("cover") or "").strip()
    author = str(book_info.get("author") or entry.get("author") or "").strip()
    intro = str(book_info.get("intro") or book_info.get("desc") or entry.get("intro") or "").strip()
    publisher = str(book_info.get("publisher") or "").strip()
    category = str(book_info.get("category") or "").strip()
    soldout = bool(int(book_info.get("soldout") or 0))
    reader_link = str(book_info.get("readerLink") or entry.get("readerLink") or "").strip()
    deep_link = str(book_info.get("deepLink") or entry.get("deepLink") or "").strip()

    raw_rating = entry.get("newRating") if entry.get("newRating") is not None else book_info.get("newRating")
    rating_val = 0.0
    try:
        if raw_rating is not None:
            rating_val = float(raw_rating)
    except (TypeError, ValueError):
        rating_val = 0.0
    if rating_val > 100:
        rating_val = rating_val / 10.0

    rating_detail = entry.get("newRatingDetail") or book_info.get("newRatingDetail") or {}
    rating_title = str(rating_detail.get("title") or "").strip() if isinstance(rating_detail, dict) else ""

    raw_reading_cnt = entry.get("readingCount") if entry.get("readingCount") is not None else book_info.get("readingCount")
    raw_rating_cnt = entry.get("newRatingCount") if entry.get("newRatingCount") is not None else book_info.get("newRatingCount")
    item_type = "book" if (book_id or cover) else "generic"

    return {
        "itemType": item_type,
        "bookId": book_id,
        "title": title or "未命名条目",
        "author": author,
        "cover": cover,
        "intro": intro,
        "publisher": publisher,
        "category": category,
        "soldout": soldout,
        "readingCount": _safe_int(raw_reading_cnt),
        "newRating": rating_val,
        "newRatingCount": _safe_int(raw_rating_cnt),
        "ratingTitle": rating_title,
        "readerLink": reader_link,
        "deepLink": deep_link,
        "searchIdx": search_idx,
    }


def search_store(
    api_key: str,
    keyword: str,
    *,
    scope: int = 10,
    context: str = "",
    max_idx: int = 0,
    count: int | None = None,
) -> dict[str, Any]:
    """Search the WeRead store via `/store/search` (V3) without filtering by returned group scope."""
    cleaned_kw = str(keyword or "").strip()
    if not cleaned_kw:
        raise WeReadError("请输入搜索关键词。")

    try:
        req_scope = int(scope)
    except (TypeError, ValueError):
        req_scope = 10
    if req_scope not in VALID_SEARCH_SCOPES:
        req_scope = 10

    safe_max_idx = max(0, int(max_idx or 0))
    cleaned_ctx = str(context or "").strip() or f"搜索「{cleaned_kw}」"

    payload: dict[str, Any] = {
        "keyword": cleaned_kw,
        "scope": req_scope,
        "context": cleaned_ctx,
        "maxIdx": safe_max_idx,
    }
    if count is not None:
        safe_count = max(1, min(50, int(count)))
        payload["count"] = safe_count

    data = call_gateway(api_key, "/store/search", payload)
    raw_results = data.get("results") if isinstance(data.get("results"), list) else []

    groups: list[dict[str, Any]] = []
    last_search_idx = safe_max_idx
    total_returned = 0

    for g_pos, grp in enumerate(raw_results):
        if not isinstance(grp, dict):
            continue
        raw_books = grp.get("books") if isinstance(grp.get("books"), list) else []
        items: list[dict[str, Any]] = []
        for i_pos, entry in enumerate(raw_books, start=1):
            if not isinstance(entry, dict):
                continue
            item = _normalize_search_item(entry, idx=safe_max_idx + total_returned + i_pos)
            last_search_idx = max(last_search_idx, int(item["searchIdx"] or 0))
            items.append(item)
        if not items:
            continue
        total_returned += len(items)
        groups.append(
            {
                "title": str(grp.get("title") or ("相关结果" if g_pos == 0 else "更多结果")).strip(),
                "scope": _safe_int(grp.get("scope")),
                "scopeCount": _safe_int(grp.get("scopeCount")),
                "currentCount": len(items),
                "items": items,
            }
        )

    raw_has_more = data.get("hasMore")
    has_more = bool(_safe_int(raw_has_more) == 1 and total_returned > 0)
    next_max_idx = last_search_idx if last_search_idx > safe_max_idx else safe_max_idx + total_returned

    result: dict[str, Any] = {
        "keyword": cleaned_kw,
        "scope": req_scope,
        "sid": str(data.get("sid") or "").strip(),
        "groups": groups,
        "returnedCount": total_returned,
        "nextMaxIdx": next_max_idx,
        "hasMore": has_more,
    }
    upgrade_info = data.get("upgrade_info")
    if upgrade_info is not None:
        result["upgradeInfo"] = upgrade_info
    return result


def fetch_book_info(api_key: str, book_id: str) -> dict[str, Any]:
    """Fetch full metadata for a single book via WeRead `/book/info`."""
    bid = str(book_id or "").strip()
    if not bid:
        raise WeReadError("缺少 bookId 参数。")

    data = call_gateway(api_key, "/book/info", {"bookId": bid})
    raw_rating = data.get("newRating")
    rating_val = 0.0
    try:
        if raw_rating is not None:
            rating_val = float(raw_rating)
    except (TypeError, ValueError):
        rating_val = 0.0
    if rating_val > 100:
        rating_val = rating_val / 10.0

    rating_detail = data.get("newRatingDetail") if isinstance(data.get("newRatingDetail"), dict) else {}
    rating_title = str(rating_detail.get("title") or "").strip()

    result: dict[str, Any] = {
        "bookId": str(data.get("bookId") or bid).strip(),
        "title": str(data.get("title") or "未命名书籍").strip(),
        "author": str(data.get("author") or "未知作者").strip(),
        "translator": str(data.get("translator") or "").strip(),
        "cover": str(data.get("cover") or "").strip(),
        "intro": str(data.get("intro") or "").strip(),
        "category": str(data.get("category") or "").strip(),
        "publisher": str(data.get("publisher") or "").strip(),
        "publishTime": _format_publish_date(data.get("publishTime")),
        "isbn": str(data.get("isbn") or "").strip(),
        "wordCount": _safe_int(data.get("wordCount")),
        "newRating": rating_val,
        "newRatingCount": _safe_int(data.get("newRatingCount")),
        "ratingTitle": rating_title,
        "readerLink": str(data.get("readerLink") or "").strip(),
        "deepLink": str(data.get("deepLink") or "").strip(),
    }
    upgrade_info = data.get("upgrade_info")
    if upgrade_info is not None:
        result["upgradeInfo"] = upgrade_info
    return result
