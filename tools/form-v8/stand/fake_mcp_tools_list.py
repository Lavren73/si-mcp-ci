#!/usr/bin/env python3
"""Стенд `tools/list`: JSON-RPC сервер, отдающий перечень инструментов сервера.

Стенд считает отдаваемый набор **сам**, по правилам сервера, из полного реестра и политики —
он не берёт готовый список от формы и не от продуктовой модели. Иначе сверка «что рисует форма»
и «что отдаёт tools/list» была бы тавтологией: обе стороны взяли бы одно и то же число.

Входы:
  --catalogue  JSON, который выдаёт продуктовый `ServerFormV8Data.toCatalogueJson()`:
               {g: [{k, t, items: [{n, safe, ro}]}], dang, doors, reads}
  --level     all | safe | readOnly — уровень доступа
  --forbid    имена, запрещённые человеком (через запятую)

Правила (как в сервере):
  * уровень `safe` закрывает инструменты с safe=false;
  * уровень `readOnly` закрывает всё, что пишет или запускает (ro=false);
  * запрет человека закрывает названный инструмент;
  * отдаётся всё, что не закрыто.

Запуск:
    python3 fake_mcp_tools_list.py --catalogue cat.json --level safe --port 12271
    curl -s -X POST http://127.0.0.1:12271/mcp -H 'Content-Type: application/json' \
         -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
"""
from __future__ import annotations

import argparse
import http.server
import json
import pathlib
import threading

STATE: dict = {"catalogue": {}, "level": "all", "forbid": set(), "requests": []}
LOCK = threading.Lock()


def served_names() -> list[str]:
    """Набор, который сервер отдаёт в `tools/list`, посчитанный стендом по правилам сервера."""
    catalogue = STATE["catalogue"]
    level = STATE["level"]
    forbid = STATE["forbid"]
    out: list[str] = []
    for group in catalogue.get("g", []):
        for item in group.get("items", []):
            name = item["n"]
            if name in forbid:
                continue
            if level == "safe" and not item.get("safe", True):
                continue
            if level == "readOnly" and not item.get("ro", True):
                continue
            out.append(name)
    return out


class Handler(http.server.BaseHTTPRequestHandler):
    def _json(self, payload: dict, code: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            request = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            self._json({"jsonrpc": "2.0", "id": None,
                        "error": {"code": -32700, "message": "parse error"}}, 400)
            return
        method = request.get("method")
        with LOCK:
            STATE["requests"].append(method)
        if method == "tools/list":
            self._json({"jsonrpc": "2.0", "id": request.get("id"),
                        "result": {"tools": [{"name": n, "description": "",
                                              "inputSchema": {"type": "object", "properties": {}}}
                                             for n in served_names()]}})
        elif method == "tools/list/forbid":
            # управление стендом: запретить имена (имитация запрета человека)
            params = request.get("params") or {}
            with LOCK:
                STATE["forbid"].update(params.get("names", []))
            self._json({"jsonrpc": "2.0", "id": request.get("id"),
                        "result": {"forbidden": sorted(STATE["forbid"])}})
        else:
            self._json({"jsonrpc": "2.0", "id": request.get("id"),
                        "error": {"code": -32601, "message": "method not found: %s" % method}}, 404)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/health":
            self._json({"ok": True})
        elif self.path == "/__names":
            self._json({"names": served_names()})
        elif self.path == "/__policy":
            with LOCK:
                self._json({"level": STATE["level"], "forbidden": sorted(STATE["forbid"])})
        else:
            self._json({"error": "not found"}, 404)

    def log_message(self, fmt: str, *args) -> None:
        return


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalogue", required=True, help="JSON каталога (продуктовый toCatalogueJson)")
    parser.add_argument("--level", default="all", help="all | safe | readOnly")
    parser.add_argument("--forbid", default="", help="имена, запрещённые человеком")
    parser.add_argument("--port", type=int, default=12271)
    parser.add_argument("--root", default="127.0.0.1")
    args = parser.parse_args()

    STATE["catalogue"] = json.loads(pathlib.Path(args.catalogue).read_text(encoding="utf-8"))
    STATE["level"] = args.level
    STATE["forbid"] = {n.strip() for n in args.forbid.split(",") if n.strip()}
    server = http.server.ThreadingHTTPServer((args.root, args.port), Handler)
    print(f"MCP_STAND=http://{args.root}:{args.port}/mcp")
    print(f"LEVEL={STATE['level']} FORBID={sorted(STATE['forbid'])}", flush=True)
    print(f"TOOLS_COUNT={len(served_names())}", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
