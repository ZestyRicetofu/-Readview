"""Answer submission, grading, favorites, wrong-answer clarification, and appeals service."""

from __future__ import annotations

from typing import Any

from application.ai import (
    clarify_wrong_answer,
    grade_answer,
    grade_fill_blank,
    grade_qa_with_rubric,
    normalize_fill_text,
    respond_to_appeal,
    score_objective_question,
)
from application.context import ports
from domain.errors import AuthMissingError, NotFoundError, ValidationError


def grade_simple_answer(
    *,
    book: dict[str, Any],
    question: dict[str, Any],
    user_answer: str,
    ai_config: dict[str, Any],
    mock_mode: bool,
) -> dict[str, Any]:
    """Grade standalone open answer via legacy mode."""
    if not mock_mode and not str(ai_config.get("apiKey") or "").strip():
        raise AuthMissingError("请填写 AI API Key，或开启“免 Key 演示模式”。")
    return grade_answer(
        book=book or {},
        question=question or {},
        user_answer=str(user_answer or ""),
        ai_config=ai_config,
        mock_mode=bool(mock_mode),
    )


def submit_answer(
    *,
    question_id: int,
    session_id: str,
    user_answer: str,
    ai_config: dict[str, Any],
    mock_mode: bool,
) -> dict[str, Any]:
    """Score a persisted question attempt, persist SM-2 update, and return updated question + result."""
    q = ports().questions.get_question(int(question_id or 0))
    if not q:
        raise NotFoundError("题目不存在。")
    if q.get("isVoided"):
        raise ValidationError("该题目已作废，无法继续作答。")

    ans_str = str(user_answer or "")
    cat = q["questionCategory"]

    if cat in ("choice", "true_false"):
        if not ans_str.strip():
            raise ValidationError("请先选择选项再提交。")
        res = score_objective_question(
            q["questionType"],
            q["standardAnswer"],
            ans_str,
            q["maxScore"],
        )
        grading_mode = "exact"
        feedback = {
            "verdict": (
                "回答正确"
                if res["isFullScore"]
                else ("部分正确（得一半分）" if res["isPartial"] else "回答有误")
            ),
            "normalizedUserAnswer": res["normalizedUserAnswer"],
            "normalizedStandardAnswer": res["normalizedStandardAnswer"],
        }
        result_payload = {**res, **feedback}
    elif cat == "fill_blank":
        if not ans_str.strip():
            raise ValidationError("请先填写答案再提交。")
        std = str(q.get("standardAnswer") or "").strip()
        acceptable = [std, *[str(a) for a in (q.get("acceptableAnswers") or [])]]
        exact_hit = any(
            cand and normalize_fill_text(cand) == normalize_fill_text(ans_str)
            for cand in acceptable
        )
        if not exact_hit and not mock_mode and not str(ai_config.get("apiKey") or "").strip():
            raise AuthMissingError(
                "答案与参考答案字面不完全一致，需要 AI 判定得分。请配置 AI API Key 或开启演示模式。"
            )
        result_payload = grade_fill_blank(
            q, ans_str, ai_config=ai_config, mock_mode=bool(mock_mode)
        )
        grading_mode = result_payload.get("gradingMode") or "ai"
    else:
        if not ans_str.strip():
            raise ValidationError("请先输入回答再提交。")
        if not mock_mode and not str(ai_config.get("apiKey") or "").strip():
            raise AuthMissingError(
                "问答题需要 AI 依据打分依据评分，请配置 AI API Key 或开启演示模式。"
            )
        result_payload = grade_qa_with_rubric(
            q, ans_str, ai_config=ai_config, mock_mode=bool(mock_mode)
        )
        grading_mode = result_payload.get("gradingMode") or "ai"

    updated_q = ports().questions.record_attempt(
        question_id=int(question_id),
        session_id=str(session_id or ""),
        user_answer=ans_str,
        score=float(result_payload["score"]),
        max_score=float(result_payload["maxScore"]),
        is_full_score=bool(result_payload["isFullScore"]),
        is_partial=bool(result_payload.get("isPartial", False)),
        grading_mode=grading_mode,
        feedback=result_payload,
    )
    return {"question": updated_q, "result": result_payload}


def toggle_favorite(question_id: int, is_favorite: bool) -> dict[str, Any]:
    """Mark or unmark a question as favorite."""
    updated_q = ports().questions.set_favorite(int(question_id or 0), bool(is_favorite))
    return {"question": updated_q}


def clarify_question(
    *,
    question_id: int,
    user_answer: str,
    ai_config: dict[str, Any],
    mock_mode: bool,
) -> dict[str, Any]:
    """Generate a targeted wrong-answer explanation and record it."""
    qid = int(question_id or 0)
    q = ports().questions.get_question(qid)
    if not q:
        raise NotFoundError("题目不存在。")
    if not mock_mode and not str(ai_config.get("apiKey") or "").strip():
        raise AuthMissingError("错题答疑需要 AI API Key，请配置或开启演示模式。")
    ans = str(user_answer or "")
    reply = clarify_wrong_answer(q, ans, ai_config=ai_config, mock_mode=bool(mock_mode))
    appeal_id = ports().questions.create_appeal(qid, "clarify", ans, "", reply)
    return {"appealId": appeal_id, "explanation": reply}


def submit_appeal(
    *,
    question_id: int,
    user_answer: str,
    user_message: str,
    ai_config: dict[str, Any],
    mock_mode: bool,
) -> dict[str, Any]:
    """Run AI review for an appealed question and store the appeal record."""
    qid = int(question_id or 0)
    q = ports().questions.get_question(qid)
    if not q:
        raise NotFoundError("题目不存在。")
    if not mock_mode and not str(ai_config.get("apiKey") or "").strip():
        raise AuthMissingError("申诉答疑需要 AI API Key，请配置或开启演示模式。")
    ans = str(user_answer or "")
    msg = str(user_message or "")
    reply = respond_to_appeal(
        q,
        user_answer=ans,
        user_message=msg,
        ai_config=ai_config,
        mock_mode=bool(mock_mode),
    )
    appeal_id = ports().questions.create_appeal(qid, "appeal", ans, msg, reply)
    return {"appealId": appeal_id, "response": reply}


def resolve_appeal(
    *,
    appeal_id: int,
    question_id: int,
    accepted: bool,
    void_reason: str = "",
) -> dict[str, Any]:
    """Resolve an appeal as accepted or voided."""
    updated_q = ports().questions.resolve_appeal(
        int(appeal_id or 0),
        int(question_id or 0),
        bool(accepted),
        void_reason=str(void_reason or ""),
    )
    return {"question": updated_q, "accepted": bool(accepted)}
