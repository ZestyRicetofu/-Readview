"""Composition root & entry point: wires concrete infrastructure into application ports."""

from __future__ import annotations

import os
from pathlib import Path
import sys
from types import SimpleNamespace

BASE_DIR = Path(__file__).resolve().parent
SRC_DIR = BASE_DIR / "src"
VENDOR_DIR = BASE_DIR / "vendor"
for _p in (VENDOR_DIR, SRC_DIR):
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from application import context  # noqa: E402
from infrastructure.http_client import RequestsHttpClient  # noqa: E402
from infrastructure.keychain_store import KeychainSecretStore  # noqa: E402
from infrastructure.sqlite_repositories import build_repositories  # noqa: E402
from infrastructure.weread_gateway import WeReadHttpGateway  # noqa: E402
from interface.http.app import create_server  # noqa: E402


def configure_default() -> None:
    """Bind the default implementations of every application port."""
    context.configure(
        SimpleNamespace(  # type: ignore[arg-type]
            **build_repositories(),
            secrets=KeychainSecretStore(),
            weread=WeReadHttpGateway(),
            http=RequestsHttpClient(),
        )
    )


def main() -> None:
    configure_default()
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8765"))
    server = create_server(host, port)
    print(f"WeReview 服务已启动：http://{host}:{server.server_port}")
    print("按 Ctrl+C 停止服务。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在关闭 WeReview 服务...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
