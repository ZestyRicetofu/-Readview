"""Core SQLite engine, WAL configuration, versioned migrations, health check, and online backup."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
import json
import os
import re
import sqlite3
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, Iterator

_INIT_LOCK = threading.RLock()
_INITIALIZED_FILES: dict[Path, tuple[int, int, int]] = {}

from domain.question import (  # noqa: F401  (re-exported for the `db` facade)
    ALL_CHOICE_TYPES,
    CATEGORIES,
    INITIAL_QUIZ_SCHEMES,
    VALID_DIFFICULTIES,
    VALID_SOURCES,
)
SCHEMA_VERSION = 4



def get_db_path() -> Path:
    """Return the SQLite database file path, honoring WEREVIEW_DATA_DIR and frozen app dirs."""
    custom_dir = (os.environ.get("WEREVIEW_DATA_DIR") or "").strip()
    if custom_dir:
        base = Path(custom_dir).expanduser().resolve()
    elif getattr(sys, "frozen", False):
        if sys.platform == "win32":
            local_app = (os.environ.get("LOCALAPPDATA") or "").strip()
            base = Path(local_app) / "WeReview" if local_app else (Path.home() / "AppData" / "Local" / "WeReview")
        elif sys.platform == "darwin":
            base = Path.home() / "Library" / "Application Support" / "WeReview"
        else:
            base = Path.home() / ".local" / "share" / "WeReview"
    else:
        base = Path(__file__).resolve().parents[3] / "data"
    return base / "wereview.db"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_json_loads(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except ValueError:
        return default


def _extract_primary_category(raw_category: Any) -> str:
    raw = str(raw_category or "").strip()
    if not raw:
        return "未分类"
    primary = re.split(r"[-—/>·]", raw, maxsplit=1)[0].strip()
    return primary or "未分类"


def _format_duration_cn(seconds: Any) -> str:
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


def _normalize_ts_int(ts: Any) -> int:
    try:
        val = float(ts or 0)
    except (TypeError, ValueError):
        return 0
    if val <= 0:
        return 0
    if val > 1e12:
        val /= 1000.0
    return int(val)


def _format_ts_date(ts: Any) -> str:
    sec = _normalize_ts_int(ts)
    if sec <= 0:
        return ""
    try:
        return datetime.fromtimestamp(sec).strftime("%Y-%m-%d")
    except (OverflowError, OSError, ValueError):
        return ""


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    db_path = get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 15000")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def reset_init_cache(db_path: Path | None = None) -> None:
    """Clear the per-file schema initialization cache."""
    with _INIT_LOCK:
        if db_path is None:
            _INITIALIZED_FILES.clear()
        else:
            _INITIALIZED_FILES.pop(Path(db_path).resolve(), None)


def _file_signature(db_path: Path) -> tuple[int, int, int] | None:
    try:
        st = db_path.stat()
    except OSError:
        return None
    return (int(st.st_dev), int(st.st_ino), int(getattr(st, "st_ctime_ns", 0)))


def _execute_statements(conn: sqlite3.Connection, statements: tuple[str, ...] | list[str]) -> None:
    for stmt in statements:
        sql = stmt.strip()
        if sql:
            conn.execute(sql)


def has_fts5_support(conn: sqlite3.Connection) -> bool:
    try:
        row = conn.execute(
            "SELECT sqlite_compileoption_used('ENABLE_FTS5') AS enabled"
        ).fetchone()
        if row and int(row["enabled"] or 0) == 1:
            return True
    except sqlite3.DatabaseError:
        pass
    try:
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notes_fts'"
        ).fetchone()
        return row is not None
    except sqlite3.DatabaseError:
        return False


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _migrate_v1(conn: sqlite3.Connection) -> None:
    _execute_statements(
        conn,
        [
            """
            CREATE TABLE IF NOT EXISTS questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                uid TEXT NOT NULL UNIQUE,
                session_id TEXT NOT NULL DEFAULT '',
                source_mode TEXT NOT NULL DEFAULT 'book',
                book_id TEXT NOT NULL DEFAULT '',
                book_title TEXT NOT NULL DEFAULT '',
                book_author TEXT NOT NULL DEFAULT '',
                chapter_title TEXT NOT NULL DEFAULT '',
                primary_note_id TEXT NOT NULL DEFAULT '',
                source_note_key TEXT NOT NULL DEFAULT '',
                note_ids_json TEXT NOT NULL DEFAULT '[]',
                note_date TEXT NOT NULL DEFAULT '',
                source_quote TEXT NOT NULL DEFAULT '',
                source_thought TEXT NOT NULL DEFAULT '',
                question_type TEXT NOT NULL,
                question_category TEXT NOT NULL,
                difficulty TEXT NOT NULL DEFAULT 'medium',
                stem TEXT NOT NULL,
                options_json TEXT NOT NULL DEFAULT '[]',
                standard_answer TEXT NOT NULL DEFAULT '',
                acceptable_answers_json TEXT NOT NULL DEFAULT '[]',
                scoring_rubric TEXT NOT NULL DEFAULT '',
                max_score REAL NOT NULL DEFAULT 100.0,
                explanation TEXT NOT NULL DEFAULT '',
                ai_model TEXT NOT NULL DEFAULT '',
                prompt_version TEXT NOT NULL DEFAULT '2.0',
                is_mock INTEGER NOT NULL DEFAULT 0,
                is_favorite INTEGER NOT NULL DEFAULT 0,
                favorited_at TEXT NOT NULL DEFAULT '',
                is_voided INTEGER NOT NULL DEFAULT 0,
                void_reason TEXT NOT NULL DEFAULT '',
                voided_at TEXT NOT NULL DEFAULT '',
                attempt_count INTEGER NOT NULL DEFAULT 0,
                correct_count INTEGER NOT NULL DEFAULT 0,
                wrong_count INTEGER NOT NULL DEFAULT 0,
                last_score REAL,
                best_score REAL,
                last_is_full_score INTEGER,
                ever_wrong INTEGER NOT NULL DEFAULT 0,
                last_user_answer TEXT NOT NULL DEFAULT '',
                last_feedback_json TEXT NOT NULL DEFAULT '{}',
                last_answered_at TEXT NOT NULL DEFAULT '',
                appeal_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question_id INTEGER NOT NULL,
                session_id TEXT NOT NULL DEFAULT '',
                user_answer TEXT NOT NULL DEFAULT '',
                score REAL NOT NULL,
                max_score REAL NOT NULL DEFAULT 100.0,
                is_full_score INTEGER NOT NULL DEFAULT 0,
                is_partial INTEGER NOT NULL DEFAULT 0,
                grading_mode TEXT NOT NULL DEFAULT 'exact',
                feedback_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                FOREIGN KEY (question_id) REFERENCES questions(id) ON DELETE CASCADE
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS appeals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question_id INTEGER NOT NULL,
                kind TEXT NOT NULL DEFAULT 'appeal',
                user_answer TEXT NOT NULL DEFAULT '',
                user_message TEXT NOT NULL DEFAULT '',
                ai_response TEXT NOT NULL DEFAULT '',
                user_accepted INTEGER,
                created_at TEXT NOT NULL,
                resolved_at TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (question_id) REFERENCES questions(id) ON DELETE CASCADE
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS app_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL DEFAULT ''
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS quiz_schemes (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                total_count INTEGER NOT NULL DEFAULT 5,
                choice_count INTEGER NOT NULL DEFAULT 5,
                true_false_count INTEGER NOT NULL DEFAULT 0,
                fill_blank_count INTEGER NOT NULL DEFAULT 0,
                qa_count INTEGER NOT NULL DEFAULT 0,
                sources_json TEXT NOT NULL DEFAULT '["new"]',
                difficulty TEXT NOT NULL DEFAULT 'medium',
                is_default INTEGER NOT NULL DEFAULT 0,
                sort_order INTEGER NOT NULL DEFAULT 100,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS books (
                book_id TEXT PRIMARY KEY,
                title TEXT NOT NULL DEFAULT '未命名书籍',
                author TEXT NOT NULL DEFAULT '未知作者',
                cover TEXT NOT NULL DEFAULT '',
                category_raw TEXT NOT NULL DEFAULT '',
                primary_category TEXT NOT NULL DEFAULT '未分类',
                reader_link TEXT NOT NULL DEFAULT '',
                deep_link TEXT NOT NULL DEFAULT '',
                finish_reading INTEGER NOT NULL DEFAULT 0,
                reading_progress REAL NOT NULL DEFAULT 0,
                marked_status INTEGER NOT NULL DEFAULT 0,
                read_update_time INTEGER NOT NULL DEFAULT 0,
                read_update_date TEXT NOT NULL DEFAULT '',
                read_time_seconds INTEGER NOT NULL DEFAULT 0,
                read_time_source TEXT NOT NULL DEFAULT 'none',
                highlight_count INTEGER NOT NULL DEFAULT 0,
                review_count INTEGER NOT NULL DEFAULT 0,
                bookmark_count INTEGER NOT NULL DEFAULT 0,
                total_note_count INTEGER NOT NULL DEFAULT 0,
                last_note_sort INTEGER NOT NULL DEFAULT 0,
                updated_date TEXT NOT NULL DEFAULT '',
                notes_synced_sort INTEGER NOT NULL DEFAULT -1,
                notes_synced_count INTEGER NOT NULL DEFAULT -1,
                notes_synced_at TEXT NOT NULL DEFAULT '',
                in_notebooks INTEGER NOT NULL DEFAULT 0,
                in_shelf INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS chapters (
                book_id TEXT NOT NULL,
                chapter_key TEXT NOT NULL,
                chapter_uid INTEGER,
                chapter_idx INTEGER NOT NULL DEFAULT 999999,
                title TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL,
                PRIMARY KEY (book_id, chapter_key),
                FOREIGN KEY (book_id) REFERENCES books(book_id) ON DELETE CASCADE
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS notes (
                note_key TEXT PRIMARY KEY,
                book_id TEXT NOT NULL,
                note_id TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'highlight',
                chapter_key TEXT NOT NULL DEFAULT '__book_reviews__',
                chapter_uid INTEGER,
                chapter_title TEXT NOT NULL DEFAULT '',
                quote_text TEXT NOT NULL DEFAULT '',
                thought_text TEXT NOT NULL DEFAULT '',
                thoughts_json TEXT NOT NULL DEFAULT '[]',
                range_str TEXT NOT NULL DEFAULT '',
                create_time INTEGER NOT NULL DEFAULT 0,
                note_date TEXT NOT NULL DEFAULT '',
                latest_activity_date TEXT NOT NULL DEFAULT '',
                star INTEGER,
                is_deleted INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (book_id) REFERENCES books(book_id) ON DELETE CASCADE,
                FOREIGN KEY (book_id, chapter_key) REFERENCES chapters(book_id, chapter_key)
                    ON UPDATE CASCADE ON DELETE CASCADE
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS daily_reading_stats (
                stat_date TEXT PRIMARY KEY,
                year INTEGER NOT NULL,
                month INTEGER NOT NULL,
                read_seconds INTEGER NOT NULL DEFAULT 0,
                level INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_questions_book ON questions(book_id)",
            "CREATE INDEX IF NOT EXISTS idx_questions_note_date ON questions(note_date)",
            "CREATE INDEX IF NOT EXISTS idx_questions_category ON questions(question_category)",
            "CREATE INDEX IF NOT EXISTS idx_questions_flags ON questions(is_voided, is_favorite, attempt_count, last_is_full_score)",
            "CREATE INDEX IF NOT EXISTS idx_attempts_qid ON attempts(question_id)",
            "CREATE INDEX IF NOT EXISTS idx_appeals_qid ON appeals(question_id)",
            "CREATE INDEX IF NOT EXISTS idx_quiz_schemes_order ON quiz_schemes(sort_order, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_books_sort ON books(in_notebooks, last_note_sort DESC)",
            "CREATE INDEX IF NOT EXISTS idx_books_category ON books(in_notebooks, primary_category)",
            "CREATE INDEX IF NOT EXISTS idx_books_read_date ON books(read_update_date)",
            "CREATE INDEX IF NOT EXISTS idx_chapters_book ON chapters(book_id, chapter_idx)",
            "CREATE INDEX IF NOT EXISTS idx_notes_book ON notes(book_id, is_deleted)",
            "CREATE INDEX IF NOT EXISTS idx_notes_date ON notes(latest_activity_date, is_deleted)",
            "CREATE INDEX IF NOT EXISTS idx_notes_note_date ON notes(note_date, is_deleted)",
            "CREATE INDEX IF NOT EXISTS idx_daily_stats_ym ON daily_reading_stats(year, month)",
        ],
    )

    seeded_row = conn.execute(
        "SELECT value FROM app_meta WHERE key = 'quiz_schemes_seeded'"
    ).fetchone()
    if seeded_row is None:
        existing_count = int(
            (conn.execute("SELECT COUNT(*) AS cnt FROM quiz_schemes").fetchone() or {"cnt": 0})["cnt"]
        )
        if existing_count == 0:
            now = _utc_now_iso()
            for item in INITIAL_QUIZ_SCHEMES:
                cnts = item["counts"]
                total_c = sum(int(cnts[k]) for k in CATEGORIES)
                conn.execute(
                    """
                    INSERT INTO quiz_schemes (
                        id, name, note, total_count,
                        choice_count, true_false_count, fill_blank_count, qa_count,
                        sources_json, difficulty, is_default, sort_order,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["id"],
                        item["name"],
                        item["note"],
                        total_c,
                        int(cnts["choice"]),
                        int(cnts["true_false"]),
                        int(cnts["fill_blank"]),
                        int(cnts["qa"]),
                        json.dumps(item["sources"], ensure_ascii=False),
                        item["difficulty"],
                        int(item["is_default"]),
                        int(item["sort_order"]),
                        now,
                        now,
                    ),
                )
        conn.execute(
            "INSERT OR REPLACE INTO app_meta (key, value) VALUES ('quiz_schemes_seeded', '1')"
        )
    conn.execute("PRAGMA user_version = 1")


def _rebuild_notes_with_chapter_fk(conn: sqlite3.Connection) -> None:
    """Ensure legacy `notes` table enforces composite FK to `chapters(book_id, chapter_key)`."""
    fk_rows = conn.execute("PRAGMA foreign_key_list(notes)").fetchall()
    has_chapter_fk = any(str(r["table"]) == "chapters" for r in fk_rows)
    if has_chapter_fk:
        return

    now = _utc_now_iso()
    # Ensure every existing note has a valid parent book and chapter row before copying
    orphan_books = conn.execute(
        """
        SELECT DISTINCT book_id FROM notes
        WHERE book_id NOT IN (SELECT book_id FROM books)
        """
    ).fetchall()
    for ob in orphan_books:
        conn.execute(
            """
            INSERT OR IGNORE INTO books (book_id, title, updated_at)
            VALUES (?, '未知书籍', ?)
            """,
            (str(ob["book_id"]), now),
        )

    orphan_chapters = conn.execute(
        """
        SELECT DISTINCT
            book_id,
            CASE WHEN COALESCE(chapter_key, '') = '' THEN '__book_reviews__' ELSE chapter_key END AS ch_key,
            chapter_uid,
            chapter_title
        FROM notes n
        WHERE NOT EXISTS (
            SELECT 1 FROM chapters c
            WHERE c.book_id = n.book_id
              AND c.chapter_key = (CASE WHEN COALESCE(n.chapter_key, '') = '' THEN '__book_reviews__' ELSE n.chapter_key END)
        )
        """
    ).fetchall()
    for oc in orphan_chapters:
        ck = str(oc["ch_key"])
        conn.execute(
            """
            INSERT OR IGNORE INTO chapters (book_id, chapter_key, chapter_uid, chapter_idx, title, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                str(oc["book_id"]),
                ck,
                oc["chapter_uid"],
                10**9 if ck == "__book_reviews__" else 999998,
                str(oc["chapter_title"] or "整书评 / 未归类"),
                now,
            ),
        )

    _execute_statements(
        conn,
        [
            """
            CREATE TABLE notes_v2 (
                note_key TEXT PRIMARY KEY,
                book_id TEXT NOT NULL,
                note_id TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'highlight',
                chapter_key TEXT NOT NULL DEFAULT '__book_reviews__',
                chapter_uid INTEGER,
                chapter_title TEXT NOT NULL DEFAULT '',
                quote_text TEXT NOT NULL DEFAULT '',
                thought_text TEXT NOT NULL DEFAULT '',
                thoughts_json TEXT NOT NULL DEFAULT '[]',
                range_str TEXT NOT NULL DEFAULT '',
                create_time INTEGER NOT NULL DEFAULT 0,
                note_date TEXT NOT NULL DEFAULT '',
                latest_activity_date TEXT NOT NULL DEFAULT '',
                star INTEGER,
                is_deleted INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (book_id) REFERENCES books(book_id) ON DELETE CASCADE,
                FOREIGN KEY (book_id, chapter_key) REFERENCES chapters(book_id, chapter_key)
                    ON UPDATE CASCADE ON DELETE CASCADE
            )
            """,
            """
            INSERT INTO notes_v2 (
                note_key, book_id, note_id, kind, chapter_key, chapter_uid, chapter_title,
                quote_text, thought_text, thoughts_json, range_str, create_time,
                note_date, latest_activity_date, star, is_deleted, updated_at
            )
            SELECT
                note_key, book_id, note_id, kind,
                CASE WHEN COALESCE(chapter_key, '') = '' THEN '__book_reviews__' ELSE chapter_key END,
                chapter_uid, chapter_title, quote_text, thought_text, thoughts_json,
                range_str, create_time, note_date, latest_activity_date, star, is_deleted, updated_at
            FROM notes
            """,
            "DROP TABLE notes",
            "ALTER TABLE notes_v2 RENAME TO notes",
            "CREATE INDEX IF NOT EXISTS idx_notes_book ON notes(book_id, is_deleted)",
            "CREATE INDEX IF NOT EXISTS idx_notes_date ON notes(latest_activity_date, is_deleted)",
            "CREATE INDEX IF NOT EXISTS idx_notes_note_date ON notes(note_date, is_deleted)",
        ],
    )


def _migrate_v2(conn: sqlite3.Connection) -> None:
    _execute_statements(
        conn,
        [
            """
            CREATE TABLE IF NOT EXISTS quiz_sessions (
                id TEXT PRIMARY KEY,
                scheme_id TEXT,
                scheme_name_snapshot TEXT NOT NULL DEFAULT '',
                source_mode TEXT NOT NULL DEFAULT 'book',
                scope_json TEXT NOT NULL DEFAULT '{}',
                difficulty TEXT NOT NULL DEFAULT 'medium',
                total_questions INTEGER NOT NULL DEFAULT 0,
                answered_count INTEGER NOT NULL DEFAULT 0,
                avg_score REAL,
                is_mock INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (scheme_id) REFERENCES quiz_schemes(id) ON DELETE SET NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS question_notes (
                question_id INTEGER NOT NULL,
                note_key TEXT NOT NULL,
                book_id TEXT NOT NULL DEFAULT '',
                is_primary INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                PRIMARY KEY (question_id, note_key),
                FOREIGN KEY (question_id) REFERENCES questions(id) ON DELETE CASCADE
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS sync_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mode TEXT NOT NULL DEFAULT 'incremental',
                status TEXT NOT NULL DEFAULT 'success',
                notebook_books INTEGER NOT NULL DEFAULT 0,
                books_checked INTEGER NOT NULL DEFAULT 0,
                books_synced INTEGER NOT NULL DEFAULT 0,
                books_skipped INTEGER NOT NULL DEFAULT 0,
                failed_books INTEGER NOT NULL DEFAULT 0,
                notes_upserted INTEGER NOT NULL DEFAULT 0,
                notes_soft_deleted INTEGER NOT NULL DEFAULT 0,
                calendar_days_written INTEGER NOT NULL DEFAULT 0,
                duration_ms INTEGER NOT NULL DEFAULT 0,
                error_message TEXT NOT NULL DEFAULT '',
                started_at TEXT NOT NULL,
                finished_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_quiz_sessions_scheme ON quiz_sessions(scheme_id, created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_question_notes_nkey ON question_notes(note_key)",
            "CREATE INDEX IF NOT EXISTS idx_question_notes_book ON question_notes(book_id)",
            "CREATE INDEX IF NOT EXISTS idx_sync_runs_finished ON sync_runs(finished_at DESC)",
        ],
    )

    q_cols = {row["name"] for row in conn.execute("PRAGMA table_info(questions)").fetchall()}
    add_cols = [
        ("primary_note_id", "TEXT NOT NULL DEFAULT ''"),
        ("source_note_key", "TEXT NOT NULL DEFAULT ''"),
        ("source_note_deleted", "INTEGER NOT NULL DEFAULT 0"),
        ("next_review_at", "TEXT NOT NULL DEFAULT ''"),
        ("review_interval_days", "INTEGER NOT NULL DEFAULT 0"),
        ("ease_factor", "REAL NOT NULL DEFAULT 2.5"),
    ]
    for col_name, col_def in add_cols:
        if col_name not in q_cols:
            conn.execute(f"ALTER TABLE questions ADD COLUMN {col_name} {col_def}")

    _execute_statements(
        conn,
        [
            "CREATE INDEX IF NOT EXISTS idx_questions_source_note_key ON questions(source_note_key)",
            "CREATE INDEX IF NOT EXISTS idx_questions_session ON questions(session_id)",
            "CREATE INDEX IF NOT EXISTS idx_questions_next_review ON questions(next_review_at)",
        ],
    )

    # Backfill question_notes from existing questions rows
    now = _utc_now_iso()
    q_rows = conn.execute(
        "SELECT id, book_id, primary_note_id, source_note_key, note_ids_json, created_at FROM questions"
    ).fetchall()
    for qr in q_rows:
        qid = int(qr["id"])
        bid = str(qr["book_id"] or "")
        p_nid = str(qr["primary_note_id"] or "")
        s_nkey = str(qr["source_note_key"] or "")
        c_at = str(qr["created_at"] or now)
        if not s_nkey and (bid or p_nid):
            s_nkey = f"{bid}::{p_nid}"
        keys_to_link: list[tuple[str, int]] = []
        if s_nkey:
            keys_to_link.append((s_nkey, 1))
        for raw_nid in _safe_json_loads(qr["note_ids_json"], []):
            nid_str = str(raw_nid or "").strip()
            if not nid_str:
                continue
            if "::" in nid_str:
                nk = nid_str
            elif bid and nid_str.startswith(f"{bid}:"):
                nk = f"{bid}::{nid_str.split(':', 1)[1]}"
            elif ":" in nid_str:
                b_part, n_part = nid_str.split(":", 1)
                nk = f"{b_part}::{n_part}"
            elif bid:
                nk = f"{bid}::{nid_str}"
            else:
                nk = nid_str
            if nk and nk != s_nkey:
                keys_to_link.append((nk, 0))
        for nk, is_prim in keys_to_link:
            b_part = nk.split("::", 1)[0] if "::" in nk else bid
            conn.execute(
                """
                INSERT OR IGNORE INTO question_notes (question_id, note_key, book_id, is_primary, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (qid, nk, b_part, is_prim, c_at),
            )

    _rebuild_notes_with_chapter_fk(conn)
    conn.execute("PRAGMA user_version = 2")


def _migrate_v3(conn: sqlite3.Connection) -> None:
    if has_fts5_support(conn):
        conn.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(
                note_key UNINDEXED,
                book_id UNINDEXED,
                content,
                tokenize='trigram'
            )
            """
        )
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
    conn.execute("PRAGMA user_version = 3")


def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {str(r[1]) for r in rows}


def _migrate_v4(conn: sqlite3.Connection) -> None:
    q_cols = _table_columns(conn, "questions")
    if "quality_score" not in q_cols:
        conn.execute(
            "ALTER TABLE questions ADD COLUMN quality_score REAL NOT NULL DEFAULT 75.0"
        )
    if "quality_notes" not in q_cols:
        conn.execute(
            "ALTER TABLE questions ADD COLUMN quality_notes TEXT NOT NULL DEFAULT ''"
        )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_usage_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            operation TEXT NOT NULL,
            model TEXT NOT NULL DEFAULT '',
            provider_url TEXT NOT NULL DEFAULT '',
            is_mock INTEGER NOT NULL DEFAULT 0,
            prompt_tokens INTEGER NOT NULL DEFAULT 0,
            completion_tokens INTEGER NOT NULL DEFAULT 0,
            total_tokens INTEGER NOT NULL DEFAULT 0,
            estimated_cost_usd REAL NOT NULL DEFAULT 0.0,
            duration_ms INTEGER NOT NULL DEFAULT 0,
            success INTEGER NOT NULL DEFAULT 1,
            error_code TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_ai_usage_created_at ON ai_usage_logs (created_at)"
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS background_jobs (
            job_id TEXT PRIMARY KEY,
            job_type TEXT NOT NULL,
            status TEXT NOT NULL,
            progress REAL NOT NULL DEFAULT 0.0,
            stage TEXT NOT NULL DEFAULT '',
            detail TEXT NOT NULL DEFAULT '',
            result_json TEXT,
            error_code TEXT NOT NULL DEFAULT '',
            error_message TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            started_at TEXT NOT NULL DEFAULT '',
            finished_at TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_jobs_created_at ON background_jobs (created_at)"
    )
    conn.execute("PRAGMA user_version = 4")


def init_db(force: bool = False) -> Path:
    """Create/upgrade tables and indexes atomically once per database file under a lock."""
    db_path = get_db_path().resolve()
    if not force:
        sig = _file_signature(db_path)
        if sig is not None and _INITIALIZED_FILES.get(db_path) == sig:
            return db_path

    with _INIT_LOCK:
        if not force:
            sig = _file_signature(db_path)
            if sig is not None and _INITIALIZED_FILES.get(db_path) == sig:
                return db_path

        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), timeout=15, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA busy_timeout = 15000")
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            conn.execute("PRAGMA foreign_keys = OFF")
            conn.execute("BEGIN IMMEDIATE")
            try:
                ver_row = conn.execute("PRAGMA user_version").fetchone()
                version = int(ver_row[0]) if ver_row else 0
                if version < 1:
                    _migrate_v1(conn)
                if version < 2:
                    _migrate_v2(conn)
                if version < 3:
                    _migrate_v3(conn)
                if version < 4:
                    _migrate_v4(conn)
                conn.execute("COMMIT")
            except Exception:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.DatabaseError:
                    pass
                raise
            finally:
                conn.execute("PRAGMA foreign_keys = ON")
        finally:
            conn.close()

        sig = _file_signature(db_path)
        if sig is not None:
            _INITIALIZED_FILES[db_path] = sig
        return db_path


def get_meta(key: str, default: str = "") -> str:
    init_db()
    with _connect() as conn:
        row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (str(key),)).fetchone()
        return str(row["value"]) if row is not None else default


def set_meta(key: str, value: str) -> None:
    init_db()
    with _connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO app_meta (key, value) VALUES (?, ?)",
            (str(key), str(value)),
        )


def record_sync_run(
    *,
    mode: str = "incremental",
    status: str = "success",
    notebook_books: int = 0,
    books_checked: int = 0,
    books_synced: int = 0,
    books_skipped: int = 0,
    failed_books: int = 0,
    notes_upserted: int = 0,
    notes_soft_deleted: int = 0,
    calendar_days_written: int = 0,
    duration_ms: int = 0,
    error_message: str = "",
    started_at: str = "",
    finished_at: str = "",
) -> int:
    init_db()
    now = _utc_now_iso()
    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO sync_runs (
                mode, status, notebook_books, books_checked, books_synced, books_skipped,
                failed_books, notes_upserted, notes_soft_deleted, calendar_days_written,
                duration_ms, error_message, started_at, finished_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(mode or "incremental"),
                str(status or "success"),
                int(notebook_books or 0),
                int(books_checked or 0),
                int(books_synced or 0),
                int(books_skipped or 0),
                int(failed_books or 0),
                int(notes_upserted or 0),
                int(notes_soft_deleted or 0),
                int(calendar_days_written or 0),
                int(duration_ms or 0),
                str(error_message or "")[:400],
                started_at or now,
                finished_at or now,
            ),
        )
        return int(cur.lastrowid)


def list_sync_runs(limit: int = 10) -> list[dict[str, Any]]:
    init_db()
    safe_limit = max(1, min(50, int(limit or 10)))
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM sync_runs ORDER BY id DESC LIMIT ?",
            (safe_limit,),
        ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "mode": str(r["mode"]),
            "status": str(r["status"]),
            "notebookBooks": int(r["notebook_books"]),
            "booksChecked": int(r["books_checked"]),
            "booksSynced": int(r["books_synced"]),
            "booksSkipped": int(r["books_skipped"]),
            "failedBooks": int(r["failed_books"]),
            "notesUpserted": int(r["notes_upserted"]),
            "notesSoftDeleted": int(r["notes_soft_deleted"]),
            "calendarDaysWritten": int(r["calendar_days_written"]),
            "durationMs": int(r["duration_ms"]),
            "errorMessage": str(r["error_message"] or ""),
            "startedAt": str(r["started_at"]),
            "finishedAt": str(r["finished_at"]),
        }
        for r in rows
    ]


def export_db_backup_bytes() -> bytes:
    """Create a WAL-consistent hot backup of the SQLite database and return its bytes."""
    init_db()
    db_path = get_db_path()
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        src_conn = sqlite3.connect(str(db_path), timeout=15)
        dst_conn = sqlite3.connect(str(tmp_path), timeout=15)
        try:
            src_conn.backup(dst_conn)
            dst_conn.commit()
        finally:
            dst_conn.close()
            src_conn.close()
        return tmp_path.read_bytes()
    finally:
        tmp_path.unlink(missing_ok=True)


def _prune_pre_restore_backups(directory: Path, keep: int = 5) -> None:
    backups = sorted(
        directory.glob("wereview-pre-restore-*.db"),
        key=lambda p: (p.stat().st_mtime, p.name),
        reverse=True,
    )
    for old in backups[max(0, keep):]:
        old.unlink(missing_ok=True)


def restore_db_from_bytes(raw_bytes: bytes) -> dict[str, Any]:
    """Validate an uploaded SQLite snapshot, back up current DB, and atomically replace via os.replace."""
    if not raw_bytes or len(raw_bytes) < 100 or not raw_bytes.startswith(b"SQLite format 3\x00"):
        raise ValueError("上传的文件不是有效的 SQLite 3 数据库文件。")

    init_db()
    db_path = get_db_path().resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=str(db_path.parent),
        prefix=".restore-probe-",
        suffix=".db",
        delete=False,
    ) as tmp:
        tmp.write(raw_bytes)
        tmp_path = Path(tmp.name)

    staged_path: Path | None = None
    pre_backup_path = ""
    try:
        with _INIT_LOCK:
            probe_conn = sqlite3.connect(str(tmp_path), timeout=10)
            try:
                integ = probe_conn.execute("PRAGMA quick_check").fetchone()
                if not integ or str(integ[0]).lower() != "ok":
                    raise ValueError("备份数据库完整性校验失败，已中止恢复。")
                tables = {
                    str(r[0])
                    for r in probe_conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
                if not {"questions", "quiz_schemes"}.issubset(tables):
                    raise ValueError("备份文件缺少 WeReview 核心表结构（questions / quiz_schemes）。")
                ver_row = probe_conn.execute("PRAGMA user_version").fetchone()
                backup_ver = int(ver_row[0]) if ver_row else 0
                if backup_ver > SCHEMA_VERSION:
                    raise ValueError(
                        f"备份数据库版本 (v{backup_ver}) 高于当前程序支持的版本 (v{SCHEMA_VERSION})，请升级 WeReview 后再恢复。"
                    )

                with tempfile.NamedTemporaryFile(
                    dir=str(db_path.parent),
                    prefix=".restore-stage-",
                    suffix=".db",
                    delete=False,
                ) as stg:
                    staged_path = Path(stg.name)

                stg_conn = sqlite3.connect(str(staged_path), timeout=15)
                try:
                    probe_conn.backup(stg_conn)
                    stg_conn.commit()
                finally:
                    stg_conn.close()
            finally:
                probe_conn.close()

            if db_path.exists():
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                backup_file = db_path.parent / f"wereview-pre-restore-{stamp}.db"
                cur_conn = sqlite3.connect(str(db_path), timeout=15)
                bak_conn = sqlite3.connect(str(backup_file), timeout=15)
                try:
                    try:
                        cur_conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    except sqlite3.DatabaseError:
                        pass
                    cur_conn.backup(bak_conn)
                    bak_conn.commit()
                finally:
                    bak_conn.close()
                    cur_conn.close()
                pre_backup_path = str(backup_file)
                _prune_pre_restore_backups(db_path.parent, keep=5)

            for sidecar_suffix in ("-wal", "-shm"):
                Path(f"{db_path}{sidecar_suffix}").unlink(missing_ok=True)
            assert staged_path is not None
            os.replace(staged_path, db_path)
            staged_path = None
            _INITIALIZED_FILES.pop(db_path, None)

        init_db(force=True)
        health = run_health_check()
        return {
            "restored": True,
            "preRestoreBackupPath": pre_backup_path,
            "health": health,
        }
    finally:
        tmp_path.unlink(missing_ok=True)
        if staged_path is not None:
            staged_path.unlink(missing_ok=True)


def _parse_iso_to_local_date(raw: str | None) -> str:
    """Convert an ISO timestamp (UTC or naive) into local YYYY-MM-DD, or empty string."""
    txt = str(raw or "").strip()
    if not txt:
        return ""
    try:
        if len(txt) == 10 and txt[4] == "-" and txt[7] == "-":
            date.fromisoformat(txt)
            return txt
        dt = datetime.fromisoformat(txt.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone().date().isoformat()
    except Exception:
        return ""


def _compute_date_streaks(sorted_dates: list[str], today: date) -> tuple[int, int]:
    """Return (current_streak_days, longest_streak_days) for sorted YYYY-MM-DD strings."""
    parsed: list[date] = []
    seen: set[date] = set()
    for s in sorted_dates:
        try:
            d = date.fromisoformat(s)
        except ValueError:
            continue
        if d <= today and d not in seen:
            seen.add(d)
            parsed.append(d)
    if not parsed:
        return 0, 0
    parsed.sort()

    longest = 1
    run = 1
    for i in range(1, len(parsed)):
        if (parsed[i] - parsed[i - 1]).days == 1:
            run += 1
            if run > longest:
                longest = run
        else:
            run = 1

    # Current streak counts if active today or yesterday
    anchor = today if today in seen else (today - timedelta(days=1) if (today - timedelta(days=1)) in seen else None)
    if anchor is None:
        return 0, longest
    cur = 0
    probe = anchor
    while probe in seen:
        cur += 1
        probe -= timedelta(days=1)
    return cur, longest


def _collect_historical_activity_dates(conn: sqlite3.Connection) -> set[str]:
    """Backfill active local dates from existing local tables for upgraded users."""
    dates: set[str] = set()
    queries = (
        "SELECT created_at AS ts FROM questions WHERE created_at != ''",
        "SELECT created_at AS ts FROM attempts WHERE created_at != ''",
        "SELECT created_at AS ts FROM quiz_sessions WHERE created_at != ''",
        "SELECT started_at AS ts FROM sync_runs WHERE started_at != ''",
        "SELECT created_at AS ts FROM ai_usage_logs WHERE created_at != ''",
    )
    for sql in queries:
        try:
            for row in conn.execute(sql).fetchall():
                d = _parse_iso_to_local_date(row["ts"])
                if d:
                    dates.add(d)
        except sqlite3.OperationalError:
            continue
    return dates


def record_app_activity(increment_launch: bool = False) -> None:
    """Record today's local active date in `app_meta` (backfilling history on first run)."""
    init_db()
    today_str = date.today().isoformat()
    with _connect() as conn:
        first_row = conn.execute("SELECT value FROM app_meta WHERE key = 'app_first_used_date'").fetchone()
        dates_row = conn.execute("SELECT value FROM app_meta WHERE key = 'app_active_dates_json'").fetchone()
        launch_row = conn.execute("SELECT value FROM app_meta WHERE key = 'app_launch_count'").fetchone()

        active_dates: set[str] = set()
        if dates_row and dates_row["value"]:
            loaded = _safe_json_loads(dates_row["value"], [])
            if isinstance(loaded, list):
                for item in loaded:
                    s = str(item or "").strip()
                    if s:
                        active_dates.add(s)
        else:
            active_dates.update(_collect_historical_activity_dates(conn))

        active_dates.add(today_str)
        sorted_dates = sorted(active_dates)

        first_used = str((first_row["value"] if first_row else "") or "").strip()
        earliest = sorted_dates[0] if sorted_dates else today_str
        if not first_used or earliest < first_used:
            first_used = earliest

        launch_count = 0
        if launch_row and launch_row["value"]:
            try:
                launch_count = int(launch_row["value"])
            except ValueError:
                launch_count = 0
        if increment_launch:
            launch_count += 1
        elif launch_count <= 0:
            launch_count = 1

        conn.execute(
            "INSERT INTO app_meta (key, value) VALUES ('app_first_used_date', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (first_used,),
        )
        conn.execute(
            "INSERT INTO app_meta (key, value) VALUES ('app_active_dates_json', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (json.dumps(sorted_dates, ensure_ascii=False),),
        )
        conn.execute(
            "INSERT INTO app_meta (key, value) VALUES ('app_launch_count', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (str(launch_count),),
        )


def get_app_usage_stats() -> dict[str, Any]:
    """Return software usage metrics (companion days, active days, streaks, launches, syncs)."""
    init_db()
    today = date.today()
    today_str = today.isoformat()
    with _connect() as conn:
        first_row = conn.execute("SELECT value FROM app_meta WHERE key = 'app_first_used_date'").fetchone()
        dates_row = conn.execute("SELECT value FROM app_meta WHERE key = 'app_active_dates_json'").fetchone()
        launch_row = conn.execute("SELECT value FROM app_meta WHERE key = 'app_launch_count'").fetchone()
        sync_row = conn.execute("SELECT COUNT(*) AS cnt FROM sync_runs").fetchone()
        book_row = conn.execute("SELECT COUNT(*) AS cnt FROM books WHERE in_notebooks = 1 OR in_shelf = 1").fetchone()
        note_row = conn.execute("SELECT COUNT(*) AS cnt FROM notes WHERE is_deleted = 0").fetchone()
        scheme_row = conn.execute("SELECT COUNT(*) AS cnt FROM quiz_schemes").fetchone()

        active_dates: set[str] = set()
        if dates_row and dates_row["value"]:
            loaded = _safe_json_loads(dates_row["value"], [])
            if isinstance(loaded, list):
                for item in loaded:
                    s = str(item or "").strip()
                    if s:
                        active_dates.add(s)
        else:
            active_dates.update(_collect_historical_activity_dates(conn))
        active_dates.add(today_str)
        sorted_dates = sorted(active_dates)

        first_used = str((first_row["value"] if first_row else "") or "").strip()
        if not first_used or (sorted_dates and sorted_dates[0] < first_used):
            first_used = sorted_dates[0] if sorted_dates else today_str

        try:
            first_dt = date.fromisoformat(first_used)
            companion_days = max(1, (today - first_dt).days + 1)
        except ValueError:
            first_used = today_str
            companion_days = 1

        cur_streak, longest_streak = _compute_date_streaks(sorted_dates, today)
        launch_count = 0
        if launch_row and launch_row["value"]:
            try:
                launch_count = int(launch_row["value"])
            except ValueError:
                launch_count = 0

    return {
        "firstUsedDate": first_used,
        "companionDays": companion_days,
        "activeDays": len(sorted_dates),
        "currentStreakDays": cur_streak,
        "longestStreakDays": longest_streak,
        "launchCount": max(1, launch_count),
        "syncCount": int((sync_row["cnt"] if sync_row else 0) or 0),
        "localBookCount": int((book_row["cnt"] if book_row else 0) or 0),
        "localNoteCount": int((note_row["cnt"] if note_row else 0) or 0),
        "schemeCount": int((scheme_row["cnt"] if scheme_row else 0) or 0),
    }


def run_health_check() -> dict[str, Any]:
    """Run SQLite integrity/FK checks, reconcile derived counters & FTS index, and return diagnostics."""
    init_db()
    with _connect() as conn:
        ver_row = conn.execute("PRAGMA user_version").fetchone()
        jm_row = conn.execute("PRAGMA journal_mode").fetchone()
        integ_row = conn.execute("PRAGMA quick_check").fetchone()
        fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()

        integrity_ok = bool(integ_row and str(integ_row[0]).lower() == "ok")
        foreign_keys_ok = len(fk_violations) == 0

        # Reconcile FTS index if needed
        fts_enabled = has_fts5_support(conn) and _table_exists(conn, "notes_fts")
        fts_rebuilt = False
        fts_count = 0
        active_notes_count = int(
            (
                conn.execute(
                    "SELECT COUNT(*) AS cnt FROM notes n JOIN books b ON n.book_id = b.book_id WHERE n.is_deleted = 0 AND b.in_notebooks = 1"
                ).fetchone()
                or {"cnt": 0}
            )["cnt"]
        )
        if fts_enabled:
            fts_count = int(
                (conn.execute("SELECT COUNT(*) AS cnt FROM notes_fts").fetchone() or {"cnt": 0})["cnt"]
            )
            if fts_count != active_notes_count:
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
                fts_count = active_notes_count
                fts_rebuilt = True

        # Propagate any un-synced reading metadata to questions & link missing question_notes
        from .reading import propagate_reading_changes_to_questions

        propagated = propagate_reading_changes_to_questions(conn)

        counts = {}
        for tbl in (
            "books",
            "chapters",
            "notes",
            "daily_reading_stats",
            "questions",
            "question_notes",
            "quiz_sessions",
            "quiz_schemes",
            "attempts",
            "appeals",
            "ai_usage_logs",
            "background_jobs",
        ):
            counts[tbl] = int(
                (conn.execute(f"SELECT COUNT(*) AS cnt FROM {tbl}").fetchone() or {"cnt": 0})["cnt"]
            )
        counts["activeNotes"] = int(
            (
                conn.execute("SELECT COUNT(*) AS cnt FROM notes WHERE is_deleted = 0").fetchone()
                or {"cnt": 0}
            )["cnt"]
        )
        counts["ftsIndexedNotes"] = fts_count

    return {
        "schemaVersion": int(ver_row[0]) if ver_row else SCHEMA_VERSION,
        "journalMode": str(jm_row[0]) if jm_row else "unknown",
        "ftsEnabled": fts_enabled,
        "ftsRebuilt": fts_rebuilt,
        "integrityOk": integrity_ok,
        "foreignKeysOk": foreign_keys_ok,
        "propagatedQuestions": propagated,
        "counts": counts,
        "recentSyncRuns": list_sync_runs(5),
        "dbPath": str(get_db_path()),
    }
