"""Question bank, sessions, many-to-many `question_notes`, attempts, appeals, and spaced-repetition metadata."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import sqlite3
import uuid
from typing import Any

from domain.pool import classify_pool_tag
from domain.scheduling import DEFAULT_EASE, next_schedule
from domain.scoring import next_best_score, next_ever_wrong

from .core import (
    ALL_CHOICE_TYPES,
    CATEGORIES,
    VALID_DIFFICULTIES,
    _compute_date_streaks,
    _connect,
    _extract_primary_category,
    _parse_iso_to_local_date,
    _safe_json_loads,
    _utc_now_iso,
    init_db,
)

_QUIZ_SCOPE_JOIN = (
    "LEFT JOIN books b ON q.book_id = b.book_id "
    "LEFT JOIN notes n ON q.source_note_key = n.note_key"
)


def row_to_question_dict(row: sqlite3.Row, pool_tag: str = "") -> dict[str, Any]:
    """Convert a `questions` row into an API-friendly dictionary."""
    d = dict(row)
    return {
        "id": d["id"],
        "uid": d["uid"],
        "sessionId": d["session_id"],
        "sourceMode": d["source_mode"],
        "bookId": d["book_id"],
        "bookTitle": d["book_title"],
        "bookAuthor": d["book_author"],
        "chapter": d["chapter_title"],
        "chapterTitle": d["chapter_title"],
        "primaryNoteId": d.get("primary_note_id") or "",
        "sourceNoteKey": d.get("source_note_key") or "",
        "sourceNoteDeleted": bool(d.get("source_note_deleted") or 0),
        "noteIds": _safe_json_loads(d["note_ids_json"], []),
        "noteDate": d["note_date"],
        "source_quote": d["source_quote"],
        "source_thought": d["source_thought"],
        "questionType": d["question_type"],
        "questionCategory": d["question_category"],
        "difficulty": d["difficulty"],
        "question": d["stem"],
        "stem": d["stem"],
        "options": _safe_json_loads(d["options_json"], []),
        "standardAnswer": d["standard_answer"],
        "acceptableAnswers": _safe_json_loads(d["acceptable_answers_json"], []),
        "scoringRubric": d["scoring_rubric"],
        "maxScore": float(d["max_score"] or 100.0),
        "explanation": d["explanation"],
        "aiModel": d["ai_model"],
        "promptVersion": d["prompt_version"],
        "isMock": bool(d["is_mock"]),
        "isFavorite": bool(d["is_favorite"]),
        "isVoided": bool(d["is_voided"]),
        "voidReason": d["void_reason"],
        "attemptCount": int(d["attempt_count"] or 0),
        "correctCount": int(d["correct_count"] or 0),
        "wrongCount": int(d["wrong_count"] or 0),
        "lastScore": d["last_score"],
        "bestScore": d["best_score"],
        "lastIsFullScore": None if d["last_is_full_score"] is None else bool(d["last_is_full_score"]),
        "everWrong": bool(d["ever_wrong"]),
        "appealCount": int(d["appeal_count"] or 0),
        "nextReviewAt": str(d.get("next_review_at") or ""),
        "reviewIntervalDays": int(d.get("review_interval_days") or 0),
        "easeFactor": float(d.get("ease_factor") or 2.5),
        "qualityScore": round(float(d.get("quality_score") if d.get("quality_score") is not None else 75.0), 1),
        "qualityNotes": str(d.get("quality_notes") or ""),
        "poolTag": pool_tag or d.get("pool_tag") or "",
        "createdAt": d["created_at"],
        "updatedAt": d["updated_at"],
    }


def _normalize_note_key(book_id: str, raw_nid: str) -> str:
    nid = str(raw_nid or "").strip()
    if not nid:
        return ""
    if "::" in nid:
        return nid
    if book_id and nid.startswith(f"{book_id}:"):
        return f"{book_id}::{nid.split(':', 1)[1]}"
    if ":" in nid:
        b_part, n_part = nid.split(":", 1)
        return f"{b_part}::{n_part}"
    if book_id:
        return f"{book_id}::{nid}"
    return nid


def _link_question_notes(
    conn: sqlite3.Connection,
    question_id: int,
    book_id: str,
    source_note_key: str,
    note_ids: list[Any],
    created_at: str,
) -> None:
    keys: list[tuple[str, int]] = []
    if source_note_key:
        keys.append((source_note_key, 1))
    for raw in note_ids or []:
        nk = _normalize_note_key(book_id, str(raw or ""))
        if nk and nk != source_note_key:
            keys.append((nk, 0))
    for nk, is_prim in keys:
        b_part = nk.split("::", 1)[0] if "::" in nk else book_id
        conn.execute(
            """
            INSERT OR IGNORE INTO question_notes (question_id, note_key, book_id, is_primary, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (question_id, nk, b_part, is_prim, created_at),
        )


def create_quiz_session(
    session_id: str,
    *,
    scheme_id: str = "",
    scheme_name: str = "",
    source_mode: str = "book",
    scope: dict[str, Any] | None = None,
    difficulty: str = "medium",
    total_questions: int = 0,
    is_mock: bool = False,
) -> dict[str, Any]:
    """Persist a quiz session linking `quiz_schemes` to generated/drawn questions and attempts."""
    init_db()
    sid = str(session_id or uuid.uuid4().hex).strip()
    now = _utc_now_iso()
    raw_scheme_id = str(scheme_id or "").strip()

    with _connect() as conn:
        valid_scheme_id: str | None = None
        snap_name = str(scheme_name or "").strip()
        if raw_scheme_id:
            row = conn.execute(
                "SELECT id, name FROM quiz_schemes WHERE id = ?",
                (raw_scheme_id,),
            ).fetchone()
            if row is not None:
                valid_scheme_id = str(row["id"])
                if not snap_name:
                    snap_name = str(row["name"])

        conn.execute(
            """
            INSERT INTO quiz_sessions (
                id, scheme_id, scheme_name_snapshot, source_mode, scope_json,
                difficulty, total_questions, answered_count, avg_score, is_mock,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, NULL, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                scheme_id = COALESCE(excluded.scheme_id, quiz_sessions.scheme_id),
                scheme_name_snapshot = CASE WHEN excluded.scheme_name_snapshot != '' THEN excluded.scheme_name_snapshot ELSE quiz_sessions.scheme_name_snapshot END,
                total_questions = excluded.total_questions,
                updated_at = excluded.updated_at
            """,
            (
                sid,
                valid_scheme_id,
                snap_name,
                str(source_mode or "book"),
                json.dumps(scope or {}, ensure_ascii=False),
                str(difficulty or "medium"),
                int(total_questions or 0),
                1 if is_mock else 0,
                now,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM quiz_sessions WHERE id = ?", (sid,)).fetchone()
    return dict(row) if row is not None else {"id": sid}


def _update_quiz_session_stats(conn: sqlite3.Connection, session_id: str) -> None:
    sid = str(session_id or "").strip()
    if not sid:
        return
    exists = conn.execute("SELECT id FROM quiz_sessions WHERE id = ?", (sid,)).fetchone()
    if exists is None:
        return
    agg = conn.execute(
        """
        SELECT
            COUNT(DISTINCT question_id) AS answered_cnt,
            AVG(score) AS avg_sc
        FROM attempts
        WHERE session_id = ?
        """,
        (sid,),
    ).fetchone()
    answered_cnt = int((agg["answered_cnt"] if agg else 0) or 0)
    avg_sc = float(agg["avg_sc"]) if (agg and agg["avg_sc"] is not None) else None
    conn.execute(
        """
        UPDATE quiz_sessions
        SET answered_count = ?, avg_score = ?, updated_at = ?
        WHERE id = ?
        """,
        (answered_cnt, avg_sc, _utc_now_iso(), sid),
    )


def insert_questions(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Persist newly generated questions and their `question_notes` links into SQLite."""
    if not items:
        return []
    init_db()
    now = _utc_now_iso()
    inserted_ids: list[int] = []

    with _connect() as conn:
        cur = conn.cursor()
        for item in items:
            uid = str(item.get("uid") or uuid.uuid4().hex)
            q_type = str(item.get("questionType") or "single_choice")
            q_cat = str(item.get("questionCategory") or "choice")
            book_id_val = str(item.get("bookId") or "")
            primary_note_id = str(item.get("primaryNoteId") or "")
            if not primary_note_id and (item.get("noteIds") or []):
                raw_nid = str(item["noteIds"][0])
                primary_note_id = (
                    raw_nid.split(":", 1)[1]
                    if book_id_val and raw_nid.startswith(f"{book_id_val}:")
                    else raw_nid
                )
            source_note_key = str(item.get("sourceNoteKey") or "")
            if not source_note_key and (book_id_val or primary_note_id):
                source_note_key = f"{book_id_val}::{primary_note_id}"

            note_ids = item.get("noteIds") or []
            cur.execute(
                """
                INSERT INTO questions (
                    uid, session_id, source_mode, book_id, book_title, book_author,
                    chapter_title, primary_note_id, source_note_key, note_ids_json, note_date, source_quote, source_thought,
                    question_type, question_category, difficulty, stem, options_json,
                    standard_answer, acceptable_answers_json, scoring_rubric, max_score,
                    explanation, ai_model, prompt_version, is_mock, quality_score, quality_notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    uid,
                    str(item.get("sessionId") or ""),
                    str(item.get("sourceMode") or "book"),
                    book_id_val,
                    str(item.get("bookTitle") or ""),
                    str(item.get("bookAuthor") or ""),
                    str(item.get("chapterTitle") or item.get("chapter") or ""),
                    primary_note_id,
                    source_note_key,
                    json.dumps(note_ids, ensure_ascii=False),
                    str(item.get("noteDate") or ""),
                    str(item.get("source_quote") or ""),
                    str(item.get("source_thought") or ""),
                    q_type,
                    q_cat,
                    str(item.get("difficulty") or "medium"),
                    str(item.get("stem") or item.get("question") or ""),
                    json.dumps(item.get("options") or [], ensure_ascii=False),
                    str(item.get("standardAnswer") or ""),
                    json.dumps(item.get("acceptableAnswers") or [], ensure_ascii=False),
                    str(item.get("scoringRubric") or ""),
                    float(item.get("maxScore") or 100.0),
                    str(item.get("explanation") or ""),
                    str(item.get("aiModel") or ""),
                    str(item.get("promptVersion") or "2.0"),
                    1 if item.get("isMock") else 0,
                    round(float(item.get("qualityScore") if item.get("qualityScore") is not None else 75.0), 1),
                    str(item.get("qualityNotes") or ""),
                    now,
                    now,
                ),
            )
            qid = int(cur.lastrowid)
            inserted_ids.append(qid)
            _link_question_notes(conn, qid, book_id_val, source_note_key, note_ids, now)

        placeholders = ",".join("?" for _ in inserted_ids)
        rows = conn.execute(
            f"SELECT * FROM questions WHERE id IN ({placeholders}) ORDER BY id ASC",
            inserted_ids,
        ).fetchall()

    return [row_to_question_dict(row, pool_tag="新题") for row in rows]


def get_question(question_id: int) -> dict[str, Any] | None:
    init_db()
    with _connect() as conn:
        row = conn.execute("SELECT * FROM questions WHERE id = ?", (int(question_id),)).fetchone()
    return row_to_question_dict(row) if row else None


def _normalize_allowed_choice_types(allowed_choice_types: list[str] | None) -> list[str]:
    valid = [t for t in (allowed_choice_types or []) if t in ALL_CHOICE_TYPES]
    if "single_choice" not in valid:
        valid.insert(0, "single_choice")
    return valid


def _build_scope_where(
    scope: dict[str, Any] | None,
    allowed_choice_types: list[str] | None = None,
    alias: str = "q",
) -> tuple[str, list[Any]]:
    clauses: list[str] = [f"{alias}.is_voided = 0"]
    params: list[Any] = []

    sc = scope or {}
    mode = str(sc.get("mode") or "all").strip()
    if mode == "book":
        book_id = str(sc.get("bookId") or "").strip()
        if book_id:
            clauses.append(f"{alias}.book_id = ?")
            params.append(book_id)
    elif mode == "suggest":
        raw_bids = sc.get("bookIds")
        book_ids: list[str] = []
        if isinstance(raw_bids, list):
            book_ids = [str(x).strip() for x in raw_bids if str(x or "").strip()]
        single_bid = str(sc.get("bookId") or "").strip()
        if single_bid and single_bid not in book_ids:
            book_ids.append(single_bid)
        if book_ids:
            placeholders = ",".join("?" for _ in book_ids)
            clauses.append(f"{alias}.book_id IN ({placeholders})")
            params.extend(book_ids)
        else:
            clauses.append("0 = 1")
    elif mode == "date":
        start_d = str(sc.get("startDate") or "").strip()
        end_d = str(sc.get("endDate") or "").strip()
        if start_d and end_d:
            if start_d > end_d:
                start_d, end_d = end_d, start_d
            clauses.append(
                f"(({alias}.note_date != '' AND {alias}.note_date >= ? AND {alias}.note_date <= ?) "
                f"OR ({alias}.note_date = '' AND substr({alias}.created_at, 1, 10) >= ? AND substr({alias}.created_at, 1, 10) <= ?))"
            )
            params.extend([start_d, end_d, start_d, end_d])
    elif mode == "topic":
        raw_cat = str(sc.get("category") or "").strip()
        if raw_cat:
            primary_cat = _extract_primary_category(raw_cat)
            clauses.append("COALESCE(NULLIF(b.primary_category, ''), '未分类') = ?")
            params.append(primary_cat)
        kw = str(sc.get("keyword") or "").strip()
        for tok in [t for t in kw.split() if t.strip()]:
            like_pat = f"%{tok}%"
            clauses.append(
                f"({alias}.stem LIKE ? OR {alias}.source_quote LIKE ? OR {alias}.source_thought LIKE ? "
                f"OR {alias}.book_title LIKE ? OR {alias}.chapter_title LIKE ? "
                "OR COALESCE(b.primary_category, '') LIKE ? OR COALESCE(n.quote_text, '') LIKE ?)"
            )
            params.extend([like_pat] * 7)

    allowed = _normalize_allowed_choice_types(allowed_choice_types)
    choice_placeholders = ",".join("?" for _ in allowed)
    clauses.append(
        f"({alias}.question_category != 'choice' OR {alias}.question_type IN ({choice_placeholders}))"
    )
    params.extend(allowed)

    return " AND ".join(clauses), params


def _pool_condition_sql(pool_name: str, alias: str = "q") -> str:
    wrong_expr = (
        f"({alias}.question_category IN ('choice', 'true_false', 'fill_blank') "
        f"AND {alias}.attempt_count > 0 AND COALESCE({alias}.last_is_full_score, 0) = 0)"
    )
    if pool_name == "wrong":
        return wrong_expr
    if pool_name == "favorite":
        return f"{alias}.is_favorite = 1"
    if pool_name == "existing":
        return f"(NOT {wrong_expr} AND {alias}.is_favorite = 0)"
    return "0 = 1"


def get_pool_stats(
    scope: dict[str, Any] | None = None,
    allowed_choice_types: list[str] | None = None,
) -> dict[str, Any]:
    """Count available non-voided historical questions per pool and per category."""
    init_db()
    base_where, base_params = _build_scope_where(scope, allowed_choice_types, alias="q")

    stats: dict[str, dict[str, int]] = {}
    with _connect() as conn:
        for pool in ("wrong", "favorite", "existing"):
            counts = {cat: 0 for cat in CATEGORIES}
            cond = _pool_condition_sql(pool, alias="q")
            rows = conn.execute(
                f"""
                SELECT q.question_category, COUNT(*) AS cnt
                FROM questions q
                {_QUIZ_SCOPE_JOIN}
                WHERE {base_where} AND {cond}
                GROUP BY q.question_category
                """,
                base_params,
            ).fetchall()
            for row in rows:
                cat = row["question_category"]
                if cat in counts:
                    counts[cat] = int(row["cnt"])
            counts["total"] = sum(counts[c] for c in CATEGORIES)
            stats[pool] = counts

    return stats


def _classify_pool_tag(row: sqlite3.Row, selected_sources: list[str]) -> str:
    return classify_pool_tag(
        row["question_category"],
        row["attempt_count"],
        row["last_is_full_score"],
        row["is_favorite"],
        selected_sources,
    )


def draw_pool_questions(
    scope: dict[str, Any] | None,
    sources: list[str],
    type_counts: dict[str, int],
    allowed_choice_types: list[str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Draw non-voided historical questions matching selected pools without duplicates."""
    init_db()
    hist_sources = [s for s in sources if s in ("wrong", "favorite", "existing")]
    remaining = {cat: max(0, int(type_counts.get(cat) or 0)) for cat in CATEGORIES}
    if not hist_sources:
        return [], remaining

    base_where, base_params = _build_scope_where(scope, allowed_choice_types, alias="q")
    pool_ors = " OR ".join(_pool_condition_sql(s, alias="q") for s in hist_sources)

    drawn: list[dict[str, Any]] = []
    used_ids: set[int] = set()

    with _connect() as conn:
        for cat in CATEGORIES:
            need = remaining[cat]
            if need <= 0:
                continue

            rows = conn.execute(
                f"""
                SELECT q.*
                FROM questions q
                {_QUIZ_SCOPE_JOIN}
                WHERE {base_where} AND q.question_category = ? AND ({pool_ors})
                ORDER BY COALESCE(NULLIF(q.next_review_at, ''), '9999') ASC,
                         COALESCE(q.quality_score, 75.0) DESC,
                         RANDOM()
                """,
                [*base_params, cat],
            ).fetchall()

            picked = 0
            for row in rows:
                qid = int(row["id"])
                if qid in used_ids:
                    continue
                used_ids.add(qid)
                tag = _classify_pool_tag(row, hist_sources)
                drawn.append(row_to_question_dict(row, pool_tag=tag))
                picked += 1
                if picked >= need:
                    break

            remaining[cat] = need - picked

    return drawn, remaining


def record_attempt(
    question_id: int,
    session_id: str,
    user_answer: str,
    score: float,
    max_score: float,
    is_full_score: bool,
    is_partial: bool,
    grading_mode: str,
    feedback: dict[str, Any],
) -> dict[str, Any]:
    """Persist an attempt row, update SM-2 scheduling + aggregate question stats, and sync session stats."""
    init_db()
    now_dt = datetime.now(timezone.utc)
    now = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    feedback_str = json.dumps(feedback or {}, ensure_ascii=False)

    with _connect() as conn:
        row = conn.execute("SELECT * FROM questions WHERE id = ?", (int(question_id),)).fetchone()
        if not row:
            raise ValueError(f"题目 {question_id} 不存在")

        conn.execute(
            """
            INSERT INTO attempts (
                question_id, session_id, user_answer, score, max_score,
                is_full_score, is_partial, grading_mode, feedback_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(question_id),
                str(session_id or ""),
                str(user_answer or ""),
                float(score),
                float(max_score),
                1 if is_full_score else 0,
                1 if is_partial else 0,
                str(grading_mode or "exact"),
                feedback_str,
                now,
            ),
        )

        new_best = next_best_score(row["best_score"], score)
        ever_wrong = 1 if next_ever_wrong(int(row["ever_wrong"] or 0) == 1, is_full_score) else 0

        sched = next_schedule(
            int(row["review_interval_days"] or 0), float(row["ease_factor"] or DEFAULT_EASE), is_full_score, now_dt
        )
        next_interval, next_ease, next_review_at = sched.interval_days, sched.ease_factor, sched.next_review_at

        conn.execute(
            """
            UPDATE questions
            SET attempt_count = attempt_count + 1,
                correct_count = correct_count + ?,
                wrong_count = wrong_count + ?,
                last_score = ?,
                best_score = ?,
                last_is_full_score = ?,
                ever_wrong = ?,
                last_user_answer = ?,
                last_feedback_json = ?,
                last_answered_at = ?,
                review_interval_days = ?,
                ease_factor = ?,
                next_review_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                1 if is_full_score else 0,
                0 if is_full_score else 1,
                float(score),
                new_best,
                1 if is_full_score else 0,
                ever_wrong,
                str(user_answer or ""),
                feedback_str,
                now,
                next_interval,
                next_ease,
                next_review_at,
                now,
                int(question_id),
            ),
        )

        _update_quiz_session_stats(conn, str(session_id or ""))
        updated = conn.execute("SELECT * FROM questions WHERE id = ?", (int(question_id),)).fetchone()

    return row_to_question_dict(updated)


def set_favorite(question_id: int, is_favorite: bool) -> dict[str, Any]:
    """Toggle `is_favorite` on a persisted question."""
    init_db()
    now = _utc_now_iso()
    fav_at = now if is_favorite else ""
    with _connect() as conn:
        row = conn.execute("SELECT id FROM questions WHERE id = ?", (int(question_id),)).fetchone()
        if not row:
            raise ValueError(f"题目 {question_id} 不存在")
        conn.execute(
            """
            UPDATE questions
            SET is_favorite = ?, favorited_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (1 if is_favorite else 0, fav_at, now, int(question_id)),
        )
        updated = conn.execute("SELECT * FROM questions WHERE id = ?", (int(question_id),)).fetchone()
    return row_to_question_dict(updated)


def create_appeal(
    question_id: int,
    kind: str,
    user_answer: str,
    user_message: str,
    ai_response: str,
) -> int:
    """Record a clarification or appeal interaction and return `appeal_id`."""
    init_db()
    now = _utc_now_iso()
    with _connect() as conn:
        row = conn.execute("SELECT id FROM questions WHERE id = ?", (int(question_id),)).fetchone()
        if not row:
            raise ValueError(f"题目 {question_id} 不存在")
        cur = conn.execute(
            """
            INSERT INTO appeals (
                question_id, kind, user_answer, user_message, ai_response, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                int(question_id),
                str(kind or "appeal"),
                str(user_answer or ""),
                str(user_message or ""),
                str(ai_response or ""),
                now,
            ),
        )
        appeal_id = int(cur.lastrowid)
        conn.execute(
            """
            UPDATE questions
            SET appeal_count = appeal_count + 1,
                quality_score = MAX(0.0, COALESCE(quality_score, 75.0) - 8.0),
                updated_at = ?
            WHERE id = ?
            """,
            (now, int(question_id)),
        )
    return appeal_id


def resolve_appeal(
    appeal_id: int,
    question_id: int,
    accepted: bool,
    void_reason: str = "",
) -> dict[str, Any]:
    """Resolve an appeal: if not accepted, void the question (`is_voided = 1`)."""
    init_db()
    now = _utc_now_iso()
    with _connect() as conn:
        q_row = conn.execute("SELECT id FROM questions WHERE id = ?", (int(question_id),)).fetchone()
        if not q_row:
            raise ValueError(f"题目 {question_id} 不存在")

        if appeal_id > 0:
            conn.execute(
                """
                UPDATE appeals
                SET user_accepted = ?, resolved_at = ?
                WHERE id = ? AND question_id = ?
                """,
                (1 if accepted else 0, now, int(appeal_id), int(question_id)),
            )

        if not accepted:
            conn.execute(
                """
                UPDATE questions
                SET is_voided = 1,
                    void_reason = ?,
                    voided_at = ?,
                    quality_score = MAX(0.0, COALESCE(quality_score, 75.0) - 30.0),
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    void_reason.strip() or "用户不认可申诉答疑，题目作废",
                    now,
                    now,
                    int(question_id),
                ),
            )

        updated = conn.execute("SELECT * FROM questions WHERE id = ?", (int(question_id),)).fetchone()
    return row_to_question_dict(updated)


def get_study_stats() -> dict[str, Any]:
    """Return local SQLite ReadView study, accuracy, session, and note-coverage statistics."""
    init_db()
    wrong_expr = (
        "is_voided = 0 AND question_category IN ('choice', 'true_false', 'fill_blank') "
        "AND attempt_count > 0 AND COALESCE(last_is_full_score, 0) = 0"
    )
    with _connect() as conn:
        q_row = conn.execute(
            f"""
            SELECT
                COUNT(*) AS total_all,
                SUM(CASE WHEN is_voided = 0 THEN 1 ELSE 0 END) AS active_count,
                SUM(CASE WHEN is_voided = 1 THEN 1 ELSE 0 END) AS voided_count,
                SUM(CASE WHEN is_voided = 0 AND is_favorite = 1 THEN 1 ELSE 0 END) AS favorite_count,
                SUM(CASE WHEN is_voided = 0 AND attempt_count > 0 THEN 1 ELSE 0 END) AS answered_count,
                SUM(CASE WHEN {wrong_expr} THEN 1 ELSE 0 END) AS wrong_pool_count
            FROM questions
            """
        ).fetchone()

        a_row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_attempts,
                SUM(CASE WHEN is_full_score = 1 THEN 1 ELSE 0 END) AS full_score_attempts,
                SUM(CASE WHEN is_partial = 1 AND is_full_score = 0 THEN 1 ELSE 0 END) AS partial_score_attempts,
                AVG(score) AS avg_score
            FROM attempts
            """
        ).fetchone()

        s_row = conn.execute("SELECT COUNT(*) AS total_sessions FROM quiz_sessions").fetchone()
        ap_row = conn.execute("SELECT COUNT(*) AS total_appeals FROM appeals").fetchone()

        cov_row = conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM notes WHERE is_deleted = 0) AS active_notes,
                COUNT(DISTINCT qn.note_key) AS covered_notes
            FROM question_notes qn
            JOIN questions q ON q.id = qn.question_id
            JOIN notes n ON n.note_key = qn.note_key
            WHERE q.is_voided = 0 AND n.is_deleted = 0
            """
        ).fetchone()

        cat_rows = conn.execute(
            """
            SELECT
                question_category,
                COUNT(*) AS total,
                SUM(CASE WHEN attempt_count > 0 THEN 1 ELSE 0 END) AS answered,
                SUM(correct_count) AS correct_sum,
                SUM(wrong_count) AS wrong_sum
            FROM questions
            WHERE is_voided = 0
            GROUP BY question_category
            """
        ).fetchall()

        cat_score_rows = conn.execute(
            """
            SELECT
                q.question_category,
                AVG(a.score) AS avg_score
            FROM attempts a
            JOIN questions q ON q.id = a.question_id
            WHERE q.is_voided = 0
            GROUP BY q.question_category
            """
        ).fetchall()

        diff_rows = conn.execute(
            """
            SELECT
                q.difficulty,
                COUNT(*) AS total,
                SUM(CASE WHEN q.attempt_count > 0 THEN 1 ELSE 0 END) AS answered,
                SUM(q.correct_count) AS correct_sum,
                SUM(q.wrong_count) AS wrong_sum
            FROM questions q
            WHERE q.is_voided = 0
            GROUP BY q.difficulty
            """
        ).fetchall()

        diff_score_rows = conn.execute(
            """
            SELECT
                q.difficulty,
                AVG(a.score) AS avg_score
            FROM attempts a
            JOIN questions q ON q.id = a.question_id
            WHERE q.is_voided = 0
            GROUP BY q.difficulty
            """
        ).fetchall()

        book_rows = conn.execute(
            f"""
            SELECT
                book_id,
                book_title,
                COUNT(*) AS question_count,
                SUM(attempt_count) AS attempt_sum,
                SUM(correct_count) AS correct_sum,
                SUM(CASE WHEN {wrong_expr} THEN 1 ELSE 0 END) AS wrong_pool_count,
                AVG(CASE WHEN last_score IS NOT NULL THEN last_score END) AS avg_score
            FROM questions
            WHERE is_voided = 0 AND book_title != ''
            GROUP BY book_id, book_title
            ORDER BY attempt_sum DESC, question_count DESC
            LIMIT 10
            """
        ).fetchall()

        attempt_rows = conn.execute(
            """
            SELECT score, is_full_score, created_at
            FROM attempts
            WHERE created_at != ''
            ORDER BY created_at ASC
            """
        ).fetchall()

        session_rows = conn.execute(
            """
            SELECT
                qs.id AS session_id,
                qs.scheme_name_snapshot AS scheme_name,
                qs.source_mode,
                qs.difficulty,
                qs.total_questions,
                qs.is_mock,
                qs.created_at,
                COUNT(a.id) AS attempt_count,
                COUNT(DISTINCT a.question_id) AS answered_questions,
                SUM(CASE WHEN a.is_full_score = 1 THEN 1 ELSE 0 END) AS full_count,
                AVG(a.score) AS avg_score
            FROM quiz_sessions qs
            LEFT JOIN attempts a ON a.session_id = qs.id
            GROUP BY qs.id
            ORDER BY qs.created_at DESC
            LIMIT 10
            """
        ).fetchall()

    total_attempts = int((a_row["total_attempts"] if a_row else 0) or 0)
    full_attempts = int((a_row["full_score_attempts"] if a_row else 0) or 0)
    partial_attempts = int((a_row["partial_score_attempts"] if a_row else 0) or 0)
    wrong_attempts = max(0, total_attempts - full_attempts)
    avg_score = round(float(a_row["avg_score"]), 1) if (a_row and a_row["avg_score"] is not None) else 0.0
    accuracy_rate = round((full_attempts / total_attempts) * 100) if total_attempts > 0 else 0

    active_notes = int((cov_row["active_notes"] if cov_row else 0) or 0)
    covered_notes = int((cov_row["covered_notes"] if cov_row else 0) or 0)
    coverage_rate = round((covered_notes / active_notes) * 100) if active_notes > 0 else 0

    cat_avg_map = {
        str(r["question_category"] or ""): round(float(r["avg_score"]), 1)
        for r in cat_score_rows
        if r["avg_score"] is not None
    }
    cat_map: dict[str, dict[str, Any]] = {
        cat: {"total": 0, "answered": 0, "correctCount": 0, "wrongCount": 0, "accuracyRate": 0, "avgScore": 0.0}
        for cat in CATEGORIES
    }
    for row in cat_rows:
        cat = str(row["question_category"] or "")
        if cat not in cat_map:
            continue
        c_sum = int(row["correct_sum"] or 0)
        w_sum = int(row["wrong_sum"] or 0)
        tot_tries = c_sum + w_sum
        cat_map[cat] = {
            "total": int(row["total"] or 0),
            "answered": int(row["answered"] or 0),
            "correctCount": c_sum,
            "wrongCount": w_sum,
            "accuracyRate": round((c_sum / tot_tries) * 100) if tot_tries > 0 else 0,
            "avgScore": cat_avg_map.get(cat, 0.0),
        }

    diff_avg_map = {
        str(r["difficulty"] or ""): round(float(r["avg_score"]), 1)
        for r in diff_score_rows
        if r["avg_score"] is not None
    }
    diff_map: dict[str, dict[str, Any]] = {
        d: {"total": 0, "answered": 0, "correctCount": 0, "wrongCount": 0, "accuracyRate": 0, "avgScore": 0.0}
        for d in VALID_DIFFICULTIES
    }
    for row in diff_rows:
        d = str(row["difficulty"] or "")
        if d not in diff_map:
            continue
        c_sum = int(row["correct_sum"] or 0)
        w_sum = int(row["wrong_sum"] or 0)
        tot_tries = c_sum + w_sum
        diff_map[d] = {
            "total": int(row["total"] or 0),
            "answered": int(row["answered"] or 0),
            "correctCount": c_sum,
            "wrongCount": w_sum,
            "accuracyRate": round((c_sum / tot_tries) * 100) if tot_tries > 0 else 0,
            "avgScore": diff_avg_map.get(d, 0.0),
        }

    top_books = []
    for r in book_rows:
        att = int(r["attempt_sum"] or 0)
        corr = int(r["correct_sum"] or 0)
        top_books.append(
            {
                "bookId": str(r["book_id"] or ""),
                "bookTitle": str(r["book_title"] or "未知书籍"),
                "questionCount": int(r["question_count"] or 0),
                "attemptCount": att,
                "correctCount": corr,
                "accuracyRate": round((corr / att) * 100) if att > 0 else 0,
                "avgScore": round(float(r["avg_score"]), 1) if r["avg_score"] is not None else 0.0,
                "wrongPoolCount": int(r["wrong_pool_count"] or 0),
            }
        )

    # Daily trend for last 14 local days + study active/streak days
    daily_buckets: dict[str, dict[str, Any]] = {}
    for row in attempt_rows:
        d_str = _parse_iso_to_local_date(row["created_at"])
        if not d_str:
            continue
        bucket = daily_buckets.setdefault(d_str, {"attempts": 0, "full": 0, "score_sum": 0.0})
        bucket["attempts"] += 1
        if int(row["is_full_score"] or 0) == 1:
            bucket["full"] += 1
        bucket["score_sum"] += float(row["score"] or 0.0)

    today = date.today()
    sorted_study_dates = sorted(daily_buckets.keys())
    study_cur_streak, study_longest_streak = _compute_date_streaks(sorted_study_dates, today)

    daily_trend: list[dict[str, Any]] = []
    for offset in range(13, -1, -1):
        day = today - timedelta(days=offset)
        d_str = day.isoformat()
        b = daily_buckets.get(d_str)
        cnt = int(b["attempts"]) if b else 0
        full_cnt = int(b["full"]) if b else 0
        daily_trend.append(
            {
                "date": d_str,
                "label": f"{day.month}/{day.day}",
                "attempts": cnt,
                "fullScoreCount": full_cnt,
                "accuracyRate": round((full_cnt / cnt) * 100) if cnt > 0 else 0,
                "avgScore": round(b["score_sum"] / cnt, 1) if (b and cnt > 0) else 0.0,
            }
        )

    recent_sessions = []
    for r in session_rows:
        att_cnt = int(r["attempt_count"] or 0)
        full_cnt = int(r["full_count"] or 0)
        recent_sessions.append(
            {
                "sessionId": str(r["session_id"] or ""),
                "schemeName": str(r["scheme_name"] or "自定义方案"),
                "sourceMode": str(r["source_mode"] or "book"),
                "difficulty": str(r["difficulty"] or "medium"),
                "totalQuestions": int(r["total_questions"] or 0),
                "answeredQuestions": int(r["answered_questions"] or 0),
                "attemptCount": att_cnt,
                "accuracyRate": round((full_cnt / att_cnt) * 100) if att_cnt > 0 else 0,
                "avgScore": round(float(r["avg_score"]), 1) if r["avg_score"] is not None else 0.0,
                "isMock": bool(r["is_mock"]),
                "createdAt": str(r["created_at"] or ""),
                "date": _parse_iso_to_local_date(r["created_at"]),
            }
        )

    return {
        "totalQuestions": int((q_row["active_count"] if q_row else 0) or 0),
        "voidedQuestions": int((q_row["voided_count"] if q_row else 0) or 0),
        "favoriteQuestions": int((q_row["favorite_count"] if q_row else 0) or 0),
        "answeredQuestions": int((q_row["answered_count"] if q_row else 0) or 0),
        "wrongPoolCount": int((q_row["wrong_pool_count"] if q_row else 0) or 0),
        "totalAttempts": total_attempts,
        "fullScoreAttempts": full_attempts,
        "partialScoreAttempts": partial_attempts,
        "wrongAttempts": wrong_attempts,
        "avgScore": avg_score,
        "accuracyRate": accuracy_rate,
        "totalSessions": int((s_row["total_sessions"] if s_row else 0) or 0),
        "appealCount": int((ap_row["total_appeals"] if ap_row else 0) or 0),
        "studyActiveDays": len(sorted_study_dates),
        "studyStreakDays": study_cur_streak,
        "studyLongestStreakDays": study_longest_streak,
        "activeNoteCount": active_notes,
        "coveredNoteCount": covered_notes,
        "noteCoverageRate": coverage_rate,
        "categoryBreakdown": cat_map,
        "difficultyBreakdown": diff_map,
        "dailyTrend": daily_trend,
        "topReviewedBooks": top_books,
        "recentSessions": recent_sessions,
    }


def get_existing_stems_for_notes(
    note_keys: list[str] | None = None,
    book_ids: list[str] | None = None,
    limit: int = 80,
) -> list[str]:
    """Return existing non-voided question stems linked to the given notes or books for dedup."""
    init_db()
    clean_keys = [str(k).strip() for k in (note_keys or []) if str(k).strip()]
    clean_books = [str(b).strip() for b in (book_ids or []) if str(b).strip()]
    if not clean_keys and not clean_books:
        return []

    lim = max(1, min(300, int(limit or 80)))
    clauses: list[str] = []
    params: list[Any] = []
    if clean_keys:
        ph = ",".join("?" for _ in clean_keys[:200])
        clauses.append(
            f"(q.source_note_key IN ({ph}) OR EXISTS (SELECT 1 FROM question_notes qn WHERE qn.question_id = q.id AND qn.note_key IN ({ph})))"
        )
        params.extend(clean_keys[:200])
        params.extend(clean_keys[:200])
    if clean_books:
        bph = ",".join("?" for _ in clean_books[:50])
        clauses.append(f"q.book_id IN ({bph})")
        params.extend(clean_books[:50])

    where_sql = " OR ".join(clauses)
    with _connect() as conn:
        rows = conn.execute(
            f"""
            SELECT q.stem
            FROM questions q
            WHERE q.is_voided = 0 AND ({where_sql})
            ORDER BY q.id DESC
            LIMIT ?
            """,
            [*params, lim],
        ).fetchall()
    return [str(r["stem"] or "").strip() for r in rows if str(r["stem"] or "").strip()]


def list_questions_for_export(
    *,
    book_id: str = "",
    pool: str = "",
    include_voided: bool = False,
    limit: int = 2000,
) -> list[dict[str, Any]]:
    """Query questions for external export (Anki / CSV / Markdown / JSON)."""
    init_db()
    clauses: list[str] = []
    params: list[Any] = []
    if not include_voided:
        clauses.append("q.is_voided = 0")
    if str(book_id or "").strip():
        clauses.append("q.book_id = ?")
        params.append(str(book_id).strip())
    p = str(pool or "").strip()
    if p in ("wrong", "favorite", "existing"):
        clauses.append(_pool_condition_sql(p, alias="q"))
    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    lim = max(1, min(5000, int(limit or 2000)))
    with _connect() as conn:
        rows = conn.execute(
            f"""
            SELECT q.*
            FROM questions q
            {where_sql}
            ORDER BY q.book_title ASC, q.id ASC
            LIMIT ?
            """,
            [*params, lim],
        ).fetchall()
    return [row_to_question_dict(r) for r in rows]
