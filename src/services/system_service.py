"""Storage lifecycle, health, backup/restore, sync status and AI usage/budget use cases."""

from __future__ import annotations

from typing import Any

from application.context import ports
from domain.errors import ConflictError
from services import job_service


def init_storage() -> Any:
    db_path = ports().system.init_db()
    ports().system.record_app_activity(increment_launch=True)
    return db_path


def get_reading_sync_status() -> dict[str, Any]:
    return ports().reading.get_reading_sync_status()


def get_db_health() -> dict[str, Any]:
    return ports().system.run_health_check()


def export_backup() -> bytes:
    return ports().system.export_db_backup_bytes()


def ensure_restore_allowed() -> None:
    if job_service.has_active_jobs():
        raise ConflictError("存在正在执行或排队中的后台任务，请等待完成或取消后再恢复数据库。")


def restore_database(raw_bytes: bytes) -> dict[str, Any]:
    return ports().system.restore_db_from_bytes(raw_bytes)


def get_ai_usage_summary(days: int) -> dict[str, Any]:
    return ports().usage.get_ai_usage_summary(days)


def set_ai_budget(body: dict[str, Any]) -> dict[str, Any]:
    return ports().usage.set_ai_budget_config(
        daily_token_limit=int(body.get("dailyTokenLimit") or 0),
        daily_cost_limit_usd=float(body.get("dailyCostLimitUsd") or 0.0),
        daily_call_limit=int(body.get("dailyCallLimit") or 0),
    )
