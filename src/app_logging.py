"""Structured rotating file logging for WeReview backend."""

from __future__ import annotations

from datetime import datetime
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys
from threading import Lock
from typing import Any

_BASE_DIR = Path(__file__).resolve().parent.parent
_LOG_LOCK = Lock()
_CONFIGURED_PATH: Path | None = None
_FILE_HANDLER: RotatingFileHandler | None = None

DEFAULT_LOG_MAX_BYTES = 2 * 1024 * 1024
DEFAULT_LOG_BACKUP_COUNT = 3


def get_log_dir() -> Path:
    """Resolve the active log directory, honoring `WEREVIEW_DATA_DIR` and frozen app dirs."""
    custom_dir = (os.environ.get("WEREVIEW_DATA_DIR") or "").strip()
    if custom_dir:
        base = Path(custom_dir).expanduser().resolve()
    elif getattr(sys, "frozen", False):
        if sys.platform == "win32":
            local_app = (os.environ.get("LOCALAPPDATA") or "").strip()
            base = Path(local_app) / "WeReview" if local_app else (Path.home() / "AppData" / "Local" / "WeReview")
        elif sys.platform == "darwin":
            base = Path.home() / "Library" / "Application Support" / "WeReview"
        else:
            base = Path.home() / ".local" / "share" / "WeReview"
    else:
        base = _BASE_DIR / "data"
    return base / "logs"


def get_log_file_path() -> Path:
    """Return the active rotating log file path (`wereview.log`)."""
    return get_log_dir() / "wereview.log"


def configure_logging(level: int | None = None) -> Path:
    """Initialize or rebind the WeReview rotating file logger to the active data dir."""
    global _CONFIGURED_PATH, _FILE_HANDLER

    if level is None:
        raw_level = (os.environ.get("WEREVIEW_LOG_LEVEL") or "INFO").strip().upper()
        level = getattr(logging, raw_level, logging.INFO)

    target_path = get_log_file_path()
    with _LOG_LOCK:
        root_logger = logging.getLogger("wereview")
        root_logger.setLevel(level)
        root_logger.propagate = False

        if _CONFIGURED_PATH != target_path or _FILE_HANDLER is None:
            target_path.parent.mkdir(parents=True, exist_ok=True)
            if _FILE_HANDLER is not None:
                root_logger.removeHandler(_FILE_HANDLER)
                try:
                    _FILE_HANDLER.close()
                except OSError:
                    pass
            handler = RotatingFileHandler(
                filename=str(target_path),
                maxBytes=DEFAULT_LOG_MAX_BYTES,
                backupCount=DEFAULT_LOG_BACKUP_COUNT,
                encoding="utf-8",
            )
            formatter = logging.Formatter(
                fmt="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                datefmt="%Y-%m-%dT%H:%M:%S",
            )
            handler.setFormatter(formatter)
            handler.setLevel(level)
            root_logger.addHandler(handler)
            _FILE_HANDLER = handler
            _CONFIGURED_PATH = target_path

    return target_path


def close_logging() -> None:
    """Detach and close the active rotating file handler (essential for clean temp cleanup on Windows)."""
    global _CONFIGURED_PATH, _FILE_HANDLER
    with _LOG_LOCK:
        root_logger = logging.getLogger("wereview")
        if _FILE_HANDLER is not None:
            root_logger.removeHandler(_FILE_HANDLER)
            try:
                _FILE_HANDLER.close()
            except OSError:
                pass
            _FILE_HANDLER = None
        _CONFIGURED_PATH = None


def get_logger(name: str = "wereview") -> logging.Logger:
    """Return a child logger under `wereview`, ensuring file logging is configured."""
    expected = get_log_file_path()
    if _CONFIGURED_PATH != expected or _FILE_HANDLER is None:
        configure_logging()
    full_name = name if name.startswith("wereview") else f"wereview.{name}"
    return logging.getLogger(full_name)


def read_recent_logs(lines: int = 200) -> dict[str, Any]:
    """Read the trailing `lines` entries from the active log file."""
    path = configure_logging()
    n = max(1, min(2000, int(lines or 200)))
    if not path.exists():
        return {"logPath": str(path), "totalLines": 0, "lines": [], "sizeBytes": 0}
    raw_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return {
        "logPath": str(path),
        "totalLines": len(raw_lines),
        "lines": raw_lines[-n:],
        "sizeBytes": path.stat().st_size,
        "updatedAt": datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds"),
    }


def export_log_bytes() -> bytes:
    """Return full active log file contents as UTF-8 bytes for download."""
    path = configure_logging()
    if not path.exists():
        return b""
    return path.read_bytes()
