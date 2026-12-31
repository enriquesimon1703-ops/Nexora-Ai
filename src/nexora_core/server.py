"""Minimal, fail-closed local HTTP service for NEXORA AI."""
from __future__ import annotations

import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

from .model import load_model_from_env

MAX_BODY_BYTES = 64 * 1024
ALLOWED_HOSTS = {"127.0.0.1", "localhost"}


def _json_bytes(value: dict[str, Any]) -> bytes:
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


class NexoraHandler(BaseHTTPRequestHandler):
    server_version = "NEXORA-Core/0.2"

    def log_message(self, fmt: str, *args: Any) -> None:
        # Avoid logging request bodies, authorization headers, or user prompts.
        super().log_message(fmt, *args)

    def _send(self, status: int, payload: dict[str, Any], extra_headers: dict[str, str] | None = None) -> None:
        body = _json_bytes(payload)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _origin_headers(self) -> dict[str, str] | None:
        origin = self.headers.get("Origin")
        allowed = os.environ.get("NEXORA_ALLOWED_ORIGIN", "http://localhost:5173")
        if origin is None:
            return {}
        if not hmac.compare_digest(origin, allowed):
            return None
        return {
            "Access-Control-Allow-Origin": allowed,
            "Vary": "Origin",
            "Access-Control-Allow-Headers": "Authorization, Content-Type",
            "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
        }

    def _safe_request(self) -> bool:
        host = self.headers.get("Host", "").split(":", 1)[0].lower()
        if host not in ALLOWED_HOSTS:
            self._send(400, {"error": {"code": "INVALID_HOST", "message": "Only localhost requests are accepted."}})
            return False
        headers = self._origin_headers()
        if headers is None:
            self._send(403, {"error": {"code": "ORIGIN_NOT_ALLOWED", "message": "This browser origin is not allowed."}})
            return False
        self._cors_headers = headers
        return True

    def _authorized(self) -> bool:
        expected = os.environ.get("NEXORA_LOCAL_TOKEN", "")
        supplied = self.headers.get("Authorization", "")
        if not expected:
            self._send(503, {"error": {"code": "AUTH_NOT_CONFIGURED", "message": "Set NEXORA_LOCAL_TOKEN before using the local API."}})
            return False
        if not supplied.startswith("Bearer ") or not hmac.compare_digest(supplied[7:], expected):
            self._send(401, {"error": {"code": "UNAUTHORIZED", "message": "A valid local bearer token is required."}})
            return False
        return True

    def _model_state(self) -> dict[str, Any]:
        provider = getattr(self.server, "model_provider", None)
        error = getattr(self.server, "model_error", None)
        if provider is not None:
            return {"status": "ready", "ready": True, "provider": "llama.cpp"}
        if error:
            return {"status": "error", "ready": False, "error": error}
        return {"status": "not_configured", "ready": False}

    def do_OPTIONS(self) -> None:
        if not self._safe_request():
            return
        self.send_response(204)
        self.send_header("Cache-Control", "no-store")
        for key, value in self._cors_headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        if not self._safe_request():
            return
        path = urlparse(self.path).path
        if path == "/health":
            self._send(200, {
                "service": "nexora-core",
                "status": "ok",
                "version": "0.2.0",
                "model": self._model_state(),
            }, self._cors_headers)
            return
        if path == "/api/v1/status":
            if not self._authorized():
                return
            self._send(200, {
                "service": "nexora-core",
                "status": "ok",
                "model": self._model_state(),
                "cloud_fallback": False,
            }, self._cors_headers)
            return
        self._send(404, {"error": {"code": "NOT_FOUND", "message": "Endpoint not found."}}, self._cors_headers)

    def do_POST(self) -> None:
        if not self._safe_request():
            return
        if urlparse(self.path).path != "/api/v1/chat":
            self._send(404, {"error": {"code": "NOT_FOUND", "message": "Endpoint not found."}}, self._cors_headers)
            return
        if not self._authorized():
            return
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            self._send(415, {"error": {"code": "UNSUPPORTED_MEDIA_TYPE", "message": "Use application/json."}}, self._cors_headers)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if length < 1 or length > MAX_BODY_BYTES:
            self._send(413, {"error": {"code": "INVALID_BODY_SIZE", "message": "Request body must be between 1 byte and 64 KiB."}}, self._cors_headers)
            return
        try:
            payload = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send(400, {"error": {"code": "INVALID_JSON", "message": "Request body must be valid JSON."}}, self._cors_headers)
            return
        if not isinstance(payload, dict) or not isinstance(payload.get("message"), str):
            self._send(400, {"error": {"code": "INVALID_MESSAGE", "message": "Provide a string field named message."}}, self._cors_headers)
            return
        message = payload["message"].strip()
        if not message or len(message) > 12000:
            self._send(400, {"error": {"code": "INVALID_MESSAGE", "message": "Message must contain 1 to 12000 characters."}}, self._cors_headers)
            return

        provider = getattr(self.server, "model_provider", None)
        if provider is None:
            state = self._model_state()
            code = "MODEL_INITIALIZATION_FAILED" if state["status"] == "error" else "MODEL_NOT_CONFIGURED"
            self._send(503, {
                "error": {
                    "code": code,
                    "message": state.get("error", "No local language model is configured. Set NEXORA_MODEL_PATH to a local GGUF file. Cloud fallback is disabled."),
                },
                "model": {"ready": False},
            }, self._cors_headers)
            return
        try:
            answer = provider.generate(message)
        except Exception:
            self._send(502, {
                "error": {"code": "LOCAL_MODEL_ERROR", "message": "The local model could not complete this request."},
                "model": {"ready": True},
            }, self._cors_headers)
            return
        self._send(200, {
            "message": answer,
            "model": {"provider": "llama.cpp", "ready": True},
            "cloud_fallback": False,
        }, self._cors_headers)


def main() -> None:
    token = os.environ.get("NEXORA_LOCAL_TOKEN", "")
    if len(token) < 32:
        raise SystemExit("Set NEXORA_LOCAL_TOKEN to a random secret of at least 32 characters.")
    host = os.environ.get("NEXORA_HOST", "127.0.0.1")
    if host not in {"127.0.0.1", "localhost"}:
        raise SystemExit("For safety, NEXORA core may only bind to localhost.")
    port = int(os.environ.get("NEXORA_PORT", "8765"))
    provider, model_error = load_model_from_env()
    server = ThreadingHTTPServer((host, port), NexoraHandler)
    server.model_provider = provider
    server.model_error = model_error
    print(f"NEXORA Core listening on http://{host}:{port}")
    if model_error:
        print(f"Local model initialization failed: {model_error}")
    elif provider:
        print("Local GGUF model loaded with llama.cpp.")
    else:
        print("No local model configured; chat remains disabled.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
