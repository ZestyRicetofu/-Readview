"""Pure unit tests for the domain layer (no DB, no network)."""

from __future__ import annotations

from datetime import datetime, timezone
import unittest

import tests  # noqa: F401  # ensure `src/` is on sys.path
from domain.errors import AIBudgetExceededError, AIError, AppError, NotFoundError, error_payload
from domain.pool import TAG_EXISTING, TAG_FAVORITE, TAG_WRONG, classify_pool_tag, is_wrong_question
from domain.scheduling import next_schedule
from domain.scoring import next_best_score, next_ever_wrong

NOW = datetime(2026, 12, 20, 0, 0, 0, tzinfo=timezone.utc)


class TestScheduling(unittest.TestCase):
    def test_progression_and_bounds(self) -> None:
        s = next_schedule(0, 2.5, True, NOW)
        self.assertEqual((s.interval_days, s.ease_factor, s.next_review_at), (1, 2.58, "2026-12-21T00:00:00Z"))
        self.assertEqual(next_schedule(1, 2.58, True, NOW).interval_days, 3)
        self.assertEqual(next_schedule(3, 2.66, True, NOW).interval_days, 8)
        self.assertEqual(next_schedule(170, 3.0, True, NOW).interval_days, 180)
        w = next_schedule(8, 2.74, False, NOW)
        self.assertEqual((w.interval_days, w.ease_factor), (1, 2.54))
        self.assertEqual(next_schedule(1, 1.3, False, NOW).ease_factor, 1.3)
        self.assertEqual(next_schedule(1, 3.0, True, NOW).ease_factor, 3.0)


class TestScoring(unittest.TestCase):
    def test_rules(self) -> None:
        self.assertEqual(next_best_score(None, 40), 40.0)
        self.assertEqual(next_best_score(70, 40), 70.0)
        self.assertTrue(next_ever_wrong(False, False))
        self.assertTrue(next_ever_wrong(True, True))
        self.assertFalse(next_ever_wrong(False, True))


class TestPool(unittest.TestCase):
    def test_classification(self) -> None:
        self.assertTrue(is_wrong_question("choice", 2, 0))
        self.assertFalse(is_wrong_question("qa", 2, 0))  # qa never enters the wrong pool
        self.assertFalse(is_wrong_question("choice", 0, None))
        self.assertEqual(classify_pool_tag("choice", 1, 0, 1, ["wrong", "favorite"]), TAG_WRONG)
        self.assertEqual(classify_pool_tag("choice", 1, 1, 1, ["wrong", "favorite"]), TAG_FAVORITE)
        self.assertEqual(classify_pool_tag("choice", 1, 0, 0, ["favorite"]), TAG_EXISTING)


class TestErrors(unittest.TestCase):
    def test_status_codes_and_payload(self) -> None:
        self.assertEqual(NotFoundError("x").http_status, 404)
        self.assertEqual(AIBudgetExceededError("x").http_status, 429)
        self.assertEqual(AIError("x").code, "AI_ERROR")
        self.assertTrue(issubclass(AIError, AppError))
        p = error_payload("C", "m", {"ok": True, "k": 1})
        self.assertEqual((p["ok"], p["error"], p["k"]), (False, "m", 1))


if __name__ == "__main__":
    unittest.main()
