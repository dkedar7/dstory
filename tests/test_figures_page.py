"""The figure gallery page (#77): docs/figures/.

The page shows one script (docs/figures/coal_to_wind.py), the two figures it
draws and the story it writes, in three themes. These tests keep it honest:
the committed stories are what dstory builds from the committed drawings,
byte for byte, and where matplotlib is installed the script is run again and
must still write this story.
"""
from __future__ import annotations

import html as html_mod
import importlib
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("build_figures", ROOT / "scripts" / "build_figures.py")
bf = importlib.util.module_from_spec(_spec)
sys.modules["build_figures"] = bf
_spec.loader.exec_module(bf)
vet = importlib.import_module("dstory.vet")

RES = json.loads(bf.RESULTS.read_text(encoding="utf-8"))
PAGE = (bf.OUT / "index.html").read_text(encoding="utf-8")


def committed(name: str) -> str:
    """A committed file as it is served: git may check it out with CRLF."""
    return (bf.OUT / name).read_bytes().replace(b"\r\n", b"\n").decode("utf-8")


@pytest.mark.parametrize("theme", bf.THEMES)
def test_each_story_is_what_dstory_builds_from_the_committed_drawings(theme, tmp_path):
    result = bf.build_story(theme, tmp_path / theme)
    assert result.html.read_bytes().decode("utf-8") == committed(bf.story_file(theme)), (
        "docs/figures is stale: run `python scripts/build_figures.py` and commit the result")
    assert not result.bundle.warnings
    report = vet.vet(result.html, data=tmp_path / theme / "data.json", browser=False)
    assert report.passed, [i for d in report.dimensions for i in d.issues]
    recorded = next(s for s in RES["stories"] if s["theme"] == theme)
    assert recorded["size_kb"] == round(len(committed(bf.story_file(theme)).encode("utf-8")) / 1024, 1)
    assert all(d["passed"] and not d["skipped"] for d in recorded["vet"])   # vetted in a browser


def test_in_a_browser_each_story_vets_clean_at_three_widths(tmp_path):
    """The page says each story was vetted in a browser. Here it is again,
    on the bytes that are committed. One Python version is enough (the
    verdict comes from the browser), which keeps CI quick; set
    DSTORY_EVIDENCE_BROWSER=1 to run it anywhere."""
    if sys.version_info[:2] != (3, 12) and not os.environ.get("DSTORY_EVIDENCE_BROWSER"):
        pytest.skip("runs on Python 3.12 in CI")
    ok, why = vet.browser_available()
    if not ok:
        pytest.skip(f"no browser: {why}")
    for theme in bf.THEMES:
        result = bf.build_story(theme, tmp_path / theme)
        report = vet.vet(result.html, data=tmp_path / theme / "data.json", browser=True,
                         out_dir=tmp_path / "shots")
        assert not report.skipped, report.skipped
        assert report.passed, (theme, [i for d in report.dimensions for i in d.issues])
        notes = [n for d in report.dimensions for n in d.notes]
        assert not any("too small to read" in n for n in notes), (theme, notes)   # the phone drawing works


def test_the_three_stories_differ_only_in_their_theme():
    a, b = committed(bf.story_file(bf.THEMES[0])), committed(bf.story_file(bf.THEMES[1]))
    figures = lambda html: re.findall(r"<template data-dstory-figure.*?</template>", html, re.S)  # noqa: E731
    assert figures(a) == figures(b) and len(figures(a)) == 2      # the same drawings, restyled by CSS alone
    assert vet.embedded_data(a)["meta"]["theme"] == "warm-print"
    assert vet.embedded_data(b)["meta"]["theme"] == "editorial-noir"


def test_the_story_takes_the_theme_and_leaves_the_drawings_alone():
    html = committed(bf.story_file("warm-print"))
    assert "stroke: var(--cat-1)" in html and "stroke: var(--cat-2)" in html   # the two lines
    assert "fill: var(--cat-2)" in html                                        # the wind bar
    assert "#1f77b4" not in html and "#ff7f0e" not in html and "DejaVu" not in html
    assert ">2016: wind passes coal</text>" in html                            # text stays text
    for f in RES["figures"]:
        drawn = (bf.PROJECT / f["file"]).read_text(encoding="utf-8")
        assert "DejaVu Sans" in drawn and "var(--" not in drawn                # as matplotlib saved it
        assert f["narrow"] and f["narrow"]["width_px"] < 420 < f["width_px"]
    assert "#1f77b4" in (bf.PROJECT / "figures" / "crossing.svg").read_text(encoding="utf-8")
    data = json.loads((bf.PROJECT / "data.json").read_text(encoding="utf-8"))
    assert [s["figure"] for s in data["scenes"]] == [
        {"src": "figures/crossing.svg", "narrow": "figures/crossing.narrow.svg"},
        {"src": "figures/now.svg", "narrow": "figures/now.narrow.svg"}]
    assert len(data["claims"]) == RES["claims"] == 2 and all(c.get("from") for c in data["claims"])


def test_the_page_shows_the_script_and_the_recorded_facts(tmp_path, monkeypatch):
    script = bf.SCRIPT.read_text(encoding="utf-8")
    assert html_mod.escape(script) in PAGE                        # in full, as committed
    assert f"{len(script.splitlines())} lines" in PAGE
    for s in RES["stories"]:
        assert f"href='{s['file']}'" in PAGE and f"{s['size_kb']:.0f} KB" in PAGE
        assert f'data-theme="{s["file"]}"' in PAGE                # a button swaps the frame to it
    for f in RES["figures"]:
        assert f'src="coal-to-wind/{f["file"]}"' in PAGE and f"{f['width_px']} px" in PAGE
    assert "listed as a miss" not in PAGE and "lists that case as a miss" in PAGE
    assert RES["browser"] is True, "the committed page must come from a browser run"
    # The page is its results, rendered. Written to a temp folder: writing it
    # in place changed the committed file's line ends on Windows.
    monkeypatch.setattr(bf, "OUT", tmp_path)
    monkeypatch.setattr(bf, "RESULTS", tmp_path / "results.json")
    bf.write_page(RES)
    assert (tmp_path / "index.html").read_text(encoding="utf-8") == PAGE.replace("\r\n", "\n")


def test_the_page_makes_no_claim_the_benchmark_does_not_back():
    """The page says the vetter does not read numbers inside a figure, and
    points at the benchmark: that case must be there, and be a miss."""
    evidence = json.loads((ROOT / "docs" / "evidence" / "results.json").read_text(encoding="utf-8"))
    case = next(c for c in evidence["cases"] if c["id"] == "figure-wrong-annotation")
    assert case["verdict"] == "missed"
    assert "revolutionary" not in PAGE.lower()


def test_the_script_still_writes_this_story(tmp_path):
    """Run the example as a reader would. matplotlib's SVG bytes may differ
    between versions, so the drawings are compared by what they say."""
    pytest.importorskip("matplotlib")
    pytest.importorskip("pandas")
    project = bf.run_example(tmp_path)
    assert json.loads((project / "data.json").read_text(encoding="utf-8")) == json.loads(
        (bf.PROJECT / "data.json").read_text(encoding="utf-8"))
    texts = lambda svg: re.findall(r"<text[^>]*>([^<]*)</text>", svg)  # noqa: E731
    for f in sorted((bf.PROJECT / "figures").iterdir()):
        fresh = (project / "figures" / f.name).read_text(encoding="utf-8")
        assert texts(fresh) == texts(f.read_text(encoding="utf-8")) != [], f.name
    report = vet.vet(project / "dist" / "story.html", data=project / "data.json", browser=False)
    assert report.passed, [i for d in report.dimensions for i in d.issues]
