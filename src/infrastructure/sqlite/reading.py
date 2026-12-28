"""Mirrored reading tables (`books`, `chapters`, `notes`, `daily_reading_stats`), FTS5 search, and change propagation."""

from __future__ import annotations

from datetime import datetime
import json
import sqlite3
from typing import Any

from .core import (
    _connect,
    _extract_primary_category,
    _format_duration_cn,
    _format_ts_date,
    _normalize_ts_int,
    _safe_json_loads,
    _table_exists,
    _utc_now_iso,
    get_meta,
    has_fts5_support,
    init_db,
)


def _get_meta_in_conn(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (str(key),)).fetchone()
    return str(row["value"]) if row is not None else default


def rebuild_notes_fts(conn: sqlite3.Connection, book_id: str | None = None) -> None:
    """Refresh `notes_fts` incrementally for one book or across all books."""
    if not (has_fts5_support(conn) and _table_exists(conn, "notes_fts")):
        return
    if book_id:
        bid = str(book_id).strip()
        conn.execute("DELETE FROM notes_fts WHERE book_id = ?", (bid,))
        conn.execute(
            """
            INSERT INTO notes_fts (note_key, book_id, content)
            SELECT
                n.note_key,
                n.book_id,
                trim(
                    COALESCE(n.quote_text, '') || ' ' ||
                    COALESCE(n.thought_text, '') || ' ' ||
                    COALESCE(n.chapter_title, '') || ' ' ||
                    COALESCE(b.title, '') || ' ' ||
                    COALESCE(b.primary_category, '') || ' ' ||
                    COALESCE(b.category_raw, '')
                )
            FROM notes n
            JOIN books b ON n.book_id = b.book_id
            WHERE n.book_id = ? AND n.is_deleted = 0 AND b.in_notebooks = 1
            """,
            (bid,),
        )
    else:
        conn.execute("DELETE FROM notes_fts")
        conn.execute(
            """
            INSERT INTO notes_fts (note_key, book_id, content)
            SELECT
                n.note_key,
                n.book_id,
                trim(
                    COALESCE(n.quote_text, '') || ' ' ||
                    COALESCE(n.thought_text, '') || ' ' ||
                    COALESCE(n.chapter_title, '') || ' ' ||
                    COALESCE(b.title, '') || ' ' ||
                    COALESCE(b.primary_category, '') || ' ' ||
                    COALESCE(b.category_raw, '')
                )
            FROM notes n
            JOIN books b ON n.book_id = b.book_id
            WHERE n.is_deleted = 0 AND b.in_notebooks = 1
            """
        )


def propagate_reading_changes_to_questions(
    conn: sqlite3.Connection,
    book_id: str | None = None,
) -> int:
    """Propagate upstream `books`/`chapters`/`notes` updates and soft-deletes down to `questions`."""
    now = _utc_now_iso()
    updated = 0
    bid_filter = "AND q.book_id = ?" if book_id else ""
    params_base: list[Any] = [now]
    if book_id:
        params_base.append(str(book_id).strip())

    # 1. Propagate book title & author updates from `books`
    res_b = conn.execute(
        f"""
        UPDATE questions AS q
        SET book_title = COALESCE(
                (SELECT b.title FROM books b WHERE b.book_id = q.book_id AND b.title != ''),
                q.book_title
            ),
            book_author = COALESCE(
                (SELECT b.author FROM books b WHERE b.book_id = q.book_id AND b.author != ''),
                q.book_author
            ),
            updated_at = ?
        WHERE EXISTS (
            SELECT 1 FROM books b
            WHERE b.book_id = q.book_id
              AND (
                  (b.title != '' AND b.title != q.book_title)
                  OR (b.author != '' AND b.author != q.book_author)
              )
        )
        {bid_filter}
        """,
        params_base,
    )
    updated += int(res_b.rowcount or 0)

    # 2. Propagate chapter title, thought updates, and soft-delete status from `notes`
    res_n = conn.execute(
        f"""
        UPDATE questions AS q
        SET chapter_title = COALESCE(
                (SELECT n.chapter_title FROM notes n WHERE n.note_key = q.source_note_key AND n.chapter_title != ''),
                q.chapter_title
            ),
            source_thought = COALESCE(
                (SELECT n.thought_text FROM notes n WHERE n.note_key = q.source_note_key),
                q.source_thought
            ),
            source_note_deleted = COALESCE(
                (SELECT n.is_deleted FROM notes n WHERE n.note_key = q.source_note_key),
                q.source_note_deleted
            ),
            updated_at = ?
        WHERE q.source_note_key != ''
          AND EXISTS (
              SELECT 1 FROM notes n
              WHERE n.note_key = q.source_note_key
                AND (
                    (n.chapter_title != '' AND n.chapter_title != q.chapter_title)
                    OR n.thought_text != q.source_thought
                    OR n.is_deleted != q.source_note_deleted
                )
          )
        {bid_filter}
        """,
        params_base,
    )
    updated += int(res_n.rowcount or 0)
    return updated


def has_synced_reading_data() -> bool:
    init_db()
    with _connect() as conn:
        row = conn.execute("SELECT 1 FROM books WHERE in_notebooks = 1 LIMIT 1").fetchone()
        return row is not None


def is_book_notes_synced(book_id: str) -> bool:
    bid = str(book_id or "").strip()
    if not bid:
        return False
    init_db()
    with _connect() as conn:
        row = conn.execute(
            "SELECT notes_synced_sort FROM books WHERE book_id = ?",
            (bid,),
        ).fetchone()
        return row is not None and int(row["notes_synced_sort"]) >= 0


def is_calendar_month_synced(year: int, month: int) -> bool:
    ym = f"{int(year):04d}-{int(month):02d}"
    raw = get_meta("reading_calendar_synced_months", "[]")
    months = _safe_json_loads(raw, [])
    return isinstance(months, list) and ym in months


def get_reading_sync_status() -> dict[str, Any]:
    init_db()
    with _connect() as conn:
        b_row = conn.execute(
            """
            SELECT
                COUNT(*) AS book_count,
                SUM(CASE WHEN notes_synced_sort >= 0 THEN 1 ELSE 0 END) AS synced_book_count
            FROM books
            WHERE in_notebooks = 1
            """
        ).fetchone()
        n_row = conn.execute(
            "SELECT COUNT(*) AS note_count FROM notes WHERE is_deleted = 0"
        ).fetchone()
        d_row = conn.execute("SELECT COUNT(*) AS day_count FROM daily_reading_stats").fetchone()
        meta_rows = conn.execute(
            """
            SELECT key, value FROM app_meta
            WHERE key IN ('reading_last_synced_at', 'reading_last_sync_summary')
            """
        ).fetchall()
        meta_map = {str(r["key"]): str(r["value"]) for r in meta_rows}

    book_count = int((b_row["book_count"] if b_row else 0) or 0)
    synced_book_count = int((b_row["synced_book_count"] if b_row else 0) or 0)
    note_count = int((n_row["note_count"] if n_row else 0) or 0)
    daily_days = int((d_row["day_count"] if d_row else 0) or 0)
    last_synced_at = meta_map.get("reading_last_synced_at", "")
    last_summary = _safe_json_loads(meta_map.get("reading_last_sync_summary", "{}"), {})

    return {
        "hasData": book_count > 0 or note_count > 0 or daily_days > 0,
        "lastSyncedAt": last_synced_at,
        "bookCount": book_count,
        "syncedBookCount": synced_book_count,
        "noteCount": note_count,
        "dailyStatDays": daily_days,
        "lastSummary": last_summary if isinstance(last_summary, dict) else {},
    }


def upsert_books_from_sync(
    notebooks_books: list[dict[str, Any]],
    shelf_books: list[dict[str, Any]] | None = None,
    period_read_times: dict[str, int] | None = None,
) -> dict[str, int]:
    """Merge notebooks, shelf metadata, and period reading durations into `books` and propagate downstream."""
    init_db()
    now = _utc_now_iso()
    shelf_map: dict[str, dict[str, Any]] = {}
    for sb in shelf_books or []:
        bid = str(sb.get("bookId") or "").strip()
        if bid:
            shelf_map[bid] = sb

    nb_map: dict[str, dict[str, Any]] = {}
    for nb in notebooks_books or []:
        bid = str(nb.get("bookId") or "").strip()
        if bid:
            nb_map[bid] = nb

    read_times = period_read_times or {}
    all_bids = set(nb_map.keys()) | set(shelf_map.keys())
    inserted_or_updated = 0

    with _connect() as conn:
        existing_rows = conn.execute(
            "SELECT book_id, title, primary_category, category_raw, read_time_seconds, read_time_source FROM books"
        ).fetchall()
        existing_map = {str(r["book_id"]): dict(r) for r in existing_rows}

        for bid in all_bids:
            nb = nb_map.get(bid)
            sb = shelf_map.get(bid)
            prev = existing_map.get(bid) or {}

            title = str((nb or {}).get("title") or (sb or {}).get("title") or "未命名书籍")
            author = str((nb or {}).get("author") or (sb or {}).get("author") or "未知作者")
            cover = str((nb or {}).get("cover") or (sb or {}).get("cover") or "")
            raw_cat = str((sb or {}).get("category") or prev.get("category_raw") or "").strip()
            primary_cat = (
                _extract_primary_category(raw_cat)
                if raw_cat
                else (prev.get("primary_category") or "未分类")
            )
            reader_link = str((nb or {}).get("readerLink") or (sb or {}).get("readerLink") or "")
            deep_link = str((nb or {}).get("deepLink") or (sb or {}).get("deepLink") or "")
            finish_reading = int(bool((sb or {}).get("finishReading")))
            reading_progress = float((nb or {}).get("readingProgress") or 0)
            marked_status = int((nb or {}).get("markedStatus") or 0)
            read_update_ts = _normalize_ts_int((sb or {}).get("readUpdateTime"))
            read_update_date = _format_ts_date(read_update_ts)

            new_rt = int(read_times.get(bid) or 0)
            if new_rt > 0:
                rt_sec = new_rt
                rt_src = "period"
            else:
                rt_sec = int(prev.get("read_time_seconds") or 0)
                rt_src = str(prev.get("read_time_source") or "none")

            hl_cnt = int((nb or {}).get("highlightCount") or 0)
            rv_cnt = int((nb or {}).get("reviewCount") or 0)
            bm_cnt = int((nb or {}).get("bookmarkCount") or 0)
            tot_cnt = int((nb or {}).get("totalNoteCount") or (hl_cnt + rv_cnt + bm_cnt))
            sort_int = _normalize_ts_int((nb or {}).get("sort"))
            updated_date = str((nb or {}).get("updatedDate") or _format_ts_date(sort_int))
            in_nb = 1 if nb is not None else 0
            in_sh = 1 if sb is not None else 0

            conn.execute(
                """
                INSERT INTO books (
                    book_id, title, author, cover, category_raw, primary_category,
                    reader_link, deep_link, finish_reading, reading_progress, marked_status,
                    read_update_time, read_update_date, read_time_seconds, read_time_source,
                    highlight_count, review_count, bookmark_count, total_note_count,
                    last_note_sort, updated_date, in_notebooks, in_shelf, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(book_id) DO UPDATE SET
                    title = CASE WHEN excluded.title != '' THEN excluded.title ELSE books.title END,
                    author = CASE WHEN excluded.author != '' THEN excluded.author ELSE books.author END,
                    cover = CASE WHEN excluded.cover != '' THEN excluded.cover ELSE books.cover END,
                    category_raw = CASE WHEN excluded.category_raw != '' THEN excluded.category_raw ELSE books.category_raw END,
                    primary_category = CASE WHEN excluded.category_raw != '' THEN excluded.primary_category ELSE books.primary_category END,
                    reader_link = CASE WHEN excluded.reader_link != '' THEN excluded.reader_link ELSE books.reader_link END,
                    deep_link = CASE WHEN excluded.deep_link != '' THEN excluded.deep_link ELSE books.deep_link END,
                    finish_reading = CASE WHEN excluded.in_shelf = 1 THEN excluded.finish_reading ELSE books.finish_reading END,
                    reading_progress = CASE WHEN excluded.in_notebooks = 1 THEN excluded.reading_progress ELSE books.reading_progress END,
                    marked_status = CASE WHEN excluded.in_notebooks = 1 THEN excluded.marked_status ELSE books.marked_status END,
                    read_update_time = CASE WHEN excluded.read_update_time > 0 THEN excluded.read_update_time ELSE books.read_update_time END,
                    read_update_date = CASE WHEN excluded.read_update_date != '' THEN excluded.read_update_date ELSE books.read_update_date END,
                    read_time_seconds = excluded.read_time_seconds,
                    read_time_source = excluded.read_time_source,
                    highlight_count = CASE WHEN excluded.in_notebooks = 1 THEN excluded.highlight_count ELSE books.highlight_count END,
                    review_count = CASE WHEN excluded.in_notebooks = 1 THEN excluded.review_count ELSE books.review_count END,
                    bookmark_count = CASE WHEN excluded.in_notebooks = 1 THEN excluded.bookmark_count ELSE books.bookmark_count END,
                    total_note_count = CASE WHEN excluded.in_notebooks = 1 THEN excluded.total_note_count ELSE books.total_note_count END,
                    last_note_sort = CASE WHEN excluded.in_notebooks = 1 THEN excluded.last_note_sort ELSE books.last_note_sort END,
                    updated_date = CASE WHEN excluded.updated_date != '' THEN excluded.updated_date ELSE books.updated_date END,
                    in_notebooks = excluded.in_notebooks,
                    in_shelf = CASE WHEN excluded.in_shelf = 1 THEN 1 ELSE books.in_shelf END,
                    updated_at = excluded.updated_at
                """,
                (
                    bid,
                    title,
                    author,
                    cover,
                    raw_cat,
                    primary_cat,
                    reader_link,
                    deep_link,
                    finish_reading,
                    reading_progress,
                    marked_status,
                    read_update_ts,
                    read_update_date,
                    rt_sec,
                    rt_src,
                    hl_cnt,
                    rv_cnt,
                    bm_cnt,
                    tot_cnt,
                    sort_int,
                    updated_date,
                    in_nb,
                    in_sh,
                    now,
                ),
            )
            inserted_or_updated += 1

        if nb_map:
            placeholders = ",".join("?" for _ in nb_map)
            conn.execute(
                f"UPDATE books SET in_notebooks = 0, updated_at = ? WHERE in_notebooks = 1 AND book_id NOT IN ({placeholders})",
                [now, *nb_map.keys()],
            )

        # Propagate any changed book titles/authors down to questions & refresh FTS
        propagate_reading_changes_to_questions(conn)
        rebuild_notes_fts(conn)

    return {"booksMerged": inserted_or_updated, "notebookBooks": len(nb_map)}


def update_book_read_time(book_id: str, seconds: int, source: str = "total") -> None:
    bid = str(book_id or "").strip()
    sec = max(0, int(seconds or 0))
    if not bid or sec <= 0:
        return
    init_db()
    with _connect() as conn:
        conn.execute(
            """
            UPDATE books
            SET read_time_seconds = ?, read_time_source = ?, updated_at = ?
            WHERE book_id = ?
            """,
            (sec, str(source or "total"), _utc_now_iso(), bid),
        )


def get_books_needing_note_sync(
    force_full: bool = False,
    max_books: int | None = None,
) -> list[dict[str, Any]]:
    init_db()
    with _connect() as conn:
        if force_full:
            sql = """
                SELECT book_id, title, last_note_sort, total_note_count
                FROM books
                WHERE in_notebooks = 1
                ORDER BY last_note_sort DESC, updated_at DESC
            """
        else:
            sql = """
                SELECT book_id, title, last_note_sort, total_note_count
                FROM books
                WHERE in_notebooks = 1
                  AND (
                      notes_synced_sort < 0
                      OR notes_synced_sort != last_note_sort
                      OR notes_synced_count != total_note_count
                  )
                ORDER BY last_note_sort DESC, updated_at DESC
            """
        if max_books is not None and int(max_books) > 0:
            sql += f" LIMIT {int(max_books)}"
        rows = conn.execute(sql).fetchall()
    return [dict(r) for r in rows]


def replace_book_chapters_and_notes(
    book_id: str,
    book_notes_data: dict[str, Any],
    last_note_sort: int | None = None,
    total_note_count: int | None = None,
) -> dict[str, int]:
    """Persist chapters & notes respecting FK order, soft-delete missing notes, update FTS & propagate to questions."""
    init_db()
    bid = str(book_id or "").strip()
    if not bid:
        raise ValueError("缺少 book_id 参数。")

    now = _utc_now_iso()
    b_meta = book_notes_data.get("book") or {}
    chapters = book_notes_data.get("chapters") or []

    with _connect() as conn:
        existing_book = conn.execute("SELECT * FROM books WHERE book_id = ?", (bid,)).fetchone()
        if existing_book is None:
            conn.execute(
                """
                INSERT INTO books (
                    book_id, title, author, cover, reader_link, deep_link,
                    last_note_sort, total_note_count, in_notebooks, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    bid,
                    str(b_meta.get("title") or "未知书籍"),
                    str(b_meta.get("author") or "未知作者"),
                    str(b_meta.get("cover") or ""),
                    str(b_meta.get("readerLink") or ""),
                    str(b_meta.get("deepLink") or ""),
                    _normalize_ts_int(last_note_sort),
                    int(total_note_count or 0),
                    now,
                ),
            )
            existing_book = conn.execute("SELECT * FROM books WHERE book_id = ?", (bid,)).fetchone()

        sync_sort = (
            _normalize_ts_int(last_note_sort)
            if last_note_sort is not None
            else int(existing_book["last_note_sort"] or 0)
        )
        sync_count = (
            int(total_note_count)
            if total_note_count is not None
            else int(existing_book["total_note_count"] or 0)
        )

        conn.execute(
            """
            UPDATE books
            SET title = CASE WHEN ? != '' THEN ? ELSE title END,
                author = CASE WHEN ? != '' THEN ? ELSE author END,
                cover = CASE WHEN ? != '' THEN ? ELSE cover END,
                reader_link = CASE WHEN ? != '' THEN ? ELSE reader_link END,
                deep_link = CASE WHEN ? != '' THEN ? ELSE deep_link END,
                notes_synced_sort = ?,
                notes_synced_count = ?,
                notes_synced_at = ?,
                updated_at = ?
            WHERE book_id = ?
            """,
            (
                str(b_meta.get("title") or ""),
                str(b_meta.get("title") or ""),
                str(b_meta.get("author") or ""),
                str(b_meta.get("author") or ""),
                str(b_meta.get("cover") or ""),
                str(b_meta.get("cover") or ""),
                str(b_meta.get("readerLink") or ""),
                str(b_meta.get("readerLink") or ""),
                str(b_meta.get("deepLink") or ""),
                str(b_meta.get("deepLink") or ""),
                sync_sort,
                sync_count,
                now,
                now,
                bid,
            ),
        )

        # 1. Upsert all current chapters BEFORE upserting notes (satisfies notes -> chapters FK)
        current_chapter_keys: list[str] = []
        active_keys: list[str] = []
        upserted_notes = 0

        for ch in chapters:
            ch_key = str(ch.get("chapterKey") or "__book_reviews__")
            current_chapter_keys.append(ch_key)
            ch_uid = ch.get("chapterUid")
            ch_idx = int(ch.get("chapterIdx") if ch.get("chapterIdx") is not None else 999999)
            ch_title = str(ch.get("title") or "整书评 / 未归类")

            conn.execute(
                """
                INSERT INTO chapters (book_id, chapter_key, chapter_uid, chapter_idx, title, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(book_id, chapter_key) DO UPDATE SET
                    chapter_uid = excluded.chapter_uid,
                    chapter_idx = excluded.chapter_idx,
                    title = excluded.title,
                    updated_at = excluded.updated_at
                """,
                (bid, ch_key, ch_uid, ch_idx, ch_title, now),
            )

            # 2. Upsert active notes under this chapter
            for note in ch.get("notes") or []:
                raw_nid = str(note.get("id") or "").strip()
                if not raw_nid:
                    continue
                note_key = f"{bid}::{raw_nid}"
                active_keys.append(note_key)
                note_date = str(note.get("date") or "").strip()
                thoughts = note.get("thoughts") or []
                candidate_dates = [note_date] if note_date else []
                for t in thoughts:
                    td = str((t or {}).get("date") or "").strip()
                    if td:
                        candidate_dates.append(td)
                latest_act = max(candidate_dates) if candidate_dates else ""

                conn.execute(
                    """
                    INSERT INTO notes (
                        note_key, book_id, note_id, kind, chapter_key, chapter_uid, chapter_title,
                        quote_text, thought_text, thoughts_json, range_str, create_time,
                        note_date, latest_activity_date, star, is_deleted, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                    ON CONFLICT(note_key) DO UPDATE SET
                        kind = excluded.kind,
                        chapter_key = excluded.chapter_key,
                        chapter_uid = excluded.chapter_uid,
                        chapter_title = excluded.chapter_title,
                        quote_text = excluded.quote_text,
                        thought_text = excluded.thought_text,
                        thoughts_json = excluded.thoughts_json,
                        range_str = excluded.range_str,
                        create_time = excluded.create_time,
                        note_date = excluded.note_date,
                        latest_activity_date = excluded.latest_activity_date,
                        star = excluded.star,
                        is_deleted = 0,
                        updated_at = excluded.updated_at
                    """,
                    (
                        note_key,
                        bid,
                        raw_nid,
                        str(note.get("kind") or "highlight"),
                        ch_key,
                        note.get("chapterUid"),
                        str(note.get("chapterTitle") or ch_title),
                        str(note.get("text") or ""),
                        str(note.get("thought") or ""),
                        json.dumps(thoughts, ensure_ascii=False),
                        str(note.get("range") or ""),
                        _normalize_ts_int(note.get("createTime")),
                        note_date,
                        latest_act,
                        note.get("star"),
                        now,
                    ),
                )
                upserted_notes += 1

        # 3. Soft-delete notes no longer returned remotely (keeps FK to their chapter intact)
        if active_keys:
            placeholders = ",".join("?" for _ in active_keys)
            res = conn.execute(
                f"UPDATE notes SET is_deleted = 1, updated_at = ? WHERE book_id = ? AND is_deleted = 0 AND note_key NOT IN ({placeholders})",
                [now, bid, *active_keys],
            )
            soft_deleted = int(res.rowcount or 0)
        else:
            res = conn.execute(
                "UPDATE notes SET is_deleted = 1, updated_at = ? WHERE book_id = ? AND is_deleted = 0",
                (now, bid),
            )
            soft_deleted = int(res.rowcount or 0)

        # 4. Clean up obsolete chapters that have NO notes referencing them
        if current_chapter_keys:
            ch_ph = ",".join("?" for _ in current_chapter_keys)
            conn.execute(
                f"""
                DELETE FROM chapters
                WHERE book_id = ?
                  AND chapter_key NOT IN ({ch_ph})
                  AND NOT EXISTS (
                      SELECT 1 FROM notes n
                      WHERE n.book_id = chapters.book_id AND n.chapter_key = chapters.chapter_key
                  )
                """,
                [bid, *current_chapter_keys],
            )
        else:
            conn.execute(
                """
                DELETE FROM chapters
                WHERE book_id = ?
                  AND NOT EXISTS (
                      SELECT 1 FROM notes n
                      WHERE n.book_id = chapters.book_id AND n.chapter_key = chapters.chapter_key
                  )
                """,
                (bid,),
            )

        # 5. Update FTS index & propagate changes down to `questions`
        rebuild_notes_fts(conn, book_id=bid)
        propagate_reading_changes_to_questions(conn, book_id=bid)

    return {"notesUpserted": upserted_notes, "notesSoftDeleted": soft_deleted}


def upsert_daily_reading_stats(
    year: int,
    month: int,
    days_map: dict[str, dict[str, Any]],
) -> int:
    init_db()
    safe_year = int(year)
    safe_month = int(month)
    ym = f"{safe_year:04d}-{safe_month:02d}"
    now = _utc_now_iso()
    written = 0

    with _connect() as conn:
        for date_str, info in (days_map or {}).items():
            d_str = str(date_str or "").strip()
            if not d_str.startswith(f"{ym}-"):
                continue
            sec = max(0, int((info or {}).get("seconds") or 0))
            lvl = int((info or {}).get("level") or 0)
            conn.execute(
                """
                INSERT INTO daily_reading_stats (stat_date, year, month, read_seconds, level, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(stat_date) DO UPDATE SET
                    read_seconds = excluded.read_seconds,
                    level = excluded.level,
                    updated_at = excluded.updated_at
                """,
                (d_str, safe_year, safe_month, sec, lvl, now),
            )
            written += 1

        meta_row = conn.execute(
            "SELECT value FROM app_meta WHERE key = 'reading_calendar_synced_months'"
        ).fetchone()
        months = _safe_json_loads(meta_row["value"] if meta_row else "[]", [])
        if not isinstance(months, list):
            months = []
        if ym not in months:
            months.append(ym)
            conn.execute(
                "INSERT OR REPLACE INTO app_meta (key, value) VALUES ('reading_calendar_synced_months', ?)",
                (json.dumps(months, ensure_ascii=False),),
            )

    return written


def clear_reading_cache() -> dict[str, Any]:
    """Clear mirrored WeRead reading tables & FTS index while keeping question bank and quiz schemes intact."""
    init_db()
    with _connect() as conn:
        if has_fts5_support(conn) and _table_exists(conn, "notes_fts"):
            conn.execute("DELETE FROM notes_fts")
        conn.execute("DELETE FROM notes")
        conn.execute("DELETE FROM chapters")
        conn.execute("DELETE FROM books")
        conn.execute("DELETE FROM daily_reading_stats")
        conn.execute(
            """
            DELETE FROM app_meta
            WHERE key IN (
                'reading_last_synced_at',
                'reading_last_sync_summary',
                'reading_calendar_synced_months'
            )
            """
        )
    return get_reading_sync_status()


def _row_to_note_dict(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    return {
        "id": str(d["note_id"]),
        "kind": str(d["kind"] or "highlight"),
        "chapterUid": d["chapter_uid"],
        "chapterTitle": str(d["chapter_title"] or ""),
        "text": str(d["quote_text"] or ""),
        "thought": str(d["thought_text"] or ""),
        "thoughts": _safe_json_loads(d["thoughts_json"], []),
        "range": str(d["range_str"] or ""),
        "createTime": int(d["create_time"] or 0),
        "date": str(d["note_date"] or ""),
        "star": d["star"],
    }


def query_notebooks() -> dict[str, Any]:
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM books
            WHERE in_notebooks = 1
            ORDER BY last_note_sort DESC, updated_at DESC
            """
        ).fetchall()
        last_synced = _get_meta_in_conn(conn, "reading_last_synced_at", "")

    books = []
    total_notes = 0
    for r in rows:
        d = dict(r)
        tot = int(d["total_note_count"] or 0)
        total_notes += tot
        books.append(
            {
                "bookId": str(d["book_id"]),
                "title": str(d["title"] or "未命名书籍"),
                "author": str(d["author"] or "未知作者"),
                "cover": str(d["cover"] or ""),
                "readerLink": str(d["reader_link"] or ""),
                "deepLink": str(d["deep_link"] or ""),
                "highlightCount": int(d["highlight_count"] or 0),
                "reviewCount": int(d["review_count"] or 0),
                "bookmarkCount": int(d["bookmark_count"] or 0),
                "totalNoteCount": tot,
                "readingProgress": d["reading_progress"] or 0,
                "markedStatus": int(d["marked_status"] or 0),
                "sort": int(d["last_note_sort"] or 0),
                "updatedDate": str(d["updated_date"] or ""),
                "category": str(d["primary_category"] or "未分类"),
            }
        )

    return {
        "totalBookCount": len(books),
        "totalNoteCount": total_notes,
        "books": books,
        "fromLocalDb": True,
        "lastSyncedAt": last_synced,
    }


def query_book_notes(book_id: str) -> dict[str, Any]:
    init_db()
    bid = str(book_id or "").strip()
    if not bid:
        raise ValueError("缺少 bookId 参数。")

    with _connect() as conn:
        b_row = conn.execute("SELECT * FROM books WHERE book_id = ?", (bid,)).fetchone()
        ch_rows = conn.execute(
            """
            SELECT * FROM chapters
            WHERE book_id = ?
            ORDER BY chapter_idx ASC, title ASC
            """,
            (bid,),
        ).fetchall()
        n_rows = conn.execute(
            """
            SELECT * FROM notes
            WHERE book_id = ? AND is_deleted = 0
            ORDER BY create_time ASC, rowid ASC
            """,
            (bid,),
        ).fetchall()

    b_dict = dict(b_row) if b_row is not None else {}
    grouped: dict[str, dict[str, Any]] = {}
    for ch in ch_rows:
        ck = str(ch["chapter_key"])
        grouped[ck] = {
            "chapterKey": ck,
            "chapterUid": ch["chapter_uid"],
            "chapterIdx": int(ch["chapter_idx"] if ch["chapter_idx"] is not None else 999999),
            "title": str(ch["title"] or "整书评 / 未归类"),
            "notes": [],
        }

    hl_count = 0
    th_count = 0
    total_notes = 0
    for nr in n_rows:
        note = _row_to_note_dict(nr)
        total_notes += 1
        if note["kind"] == "highlight":
            hl_count += 1
            th_count += len(note["thoughts"] or [])
        else:
            th_count += 1

        ck = str(nr["chapter_key"] or "__book_reviews__")
        if ck not in grouped:
            grouped[ck] = {
                "chapterKey": ck,
                "chapterUid": nr["chapter_uid"],
                "chapterIdx": 999998 if ck != "__book_reviews__" else 10**9,
                "title": str(nr["chapter_title"] or "整书评 / 未归类"),
                "notes": [],
            }
        grouped[ck]["notes"].append(note)

    chapters_list = [
        ch
        for ch in sorted(grouped.values(), key=lambda c: (c["chapterIdx"], c["title"]))
        if ch["notes"]
    ]

    return {
        "book": {
            "bookId": bid,
            "title": str(b_dict.get("title") or "未知书籍"),
            "author": str(b_dict.get("author") or ""),
            "cover": str(b_dict.get("cover") or ""),
            "readerLink": str(b_dict.get("reader_link") or ""),
            "deepLink": str(b_dict.get("deep_link") or ""),
        },
        "chapters": chapters_list,
        "stats": {
            "highlightCount": hl_count,
            "thoughtCount": th_count,
            "totalExportedCount": total_notes,
        },
        "fromLocalDb": True,
        "lastSyncedAt": str(b_dict.get("notes_synced_at") or ""),
    }


def query_notes_by_date(
    start_date: str,
    end_date: str,
    all_notes: bool = False,
) -> dict[str, Any]:
    init_db()
    if all_notes:
        today_str = datetime.now().strftime("%Y-%m-%d")
        start_str = "1970-01-01"
        end_str = end_date.strip() if (end_date or "").strip() else today_str
    else:
        raw_start = (start_date or "").strip()
        raw_end = (end_date or "").strip()
        if not raw_start or not raw_end:
            raise ValueError("日期格式应为 YYYY-MM-DD")
        try:
            dt_s = datetime.strptime(raw_start, "%Y-%m-%d")
            dt_e = datetime.strptime(raw_end, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError("日期格式应为 YYYY-MM-DD") from exc
        if dt_s > dt_e:
            dt_s, dt_e = dt_e, dt_s
        start_str = dt_s.strftime("%Y-%m-%d")
        end_str = dt_e.strftime("%Y-%m-%d")

    with _connect() as conn:
        book_rows = conn.execute("SELECT * FROM books").fetchall()
        note_rows = conn.execute(
            """
            SELECT n.*, b.title AS b_title, b.author AS b_author, b.cover AS b_cover,
                   b.reader_link AS b_reader_link, b.deep_link AS b_deep_link,
                   b.updated_date AS b_updated_date
            FROM notes n
            JOIN books b ON n.book_id = b.book_id
            WHERE n.is_deleted = 0
            ORDER BY n.create_time DESC, n.rowid DESC
            """
        ).fetchall()
        last_synced = _get_meta_in_conn(conn, "reading_last_synced_at", "")

    books_by_id = {str(r["book_id"]): dict(r) for r in book_rows}
    recent_dates_set = {
        str(b["updated_date"]).strip()
        for b in books_by_id.values()
        if int(b.get("in_notebooks") or 0) == 1 and str(b.get("updated_date") or "").strip()
    }
    recent_active_dates = sorted(recent_dates_set, reverse=True)[:12]

    days_map: dict[str, list[dict[str, Any]]] = {}
    books_summary_map: dict[str, dict[str, Any]] = {}
    total_matched = 0

    def _ensure_book_summary(bid: str) -> dict[str, Any]:
        if bid not in books_summary_map:
            b = books_by_id.get(bid) or {}
            rt_sec = int(b.get("read_time_seconds") or 0)
            books_summary_map[bid] = {
                "bookId": bid,
                "title": str(b.get("title") or "未知书籍"),
                "author": str(b.get("author") or ""),
                "cover": str(b.get("cover") or ""),
                "readerLink": str(b.get("reader_link") or ""),
                "deepLink": str(b.get("deep_link") or ""),
                "noteCountInRange": 0,
                "totalNoteCount": int(b.get("total_note_count") or 0),
                "readTimeSeconds": rt_sec,
                "readTimeFormatted": _format_duration_cn(rt_sec),
                "readTimeSource": str(b.get("read_time_source") or "none"),
                "lastActiveDate": "",
                "noteIds": [],
            }
        return books_summary_map[bid]

    for nr in note_rows:
        note = _row_to_note_dict(nr)
        bid = str(nr["book_id"])
        note_date = note["date"]
        matched_date = ""
        if all_notes:
            matched_date = note_date or str(nr["b_updated_date"] or "未知日期")
        elif note_date and start_str <= note_date <= end_str:
            matched_date = note_date
        else:
            thought_dates = [
                str((t or {}).get("date") or "").strip()
                for t in (note["thoughts"] or [])
                if str((t or {}).get("date") or "").strip()
                and start_str <= str((t or {}).get("date") or "").strip() <= end_str
            ]
            if thought_dates:
                matched_date = max(thought_dates)

        if not matched_date:
            continue

        enriched = dict(note)
        enriched_id = f"{bid}:{note['id']}"
        enriched["id"] = enriched_id
        enriched["bookId"] = bid
        enriched["bookTitle"] = str(nr["b_title"] or "未知书籍")
        enriched["bookAuthor"] = str(nr["b_author"] or "")
        enriched["bookReaderLink"] = str(nr["b_reader_link"] or "")
        enriched["bookDeepLink"] = str(nr["b_deep_link"] or "")
        enriched["matchedDate"] = matched_date
        enriched["date"] = matched_date

        days_map.setdefault(matched_date, []).append(enriched)
        total_matched += 1

        bs = _ensure_book_summary(bid)
        bs["noteCountInRange"] += 1
        bs["noteIds"].append(enriched_id)
        if matched_date != "未知日期" and (
            not bs["lastActiveDate"] or matched_date > bs["lastActiveDate"]
        ):
            bs["lastActiveDate"] = matched_date

    for bid, b in books_by_id.items():
        read_date = str(b.get("read_update_date") or "").strip()
        if not read_date:
            continue
        if all_notes or (start_str <= read_date <= end_str):
            bs = _ensure_book_summary(bid)
            if not bs["lastActiveDate"] or read_date > bs["lastActiveDate"]:
                bs["lastActiveDate"] = read_date

    books_summary = sorted(
        books_summary_map.values(),
        key=lambda item: (item["readTimeSeconds"], item["noteCountInRange"], item["lastActiveDate"]),
        reverse=True,
    )
    days_list = [
        {"date": d_str, "notes": days_map[d_str]}
        for d_str in sorted(days_map.keys(), reverse=True)
    ]

    scanned_books = sum(
        1
        for b in books_by_id.values()
        if int(b.get("in_notebooks") or 0) == 1 and int(b.get("notes_synced_sort") or -1) >= 0
    )

    return {
        "startDate": start_str,
        "endDate": end_str,
        "allNotes": bool(all_notes),
        "scannedBooks": scanned_books,
        "truncated": False,
        "totalNoteCount": total_matched,
        "recentActiveDates": recent_active_dates,
        "books": books_summary,
        "days": days_list,
        "fromLocalDb": True,
        "lastSyncedAt": last_synced,
    }


def query_notes_by_topic(keyword: str = "", category: str = "") -> dict[str, Any]:
    init_db()
    cleaned_keyword = (keyword or "").strip()
    cleaned_category = _extract_primary_category(category) if (category or "").strip() else ""
    tokens = [tok.lower() for tok in cleaned_keyword.split() if tok.strip()]

    with _connect() as conn:
        nb_rows = conn.execute(
            "SELECT * FROM books WHERE in_notebooks = 1 ORDER BY last_note_sort DESC"
        ).fetchall()
        last_synced = _get_meta_in_conn(conn, "reading_last_synced_at", "")

        cat_stats: dict[str, dict[str, Any]] = {}
        for r in nb_rows:
            cat = str(r["primary_category"] or "未分类")
            entry = cat_stats.setdefault(cat, {"name": cat, "bookCount": 0, "totalNoteCount": 0})
            entry["bookCount"] += 1
            entry["totalNoteCount"] += int(r["total_note_count"] or 0)

        categories_list = sorted(
            cat_stats.values(),
            key=lambda item: (item["totalNoteCount"], item["bookCount"]),
            reverse=True,
        )

        if not cleaned_keyword and not cleaned_category:
            return {
                "categories": categories_list,
                "keyword": "",
                "category": "",
                "scannedBooks": 0,
                "truncated": False,
                "totalNoteCount": 0,
                "requiresQuery": True,
                "books": [],
                "notes": [],
                "fromLocalDb": True,
                "lastSyncedAt": last_synced,
            }

        # Use trigram FTS5 pre-filtering whenever at least one token has >= 3 chars
        fts_tokens = [tok for tok in tokens if len(tok) >= 3]
        fts_used = False
        note_rows: list[sqlite3.Row] = []

        if fts_tokens and has_fts5_support(conn) and _table_exists(conn, "notes_fts"):
            match_expr = " AND ".join('"' + t.replace('"', '""') + '"' for t in fts_tokens)
            try:
                sql = """
                    SELECT n.*, b.title AS b_title, b.author AS b_author, b.cover AS b_cover,
                           b.reader_link AS b_reader_link, b.deep_link AS b_deep_link,
                           b.primary_category AS b_primary_category, b.category_raw AS b_category_raw
                    FROM notes_fts f
                    JOIN notes n ON n.note_key = f.note_key
                    JOIN books b ON n.book_id = b.book_id
                    WHERE notes_fts MATCH ? AND n.is_deleted = 0 AND b.in_notebooks = 1
                """
                params: list[Any] = [match_expr]
                if cleaned_category:
                    sql += " AND b.primary_category = ?"
                    params.append(cleaned_category)
                sql += " ORDER BY n.create_time DESC, n.rowid DESC"
                note_rows = conn.execute(sql, params).fetchall()
                fts_used = True
            except sqlite3.DatabaseError:
                fts_used = False

        if not fts_used:
            sql = """
                SELECT n.*, b.title AS b_title, b.author AS b_author, b.cover AS b_cover,
                       b.reader_link AS b_reader_link, b.deep_link AS b_deep_link,
                       b.primary_category AS b_primary_category, b.category_raw AS b_category_raw
                FROM notes n
                JOIN books b ON n.book_id = b.book_id
                WHERE n.is_deleted = 0 AND b.in_notebooks = 1
            """
            params = []
            if cleaned_category:
                sql += " AND b.primary_category = ?"
                params.append(cleaned_category)
            sql += " ORDER BY n.create_time DESC, n.rowid DESC"
            note_rows = conn.execute(sql, params).fetchall()

    matched_notes: list[dict[str, Any]] = []
    matched_books_map: dict[str, dict[str, Any]] = {}

    for nr in note_rows:
        b_cat = str(nr["b_primary_category"] or "未分类")
        b_raw_cat = str(nr["b_category_raw"] or "")
        b_title = str(nr["b_title"] or "未知书籍")
        haystack = " ".join(
            [
                str(nr["quote_text"] or ""),
                str(nr["thought_text"] or ""),
                str(nr["chapter_title"] or ""),
                b_title,
                b_cat,
                b_raw_cat,
            ]
        ).lower()
        if tokens and not all(tok in haystack for tok in tokens):
            continue

        note = _row_to_note_dict(nr)
        bid = str(nr["book_id"])
        enriched = dict(note)
        enriched["id"] = f"{bid}:{note['id']}"
        enriched["bookId"] = bid
        enriched["bookTitle"] = b_title
        enriched["bookAuthor"] = str(nr["b_author"] or "")
        enriched["bookReaderLink"] = str(nr["b_reader_link"] or "")
        enriched["bookDeepLink"] = str(nr["b_deep_link"] or "")
        enriched["category"] = b_cat
        matched_notes.append(enriched)

        b_sum = matched_books_map.setdefault(
            bid,
            {
                "bookId": bid,
                "title": b_title,
                "author": str(nr["b_author"] or ""),
                "cover": str(nr["b_cover"] or ""),
                "category": b_cat,
                "matchedNoteCount": 0,
            },
        )
        b_sum["matchedNoteCount"] += 1

    matched_books = sorted(
        matched_books_map.values(),
        key=lambda item: item["matchedNoteCount"],
        reverse=True,
    )
    scanned_books = sum(
        1
        for r in nb_rows
        if (not cleaned_category or str(r["primary_category"] or "未分类") == cleaned_category)
        and int(r["notes_synced_sort"] or -1) >= 0
    )

    return {
        "categories": categories_list,
        "keyword": cleaned_keyword,
        "category": cleaned_category,
        "scannedBooks": scanned_books,
        "truncated": False,
        "totalNoteCount": len(matched_notes),
        "requiresQuery": False,
        "books": matched_books,
        "notes": matched_notes,
        "ftsUsed": fts_used,
        "fromLocalDb": True,
        "lastSyncedAt": last_synced,
    }


def query_reading_calendar(year: int, month: int) -> dict[str, Any]:
    init_db()
    safe_year = max(2010, min(2100, int(year)))
    safe_month = max(1, min(12, int(month)))
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT stat_date, read_seconds, level
            FROM daily_reading_stats
            WHERE year = ? AND month = ?
            ORDER BY stat_date ASC
            """,
            (safe_year, safe_month),
        ).fetchall()

    days_map: dict[str, dict[str, Any]] = {}
    total_sec = 0
    read_days = 0
    for r in rows:
        sec = max(0, int(r["read_seconds"] or 0))
        d_str = str(r["stat_date"])
        total_sec += sec
        if sec > 0:
            read_days += 1
        days_map[d_str] = {
            "date": d_str,
            "seconds": sec,
            "formatted": _format_duration_cn(sec),
            "level": int(r["level"] or 0),
        }

    day_avg_sec = int(total_sec // read_days) if read_days > 0 else 0
    return {
        "year": safe_year,
        "month": safe_month,
        "totalReadSeconds": total_sec,
        "totalReadFormatted": _format_duration_cn(total_sec),
        "readDays": read_days,
        "dayAverageSeconds": day_avg_sec,
        "dayAverageFormatted": _format_duration_cn(day_avg_sec),
        "days": days_map,
        "fromLocalDb": True,
    }


def query_review_recommendation_inputs() -> dict[str, Any]:
    """Load synced books, active notes, and question-bank wrong/review stats for rule evaluation."""
    init_db()
    with _connect() as conn:
        book_rows = conn.execute(
            """
            SELECT * FROM books
            WHERE in_notebooks = 1
               OR EXISTS (
                   SELECT 1 FROM notes n
                   WHERE n.book_id = books.book_id AND n.is_deleted = 0
               )
            ORDER BY last_note_sort DESC, read_update_time DESC, updated_at DESC
            """
        ).fetchall()
        note_rows = conn.execute(
            """
            SELECT * FROM notes
            WHERE is_deleted = 0
            ORDER BY latest_activity_date DESC, create_time DESC, rowid DESC
            """
        ).fetchall()
        q_rows = conn.execute(
            """
            SELECT
                book_id,
                COUNT(*) AS question_count,
                SUM(
                    CASE
                        WHEN question_category IN ('choice', 'true_false', 'fill_blank')
                         AND attempt_count > 0
                         AND COALESCE(last_is_full_score, 0) = 0
                        THEN 1 ELSE 0
                    END
                ) AS wrong_count,
                MAX(NULLIF(last_answered_at, '')) AS last_reviewed_at
            FROM questions
            WHERE is_voided = 0 AND book_id != ''
            GROUP BY book_id
            """
        ).fetchall()
        last_synced = _get_meta_in_conn(conn, "reading_last_synced_at", "")

    notes_by_book: dict[str, list[dict[str, Any]]] = {}
    for nr in note_rows:
        bid = str(nr["book_id"])
        note = _row_to_note_dict(nr)
        note["latestActivityDate"] = str(nr["latest_activity_date"] or note["date"] or "")
        notes_by_book.setdefault(bid, []).append(note)

    qstats_by_book: dict[str, dict[str, Any]] = {}
    for qr in q_rows:
        bid = str(qr["book_id"])
        raw_rev = str(qr["last_reviewed_at"] or "").strip()
        qstats_by_book[bid] = {
            "questionCount": int(qr["question_count"] or 0),
            "wrongCount": int(qr["wrong_count"] or 0),
            "lastReviewedDate": raw_rev[:10] if len(raw_rev) >= 10 else "",
        }

    books: list[dict[str, Any]] = []
    for br in book_rows:
        d = dict(br)
        bid = str(d["book_id"])
        b_notes = notes_by_book.get(bid, [])
        qs = qstats_by_book.get(bid) or {}
        rt_sec = int(d.get("read_time_seconds") or 0)
        books.append(
            {
                "bookId": bid,
                "title": str(d.get("title") or "未命名书籍"),
                "author": str(d.get("author") or "未知作者"),
                "cover": str(d.get("cover") or ""),
                "primaryCategory": str(d.get("primary_category") or "未分类"),
                "categoryRaw": str(d.get("category_raw") or ""),
                "readerLink": str(d.get("reader_link") or ""),
                "deepLink": str(d.get("deep_link") or ""),
                "finishReading": bool(d.get("finish_reading")),
                "readingProgress": float(d.get("reading_progress") or 0),
                "markedStatus": int(d.get("marked_status") or 0),
                "readUpdateDate": str(d.get("read_update_date") or ""),
                "updatedDate": str(d.get("updated_date") or ""),
                "readTimeSeconds": rt_sec,
                "readTimeFormatted": _format_duration_cn(rt_sec),
                "readTimeSource": str(d.get("read_time_source") or "none"),
                "totalNoteCount": max(len(b_notes), int(d.get("total_note_count") or 0)),
                "questionCount": int(qs.get("questionCount") or 0),
                "wrongCount": int(qs.get("wrongCount") or 0),
                "lastReviewedDate": str(qs.get("lastReviewedDate") or ""),
                "notes": b_notes,
            }
        )

    return {
        "books": books,
        "lastSyncedAt": last_synced,
    }
