"""Optional Windows desktop launcher using pywebview."""
from __future__ import annotations

import json
import os
import secrets
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .server import build_server


class QuietStaticHandler(SimpleHTTPRequestHandler):
    def log_message(self, fmt: str, *args: object) -> None:
        pass


def _web_directory() -> Path:
    # PyInstaller places --add-data files under sys._MEIPASS.
    bundle_root = getattr(sys, "_MEIPASS", None)
    if bundle_root:
        return Path(bundle_root) / "web"
    return Path(__file__).resolve().parents[2] / "web"


def main() -> None:
    try:
        import webview
    except ImportError as exc:
        raise SystemExit('Desktop dependencies missing. Install with: pip install -e ".[desktop,local-model]"') from exc

    token = secrets.token_urlsafe(40)
    os.environ["NEXORA_LOCAL_TOKEN"] = token
    os.environ["NEXORA_ALLOWED_ORIGIN"] = "http://127.0.0.1:5173"
    core = build_server()
    core_thread = threading.Thread(target=core.serve_forever, daemon=True)
    core_thread.start()

    web_dir = _web_directory()
    if not (web_dir / "index.html").is_file():
        core.shutdown()
        core.server_close()
        raise SystemExit("NEXORA web interface was not found in this installation.")
    handler = partial(QuietStaticHandler, directory=str(web_dir))
    web_server = ThreadingHTTPServer(("127.0.0.1", 5173), handler)
    web_thread = threading.Thread(target=web_server.serve_forever, daemon=True)
    web_thread.start()

    window = webview.create_window("NEXORA AI", "http://127.0.0.1:5173",
                                   width=1280, height=820, min_size=(900, 620))

    def provide_token() -> None:
        window.evaluate_js("window.nexoraSetDesktopToken(" + json.dumps(token) + ")")

    window.events.loaded += provide_token
    try:
        webview.start()
    finally:
        web_server.shutdown()
        web_server.server_close()
        core.shutdown()
        core.server_close()


if __name__ == "__main__":
    main()
