"""Question deduplication and heuristic quality scoring utilities."""

from __future__ import annotations

from difflib import SequenceMatcher
import re
from typing import Any


def normalize_stem_for_dedup(stem: str) -> str:
    """Normalize a question stem by stripping mock prefixes, quotes, and punctuation."""
    s = str(stem or "").strip()
    s = re.sub(r"^[（(](?:演示[^）)]*|AI)[）)]\s*", "", s)
    s = re.sub(r"[\s，,。\.、；;：:！!？\?\"'“”‘’（）\(\)《》【】\[\]「」\-—…_]+", "", s)
    return s.lower()


def _char_bigrams(text: str) -> set[str]:
    if len(text) < 2:
        return {text} if text else set()
    return {text[i : i + 2] for i in range(len(text) - 1)}


def compute_stem_similarity(stem_a: str, stem_b: str) -> float:
    """Compute a hybrid normalized stem similarity in `[0.0, 1.0]`."""
    na = normalize_stem_for_dedup(stem_a)
    nb = normalize_stem_for_dedup(stem_b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0

    bg_a = _char_bigrams(na)
    bg_b = _char_bigrams(nb)
    jaccard = len(bg_a & bg_b) / max(1, len(bg_a | bg_b))
    seq_ratio = SequenceMatcher(None, na, nb).ratio()
    return round(max(jaccard, seq_ratio * 0.96), 4)


def filter_duplicate_questions(
    candidates: list[dict[str, Any]],
    existing_stems: list[str] | None = None,
    threshold: float = 0.72,
) -> tuple[list[dict[str, Any]], int]:
    """Filter out questions whose stems duplicate `existing_stems` or earlier candidates."""
    seen: list[str] = [str(s) for s in (existing_stems or []) if str(s or "").strip()]
    kept: list[dict[str, Any]] = []
    skipped = 0

    for item in candidates:
        stem = str(item.get("stem") or item.get("question") or "").strip()
        if not stem:
            skipped += 1
            continue
        is_dup = any(compute_stem_similarity(stem, prev) >= threshold for prev in seen)
        if is_dup:
            skipped += 1
            continue
        seen.append(stem)
        kept.append(item)

    return kept, skipped


def score_question_quality(
    question: dict[str, Any],
    source_note: dict[str, Any] | None = None,
) -> tuple[float, str]:
    """Compute an automated heuristic quality score (`0..100`) and concise diagnostics."""
    score = 65.0
    notes: list[str] = []

    stem = str(question.get("stem") or question.get("question") or "").strip()
    q_cat = str(question.get("questionCategory") or "choice")
    options = question.get("options") or []
    std = str(question.get("standardAnswer") or "").strip()
    explanation = str(question.get("explanation") or "").strip()
    rubric = str(question.get("scoringRubric") or "").strip()
    quote = str(question.get("source_quote") or (source_note or {}).get("text") or "").strip()

    stem_len = len(normalize_stem_for_dedup(stem))
    if 16 <= stem_len <= 180:
        score += 10.0
    elif stem_len < 10:
        score -= 22.0
        notes.append("题干过短")
    elif stem_len > 260:
        score -= 6.0
        notes.append("题干偏长")

    if len(explanation) >= 16:
        score += 8.0
    elif len(explanation) < 5:
        score -= 8.0
        notes.append("缺少解析")

    if quote:
        score += 5.0
        q_chars = set(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", quote.lower()))
        s_chars = set(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", (stem + " " + explanation).lower()))
        if q_chars and s_chars:
            overlap = len(q_chars & s_chars) / max(1, min(len(q_chars), 20))
            if overlap >= 0.25:
                score += 6.0
            elif overlap < 0.08:
                score -= 8.0
                notes.append("与原文关联偏弱")
    else:
        score -= 10.0
        notes.append("缺少原文引用")

    if q_cat == "choice":
        cleaned_opts = [
            re.sub(r"^[A-Da-d][\.、\s\)]+", "", str(opt)).strip()
            for opt in options
            if str(opt).strip()
        ]
        if len(cleaned_opts) == 4 and len(set(cleaned_opts)) == 4:
            score += 6.0
        else:
            score -= 15.0
            notes.append("选项不足或存在重复")
        if any("以上说法均不完全准确" in o or "以上均不准确" in o for o in cleaned_opts):
            score -= 6.0
            notes.append("包含占位干扰项")
    elif q_cat == "true_false":
        if std in ("A", "B"):
            score += 5.0
        else:
            score -= 12.0
            notes.append("判断题答案格式异常")
    elif q_cat in ("fill_blank", "qa"):
        if std:
            score += 3.0
        else:
            score -= 10.0
            notes.append("缺少参考答案")
        if len(rubric) >= 12:
            score += 5.0
        else:
            score -= 10.0
            notes.append("缺少评分细则")

    if bool(question.get("isMock")):
        score = min(score, 78.0)

    final_score = round(max(0.0, min(100.0, score)), 1)
    summary = "；".join(notes) if notes else "结构完整，与笔记关联清晰"
    return final_score, summary
