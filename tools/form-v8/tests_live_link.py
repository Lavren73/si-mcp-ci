"""Живая связь формы v8 с `tools/list`: страница рисует то, что сервер отдаёт.

Что здесь проверяется и чем:

* **Набор строк.** Третья колонка формы = набор, который сервер отдаёт в `tools/list`.
  Источник набора — продуктовый класс `ServerFormV8Data.servedTools()` (тот же расчёт, на
  котором строится `tools/list`), плюс стенд `tools/list`, отдающий перечень из серверного
  реестра. Демо-массив макета в сравнении не участвует.
* **Запрет.** Запрет инструмента в форме убирает его из `tools/list` — до/после.
* **Числа шапки.** Счётчики совпадают с числами модели, а не «примерно».

Живой EDT-сервер в контейнере тестера недоступен (нужна лицензия 1С:EDT), поэтому живой
`tools/list` берётся со стенда, собранного из серверного реестра. Это отражено в отчёте.

Запуск — через run_live_link.sh (он собирает продуктовые классы и рендерит страницы).
"""
from __future__ import annotations

import json
import pathlib
import re

import pytest

playwright_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="session")
def browser():
    with playwright_api.sync_playwright() as pw:
        instance = pw.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
        yield instance
        instance.close()


@pytest.fixture()
def page(browser, rendered_path):
    ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
    pg = ctx.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(pathlib.Path(rendered_path).resolve().as_uri())
    pg.wait_for_timeout(400)
    pg.errors = errors  # type: ignore[attr-defined]
    yield pg
    ctx.close()


@pytest.fixture(scope="session")
def model(request) -> dict:
    path = request.config.getoption("--model-json")
    if not path:
        pytest.skip("нет --model-json: модель сервера не посчитана")
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def rendered_path(request) -> str:
    path = request.config.getoption("--rendered")
    if not path:
        pytest.skip("нет --rendered: живая страница не отрендерена")
    return path


def header_counters(page) -> dict:
    text = page.inner_text("#chain")
    nums = [int(x) for x in re.findall(r"(\d+)", text)]
    assert len(nums) >= 4, f"шапка не разобрана: {text!r}"
    return {"allowed": nums[0], "forbidden": nums[1], "level": nums[2], "available": nums[3],
            "verdict": "сходится" if "сходится" in text and "не сходится" not in text else "не сходится",
            "raw": " ".join(text.split())}


def available_names(page) -> list[str]:
    page.click('#tree .tree-item[data-go="tools"]')
    page.wait_for_timeout(250)
    page.click(".layer.three")
    page.wait_for_timeout(250)
    return page.eval_on_selector_all(".trow", "els => els.map(e => e.dataset.tool)")


def test_rendered_page_keeps_the_owners_engine(rendered_path):
    """Живая страница — файл владельца с двумя вставками, а не переписанный макет."""
    text = pathlib.Path(rendered_path).read_text(encoding="utf-8")
    assert "function render()" in text, "движок макета потерян"
    assert "band-eq" in text and "band-layers" in text, "шапка слоёв потеряна"
    assert "si-mcp-v8-draft" in text, "черновик макета потерян"


def test_page_shows_server_catalogue_not_demo(page, model):
    """Страница рисует каталог сервера, а не демо-каталог макета (164)."""
    page.click('#tree .tree-item[data-go="tools"]')
    page.wait_for_timeout(250)
    page.click(".layer.one")
    page.wait_for_timeout(250)
    rows = page.eval_on_selector_all(".trow", "els => els.length")
    assert rows == model["entries"], (
        f"на странице {rows} строк, в модели сервера {model['entries']}")
    assert rows != 164, "страница рисует демо-каталог макета, а не серверный"


def test_available_column_equals_served_tools(page, model):
    """Третья колонка = набор, который сервер отдаёт в `tools/list`."""
    drawn = available_names(page)
    served = model["served"]
    assert sorted(drawn) == sorted(served), (
        f"расхождение: только на странице {sorted(set(drawn) - set(served))}, "
        f"только в served {sorted(set(served) - set(drawn))}")
    assert len(drawn) == model["served_count"], (
        f"на странице {len(drawn)}, в модели {model['served_count']}")


def test_available_column_equals_tools_list_stand(page, model, mcp_names):
    """Третья колонка = ответ стенда `tools/list`, собранного из серверного реестра."""
    drawn = sorted(available_names(page))
    listed = sorted(mcp_names)
    assert drawn == listed, (
        f"форма рисует {len(drawn)}, tools/list отдаёт {len(listed)}; "
        f"только в форме {sorted(set(drawn) - set(listed))}, "
        f"только в tools/list {sorted(set(listed) - set(drawn))}")


def test_header_equals_model_counters(page, model):
    """Числа шапки совпадают с числами продуктовой модели."""
    page.click('#tree .tree-item[data-go="tools"]')
    page.wait_for_timeout(250)
    counters = header_counters(page)
    assert counters["allowed"] == model["allowed"], counters["raw"]
    assert counters["forbidden"] == model["forbidden"], counters["raw"]
    assert counters["available"] == model["available"], counters["raw"]
    assert counters["available"] == model["served_count"], counters["raw"]


def test_header_equation_balances(page, model):
    """Равенство шапки сходится и совпадает с балансом модели."""
    page.click('#tree .tree-item[data-go="tools"]')
    page.wait_for_timeout(250)
    counters = header_counters(page)
    assert counters["verdict"] == "сходится", counters["raw"]
    assert (counters["allowed"] - counters["forbidden"] - counters["level"]
            == counters["available"]), counters["raw"]
    assert model["balances"], "продуктовая модель не сбалансирована"


def test_forbidden_tool_leaves_served_set(banned_model, banned_rendered, browser):
    """Запрет инструмента в форме убирает его из набора `tools/list` (до/после)."""
    before = json.loads(pathlib.Path(banned_model).read_text(encoding="utf-8"))
    ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
    pg = ctx.new_page()
    pg.goto(pathlib.Path(banned_rendered).resolve().as_uri())
    pg.wait_for_timeout(400)
    drawn = available_names(pg)
    ctx.close()
    victim = before["victim"]
    assert victim in before["served_before"], "жертва не была в отдаваемом наборе до запрета"
    assert victim not in before["served_after"], "запрещённый инструмент остался в отдаваемом наборе"
    assert victim not in drawn, "запрещённый инструмент нарисован в третьей колонке"
    assert len(before["served_after"]) == len(before["served_before"]) - 1, (
        "запрет должен убрать ровно один инструмент")


def test_no_javascript_errors_on_live_page(page):
    """На живой странице нет ошибок скрипта."""
    real = [e for e in page.errors if "ERR_FILE_NOT_FOUND" not in e]
    assert not real, f"ошибки скрипта: {real}"


# --------------------------------------------------------------------------- фикстуры CLI

@pytest.fixture(scope="session")
def mcp_names(request) -> list:
    path = request.config.getoption("--mcp-names")
    if not path:
        pytest.skip("нет --mcp-names: стенд tools/list не собран")
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def banned_model(request) -> str:
    path = request.config.getoption("--banned-model-json")
    if not path:
        pytest.skip("нет --banned-model-json")
    return path


@pytest.fixture(scope="session")
def banned_rendered(request) -> str:
    path = request.config.getoption("--banned-rendered")
    if not path:
        pytest.skip("нет --banned-rendered")
    return path


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
