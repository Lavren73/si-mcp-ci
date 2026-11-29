#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Точечный репро: почему update-D-MCP.cmd падает на шаге [2b/4] на Windows.

Наряд #1026 (исполнитель №16). На настоящем windows-latest валидный-hash путь
завершается rc=255 с сообщением cmd «. was unexpected at this time.» — сразу
после строки «[2b/4] Проверка p2-сайта, приехавшего с поставкой».

Гипотеза: строка 235 .cmd

    if defined SITE for /f "usebackq delims=" %%a in (`%PY% -c "...re.findall(...)..."`) do set "SITE_CHK=%%a"

содержит круглые скобки внутри обратных кавычек. cmd разбирает FOR/IF и считает
скобки; закрывающая скобка python-кода закрывает IN-clause, и остаток строки
становится для cmd отдельной командой — отсюда и сообщение про неожиданный
токен.

Скрипт читает .cmd из PR #809 с диска (ничего не переписывает) и проверяет три
варианта одной и той же строки:

  А — строка из .cmd как есть (с `if defined SITE for /f ...`);
  Б — те же скобки с экранированием ^ и ^;
  В — та же строка без префикса `if defined SITE` (чистый for /f).

Все три запускаются в одинаковых условиях: один и тот же mock-установщик,
один и тот же p2-сайт, cmd в кодовой странице 65001.
"""
from __future__ import annotations

import os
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
PY = sys.argv[2] if len(sys.argv) > 2 else "python"


def запустить(cmd: str, cwd: Path) -> tuple[int, str]:
    p = subprocess.run(f"cmd.exe /d /c {cmd}", text=True, encoding="utf-8",
                       errors="replace", stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       timeout=120, check=False, cwd=str(cwd))
    return p.returncode, p.stdout


def скрипт(tmp: Path, installer: Path, site: Path, строка: str) -> Path:
    f = tmp / "case.cmd"
    f.write_text(
        "@echo off\r\n"
        + "chcp 65001 >nul\r\n"
        + f'set "PY={PY}"\r\n'
        + f'set "ROOT={tmp}"\r\n'
        + f'set "INSTALLER={installer}"\r\n'
        + f'set "SITE={site}"\r\n'
        + 'set "SITE_CHK="\r\n'
        + строка + "\r\n"
        + 'echo SITE_CHK=[!SITE_CHK!]\r\n'
        + "exit /b 0\r\n",
        encoding="utf-8", newline="")
    return f


def main() -> int:
    текст = UPDATER.read_text(encoding="utf-8", errors="replace")
    кандидаты = [s for s in текст.splitlines() if "usebackq" in s and "re.findall" in s]
    if not кандидаты:
        print("НЕ НАЙДЕНА строка проверки p2-сайта в .cmd — разбор невозможен")
        return 2
    оригинал = кандидаты[0]
    print("СТРОКА ИЗ .cmd PR #809:")
    print("  " + оригинал.strip()[:300])
    print()

    # вариант Б: экранируем скобки внутри обратных кавычек
    экранированная = оригинал
    начало = экранированная.find("`")
    конец = экранированная.rfind("`")
    if начало != -1 and конец > начало:
        тело = экранированная[начало + 1:конец]
        тело = тело.replace("(", "^(").replace(")", "^)")
        экранированная = экранированная[:начало + 1] + тело + экранированная[конец:]
    # вариант В: убираем префикс `if defined SITE `
    без_if = оригинал
    if без_if.strip().lower().startswith("if defined site "):
        без_if = без_if.strip()[len("if defined site "):]

    with tempfile.TemporaryDirectory(prefix="si16-cmd-repro-") as td:
        tmp = Path(td)
        installer = tmp / "mock installer.py"
        installer.write_text("# mock\n", encoding="utf-8")
        site = tmp / "SI-EDT-update-site-smoke.zip"
        site.write_bytes(b"PK\x05\x06" + b"\x00" * 18)

        результаты = {}
        for имя, строка in (("А (как в .cmd)", оригинал),
                            ("Б (скобки экранированы)", экранированная),
                            ("В (без if defined SITE)", без_if)):
            f = скрипт(tmp, installer, site, строка)
            код, вывод = запустить(f'"{f}"', tmp)
            ошибка = "unexpected at this time" in вывод
            результаты[имя] = (код, ошибка, вывод)
            print(f"ВАРИАНТ {имя}: rc={код} | синтаксическая ошибка cmd = {ошибка}")
            for l in вывод.splitlines()[-4:]:
                print("   ", l[:190])
            print()

        a_ошибка = результаты["А (как в .cmd)"][1]
        б_ошибка = результаты["Б (скобки экранированы)"][1]
        в_ошибка = результаты["В (без if defined SITE)"][1]
        print(f"ИТОГ: А ошибка={a_ошибка} | Б ошибка={б_ошибка} | В ошибка={в_ошибка}")
        if a_ошибка and not б_ошибка:
            print("ВЕРДИКТ: подтверждено — незакрытые скобки python-однострочника "
                  "внутри for /f `...` (cmd закрывает IN-clause на ')' кода). "
                  "Это дефект .cmd из PR #809, а не особенность окружения.")
            return 0
        if a_ошибка and в_ошибка and not б_ошибка:
            print("ВЕРДИКТ: подтверждено — скобки внутри for /f `...` ломают разбор cmd.")
            return 0
        print("ВЕРДИКТ: гипотеза не подтвердилась — нужен другой разбор.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
