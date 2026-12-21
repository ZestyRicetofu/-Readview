"""Secure credential storage via macOS Keychain, Windows DPAPI, or isolated memory fallback."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Lock
from typing import Any

from app_logging import get_logger
from domain.errors import ValidationError

logger = get_logger("services.keychain")

KEYCHAIN_SERVICE = "com.wereview.desktop"
VALID_SECRET_NAMES = ("weread_api_key", "ai_api_key")
SECURITY_BIN = "/usr/bin/security"


def _mask_hint(secret: str) -> str:
    s = str(secret or "").strip()
    if not s:
        return ""
    if len(s) <= 4:
        return "****"
    return f"****{s[-4:]}"


class MemorySecretBackend:
    """In-memory secret backend used in tests and non-macOS environments."""

    name = "memory"

    def __init__(self) -> None:
        self._lock = Lock()
        self._store: dict[str, str] = {}

    def get(self, account: str) -> str:
        with self._lock:
            return self._store.get(account, "")

    def set(self, account: str, value: str) -> None:
        with self._lock:
            self._store[account] = value

    def delete(self, account: str) -> bool:
        with self._lock:
            return self._store.pop(account, None) is not None


class MacOSKeychainBackend:
    """macOS Keychain backend powered by `/usr/bin/security`."""

    name = "macos_keychain"

    def get(self, account: str) -> str:
        try:
            res = subprocess.run(
                [
                    SECURITY_BIN,
                    "find-generic-password",
                    "-s",
                    KEYCHAIN_SERVICE,
                    "-a",
                    account,
                    "-w",
                ],
                capture_output=True,
                text=True,
                timeout=3,
            )
            if res.returncode == 0:
                return res.stdout.strip()
            return ""
        except Exception as exc:
            logger.debug("Keychain read skipped for %s: %s", account, exc)
            return ""

    def set(self, account: str, value: str) -> None:
        res = subprocess.run(
            [
                SECURITY_BIN,
                "add-generic-password",
                "-U",
                "-s",
                KEYCHAIN_SERVICE,
                "-a",
                account,
                "-w",
                value,
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if res.returncode != 0:
            raise RuntimeError(f"写入系统钥匙串失败：{res.stderr.strip() or res.returncode}")

    def delete(self, account: str) -> bool:
        res = subprocess.run(
            [
                SECURITY_BIN,
                "delete-generic-password",
                "-s",
                KEYCHAIN_SERVICE,
                "-a",
                account,
            ],
            capture_output=True,
            text=True,
            timeout=3,
        )
        return res.returncode == 0


def _resolve_dpapi_store_path() -> Path:
    custom_dir = (os.environ.get("WEREVIEW_DATA_DIR") or "").strip()
    if custom_dir:
        base = Path(custom_dir).expanduser().resolve()
    else:
        local_app = (os.environ.get("LOCALAPPDATA") or "").strip()
        base = Path(local_app) / "WeReview" if local_app else (Path.home() / "AppData" / "Local" / "WeReview")
    return base / "secrets.dpapi"


def _dpapi_protect(raw: bytes) -> bytes:
    """Encrypt bytes for the current Windows user via native CryptProtectData (no extra deps)."""
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    in_buf = ctypes.create_string_buffer(raw, len(raw))
    in_blob = DATA_BLOB(len(raw), ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_char)))
    out_blob = DATA_BLOB()
    # CRYPTPROTECT_UI_FORBIDDEN = 0x01
    if not crypt32.CryptProtectData(ctypes.byref(in_blob), "WeReview", None, None, None, 0x01, ctypes.byref(out_blob)):
        raise RuntimeError(f"Windows DPAPI 加密失败（错误码 {ctypes.GetLastError()}）")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(raw: bytes) -> bytes:
    """Decrypt bytes previously protected by `_dpapi_protect` for the current Windows user."""
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    in_buf = ctypes.create_string_buffer(raw, len(raw))
    in_blob = DATA_BLOB(len(raw), ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_char)))
    out_blob = DATA_BLOB()
    if not crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0x01, ctypes.byref(out_blob)):
        raise RuntimeError(f"Windows DPAPI 解密失败（错误码 {ctypes.GetLastError()}）")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


class WindowsDPAPISecretBackend:
    """Windows per-user encrypted secret store backed by native DPAPI (`crypt32`)."""

    name = "windows_dpapi"

    def __init__(self, store_path: Path | None = None) -> None:
        self._lock = Lock()
        self._store_path_override = store_path

    def _path(self) -> Path:
        return self._store_path_override or _resolve_dpapi_store_path()

    def _read_all(self) -> dict[str, str]:
        path = self._path()
        if not path.is_file():
            return {}
        try:
            plain = _dpapi_unprotect(path.read_bytes())
            data = json.loads(plain.decode("utf-8"))
            if isinstance(data, dict):
                return {str(k): str(v) for k, v in data.items() if isinstance(v, str)}
            return {}
        except Exception as exc:
            logger.debug("DPAPI secret store read failed at %s: %s", path, exc)
            return {}

    def _write_all(self, data: dict[str, str]) -> None:
        path = self._path()
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = _dpapi_protect(json.dumps(data, ensure_ascii=False).encode("utf-8"))
        fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".secrets-", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(payload)
            os.replace(tmp_name, path)
        except Exception:
            Path(tmp_name).unlink(missing_ok=True)
            raise

    def get(self, account: str) -> str:
        with self._lock:
            return self._read_all().get(account, "")

    def set(self, account: str, value: str) -> None:
        with self._lock:
            data = self._read_all()
            data[account] = value
            self._write_all(data)

    def delete(self, account: str) -> bool:
        with self._lock:
            data = self._read_all()
            existed = data.pop(account, None) is not None
            if existed:
                if data:
                    self._write_all(data)
                else:
                    self._path().unlink(missing_ok=True)
            return existed


_MEMORY_SINGLETON = MemorySecretBackend()
_MACOS_SINGLETON = MacOSKeychainBackend()
_WINDOWS_SINGLETON = WindowsDPAPISecretBackend()


def get_backend():
    """Select active secret backend honoring `WEREVIEW_KEYCHAIN_BACKEND`."""
    override = (os.environ.get("WEREVIEW_KEYCHAIN_BACKEND") or "").strip().lower()
    if override == "memory":
        return _MEMORY_SINGLETON
    if sys.platform == "darwin" and Path(SECURITY_BIN).is_file():
        return _MACOS_SINGLETON
    if sys.platform == "win32":
        return _WINDOWS_SINGLETON
    return _MEMORY_SINGLETON


def clear_memory_store() -> None:
    """Clear in-memory backend store (test helper)."""
    with _MEMORY_SINGLETON._lock:
        _MEMORY_SINGLETON._store.clear()


def _validate_account(account: str) -> str:
    acc = str(account or "").strip()
    if acc not in VALID_SECRET_NAMES:
        raise ValidationError(f"不支持的密钥名称：{acc}")
    return acc


def get_secret(account: str) -> str:
    """Read a stored secret value or return empty string if absent."""
    acc = _validate_account(account)
    return get_backend().get(acc)


def set_secret(account: str, value: str) -> None:
    """Store or delete a secret (`value == ''` deletes it)."""
    acc = _validate_account(account)
    cleaned = str(value or "").strip()
    backend = get_backend()
    if not cleaned:
        backend.delete(acc)
        return
    backend.set(acc, cleaned)


def delete_secret(account: str) -> bool:
    """Delete a secret by key name."""
    acc = _validate_account(account)
    return bool(get_backend().delete(acc))


def get_secrets_status() -> dict[str, Any]:
    """Return masked status of stored secrets without exposing plaintext."""
    backend = get_backend()
    wr_val = backend.get("weread_api_key")
    ai_val = backend.get("ai_api_key")
    return {
        "backend": backend.name,
        "isSystemKeychain": backend.name in ("macos_keychain", "windows_dpapi"),
        "wereadConfigured": bool(wr_val),
        "wereadHint": _mask_hint(wr_val),
        "aiConfigured": bool(ai_val),
        "aiHint": _mask_hint(ai_val),
    }


def save_secrets(
    *,
    weread_api_key: str | None = None,
    ai_api_key: str | None = None,
) -> dict[str, Any]:
    """Save provided non-None keys into the active backend and return masked status."""
    if weread_api_key is not None and str(weread_api_key).strip():
        set_secret("weread_api_key", str(weread_api_key).strip())
    if ai_api_key is not None and str(ai_api_key).strip():
        set_secret("ai_api_key", str(ai_api_key).strip())
    return get_secrets_status()


def clear_secrets(targets: list[str] | None = None) -> dict[str, Any]:
    """Clear specified keys (or all valid keys when `targets` is empty)."""
    to_clear = targets or list(VALID_SECRET_NAMES)
    for t in to_clear:
        if t in VALID_SECRET_NAMES:
            delete_secret(t)
    return get_secrets_status()
