"""Focus scenes (#79, milestone 1): a camera over one picture.

What the bundle refuses, what the vetter says without a browser, the CLI and
the MCP path, and build() with a matplotlib figure. What a reader sees in a
browser (the camera at each step, slides, a phone, reduced motion) is in
tests/test_e2e_matrix.py, and the vetter's browser checks are at the end.
"""
from __future__ import annotations

import copy
import importlib
import json
import os
import shutil
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

import dstory
from dstory.schema import Story, focus_issues, unknown_key_hints

vet_mod = importlib.import_module("dstory.vet")
FIXTURE = Path(__file__).parent / "fixtures" / "focus-sample.svg"
META = {"title": "Focus", "published": "2026-12-22", "sources": [{"name": "Test data"}]}
STEPS = [
    {"headline": "The fall starts high", "zoom_to": "#peak", "highlight": "#fall"},
    {"headline": "The lower right corner", "zoom_to": [0.5, 0.5, 1.0, 1.0]},
    {"headline": "Over to the left", "pan_to": [0.25, 0.75]},
    {"headline": "The whole picture", "scale": 1, "highlight": [".dot", "#rise"]},
]


def focus_story(steps=None, figure=None, **extra):
    scene = {"id": "z", "kind": "focus", "headline": "A camera over a picture",
             "figure": str(figure or FIXTURE), "alt": "Two lines: one falls, one rises.",
             "steps": copy.deepcopy(STEPS if steps is None else steps), **extra}
    return {"meta": dict(META), "scenes": [scene]}


def issues(story, own=False):
    s = Story.model_validate(story)
    return focus_issues(s.scenes[0], own_renderer=own)


# ---------------------------------------------------------------- the schema

def test_a_good_focus_scene_has_no_issues():
    assert issues(focus_story()) == []


def test_a_focus_scene_needs_a_picture_and_steps():
    story = focus_story()
    del story["scenes"][0]["figure"]
    assert "has no figure" in issues(story)[0]
    assert issues(story, own=True) == []            # a scene script may bring the picture
    assert "has no steps" in issues(focus_story(steps=[]))[0]


@pytest.mark.parametrize("step,said", [
    ({"headline": "x", "scale": 0}, "scale is 0"),
    ({"headline": "x", "scale": 13}, "up to 12"),
    ({"headline": "x", "scale": "2"}, "scale is '2'"),
    ({"headline": "x", "zoom_to": ""}, "zoom_to is empty"),
    ({"headline": "x", "zoom_to": [0.1, 0.2, 0.3]}, "zoom_to"),
    ({"headline": "x", "zoom_to": [0.8, 0.2, 0.3, 0.9]}, "x0 < x1"),
    ({"headline": "x", "zoom_to": ["#a", "#b"]}, "zoom_to"),       # one target to zoom to
    ({"headline": "x", "highlight": [1, 2]}, "highlight"),
    ({"headline": "x", "pan_to": [0.5, 1.5], "scale": 2}, "pan_to is [0.5, 1.5]"),
    ({"headline": "x", "pan_to": [0.5, 0.5]}, "pans at scale 1"),
])
def test_what_a_focus_step_cannot_be(step, said):
    got = issues(focus_story(steps=[step]))
    assert len(got) == 1 and said in got[0], got
    assert got[0].startswith("Scene 'z' step 1"), got


def test_a_pan_after_a_zoom_is_fine_and_after_scale_1_is_not():
    zoom = {"headline": "a", "zoom_to": "#peak"}
    pan = {"headline": "b", "pan_to": [0.3, 0.3]}
    assert issues(focus_story(steps=[zoom, pan])) == []
    got = issues(focus_story(steps=[zoom, {"headline": "c", "scale": 1}, pan]))
    assert len(got) == 1 and "step 3 pans at scale 1" in got[0], got


def test_a_photo_has_no_parts_to_name(tmp_path):
    png = tmp_path / "photo.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 32)
    got = issues(focus_story(steps=[{"headline": "x", "zoom_to": "#peak"}], figure=png))
    assert len(got) == 1 and "is a photo" in got[0] and "[x0, y0, x1, y1]" in got[0], got
    ok = [{"headline": "x", "zoom_to": [0.1, 0.1, 0.4, 0.4], "highlight": [0.2, 0.2, 0.3, 0.3]}]
    assert issues(focus_story(steps=ok, figure=png)) == []


def test_camera_keys_mean_nothing_in_other_kinds_and_get_a_warning():
    """Backward compatible: a scrolly step may carry keys of its own for its
    script (a step's `scale` is a fair one), so nothing is refused; the three
    that only a focus scene reads get a warning."""
    story = {"meta": dict(META), "scenes": [{
        "id": "s", "kind": "scrolly", "headline": "Steps", "steps": [
            {"headline": "a", "zoom_to": "#peak", "scale": 2}, {"headline": "b"}]}]}
    s = Story.model_validate(story)
    assert focus_issues(s.scenes[0]) == []
    hints = unknown_key_hints(story)
    assert any("zoom_to" in h and "focus" in h for h in hints), hints
    assert not any("'scale'" in h for h in hints), hints


# ---------------------------------------------------------------- bundling

def test_bundle_refuses_a_focus_scene_it_cannot_show(tmp_path):
    with pytest.raises(Exception) as e:
        dstory.build(focus_story(steps=[]), tmp_path / "p", vet=False)
    assert "has no steps" in str(e.value)


def test_the_bundle_keeps_the_parts_a_step_names(tmp_path):
    result = dstory.build(focus_story(), tmp_path / "p", vet=False)
    html = result.html.read_text(encoding="utf-8")
    for part in ("peak", "fall", "rise"):
        assert f'id="fig-z-{part}"' in html, part
    data = vet_mod.embedded_data(html)
    assert data["scenes"][0]["steps"][0]["zoom_to"] == "#peak"     # as the author wrote it
    report = vet_mod.vet(result.html, data=tmp_path / "p" / "data.json", browser=False)
    assert report.passed, [i for d in report.dimensions for i in d.issues]


def test_a_focus_scene_with_chrome_off_has_no_text_to_vet():
    story = focus_story(chrome=False)
    story["scenes"][0]["headline"] = "Wind tripled"               # hidden: not the reader's text
    assert "Wind tripled" not in vet_mod._story_prose(story)
    assert "The fall starts high" in vet_mod._story_prose(story)  # the steps still show


# ---------------------------------------------------------------- the static check

def _static(tmp_path, steps=None, figure=None):
    result = dstory.build(focus_story(steps=steps, figure=figure), tmp_path / "p", vet=False)
    html = result.html.read_text(encoding="utf-8")
    return vet_mod.check_focus(html, vet_mod.embedded_data(html))


def test_the_static_check_names_a_part_the_picture_does_not_have(tmp_path):
    got = _static(tmp_path, steps=[{"headline": "x", "zoom_to": "#peek", "highlight": "#fal"}])
    assert len(got) == 2, got
    assert "zoom_to names '#peek'" in got[0] and "Did you mean '#peak'?" in got[0], got
    assert "highlight names '#fal'" in got[1] and "Did you mean '#fall'?" in got[1], got


def test_the_static_check_passes_selectors_it_cannot_judge(tmp_path):
    """A class or an element selector is left to the browser check."""
    steps = [{"headline": "x", "zoom_to": "#peak", "highlight": [".dot", "path"]}]
    assert _static(tmp_path, steps=steps) == []


def test_the_static_check_reads_both_drawings(tmp_path):
    narrow = tmp_path / "narrow.svg"
    narrow.write_text(FIXTURE.read_text(encoding="utf-8").replace('id="peak"', 'id="top"'),
                      encoding="utf-8")
    story = focus_story()
    story["scenes"][0]["figure"] = {"src": str(FIXTURE), "narrow": str(narrow)}
    result = dstory.build(story, tmp_path / "p", vet=False)
    html = result.html.read_text(encoding="utf-8")
    got = vet_mod.check_focus(html, vet_mod.embedded_data(html))
    assert len(got) == 1 and "the drawing for phones has no part" in got[0], got


def test_the_static_check_ignores_a_story_comment_about_templates(tmp_path):
    """story.js mentions `<template data-dstory-figure="scene-id">` in a
    comment: that is not a figure."""
    assert _static(tmp_path) == []


# ---------------------------------------------------------------- the CLI and MCP

@pytest.fixture
def project(tmp_path, monkeypatch):
    from dstory.scaffold import init
    monkeypatch.chdir(tmp_path)
    init(tmp_path / "p", brand="warm-print")
    return tmp_path / "p"


def test_cli_focus_without_a_figure_says_what_it_needs(project):
    from dstory.cli import cli as main
    r = CliRunner().invoke(main, ["scene", "p", "mix", "--kind", "focus"])
    assert r.exit_code != 0
    assert "--kind focus --figure map.svg" in " ".join(r.output.split())


def test_cli_focus_with_a_figure_writes_steps_and_lists_the_parts(project):
    from dstory.cli import cli as main
    r = CliRunner().invoke(main, ["scene", "p", "mix", "--kind", "focus", "--figure", str(FIXTURE)])
    assert r.exit_code == 0, r.output
    out = " ".join(r.output.split())
    for part in ("#peak", "#fall", "#rise", "#background"):
        assert part in out, out
    data = json.loads((project / "data.json").read_text(encoding="utf-8"))
    sc = next(s for s in data["scenes"] if s["id"] == "mix")
    assert sc["kind"] == "focus" and sc["figure"] == "figures/mix.svg"
    assert [set(s) for s in sc["steps"]] == [{"headline", "zoom_to"}, {"headline", "scale"}]
    assert (project / "figures" / "mix.svg").exists()
    assert not (project / "scenes" / "mix.js").exists()


def test_mcp_add_scene_makes_a_focus_scene(project):
    from dstory import agent
    (project / "figures").mkdir(exist_ok=True)
    shutil.copyfile(FIXTURE, project / "figures" / "pic.svg")
    got = agent.add_scene("p", "mix", root=project.parent, kind="focus",
                          headline="A camera over a picture", alt="Two lines.",
                          fields={"figure": "figures/pic.svg"}, steps=copy.deepcopy(STEPS))
    assert got.get("ok"), got
    data = json.loads((project / "data.json").read_text(encoding="utf-8"))
    sc = next(s for s in data["scenes"] if s["id"] == "mix")
    assert sc["kind"] == "focus" and sc["steps"][0]["zoom_to"] == "#peak"


# ---------------------------------------------------------------- matplotlib

@pytest.fixture
def plt():
    """pyplot on the Agg backend: no window, on any system."""
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    import matplotlib.pyplot as pyplot
    yield pyplot
    pyplot.close("all")


def test_build_with_a_matplotlib_figure(tmp_path, plt):
    """gid= on an artist is the name a step uses, in both drawings."""
    from matplotlib.patches import Rectangle
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot([2000, 2012, 2024], [30, 39, 1], gid="coal")
    ax.plot([2000, 2012, 2024], [0, 5, 29], gid="wind")
    ax.add_patch(Rectangle((2014.5, 4), 3, 12, alpha=0, gid="crossing"))
    story = {"meta": dict(META), "scenes": [{
        "id": "mix", "kind": "focus", "figure": fig, "headline": "Wind passed coal",
        "alt": "Coal falls, wind rises.",
        "steps": [{"headline": "Here", "zoom_to": "#crossing", "highlight": ["#coal", "#wind"]},
                  {"headline": "All of it", "scale": 1}]}]}
    result = dstory.build(story, tmp_path / "p", vet=False)
    plt.close(fig)
    html = result.html.read_text(encoding="utf-8")
    for variant in ("wide", "narrow"):
        for part in ("coal", "wind", "crossing"):
            assert f'id="fig-mix-{variant}-{part}"' in html, (variant, part)
    report = vet_mod.vet(result.html, data=tmp_path / "p" / "data.json", browser=False)
    assert report.passed, [i for d in report.dimensions for i in d.issues]


# ---------------------------------------------------------------- in a browser

def _browser():
    if sys.version_info[:2] != (3, 12) and not os.environ.get("DSTORY_EVIDENCE_BROWSER"):
        pytest.skip("runs on Python 3.12 in CI")
    pytest.importorskip("playwright.sync_api")
    ok, why = vet_mod.browser_available()
    if not ok:
        pytest.skip(f"no browser: {why}")


def _vet(tmp_path, steps):
    result = dstory.build(focus_story(steps=steps), tmp_path / "p", vet=False)
    report = vet_mod.vet(result.html, data=tmp_path / "p" / "data.json", browser=True,
                         out_dir=tmp_path / "shots")
    return report, [i for d in report.dimensions for i in d.issues]


def test_in_a_browser_a_good_focus_scene_vets_clean(tmp_path):
    _browser()
    report, said = _vet(tmp_path, None)
    assert report.passed and not said, said
    assert not report.skipped, report.skipped


@pytest.mark.parametrize("change,said", [
    ({0: {"scale": 12}}, "only"),                                  # the part is cut off
    ({0: {"highlight": "#rise"}}, "highlight '#rise' is out of view"),
    ({0: {"highlight": ".nothing"}}, "'.nothing' matches nothing"),
])
def test_in_a_browser_the_vetter_sees_what_the_camera_misses(tmp_path, change, said):
    _browser()
    steps = copy.deepcopy(STEPS)
    for i, keys in change.items():
        steps[i].update(keys)
    report, issues_ = _vet(tmp_path, steps)
    assert not report.passed
    assert any(said in i and "focus scene 'z' step 1" in i for i in issues_), issues_


def test_the_readme_example_runs_as_written(tmp_path, monkeypatch, plt):
    """The first code block of the README's focus section, run in an empty
    folder: it writes a story that vets, in ten lines."""
    import re
    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    section = readme.split("## Focus scenes: a camera over a picture", 1)[1]
    code = re.search(r"```python\n(.*?)```", section, re.S).group(1)
    assert len([ln for ln in code.splitlines() if ln.strip()]) <= 10
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(dstory, "build", lambda *a, **k: _build_no_vet(*a, **k))
    exec(compile(code, "README.md", "exec"), {"__name__": "readme"})
    project = tmp_path / "britain"
    html = (project / "dist" / "story.html").read_text(encoding="utf-8")
    for part in ("coal", "wind", "crossing"):
        assert f'id="fig-mix-wide-{part}"' in html and f'id="fig-mix-narrow-{part}"' in html, part
    report = vet_mod.vet(project / "dist" / "story.html", data=project / "data.json", browser=False)
    assert report.passed, [i for d in report.dimensions for i in d.issues]


_REAL_BUILD = dstory.build


def _build_no_vet(*args, **kwargs):
    """The README's build() call vets in a browser; here the static vet
    above is enough, and the browser checks run in the e2e tests."""
    kwargs.setdefault("vet", False)
    return _REAL_BUILD(*args, **kwargs)
