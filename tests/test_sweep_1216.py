"""Sweep of 2026-12-16.

#84: a Vizzu scene whose series names a column its dataset lacks (a typo)
is refused at build time with a did-you-mean, the vetter names the column at
every viewport, and a cookbook scene whose config names a missing column
gets a warning.
"""
from __future__ import annotations

import copy
import importlib
import json

import pytest
from click.testing import CliRunner

import dstory
from dstory import Story
from dstory.bundle import bundle
from dstory.cli import cli
from dstory.schema import column_hints

vet = importlib.import_module("dstory.vet")

MIX = [{"year": "2015", "type": "Studio", "value": 40}, {"year": "2015", "type": "1BR", "value": 60},
       {"year": "2024", "type": "Studio", "value": 55}, {"year": "2024", "type": "1BR", "value": 45}]


def vizzu_story(measure: str = "valeu", y: object = None) -> dict:
    return {
        "meta": {"title": "Studios now lead the mix", "sources": [{"name": "x"}]},
        "datasets": {"mix": copy.deepcopy(MIX)},
        "scenes": [{
            "id": "s-viz", "kind": "vizzu", "dataset": "mix",
            "alt": "Bars of unit mix: studios grew from 40 to 55 per cent.",
            "series": [{"name": "year", "type": "dimension"}, {"name": "type", "type": "dimension"},
                       {"name": measure, "type": "measure"}],
            "frames": [{"headline": "Studios now lead", "config": {
                "channels": {"x": "year", "y": y if y is not None else [measure, "type"],
                             "color": "type"},
                "geometry": "rectangle"}}],
        }],
    }


def test_a_mistyped_vizzu_series_is_refused_with_a_did_you_mean():
    issues = Story.model_validate(vizzu_story()).validate_dataset_refs()
    assert issues == ["Scene 's-viz' series 'valeu' is not a column of dataset 'mix' "
                      "(did you mean 'value'?). Columns: year, type, value."]
    assert Story.model_validate(vizzu_story("value")).validate_dataset_refs() == []


def test_the_issue_repro_fails_dstory_bundle(tmp_path):
    project = tmp_path / "rep"
    runner = CliRunner()
    assert runner.invoke(cli, ["init", str(project)]).exit_code == 0
    data = json.loads((project / "data.json").read_text(encoding="utf-8"))
    data.update({k: vizzu_story()[k] for k in ("datasets", "scenes")})
    (project / "data.json").write_text(json.dumps(data), encoding="utf-8")
    res = runner.invoke(cli, ["bundle", str(project)])
    assert res.exit_code != 0
    said = " ".join(res.output.split())
    assert "series 'valeu' is not a column of dataset 'mix'" in said
    assert "did you mean 'value'?" in said
    assert not (project / "dist" / "story.html").exists()


def test_build_refuses_it_too(tmp_path):
    with pytest.raises(ValueError, match="series 'valeu' is not a column"):
        dstory.build(vizzu_story(), tmp_path / "x", vet=False)


def test_a_series_no_frame_draws_is_a_warning_not_an_error(tmp_path):
    """Backward compatible: such a story may paint today, so it still builds."""
    data = vizzu_story("value")
    data["scenes"][0]["series"].append({"name": "Valu", "type": "measure"})
    assert Story.model_validate(data).validate_dataset_refs() == []
    hints = column_hints(data)
    assert len(hints) == 1 and "series 'Valu'" in hints[0] and "did you mean 'value'?" in hints[0]
    res = dstory.build(data, tmp_path / "x", vet=False)
    assert any("series 'Valu'" in w for w in res.bundle.warnings)


def test_a_scene_with_its_own_script_is_warned_not_refused(tmp_path):
    """A renderer of the author's own may build its columns itself."""
    data = vizzu_story()
    js = 'window.STORY.register("s-viz", (mount) => { mount.textContent = "mine"; });'
    res = dstory.build(data, tmp_path / "x", scenes={"s-viz": js}, vet=False)
    assert any("series 'valeu'" in w for w in res.bundle.warnings)
    assert vet.check_vizzu_series(res.html.read_text(encoding="utf-8"), data) == []


def test_an_empty_dataset_and_other_kinds_are_left_alone():
    data = vizzu_story()
    data["datasets"]["mix"] = []
    assert Story.model_validate(data).validate_dataset_refs() == []
    data = vizzu_story()
    data["scenes"][0]["kind"] = "simple"
    assert Story.model_validate(data).validate_dataset_refs() == []


def test_vet_names_the_column_without_a_browser(tmp_path):
    """The gap in the report: at 390 px Vizzu's empty frame (a legend, axis
    labels) holds enough ink to pass the paint check. The static check does
    not depend on the viewport."""
    project = tmp_path / "rep"
    assert CliRunner().invoke(cli, ["init", str(project)]).exit_code == 0
    data = json.loads((project / "data.json").read_text(encoding="utf-8"))
    data.update({k: vizzu_story()[k] for k in ("datasets", "scenes")})
    data["meta"]["title"] = "Studios now lead the mix"
    (project / "data.json").write_text(json.dumps(data), encoding="utf-8")
    out = bundle(project, validate=False).out
    report = vet.vet(out, data=project / "data.json", browser=False)
    fidelity = next(d for d in report.dimensions if d.name == "Data fidelity")
    assert not fidelity.passed
    assert any("series 'valeu' is not a column of dataset 'mix' (did you mean 'value'?)" in i
               and "empty frame" in i for i in fidelity.issues)


def test_a_recipe_column_key_that_is_not_a_column_gets_a_warning(tmp_path):
    rows = [{"month": f"2024-{m:02d}-01", "rents": 1000 + 10 * m} for m in range(1, 7)]
    from dstory.cookbook import recipe_js
    data = {"meta": {"title": "Rents rose", "sources": [{"name": "x"}]},
            "datasets": {"d": rows},
            "scenes": [{"id": "s1", "kind": "simple", "dataset": "d", "headline": "Rents rose",
                        "alt": "Line chart of rents.", "config": {"x": "month", "y": "rent"}}]}
    res = dstory.build(data, tmp_path / "x", scenes={"s1": recipe_js("line-reveal", "s1")}, vet=False)
    hits = [w for w in res.bundle.warnings if "config.y" in w]
    assert len(hits) == 1
    assert "'rent' is not a column of dataset 'd' (did you mean 'rents'?)" in hits[0]
    assert "line-reveal" in hits[0]
    # The right name: no warning.
    data["scenes"][0]["config"]["y"] = "rents"
    res = dstory.build(data, tmp_path / "y", scenes={"s1": recipe_js("line-reveal", "s1")}, vet=False)
    assert not [w for w in res.bundle.warnings if "is not a column" in w]


def test_no_column_warning_on_anything_dstory_writes_itself(tmp_path, recwarn):
    """Every recipe demo and a drafted story: none may be warned about."""
    from dstory.cookbook import RECIPE_DEMOS, recipe_js
    for name, demo in RECIPE_DEMOS.items():
        sid = f"scene-{name}"
        data = {"meta": {"title": f"Cookbook: {name}", "sources": [{"name": "x"}]},
                "scenes": [{"id": sid, "dataset": name, **demo["scene"]}],
                "datasets": {name: demo["dataset"]}}
        res = dstory.build(data, tmp_path / name, scenes={sid: recipe_js(name, sid)}, vet=False)
        assert not [w for w in res.bundle.warnings if "is not a column" in w], name
    import pandas as pd
    df = pd.DataFrame({"year": [2000, 2010, 2020] * 2, "source": ["Coal"] * 3 + ["Wind"] * 3,
                       "share": [31.8, 28.0, 1.8, 0.2, 2.7, 24.0]})
    d = dstory.draft(df, title="Coal fell")
    res = dstory.build(d.story, tmp_path / "drafted", scenes=d.scenes, vet=False)
    assert not [w for w in res.bundle.warnings if "is not a column" in w]
