"""Official WeRead Skills bundle updater with ZIP safety checks and dynamic version sync."""

from __future__ import annotations

from datetime import datetime, timezone
import io
from pathlib import Path, PurePosixPath
import re
from typing import Any
import zipfile

from app_logging import get_logger
from application.context import ports
from application.ports import HttpError
from domain.errors import AppError, ValidationError
from services import update_service

logger = get_logger("services.weread_skill")

WEREAD_SKILLS_ZIP_URL = "https://cdn.weread.qq.com/skills/weread-skills.zip"
MAX_SKILLS_ZIP_BYTES = 5 * 1024 * 1024
_VERSION_RE = re.compile(r"(?m)^\s*version\s*:\s*['\"]?([0-9]+(?:\.[0-9]+)*(?:-[0-9A-Za-z.-]+)?)['\"]?\s*$")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def extract_skill_version_from_md(md_text: str) -> str:
    """Parse `version:` from YAML frontmatter of `SKILL.md`."""
    raw = str(md_text or "")
    fm_match = re.match(r"^\s*---\s*\n(.*?)\n---", raw, re.DOTALL)
    search_zone = fm_match.group(1) if fm_match else raw[:600]
    m = _VERSION_RE.search(search_zone)
    return m.group(1).strip() if m else ""


def sync_skill_version_from_db() -> str:
    """Load persisted WeRead skill version from SQLite `app_meta` into `weread_client`."""
    saved = (ports().system.get_meta("weread_skill_version", "") or "").strip()
    if saved:
        return ports().weread.set_skill_version(saved)
    return ports().weread.get_skill_version()


def get_skill_status() -> dict[str, Any]:
    """Return active WeRead skill version metadata."""
    return {
        "version": ports().weread.get_skill_version(),
        "updatedAt": ports().system.get_meta("weread_skill_updated_at", ""),
        "sourceUrl": WEREAD_SKILLS_ZIP_URL,
    }


def _safe_relative_md_path(member_name: str) -> Path | None:
    """Validate zip member path and strip optional leading `weread-skills/` folder."""
    raw = str(member_name or "").replace("\\", "/")
    if not raw or raw.endswith("/") or "\x00" in raw:
        return None
    posix = PurePosixPath(raw)
    if posix.is_absolute() or ".." in posix.parts:
        raise ValidationError(f"Skills 压缩包包含不安全路径：{member_name}")
    parts = list(posix.parts)
    if parts and parts[0] == "weread-skills":
        parts = parts[1:]
    if not parts:
        return None
    if any(p in ("", ".", "..") for p in parts):
        raise ValidationError(f"Skills 压缩包包含非法路径：{member_name}")
    rel = Path(*parts)
    if rel.suffix.lower() != ".md":
        return None
    return rel


def update_weread_skills(*, timeout: int = 15) -> dict[str, Any]:
    """Download, verify, extract, and activate the latest official WeRead Skills bundle."""
    prev_version = ports().weread.get_skill_version()
    try:
        resp = ports().http.get(
            WEREAD_SKILLS_ZIP_URL,
            headers={"User-Agent": "WeReview-Skills-Updater"},
            timeout=timeout,
            allow_redirects=False,
        )
    except HttpError as exc:
        raise AppError(
            f"下载微信读书 Skills 失败：{exc}",
            code="WEREAD_SKILLS_DOWNLOAD_FAILED",
            http_status=502,
        ) from exc

    if 300 <= resp.status_code < 400:
        raise AppError(
            f"微信读书 Skills 地址发生未预期重定向 (HTTP {resp.status_code})",
            code="WEREAD_SKILLS_DOWNLOAD_FAILED",
            http_status=502,
        )
    if not resp.ok:
        raise AppError(
            f"微信读书 Skills 服务器返回 HTTP {resp.status_code}",
            code="WEREAD_SKILLS_DOWNLOAD_FAILED",
            http_status=502,
        )

    raw_bytes = resp.content or b""
    if not raw_bytes or len(raw_bytes) > MAX_SKILLS_ZIP_BYTES:
        raise ValidationError("下载的 Skills 压缩包大小异常（上限 5MB）。")

    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile as exc:
        raise ValidationError("下载的 Skills 文件不是有效的 ZIP 压缩包。") from exc

    extracted_files: dict[Path, bytes] = {}
    skill_md_text = ""
    with zf:
        for info in zf.infolist():
            rel = _safe_relative_md_path(info.filename)
            if rel is None:
                continue
            if info.file_size > 1024 * 1024:
                raise ValidationError(f"Skills 文件过大：{info.filename}")
            data = zf.read(info)
            extracted_files[rel] = data
            if rel.name.lower() == "skill.md":
                skill_md_text = data.decode("utf-8", errors="replace")

    if not skill_md_text:
        raise ValidationError("Skills 压缩包中缺少 SKILL.md 文件。")

    latest_version = extract_skill_version_from_md(skill_md_text)
    if not latest_version:
        raise ValidationError("无法从 SKILL.md 解析出版本号。")

    # Persist extracted docs inside app data dir (always writable)
    local_dir = ports().system.get_db_path().resolve().parent / "weread-skills"
    local_dir.mkdir(parents=True, exist_ok=True)
    for rel, content in extracted_files.items():
        target = (local_dir / rel).resolve()
        try:
            target.relative_to(local_dir)
        except ValueError as exc:
            raise ValidationError("Skills 解压路径校验失败。") from exc
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)

    # Best-effort mirror to ~/.agents/skills/weread-skills if already present and writable
    user_skill_dir = Path.home() / ".agents" / "skills" / "weread-skills"
    mirrored = False
    if user_skill_dir.is_dir():
        try:
            for rel, content in extracted_files.items():
                dest = (user_skill_dir / rel).resolve()
                dest.relative_to(user_skill_dir.resolve())
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(content)
            mirrored = True
        except (OSError, ValueError) as exc:
            logger.debug("Optional mirror to %s skipped: %s", user_skill_dir, exc)

    now_iso = _utc_now_iso()
    ports().system.set_meta("weread_skill_version", latest_version)
    ports().system.set_meta("weread_skill_updated_at", now_iso)
    active_version = ports().weread.set_skill_version(latest_version)

    cmp_res = update_service.compare_versions(prev_version, latest_version)
    updated = cmp_res < 0
    if updated:
        msg = f"微信读书 Skills 已从 v{prev_version} 升级至 v{latest_version}（同步 {len(extracted_files)} 个文档）。"
    elif cmp_res == 0:
        msg = f"微信读书 Skills 已是最新版本（v{latest_version}）。"
    else:
        msg = f"已拉取官方 Skills v{latest_version}（当前运行版本 v{active_version}）。"

    logger.info(
        "weread skills updated: prev=%s latest=%s active=%s files=%s mirrored=%s",
        prev_version,
        latest_version,
        active_version,
        len(extracted_files),
        mirrored,
    )
    return {
        "previousVersion": prev_version,
        "currentVersion": active_version,
        "latestVersion": latest_version,
        "updated": updated,
        "fileCount": len(extracted_files),
        "mirroredToUserSkills": mirrored,
        "updatedAt": now_iso,
        "message": msg,
    }
