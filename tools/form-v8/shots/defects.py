#!/usr/bin/env python3
"""Скриншоты дефектов формы v8: селектор, который показывает проблему, и цифры рядом.

Снимки делаются с живых страниц продуктового рендера (уровни all / safe / readOnly) —
именно там расхождение между шапкой и третьей колонкой.

Про селекторы:
  * `div.band-eq#chain` — полоса равенства с числами (разрешено − запреты − уровень = доступно);
  * `.layer.three` — третья колонка (доступное);
  * `.layer.one` — первая колонка (каталог с галками) для контраста.

Внимание: в каноне id="chain" встречается ДВАЖДЫ (band-eq и badgeline) — это отдельный
дефект разметки, поэтому здесь используется уточнённый селектор `div.band-eq#chain`.

Запуск: python3 shots/defects.py --work /tmp/audit/v8live --out /home/user/verify/1379/screenshots
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re

from playwright.sync_api import sync_playwright

CHAIN = "div.band-eq#chain"
CHAIN_ANY = "#chain"
LAYER_THREE = ".layer.three"


def numbers(page) -> dict:
    text = page.inner_text(CHAIN)
    nums = [int(x) for x in re.findall(r"(\d+)", text)]
    return {"allowed": nums[0], "forbidden": nums[1], "level": nums[2], "available": nums[3],
            "raw": " ".join(text.split())}


def shoot(browser, rendered: pathlib.Path, out: pathlib.Path, tag: str) -> dict:
    ctx = browser.new_context(viewport={"width": 1600, "height": 1000})
    pg = ctx.new_page()
    pg.goto(rendered.as_uri(), wait_until="load")
    pg.wait_for_timeout(600)
    pg.click('#tree .tree-item[data-go="tools"]')
    pg.wait_for_timeout(400)

    info: dict = {"tag": tag, "rendered": str(rendered)}
    info["chain_duplicated_id"] = pg.eval_on_selector_all(
        CHAIN_ANY, "els => els.length")

    # 1. шапка с числами
    pg.locator(CHAIN).screenshot(path=str(out / f"defect-{tag}-chain.png"))
    info["chain_text"] = " ".join(pg.inner_text(CHAIN).split())

    # 2. третья колонка (переключаем на неё)
    pg.click(LAYER_THREE)
    pg.wait_for_timeout(400)
    info["rows_layer_three"] = pg.eval_on_selector_all(".trow", "els => els.length")
    third = pg.locator(LAYER_THREE)
    box = third.bounding_box()
    if box and box["height"] > 4:
        third.screenshot(path=str(out / f"defect-{tag}-layer-three.png"))
    else:
        # колонка пуста — снимаем область самой колонки, иначе скриншот не сделать
        clip = None
        if box:
            clip = {"x": box["x"], "y": box["y"], "width": max(box["width"], 100), "height": 120}
        pg.screenshot(path=str(out / f"defect-{tag}-layer-three.png"), clip=clip)

    # 3. общий вид страницы
    pg.screenshot(path=str(out / f"defect-{tag}-page.png"), full_page=False)

    # 4. первая колонка для контраста
    pg.click(".layer.one")
    pg.wait_for_timeout(400)
    info["rows_layer_one"] = pg.eval_on_selector_all(".trow", "els => els.length")
    pg.locator(".layer.one").screenshot(path=str(out / f"defect-{tag}-layer-one.png"))

    info["numbers"] = numbers(pg)
    ctx.close()
    return info


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", default="/tmp/audit/v8live")
    parser.add_argument("--out", default="/home/user/verify/1379/screenshots")
    args = parser.parse_args()

    work = pathlib.Path(args.work)
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    report: list[dict] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
        for tag in ("all", "safe", "readOnly"):
            rendered = work / f"render-{tag}.html"
            if not rendered.exists():
                print(f"нет {rendered}")
                continue
            info = shoot(browser, rendered, out, tag)
            model = json.loads((work / f"model-{tag}.json").read_text(encoding="utf-8"))
            info["model"] = {k: model[k] for k in ("allowed", "forbidden", "closed_by_level",
                                                   "available", "served_count")}
            info["matches_model"] = (info["numbers"]["available"] == model["available"]
                                     and info["rows_layer_three"] == model["served_count"])
            report.append(info)
            print(f"[{tag}] шапка: {info['chain_text']}")
            print(f"       ③ строк={info['rows_layer_three']} (модель served={model['served_count']}), "
                  f"совпадает={info['matches_model']}, дублей id#chain={info['chain_duplicated_id']}")
        browser.close()

    (out / "defects.json").write_text(json.dumps(report, ensure_ascii=False, indent=1),
                                       encoding="utf-8")
    print(f"\nснимки: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
