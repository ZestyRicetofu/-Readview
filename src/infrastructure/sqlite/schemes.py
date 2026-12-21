"""CRUD operations for persistent quiz schemes with usage analytics via `quiz_sessions`."""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from .core import (
    CATEGORIES,
    VALID_DIFFICULTIES,
    VALID_SOURCES,
    _connect,
    _safe_json_loads,
    _utc_now_iso,
    init_db,
)


def _normalize_scheme_counts(counts: dict[str, Any] | None) -> dict[str, int]:
    if not isinstance(counts, dict):
        raise ValueError("题型数量配置格式不正确。")
    out: dict[str, int] = {}
    for cat in CATEGORIES:
        raw_val = counts.get(cat, 0)
        try:
            num = int(raw_val)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"题型 {cat} 数量必须是整数。") from exc
        if num < 0 or num > 20:
            raise ValueError("每种题型的数量需在 0–20 之间。")
        out[cat] = num
    total = sum(out.values())
    if total < 1 or total > 20:
        raise ValueError("方案总题量需在 1–20 题之间。")
    return out


def _normalize_scheme_sources(sources: Any) -> list[str]:
    if not isinstance(sources, (list, tuple)):
        raise ValueError("问题种类格式不正确。")
    out: list[str] = []
    seen: set[str] = set()
    for item in sources:
        s = str(item or "").strip()
        if s in VALID_SOURCES and s not in seen:
            seen.add(s)
            out.append(s)
    if not out:
        raise ValueError("请至少选择一种问题种类。")
    return out


def _normalize_scheme_difficulty(difficulty: Any) -> str:
    val = str(difficulty or "medium").strip()
    if val not in VALID_DIFFICULTIES:
        raise ValueError("难度值仅支持 basic / medium / deep。")
    return val


def row_to_scheme_dict(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    return {
        "id": str(d["id"]),
        "name": str(d["name"]),
        "note": str(d.get("note") or ""),
        "totalCount": int(d["total_count"]),
        "counts": {
            "choice": int(d["choice_count"]),
            "true_false": int(d["true_false_count"]),
            "fill_blank": int(d["fill_blank_count"]),
            "qa": int(d["qa_count"]),
        },
        "sources": _safe_json_loads(d["sources_json"], ["new"]),
        "difficulty": str(d.get("difficulty") or "medium"),
        "isDefault": bool(d["is_default"]),
        "sortOrder": int(d.get("sort_order") or 0),
        "usageCount": int(d.get("usage_count") or 0),
        "lastUsedAt": str(d.get("last_used_at") or ""),
        "createdAt": str(d.get("created_at") or ""),
        "updatedAt": str(d.get("updated_at") or ""),
    }


def _ensure_one_default(conn: sqlite3.Connection) -> str:
    row = conn.execute(
        "SELECT id FROM quiz_schemes WHERE is_default = 1 ORDER BY sort_order ASC, created_at ASC LIMIT 1"
    ).fetchone()
    if row is not None:
        return str(row["id"])
    first = conn.execute(
        "SELECT id FROM quiz_schemes ORDER BY sort_order ASC, created_at ASC LIMIT 1"
    ).fetchone()
    if first is None:
        return ""
    first_id = str(first["id"])
    conn.execute("UPDATE quiz_schemes SET is_default = 1 WHERE id = ?", (first_id,))
    return first_id


def _fetch_schemes_snapshot(conn: sqlite3.Connection) -> dict[str, Any]:
    default_id = _ensure_one_default(conn)
    rows = conn.execute(
        """
        SELECT
            qs.*,
            COALESCE(u.usage_count, 0) AS usage_count,
            COALESCE(u.last_used_at, '') AS last_used_at
        FROM quiz_schemes qs
        LEFT JOIN (
            SELECT
                scheme_id,
                COUNT(*) AS usage_count,
                MAX(created_at) AS last_used_at
            FROM quiz_sessions
            WHERE scheme_id IS NOT NULL
            GROUP BY scheme_id
        ) u ON u.scheme_id = qs.id
        ORDER BY qs.sort_order ASC, qs.created_at ASC, qs.rowid ASC
        """
    ).fetchall()
    return {
        "schemes": [row_to_scheme_dict(r) for r in rows],
        "defaultSchemeId": default_id,
    }


def _fetch_single_scheme(conn: sqlite3.Connection, scheme_id: str) -> sqlite3.Row:
    return conn.execute(
        """
        SELECT
            qs.*,
            COALESCE(u.usage_count, 0) AS usage_count,
            COALESCE(u.last_used_at, '') AS last_used_at
        FROM quiz_schemes qs
        LEFT JOIN (
            SELECT
                scheme_id,
                COUNT(*) AS usage_count,
                MAX(created_at) AS last_used_at
            FROM quiz_sessions
            WHERE scheme_id IS NOT NULL
            GROUP BY scheme_id
        ) u ON u.scheme_id = qs.id
        WHERE qs.id = ?
        """,
        (scheme_id,),
    ).fetchone()


def list_quiz_schemes() -> dict[str, Any]:
    init_db()
    with _connect() as conn:
        return _fetch_schemes_snapshot(conn)


def create_quiz_scheme(
    name: str,
    note: str = "",
    counts: dict[str, Any] | None = None,
    sources: list[str] | None = None,
    difficulty: str = "medium",
    is_default: bool = False,
) -> dict[str, Any]:
    init_db()
    clean_name = str(name or "").strip()[:40]
    if not clean_name:
        raise ValueError("方案名称不能为空。")
    clean_note = str(note or "").strip()[:120]
    norm_counts = _normalize_scheme_counts(counts if counts is not None else {"choice": 5})
    norm_sources = _normalize_scheme_sources(sources if sources is not None else ["new"])
    norm_diff = _normalize_scheme_difficulty(difficulty)
    total_count = sum(norm_counts.values())
    scheme_id = f"scheme_{uuid.uuid4().hex[:12]}"
    now = _utc_now_iso()

    with _connect() as conn:
        max_order_row = conn.execute(
            "SELECT COALESCE(MAX(sort_order), 0) AS mx FROM quiz_schemes"
        ).fetchone()
        next_order = int((max_order_row["mx"] if max_order_row else 0) or 0) + 1
        if is_default:
            conn.execute("UPDATE quiz_schemes SET is_default = 0")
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
                scheme_id,
                clean_name,
                clean_note,
                total_count,
                norm_counts["choice"],
                norm_counts["true_false"],
                norm_counts["fill_blank"],
                norm_counts["qa"],
                json.dumps(norm_sources, ensure_ascii=False),
                norm_diff,
                1 if is_default else 0,
                next_order,
                now,
                now,
            ),
        )
        snapshot = _fetch_schemes_snapshot(conn)
        created = _fetch_single_scheme(conn, scheme_id)
        return {
            "scheme": row_to_scheme_dict(created),
            **snapshot,
        }


def update_quiz_scheme(
    scheme_id: str,
    name: str | None = None,
    note: str | None = None,
    counts: dict[str, Any] | None = None,
    sources: list[str] | None = None,
    difficulty: str | None = None,
    is_default: bool | None = None,
) -> dict[str, Any]:
    init_db()
    sid = str(scheme_id or "").strip()
    if not sid:
        raise ValueError("缺少方案 ID。")

    with _connect() as conn:
        row = conn.execute("SELECT * FROM quiz_schemes WHERE id = ?", (sid,)).fetchone()
        if row is None:
            raise ValueError("未找到指定方案。")

        new_name = str(row["name"])
        if name is not None:
            new_name = str(name).strip()[:40]
            if not new_name:
                raise ValueError("方案名称不能为空。")

        new_note = str(row["note"] or "") if note is None else str(note).strip()[:120]

        if counts is not None:
            norm_counts = _normalize_scheme_counts(counts)
        else:
            norm_counts = {
                "choice": int(row["choice_count"]),
                "true_false": int(row["true_false_count"]),
                "fill_blank": int(row["fill_blank_count"]),
                "qa": int(row["qa_count"]),
            }
        new_total = sum(norm_counts.values())

        new_sources = (
            _normalize_scheme_sources(sources)
            if sources is not None
            else _safe_json_loads(row["sources_json"], ["new"])
        )
        new_diff = (
            _normalize_scheme_difficulty(difficulty)
            if difficulty is not None
            else str(row["difficulty"] or "medium")
        )

        new_default = int(row["is_default"])
        if is_default is not None:
            if is_default:
                conn.execute("UPDATE quiz_schemes SET is_default = 0")
                new_default = 1
            else:
                new_default = 0

        now = _utc_now_iso()
        conn.execute(
            """
            UPDATE quiz_schemes
            SET name = ?, note = ?, total_count = ?,
                choice_count = ?, true_false_count = ?, fill_blank_count = ?, qa_count = ?,
                sources_json = ?, difficulty = ?, is_default = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                new_name,
                new_note,
                new_total,
                norm_counts["choice"],
                norm_counts["true_false"],
                norm_counts["fill_blank"],
                norm_counts["qa"],
                json.dumps(new_sources, ensure_ascii=False),
                new_diff,
                new_default,
                now,
                sid,
            ),
        )
        snapshot = _fetch_schemes_snapshot(conn)
        updated = _fetch_single_scheme(conn, sid)
        return {
            "scheme": row_to_scheme_dict(updated),
            **snapshot,
        }


def set_default_quiz_scheme(scheme_id: str) -> dict[str, Any]:
    init_db()
    sid = str(scheme_id or "").strip()
    if not sid:
        raise ValueError("缺少方案 ID。")
    with _connect() as conn:
        row = conn.execute("SELECT id FROM quiz_schemes WHERE id = ?", (sid,)).fetchone()
        if row is None:
            raise ValueError("未找到指定方案。")
        conn.execute("UPDATE quiz_schemes SET is_default = 0")
        conn.execute(
            "UPDATE quiz_schemes SET is_default = 1, updated_at = ? WHERE id = ?",
            (_utc_now_iso(), sid),
        )
        return _fetch_schemes_snapshot(conn)


def delete_quiz_scheme(scheme_id: str) -> dict[str, Any]:
    init_db()
    sid = str(scheme_id or "").strip()
    if not sid:
        raise ValueError("缺少方案 ID。")
    with _connect() as conn:
        cnt_row = conn.execute("SELECT COUNT(*) AS cnt FROM quiz_schemes").fetchone()
        total = int((cnt_row["cnt"] if cnt_row else 0) or 0)
        row = conn.execute("SELECT id FROM quiz_schemes WHERE id = ?", (sid,)).fetchone()
        if row is None:
            raise ValueError("未找到指定方案。")
        if total <= 1:
            raise ValueError("至少需要保留一个答题方案。")
        conn.execute("DELETE FROM quiz_schemes WHERE id = ?", (sid,))
        return _fetch_schemes_snapshot(conn)
