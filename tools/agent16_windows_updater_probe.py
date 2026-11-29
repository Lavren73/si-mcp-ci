#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Диагностический зонд для Windows-части PR #809 (наряд #1026, исполнитель №16).

Задача зонда — НЕ заменить тест из PR #809, а изолировать причину его падения
на настоящем windows-latest и проверить четыре свойства updater'а из комментария
№11 в наряде #1026:

  1. неверный SHA обязан остановиться ДО перемещений/удалений (fail-closed);
  2. валидный hash запускает сценарий (rc=0, «ИТОГ: поставка обновлена»);
  3. bundles.info.bak-20261125 не удаляется;
  4. updater не пишет в профиль EDT.

Зонд принимает путь к .cmd первым аргументом и запускает его в отдельной
cmd-сессии. Профили HOME/APPDATA/LOCALAPPDATA уводятся в песочницу, чтобы
проверить свойство 4 наблюдением, а не утверждением.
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

# На windows-latest stdout Python по умолчанию cp1252: кириллица в путях
# вызывает UnicodeEncodeError. Принудительно UTF-8 с заменой непечатаемых.
for поток in (sys.stdout, sys.stderr):
    try:
        поток.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

UPDATER = Path(sys.argv[1]).resolve()
SANDBOX = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None
CHCP = sys.argv[3] if len(sys.argv) > 3 else ""   # "", "65001" — кодовая страница сессии

ИТОГ: list[tuple[str, bool, str]] = []


def записать(имя: str, ок: bool, подробно: str) -> None:
    ИТОГ.append((имя, ок, подробно))
    print(f"{'PASS' if ок else 'FAIL'} {имя} — {подробно}", flush=True)


def команда(root: Path, installer: Path, sha: str) -> str:
    return "call " + " ".join(f'"{p}"' for p in (UPDATER, root, installer, sha))


def запустить(root: Path, installer: Path, sha: str) -> subprocess.CompletedProcess[str]:
    cmd = команда(root, installer, sha)
    if CHCP:
        cmd = f"chcp {CHCP} >nul & {cmd}"
    # ВАЖНО: строка целиком, а не список аргументов.
    # subprocess со списком применяет экранирование MS CRT (list2cmdline):
    # внутренние кавычки получают обратный слэш, и cmd.exe перестаёт находить
    # .cmd (воспроизведено на windows-latest, run 46273953137, PR #809-тест).
    return subprocess.run(
        f"cmd.exe /d /c {cmd}",
        input="д\r\n",
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=120,
        check=False,
        cwd=str(UPDATER.parent),
        env=env_песочницы(),
    )


def env_песочницы() -> dict[str, str]:
    env = dict(os.environ)
    if SANDBOX:
        env["HOME"] = str(SANDBOX / "home")
        env["USERPROFILE"] = str(SANDBOX / "home")
        env["APPDATA"] = str(SANDBOX / "appdata")
        env["LOCALAPPDATA"] = str(SANDBOX / "localappdata")
    return env


def main() -> int:
    if os.name != "nt":
        raise SystemExit("зонд требует Windows (cmd.exe)")
    if not UPDATER.is_file():
        raise SystemExit(f"updater не найден: {UPDATER}")
    print(f"UPDATER={UPDATER}")
    print(f"CHCP_ARG={CHCP or '(кодовая страница по умолчанию)'}")
    print(f"SANDBOX={SANDBOX}")

    with tempfile.TemporaryDirectory(prefix="si16-win-probe-") as td:
        tmp = Path(td)
        # payload — детерминированный zip, как в тесте PR #809
        payload = io.BytesIO()
        with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_STORED) as zf:
            info = zipfile.ZipInfo("fixture.txt", date_time=(2020, 1, 1, 0, 0, 0))
            zf.writestr(info, b"safe fake p2 site")
        site_bytes = payload.getvalue()
        site_sha = hashlib.sha256(site_bytes).hexdigest()
        site_b64 = base64.b64encode(site_bytes).decode("ascii")
        installer = tmp / "mock installer.py"
        installer.write_text(
            textwrap.dedent(
                f'''\
                import base64, pathlib, sys
                # "SI-EDT-update-site-smoke.zip": "{site_sha}"
                root = pathlib.Path(sys.argv[sys.argv.index("--dir") + 1])
                client = root / "si-agent"
                client.mkdir(parents=True, exist_ok=True)
                (root / "SI-EDT-update-site-smoke.zip").write_bytes(base64.b64decode("{site_b64}"))
                (client / "проверка-поставки.py").write_text("raise SystemExit(0)\\n", encoding="utf-8")
                (client / "приёмка-windows.py").write_text("raise SystemExit(0)\\n", encoding="utf-8")
                '''
            ),
            encoding="utf-8",
        )
        installer_sha = hashlib.sha256(installer.read_bytes()).hexdigest()

        # --- 1. неверный SHA: обязана остановиться до перемещений/удалений ---
        neg = tmp / "negative root"
        neg.mkdir()
        sentinel = neg / "keep-me.txt"
        sentinel.write_text("untouched", encoding="utf-8")
        bad = запустить(neg, installer, "0" * 64)
        print(f"--- неверный SHA, rc={bad.returncode} ---")
        print(bad.stdout[-2000:])
        остановился = bad.returncode != 0
        совпало_сообщение = "sha256 не совпал" in bad.stdout
        записать("wrong_hash_fail_closed",
                 остановился and совпало_сообщение,
                 f"rc={bad.returncode}, 'sha256 не совпал' в выводе={совпало_сообщение}")
        записать("wrong_hash_no_mutation",
                 sentinel.exists() and sentinel.read_text(encoding="utf-8") == "untouched",
                 "файл-приманка в корне не тронут")

        # --- 2-3. валидный hash: сценарий идёт, бэкап EDT сохраняется ---
        root = tmp / "isolated install root"
        root.mkdir()
        (root / "si-agent").mkdir()
        (root / "si-agent" / "old-marker.txt").write_text("old", encoding="utf-8")
        (root / "si-edt").mkdir()
        (root / "si-edt" / "old-edt-marker.txt").write_text("old edt", encoding="utf-8")
        backup = root / "bundles.info.bak-20261125"
        backup.write_text("retain", encoding="utf-8")
        good = запустить(root, installer, installer_sha)
        print(f"--- валидный SHA, rc={good.returncode} ---")
        print(good.stdout[-3000:])
        записать("valid_hash_runs", good.returncode == 0, f"rc={good.returncode}")
        записать("valid_hash_success_marker",
                 "ИТОГ: поставка обновлена" in good.stdout,
                 "маркер «ИТОГ: поставка обновлена» в выводе")
        записать("edt_backup_retained",
                 backup.exists() and backup.read_text(encoding="utf-8") == "retain",
                 "bundles.info.bak-20261125 на месте")
        записать("site_digest_written",
                 (root / "SI-EDT-update-site-smoke.zip").is_file(),
                 "p2-сайт оставлен в корне")
        бэкапы = list(root.glob("_назад-*"))
        записать("old_client_moved_to_backup",
                 bool(бэкапы) and (бэкапы[0] / "si-agent" / "old-marker.txt").is_file(),
                 "прежний клиент перемещён в датированный бэкап")

        # --- 4. профиль EDT не пишется: в песочнице не должно быть ничего нового ---
        if SANDBOX:
            новые = []
            for база in ("appdata", "localappdata", "home"):
                корень = SANDBOX / база
                if корень.exists():
                    новые.extend(str(p.relative_to(SANDBOX)) for p in корень.rglob("*") if p.is_file())
            записать("edt_profile_untouched", not новые,
                     f"в песочнице профиля не появилось ни одного файла (найдено {len(новые)})")

    bad_итогов = [n for n, ок, _ in ИТОГ if not ок]
    print(f"ИТОГ_ПРОВЕРОК={len(ИТОГ)} ПРОВАЛОВ={len(bad_итогов)}")
    for n in bad_итогов:
        print(f"НЕ ПРОЙДЕНО: {n}")
    return 1 if bad_итогов else 0


if __name__ == "__main__":
    raise SystemExit(main())
