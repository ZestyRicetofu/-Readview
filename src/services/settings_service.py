"""Credentials, connection tests and runtime configuration status use cases."""

from __future__ import annotations

import os
from typing import Any

from application.ai import test_connection as _test_ai_connection
from application.context import ports
from domain.errors import AuthMissingError
from services import weread_skill_service
from version import APP_VERSION


def env_weread_key() -> str:
    return (os.environ.get("WEREAD_API_KEY") or "").strip()


def env_ai_key() -> str:
    return (os.environ.get("OPENAI_API_KEY") or os.environ.get("AI_API_KEY") or "").strip()


def resolve_weread_key(body: dict[str, Any]) -> str:
    explicit = str(body.get("wereadApiKey") or "").strip()
    if explicit:
        return explicit
    if body.get("useKeychain", True):
        kc = ports().secrets.get_secret("weread_api_key")
        if kc:
            return kc
    if body.get("useEnvWeReadKey"):
        return env_weread_key()
    return ""


def resolve_ai_config(body: dict[str, Any]) -> dict[str, Any]:
    raw_cfg = body.get("aiConfig")
    cfg = dict(raw_cfg) if isinstance(raw_cfg, dict) else {}
    explicit_key = str(cfg.get("apiKey") or "").strip()
    if not explicit_key and cfg.get("useKeychain", True):
        kc = ports().secrets.get_secret("ai_api_key")
        if kc:
            cfg["apiKey"] = kc
            explicit_key = kc
    if not explicit_key and cfg.get("useEnvAiKey", True):
        env_key = env_ai_key()
        if env_key:
            cfg["apiKey"] = env_key
    return cfg


def get_config_status() -> dict[str, Any]:
    db_path = ports().system.init_db()
    return {
        "appVersion": APP_VERSION,
        "hasEnvWeReadKey": bool(env_weread_key()),
        "hasEnvAiKey": bool(env_ai_key()),
        "dbPath": str(db_path),
        "secrets": ports().secrets.get_secrets_status(),
        "wereadSkill": weread_skill_service.get_skill_status(),
    }


def get_secrets_status() -> dict[str, Any]:
    return ports().secrets.get_secrets_status()


def save_secrets(body: dict[str, Any]) -> dict[str, Any]:
    return ports().secrets.save_secrets(
        weread_api_key=body.get("wereadApiKey") if "wereadApiKey" in body else None,
        ai_api_key=body.get("aiApiKey") if "aiApiKey" in body else None,
    )


def clear_secrets(body: dict[str, Any]) -> dict[str, Any]:
    raw_targets = body.get("targets")
    targets = [str(t) for t in raw_targets] if isinstance(raw_targets, list) else None
    return ports().secrets.clear_secrets(targets)


def test_weread_connection(body: dict[str, Any]) -> dict[str, Any]:
    api_key = resolve_weread_key(body)
    if not api_key:
        raise AuthMissingError("请先输入微信读书 WEREAD_API_KEY，或开启“使用本机环境变量”。")
    return ports().weread.test_connection(api_key)


def test_ai_connection(body: dict[str, Any]) -> dict[str, Any]:
    mock_mode = bool(body.get("mockMode"))
    ai_config = resolve_ai_config(body)
    if not mock_mode and not str(ai_config.get("apiKey") or "").strip():
        raise AuthMissingError("请填写 AI API Key，或开启“免 Key 演示模式”。")
    return _test_ai_connection(ai_config=ai_config, mock_mode=mock_mode)
