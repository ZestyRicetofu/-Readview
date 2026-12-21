"""Quiz scheme (出题方案) CRUD use cases."""

from __future__ import annotations

from typing import Any

from application.context import ports


def list_schemes() -> dict[str, Any]:
    return ports().schemes.list_quiz_schemes()


def create_scheme(body: dict[str, Any]) -> dict[str, Any]:
    return ports().schemes.create_quiz_scheme(
        name=str(body.get("name") or ""),
        note=str(body.get("note") or ""),
        counts=body.get("counts"),
        sources=body.get("sources"),
        difficulty=str(body.get("difficulty") or "medium"),
        is_default=bool(body.get("isDefault")),
    )


def update_scheme(body: dict[str, Any]) -> dict[str, Any]:
    return ports().schemes.update_quiz_scheme(
        scheme_id=str(body.get("id") or ""),
        name=body.get("name") if "name" in body else None,
        note=body.get("note") if "note" in body else None,
        counts=body.get("counts") if "counts" in body else None,
        sources=body.get("sources") if "sources" in body else None,
        difficulty=body.get("difficulty") if "difficulty" in body else None,
        is_default=bool(body.get("isDefault")) if "isDefault" in body else None,
    )


def set_default_scheme(body: dict[str, Any]) -> dict[str, Any]:
    return ports().schemes.set_default_quiz_scheme(str(body.get("id") or ""))


def delete_scheme(body: dict[str, Any]) -> dict[str, Any]:
    return ports().schemes.delete_quiz_scheme(str(body.get("id") or ""))
