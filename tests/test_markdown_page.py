"""The Markdown gallery page (#78, milestone 1): docs/markdown/.

The page shows one story.md, the story it builds, what each {=...} wrote,
what the same file says after the data changes, and what `dstory build`
answers to five mistakes. These tests keep it honest: the page is exactly
the committed results, the results are what dstory answers today, and the
committed story is the one the Markdown file builds.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "build_markdown_example", ROOT / "scripts" / "build_markdown_example.py")
bm = importlib.util.module_from_spec(_spec)
sys.modules["build_markdown_example"] = bm
_spec.loader.exec_module(bm)

RESULTS = json.loads(bm.RESULTS.read_text(encoding="utf-8"))
STALE = "docs/markdown is stale: run `python scripts/build_markdown_example.py` and commit the result"


def committed(name: str) -> str:
    """A committed file as it is served: git may check it out with CRLF."""
    return (bm.OUT / name).read_bytes().replace(b"\r\n", b"\n").decode("utf-8")


def test_the_page_is_the_committed_results():
    page = committed("index.html")
    assert page == bm.render(RESULTS, bm.story_size()), STALE
    for name in (f"{bm.NAME}.md", f"{bm.NAME}.html", "uk-electricity.csv", "../compare/index.html"):
        assert f'"{name}"' in page and (bm.OUT / name).resolve().is_file(), name
    # The whole file is on the page, line for line.
    for line in bm.source_text().splitlines():
        assert bm._marked(line) in page
    assert f"{RESULTS['lines']['markdown']} lines" in page
    assert RESULTS["vet"] == {"passed": True, "complete": True, "dimensions": [
        "Renders correctly", "Data fidelity", "Editorial integrity", "Visual quality",
        "Accessibility & ethics (static)"]}


def test_the_page_says_what_dstory_answers_today(tmp_path):
    """Every answer on the page, worked out again: needs no browser and no
    pandas, so it runs on every Python version."""
    fresh = bm.measure(tmp_path)
    for key in ("lines", "scenes", "numbers", "changes", "mistakes"):
        assert fresh[key] == RESULTS[key], f"{key}: {STALE}"


def test_the_results_say_what_the_page_says_they_do():
    assert RESULTS["lines"] == {"markdown": 29, "markdown_written": 20, "closeread_qmd_written": 63}
    assert len(bm.source_text().splitlines()) == 29
    # The Closeread count is the one the side-by-side page measured.
    compare = json.loads((ROOT / "docs" / "compare" / "results.json").read_text(encoding="utf-8"))
    assert compare["closeread"]["lines"]["total"] == RESULTS["lines"]["closeread_qmd_written"]
    # Every statistic in the text is an expression, and each wrote a figure.
    assert bm.source_text().count("{=") == len(RESULTS["numbers"]) == 8
    assert [n["writes"] for n in RESULTS["numbers"]] == [
        "39.2", "0.7", "fell 38.5 percentage points", "rose 23.8 percentage points", "29.3",
        "fell 31.1 percentage points", "30.4", "0"]
    built, wind_first, peak_moved = RESULTS["changes"]
    assert built["built"] and [(r["was"], r["now"]) for r in built["rewritten"]] == [
        ("rose 23.8 percentage points", "rose 24.4 percentage points"), ("29.3", "29.9")]
    assert not wind_first["built"] and "line 26" in wind_first["says"] \
        and "it says Gas ranks first by source, but Wind now does" in wind_first["says"]
    assert not peak_moved["built"] and "line 10" in peak_moved["says"] \
        and "it says 2012 ranks first by year, but 2013 now does" in peak_moved["says"]
    # Each mistake is answered with the line it is on.
    assert [m["says"].split(":")[0] for m in RESULTS["mistakes"]] == [
        f"{bm.NAME}.md, line {n}" for n in (19, 19, 26, 21, 12)]
    assert "Did you mean 'share_pct'?" in RESULTS["mistakes"][0]["says"]
    assert "Did you mean 'Wind'?" in RESULTS["mistakes"][1]["says"]
    assert "Did you mean 'small-multiples'?" in RESULTS["mistakes"][3]["says"]
    assert "prose says rose 38.5 points, value is -38.50 points" in RESULTS["mistakes"][4]["says"]


def test_the_table_is_the_one_the_comparison_uses():
    """One public table behind this page, the side-by-side and the benchmark."""
    assert bm.table_text() == (ROOT / "docs" / "evidence" / "data" / "uk-electricity.csv") \
        .read_bytes().replace(b"\r\n", b"\n").decode("utf-8")


def test_the_committed_story_is_the_one_the_file_builds(tmp_path):
    """Without a browser: the story inside the committed HTML is what the
    Markdown file says today, and the file loads nothing from the network."""
    from dstory.markdown import load
    vet = importlib.import_module("dstory.vet")

    html = committed(f"{bm.NAME}.html")
    inside = vet.embedded_data(html)
    story = load(bm.STORY).story
    assert inside["meta"]["title"] == "Britain quit coal in twelve years"
    for was, now in zip(inside["scenes"], story["scenes"]):
        for key in ("id", "headline", "commentary", "alt", "dataset", "source_line"):
            assert was.get(key) == now.get(key), f"{key}: {STALE}"
    assert [s["headline"] for s in inside["scenes"]] == [s["headline"] for s in RESULTS["scenes"]]
    assert inside["claims"] == story["claims"] and inside["datasets"] == story["datasets"], STALE
    assert all(c.get("from") for c in inside["claims"]) and len(inside["claims"]) == 8
    assert importlib.import_module("dstory.bundle")._remote_script_hosts(html) == []
    page = tmp_path / "story.html"
    page.write_text(html, encoding="utf-8", newline="\n")
    (tmp_path / "data.json").write_text(json.dumps(inside), encoding="utf-8")
    report = vet.vet(page, data=tmp_path / "data.json", browser=False)
    assert report.passed, [i for d in report.dimensions for i in d.issues]


def test_the_story_vets_clean_in_a_browser(tmp_path):
    """The Markdown file, built again and vetted in a browser. One Python
    version is enough in CI; set DSTORY_EVIDENCE_BROWSER=1 to run it anywhere."""
    if sys.version_info[:2] != (3, 12) and not os.environ.get("DSTORY_EVIDENCE_BROWSER"):
        pytest.skip("runs on Python 3.12 in CI")
    import dstory
    vet = importlib.import_module("dstory.vet")
    ok, why = vet.browser_available()
    if not ok:
        pytest.skip(f"no browser: {why}")

    result = dstory.build(bm.STORY, tmp_path / "live", vendor=True, vet=True, browser=True)
    report = result.report.to_json()
    assert report["passed"] and report["complete"], report["failures"]
    fresh = vet.embedded_data(result.html.read_text(encoding="utf-8"))
    assert fresh and fresh == vet.embedded_data(committed(f"{bm.NAME}.html")), STALE
