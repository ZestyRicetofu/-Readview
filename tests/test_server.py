"""HTTP integration tests for `server.py` routes, unified errors, Keychain, jobs, export/restore."""

from __future__ import annotations

from datetime import datetime as dt_cls
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import requests

from tests.helpers import mock_response
import app_logging
from infrastructure import sqlite as db
from interface.http.app import create_server
from services import job_service, update_service
from version import APP_VERSION
from infrastructure import keychain as keychain_service


class TestServerIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls._old_data_dir = os.environ.get("READVIEW_DATA_DIR")
        cls._old_kc_backend = os.environ.get("READVIEW_KEYCHAIN_BACKEND")
        os.environ["READVIEW_DATA_DIR"] = cls._tmp.name
        os.environ["READVIEW_KEYCHAIN_BACKEND"] = "memory"
        os.environ["READVIEW_QUIET"] = "1"
        keychain_service.clear_memory_store()
        cls.httpd = create_server("127.0.0.1", 0)
        cls.port = cls.httpd.server_port
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        cls.auth_session = requests.Session()
        cls.auth_session.trust_env = False
        cls.auth_session.headers.update({"X-ReadView-Token": cls.httpd.auth_token})
        cls.anon_session = requests.Session()
        cls.anon_session.trust_env = False

    @classmethod
    def tearDownClass(cls) -> None:
        cls.anon_session.close()
        cls.auth_session.close()
        cls.httpd.shutdown()
        cls.httpd.server_close()
        job_service.wait_for_all_jobs(timeout=5.0)
        app_logging.close_logging()
        keychain_service.clear_memory_store()
        if cls._old_data_dir is None:
            os.environ.pop("READVIEW_DATA_DIR", None)
        else:
            os.environ["READVIEW_DATA_DIR"] = cls._old_data_dir
        if cls._old_kc_backend is None:
            os.environ.pop("READVIEW_KEYCHAIN_BACKEND", None)
        else:
            os.environ["READVIEW_KEYCHAIN_BACKEND"] = cls._old_kc_backend
        cls._tmp.cleanup()

    def test_static_and_traversal_protection(self) -> None:
        r_index = self.anon_session.get(f"{self.base_url}/", timeout=5)
        self.assertEqual(r_index.status_code, 200)
        self.assertIn("ReadView", r_index.text)
        self.assertIn(self.httpd.auth_token, r_index.text)
        self.assertNotIn("__READVIEW_AUTH_TOKEN__", r_index.text)
        self.assertEqual(r_index.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(r_index.headers.get("X-Frame-Options"), "DENY")

        for rel, marker in (
            ("/static/js/main.js", "setupHoverTooltips"),
            ("/static/js/state.js", "AI_PRESETS"),
            ("/static/js/views/stats.js", "stats-author-card"),
            ("/static/js/schemes.js", "loadSchemesFromServer"),
            ("/static/js/views/review_date.js", "is-in-range"),
        ):
            res = self.anon_session.get(f"{self.base_url}{rel}", timeout=5)
            self.assertEqual(res.status_code, 200, rel)
            self.assertIn(marker, res.text)

        r_css = self.anon_session.get(f"{self.base_url}/static/styles.css", timeout=5)
        self.assertEqual(r_css.status_code, 200)
        self.assertIn(".note-group-picker-chips.is-chapter-grid", r_css.text)
        self.assertIn("[data-theme=\"dark\"]", r_css.text)

        r_trav = self.anon_session.get(f"{self.base_url}/static/../bootstrap.py", timeout=5)
        self.assertIn(r_trav.status_code, (403, 404))

    def test_api_config_status_and_mock_quiz_flow(self) -> None:
        r_cfg = self.auth_session.get(f"{self.base_url}/api/config/status", timeout=5)
        self.assertEqual(r_cfg.status_code, 200)
        payload = r_cfg.json()
        self.assertTrue(payload["ok"])
        self.assertIn("dbPath", payload["data"])
        self.assertIn("appVersion", payload["data"])
        self.assertIn("secrets", payload["data"])

        r_gen = self.auth_session.post(
            f"{self.base_url}/api/ai/generate-questions",
            json={
                "mockMode": True,
                "count": 2,
                "questionStyle": "mixed",
                "difficulty": "medium",
                "book": {"title": "原则"},
                "notes": [{"chapterTitle": "生活原则", "text": "痛苦加反思等于进步。", "thought": "定期复盘"}],
            },
            timeout=5,
        )
        self.assertEqual(r_gen.status_code, 200)
        gen_json = r_gen.json()
        self.assertTrue(gen_json["ok"])
        self.assertEqual(len(gen_json["data"]["questions"]), 2)

        open_q = next(q for q in gen_json["data"]["questions"] if q["type"] == "open")
        r_grade = self.auth_session.post(
            f"{self.base_url}/api/ai/grade-answer",
            json={
                "mockMode": True,
                "book": {"title": "原则"},
                "question": open_q,
                "userAnswer": "遇到挫折后保持冷静复盘问题根因，从而迭代原则。",
            },
            timeout=5,
        )
        self.assertEqual(r_grade.status_code, 200)
        grade_json = r_grade.json()
        self.assertIn("score", grade_json["data"])

    def test_home_ui_and_notes_by_date_validation(self) -> None:
        r_index = self.anon_session.get(f"{self.base_url}/", timeout=5)
        self.assertEqual(r_index.status_code, 200)
        for label in (
            "书问",
            "Readview",
            "readview-favicon.svg",
            "onboardingModal",
            "openOnboardingBtn",
            "homeL1ReviewBtn",
            "homeL1StatsBtn",
            "homeL1MoreBtn",
            "按日期温习",
            "按书目温习",
            "推荐复习",
            "homeSuggestList",
            "refreshHomeSuggestBtn",
            "enterRecommendBtn",
            "enterAboutBtn",
            "settings-sidebar",
            "statsView",
            "suggestView",
            "suggestActiveTitle",
            "builder-total-input",
            "apiStatusPill",
            "wereadApiKeyRow",
            "toggleAiEndpointBtn",
            "aiEndpointFields",
            "updateWeReadSkillsBtn",
            "wereadSkillsStatus",
            "设置",
            "查看配置教程",
            "guideModal",
            "去获取",
            "检查连通性",
            "saveApiBtn",
            "checkConfirmModal",
            "input-clear-btn",
            "enableMultipleChoice",
            "enableIndefiniteChoice",
            "builder-slider",
            "source-checkbox",
            "bookChapterPickerBtn",
            "bookChapterPickerChips",
            "is-chapter-grid",
            "hoverTooltip",
            "按章节选取",
            "读书记录",
            "defaultSchemeSelect",
            "settingsSchemesList",
            "schemeNameModal",
            "schemeNoteInput",
            "schemeEditorModal",
            "settingsAddSchemeBtn",
            "syncReadingBtn",
            "settingsSyncIncBtn",
            "settingsSyncFullBtn",
            "settingsClearReadingCacheBtn",
            "dbHealthCheckBtn",
            "dbExportBackupBtn",
            "themeModeSelect",
            "saveAiBudgetBtn",
            "checkUpdateBtn",
            "shortcutsModal",
            "summaryView",
            "quizGeneratingOverlay",
            "viewSummaryBtn",
            "completionViewSummaryBtn",
            "topbarNavGroup",
            "navBackBtn",
            "backHomeBtn",
        ):
            self.assertIn(label, r_index.text)
        self.assertNotIn("homeBackLevel1Btn", r_index.text)
        self.assertNotIn("enterSuggestReviewBtn", r_index.text)
        self.assertNotIn("mode-snow-cap", r_index.text)
        self.assertNotIn("suggestCardsGrid", r_index.text)
        self.assertNotIn("topicView", r_index.text)
        self.assertNotIn("按主题温习", r_index.text)
        self.assertNotIn("openApiModalBtn", r_index.text)
        self.assertNotIn("demoModeBanner", r_index.text)
        self.assertNotIn("demoPreviewToggle", r_index.text)
        self.assertIn("fromVid=522405021", r_index.text)
        self.assertNotIn('href="https://weread.qq.com/misc-next/student-auth', r_index.text)
        onboarding_js = (Path(__file__).resolve().parent.parent / "static" / "js" / "views" / "onboarding.js").read_text(encoding="utf-8")
        self.assertIn(
            "https://weread.qq.com/misc-next/student-auth?fromVid=522405021&fromExtInfo=Ekd1GAEtN0xf4Da660CTn5AQ3UbBzXGE0CncDtt3Uj6k54Un3117I38Kn99n9IM1OO6dU7Iw",
            onboarding_js,
        )
        self.assertNotIn('href="${STUDENT_AUTH_REFERRAL_URL}"', onboarding_js)
        self.assertIn("onboarding-copy-support-btn", onboarding_js)

        r_stats_local = self.auth_session.post(
            f"{self.base_url}/api/stats/overview",
            json={"wereadApiKey": "", "useEnvWeReadKey": False, "useKeychain": False, "mode": "monthly"},
            timeout=5,
        )
        self.assertEqual(r_stats_local.status_code, 200)
        stats_payload = r_stats_local.json()["data"]
        self.assertFalse(stats_payload["wereadConnected"])
        self.assertIn("totalQuestions", stats_payload["study"])
        self.assertIn("dailyTrend", stats_payload["study"])
        self.assertIn("difficultyBreakdown", stats_payload["study"])
        self.assertIn("recentSessions", stats_payload["study"])
        self.assertIn("aiUsage", stats_payload)
        self.assertIn("appUsage", stats_payload)
        self.assertGreaterEqual(stats_payload["appUsage"]["companionDays"], 1)
        self.assertGreaterEqual(stats_payload["appUsage"]["activeDays"], 1)

        r_topic_bad = self.auth_session.post(
            f"{self.base_url}/api/weread/notes-by-topic",
            json={"wereadApiKey": "", "useEnvWeReadKey": False, "useKeychain": False, "keyword": "复利"},
            timeout=5,
        )
        self.assertEqual(r_topic_bad.status_code, 400)
        self.assertEqual(r_topic_bad.json()["code"], "AUTH_MISSING")

        r_short = self.auth_session.post(
            f"{self.base_url}/api/quiz/assemble",
            json={
                "scope": {"mode": "book", "bookId": "b_empty"},
                "sources": ["wrong"],
                "typeCounts": {"choice": 2, "true_false": 0, "fill_blank": 0, "qa": 0},
                "allowedChoiceTypes": ["single_choice"],
                "mockMode": True,
            },
            timeout=5,
        )
        self.assertEqual(r_short.status_code, 400)
        self.assertIn("shortfalls", r_short.json())
        self.assertEqual(r_short.json()["code"], "VALIDATION_ERROR")

        r_asm = self.auth_session.post(
            f"{self.base_url}/api/quiz/assemble",
            json={
                "scope": {"mode": "book", "bookId": "b_test_1"},
                "sources": ["new"],
                "typeCounts": {"choice": 1, "true_false": 1, "fill_blank": 1, "qa": 1},
                "allowedChoiceTypes": ["single_choice"],
                "book": {"bookId": "b_test_1", "title": "测试书"},
                "notes": [{"id": "n1", "bookId": "b_test_1", "bookTitle": "测试书", "chapterTitle": "第一章", "text": "复利效应是时间的朋友。", "date": "2026-12-10"}],
                "mockMode": True,
            },
            timeout=5,
        )
        self.assertEqual(r_asm.status_code, 200)
        asm_data = r_asm.json()["data"]
        self.assertEqual(len(asm_data["questions"]), 4)
        q_choice = asm_data["questions"][0]
        q_qa = asm_data["questions"][3]

        r_sub = self.auth_session.post(
            f"{self.base_url}/api/questions/submit-answer",
            json={"questionId": q_choice["id"], "sessionId": asm_data["sessionId"], "userAnswer": "B", "mockMode": True},
            timeout=5,
        )
        self.assertEqual(r_sub.status_code, 200)
        self.assertFalse(r_sub.json()["data"]["result"]["isFullScore"])

        r_clar = self.auth_session.post(
            f"{self.base_url}/api/questions/clarify",
            json={"questionId": q_choice["id"], "userAnswer": "B", "mockMode": True},
            timeout=5,
        )
        self.assertEqual(r_clar.status_code, 200)
        self.assertTrue(bool(r_clar.json()["data"]["explanation"]))

        r_fav = self.auth_session.post(
            f"{self.base_url}/api/questions/favorite",
            json={"questionId": q_qa["id"], "isFavorite": True},
            timeout=5,
        )
        self.assertEqual(r_fav.status_code, 200)
        self.assertTrue(r_fav.json()["data"]["question"]["isFavorite"])

        r_app = self.auth_session.post(
            f"{self.base_url}/api/questions/appeal",
            json={"questionId": q_qa["id"], "mockMode": True},
            timeout=5,
        )
        self.assertEqual(r_app.status_code, 200)
        appeal_id = r_app.json()["data"]["appealId"]

        r_res = self.auth_session.post(
            f"{self.base_url}/api/questions/appeal/resolve",
            json={"questionId": q_qa["id"], "appealId": appeal_id, "accepted": False},
            timeout=5,
        )
        self.assertEqual(r_res.status_code, 200)
        self.assertTrue(r_res.json()["data"]["question"]["isVoided"])

    def test_schemes_http_crud_endpoints(self) -> None:
        r_list = self.auth_session.get(f"{self.base_url}/api/schemes", timeout=5)
        self.assertEqual(r_list.status_code, 200)
        self.assertGreaterEqual(len(r_list.json()["data"]["schemes"]), 4)

        r_create = self.auth_session.post(
            f"{self.base_url}/api/schemes",
            json={
                "name": "考前冲刺",
                "note": "仅刷错题与收藏",
                "counts": {"choice": 6, "true_false": 2, "fill_blank": 0, "qa": 0},
                "sources": ["wrong", "favorite"],
                "difficulty": "deep",
                "isDefault": False,
            },
            timeout=5,
        )
        self.assertEqual(r_create.status_code, 200)
        created = r_create.json()["data"]["scheme"]

        r_update = self.auth_session.post(
            f"{self.base_url}/api/schemes/update",
            json={
                "id": created["id"],
                "name": "冲刺二版",
                "note": "新备注",
                "counts": {"choice": 4, "true_false": 0, "fill_blank": 1, "qa": 0},
                "sources": ["new"],
                "difficulty": "basic",
            },
            timeout=5,
        )
        self.assertEqual(r_update.status_code, 200)
        self.assertEqual(r_update.json()["data"]["scheme"]["name"], "冲刺二版")

        r_set_def = self.auth_session.post(
            f"{self.base_url}/api/schemes/set-default",
            json={"id": created["id"]},
            timeout=5,
        )
        self.assertEqual(r_set_def.status_code, 200)
        self.assertEqual(r_set_def.json()["data"]["defaultSchemeId"], created["id"])

        r_del = self.auth_session.post(
            f"{self.base_url}/api/schemes/delete",
            json={"id": created["id"]},
            timeout=5,
        )
        self.assertEqual(r_del.status_code, 200)
        self.assertNotEqual(r_del.json()["data"]["defaultSchemeId"], created["id"])

    def test_reading_sync_and_offline_local_db(self) -> None:
        now = dt_cls.now()
        ts_day1 = str(int(dt_cls(now.year, now.month, 1, 0, 0, 0).timestamp()))
        nb_payload = {
            "totalBookCount": 1,
            "totalNoteCount": 1,
            "books": [
                {
                    "bookId": "b_sync_1",
                    "title": "本地架构指南",
                    "author": "张三",
                    "highlightCount": 1,
                    "reviewCount": 0,
                    "bookmarkCount": 0,
                    "totalNoteCount": 1,
                    "sort": 1765000000,
                    "updatedDate": "2026-12-06",
                }
            ],
        }
        shelf_payload = {"books": [{"bookId": "b_sync_1", "category": "计算机-架构"}]}
        readdata_payload = {
            "readLongest": [{"book": {"bookId": "b_sync_1"}, "readTime": 1800}],
            "readTimes": {ts_day1: 1800},
        }
        book_notes_payload = {
            "book": {"bookId": "b_sync_1", "title": "本地架构指南", "author": "张三"},
            "chapters": [
                {
                    "chapterKey": "uid:1",
                    "chapterUid": 1,
                    "chapterIdx": 1,
                    "title": "第一章 存储底座",
                    "notes": [
                        {
                            "id": "n_sync_1",
                            "kind": "highlight",
                            "chapterUid": 1,
                            "chapterTitle": "第一章 存储底座",
                            "text": "SQLite 适合单机 Local-First 架构。",
                            "thought": "",
                            "thoughts": [],
                            "createTime": 1765000000,
                            "date": "2026-12-06",
                        }
                    ],
                }
            ],
        }

        def _fake_gw(_key: str, api_name: str, payload=None, timeout=20):
            if api_name == "/shelf/sync":
                return shelf_payload
            if api_name == "/readdata/detail":
                return readdata_payload
            return {}

        with (
            patch("infrastructure.weread.client.fetch_notebooks", return_value=nb_payload),
            patch("infrastructure.weread.client.call_gateway", side_effect=_fake_gw),
            patch("infrastructure.weread.client.fetch_book_notes", return_value=book_notes_payload),
        ):
            r_sync = self.auth_session.post(
                f"{self.base_url}/api/reading/sync",
                json={"wereadApiKey": "wrk-demo", "useEnvWeReadKey": False, "year": now.year, "month": now.month},
                timeout=5,
            )
            self.assertEqual(r_sync.status_code, 200)
            self.assertEqual(r_sync.json()["data"]["sync"]["booksSynced"], 1)

        r_nb = self.auth_session.post(
            f"{self.base_url}/api/weread/notebooks",
            json={"wereadApiKey": "", "useEnvWeReadKey": False, "useKeychain": False},
            timeout=5,
        )
        self.assertEqual(r_nb.status_code, 200)
        self.assertTrue(r_nb.json()["data"]["fromLocalDb"])

        r_tp = self.auth_session.post(
            f"{self.base_url}/api/weread/notes-by-topic",
            json={"wereadApiKey": "", "useEnvWeReadKey": False, "useKeychain": False, "category": "计算机", "keyword": "Local-First"},
            timeout=5,
        )
        self.assertEqual(r_tp.status_code, 200)
        self.assertEqual(r_tp.json()["data"]["totalNoteCount"], 1)

        r_sug = self.auth_session.post(
            f"{self.base_url}/api/review/recommendations",
            json={"wereadApiKey": "", "useEnvWeReadKey": False, "useKeychain": False},
            timeout=5,
        )
        self.assertEqual(r_sug.status_code, 200)
        sug_data = r_sug.json()["data"]
        self.assertTrue(sug_data["fromLocalDb"])
        self.assertGreaterEqual(sug_data["totalCount"], 1)
        first_rec = sug_data["recommendations"][0]
        r_pool = self.auth_session.post(
            f"{self.base_url}/api/questions/pool-stats",
            json={"scope": first_rec["scope"], "allowedChoiceTypes": ["single_choice"]},
            timeout=5,
        )
        self.assertEqual(r_pool.status_code, 200)

    def test_db_health_and_backup_endpoints(self) -> None:
        r_health = self.auth_session.get(f"{self.base_url}/api/db/health", timeout=5)
        self.assertEqual(r_health.status_code, 200)
        h = r_health.json()["data"]
        self.assertEqual(h["schemaVersion"], db.SCHEMA_VERSION)
        self.assertEqual(h["journalMode"].lower(), "wal")
        self.assertTrue(h["integrityOk"])
        self.assertTrue(h["foreignKeysOk"])

        r_bak = self.auth_session.get(f"{self.base_url}/api/db/backup", timeout=5)
        self.assertEqual(r_bak.status_code, 200)
        self.assertIn("attachment", r_bak.headers.get("Content-Disposition", ""))
        self.assertTrue(r_bak.content.startswith(b"SQLite format 3"))
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tf:
            tf.write(r_bak.content)
            bak_path = Path(tf.name)
        try:
            c = sqlite3.connect(str(bak_path))
            ver = c.execute("PRAGMA user_version").fetchone()[0]
            self.assertEqual(ver, db.SCHEMA_VERSION)
            cnt = c.execute("SELECT COUNT(*) FROM quiz_schemes").fetchone()[0]
            self.assertGreaterEqual(cnt, 4)
            c.close()
        finally:
            bak_path.unlink(missing_ok=True)

    def test_secrets_jobs_usage_export_restore_logs_and_version_endpoints(self) -> None:
        # 1. Secrets save/status/clear
        r_save = self.auth_session.post(
            f"{self.base_url}/api/secrets/save",
            json={"wereadApiKey": "wrk-http-1234", "aiApiKey": "sk-http-5678"},
            timeout=5,
        )
        self.assertEqual(r_save.status_code, 200)
        self.assertTrue(r_save.json()["data"]["wereadConfigured"])
        self.assertEqual(r_save.json()["data"]["wereadHint"], "****1234")

        r_sec = self.auth_session.get(f"{self.base_url}/api/secrets/status", timeout=5)
        self.assertEqual(r_sec.status_code, 200)
        self.assertTrue(r_sec.json()["data"]["aiConfigured"])

        # 2. Background job submit & poll
        with patch("services.quiz_service.assemble_quiz", return_value={"sessionId": "js1", "questions": []}):
            r_job = self.auth_session.post(
                f"{self.base_url}/api/jobs/assemble",
                json={"mockMode": True},
                timeout=5,
            )
            self.assertEqual(r_job.status_code, 200)
            jid = r_job.json()["data"]["jobId"]
            for _ in range(40):
                rj = self.auth_session.get(f"{self.base_url}/api/jobs/{jid}", timeout=5)
                self.assertEqual(rj.status_code, 200)
                if rj.json()["data"]["status"] == "completed":
                    break
                time.sleep(0.05)
            self.assertEqual(rj.json()["data"]["status"], "completed")

        # 3. AI usage & budget
        r_bgt = self.auth_session.post(
            f"{self.base_url}/api/ai/budget",
            json={"dailyTokenLimit": 50000, "dailyCostLimitUsd": 2.5, "dailyCallLimit": 100},
            timeout=5,
        )
        self.assertEqual(r_bgt.status_code, 200)
        self.assertEqual(r_bgt.json()["data"]["dailyTokenLimit"], 50000)

        r_usg = self.auth_session.get(f"{self.base_url}/api/ai/usage?days=7", timeout=5)
        self.assertEqual(r_usg.status_code, 200)
        self.assertEqual(r_usg.json()["data"]["budget"]["dailyTokenLimit"], 50000)

        # 4. Export & DB restore
        for fmt in ("anki", "csv", "markdown", "json"):
            rexp = self.auth_session.get(f"{self.base_url}/api/export/questions?format={fmt}", timeout=5)
            self.assertEqual(rexp.status_code, 200, fmt)

        r_bak = self.auth_session.get(f"{self.base_url}/api/db/backup", timeout=5)
        r_rest = self.auth_session.post(
            f"{self.base_url}/api/db/restore",
            data=r_bak.content,
            headers={
                "Content-Type": "application/octet-stream",
                "X-ReadView-Confirm": "restore",
            },
            timeout=5,
        )
        self.assertEqual(r_rest.status_code, 200)
        self.assertTrue(r_rest.json()["data"]["restored"])

        # 5. Logs & version/update
        r_log = self.auth_session.get(f"{self.base_url}/api/logs?lines=20", timeout=5)
        self.assertEqual(r_log.status_code, 200)
        self.assertIn("lines", r_log.json()["data"])

        r_log_exp = self.auth_session.get(f"{self.base_url}/api/logs/export", timeout=5)
        self.assertEqual(r_log_exp.status_code, 200)

        r_ver = self.auth_session.get(f"{self.base_url}/api/app/version", timeout=5)
        self.assertEqual(r_ver.status_code, 200)
        self.assertEqual(r_ver.json()["data"]["version"], APP_VERSION)

        with patch("infrastructure.http_client.requests.get") as mock_get:
            mock_get.return_value = mock_response(
                {"tag_name": "v9.9.9", "html_url": "https://github.com/readview/readview/releases/tag/v9.9.9"}
            )
            r_upd = self.auth_session.post(
                f"{self.base_url}/api/app/check-update",
                json={"feedUrl": "http://127.0.0.1:9999/evil.json"},
                timeout=5,
            )
            self.assertEqual(r_upd.status_code, 200)
            self.assertTrue(r_upd.json()["data"]["hasUpdate"])
            called_url = mock_get.call_args[0][0]
            self.assertEqual(called_url, update_service.DEFAULT_UPDATE_FEED_URL)

        with patch(
            "services.weread_skill_service.update_weread_skills",
            return_value={
                "previousVersion": "1.0.6",
                "currentVersion": "1.0.7",
                "updated": True,
                "fileCount": 9,
                "message": "微信读书 Skills 已从 v1.0.6 升级至 v1.0.7。",
            },
        ):
            r_sk = self.auth_session.post(f"{self.base_url}/api/weread/skills/update", json={}, timeout=5)
            self.assertEqual(r_sk.status_code, 200)
            self.assertEqual(r_sk.json()["data"]["currentVersion"], "1.0.7")

    def test_security_boundaries_token_host_origin_and_restore_guards(self) -> None:
        # Public /api/health works without token
        r_health_pub = self.anon_session.get(f"{self.base_url}/api/health", timeout=5)
        self.assertEqual(r_health_pub.status_code, 200)
        self.assertEqual(r_health_pub.json()["data"]["status"], "ready")

        # Sensitive endpoints reject missing or wrong token
        for ep in ("/api/db/backup", "/api/export/questions?format=json", "/api/logs/export", "/api/config/status"):
            r_no_tok = self.anon_session.get(f"{self.base_url}{ep}", timeout=5)
            self.assertEqual(r_no_tok.status_code, 401, ep)
            self.assertEqual(r_no_tok.json()["code"], "UNAUTHORIZED")

        r_bad_tok = self.anon_session.post(
            f"{self.base_url}/api/schemes",
            headers={"X-ReadView-Token": "wrong-token"},
            json={"name": "hack"},
            timeout=5,
        )
        self.assertEqual(r_bad_tok.status_code, 401)

        # DNS rebinding Host header rejected
        r_host = self.anon_session.get(
            f"{self.base_url}/api/health",
            headers={"Host": "evil.example:8765"},
            timeout=5,
        )
        self.assertEqual(r_host.status_code, 403)
        self.assertEqual(r_host.json()["code"], "FORBIDDEN")

        # Cross-origin Origin header rejected even with token
        r_origin = self.auth_session.post(
            f"{self.base_url}/api/schemes",
            headers={"Origin": "https://evil.example"},
            json={"name": "csrf"},
            timeout=5,
        )
        self.assertEqual(r_origin.status_code, 403)
        self.assertEqual(r_origin.json()["code"], "FORBIDDEN")

        # DB restore rejects text/plain simple requests and missing confirm header
        r_txt = self.auth_session.post(
            f"{self.base_url}/api/db/restore",
            data=b"SQLite format 3\x00" + b"0" * 120,
            headers={"Content-Type": "text/plain"},
            timeout=5,
        )
        self.assertEqual(r_txt.status_code, 415)

        r_no_confirm = self.auth_session.post(
            f"{self.base_url}/api/db/restore",
            data=b"SQLite format 3\x00" + b"0" * 120,
            headers={"Content-Type": "application/octet-stream"},
            timeout=5,
        )
        self.assertEqual(r_no_confirm.status_code, 400)

        # DB restore rejects while an active background job exists
        r_bak = self.auth_session.get(f"{self.base_url}/api/db/backup", timeout=5)
        with patch("services.job_service.has_active_jobs", return_value=True):
            r_busy = self.auth_session.post(
                f"{self.base_url}/api/db/restore",
                data=r_bak.content,
                headers={
                    "Content-Type": "application/octet-stream",
                    "X-ReadView-Confirm": "restore",
                },
                timeout=5,
            )
            self.assertEqual(r_busy.status_code, 409)
            self.assertEqual(r_busy.json()["code"], "CONFLICT")

    def test_personal_center_ui_and_recommend_endpoints(self) -> None:
        r_index = self.anon_session.get(f"{self.base_url}/", timeout=5)
        self.assertEqual(r_index.status_code, 200)
        for token in (
            "个人中心",
            "personal-center-hero",
            "recommendView",
            "recommendBooksGrid",
            "refreshRecommendBtn",
            "recommendLoadMoreBtn",
            "检索",
            "enterSearchBtn",
            "searchView",
            "storeSearchInput",
            "bookDetailModal",
        ):
            self.assertIn(token, r_index.text)

        # Missing auth -> 400 AUTH_MISSING
        r_sug_noauth = self.auth_session.post(
            f"{self.base_url}/api/review/recommendations",
            json={"wereadApiKey": "", "useEnvWeReadKey": False, "useKeychain": False},
            timeout=5,
        )
        self.assertEqual(r_sug_noauth.status_code, 400)
        self.assertEqual(r_sug_noauth.json()["code"], "AUTH_MISSING")

        r_rec_noauth = self.auth_session.post(
            f"{self.base_url}/api/weread/recommend",
            json={"wereadApiKey": "", "useEnvWeReadKey": False, "useKeychain": False},
            timeout=5,
        )
        self.assertEqual(r_rec_noauth.status_code, 400)
        self.assertEqual(r_rec_noauth.json()["code"], "AUTH_MISSING")

        # Missing bookId -> 400 VALIDATION_ERROR
        r_sim_nobook = self.auth_session.post(
            f"{self.base_url}/api/weread/similar",
            json={"wereadApiKey": "wrk-demo", "bookId": ""},
            timeout=5,
        )
        self.assertEqual(r_sim_nobook.status_code, 400)
        self.assertEqual(r_sim_nobook.json()["code"], "VALIDATION_ERROR")

        # Happy paths with mocked gateway
        fake_rec = {
            "mode": "recommend",
            "books": [
                {
                    "bookId": "rec1",
                    "title": "社会性动物",
                    "author": "阿伦森",
                    "cover": "",
                    "intro": "社会心理学经典",
                    "category": "心理",
                    "reason": "与你常读的心理学相关",
                    "readingCount": 1200,
                    "searchIdx": 1,
                    "newRating": 92.0,
                    "newRatingCount": 500,
                    "ratingTitle": "神作",
                    "readerLink": "weread://reader?bookId=rec1",
                    "deepLink": "",
                }
            ],
            "nextMaxIdx": 1,
            "hasMore": True,
        }
        fake_sim = {
            "mode": "similar",
            "sourceBookId": "rec1",
            "sessionId": "sid-1",
            "books": fake_rec["books"],
            "nextMaxIdx": 1,
            "hasMore": True,
        }
        with patch("infrastructure.weread.client.fetch_book_recommendations", return_value=fake_rec) as m_rec:
            r_rec = self.auth_session.post(
                f"{self.base_url}/api/weread/recommend",
                json={"wereadApiKey": "wrk-demo", "context": "推荐好书", "count": 12, "maxIdx": 0},
                timeout=5,
            )
            self.assertEqual(r_rec.status_code, 200)
            self.assertEqual(r_rec.json()["data"]["books"][0]["title"], "社会性动物")
            m_rec.assert_called_once()

        with patch("infrastructure.weread.client.fetch_similar_books", return_value=fake_sim) as m_sim:
            r_sim = self.auth_session.post(
                f"{self.base_url}/api/weread/similar",
                json={"wereadApiKey": "wrk-demo", "bookId": "rec1", "context": "相似书", "count": 12, "maxIdx": 0},
                timeout=5,
            )
            self.assertEqual(r_sim.status_code, 200)
            self.assertEqual(r_sim.json()["data"]["sessionId"], "sid-1")
            m_sim.assert_called_once()

        # Search & book-info validation + mocked happy paths
        r_srch_noauth = self.auth_session.post(
            f"{self.base_url}/api/weread/search",
            json={"wereadApiKey": "", "useEnvWeReadKey": False, "useKeychain": False, "keyword": "三体"},
            timeout=5,
        )
        self.assertEqual(r_srch_noauth.status_code, 400)
        self.assertEqual(r_srch_noauth.json()["code"], "AUTH_MISSING")

        r_srch_nokw = self.auth_session.post(
            f"{self.base_url}/api/weread/search",
            json={"wereadApiKey": "wrk-demo", "keyword": "   "},
            timeout=5,
        )
        self.assertEqual(r_srch_nokw.status_code, 400)
        self.assertEqual(r_srch_nokw.json()["code"], "VALIDATION_ERROR")

        r_info_nobid = self.auth_session.post(
            f"{self.base_url}/api/weread/book-info",
            json={"wereadApiKey": "wrk-demo", "bookId": ""},
            timeout=5,
        )
        self.assertEqual(r_info_nobid.status_code, 400)
        self.assertEqual(r_info_nobid.json()["code"], "VALIDATION_ERROR")

        fake_search = {
            "keyword": "三体",
            "scope": 10,
            "sid": "s1",
            "groups": [{"title": "电子书", "scope": 17, "scopeCount": 1, "currentCount": 1, "items": [{"itemType": "book", "bookId": "b1", "title": "三体"}]}],
            "returnedCount": 1,
            "nextMaxIdx": 1,
            "hasMore": False,
        }
        with patch("infrastructure.weread.client.search_store", return_value=fake_search) as m_srch:
            r_srch = self.auth_session.post(
                f"{self.base_url}/api/weread/search",
                json={"wereadApiKey": "wrk-demo", "keyword": "三体", "scope": 10, "context": "搜三体"},
                timeout=5,
            )
            self.assertEqual(r_srch.status_code, 200)
            self.assertEqual(r_srch.json()["data"]["groups"][0]["items"][0]["title"], "三体")
            m_srch.assert_called_once()

        fake_info = {"bookId": "b1", "title": "三体", "author": "刘慈欣", "publishTime": "2024-01-01"}
        with patch("infrastructure.weread.client.fetch_book_info", return_value=fake_info) as m_info:
            r_info = self.auth_session.post(
                f"{self.base_url}/api/weread/book-info",
                json={"wereadApiKey": "wrk-demo", "bookId": "b1"},
                timeout=5,
            )
            self.assertEqual(r_info.status_code, 200)
            self.assertEqual(r_info.json()["data"]["title"], "三体")
            m_info.assert_called_once()
