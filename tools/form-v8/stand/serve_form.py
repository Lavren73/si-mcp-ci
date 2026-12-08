#!/usr/bin/env python3
"""Стенд формы v8: локальный HTTP над файлом формы.

Отдаёт тот же документ, что отдаёт продукт: макет владельца целиком, без правок.
Никаких внешних ресурсов: файл самодостаточен.

Запуск:
    python3 serve_form.py --file <путь-к-файлу> [--port 8931] [--root 127.0.0.1]

Ответы:
    GET /            → документ формы (text/html; charset=utf-8)
    GET /health      → "ok" (проверка живости стенда)
    GET /__requests  → журнал запросов к стенду (для проверки «ничего внешнего»)
"""
from __future__ import annotations

import argparse
import http.server
import json
import pathlib
import threading
from typing import Any

LOG: list[dict[str, Any]] = []
_LOCK = threading.Lock()


class Handler(http.server.BaseHTTPRequestHandler):
    form_file: pathlib.Path = pathlib.Path(".")
    root: str = "127.0.0.1"

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - имя из BaseHTTPRequestHandler
        with _LOCK:
            LOG.append({"path": self.path, "client": self.client_address[0]})
        if self.path == "/health":
            self._send(200, b"ok", "text/plain; charset=utf-8")
        elif self.path == "/__requests":
            with _LOCK:
                payload = json.dumps(LOG, ensure_ascii=False).encode("utf-8")
            self._send(200, payload, "application/json; charset=utf-8")
        elif self.path in ("/", "/form.html", "/форма-сервера-v8.html"):
            try:
                data = self.form_file.read_bytes()
            except OSError:
                self._send(500, b"form file missing", "text/plain; charset=utf-8")
                return
            self._send(200, data, "text/html; charset=utf-8")
        else:
            self._send(404, b"not found", "text/plain; charset=utf-8")

    def log_message(self, fmt: str, *args: Any) -> None:
        return


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", required=True, help="файл формы (макет владельца)")
    parser.add_argument("--port", type=int, default=8931)
    parser.add_argument("--root", default="127.0.0.1")
    args = parser.parse_args()

    handler = type("BoundHandler", (Handler,), {
        "form_file": pathlib.Path(args.file),
        "root": args.root,
    })
    server = http.server.ThreadingHTTPServer((args.root, args.port), handler)
    print(f"STAND_URL=http://{args.root}:{args.port}/")
    print(f"STAND_FILE={args.file}", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
