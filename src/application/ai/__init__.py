"""Modular AI package: LLM transport, prompt templates, note filtering, dedup/quality, grading & generation."""

from __future__ import annotations

from domain.dedup import (
    compute_stem_similarity,
    filter_duplicate_questions,
    normalize_stem_for_dedup,
    score_question_quality,
)
from .generator import (
    _mock_generate_questions,
    _mock_generate_typed_questions,
    generate_questions,
    generate_typed_questions,
)
from .grader import (
    _mock_grade_answer,
    clarify_wrong_answer,
    grade_answer,
    grade_fill_blank,
    grade_qa_with_rubric,
    respond_to_appeal,
    score_objective_question,
)
from .llm_client import (
    AIError,
    MODEL_PRICING_PER_1M,
    call_chat_completion,
    enforce_ai_budget,
    estimate_cost_usd,
    extract_json_object,
    normalize_chat_url,
    test_connection,
)
from domain.normalizer import (
    _build_typed_note_item,
    _category_for_type,
    _format_notes_for_prompt,
    _norm_heading,
    _normalize_choice_letter,
    _normalize_letters,
    _normalize_question,
    classify_note_for_quiz,
    normalize_fill_text,
    prepare_notes_for_generation,
)
from .prompts import PROMPT_VERSION

__all__ = [
    "AIError",
    "MODEL_PRICING_PER_1M",
    "PROMPT_VERSION",
    "_build_typed_note_item",
    "_category_for_type",
    "_format_notes_for_prompt",
    "_mock_generate_questions",
    "_mock_generate_typed_questions",
    "_mock_grade_answer",
    "_norm_heading",
    "_normalize_choice_letter",
    "_normalize_letters",
    "_normalize_question",
    "call_chat_completion",
    "clarify_wrong_answer",
    "classify_note_for_quiz",
    "compute_stem_similarity",
    "enforce_ai_budget",
    "estimate_cost_usd",
    "extract_json_object",
    "filter_duplicate_questions",
    "generate_questions",
    "generate_typed_questions",
    "grade_answer",
    "grade_fill_blank",
    "grade_qa_with_rubric",
    "normalize_chat_url",
    "normalize_fill_text",
    "normalize_stem_for_dedup",
    "prepare_notes_for_generation",
    "respond_to_appeal",
    "score_objective_question",
    "score_question_quality",
    "test_connection",
]
