"""Concrete HTTP application: handler assembly and server factory."""

from __future__ import annotations

from app_logging import configure_logging
from services import system_service, job_service, weread_skill_service
from .common import logger
from .security import BoundedReadViewServer
from .endpoints import EndpointsMixin
from .handler_base import ApiHandlerBase


class ReadViewHandler(EndpointsMixin, ApiHandlerBase):
    """Concrete handler: API endpoints + base request handling."""


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    *,
    auth_token: str | None = None,
) -> BoundedReadViewServer:
    """Initialize logging, SQLite storage, and clean orphaned jobs before creating HTTP server."""
    configure_logging()
    system_service.init_storage()
    weread_skill_service.sync_skill_version_from_db()
    job_service.cleanup_orphaned_jobs()
    logger.info("ReadView server listening on %s:%s", host, port)
    return BoundedReadViewServer((host, port), ReadViewHandler, auth_token=auth_token)
