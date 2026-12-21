"""Every bundled story under docs/ passes dstory's own vetter (#94).

The README links these pages. Two of them, both older than the checks they
failed, went unnoticed until someone ran the vetter over all of them. A page
that cannot pass yet is named in KNOWN with the reason, and the test fails
when a page listed there starts to pass, so the list can only shrink.
"""
from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path

import pytest

vet_mod = importlib.import_module("dstory.vet")
ROOT = Path(__file__).resolve().parents[1]
STORIES = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "docs").rglob("*.html")
                 if "window.__STORY_DATA__ = " in p.read_text(encoding="utf-8"))
# page: why it does not pass in a browser yet
KNOWN = {"docs/demo/index.html": "bundled with 0.5.1 and its project is not in the repository: "
                                 "scenes drawn too small and labels under 3:1 (#94, step 3)"}


def _failures(page: str, tmp_path: Path, browser: bool) -> list:
    # A copy: the vetter saves its screenshots beside the project it is given.
    html = tmp_path / "p" / "dist" / "story.html"
    html.parent.mkdir(parents=True)
    html.write_bytes((ROOT / page).read_bytes())
    data = tmp_path / "p" / "data.json"
    data.write_text(json.dumps(vet_mod.embedded_data(html.read_text(encoding="utf-8"))), encoding="utf-8")
    report = vet_mod.vet(html, data=data, browser=browser)
    return [] if report.passed else [i for d in report.dimensions if not d.passed for i in d.issues]


def test_the_pages_are_found():
    assert len(STORIES) >= 31 and set(KNOWN) <= set(STORIES)


@pytest.mark.parametrize("page", STORIES)
def test_a_docs_story_passes_the_static_checks(page, tmp_path):
    assert _failures(page, tmp_path, browser=False) == []


@pytest.mark.skipif(sys.version_info[:2] != (3, 12) and not os.environ.get("DSTORY_EVIDENCE_BROWSER"),
                    reason="one browser run is enough: CI's Python 3.12 job")
@pytest.mark.parametrize("page", STORIES)
def test_a_docs_story_passes_in_a_browser(page, tmp_path):
    ok, why = vet_mod.browser_available()
    if not ok:
        pytest.skip(why)
    failures = _failures(page, tmp_path, browser=True)
    if page in KNOWN:
        assert failures, f"{page} passes now: take it off KNOWN"
    else:
        assert failures == []
