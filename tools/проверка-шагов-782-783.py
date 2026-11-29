#!/usr/bin/env python3
"""Controlled harness for the empty-gate findings #782 and #783.

Both findings are about the same defect: a check prints its return code, but the
step keeps its green status. The fix is judged here by CONTROL FLOW, not by a
synthetic "Actions run": the harness takes the REAL ``run:`` body out of the
workflow file, executes it the way the Linux runner executes it
(``bash -e <script>``) in an isolated sandbox, and checks the exit code of the
step itself.

Scenarios (each of them runs a real step body):

  hosted-verify / step 5 "Focused-тесты клиента"
      failing pytest -> the step is red and keeps FOCUSED_EXIT + the log tail;
      passing pytest -> the step is green.

  hosted-verify / step 6 "Полный client/tests с JUnit XML"
      failing pytest -> the step is red and keeps CLIENT_EXIT, the log tail and
      the JUnit diagnostics (failures / errors / names of the failed tests);
      passing pytest -> the step is green.

  tools-tests / step 5 "Сам инструмент в git worktree"
      the tool fails with an unexpected error -> the step is red;
      the expected refusal "Это не корень репозитория" -> the step stays red;
      the tool succeeds -> the step is green.

Syntax checks of the acceptance criteria: ``yaml.safe_load`` of both workflow
files and ``bash -n`` of the changed blocks.

Usage:  python3 tools/проверка-шагов-782-783.py [--verbose]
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

HOSTED_WORKFLOW = "agent11-si-mcp-hosted-verify.yml"
TOOLS_WORKFLOW = "agent11-tools-tests.yml"

STEP_FOCUSED = "5. Focused-тесты клиента"
STEP_CLIENT = "6. Полный client/tests с JUnit XML"
STEP_WORKTREE = "5. Сам инструмент в git worktree (живой сценарий F-11)"

TOOL_REFUSAL = "Это не корень репозитория"

# Только изменённые нарядами блоки: в остальных шагах есть ${{ ... }} -
# это выражения GitHub, а не bash, и `bash -n` на них ругается зря.
ИЗМЕНЁННЫЕ_БЛОКИ = (
    (HOSTED_WORKFLOW, STEP_FOCUSED),
    (HOSTED_WORKFLOW, STEP_CLIENT),
    (TOOLS_WORKFLOW, STEP_WORKTREE),
)


# --------------------------------------------------------------------------
# extraction of the real step bodies
# --------------------------------------------------------------------------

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


def _снять_отступ(строки):
    """Strip the block indentation, exactly as the YAML block scalar does."""
    значащие = [с for с in строки if с.strip()]
    if not значащие:
        return ""
    отступ = min(len(с) - len(с.lstrip()) for с in значащие)
    return "\n".join(с[отступ:] if с.strip() else "" for с in строки).strip("\n") + "\n"


def _шаги_из_текста(текст):
    """Fallback without PyYAML: the same bodies, parsed by indentation."""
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
    """The text parser must give exactly what yaml.safe_load gives.

    Two independent readings of the same file have to agree byte for byte —
    otherwise the harness would be checking its own parser, not the workflow.
    """
    результаты = []
    try:
        import yaml
    except ImportError:
        результаты.append(("сверка парсеров (нужен PyYAML)", False,
                            ["PyYAML недоступен — сверка не выполнена"], ""))
        return результаты
    # PyYAML есть — сверка обязательна: она доказывает, что harness читает
    # тело шага так же, как это делает сам Actions.
    for имя_файла in (HOSTED_WORKFLOW, TOOLS_WORKFLOW):
        текст = (WORKFLOWS / имя_файла).read_text(encoding="utf-8")
        по_yaml = _шаги_из_yaml(текст)
        по_тексту = _шаги_из_текста(текст)
        расхождения = []
        if set(по_yaml) != set(по_тексту):
            расхождения.append("набор шагов различается: yaml=%d, текст=%d"
                                % (len(по_yaml), len(по_тексту)))
        for имя in sorted(set(по_yaml) & set(по_тексту)):
            if по_yaml[имя] != по_тексту[имя]:
                расхождения.append("тело шага %r различается" % (имя[:40],))
        результаты.append(("сверка парсеров %s" % имя_файла, not расхождения,
                            расхождения, ""))
    return результаты


# --------------------------------------------------------------------------
# sandbox
# --------------------------------------------------------------------------

def _junit_xml(падение):
    """The junit-xml pytest would write for the scenario."""
    if падение:
        second = ('<testcase classname="tests.test_x" name="test_y">'
                  '<failure message="boom"/></testcase>')
        failures = 1
    else:
        second = '<testcase classname="tests.test_x" name="test_y"/>'
        failures = 0
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<testsuites><testsuite name="t" tests="2" failures="%d" errors="0" '
        'skipped="0" time="0.1">'
        '<testcase classname="tests.test_x" name="test_a"/>%s'
        '</testsuite></testsuites>\n' % (failures, second)
    )


def _заглушка_pytest(режим):
    """A python that behaves like the venv python of the workflow.

    It fakes ``-m pytest``: writes the junit-xml the step parses and returns
    the code of the scenario. Any other invocation is delegated to the real
    python3, so the JUnit parsing of the step runs for real.
    """
    xml = _junit_xml(режим == "fail")
    if режим == "fail":
        вывод = "FAILED tests/test_x.py::test_y - AssertionError: boom"
        код = 1
    else:
        вывод = "2 passed in 0.01s"
        код = 0
    return (
        "#!/usr/bin/env bash\n"
        "# Заглушка pytest для harness #782: пишет тот же junit-xml, что и pytest.\n"
        'if [ "$1" = "-m" ] && [ "$2" = "pytest" ]; then\n'
        '  out=""\n'
        '  for a in "$@"; do case "$a" in --junitxml=*) out="${a#--junitxml=}";; esac; done\n'
        '  if [ -n "$out" ]; then\n'
        '    mkdir -p "$(dirname "$out")"\n'
        "    cat > \"$out\" <<'XML'\n"
        "%s"
        "XML\n"
        "  fi\n"
        "  echo %s\n"
        "  exit %d\n"
        "fi\n"
        'exec python3 "$@"\n' % (xml, вывод, код)
    )


def _инструмент(режим):
    """The tool of the private repository, faked for the scenarios of #783."""
    if режим == "refusal":
        поток, код, текст = "stderr", 3, TOOL_REFUSAL + ": .git рядом не найден\n"
    elif режим == "error":
        поток, код, текст = "stderr", 1, (
            "Traceback (most recent call last):\n"
            "  RuntimeError: сломалось иначе\n")
    else:
        поток, код, текст = "stdout", 0, "ИТОГ: всё зелёное — можно пушить\n"
    return (
        "#!/usr/bin/env python3\n"
        "import sys\n"
        "sys.%s.write(%r)\n"
        "sys.exit(%d)\n" % (поток, текст, код)
    )


def _окружение(корень, **переменные):
    env = dict(os.environ)
    rt = Path(корень) / "rt"
    rt.mkdir(parents=True, exist_ok=True)
    home = Path(корень) / "home"
    home.mkdir(parents=True, exist_ok=True)
    env["RUNNER_TEMP"] = str(rt)
    env["HOME"] = str(home)
    env.update(переменные)
    return env, rt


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


def _git(каталог, *args):
    subprocess.run(["git", "-C", str(каталог), "-c", "user.name=harness",
                    "-c", "user.email=harness@example.invalid", *args],
                   check=True, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)


# --------------------------------------------------------------------------
# scenarios
# --------------------------------------------------------------------------

def _сценарий_hosted(тело, режим):
    """Step 5 / step 6 of hosted-verify: the venv python fakes pytest."""
    with tempfile.TemporaryDirectory(prefix="гейт782-") as tmp:
        корень = Path(tmp)
        env, rt = _окружение(корень)
        tests = rt / "src" / "client" / "tests"
        tests.mkdir(parents=True)
        (tests / "test_review_2026_11_12.py").write_text("")
        (tests / "test_windows_install_shortcuts_16.py").write_text("")
        bin_venv = rt / "venv" / "bin"
        bin_venv.mkdir(parents=True)
        python = bin_venv / "python"
        python.write_text(_заглушка_pytest(режим), encoding="utf-8")
        python.chmod(0o755)
        return _запустить(тело, env, корень)


def _сценарий_worktree(тело, режим):
    """Step 5 of tools-tests: a real git worktree and a faked tool."""
    with tempfile.TemporaryDirectory(prefix="гейт783-") as tmp:
        корень = Path(tmp)
        env, rt = _окружение(корень)
        src = rt / "src"
        src.mkdir(parents=True)
        (src / "file.txt").write_text("x\n")
        _git(src, "init", "-q", ".")
        _git(src, "add", "file.txt")
        _git(src, "commit", "-qm", "init")
        sha = subprocess.run(["git", "-C", str(src), "rev-parse", "HEAD"],
                             check=True, stdout=subprocess.PIPE).stdout.decode().strip()
        инструмент = rt / "tool.py"
        инструмент.write_text(_инструмент(режим), encoding="utf-8")
        env["TARGET_SHA"] = sha
        env["TOOL"] = str(инструмент)
        return _запустить(тело, env, корень)


# --------------------------------------------------------------------------
# expectations
# --------------------------------------------------------------------------

def _проверки(код, вывод, ожидаемый_код, обязательные_строки):
    """-> (ok, список расхождений)"""
    расхождения = []
    if код != ожидаемый_код:
        расхождения.append("код шага %s, ожидался %s" % (код, ожидаемый_код))
    for строка in обязательные_строки:
        if строка not in вывод:
            расхождения.append("в выводе нет %r" % строка)
    return (not расхождения), расхождения


def сценарии():
    """-> список (имя, ok, расхождения, вывод)."""
    hosted = шаги_из_файла(HOSTED_WORKFLOW)
    tools = шаги_из_файла(TOOLS_WORKFLOW)
    for имя, тело in ((STEP_FOCUSED, hosted), (STEP_CLIENT, hosted),
                      (STEP_WORKTREE, tools)):
        if имя not in тело:
            raise SystemExit("шаг %r не найден в workflow" % (имя,))
    результаты = []

    # --- #782, шаг 5: focused-тесты ---
    for режим, ожидаемый_код in (("fail", 1), ("pass", 0)):
        код, вывод = _сценарий_hosted(hosted[STEP_FOCUSED], режим)
        строки = ["FOCUSED_EXIT=%d" % ожидаемый_код]
        if режим == "fail":
            строки.append("FAILED tests/test_x.py::test_y")
        ok, расхождения = _проверки(код, вывод, ожидаемый_код, строки)
        результаты.append(("#782 шаг 5 focused/%s" % режим, ok, расхождения, вывод))

    # --- #782, шаг 6: полный client/tests с JUnit ---
    for режим, ожидаемый_код in (("fail", 1), ("pass", 0)):
        код, вывод = _сценарий_hosted(hosted[STEP_CLIENT], режим)
        строки = ["CLIENT_EXIT=%d" % ожидаемый_код,
                  "XML_tests=2 failures=%d errors=0" % (1 if режим == "fail" else 0)]
        if режим == "fail":
            строки.append("FAILED_OR_ERROR: tests.test_x test_y")
        ok, расхождения = _проверки(код, вывод, ожидаемый_код, строки)
        результаты.append(("#782 шаг 6 client/%s" % режим, ok, расхождения, вывод))

    # --- #783, шаг 5: инструмент в worktree ---
    ожидания = (
        ("error", 1, ["WORKTREE_EXIT=1", "RuntimeError"]),
        ("refusal", 1, ["WORKTREE: ОТКАЗ", "WORKTREE_EXIT=3"]),
        ("success", 0, ["WORKTREE: корень признан", "WORKTREE_EXIT=0"]),
    )
    for режим, ожидаемый_код, строки in ожидания:
        код, вывод = _сценарий_worktree(tools[STEP_WORKTREE], режим)
        ok, расхождения = _проверки(код, вывод, ожидаемый_код, строки)
        результаты.append(("#783 шаг 5 worktree/%s" % режим, ok, расхождения, вывод))

    return результаты


def _без_фикса(тело):
    """The same body with the fix removed — the state the наряд describes.

    The fix of #782/#783 is one line per block: ``exit "$code"``. Removing it
    gives back the body that keeps the step green while the check is red.
    """
    строки = [с for с in тело.split("\n") if not с.strip().startswith('exit "$code"')]
    return "\n".join(строки)


def самоконтроль():
    """Non-vacuity check: on the body WITHOUT the fix the harness must fail.

    If the scenarios also passed on the broken body, they would prove nothing.
    """
    hosted = шаги_из_файла(HOSTED_WORKFLOW)
    tools = шаги_из_файла(TOOLS_WORKFLOW)
    результаты = []

    код, _ = _сценарий_hosted(_без_фикса(hosted[STEP_FOCUSED]), "fail")
    результаты.append(("самоконтроль #782 шаг 5: без фикса шаг зелёный",
                        код == 0, [] if код == 0 else ["код шага %s, ожидался 0" % код], ""))

    код, _ = _сценарий_hosted(_без_фикса(hosted[STEP_CLIENT]), "fail")
    результаты.append(("самоконтроль #782 шаг 6: без фикса шаг зелёный",
                        код == 0, [] if код == 0 else ["код шага %s, ожидался 0" % код], ""))

    код, _ = _сценарий_worktree(_без_фикса(tools[STEP_WORKTREE]), "error")
    результаты.append(("самоконтроль #783 шаг 5: без фикса шаг зелёный",
                        код == 0, [] if код == 0 else ["код шага %s, ожидался 0" % код], ""))
    return результаты


def синтаксис():
    """yaml.safe_load of both workflows and bash -n of the changed blocks."""
    результаты = []
    for имя_файла in (HOSTED_WORKFLOW, TOOLS_WORKFLOW):
        путь = WORKFLOWS / имя_файла
        текст = путь.read_text(encoding="utf-8")
        try:
            import yaml
        except ImportError:
            результаты.append(("yaml.safe_load %s" % имя_файла, False,
                                ["PyYAML недоступен (pip install pyyaml) — критерий "
                                 "приёмки «yaml.safe_load» не проверен"], ""))
            continue
        try:
            yaml.safe_load(текст)
            ok, детали = True, []
        except Exception as exc:  # noqa: BLE001 - причина уходит в отчёт
            ok, детали = False, ["yaml.safe_load: %s" % exc]
        результаты.append(("yaml.safe_load %s" % имя_файла, ok, детали, ""))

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
    парсер = argparse.ArgumentParser(description="Harness нарядов #782 и #783")
    парсер.add_argument("--verbose", action="store_true",
                        help="печатать вывод каждого шага")
    арг = парсер.parse_args()

    print("Harness #782/#783 — реальные тела шагов из %s" % WORKFLOWS.relative_to(REPO))
    print("=" * 78)
    всё = сценарии() + самоконтроль() + синтаксис() + сверка_парсеров()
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
