"""Endpoint handlers (HTTP -> use cases) and route tables."""

from __future__ import annotations

from datetime import datetime
import base64
from http import HTTPStatus
from typing import Any, Callable
from app_logging import export_log_bytes, read_recent_logs
from domain.errors import AuthMissingError, ValidationError
from services import (
    scheme_service,
    settings_service,
    system_service,
    export_service,
    grading_service,
    job_service,
    quiz_service,
    reading_service,
    stats_service,
    sync_service,
    update_service,
    weread_skill_service,
)
from version import APP_VERSION
from .common import STATIC_DIR
from .security import AUTH_TOKEN_PLACEHOLDER


class EndpointsMixin:
    """JSON API endpoint handlers and declarative route tables."""

    def _get_index(self, _qs: dict[str, list[str]]) -> None:
        index_path = (STATIC_DIR / "index.html").resolve()
        if not index_path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
            return
        html_text = index_path.read_text(encoding="utf-8")
        token = str(getattr(self.server, "auth_token", "") or "")
        rendered = html_text.replace(AUTH_TOKEN_PLACEHOLDER, token, 1)
        self._send_bytes(HTTPStatus.OK, rendered.encode("utf-8"), "text/html; charset=utf-8")

    def _get_health(self, _qs: dict[str, list[str]]) -> None:
        self._send_ok({"status": "ready", "version": APP_VERSION})

    def _get_config_status(self, _qs: dict[str, list[str]]) -> None:
        self._send_ok(settings_service.get_config_status())

    def _get_secrets_status(self, _qs: dict[str, list[str]]) -> None:
        self._send_ok(settings_service.get_secrets_status())

    def _get_jobs(self, qs: dict[str, list[str]]) -> None:
        raw_lim = (qs.get("limit") or ["30"])[0]
        try:
            lim = int(raw_lim)
        except ValueError:
            lim = 30
        self._send_ok({"jobs": job_service.list_jobs(limit=lim)})

    def _get_schemes(self, _qs: dict[str, list[str]]) -> None:
        self._send_ok(scheme_service.list_schemes())

    def _get_reading_sync_status(self, _qs: dict[str, list[str]]) -> None:
        self._send_ok(system_service.get_reading_sync_status())

    def _get_db_health(self, _qs: dict[str, list[str]]) -> None:
        self._send_ok(system_service.get_db_health())

    def _get_db_backup(self, _qs: dict[str, list[str]]) -> None:
        raw_bytes = system_service.export_backup()
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self._send_bytes(
            HTTPStatus.OK,
            raw_bytes,
            "application/octet-stream",
            disposition=f'attachment; filename="readview-backup-{stamp}.db"',
        )

    def _get_logs(self, qs: dict[str, list[str]]) -> None:
        raw_lines = (qs.get("lines") or ["200"])[0]
        try:
            n = int(raw_lines)
        except ValueError:
            n = 200
        self._send_ok(read_recent_logs(n))

    def _get_logs_export(self, _qs: dict[str, list[str]]) -> None:
        raw_bytes = export_log_bytes()
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self._send_bytes(
            HTTPStatus.OK,
            raw_bytes,
            "text/plain; charset=utf-8",
            disposition=f'attachment; filename="readview-logs-{stamp}.log"',
        )

    def _get_ai_usage(self, qs: dict[str, list[str]]) -> None:
        raw_days = (qs.get("days") or ["30"])[0]
        try:
            days = int(raw_days)
        except ValueError:
            days = 30
        self._send_ok(system_service.get_ai_usage_summary(days))

    def _get_export_questions(self, qs: dict[str, list[str]]) -> None:
        fmt = (qs.get("format") or ["json"])[0]
        book_id = (qs.get("bookId") or [""])[0]
        pool = (qs.get("pool") or [""])[0]
        include_voided = ((qs.get("includeVoided") or ["0"])[0]).lower() in ("1", "true", "yes")
        raw_bytes, ctype, filename = export_service.export_questions(
            fmt,
            book_id=book_id,
            pool=pool,
            include_voided=include_voided,
        )
        self._send_bytes(
            HTTPStatus.OK,
            raw_bytes,
            ctype,
            disposition=f'attachment; filename="{filename}"',
        )

    def _get_app_version(self, _qs: dict[str, list[str]]) -> None:
        self._send_ok(update_service.get_version_info())

    # ── POST route handlers ───────────────────────────────────────────────

    def _post_weread_test_connection(self, body: dict[str, Any]) -> None:
        self._send_ok(settings_service.test_weread_connection(body))

    def _post_weread_skills_update(self, _body: dict[str, Any]) -> None:
        self._send_ok(weread_skill_service.update_weread_skills())

    def _post_ai_test_connection(self, body: dict[str, Any]) -> None:
        self._send_ok(settings_service.test_ai_connection(body))

    def _post_ai_budget(self, body: dict[str, Any]) -> None:
        self._send_ok(system_service.set_ai_budget(body))

    def _post_reading_sync(self, body: dict[str, Any]) -> None:
        api_key = settings_service.resolve_weread_key(body)
        if not api_key:
            raise AuthMissingError("请先配置微信读书 WEREAD_API_KEY，或开启“使用本机环境变量”。")
        force_full = bool(body.get("forceFull"))
        cal_year = int(body["year"]) if body.get("year") else None
        cal_month = int(body["month"]) if body.get("month") else None
        self._send_ok(
            sync_service.sync_reading_data(
                api_key,
                force_full=force_full,
                calendar_year=cal_year,
                calendar_month=cal_month,
            )
        )

    def _post_reading_clear_cache(self, _body: dict[str, Any]) -> None:
        self._send_ok(reading_service.clear_reading_cache())

    def _post_weread_notebooks(self, body: dict[str, Any]) -> None:
        self._send_ok(
            reading_service.get_notebooks(
                api_key=settings_service.resolve_weread_key(body),
                force_refresh=bool(body.get("forceRefresh")),
            )
        )

    def _post_weread_book_notes(self, body: dict[str, Any]) -> None:
        self._send_ok(
            reading_service.get_book_notes(
                book_id=str(body.get("bookId") or ""),
                api_key=settings_service.resolve_weread_key(body),
                force_refresh=bool(body.get("forceRefresh")),
            )
        )

    def _post_weread_reading_calendar(self, body: dict[str, Any]) -> None:
        self._send_ok(
            reading_service.get_reading_calendar(
                year=int(body["year"]) if body.get("year") else None,
                month=int(body["month"]) if body.get("month") else None,
                api_key=settings_service.resolve_weread_key(body),
                force_refresh=bool(body.get("forceRefresh")),
            )
        )

    def _post_stats_overview(self, body: dict[str, Any]) -> None:
        self._send_ok(
            stats_service.get_stats_overview(
                api_key=settings_service.resolve_weread_key(body),
                mode=str(body.get("mode") or "monthly"),
                year=int(body["year"]) if body.get("year") else None,
                month=int(body["month"]) if body.get("month") else None,
            )
        )

    def _post_weread_notes_by_topic(self, body: dict[str, Any]) -> None:
        self._send_ok(
            reading_service.get_notes_by_topic(
                keyword=str(body.get("keyword") or ""),
                category=str(body.get("category") or ""),
                api_key=settings_service.resolve_weread_key(body),
                force_refresh=bool(body.get("forceRefresh")),
            )
        )

    def _post_weread_notes_by_date(self, body: dict[str, Any]) -> None:
        self._send_ok(
            reading_service.get_notes_by_date(
                start_date=body.get("startDate"),
                end_date=body.get("endDate"),
                all_notes=bool(body.get("allNotes")),
                api_key=settings_service.resolve_weread_key(body),
                force_refresh=bool(body.get("forceRefresh")),
            )
        )

    def _post_review_recommendations(self, body: dict[str, Any]) -> None:
        self._send_ok(
            reading_service.get_review_recommendations(
                api_key=settings_service.resolve_weread_key(body),
                force_refresh=bool(body.get("forceRefresh")),
            )
        )

    def _post_weread_recommend(self, body: dict[str, Any]) -> None:
        self._send_ok(
            reading_service.get_book_recommendations(
                api_key=settings_service.resolve_weread_key(body),
                context=str(body.get("context") or ""),
                count=int(body.get("count") or 12),
                max_idx=int(body.get("maxIdx") or 0),
            )
        )

    def _post_weread_similar(self, body: dict[str, Any]) -> None:
        self._send_ok(
            reading_service.get_similar_books(
                book_id=str(body.get("bookId") or ""),
                api_key=settings_service.resolve_weread_key(body),
                context=str(body.get("context") or ""),
                count=int(body.get("count") or 12),
                max_idx=int(body.get("maxIdx") or 0),
                session_id=str(body.get("sessionId") or ""),
            )
        )

    def _post_weread_search(self, body: dict[str, Any]) -> None:
        raw_scope = body.get("scope")
        try:
            scope_val = int(raw_scope) if raw_scope is not None else 10
        except (TypeError, ValueError):
            scope_val = 10
        raw_count = body.get("count")
        count_val = int(raw_count) if raw_count not in (None, "") else None
        self._send_ok(
            reading_service.search_store(
                api_key=settings_service.resolve_weread_key(body),
                keyword=str(body.get("keyword") or ""),
                scope=scope_val,
                context=str(body.get("context") or ""),
                max_idx=int(body.get("maxIdx") or 0),
                count=count_val,
            )
        )

    def _post_weread_book_info(self, body: dict[str, Any]) -> None:
        self._send_ok(
            reading_service.get_book_info(
                api_key=settings_service.resolve_weread_key(body),
                book_id=str(body.get("bookId") or ""),
            )
        )

    def _post_ai_generate_questions(self, body: dict[str, Any]) -> None:
        self._send_ok(
            quiz_service.generate_simple_quiz(
                book=body.get("book") or {},
                notes=body.get("notes") or [],
                count=int(body.get("count") or 5),
                question_style=str(body.get("questionStyle") or "mixed"),
                difficulty=str(body.get("difficulty") or "medium"),
                ai_config=settings_service.resolve_ai_config(body),
                mock_mode=bool(body.get("mockMode")),
            )
        )

    def _post_ai_grade_answer(self, body: dict[str, Any]) -> None:
        self._send_ok(
            grading_service.grade_simple_answer(
                book=body.get("book") or {},
                question=body.get("question") or {},
                user_answer=str(body.get("userAnswer") or ""),
                ai_config=settings_service.resolve_ai_config(body),
                mock_mode=bool(body.get("mockMode")),
            )
        )

    def _post_questions_pool_stats(self, body: dict[str, Any]) -> None:
        self._send_ok(
            quiz_service.get_pool_stats_for_scope(
                scope=body.get("scope") or {},
                allowed_choice_types=body.get("allowedChoiceTypes") or ["single_choice"],
            )
        )

    def _post_quiz_assemble(self, body: dict[str, Any]) -> None:
        self._send_ok(
            quiz_service.assemble_quiz(
                body=body,
                ai_config=settings_service.resolve_ai_config(body),
                mock_mode=bool(body.get("mockMode")),
            )
        )

    def _post_questions_submit_answer(self, body: dict[str, Any]) -> None:
        self._send_ok(
            grading_service.submit_answer(
                question_id=int(body.get("questionId") or 0),
                session_id=str(body.get("sessionId") or ""),
                user_answer=str(body.get("userAnswer") or ""),
                ai_config=settings_service.resolve_ai_config(body),
                mock_mode=bool(body.get("mockMode")),
            )
        )

    def _post_questions_favorite(self, body: dict[str, Any]) -> None:
        self._send_ok(
            grading_service.toggle_favorite(
                question_id=int(body.get("questionId") or 0),
                is_favorite=bool(body.get("isFavorite")),
            )
        )

    def _post_questions_clarify(self, body: dict[str, Any]) -> None:
        self._send_ok(
            grading_service.clarify_question(
                question_id=int(body.get("questionId") or 0),
                user_answer=str(body.get("userAnswer") or ""),
                ai_config=settings_service.resolve_ai_config(body),
                mock_mode=bool(body.get("mockMode")),
            )
        )

    def _post_questions_appeal(self, body: dict[str, Any]) -> None:
        self._send_ok(
            grading_service.submit_appeal(
                question_id=int(body.get("questionId") or 0),
                user_answer=str(body.get("userAnswer") or ""),
                user_message=str(body.get("message") or ""),
                ai_config=settings_service.resolve_ai_config(body),
                mock_mode=bool(body.get("mockMode")),
            )
        )

    def _post_questions_appeal_resolve(self, body: dict[str, Any]) -> None:
        self._send_ok(
            grading_service.resolve_appeal(
                appeal_id=int(body.get("appealId") or 0),
                question_id=int(body.get("questionId") or 0),
                accepted=bool(body.get("accepted")),
                void_reason=str(body.get("voidReason") or ""),
            )
        )

    def _post_schemes_create(self, body: dict[str, Any]) -> None:
        self._send_ok(scheme_service.create_scheme(body))

    def _post_schemes_update(self, body: dict[str, Any]) -> None:
        self._send_ok(scheme_service.update_scheme(body))

    def _post_schemes_set_default(self, body: dict[str, Any]) -> None:
        self._send_ok(scheme_service.set_default_scheme(body))

    def _post_schemes_delete(self, body: dict[str, Any]) -> None:
        self._send_ok(scheme_service.delete_scheme(body))

    def _post_secrets_save(self, body: dict[str, Any]) -> None:
        self._send_ok(settings_service.save_secrets(body))

    def _post_secrets_clear(self, body: dict[str, Any]) -> None:
        self._send_ok(settings_service.clear_secrets(body))

    def _post_jobs_sync(self, body: dict[str, Any]) -> None:
        api_key = settings_service.resolve_weread_key(body)
        if not api_key:
            raise AuthMissingError("请先配置微信读书 WEREAD_API_KEY，或开启“使用本机环境变量”。")
        job = job_service.submit_sync_job(
            api_key=api_key,
            force_full=bool(body.get("forceFull")),
            calendar_year=int(body["year"]) if body.get("year") else None,
            calendar_month=int(body["month"]) if body.get("month") else None,
        )
        self._send_ok(job)

    def _post_jobs_assemble(self, body: dict[str, Any]) -> None:
        job = job_service.submit_assemble_job(
            body=body,
            ai_config=settings_service.resolve_ai_config(body),
            mock_mode=bool(body.get("mockMode")),
        )
        self._send_ok(job)

    def _post_import_questions(self, body: dict[str, Any]) -> None:
        self._send_ok(export_service.import_questions_json(body))

    def _post_db_restore_json(self, body: dict[str, Any]) -> None:
        system_service.ensure_restore_allowed()
        confirm_hdr = (self.headers.get("X-ReadView-Confirm") or "").strip().lower()
        if body.get("confirm") is not True and confirm_hdr != "restore":
            raise ValidationError("恢复数据库需要显式确认（X-ReadView-Confirm: restore 或 confirm=true）。")
        raw_b64 = str(body.get("dbBase64") or "").strip()
        if not raw_b64:
            raise ValidationError("请上传有效的 SQLite .db 备份文件。")
        if "," in raw_b64 and raw_b64.startswith("data:"):
            raw_b64 = raw_b64.split(",", 1)[1]
        try:
            raw_bytes = base64.b64decode(raw_b64, validate=True)
        except Exception as exc:
            raise ValidationError("备份文件 Base64 解码失败。") from exc
        self._send_ok(system_service.restore_database(raw_bytes))

    def _post_app_check_update(self, _body: dict[str, Any]) -> None:
        self._send_ok(update_service.check_for_updates())

    # ── Declarative dispatch tables ───────────────────────────────────────

    GET_ROUTES: dict[str, Callable[[Any, dict[str, list[str]]], None]] = {
        "/": _get_index,
        "/api/health": _get_health,
        "/api/config/status": _get_config_status,
        "/api/secrets/status": _get_secrets_status,
        "/api/jobs": _get_jobs,
        "/api/schemes": _get_schemes,
        "/api/reading/sync-status": _get_reading_sync_status,
        "/api/db/health": _get_db_health,
        "/api/db/backup": _get_db_backup,
        "/api/logs": _get_logs,
        "/api/logs/export": _get_logs_export,
        "/api/ai/usage": _get_ai_usage,
        "/api/export/questions": _get_export_questions,
        "/api/app/version": _get_app_version,
    }

    POST_ROUTES: dict[str, Callable[[Any, dict[str, Any]], None]] = {
        "/api/secrets/save": _post_secrets_save,
        "/api/secrets/clear": _post_secrets_clear,
        "/api/jobs/sync": _post_jobs_sync,
        "/api/jobs/assemble": _post_jobs_assemble,
        "/api/import/questions": _post_import_questions,
        "/api/db/restore": _post_db_restore_json,
        "/api/app/check-update": _post_app_check_update,
        "/api/weread/test-connection": _post_weread_test_connection,
        "/api/weread/skills/update": _post_weread_skills_update,
        "/api/ai/test-connection": _post_ai_test_connection,
        "/api/ai/budget": _post_ai_budget,
        "/api/reading/sync": _post_reading_sync,
        "/api/reading/clear-cache": _post_reading_clear_cache,
        "/api/weread/notebooks": _post_weread_notebooks,
        "/api/weread/book-notes": _post_weread_book_notes,
        "/api/weread/reading-calendar": _post_weread_reading_calendar,
        "/api/stats/overview": _post_stats_overview,
        "/api/weread/notes-by-topic": _post_weread_notes_by_topic,
        "/api/weread/notes-by-date": _post_weread_notes_by_date,
        "/api/review/recommendations": _post_review_recommendations,
        "/api/weread/recommend": _post_weread_recommend,
        "/api/weread/similar": _post_weread_similar,
        "/api/weread/search": _post_weread_search,
        "/api/weread/book-info": _post_weread_book_info,
        "/api/ai/generate-questions": _post_ai_generate_questions,
        "/api/ai/grade-answer": _post_ai_grade_answer,
        "/api/questions/pool-stats": _post_questions_pool_stats,
        "/api/quiz/assemble": _post_quiz_assemble,
        "/api/questions/submit-answer": _post_questions_submit_answer,
        "/api/questions/favorite": _post_questions_favorite,
        "/api/questions/clarify": _post_questions_clarify,
        "/api/questions/appeal": _post_questions_appeal,
        "/api/questions/appeal/resolve": _post_questions_appeal_resolve,
        "/api/schemes": _post_schemes_create,
        "/api/schemes/update": _post_schemes_update,
        "/api/schemes/set-default": _post_schemes_set_default,
        "/api/schemes/delete": _post_schemes_delete,
    }

    # ── HTTP method dispatchers ───────────────────────────────────────────
