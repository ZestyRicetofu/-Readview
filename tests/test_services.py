"""Pure unit tests for `services/*` layer (keychain, background jobs, export/import, updates, quiz)."""

from __future__ import annotations

import io
import json
import time
from unittest.mock import patch
import zipfile

from tests.helpers import TempDataDirTestCase, mock_response
from infrastructure import sqlite as db
from domain.errors import ValidationError
from infrastructure import keychain as keychain_service
from services import export_service, job_service, quiz_service, sync_service, update_service, weread_skill_service
from domain.errors import WeReadError
from infrastructure.weread import client as weread_client


class TestServicesLayer(TempDataDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        db.init_db()

    def test_keychain_service_memory_backend_and_masking(self) -> None:
        st0 = keychain_service.get_secrets_status()
        self.assertEqual(st0["backend"], "memory")
        self.assertFalse(st0["wereadConfigured"])

        st1 = keychain_service.save_secrets(
            weread_api_key="wrk-secret-9876",
            ai_api_key="sk-secret-4321",
        )
        self.assertTrue(st1["wereadConfigured"])
        self.assertTrue(st1["aiConfigured"])
        self.assertEqual(st1["wereadHint"], "****9876")
        self.assertEqual(st1["aiHint"], "****4321")
        self.assertNotIn("wrk-secret-9876", json.dumps(st1))
        self.assertEqual(keychain_service.get_secret("weread_api_key"), "wrk-secret-9876")

        st2 = keychain_service.clear_secrets(["ai_api_key"])
        self.assertTrue(st2["wereadConfigured"])
        self.assertFalse(st2["aiConfigured"])

    def test_job_service_sync_completion_and_cancellation(self) -> None:
        nb_payload = {
            "totalBookCount": 1,
            "totalNoteCount": 1,
            "books": [{"bookId": "bj1", "title": "任务书", "author": "甲", "totalNoteCount": 1, "sort": 1000}],
        }
        bn_payload = {
            "book": {"bookId": "bj1", "title": "任务书", "author": "甲"},
            "chapters": [{"chapterKey": "uid:1", "title": "一", "notes": [{"id": "n1", "text": "内容", "date": "2026-12-15"}]}],
        }
        with (
            patch("infrastructure.weread.client.fetch_notebooks", return_value=nb_payload),
            patch("infrastructure.weread.client.call_gateway", return_value={}),
            patch("infrastructure.weread.client.fetch_book_notes", return_value=bn_payload),
        ):
            job = job_service.submit_sync_job(api_key="wrk-job")
            deadline = time.time() + 5.0
            cur = job
            while time.time() < deadline:
                cur = job_service.get_job(job["jobId"])
                if cur["status"] in ("completed", "failed", "cancelled"):
                    break
                time.sleep(0.05)
            self.assertEqual(cur["status"], "completed")
            self.assertEqual(cur["progress"], 100.0)
            self.assertEqual(cur["result"]["sync"]["booksSynced"], 1)

        # Cancellation path
        def _slow_nb(_key: str):
            time.sleep(0.3)
            return nb_payload

        with patch("infrastructure.weread.client.fetch_notebooks", side_effect=_slow_nb):
            job2 = job_service.submit_sync_job(api_key="wrk-cancel")
            job_service.cancel_job(job2["jobId"])
            deadline = time.time() + 5.0
            cur2 = job2
            while time.time() < deadline:
                cur2 = job_service.get_job(job2["jobId"])
                if cur2["status"] in ("cancelled", "completed", "failed"):
                    break
                time.sleep(0.05)
            self.assertEqual(cur2["status"], "cancelled")
            job_service.wait_for_all_jobs(timeout=5.0)

    def test_export_all_formats_and_idempotent_json_import(self) -> None:
        db.insert_questions(
            [
                {
                    "uid": "exp-u1",
                    "bookId": "b_exp",
                    "bookTitle": "深度工作",
                    "bookAuthor": "卡尔",
                    "chapterTitle": "第一部分",
                    "questionType": "single_choice",
                    "questionCategory": "choice",
                    "stem": "什么是深度工作？",
                    "options": ["A. 专注无干扰状态", "B. 浅层忙碌", "C. 多线程刷消息", "D. 拖延"],
                    "standardAnswer": "A",
                    "explanation": "专注高价值认知活动。",
                    "source_quote": "在无干扰的状态下进行专注的职业活动。",
                }
            ]
        )

        anki_bytes, anki_ct, anki_fn = export_service.export_questions("anki")
        self.assertTrue(anki_fn.endswith(".tsv"))
        self.assertIn("text/tab-separated-values", anki_ct)
        anki_txt = anki_bytes.decode("utf-8")
        self.assertIn("#separator:tab", anki_txt)
        self.assertIn("深度工作", anki_txt)

        csv_bytes, _, csv_fn = export_service.export_questions("csv")
        self.assertTrue(csv_fn.endswith(".csv"))
        self.assertTrue(csv_bytes.startswith(b"\xef\xbb\xbf"))

        md_bytes, _, md_fn = export_service.export_questions("markdown")
        self.assertTrue(md_fn.endswith(".md"))
        self.assertIn("<details>", md_bytes.decode("utf-8"))

        json_bytes, _, json_fn = export_service.export_questions("json")
        self.assertTrue(json_fn.endswith(".json"))
        exported = json.loads(json_bytes.decode("utf-8"))
        self.assertEqual(len(exported["questions"]), 1)

        # Idempotent re-import of same payload skips duplicate
        imp1 = export_service.import_questions_json(exported)
        self.assertEqual(imp1["imported"], 0)
        self.assertEqual(imp1["skipped"], 1)

        # Import modified new question succeeds
        exported["questions"].append(
            {
                "uid": "exp-u2",
                "bookId": "b_exp",
                "bookTitle": "深度工作",
                "questionType": "true_false",
                "questionCategory": "true_false",
                "stem": "注意力残留会降低专注力。",
                "options": ["A. 正确", "B. 错误"],
                "standardAnswer": "A",
            }
        )
        imp2 = export_service.import_questions_json(exported)
        self.assertEqual(imp2["imported"], 1)
        self.assertEqual(imp2["skipped"], 1)

    def test_update_service_semver_and_feed(self) -> None:
        self.assertEqual(update_service.compare_versions("0.2.0", "0.2.1"), -1)
        self.assertEqual(update_service.compare_versions("0.2.0", "v0.2.0"), 0)
        self.assertEqual(update_service.compare_versions("0.3.0", "0.2.9"), 1)
        self.assertEqual(update_service.compare_versions("1.2.3-beta.4", "1.2.3"), -1)
        self.assertEqual(update_service.compare_versions("1.2.3-alpha.1", "1.2.3-beta.1"), -1)

        with self.assertRaises(ValidationError):
            update_service.check_for_updates("http://127.0.0.1:8080/feed.json")
        with self.assertRaises(ValidationError):
            update_service.check_for_updates("https://evil.example/feed.json")

        with patch("infrastructure.http_client.requests.get") as mock_get:
            mock_get.return_value = mock_response(
                {
                    "tag_name": "v0.3.0",
                    "body": "新增跨端同步支持",
                    "html_url": "https://github.com/wereview/wereview/releases/tag/v0.3.0",
                    "assets": [{"name": "WeReview-0.3.0.dmg", "browser_download_url": "https://github.com/wereview/wereview/releases/download/v0.3.0/WeReview.dmg"}],
                }
            )
            res = update_service.check_for_updates(
                "https://api.github.com/repos/wereview/wereview/releases/latest",
                current_version="0.2.0",
            )
            self.assertTrue(res["hasUpdate"])
            self.assertEqual(res["latestVersion"], "0.3.0")
            self.assertEqual(
                res["downloadUrl"],
                "https://github.com/wereview/wereview/releases/download/v0.3.0/WeReview.dmg",
            )

    def test_csv_formula_sanitization_and_sync_partial_warnings(self) -> None:
        db.insert_questions(
            [
                {
                    "uid": "csv-inj-1",
                    "bookId": "b_csv",
                    "bookTitle": "=CMD('calc')",
                    "questionType": "single_choice",
                    "questionCategory": "choice",
                    "stem": "+1+1",
                    "source_quote": "-2+3",
                    "explanation": "@SUM(A1:A2)",
                }
            ]
        )
        raw_bytes, _ctype, _fn = export_service.export_questions("csv", book_id="b_csv")
        text = raw_bytes.decode("utf-8-sig")
        self.assertIn("'=CMD('calc')", text)
        self.assertIn("'+1+1", text)
        self.assertIn("'-2+3", text)
        self.assertIn("'@SUM(A1:A2)", text)

        def _failing_gw(_key: str, api_name: str, _payload=None, timeout=20):
            raise WeReadError(f"{api_name} 暂时超时")

        with (
            patch("infrastructure.weread.client.fetch_notebooks", return_value={"books": []}),
            patch("infrastructure.weread.client.call_gateway", side_effect=_failing_gw),
        ):
            sync_res = sync_service.sync_reading_data("wrk-warn")
            self.assertEqual(len(sync_res["sync"]["warnings"]), 2)
            runs = db.list_sync_runs(1)
            self.assertEqual(runs[0]["status"], "partial")
            self.assertIn("书架分类同步失败", runs[0]["errorMessage"])

    def test_quiz_service_assemble_and_quality_scores(self) -> None:
        res = quiz_service.assemble_quiz(
            body={
                "scope": {"mode": "book", "bookId": "bq1"},
                "sources": ["new"],
                "typeCounts": {"choice": 1, "true_false": 1, "fill_blank": 0, "qa": 0},
                "allowedChoiceTypes": ["single_choice"],
                "book": {"bookId": "bq1", "title": "原则"},
                "notes": [{"id": "n1", "bookId": "bq1", "text": "痛苦加反思等于进步。", "date": "2026-12-15"}],
            },
            ai_config={},
            mock_mode=True,
        )
        self.assertEqual(len(res["questions"]), 2)
        self.assertIn("qualityScore", res["questions"][0])

    def test_weread_skill_service_update_and_zip_slip_guard(self) -> None:
        orig_ver = weread_client.get_skill_version()
        try:
            weread_client.set_skill_version("1.0.6")
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as zf:
                zf.writestr(
                    "weread-skills/SKILL.md",
                    "---\nname: weread-skills\nversion: 1.0.7\n---\n# WeRead\n",
                )
                zf.writestr("weread-skills/notes.md", "# Notes\n")
            zip_bytes = buf.getvalue()

            class _FakeResp:
                status_code = 200
                ok = True
                content = zip_bytes

            with (
                patch("infrastructure.http_client.requests.get", return_value=_FakeResp()),
                patch("pathlib.Path.home", return_value=db.get_db_path().parent),
            ):
                res = weread_skill_service.update_weread_skills()
                self.assertTrue(res["updated"])
                self.assertEqual(res["currentVersion"], "1.0.7")
                self.assertEqual(weread_client.get_skill_version(), "1.0.7")
                self.assertEqual(db.get_meta("weread_skill_version"), "1.0.7")
                self.assertTrue((db.get_db_path().parent / "weread-skills" / "SKILL.md").is_file())

            # Zip Slip path traversal must be rejected
            bad_buf = io.BytesIO()
            with zipfile.ZipFile(bad_buf, "w") as zf:
                zf.writestr("../evil.md", "malicious")

            class _BadResp:
                status_code = 200
                ok = True
                content = bad_buf.getvalue()

            with patch("infrastructure.http_client.requests.get", return_value=_BadResp()):
                with self.assertRaises(ValidationError):
                    weread_skill_service.update_weread_skills()
        finally:
            weread_client.set_skill_version(orig_ver)

    def test_windows_dpapi_backend_and_ico_generation_and_close_logging(self) -> None:
        from pathlib import Path
        import app_logging
        from desktop import make_icon

        store_file = Path(self._tmp.name) / "secrets.dpapi"
        backend = keychain_service.WindowsDPAPISecretBackend(store_path=store_file)

        # Simulate DPAPI encrypt/decrypt with a reversible prefix tag on non-Windows hosts
        with (
            patch("infrastructure.keychain._dpapi_protect", side_effect=lambda b: b"DPAPI:" + b[::-1]),
            patch("infrastructure.keychain._dpapi_unprotect", side_effect=lambda b: b[6:][::-1]),
        ):
            self.assertEqual(backend.get("weread_api_key"), "")
            backend.set("weread_api_key", "wrk-win-123")
            backend.set("ai_api_key", "sk-win-456")
            self.assertTrue(store_file.is_file())
            self.assertNotIn(b"wrk-win-123", store_file.read_bytes())
            self.assertEqual(backend.get("weread_api_key"), "wrk-win-123")
            self.assertEqual(backend.get("ai_api_key"), "sk-win-456")
            self.assertTrue(backend.delete("weread_api_key"))
            self.assertEqual(backend.get("weread_api_key"), "")
            self.assertEqual(backend.get("ai_api_key"), "sk-win-456")
            self.assertTrue(backend.delete("ai_api_key"))
            self.assertFalse(store_file.exists())

        ico_path = Path(self._tmp.name) / "AppIcon.ico"
        make_icon.build_ico(ico_path)
        self.assertTrue(ico_path.is_file())
        self.assertGreater(ico_path.stat().st_size, 1000)

        app_logging.configure_logging()
        self.assertIsNotNone(app_logging._FILE_HANDLER)
        app_logging.close_logging()
        self.assertIsNone(app_logging._FILE_HANDLER)
