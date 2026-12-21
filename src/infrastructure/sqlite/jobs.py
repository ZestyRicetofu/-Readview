"""Background job persistence repository (`background_jobs`)."""

from __future__ import annotations

import json
from typing import Any

from .core import _connect, _safe_json_loads, _utc_now_iso, init_db


def upsert_job(
    *,
    job_id: str,
    job_type: str,
    status: str,
    progress: float = 0.0,
    stage: str = "",
    detail: str = "",
    result: Any = None,
    error_code: str = "",
    error_message: str = "",
    started_at: str | None = None,
    finished_at: str | None = None,
) -> dict[str, Any]:
    """Create or update a persisted background job record."""
    init_db()
    now = _utc_now_iso()
    jid = str(job_id).strip()
    if not jid:
        raise ValueError("job_id 不能为空")
    res_json = json.dumps(result, ensure_ascii=False) if result is not None else None
    prog = round(max(0.0, min(100.0, float(progress or 0.0))), 1)

    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO background_jobs (
                job_id, job_type, status, progress, stage, detail,
                result_json, error_code, error_message,
                created_at, started_at, finished_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(job_id) DO UPDATE SET
                status = excluded.status,
                progress = excluded.progress,
                stage = excluded.stage,
                detail = excluded.detail,
                result_json = COALESCE(excluded.result_json, background_jobs.result_json),
                error_code = excluded.error_code,
                error_message = excluded.error_message,
                started_at = COALESCE(NULLIF(background_jobs.started_at, ''), excluded.started_at),
                finished_at = CASE WHEN excluded.finished_at != '' THEN excluded.finished_at ELSE background_jobs.finished_at END,
                updated_at = excluded.updated_at
            """,
            (
                jid,
                str(job_type or "generic"),
                str(status or "queued"),
                prog,
                str(stage or ""),
                str(detail or ""),
                res_json,
                str(error_code or ""),
                str(error_message or ""),
                now,
                str(started_at or ""),
                str(finished_at or ""),
                now,
            ),
        )
        row = conn.execute("SELECT * FROM background_jobs WHERE job_id = ?", (jid,)).fetchone()
    return _row_to_job_dict(row) if row is not None else {"jobId": jid, "status": status}


def _row_to_job_dict(row: Any) -> dict[str, Any]:
    d = dict(row)
    return {
        "jobId": d["job_id"],
        "jobType": d["job_type"],
        "status": d["status"],
        "progress": float(d.get("progress") or 0.0),
        "stage": d.get("stage") or "",
        "detail": d.get("detail") or "",
        "result": _safe_json_loads(d.get("result_json"), None) if d.get("result_json") else None,
        "errorCode": d.get("error_code") or "",
        "errorMessage": d.get("error_message") or "",
        "createdAt": d.get("created_at") or "",
        "startedAt": d.get("started_at") or "",
        "finishedAt": d.get("finished_at") or "",
        "updatedAt": d.get("updated_at") or "",
    }


def get_job(job_id: str) -> dict[str, Any] | None:
    """Return a single background job by ID, or None if missing."""
    init_db()
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM background_jobs WHERE job_id = ?", (str(job_id or "").strip(),)
        ).fetchone()
    return _row_to_job_dict(row) if row is not None else None


def list_jobs(limit: int = 30) -> list[dict[str, Any]]:
    """List recent background jobs in reverse chronological order."""
    init_db()
    lim = max(1, min(200, int(limit or 30)))
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM background_jobs ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (lim,),
        ).fetchall()
    return [_row_to_job_dict(r) for r in rows]


def has_active_jobs() -> bool:
    """Return True if any persisted background job is still queued, running, or cancelling."""
    init_db()
    with _connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM background_jobs WHERE status IN ('queued', 'running', 'cancelling') LIMIT 1"
        ).fetchone()
    return row is not None


def fail_orphaned_jobs() -> int:
    """Mark leftover queued/running/cancelling jobs from a prior process as failed on startup."""
    init_db()
    now = _utc_now_iso()
    with _connect() as conn:
        cur = conn.execute(
            """
            UPDATE background_jobs
            SET status = 'failed',
                stage = 'interrupted',
                detail = '服务已重启，上次未完成的后台任务已中止',
                error_code = 'SERVER_RESTARTED',
                error_message = '服务已重启，未完成的后台任务已标记失败',
                finished_at = CASE WHEN finished_at = '' THEN ? ELSE finished_at END,
                updated_at = ?
            WHERE status IN ('queued', 'running', 'cancelling')
            """,
            (now, now),
        )
        return int(cur.rowcount or 0)
