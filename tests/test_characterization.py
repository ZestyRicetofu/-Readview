"""Characterization tests pinning CURRENT business-rule behavior before the onion refactor.

These lock SM-2 scheduling, best score / ever_wrong bookkeeping and pool tagging so that
moving the rules into `domain/` (phase B) must not change results.
"""

from __future__ import annotations

from tests.helpers import TempDataDirTestCase
from infrastructure import sqlite as db


def _mk_question(stem: str = "S") -> int:
    items = db.insert_questions(
        [
            {
                "bookId": "b1",
                "bookTitle": "书A",
                "chapterTitle": "第1章",
                "noteDate": "2026-12-10",
                "source_quote": "原文-" + stem,
                "questionType": "single_choice",
                "questionCategory": "choice",
                "stem": stem,
                "options": ["A. 1", "B. 2", "C. 3", "D. 4"],
                "standardAnswer": "A",
            }
        ]
    )
    return int(items[0]["id"])


def _attempt(qid: int, full: bool, score: float | None = None) -> dict:
    sc = score if score is not None else (100.0 if full else 0.0)
    return db.record_attempt(qid, "s1", "A", sc, 100.0, full, False, "exact", {})


class TestSM2Scheduling(TempDataDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        db.init_db()

    def test_initial_defaults(self) -> None:
        q = db.get_question(_mk_question("init"))
        self.assertEqual(q["reviewIntervalDays"], 0)
        self.assertEqual(q["easeFactor"], 2.5)
        self.assertFalse(q["everWrong"])

    def test_full_score_interval_progression(self) -> None:
        qid = _mk_question("prog")
        q1 = _attempt(qid, True)
        self.assertEqual((q1["reviewIntervalDays"], q1["easeFactor"]), (1, 2.58))
        q2 = _attempt(qid, True)
        self.assertEqual((q2["reviewIntervalDays"], q2["easeFactor"]), (3, 2.66))
        q3 = _attempt(qid, True)
        self.assertEqual(q3["reviewIntervalDays"], round(3 * 2.66))  # 8
        self.assertEqual(q3["easeFactor"], 2.74)
        self.assertTrue(q3["nextReviewAt"])

    def test_wrong_resets_interval_and_lowers_ease(self) -> None:
        qid = _mk_question("wrong")
        _attempt(qid, True)
        _attempt(qid, True)
        q = _attempt(qid, False)
        self.assertEqual(q["reviewIntervalDays"], 1)
        self.assertEqual(q["easeFactor"], 2.46)  # 2.66 - 0.2
        self.assertTrue(q["everWrong"])
        self.assertFalse(q["lastIsFullScore"])

    def test_ease_bounds(self) -> None:
        qid = _mk_question("bounds")
        q = {}
        for _ in range(12):
            q = _attempt(qid, False)
        self.assertEqual(q["easeFactor"], 1.3)  # floor
        qid2 = _mk_question("bounds2")
        for _ in range(20):
            q = _attempt(qid2, True)
        self.assertEqual(q["easeFactor"], 3.0)  # ceiling
        self.assertLessEqual(q["reviewIntervalDays"], 180)  # cap

    def test_best_score_counts_and_ever_wrong_sticky(self) -> None:
        qid = _mk_question("best")
        _attempt(qid, False, 40.0)
        _attempt(qid, False, 70.0)
        q = _attempt(qid, True)
        self.assertEqual(q["bestScore"], 100.0)
        self.assertEqual(q["attemptCount"], 3)
        self.assertEqual(q["correctCount"], 1)
        self.assertEqual(q["wrongCount"], 2)
        self.assertTrue(q["everWrong"])  # stays True after a later full score
        self.assertTrue(q["lastIsFullScore"])

    def test_unknown_question_raises(self) -> None:
        with self.assertRaises(ValueError):
            _attempt(999999, True)


class TestPoolClassification(TempDataDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        db.init_db()

    def test_wrong_favorite_existing_pools(self) -> None:
        scope = {"mode": "book", "bookId": "b1"}
        q_new = _mk_question("p-new")
        q_wrong = _mk_question("p-wrong")
        q_fav = _mk_question("p-fav")
        _attempt(q_wrong, False)
        db.set_favorite(q_fav, True)
        stats = db.get_pool_stats(scope, ["single_choice"])
        self.assertEqual(stats["wrong"]["choice"], 1)
        self.assertEqual(stats["favorite"]["choice"], 1)
        self.assertEqual(stats["existing"]["choice"], 1)  # only the untouched, non-favorite one
        # a wrong question that later gets full score leaves the wrong pool
        _attempt(q_wrong, True)
        stats = db.get_pool_stats(scope, ["single_choice"])
        self.assertEqual(stats["wrong"]["choice"], 0)
        self.assertIsNotNone(q_new)


if __name__ == "__main__":
    import unittest

    unittest.main()
