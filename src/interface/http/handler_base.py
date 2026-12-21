"""Base HTTP handler: trust-boundary checks, response helpers, static serving, route dispatch."""

from __future__ import annotations

import hmac
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
import json
import mimetypes
import os
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse
from domain.errors import (
    WeReadError,
    AppError,
    ForbiddenError,
    UnauthorizedError,
    ValidationError,
    error_payload,
)
from services import system_service, job_service
from version import APP_VERSION
from .common import STATIC_DIR, CONTENT_TYPES, logger
from .security import ALLOWED_LOCAL_HOSTS, _parse_host_header


class ApiHandlerBase(BaseHTTPRequestHandler):
    """HTTP request handler serving static assets and declarative JSON API routes."""

    server_version = f"WeReview/{APP_VERSION}"
    timeout = 30

    def log_message(self, format: str, *args: Any) -> None:
        """Route HTTP access logs cleanly to app_logging without leaking payloads."""
        if os.environ.get("WEREVIEW_QUIET") == "1":
            return
        logger.debug("HTTP %s - %s", self.address_string(), format % args)

    # ── Trust-boundary checks ─────────────────────────────────────────────

    def _validate_host(self) -> None:
        raw_host = self.headers.get("Host") or ""
        hostname = _parse_host_header(raw_host)
        if hostname not in ALLOWED_LOCAL_HOSTS:
            raise ForbiddenError(f"非法的本地 Host 请求头：{raw_host or '(empty)'}")

    def _validate_origin(self) -> None:
        raw_origin = (self.headers.get("Origin") or "").strip()
        if not raw_origin:
            return
        parsed = urlparse(raw_origin)
        origin_host = (parsed.hostname or "").lower()
        server_port = int(getattr(self.server, "server_port", 0) or 0)
        origin_port = parsed.port
        if parsed.scheme != "http" or origin_host not in ALLOWED_LOCAL_HOSTS:
            raise ForbiddenError(f"跨站 Origin 被拒绝：{raw_origin}")
        if server_port and origin_port is not None and origin_port != server_port:
            raise ForbiddenError(f"跨端口 Origin 被拒绝：{raw_origin}")

    def _validate_auth_token(self) -> None:
        expected = str(getattr(self.server, "auth_token", "") or "")
        provided = str(self.headers.get("X-WeReview-Token") or "").strip()
        if not expected or not hmac.compare_digest(provided, expected):
            raise UnauthorizedError("缺少或无效的本地访问令牌 (X-WeReview-Token)。")

    def _enforce_api_security(self, path: str) -> None:
        self._validate_host()
        self._validate_origin()
        if path != "/api/health":
            self._validate_auth_token()

    # ── Response helpers ──────────────────────────────────────────────────

    def _send_bytes(
        self,
        status: int,
        data: bytes,
        content_type: str,
        *,
        disposition: str = "",
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        if disposition:
            self.send_header("Content-Disposition", disposition)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, raw, "application/json; charset=utf-8")

    def _send_ok(self, data: Any = None) -> None:
        self._send_json(HTTPStatus.OK, {"ok": True, "data": data})

    def _send_error_json(
        self,
        status: int,
        message: str,
        *,
        code: str = "BAD_REQUEST",
        upgrade_info: dict[str, Any] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        merged_extra = dict(extra or {})
        if upgrade_info is not None:
            merged_extra["upgrade_info"] = upgrade_info
        payload = error_payload(code, message, extra=merged_extra or None)
        self._send_json(status, payload)

    def _handle_exception(self, path: str, exc: Exception) -> None:
        if isinstance(exc, AppError):
            logger.warning("API %s AppError [%s]: %s", path, exc.code, exc.message)
            self._send_error_json(
                exc.http_status,
                exc.message,
                code=exc.code,
                extra=exc.details,
            )
            return
        if isinstance(exc, ValueError):
            logger.warning("API %s ValueError: %s", path, exc)
            self._send_error_json(
                HTTPStatus.BAD_REQUEST,
                str(exc),
                code="VALIDATION_ERROR",
            )
            return
        if isinstance(exc, WeReadError):
            status = (
                HTTPStatus.BAD_GATEWAY if exc.errcode is None else HTTPStatus.BAD_REQUEST
            )
            logger.warning("API %s WeReadError: %s", path, exc.message)
            self._send_error_json(
                status,
                exc.message,
                code="WEREAD_ERROR",
                upgrade_info=exc.upgrade_info,
            )
            return
        logger.exception("API %s unhandled error", path)
        self._send_error_json(
            HTTPStatus.INTERNAL_SERVER_ERROR,
            f"服务内部错误：{exc}",
            code="INTERNAL_ERROR",
        )

    def _read_json_body(self) -> dict[str, Any]:
        length_header = self.headers.get("Content-Length") or "0"
        try:
            length = int(length_header)
        except ValueError as exc:
            raise ValidationError("Invalid Content-Length") from exc
        if length <= 0:
            return {}
        if length > 15 * 1024 * 1024:
            raise ValidationError("请求体过大")
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise ValidationError("请求体不是合法的 JSON") from exc
        if not isinstance(data, dict):
            raise ValidationError("请求体必须是 JSON 对象")
        return data

    def _serve_static(self, rel_path: str) -> None:
        if "\x00" in rel_path:
            self.send_error(HTTPStatus.FORBIDDEN, "Forbidden")
            return
        candidate = (STATIC_DIR / rel_path.lstrip("/")).resolve()
        try:
            candidate.relative_to(STATIC_DIR)
        except ValueError:
            self.send_error(HTTPStatus.FORBIDDEN, "Forbidden")
            return

        if not candidate.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
            return

        suffix = candidate.suffix.lower()
        content_type = (
            CONTENT_TYPES.get(suffix)
            or mimetypes.guess_type(str(candidate))[0]
            or "application/octet-stream"
        )
        self._send_bytes(HTTPStatus.OK, candidate.read_bytes(), content_type)

    # ── GET route handlers ────────────────────────────────────────────────

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        qs = parse_qs(parsed.query)

        try:
            self._validate_host()
        except Exception as exc:
            self._handle_exception(path, exc)
            return

        if path.startswith("/static/"):
            rel = path[len("/static/"):]
            if not rel or ".." in rel.split("/"):
                self.send_error(HTTPStatus.FORBIDDEN, "Forbidden")
                return
            self._serve_static(rel)
            return

        if path.startswith("/api/"):
            try:
                self._enforce_api_security(path)
            except Exception as exc:
                self._handle_exception(path, exc)
                return

        if path.startswith("/api/jobs/"):
            job_id = path[len("/api/jobs/"):].strip("/")
            if not job_id or "/" in job_id:
                self._send_error_json(HTTPStatus.NOT_FOUND, "后台任务不存在", code="NOT_FOUND")
                return
            try:
                self._send_ok(job_service.get_job(job_id))
            except Exception as exc:
                self._handle_exception(path, exc)
            return

        handler = self.GET_ROUTES.get(path)
        if handler is None:
            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
            return

        try:
            handler(self, qs)
        except Exception as exc:
            self._handle_exception(path, exc)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)

        try:
            self._enforce_api_security(path)
        except Exception as exc:
            self._handle_exception(path, exc)
            return

        if path.startswith("/api/jobs/") and path.endswith("/cancel"):
            job_id = path[len("/api/jobs/"):-len("/cancel")].strip("/")
            if not job_id or "/" in job_id:
                self._send_error_json(HTTPStatus.NOT_FOUND, "后台任务不存在", code="NOT_FOUND")
                return
            try:
                self._send_ok(job_service.cancel_job(job_id))
            except Exception as exc:
                self._handle_exception(path, exc)
            return

        if path == "/api/db/restore":
            ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if ctype not in ("application/json", "application/octet-stream"):
                self._send_error_json(
                    HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                    "不支持的请求 Content-Type（仅支持 application/octet-stream 或 application/json）。",
                    code="UNSUPPORTED_MEDIA_TYPE",
                )
                return
            if ctype == "application/octet-stream":
                try:
                    confirm_hdr = (self.headers.get("X-WeReview-Confirm") or "").strip().lower()
                    if confirm_hdr != "restore":
                        raise ValidationError("恢复数据库需要显式确认请求头（X-WeReview-Confirm: restore）。")
                    system_service.ensure_restore_allowed()
                    length = int(self.headers.get("Content-Length") or "0")
                    if length <= 0 or length > 50 * 1024 * 1024:
                        raise ValidationError("备份文件大小不合法（最大 50MB）。")
                    raw_bytes = self.rfile.read(length)
                    self._send_ok(system_service.restore_database(raw_bytes))
                except Exception as exc:
                    self._handle_exception(path, exc)
                return

        handler = self.POST_ROUTES.get(path)
        if handler is None:
            self._send_error_json(HTTPStatus.NOT_FOUND, "未知的 API 路径", code="NOT_FOUND")
            return

        try:
            body = self._read_json_body()
            handler(self, body)
        except Exception as exc:
            self._handle_exception(path, exc)
