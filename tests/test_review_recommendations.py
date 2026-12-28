"""Tests for externalized JSON rules and the review recommendation engine."""

from __future__ import annotations

from datetime import date, timedelta
import json
from pathlib import Path
import tempfile
import unittest

import tests.helpers  # noqa: F401
from domain.review_recommendations import (
    DEFAULT_RULES_PATH,
    evaluate_review_recommendations,
    load_review_recommendation_rules,
)


def _make_notes(book_id: str, count: int, dates: list[str], chapters: list[str] | None = None) -> list[dict]:
    notes = []
    for idx in range(count):
        d = dates[idx % len(dates)]
        ch = chapters[idx % len(chapters)] if chapters else f"第 {(idx % 3) + 1} 章"
        notes.append(
            {
                "id": f"n{idx + 1}",
                "kind": "highlight",
                "chapterTitle": ch,
                "text": f"{book_id} note content {idx + 1}",
                "thought": "",
                "date": d,
                "latestActivityDate": d,
            }
        )
    return notes


class TestReviewRecommendations(unittest.TestCase):
    def setUp(self) -> None:
        self.ref = date(2026, 12, 28)

    def _d(self, days_ago: int) -> str:
        return (self.ref - timedelta(days=days_ago)).isoformat()

    def test_load_default_and_override_rules(self) -> None:
        self.assertTrue(DEFAULT_RULES_PATH.is_file())
        cfg, src = load_review_recommendation_rules()
        self.assertEqual(src, str(DEFAULT_RULES_PATH))
        self.assertEqual(cfg["version"], "1.0")
        rule_ids = [r["id"] for r in cfg["rules"]]
        self.assertIn("recently_finished", rule_ids)
        self.assertIn("fast_progress", rule_ids)
        self.assertIn("concurrent_similar_topic", rule_ids)
        self.assertIn("wrong_questions_focus", rule_ids)
        self.assertIn("stale_notes_revisit", rule_ids)

        with tempfile.TemporaryDirectory() as tmp:
            override_file = Path(tmp) / "custom_rules.json"
            override_file.write_text(
                json.dumps(
                    {
                        "global": {"maxRecommendations": 2},
                        "rules": [
                            {
                                "id": "recently_finished",
                                "criteria": {"minNotes": 20},
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            merged, merged_src = load_review_recommendation_rules(override_file)
            self.assertEqual(merged_src, str(override_file))
            self.assertEqual(merged["global"]["maxRecommendations"], 2)
            rf = next(r for r in merged["rules"] if r["id"] == "recently_finished")
            self.assertEqual(rf["criteria"]["minNotes"], 20)
            # Unspecified criteria remain from base
            self.assertEqual(rf["criteria"]["recentDays"], 30)

    def test_all_five_rules_and_dedupe(self) -> None:
        cfg, _ = load_review_recommendation_rules()
        books = [
            # 1. Recently finished (3 days ago, 6 notes)
            {
                "bookId": "b_fin",
                "title": "刚刚读完",
                "author": "作者A",
                "primaryCategory": "心理",
                "finishReading": True,
                "readingProgress": 100,
                "readUpdateDate": self._d(3),
                "notes": _make_notes("b_fin", 6, [self._d(3), self._d(5)]),
                "questionCount": 0,
                "wrongCount": 0,
                "lastReviewedDate": "",
            },
            # 2. Fast progress (in progress, 6 recent notes across 3 chapters)
            {
                "bookId": "b_fast",
                "title": "推进很快",
                "author": "作者B",
                "primaryCategory": "经济",
                "finishReading": False,
                "readingProgress": 52,
                "readUpdateDate": self._d(1),
                "readTimeSeconds": 5400,
                "readTimeFormatted": "1小时30分钟",
                "notes": _make_notes("b_fast", 6, [self._d(1), self._d(2)], ["第一章", "第二章", "第三章"]),
                "questionCount": 0,
                "wrongCount": 0,
                "lastReviewedDate": "",
            },
            # 3. Concurrent similar topic (paired with b_fast in "经济")
            {
                "bookId": "b_econ2",
                "title": "共读经济",
                "author": "作者C",
                "primaryCategory": "经济",
                "finishReading": False,
                "readingProgress": 30,
                "readUpdateDate": self._d(4),
                "notes": _make_notes("b_econ2", 4, [self._d(4), self._d(6)]),
                "questionCount": 0,
                "wrongCount": 0,
                "lastReviewedDate": "",
            },
            # 4. Wrong questions focus
            {
                "bookId": "b_wrong",
                "title": "错题较多",
                "author": "作者D",
                "primaryCategory": "历史",
                "finishReading": False,
                "readingProgress": 60,
                "readUpdateDate": self._d(10),
                "notes": _make_notes("b_wrong", 4, [self._d(10)]),
                "questionCount": 6,
                "wrongCount": 3,
                "lastReviewedDate": self._d(10),
            },
            # 5. Stale notes revisit (40 days idle, 8 notes, never reviewed)
            {
                "bookId": "b_stale",
                "title": "久未回顾",
                "author": "作者E",
                "primaryCategory": "哲学",
                "finishReading": False,
                "readingProgress": 70,
                "readUpdateDate": self._d(40),
                "notes": _make_notes("b_stale", 8, [self._d(40), self._d(42)]),
                "questionCount": 0,
                "wrongCount": 0,
                "lastReviewedDate": "",
            },
        ]

        recs = evaluate_review_recommendations(books, cfg, reference_date=self.ref)
        rule_ids = {r["ruleId"] for r in recs}
        self.assertIn("recently_finished", rule_ids)
        self.assertIn("fast_progress", rule_ids)
        self.assertIn("concurrent_similar_topic", rule_ids)
        self.assertIn("wrong_questions_focus", rule_ids)
        self.assertIn("stale_notes_revisit", rule_ids)

        # Single-book dedupe ensures each book appears at most once as a single-book card
        single_bids = [r["bookIds"][0] for r in recs if len(r["bookIds"]) == 1]
        self.assertEqual(len(single_bids), len(set(single_bids)))

        # Multi-book card includes both "经济" books even though b_fast has its own card
        conc = next(r for r in recs if r["ruleId"] == "concurrent_similar_topic")
        self.assertEqual(set(conc["bookIds"]), {"b_fast", "b_econ2"})
        self.assertEqual(conc["scope"]["mode"], "suggest")

    def test_reviewed_cooldown_penalizes_score(self) -> None:
        cfg, _ = load_review_recommendation_rules()
        base_book = {
            "bookId": "b_cool",
            "title": "冷却测试",
            "author": "作者",
            "primaryCategory": "科技",
            "finishReading": True,
            "readingProgress": 100,
            "readUpdateDate": self._d(2),
            "notes": _make_notes("b_cool", 5, [self._d(2)]),
            "questionCount": 2,
            "wrongCount": 0,
        }
        fresh = evaluate_review_recommendations([{**base_book, "lastReviewedDate": ""}], cfg, reference_date=self.ref)
        cooled = evaluate_review_recommendations([{**base_book, "lastReviewedDate": self._d(1)}], cfg, reference_date=self.ref)
        self.assertGreater(fresh[0]["score"], cooled[0]["score"])

    def test_fallback_when_no_rule_matches(self) -> None:
        cfg, _ = load_review_recommendation_rules()
        # Disable every rule so fallback must trigger
        cfg["rules"] = [{**r, "enabled": False} for r in cfg["rules"]]
        books = [
            {
                "bookId": "b_fb",
                "title": "兜底书",
                "author": "作者",
                "primaryCategory": "未分类",
                "finishReading": False,
                "readingProgress": 10,
                "readUpdateDate": self._d(2),
                "notes": _make_notes("b_fb", 2, [self._d(2)]),
            }
        ]
        recs = evaluate_review_recommendations(books, cfg, reference_date=self.ref)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["ruleId"], "fallback_recent")
        self.assertEqual(recs[0]["badge"], cfg["global"]["fallbackBadge"])


if __name__ == "__main__":
    unittest.main()
