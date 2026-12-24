"""Sweep 2026-12-06 (covers the issues filed Dec 3-6).

#59: draft() gave "Profit rose 140%, the biggest shift" for a series that
went below zero between its endpoints, and no scene showed the loss.
"""
from __future__ import annotations

import importlib

import pytest

pd = pytest.importorskip("pandas")

import dstory
from dstory.draft import _dip

vet_mod = importlib.import_module("dstory.vet")
PNL = pd.DataFrame({"year": list(range(2015, 2025)),
                    "profit": [5, 3, 1, -2, -4, -1, 2, 6, 9, 12],
                    "cost": [50, 52, 55, 60, 62, 61, 63, 66, 70, 71]})


@pytest.mark.parametrize("values,want", [
    ([5, 3, -2, -4, 1, 12], (2, 3, "negative")),
    ([-5, 2, -1], (1, 1, "positive")),
    ([5, -1, -3], None),               # ends below zero: an endpoint crossing (#17)
    ([5, 6, 7], None),
    ([5, float("nan"), 7], None),
])
def test_dip(values, want):
    assert _dip(values) == want


def test_the_issue_repro_tells_the_crossing():
    d = dstory.draft(PNL, title="Profit and cost")
    scenes = {s["id"]: s for s in d.story["scenes"]}
    trend, shift = scenes["scene-trend"], scenes["scene-shift"]
    assert trend["headline"] == "Profit turned negative in 2018 and recovered to 12 by 2024"
    assert trend["commentary"] == "It was below zero from 2018 to 2020."
    assert "dipping to -4 in 2019" in trend["alt"]
    # The trend scene draws profit, so the loss is on screen.
    rows = d.story["datasets"][trend["dataset"]]
    assert min(r["value"] for r in rows) == -4
    texts = " ".join(c["text"] for c in d.story["claims"])
    assert "140%" not in texts and "biggest" not in texts, texts
    assert "below zero in between" in shift["alt"]
    assert "turned negative in 2018" in shift["commentary"]
    assert "follows profit, which crossed zero" in d.explain()


def test_a_series_that_never_crosses_still_gets_its_percent():
    df = PNL.assign(profit=[5, 6, 7, 8, 9, 10, 11, 12, 13, 14])
    d = dstory.draft(df, title="Profit and cost")
    assert any("biggest percentage change" in c["text"] for c in d.story["claims"])   # #106


def test_vet_notes_a_pct_claim_that_spans_a_crossing():
    rows = [{"year": y, "value": v} for y, v in zip(range(2015, 2025), PNL["profit"])]
    spec = {"op": "pct", "after": {"sum": "value", "where": {"year": 2024}},
            "before": {"sum": "value", "where": {"year": 2015}}}
    data = {"meta": {"title": "P", "published": "2026-12-06", "sources": [{"name": "x"}]},
            "datasets": {"d": rows},
            "claims": [{"id": "c1", "scene": "s1", "text": "Profit rose 140% between 2015 and 2024",
                        "value": 140.0, "unit": "pct", "from": spec}],
            "scenes": [{"id": "s1", "kind": "simple", "dataset": "d",
                        "headline": "Profit rose 140% between 2015 and 2024", "alt": "Line.",
                        "source_line": "x"}]}
    dim = vet_mod.check_data_fidelity("", data)
    assert dim.passed, dim.issues
    assert any("crossed zero in between (year = 2018)" in n for n in dim.notes), dim.notes
    rows[3]["value"] = rows[4]["value"] = rows[5]["value"] = 1
    dim = vet_mod.check_data_fidelity("", data)
    assert not any("crossed zero" in n for n in dim.notes)


# ---------- #61: vet fails labels printed over each other ----------

from dstory import build, recipe_js          # noqa: E402

DOTS = [{"label": c, "start": s, "end": e} for c, s, e in
        zip(["Albany", "Boise", "Camden", "Dayton", "Eugene", "Fresno", "Gary", "Hilo", "Irvine"],
            [40, 55, 30, 62, 48, 35, 70, 44, 52], [46, 60, 38, 10, 50, 41, 75, 47, 58])]
PAD = "if (pad > 0) x.range([Math.min(pad, w / 3), w]);"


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


def _dots(tmp_path, js):
    story = {"meta": {"title": "Rents", "published": "2026-12-06", "sources": [{"name": "x"}]},
             "datasets": {"d": DOTS},
             "scenes": [{"id": "s", "kind": "simple", "dataset": "d", "headline": "Dayton fell most",
                         "alt": "Dots.", "source_line": "x"}]}
    return build(story, tmp_path / "p", scenes={"s": js}, vendor=True, check_claims=False,
                 vet=False).html


def _overlaps(browser, html):
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.goto(html.as_uri(), wait_until="load")
    page.wait_for_selector("[data-mount='s'] svg text", state="attached", timeout=15000)
    page.wait_for_timeout(1800)
    out = page.evaluate(vet_mod.TEXT_OVERLAP_AUDIT_JS)
    page.close()
    return out


def test_range_dots_keeps_the_value_off_the_row_label(tmp_path, browser):
    js = recipe_js("range-dots", "s")
    assert PAD in js
    assert _overlaps(browser, _dots(tmp_path, js)) == []


def test_vet_fails_an_old_range_dots_copy(tmp_path, browser):
    html = _dots(tmp_path, recipe_js("range-dots", "s").replace(PAD, ""))
    assert _overlaps(browser, html) == [["s", "Dayton", "10"]]
    assert "s" in vet_mod._recipe_scene_ids(html.read_text(encoding="utf-8"))


# ---------- #62: the drafted commentary says where zero is ----------

def test_draft_names_the_panels_that_go_below_zero():
    rows = [(y, r, v) for r, vals in (("North", [30, 20, 10, 0, -10, -20]),
                                      ("South", [25, 22, 18, 15, 12, 10]),
                                      ("East", [10, 5, 0, -5, -8, -12]),
                                      ("West", [40, 38, 35, 30, 28, 25]))
            for y, v in zip(range(2019, 2025), vals)]
    d = dstory.draft(pd.DataFrame(rows, columns=["year", "region", "profit"]), title="Profit")
    panels = next(s for s in d.story["scenes"] if s["id"] == "scene-panels")
    assert "heights compare directly" not in panels["commentary"]
    assert "the darker rule in each panel is zero" in panels["commentary"]
    assert panels["commentary"].endswith("and East and North go below it.")


# ---------- #63: brand colors are validated; the palette always has 7 ----------

from dstory import Brand                     # noqa: E402
from dstory.brand import is_color            # noqa: E402


@pytest.mark.parametrize("v,ok", [
    ("#FF6B35", True), ("#f63", True), ("#FF6B3580", True), ("rgb(1 2 3)", True),
    ("oklch(60% 0.2 30)", True), ("var(--ink)", True), ("rebeccapurple", True),
    ("color-mix(in srgb, red 30%, white)", True),
    ("#FF6B3", False), ("notacolor", False), ("", False), (12, False), ("#GGGGGG", False),
])
def test_is_color(v, ok):
    assert is_color(v) is ok


def test_a_short_palette_is_filled_from_its_base(tmp_path):
    t = tmp_path / "acme.toml"
    t.write_text('[brand]\nname = "Acme Dark"\nextends = "editorial-noir"\n'
                 '[colors.categorical]\npalette = ["#FF6B35", "#3A86FF", "#FFBE0B"]\n',
                 encoding="utf-8")
    with pytest.warns(UserWarning, match="has 3 colors; recipes use 7"):
        b = Brand.from_toml(t)
    pal = b.colors["categorical"]["palette"]
    assert pal[:3] == ["#FF6B35", "#3A86FF", "#FFBE0B"] and len(pal) == 7
    assert len(set(p.lower() for p in pal)) == 7
    css = b.css()
    for i in range(1, 8):
        assert f"--cat-{i}:" in css


def test_css_always_defines_seven_even_from_a_raw_config():
    b = Brand(config={"colors": {"categorical": {"palette": ["#111111"]}}}, name="raw")
    assert all(f"--cat-{i}:" in b.css() for i in range(1, 8))


@pytest.mark.parametrize("body,bad", [
    ('[colors]\naccent = "#FF6B3"\n', "colors.accent = '#FF6B3'"),
    ('[colors.categorical]\npalette = ["#FF6B35", "nope"]\n', "palette[1] = 'nope'"),
])
def test_a_bad_color_is_a_clear_error(tmp_path, body, bad):
    t = tmp_path / "typo.toml"
    t.write_text('[brand]\nname = "Typo"\nextends = "minimal-light"\n' + body, encoding="utf-8")
    with pytest.raises(ValueError, match="not a CSS color") as e:
        Brand.from_toml(t)
    assert bad in str(e.value)
    with pytest.raises(ValueError, match="notacolor"):
        Brand.from_preset("editorial-noir").extend(accent="notacolor")


def test_vet_fails_a_theme_with_too_few_palette_colors():
    html = ('<style>:root{--cat-1:#f00;--cat-2:#0f0;--cat-3:#00f;}</style>'
            '<script>// recipe: waffle\nSTORY.register("mix", function draw(){});</script>')
    data = {"scenes": [{"id": "mix", "kind": "simple", "dataset": "mix"}],
            "datasets": {"mix": [{"label": "Gas", "value": 40}, {"label": "Coal", "value": 25},
                                 {"label": "Wind", "value": 20}, {"label": "Solar", "value": 15}]}}
    (issue,) = vet_mod.check_palette_reuse(html, data)
    assert "defines only 3 palette colors" in issue and "Solar is drawn black" in issue
    full = html.replace("--cat-3:#00f;", "--cat-3:#00f;--cat-4:#ff0;--cat-5:#0ff;"
                                          "--cat-6:#f0f;--cat-7:#888;")
    assert vet_mod.check_palette_reuse(full, data) == []
