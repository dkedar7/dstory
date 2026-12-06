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
    assert any("biggest shift" in c["text"] for c in d.story["claims"])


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
