"""SQLite adapters implementing the application ports by delegating to `infrastructure.sqlite`."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from infrastructure import sqlite as db



class SqliteQuestionRepository:
    """Question bank, quiz sessions, attempts, favorites and appeals."""

    def insert_questions(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return db.insert_questions(items)

    def get_question(self, question_id: int) -> dict[str, Any] | None:
        return db.get_question(question_id)

    def get_pool_stats(self, scope: dict[str, Any] | None = None, allowed_choice_types: list[str] | None = None) -> dict[str, Any]:
        return db.get_pool_stats(scope, allowed_choice_types)

    def draw_pool_questions(self, scope: dict[str, Any] | None, sources: list[str], type_counts: dict[str, int], allowed_choice_types: list[str] | None = None) -> tuple[list[dict[str, Any]], dict[str, int]]:
        return db.draw_pool_questions(scope, sources, type_counts, allowed_choice_types)

    def record_attempt(self, question_id: int, session_id: str, user_answer: str, score: float, max_score: float, is_full_score: bool, is_partial: bool, grading_mode: str, feedback: dict[str, Any]) -> dict[str, Any]:
        return db.record_attempt(question_id, session_id, user_answer, score, max_score, is_full_score, is_partial, grading_mode, feedback)

    def set_favorite(self, question_id: int, is_favorite: bool) -> dict[str, Any]:
        return db.set_favorite(question_id, is_favorite)

    def create_appeal(self, question_id: int, kind: str, user_answer: str, user_message: str, ai_response: str) -> int:
        return db.create_appeal(question_id, kind, user_answer, user_message, ai_response)

    def resolve_appeal(self, appeal_id: int, question_id: int, accepted: bool, void_reason: str = '') -> dict[str, Any]:
        return db.resolve_appeal(appeal_id, question_id, accepted, void_reason)

    def get_study_stats(self) -> dict[str, Any]:
        return db.get_study_stats()

    def create_quiz_session(self, session_id: str, *, scheme_id: str = '', scheme_name: str = '', source_mode: str = 'book', scope: dict[str, Any] | None = None, difficulty: str = 'medium', total_questions: int = 0, is_mock: bool = False) -> dict[str, Any]:
        return db.create_quiz_session(session_id, scheme_id=scheme_id, scheme_name=scheme_name, source_mode=source_mode, scope=scope, difficulty=difficulty, total_questions=total_questions, is_mock=is_mock)

    def list_questions_for_export(self, *, book_id: str = '', pool: str = '', include_voided: bool = False, limit: int = 2000) -> list[dict[str, Any]]:
        return db.list_questions_for_export(book_id=book_id, pool=pool, include_voided=include_voided, limit=limit)

    def get_existing_stems_for_notes(self, note_keys: list[str] | None = None, book_ids: list[str] | None = None, limit: int = 80) -> list[str]:
        return db.get_existing_stems_for_notes(note_keys, book_ids, limit)


class SqliteSchemeRepository:
    """Quiz scheme (出题方案) persistence."""

    def list_quiz_schemes(self) -> dict[str, Any]:
        return db.list_quiz_schemes()

    def create_quiz_scheme(self, name: str, note: str = '', counts: dict[str, Any] | None = None, sources: list[str] | None = None, difficulty: str = 'medium', is_default: bool = False) -> dict[str, Any]:
        return db.create_quiz_scheme(name, note, counts, sources, difficulty, is_default)

    def update_quiz_scheme(self, scheme_id: str, name: str | None = None, note: str | None = None, counts: dict[str, Any] | None = None, sources: list[str] | None = None, difficulty: str | None = None, is_default: bool | None = None) -> dict[str, Any]:
        return db.update_quiz_scheme(scheme_id, name, note, counts, sources, difficulty, is_default)

    def set_default_quiz_scheme(self, scheme_id: str) -> dict[str, Any]:
        return db.set_default_quiz_scheme(scheme_id)

    def delete_quiz_scheme(self, scheme_id: str) -> dict[str, Any]:
        return db.delete_quiz_scheme(scheme_id)


class SqliteReadingRepository:
    """Local mirror of WeRead books, chapters, notes and reading stats."""

    def has_synced_reading_data(self) -> bool:
        return db.has_synced_reading_data()

    def is_book_notes_synced(self, book_id: str) -> bool:
        return db.is_book_notes_synced(book_id)

    def is_calendar_month_synced(self, year: int, month: int) -> bool:
        return db.is_calendar_month_synced(year, month)

    def get_reading_sync_status(self) -> dict[str, Any]:
        return db.get_reading_sync_status()

    def upsert_books_from_sync(self, notebooks_books: list[dict[str, Any]], shelf_books: list[dict[str, Any]] | None = None, period_read_times: dict[str, int] | None = None) -> dict[str, int]:
        return db.upsert_books_from_sync(notebooks_books, shelf_books, period_read_times)

    def update_book_read_time(self, book_id: str, seconds: int, source: str = 'total') -> None:
        return db.update_book_read_time(book_id, seconds, source)

    def get_books_needing_note_sync(self, force_full: bool = False, max_books: int | None = None) -> list[dict[str, Any]]:
        return db.get_books_needing_note_sync(force_full, max_books)

    def replace_book_chapters_and_notes(self, book_id: str, book_notes_data: dict[str, Any], last_note_sort: int | None = None, total_note_count: int | None = None) -> dict[str, int]:
        return db.replace_book_chapters_and_notes(book_id, book_notes_data, last_note_sort, total_note_count)

    def upsert_daily_reading_stats(self, year: int, month: int, days_map: dict[str, dict[str, Any]]) -> int:
        return db.upsert_daily_reading_stats(year, month, days_map)

    def clear_reading_cache(self) -> dict[str, Any]:
        return db.clear_reading_cache()

    def query_notebooks(self) -> dict[str, Any]:
        return db.query_notebooks()

    def query_book_notes(self, book_id: str) -> dict[str, Any]:
        return db.query_book_notes(book_id)

    def query_notes_by_date(self, start_date: str, end_date: str, all_notes: bool = False) -> dict[str, Any]:
        return db.query_notes_by_date(start_date, end_date, all_notes)

    def query_notes_by_topic(self, keyword: str = '', category: str = '') -> dict[str, Any]:
        return db.query_notes_by_topic(keyword, category)

    def query_reading_calendar(self, year: int, month: int) -> dict[str, Any]:
        return db.query_reading_calendar(year, month)

    def query_review_recommendation_inputs(self) -> dict[str, Any]:
        return db.query_review_recommendation_inputs()


class SqliteJobRepository:
    """Background job records."""

    def upsert_job(self, *, job_id: str, job_type: str, status: str, progress: float = 0.0, stage: str = '', detail: str = '', result: Any = None, error_code: str = '', error_message: str = '', started_at: str | None = None, finished_at: str | None = None) -> dict[str, Any]:
        return db.upsert_job(job_id=job_id, job_type=job_type, status=status, progress=progress, stage=stage, detail=detail, result=result, error_code=error_code, error_message=error_message, started_at=started_at, finished_at=finished_at)

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        return db.get_job(job_id)

    def list_jobs(self, limit: int = 30) -> list[dict[str, Any]]:
        return db.list_jobs(limit)

    def has_active_jobs(self) -> bool:
        return db.has_active_jobs()

    def fail_orphaned_jobs(self) -> int:
        return db.fail_orphaned_jobs()


class SqliteUsageRepository:
    """AI usage accounting and budget configuration."""

    def record_ai_usage(self, *, operation: str, model: str = '', provider_url: str = '', is_mock: bool = False, prompt_tokens: int = 0, completion_tokens: int = 0, total_tokens: int = 0, estimated_cost_usd: float = 0.0, duration_ms: int = 0, success: bool = True, error_code: str = '') -> int:
        return db.record_ai_usage(operation=operation, model=model, provider_url=provider_url, is_mock=is_mock, prompt_tokens=prompt_tokens, completion_tokens=completion_tokens, total_tokens=total_tokens, estimated_cost_usd=estimated_cost_usd, duration_ms=duration_ms, success=success, error_code=error_code)

    def get_today_ai_usage(self) -> dict[str, Any]:
        return db.get_today_ai_usage()

    def get_ai_budget_config(self) -> dict[str, Any]:
        return db.get_ai_budget_config()

    def set_ai_budget_config(self, *, daily_token_limit: int = 0, daily_cost_limit_usd: float = 0.0, daily_call_limit: int = 0) -> dict[str, Any]:
        return db.set_ai_budget_config(daily_token_limit=daily_token_limit, daily_cost_limit_usd=daily_cost_limit_usd, daily_call_limit=daily_call_limit)

    def get_ai_usage_summary(self, days: int = 30) -> dict[str, Any]:
        return db.get_ai_usage_summary(days)


class SqliteSystemRepository:
    """Storage lifecycle, key/value meta, sync run log, health, backup and restore."""

    schema_version = db.SCHEMA_VERSION

    def init_db(self, force: bool = False) -> Path:
        return db.init_db(force)

    def get_meta(self, key: str, default: str = '') -> str:
        return db.get_meta(key, default)

    def set_meta(self, key: str, value: str) -> None:
        return db.set_meta(key, value)

    def record_sync_run(self, *, mode: str = 'incremental', status: str = 'success', notebook_books: int = 0, books_checked: int = 0, books_synced: int = 0, books_skipped: int = 0, failed_books: int = 0, notes_upserted: int = 0, notes_soft_deleted: int = 0, calendar_days_written: int = 0, duration_ms: int = 0, error_message: str = '', started_at: str = '', finished_at: str = '') -> int:
        return db.record_sync_run(mode=mode, status=status, notebook_books=notebook_books, books_checked=books_checked, books_synced=books_synced, books_skipped=books_skipped, failed_books=failed_books, notes_upserted=notes_upserted, notes_soft_deleted=notes_soft_deleted, calendar_days_written=calendar_days_written, duration_ms=duration_ms, error_message=error_message, started_at=started_at, finished_at=finished_at)

    def run_health_check(self) -> dict[str, Any]:
        return db.run_health_check()

    def export_db_backup_bytes(self) -> bytes:
        return db.export_db_backup_bytes()

    def restore_db_from_bytes(self, raw_bytes: bytes) -> dict[str, Any]:
        return db.restore_db_from_bytes(raw_bytes)

    def get_db_path(self) -> Path:
        return db.get_db_path()

    def record_app_activity(self, increment_launch: bool = False) -> None:
        return db.record_app_activity(increment_launch)

    def get_app_usage_stats(self) -> dict[str, Any]:
        return db.get_app_usage_stats()


def build_repositories() -> dict[str, Any]:
    return {
        "questions": SqliteQuestionRepository(),
        "schemes": SqliteSchemeRepository(),
        "reading": SqliteReadingRepository(),
        "jobs": SqliteJobRepository(),
        "usage": SqliteUsageRepository(),
        "system": SqliteSystemRepository(),
    }
