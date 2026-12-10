"""Sweep 2026-12-10.

#70: the drift check missed "plummeted 30%", "30% higher", "+30%" and
     "doubling": their direction (and size) went unchecked.
"""
from __future__ import annotations

import importlib

import pytest

from dstory.prep import compute_claim, compute_pct_change, compute_ratio

vet_mod = importlib.import_module("dstory.vet")


def _story(headline, claim):
    return {"meta": {"title": "C", "published": "2026-12-10", "sources": [{"name": "x"}]},
            "datasets": {"d": [{"date": "2023-01-01", "value": 100},
                               {"date": "2024-01-01", "value": 130}]},
            "claims": [claim],
            "scenes": [{"id": "s", "kind": "simple", "dataset": "d", "headline": headline,
                        "commentary": claim["text"] + ".", "alt": "Line.", "source_line": "x"}]}


def _claim(after, before=100, kind=compute_pct_change):
    return compute_claim(id="c1", scene="s", text_template="Churn {phrase} in 2024",
                         value=kind(after=after, before=before))


ROSE, FELL, RATIO = _claim(130), _claim(70), _claim(130, kind=compute_ratio)


def _passes(headline, claim):
    return vet_mod.check_data_fidelity("", _story(headline, claim)).passed


def test_the_issue_repro():
    assert not _passes("Churn plummeted 30% in 2024", ROSE)
    assert _passes("Churn rose 30% in 2024", ROSE)


@pytest.mark.parametrize("verb", [
    "soared", "surged", "spiked", "skyrocketed", "rocketed", "leapt", "rallied", "rebounded",
    "swelled", "ballooned", "expanded", "is 30% higher", "is 30% more", "is 30% larger",
    ": +30%", "30% above last year"])
def test_up_words_are_checked(verb):
    head = f"Churn {verb}" if "30%" in verb else f"Churn {verb} 30%"
    assert not _passes(head, FELL), head           # the claim says it fell
    assert _passes(head, ROSE), head


@pytest.mark.parametrize("verb", [
    "plummeted", "plunged", "dipped", "slipped", "crashed", "eased", "contracted", "shed",
    "was slashed", "was trimmed", "was cut", "was reduced", "is 30% lower", "is 30% less",
    "is 30% smaller", ": -30%", ": −30%", "30% below last year"])
def test_down_words_are_checked(verb):
    head = f"Churn {verb}" if "30%" in verb else f"Churn {verb} 30%"
    assert not _passes(head, ROSE), head
    assert _passes(head, FELL), head


def test_fewer_reads_down():
    assert not _passes("30% fewer customers churned", ROSE)
    assert _passes("30% fewer customers churned", FELL)


@pytest.mark.parametrize("head", ["Sales soared 80%", "Sales surged 80%",
                                  "Sales are 80% higher", "Sales: +80%",
                                  "Sales doubling in one year", "Sales tripling surprised"])
def test_the_size_is_checked_too(head):
    assert not _passes(head, RATIO), head


def test_doubling_matches_a_doubling():
    assert _passes("Sales doubling in one year", _claim(200, kind=compute_ratio))


@pytest.mark.parametrize("text", [
    "Churn is 30%", "30% of customers churned", "down 20-30% in places",
    "Q3-30% was the target", "the lower 30% of earners", "easily 30% of users",
    "It reached 30% in 2024"])
def test_levels_and_ranges_are_left_alone(text):
    assert _passes(text, ROSE), text


def test_points_comparatives_and_signs():
    data =_story("Rate is 2 points lower", {"id": "c1", "scene": "s", "text": "Rate rose 2 points",
                                             "value": 2.0, "unit": "pp"})
    assert not vet_mod.check_data_fidelity("", data).passed
    data["scenes"][0]["headline"] = "Rate: +2 pp"
    assert vet_mod.check_data_fidelity("", data).passed
    data["scenes"][0]["headline"] = "Rate: -2 pp"
    assert not vet_mod.check_data_fidelity("", data).passed


def test_an_unknown_verb_is_noted_not_failed():
    dim = vet_mod.check_data_fidelity("", _story("Churn zoomed 30% in 2024", ROSE))
    assert dim.passed
    assert any('whether "zoomed" means up or down' in n for n in dim.notes), dim.notes
    dim = vet_mod.check_data_fidelity("", _story("Churn reached 30% in 2024", ROSE))
    assert not any("means up or down" in n for n in dim.notes)


def test_claim_text_uses_the_same_verbs():
    bad = dict(ROSE, text="Churn plummeted 30% in 2024")
    dim = vet_mod.check_data_fidelity("", {"claims": [bad]})
    assert not dim.passed, dim.issues


# ---------- #69: dot-timeline within one year ----------

from dstory import build, recipe_js          # noqa: E402

EVENTS = [("2024-01-10", "Beta opens to public"), ("2024-02-20", "Mobile app ships"),
          ("2024-04-02", "Series B announced"), ("2024-05-15", "EU data center live"),
          ("2024-07-01", "Price cut for teams"), ("2024-08-19", "SOC 2 report issued"),
          ("2024-10-08", "API v2 released"), ("2024-11-25", "1M users milestone")]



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


def _timeline(tmp_path, events, js=None, config=None):
    story = {"meta": {"title": "T", "published": "2026-12-10", "sources": [{"name": "x"}]},
             "datasets": {"tl": [{"date": a, "label": b} for a, b in events]},
             "scenes": [{"id": "s", "kind": "simple", "dataset": "tl", "headline": "Launches",
                         "alt": "Timeline.", "source_line": "x", "config": config or {}}]}
    return build(story, tmp_path / "p", scenes={"s": js or recipe_js("dot-timeline", "s")},
                 vendor=True, check_claims=False, vet=False).html


def _audit(browser, html, w=1440):
    page = browser.new_page(viewport={"width": w, "height": 900})
    page.goto(html.as_uri(), wait_until="load")
    page.wait_for_selector("[data-mount='s'] svg text", state="attached", timeout=15000)
    page.wait_for_timeout(1800)
    out = {"ticks": page.locator("[data-mount='s'] .tick text").all_text_contents(),
           "dates": page.locator("[data-mount='s'] .dot-timeline__date").all_text_contents(),
           "rep": page.evaluate(vet_mod.REPEATED_TICKS_AUDIT_JS),
           "off": page.evaluate(vet_mod.OFFCHART_AUDIT_JS),
           "overlap": page.evaluate(vet_mod.TEXT_OVERLAP_AUDIT_JS)}
    page.close()
    return out


@pytest.mark.parametrize("w", [1440, 390])
def test_one_year_timeline_shows_every_date(tmp_path, browser, w):
    got = _audit(browser, _timeline(tmp_path, EVENTS), w)
    assert got["dates"] == ["Jan 10", "Feb 20", "Apr 2", "May 15", "Jul 1", "Aug 19", "Oct 8",
                            "Nov 25"], got
    assert got["ticks"][0] == "2024" and "July" in got["ticks"], got
    assert got["rep"] == [] and got["off"] == [] and got["overlap"] == [], got


@pytest.mark.parametrize("events,dates", [
    ([("2007-06-29", "iPhone"), ("2010-04-03", "iPad"), ("2015-04-24", "Watch")],
     ["Jun 29, 2007", "Apr 3, 2010", "Apr 24, 2015"]),
    ([("2007-01-01", "A"), ("2010-01-01", "B"), ("2015-01-01", "C")], ["2007", "2010", "2015"]),
    ([("2024-01-01", "A"), ("2024-03-01", "B"), ("2024-09-01", "C")], ["Jan", "Mar", "Sep"]),
    ([("2023-11-01", "A"), ("2024-03-01", "B")], ["Nov 2023", "Mar 2024"]),
])
def test_dates_show_at_the_resolution_of_the_data(tmp_path, browser, events, dates):
    got = _audit(browser, _timeline(tmp_path, events))
    assert got["dates"] == dates and got["rep"] == [], got


def test_a_tick_format_is_still_honoured(tmp_path, browser):
    got = _audit(browser, _timeline(tmp_path, EVENTS, config={"tick_format": "%Y"}))
    assert got["dates"] == ["2024"] * 8                       # the author asked for it
    assert got["ticks"] == ["2024"] and got["rep"] == [], got  # but the axis never repeats


def test_vet_fails_an_old_dot_timeline_copy(tmp_path, browser):
    js = recipe_js("dot-timeline", "s")
    old = js.replace("  const tickFmt = cfg.tick_format ? d3.utcFormat(cfg.tick_format) : "
                     "x.tickFormat();", "  const tickFmt = d3.utcFormat(\"%Y\");")
    old = old.replace(".filter((t, i, all) => i === 0 || tickFmt(t) !== tickFmt(all[i - 1]))",
                      "")
    assert old != js
    got = _audit(browser, _timeline(tmp_path, EVENTS, js=old))
    assert got["rep"] and got["rep"][0][:2] == ["s", "2024"], got


def test_a_label_wider_than_the_chart_is_shortened_with_its_title(tmp_path, browser):
    name = "An extraordinarily long milestone name " * 4
    html = _timeline(tmp_path, [("2024-01-10", name.strip()), ("2024-06-10", "Short")])
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.goto(html.as_uri(), wait_until="load")
    page.wait_for_selector("[data-mount='s'] svg text title", state="attached", timeout=15000)
    assert page.locator("[data-mount='s'] svg text title").text_content() == name.strip()
    page.wait_for_timeout(1500)
    assert page.evaluate(vet_mod.OFFCHART_AUDIT_JS) == []
    page.close()


# ---------- #68: chart text on a phone ----------

PRICES = [{"date": f"2024-{m:02d}-01", "value": v}
          for m, v in zip(range(1, 13), [10, 11, 12, 12, 13, 14, 15, 16, 17, 18, 19, 20])]


def _line_story(tmp_path, js):
    story = {"meta": {"title": "Rev", "published": "2026-12-10", "sources": [{"name": "x"}]},
             "datasets": {"rev": PRICES},
             "scenes": [{"id": "s", "kind": "simple", "dataset": "rev", "headline": "Revenue",
                         "alt": "Line.", "source_line": "x"}]}
    return build(story, tmp_path / "p", scenes={"s": js}, vendor=True, check_claims=False,
                 vet=False).html


def _sizes(browser, html, w):
    page = browser.new_page(viewport={"width": w, "height": 844})
    page.goto(html.as_uri(), wait_until="load")
    page.wait_for_selector("[data-mount='s'] svg text", state="attached", timeout=15000)
    page.wait_for_timeout(1500)
    tiny = page.evaluate(vet_mod.TEXT_SIZE_AUDIT_JS, 99.0)      # the smallest, whatever it is
    page.close()
    return tiny[0][1]


def test_the_issue_repro_reads_at_eleven_px(tmp_path, browser):
    assert _sizes(browser, _line_story(tmp_path, recipe_js("line-reveal", "s")), 390) >= 10.5


def test_vet_fails_an_old_fixed_width_copy(tmp_path, browser):
    js = recipe_js("line-reveal", "s")
    old = js.replace("fitWidth(720, 260)", "720")
    assert old != js
    html = _line_story(tmp_path, old)
    assert _sizes(browser, html, 390) < vet_mod.TEXT_SIZE_FLOOR_PX
    assert _sizes(browser, html, 1440) > 11            # desktop is unchanged
    assert "s" in vet_mod._recipe_scene_ids(html.read_text(encoding="utf-8"))


def test_desktop_drawing_is_unchanged(tmp_path, browser):
    html = _line_story(tmp_path, recipe_js("line-reveal", "s"))
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.goto(html.as_uri(), wait_until="load")
    page.wait_for_selector("[data-mount='s'] svg", state="attached", timeout=15000)
    assert page.locator("[data-mount='s'] svg").get_attribute("viewBox") == "0 0 720 400"
    page.close()


def test_the_starter_scenes_draw_at_the_readers_width():
    from importlib.resources import files
    for name in ("example-line-reveal.js", "example-scrolly.js"):
        src = (files("dstory") / "templates" / "scenes" / name).read_text(encoding="utf-8")
        assert "fitWidth(" in src, name
