"""Tests for externalized 3-rule JSON config and unified priority scoring."""

from __future__ import annotations

from datetime import date, timedelta
import json
from pathlib import Path
import tempfile
import unittest

import tests.helpers  # noqa: F401
from domain.review_recommendations import (
    DEFAULT_RULES_PATH,
    compute_unified_priority_score,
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

    def test_load_default_three_rules_and_override_scoring(self) -> None:
        self.assertTrue(DEFAULT_RULES_PATH.is_file())
        cfg, src = load_review_recommendation_rules()
        self.assertEqual(src, str(DEFAULT_RULES_PATH))
        self.assertEqual(cfg["version"], "1.1")
        rule_ids = [r["id"] for r in cfg["rules"]]
        self.assertEqual(rule_ids, ["recently_finished", "fast_progress", "concurrent_similar_topic"])
        self.assertNotIn("wrong_questions_focus", rule_ids)
        self.assertNotIn("stale_notes_revisit", rule_ids)
        self.assertIn("scoring", cfg)

        with tempfile.TemporaryDirectory() as tmp:
            override_file = Path(tmp) / "custom_rules.json"
            override_file.write_text(
                json.dumps(
                    {
                        "global": {"maxRecommendations": 2},
                        "scoring": {"weights": {"recency": 0.5}},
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
            self.assertEqual(merged["scoring"]["weights"]["recency"], 0.5)
            # Other weights preserved
            self.assertEqual(merged["scoring"]["weights"]["intensity"], 0.25)
            rf = next(r for r in merged["rules"] if r["id"] == "recently_finished")
            self.assertEqual(rf["criteria"]["minNotes"], 20)
            self.assertEqual(rf["criteria"]["recentDays"], 30)

    def test_unified_scoring_function_behavior(self) -> None:
        cfg, _ = load_review_recommendation_rules()
        scoring_cfg = cfg["scoring"]

        high_score, high_bd = compute_unified_priority_score(
            {
                "granularity": "book",
                "daysAgo": 0,
                "recentNotes": 12,
                "readTimeMinutes": 180,
                "coverageCount": 4,
                "isFinished": True,
                "readingProgress": 100,
                "totalNotes": 20,
                "daysSinceLastReview": None,
            },
            "recently_finished",
            scoring_cfg,
        )
        self.assertEqual(high_score, 100.0)
        self.assertEqual(high_bd["recency"], 1.0)
        self.assertEqual(high_bd["completionOrSynergy"], 1.0)

        older_score, _ = compute_unified_priority_score(
            {
                "granularity": "book",
                "daysAgo": 15,
                "recentNotes": 4,
                "readTimeMinutes": 60,
                "coverageCount": 2,
                "isFinished": False,
                "readingProgress": 50,
                "totalNotes": 8,
                "daysSinceLastReview": None,
            },
            "fast_progress",
            scoring_cfg,
        )
        self.assertLess(older_score, high_score)

        cooled_score, _ = compute_unified_priority_score(
            {
                "granularity": "book",
                "daysAgo": 0,
                "recentNotes": 12,
                "readTimeMinutes": 180,
                "coverageCount": 4,
                "isFinished": True,
                "readingProgress": 100,
                "totalNotes": 20,
                "daysSinceLastReview": 1,
            },
            "recently_finished",
            scoring_cfg,
        )
        self.assertLess(cooled_score, high_score)

    def test_unified_ranking_across_book_and_topic_granularities(self) -> None:
        cfg, _ = load_review_recommendation_rules()
        books = [
            # Strongest: recently finished today, heavy notes & reading time
            {
                "bookId": "b_golden",
                "title": "金枝",
                "author": "弗雷泽",
                "primaryCategory": "人类学",
                "finishReading": True,
                "readingProgress": 100,
                "readUpdateDate": self._d(0),
                "readTimeSeconds": 10800,
                "readTimeFormatted": "3小时0分钟",
                "notes": _make_notes("b_golden", 20, [self._d(0), self._d(1)], ["一", "二", "三", "四"]),
                "questionCount": 0,
                "wrongCount": 0,
                "lastReviewedDate": "",
            },
            # Two concurrent "统计学" books (topic granularity)
            {
                "bookId": "b_stat1",
                "title": "女士品茶",
                "author": "萨尔斯伯格",
                "primaryCategory": "统计学",
                "finishReading": False,
                "readingProgress": 55,
                "readUpdateDate": self._d(1),
                "readTimeSeconds": 5400,
                "readTimeFormatted": "1小时30分钟",
                "notes": _make_notes("b_stat1", 8, [self._d(1), self._d(2)], ["第一章", "第二章"]),
                "questionCount": 0,
                "wrongCount": 0,
                "lastReviewedDate": "",
            },
            {
                "bookId": "b_stat2",
                "title": "统计学的世界",
                "author": "戴维·摩尔",
                "primaryCategory": "统计学",
                "finishReading": False,
                "readingProgress": 40,
                "readUpdateDate": self._d(2),
                "readTimeSeconds": 4800,
                "readTimeFormatted": "1小时20分钟",
                "notes": _make_notes("b_stat2", 7, [self._d(2), self._d(3)], ["第一章", "第二章"]),
                "questionCount": 0,
                "wrongCount": 0,
                "lastReviewedDate": "",
            },
            # Moderate: finished 12 days ago with fewer notes
            {
                "bookId": "b_civ",
                "title": "文明的故事",
                "author": "威尔·杜兰特",
                "primaryCategory": "历史",
                "finishReading": True,
                "readingProgress": 100,
                "readUpdateDate": self._d(12),
                "readTimeSeconds": 3600,
                "readTimeFormatted": "1小时0分钟",
                "notes": _make_notes("b_civ", 5, [self._d(12), self._d(13)], ["序章", "第一章"]),
                "questionCount": 0,
                "wrongCount": 0,
                "lastReviewedDate": "",
            },
        ]

        recs = evaluate_review_recommendations(books, cfg, reference_date=self.ref)
        scores = [r["score"] for r in recs]
        self.assertEqual(scores, sorted(scores, reverse=True))

        # Check expected granularity mix, titles, and lean scope summaries
        self.assertEqual(recs[0]["title"], "《金枝》")
        self.assertEqual(recs[0]["granularity"], "book")
        self.assertEqual(recs[0]["scopeSummary"], "全书 · 20 条笔记")

        topic_card = next(r for r in recs if r["granularity"] == "topic")
        self.assertEqual(topic_card["title"], "统计学主题（2 本书）")
        self.assertEqual(set(topic_card["bookIds"]), {"b_stat1", "b_stat2"})
        self.assertEqual(topic_card["scope"]["mode"], "suggest")
        self.assertIn("15 条笔记", topic_card["scopeSummary"])
        self.assertIn("scoreBreakdown", topic_card["metrics"])

        # Topic card ranks strictly ahead of older finished book b_civ
        topic_idx = recs.index(topic_card)
        civ_idx = next(i for i, r in enumerate(recs) if r["bookIds"] == ["b_civ"])
        self.assertLess(topic_idx, civ_idx)

        # Single-book dedupe holds across book-granularity rules
        single_bids = [r["bookIds"][0] for r in recs if r["granularity"] == "book"]
        self.assertEqual(len(single_bids), len(set(single_bids)))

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
        self.assertEqual(recs[0]["granularity"], "book")
        self.assertEqual(recs[0]["badge"], cfg["global"]["fallbackBadge"])


if __name__ == "__main__":
    unittest.main()
