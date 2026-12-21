"""Application version metadata and update feed checker with SSRF & SemVer safeguards."""

from __future__ import annotations

from datetime import datetime, timezone
import ipaddress
import os
import re
import sys
from typing import Any
from urllib.parse import urlparse

from application.context import ports
from application.ports import HttpError
from domain.errors import AppError, ValidationError
from version import APP_NAME, APP_VERSION, DEFAULT_UPDATE_FEED_URL

DEFAULT_ALLOWED_UPDATE_HOSTS = frozenset(
    {"api.github.com", "github.com", "raw.githubusercontent.com"}
)


def _allowed_update_hosts() -> frozenset[str]:
    extra = (os.environ.get("WEREVIEW_ALLOWED_UPDATE_HOSTS") or "").strip()
    if not extra:
        return DEFAULT_ALLOWED_UPDATE_HOSTS
    hosts = {h.strip().lower() for h in extra.split(",") if h.strip()}
    return DEFAULT_ALLOWED_UPDATE_HOSTS | hosts


def _is_private_or_local_host(hostname: str) -> bool:
    h = hostname.strip().lower().rstrip(".")
    if not h or h in ("localhost", "localhost.localdomain") or h.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(h)
        return (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        )
    except ValueError:
        return False


def _validate_https_url(url: str, *, require_whitelist: bool) -> str:
    cleaned = str(url or "").strip()
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    hostname = (parsed.hostname or "").strip().lower()
    if parsed.scheme.lower() != "https" or not hostname:
        raise ValidationError("更新地址必须使用受信任的 HTTPS URL。")
    if _is_private_or_local_host(hostname):
        raise ValidationError("禁止向本地或内网地址发起更新请求。")
    if require_whitelist and hostname not in _allowed_update_hosts():
        raise ValidationError(f"不受信任的更新源域名：{hostname}")
    return cleaned


def _split_semver(ver_str: str) -> tuple[tuple[int, ...], tuple[str | int, ...]]:
    cleaned = str(ver_str or "").strip().lstrip("vV")
    no_build = cleaned.split("+", 1)[0]
    if "-" in no_build:
        core_part, pre_part = no_build.split("-", 1)
    else:
        core_part, pre_part = no_build, ""

    nums = [int(part) for part in re.findall(r"\d+", core_part)]
    core = tuple(nums) if nums else (0,)
    if not pre_part.strip():
        return core, ()

    pre_tokens: list[str | int] = []
    for seg in pre_part.strip().split("."):
        s = seg.strip()
        if not s:
            continue
        pre_tokens.append(int(s) if s.isdigit() else s.lower())
    return core, tuple(pre_tokens)


def parse_semver(ver_str: str) -> tuple[int, ...]:
    """Parse the core numeric SemVer parts (`v0.2.1-beta.1` -> `(0, 2, 1)`)."""
    core, _ = _split_semver(ver_str)
    return core


def compare_versions(current: str, latest: str) -> int:
    """Return -1 if `current < latest`, 0 if equal, 1 if `current > latest` (SemVer 2.0 prerelease aware)."""
    c_core_raw, c_pre = _split_semver(current)
    l_core_raw, l_pre = _split_semver(latest)
    c_parts = list(c_core_raw)
    l_parts = list(l_core_raw)
    width = max(len(c_parts), len(l_parts))
    c_parts.extend([0] * (width - len(c_parts)))
    l_parts.extend([0] * (width - len(l_parts)))

    if c_parts < l_parts:
        return -1
    if c_parts > l_parts:
        return 1

    # Core versions are equal: a prerelease version is lower than the final release.
    if not c_pre and not l_pre:
        return 0
    if not c_pre and l_pre:
        return 1
    if c_pre and not l_pre:
        return -1

    for c_tok, l_tok in zip(c_pre, l_pre):
        if c_tok == l_tok:
            continue
        if isinstance(c_tok, int) and isinstance(l_tok, int):
            return -1 if c_tok < l_tok else 1
        if isinstance(c_tok, int):
            return -1
        if isinstance(l_tok, int):
            return 1
        return -1 if c_tok < l_tok else 1

    if len(c_pre) == len(l_pre):
        return 0
    return -1 if len(c_pre) < len(l_pre) else 1


def get_version_info() -> dict[str, Any]:
    """Return static runtime version and platform diagnostics."""
    return {
        "appName": APP_NAME,
        "version": APP_VERSION,
        "schemaVersion": ports().system.schema_version,
        "platform": sys.platform,
        "updateFeedUrl": DEFAULT_UPDATE_FEED_URL,
    }


def check_for_updates(
    feed_url: str | None = None,
    *,
    current_version: str | None = None,
    timeout: int = 6,
) -> dict[str, Any]:
    """Check whitelisted HTTPS release feed for a newer WeReview version."""
    raw_url = str(feed_url or DEFAULT_UPDATE_FEED_URL).strip()
    cur_ver = str(current_version or APP_VERSION).strip()
    if not raw_url:
        raise AppError("未配置更新检查源地址。", code="UPDATE_FEED_MISSING", http_status=400)

    target_url = _validate_https_url(raw_url, require_whitelist=True)

    try:
        resp = ports().http.get(
            target_url,
            headers={
                "Accept": "application/vnd.github+json, application/json",
                "User-Agent": f"{APP_NAME}/{cur_ver}",
            },
            timeout=timeout,
            allow_redirects=False,
        )
    except HttpError as exc:
        raise AppError(
            f"检查更新失败（无法连接更新服务器）：{exc}",
            code="UPDATE_CHECK_FAILED",
            http_status=502,
        ) from exc

    if 300 <= resp.status_code < 400:
        raise AppError(
            f"更新源触发了未受信任的重定向 (HTTP {resp.status_code})",
            code="UPDATE_CHECK_FAILED",
            http_status=502,
        )

    if not resp.ok:
        raise AppError(
            f"更新服务器返回 HTTP {resp.status_code}",
            code="UPDATE_CHECK_FAILED",
            http_status=502,
        )

    try:
        data = resp.json()
    except ValueError as exc:
        raise AppError(
            "更新源返回的不是合法 JSON 格式。",
            code="UPDATE_CHECK_FAILED",
            http_status=502,
        ) from exc

    if not isinstance(data, dict):
        raise AppError(
            "更新源返回格式无效。",
            code="UPDATE_CHECK_FAILED",
            http_status=502,
        )

    raw_latest = str(
        data.get("latestVersion") or data.get("version") or data.get("tag_name") or cur_ver
    ).strip()
    clean_latest = raw_latest.lstrip("vV")
    has_update = compare_versions(cur_ver, clean_latest) < 0

    raw_download = str(
        data.get("downloadUrl") or data.get("url") or data.get("html_url") or ""
    ).strip()
    assets = data.get("assets")
    if isinstance(assets, list):
        for a in assets:
            if isinstance(a, dict) and str(a.get("name") or "").lower().endswith(".dmg"):
                raw_download = str(a.get("browser_download_url") or raw_download)
                break

    download_url = ""
    if raw_download:
        try:
            download_url = _validate_https_url(raw_download, require_whitelist=True)
        except ValidationError:
            download_url = ""

    notes = str(data.get("releaseNotes") or data.get("notes") or data.get("body") or "").strip()
    published_at = str(data.get("publishedAt") or data.get("published_at") or "").strip()

    return {
        "currentVersion": cur_ver,
        "latestVersion": clean_latest,
        "hasUpdate": has_update,
        "releaseNotes": notes[:1500],
        "downloadUrl": download_url,
        "publishedAt": published_at,
        "checkedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
