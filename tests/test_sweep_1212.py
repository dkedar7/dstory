"""Sweep 2026-12-12.

#72: spelled-out percents ("fell ninety percent"), changes against a base
     ("fell to a tenth of its 2015 level", "is now 10% of its 2015 level")
     and some multiples ("is now triple its 2015 level", "is three times
     what it was") passed the drift check with no note.
"""
from __future__ import annotations

import importlib

import pytest

from dstory.prep import compute_claim, compute_pct_change, compute_ratio

vet_mod = importlib.import_module("dstory.vet")


def _claim(value):
    return compute_claim(id="c-coal", scene="s1", text_template="Coal {phrase} since 2015",
                         value=value)


HALF = _claim(compute_pct_change(after=60, before=120))      # -50%
TENTH = _claim(compute_pct_change(after=12, before=120))     # -90%
X88 = _claim(compute_ratio(after=88, before=10))             # 8.8x
X3 = _claim(compute_ratio(after=30, before=10))              # 3x


def _check(commentary, claim):
    data = {"meta": {"title": "Coal's decline", "published": "2026-12-12",
                     "sources": [{"name": "Synthetic"}]},
            "claims": [claim],
            "datasets": {"d": [{"label": "Coal", "start": 120, "end": 60}]},
            "scenes": [{"id": "s1", "kind": "simple", "dataset": "d", "headline": claim["text"],
                        "commentary": commentary, "alt": "Slope chart of coal.",
                        "source_line": "Synthetic"}]}
    return vet_mod.check_data_fidelity("", data)


@pytest.mark.parametrize("text", [
    "Coal fell ninety percent in a decade.", "Coal fell to a tenth of its 2015 level.",
    "Coal is now 10% of its 2015 level.", "Coal is now ten percent of its 2015 level.",
    "Coal is now 10% of the 2015 level.",
    "Coal is a third of what it was.", "Coal is two-thirds of its 2015 level.",
    "Coal dropped eighty per cent."])
def test_the_issue_repro_blocks_against_minus_50(text):
    assert not _check(text, HALF).passed, text


@pytest.mark.parametrize("text", [
    "Coal fell fifty percent.", "Coal fell to half its 2015 level.",
    "Coal is half what it was.", "Coal is now 50% of its 2015 level.",
    "Coal is two quarters of its 2015 level.", "Coal fell by fifty per cent."])
def test_the_true_wordings_pass_against_minus_50(text):
    assert _check(text, HALF).passed, text


@pytest.mark.parametrize("text", [
    "Coal fell ninety percent.", "Coal fell to a tenth of its 2015 level.",
    "Coal is now 10% of its 2015 level.", "Coal is 10% of its former value."])
def test_the_true_wordings_pass_against_minus_90(text):
    assert _check(text, TENTH).passed, text


@pytest.mark.parametrize("text", [
    "grew to three times its 2015 level", "is three times what it was",
    "is now triple its 2015 level", "rose to double its 2015 level",
    "is 3 times its 2015 level", "is now 3x its 2015 level"])
def test_every_n_times_wording_blocks_against_8_8x(text):
    assert not _check(f"Coal {text}.", X88).passed, text


@pytest.mark.parametrize("text", [
    "grew to three times its 2015 level", "is three times what it was",
    "is now triple its 2015 level", "is nearly triple what it was"])
def test_every_n_times_wording_passes_against_3x(text):
    assert _check(f"Coal {text}.", X3).passed, text


@pytest.mark.parametrize("text", [
    "12% of users switched.", "Coal is at its lowest level.", "Coal made up 47% of power.",
    "Coal is 12% of the mix.", "Three times a year the plant shuts.",
    "North made 47% of the total.", "Coal was 30% of their total output.",
    "A third of the total came from coal.", "Half the value came from coal."])
def test_levels_and_shares_are_left_alone(text):
    r = _check(text, HALF)
    assert r.passed, text
    assert not any("cannot read how big" in n for n in r.notes), text


def test_an_unreadable_change_against_a_base_is_noted():
    r = _check("Coal is a fraction of its 2015 level.", HALF)
    assert r.passed
    assert any('"a fraction of its 2015 level"' in n and "not checked" in n for n in r.notes)


def test_a_read_change_is_not_also_noted():
    r = _check("Coal is now 50% of its 2015 level.", HALF)
    assert not any("cannot read how big" in n for n in r.notes)


def test_spelled_out_numbers_become_digits_only_before_a_unit():
    d = vet_mod._digits
    assert d("fell ninety percent") == "fell 90 percent"
    assert d("up twenty-five per cent") == "up 25 per cent"
    assert d("down a hundred percent") == "down 100 percent"
    assert d("rose two points") == "rose 2 points"
    assert d("three times over, a third less") == "three times over, a third less"


def test_unchecked_scene_notes_read_the_new_wordings():
    assert vet_mod.stated_changes("Coal fell ninety percent, to a tenth of its 2015 level") == [
        "fell 90 percent", "a tenth of its 2015 level"]
