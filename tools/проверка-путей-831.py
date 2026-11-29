#!/usr/bin/env python3
"""Harness наряда #831: пустой дефолт tools-гейта (agent11-tools-tests.yml).

Дефект, который закрывает наряд, измерен на живой голове SI-MCP:

    $ python3 -m pytest -q tests/test_pre_push_root.py tests/test_skd_tools.py
    ERROR: file or directory not found: tests/test_pre_push_root.py
    no tests ran in 0.00s
    rc=4

pytest с несуществующим путём выходит кодом 4 и НЕ запускает остальные пути
списка. Старый шаг гейта гонял весь список одной командой, поэтому один
отсутствующий путь маскировал ВСЕ остальные проверки: шаг выглядел
«проверенным», а на деле не выполнил ни одного теста.

Harness берёт РЕАЛЬНЫЕ тела шагов из workflow-файла (без PyYAML в основной
логике — парсер по отступам) и исполняет их так же, как Linux-раннер:
``bash -e <script>``. Python в песочнице — настоящий, pytest — настоящий,
дерево тестов — настоящее, поэтому коды возврата настоящие.

Сценарии (каждый исполняет реальное тело шага):

  preflight/пустой список
      TESTS="" — шаг обязан отвергнуть список ДО запуска (код 1,
      «TESTS_EMPTY»), а не прогнать «ничего» и остаться зелёным.

  preflight/нет пути
      TESTS содержит несуществующий путь — шаг обязан отвергнуть список
      (код 1, «TESTS_MISSING») и НЕ запускать pytest вовсе.

  green/смешанный список
      несуществующий путь + существующий тест — шаг обязан выполнить
      существующий тест (в выводе есть «passed») и завершиться красным
      (код 1), а код 4 не должен превращаться в «тест не выполнялся».

  green/только существующие
      все пути на месте — шаг зелёный (код 0), «HEAD_EXIT=0».

  red/нет пути
      шаг 4 (RED на базе) с несуществующим путём: код 4 больше не считается
      «красным» — шаг обязан быть красным с «BASE НЕ ПРОВЕРЕН», а не зелёным.

Самоконтроль (не-вакуумность): на ДОРЕФОРМЕННОМ теле шага (список одной
командой, без проверки путей) те же сценарии обязаны вести себя как раньше:
«green/смешанный список» — код 4 и «no tests ran», ни одного выполненного
теста. Если бы и старое тело давало «passed», проверка ничего бы не
различала.

Syntax checks: ``yaml.safe_load`` workflow-файла (если PyYAML есть) и
``bash -n`` изменённых блоков.

Usage:  python3 tools/проверка-путей-831.py [--verbose]
Exit code: 0 when every scenario matches its expectation, 1 otherwise.
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO / ".github" / "workflows"
TOOLS_WORKFLOW = "agent11-tools-tests.yml"

STEP_PREFLIGHT = "2б. Список путей — проверка ДО запуска"
STEP_GREEN = "3. GREEN на голове"
STEP_RED = "4. RED на базе (тот же тест, инструмент из базы)"

ИЗМЕНЁННЫЕ_БЛОКИ = (
    (TOOLS_WORKFLOW, STEP_PREFLIGHT),
    (TOOLS_WORKFLOW, STEP_GREEN),
    (TOOLS_WORKFLOW, STEP_RED),
)

# Дореформенное тело шага 3: весь список одной командой, без проверки путей.
# Ровно то, что было в agent11-tools-tests.yml до наряда #831 (шаг 3).
СТАРОЕ_ТЕЛО_ШАГА_3 = """\
set +e -uo pipefail
cd "$RUNNER_TEMP/src"
"$RUNNER_TEMP/venv/bin/python" -m pytest -q -rA --tb=short -p no:cacheprovider $TESTS 2>&1 | tail -20
code=${PIPESTATUS[0]}
echo "HEAD_EXIT=$code"
exit "$code"
"""


# --------------------------------------------------------------------------
# extraction of the real step bodies (no PyYAML needed)
# --------------------------------------------------------------------------

def _снять_отступ(строки):
    """Strip the block indentation, exactly as the YAML block scalar does."""
    значимые = [с for с in строки if с.strip()]
    if not значимые:
        return ""
    отступ = min(len(с) - len(с.lstrip()) for с in значимые)
    return "\n".join(с[отступ:] if с.strip() else "" for с in строки).strip("\n") + "\n"


def _шаги_из_текста(текст):
    """{имя шага: тело run:} — парсер по отступам."""
    шаги = {}
    строки = текст.split("\n")
    i = 0
    while i < len(строки):
        совп = re.match(r"^(\s*)- name:\s*(.+?)\s*$", строки[i])
        if not совп:
            i += 1
            continue
        имя = совп.group(2).strip().strip("'\"")
        отступ = len(совп.group(1))
        j = i + 1
        while j < len(строки):
            стр = строки[j]
            if стр.strip() and (len(стр) - len(стр.lstrip())) <= отступ \
                    and not стр.lstrip().startswith("#"):
                break
            блок = re.match(r"^(\s*)run:\s*\|[-+]?\s*$", стр)
            if блок:
                отступ_блока = len(блок.group(1))
                тело = []
                j += 1
                while j < len(строки):
                    следующая = строки[j]
                    if следующая.strip():
                        отступ_строки = len(следующая) - len(следующая.lstrip())
                        if отступ_строки <= отступ_блока:
                            break
                    тело.append(следующая)
                    j += 1
                шаги[имя] = _снять_отступ(тело)
                continue
            j += 1
        i = j
    return шаги


def _шаги_из_yaml(текст):
    """{имя шага: тело run:} через yaml.safe_load."""
    import yaml

    данные = yaml.safe_load(текст)
    шаги = {}
    for job in (данные.get("jobs") or {}).values():
        for step in job.get("steps") or []:
            имя = (step.get("name") or "").strip()
            тело = step.get("run")
            if имя and isinstance(тело, str):
                шаги[имя] = тело
    return шаги


def шаги_из_файла(имя_файла):
    """Real bodies of the steps of a workflow file.

    The text parser is the primary path: it needs no third-party module, so
    the harness runs anywhere Python and bash exist. PyYAML is used only as a
    cross-check (see ``сверка_парсеров``) — the public repository keeps
    ``tools/*.py`` free of PyYAML.
    """
    текст = (WORKFLOWS / имя_файла).read_text(encoding="utf-8")
    return _шаги_из_текста(текст)


def сверка_парсеров():
    """The text parser must give exactly what yaml.safe_load gives."""
    результаты = []
    try:
        import yaml
    except ImportError:
        результаты.append(("сверка парсеров (нужен PyYAML)", False,
                            ["PyYAML недоступен — сверка не выполнена"], ""))
        return результаты
    текст = (WORKFLOWS / TOOLS_WORKFLOW).read_text(encoding="utf-8")
    по_yaml = _шаги_из_yaml(текст)
    по_тексту = _шаги_из_текста(текст)
    расхождения = []
    if set(по_yaml) != set(по_тексту):
        расхождения.append("набор шагов различается: yaml=%d, текст=%d"
                            % (len(по_yaml), len(по_тексту)))
    for имя in sorted(set(по_yaml) & set(по_тексту)):
        if по_yaml[имя] != по_тексту[имя]:
            расхождения.append("тело шага %r различается" % (имя[:40],))
    результаты.append(("сверка парсеров %s" % TOOLS_WORKFLOW, not расхождения,
                        расхождения, ""))
    return результаты


# --------------------------------------------------------------------------
# sandbox
# --------------------------------------------------------------------------

def _запустить(тело, env, cwd):
    """Run the step body the way the Linux runner runs it: bash -e <script>."""
    with tempfile.TemporaryDirectory(prefix="шаг-") as tmp:
        скрипт = Path(tmp) / "step.sh"
        скрипт.write_text(тело, encoding="utf-8")
        proc = subprocess.run(
            ["bash", "-e", str(скрипт)],
            cwd=str(cwd), env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
    return proc.returncode, proc.stdout.decode("utf-8", "replace")


def _песочница(тесты, существующие=()):
    """Tree with a real git repo, a real venv-ish python and real test files.

    The python is the real interpreter (pytest is installed in it), so the
    exit codes of pytest are the real ones: 4 for a missing path, 0 for a
    passing test.

    The sandbox python is a WRAPPER that execs the running interpreter, not
    a symlink: a symlink loses the virtualenv (the interpreter resolves its
    own path and looks for ``pyvenv.cfg`` next to it), so on a runner where
    pytest lives only inside the venv, ``python -m pytest`` would fail with
    "No module named pytest" and every scenario would collapse.
    """
    корень = Path(tempfile.mkdtemp(prefix="гейт831-"))
    rt = корень / "rt"
    src = rt / "src"
    src.mkdir(parents=True)
    env = dict(os.environ)
    env["RUNNER_TEMP"] = str(rt)
    env["HOME"] = str(корень / "home")
    (корень / "home").mkdir(parents=True, exist_ok=True)
    # «venv» → настоящий интерпретатор с настоящим pytest (через exec, не symlink)
    venv_bin = rt / "venv" / "bin"
    venv_bin.mkdir(parents=True)
    python = venv_bin / "python"
    python.write_text(
        '#!/bin/sh\nexec "%s" "$@"\n' % os.path.abspath(sys.executable),
        encoding="utf-8")
    python.chmod(0o755)
    for имя, содержимое in тесты.items():
        путь = src / имя
        путь.parent.mkdir(parents=True, exist_ok=True)
        путь.write_text(содержимое, encoding="utf-8")
    # настоящий git-репозиторий: шаг preflight печатает `git ls-files` для
    # отсутствующих путей — в реальном workflow это дерево SI-MCP, здесь то же
    _git(src, "init", "-q", ".")
    _git(src, "add", "-A")
    return корень, env, src, существующие


def _проверить_песочницу():
    """The sandbox python must really have pytest — otherwise the scenarios
    would measure «pytest не установлен», а не поведение гейта."""
    корень, env, src, _ = _песочница({})
    try:
        proc = subprocess.run(
            [str(rt_python(корень)), "-c", "import pytest; print(pytest.__version__)"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        вывод = proc.stdout.decode("utf-8", "replace").strip()
        if proc.returncode != 0:
            return False, "в песочнице нет pytest: %s" % вывод
        return True, "pytest в песочнице: %s" % вывод
    finally:
        subprocess.run(["rm", "-rf", str(корень)], check=False)


def rt_python(корень):
    return корень / "rt" / "venv" / "bin" / "python"


ТЕСТ_ПРОХОДИТ = """\
def test_ok():
    assert True
"""


# --------------------------------------------------------------------------
# scenarios
# --------------------------------------------------------------------------

def _сценарий_preflight(тело, tests_list, с_существующими=True):
    """Step 2б: the list is checked BEFORE pytest runs."""
    корень, env, src, _ = _песочница({"tests/test_ok.py": ТЕСТ_ПРОХОДИТ})
    env["TESTS"] = tests_list
    try:
        return _запустить(тело, env, корень)
    finally:
        subprocess.run(["rm", "-rf", str(корень)], check=False)


def _сценарий_green(тело, tests_list):
    """Step 3: every path is run on its own; the real test must really run."""
    корень, env, src, _ = _песочница({"tests/test_ok.py": ТЕСТ_ПРОХОДИТ})
    env["TESTS"] = tests_list
    try:
        return _запустить(тело, env, корень)
    finally:
        subprocess.run(["rm", "-rf", str(корень)], check=False)


def _сценарий_red(тело, tests_list):
    """Step 4: RED на базе — the tool of the base commit is used."""
    корень, env, src, _ = _песочница({"tests/test_ok.py": ТЕСТ_ПРОХОДИТ})
    env["TESTS"] = tests_list
    env["BASE_SHA"] = "HEAD"
    env["TOOL"] = "tools/проверить-перед-пушем.py"
    # настоящий git-репозиторий с инструментом в базовом коммите
    (src / "tools").mkdir(parents=True, exist_ok=True)
    (src / "tools" / "проверить-перед-пушем.py").write_text(
        "import sys\nsys.exit(0)\n", encoding="utf-8")
    _git(src, "add", "-A")
    _git(src, "commit", "-qm", "base")
    try:
        return _запустить(тело, env, корень)
    finally:
        subprocess.run(["rm", "-rf", str(корень)], check=False)


def _git(каталог, *args):
    subprocess.run(["git", "-C", str(каталог), "-c", "user.name=harness",
                    "-c", "user.email=harness@example.invalid", *args],
                   check=True, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)


def _проверки(код, вывод, ожидаемый_код, обязательные_строки, запрещённые=()):
    """-> (ok, список расхождений)"""
    расхождения = []
    if код != ожидаемый_код:
        расхождения.append("код шага %s, ожидался %s" % (код, ожидаемый_код))
    for строка in обязательные_строки:
        if строка not in вывод:
            расхождения.append("в выводе нет %r" % строка)
    for строка in запрещённые:
        if строка in вывод:
            расхождения.append("в выводе НЕ должно быть %r" % строка)
    return (not расхождения), расхождения


def сценарии():
    """-> список (имя, ok, расхождения, вывод)."""
    tools = шаги_из_файла(TOOLS_WORKFLOW)
    for имя in (STEP_PREFLIGHT, STEP_GREEN, STEP_RED):
        if имя not in tools:
            raise SystemExit("шаг %r не найден в workflow" % (имя,))
    preflight = tools[STEP_PREFLIGHT]
    green = tools[STEP_GREEN]
    red = tools[STEP_RED]
    результаты = []

    # --- preflight: пустой список ---
    код, вывод = _сценарий_preflight(preflight, "")
    ok, расхождения = _проверки(код, вывод, 1, ["TESTS_EMPTY"], ["passed"])
    результаты.append(("#831 preflight/пустой список отвергнут", ok, расхождения, вывод))

    # --- preflight: несуществующий путь ---
    код, вывод = _сценарий_preflight(preflight, "tests/test_нет_такого.py")
    ok, расхождения = _проверки(код, вывод, 1, ["TESTS_MISSING"])
    результаты.append(("#831 preflight/нет пути отвергнут", ok, расхождения, вывод))

    # --- preflight: существующий путь проходит ---
    код, вывод = _сценарий_preflight(preflight, "tests/test_ok.py")
    ok, расхождения = _проверки(код, вывод, 0, ["TESTS_OK"])
    результаты.append(("#831 preflight/существующий путь принят", ok, расхождения, вывод))

    # --- green: смешанный список (нет пути + настоящий тест) ---
    код, вывод = _сценарий_green(green, "tests/test_нет_такого.py tests/test_ok.py")
    ok, расхождения = _проверки(
        код, вывод, 1,
        ["TEST_EXIT[tests/test_ok.py]=0", "passed", "TESTS_MISSING=tests/test_нет_такого.py"],
        ["no tests ran"])
    результаты.append(("#831 green/смешанный: настоящий тест выполнен, шаг красный",
                        ok, расхождения, вывод))

    # --- green: только существующие пути ---
    код, вывод = _сценарий_green(green, "tests/test_ok.py")
    ok, расхождения = _проверки(код, вывод, 0, ["HEAD_EXIT=0", "passed"])
    результаты.append(("#831 green/все пути на месте — зелёный", ok, расхождения, вывод))

    # --- red: код 4 больше не «красный» ---
    код, вывод = _сценарий_red(red, "tests/test_нет_такого.py")
    ok, расхождения = _проверки(код, вывод, 1, ["BASE НЕ ПРОВЕРЕН"])
    результаты.append(("#831 red/нет пути — шаг красный, а не «красный тест»",
                        ok, расхождения, вывод))

    return результаты


def самоконтроль():
    """Non-vacuity check: the OLD body must behave exactly as measured live.

    On the pre-reform body (one pytest call for the whole list) the mixed
    list gives rc=4 and «no tests ran» — the real test is NOT executed.
    If the new body did not change that, the scenarios would prove nothing.
    """
    результаты = []

    код, вывод = _сценарий_green(СТАРОЕ_ТЕЛО_ШАГА_3, "tests/test_нет_такого.py tests/test_ok.py")
    расхождения = []
    if код != 4:
        расхождения.append("код шага %s, ожидался 4" % код)
    if "no tests ran" not in вывод:
        расхождения.append("в выводе нет 'no tests ran'")
    if "passed" in вывод:
        расхождения.append("старый шаг выполнил настоящий тест — а должен был замаскировать его")
    результаты.append(("самоконтроль: старое тело — rc=4 и ни одного выполненного теста",
                        not расхождения, расхождения, вывод))
    return результаты


def синтаксис():
    """yaml.safe_load of the workflow and bash -n of the changed blocks."""
    результаты = []
    путь = WORKFLOWS / TOOLS_WORKFLOW
    текст = путь.read_text(encoding="utf-8")
    try:
        import yaml
    except ImportError:
        результаты.append(("yaml.safe_load %s" % TOOLS_WORKFLOW, False,
                            ["PyYAML недоступен (pip install pyyaml) — критерий "
                             "приёмки «yaml.safe_load» не проверен"], ""))
    else:
        try:
            yaml.safe_load(текст)
            ok, детали = True, []
        except Exception as exc:  # noqa: BLE001 - причина уходит в отчёт
            ok, детали = False, ["yaml.safe_load: %s" % exc]
        результаты.append(("yaml.safe_load %s" % TOOLS_WORKFLOW, ok, детали, ""))

    for имя_файла, имя_шага in ИЗМЕНЁННЫЕ_БЛОКИ:
        тело = шаги_из_файла(имя_файла).get(имя_шага)
        if тело is None:
            результаты.append(("bash -n %s :: %s" % (имя_файла, имя_шага), False,
                                ["шаг не найден"], ""))
            continue
        with tempfile.TemporaryDirectory(prefix="bash-n-") as tmp:
            скрипт = Path(tmp) / "step.sh"
            скрипт.write_text(тело, encoding="utf-8")
            proc = subprocess.run(["bash", "-n", str(скрипт)],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        ok = proc.returncode == 0
        детали = [] if ok else [proc.stdout.decode("utf-8", "replace")]
        результаты.append(("bash -n %s :: %s" % (имя_файла, имя_шага), ok, детали, ""))
    return результаты


def main():
    парсер = argparse.ArgumentParser(description="Harness наряда #831")
    парсер.add_argument("--verbose", action="store_true",
                        help="печатать вывод каждого шага")
    арг = парсер.parse_args()

    print("Harness #831 — реальные тела шагов из %s" % WORKFLOWS.relative_to(REPO))
    print("=" * 78)
    ок, детали = _проверить_песочницу()
    песочница = [("песочница: pytest доступен", ок, [] if ок else [детали], детали)]
    всё = песочница + сценарии() + самоконтроль() + синтаксис() + сверка_парсеров()
    for имя, ok, расхождения, вывод in всё:
        print("%-4s %s" % ("OK" if ok else "FAIL", имя))
        for деталь in расхождения:
            print("       - %s" % деталь)
        if арг.verbose and вывод:
            for строка in вывод.splitlines():
                print("       | %s" % строка)
    failed = [имя for имя, ok, _, _ in всё if not ok]
    print("=" * 78)
    print("итого: %d проверок, провалено: %d" % (len(всё), len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
