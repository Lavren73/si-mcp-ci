#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Вносит одну доказуемую поломку в скопированное дерево приватного SI-MCP.

Назначение: негативное доказательство в реальном CI. Гейт должен **краснеть**,
когда под ним ломают. Поломка вносится **под проверкой** (в том, что проверка
читает), а не в саму проверку: ослабление assert-а внутри проверки дало бы
зелёный статус и ничего бы не доказало.

Дерево правится только в рабочем каталоге раннера (временный checkout
приватного репозитория). Ничего не коммитится и не отправляется в репозиторий.

Использование:
    python3 agent16-inject-break.py <корень-дерева> <1|2|3|4|5>
"""

import pathlib
import re
import sys

# Гейт 1: матрица прав (Java-исходники ↔ TSV).
# Ломаем TSV: safe_default "open" -> "closed" у первого инструмента.
BREAK1_TSV = ("server/tests/si.edt.mcp.server.tests/src/si/edt/mcp/server/"
              "access-level-matrix.tsv")

# Гейт 2: сверка форматов прав. Ломаем ядро сверки: отказ принимается за успех.
BREAK2_FILE = "tools/ЗД-41-сверка-форматов-13.py"
BREAK2_OLD = 'return False, "неподтверждённый ответ"'
BREAK2_NEW = 'return True, "неподтверждённый ответ"'

# Гейты 3 и 4: сценарий З-11-T2 (его импортируют оба теста).
BREAK34_FILE = "tools/З-11-T2-пример-отчёта-на-стенде.py"
BREAK3_OLD = 'print(f"    {инструмент}: ответ получен")'
BREAK3_NEW = 'print(f"    {инструмент}: ответ получен {ответ}")'
BREAK4_OLD = 'if данные.get("isError") is True or данные.get("success") is not True:'
BREAK4_NEW = 'if False:'

# Гейт 5: система памяти агента. Инструмент session_search всегда бросает.
BREAK5_FILE = "client/siagent/memory/tools.py"
BREAK5_OLD = 'def session_search(args: dict) -> str:\n    """Поиск по прошлым сессиям (уровень 1)."""'
BREAK5_NEW = ('def session_search(args: dict) -> str:\n'
              '    """Поиск по прошлым сессиям (уровень 1)."""\n'
              '    raise RuntimeError("сломанный session_search: искать по памяти нельзя")')


def read(path):
    return path.read_text(encoding="utf-8")


def write(path, text):
    path.write_text(text, encoding="utf-8")


def break1(root: pathlib.Path) -> str:
    path = root / BREAK1_TSV
    if not path.is_file():
        raise SystemExit(f"нет файла матрицы: {BREAK1_TSV}")
    lines = read(path).splitlines(keepends=True)
    for i, line in enumerate(lines):
        if line.startswith("tool\t"):
            continue
        cells = line.rstrip("\n").split("\t")
        if len(cells) >= 4 and cells[3] == "open":
            cells[3] = "closed"
            lines[i] = "\t".join(cells) + "\n"
            write(path, "".join(lines))
            return (f"TSV access-level-matrix.tsv: safe_default open->closed "
                    f"(строка {i + 1}, {cells[0]})")
    raise SystemExit("поломка 1: в матрице не найдено поле safe_default=open")


def break2(root: pathlib.Path) -> str:
    path = root / BREAK2_FILE
    text = read(path)
    if BREAK2_OLD not in text:
        raise SystemExit("поломка 2: якорь не найден")
    write(path, text.replace(BREAK2_OLD, BREAK2_NEW, 1))
    return f"{BREAK2_FILE}: ядро сверки return False->True (отказ принимается за успех)"


def break3(root: pathlib.Path) -> str:
    path = root / BREAK34_FILE
    text = read(path)
    if BREAK3_OLD not in text:
        raise SystemExit("поломка 3: якорь не найден")
    write(path, text.replace(BREAK3_OLD, BREAK3_NEW, 1))
    return f"{BREAK34_FILE}: сценарий печатает сырой ответ сервера в stdout (утечка маркера)"


def break4(root: pathlib.Path) -> str:
    path = root / BREAK34_FILE
    text = read(path)
    if BREAK4_OLD not in text:
        raise SystemExit("поломка 4: якорь не найден")
    write(path, text.replace(BREAK4_OLD, BREAK4_NEW, 1))
    return f"{BREAK34_FILE}: проверка isError/success отключена (отказ принимается за успех)"


def break5(root: pathlib.Path) -> str:
    path = root / BREAK5_FILE
    text = read(path)
    if BREAK5_OLD not in text:
        raise SystemExit("поломка 5: якорь не найден")
    write(path, text.replace(BREAK5_OLD, BREAK5_NEW, 1))
    return f"{BREAK5_FILE}: session_search всегда бросает"


BREAKS = {1: break1, 2: break2, 3: break3, 4: break4, 5: break5}

# Что ожидается увидеть в выводе сломанного гейта (для самопроверки скрипта).
EXPECT = {
    1: "расходится с Java-исходниками",
    2: "FAILED",
    3: "FAILED",
    4: "",
    5: "БАГ",
}


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    root = pathlib.Path(sys.argv[1]).resolve()
    number = int(sys.argv[2])
    if number not in BREAKS:
        print(f"поломки {number} не существует (доступно 1..5)", file=sys.stderr)
        return 2
    description = BREAKS[number](root)
    print(f"INJECTED_BREAK={number}")
    print(f"INJECTED_DESCRIPTION={description}")
    print(f"INJECTED_EXPECT_MARKER={EXPECT[number]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
