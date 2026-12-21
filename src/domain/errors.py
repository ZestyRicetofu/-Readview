"""Unified structured error hierarchy and HTTP error response builders."""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Base structured application error mapped cleanly to HTTP & JSON error codes."""

    code: str = "INTERNAL_ERROR"
    http_status: int = 500

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        http_status: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = str(message or "未知错误")
        if code:
            self.code = code
        if http_status is not None:
            self.http_status = int(http_status)
        self.details = details

    def __str__(self) -> str:
        return self.message


class ValidationError(AppError):
    """Raised when request parameters or payloads fail validation."""

    code = "VALIDATION_ERROR"
    http_status = 400


class AuthMissingError(AppError):
    """Raised when required WeRead or AI credentials are absent."""

    code = "AUTH_MISSING"
    http_status = 400


class UnauthorizedError(AppError):
    """Raised when the local HTTP request lacks a valid WeReview auth token."""

    code = "UNAUTHORIZED"
    http_status = 401


class ForbiddenError(AppError):
    """Raised when Host, Origin, or static path checks fail."""

    code = "FORBIDDEN"
    http_status = 403


class NotFoundError(AppError):
    """Raised when a requested resource, question, scheme, or job does not exist."""

    code = "NOT_FOUND"
    http_status = 404


class ConflictError(AppError):
    """Raised on state conflicts such as invalid restore or duplicate unique state."""

    code = "CONFLICT"
    http_status = 409


class AIBudgetExceededError(AppError):
    """Raised when daily AI token, cost, or call limit is exceeded."""

    code = "AI_BUDGET_EXCEEDED"
    http_status = 429


class AIError(AppError):
    """Raised when the AI API request, budget guard, or structured output parsing fails."""

    code = "AI_ERROR"
    http_status = 400


class WeReadError(Exception):
    """Raised when the WeRead gateway returns an error or requires an upgrade."""

    def __init__(
        self,
        message: str,
        errcode: int | None = None,
        upgrade_info: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.errcode = errcode
        self.upgrade_info = upgrade_info


def error_payload(
    code: str,
    message: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build unified error JSON payload preserving `error` for backwards compatibility."""
    msg = str(message or "请求失败")
    payload: dict[str, Any] = {
        "ok": False,
        "code": str(code or "INTERNAL_ERROR"),
        "message": msg,
        "error": msg,
    }
    if extra:
        for k, v in extra.items():
            if k not in {"ok", "code", "message", "error"}:
                payload[k] = v
    return payload
