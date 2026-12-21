"""Question-bank vocabulary: categories, question types, pool sources, difficulties, seed schemes."""

from __future__ import annotations

CATEGORIES = ("choice", "true_false", "fill_blank", "qa")
ALL_CHOICE_TYPES = ("single_choice", "multiple_choice", "indefinite_choice")
VALID_SOURCES = ("new", "wrong", "favorite", "existing")
VALID_DIFFICULTIES = ("basic", "medium", "deep")

INITIAL_QUIZ_SCHEMES = [
    {
        "id": "scheme_all_choice",
        "name": "全选择题 · 5题",
        "note": "",
        "counts": {"choice": 5, "true_false": 0, "fill_blank": 0, "qa": 0},
        "sources": ["new"],
        "difficulty": "medium",
        "is_default": 1,
        "sort_order": 1,
    },
    {
        "id": "scheme_choice_tf",
        "name": "选择+判断 (80/20) · 5题",
        "note": "",
        "counts": {"choice": 4, "true_false": 1, "fill_blank": 0, "qa": 0},
        "sources": ["new"],
        "difficulty": "medium",
        "is_default": 0,
        "sort_order": 2,
    },
    {
        "id": "scheme_balanced",
        "name": "四类均衡 · 5题",
        "note": "",
        "counts": {"choice": 2, "true_false": 1, "fill_blank": 1, "qa": 1},
        "sources": ["new"],
        "difficulty": "medium",
        "is_default": 0,
        "sort_order": 3,
    },
    {
        "id": "scheme_deep_mix",
        "name": "填空+问答 · 5题",
        "note": "",
        "counts": {"choice": 0, "true_false": 0, "fill_blank": 2, "qa": 3},
        "sources": ["new"],
        "difficulty": "medium",
        "is_default": 0,
        "sort_order": 4,
    },
]
