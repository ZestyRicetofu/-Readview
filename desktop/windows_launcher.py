"""Windows standalone desktop launcher powered by pywebview (Edge WebView2)."""

from __future__ import annotations

import os
from pathlib import Path
import socket
import sys
import threading
import time
from urllib.request import urlopen

# Ensure repository root is importable when invoked directly from source
_ROOT_DIR = Path(__file__).resolve().parent.parent
if not getattr(sys, "frozen", False):
    for _p in (_ROOT_DIR / "src", _ROOT_DIR):
        if str(_p) not in sys.path:
            sys.path.insert(0, str(_p))

import app_logging  # noqa: E402
import bootstrap  # noqa: E402
from interface.http.app import create_server  # noqa: E402


def _default_data_dir() -> Path:
    local_app = (os.environ.get("LOCALAPPDATA") or "").strip()
    if local_app:
        return Path(local_app) / "WeReview"
    return Path.home() / "AppData" / "Local" / "WeReview"


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_health(url: str, timeout_seconds: float = 12.0) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            with urlopen(url, timeout=1.0) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.1)
    raise RuntimeError(f"WeReview 本地服务启动超时：{url}")


def main() -> int:
    if not (os.environ.get("WEREVIEW_DATA_DIR") or "").strip():
        data_dir = _default_data_dir()
        data_dir.mkdir(parents=True, exist_ok=True)
        os.environ["WEREVIEW_DATA_DIR"] = str(data_dir)
    os.environ.setdefault("WEREVIEW_QUIET", "1")

    bootstrap.configure_default()
    host = "127.0.0.1"
    port = _find_free_port()
    server = create_server(host, port)

    server_thread = threading.Thread(target=server.serve_forever, name="wereview-http", daemon=True)
    server_thread.start()

    try:
        _wait_for_health(f"http://{host}:{port}/api/health")
        import webview

        if hasattr(webview, "settings") and isinstance(webview.settings, dict):
            webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True

        webview.create_window(
            title="书问 Readview — 微信读书笔记 AI 温习助手",
            url=f"http://{host}:{port}/",
            width=1220,
            height=840,
            min_size=(860, 620),
            text_select=True,
        )
        webview.start(gui="edgechromium")
    finally:
        try:
            server.shutdown()
        except Exception:
            pass
        try:
            server.server_close()
        except Exception:
            pass
        app_logging.close_logging()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
