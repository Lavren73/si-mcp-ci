#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Решающий эксперимент: почему update-D-MCP.cmd падает на [2b/4] (наряд #1026, №16).

Наблюдение (windows-latest, run 46275950934, byte-safe копия .cmd с @echo on):
    ...>set "SITE_CHK=BAD 07f9..."
    . was unexpected at this time.
    ...>  echo    установщик не читается). Установщик сам проверил контрольную сумму
    rc = 255

Гипотеза: в блоке «if not defined SITE ( … ) else if not defined SITE_CHK ( … )»
в тексте echo стоят НЕЭКРАНИРОВАННЫЕ круглые скобки:
    247   echo    ВНИМАНИЕ: сверить sha256 сайта не удалось (Python не отработал или
    248   echo    установщик не читается). Установщик сам проверил контрольную сумму
cmd считает «(» открытием вложенного блока, а «)» на следующей строке закрывает
его; остаток строки 248 («. Установщик сам проверил контрольную сумму») cmd
пытается выполнить как отдельную команду → «. was unexpected at this time.» →
скрипт прерывается с rc=255.

Эксперимент (все варианты — на настоящем Windows, cmd.exe):
    V0  извлечённый блок 236–257 как есть                      → ждём ошибку
    V1  тот же блок, но обе скобки экранированы (^( и ^))       → ждём успех
    V2  экранирована только «)» на строке 248                    → уточняем вклад
    V3  экранирована только «(» на строке 247                    → уточняем вклад
    V4  текст переписан без скобок (альтернативный фикс)        → ждём успех
    V5  ВЕСЬ .cmd с минимальным фиксом (только строки 247–248)  → ждём проход
        до [3/4]/[4/4] и «ИТОГ»

Файлы генерируются из БАЙТОВ оригинала: правятся только нужные строки, все
остальные байты и переносы CRLF сохраняются.
"""
from __future__ import annotations

import base64
import hashlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import zipfile

for поток in (sys.stdout, sys.stderr):
    try:
        поток.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

UPDATER = Path(sys.argv[1]).resolve()

ОШИБКА = ". was unexpected at this time."


def запустить(файл: Path, окружение: dict[str, str], stdin: str = "") -> tuple[int, str]:
    p = subprocess.run(f'cmd.exe /d /c call "{файл}"', text=True, encoding="utf-8",
                       errors="replace", input=stdin,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       timeout=300, check=False, env=окружение)
    return p.returncode, p.stdout


def блок_из_файла(текст: str) -> tuple[int, int, list[str]]:
    """Границы цепочки if/else вокруг проверки p2-сайта (строки 236–257 в .cmd)."""
    строки = текст.splitlines()
    начало = None
    for i, l in enumerate(строки):
        if l.strip() == "if not defined SITE (":
            начало = i
            break
    if начало is None:
        raise SystemExit("не найдена строка 'if not defined SITE ('")
    конец = None
    for i in range(начало, len(строки)):
        if "FAIL: sha256 сайта не совпал" in строки[i]:
            for j in range(i, len(строки)):
                if строки[j].strip() == ")":
                    конец = j
                    break
            break
    if конец is None:
        raise SystemExit("не найден конец цепочки else")
    return начало, конец, строки[начало:конец + 1]


def экранировать_скобки(блок: list[str]) -> list[str]:
    """Минимальный фикс: экранировать «(» и «)» в строках с текстом про sha256."""
    out = []
    for l in блок:
        if "Python не отработал" in l:
            l = l.replace("(", "^(")
        if "установщик не читается)" in l:
            l = l.replace(")", "^)")
        out.append(l)
    return out


def переписать_без_скобок(блок: list[str]) -> list[str]:
    out = []
    for l in блок:
        if "Python не отработал" in l:
            l = l.replace("(Python не отработал или",
                          "— Python не отработал или")
        if "установщик не читается)" in l:
            l = l.replace("установщик не читается).",
                          "установщик не читается.")
        out.append(l)
    return out


def собрать_изолированный(блок: list[str], путь: Path, site: str) -> None:
    шапка = [
        "@echo off",
        "chcp 65001 >nul",
        "setlocal enabledelayedexpansion",
        'set "SITE={}"'.format(site),
        'set "SITE_CHK=BAD 0000000000000000000000000000000000000000000000000000000000000000"',
        'set "FAILS=0"',
        "",
    ]
    подвал = [
        "echo BLOCK_FINISHED FAILS=%FAILS%",
        "exit /b %FAILS%",
        "",
    ]
    путь.write_bytes(("\r\n".join(шапка + блок + подвал)).encode("utf-8"))


def отчёт(имя: str, код: int, вывод: str) -> bool:
    есть = ОШИБКА in вывод
    последняя = ""
    for l in вывод.splitlines():
        if l.strip():
            последняя = l.strip()
    print(f"[{имя}] rc={код} ошибка_парсинга={'ДА' if есть else 'нет'} "
          f"финальная_строка={последняя[:110]}")
    return есть


def main() -> int:
    if sys.platform != "win32":
        raise SystemExit("эксперимент требует Windows")
    байты = UPDATER.read_bytes()
    текст = байты.decode("utf-8")
    начало, конец, блок = блок_из_файла(текст)
    print(f"ИСХОДНИК: {UPDATER}")
    print(f"БЛОК: строки .cmd {начало+1}–{конец+1} ({len(блок)} строк)")
    for k, l in enumerate(блок):
        print(f"  {начало+1+k:4} | {l}")
    print()

    with tempfile.TemporaryDirectory(prefix="si16-paren-") as td:
        tmp = Path(td)
        sandbox = tmp / "profile-sandbox"
        for d in ("home", "appdata", "localappdata"):
            (sandbox / d).mkdir(parents=True, exist_ok=True)

        env = dict(**os.environ)
        env["HOME"] = str(sandbox / "home")
        env["USERPROFILE"] = str(sandbox / "home")
        env["APPDATA"] = str(sandbox / "appdata")
        env["LOCALAPPDATA"] = str(sandbox / "localappdata")

        # ---- V0..V4: изолированный блок -------------------------------
        site = str(tmp / "site.zip").replace("/", "\\")
        варианты = {
            "V0 блок как есть": блок,
            "V1 обе скобки экранированы": экранировать_скобки(блок),
            "V2 экранирована только )": [l.replace(")", "^)") if "установщик не читается)" in l else l for l in блок],
            "V3 экранирована только (": [l.replace("(", "^(") if "Python не отработал" in l else l for l in блок],
            "V4 текст без скобок": переписать_без_скобок(блок),
        }
        for имя, содержимое in варианты.items():
            f = tmp / f"{имя.split()[0]}.cmd"
            собрать_изолированный(содержимое, f, site)
            код, вывод = запустить(f, env)
            отчёт(имя, код, вывод)
            (tmp / f"{имя.split()[0]}.out").write_text(вывод, encoding="utf-8")
            print("   полный вывод:")
            for l in вывод.splitlines():
                print("     ", l[:170])
        print()

        # ---- V5: ВЕСЬ .cmd с минимальным фиксом ----------------------
        строки_файла = текст.splitlines(keepends=True)
        новые = list(строки_файла)
        for idx, l in enumerate(строки_файла):
            if "Python не отработал" in l:
                новые[idx] = l.replace("(", "^(")
            elif "установщик не читается)" in l:
                новые[idx] = l.replace(")", "^)")
        фикс = "".join(новые).encode("utf-8")
        f = tmp / "update-D-MCP-fixed.cmd"
        f.write_bytes(фикс)
        # проверка: изменились ТОЛЬКО две строки
        исход_строки = текст.splitlines()
        нов_строки = фикс.decode("utf-8").splitlines()
        различия = [i + 1 for i, (a, b) in enumerate(zip(исход_строки, нов_строки)) if a != b]
        print(f"V5: полный .cmd с фиксом; изменённые строки: {различия} "
              f"(ожидаем [{начало+11}, {начало+12}])")
        for i in различия:
            print(f"   было: {исход_строки[i-1]}")
            print(f"   стал: {нов_строки[i-1]}")

        (tmp / "site.zip").write_bytes(b"PK\x05\x06" + b"\x00" * 18)

        # mock-установщик и p2-сайт, как в продуктовом сценарии
        payload = io.BytesIO()
        with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_STORED) as zf:
            info = zipfile.ZipInfo("fixture.txt", date_time=(2020, 1, 1, 0, 0, 0))
            zf.writestr(info, b"safe fake p2 site")
        site_bytes = payload.getvalue()
        site_b64 = base64.b64encode(site_bytes).decode("ascii")
        installer = tmp / "mock installer.py"
        installer.write_text(textwrap.dedent(
            f'''\
            import base64, pathlib, sys
            root = pathlib.Path(sys.argv[sys.argv.index("--dir") + 1])
            client = root / "si-agent"
            client.mkdir(parents=True, exist_ok=True)
            (root / "SI-EDT-update-site-smoke.zip").write_bytes(base64.b64decode("{site_b64}"))
            (client / "проверка-поставки.py").write_text("raise SystemExit(0)\\n", encoding="utf-8")
            (client / "приёмка-windows.py").write_text("raise SystemExit(0)\\n", encoding="utf-8")
            '''), encoding="utf-8")
        installer_sha = hashlib.sha256(installer.read_bytes()).hexdigest()

        root_dir = tmp / "install root"
        (root_dir / "si-agent").mkdir(parents=True)
        (root_dir / "si-edt").mkdir()
        (root_dir / "bundles.info.bak-20261125").write_text("retain", encoding="utf-8")

        p = subprocess.run(
            f'cmd.exe /d /c call "{f}" "{root_dir}" "{installer}" {installer_sha}',
            text=True, encoding="utf-8", errors="replace", input="д\r\n",
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            timeout=300, check=False, env=env)
        вывод = p.stdout
        (tmp / "V5.out").write_text(вывод, encoding="utf-8")
        отчёт("V5 полный .cmd с фиксом", p.returncode, вывод)
        for маркер in ("[2b/4]", "[2c/4]", "[3/4]", "[4/4]", "ИТОГ"):
            print(f"   маркер {маркер!r}: {'ЕСТЬ' if маркер in вывод else 'НЕТ'}")
        print("   ключевые строки V5:")
        for l in вывод.splitlines():
            if any(k in l for k in ("FAIL", "ВНИМАНИЕ", "не совпал", "получено", "sha256",
                                    "не удалось", "отработал", "ИТОГ", "проблемных",
                                    "[2b/4]", "[2c/4]", "[3/4]", "[4/4]", "Проверка поставки",
                                    "Приёмка", "установщик вернул")):
                print("     ", l[:170])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
