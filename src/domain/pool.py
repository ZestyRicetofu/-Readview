"""Question-pool membership rules. Pure functions (SQL in db/quiz.py must mirror `is_wrong_question`)."""

from __future__ import annotations

WRONG_ELIGIBLE_CATEGORIES = ("choice", "true_false", "fill_blank")

TAG_WRONG = "错题"
TAG_FAVORITE = "收藏"
TAG_EXISTING = "原题"


def is_wrong_question(question_category: str, attempt_count: int, last_is_full_score: int | bool | None) -> bool:
    return (
        question_category in WRONG_ELIGIBLE_CATEGORIES
        and int(attempt_count or 0) > 0
        and int(last_is_full_score or 0) == 0
    )


def classify_pool_tag(
    question_category: str,
    attempt_count: int,
    last_is_full_score: int | bool | None,
    is_favorite: int | bool | None,
    selected_sources: list[str],
) -> str:
    if "wrong" in selected_sources and is_wrong_question(question_category, attempt_count, last_is_full_score):
        return TAG_WRONG
    if "favorite" in selected_sources and int(is_favorite or 0) == 1:
        return TAG_FAVORITE
    return TAG_EXISTING
