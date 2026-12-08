"""Тесты формы v8: экраны, три слоя, регресс поставки.

Используется Playwright в headless-Chromium (контейнер тестера). Проверяется канон владельца
целиком: `docs/макеты/форма-сервера-v8-2026-12-06.html`, ветка forms/server-form-v8-20261206,
коммит 088eedf8, sha256 60e1601a… — макет не правится и не «улучшается».

Запуск:
    pytest tests_form_v8.py -v --base-url=http://127.0.0.1:8931
    pytest tests_form_v8.py -v --file /path/to/form.html     # через file://
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import urllib.request

import pytest

playwright_api = pytest.importorskip("playwright.sync_api")

CANON_SHA256 = "60e1601aa4b55e3140f04cd9f6a721392d158d81fe40e365151dddcfaa201b48"
CANON_BYTES = 149894
CANON_LINES = 1803

# Страницы макета: id -> (заголовок в дереве, заголовок на странице)
PAGES = {
    "overview": ("Обзор", "Обзор"),
    "connection": ("Подключение", "Подключение"),
    "security": ("Сеть и защита", "Сеть и защита"),
    "tools": ("Инструменты", "Инструменты"),
    "history": ("История вызовов", "История вызовов"),
    "markers": ("Маркеры навигатора", "Маркеры навигатора"),
    "updates": ("Обновления", "Обновления"),
    "integrations": ("Внешние средства", "Внешние средства"),
}

SERVICE_TABS = ("Параметры инструмента", "Проверка фасада")


# --------------------------------------------------------------------------- фикстуры

@pytest.fixture(scope="session")
def page_url(request) -> str:
    if request.config.getoption("--file"):
        return pathlib.Path(request.config.getoption("--file")).resolve().as_uri()
    base = request.config.getoption("--base-url")
    if not base:
        pytest.skip("не задан ни --base-url, ни --file")
    return base.rstrip("/") + "/"


@pytest.fixture()
def context(browser):
    """Контекст на каждый тест: localStorage и cookie не должны перетекать между тестами.

    Иначе запрет, поставленный одним тестом, остаётся в следующем и ломает его числа.
    """
    ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
    yield ctx
    ctx.close()


@pytest.fixture()
def page(context, page_url):
    errors: list[str] = []
    pg = context.new_page()
    pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    pg.on("console", lambda m: errors.append(
        f"console.{m.type}: {m.text} @ {m.location.get('url', '')}")
        if m.type == "error" else None)
    pg.goto(page_url, wait_until="load")
    pg.wait_for_timeout(300)
    pg.errors = errors  # type: ignore[attr-defined]
    yield pg
    pg.close()


def eq_numbers(page) -> dict:
    """Числа равенства из шапки: разрешено − запреты − уровень = доступно."""
    text = page.inner_text("#chain")
    nums = [int(x) for x in re.findall(r"(\d+)", text)]
    if len(nums) < 4:
        pytest.fail(f"шапка не разобрана: {text!r}")
    allowed, forbidden, level, available = nums[0], nums[1], nums[2], nums[3]
    return {
        "allowed": allowed,
        "forbidden": forbidden,
        "level": level,
        "available": available,
        "verdict": "сходится" if "сходится" in text and "не сходится" not in text else "не сходится",
        "raw": " ".join(text.split()),
    }


def open_tools(page):
    page.click('#tree .tree-item[data-go="tools"]')
    page.wait_for_timeout(250)
    return eq_numbers(page)


# --------------------------------------------------------------------------- тесты

def test_stand_is_alive(page_url):
    """Стенд отвечает: документ формы отдаётся, а не 404."""
    if page_url.startswith("file://"):
        pytest.skip("файловый режим — стенд не участвует")
    with urllib.request.urlopen(page_url + "health", timeout=10) as response:
        assert response.status == 200
        assert response.read().strip() == b"ok"


def test_canon_file_is_unchanged(request):
    """Файл владельца не изменён: sha256 и размер совпадают с каноном."""
    path = request.config.getoption("--file")
    if not path:
        pytest.skip("проверка канона требует --file")
    data = pathlib.Path(path).read_bytes()
    assert hashlib.sha256(data).hexdigest() == CANON_SHA256, "макет изменён"
    assert len(data) == CANON_BYTES
    assert data.count(b"\n") == CANON_LINES, "число строк канона изменилось"


def test_form_opens_and_draws(page):
    """Форма открывается без ошибок скрипта и рисует дерево разделов."""
    assert page.title().startswith("SI-MCP")
    items = page.eval_on_selector_all("#tree .tree-item", "els => els.map(e => e.textContent.trim())")
    assert len(items) == len(PAGES), f"в дереве {len(items)} пунктов, ожидалось {len(PAGES)}"
    assert page.inner_text("#crumb").strip() != ""


def test_eight_pages_open_and_are_not_empty(page):
    """8 страниц открываются, не пустые, заголовки совпадают с каноном."""
    seen = {}
    for page_id, (tree_title, h1_title) in PAGES.items():
        page.click(f'#tree .tree-item[data-go="{page_id}"]')
        page.wait_for_timeout(220)
        h1 = page.inner_text("h1").strip()
        assert h1 == h1_title, f"страница {page_id}: заголовок {h1!r} != {h1_title!r}"
        body = page.inner_text("#main").strip()
        assert len(body) > 120, f"страница {page_id} пустая ({len(body)} символов)"
        tree_title_shown = page.eval_on_selector(
            f'#tree .tree-item[data-go="{page_id}"]', "el => el.textContent.trim()")
        assert tree_title_shown == tree_title
        seen[page_id] = len(body)
    assert len(seen) == 8


def test_two_service_tabs_open_and_are_not_empty(page):
    """Служебные вкладки «Параметры инструмента» и «Проверка фасада» открываются и не пустые."""
    page.click('#tree .tree-item[data-go="tools"]')
    page.wait_for_timeout(250)
    labels = page.eval_on_selector_all(".band-serv .svc", "els => els.map(e => e.textContent.trim())")
    assert labels == list(SERVICE_TABS), f"служебные вкладки: {labels}"
    page.click(".band-serv .svc >> nth=0")
    page.wait_for_timeout(200)
    params_text = page.inner_text("#paramsPane").strip()
    assert len(params_text) > 80, "вкладка «Параметры инструмента» пустая"
    page.click(".band-serv .svc >> nth=1")
    page.wait_for_timeout(200)
    facade_text = page.inner_text("#facadePane").strip()
    assert len(facade_text) > 200, "вкладка «Проверка фасада» пустая"
    rows = page.eval_on_selector_all("#facadePane tbody tr", "els => els.length")
    assert rows >= 6, f"в «Проверке фасада» {rows} строк"


def test_header_counters_balance(page):
    """Равенство в шапке сходится: разрешено − запреты − уровень = доступно."""
    counters = open_tools(page)
    assert counters["verdict"] == "сходится", counters["raw"]
    assert counters["allowed"] - counters["forbidden"] - counters["level"] == counters["available"]


def _checked(page, mode: str) -> set:
    """Отмеченные галками инструменты в колонке слоя (mode: agent / forbidden)."""
    return set(page.eval_on_selector_all(
        f'.col-{mode} .trow input[type="checkbox"]:checked',
        "els => els.map(e => e.parentElement.dataset.tool)"))


def test_three_layers_counters_match_columns(page):
    """Счётчики шапки равны тому, что реально нарисовано в колонках.

    ① и ② показывают весь каталог с галками (отмечено = выбрано), ③ — только доступное.
    «Запреты» в шапке считаются как запреты, накрывающие разрешённое (слой ② поверх слоя ①).
    """
    counters = open_tools(page)
    page.click(".layer.one")
    page.wait_for_timeout(220)
    agent_checked = _checked(page, "agent")
    page.click(".layer.two")
    page.wait_for_timeout(220)
    forbidden_checked = _checked(page, "forbidden")
    page.click(".layer.three")
    page.wait_for_timeout(220)
    available_rows = page.eval_on_selector_all(".trow", "els => els.length")
    assert len(agent_checked) == counters["allowed"], (
        f"отмечено в ① {len(agent_checked)}, в шапке {counters['allowed']}")
    bite = agent_checked & forbidden_checked
    assert len(bite) == counters["forbidden"], (
        f"запретов, накрывающих разрешённое, {len(bite)}, в шапке {counters['forbidden']}")
    assert available_rows == counters["available"], (
        f"в ③ {available_rows} строк, в шапке {counters['available']}")
    # ③ — пересечение первых двух, а не копия ①
    assert available_rows < len(agent_checked), "третья колонка совпадает с первой — это копия"


def test_third_column_is_intersection_of_first_two(page):
    """Третья колонка = пересечение: каждый её пункт отмечен в ① и не отмечен в ②."""
    page.click('#tree .tree-item[data-go="tools"]')
    page.wait_for_timeout(250)
    page.click(".layer.one")
    page.wait_for_timeout(200)
    agent = _checked(page, "agent")
    page.click(".layer.two")
    page.wait_for_timeout(200)
    forbidden = _checked(page, "forbidden")
    page.click(".layer.three")
    page.wait_for_timeout(200)
    available = set(page.eval_on_selector_all(".trow", "els => els.map(e => e.dataset.tool)"))
    assert available, "третья колонка пуста"
    assert available <= agent, "в ③ есть то, что агент не выбрал"
    assert not (available & forbidden), "в ③ есть запрещённое человеком"
    assert available != agent, "③ совпадает с ① — это копия"


def test_ban_in_form_removes_tool_from_available(page):
    """Запрет человека в форме убирает инструмент из третьей колонки."""
    page.click('#tree .tree-item[data-go="tools"]')
    page.wait_for_timeout(250)
    page.click(".layer.one")
    page.wait_for_timeout(200)
    target = page.eval_on_selector_all(".trow", "els => els[0].dataset.tool")
    page.click(".layer.two")
    page.wait_for_timeout(200)
    page.click(f'.col-forbidden .trow[data-tool="{target}"] input[type="checkbox"]')
    page.wait_for_timeout(250)
    counters = eq_numbers(page)
    assert counters["forbidden"] >= 1, counters["raw"]
    page.click(".layer.three")
    page.wait_for_timeout(200)
    available = set(page.eval_on_selector_all(".trow", "els => els.map(e => e.dataset.tool)"))
    assert target not in available, "запрещённый инструмент остался в третьей колонке"
    assert counters["allowed"] - counters["forbidden"] - counters["level"] == counters["available"]


def test_form_draws_all_catalogue_rows(page):
    """Каталог отрисован целиком: 164 строки демо-каталога макета."""
    page.click('#tree .tree-item[data-go="tools"]')
    page.wait_for_timeout(250)
    page.click(".layer.one")
    page.wait_for_timeout(220)
    rows = page.eval_on_selector_all(".trow", "els => els.length")
    assert rows == 164, f"в ① {rows} строк, ожидалось 164 (демо-каталог макета)"
    checked = page.eval_on_selector_all(
        '.col-agent .trow input[type="checkbox"]:checked', "els => els.length")
    assert checked == 116, f"отмечено {checked}, ожидалось 116 (стартовый набор макета)"


def test_no_external_network_requests(page, request):
    """Форма не тянет внешние CDN и не требует сети: только сам документ."""
    external: list[str] = []
    page.on("request", lambda r: external.append(r.url)
            if not r.url.startswith(("http://127.0.0.1", "http://localhost", "file://", "data:"))
            else None)
    page.goto(page.url, wait_until="load")
    page.wait_for_timeout(1200)
    page.click('#tree .tree-item[data-go="tools"]')
    page.wait_for_timeout(300)
    page.click(".layer.three")
    page.wait_for_timeout(300)
    assert not external, f"внешние запросы: {external}"


def test_works_without_network(page):
    """Страница живёт без сети: документ отдаём, все подзапросы рвём — форма работает."""
    blocked: list[str] = []

    def route_handler(route):
        if route.request.is_navigation_request() and route.request.resource_type == "document":
            route.continue_()
        else:
            blocked.append(route.request.url)
            route.abort()

    page.route("**/*", route_handler)
    page.goto(page.url, wait_until="load")
    page.wait_for_timeout(600)
    page.click('#tree .tree-item[data-go="tools"]')
    page.wait_for_timeout(300)
    assert page.inner_text("h1").strip() != "", "страница не открылась без сети"
    rows = page.eval_on_selector_all(".trow", "els => els.length")
    assert rows > 0, "без сети таблица инструментов пуста"


def test_no_javascript_errors_on_main_pages(page):
    """На основных страницах нет ошибок скрипта.

    Ошибка загрузки `/cdn-cgi/challenge-platform/...` — не ошибка скрипта формы, а отдельный
    дефект поставки (Cloudflare-инжект в каноне); он проверяется в tests_delivery.py
    (`test_page_issues_only_the_document_request`).
    """
    for page_id in PAGES:
        page.click(f'#tree .tree-item[data-go="{page_id}"]')
        page.wait_for_timeout(200)
    real = [e for e in page.errors
            if "ERR_FILE_NOT_FOUND" not in e and "cdn-cgi" not in e]
    assert not real, f"ошибки скрипта: {real}"


# --------------------------------------------------------------------------- CLI

if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
