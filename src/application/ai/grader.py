"""Grading, wrong-answer clarification, and appeal review handlers."""

from __future__ import annotations

import json
from typing import Any

from domain.errors import AIError
from .llm_client import call_chat_completion, extract_json_object, record_mock_usage
from domain.normalizer import _normalize_letters, normalize_fill_text
from .prompts import (
    APPEAL_REVIEW_SYSTEM,
    CLARIFY_WRONG_SYSTEM,
    GRADE_FILL_SYSTEM,
    GRADE_OPEN_SYSTEM,
    GRADE_QA_RUBRIC_SYSTEM,
)


def score_objective_question(
    question_type: str,
    standard_answer: str,
    user_answer: str,
    max_score: float = 100.0,
) -> dict[str, Any]:
    """Score choice (`single_choice`, `multiple_choice`, `indefinite_choice`) and `true_false`."""
    valid = ("A", "B") if question_type == "true_false" else ("A", "B", "C", "D")
    std = _normalize_letters(standard_answer, valid)
    usr = _normalize_letters(user_answer, valid)

    if question_type in ("single_choice", "true_false"):
        is_full = bool(usr and usr == std)
        score = float(max_score) if is_full else 0.0
        return {
            "score": score,
            "maxScore": float(max_score),
            "isFullScore": is_full,
            "isPartial": False,
            "normalizedUserAnswer": usr,
            "normalizedStandardAnswer": std,
        }

    u_set = set(usr)
    s_set = set(std)
    if u_set and u_set == s_set:
        return {
            "score": float(max_score),
            "maxScore": float(max_score),
            "isFullScore": True,
            "isPartial": False,
            "normalizedUserAnswer": usr,
            "normalizedStandardAnswer": std,
        }
    if u_set and u_set.issubset(s_set):
        return {
            "score": round(float(max_score) / 2.0, 2),
            "maxScore": float(max_score),
            "isFullScore": False,
            "isPartial": True,
            "normalizedUserAnswer": usr,
            "normalizedStandardAnswer": std,
        }
    return {
        "score": 0.0,
        "maxScore": float(max_score),
        "isFullScore": False,
        "isPartial": False,
        "normalizedUserAnswer": usr,
        "normalizedStandardAnswer": std,
    }


def _mock_grade_answer(question: dict[str, Any], user_answer: str) -> dict[str, Any]:
    cleaned = user_answer.strip()
    ref_answer = str(question.get("answer") or "")
    quote = str(question.get("source_quote") or "")

    ref_chars = set(ch for ch in (ref_answer + quote) if "\u4e00" <= ch <= "\u9fff")
    user_chars = set(ch for ch in cleaned if "\u4e00" <= ch <= "\u9fff")
    overlap = len(ref_chars & user_chars) / max(1, min(len(ref_chars), 25))

    length_bonus = min(35, len(cleaned) // 3)
    score = int(min(95, max(45, 45 + length_bonus + overlap * 20)))

    if score >= 80:
        verdict = "掌握良好（演示评分）"
    elif score >= 65:
        verdict = "理解基本到位（演示评分）"
    else:
        verdict = "建议再回顾原文（演示评分）"

    record_mock_usage("grade_answer", len(cleaned))
    return {
        "score": score,
        "verdict": verdict,
        "strengths": [
            "完成了主动回忆输出，用自己的表达梳理了观点。"
            if len(cleaned) >= 15
            else "给出了初步回答方向。"
        ],
        "improvements": [
            "当前为免 Key 演示评分；配置真实 AI Key 后，可获得结合原笔记细节的逐点批改。",
            "可尝试补充一个具体案例或边界条件，加深记忆提取线索。",
        ],
        "key_takeaway": quote[:60] + ("……" if len(quote) > 60 else "") or "结合原文核心概念做一次迁移复述。",
        "mockMode": True,
    }


def grade_answer(
    book: dict[str, Any],
    question: dict[str, Any],
    user_answer: str,
    ai_config: dict[str, Any] | None = None,
    mock_mode: bool = False,
) -> dict[str, Any]:
    """Grade an open-ended review answer against the note quote and reference answer."""
    cleaned_answer = (user_answer or "").strip()
    if not cleaned_answer:
        raise AIError("请先输入你的回答再提交点评。")

    if mock_mode:
        return _mock_grade_answer(question or {}, cleaned_answer)

    cfg = ai_config or {}
    book_title = (book or {}).get("title") or "所选书籍"

    user_prompt = f"""书籍：《{book_title}》
题目：{question.get("question", "")}
原笔记摘录：{question.get("source_quote", "")}
参考答案要点：{question.get("answer", "")}

用户作答：
{cleaned_answer}

请严格返回以下 JSON 格式：
{{
  "score": 85,
  "verdict": "简短总评标签（如：掌握扎实 / 理解到位 / 抓住了部分要点 / 仍有偏差）",
  "strengths": ["答对或有亮点的部分（1-2条）"],
  "improvements": ["可以补充或修正的地方（1-2条）"],
  "key_takeaway": "一句话核心记忆点"
}}"""

    content = call_chat_completion(
        base_url=str(cfg.get("baseUrl") or ""),
        api_key=str(cfg.get("apiKey") or ""),
        model=str(cfg.get("model") or ""),
        messages=[
            {"role": "system", "content": GRADE_OPEN_SYSTEM},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.4,
        operation="grade_answer",
    )

    parsed = extract_json_object(content)
    try:
        score = int(round(float(parsed.get("score", 75))))
    except (TypeError, ValueError):
        score = 75
    score = max(0, min(100, score))

    strengths = parsed.get("strengths")
    if not isinstance(strengths, list):
        strengths = [str(strengths)] if strengths else []
    improvements = parsed.get("improvements")
    if not isinstance(improvements, list):
        improvements = [str(improvements)] if improvements else []

    return {
        "score": score,
        "verdict": str(parsed.get("verdict") or "已完成批改").strip(),
        "strengths": [str(s).strip() for s in strengths if str(s).strip()],
        "improvements": [str(s).strip() for s in improvements if str(s).strip()],
        "key_takeaway": str(parsed.get("key_takeaway") or "").strip(),
        "mockMode": False,
    }


def grade_fill_blank(
    question: dict[str, Any],
    user_answer: str,
    ai_config: dict[str, Any] | None = None,
    mock_mode: bool = False,
) -> dict[str, Any]:
    """Grade fill-in-the-blank: exact match gets 100, otherwise AI scores 0..100."""
    cleaned = (user_answer or "").strip()
    if not cleaned:
        raise AIError("请先填写填空答案再提交。")

    std = str(question.get("standardAnswer") or "").strip()
    acceptable = [std, *[str(a) for a in (question.get("acceptableAnswers") or [])]]
    norm_user = normalize_fill_text(cleaned)
    for cand in acceptable:
        if cand and normalize_fill_text(cand) == norm_user:
            return {
                "score": 100.0,
                "maxScore": 100.0,
                "isFullScore": True,
                "isPartial": False,
                "gradingMode": "exact",
                "verdict": "回答完全正确",
                "reason": "与标准答案一致。",
                "mockMode": mock_mode,
            }

    if mock_mode:
        std_chars = set(ch for ch in normalize_fill_text(std))
        usr_chars = set(ch for ch in norm_user)
        overlap = len(std_chars & usr_chars) / max(1, len(std_chars))
        score = float(int(round(overlap * 80))) if overlap > 0 else 0.0
        record_mock_usage("grade_fill_blank", len(cleaned))
        return {
            "score": score,
            "maxScore": 100.0,
            "isFullScore": False,
            "isPartial": score > 0,
            "gradingMode": "ai_mock",
            "verdict": "AI 模拟判定（未完全匹配标准答案）" if score > 0 else "回答有误",
            "reason": f"演示评分：参考答案为「{std}」，当前作答字面未完全匹配（重合度 {int(overlap * 100)}%）。",
            "mockMode": True,
        }

    cfg = ai_config or {}
    user_prompt = f"""题干：{question.get("stem") or question.get("question") or ""}
标准答案：{std}
可接受表述：{json.dumps(acceptable, ensure_ascii=False)}
打分依据：{question.get("scoringRubric") or ""}
原笔记摘录：{question.get("source_quote") or ""}

用户作答：{cleaned}

请返回 JSON：
{{
  "score": 0到100之间的整数,
  "verdict": "简短评价（如：语义一致 / 部分命中 / 偏差较大）",
  "reason": "一句说明判分理由"
}}"""

    content = call_chat_completion(
        base_url=str(cfg.get("baseUrl") or ""),
        api_key=str(cfg.get("apiKey") or ""),
        model=str(cfg.get("model") or ""),
        messages=[
            {"role": "system", "content": GRADE_FILL_SYSTEM},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.2,
        operation="grade_fill_blank",
    )
    parsed = extract_json_object(content)
    try:
        score = float(max(0, min(100, int(round(float(parsed.get("score", 0)))))))
    except (TypeError, ValueError):
        score = 0.0

    is_full = score >= 100.0
    return {
        "score": score,
        "maxScore": 100.0,
        "isFullScore": is_full,
        "isPartial": 0.0 < score < 100.0,
        "gradingMode": "ai",
        "verdict": str(parsed.get("verdict") or ("回答正确" if is_full else "AI 判定得分")).strip(),
        "reason": str(parsed.get("reason") or "").strip(),
        "mockMode": False,
    }


def grade_qa_with_rubric(
    question: dict[str, Any],
    user_answer: str,
    ai_config: dict[str, Any] | None = None,
    mock_mode: bool = False,
) -> dict[str, Any]:
    """Grade Q&A strictly using the pre-generated `scoringRubric`."""
    cleaned = (user_answer or "").strip()
    if not cleaned:
        raise AIError("请先输入你的回答再提交。")

    rubric = str(question.get("scoringRubric") or "按核心要点覆盖度与逻辑完整性打分（满分100分）。").strip()
    ref_answer = str(question.get("standardAnswer") or "").strip()
    quote = str(question.get("source_quote") or "").strip()

    if mock_mode:
        mock_res = _mock_grade_answer(
            {"answer": ref_answer, "source_quote": quote},
            cleaned,
        )
        score = float(mock_res["score"])
        return {
            "score": score,
            "maxScore": 100.0,
            "isFullScore": score >= 100.0,
            "isPartial": 0.0 < score < 100.0,
            "gradingMode": "ai_mock",
            "verdict": mock_res["verdict"],
            "strengths": mock_res["strengths"],
            "improvements": mock_res["improvements"],
            "key_takeaway": mock_res["key_takeaway"],
            "rubricUsed": rubric,
            "mockMode": True,
        }

    cfg = ai_config or {}
    user_prompt = f"""书籍：《{question.get("bookTitle") or "所选书籍"}》
题干：{question.get("stem") or question.get("question") or ""}
命题打分依据（必须严格据此打分）：
{rubric}

参考答案要点：{ref_answer}
原笔记摘录：{quote}

用户作答：
{cleaned}

请严格返回以下 JSON：
{{
  "score": 85,
  "verdict": "简短总评",
  "strengths": ["结合打分依据答对的亮点（1-2条）"],
  "improvements": ["对照打分依据仍可补充之处（1-2条）"],
  "key_takeaway": "一句话核心记忆点"
}}"""

    content = call_chat_completion(
        base_url=str(cfg.get("baseUrl") or ""),
        api_key=str(cfg.get("apiKey") or ""),
        model=str(cfg.get("model") or ""),
        messages=[
            {"role": "system", "content": GRADE_QA_RUBRIC_SYSTEM},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.3,
        operation="grade_qa",
    )
    parsed = extract_json_object(content)
    try:
        score = float(max(0, min(100, int(round(float(parsed.get("score", 70)))))))
    except (TypeError, ValueError):
        score = 70.0

    strengths = parsed.get("strengths")
    if not isinstance(strengths, list):
        strengths = [str(strengths)] if strengths else []
    improvements = parsed.get("improvements")
    if not isinstance(improvements, list):
        improvements = [str(improvements)] if improvements else []

    return {
        "score": score,
        "maxScore": 100.0,
        "isFullScore": score >= 100.0,
        "isPartial": 0.0 < score < 100.0,
        "gradingMode": "ai",
        "verdict": str(parsed.get("verdict") or "已完成批改").strip(),
        "strengths": [str(s).strip() for s in strengths if str(s).strip()],
        "improvements": [str(s).strip() for s in improvements if str(s).strip()],
        "key_takeaway": str(parsed.get("key_takeaway") or "").strip(),
        "rubricUsed": rubric,
        "mockMode": False,
    }


def clarify_wrong_answer(
    question: dict[str, Any],
    user_answer: str,
    ai_config: dict[str, Any] | None = None,
    mock_mode: bool = False,
) -> str:
    """Explain why the user's wrong answer/option is incorrect and clarify the right concept."""
    if mock_mode:
        std = question.get("standardAnswer") or ""
        quote = question.get("source_quote") or ""
        record_mock_usage("clarify", len(quote))
        return (
            f"【演示答疑】你的作答「{user_answer or '未作答'}」与标准答案「{std}」存在偏差。\n"
            f"1. 关键纠偏：请重点对比原文「{quote[:100]}{'……' if len(quote) > 100 else ''}」所界定的因果方向与条件。\n"
            f"2. 题目解析：{question.get('explanation') or '配置真实 AI Key 后可获得针对错选选项的逐项剖析。'}"
        )

    cfg = ai_config or {}
    opts = "\n".join(question.get("options") or [])
    opts_block = f"选项：\n{opts}\n" if opts else ""
    prompt = f"""用户在复习以下题目时给出了错误作答，请你作为导师进行清晰、有针对性的答疑：

书籍：《{question.get("bookTitle") or ""}》
题干：{question.get("stem") or question.get("question") or ""}
{opts_block}标准答案：{question.get("standardAnswer") or ""}
原笔记原文：{question.get("source_quote") or ""}
用户作答：{user_answer}

请直接用中文简明扼要地解释：
1. 为什么用户的作答有误或不够完整（点出具体误区）；
2. 结合原笔记原文，为什么标准答案才是准确的。"""

    return call_chat_completion(
        base_url=str(cfg.get("baseUrl") or ""),
        api_key=str(cfg.get("apiKey") or ""),
        model=str(cfg.get("model") or ""),
        messages=[
            {"role": "system", "content": CLARIFY_WRONG_SYSTEM},
            {"role": "user", "content": prompt},
        ],
        temperature=0.4,
        operation="clarify",
    ).strip()


def respond_to_appeal(
    question: dict[str, Any],
    user_answer: str = "",
    user_message: str = "",
    ai_config: dict[str, Any] | None = None,
    mock_mode: bool = False,
) -> str:
    """Respond to a user appeal about ambiguous phrasing, options, or grading."""
    if mock_mode:
        quote = question.get("source_quote") or ""
        record_mock_usage("appeal", len(quote))
        return (
            f"【演示申诉答疑】我已结合原笔记语境重新核对本题：\n"
            f"- 命题依据原文：「{quote[:110]}{'……' if len(quote) > 110 else ''}」\n"
            f"- 核查说明：{question.get('explanation') or '本题意在检验上述原文的核心逻辑与边界条件。'}\n"
            f"如果你认为该说明消除了疑问，请点击「认可，继续答题」；如果认为题目表述或选项确有缺陷，请点击「不认可，作废本题」。"
        )

    cfg = ai_config or {}
    opts = "\n".join(question.get("options") or [])
    opts_block = f"选项：\n{opts}\n" if opts else ""
    extra_msg = f"\n用户补充说明：{user_message}" if user_message.strip() else ""
    extra_ans = f"\n用户当前作答：{user_answer}" if user_answer.strip() else ""

    prompt = f"""用户对以下复习题的表述、选项设置或答案存在疑惑，发起了「申诉」。请你结合原笔记上下文重新审视并客观答疑：

书籍：《{question.get("bookTitle") or ""}》
题型：{question.get("questionType") or ""}
题干：{question.get("stem") or question.get("question") or ""}
{opts_block}预设标准答案：{question.get("standardAnswer") or ""}
原笔记原文：{question.get("source_quote") or ""}
个人当时想法：{question.get("source_thought") or "无"}{extra_ans}{extra_msg}

请诚实、客观地给出说明：
1. 解释命题时是如何从原笔记语境推导出题干、各选项与答案的；
2. 如果题目表述确实存在歧义、选项重叠或脱离原文之处，请坦诚指出，以便用户决定是否作废本题。"""

    return call_chat_completion(
        base_url=str(cfg.get("baseUrl") or ""),
        api_key=str(cfg.get("apiKey") or ""),
        model=str(cfg.get("model") or ""),
        messages=[
            {"role": "system", "content": APPEAL_REVIEW_SYSTEM},
            {"role": "user", "content": prompt},
        ],
        temperature=0.3,
        operation="appeal",
    ).strip()
