"""Quiz assembly, pool statistics, and question generation service."""

from __future__ import annotations

import threading
import uuid
from typing import Any, Callable

from application.ai import generate_questions, generate_typed_questions
from app_logging import get_logger
from application.context import ports
from domain.errors import AppError, AuthMissingError, ValidationError
from domain.question import CATEGORIES

logger = get_logger("services.quiz")


class QuizCancelledError(AppError):
    """Raised when a quiz assembly background job is cancelled."""

    code = "JOB_CANCELLED"
    http_status = 409


def get_pool_stats_for_scope(
    scope: dict[str, Any] | None,
    allowed_choice_types: list[str] | None,
) -> dict[str, Any]:
    """Compute available pool question counts for a given scope and choice filter."""
    return ports().questions.get_pool_stats(
        scope=scope or {},
        allowed_choice_types=allowed_choice_types or ["single_choice"],
    )


def generate_simple_quiz(
    *,
    book: dict[str, Any],
    notes: list[dict[str, Any]],
    count: int,
    question_style: str,
    difficulty: str,
    ai_config: dict[str, Any],
    mock_mode: bool,
) -> dict[str, Any]:
    """Generate standalone review questions via legacy simple mode."""
    if not mock_mode and not str(ai_config.get("apiKey") or "").strip():
        raise AuthMissingError("请填写 AI API Key，或开启“免 Key 演示模式”。")
    return generate_questions(
        book=book or {},
        notes=notes or [],
        count=int(count or 5),
        question_style=str(question_style or "mixed"),
        difficulty=str(difficulty or "medium"),
        ai_config=ai_config,
        mock_mode=bool(mock_mode),
    )


def _extract_note_keys(notes: list[dict[str, Any]], book: dict[str, Any]) -> tuple[list[str], list[str]]:
    note_keys: list[str] = []
    book_ids: list[str] = []
    default_bid = str((book or {}).get("bookId") or "").strip()
    if default_bid:
        book_ids.append(default_bid)
    for n in notes:
        bid = str(n.get("bookId") or default_bid).strip()
        if bid and bid not in book_ids:
            book_ids.append(bid)
        raw_nid = str(n.get("id") or n.get("noteKey") or "").strip()
        if "::" in raw_nid:
            nk = raw_nid
        elif bid and raw_nid.startswith(f"{bid}:"):
            nk = f"{bid}::{raw_nid.split(':', 1)[1]}"
        elif bid and raw_nid:
            nk = f"{bid}::{raw_nid}"
        else:
            nk = raw_nid
        if nk and nk not in note_keys:
            note_keys.append(nk)
    return note_keys, book_ids


def assemble_quiz(
    *,
    body: dict[str, Any],
    ai_config: dict[str, Any],
    mock_mode: bool,
    progress_cb: Callable[[float, str, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Draw questions from selected pools, fill shortfalls with deduped AI generation, and create session."""
    if progress_cb:
        progress_cb(10.0, "validating", "正在校验出题配置与历史题库…")

    scope = body.get("scope") or {}
    sources = [
        str(s)
        for s in (body.get("sources") or [])
        if str(s) in ("new", "wrong", "favorite", "existing")
    ]
    if not sources:
        raise ValidationError("请至少勾选一种问题种类（新题/错题/收藏/原题）。")

    raw_counts = body.get("typeCounts") or {}
    type_counts = {
        cat: max(0, min(20, int(raw_counts.get(cat) or 0)))
        for cat in CATEGORIES
    }
    total_requested = sum(type_counts.values())
    if total_requested <= 0:
        raise ValidationError("请至少设置 1 道题目再开始答题。")

    allowed_choices = body.get("allowedChoiceTypes") or ["single_choice"]
    drawn, remaining = ports().questions.draw_pool_questions(
        scope=scope,
        sources=sources,
        type_counts=type_counts,
        allowed_choice_types=allowed_choices,
    )

    if cancel_event is not None and cancel_event.is_set():
        raise QuizCancelledError("组卷任务已取消。")

    shortfall_total = sum(remaining.values())
    cat_labels = {
        "choice": "选择题",
        "true_false": "判断题",
        "fill_blank": "填空题",
        "qa": "问答题",
    }
    if shortfall_total > 0 and "new" not in sources:
        parts = [
            f"{cat_labels[c]}缺 {remaining[c]} 道"
            for c in CATEGORIES
            if remaining[c] > 0
        ]
        raise ValidationError(
            f"已选历史题库题量不足（{'、'.join(parts)}）。请勾选「新题」补充，或调整各题型数量。",
            details={"shortfalls": remaining},
        )

    session_id = uuid.uuid4().hex
    newly_inserted: list[dict[str, Any]] = []
    summary = ""
    used_mock = bool(mock_mode)
    dedup_skipped = 0

    if shortfall_total > 0:
        notes = body.get("notes") or []
        if not notes:
            raise ValidationError(
                "历史题库不足，需要命制新题，请先勾选至少一条笔记。",
                details={"shortfalls": remaining},
            )
        if not used_mock and not str(ai_config.get("apiKey") or "").strip():
            raise AuthMissingError("需要命制新题，请填写 AI API Key 或开启“免 Key 演示模式”。")

        if progress_cb:
            progress_cb(35.0, "generating", f"从历史题库抽得 {len(drawn)} 题，正在调用 AI 补充 {shortfall_total} 道新题…")

        book_obj = body.get("book") or {}
        note_keys, book_ids = _extract_note_keys(notes, book_obj)
        existing_stems = ports().questions.get_existing_stems_for_notes(note_keys, book_ids=book_ids, limit=60)

        gen_res = generate_typed_questions(
            book=book_obj,
            notes=notes,
            type_counts=remaining,
            allowed_choice_types=allowed_choices,
            difficulty=str(body.get("difficulty") or "medium"),
            ai_config=ai_config,
            mock_mode=used_mock,
            existing_stems=existing_stems,
        )

        if cancel_event is not None and cancel_event.is_set():
            raise QuizCancelledError("组卷任务已取消，新题未写入正式会话。")

        summary = gen_res.get("summary") or ""
        used_mock = bool(gen_res.get("mockMode"))
        dedup_skipped = int(gen_res.get("dedupSkippedCount") or 0)
        source_mode = str(scope.get("mode") or "book")
        to_insert = []
        for item in gen_res.get("questions") or []:
            item["sessionId"] = session_id
            item["sourceMode"] = source_mode
            to_insert.append(item)

        if progress_cb:
            progress_cb(82.0, "persisting", "正在写入题库与组卷会话记录…")
        newly_inserted = ports().questions.insert_questions(to_insert)

    all_questions = drawn + newly_inserted
    for idx, q in enumerate(all_questions, start=1):
        q["quizNumber"] = idx

    ports().questions.create_quiz_session(
        session_id,
        scheme_id=str(body.get("schemeId") or ""),
        scheme_name=str(body.get("schemeName") or ""),
        source_mode=str(scope.get("mode") or "book"),
        scope=scope,
        difficulty=str(body.get("difficulty") or "medium"),
        total_questions=len(all_questions),
        is_mock=used_mock,
    )

    if not summary:
        book_title = (body.get("book") or {}).get("title") or "精选笔记"
        summary = f"本次从《{book_title}》组建了 {len(all_questions)} 道温习题"

    if progress_cb:
        progress_cb(100.0, "completed", f"组卷完成，共 {len(all_questions)} 道题")

    logger.info(
        "assemble_quiz session=%s drawn=%s generated=%s dedup_skipped=%s mock=%s",
        session_id,
        len(drawn),
        len(newly_inserted),
        dedup_skipped,
        used_mock,
    )

    return {
        "sessionId": session_id,
        "summary": summary,
        "mockMode": used_mock,
        "questions": all_questions,
        "drawnCount": len(drawn),
        "generatedCount": len(newly_inserted),
        "dedupSkippedCount": dedup_skipped,
    }
