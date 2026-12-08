"""Дефекты уровней доступа: страница обязана показывать то, что отдаёт сервер.

Контекст. Продуктовый код переноса (#1358) вписывает в страницу ключ уровня
(`S.rights="all" | "safe" | "readOnly"`), а движок макета читает свои ключи
(`'all' | 'safe' | 'ro'` — см. `LEVELS` в каноне). Проверка ниже снимает числа по каждому
уровню и сравнивает их с тем, что сервер отдаёт в `tools/list`.

Каждый уровень — отдельный тест, чтобы падение было адресным, а не «всё сразу красное».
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


def read_model(work: pathlib.Path, level: str) -> dict:
    path = work / f"model-{level}.json"
    if not path.exists():
        pytest.skip(f"нет модели уровня {level}")
    return json.loads(path.read_text(encoding="utf-8"))


def page_numbers(browser, rendered: pathlib.Path) -> dict:
    ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
    pg = ctx.new_page()
    pg.goto(rendered.as_uri())
    pg.wait_for_timeout(400)
    pg.click('#tree .tree-item[data-go="tools"]')
    pg.wait_for_timeout(300)
    text = pg.inner_text("#chain")
    nums = [int(x) for x in re.findall(r"(\d+)", text)]
    pg.click(".layer.three")
    pg.wait_for_timeout(250)
    rows = pg.eval_on_selector_all(".trow", "els => els.length")
    live = pg.evaluate("()=>window.__SI_MCP_V8__")
    ctx.close()
    return {"allowed": nums[0], "forbidden": nums[1], "level": nums[2], "available": nums[3],
            "rows": rows, "raw": " ".join(text.split()), "live": live}


def test_level_safe_shows_what_the_server_serves(browser, work_dir):
    """Уровень SAFE: страница и сервер сходятся (рабочий уровень)."""
    model = read_model(work_dir, "safe")
    page = page_numbers(browser, work_dir / "render-safe.html")
    assert page["available"] == model["available"], page["raw"]
    assert page["rows"] == model["served_count"], page["raw"]
    assert page["live"]["served"] == model["served_count"], page["raw"]


@pytest.mark.known_defect
def test_level_all_shows_what_the_server_serves(browser, work_dir):
    """Уровень ALL: страница обязана показывать 165, а не 0."""
    model = read_model(work_dir, "all")
    page = page_numbers(browser, work_dir / "render-all.html")
    assert page["available"] == model["available"], (
        f"шапка: {page['raw']} — сервер отдаёт {model['available']}, страница показывает "
        f"{page['available']}")
    assert page["rows"] == model["served_count"], (
        f"в третьей колонке {page['rows']} строк, сервер отдаёт {model['served_count']}")
    assert page["live"]["served"] == model["served_count"], page["raw"]


# known_defect снят 08.12: D2 закрыт фиксами переноса b5c23a8 (engineKey) и 48920221
# (engineLevel в мосту) — страница показывает 79, как сервер.
def test_level_read_only_shows_what_the_server_serves(browser, work_dir):
    """Уровень READ_ONLY: страница обязана показывать 79, а не 165."""
    model = read_model(work_dir, "readOnly")
    page = page_numbers(browser, work_dir / "render-readOnly.html")
    assert page["available"] == model["available"], (
        f"шапка: {page['raw']} — сервер отдаёт {model['available']}, страница показывает "
        f"{page['available']}")
    assert page["rows"] == model["served_count"], (
        f"в третьей колонке {page['rows']} строк, сервер отдаёт {model['served_count']}")
    assert page["live"]["served"] == model["served_count"], page["raw"]


# known_defect снят 08.12: D2 закрыт — seed отдаёт движку ключ 'ro' (b5c23a8/48920221).
def test_seed_level_key_matches_the_engine(browser, work_dir):
    """Ключ уровня в seed — тот, который читает движок макета ('ro', а не 'readOnly')."""
    rendered = (work_dir / "render-readOnly.html").read_text(encoding="utf-8")
    match = re.search(r'S\.rights\s*=\s*"([a-zA-Z]+)"', rendered)
    assert match, "в seed нет ключа уровня"
    key = match.group(1)
    assert key in ("all", "safe", "ro"), (
        f"в seed ключ уровня {key!r}; движок макета читает 'all' | 'safe' | 'ro' "
        f"(см. LEVELS в каноне)")


# --------------------------------------------------------------------------- фикстуры

@pytest.fixture(scope="session")
def work_dir(request) -> pathlib.Path:
    path = request.config.getoption("--work-dir")
    if not path:
        pytest.skip("нет --work-dir")
    return pathlib.Path(path)


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
