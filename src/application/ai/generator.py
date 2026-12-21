"""Quiz question generation (simple & typed modes) with anti-dedup & quality scoring."""

from __future__ import annotations

import re
from typing import Any

from domain.dedup import filter_duplicate_questions, score_question_quality
from domain.errors import AIError
from .llm_client import call_chat_completion, extract_json_object, record_mock_usage
from domain.normalizer import (
    _build_typed_note_item,
    _format_notes_for_prompt,
    _normalize_question,
    prepare_notes_for_generation,
)
from .prompts import GENERATE_SIMPLE_SYSTEM, GENERATE_TYPED_SYSTEM, format_existing_stems_hint


def _mock_generate_questions(
    book: dict[str, Any],
    notes: list[dict[str, Any]],
    count: int,
    question_style: str,
) -> dict[str, Any]:
    prepared = prepare_notes_for_generation(notes)
    book_title = book.get("title") or "所选书籍"
    word_only_mode = bool(prepared["wordOnlyMode"])
    usable = prepared["wordOnly"] if word_only_mode else prepared["substantive"]
    questions: list[dict[str, Any]] = []

    for i in range(count):
        note = usable[i % len(usable)]
        note_book = (note.get("bookTitle") or book_title).strip()
        quote = (note.get("text") or note.get("thought") or "").strip()
        short_quote = quote[:90] + ("……" if len(quote) > 90 else "")
        chapter = (note.get("chapterTitle") or "正文笔记").strip()
        thought = (note.get("thought") or "").strip()

        if question_style == "choice":
            q_type = "choice"
        elif question_style == "open":
            q_type = "open"
        else:
            q_type = "choice" if i % 2 == 0 else "open"

        if word_only_mode:
            if q_type == "choice":
                questions.append(
                    {
                        "id": i + 1,
                        "type": "choice",
                        "question": f"（演示·字词辨析）针对你在《{note_book}》中划出的词语「{quote}」，下列关于字音、字形或基本词义的考察方式最恰当的是？",
                        "options": [
                            f"A. 重点核对「{quote}」的准确读音、易错字形及基本词义",
                            f"B. 仅凭「{quote}」二三字自行编造整章剧情结论",
                            "C. 将孤立词语直接当作全书中心论点进行推演",
                            "D. 忽略该词语本身字形字音，强行设计主观态度辨析",
                        ],
                        "answer": "A",
                        "explanation": f"「{quote}」属于无想法的简单词语划线，避免脑补上下文，仅适合直接考察字音、字形或基本词义。",
                        "source_quote": quote,
                        "chapter": f"《{note_book}》· {chapter}" if note.get("bookTitle") else chapter,
                    }
                )
            else:
                questions.append(
                    {
                        "id": i + 1,
                        "type": "open",
                        "question": f"（演示·字音字形）针对《{note_book}》「{chapter}」中划出的词语「{quote}」，请默写其正确读音（或拼写）、易混字形，并给出一条简明造句。",
                        "options": [],
                        "answer": f"需准确写出「{quote}」的读音/拼写、易错笔画或偏旁辨析，并给出贴合词义的例句。",
                        "explanation": "对于简单的孤立词语划线，应直接巩固字音字形与词义运用，避免脱离上下文强行出理解题。",
                        "source_quote": quote,
                        "chapter": f"《{note_book}》· {chapter}" if note.get("bookTitle") else chapter,
                    }
                )
            continue

        if q_type == "choice":
            questions.append(
                {
                    "id": i + 1,
                    "type": "choice",
                    "question": f"（演示题目）针对《{note_book}》「{chapter}」中的以下摘录，哪项最贴近其核心要义？\n「{short_quote}」",
                    "options": [
                        "A. 准确把握了该段摘录所强调的核心概念与逻辑关联",
                        "B. 认为该观点仅适用于极端特例，没有普遍参考价值",
                        "C. 完全否定原文立意，主张反向操作即可",
                        "D. 认为这段表述只属于修辞修饰，与全书主旨无关",
                    ],
                    "answer": "A",
                    "explanation": "在演示模式下，A 选项直接对应原文的核心正向理解；配置真实 AI Key 后可获得更具针对性的干扰项与深度解析。",
                    "source_quote": quote,
                    "chapter": f"《{note_book}》· {chapter}" if note.get("bookTitle") else chapter,
                }
            )
        else:
            extra_hint = f"（参考你当时的想法：「{thought}」）" if thought else ""
            questions.append(
                {
                    "id": i + 1,
                    "type": "open",
                    "question": f"（演示题目）回顾你在《{note_book}》「{chapter}」中的记录：「{short_quote}」。请用自己的话概括这段话背后的关键机制，并举一个现实生活或工作中的应用场景。",
                    "options": [],
                    "answer": f"核心要点应包含对摘录「{short_quote}」的准确复述、因果逻辑拆解，以及至少一个具体可落地的迁移场景。{extra_hint}",
                    "explanation": "主动回忆与情境迁移能显著提升阅读留存率；建议先凭记忆写出要点，再对照原文检验盲区。",
                    "source_quote": quote,
                    "chapter": f"《{note_book}》· {chapter}" if note.get("bookTitle") else chapter,
                }
            )

    skip_note = (
        f"（已自动跳过 {prepared['skippedTitleCount']} 条纯标题/目录类简单划线）"
        if prepared["skippedTitleCount"] > 0
        else ""
    )
    record_mock_usage("generate_simple", len(questions) * 120)
    return {
        "summary": f"演示模式：已基于《{book_title}》的 {len(usable)} 条笔记生成 {len(questions)} 道温习题。{skip_note}",
        "questions": questions,
        "skippedTitleCount": prepared["skippedTitleCount"],
        "mockMode": True,
    }


def generate_questions(
    book: dict[str, Any],
    notes: list[dict[str, Any]],
    count: int = 5,
    question_style: str = "mixed",
    difficulty: str = "medium",
    ai_config: dict[str, Any] | None = None,
    mock_mode: bool = False,
) -> dict[str, Any]:
    """Generate structured review questions from selected WeRead notes."""
    if not notes:
        raise AIError("请至少勾选一条笔记后再生成题目。")

    safe_count = max(1, min(10, int(count or 5)))
    style = question_style if question_style in ("mixed", "choice", "open") else "mixed"
    diff = difficulty if difficulty in ("basic", "medium", "deep") else "medium"

    if mock_mode:
        return _mock_generate_questions(book or {}, notes, safe_count, style)

    cfg = ai_config or {}
    prepared = prepare_notes_for_generation(notes)
    candidate_notes = prepared["notes"]
    notes_text = _format_notes_for_prompt(candidate_notes)
    if not notes_text:
        raise AIError("所选笔记缺少有效文本内容，无法命题。")

    book_title = (book or {}).get("title") or "未知书籍"
    book_author = (book or {}).get("author") or "未知作者"

    style_desc = {
        "mixed": "混合题型（建议单选题与简答/思辨题大致对半搭配）",
        "choice": "全部为单选题（type 必须为 choice，每题严格提供 4 个选项）",
        "open": "全部为简答或迁移思辨题（type 必须为 open，options 为空数组 []）",
    }[style]

    diff_desc = {
        "basic": "基础回顾：重在检验核心概念理解与原意记忆，题干清晰直接",
        "medium": "理解与应用：兼顾概念辨析与结合场景的应用思考",
        "deep": "深度思辨：鼓励跨章节关联、批判性思考与现实迁移",
    }[diff]

    word_only_rule = (
        "\n5. 注意：当前候选笔记均为孤立的简单词语划线，请只针对这些词语命制字音、字形、易错字或基础词义辨析题，严禁凭空捏造剧情或观点。"
        if prepared["wordOnlyMode"]
        else ""
    )

    user_prompt = f"""请基于以下书籍信息与用户笔记，命制 {safe_count} 道温习题目。

书籍：《{book_title}》（作者：{book_author}）
题型要求：{style_desc}
难度要求：{diff_desc}

用户选中的笔记内容：
{notes_text}

请严格按以下 JSON Schema 输出：
{{
  "summary": "本次温习覆盖的核心主题简述（1-2句话）",
  "questions": [
    {{
      "id": 1,
      "type": "choice" 或 "open",
      "question": "清晰的题干，不要直接把答案写在题干里",
      "options": ["A. 选项一", "B. 选项二", "C. 选项三", "D. 选项四"],
      "answer": "如果是 choice，填 A/B/C/D 单个大写字母；如果是 open，填条理清晰的参考答案要点",
      "explanation": "解析：说明为何选此项或答题的关键视角，并与原文建立联系",
      "source_quote": "命题所依据的原笔记核心摘录",
      "chapter": "对应章节名"
    }}
  ]
}}

要求：
1. 每道题必须有明确的笔记依据，source_quote 忠实于上述笔记原文。
2. 严禁对仅仅是章节标题、小节编号、书名或目录项的简单划线命题；对于标有【简单词语划线】且无个人想法的孤立词语，严禁凭空编造上下文或命制观点理解/迁移问答题，仅在具备明确字音、字形、易错字或词义辨析价值时命制字音字形直接相关题目，否则请跳过并优先基于带有完整句子或个人想法的笔记命题。
3. 单选题的干扰项需合理且有区分度，避免一眼看穿。
4. 仅输出 JSON 对象。{word_only_rule}"""

    content = call_chat_completion(
        base_url=str(cfg.get("baseUrl") or ""),
        api_key=str(cfg.get("apiKey") or ""),
        model=str(cfg.get("model") or ""),
        messages=[
            {"role": "system", "content": GENERATE_SIMPLE_SYSTEM},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.6,
        operation="generate_simple",
    )

    parsed = extract_json_object(content)
    raw_questions = parsed.get("questions")
    if not isinstance(raw_questions, list) or not raw_questions:
        raise AIError("AI 未返回有效的 questions 列表，请重试。")

    normalized = [
        _normalize_question(idx, q)
        for idx, q in enumerate(raw_questions, start=1)
        if isinstance(q, dict) and str(q.get("question") or "").strip()
    ]
    if not normalized:
        raise AIError("AI 返回的题目格式为空，请重试。")

    summary_text = str(parsed.get("summary") or f"基于《{book_title}》的精选笔记温习").strip()
    if prepared["skippedTitleCount"] > 0:
        summary_text += f"（已自动跳过 {prepared['skippedTitleCount']} 条纯标题/目录类简单划线）"

    return {
        "summary": summary_text,
        "questions": normalized,
        "skippedTitleCount": prepared["skippedTitleCount"],
        "mockMode": False,
    }


def _attach_quality_scores(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for item in items:
        q_score, q_notes = score_question_quality(item)
        item["qualityScore"] = q_score
        item["qualityNotes"] = q_notes
    return items


def _mock_generate_typed_questions(
    book: dict[str, Any],
    notes: list[dict[str, Any]],
    type_counts: dict[str, int],
    allowed_choice_types: list[str],
    difficulty: str,
) -> dict[str, Any]:
    prepared = prepare_notes_for_generation(notes)
    word_only_mode = bool(prepared["wordOnlyMode"])
    usable = prepared["wordOnly"] if word_only_mode else prepared["substantive"]

    book_title = (book or {}).get("title") or "所选书籍"
    items: list[dict[str, Any]] = []
    idx_cursor = 0

    def next_note() -> dict[str, Any]:
        nonlocal idx_cursor
        n = usable[idx_cursor % len(usable)]
        idx_cursor += 1
        return n

    choice_count = max(0, int(type_counts.get("choice") or 0))
    for i in range(choice_count):
        note = next_note()
        c_type = allowed_choice_types[i % len(allowed_choice_types)]
        note_book = (note.get("bookTitle") or book_title).strip()
        chapter = (note.get("chapterTitle") or "正文笔记").strip()
        quote = (note.get("text") or note.get("thought") or "").strip()
        short_q = quote[:80] + ("……" if len(quote) > 80 else "")

        if word_only_mode:
            if c_type == "single_choice":
                raw = {
                    "question_type": "single_choice",
                    "stem": f"（演示·字音字形单选）关于《{note_book}》中划出的词语「{quote}」，下列针对该词语本身的考察重点最准确的是？",
                    "options": [
                        f"A. 核对「{quote}」的准确读音、易错笔画字形及基本词义",
                        f"B. 仅凭「{quote}」一词反向推导作者尚未写出的后续情节",
                        "C. 将孤立词语直接强行扩展成跨章节理论论证题",
                        "D. 忽略字音字形，直接要求评判作者的价值观对错",
                    ],
                    "standard_answer": "A",
                    "explanation": f"「{quote}」为简单词语划线，仅应围绕字音、字形、拼写或词义本身命题。",
                    "source_quote": quote,
                    "chapter": chapter,
                }
            else:
                raw = {
                    "question_type": c_type,
                    "stem": f"（演示·字词多选）复习《{note_book}》中划出的简单词语「{quote}」时，以下哪些属于有效的直接巩固方式？",
                    "options": [
                        f"A. 确认「{quote}」的准确读音或拼写",
                        f"B. 辨析「{quote}」中容易混淆或写错的字形/词根",
                        "C. 脱离原句语境凭空臆测书籍论点",
                        "D. 了解该词语的基础词义与常见搭配",
                    ],
                    "standard_answer": "ABD",
                    "explanation": "简单词语划线仅限与字音、字形、词义直接相关的问题，不可凭空脑补观点。",
                    "source_quote": quote,
                    "chapter": chapter,
                }
        elif c_type == "single_choice":
            raw = {
                "question_type": "single_choice",
                "stem": f"（演示·单选）针对《{note_book}》「{chapter}」中的摘录：「{short_q}」，下列理解最准确的是？",
                "options": [
                    "A. 准确把握了该段摘录所强调的核心原理与内在逻辑",
                    "B. 该观点仅在极端特殊语境成立，不具任何迁移价值",
                    "C. 作者旨在完全否定这一概念的实际作用",
                    "D. 该句纯属背景描写，与主旨观点无因果关联",
                ],
                "standard_answer": "A",
                "explanation": "演示模式默认 A 项符合原文主旨；接入真实 AI 模型后会生成贴合语义的干扰项。",
                "source_quote": quote,
                "chapter": chapter,
            }
        elif c_type == "multiple_choice":
            raw = {
                "question_type": "multiple_choice",
                "stem": f"（演示·多选）结合《{note_book}》「{chapter}」摘录：「{short_q}」，以下哪些做法有助于真正落实这一观点？（请选择所有正确项）",
                "options": [
                    "A. 梳理这段观点背后的因果机制与前提条件",
                    "B. 结合自身真实场景尝试一次迁移应用并复盘",
                    "C. 机械背诵字面而完全忽略上下文边界",
                    "D. 在不同章节间建立对比联系，加深理解",
                ],
                "standard_answer": "ABD",
                "explanation": "多选题需全部选对得满分，漏选（如只选 AB）得一半分数，错选 C 不得分。",
                "source_quote": quote,
                "chapter": chapter,
            }
        else:
            raw = {
                "question_type": "indefinite_choice",
                "stem": f"（演示·不定项）关于《{note_book}》「{chapter}」中的摘录：「{short_q}」，下列说法正确的有（可能为1项或多项）？",
                "options": [
                    "A. 该记录体现了作者在当前章节的核心论证逻辑",
                    "B. 理解这段话需要关注其成立条件与适用范围",
                    "C. 只要记住结论即可，无需思考其推导过程",
                    "D. 原文认为所有情况都可以无条件套用该结论",
                ],
                "standard_answer": "AB",
                "explanation": "不定项选择题同样遵循选不全得一半分、错选不得分的计分规则。",
                "source_quote": quote,
                "chapter": chapter,
            }
        items.append(
            _build_typed_note_item(raw, c_type, allowed_choice_types, book, [note], difficulty, "mock-local", True)
        )

    tf_count = max(0, int(type_counts.get("true_false") or 0))
    for i in range(tf_count):
        note = next_note()
        note_book = (note.get("bookTitle") or book_title).strip()
        chapter = (note.get("chapterTitle") or "正文笔记").strip()
        quote = (note.get("text") or note.get("thought") or "").strip()
        short_q = quote[:80] + ("……" if len(quote) > 80 else "")
        is_true_stmt = i % 2 == 0
        if word_only_mode:
            stem = (
                f"（演示·字词判断）针对《{note_book}》中划出的词语「{quote}」，"
                + ("该词语在复习时应直接核对其字音、字形或基本词义，而不应脱离上下文编造整本书观点。" if is_true_stmt else "仅凭该孤立词语即可直接推断出作者全部实证过程与章节论证。")
            )
        else:
            stem = (
                f"（演示·判断）根据《{note_book}》「{chapter}」的笔记「{short_q}」，"
                + ("该段的核心主张与实际应用需要结合其前提条件来理解。" if is_true_stmt else "该段内容与全书论证毫无关联，作者在此处明确否定了自身核心观点。")
            )
        raw = {
            "question_type": "true_false",
            "stem": stem,
            "options": ["A. 正确", "B. 错误"],
            "standard_answer": "A" if is_true_stmt else "B",
            "explanation": "判断题只有「正确」与「错误」两个选项，回答后可查看对应笔记原文。",
            "source_quote": quote,
            "chapter": chapter,
        }
        items.append(
            _build_typed_note_item(raw, "true_false", allowed_choice_types, book, [note], difficulty, "mock-local", True)
        )

    fill_count = max(0, int(type_counts.get("fill_blank") or 0))
    for _ in range(fill_count):
        note = next_note()
        note_book = (note.get("bookTitle") or book_title).strip()
        chapter = (note.get("chapterTitle") or "正文笔记").strip()
        quote = (note.get("text") or note.get("thought") or "").strip()
        if word_only_mode:
            blank_ans = quote
            stem = f"（演示·字音字形填空）请默写《{note_book}》「{chapter}」中划出的该词语原文（注意字形准确）：____"
        else:
            cleaned_words = [w for w in re.findall(r"[\u4e00-\u9fffA-Za-z0-9]{2,8}", quote)]
            blank_ans = cleaned_words[0] if cleaned_words else "核心机制"
            masked = quote.replace(blank_ans, "____", 1) if blank_ans in quote else f"{quote[:60]}……（核心概念：____）"
            stem = f"（演示·填空）请补全《{note_book}》「{chapter}」中的关键表述：\n「{masked}」"
        raw = {
            "question_type": "fill_blank",
            "stem": stem,
            "standard_answer": blank_ans,
            "acceptable_answers": [blank_ans],
            "scoring_rubric": f"准确写出「{blank_ans}」得100分；语义等价或字形接近由AI酌情判定；完全无关得0分。",
            "explanation": f"参考答案是「{blank_ans}」。与参考答案完全一致直接满分，否则由 AI 判定得分。",
            "source_quote": quote,
            "chapter": chapter,
        }
        items.append(
            _build_typed_note_item(raw, "fill_blank", allowed_choice_types, book, [note], difficulty, "mock-local", True)
        )

    qa_count = max(0, int(type_counts.get("qa") or 0))
    for _ in range(qa_count):
        note = next_note()
        note_book = (note.get("bookTitle") or book_title).strip()
        chapter = (note.get("chapterTitle") or "正文笔记").strip()
        quote = (note.get("text") or note.get("thought") or "").strip()
        thought = (note.get("thought") or "").strip()
        short_q = quote[:80] + ("……" if len(quote) > 80 else "")
        if word_only_mode:
            raw = {
                "question_type": "qa",
                "stem": f"（演示·字音字形问答）请针对《{note_book}》中划出的词语「{quote}」，写出其正确读音（或拼写）、易写错的字形辨析，并简要说明其基本词义。",
                "standard_answer": f"1. 准确标注「{quote}」的读音/拼写；2. 点出易混淆字形或部首；3. 简明释义。",
                "scoring_rubric": "1. 字音/拼写准确（40分）；2. 字形辨析清晰（30分）；3. 词义解释准确（30分）。",
                "explanation": "简单词语划线仅适合直接考察字音、字形与基本词义。",
                "source_quote": quote,
                "chapter": chapter,
            }
        else:
            raw = {
                "question_type": "qa",
                "stem": f"（演示·问答）请结合《{note_book}》「{chapter}」中的这段记录：「{short_q}」，阐述它的核心原理，并说明你会如何在实际中应用。",
                "standard_answer": f"1. 准确复述摘录「{short_q}」表达的核心因果关系；2. 说明其适用边界；3. 给出至少一个具体应用场景。{('（可呼应个人想法：' + thought + '）') if thought else ''}",
                "scoring_rubric": "1. 核心概念与原文机制阐述准确（40分）；2. 边界条件或因果逻辑分析清晰（30分）；3. 结合具体生活/工作场景举出可执行案例（30分）。",
                "explanation": "问答题由 AI 严格依据命题时设定的打分依据进行评分。",
                "source_quote": quote,
                "chapter": chapter,
            }
        items.append(
            _build_typed_note_item(raw, "qa", allowed_choice_types, book, [note], difficulty, "mock-local", True)
        )

    _attach_quality_scores(items)
    record_mock_usage("generate_typed", len(items) * 140)

    skip_note = (
        f"（已自动跳过 {prepared['skippedTitleCount']} 条纯标题/目录类简单划线）"
        if prepared["skippedTitleCount"] > 0
        else ""
    )
    return {
        "summary": f"演示模式：已基于《{book_title}》生成 {len(items)} 道多题型温习题。{skip_note}",
        "questions": items,
        "skippedTitleCount": prepared["skippedTitleCount"],
        "dedupSkippedCount": 0,
        "mockMode": True,
    }


def generate_typed_questions(
    book: dict[str, Any],
    notes: list[dict[str, Any]],
    type_counts: dict[str, int],
    allowed_choice_types: list[str] | None = None,
    difficulty: str = "medium",
    ai_config: dict[str, Any] | None = None,
    mock_mode: bool = False,
    existing_stems: list[str] | None = None,
) -> dict[str, Any]:
    """Generate structured questions across choice/true_false/fill_blank/qa with scoring rubrics, dedup, and quality scores."""
    if not notes:
        raise AIError("请至少勾选一条笔记后再命制新题。")

    counts = {
        "choice": max(0, min(20, int(type_counts.get("choice") or 0))),
        "true_false": max(0, min(20, int(type_counts.get("true_false") or 0))),
        "fill_blank": max(0, min(20, int(type_counts.get("fill_blank") or 0))),
        "qa": max(0, min(20, int(type_counts.get("qa") or 0))),
    }
    total_needed = sum(counts.values())
    if total_needed <= 0:
        raise AIError("总题量必须大于 0。")

    allowed_choices = [t for t in (allowed_choice_types or []) if t in ("single_choice", "multiple_choice", "indefinite_choice")]
    if "single_choice" not in allowed_choices:
        allowed_choices.insert(0, "single_choice")

    diff = difficulty if difficulty in ("basic", "medium", "deep") else "medium"

    if mock_mode:
        return _mock_generate_typed_questions(book or {}, notes, counts, allowed_choices, diff)

    cfg = ai_config or {}
    prepared = prepare_notes_for_generation(notes)
    candidate_notes = prepared["notes"]
    notes_text = _format_notes_for_prompt(candidate_notes)
    if not notes_text:
        raise AIError("所选笔记缺少有效文本内容，无法命题。")

    book_title = (book or {}).get("title") or "未知书籍"
    book_author = (book or {}).get("author") or "未知作者"
    model_name = str(cfg.get("model") or "").strip()

    diff_desc = {
        "basic": "基础回顾：聚焦核心概念理解、事实记忆与原意辨析",
        "medium": "理解与应用：兼顾概念推理、条件辨析与实际迁移",
        "deep": "深度思辨：强调跨段关联、本质追问与复杂场景迁移",
    }[diff]

    choice_subtypes_desc = "、".join(
        {
            "single_choice": "single_choice（单选题，仅1个正确答案）",
            "multiple_choice": "multiple_choice（多选题，2-4个正确答案）",
            "indefinite_choice": "indefinite_choice（不定项选择题，1-4个正确答案）",
        }[t]
        for t in allowed_choices
    )

    word_only_directive = (
        "\n5. 注意：当前候选笔记全部为无个人想法的孤立词语划线，请严格只命制与词语的字音、字形、易错字或词义辨析直接相关的题目，严禁脑补或虚构书中的上下文与观点。"
        if prepared["wordOnlyMode"]
        else ""
    )
    dedup_hint = format_existing_stems_hint(existing_stems)

    user_prompt = f"""请基于以下笔记内容，命制共计 {total_needed} 道复习题。

书籍：《{book_title}》（作者：{book_author}）
难度要求：{diff_desc}

题型与数量配额（必须严格满足每种题型的数量）：
- 选择题（choice）：{counts['choice']} 道。允许的子类型：{choice_subtypes_desc}。
- 判断题（true_false）：{counts['true_false']} 道。固定2个选项 ["A. 正确", "B. 错误"]，standard_answer 填 "A" 或 "B"。
- 填空题（fill_blank）：{counts['fill_blank']} 道。题干中使用 ____ 留空，提供 standard_answer、acceptable_answers（同义词数组）和 scoring_rubric。
- 问答题（qa）：{counts['qa']} 道。必须提供参考答案要点 standard_answer 以及分点量化的打分依据 scoring_rubric（总分100分）。

用户选中的笔记内容：
{notes_text}{dedup_hint}

请严格按以下 JSON Schema 输出：
{{
  "summary": "本次温习覆盖的核心主题简述（1-2句话）",
  "questions": [
    {{
      "question_type": "single_choice | multiple_choice | indefinite_choice | true_false | fill_blank | qa",
      "stem": "题干内容（不要直接泄露答案）",
      "options": ["A. ...", "B. ...", "C. ...", "D. ..."],
      "standard_answer": "选择/多选/不定项填升序字母如 A 或 ACD；判断填 A 或 B；填空/问答填标准答案或参考要点",
      "acceptable_answers": ["仅填空题可选填等价答案列表，其余可为 []"],
      "scoring_rubric": "填空题和问答题必填：明确分点给分标准（合计100分）",
      "explanation": "解析，阐明答案依据",
      "source_note_indices": [1],
      "source_quote": "命题依据的原笔记摘录（忠实原文）",
      "chapter": "对应章节名"
    }}
  ]
}}

强制要求：
1. 选择题无论单选/多选/不定项都必须严格提供 4 个选项（A/B/C/D），且只能使用允许的子类型：{", ".join(allowed_choices)}。
2. 判断题只提供 ["A. 正确", "B. 错误"] 两个选项。
3. 填空题与问答题必须自带清晰的 scoring_rubric（打分依据）。
4. 严禁对仅仅是章节标题、小节编号、书名或目录项的简单划线命题；对于标有【简单词语划线】且无个人想法的孤立词语，严禁凭空编造上下文或命制观点理解/逻辑推理/迁移问答题，仅当该词语具备明确的字音、字形、易错字或词义辨析价值时，才允许命制与字音字形/字词直接相关的题目，否则请跳过该条划线、优先基于带有完整句子或个人想法的笔记命题。{word_only_directive}
{"6." if prepared["wordOnlyMode"] else "5."} 仅输出 JSON 对象。"""

    content = call_chat_completion(
        base_url=str(cfg.get("baseUrl") or ""),
        api_key=str(cfg.get("apiKey") or ""),
        model=model_name,
        messages=[
            {"role": "system", "content": GENERATE_TYPED_SYSTEM},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.6,
        timeout=100,
        operation="generate_typed",
    )

    parsed = extract_json_object(content)
    raw_questions = parsed.get("questions")
    if not isinstance(raw_questions, list) or not raw_questions:
        raise AIError("AI 未返回有效的 questions 列表，请重试。")

    normalized: list[dict[str, Any]] = []
    fallback_types: list[str] = (
        [allowed_choices[0]] * counts["choice"]
        + ["true_false"] * counts["true_false"]
        + ["fill_blank"] * counts["fill_blank"]
        + ["qa"] * counts["qa"]
    )

    for idx, q in enumerate(raw_questions):
        if not isinstance(q, dict) or not str(q.get("stem") or q.get("question") or "").strip():
            continue
        fallback_t = fallback_types[idx] if idx < len(fallback_types) else allowed_choices[0]
        normalized.append(
            _build_typed_note_item(q, fallback_t, allowed_choices, book or {}, candidate_notes, diff, model_name, False)
        )

    if not normalized:
        raise AIError("AI 返回的题目内容为空，请重试。")

    _attach_quality_scores(normalized)
    dedup_kept, dedup_skipped = filter_duplicate_questions(normalized, existing_stems=existing_stems)
    final_items = dedup_kept if dedup_kept else normalized[:1]
    if not dedup_kept:
        dedup_skipped = max(0, len(normalized) - len(final_items))

    summary_text = str(parsed.get("summary") or f"基于《{book_title}》的多题型温习").strip()
    if prepared["skippedTitleCount"] > 0:
        summary_text += f"（已自动跳过 {prepared['skippedTitleCount']} 条纯标题/目录类简单划线）"
    if dedup_skipped > 0:
        summary_text += f"（已去重过滤 {dedup_skipped} 道相似题目）"

    return {
        "summary": summary_text,
        "questions": final_items,
        "skippedTitleCount": prepared["skippedTitleCount"],
        "dedupSkippedCount": dedup_skipped,
        "mockMode": False,
    }
