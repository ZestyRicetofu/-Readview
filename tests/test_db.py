"""Unit tests for SQLite `db/` package (pools, schemes, FTS5, migrations v1->v4, restore)."""

from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import tempfile
import threading
from unittest.mock import patch

from tests.helpers import TempDataDirTestCase
import app_logging
from infrastructure import sqlite as db
from services import sync_service


class TestQuestionBankDB(TempDataDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        db.init_db()

    def test_insert_pools_attempts_favorites_and_void_appeal(self) -> None:
        items = [
            {
                "bookId": "b1",
                "bookTitle": "书A",
                "chapterTitle": "第1章",
                "noteDate": "2026-12-10",
                "source_quote": "原文1",
                "questionType": "single_choice",
                "questionCategory": "choice",
                "stem": "单选1",
                "options": ["A. 1", "B. 2", "C. 3", "D. 4"],
                "standardAnswer": "A",
            },
            {
                "bookId": "b1",
                "bookTitle": "书A",
                "chapterTitle": "第1章",
                "noteDate": "2026-12-10",
                "source_quote": "原文2",
                "questionType": "multiple_choice",
                "questionCategory": "choice",
                "stem": "多选1",
                "options": ["A. 1", "B. 2", "C. 3", "D. 4"],
                "standardAnswer": "AB",
            },
            {
                "bookId": "b1",
                "bookTitle": "书A",
                "chapterTitle": "第1章",
                "noteDate": "2026-12-10",
                "source_quote": "原文3",
                "questionType": "true_false",
                "questionCategory": "true_false",
                "stem": "判断1",
                "options": ["A. 正确", "B. 错误"],
                "standardAnswer": "A",
            },
        ]
        inserted = db.insert_questions(items)
        self.assertEqual(len(inserted), 3)
        self.assertEqual(inserted[0]["sourceNoteKey"], "b1::")

        specific = db.insert_questions(
            [
                {
                    "bookId": "b9",
                    "primaryNoteId": "hl_42",
                    "noteIds": ["hl_42"],
                    "questionType": "single_choice",
                    "questionCategory": "choice",
                    "stem": "粒度测试",
                }
            ]
        )
        self.assertEqual(specific[0]["primaryNoteId"], "hl_42")
        self.assertEqual(specific[0]["sourceNoteKey"], "b9::hl_42")
        self.assertEqual(specific[0]["noteIds"], ["hl_42"])

        stats_single = db.get_pool_stats({"mode": "book", "bookId": "b1"}, ["single_choice"])
        self.assertEqual(stats_single["existing"]["choice"], 1)
        self.assertEqual(stats_single["existing"]["true_false"], 1)

        stats_multi = db.get_pool_stats({"mode": "book", "bookId": "b1"}, ["single_choice", "multiple_choice"])
        self.assertEqual(stats_multi["existing"]["choice"], 2)

        db.record_attempt(inserted[0]["id"], "s1", "B", 0.0, 100.0, False, False, "exact", {})
        stats_after_wrong = db.get_pool_stats({"mode": "book", "bookId": "b1"}, ["single_choice"])
        self.assertEqual(stats_after_wrong["wrong"]["choice"], 1)
        self.assertEqual(stats_after_wrong["existing"]["choice"], 0)

        db.set_favorite(inserted[2]["id"], True)
        stats_fav = db.get_pool_stats({"mode": "book", "bookId": "b1"}, ["single_choice"])
        self.assertEqual(stats_fav["favorite"]["true_false"], 1)

        ap_id = db.create_appeal(inserted[0]["id"], "appeal", "B", "", "AI解释")
        voided_q = db.resolve_appeal(ap_id, inserted[0]["id"], accepted=False)
        self.assertTrue(voided_q["isVoided"])
        self.assertLess(voided_q["qualityScore"], 75.0)
        stats_after_void = db.get_pool_stats({"mode": "book", "bookId": "b1"}, ["single_choice"])
        self.assertEqual(stats_after_void["wrong"]["choice"], 0)

        db.record_attempt(inserted[2]["id"], "s1", "A", 100.0, 100.0, True, False, "exact", {})
        study_stats = db.get_study_stats()
        self.assertEqual(study_stats["totalQuestions"], 3)
        self.assertEqual(study_stats["voidedQuestions"], 1)
        self.assertEqual(study_stats["favoriteQuestions"], 1)
        self.assertEqual(study_stats["totalAttempts"], 2)
        self.assertEqual(study_stats["fullScoreAttempts"], 1)
        self.assertEqual(study_stats["accuracyRate"], 50)
        self.assertEqual(study_stats["categoryBreakdown"]["true_false"]["accuracyRate"], 100)

    def test_quiz_schemes_crud_and_seeding(self) -> None:
        initial = db.list_quiz_schemes()
        self.assertEqual(len(initial["schemes"]), 4)
        self.assertEqual(initial["defaultSchemeId"], "scheme_all_choice")
        self.assertTrue(initial["schemes"][0]["isDefault"])

        created = db.create_quiz_scheme(
            name="晚间速测",
            note="睡前十分钟",
            counts={"choice": 3, "true_false": 2, "fill_blank": 0, "qa": 0},
            sources=["new", "wrong"],
            difficulty="deep",
            is_default=True,
        )
        new_id = created["scheme"]["id"]
        self.assertEqual(created["scheme"]["name"], "晚间速测")
        self.assertEqual(created["scheme"]["note"], "睡前十分钟")
        self.assertEqual(created["scheme"]["totalCount"], 5)
        self.assertEqual(created["defaultSchemeId"], new_id)

        updated = db.update_quiz_scheme(
            new_id,
            name="晚间精测",
            note="更新备注",
            counts={"choice": 2, "true_false": 1, "fill_blank": 1, "qa": 0},
            sources=["new", "favorite"],
            difficulty="medium",
        )
        self.assertEqual(updated["scheme"]["name"], "晚间精测")
        self.assertEqual(updated["scheme"]["note"], "更新备注")
        self.assertEqual(updated["scheme"]["totalCount"], 4)
        self.assertEqual(updated["scheme"]["sources"], ["new", "favorite"])

        db.delete_quiz_scheme("scheme_all_choice")
        db.init_db()
        after_reinit = db.list_quiz_schemes()
        self.assertNotIn("scheme_all_choice", [s["id"] for s in after_reinit["schemes"]])

        after_del_default = db.delete_quiz_scheme(new_id)
        self.assertTrue(after_del_default["defaultSchemeId"])

        for s in list(after_del_default["schemes"])[:-1]:
            db.delete_quiz_scheme(s["id"])
        last_list = db.list_quiz_schemes()["schemes"]
        self.assertEqual(len(last_list), 1)
        with self.assertRaises(ValueError):
            db.delete_quiz_scheme(last_list[0]["id"])

    def test_backup_and_restore_db_from_bytes(self) -> None:
        db.insert_questions([{"bookId": "b_keep", "questionType": "single_choice", "questionCategory": "choice", "stem": "原始题目"}])
        snap = db.export_db_backup_bytes()

        db.insert_questions([{"bookId": "b_extra", "questionType": "single_choice", "questionCategory": "choice", "stem": "恢复后应消失"}])
        self.assertEqual(db.get_study_stats()["totalQuestions"], 2)

        with self.assertRaises(ValueError):
            db.restore_db_from_bytes(b"not a sqlite file")

        res = db.restore_db_from_bytes(snap)
        self.assertTrue(res["restored"])
        self.assertTrue(bool(res["preRestoreBackupPath"]))
        self.assertEqual(db.get_study_stats()["totalQuestions"], 1)

        # Reject backups produced by a newer schema version
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tf:
            tf.write(snap)
            future_path = Path(tf.name)
        try:
            fc = sqlite3.connect(str(future_path))
            fc.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION + 1}")
            fc.commit()
            fc.close()
            with self.assertRaises(ValueError):
                db.restore_db_from_bytes(future_path.read_bytes())
        finally:
            future_path.unlink(missing_ok=True)

        # Pre-restore backups are pruned to keep at most 5
        for _ in range(6):
            db.restore_db_from_bytes(snap)
        backups = list(db.get_db_path().parent.glob("wereview-pre-restore-*.db"))
        self.assertLessEqual(len(backups), 5)

    def test_concurrent_init_db_and_orphan_job_cleanup(self) -> None:
        db.reset_init_cache()
        errors: list[Exception] = []

        def _worker() -> None:
            try:
                db.init_db(force=True)
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=_worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])

        db.upsert_job(job_id="orphan_1", job_type="sync", status="running", detail="mid-sync")
        db.upsert_job(job_id="orphan_2", job_type="assemble", status="queued", detail="queued")
        db.upsert_job(job_id="done_1", job_type="sync", status="completed", progress=100.0)
        self.assertTrue(db.has_active_jobs())
        cleaned = db.fail_orphaned_jobs()
        self.assertEqual(cleaned, 2)
        self.assertFalse(db.has_active_jobs())
        self.assertEqual(db.get_job("orphan_1")["status"], "failed")
        self.assertEqual(db.get_job("orphan_1")["errorCode"], "SERVER_RESTARTED")
        self.assertEqual(db.get_job("done_1")["status"], "completed")

    def test_app_usage_and_extended_study_stats(self) -> None:
        from datetime import date, timedelta
        import json as _json

        today = date.today()
        d_prev1 = (today - timedelta(days=1)).isoformat()
        d_prev2 = (today - timedelta(days=2)).isoformat()
        d_old = (today - timedelta(days=5)).isoformat()
        db.set_meta("app_first_used_date", d_old)
        db.set_meta("app_active_dates_json", _json.dumps([d_old, d_prev2, d_prev1]))
        db.set_meta("app_launch_count", "4")

        db.record_app_activity(increment_launch=True)
        app_stats = db.get_app_usage_stats()
        self.assertEqual(app_stats["firstUsedDate"], d_old)
        self.assertEqual(app_stats["companionDays"], 6)
        self.assertEqual(app_stats["activeDays"], 4)
        self.assertEqual(app_stats["currentStreakDays"], 3)
        self.assertEqual(app_stats["longestStreakDays"], 3)
        self.assertEqual(app_stats["launchCount"], 5)

        db.create_quiz_session(
            "sess_stats_1",
            scheme_name="全选择题 · 5题",
            source_mode="book",
            difficulty="deep",
            total_questions=2,
            is_mock=False,
        )
        qs = db.insert_questions(
            [
                {
                    "sessionId": "sess_stats_1",
                    "bookId": "b_stats",
                    "bookTitle": "统计测试书",
                    "questionType": "single_choice",
                    "questionCategory": "choice",
                    "difficulty": "deep",
                    "stem": "统计题1",
                    "options": ["A. 1", "B. 2", "C. 3", "D. 4"],
                    "standardAnswer": "A",
                },
                {
                    "sessionId": "sess_stats_1",
                    "bookId": "b_stats",
                    "bookTitle": "统计测试书",
                    "questionType": "true_false",
                    "questionCategory": "true_false",
                    "difficulty": "basic",
                    "stem": "统计题2",
                    "options": ["A. 正确", "B. 错误"],
                    "standardAnswer": "A",
                },
            ]
        )
        db.record_attempt(qs[0]["id"], "sess_stats_1", "A", 100.0, 100.0, True, False, "exact", {})
        db.record_attempt(qs[1]["id"], "sess_stats_1", "B", 0.0, 100.0, False, False, "exact", {})

        study = db.get_study_stats()
        self.assertEqual(study["totalAttempts"], 2)
        self.assertEqual(study["avgScore"], 50.0)
        self.assertEqual(study["accuracyRate"], 50)
        self.assertEqual(study["studyActiveDays"], 1)
        self.assertEqual(study["studyStreakDays"], 1)
        self.assertEqual(len(study["dailyTrend"]), 14)
        self.assertEqual(study["dailyTrend"][-1]["attempts"], 2)
        self.assertEqual(study["difficultyBreakdown"]["deep"]["accuracyRate"], 100)
        self.assertEqual(study["difficultyBreakdown"]["basic"]["accuracyRate"], 0)
        self.assertEqual(study["topReviewedBooks"][0]["bookId"], "b_stats")
        self.assertEqual(study["topReviewedBooks"][0]["accuracyRate"], 50)
        self.assertEqual(study["topReviewedBooks"][0]["wrongPoolCount"], 1)
        self.assertEqual(len(study["recentSessions"]), 1)
        self.assertEqual(study["recentSessions"][0]["answeredQuestions"], 2)
        self.assertEqual(study["recentSessions"][0]["avgScore"], 50.0)


class TestReadingDataArchitecture(TempDataDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        db.init_db()

    def test_incremental_watermark_and_soft_delete_preserves_questions(self) -> None:
        db.insert_questions(
            [
                {
                    "bookId": "b1",
                    "bookTitle": "好书",
                    "primaryNoteId": "n1",
                    "sourceNoteKey": "b1::n1",
                    "questionType": "single_choice",
                    "questionCategory": "choice",
                    "stem": "测试题干",
                    "options": ["A. 1", "B. 2", "C. 3", "D. 4"],
                    "standardAnswer": "A",
                }
            ]
        )

        nb_v1 = {
            "books": [
                {"bookId": "b1", "title": "好书", "author": "甲", "totalNoteCount": 2, "sort": 1000, "updatedDate": "2026-12-01"},
                {"bookId": "b2", "title": "稳书", "author": "乙", "totalNoteCount": 1, "sort": 900, "updatedDate": "2026-11-20"},
            ]
        }
        bn_v1 = {
            "b1": {
                "book": {"bookId": "b1", "title": "好书", "author": "甲"},
                "chapters": [
                    {
                        "chapterKey": "uid:1",
                        "chapterUid": 1,
                        "chapterIdx": 1,
                        "title": "第1章",
                        "notes": [
                            {"id": "n1", "kind": "highlight", "text": "旧笔记1", "date": "2026-12-01", "createTime": 1000, "thoughts": []},
                            {"id": "n2", "kind": "highlight", "text": "保留笔记2", "date": "2026-12-01", "createTime": 1005, "thoughts": []},
                        ],
                    }
                ],
            },
            "b2": {
                "book": {"bookId": "b2", "title": "稳书", "author": "乙"},
                "chapters": [
                    {
                        "chapterKey": "uid:2",
                        "chapterUid": 2,
                        "chapterIdx": 1,
                        "title": "第1章",
                        "notes": [
                            {"id": "m1", "kind": "highlight", "text": "不变内容", "date": "2026-11-20", "createTime": 900, "thoughts": []},
                        ],
                    }
                ],
            },
        }

        with (
            patch("infrastructure.weread.client.fetch_notebooks", return_value=nb_v1),
            patch("infrastructure.weread.client.call_gateway", return_value={}),
            patch("infrastructure.weread.client.fetch_book_notes", side_effect=lambda _k, bid: bn_v1[bid]) as mock_bn,
        ):
            res1 = sync_service.sync_reading_data("wrk-t")
            self.assertEqual(res1["sync"]["booksSynced"], 2)
            self.assertEqual(mock_bn.call_count, 2)

            mock_bn.reset_mock()
            res2 = sync_service.sync_reading_data("wrk-t")
            self.assertEqual(res2["sync"]["booksSynced"], 0)
            self.assertEqual(res2["sync"]["booksSkippedUnchanged"], 2)
            mock_bn.assert_not_called()

        nb_v2 = {
            "books": [
                {"bookId": "b1", "title": "好书", "author": "甲", "totalNoteCount": 1, "sort": 2000, "updatedDate": "2026-12-02"},
                {"bookId": "b2", "title": "稳书", "author": "乙", "totalNoteCount": 1, "sort": 900, "updatedDate": "2026-11-20"},
            ]
        }
        bn_v2_b1 = {
            "book": {"bookId": "b1", "title": "好书", "author": "甲"},
            "chapters": [
                {
                    "chapterKey": "uid:1",
                    "chapterUid": 1,
                    "chapterIdx": 1,
                    "title": "第1章",
                    "notes": [
                        {"id": "n2", "kind": "highlight", "text": "保留笔记2", "date": "2026-12-01", "createTime": 1005, "thoughts": []},
                    ],
                }
            ],
        }
        with (
            patch("infrastructure.weread.client.fetch_notebooks", return_value=nb_v2),
            patch("infrastructure.weread.client.call_gateway", return_value={}),
            patch("infrastructure.weread.client.fetch_book_notes", return_value=bn_v2_b1) as mock_bn2,
        ):
            res3 = sync_service.sync_reading_data("wrk-t")
            mock_bn2.assert_called_once_with("wrk-t", "b1")
            self.assertEqual(res3["sync"]["booksSynced"], 1)
            self.assertEqual(res3["sync"]["notesSoftDeleted"], 1)

        local_b1 = db.query_book_notes("b1")
        note_ids = [n["id"] for n in local_b1["chapters"][0]["notes"]]
        self.assertEqual(note_ids, ["n2"])
        self.assertEqual(db.get_study_stats()["totalQuestions"], 1)
        with db._connect() as conn:
            q_row = conn.execute("SELECT source_note_deleted FROM questions WHERE source_note_key='b1::n1'").fetchone()
        self.assertEqual(int(q_row["source_note_deleted"]), 1)

    def test_relations_propagation_sessions_fts5_and_v1_migration(self) -> None:
        db.upsert_books_from_sync(
            [{"bookId": "b_prop", "title": "旧书名", "author": "旧作者", "totalNoteCount": 1, "sort": 100}],
            [{"bookId": "b_prop", "category": "经济理财-宏观"}],
            {},
        )
        db.replace_book_chapters_and_notes(
            "b_prop",
            {
                "book": {"bookId": "b_prop", "title": "旧书名", "author": "旧作者"},
                "chapters": [
                    {
                        "chapterKey": "uid:10",
                        "chapterUid": 10,
                        "chapterIdx": 1,
                        "title": "旧章节名",
                        "notes": [
                            {
                                "id": "np1",
                                "kind": "highlight",
                                "chapterUid": 10,
                                "chapterTitle": "旧章节名",
                                "text": "复利效应与长期主义在投资中的核心地位。",
                                "thought": "初始想法",
                                "thoughts": [{"content": "初始想法", "date": "2026-12-10"}],
                                "createTime": 1765300000,
                                "date": "2026-12-10",
                            }
                        ],
                    }
                ],
            },
        )

        scheme_res = db.create_quiz_scheme(name="联动测试方案")
        scheme_id = scheme_res["scheme"]["id"]
        sess = db.create_quiz_session(
            "sess_prop_1",
            scheme_id=scheme_id,
            scheme_name="联动测试方案",
            source_mode="topic",
            scope={"mode": "topic", "category": "经济理财"},
            total_questions=1,
        )
        self.assertEqual(sess["scheme_id"], scheme_id)

        inserted = db.insert_questions(
            [
                {
                    "sessionId": "sess_prop_1",
                    "sourceMode": "topic",
                    "bookId": "b_prop",
                    "bookTitle": "旧书名",
                    "bookAuthor": "旧作者",
                    "chapterTitle": "旧章节名",
                    "primaryNoteId": "np1",
                    "sourceNoteKey": "b_prop::np1",
                    "noteIds": ["b_prop:np1"],
                    "questionType": "single_choice",
                    "questionCategory": "choice",
                    "stem": "关于复利效应的说法正确的是？",
                    "options": ["A. 1", "B. 2", "C. 3", "D. 4"],
                    "standardAnswer": "A",
                }
            ]
        )
        qid = inserted[0]["id"]
        attempt_res = db.record_attempt(qid, "sess_prop_1", "A", 100.0, 100.0, True, False, "exact", {})
        self.assertEqual(attempt_res["reviewIntervalDays"], 1)
        self.assertTrue(bool(attempt_res["nextReviewAt"]))

        schemes_now = db.list_quiz_schemes()["schemes"]
        target_s = [s for s in schemes_now if s["id"] == scheme_id][0]
        self.assertEqual(target_s["usageCount"], 1)
        db.delete_quiz_scheme(scheme_id)
        with db._connect() as conn:
            s_row = conn.execute("SELECT scheme_id, scheme_name_snapshot, answered_count, avg_score FROM quiz_sessions WHERE id='sess_prop_1'").fetchone()
            self.assertIsNone(s_row["scheme_id"])
            self.assertEqual(s_row["scheme_name_snapshot"], "联动测试方案")
            self.assertEqual(int(s_row["answered_count"]), 1)
            self.assertEqual(float(s_row["avg_score"]), 100.0)

        t_stats = db.get_pool_stats({"mode": "topic", "category": "经济理财", "keyword": "复利"}, ["single_choice"])
        self.assertEqual(t_stats["existing"]["choice"], 1)
        drawn, rem = db.draw_pool_questions({"mode": "topic", "category": "经济理财"}, ["existing"], {"choice": 1}, ["single_choice"])
        self.assertEqual(len(drawn), 1)
        self.assertEqual(rem["choice"], 0)

        st = db.get_study_stats()
        self.assertEqual(st["coveredNoteCount"], 1)
        self.assertEqual(st["noteCoverageRate"], 100)

        fts_res = db.query_notes_by_topic(keyword="复利效应", category="经济理财")
        self.assertEqual(fts_res["totalNoteCount"], 1)
        if fts_res["ftsUsed"]:
            self.assertTrue(fts_res["ftsUsed"])
        short_res = db.query_notes_by_topic(keyword="复利")
        self.assertEqual(short_res["totalNoteCount"], 1)

        db.upsert_books_from_sync(
            [{"bookId": "b_prop", "title": "新书名", "author": "新作者", "totalNoteCount": 1, "sort": 200}],
            [],
            {},
        )
        db.replace_book_chapters_and_notes(
            "b_prop",
            {
                "book": {"bookId": "b_prop", "title": "新书名", "author": "新作者"},
                "chapters": [
                    {
                        "chapterKey": "uid:10",
                        "chapterUid": 10,
                        "chapterIdx": 1,
                        "title": "新版章节名",
                        "notes": [
                            {
                                "id": "np1",
                                "kind": "highlight",
                                "chapterUid": 10,
                                "chapterTitle": "新版章节名",
                                "text": "复利效应与长期主义在投资中的核心地位。",
                                "thought": "补充后的深度思考",
                                "thoughts": [{"content": "补充后的深度思考", "date": "2026-12-11"}],
                                "createTime": 1765300000,
                                "date": "2026-12-10",
                            }
                        ],
                    }
                ],
            },
        )
        q_updated = db.get_question(qid)
        self.assertEqual(q_updated["bookTitle"], "新书名")
        self.assertEqual(q_updated["bookAuthor"], "新作者")
        self.assertEqual(q_updated["chapterTitle"], "新版章节名")
        self.assertEqual(q_updated["source_thought"], "补充后的深度思考")
        self.assertFalse(q_updated["sourceNoteDeleted"])

        # Verify legacy v1 DB upgrades smoothly to v4
        with tempfile.TemporaryDirectory() as v1_dir:
            old_dir = os.environ.get("WEREVIEW_DATA_DIR")
            os.environ["WEREVIEW_DATA_DIR"] = v1_dir
            try:
                v1_path = db.get_db_path()
                c = sqlite3.connect(str(v1_path))
                c.executescript(
                    """
                    CREATE TABLE questions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        uid TEXT NOT NULL UNIQUE,
                        session_id TEXT NOT NULL DEFAULT '',
                        source_mode TEXT NOT NULL DEFAULT 'book',
                        book_id TEXT NOT NULL DEFAULT '',
                        book_title TEXT NOT NULL DEFAULT '',
                        book_author TEXT NOT NULL DEFAULT '',
                        chapter_title TEXT NOT NULL DEFAULT '',
                        primary_note_id TEXT NOT NULL DEFAULT '',
                        source_note_key TEXT NOT NULL DEFAULT '',
                        note_ids_json TEXT NOT NULL DEFAULT '[]',
                        note_date TEXT NOT NULL DEFAULT '',
                        source_quote TEXT NOT NULL DEFAULT '',
                        source_thought TEXT NOT NULL DEFAULT '',
                        question_type TEXT NOT NULL,
                        question_category TEXT NOT NULL,
                        difficulty TEXT NOT NULL DEFAULT 'medium',
                        stem TEXT NOT NULL,
                        options_json TEXT NOT NULL DEFAULT '[]',
                        standard_answer TEXT NOT NULL DEFAULT '',
                        acceptable_answers_json TEXT NOT NULL DEFAULT '[]',
                        scoring_rubric TEXT NOT NULL DEFAULT '',
                        max_score REAL NOT NULL DEFAULT 100.0,
                        explanation TEXT NOT NULL DEFAULT '',
                        ai_model TEXT NOT NULL DEFAULT '',
                        prompt_version TEXT NOT NULL DEFAULT '2.0',
                        is_mock INTEGER NOT NULL DEFAULT 0,
                        is_favorite INTEGER NOT NULL DEFAULT 0,
                        favorited_at TEXT NOT NULL DEFAULT '',
                        is_voided INTEGER NOT NULL DEFAULT 0,
                        void_reason TEXT NOT NULL DEFAULT '',
                        voided_at TEXT NOT NULL DEFAULT '',
                        attempt_count INTEGER NOT NULL DEFAULT 0,
                        correct_count INTEGER NOT NULL DEFAULT 0,
                        wrong_count INTEGER NOT NULL DEFAULT 0,
                        last_score REAL,
                        best_score REAL,
                        last_is_full_score INTEGER,
                        ever_wrong INTEGER NOT NULL DEFAULT 0,
                        last_user_answer TEXT NOT NULL DEFAULT '',
                        last_feedback_json TEXT NOT NULL DEFAULT '{}',
                        last_answered_at TEXT NOT NULL DEFAULT '',
                        appeal_count INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    CREATE TABLE attempts (id INTEGER PRIMARY KEY AUTOINCREMENT, question_id INTEGER NOT NULL, session_id TEXT NOT NULL DEFAULT '', user_answer TEXT NOT NULL DEFAULT '', score REAL NOT NULL, max_score REAL NOT NULL DEFAULT 100.0, is_full_score INTEGER NOT NULL DEFAULT 0, is_partial INTEGER NOT NULL DEFAULT 0, grading_mode TEXT NOT NULL DEFAULT 'exact', feedback_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL);
                    CREATE TABLE appeals (id INTEGER PRIMARY KEY AUTOINCREMENT, question_id INTEGER NOT NULL, kind TEXT NOT NULL DEFAULT 'appeal', user_answer TEXT NOT NULL DEFAULT '', user_message TEXT NOT NULL DEFAULT '', ai_response TEXT NOT NULL DEFAULT '', user_accepted INTEGER, created_at TEXT NOT NULL, resolved_at TEXT NOT NULL DEFAULT '');
                    CREATE TABLE app_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL DEFAULT '');
                    CREATE TABLE quiz_schemes (id TEXT PRIMARY KEY, name TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', total_count INTEGER NOT NULL DEFAULT 5, choice_count INTEGER NOT NULL DEFAULT 5, true_false_count INTEGER NOT NULL DEFAULT 0, fill_blank_count INTEGER NOT NULL DEFAULT 0, qa_count INTEGER NOT NULL DEFAULT 0, sources_json TEXT NOT NULL DEFAULT '["new"]', difficulty TEXT NOT NULL DEFAULT 'medium', is_default INTEGER NOT NULL DEFAULT 0, sort_order INTEGER NOT NULL DEFAULT 100, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
                    CREATE TABLE books (book_id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', author TEXT NOT NULL DEFAULT '', cover TEXT NOT NULL DEFAULT '', category_raw TEXT NOT NULL DEFAULT '', primary_category TEXT NOT NULL DEFAULT '未分类', reader_link TEXT NOT NULL DEFAULT '', deep_link TEXT NOT NULL DEFAULT '', finish_reading INTEGER NOT NULL DEFAULT 0, reading_progress REAL NOT NULL DEFAULT 0, marked_status INTEGER NOT NULL DEFAULT 0, read_update_time INTEGER NOT NULL DEFAULT 0, read_update_date TEXT NOT NULL DEFAULT '', read_time_seconds INTEGER NOT NULL DEFAULT 0, read_time_source TEXT NOT NULL DEFAULT 'none', highlight_count INTEGER NOT NULL DEFAULT 0, review_count INTEGER NOT NULL DEFAULT 0, bookmark_count INTEGER NOT NULL DEFAULT 0, total_note_count INTEGER NOT NULL DEFAULT 0, last_note_sort INTEGER NOT NULL DEFAULT 0, updated_date TEXT NOT NULL DEFAULT '', notes_synced_sort INTEGER NOT NULL DEFAULT -1, notes_synced_count INTEGER NOT NULL DEFAULT -1, notes_synced_at TEXT NOT NULL DEFAULT '', in_notebooks INTEGER NOT NULL DEFAULT 1, in_shelf INTEGER NOT NULL DEFAULT 1, updated_at TEXT NOT NULL);
                    CREATE TABLE chapters (book_id TEXT NOT NULL, chapter_key TEXT NOT NULL, chapter_uid INTEGER, chapter_idx INTEGER NOT NULL DEFAULT 0, title TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL, PRIMARY KEY (book_id, chapter_key));
                    CREATE TABLE notes (note_key TEXT PRIMARY KEY, book_id TEXT NOT NULL, note_id TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'highlight', chapter_key TEXT NOT NULL DEFAULT '', chapter_uid INTEGER, chapter_title TEXT NOT NULL DEFAULT '', quote_text TEXT NOT NULL DEFAULT '', thought_text TEXT NOT NULL DEFAULT '', thoughts_json TEXT NOT NULL DEFAULT '[]', range_str TEXT NOT NULL DEFAULT '', create_time INTEGER NOT NULL DEFAULT 0, note_date TEXT NOT NULL DEFAULT '', latest_activity_date TEXT NOT NULL DEFAULT '', star INTEGER, is_deleted INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL);
                    CREATE TABLE daily_reading_stats (stat_date TEXT PRIMARY KEY, year INTEGER NOT NULL, month INTEGER NOT NULL, read_seconds INTEGER NOT NULL DEFAULT 0, level INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL);
                    INSERT INTO books (book_id, title, updated_at) VALUES ('old_b', '老书', '2026-01-01T00:00:00Z');
                    INSERT INTO notes (note_key, book_id, note_id, chapter_key, chapter_title, quote_text, updated_at) VALUES ('old_b::old_n', 'old_b', 'old_n', 'uid:1', '第一章', '历史遗留笔记内容测试', '2026-01-01T00:00:00Z');
                    INSERT INTO questions (uid, book_id, primary_note_id, source_note_key, note_ids_json, question_type, question_category, stem, created_at, updated_at) VALUES ('u1', 'old_b', 'old_n', 'old_b::old_n', '["old_b:old_n"]', 'single_choice', 'choice', '老题干', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z');
                    PRAGMA user_version = 1;
                    """
                )
                c.commit()
                c.close()

                health = db.run_health_check()
                self.assertEqual(health["schemaVersion"], db.SCHEMA_VERSION)
                self.assertTrue(health["integrityOk"])
                self.assertTrue(health["foreignKeysOk"])
                self.assertEqual(health["counts"]["question_notes"], 1)
                self.assertEqual(health["counts"]["chapters"], 1)
                self.assertIn("ai_usage_logs", health["counts"])
                self.assertIn("background_jobs", health["counts"])
            finally:
                app_logging.close_logging()
                if old_dir is None:
                    os.environ.pop("WEREVIEW_DATA_DIR", None)
                else:
                    os.environ["WEREVIEW_DATA_DIR"] = old_dir
