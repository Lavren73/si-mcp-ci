#!/usr/bin/env python3
"""Атрибуция дефекта уровня `all`: канон или продуктовый seed.

Проверяется чистый канон владельца: в нём переключается радиокнопка «Все инструменты»
(ключ `all`) и смотрятся числа шапки и третья колонка. Продукт здесь не участвует.

Если на чистом каноне «Все инструменты» даёт «доступно 0», то дефект в движке макета
(владелец), а не в seed переноса.

Запуск: python3 shots/canon_level_all.py --file <путь к канону>
"""
from __future__ import annotations

import argparse
import pathlib
import re

from playwright.sync_api import sync_playwright


def numbers(page) -> dict:
    text = page.inner_text("div.band-eq#chain")
    nums = [int(x) for x in re.findall(r"(\d+)", text)]
    return {"allowed": nums[0], "forbidden": nums[1], "level": nums[2], "available": nums[3],
            "raw": " ".join(text.split())}


def pick_level(page, value: str) -> None:
    """Переключить уровень доступа так, как это делает человек в макете."""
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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", required=True)
    parser.add_argument("--out", default="/home/user/verify/1379/screenshots")
    args = parser.parse_args()

    canon = pathlib.Path(args.file).resolve()
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
        ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
        pg = ctx.new_page()
        pg.goto(canon.as_uri(), wait_until="load")
        pg.wait_for_timeout(600)

        for value, title in (("all", "all"), ("safe", "safe"), ("ro", "ro")):
            pick_level(pg, value)
            nums = numbers(pg)
            pg.click(".layer.three")
            pg.wait_for_timeout(300)
            rows = pg.eval_on_selector_all(".trow", "els => els.length")
            print(f"канон, уровень {value!r}: {nums['raw']} | ③ строк={rows}")
            pg.locator("div.band-eq#chain").screenshot(
                path=str(out / f"canon-level-{title}-chain.png"))
        ctx.close()
        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
