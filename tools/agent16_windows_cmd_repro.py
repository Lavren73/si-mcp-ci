#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Точный диагноз падения update-D-MCP.cmd на Windows (наряд #1026, №16).

Факт (windows-latest): валидный-hash путь → rc=255 и сообщение cmd
«. was unexpected at this time.» сразу после echo «[2b/4] Проверка p2-сайта».

Уже исключено отдельными репро:
  · строка 235 (for /f с python-однострочником) в изоляции не ломается;
  · блок «if not defined SITE ( … )» в изоляции не ломается;
  · кириллица в пути и кодовая страница не при чём (ASCII-путь ведёт себя так же).

Остаётся проверить ЦЕЛЫЙ .cmd: cmd разбирает файл построчно, и ошибка может
возникнуть на строке, которую видно только в полном контексте (плюс
взаимодействие со строками выше/ниже).

Метод: копия .cmd во временный каталог, первая строка меняется с
«@echo off» на «@echo on» — cmd печатает каждую выполненную строку, и мы
видим ТОЧНУЮ строку, на которой разбор сломался. Файл не правится в репозитории:
правится только копия во временном каталоге, и сравнение строк показывается.

Дополнительно печатаются файлы, созданные updater'ом в песочнице профиля
(HOME/APPDATA/LOCALAPPDATA) — это проверка требования «updater не пишет в профиль EDT».
"""
from __future__ import annotations

import base64
import hashlib
import io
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


def запустить(cmd: str, cwd: Path, окружение: dict[str, str]) -> tuple[int, str]:
    # stdin = «д»: .cmd спрашивает подтверждение владельца и без ответа
    # останавливается на шаге [1/4], не доходя до [2b/4].
    p = subprocess.run(f"cmd.exe /d /c {cmd}", text=True, encoding="utf-8",
                       errors="replace", input="д\r\n",
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       timeout=180, check=False, cwd=str(cwd), env=окружение)
    return p.returncode, p.stdout


def main() -> int:
    if sys.platform != "win32":
        raise SystemExit("диагноз требует Windows")
    байты = UPDATER.read_bytes()
    текст = байты.decode("utf-8", errors="replace")
    строки = текст.splitlines()
    print(f"ИСХОДНИК: {UPDATER} ({len(строки)} строк)")
    print("Первая строка:", repr(строки[0]))
    print()

    with tempfile.TemporaryDirectory(prefix="si16-diag-") as td:
        tmp = Path(td)
        sandbox = tmp / "profile-sandbox"
        for d in ("home", "appdata", "localappdata"):
            (sandbox / d).mkdir(parents=True, exist_ok=True)

        # копия .cmd с echo on — правка только во временном каталоге
        # ВАЖНО: копия БАЙТ-В-БАЙТ (кодировка и CRLF), меняем только первую строку.
        # Перезапись через write_text ломала кириллицу и переносы — cmd начинал
        # выполнять куски русских комментариев как команды.
        копия = tmp / "update-D-MCP.cmd"
        копия.write_bytes(байты.replace(b"@echo off", b"@echo on", 1))
        print(f"КОПИЯ С echo on: {копия} (первая строка: {копия.read_bytes().split(b'\r\n')[0]!r})")
        print()

        # mock-установщик и p2-сайт
        payload = io.BytesIO()
        with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_STORED) as zf:
            info = zipfile.ZipInfo("fixture.txt", date_time=(2020, 1, 1, 0, 0, 0))
            zf.writestr(info, b"safe fake p2 site")
        site_bytes = payload.getvalue()
        site_sha = hashlib.sha256(site_bytes).hexdigest()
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
        root_dir.mkdir()
        (root_dir / "si-agent").mkdir()
        (root_dir / "si-edt").mkdir()
        (root_dir / "bundles.info.bak-20261125").write_text("retain", encoding="utf-8")

        env = dict(**{k: v for k, v in __import__("os").environ.items()})
        env["HOME"] = str(sandbox / "home")
        env["USERPROFILE"] = str(sandbox / "home")
        env["APPDATA"] = str(sandbox / "appdata")
        env["LOCALAPPDATA"] = str(sandbox / "localappdata")

        cmd = (f'call "{копия}" "{root_dir}" "{installer}" {installer_sha}')
        код, вывод = запустить(cmd, tmp, env)
        print("=== ПОЛНЫЙ ВЫВОД (.cmd с echo on) ===")
        print(вывод)
        print("=== rc =", код, "===")
        print()

        # на какой строке .cmd остановился: ищем последнюю напечатанную строку .cmd
        строки_источника = [s.strip() for s in строки]
        позиция = None
        for i, l in enumerate(вывод.splitlines()):
            t = l.strip()
            if t.startswith("C:\\") or t.startswith("D:\\") or t.startswith("'") or t.startswith("`"):
                continue
            for j, s in enumerate(строки_источника):
                if s and t.startswith(s[:60]) and len(s) > 20:
                    позиция = j + 1
                    break
        print(f"ПОСЛЕДНЯЯ УЗНАВАЕМАЯ СТРОКА .cmd: №{позиция}")
        if позиция:
            for k in range(max(0, позиция - 4), min(len(строки_источника), позиция + 2)):
                маркер = ">>" if k + 1 == позиция else "  "
                print(f" {маркер} {k+1:4} {строки_источника[k][:170]}")

        print()
        новые = []
        for база in ("appdata", "localappdata", "home"):
            корень = sandbox / база
            if корень.exists():
                новые.extend(str(p.relative_to(sandbox)) for p in корень.rglob("*") if p.is_file())
        print("ФАЙЛЫ В ПЕСОЧНИЦЕ ПРОФИЛЯ (updater не должен их создавать):")
        for n in новые:
            print("   ", n)
        if not новые:
            print("    (пусто — профиль не тронут)")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
