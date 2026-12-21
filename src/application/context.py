"""Process-wide binding of application ports (set once by the composition root, `bootstrap.py`).

Use cases call `ports()` instead of importing infrastructure. Tests may call `configure()`
with fakes. This is intentionally a light-weight injection point; individual use cases can be
migrated to constructor injection later without touching callers of `ports()`.
"""

from __future__ import annotations

from .ports import Ports

_ports: Ports | None = None


def configure(p: Ports) -> None:
    global _ports
    _ports = p


def ports() -> Ports:
    if _ports is None:
        raise RuntimeError("Application ports are not configured; call bootstrap.configure_default() first.")
    return _ports
