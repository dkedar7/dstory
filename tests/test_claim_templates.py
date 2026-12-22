"""#105: `set_claim` writes a share as the percentage a reader expects.

A share is worked out from 0 to 1. "{value}%" wrote "Wind now makes 0.33% of
the power", which the vetter then refused, blaming the prose dstory had
written. It now writes "33%". The templates that cannot come out right (a
ratio written as a percentage, or a percent format on a value already in
percent) are refused before anything is written, with the one to use.
"""
from __future__ import annotations

import json

import pytest

from dstory import agent
from dstory.agent import _fill_percent

MIX = [{"label": "Gas", "value": 38}, {"label": "Wind", "value": 33},
       {"label": "Nuclear", "value": 25}, {"label": "Coal", "value": 4}]
WIND = {"sum": "value", "where": {"label": "Wind"}}
COAL = {"sum": "value", "where": {"label": "Coal"}}
SHARE = {"op": "share", "part": WIND, "whole": {"sum": "value"}}


@pytest.fixture
def project(tmp_path):
    from dstory.scaffold import init

    init(tmp_path / "p", brand="warm-print")
    r = agent.add_scene("p", "scene-mix", root=tmp_path, recipe="waffle", dataset="mix24", rows=MIX,
                        headline="Gas leads the mix",
                        alt="Waffle chart of 100 squares: gas 38, wind 33, nuclear 25, coal 4.")
    assert r["ok"], r
    return tmp_path


def _claim(root, text, compute=SHARE):
    return agent.set_claim("p", "c-wind", root=root, scene="scene-mix", text=text, compute=compute)


@pytest.mark.parametrize("text,written", [
    ("Wind now makes {value}% of the power", "Wind now makes 33% of the power"),
    ("Wind now makes {value:.0%} of the power", "Wind now makes 33% of the power"),
    ("Wind now makes {value:.1f}% of the power", "Wind now makes 33.0% of the power"),
    ("Wind: {value}%, gas: most of the rest", "Wind: 33%, gas: most of the rest"),
    ("Wind is {value} of the whole", "Wind is 0.33 of the whole"),     # no "%": left as it is
    ("{{value}}% is how {value}% is written", "{value}% is how 33% is written"),
])
def test_a_share_reads_as_a_percentage(project, text, written):
    r = _claim(project, text)
    assert r["ok"], r
    assert r["claim"]["text"] == written
    assert r["claim"]["value"] == pytest.approx(0.33)                 # the number is not changed
    held = agent.update_scene("p", "scene-mix", root=project, headline=r["claim"]["text"])
    assert held["fidelity"]["passed"], held["fidelity"]


@pytest.mark.parametrize("compute,text,says", [
    ({"op": "ratio", "before": COAL, "after": WIND}, "Wind is {value}% of coal",
     "is a ratio (8.25 is after divided by before)"),
    ({"op": "ratio", "before": COAL, "after": WIND}, "Wind is {value:.0%} of coal", "{phrase}"),
    ({"op": "pct", "before": COAL, "after": WIND}, "Wind is {value:.0%} above coal",
     'already in percent (725). Write {value:.0f}% for "725%"'),
    ({"op": "pp", "before": COAL, "after": WIND}, "Wind leads by {value:.0%}",
     "already in percentage points (29)"),
])
def test_a_template_that_cannot_come_out_right_is_refused(project, compute, text, says):
    before = (project / "p" / "data.json").read_text(encoding="utf-8")
    r = _claim(project, text, compute)
    assert not r["ok"] and r["errors"][0]["field"] == "text"
    assert says in r["errors"][0]["message"], r["errors"][0]["message"]
    assert (project / "p" / "data.json").read_text(encoding="utf-8") == before


@pytest.mark.parametrize("compute,text,written", [
    ({"op": "pct", "before": COAL, "after": WIND}, "Wind is {value:.0f}% above coal",
     "Wind is 725% above coal"),
    ({"op": "pp", "before": COAL, "after": WIND}, "Wind leads coal by {value:.0f} points",
     "Wind leads coal by 29 points"),
    ({"op": "value", "of": WIND}, "Wind made {value:.0f}% of the power", "Wind made 33% of the power"),
])
def test_the_other_ops_are_written_as_before(project, compute, text, written):
    r = _claim(project, text, compute)
    assert r["ok"] and r["claim"]["text"] == written


def test_changing_only_the_text_of_a_share_claim(project):
    assert _claim(project, "Wind makes {value:.0%}")["ok"]
    r = agent.set_claim("p", "c-wind", root=project, text="A third: {value}%")
    assert r["ok"] and r["claim"]["text"] == "A third: 33%"
    stored = json.loads((project / "p" / "data.json").read_text(encoding="utf-8"))
    assert stored["claims"][-1]["from"]["op"] == "share"


def test_the_rounding_a_sentence_uses():
    assert _fill_percent("{value}%", 0.3333333, "share", None)[0] == "33.3%"
    assert _fill_percent("{value}%", 0.005, "share", None)[0] == "0.5%"
    assert _fill_percent("{value}%", 1.0, "share", None)[0] == "100%"
    assert _fill_percent("{value:,.2f}%", 0.123456, "share", None)[0] == "12.35%"
    assert _fill_percent("{value!r}%", 0.33, "share", None)[0] == "{value!r}%"   # left to format()
