"""Shared HTTP interface constants: project paths, content types, logger."""

from __future__ import annotations

from pathlib import Path
import sys

from app_logging import get_logger

if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    BASE_DIR = Path(sys._MEIPASS).resolve()  # type: ignore[attr-defined]
else:
    BASE_DIR = Path(__file__).resolve().parents[3]
STATIC_DIR = (BASE_DIR / "static").resolve()
logger = get_logger("server")

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}
