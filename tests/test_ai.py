"""Unit tests for modular `ai/` package (prompts, dedup, quality scoring, usage & budgets)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import threading
from typing import Any
from unittest.mock import patch

from tests.helpers import TempDataDirTestCase, mock_response
from application import ai
from application import ai as ai_client
from infrastructure import sqlite as db
from domain.errors import AIBudgetExceededError


class TestAIClient(TempDataDirTestCase):
    def test_normalize_chat_url(self) -> None:
        self.assertEqual(
            ai_client.normalize_chat_url("https://api.deepseek.com/v1"),
            "https://api.deepseek.com/v1/chat/completions",
        )
        self.assertEqual(
            ai_client.normalize_chat_url("https://api.openai.com/v1/"),
            "https://api.openai.com/v1/chat/completions",
        )
        self.assertEqual(
            ai_client.normalize_chat_url("https://example.com/v1/chat/completions"),
            "https://example.com/v1/chat/completions",
        )

    def test_extract_json_object_variants(self) -> None:
        self.assertEqual(ai_client.extract_json_object('{"a": 1}')["a"], 1)
        fenced = '说明如下：\n```json\n{"summary": "ok", "questions": []}\n```'
        self.assertEqual(ai_client.extract_json_object(fenced)["summary"], "ok")
        noisy = '好的，结果是 {"score": 90} 希望有帮助。'
        self.assertEqual(ai_client.extract_json_object(noisy)["score"], 90)

    def test_generate_questions_mock_and_real(self) -> None:
        notes = [
            {"chapterTitle": "第一章", "text": "主动回忆是高效学习的核心机制。", "thought": "多做自我测试"}
        ]
        mock_res = ai_client.generate_questions(
            {"title": "学习之道"}, notes, count=3, question_style="mixed", mock_mode=True
        )
        self.assertTrue(mock_res["mockMode"])
        self.assertEqual(len(mock_res["questions"]), 3)

        fake_llm_reply = """```json
        {
          "summary": "聚焦主动回忆原则",
          "questions": [
            {
              "id": 1,
              "type": "choice",
              "question": "文中认为高效学习的核心机制是？",
              "options": ["主动回忆", "重复朗读", "机械抄写", "被动浏览"],
              "answer": "a",
              "explanation": "笔记明确指出主动回忆是核心机制。",
              "source_quote": "主动回忆是高效学习的核心机制。",
              "chapter": "第一章"
            }
          ]
        }
        ```"""
        with patch("infrastructure.http_client.requests.post") as mock_post:
            mock_post.return_value = mock_response(
                {
                    "choices": [{"message": {"content": fake_llm_reply}}],
                    "usage": {"prompt_tokens": 120, "completion_tokens": 80, "total_tokens": 200},
                }
            )
            res = ai_client.generate_questions(
                {"title": "学习之道"},
                notes,
                count=1,
                question_style="choice",
                ai_config={"baseUrl": "https://api.example.com/v1", "apiKey": "sk-1", "model": "gpt-4o-mini"},
                mock_mode=False,
            )
            self.assertFalse(res["mockMode"])
            self.assertEqual(res["questions"][0]["answer"], "A")
            self.assertTrue(res["questions"][0]["options"][0].startswith("A."))

        usage = db.get_ai_usage_summary(30)
        self.assertGreaterEqual(usage["today"]["realTokens"], 200)

    def test_grade_answer_mock_and_real(self) -> None:
        q = {
            "question": "什么是主动回忆？",
            "source_quote": "主动回忆是高效学习的核心机制。",
            "answer": "不看书直接从记忆中提取信息。",
        }
        mock_grade = ai_client.grade_answer({"title": "学习之道"}, q, "不看原书自己尝试提取知识并复述。", mock_mode=True)
        self.assertTrue(mock_grade["mockMode"])
        self.assertGreaterEqual(mock_grade["score"], 45)

    def test_ai_test_connection(self) -> None:
        mock_conn = ai_client.test_connection(mock_mode=True)
        self.assertTrue(mock_conn["connected"])
        self.assertTrue(mock_conn["mockMode"])

        with patch("infrastructure.http_client.requests.post") as mock_post:
            mock_post.return_value = mock_response({"choices": [{"message": {"content": "OK"}}]})
            real_conn = ai_client.test_connection(
                ai_config={"baseUrl": "https://api.example.com/v1", "apiKey": "sk-1", "model": "m1"},
                mock_mode=False,
            )
            self.assertTrue(real_conn["connected"])
            self.assertEqual(real_conn["reply"], "OK")

    def test_objective_scoring_and_typed_generation(self) -> None:
        r_sc_ok = ai_client.score_objective_question("single_choice", "A", "a")
        self.assertEqual(r_sc_ok["score"], 100.0)
        self.assertTrue(r_sc_ok["isFullScore"])

        r_mc_full = ai_client.score_objective_question("multiple_choice", "ABD", "dba")
        self.assertEqual(r_mc_full["score"], 100.0)
        self.assertTrue(r_mc_full["isFullScore"])

        r_mc_half = ai_client.score_objective_question("multiple_choice", "ABD", "AB")
        self.assertEqual(r_mc_half["score"], 50.0)
        self.assertFalse(r_mc_half["isFullScore"])
        self.assertTrue(r_mc_half["isPartial"])

        r_mc_wrong = ai_client.score_objective_question("indefinite_choice", "AC", "ABC")
        self.assertEqual(r_mc_wrong["score"], 0.0)
        self.assertFalse(r_mc_wrong["isPartial"])

        r_tf_ok = ai_client.score_objective_question("true_false", "B", "B")
        self.assertEqual(r_tf_ok["score"], 100.0)

        q_fill = {"stem": "核心是____。", "standardAnswer": "复利效应", "acceptableAnswers": ["复利"], "scoringRubric": "写对满分"}
        r_fill_exact = ai_client.grade_fill_blank(q_fill, " 复利效应！", mock_mode=True)
        self.assertEqual(r_fill_exact["score"], 100.0)
        self.assertTrue(r_fill_exact["isFullScore"])

        r_fill_diff = ai_client.grade_fill_blank(q_fill, "完全不相关", mock_mode=True)
        self.assertLess(r_fill_diff["score"], 100.0)
        self.assertFalse(r_fill_diff["isFullScore"])

        notes = [
            {"id": "n1", "bookId": "b1", "bookTitle": "学习之道", "chapterTitle": "第一章", "text": "主动回忆能显著提升记忆提取效率。", "thought": "多自测", "date": "2026-12-10"}
        ]
        gen = ai_client.generate_typed_questions(
            {"bookId": "b1", "title": "学习之道"},
            notes,
            {"choice": 2, "true_false": 1, "fill_blank": 1, "qa": 1},
            allowed_choice_types=["single_choice", "multiple_choice"],
            mock_mode=True,
        )
        self.assertEqual(len(gen["questions"]), 5)
        self.assertEqual(gen["questions"][0]["questionType"], "single_choice")
        self.assertEqual(gen["questions"][1]["questionType"], "multiple_choice")
        self.assertEqual(gen["questions"][2]["questionType"], "true_false")
        self.assertEqual(len(gen["questions"][2]["options"]), 2)
        self.assertEqual(gen["questions"][3]["questionType"], "fill_blank")
        self.assertEqual(gen["questions"][4]["questionType"], "qa")
        self.assertTrue(bool(gen["questions"][4]["scoringRubric"]))
        self.assertGreater(gen["questions"][0]["qualityScore"], 0)

    def test_classify_and_filter_simple_highlights(self) -> None:
        self.assertEqual(ai_client.classify_note_for_quiz({"text": "第一章 导言", "chapterTitle": "导言"}), "title_only")
        self.assertEqual(ai_client.classify_note_for_quiz({"text": "1.2 复利效应", "chapterTitle": "其他"}), "title_only")
        self.assertEqual(ai_client.classify_note_for_quiz({"text": "序言", "chapterTitle": ""}), "title_only")
        self.assertEqual(ai_client.classify_note_for_quiz({"text": "边际效用分析", "chapterTitle": "第三章 边际效用分析"}), "title_only")

        self.assertEqual(ai_client.classify_note_for_quiz({"text": "沆瀣一气", "chapterTitle": "正文"}), "word_only")
        self.assertEqual(ai_client.classify_note_for_quiz({"text": "边际效用", "chapterTitle": "正文"}), "word_only")
        self.assertEqual(ai_client.classify_note_for_quiz({"text": "serendipity", "chapterTitle": "正文"}), "word_only")

        self.assertEqual(
            ai_client.classify_note_for_quiz(
                {"text": "边际效用", "thought": "消费越多新增满足感越少，决定定价逻辑。", "chapterTitle": "正文"}
            ),
            "substantive",
        )
        self.assertEqual(
            ai_client.classify_note_for_quiz({"text": "复利需要时间来放大微小的每日进步。", "chapterTitle": "正文"}),
            "substantive",
        )

        with self.assertRaises(ai_client.AIError):
            ai_client.generate_typed_questions(
                {"bookId": "b1", "title": "测试书"},
                [{"id": "t1", "text": "第一章 导言", "chapterTitle": "第一章 导言"}],
                {"choice": 1, "true_false": 0, "fill_blank": 0, "qa": 0},
                mock_mode=True,
            )

        mixed_notes = [
            {"id": "t1", "bookId": "b1", "chapterTitle": "第一章 导言", "text": "第一章 导言"},
            {"id": "w1", "bookId": "b1", "chapterTitle": "正文", "text": "沆瀣一气"},
            {"id": "s1", "bookId": "b1", "chapterTitle": "正文", "text": "真正的学习源于主动从记忆中提取，而非反复阅读。"},
        ]
        mixed_gen = ai_client.generate_typed_questions(
            {"bookId": "b1", "title": "测试书"},
            mixed_notes,
            {"choice": 2, "true_false": 0, "fill_blank": 0, "qa": 0},
            mock_mode=True,
        )
        self.assertEqual(mixed_gen["skippedTitleCount"], 1)
        self.assertIn("已自动跳过 1 条纯标题", mixed_gen["summary"])
        for q in mixed_gen["questions"]:
            self.assertEqual(q["primaryNoteId"], "s1")

        word_gen = ai_client.generate_typed_questions(
            {"bookId": "b1", "title": "语文修养"},
            [{"id": "w1", "bookId": "b1", "chapterTitle": "第三章", "text": "沆瀣一气"}],
            {"choice": 1, "true_false": 0, "fill_blank": 0, "qa": 1},
            mock_mode=True,
        )
        self.assertEqual(len(word_gen["questions"]), 2)
        self.assertIn("字音", word_gen["questions"][0]["stem"])
        self.assertIn("字音字形", word_gen["questions"][1]["stem"])

        captured: dict[str, Any] = {}

        def _fake_post(url, json=None, headers=None, timeout=90):
            captured["messages"] = (json or {}).get("messages") or []
            reply = {
                "summary": "测试",
                "questions": [
                    {
                        "question_type": "single_choice",
                        "stem": "以下关于主动提取的说法正确的是？",
                        "options": ["A. 提升记忆巩固", "B. 无用", "C. 错", "D. 错"],
                        "standard_answer": "A",
                        "explanation": "解析",
                        "source_note_indices": [1],
                        "source_quote": "真正的学习源于主动从记忆中提取，而非反复阅读。",
                    }
                ],
            }
            return mock_response({"choices": [{"message": {"content": __import__("json").dumps(reply, ensure_ascii=False)}}]})

        with patch("infrastructure.http_client.requests.post", side_effect=_fake_post):
            real_gen = ai_client.generate_typed_questions(
                {"bookId": "b1", "title": "测试书"},
                mixed_notes,
                {"choice": 1, "true_false": 0, "fill_blank": 0, "qa": 0},
                ai_config={"baseUrl": "https://api.example.com/v1", "apiKey": "sk-test", "model": "test-model"},
                mock_mode=False,
            )
        self.assertEqual(real_gen["skippedTitleCount"], 1)
        prompt_text = "\n".join(m.get("content", "") for m in captured["messages"])
        self.assertNotIn("摘录：第一章 导言", prompt_text)
        self.assertIn("【简单词语划线：仅限字音/字形", prompt_text)

    def test_dedup_quality_scoring_and_daily_budget_guard(self) -> None:
        sim = ai.compute_stem_similarity(
            "关于主动回忆机制，下列理解最准确的是？",
            "（演示）关于主动回忆机制，下列理解最准确的是",
        )
        self.assertGreater(sim, 0.85)

        candidates = [
            {
                "questionCategory": "choice",
                "stem": "为什么主动回忆能够提升长期记忆效果？",
                "options": ["A. 加强提取线索", "B. 增加疲劳", "C. 减少输入", "D. 纯属巧合"],
                "standardAnswer": "A",
                "explanation": "原文明确阐述提取练习强化神经回路连接。",
                "source_quote": "主动回忆通过提取练习强化长期记忆线索。",
            },
            {
                "questionCategory": "choice",
                "stem": "为什么主动回忆能提升长期记忆的效果？",
                "options": ["A. 加强提取线索", "B. 错", "C. 错", "D. 错"],
                "standardAnswer": "A",
                "explanation": "重复项。",
                "source_quote": "主动回忆通过提取练习强化长期记忆线索。",
            },
        ]
        kept, skipped = ai.filter_duplicate_questions(candidates, existing_stems=[])
        self.assertEqual(len(kept), 1)
        self.assertEqual(skipped, 1)

        good_score, _ = ai.score_question_quality(candidates[0])
        bad_score, bad_notes = ai.score_question_quality(
            {"questionCategory": "choice", "stem": "短", "options": ["A. 1"], "source_quote": ""}
        )
        self.assertGreater(good_score, bad_score)
        self.assertIn("题干过短", bad_notes)

        # Daily budget enforcement & concurrent in-flight reservation guard
        db.set_ai_budget_config(daily_token_limit=100, daily_cost_limit_usd=0.0, daily_call_limit=5)
        db.record_ai_usage(operation="generate_typed", model="gpt-4o-mini", total_tokens=120, is_mock=False)
        with self.assertRaises(AIBudgetExceededError):
            ai.enforce_ai_budget()

        # Note: 1 real call was already recorded above, so daily_call_limit=2 leaves 1 slot for f1 while blocking f2.
        db.set_ai_budget_config(daily_token_limit=0, daily_cost_limit_usd=0.0, daily_call_limit=2)
        entered = threading.Event()
        release = threading.Event()

        def _slow_post(*_args: Any, **_kwargs: Any) -> Any:
            entered.set()
            release.wait(timeout=3.0)
            return mock_response(
                {
                    "choices": [{"message": {"content": '{"ok": true}'}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
                }
            )

        with patch("infrastructure.http_client.requests.post", side_effect=_slow_post):
            with ThreadPoolExecutor(max_workers=2) as pool:
                f1 = pool.submit(
                    ai.call_chat_completion,
                    "https://api.deepseek.com/v1",
                    "sk-concurrent",
                    "deepseek-chat",
                    [{"role": "user", "content": "hi"}],
                )
                self.assertTrue(entered.wait(timeout=2.0))
                f2 = pool.submit(
                    ai.call_chat_completion,
                    "https://api.deepseek.com/v1",
                    "sk-concurrent",
                    "deepseek-chat",
                    [{"role": "user", "content": "hi 2"}],
                )
                with self.assertRaises(AIBudgetExceededError):
                    f2.result(timeout=2.0)
                release.set()
                self.assertEqual(f1.result(timeout=2.0), '{"ok": true}')
