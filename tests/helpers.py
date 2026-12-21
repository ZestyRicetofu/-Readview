"""Shared test isolation helpers for WeReview unit and integration suites."""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import MagicMock

import app_logging
from infrastructure import keychain as keychain_service
from services import job_service


def mock_response(json_data: dict, status_code: int = 200) -> MagicMock:
    """Create a minimal mock `requests.Response` object."""
    resp = MagicMock()
    resp.status_code = status_code
    resp.ok = 200 <= status_code < 300
    resp.json.return_value = json_data
    return resp


class TempDataDirTestCase(unittest.TestCase):
    """TestCase base isolating `WEREVIEW_DATA_DIR` and using memory Keychain backend."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._old_data_dir = os.environ.get("WEREVIEW_DATA_DIR")
        self._old_kc_backend = os.environ.get("WEREVIEW_KEYCHAIN_BACKEND")
        os.environ["WEREVIEW_DATA_DIR"] = self._tmp.name
        os.environ["WEREVIEW_KEYCHAIN_BACKEND"] = "memory"
        keychain_service.clear_memory_store()

    def tearDown(self) -> None:
        job_service.wait_for_all_jobs(timeout=5.0)
        keychain_service.clear_memory_store()
        app_logging.close_logging()
        if self._old_data_dir is None:
            os.environ.pop("WEREVIEW_DATA_DIR", None)
        else:
            os.environ["WEREVIEW_DATA_DIR"] = self._old_data_dir
        if self._old_kc_backend is None:
            os.environ.pop("WEREVIEW_KEYCHAIN_BACKEND", None)
        else:
            os.environ["WEREVIEW_KEYCHAIN_BACKEND"] = self._old_kc_backend
        self._tmp.cleanup()
