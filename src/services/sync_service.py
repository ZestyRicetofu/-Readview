"""Incremental synchronization orchestrator between WeRead Gateway and local SQLite."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import threading
import time
from typing import Any, Callable

from app_logging import get_logger
from application.context import ports
from domain.errors import AppError, ValidationError, WeReadError

logger = get_logger("services.sync")


class SyncCancelledError(AppError):
    """Raised when a background sync job is cancelled by the user."""

    code = "JOB_CANCELLED"
    http_status = 409


def _now_utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _emit_progress(
    progress_cb: Callable[[float, str, str], None] | None,
    progress: float,
    stage: str,
    detail: str,
) -> None:
    if progress_cb is None:
        return
    try:
        progress_cb(progress, stage, detail)
    except Exception:
        pass


def _check_cancelled(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise SyncCancelledError("同步任务已被用户取消。")


def sync_reading_data(
    api_key: str,
    force_full: bool = False,
    max_books: int | None = None,
    calendar_year: int | None = None,
    calendar_month: int | None = None,
    progress_cb: Callable[[float, str, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Incrementally sync notebooks, shelf categories, notes, and monthly reading stats into SQLite."""
    ports().system.init_db()
    started_at = _now_utc_iso()
    started_perf = time.perf_counter()
    mode_label = "full" if force_full else "incremental"

    try:
        _check_cancelled(cancel_event)
        _emit_progress(progress_cb, 8.0, "fetching_overview", "正在拉取书架、笔记本目录与本月阅读统计…")

        now = datetime.now()
        cal_year = max(2010, min(2100, int(calendar_year or now.year)))
        cal_month = max(1, min(12, int(calendar_month or now.month)))
        base_ts = int(datetime(cal_year, cal_month, 15, 12, 0, 0).timestamp())

        warnings: list[str] = []
        warn_lock = threading.Lock()

        def _safe_shelf() -> dict[str, Any]:
            try:
                return ports().weread.call_gateway(api_key, "/shelf/sync")
            except WeReadError as exc:
                logger.warning("sync /shelf/sync failed: %s", exc.message)
                with warn_lock:
                    warnings.append(f"书架分类同步失败：{exc.message}")
                return {}

        def _safe_readdata() -> dict[str, Any]:
            try:
                return ports().weread.call_gateway(
                    api_key,
                    "/readdata/detail",
                    {"mode": "monthly", "baseTime": base_ts},
                )
            except WeReadError as exc:
                logger.warning("sync /readdata/detail failed: %s", exc.message)
                with warn_lock:
                    warnings.append(f"阅读统计与日历同步失败：{exc.message}")
                return {}

        with ThreadPoolExecutor(max_workers=ports().weread.sync_overview_workers) as pool:
            nb_fut = pool.submit(ports().weread.fetch_notebooks, api_key)
            sh_fut = pool.submit(_safe_shelf)
            rd_fut = pool.submit(_safe_readdata)

            notebooks_res = nb_fut.result()
            shelf_res = sh_fut.result()
            readdata_res = rd_fut.result()

        _check_cancelled(cancel_event)

        upgrade_info: dict[str, Any] | None = (
            notebooks_res.get("upgradeInfo")
            if isinstance(notebooks_res.get("upgradeInfo"), dict)
            else None
        )
        if upgrade_info is None and isinstance(shelf_res.get("upgrade_info"), dict):
            upgrade_info = shelf_res["upgrade_info"]

        period_read_times: dict[str, int] = {}
        for entry in readdata_res.get("readLongest") or []:
            b_info = entry.get("book") or {}
            bid = str(b_info.get("bookId") or "").strip()
            if bid:
                period_read_times[bid] = max(0, int(float(entry.get("readTime") or 0)))

        books_list = notebooks_res.get("books") or []
        shelf_books = shelf_res.get("books") or []
        merge_info = ports().reading.upsert_books_from_sync(
            notebooks_books=books_list,
            shelf_books=shelf_books,
            period_read_times=period_read_times,
        )

        cal_days_written = 0
        if readdata_res:
            parsed_cal = ports().weread.parse_reading_calendar_data(readdata_res, cal_year, cal_month)
            cal_days_written = ports().reading.upsert_daily_reading_stats(
                cal_year, cal_month, parsed_cal.get("days") or {}
            )

        _emit_progress(progress_cb, 25.0, "planning_books", f"目录同步完成，准备检查待更新书目（共 {merge_info['notebookBooks']} 本）…")

        candidates = ports().reading.get_books_needing_note_sync(force_full=force_full, max_books=max_books)
        synced_books = 0
        notes_upserted = 0
        notes_soft_deleted = 0
        failed_books = 0

        def _fetch_one(book_row: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
            if cancel_event is not None and cancel_event.is_set():
                return book_row, None
            try:
                data = ports().weread.fetch_book_notes(api_key, book_row["book_id"])
                return book_row, data
            except WeReadError:
                return book_row, None

        if candidates:
            total_cand = len(candidates)
            _emit_progress(progress_cb, 32.0, "syncing_notes", f"正在同步 {total_cand} 本书的章节与笔记…")
            with ThreadPoolExecutor(max_workers=ports().weread.sync_book_notes_workers) as pool:
                fetched = list(pool.map(_fetch_one, candidates))
            for idx, (book_row, book_notes_data) in enumerate(fetched, start=1):
                _check_cancelled(cancel_event)
                if book_notes_data is None:
                    failed_books += 1
                    continue
                if upgrade_info is None and isinstance(book_notes_data.get("upgradeInfo"), dict):
                    upgrade_info = book_notes_data["upgradeInfo"]
                res = ports().reading.replace_book_chapters_and_notes(
                    book_id=book_row["book_id"],
                    book_notes_data=book_notes_data,
                    last_note_sort=book_row.get("last_note_sort"),
                    total_note_count=book_row.get("total_note_count"),
                )
                synced_books += 1
                notes_upserted += int(res.get("notesUpserted") or 0)
                notes_soft_deleted += int(res.get("notesSoftDeleted") or 0)
                pct = 32.0 + (idx / max(1, total_cand)) * 48.0
                _emit_progress(progress_cb, pct, "syncing_notes", f"已同步 {idx}/{total_cand} 本：《{book_row.get('title') or book_row['book_id']}》")

        _check_cancelled(cancel_event)

        if candidates:
            need_rt_ids = [
                c["book_id"] for c in candidates if c["book_id"] not in period_read_times
            ][:12]

            def _fetch_rt(bid: str) -> tuple[str, int]:
                if cancel_event is not None and cancel_event.is_set():
                    return bid, 0
                try:
                    p = ports().weread.call_gateway(api_key, "/book/getprogress", {"bookId": bid}, timeout=10)
                    sec = int(float((p.get("book") or {}).get("recordReadingTime") or 0))
                    return bid, sec
                except WeReadError:
                    return bid, 0

            if need_rt_ids:
                _emit_progress(progress_cb, 86.0, "enriching_readtime", "正在补全书籍阅读时长…")
                with ThreadPoolExecutor(max_workers=ports().weread.sync_readtime_workers) as pool:
                    for bid, sec in pool.map(_fetch_rt, need_rt_ids):
                        if sec > 0:
                            ports().reading.update_book_read_time(bid, sec, source="total")

        _check_cancelled(cancel_event)
        synced_at = _now_utc_iso()
        duration_ms = int(round((time.perf_counter() - started_perf) * 1000))
        skipped_unchanged = max(0, merge_info["notebookBooks"] - len(candidates)) if not force_full else 0
        summary = {
            "mode": mode_label,
            "notebookBooks": merge_info["notebookBooks"],
            "booksCheckedForNotes": len(candidates),
            "booksSynced": synced_books,
            "booksSkippedUnchanged": skipped_unchanged,
            "failedBooks": failed_books,
            "notesUpserted": notes_upserted,
            "notesSoftDeleted": notes_soft_deleted,
            "calendarDaysWritten": cal_days_written,
            "durationMs": duration_ms,
            "warnings": warnings,
        }
        run_status = "partial" if (failed_books > 0 or warnings) else "success"
        warn_summary = "; ".join(warnings)
        run_id = ports().system.record_sync_run(
            mode=mode_label,
            status=run_status,
            notebook_books=merge_info["notebookBooks"],
            books_checked=len(candidates),
            books_synced=synced_books,
            books_skipped=skipped_unchanged,
            failed_books=failed_books,
            notes_upserted=notes_upserted,
            notes_soft_deleted=notes_soft_deleted,
            calendar_days_written=cal_days_written,
            duration_ms=duration_ms,
            error_message=warn_summary,
            started_at=started_at,
            finished_at=synced_at,
        )
        ports().system.set_meta("reading_last_synced_at", synced_at)
        ports().system.set_meta("reading_last_sync_summary", json.dumps(summary, ensure_ascii=False))

        status = ports().reading.get_reading_sync_status()
        _emit_progress(progress_cb, 100.0, "completed", "同步完成")
        logger.info(
            "sync_reading_data mode=%s books_synced=%s notes_upserted=%s duration_ms=%s",
            mode_label,
            synced_books,
            notes_upserted,
            duration_ms,
        )
        out: dict[str, Any] = {
            "runId": run_id,
            "sync": summary,
            "status": status,
        }
        if upgrade_info is not None:
            out["upgradeInfo"] = upgrade_info
        return out
    except Exception as exc:
        duration_ms = int(round((time.perf_counter() - started_perf) * 1000))
        err_msg = getattr(exc, "message", None) or str(exc)
        status_flag = "cancelled" if isinstance(exc, SyncCancelledError) else "error"
        ports().system.record_sync_run(
            mode=mode_label,
            status=status_flag,
            duration_ms=duration_ms,
            error_message=err_msg,
            started_at=started_at,
            finished_at=_now_utc_iso(),
        )
        logger.warning("sync_reading_data failed (%s): %s", status_flag, err_msg)
        raise


def sync_single_book(api_key: str, book_id: str) -> dict[str, Any]:
    """Fetch a single book's chapters and notes from WeRead Gateway, store in SQLite, and return local view."""
    ports().system.init_db()
    cleaned_id = str(book_id or "").strip()
    if not cleaned_id:
        raise ValidationError("缺少 bookId 参数。")

    remote = ports().weread.fetch_book_notes(api_key, cleaned_id)
    ports().reading.replace_book_chapters_and_notes(cleaned_id, remote)
    local_res = ports().reading.query_book_notes(cleaned_id)
    if "upgradeInfo" in remote:
        local_res["upgradeInfo"] = remote["upgradeInfo"]
    return local_res


def get_or_sync_calendar(
    api_key: str,
    year: int,
    month: int,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Return monthly reading calendar from local SQLite when synced, or fetch & persist from gateway."""
    ports().system.init_db()
    safe_year = max(2010, min(2100, int(year)))
    safe_month = max(1, min(12, int(month)))
    if not force_refresh and ports().reading.is_calendar_month_synced(safe_year, safe_month):
        return ports().reading.query_reading_calendar(safe_year, safe_month)

    remote = ports().weread.fetch_reading_calendar(api_key, safe_year, safe_month)
    ports().reading.upsert_daily_reading_stats(safe_year, safe_month, remote.get("days") or {})
    return remote
