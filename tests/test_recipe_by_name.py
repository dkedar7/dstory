"""build(scenes={"s1": "line-reveal"}) names a recipe (#108)."""
from __future__ import annotations

import importlib

import pytest

import dstory
from dstory import recipe_js
from dstory.cookbook import scene_source


def story():
    return {"meta": {"title": "T", "sources": [{"name": "Example"}]},
            "scenes": [{"id": "s1", "dataset": "d", "headline": "Up", "alt": "Line rising.",
                        "config": {"x": "date", "y": "value"}}],
            "datasets": {"d": [{"date": "2024-01-01", "value": 1},
                               {"date": "2024-02-01", "value": 3}]}}


def test_a_recipe_name_writes_that_recipe(tmp_path):
    dstory.build(story(), tmp_path / "rec", scenes={"s1": "line-reveal"}, vet=False)
    written = (tmp_path / "rec" / "scenes" / "s1.js").read_text(encoding="utf-8")
    assert written == recipe_js("line-reveal", "s1")
    assert "__SCENE_ID__" not in written


@pytest.mark.parametrize("given", ["  line-reveal\n", "Line-Reveal"])
def test_spacing_and_case_do_not_matter(given):
    assert scene_source("s2", given) == recipe_js("line-reveal", "s2")


@pytest.mark.parametrize("typo, closest", [("line-revael", "line-reveal"),
                                           ("beeswarms", "beeswarm"),
                                           ("bumpchart", "bump-chart")])
def test_a_misspelt_recipe_is_refused_with_the_closest(tmp_path, typo, closest):
    with pytest.raises(ValueError) as e:
        dstory.build(story(), tmp_path / "rec", scenes={"s1": typo}, vet=False)
    msg = str(e.value)
    assert f"Did you mean {closest!r}?" in msg
    assert "line-reveal" in msg and "waffle" in msg           # the list
    assert not (tmp_path / "rec" / "dist").exists()


def test_a_word_like_no_recipe_gets_the_list_and_no_guess():
    with pytest.raises(ValueError) as e:
        scene_source("s1", "zzzz")
    assert "Did you mean" not in str(e.value) and "The recipes are:" in str(e.value)


@pytest.mark.parametrize("js", [
    "dstory.registerScene('s1', { render() {} });",
    "// line-reveal\n",
    "line_reveal()",
    "",
])
def test_javascript_is_written_byte_for_byte(js):
    assert scene_source("s1", js) == js


def test_the_issue_snippet_draws_and_vets_in_a_browser(tmp_path):
    ok, why = importlib.import_module("dstory.vet").browser_available()
    if not ok:
        pytest.skip(f"no browser: {why}")
    s = story()
    del s["scenes"][0]["config"]                      # exactly the snippet in #108
    res = dstory.build(s, tmp_path / "rec", scenes={"s1": "line-reveal"}, vet=True, browser=True)
    issues = [i for d in res.report.dimensions for i in d.issues]
    assert res.passed, issues
    assert not res.report.skipped
