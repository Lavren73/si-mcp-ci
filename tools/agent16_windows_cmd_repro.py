#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Точечный репро: почему update-D-MCP.cmd падает на шаге [2b/4] на Windows.

Наряд #1026 (исполнитель №16). На настоящем windows-latest валидный-hash путь
завершается rc=255 с сообщением cmd «. was unexpected at this time.» — сразу
после строки «[2b/4] Проверка p2-сайта, приехавшего с поставкой».

Гипотеза: строка `if defined SITE for /f "usebackq delims=" %%a in (` ... `)`
содержит круглые скобки внутри обратных кавычек (python-однострочник
`re.findall(...)`), а cmd считает скобки при разборе IN-clause: закрывающая
скобка python-кода закрывает IN-clause, и хвост строки становится мусором.

Скрипт проверяет это напрямую: та же строка из .cmd запускается как есть и с
экранированными скобками (^ и ^). Обе версии используют ОДИН И ТОТ ЖЕ .cmd
из PR #809 (файл читается с диска, строки не переписываются).
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

for поток in (sys.stdout, sys.stderr):
    try:
        поток.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

UPDATER = Path(sys.argv[1]).resolve()
PY = sys.argv[2] if len(sys.argv) > 2 else "python"


def запустить(cmd: str, cwd: Path) -> tuple[int, str]:
    p = subprocess.run(f"cmd.exe /d /c {cmd}", text=True, encoding="utf-8",
                       errors="replace", stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       timeout=120, check=False, cwd=str(cwd))
    return p.returncode, p.stdout


def main() -> int:
    текст = UPDATER.read_text(encoding="utf-8", errors="replace")
    строки = текст.splitlines()
    # строка с проверкой p2-сайта: ищем по маркеру
    кандидат = [s for s in строки if "usebackq" in s and "re.findall" in s]
    if not кандидат:
        print("НЕ НАЙДЕНА строка проверки p2-сайта в .cmd — разбор невозможен")
        return 2
    строка_оригинал = кандидат[0]
    print("ИСХОДНАЯ СТРОКА (из .cmd PR #809):")
    print("  " + строка_оригинал.strip()[:400])
    print()

    with tempfile.TemporaryDirectory(prefix="si16-cmd-repro-") as td:
        tmp = Path(td)
        installer = tmp / "mock installer.py"
        installer.write_text("# mock\n", encoding="utf-8")
        site = tmp / "SI-EDT-update-site-smoke.zip"
        site.write_bytes(b"PK\x05\x06" + b"\x00" * 18)

        # --- вариант А: строка как есть ---
        a = tmp / "a.cmd"
        a.write_text(
            "@echo off\r\n"
            "chcp 65001 >nul\r\n"
            'set "PY=' + PY + '"\r\n'
            'set "ROOT=' + str(tmp) + '"\r\n'
            'set "INSTALLER=' + str(installer) + '"\r\n'
            'set "SITE=' + str(site) + '"\r\n'
            'set "SITE_CHK="\r\n'
            строка_оригинал + "\r\n"
            'echo SITE_CHK=[!SITE_CHK!]\r\n'
            "exit /b 0\r\n",
            encoding="utf-8", newline="")
        код_а, вывод_а = запустить(f'"{a}"', tmp)
        print("ВАРИАНТ А (строка из .cmd как есть): rc =", код_а)
        for l in вывод_а.splitlines()[-6:]:
            print("   ", l[:200])

        # --- вариант Б: те же скобки, экранированные ^ и ^ ---
        экранированная = строка_оригинал
        # экранируем скобки только внутри обратных кавычек
        начало = экранированная.find("`")
        конец = экранированная.rfind("`")
        if начало != -1 and конец > начало:
            тело = экранированная[начало + 1:конец]
            тело = тело.replace("(", "^(").replace(")", "^)")
            экранированная = экранированная[:начало + 1] + тело + экранированная[конец:]
        b = tmp / "b.cmd"
        b.write_text(
            "@echo off\r\n"
            "chcp 65001 >nul\r\n"
            'set "PY=' + PY + '"\r\n'
            'set "ROOT=' + str(tmp) + '"\r\n'
            'set "INSTALLER=' + str(installer) + '"\r\n'
            'set "SITE=' + str(site) + '"\r\n'
            'set "SITE_CHK="\r\n'
            экранированная + "\r\n"
            'echo SITE_CHK=[!SITE_CHK!]\r\n'
            "exit /b 0\r\n",
            encoding="utf-8", newline="")
        код_б, вывод_б = запустить(f'"{b}"', tmp)
        print("ВАРИАНТ Б (те же скобки с экранированием ^): rc =", код_б)
        for l in вывод_б.splitlines()[-6:]:
            print("   ", l[:200])

        совпало_а = "unexpected at this time" in вывод_а
        совпало_б = "unexpected at this time" in вывод_б
        print()
        print(f"А: синтаксическая ошибка cmd есть = {совпало_а}")
        print(f"Б: синтаксическая ошибка cmd есть = {совпало_б}")
        if совпало_а and not совпало_б:
            print("ВЕРДИКТ: причина — незакрытые скобки python-однострочника внутри "
                  "for /f `...` (cmd закрывает IN-clause на ')' кода). "
                  "Это дефект .cmd из PR #809, а не окружения.")
            return 0
        print("ВЕРДИКТ: гипотеза не подтвердилась — нужен другой разбор.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
