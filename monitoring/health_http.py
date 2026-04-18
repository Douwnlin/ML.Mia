"""Optional tiny HTTP health endpoint for long-running workers (bot, sim)."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer


def start_health_server_if_configured(service: str, env_port: str) -> None:
    import os

    raw = os.getenv(env_port, "").strip()
    if not raw:
        return
    port = int(raw)
    _serve_background(service, port)


def _make_handler_class(service: str):
    class _HealthHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path in ("/", "/health", "/healthz"):
                body = json.dumps({"status": "ok", "service": service}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, format: str, *args) -> None:
            return

    return _HealthHandler


def _serve_background(service: str, port: int) -> None:
    handler_cls = _make_handler_class(service)

    def run() -> None:
        server = HTTPServer(("0.0.0.0", port), handler_cls)
        server.serve_forever()

    thread = threading.Thread(target=run, name=f"health-{service}", daemon=True)
    thread.start()
