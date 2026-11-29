#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Точечный репро: почему update-D-MCP.cmd падает на шаге [2b/4] на Windows.

Наряд #1026 (исполнитель №16). Факт (windows-latest, run 46274742102):
валидный-hash путь завершается rc=255 с сообщением cmd

    . was unexpected at this time.

сразу после строки «[2b/4] Проверка p2-сайта, приехавшего с поставкой».

Что уже исключено:
  · строка 235 сама по себе (for /f с python-однострочником в обратных кавычках)
    в изоляции ошибку не даёт — проверено отдельным репро;
  · кириллица в пути не при чём: тот же .cmd по ASCII-пути ведёт себя так же;
  · кодовая страница 65001 уже включена внутри .cmd (chcp 65001 >nul).

Значит, разбор ломает СОСТАВНОЙ оператор — блок `if not defined SITE ( ... )
else if not defined SITE_CHK ( ... ) else if ... ( ... ) else ( ... )`, где внутри
блоков echo-строки содержат неэкранированные круглые скобки.

Скрипт вырезает этот блок из .cmd PR #809 как есть и запускает три варианта:

  А — блок как есть в .cmd;
  Б — те же строки, но скобки в echo-строках экранированы (^ и ^);
  В — блок без `else if`-цепочки (только первая ветка).

Все три — в одинаковом окружении: SITE определён, SITE_CHK определён, RC=0.
"""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import tempfile

for поток in (sys.stdout, sys.stderr):
    try:
        поток.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

UPDATER = Path(sys.argv[1]).resolve()


def запустить(cmd: str, cwd: Path) -> tuple[int, str]:
    p = subprocess.run(f"cmd.exe /d /c {cmd}", text=True, encoding="utf-8",
                       errors="replace", stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       timeout=120, check=False, cwd=str(cwd))
    return p.returncode, p.stdout


def экранировать_echo(строки: list[str]) -> list[str]:
    """Экранируем скобки только в строках, начинающихся с echo/rem."""
    выход = []
    for s in строки:
        t = s.strip()
        if t.lower().startswith(("echo ", "echo.", "rem ")):
            s = s.replace("(", "^(").replace(")", "^)")
        выход.append(s)
    return выход


def main() -> int:
    текст = UPDATER.read_text(encoding="utf-8", errors="replace")
    строки = текст.splitlines()

    # блок от `if not defined SITE (` до строки `)` после `else (`
    начало = конец = None
    for i, s in enumerate(строки):
        if начало is None and s.strip().startswith("if not defined SITE ("):
            начало = i
        if начало is not None and s.strip() == ")" and i > начало + 3:
            конец = i
            break
    if начало is None or конец is None:
        print("БЛОК НЕ НАЙДЕН в .cmd — разбор невозможен")
        return 2
    блок = строки[начало:конец + 1]
    print(f"БЛОК ИЗ .cmd PR #809 (строки {начало + 1}–{конец + 1}), {len(блок)} строк:")
    for s in блок:
        print("   | " + s.strip()[:150])
    print()

    варианты = {
        "А (как в .cmd)": блок,
        "Б (скобки в echo экранированы)": экранировать_echo(блок),
    }
    # вариант В: только первая ветка блока (без else-цепочки)
    первая = []
    глубина = 0
    for s in блок:
        первая.append(s)
        глубина += s.count("(") - s.count(")")
        if глубина == 0 and len(первая) > 1:
            break
    варианты["В (только первая ветка)"] = первая

    with tempfile.TemporaryDirectory(prefix="si16-cmd-repro2-") as td:
        tmp = Path(td)
        installer = tmp / "mock installer.py"
        installer.write_text("# mock\n", encoding="utf-8")
        site = tmp / "SI-EDT-update-site-smoke.zip"
        site.write_bytes(b"PK\x05\x06" + b"\x00" * 18)

        итог = {}
        for имя, набор in варианты.items():
            f = tmp / "case.cmd"
            f.write_text(
                "@echo off\r\n"
                + "chcp 65001 >nul\r\n"
                + "setlocal enabledelayedexpansion\r\n"
                + 'set "RC=0"\r\n'
                + 'set "FAILS=0"\r\n'
                + f'set "PY=python"\r\n'
                + f'set "ROOT={tmp}"\r\n'
                + f'set "INSTALLER={installer}"\r\n'
                + f'set "SITE={site}"\r\n'
                + 'set "SITE_CHK=OK"\r\n'
                + "\r\n".join(набор) + "\r\n"
                + 'echo DONE FAILS=!FAILS!\r\n'
                + "exit /b 0\r\n",
                encoding="utf-8", newline="")
            код, вывод = запустить(f'"{f}"', tmp)
            ошибка = "unexpected at this time" in вывод
            итог[имя] = ошибка
            print(f"ВАРИАНТ {имя}: rc={код} | ошибка разбора cmd = {ошибка}")
            for l in вывод.splitlines()[-5:]:
                print("   ", l[:190])
            print()

        a = итог["А (как в .cmd)"]
        б = итог["Б (скобки в echo экранированы)"]
        в = итог["В (только первая ветка)"]
        print(f"ИТОГ: А={a} | Б={б} | В={в}")
        if a and not б:
            print("ВЕРДИКТ: подтверждено — неэкранированные круглые скобки в echo-строках "
                  "внутри блока ломают разбор cmd. Дефект .cmd из PR #809.")
            return 0
        if a and в and not б:
            print("ВЕРДИКТ: подтверждено — виновата else-if-цепочка блока [2b/4].")
            return 0
        print("ВЕРДИКТ: гипотеза не подтвердилась — нужен другой разбор.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
