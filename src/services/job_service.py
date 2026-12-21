"""Background job runner with progress tracking, SQLite persistence, and cancellation."""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor, wait as wait_futures
from datetime import datetime, timezone
import threading
from typing import Any, Callable
import uuid

from app_logging import get_logger
from application.context import ports
from domain.errors import AppError, NotFoundError
from services import quiz_service, sync_service

logger = get_logger("services.jobs")

_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="wereview-job")
_LOCK = threading.Lock()
_CANCEL_EVENTS: dict[str, threading.Event] = {}
_FUTURES: dict[str, Future[None]] = {}


def wait_for_all_jobs(timeout: float = 5.0) -> None:
    """Block until currently submitted background jobs complete (useful for clean shutdown/teardown)."""
    with _LOCK:
        pending = list(_FUTURES.values())
    if pending:
        wait_futures(pending, timeout=timeout)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _submit_background_task(
    *,
    job_type: str,
    initial_detail: str,
    worker: Callable[[Callable[[float, str, str], None], threading.Event], Any],
) -> dict[str, Any]:
    job_id = uuid.uuid4().hex
    cancel_evt = threading.Event()
    with _LOCK:
        _CANCEL_EVENTS[job_id] = cancel_evt

    initial = ports().jobs.upsert_job(
        job_id=job_id,
        job_type=job_type,
        status="queued",
        progress=0.0,
        stage="queued",
        detail=initial_detail,
    )

    def _progress_cb(progress: float, stage: str, detail: str) -> None:
        if cancel_evt.is_set():
            return
        ports().jobs.upsert_job(
            job_id=job_id,
            job_type=job_type,
            status="running",
            progress=progress,
            stage=stage,
            detail=detail,
        )

    def _run() -> None:
        started_iso = _now_iso()
        if cancel_evt.is_set():
            ports().jobs.upsert_job(
                job_id=job_id,
                job_type=job_type,
                status="cancelled",
                progress=0.0,
                stage="cancelled",
                detail="任务在启动前被取消",
                error_code="JOB_CANCELLED",
                error_message="任务已被用户取消",
                started_at=started_iso,
                finished_at=_now_iso(),
            )
            with _LOCK:
                _CANCEL_EVENTS.pop(job_id, None)
                _FUTURES.pop(job_id, None)
            return

        ports().jobs.upsert_job(
            job_id=job_id,
            job_type=job_type,
            status="running",
            progress=5.0,
            stage="starting",
            detail=initial_detail,
            started_at=started_iso,
        )
        try:
            result = worker(_progress_cb, cancel_evt)
            ports().jobs.upsert_job(
                job_id=job_id,
                job_type=job_type,
                status="completed",
                progress=100.0,
                stage="completed",
                detail="任务完成",
                result=result,
                finished_at=_now_iso(),
            )
        except Exception as exc:
            err_code = getattr(exc, "code", None) or "JOB_ERROR"
            err_msg = getattr(exc, "message", None) or str(exc)
            is_cancelled = err_code == "JOB_CANCELLED" or cancel_evt.is_set()
            ports().jobs.upsert_job(
                job_id=job_id,
                job_type=job_type,
                status="cancelled" if is_cancelled else "failed",
                progress=100.0 if is_cancelled else 0.0,
                stage="cancelled" if is_cancelled else "failed",
                detail=err_msg,
                error_code="JOB_CANCELLED" if is_cancelled else str(err_code),
                error_message=err_msg,
                finished_at=_now_iso(),
            )
            logger.warning("Background job %s (%s) ended with %s: %s", job_id, job_type, err_code, err_msg)
        finally:
            with _LOCK:
                _CANCEL_EVENTS.pop(job_id, None)
                _FUTURES.pop(job_id, None)

    fut = _EXECUTOR.submit(_run)
    with _LOCK:
        _FUTURES[job_id] = fut
    return initial


def submit_sync_job(
    *,
    api_key: str,
    force_full: bool = False,
    calendar_year: int | None = None,
    calendar_month: int | None = None,
) -> dict[str, Any]:
    """Queue an asynchronous WeRead reading data sync job."""
    mode_txt = "全量重建同步" if force_full else "增量同步"

    def _work(cb: Callable[[float, str, str], None], cancel_evt: threading.Event) -> dict[str, Any]:
        return sync_service.sync_reading_data(
            api_key,
            force_full=force_full,
            calendar_year=calendar_year,
            calendar_month=calendar_month,
            progress_cb=cb,
            cancel_event=cancel_evt,
        )

    return _submit_background_task(
        job_type="sync",
        initial_detail=f"正在排队执行{mode_txt}…",
        worker=_work,
    )


def submit_assemble_job(
    *,
    body: dict[str, Any],
    ai_config: dict[str, Any],
    mock_mode: bool,
) -> dict[str, Any]:
    """Queue an asynchronous quiz assembly job."""

    def _work(cb: Callable[[float, str, str], None], cancel_evt: threading.Event) -> dict[str, Any]:
        return quiz_service.assemble_quiz(
            body=body,
            ai_config=ai_config,
            mock_mode=mock_mode,
            progress_cb=cb,
            cancel_event=cancel_evt,
        )

    return _submit_background_task(
        job_type="assemble",
        initial_detail="正在排队准备组卷与命题…",
        worker=_work,
    )


def get_job(job_id: str) -> dict[str, Any]:
    """Retrieve a background job record or raise NotFoundError."""
    job = ports().jobs.get_job(job_id)
    if job is None:
        raise NotFoundError("后台任务不存在。")
    return job


def list_jobs(limit: int = 30) -> list[dict[str, Any]]:
    """List recent background jobs."""
    return ports().jobs.list_jobs(limit=limit)


def has_active_jobs() -> bool:
    """Return True if any background job is currently active in memory or persisted state."""
    with _LOCK:
        if _CANCEL_EVENTS:
            return True
    return ports().jobs.has_active_jobs()


def cleanup_orphaned_jobs() -> int:
    """Clean up stale queued/running jobs left behind by an unexpected server shutdown."""
    count = ports().jobs.fail_orphaned_jobs()
    if count > 0:
        logger.warning("Marked %s orphaned background job(s) as failed on startup", count)
    return count


def cancel_job(job_id: str) -> dict[str, Any]:
    """Request cooperative cancellation of a queued or running background job."""
    job = get_job(job_id)
    if job["status"] in ("completed", "failed", "cancelled"):
        return job
    with _LOCK:
        evt = _CANCEL_EVENTS.get(job_id)
        if evt is not None:
            evt.set()
    return ports().jobs.upsert_job(
        job_id=job_id,
        job_type=job["jobType"],
        status="cancelled" if job["status"] == "queued" else "cancelling",
        progress=job["progress"],
        stage="cancelling",
        detail="正在取消任务…",
        error_code="JOB_CANCELLED",
        error_message="任务已被用户取消",
    )
