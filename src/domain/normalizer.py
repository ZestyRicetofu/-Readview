"""Note classification, highlight filtering, prompt formatting, and output normalization."""

from __future__ import annotations

import re
from typing import Any

from .errors import AIError


def _norm_heading(value: str) -> str:
    cleaned = re.sub(r"[\s\"'“”‘’《》【】\[\]「」『』]+", "", str(value or ""))
    cleaned = re.sub(r"[。！？!?；;，,：:\.．\-—]+$", "", cleaned)
    return cleaned.lower()


def classify_note_for_quiz(note: dict[str, Any]) -> str:
    """Classify a WeRead note as `empty`, `title_only`, `word_only`, or `substantive`."""
    text = str(note.get("text") or "").strip()
    thought = str(note.get("thought") or "").strip()
    chapter_title = str(note.get("chapterTitle") or "").strip()
    book_title = str(note.get("bookTitle") or "").strip()

    if not text and not thought:
        return "empty"

    if thought:
        thought_core = re.sub(
            r"[\s，,。\.、；;：:！!？\?\"'“”‘’（）\(\)《》【】\[\]\-—…]+",
            "",
            thought,
        )
        latin_words = re.findall(r"[A-Za-z]+", thought)
        if len(thought_core) >= 6 or len(latin_words) >= 2:
            return "substantive"

    if not text:
        return "substantive"

    has_sentence_end = bool(re.search(r"[。！？!?；;]", text))
    norm_text = _norm_heading(text)
    norm_chapter = _norm_heading(chapter_title)
    norm_book = _norm_heading(book_title)

    if norm_chapter and norm_text and not has_sentence_end:
        if norm_text == norm_chapter or (len(norm_text) >= 2 and norm_text in norm_chapter):
            return "title_only"

    if norm_book and norm_text and not has_sentence_end and norm_text == norm_book:
        return "title_only"

    if not has_sentence_end:
        if len(text) <= 40 and re.match(
            r"^(?:Chapter|Part|Section|Book|Prologue|Epilogue|Preface|Introduction|Conclusion|Appendix)\b",
            text,
            re.IGNORECASE,
        ):
            return "title_only"
        if len(text) <= 32:
            if re.match(r"^第[一二三四五六七八九十百千万零〇两0-9]+[章节回卷篇部节讲课集幕折]", text):
                return "title_only"
            if re.match(
                r"^(?:序言?|前言|后记|跋|引子|引言|导言|导论|绪论|目录|附录|结语|尾声|致谢|自序|译序|代序|楔子|卷首语|参考文献|注释|版权信息)(?:[\s:：·\-—].*)?$",
                text,
            ):
                return "title_only"
            if (
                len(text) <= 24
                and not re.search(r"[，,。！？!?；;]", text)
                and re.match(r"^(?:[0-9]+(?:\.[0-9]+)*|[一二三四五六七八九十]+)[、\.．\s]+\S+", text)
            ):
                return "title_only"

    has_clause_punct = bool(re.search(r"[。！？!?；;，,：:]", text))
    if not has_clause_punct:
        if re.search(r"[\u4e00-\u9fff]", text):
            eff_len = len(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", text))
            if 1 <= eff_len <= 6:
                return "word_only"
        else:
            words = [w for w in re.split(r"\s+", text) if w]
            if 1 <= len(words) <= 3 and len(text) <= 28:
                return "word_only"

    return "substantive"


def prepare_notes_for_generation(notes: list[dict[str, Any]]) -> dict[str, Any]:
    """Filter out title-only highlights and separate word-only highlights from substantive notes."""
    substantive: list[dict[str, Any]] = []
    word_only: list[dict[str, Any]] = []
    skipped_titles: list[dict[str, Any]] = []

    for note in notes:
        kind = classify_note_for_quiz(note)
        if kind == "empty":
            continue
        if kind == "title_only":
            skipped_titles.append(note)
        elif kind == "word_only":
            word_only.append(note)
        else:
            substantive.append(note)

    usable = substantive + word_only
    if not usable:
        if skipped_titles:
            raise AIError("所选划线均为章节标题或目录式简单划线，无法据此命题，请勾选包含正文观点或个人想法的笔记。")
        raise AIError("所选笔记缺少有效文本内容，无法命题。")

    return {
        "notes": usable,
        "substantive": substantive,
        "wordOnly": word_only,
        "skippedTitleCount": len(skipped_titles),
        "wordOnlyMode": len(substantive) == 0 and len(word_only) > 0,
    }


def _format_notes_for_prompt(notes: list[dict[str, Any]], max_chars: int = 12000) -> str:
    blocks: list[str] = []
    total_len = 0
    for idx, note in enumerate(notes, start=1):
        chapter = (note.get("chapterTitle") or "未归类").strip()
        book_title = (note.get("bookTitle") or "").strip()
        note_date = (note.get("matchedDate") or note.get("date") or "").strip()
        text = (note.get("text") or "").strip()
        thought = (note.get("thought") or "").strip()
        if not text and not thought:
            continue

        header_parts = [f"[{idx}]"]
        if book_title:
            header_parts.append(f"书籍：《{book_title}》")
        header_parts.append(f"章节：{chapter}")
        if note_date:
            header_parts.append(f"日期：{note_date}")
        if classify_note_for_quiz(note) == "word_only":
            header_parts.append("【简单词语划线：仅限字音/字形/易错字词直接相关命题，严禁脑补上下文或命制观点理解题】")
        lines = [" ".join(header_parts)]
        if text:
            lines.append(f"摘录：{text}")
        if thought:
            lines.append(f"个人想法：{thought}")
        block = "\n".join(lines)

        if total_len + len(block) > max_chars and blocks:
            break
        blocks.append(block)
        total_len += len(block) + 2

    return "\n\n".join(blocks)


def _normalize_choice_letter(answer: Any, options: list[str]) -> str:
    raw = str(answer or "").strip().upper()
    for ch in raw:
        if ch in ("A", "B", "C", "D"):
            return ch
    if options:
        return "A"
    return raw


def _normalize_question(idx: int, q: dict[str, Any]) -> dict[str, Any]:
    q_type = str(q.get("type") or "open").strip().lower()
    if q_type not in ("choice", "open"):
        q_type = "choice" if q.get("options") else "open"

    options: list[str] = []
    if q_type == "choice":
        raw_opts = q.get("options") or []
        letters = ["A", "B", "C", "D"]
        for opt_idx, opt in enumerate(raw_opts[:4]):
            opt_str = str(opt).strip()
            if not opt_str:
                continue
            prefix = f"{letters[opt_idx]}."
            if not re.match(r"^[A-Da-d][\.、\s\)]", opt_str):
                opt_str = f"{prefix} {opt_str}"
            options.append(opt_str)
        while len(options) < 4:
            options.append(f"{letters[len(options)]}. 以上均不准确")
        answer = _normalize_choice_letter(q.get("answer"), options)
    else:
        answer = str(q.get("answer") or "结合原文核心观点与个人思考作答即可。").strip()

    return {
        "id": idx,
        "type": q_type,
        "question": str(q.get("question") or "").strip(),
        "options": options,
        "answer": answer,
        "explanation": str(q.get("explanation") or "").strip(),
        "source_quote": str(q.get("source_quote") or "").strip(),
        "chapter": str(q.get("chapter") or "").strip(),
    }


def _category_for_type(q_type: str) -> str:
    if q_type in ("single_choice", "multiple_choice", "indefinite_choice"):
        return "choice"
    if q_type == "true_false":
        return "true_false"
    if q_type == "fill_blank":
        return "fill_blank"
    return "qa"


def _normalize_letters(raw: Any, valid_letters: tuple[str, ...] = ("A", "B", "C", "D")) -> str:
    found = []
    for ch in str(raw or "").upper():
        if ch in valid_letters and ch not in found:
            found.append(ch)
    order = {ch: idx for idx, ch in enumerate(valid_letters)}
    found.sort(key=lambda ch: order[ch])
    return "".join(found)


def normalize_fill_text(text: str) -> str:
    """Normalize fill-in-the-blank answers for exact match comparison."""
    cleaned = str(text or "").strip().lower()
    cleaned = re.sub(r"[\s，,。\.、；;：:！!？\?\"'“”‘’（）\(\)《》【】\[\]\-]+", "", cleaned)
    return cleaned


def _build_typed_note_item(
    raw_q: dict[str, Any],
    default_type: str,
    allowed_choice_types: list[str],
    book: dict[str, Any],
    notes: list[dict[str, Any]],
    difficulty: str,
    model_name: str,
    is_mock: bool,
) -> dict[str, Any]:
    q_type = str(raw_q.get("question_type") or raw_q.get("type") or default_type).strip().lower()
    alias_map = {
        "choice": allowed_choice_types[0],
        "single": "single_choice",
        "multiple": "multiple_choice",
        "multi": "multiple_choice",
        "indefinite": "indefinite_choice",
        "tf": "true_false",
        "judge": "true_false",
        "fill": "fill_blank",
        "blank": "fill_blank",
        "open": "qa",
    }
    q_type = alias_map.get(q_type, q_type)
    if q_type not in (
        "single_choice",
        "multiple_choice",
        "indefinite_choice",
        "true_false",
        "fill_blank",
        "qa",
    ):
        q_type = default_type

    if _category_for_type(q_type) == "choice" and q_type not in allowed_choice_types:
        q_type = allowed_choice_types[0]

    q_cat = _category_for_type(q_type)
    letters = ["A", "B", "C", "D"]
    options: list[str] = []
    acceptable_answers: list[str] = []

    if q_cat == "choice":
        raw_opts = raw_q.get("options") or []
        for idx, opt in enumerate(raw_opts[:4]):
            opt_str = str(opt).strip()
            if not opt_str:
                continue
            if not re.match(r"^[A-Da-d][\.、\s\)]", opt_str):
                opt_str = f"{letters[idx]}. {opt_str}"
            options.append(opt_str)
        while len(options) < 4:
            options.append(f"{letters[len(options)]}. 以上说法均不完全准确")

        std = _normalize_letters(raw_q.get("standard_answer") or raw_q.get("answer"), ("A", "B", "C", "D"))
        if q_type == "single_choice":
            std = std[:1] if std else "A"
        elif q_type == "multiple_choice":
            if len(std) < 2:
                std = "AB"
        else:
            std = std or "A"
    elif q_cat == "true_false":
        options = ["A. 正确", "B. 错误"]
        ans_raw = str(raw_q.get("standard_answer") or raw_q.get("answer") or "").strip().upper()
        if ans_raw in ("B", "FALSE", "F", "0", "错", "错误", "×", "NO"):
            std = "B"
        elif ans_raw in ("A", "TRUE", "T", "1", "对", "正确", "√", "YES"):
            std = "A"
        else:
            std = _normalize_letters(ans_raw, ("A", "B"))[:1] or "A"
    else:
        std = str(raw_q.get("standard_answer") or raw_q.get("answer") or "").strip()
        raw_acc = raw_q.get("acceptable_answers") or raw_q.get("acceptableAnswers") or []
        if isinstance(raw_acc, list):
            acceptable_answers = [str(a).strip() for a in raw_acc if str(a).strip()]
        if q_cat == "fill_blank" and not std:
            std = "核心概念"
        if q_cat == "qa" and not std:
            std = "结合原文观点与个人理解进行完整阐释。"

    scoring_rubric = str(raw_q.get("scoring_rubric") or raw_q.get("scoringRubric") or "").strip()
    if not scoring_rubric:
        if q_cat == "fill_blank":
            scoring_rubric = f"完全符合参考答案「{std}」得100分；语义等价或命中核心关键词酌情给50-80分；无关或概念错误得0分。"
        elif q_cat == "qa":
            scoring_rubric = "1. 核心概念与原文机制阐述准确（50分）；2. 逻辑清晰且能结合笔记或实际情境展开（30分）；3. 表达完整无关键遗漏（20分）。"

    source_quote = str(raw_q.get("source_quote") or "").strip()
    matched_notes: list[dict[str, Any]] = []
    raw_indices = raw_q.get("source_note_indices")
    if isinstance(raw_indices, list):
        for idx_val in raw_indices:
            try:
                pos = int(idx_val) - 1
            except (TypeError, ValueError):
                continue
            if 0 <= pos < len(notes) and notes[pos] not in matched_notes:
                matched_notes.append(notes[pos])

    if not matched_notes and source_quote:
        for n in notes:
            ntext = (n.get("text") or "").strip()
            if ntext and (source_quote in ntext or ntext in source_quote):
                matched_notes.append(n)
                break

    if not matched_notes and notes:
        matched_notes.append(notes[0])

    matched_note = matched_notes[0] if matched_notes else None
    if not source_quote and matched_note:
        source_quote = (matched_note.get("text") or matched_note.get("thought") or "").strip()

    note_book_id = str(
        (matched_note or {}).get("bookId")
        or (book or {}).get("bookId")
        or ""
    )
    note_book_title = str(
        (matched_note or {}).get("bookTitle")
        or (book or {}).get("title")
        or "未知书籍"
    )
    note_book_author = str(
        (matched_note or {}).get("bookAuthor")
        or (book or {}).get("author")
        or ""
    )
    chapter_title = str(
        raw_q.get("chapter")
        or (matched_note or {}).get("chapterTitle")
        or ""
    ).strip()
    note_date = str(
        (matched_note or {}).get("matchedDate")
        or (matched_note or {}).get("date")
        or ""
    ).strip()
    source_thought = str((matched_note or {}).get("thought") or "").strip()

    def _clean_note_id(raw_id: Any, bid: str) -> str:
        s = str(raw_id or "").strip()
        if bid and s.startswith(f"{bid}:"):
            return s.split(":", 1)[1]
        return s

    note_ids = [
        _clean_note_id(n.get("id"), str(n.get("bookId") or note_book_id))
        for n in matched_notes
        if n.get("id")
    ]
    primary_note_id = note_ids[0] if note_ids else ""
    source_note_key = f"{note_book_id}::{primary_note_id}" if (note_book_id or primary_note_id) else ""

    return {
        "bookId": note_book_id,
        "bookTitle": note_book_title,
        "bookAuthor": note_book_author,
        "chapterTitle": chapter_title,
        "chapter": chapter_title,
        "primaryNoteId": primary_note_id,
        "sourceNoteKey": source_note_key,
        "noteIds": note_ids,
        "noteDate": note_date,
        "source_quote": source_quote,
        "source_thought": source_thought,
        "questionType": q_type,
        "questionCategory": q_cat,
        "difficulty": difficulty,
        "stem": str(raw_q.get("stem") or raw_q.get("question") or "").strip(),
        "question": str(raw_q.get("stem") or raw_q.get("question") or "").strip(),
        "options": options,
        "standardAnswer": std,
        "acceptableAnswers": acceptable_answers,
        "scoringRubric": scoring_rubric,
        "maxScore": 100.0,
        "explanation": str(raw_q.get("explanation") or "").strip(),
        "aiModel": model_name,
        "promptVersion": "2.1",
        "isMock": is_mock,
    }
