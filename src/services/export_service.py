"""Multi-format question bank export (Anki/CSV/Markdown/JSON) and idempotent import service."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import html
import io
import json
import re
from typing import Any

from domain.dedup import normalize_stem_for_dedup
from application.context import ports
from domain.errors import ValidationError
from version import APP_VERSION

VALID_EXPORT_FORMATS = ("anki", "csv", "markdown", "json")

TYPE_LABELS = {
    "single_choice": "单选题",
    "multiple_choice": "多选题",
    "indefinite_choice": "不定项选择",
    "true_false": "判断题",
    "fill_blank": "填空题",
    "qa": "问答题",
}


def _slug_tag(text: str) -> str:
    cleaned = re.sub(r"\s+", "_", str(text or "未命名").strip())
    return re.sub(r"[^\w\u4e00-\u9fff\-]+", "", cleaned)[:40] or "未命名"


def _render_anki_tsv(questions: list[dict[str, Any]]) -> bytes:
    lines = [
        "#separator:tab",
        "#html:true",
        "#tags column:3",
    ]
    for q in questions:
        book_title = html.escape(str(q.get("bookTitle") or "未知书籍"))
        chapter = html.escape(str(q.get("chapterTitle") or q.get("chapter") or ""))
        q_type = str(q.get("questionType") or "single_choice")
        q_label = TYPE_LABELS.get(q_type, q_type)
        stem_html = html.escape(str(q.get("stem") or q.get("question") or "")).replace("\n", "<br>")
        options = q.get("options") or []
        opts_html = "".join(f"<br>{html.escape(str(o))}" for o in options)
        meta_line = f"<small><b>[{html.escape(q_label)}] 《{book_title}》</b>" + (
            f" · {chapter}" if chapter else ""
        ) + "</small><br><br>"
        front = (meta_line + stem_html + opts_html).replace("\t", " ")

        ans = html.escape(str(q.get("standardAnswer") or "")).replace("\n", "<br>")
        expl = html.escape(str(q.get("explanation") or "")).replace("\n", "<br>")
        quote = html.escape(str(q.get("source_quote") or "")).replace("\n", "<br>")
        thought = html.escape(str(q.get("source_thought") or "")).replace("\n", "<br>")
        rubric = html.escape(str(q.get("scoringRubric") or "")).replace("\n", "<br>")

        back_parts = [f"<b>参考答案：</b>{ans}"]
        if rubric:
            back_parts.append(f"<b>评分细则：</b>{rubric}")
        if expl:
            back_parts.append(f"<b>解析：</b>{expl}")
        if quote:
            back_parts.append(f"<blockquote><b>原文摘录：</b>{quote}</blockquote>")
        if thought:
            back_parts.append(f"<i>个人想法：{thought}</i>")
        back = "<br>".join(back_parts).replace("\t", " ")

        tag_str = f"WeReview WeReview::{_slug_tag(q.get('bookTitle') or '')} WeReview::{q_type}"
        lines.append(f"{front}\t{back}\t{tag_str}")

    return ("\n".join(lines) + "\n").encode("utf-8")


_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _sanitize_csv_cell(value: Any) -> str:
    text = str(value or "")
    stripped = text.lstrip(" ")
    if stripped.startswith(_CSV_FORMULA_PREFIXES):
        return f"'{text}"
    return text


def _render_csv(questions: list[dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "UID",
            "书名",
            "作者",
            "章节",
            "题型",
            "难度",
            "题干",
            "选项",
            "标准答案",
            "可接受答案",
            "评分细则",
            "解析",
            "引用原文",
            "个人想法",
            "是否收藏",
            "质量分",
            "创建时间",
        ]
    )
    for q in questions:
        writer.writerow(
            [
                _sanitize_csv_cell(q.get("uid") or ""),
                _sanitize_csv_cell(q.get("bookTitle") or ""),
                _sanitize_csv_cell(q.get("bookAuthor") or ""),
                _sanitize_csv_cell(q.get("chapterTitle") or q.get("chapter") or ""),
                _sanitize_csv_cell(
                    TYPE_LABELS.get(str(q.get("questionType") or ""), q.get("questionType") or "")
                ),
                _sanitize_csv_cell(q.get("difficulty") or "medium"),
                _sanitize_csv_cell(q.get("stem") or q.get("question") or ""),
                _sanitize_csv_cell("\n".join(str(o) for o in (q.get("options") or []))),
                _sanitize_csv_cell(q.get("standardAnswer") or ""),
                _sanitize_csv_cell(" | ".join(str(a) for a in (q.get("acceptableAnswers") or []))),
                _sanitize_csv_cell(q.get("scoringRubric") or ""),
                _sanitize_csv_cell(q.get("explanation") or ""),
                _sanitize_csv_cell(q.get("source_quote") or ""),
                _sanitize_csv_cell(q.get("source_thought") or ""),
                "是" if q.get("isFavorite") else "否",
                q.get("qualityScore") if q.get("qualityScore") is not None else 75.0,
                _sanitize_csv_cell(q.get("createdAt") or ""),
            ]
        )
    return buf.getvalue().encode("utf-8-sig")


def _render_markdown(questions: list[dict[str, Any]]) -> bytes:
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines: list[str] = [
        f"# WeReview 题库导出（共 {len(questions)} 题）",
        "",
        f"> 导出时间：{stamp} · 版本：{APP_VERSION}",
        "",
    ]

    grouped: dict[str, list[dict[str, Any]]] = {}
    for q in questions:
        b_title = str(q.get("bookTitle") or "未知书籍").strip() or "未知书籍"
        grouped.setdefault(b_title, []).append(q)

    for b_title, items in grouped.items():
        lines.append(f"## 《{b_title}》（{len(items)} 题）")
        lines.append("")
        for idx, q in enumerate(items, start=1):
            q_type = str(q.get("questionType") or "")
            q_label = TYPE_LABELS.get(q_type, q_type)
            chapter = str(q.get("chapterTitle") or q.get("chapter") or "").strip()
            fav_mark = " ★" if q.get("isFavorite") else ""
            header = f"### {idx}. [{q_label}]{fav_mark}" + (f" {chapter}" if chapter else "")
            lines.append(header)
            lines.append("")
            lines.append(str(q.get("stem") or q.get("question") or ""))
            lines.append("")
            for opt in q.get("options") or []:
                lines.append(f"- {opt}")
            if q.get("options"):
                lines.append("")
            lines.append("<details>")
            lines.append("<summary>查看答案与解析</summary>")
            lines.append("")
            lines.append(f"- **参考答案**：{q.get('standardAnswer') or ''}")
            if q.get("scoringRubric"):
                lines.append(f"- **评分细则**：{q['scoringRubric']}")
            if q.get("explanation"):
                lines.append(f"- **解析**：{q['explanation']}")
            if q.get("source_quote"):
                lines.append(f"- **引用原文**：> {q['source_quote']}")
            if q.get("source_thought"):
                lines.append(f"- **个人想法**：{q['source_thought']}")
            lines.append("")
            lines.append("</details>")
            lines.append("")

    return "\n".join(lines).encode("utf-8")


def _render_json(questions: list[dict[str, Any]]) -> bytes:
    schemes = ports().schemes.list_quiz_schemes()
    payload = {
        "schema": "wereview-export-v1",
        "version": APP_VERSION,
        "exportedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schemes": schemes,
        "questions": questions,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def export_questions(
    fmt: str = "json",
    *,
    book_id: str = "",
    pool: str = "",
    include_voided: bool = False,
) -> tuple[bytes, str, str]:
    """Export questions in `anki`, `csv`, `markdown`, or `json` format."""
    norm_fmt = str(fmt or "json").strip().lower()
    if norm_fmt == "md":
        norm_fmt = "markdown"
    if norm_fmt not in VALID_EXPORT_FORMATS:
        raise ValidationError(f"不支持的导出格式：{fmt}（可选 anki/csv/markdown/json）")

    questions = ports().questions.list_questions_for_export(
        book_id=book_id,
        pool=pool,
        include_voided=bool(include_voided),
    )
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    if norm_fmt == "anki":
        return (
            _render_anki_tsv(questions),
            "text/tab-separated-values; charset=utf-8",
            f"wereview-anki-{stamp}.tsv",
        )
    if norm_fmt == "csv":
        return (
            _render_csv(questions),
            "text/csv; charset=utf-8",
            f"wereview-questions-{stamp}.csv",
        )
    if norm_fmt == "markdown":
        return (
            _render_markdown(questions),
            "text/markdown; charset=utf-8",
            f"wereview-questions-{stamp}.md",
        )
    return (
        _render_json(questions),
        "application/json; charset=utf-8",
        f"wereview-export-{stamp}.json",
    )


def import_questions_json(payload: dict[str, Any]) -> dict[str, Any]:
    """Idempotently import exported JSON questions and non-duplicate schemes."""
    if not isinstance(payload, dict):
        raise ValidationError("导入内容必须是合法的 JSON 对象。")
    raw_questions = payload.get("questions")
    if not isinstance(raw_questions, list):
        raise ValidationError("导入 JSON 缺少 questions 数组。")

    existing = ports().questions.list_questions_for_export(include_voided=True, limit=5000)
    existing_uids = {str(q.get("uid") or "").strip() for q in existing if q.get("uid")}
    existing_pairs = {
        (str(q.get("bookId") or ""), normalize_stem_for_dedup(str(q.get("stem") or "")))
        for q in existing
        if q.get("stem")
    }

    to_insert: list[dict[str, Any]] = []
    skipped = 0
    for q in raw_questions:
        if not isinstance(q, dict):
            skipped += 1
            continue
        stem = str(q.get("stem") or q.get("question") or "").strip()
        if not stem:
            skipped += 1
            continue
        uid = str(q.get("uid") or "").strip()
        book_id = str(q.get("bookId") or "")
        pair = (book_id, normalize_stem_for_dedup(stem))
        if (uid and uid in existing_uids) or pair in existing_pairs:
            skipped += 1
            continue

        item = dict(q)
        item.pop("id", None)
        item.setdefault("questionCategory", _infer_category(str(item.get("questionType") or "")))
        to_insert.append(item)
        if uid:
            existing_uids.add(uid)
        existing_pairs.add(pair)

    inserted = ports().questions.insert_questions(to_insert) if to_insert else []

    schemes_imported = 0
    raw_schemes = payload.get("schemes")
    if isinstance(raw_schemes, list):
        cur_schemes = ports().schemes.list_quiz_schemes()
        cur_names = {str(s.get("name") or "").strip() for s in cur_schemes}
        for s in raw_schemes:
            if not isinstance(s, dict):
                continue
            s_name = str(s.get("name") or "").strip()
            if not s_name or s_name in cur_names:
                continue
            try:
                ports().schemes.create_quiz_scheme(
                    name=s_name,
                    note=str(s.get("note") or ""),
                    counts=s.get("counts"),
                    sources=s.get("sources"),
                    difficulty=str(s.get("difficulty") or "medium"),
                    is_default=False,
                )
                cur_names.add(s_name)
                schemes_imported += 1
            except Exception:
                pass

    return {
        "imported": len(inserted),
        "skipped": skipped,
        "schemesImported": schemes_imported,
    }


def _infer_category(q_type: str) -> str:
    if q_type in ("single_choice", "multiple_choice", "indefinite_choice"):
        return "choice"
    if q_type == "true_false":
        return "true_false"
    if q_type == "fill_blank":
        return "fill_blank"
    return "qa"
