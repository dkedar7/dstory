"""Tooltips (#80): pointing at a mark of any recipe names it and its value, by
mouse and by tap in a scroll story, and never as HTML. (By keyboard, the chart
explorer does this: test_e2e_browser.py.)"""
import re
from pathlib import Path

import pytest

from dstory import build, list_recipes, recipe_js
from dstory.cookbook import RECIPE_DEMOS

META = {"title": "Tips", "published": "2027-01-01", "sources": [{"name": "Test data"}]}
NAMES = [r.name for r in list_recipes()]
MINE = """STORY.register("mine", (mount) => {
  const svg = d3.select(mount).append("svg").attr("viewBox", "0 0 300 200");
  const dots = svg.selectAll("circle").data([["<b>one</b>", 60], ["two", 240]]).join("circle")
    .attr("cx", d => d[1]).attr("cy", 100).attr("r", 20).attr("fill", "var(--accent)");
  STORY.tooltip(dots, d => d[0]);
});"""


def test_every_recipe_has_tooltips_and_works_without_them():
    for name in NAMES:
        js = recipe_js(name, "s")
        assert "STORY.tooltip" in js, name
        # A copy put into a project with an older runtime still draws.
        assert "STORY.tooltip?.(" in js or "if (STORY.tooltip)" in js, name


@pytest.fixture(scope="module")
def pw():
    pytest.importorskip("playwright.sync_api")
    from dstory.vet import browser_available
    ok, why = browser_available()
    if not ok:
        pytest.skip(why)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def _story(where: Path, mode: str, off=()):
    scenes, data, js = [], {}, {}
    for name in NAMES:
        demo = RECIPE_DEMOS[name]
        scene = dict(demo["scene"], id=name, dataset=name)
        if name in off:
            scene["tooltip"] = False
        scenes.append(scene)
        data[name] = demo["dataset"]
        js[name] = recipe_js(name, name)
    scenes.append({"id": "mine", "kind": "simple", "headline": "Mine", "alt": "Two dots."})
    js["mine"] = MINE
    res = build({"meta": dict(META, mode=mode), "scenes": scenes, "datasets": data}, where / "p",
                scenes=js, vendor=True, check_claims=False)
    if [w for w in res.bundle.warnings if "Vendor:" in w]:
        pytest.skip("vendoring needs the network at build time")
    return res.html


@pytest.fixture(scope="module")
def stories(tmp_path_factory):
    return {m: _story(tmp_path_factory.mktemp(m), m) for m in ("scroll", "slides")}


def _open(pw, html, **ctx):
    c = pw.new_context(reduced_motion="reduce", **ctx)
    page = c.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.goto(html.as_uri(), wait_until="load")
    page.evaluate("document.fonts && document.fonts.ready")
    return page


def _show(page, sid):
    page.locator(f"[data-mount='{sid}']").scroll_into_view_if_needed()
    page.wait_for_selector(f"[data-mount='{sid}'] svg", timeout=15000)
    page.wait_for_timeout(300)


def _tip(page):
    return page.evaluate("(() => { const t = document.querySelector('.story-tip');"
                         "return t && !t.hidden ? t.textContent : null; })()")


# Where to point: the first mark of each recipe, or a place near it.
MARK = {"bar-steps": "rect.bar", "line-reveal": "path[stroke='var(--accent)']",
        "small-multiples": "circle", "slope-chart": "g.slope circle", "bump-chart": "circle",
        "waffle": "rect.cell", "beeswarm": "circle.bee", "range-dots": ".row__marks",
        "annotated-scatter": "circle.pt", "dot-timeline": ".dot-timeline__marks circle"}


@pytest.mark.parametrize("w,h", [(1280, 900), (390, 844)])
def test_pointing_at_a_mark_names_it_and_its_value(pw, stories, w, h):
    page = _open(pw, stories["scroll"], viewport={"width": w, "height": h})
    for name in NAMES:
        _show(page, name)
        mark = page.locator(f"[data-mount='{name}'] svg {MARK[name]}").first
        mark.scroll_into_view_if_needed()
        box = mark.bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.wait_for_timeout(120)
        tip = _tip(page)
        assert tip, (name, w)
        rows = RECIPE_DEMOS[name]["dataset"]
        words = {str(v) for r in rows for v in r.values() if isinstance(v, str)}
        assert re.search(r"\d", tip) and "NaN" not in tip and "undefined" not in tip, (name, tip)
        assert name in ("line-reveal",) or any(x in tip for x in words), (name, tip)
        r = page.locator(".story-tip").bounding_box()
        assert r["x"] >= 0 and r["x"] + r["width"] <= w and r["y"] >= 0, (name, r)
        page.mouse.move(1, 1)
        page.wait_for_timeout(80)
        assert _tip(page) is None, name
    assert not page.errors, page.errors
    page.context.close()


def test_the_value_is_the_one_in_the_data(pw, stories):
    page = _open(pw, stories["scroll"], viewport={"width": 1280, "height": 900})
    _show(page, "bar-steps")
    rows = RECIPE_DEMOS["bar-steps"]["dataset"]
    cfg = RECIPE_DEMOS["bar-steps"]["scene"].get("config", {})
    label, value = cfg.get("label", "label"), cfg.get("y", "value")
    for i, row in enumerate(rows):
        box = page.locator("[data-mount='bar-steps'] rect.bar").nth(i).bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.wait_for_timeout(80)
        said = _tip(page)
        assert said.startswith(f"{row[label]}: ")
        number = float(re.sub(r"[^\d.\-]", "", said.split(": ")[1].replace("\u2212", "-")))
        assert abs(number - row[value]) <= 0.5
    page.context.close()


def test_in_a_deck_the_arrow_keys_turn_the_page_also_after_a_click(pw, stories):
    page = _open(pw, stories["slides"], viewport={"width": 1280, "height": 800})
    page.wait_for_selector("[data-slide-controls]:not([hidden])")
    at = lambda: int(page.text_content("[data-slide-indicator]").split(" / ")[0])  # noqa: E731
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(900)
    page.mouse.click(640, 500)                 # on the chart: the next slide, as before
    page.wait_for_timeout(900)
    was = at()
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(300)
    assert at() == was + 1
    # Reached with Tab, the chart still has them.
    for _ in range(80):
        page.keyboard.press("Tab")
        if page.evaluate("document.activeElement.dataset.explore || ''"):
            break
    was = at()
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(300)
    assert at() == was
    assert " of " in page.text_content("#dstory-explore-live")
    assert not page.errors, page.errors
    page.context.close()


def test_a_tap_shows_a_value_and_a_tap_elsewhere_hides_it(pw, stories):
    page = _open(pw, stories["scroll"], viewport={"width": 390, "height": 844},
                 has_touch=True, is_mobile=True)
    _show(page, "annotated-scatter")
    page.locator("[data-mount='annotated-scatter'] circle.pt").first.scroll_into_view_if_needed()
    box = page.locator("[data-mount='annotated-scatter'] circle.pt").first.bounding_box()
    page.touchscreen.tap(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.wait_for_timeout(150)
    assert _tip(page)
    page.locator("#annotated-scatter h2").tap()
    page.wait_for_timeout(150)
    assert _tip(page) is None
    page.context.close()


def test_a_script_of_your_own_and_text_that_looks_like_html(pw, stories):
    page = _open(pw, stories["scroll"], viewport={"width": 1280, "height": 900})
    _show(page, "mine")
    page.locator("[data-mount='mine'] circle").first.hover()
    page.wait_for_timeout(120)
    assert _tip(page) == "<b>one</b>"
    assert page.locator(".story-tip b").count() == 0
    page.context.close()


def test_tooltip_false_turns_it_off(pw, tmp_path):
    page = _open(pw, _story(tmp_path, "scroll", off=("waffle",)),
                 viewport={"width": 1280, "height": 900})
    _show(page, "waffle")
    page.locator("[data-mount='waffle'] rect.cell").first.hover()
    page.wait_for_timeout(120)
    assert _tip(page) is None
    page.context.close()


@pytest.mark.parametrize("off", [False, True], ids=["on", "off"])
def test_a_vizzu_chart_names_its_marker(pw, tmp_path, off):
    rows = [{"year": str(y), "source": s, "value": v + i * 10}
            for i, y in enumerate((2022, 2023, 2024)) for s, v in (("Solar", 120), ("Coal", 300))]
    scene = {"id": "v", "kind": "vizzu", "dataset": "rows", "alt": "Columns.", "headline": "Power",
             "series": [{"name": "year", "type": "dimension"}, {"name": "source", "type": "dimension"},
                        {"name": "value", "type": "measure"}],
             "frames": [{"headline": "All of it", "config": {"channels": {
                 "x": "year", "y": ["source", "value"], "color": "source"}, "geometry": "rectangle"}}]}
    if off:
        scene["tooltip"] = False
    res = build({"meta": META, "scenes": [scene], "datasets": {"rows": rows}}, tmp_path / "p",
                vendor=True, check_claims=False)
    if [w for w in res.bundle.warnings if "Vendor:" in w]:
        pytest.skip("vendoring needs the network at build time")
    page = _open(pw, res.html, viewport={"width": 1280, "height": 900})
    page.locator("[data-mount='v']").scroll_into_view_if_needed()
    page.wait_for_selector("[data-mount='v'] canvas, canvas[data-mount='v']", timeout=20000)
    page.wait_for_timeout(2500)
    box = page.locator("[data-mount='v']").bounding_box()
    seen = set()
    for fx in (.25, .35, .45, .5, .55, .65, .75):
        for fy in (.45, .6, .75, .82):
            page.mouse.move(box["x"] + box["width"] * fx, box["y"] + box["height"] * fy)
            page.wait_for_timeout(60)
            seen.add(_tip(page))
    seen.discard(None)
    if off:
        assert not seen
    else:
        assert seen and all(re.fullmatch(r"(20\d\d, (Solar|Coal)|(Solar|Coal), 20\d\d): \d{3}", t)
                            for t in seen), seen
    page.mouse.move(1, 1)
    page.wait_for_timeout(100)
    assert _tip(page) is None
    assert not page.errors, page.errors
    page.context.close()
