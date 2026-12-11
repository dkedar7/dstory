"""Sweep 2026-12-11.

#71: a scene with no claim of its own was never prose-checked, so "Median
     rent tripled, then fell 40%" over a +13% dataset vetted PASS with no
     note; a claim with no `scene` turned the prose check off silently.
"""
from __future__ import annotations

import importlib
import json

import pytest

from dstory.prep import claim_from, compute_claim, compute_pct_change, operand

vet_mod = importlib.import_module("dstory.vet")

ROWS = [{"date": f"2024-{m:02d}-01", "value": v}
        for m, v in zip(range(1, 7), [1500, 1520, 1560, 1610, 1650, 1700])]
ALT = "Line chart of median rent, January to June 2024."


def _claim(scene="scene-a"):
    # As in the README's first example: no scene, so no `from` either.
    kw = {"scene": scene, "from_": claim_from(
        "pct", after=operand("value", date="2024-06-01"),
        before=operand("value", date="2024-01-01"))} if scene else {}
    return compute_claim(id="c1", text_template="Median rent {phrase} in six months",
                         value=compute_pct_change(after=1700, before=1500), **kw)


def _story(b_headline="Median rent tripled, then fell 40% by June", scene="scene-a",
           claims=True):
    c = _claim(scene)
    return {"meta": {"title": "Rents in 2024", "published": "2026-12-11",
                     "sources": [{"name": "City survey"}]},
            "datasets": {"rents": ROWS},
            "claims": [c] if claims else [],
            "scenes": [
                {"id": "scene-a", "kind": "simple", "dataset": "rents",
                 "headline": c["text"], "alt": ALT, "source_line": "City survey"},
                {"id": "scene-b", "kind": "simple", "dataset": "rents",
                 "headline": b_headline, "alt": ALT, "source_line": "City survey"}]}


def _unchecked(notes):
    return [n for n in notes if n.startswith(vet_mod.UNCHECKED_PROSE_NOTE)]


def test_the_issue_repro_is_noted():
    r = vet_mod.check_data_fidelity("", _story())
    assert r.passed                                   # a note, not a fail: deprecate, never break
    (note,) = _unchecked(r.notes)
    assert "'scene-b'" in note and '"tripled"' in note and '"fell 40%"' in note
    assert "scene='scene-b'" in note


def test_a_scene_with_its_own_claim_is_not_noted():
    r = vet_mod.check_data_fidelity("", _story())
    assert not any("'scene-a'" in n for n in _unchecked(r.notes))


@pytest.mark.parametrize("headline", [
    "Rents in six cities", "Rent reached 12% of income", "A quiet half-year for rent",
    "Median rent was $1,700 in June"])
def test_prose_with_no_change_is_not_noted(headline):
    assert not _unchecked(vet_mod.check_data_fidelity("", _story(headline)).notes)


@pytest.mark.parametrize("headline,said", [
    ("Rent rose 2 points", "rose 2 points"), ("Rent soared 30%", "soared 30%"),
    ("Rent is 5x what it was", "5x"), ("Rent fell by a third", "fell by a third"),
    ("Rent: +13%", "+13%"), ("Rent nearly doubled", "nearly doubled")])
def test_every_change_wording_is_noted(headline, said):
    (note,) = _unchecked(vet_mod.check_data_fidelity("", _story(headline)).notes)
    assert f'"{said}"' in note


def test_a_claim_with_no_scene_gets_a_hint_and_its_story_is_still_noted():
    r = vet_mod.check_data_fidelity("", _story(scene=None))
    assert r.passed
    assert any(n.startswith(vet_mod.SCENELESS_CLAIMS_NOTE) and "'c1'" in n for n in r.notes)
    # No claim has a scene, so neither scene's change is checked.
    a, b = _unchecked(r.notes)
    assert "'scene-a'" in a and "13.3%" in a and "'scene-b'" in b


def test_a_story_with_no_claims_names_its_unchecked_changes():
    r = vet_mod.check_data_fidelity("", _story(claims=False))
    assert [n.split("'")[1] for n in _unchecked(r.notes)] == ["scene-a", "scene-b"]


def test_a_long_list_is_shortened():
    head = "Rent rose 2 points, fell 3 points, doubled, then rose 9% and fell 4%"
    (note,) = _unchecked(vet_mod.check_data_fidelity("", _story(head)).notes)
    assert "(and 2 more)" in note


def test_bundle_and_vet_show_the_note(tmp_path):
    """The issue's CLI repro: bundle warns, vet notes, neither fails."""
    from click.testing import CliRunner
    from dstory.cli import cli

    proj = tmp_path / "rent"
    run = lambda *a: CliRunner().invoke(cli, list(a))  # noqa: E731
    assert run("init", str(proj)).exit_code == 0
    for sid in ("scene-a", "scene-b"):
        assert run("scene", str(proj), sid, "--from", "line-reveal").exit_code == 0
    d = json.loads((proj / "data.json").read_text(encoding="utf-8"))
    s = _story()
    d["meta"].update(s["meta"])
    d["datasets"]["rents"] = ROWS
    d["claims"], d["scenes"] = s["claims"], s["scenes"]
    (proj / "data.json").write_text(json.dumps(d, indent=2), encoding="utf-8")
    b = run("bundle", str(proj))
    assert b.exit_code == 0, b.output
    out = " ".join(b.output.split())
    assert "scene-b" in out and "tripled" in out and "no claim is tied" in out
