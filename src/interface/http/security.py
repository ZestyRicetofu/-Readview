"""Local trust-boundary primitives: allowed hosts, auth token placeholder, bounded threaded server."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
import secrets
import threading
from typing import Any


ALLOWED_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
AUTH_TOKEN_PLACEHOLDER = "__WEREVIEW_AUTH_TOKEN__"


def _parse_host_header(raw_host: str) -> str:
    host = str(raw_host or "").strip().lower()
    if not host:
        return ""
    if host.startswith("["):
        end = host.find("]")
        return host[1:end] if end != -1 else host
    if ":" in host:
        return host.rsplit(":", 1)[0]
    return host


class BoundedWeReviewServer(ThreadingHTTPServer):
    """Local HTTP server with per-process auth token and bounded concurrent worker threads."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        RequestHandlerClass: type[BaseHTTPRequestHandler],
        *,
        auth_token: str | None = None,
        max_workers: int = 32,
    ) -> None:
        self.auth_token: str = (
            str(auth_token or "").strip()
            or (os.environ.get("WEREVIEW_AUTH_TOKEN") or "").strip()
            or secrets.token_urlsafe(32)
        )
        self._conn_semaphore = threading.BoundedSemaphore(max(4, int(max_workers)))
        super().__init__(server_address, RequestHandlerClass)

    def process_request(self, request: Any, client_address: Any) -> None:
        self._conn_semaphore.acquire()
        try:
            super().process_request(request, client_address)
        except Exception:
            self._conn_semaphore.release()
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._conn_semaphore.release()
