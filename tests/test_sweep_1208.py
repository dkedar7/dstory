"""Sweep 2026-12-08.

#66: line-reveal printed 0.22 as "220m" (d3 ",.2s", m = milli); vet fails a
     recipe chart that prints a number with a milli/micro prefix.
#67: draft() compared a rate or percent that does not sum to 100 in relative
     percent ("Unemployment rate rose 50%" for 4.0 -> 6.0); it now uses points.
"""
from __future__ import annotations

import importlib

import pytest

pd = pytest.importorskip("pandas")

import dstory
from dstory import build
from dstory import recipe_js

vet_mod = importlib.import_module("dstory.vet")

JOBS = pd.DataFrame({"year": list(range(2019, 2026)),
                     "unemployment_rate": [4.0, 8.1, 5.4, 3.6, 3.6, 4.0, 6.0]})
REGIONS = pd.DataFrame({"year": [2015, 2015, 2020, 2020, 2024, 2024],
                        "region": ["North", "South"] * 3,
                        "share_pct": [10, 30, 15, 25, 19, 21]})


# ---------- #67 ----------

def _texts(d):
    return {c["id"]: c["text"] for c in d.story["claims"]}


def test_a_rate_is_compared_in_points():
    d = dstory.draft(JOBS, title="Jobs")
    t = _texts(d)
    assert t["c-trend"] == "Unemployment rate rose 2 points between 2019 and 2025"
    assert t["c-trend-peak"] == "It peaked in 2020, then fell 2.1 points by 2025."
    units = {c["unit"] for c in d.story["claims"]}
    assert units == {"pp"}, units
    assert all(c["from"]["op"] == "pp" for c in d.story["claims"])
    assert "unemployment_rate is a rate or percent" in d.explain()
    assert "50%" not in " ".join(t.values())


def test_a_share_that_does_not_sum_to_100_is_compared_in_points():
    t = _texts(dstory.draft(REGIONS, title="Regions"))
    assert t["c-shift"].startswith("North share rose 9 points between 2015 and 2024"), t
    assert t["c-trend"] == "South share fell 9 points between 2015 and 2024"
    assert "90%" not in " ".join(t.values()) and "30%" not in " ".join(t.values())


def test_fractions_are_scaled_to_points():
    df = JOBS.assign(unemployment_rate=JOBS["unemployment_rate"] / 100)
    assert _texts(dstory.draft(df, title="Jobs"))["c-trend"] == \
        "Unemployment rate rose 2 points between 2019 and 2025"


def test_compare_overrides():
    t = _texts(dstory.draft(JOBS, title="Jobs", compare="percent"))
    assert t["c-trend"] == "Unemployment rate rose 50% between 2019 and 2025"
    df = pd.DataFrame({"year": list(range(2019, 2026)), "score": [40, 42, 44, 45, 47, 48, 50]})
    assert _texts(dstory.draft(df, title="S"))["c-trend"].startswith("Score rose 25%")
    assert _texts(dstory.draft(df, title="S", compare="points"))["c-trend"].startswith(
        "Score rose 10 points")
    with pytest.raises(ValueError, match="compare"):
        dstory.draft(JOBS, title="Jobs", compare="pp")


@pytest.mark.parametrize("col,vals", [
    ("deaths_per_1000_rate", [4.0, 8.1, 5.4, 3.6, 3.6, 4.0, 6.0]),   # a per-X rate
    ("heart_rate", [60, 62, 70, 120, 140, 150, 160]),                 # not percent-unit
])
def test_not_every_rate_is_a_percent(col, vals):
    df = pd.DataFrame({"year": list(range(2019, 2026)), col: vals})
    t = _texts(dstory.draft(df, title="R"))
    assert "points" not in t["c-trend"], t


def test_drafted_rate_story_builds_and_passes_claim_checks(tmp_path):
    d = dstory.draft(JOBS, title="Jobs")
    res = build(d.story, tmp_path / "p", scenes=d.scenes, vendor=True, vet=False)
    assert res.html.exists()
    assert vet_mod.check_data_fidelity("", d.story).passed


def test_cli_compare_option(tmp_path, monkeypatch):
    from click.testing import CliRunner
    from dstory.cli import cli
    monkeypatch.chdir(tmp_path)
    JOBS.to_csv("jobs.csv", index=False)
    r = CliRunner().invoke(cli, ["draft", "jobs.csv", "--vendor", "--no-vet",
                                 "--compare", "percent"])
    assert r.exit_code == 0, r.output
    assert "rose 50%" in r.output
    r = CliRunner().invoke(cli, ["draft", "jobs.csv", "--vendor", "--no-vet", "--out", "j2"])
    assert r.exit_code == 0, r.output
    assert "rose 2 points" in r.output


def test_vet_notes_a_pct_claim_on_a_rate_column():
    rows = [{"year": y, "unemployment_rate": v} for y, v in zip(JOBS["year"], JOBS["unemployment_rate"])]
    spec = {"op": "pct", "after": {"sum": "unemployment_rate", "where": {"year": 2025}},
            "before": {"sum": "unemployment_rate", "where": {"year": 2019}}}
    data = {"meta": {"title": "J", "published": "2026-12-08", "sources": [{"name": "x"}]},
            "datasets": {"d": rows},
            "claims": [{"id": "c1", "scene": "s1", "text": "Unemployment rose 50%",
                        "value": 50.0, "unit": "pct", "from": spec}],
            "scenes": [{"id": "s1", "kind": "simple", "dataset": "d",
                        "headline": "Unemployment rose 50%", "alt": "Line.", "source_line": "x"}]}
    dim = vet_mod.check_data_fidelity("", data)
    assert dim.passed, dim.issues
    assert any("named like a rate or percent" in n for n in dim.notes), dim.notes
    assert vet_mod._percent_unit_column({"after": {"sum": "revenue"}}) is None
    assert vet_mod._percent_unit_column({"after": {"sum": "deaths_per_1000_rate"}}) is None


# ---------- #66 ----------

PRICE = [{"date": f"{y}-01-01", "value": v}
         for y, v in [(2020, 0.31), (2021, 0.29), (2022, 0.27), (2023, 0.24), (2024, 0.22)]]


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


def _line(tmp_path, rows, config=None):
    story = {"meta": {"title": "Power", "published": "2026-12-08", "sources": [{"name": "x"}]},
             "datasets": {"d": rows},
             "scenes": [{"id": "s", "kind": "simple", "dataset": "d", "headline": "Prices fell",
                         "alt": "Line.", "source_line": "x", "config": config or {}}]}
    return build(story, tmp_path / "p", scenes={"s": recipe_js("line-reveal", "s")}, vendor=True,
                 check_claims=False, vet=False).html


def _read(browser, html):
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.goto(html.as_uri(), wait_until="load")
    page.wait_for_selector("[data-mount='s'] svg text", state="attached", timeout=15000)
    page.wait_for_timeout(1500)
    texts = page.locator("[data-mount='s'] svg text").evaluate_all(
        "ts => ts.map(t => t.textContent)")
    found = page.evaluate(vet_mod.SI_SMALL_AUDIT_JS)
    page.close()
    return texts, found


def test_values_below_one_print_as_decimals(tmp_path, browser):
    texts, found = _read(browser, _line(tmp_path, PRICE))
    assert found == [], texts
    assert "0.22" in texts and "0.3" in texts, texts
    assert not [t for t in texts if t.endswith("m")], texts


def test_big_values_stay_compact(tmp_path, browser):
    rows = [{"date": f"{y}-01-01", "value": v} for y, v in
            [(2020, 1.2e6), (2021, 2.5e6), (2022, 4.2e6), (2023, 3.1e9)]]
    texts, found = _read(browser, _line(tmp_path, rows))
    assert found == [] and "3.1B" in texts, texts


def test_vet_fails_the_old_default_format(tmp_path, browser):
    html = _line(tmp_path, PRICE, {"format": ",.2s"})
    texts, found = _read(browser, html)
    assert found == [["s", "100m"]], (found, texts)
    assert "s" in vet_mod._recipe_scene_ids(html.read_text(encoding="utf-8"))
