"""Sweep 2026-12-02.

#55: line-reveal pinned its y axis at 0, so negative values ran off the
bottom of the chart and `dstory draft`'s "Net income turned negative" story
showed no negative. The domain now covers every value and 0, with a zero
line when the data crosses it, and vet fails a line or label cut off by its
own SVG.

#56: brutalist drew lines and labels #FFFF00 on a white card (1.07:1), and
playful-pastel's palette was under 3:1. Every theme's accent now reaches
4.5:1 and every palette colour 3:1 against its chart card, and vet reads
SVG text and line colours, not just HTML text.
"""
from __future__ import annotations

import importlib
import json
from dstory.brand import tomllib
from pathlib import Path

import pytest

from dstory import build, recipe_js

vet_mod = importlib.import_module("dstory.vet")
THEMES = sorted((Path(vet_mod.__file__).parent / "themes").glob("*.toml"))
META = {"title": "Net income", "published": "2026-12-02", "sources": [{"name": "Ledger"}]}
NET = [{"date": f"20{y}-01-01", "value": v}
       for y, v in zip(range(19, 25), (120, 80, 30, -40, -90, -60))]
NEW_DOMAIN = "domain([Math.min(0, lo), Math.max(0, hi)])"
OLD_DOMAIN = "domain([0, d3.max(rows, d => d.y)])"


def _lum(h):
    c = [int(h.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _ratio(a, b):
    x, y = _lum(a), _lum(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


@pytest.mark.parametrize("path", THEMES, ids=[p.stem for p in THEMES])
def test_every_theme_draws_readable_charts(path):
    c = tomllib.loads(path.read_text(encoding="utf-8"))["colors"]
    card = c["bg_elev"]
    assert _ratio(c["accent"], card) >= 4.5, (path.stem, c["accent"])     # labels use it
    for col in c["categorical"]["palette"]:
        assert _ratio(col, card) >= 3.0, (path.stem, col)                  # WCAG 1.4.11


def test_the_recipe_covers_negative_values():
    js = recipe_js("line-reveal", "s")
    assert NEW_DOMAIN in js and OLD_DOMAIN not in js
    assert "line-reveal__zero" in js


@pytest.fixture(scope="module")
def browser():
    pytest.importorskip("playwright.sync_api")
    ok, why = vet_mod.browser_available()
    if not ok:
        pytest.skip(why)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def _build(tmp_path, rows, js, theme=None, extra_head=""):
    meta = dict(META, theme=theme) if theme else META
    story = {"meta": meta, "datasets": {"net": rows},
             "scenes": [{"id": "s", "kind": "simple", "dataset": "net",
                         "headline": "Net income turned negative in 2022",
                         "alt": "Line falling below zero.", "source_line": "Ledger"}]}
    r = build(story, tmp_path / "p", scenes={"s": js}, vendor=True, check_claims=False, vet=False)
    if extra_head:
        r.html.write_text(r.html.read_text(encoding="utf-8").replace(
            "</head>", extra_head + "</head>"), encoding="utf-8")
    (tmp_path / "data.json").write_text(json.dumps(story), encoding="utf-8")
    return r.html


def _audit(browser, html, js):
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.goto(html.as_uri(), wait_until="load")
    page.wait_for_selector("[data-mount='s'] svg path", state="attached", timeout=15000)
    page.wait_for_timeout(1800)
    out = page.evaluate(js)
    page.close()
    return out


@pytest.mark.parametrize("rows", [NET, [dict(r, value=-abs(r["value"]) - 5) for r in NET]],
                         ids=["crosses-zero", "all-negative"])
def test_negative_values_stay_on_the_chart(tmp_path, browser, rows):
    html = _build(tmp_path, rows, recipe_js("line-reveal", "s"))
    assert _audit(browser, html, vet_mod.OFFCHART_AUDIT_JS) == []
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.goto(html.as_uri(), wait_until="load")
    page.wait_for_selector("[data-mount='s'] svg path", state="attached", timeout=15000)
    zero = page.locator("[data-mount='s'] .line-reveal__zero").count()
    page.close()
    assert zero == (1 if rows is NET else 0)


def test_vet_fails_a_line_cut_off_by_its_chart(tmp_path, browser):
    old = recipe_js("line-reveal", "s").replace(NEW_DOMAIN, OLD_DOMAIN)
    html = _build(tmp_path, NET, old)
    found = _audit(browser, html, vet_mod.OFFCHART_AUDIT_JS)
    assert found and found[0][0] == "s" and found[0][1] == "a line or area", found
    report = vet_mod.vet(html, data=tmp_path / "data.json")
    renders = next(d for d in report.dimensions if d.name.startswith("Renders"))
    assert not renders.passed
    assert any("runs" in i and "outside its chart" in i for i in renders.issues), renders.issues


def test_vet_fails_a_yellow_line_on_a_white_card(tmp_path, browser):
    html = _build(tmp_path, NET, recipe_js("line-reveal", "s"), theme="brutalist",
                  extra_head="<style>:root { --accent: #FFFF00 !important; }</style>")
    found = {k: r for _, k, _, r, *_ in _audit(browser, html, vet_mod.SVG_CONTRAST_AUDIT_JS)}
    assert found["line"] < 1.2 and found["text"] < 1.2, found


def test_brutalist_passes_as_shipped(tmp_path, browser):
    html = _build(tmp_path, NET, recipe_js("line-reveal", "s"), theme="brutalist")
    found = _audit(browser, html, vet_mod.SVG_CONTRAST_AUDIT_JS)
    assert found and all(r >= 4.5 for _, _, _, r, *_ in found), found
