"""#95: a chart label is measured against what is painted under it.

The contrast check read every label against the chart's background, so white
on a dark bar was reported at 1.00:1 and failed the story, and dark text on a
dark bar passed.
"""
from __future__ import annotations

import importlib

import pytest

from dstory import build

vet_mod = importlib.import_module("dstory.vet")

BAR = '<rect x="40" y="40" width="300" height="60" fill="{0}" {1}></rect>'


def _text(fill, x=60, y=78, more="", words="42% of sales"):
    return f'<text x="{x}" y="{y}" fill="{fill}" font-size="16" font-family="Arial" {more}>{words}</text>'


# name: (what is in the drawing, the shape the label is read against, its ratio low..high)
DRAWINGS = {
    "white on a dark bar": (BAR.format("#123a6b", "") + _text("#ffffff"), "rect", 11.0, 11.8),
    "white on a pale bar": (BAR.format("#cfe3ff", "") + _text("#ffffff"), "rect", 1.1, 1.5),
    "dark on a dark bar": (BAR.format("#123a6b", "") + _text("#1a1a1a"), "rect", 1.3, 1.8),
    "white on a circle": ('<circle cx="200" cy="100" r="80" fill="#0b5cad"></circle>'
                          + _text("#ffffff", 200, 105, 'text-anchor="middle"', "$68.7B"), "circle", 6.4, 7.0),
    "beside a bar": (BAR.format("#123a6b", "") + _text("#1a1a1a", 60, 150), "", 17.0, 17.8),
    "a bar painted over the label's place later": (_text("#ffffff") + BAR.format("#123a6b", ""), "", 1.0, 1.01),
    "half off a short bar": ('<rect x="40" y="40" width="70" height="60" fill="#123a6b"></rect>'
                             + _text("#ffffff"), "", 1.0, 1.01),
    "a data point behind one letter": ('<circle cx="75" cy="73" r="4" fill="#1a1a1a"></circle>'
                                       + _text("#1a1a1a"), "", 17.0, 17.8),
    "on a tinted band": (BAR.format("#123a6b", 'fill-opacity="0.1"') + _text("#1a1a1a"), "rect", 13.0, 16.0),
    "on an invisible hover target": (BAR.format("#000000", 'fill-opacity="0"') + _text("#1a1a1a"), "", 17.0, 17.8),
    "in a faded group's bar": ('<g opacity="0.1">' + BAR.format("#123a6b", "") + "</g>"
                               + _text("#ffffff"), "rect", 1.0, 1.4),
    "a halo of its own": (BAR.format("#123a6b", "") + _text(
        "#1a1a1a", more='stroke="#ffffff" stroke-width="3" paint-order="stroke"'), "", 17.0, 17.8),
    "on a gradient": ('<defs><linearGradient id="g"><stop offset="0" stop-color="#0b2a55"></stop>'
                      '<stop offset="1" stop-color="#1b4a85"></stop></linearGradient></defs>'
                      + BAR.format("url(#g)", "") + _text("#ffffff"), "rect", 9.0, 13.0),
    "turned on its side": ('<rect x="100" y="20" width="40" height="170" fill="#123a6b"></rect>'
                           + _text("#ffffff", 0, 0, 'transform="translate(126,170) rotate(-90)"'),
                           "rect", 11.0, 11.8),
    "a whole bar in a moved group": ('<g transform="translate(30,20) scale(0.8)">'
                                     + BAR.format("#123a6b", "") + _text("#ffffff") + "</g>", "rect", 11.0, 11.8),
}


@pytest.fixture(scope="module")
def browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as pw:
        try:
            b = pw.chromium.launch()
        except Exception as e:                       # noqa: BLE001 - no Chromium here
            pytest.skip(f"no Chromium: {e}")
        yield b
        b.close()


def test_a_label_is_read_against_what_is_under_it(browser):
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.set_content("<body style='background:#fff'>" + "".join(
        f'<div data-mount="{name}"><svg width="400" height="200" viewBox="0 0 400 200">{svg}</svg></div>'
        for name, (svg, *_) in DRAWINGS.items()) + "</body>")
    got = {sid: (on, r) for sid, kind, _, r, _, on in page.evaluate(vet_mod.SVG_CONTRAST_AUDIT_JS)
           if kind == "text"}
    page.close()
    assert set(got) == set(DRAWINGS)
    wrong = {name: got[name] for name, (_, on, low, high) in DRAWINGS.items()
             if got[name][0] != on or not low <= got[name][1] <= high}
    assert not wrong, wrong


DRAW = """STORY.register("scene-bar", function draw(mount) {
  const svg = d3.select(mount).append("svg").attr("viewBox", "0 0 600 300").style("width", "100%");
  svg.append("rect").attr("x", 20).attr("y", 60).attr("width", 520).attr("height", 90).attr("fill", "BAR");
  svg.append("text").attr("x", 40).attr("y", 112).attr("font-size", 18).attr("fill", "INK").text("Half of all sales");
  return null;
});
"""


@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("bar,ink,passes", [("#123a6b", "#ffffff", True), ("#123a6b", "#1a1a1a", False),
                                            ("#cfe3ff", "#ffffff", False)],
                         ids=["white-on-dark", "dark-on-dark", "white-on-pale"])
def test_vet_judges_a_bar_label_as_a_reader_sees_it(browser, tmp_path, mode, bar, ink, passes):
    story = {"meta": {"title": "Sales", "theme": "minimal-light", "mode": mode, "published": "2026-12-21",
                      "sources": [{"name": "Test data"}]},
             "scenes": [{"id": "scene-bar", "kind": "simple", "headline": "One product carries the shop",
                         "alt": "One bar, labelled.", "source_line": "Test data", "dataset": "d"}],
             "datasets": {"d": [{"a": 1}]}}
    html = build(story, tmp_path / "p", vendor=True, vet=False,
                 scenes={"scene-bar": DRAW.replace("BAR", bar).replace("INK", ink)}).html
    report = vet_mod.vet(html, data=tmp_path / "p" / "data.json", browser=True)
    said = [i for d in report.dimensions for i in d.issues if "Half of all sales" in i]
    assert bool(said) is not passes, said
    if not passes:
        assert "against the bar it is drawn on" in said[0], said
        assert "Give the label a colour that stands out from it" in said[0], said
