"""Application ports (Protocols). Generated from the current `db` facade signatures; hand-edit freely.

The application layer depends only on these interfaces; `infrastructure/` provides implementations."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol


class QuestionRepository(Protocol):
    """Question bank, quiz sessions, attempts, favorites and appeals."""

    def insert_questions(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]: ...

    def get_question(self, question_id: int) -> dict[str, Any] | None: ...

    def get_pool_stats(self, scope: dict[str, Any] | None = None, allowed_choice_types: list[str] | None = None) -> dict[str, Any]: ...

    def draw_pool_questions(self, scope: dict[str, Any] | None, sources: list[str], type_counts: dict[str, int], allowed_choice_types: list[str] | None = None) -> tuple[list[dict[str, Any]], dict[str, int]]: ...

    def record_attempt(self, question_id: int, session_id: str, user_answer: str, score: float, max_score: float, is_full_score: bool, is_partial: bool, grading_mode: str, feedback: dict[str, Any]) -> dict[str, Any]: ...

    def set_favorite(self, question_id: int, is_favorite: bool) -> dict[str, Any]: ...

    def create_appeal(self, question_id: int, kind: str, user_answer: str, user_message: str, ai_response: str) -> int: ...

    def resolve_appeal(self, appeal_id: int, question_id: int, accepted: bool, void_reason: str = '') -> dict[str, Any]: ...

    def get_study_stats(self) -> dict[str, Any]: ...

    def create_quiz_session(self, session_id: str, *, scheme_id: str = '', scheme_name: str = '', source_mode: str = 'book', scope: dict[str, Any] | None = None, difficulty: str = 'medium', total_questions: int = 0, is_mock: bool = False) -> dict[str, Any]: ...

    def list_questions_for_export(self, *, book_id: str = '', pool: str = '', include_voided: bool = False, limit: int = 2000) -> list[dict[str, Any]]: ...

    def get_existing_stems_for_notes(self, note_keys: list[str] | None = None, book_ids: list[str] | None = None, limit: int = 80) -> list[str]: ...


class SchemeRepository(Protocol):
    """Quiz scheme (出题方案) persistence."""

    def list_quiz_schemes(self) -> dict[str, Any]: ...

    def create_quiz_scheme(self, name: str, note: str = '', counts: dict[str, Any] | None = None, sources: list[str] | None = None, difficulty: str = 'medium', is_default: bool = False) -> dict[str, Any]: ...

    def update_quiz_scheme(self, scheme_id: str, name: str | None = None, note: str | None = None, counts: dict[str, Any] | None = None, sources: list[str] | None = None, difficulty: str | None = None, is_default: bool | None = None) -> dict[str, Any]: ...

    def set_default_quiz_scheme(self, scheme_id: str) -> dict[str, Any]: ...

    def delete_quiz_scheme(self, scheme_id: str) -> dict[str, Any]: ...


class ReadingRepository(Protocol):
    """Local mirror of WeRead books, chapters, notes and reading stats."""

    def has_synced_reading_data(self) -> bool: ...

    def is_book_notes_synced(self, book_id: str) -> bool: ...

    def is_calendar_month_synced(self, year: int, month: int) -> bool: ...

    def get_reading_sync_status(self) -> dict[str, Any]: ...

    def upsert_books_from_sync(self, notebooks_books: list[dict[str, Any]], shelf_books: list[dict[str, Any]] | None = None, period_read_times: dict[str, int] | None = None) -> dict[str, int]: ...

    def update_book_read_time(self, book_id: str, seconds: int, source: str = 'total') -> None: ...

    def get_books_needing_note_sync(self, force_full: bool = False, max_books: int | None = None) -> list[dict[str, Any]]: ...

    def replace_book_chapters_and_notes(self, book_id: str, book_notes_data: dict[str, Any], last_note_sort: int | None = None, total_note_count: int | None = None) -> dict[str, int]: ...

    def upsert_daily_reading_stats(self, year: int, month: int, days_map: dict[str, dict[str, Any]]) -> int: ...

    def clear_reading_cache(self) -> dict[str, Any]: ...

    def query_notebooks(self) -> dict[str, Any]: ...

    def query_book_notes(self, book_id: str) -> dict[str, Any]: ...

    def query_notes_by_date(self, start_date: str, end_date: str, all_notes: bool = False) -> dict[str, Any]: ...

    def query_notes_by_topic(self, keyword: str = '', category: str = '') -> dict[str, Any]: ...

    def query_reading_calendar(self, year: int, month: int) -> dict[str, Any]: ...


class JobRepository(Protocol):
    """Background job records."""

    def upsert_job(self, *, job_id: str, job_type: str, status: str, progress: float = 0.0, stage: str = '', detail: str = '', result: Any = None, error_code: str = '', error_message: str = '', started_at: str | None = None, finished_at: str | None = None) -> dict[str, Any]: ...

    def get_job(self, job_id: str) -> dict[str, Any] | None: ...

    def list_jobs(self, limit: int = 30) -> list[dict[str, Any]]: ...

    def has_active_jobs(self) -> bool: ...

    def fail_orphaned_jobs(self) -> int: ...


class UsageRepository(Protocol):
    """AI usage accounting and budget configuration."""

    def record_ai_usage(self, *, operation: str, model: str = '', provider_url: str = '', is_mock: bool = False, prompt_tokens: int = 0, completion_tokens: int = 0, total_tokens: int = 0, estimated_cost_usd: float = 0.0, duration_ms: int = 0, success: bool = True, error_code: str = '') -> int: ...

    def get_today_ai_usage(self) -> dict[str, Any]: ...

    def get_ai_budget_config(self) -> dict[str, Any]: ...

    def set_ai_budget_config(self, *, daily_token_limit: int = 0, daily_cost_limit_usd: float = 0.0, daily_call_limit: int = 0) -> dict[str, Any]: ...

    def get_ai_usage_summary(self, days: int = 30) -> dict[str, Any]: ...


class SystemRepository(Protocol):
    """Storage lifecycle, key/value meta, sync run log, health, backup and restore."""

    schema_version: int

    def init_db(self, force: bool = False) -> Path: ...

    def get_meta(self, key: str, default: str = '') -> str: ...

    def set_meta(self, key: str, value: str) -> None: ...

    def record_sync_run(self, *, mode: str = 'incremental', status: str = 'success', notebook_books: int = 0, books_checked: int = 0, books_synced: int = 0, books_skipped: int = 0, failed_books: int = 0, notes_upserted: int = 0, notes_soft_deleted: int = 0, calendar_days_written: int = 0, duration_ms: int = 0, error_message: str = '', started_at: str = '', finished_at: str = '') -> int: ...

    def run_health_check(self) -> dict[str, Any]: ...

    def export_db_backup_bytes(self) -> bytes: ...

    def restore_db_from_bytes(self, raw_bytes: bytes) -> dict[str, Any]: ...

    def get_db_path(self) -> Path: ...

    def record_app_activity(self, increment_launch: bool = False) -> None: ...

    def get_app_usage_stats(self) -> dict[str, Any]: ...




class SecretStore(Protocol):
    """Secure storage for API keys (macOS Keychain or in-memory fallback)."""

    def get_secret(self, account: str) -> str: ...

    def get_secrets_status(self) -> dict[str, Any]: ...

    def save_secrets(self, *args: Any, **kwargs: Any) -> dict[str, Any]: ...

    def clear_secrets(self, targets: list[str] | None = None) -> dict[str, Any]: ...


class WeReadGateway(Protocol):
    """Remote WeRead Agent API (notebooks, highlights, reviews, calendar, stats)."""

    sync_overview_workers: int
    sync_book_notes_workers: int
    sync_readtime_workers: int

    def call_gateway(self, api_key: str, path: str, *args: Any, **kwargs: Any) -> dict[str, Any]: ...

    def fetch_notebooks(self, api_key: str, *args: Any, **kwargs: Any) -> dict[str, Any]: ...

    def fetch_book_notes(self, api_key: str, book_id: str, *args: Any, **kwargs: Any) -> dict[str, Any]: ...

    def fetch_reading_calendar(self, api_key: str, year: int, month: int, *args: Any, **kwargs: Any) -> dict[str, Any]: ...

    def fetch_reading_stats_overview(self, api_key: str, **kwargs: Any) -> dict[str, Any]: ...

    def parse_reading_calendar_data(self, data: dict[str, Any], year: int, month: int) -> dict[str, Any]: ...

    def fetch_book_recommendations(self, api_key: str, **kwargs: Any) -> dict[str, Any]: ...

    def fetch_similar_books(self, api_key: str, book_id: str, **kwargs: Any) -> dict[str, Any]: ...

    def test_connection(self, api_key: str) -> dict[str, Any]: ...

    def get_skill_version(self) -> str: ...

    def set_skill_version(self, version: str) -> str: ...


class HttpError(Exception):
    """Transport-level failure (connection, timeout, ...) raised by `HttpClient`."""


class HttpConnectionError(HttpError):
    """Timeout / connection failure; callers may retry."""


class HttpResponse(Protocol):
    status_code: int
    headers: Any
    ok: bool
    content: bytes

    def json(self) -> Any: ...


class HttpClient(Protocol):
    """Minimal outbound HTTP port used for update feeds and skills downloads."""

    def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        timeout: float = 15,
        allow_redirects: bool = False,
    ) -> HttpResponse: ...

    def post_json(
        self,
        url: str,
        *,
        json: dict[str, Any],
        headers: dict[str, str] | None = None,
        timeout: float = 90,
    ) -> HttpResponse: ...

class Ports(Protocol):
    """Aggregate of every port the application layer may use (see `application.context`)."""

    questions: QuestionRepository
    schemes: SchemeRepository
    reading: ReadingRepository
    jobs: JobRepository
    usage: UsageRepository
    system: SystemRepository
    secrets: SecretStore
    weread: WeReadGateway
    http: HttpClient
