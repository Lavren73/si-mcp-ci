"""Регресс поставки формы v8: сеть, CDN, file:// и http://127.0.0.1.

Проверяется, что страница формы самодостаточна: не тянет внешние CDN, не требует сети,
работает и как локальный файл, и с локального HTTP-сервера.

Отдельно проверяется, что страница не делает НИКАКИХ запросов, кроме самого документа:
это требование «не требует сети» в строгой форме. Если страница шлёт хоть один дополнительный
запрос (даже на свой же origin), значит в поставку попал посторонний инжект.
"""
from __future__ import annotations

import pathlib
import urllib.request

import pytest

playwright_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="session")
def page_url(request) -> str:
    if request.config.getoption("--file"):
        return pathlib.Path(request.config.getoption("--file")).resolve().as_uri()
    base = request.config.getoption("--base-url")
    if not base:
        pytest.skip("не задан ни --base-url, ни --file")
    return base.rstrip("/") + "/"


@pytest.fixture()
def page(browser, page_url):
    ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
    pg = ctx.new_page()
    pg.goto(page_url, wait_until="load")
    pg.wait_for_timeout(300)
    yield pg
    ctx.close()


def test_stand_serves_the_form_over_http(page_url):
    """Стенд отдаёт документ формы по http://127.0.0.1 (не 404, не заглушку)."""
    if page_url.startswith("file://"):
        pytest.skip("файловый режим — стенд не участвует")
    with urllib.request.urlopen(page_url, timeout=10) as response:
        assert response.status == 200
        body = response.read()
    assert b"SI-MCP" in body, "стенд отдал не документ формы"
    assert len(body) > 100000, f"стенд отдал {len(body)} байт — не тот документ"


def test_no_external_cdn_requests(browser, page_url):
    """Внешние CDN не запрашиваются: все адреса — тот же origin, что и сама страница."""
    ctx = browser.new_context()
    pg = ctx.new_page()
    external: list[str] = []
    pg.on("request", lambda r: external.append(r.url)
          if not r.url.startswith(("http://127.0.0.1", "http://localhost", "file://", "data:"))
          else None)
    pg.goto(page_url, wait_until="load")
    pg.wait_for_timeout(1500)
    ctx.close()
    assert not external, f"внешние запросы: {external}"


@pytest.mark.known_defect
def test_page_issues_only_the_document_request(browser, page_url):
    """Страница не делает ни одного запроса, кроме самого документа.

    Требование «не требует сети» в строгой форме: никаких подзапросов — даже на свой origin.
    """
    ctx = browser.new_context()
    pg = ctx.new_page()
    requests: list[str] = []
    pg.on("request", lambda r: requests.append(r.url))
    pg.goto(page_url, wait_until="load")
    pg.wait_for_timeout(1500)
    ctx.close()
    extra = [u for u in requests if u != page_url]
    assert not extra, (
        f"кроме документа ({len(requests)} запросов) страница шлёт ещё: {extra}")


def test_form_works_with_all_subrequests_blocked(browser, page_url):
    """Все подзапросы рвутся — форма всё равно открывается и рисует каталог."""
    blocked: list[str] = []

    def route_handler(route):
        if route.request.is_navigation_request() and route.request.resource_type == "document":
            route.continue_()
        else:
            blocked.append(route.request.url)
            route.abort()

    ctx = browser.new_context()
    pg = ctx.new_page()
    pg.route("**/*", route_handler)
    pg.goto(page_url, wait_until="load")
    pg.wait_for_timeout(600)
    pg.click('#tree .tree-item[data-go="tools"]')
    pg.wait_for_timeout(300)
    title = pg.inner_text("h1").strip()
    rows = pg.eval_on_selector_all(".trow", "els => els.length")
    ctx.close()
    assert title, "страница не открылась без сети"
    assert rows > 0, "без сети таблица инструментов пуста"


def test_form_works_from_file_scheme(browser, request):
    """Страница работает по file:// — без сервера и без сети."""
    path = request.config.getoption("--file")
    if not path:
        pytest.skip("проверка file:// требует --file")
    ctx = browser.new_context()
    pg = ctx.new_page()
    pg.goto(pathlib.Path(path).resolve().as_uri(), wait_until="load")
    pg.wait_for_timeout(600)
    pg.click('#tree .tree-item[data-go="tools"]')
    pg.wait_for_timeout(300)
    title = pg.inner_text("h1").strip()
    rows = pg.eval_on_selector_all(".trow", "els => els.length")
    ctx.close()
    assert title, "страница не открылась по file://"
    assert rows > 0, "по file:// таблица инструментов пуста"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
