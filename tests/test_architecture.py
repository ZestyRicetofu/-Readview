"""Onion-architecture import rules, enforced with `ast` (no third-party deps).

Target layers (inner -> outer):  domain < application < infrastructure / interface

Until each refactor phase lands, existing violations are listed in `LEGACY_ALLOWLIST`.
Shrink that list over time; phase F requires it to be empty.
Tests fail both on NEW violations and on STALE allowlist entries (fixed but not removed).
"""

from __future__ import annotations

import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent.parent
SRC_ROOT = ROOT / "src"

# Top-level module/package -> layer (within `src/`, plus root `bootstrap.py`).
LAYER_OF = {
    "domain": "domain",
    "application": "application",
    "services": "application",
    "infrastructure": "infrastructure",
    "interface": "interface",
    "bootstrap": "composition",
    "version": "domain",
    "app_logging": "shared",
}

# Which layers each layer may import from (besides itself).
ALLOWED = {
    "shared": set(),
    "domain": {"shared"},
    "application": {"domain", "shared"},
    "infrastructure": {"domain", "application", "shared"},
    "interface": {"domain", "application", "shared"},
    "composition": {"domain", "application", "infrastructure", "interface", "shared"},
}

# Third-party / stdlib modules forbidden in the domain layer.
DOMAIN_FORBIDDEN_EXTERNAL = {"requests", "sqlite3", "http", "urllib", "socket", "subprocess"}
# ...and in the application layer (must go through ports).
APPLICATION_FORBIDDEN_EXTERNAL = {"requests", "sqlite3"}

# (source file relative path, imported top-level module): cleared in phase F.
LEGACY_ALLOWLIST: set[tuple[str, str]] = set()

SKIP_PARTS = {"__pycache__", ".git"}


def _iter_sources() -> list[tuple[Path, Path]]:
    """Return `(absolute_path, logical_rel_path)` for `src/**/*.py` and root `bootstrap.py`."""
    out: list[tuple[Path, Path]] = []
    boot = ROOT / "bootstrap.py"
    if boot.is_file():
        out.append((boot, Path("bootstrap.py")))
    if SRC_ROOT.is_dir():
        for p in sorted(SRC_ROOT.rglob("*.py")):
            rel = p.relative_to(SRC_ROOT)
            if any(part in SKIP_PARTS for part in rel.parts):
                continue
            out.append((p, rel))
    return out


def _top_module(rel: Path) -> str:
    return rel.parts[0] if len(rel.parts) > 1 else rel.stem


def _imports(path: Path) -> list[tuple[int, str]]:
    """Return (lineno, top-level module name) for absolute imports; relative imports stay in-package."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.append((node.lineno, alias.name.split(".")[0]))
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                found.append((node.lineno, node.module.split(".")[0]))
    return found


def collect_violations() -> set[tuple[str, str]]:
    violations: set[tuple[str, str]] = set()
    for path, rel in _iter_sources():
        src_layer = LAYER_OF.get(_top_module(rel))
        if src_layer is None:
            continue
        for _lineno, mod in _imports(path):
            dst_layer = LAYER_OF.get(mod)
            if dst_layer is not None and dst_layer != src_layer and dst_layer not in ALLOWED[src_layer]:
                violations.add((rel.as_posix(), mod))
            if src_layer == "domain" and mod in DOMAIN_FORBIDDEN_EXTERNAL:
                violations.add((rel.as_posix(), mod))
            if src_layer == "application" and mod in APPLICATION_FORBIDDEN_EXTERNAL:
                violations.add((rel.as_posix(), mod))
    return violations


class TestArchitectureRules(unittest.TestCase):
    def test_no_new_layer_violations(self) -> None:
        new = sorted(collect_violations() - LEGACY_ALLOWLIST)
        self.assertEqual(
            new,
            [],
            "New dependency-rule violations (inner layers must not import outer ones):\n"
            + "\n".join(f"  {f} imports {m}" for f, m in new),
        )

    def test_allowlist_has_no_stale_entries(self) -> None:
        stale = sorted(LEGACY_ALLOWLIST - collect_violations())
        self.assertEqual(
            stale,
            [],
            "Fixed violations still in LEGACY_ALLOWLIST; remove them:\n"
            + "\n".join(f"  {f} imports {m}" for f, m in stale),
        )


if __name__ == "__main__":
    unittest.main()
