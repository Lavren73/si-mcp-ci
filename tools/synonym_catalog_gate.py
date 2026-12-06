#!/usr/bin/env python3
"""Гейт консистентности SYNONYMS ↔ каталог инструментов (на точном SHA SI-MCP).

Кто:    участник №13.
Когда:  05.12.2026.
Что:    страж консистентности словаря синонимов и покрытия каталога:
        G1 консистентность — каждый токен-значение SYNONYMS живой в индексе
           каталога (семантика «жив()» из tools/аудит-словаря-поиска: термин
           встречается в df любого поля name/category/desc);
        G2 структура — словарь загружается, ключи непустые без пробелов,
           значения — непустые кортежи латинских нижних токенов, а индекс
           SYN_TABLE/SYN_KEYS согласован с самим словарём;
        G3 покрытие каталога — инструмент покрыт, если живой токен-значение
           попадает в его поля; поля имени+категории — порог по базе (новые
           непокрытые = красный), все поля — жёсткий пол (непокрытых нет).
Почему: наряд #1297: словарь дополняется вручную по мере появления новых
        инструментов, и расхождения между SYNONYMS и каталогом (висячие
        токены, новые инструменты без покрытия) не видны ни в тестах, ни в
        логах — поиск просто возвращает не то.
Основание: issue #1297 (наряд, этап:наряд, исполнитель:13).

База (baseline) хранит только sha256-отпечатки и счётчики: имена инструментов
и слова словаря в публичный репозиторий и в логи не попадают. Допустимое
отклонение — ровно то, что зафиксировано в базе; всё новое — красный вердикт.
Улучшение (предмет из базы стал консистентным) красным не считается.

Только чтение SI-MCP: ничего не меняет и не пишет в чекаут. Инъекция
(--inject) правит состояние только в памяти процесса — это самопроверка
гейта («падает на искусственном расхождении»).

Запуск:
    python3 tools/synonym_catalog_gate.py --source /path/to/SI-MCP \
        [--baseline tools/synonym_catalog_baseline.json] \
        [--inject none|dangling|uncovered|corrupt] [--report-json out.json]

Код возврата: 0 — вердикт CONSISTENT; 1 — DRIFT; 2 — ошибка запуска.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import pathlib
import re
import sys

VALUE_RE = re.compile(r"^[a-z][a-z0-9_]*$")
KEY_RE = re.compile(r"^\S+$")
HASH_RE = re.compile(r"^[0-9a-f]{64}$")

INJECT_MODES = ("none", "dangling", "uncovered", "corrupt")


class Tool:
    """Минимальный контракт siagent.search.ToolSearch: name/description/category."""

    def __init__(self, name: str, description: str = "", category: str = "") -> None:
        self.name = name
        self.description = description
        self.category = category


def sha256_of(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_semantics(client_dir: pathlib.Path):
    """Семантика продукта на этом SHA: norm_token/ToolSearch из чекаута SI-MCP.

    Импорт идёт из самого чекаута, а не из копии: гейт считает ровно так же,
    как ищет клиент этой головы, и не расходится с ним при изменении стеммера.
    """
    client = pathlib.Path(client_dir)
    if not (client / "siagent" / "search.py").is_file():
        raise FileNotFoundError(f"siagent/search.py не найден в {client}")
    sys.path.insert(0, str(client))
    try:
        search_mod = importlib.import_module("siagent.search")
        synonyms_mod = importlib.import_module("siagent.synonyms")
    finally:
        sys.path.remove(str(client))
    return search_mod, synonyms_mod


def load_catalog(source: pathlib.Path) -> list[Tool]:
    """Каталог инструментов той же головы: client/tests/edt_catalog.json."""
    path = pathlib.Path(source) / "client" / "tests" / "edt_catalog.json"
    items = json.loads(path.read_text(encoding="utf-8"))
    tools = [Tool(t["name"], t.get("description", ""), t.get("category", "")) for t in items]
    if not tools:
        raise ValueError("каталог пуст")
    names = [t.name for t in tools]
    if len(set(names)) != len(names):
        raise ValueError("в каталоге повторяются имена инструментов")
    return tools


def load_baseline(path: pathlib.Path | None) -> dict | None:
    """База допустимых отклонений: только sha256-отпечатки. Нет файла — None."""
    if path is None:
        return None
    path = pathlib.Path(path)
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != 1:
        raise ValueError("неизвестная схема baseline")
    items = data.get("items", {})
    for kind, hashes in items.items():
        if not isinstance(hashes, list) or any(not HASH_RE.match(h) for h in hashes):
            raise ValueError(f"baseline.items.{kind}: ожидаются sha256-отпечатки")
        if len(set(hashes)) != len(hashes):
            raise ValueError(f"baseline.items.{kind}: повторы отпечатков")
    return data


def apply_inject(inject: str, synonyms: dict, tools: list[Tool], search_mod) -> None:
    """Искусственное расхождение — только в памяти процесса, чекаут не трогается.

    Словарь и его индекс SYN_TABLE/SYN_KEYS правятся согласованно: инъекция
    повторяет состояние «файл отредактирован корректно, но данные разошлись».
    """
    if inject == "none":
        return
    if inject == "dangling":
        synonyms["zzzzgateprobe"] = ("zz_gate_missing_term",)
    elif inject == "uncovered":
        tools.append(Tool("qqq_gate_uncovered", "", ""))
    elif inject == "corrupt":
        synonyms[""] = ("ok",)
    else:
        raise ValueError(f"неизвестная инъекция: {inject}")
    if hasattr(search_mod, "SYN_TABLE"):
        search_mod.SYN_TABLE = dict(synonyms)
        search_mod.SYN_KEYS = sorted(synonyms)


def structure_check(synonyms: dict, search_mod) -> dict:
    """G2: форма словаря + согласованность с индексом синонимов."""
    violations: list[str] = []
    if not isinstance(synonyms, dict) or not synonyms:
        violations.append("dict")
    else:
        for key, values in synonyms.items():
            if not isinstance(key, str) or not KEY_RE.match(key) or key != key.lower():
                violations.append("key")
                break
            if not isinstance(values, tuple) or not values:
                violations.append("values")
                break
            if any(not isinstance(v, str) or not VALUE_RE.match(v) for v in values):
                violations.append("token")
                break
    table = getattr(search_mod, "SYN_TABLE", None)
    keys = getattr(search_mod, "SYN_KEYS", None)
    if table is not None and table != dict(synonyms):
        violations.append("syn_table")
    if keys is not None and keys != sorted(synonyms):
        violations.append("syn_keys")
    return {"ok": not violations, "violations": violations}


def ratchet(current: set[str], base_hashes: set[str]) -> tuple[set[str], int]:
    """Новые отклонения (их нет в базе) и сколько базовых уже устранено."""
    new = {item for item in current if sha256_of(item) not in base_hashes}
    resolved = len(base_hashes - {sha256_of(item) for item in current})
    return new, resolved


def evaluate(search_mod, synonyms: dict, tools: list[Tool],
             baseline: dict | None, inject: str = "none") -> dict:
    """Полный расчёт вердикта. Возвращает состояние; строк лога здесь нет."""
    if inject not in INJECT_MODES:
        raise ValueError(f"неизвестная инъекция: {inject}")
    apply_inject(inject, synonyms, tools, search_mod)
    structure = structure_check(synonyms, search_mod)
    index = search_mod.ToolSearch(tools)

    alive: set[str] = set()
    for field in ("name", "category", "desc"):
        alive |= {term for term, n in index._df[field].items() if n}

    dead = sorted({v for values in synonyms.values() for v in values
                   if search_mod.norm_token(v) not in alive})

    syn_norm = {search_mod.norm_token(v) for values in synonyms.values() for v in values}
    unc_name: set[str] = set()
    unc_all: set[str] = set()
    for tool in tools:
        fields = index._fields[tool.name]
        ident = set(fields["name"]) | set(fields["category"])
        allf = ident | set(fields["desc"])
        if not (ident & syn_norm):
            unc_name.add(tool.name)
        if not (allf & syn_norm):
            unc_all.add(tool.name)

    items = (baseline or {}).get("items", {})
    base_dead = set(items.get("dead_value_tokens", []))
    base_unc_name = set(items.get("uncovered_tools_name_category", []))
    base_unc_all = set(items.get("uncovered_tools_all_fields", []))
    # Без базы всё считается новым: сторож падает закрытым, а не молча прощает.
    if baseline is None:
        base_dead = base_unc_name = base_unc_all = set()

    new_dead, resolved_dead = ratchet(set(dead), base_dead)
    new_unc_name, resolved_unc_name = ratchet(unc_name, base_unc_name)
    new_unc_all, resolved_unc_all = ratchet(unc_all, base_unc_all)

    verdict_ok = (structure["ok"] and not new_dead and not new_unc_name and not new_unc_all)
    return {
        "inject": inject,
        "baseline": "loaded" if baseline is not None else "absent",
        "structure": structure,
        "counts": {
            "catalog_tools": len(tools),
            "syn_keys": len(synonyms),
            "syn_values": sum(len(v) for v in synonyms.values()),
            "syn_distinct_values": len({x for v in synonyms.values() for x in v}),
            "dead_values": len(dead),
            "dead_new": len(new_dead),
            "dead_resolved": resolved_dead,
            "covered_name_category": len(tools) - len(unc_name),
            "uncovered_name_category": len(unc_name),
            "uncovered_name_category_new": len(new_unc_name),
            "uncovered_name_category_resolved": resolved_unc_name,
            "covered_all_fields": len(tools) - len(unc_all),
            "uncovered_all_fields": len(unc_all),
            "uncovered_all_fields_new": len(new_unc_all),
            "uncovered_all_fields_resolved": resolved_unc_all,
        },
        "details": {
            "dead_values": {v: [k for k, vs in synonyms.items() if v in vs] for v in dead},
            "uncovered_name_category": sorted(unc_name),
            "uncovered_all_fields": sorted(unc_all),
            "new_dead_values": sorted(new_dead),
            "new_uncovered_name_category": sorted(new_unc_name),
            "new_uncovered_all_fields": sorted(new_unc_all),
        },
        "verdict": "CONSISTENT" if verdict_ok else "DRIFT",
        "exit_code": 0 if verdict_ok else 1,
    }


def render_log(result: dict, source_sha: str = "") -> str:
    """Безопасная сводка: только счётчики, коды и вердикт.

    Ни имён инструментов, ни слов словаря, ни путей: репозиторий публичный,
    логи читает кто угодно. Таблицы с именами идут в отчёт issue (приватный).
    """
    c = result["counts"]
    lines = [
        "SYN_GATE=synonym-catalog-v1",
        f"SOURCE_SHA={source_sha}" if source_sha else "SOURCE_SHA=local",
        f"BASELINE={result['baseline']} INJECT={result['inject']}",
        "STRUCTURE=" + ("ok" if result["structure"]["ok"]
                        else "bad(" + ",".join(result["structure"]["violations"]) + ")"),
        f"CATALOG_TOOLS={c['catalog_tools']} "
        f"SYN_KEYS={c['syn_keys']} SYN_VALUES={c['syn_values']} "
        f"SYN_DISTINCT={c['syn_distinct_values']}",
        f"DEAD_VALUES={c['dead_values']} DEAD_NEW={c['dead_new']} "
        f"DEAD_RESOLVED={c['dead_resolved']}",
        f"COVERED_NAME_CAT={c['covered_name_category']} "
        f"UNCOVERED_NAME_CAT={c['uncovered_name_category']} "
        f"UNCOVERED_NAME_CAT_NEW={c['uncovered_name_category_new']}",
        f"COVERED_ALL={c['covered_all_fields']} "
        f"UNCOVERED_ALL={c['uncovered_all_fields']} "
        f"UNCOVERED_ALL_NEW={c['uncovered_all_fields_new']}",
        f"VERDICT={result['verdict']}",
        f"SYN_GATE_EXIT={result['exit_code']}",
    ]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Гейт SYNONYMS ↔ каталог инструментов")
    parser.add_argument("--source", required=True, help="корень чекаута SI-MCP (точный SHA)")
    parser.add_argument("--baseline", default=None, help="json с sha256-отпечатками отклонений")
    parser.add_argument("--inject", default="none", choices=INJECT_MODES)
    parser.add_argument("--source-sha", default="", help="SHA чекаута для строки SOURCE_SHA в логе")
    parser.add_argument("--report-json", default=None, help="полный отчёт с именами (только для приватного разбора)")
    args = parser.parse_args(argv)

    source = pathlib.Path(args.source)
    try:
        search_mod, synonyms_mod = load_semantics(source / "client")
        tools = load_catalog(source)
        synonyms = dict(synonyms_mod.SYNONYMS)
        baseline = load_baseline(pathlib.Path(args.baseline) if args.baseline else None)
        result = evaluate(search_mod, synonyms, tools, baseline, args.inject)
    except Exception as exc:  # fail-closed: ошибка запуска — не зелёный
        print("SYN_GATE=synonym-catalog-v1")
        print(f"SYN_GATE_ERROR={type(exc).__name__}")
        print("VERDICT=DRIFT")
        print("SYN_GATE_EXIT=2")
        return 2

    print(render_log(result, source_sha=args.source_sha))
    if args.report_json:
        pathlib.Path(args.report_json).write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
