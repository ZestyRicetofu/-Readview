"""Spaced-repetition scheduling (lightweight SM-2). Pure functions, no I/O."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

DEFAULT_EASE = 2.5
MIN_EASE = 1.3
MAX_EASE = 3.0
MAX_INTERVAL_DAYS = 180
_TS_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


@dataclass(frozen=True)
class Schedule:
    interval_days: int
    ease_factor: float
    next_review_at: str


def next_schedule(prev_interval_days: int, prev_ease: float, is_full_score: bool, now: datetime) -> Schedule:
    """Compute the next review interval / ease after an attempt."""
    prev_interval = int(prev_interval_days or 0)
    ease = float(prev_ease or DEFAULT_EASE)
    if is_full_score:
        if prev_interval <= 0:
            interval = 1
        elif prev_interval == 1:
            interval = 3
        else:
            interval = max(1, min(MAX_INTERVAL_DAYS, round(prev_interval * ease)))
        new_ease = min(MAX_EASE, round(ease + 0.08, 2))
    else:
        interval = 1
        new_ease = max(MIN_EASE, round(ease - 0.2, 2))
    return Schedule(interval, new_ease, (now + timedelta(days=interval)).strftime(_TS_FORMAT))
