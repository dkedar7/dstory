"""#89: a claim whose `scene` names no scene.

Such a claim ties nothing, so the scene it was written for is checked
against no claim. The build still succeeds (an old project with a stale
claim must keep building), but the bundle, `dstory vet` and `build()` now
say which claim it is and which scene it probably means."""
import json
import warnings
from pathlib import Path

import pytest
from click.testing import CliRunner

from dstory import build
from dstory.cli import cli
from dstory.vet import (DANGLING_CLAIM_NOTE, UNCHECKED_PROSE_NOTE, check_data_fidelity,
                        dangling_claims, embedded_data)

DOCS = Path(__file__).resolve().parents[1] / "docs"


def _spec(claim_scene, scene_id="scene-saels"):
    return {"meta": {"title": "T", "published": "2026-12-19", "sources": ["x"]},
            "claims": [{"id": "c", "text": "Sales tripled", "value": 3.0, "unit": "ratio",
                        "scene": claim_scene}],
            "scenes": [{"id": scene_id, "headline": "Sales tripled",
                        "commentary": "Sales tripled."}]}


def _notes(spec, start):
    return [n for n in check_data_fidelity("", spec).notes if n.startswith(start)]


def test_a_mistyped_claim_scene_is_named_with_the_scene_it_probably_means():
    notes = _notes(_spec("scene-sales"), DANGLING_CLAIM_NOTE)
    assert len(notes) == 1
    assert "claim 'c' names scene 'scene-sales'" in notes[0]
    assert "(did you mean 'scene-saels'?)" in notes[0]


def test_the_unchecked_scene_note_points_at_the_claim_not_at_registering_one():
    (note,) = _notes(_spec("scene-sales"), UNCHECKED_PROSE_NOTE)
    assert "scene 'scene-saels' says \"tripled\"" in note
    assert "Register a claim" not in note
    assert "Claim 'c' names scene 'scene-sales', which does not exist" in note
    assert "change its `scene` to 'scene-saels'" in note


def test_a_claim_scene_that_resembles_no_scene_gets_no_guess():
    (note,) = _notes(_spec("intro"), DANGLING_CLAIM_NOTE)
    assert "claim 'c' names scene 'intro'" in note and "did you mean" not in note
    # Nothing ties the scene's own words to the claim, so the old advice stands.
    (unchecked,) = _notes(_spec("intro"), UNCHECKED_PROSE_NOTE)
    assert "Register a claim with scene='scene-saels'" in unchecked


def test_scene_ids_differ_by_case_is_a_typo_too():
    (note,) = _notes(_spec("Scene-Saels"), DANGLING_CLAIM_NOTE)
    assert "(did you mean 'scene-saels'?)" in note


def test_a_claim_that_names_its_scene_gets_no_note():
    spec = _spec("scene-saels")
    assert dangling_claims(spec) == []
    assert _notes(spec, DANGLING_CLAIM_NOTE) == []
    assert _notes(spec, UNCHECKED_PROSE_NOTE) == []


def test_a_claim_with_no_scene_is_not_a_dangling_one():
    spec = _spec("x")
    del spec["claims"][0]["scene"]
    assert dangling_claims(spec) == []


def test_every_dangling_claim_is_listed():
    spec = _spec("scene-sales")
    spec["claims"].append({"id": "d", "text": "Costs fell 10%", "value": -10.0, "unit": "%",
                           "scene": "costs"})
    assert [(c, named) for c, named, _ in dangling_claims(spec)] == [
        ("c", "scene-sales"), ("d", "costs")]
    assert len(_notes(spec, DANGLING_CLAIM_NOTE)) == 2


def test_build_still_succeeds_and_warns(tmp_path):
    """Deprecate, never break: the story builds as before, with a warning."""
    with pytest.warns(UserWarning, match="claim 'c' names scene 'scene-sales'"):
        res = build(_spec("scene-sales"), tmp_path / "typo", vet=True, browser=False)
    assert res.html.exists() and res.report.passed
    assert any(w.startswith(DANGLING_CLAIM_NOTE) for w in res.bundle.warnings)
    fidelity = next(d for d in res.report.dimensions if d.name == "Data fidelity")
    assert any(n.startswith(DANGLING_CLAIM_NOTE) for n in fidelity.notes)


def test_build_warns_when_there_is_no_scene_to_suggest(tmp_path):
    with pytest.warns(UserWarning, match="claim 'c' names scene 'intro'"):
        build(_spec("intro"), tmp_path / "typo", vet=False)


def test_a_story_with_no_typo_builds_without_that_warning(tmp_path):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        build(_spec("scene-saels"), tmp_path / "fine", vet=False)
    assert not [w for w in caught if "names scene" in str(w.message)]


def test_dstory_bundle_and_vet_print_the_note(tmp_path):
    with pytest.warns(UserWarning, match="names scene"):
        build(_spec("scene-sales"), tmp_path / "typo", vet=False)
    runner = CliRunner()
    out = " ".join(runner.invoke(cli, ["bundle", str(tmp_path / "typo")]).output.split())
    assert "claim 'c' names scene 'scene-sales'" in out and "did you mean 'scene-saels'" in out
    res = runner.invoke(cli, ["vet", str(tmp_path / "typo" / "dist" / "story.html"),
                              "--data", str(tmp_path / "typo" / "data.json"), "--no-browser",
                              "--json"])
    report = json.loads(res.output)
    notes = [n for d in report["dimensions"] for n in d["notes"]]
    assert any(n.startswith(DANGLING_CLAIM_NOTE) and "'scene-sales'" in n for n in notes)


def test_nothing_in_the_docs_gallery_has_a_dangling_claim():
    """The false-alarm pass: every committed story, recipe and figure page."""
    pages = sorted(p for folder in ("stories", "gallery", "figures", "evidence")
                   for p in (DOCS / folder).rglob("*.html"))
    seen = 0
    for page in pages:
        data = embedded_data(page.read_text(encoding="utf-8"))
        if not data:
            continue
        seen += 1
        assert dangling_claims(data) == [], page.name
    assert seen >= 20


def test_what_dstory_draft_writes_has_no_dangling_claim():
    pd = pytest.importorskip("pandas")
    from dstory import draft
    for csv in sorted((DOCS / "stories" / "data").glob("*.csv")):
        d = draft(pd.read_csv(csv), title=csv.stem)
        assert dangling_claims(d.story) == [], csv.name


# A claim with a recipe (`from`) reads its scene's dataset, so a mistyped
# scene already stopped the build. The message used to say "names dataset None".

def _drafted():
    pd = pytest.importorskip("pandas")
    from dstory import draft
    return draft(pd.DataFrame({"year": [2000, 2001, 2002, 2003], "sales": [10, 14, 22, 30]}),
                 title="Sales").story


def test_a_recipe_claim_with_a_mistyped_scene_says_which_scene_it_means():
    story = _drafted()
    for c in story["claims"]:
        c["scene"] = "scene-trned"
    issues = check_data_fidelity("", story).issues
    assert issues and all("names scene 'scene-trned', which is not a scene in data.json "
                          "(did you mean 'scene-trend'?)" in i for i in issues)
    assert not any("dataset None" in i for i in issues)


def test_a_recipe_claim_with_a_mistyped_scene_still_stops_the_build(tmp_path):
    from dstory.bundle import ClaimDriftError
    story = _drafted()
    for c in story["claims"]:
        c["scene"] = "scene-trned"
    with pytest.raises(ClaimDriftError, match="did you mean 'scene-trend'"):
        build(story, tmp_path / "typo", vet=False)


def test_a_recipe_with_no_dataset_anywhere_says_so():
    story = _drafted()
    story["scenes"][0].pop("dataset")
    issues = check_data_fidelity("", story).issues
    assert any("its `from` names no dataset and its scene has none" in i for i in issues)
    assert not any("dataset None" in i for i in issues)


def test_a_recipe_that_names_a_missing_dataset_keeps_its_message():
    story = _drafted()
    story["claims"][0]["from"]["dataset"] = "nope"
    issues = check_data_fidelity("", story).issues
    assert any("its `from` names dataset 'nope', which is not in data.json" in i for i in issues)
