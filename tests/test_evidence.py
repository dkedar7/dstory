"""#74: the vetter benchmark page (docs/evidence/) says what the vetter does today.

scripts/build_evidence.py plants one error per case in a correct story and
records the verdict. These tests re-run the cases and fail when a verdict no
longer matches the committed page, so the page cannot go stale, and a case
that was caught can never quietly become a miss.

To update after a vetter change:
    uv run --extra all python scripts/build_evidence.py
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("build_evidence", ROOT / "scripts" / "build_evidence.py")
be = importlib.util.module_from_spec(_spec)
sys.modules["build_evidence"] = be
_spec.loader.exec_module(be)

COMMITTED = json.loads(be.RESULTS.read_text(encoding="utf-8"))
BY_ID = {c["id"]: c for c in COMMITTED["cases"]}
REBUILD = "the page is out of date: run `python scripts/build_evidence.py` and commit docs/evidence/"

# What the vetter cannot catch yet. A case may leave this set (fix the vetter,
# rebuild the page, delete it here); nothing may join it without a decision.
KNOWN_MISSES = {"wrong-leader", "wrong-lowest",
                # #77: the vetter does not read the numbers printed inside a figure.
                "figure-wrong-annotation"}


def test_the_page_covers_every_case():
    assert set(BY_ID) == {c.id for c in be.CASES}, REBUILD
    page = (be.DOCS / "index.html").read_text(encoding="utf-8")
    for c in be.CASES:
        assert f"id='{c.id}'" in page, REBUILD
    t = be.tally(COMMITTED["cases"])
    assert f"<b>{t['blocked']}</b>" in page and f"<b>{t['missed']}</b>" in page
    assert f"planted {len(be.CASES)} errors" in page


def test_every_case_shows_what_changed_and_what_was_said():
    for c in COMMITTED["cases"]:
        assert c["before"] and c["after"] and c["before"] != c["after"], c["id"]
        assert c["verdict"] in ("blocked", "noted", "missed")
        assert bool(c["said"]) is (c["verdict"] != "missed"), c["id"]


def test_misses_are_published_and_only_the_known_ones():
    missed = {c["id"] for c in COMMITTED["cases"] if c["verdict"] == "missed"}
    assert missed <= KNOWN_MISSES, (
        f"new misses {sorted(missed - KNOWN_MISSES)}: the vetter got worse, or a new case "
        "needs a decision (fix the vetter, or add it to KNOWN_MISSES)")
    assert KNOWN_MISSES <= missed, (
        f"{sorted(KNOWN_MISSES - missed)} are caught now: remove them from KNOWN_MISSES")
    page = (be.DOCS / "index.html").read_text(encoding="utf-8")
    for cid in missed:
        assert f"href='#{cid}'" in page                 # listed up top, not buried


def test_the_catch_rate_does_not_fall():
    t = be.tally(COMMITTED["cases"])
    assert t["blocked"] >= 34
    assert t["blocked"] + t["noted"] >= len(be.CASES) - len(KNOWN_MISSES)


def test_the_wordings_that_once_got_past_stay_caught():
    """#75, milestone 3: every wording from the bug reports #70 to #73, and
    the limits #75 named, is a case; none may become a miss."""
    reported = [c for c in COMMITTED["cases"] if c["group"] == "reported"]
    assert len(reported) >= 11
    assert not [c["id"] for c in reported if c["verdict"] == "missed"]
    for n in ("#70", "#71", "#72", "#75"):
        assert any(n in c["error"] for c in reported), n


def test_the_data_is_small_public_and_credited():
    for b in be.BASES.values():
        f = be.DATA / b["csv"]
        assert f.exists() and f.stat().st_size < 10_000
        assert "Our World in Data" in b["source"]
    assert "CC BY 4.0" in (be.DOCS / "index.html").read_text(encoding="utf-8")


def _compare(results):
    wrong = [f"{r['id']}: page says {BY_ID[r['id']]['verdict']}, vetter now says {r['verdict']}"
             for r in results if BY_ID[r["id"]]["verdict"] != r["verdict"]]
    # ...and under --strict (#75).
    wrong += [f"{r['id']}: page says {BY_ID[r['id']].get('strict')} with --strict, "
              f"vetter now says {r['strict']}"
              for r in results if BY_ID[r["id"]].get("strict") != r["strict"]]
    assert not wrong, REBUILD + "\n  " + "\n  ".join(wrong)


def test_static_verdicts_match_the_page(tmp_path):
    """Every case a browser is not needed for, re-run now."""
    pytest.importorskip("pandas")
    res = be.run_all(browser=False, tmp=tmp_path)
    assert {r["id"] for r in res["cases"]} == {c.id for c in be.CASES if not c.browser}
    _compare(res["cases"])


def test_the_strict_verdicts_hold_when_built_strict(tmp_path):
    """The page derives each case's --strict verdict from its notes. Build the
    static ones the page says --strict blocks with strict=True: each must be
    refused or failed (#75)."""
    pytest.importorskip("pandas")
    turned = [c for c in be.CASES if not c.browser
              and BY_ID[c.id]["verdict"] == "noted" and BY_ID[c.id].get("strict") == "blocked"]
    assert len(turned) >= 8
    import dstory
    for name in sorted({c.base for c in turned}):       # the untouched stories pass strict
        story, scenes = be.base(name)
        res = dstory.build(story, tmp_path / f"strict-{name}", scenes=scenes, vet=True,
                           browser=False, strict=True)
        assert res.passed, (name, [i for d in res.report.dimensions for i in d.issues])
    baselines = {}
    for c in turned:
        if c.base not in baselines:
            baselines[c.base], _ = be.run_base(c.base, tmp_path, False)
        r = be.run_case(c, tmp_path, baselines[c.base], False, strict=True)
        assert r["verdict"] == "blocked", (c.id, r)


def test_browser_verdicts_match_the_page(tmp_path):
    """The chart cases, in headless Chromium. One Python version is enough
    (the verdict comes from the browser), which keeps CI quick; set
    DSTORY_EVIDENCE_BROWSER=1 to run it anywhere."""
    pytest.importorskip("pandas")
    if sys.version_info[:2] != (3, 12) and not os.environ.get("DSTORY_EVIDENCE_BROWSER"):
        pytest.skip("runs on Python 3.12 in CI")
    ok, why = importlib.import_module("dstory.vet").browser_available()
    if not ok:
        pytest.skip(f"no browser: {why}")
    res = be.run_all(browser=True, tmp=tmp_path, select=lambda c: c.browser)
    assert len(res["cases"]) == sum(c.browser for c in be.CASES)
    _compare(res["cases"])
