"""Attempt aggregation rules (best score, sticky ever-wrong flag). Pure functions."""

from __future__ import annotations


def next_best_score(prev_best: float | None, score: float) -> float:
    return float(score) if prev_best is None else max(float(prev_best), float(score))


def next_ever_wrong(prev_ever_wrong: bool, is_full_score: bool) -> bool:
    """Once a question has been answered wrong it stays flagged, even after a later full score."""
    return bool(prev_ever_wrong) or not is_full_score
