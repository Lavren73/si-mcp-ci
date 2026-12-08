"""Уровни доступа в самом каноне: переключатель «Уровень доступа» на странице «Инструменты».

Это независимая от продукта проверка: макет открывается как есть, уровень выбирается так же,
как это делает человек, и снимаются числа шапки и третья колонка.

Зачем: так отделяется дефект канона от дефекта seed переноса.
Проверено: на чистом каноне уровень `all` («Все инструменты») даёт «уровень 112 = доступно 0»
и пустую третью колонку — движок макета трактует `all` как «закрыто всё».
"""
from __future__ import annotations

import pathlib
import re

import pytest

playwright_api = pytest.importorskip("playwright.sync_api")

CHAIN = "div.band-eq#chain"


@pytest.fixture(scope="session")
def canon_url(request) -> str:
    """Адрес макета: файлом или через стенд — документ байт-в-байт один и тот же."""
    path = request.config.getoption("--file")
    if path:
        return pathlib.Path(path).resolve().as_uri()
    base = request.config.getoption("--base-url")
    if not base:
        pytest.skip("не задан ни --base-url, ни --file")
    return base.rstrip("/") + "/"


@pytest.fixture()
def page(browser, canon_url):
    ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
    pg = ctx.new_page()
    pg.goto(canon_url, wait_until="load")
    pg.wait_for_timeout(500)
    yield pg
    ctx.close()


def pick_level(page, value: str) -> None:
    page.click('#tree .tree-item[data-go="tools"]')
    page.wait_for_timeout(250)
    page.evaluate(
        """(v) => {
            const radio = document.querySelector(`.seg-i input[type=radio][value="${v}"]`);
            if (!radio) throw new Error('нет переключателя уровня ' + v);
            radio.click();
        }""",
        value,
    )
    page.wait_for_timeout(300)


def read_state(page) -> dict:
    text = page.inner_text(CHAIN)
    nums = [int(x) for x in re.findall(r"(\d+)", text)]
    page.click(".layer.three")
    page.wait_for_timeout(250)
    rows = pg_rows = page.eval_on_selector_all(".trow", "els => els.length")
    return {"allowed": nums[0], "forbidden": nums[1], "level": nums[2], "available": nums[3],
            "rows": pg_rows, "raw": " ".join(text.split())}


def test_canon_level_safe_closes_only_destructive(page):
    """Уровень «Без разрушительных» закрывает разрушительные, остальное остаётся."""
    pick_level(page, "safe")
    state = read_state(page)
    assert state["allowed"] - state["forbidden"] - state["level"] == state["available"], state["raw"]
    assert state["rows"] == state["available"], state["raw"]
    assert state["available"] > 0, state["raw"]


def test_canon_level_ro_closes_writers(page):
    """Уровень «Только чтение» закрывает пишущие и запускающие."""
    pick_level(page, "ro")
    state = read_state(page)
    assert state["allowed"] - state["forbidden"] - state["level"] == state["available"], state["raw"]
    assert state["rows"] == state["available"], state["raw"]
    assert state["level"] > 0, state["raw"]


@pytest.mark.known_defect
def test_canon_level_all_keeps_everything(page):
    """Уровень «Все инструменты» ничего не закрывает уровнем — доступно столько же, сколько разрешено.

    ДЕФЕКТ КАНОНА: движок макета в `levelOf` для `rights==='all'` возвращает 'all' вместо 'ok',
    поэтому доступным становится 0, а шапка показывает «уровень = всё количество».
    """
    pick_level(page, "all")
    state = read_state(page)
    assert state["level"] == 0, (
        f"уровень «Все инструменты» закрыл {state['level']} инструментов: {state['raw']}")
    assert state["available"] == state["allowed"] - state["forbidden"], state["raw"]
    assert state["rows"] == state["available"], state["raw"]


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
