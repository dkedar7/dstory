"""Sweep 2026-12-13.

#73: a level claim (`from` op "value") was never checked against its own
     text ("West ... at 3,000" with value 300 passed), and the drift check
     read its value as a ratio, so a lowest bar of 300 let "300-fold" pass.
     Also: a share claim may give 52.5 for 52.5%.
"""
from __future__ import annotations

import copy
import importlib

import pytest

vet_mod = importlib.import_module("dstory.vet")

ROWS = [{"region": "North", "revenue": 4200}, {"region": "South", "revenue": 2100},
        {"region": "East", "revenue": 1400}, {"region": "West", "revenue": 300}]
LOW = {"id": "c-rank-low", "text": "West has the lowest revenue, at 300.", "value": 300.0,
       "scene": "scene-rank",
       "from": {"op": "value", "of": {"sum": "revenue", "where": {"region": "West"}},
                "rank": {"by": "region", "is": -1}}}
LEAD = {"id": "c-rank", "text": "North's revenue is 14-fold that of West.", "value": 1300.0,
        "unit": "pct", "scene": "scene-rank",
        "from": {"op": "pct", "after": {"sum": "revenue", "where": {"region": "North"}},
                 "before": {"sum": "revenue", "where": {"region": "West"}}}}


def _story(low_text=None, lead_commentary=None, claims=None):
    low = dict(LOW, text=low_text or LOW["text"])
    lead_c = lead_commentary or LEAD["text"]
    return {"meta": {"title": "Revenue by region", "published": "2026-12-13",
                     "sources": [{"name": "x"}]},
            "datasets": {"rev": copy.deepcopy(ROWS)},
            "claims": claims if claims is not None else [LEAD, low],
            "scenes": [{"id": "scene-rank", "kind": "simple", "dataset": "rev",
                        "headline": "North ranks first", "alt": "Bar chart of revenue.",
                        "source_line": "x",
                        "steps": [{"headline": "North ranks first", "commentary": lead_c},
                                  {"headline": "West ranks last", "commentary": low["text"]}]}]}


def _check(**kw):
    return vet_mod.check_data_fidelity("", _story(**kw))


def test_the_drafted_story_passes():
    assert _check().passed


def test_a_stale_level_in_the_text_blocks():
    r = _check(low_text="West has the lowest revenue, at 3,000.")
    assert not r.passed
    assert any("c-rank-low" in i and '"3,000"' in i for i in r.issues)


def test_a_level_does_not_unlock_a_false_multiple():
    r = _check(lead_commentary="North's revenue is 300-fold that of West.")
    assert not r.passed
    assert any('"300-fold"' in i for i in r.issues)
    # The level is no longer listed as a ratio.
    assert not any("300.00" in i for i in r.issues)


def test_a_level_of_two_does_not_let_doubled_through():
    low = dict(LOW, text="West has the lowest revenue, at 2.", value=2.0)
    rows = copy.deepcopy(ROWS)
    rows[-1]["revenue"] = 2
    d = _story(claims=[low])
    d["datasets"]["rev"] = rows
    d["scenes"][0]["steps"][0]["commentary"] = "North's revenue doubled."
    d["scenes"][0]["steps"][1]["commentary"] = low["text"]
    assert not vet_mod.check_data_fidelity("", d).passed


@pytest.mark.parametrize("text,value,ok", [
    ("West has the lowest revenue, at 300.", 300, True),
    ("North brought in $4.2M", 4.2, True),           # value kept in millions
    ("North brought in $9.9M", 4.2, False),
    ("North brought in 4.2K", 4213, True),
    ("North brought in 4,214", 4213.7, True),
    ("North brought in about 4,000", 4213, True),    # a hedge widens to 10%
    ("North brought in 4,000", 4213, False),
    ("North brought in 1.2 million", 1_234_567, True),
    ("Unemployment was 4.1% in 2024", 4.1, True),
    ("Unemployment was 4.1% in 2024", 0.041, True),
    ("Unemployment was 4.1% in 2024", 5.3, False),
    ("Temperatures hit −12.5 in January", -12.5, True),
])
def test_a_level_claim_text_must_state_its_value(text, value, ok):
    c = {"id": "c1", "text": text, "value": value,
         "from": {"op": "value", "of": {"sum": "v"}}}
    r = vet_mod.Dimension("Data fidelity")
    vet_mod._check_level_claim(r, "c1", c["text"], value)
    assert r.passed is ok, (text, value, r.issues)


def test_a_level_claim_with_no_number_is_noted_not_failed():
    r = vet_mod.Dimension("Data fidelity")
    vet_mod._check_level_claim(r, "c1", "West has the lowest revenue.", 300)
    assert r.passed and r.notes


@pytest.mark.parametrize("value", [0.525, 52.5])
def test_a_share_claim_accepts_either_scale(value):
    rows = [{"k": "a", "v": 52.5}, {"k": "b", "v": 47.5}]
    c = {"id": "c-share", "text": "A brought in 52.5% of revenue.", "value": value,
         "scene": "s", "from": {"op": "share", "part": {"sum": "v", "where": {"k": "a"}},
                                "whole": {"sum": "v"}}}
    d = {"meta": {"title": "Shares", "published": "2026-12-13", "sources": [{"name": "x"}]},
         "datasets": {"d": rows}, "claims": [c],
         "scenes": [{"id": "s", "kind": "simple", "dataset": "d", "headline": c["text"],
                     "alt": "Bars.", "source_line": "x"}]}
    r = vet_mod.check_data_fidelity("", d)
    assert r.passed, r.issues


def test_a_wrong_share_still_fails_on_either_scale():
    rows = [{"k": "a", "v": 52.5}, {"k": "b", "v": 47.5}]
    for value in (0.6, 60.0):
        c = {"id": "c-share", "text": "A brought in 60% of revenue.", "value": value,
             "scene": "s", "from": {"op": "share", "part": {"sum": "v", "where": {"k": "a"}},
                                    "whole": {"sum": "v"}}}
        d = {"meta": {"title": "Shares", "published": "2026-12-13", "sources": [{"name": "x"}]},
             "datasets": {"d": rows}, "claims": [c],
             "scenes": [{"id": "s", "kind": "simple", "dataset": "d", "headline": c["text"],
                         "alt": "Bars.", "source_line": "x"}]}
        assert not vet_mod.check_data_fidelity("", d).passed, value


def test_draft_rank_story_passes_and_a_stale_edit_blocks(tmp_path):
    """The issue's repro, through `dstory draft` itself."""
    pd = pytest.importorskip("pandas")
    from dstory.draft import draft
    df = pd.DataFrame({"region": ["North", "South", "East", "West"],
                       "revenue": [4200, 2100, 1400, 300]})
    d = draft(df, title="Revenue by region")
    assert vet_mod.check_data_fidelity("", d.story).passed
    story = copy.deepcopy(d.story)
    low = next(c for c in story["claims"] if c["id"] == "c-rank-low")
    low["text"] = low["text"].replace("at 300.", "at 3,000.")
    assert "3,000" in low["text"]
    assert not vet_mod.check_data_fidelity("", story).passed
