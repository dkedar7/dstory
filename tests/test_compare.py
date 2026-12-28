"""The side by side with Closeread (#74, milestone 3): docs/compare/.

The page shows one story built twice and what a script measured. Quarto is
not installed in CI, so these tests do not render the Closeread document
again. They check what can be checked without it: the page is what
results.json says, the files measured are the files committed, the source
measured is the source in the repo, both files say the same three things,
and everything recorded for the dstory side still holds today (in a browser
where one is needed).
"""
from __future__ import annotations

import html as html_mod
import importlib
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("build_compare", ROOT / "scripts" / "build_compare.py")
bc = importlib.util.module_from_spec(_spec)
sys.modules["build_compare"] = bc
_spec.loader.exec_module(bc)
vet = importlib.import_module("dstory.vet")

RES = json.loads(bc.RESULTS.read_text(encoding="utf-8"))
PAGE = (bc.OUT / "index.html").read_text(encoding="utf-8")
C, D = RES["closeread"], RES["dstory"]


def _text(html: str) -> str:
    """What a reader could see: tags and scripts stripped, entities decoded."""
    html = re.sub(r"<(script|style)\b[\s\S]*?</\1>", " ", html)
    return re.sub(r"\s+", " ", html_mod.unescape(re.sub(r"<[^>]+>", " ", html)))


def _committed(side: dict) -> str:
    return (bc.OUT / side["file"]).read_text(encoding="utf-8")


# ---- the page is what was measured -----------------------------------------

def test_the_page_is_what_results_json_says(tmp_path, monkeypatch):
    """`build_compare.py --refresh` writes the committed page, byte for byte.
    When this fails, the page or results.json was edited by hand."""
    monkeypatch.setattr(bc, "OUT", tmp_path)
    bc.write_page(RES)
    fresh = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert fresh == PAGE, "docs/compare/index.html is stale: run scripts/build_compare.py --refresh"


def test_the_files_measured_are_the_files_committed():
    for side in (C, D):
        path = bc.OUT / side["file"]
        assert bc.sha(path) == side["sha256"], f"{side['file']} changed after it was measured"
        assert len(path.read_bytes().replace(b"\r\n", b"\n")) == side["bytes"]


def test_the_closeread_source_measured_is_the_one_in_the_repo():
    assert bc.sha(bc.QMD) == C["source_sha256"], (
        "the .qmd changed: run scripts/build_compare.py --stage closeread")
    assert bc.qmd_lines(bc.QMD.read_text(encoding="utf-8")) == C["lines"]
    # and the page shows it, so a reader can judge it without leaving
    assert html_mod.escape(bc.QMD.read_text(encoding="utf-8")) in PAGE


def test_the_closeread_source_is_a_plain_use_of_closeread():
    """Fairness, as far as a test can hold it: the document uses Closeread's
    own format and sections, gets the one-file option, and plots with
    matplotlib defaults (no styling that would cost lines)."""
    src = bc.QMD.read_text(encoding="utf-8")
    assert "closeread-html:" in src and "embed-resources: true" in src
    assert src.count(":::{.cr-section}") == 1 and len(re.findall(r"^:::\{#cr-\w+\}$", src, re.M)) == 3
    assert len(re.findall(r"@cr-\w+", src)) == 3              # one trigger per figure
    assert src.count("#| fig-alt:") == 3                      # every figure has alt text
    assert "rcParams" not in src and "plt.style" not in src


def test_results_hold_no_local_paths():
    raw = bc.RESULTS.read_text(encoding="utf-8")
    for needle in ("file://", "AppData", "\\\\", "/Users/", "/home/", "C:"):
        assert needle not in raw, needle
    assert "file://" not in PAGE


# ---- the two files tell the same story --------------------------------------

def test_both_files_state_the_same_three_findings():
    data = vet.embedded_data(_committed(D))
    said = [s["headline"] for s in data["scenes"]]
    assert said == bc.SENTENCES
    closeread = _text(_committed(C))
    for sentence in bc.SENTENCES:
        assert sentence in closeread, sentence
    # the same sentences under them, and the same alt text
    for s in data["scenes"]:
        assert s["commentary"] in closeread
        assert html_mod.escape(s["alt"], quote=True) in _committed(C) or s["alt"] in _committed(C)


def test_each_tool_got_its_one_file_option():
    assert "--vendor" in bc.DRAFT_ARGS and D["command"].endswith("--vendor")
    assert C["default"]["files"] > 1 and D["default"]["files"] == 1
    for side in (C, D):                                         # both one-file builds draw everything
        for seen in side["seen"].values():
            assert seen["charts"] == seen["charts_of"] == 3 and seen["sentences"] == 3
            assert seen["page_errors"] == 0 and seen["missing_files"] == 0
    # ... and neither default output does, opened alone with no network
    assert C["default"]["alone"]["charts"] == 0 and D["default"]["alone"]["charts"] == 0


def test_what_the_page_says_is_in_the_results():
    """Spot checks that the table prints the measured values, not prose."""
    assert f"{C['lines']['total']} lines" in PAGE
    assert f"{C['build_median']:g} s for" in PAGE and f"{D['build_median']:g} s for" in PAGE
    assert bc._kb(C["bytes"]) in PAGE and bc._kb(D["bytes"]) in PAGE
    assert f"axe-core {RES['axe']}" in PAGE
    for side in (C, D):
        for e in side["edits"]:
            assert html_mod.escape(e["after"]) in PAGE
    assert PAGE.count("<iframe ") == 2
    assert f'src="{C["file"]}"' in PAGE and f'src="{D["file"]}"' in PAGE


def test_the_page_reports_what_is_not_in_dstorys_favour():
    """The page is evidence only if it prints the unflattering rows too."""
    asked = D["seen"]["desktop"]["asked_network_for"]
    for host in asked:                                          # the fonts dstory still fetches
        assert host in PAGE
    assert not C["seen"]["desktop"]["asked_network_for"]
    assert "asked the network for nothing" in PAGE
    noted = [e for e in D["edits"] if e["verdict"] != "stopped"]
    for e in noted:                                             # an error dstory did not stop
        assert "Built, with a note." in PAGE or "nothing is reported" in PAGE
    assert "What each does that the other does not" in PAGE
    # Since 0.18 dstory has both, and the page says how far each goes.
    assert "does not have Markdown authoring or focus effects yet" not in PAGE
    assert "has no code blocks, equations or citations" in " ".join(PAGE.split())
    assert D["seen"]["desktop"]["axe"]["incomplete"] == 0 or "could not judge" in PAGE


# ---- the dstory side still holds today --------------------------------------

@pytest.fixture(scope="module")
def drafted(tmp_path_factory):
    """The command on the page, run again (without --vendor: no network, and
    the story it writes is the same)."""
    pytest.importorskip("pandas")
    from dstory.cli import cli
    d = tmp_path_factory.mktemp("compare")
    args = [a if a != "uk-electricity.csv" else str(bc.CSV) for a in bc.DRAFT_ARGS if a != "--vendor"]
    res = CliRunner().invoke(cli, args + ["-o", str(d / "p"), "--no-vet"])
    assert res.exit_code == 0, res.output
    return d / "p"


def test_the_command_on_the_page_still_writes_the_story_measured(drafted):
    fresh = vet.embedded_data((drafted / "dist" / "story.html").read_text(encoding="utf-8"))
    kept = vet.embedded_data(_committed(D))
    for d in (fresh, kept):
        d["meta"].pop("published", None)                        # the day it was built
    assert fresh == kept, "docs/compare is stale: run scripts/build_compare.py --stage dstory"
    assert D["drafted"] == {"scenes": len(kept["scenes"]), "claims": len(kept["claims"])}


@pytest.mark.parametrize("n", range(len(bc.EDITS)))
def test_each_planted_error_gets_the_verdict_on_the_page(drafted, tmp_path, n):
    """The three edits, made again in the scene's own words."""
    import shutil
    from dstory.bundle import ClaimDriftError, bundle as bundle_project
    _, old, new = bc.EDITS[n]
    recorded = D["edits"][n]
    assert (recorded["before"], recorded["after"]) == (old, new)
    proj = tmp_path / "wrong"
    shutil.copytree(drafted, proj)
    data = json.loads((proj / "data.json").read_text(encoding="utf-8"))
    hit = 0
    for s in data["scenes"]:
        for k in ("headline", "commentary"):
            if old in (s.get(k) or ""):
                s[k] = s[k].replace(old, new)
                hit += 1
    assert hit == 1
    (proj / "data.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    if recorded["verdict"] == "stopped":
        with pytest.raises(ClaimDriftError) as err:
            bundle_project(proj)
        assert new.split(" ", 2)[2] in str(err.value)           # it names the wrong words
        assert recorded["said"] and recorded["said"][0].split(".")[0] in " ".join(str(err.value).split())
    else:
        out = bundle_project(proj).out
        report = vet.vet(out, data=proj / "data.json", browser=False)
        notes = [x for dim in report.dimensions for x in dim.notes if old in x or new in x]
        assert (recorded["verdict"] == "noted") == bool(notes)
        if notes:
            assert notes[0] == recorded["said"][0]


def test_the_docs_home_the_readme_and_the_changelog_point_to_the_page():
    home = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    assert 'href="compare/index.html"' in home
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "dkedar7.github.io/dstory/compare/" in readme
    assert "compare/" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")


def test_the_dstory_measured_is_the_one_in_this_repository():
    """A version bump must be followed by a new measurement, so the page
    never names a release it did not measure. While the changelog lists
    unreleased changes the page says it measured the main branch."""
    import dstory
    v = D["versions"]
    assert v["dstory"] == dstory.__version__, (
        "the version changed: run scripts/build_compare.py --stage dstory, then update the "
        "README table if a number moved")
    if not bc.unreleased_changes():
        assert not v["unreleased"], "measured before the release: run --stage dstory again"
    if v["unreleased"]:
        assert f"dstory (main, after {v['dstory']})" in PAGE and f"<th scope=\"col\">dstory {v['dstory']}<" not in PAGE
        assert "lists as unreleased" in PAGE
    else:
        assert f"<th scope=\"col\">dstory {v['dstory']}</th>" in PAGE


def test_each_timed_run_is_on_the_page():
    for side in (C, D):
        assert len(side["build_seconds"]) == bc.RUNS
        assert f"The {bc.RUNS} runs: {', '.join(f'{s:g}' for s in side['build_seconds'])} s." in PAGE


def test_the_readme_table_is_the_measured_one():
    """The README repeats seven rows of the page. They must be the numbers
    in results.json, so a rebuild that moves one fails here until the README
    (and the CHANGELOG entry, while it is unreleased) is updated."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    table = readme.split("## Side by side with Closeread", 1)[1].split("\n## ", 1)[0]
    cv = C["versions"]
    assert f"Closeread {cv['closeread']} on Quarto {cv['quarto']}" in table
    assert f"| {C['lines']['total']} lines in a `.qmd` ({C['lines']['code']} of Python) | 1 command |" in table
    assert f"| {C['build_median']:.0f} s | {D['build_median']:.0f} s," in table
    assert f"| {bc._kb(C['bytes'])} (" in table and f"| {bc._kb(D['bytes'])} (" in table
    c_phone, d_phone = C["seen"]["phone"], D["seen"]["phone"]
    assert f"about {c_phone['smallest_chart_text_px']:g} px" in table
    assert f"about {d_phone['smallest_chart_text_px']:g} px" in table
    fails = lambda side: [len(side["seen"][w]["axe"]["violations"]) for w in ("desktop", "phone")]
    assert f"| {fails(C)[0]} and {fails(C)[1]} | {fails(D)[0]} and {fails(D)[1]} |" in table
    cn, dn = ([e["verdict"] for e in s["edits"]] for s in (C, D))
    assert f"| {cn.count('published')} published | {dn.count('stopped')} stopped, {dn.count('noted')} built with a note |" in table
    assert f"Measured on {RES['built']}" in table
    assert ("asks for nothing" in table) is (not C["seen"]["desktop"]["asked_network_for"])
    assert ("asks for its web fonts" in table) is (D["seen"]["desktop"]["asked_network_for"] == ["fonts.googleapis.com"])


# ---- in a real browser ------------------------------------------------------

@pytest.fixture(scope="module")
def pw():
    pytest.importorskip("playwright.sync_api")
    ok, why = vet.browser_available()
    if not ok:
        pytest.skip(why)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        yield p


def test_in_a_browser_both_files_show_what_was_recorded_with_no_network(pw):
    """Open the two committed files with the network off, as the script did,
    and compare with results.json (everything but the audit, which needs
    axe-core)."""
    browser = pw.chromium.launch()
    try:
        for side, kind in ((C, "closeread"), (D, "dstory")):
            seen = bc.look(browser, bc.OUT / side["file"], kind, None)
            for width, got in seen.items():
                was = dict(side["seen"][width])
                was.pop("axe")
                # A label's size is read from the font the machine has; the
                # web fonts are not fetched, so allow the fallback a pixel.
                a, b = got.pop("smallest_chart_text_px", None), was.pop("smallest_chart_text_px", None)
                if kind == "dstory":
                    assert a is not None and abs(a - b) <= 1.5, (width, a, b)
                # A picture's size on screen may differ by a pixel between systems.
                ga, wa = got.pop("images", []), was.pop("images", [])
                assert [i["natural"] for i in ga] == [i["natural"] for i in wa]
                assert all(abs(x["shown"] - y["shown"]) <= 2 for x, y in zip(ga, wa)), (ga, wa)
                for seen_ in (got, was):
                    seen_["fits"] = seen_.pop("page_width") <= seen_["screen_width"] + 1
                assert got == was, (side["tool"], width)
    finally:
        browser.close()


def test_in_a_browser_the_page_shows_both_stories_and_fits_a_phone(pw):
    browser = pw.chromium.launch()
    try:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(("file:", "data:"))
                   else r.abort())
        page.goto((bc.OUT / "index.html").resolve().as_uri())
        assert page.locator("iframe").count() == 2
        assert page.locator("tbody tr").count() == 9
        frames = page.locator(".frame")
        frames.first.scroll_into_view_if_needed()
        for i, title in enumerate((bc.TITLE, bc.TITLE)):       # both stories are live in their frames
            inner = page.frame_locator("iframe").nth(i)
            assert title in inner.locator("h1").first.inner_text(timeout=15000)
        # Phone is the default: two 390 px frames side by side.
        for i in range(2):
            assert abs(frames.nth(i).bounding_box()["width"] - 390) <= 2
            inner = page.frame_locator("iframe").nth(i)
            assert inner.locator("body").evaluate(
                "b => b.ownerDocument.documentElement.scrollWidth <= b.ownerDocument.defaultView.innerWidth + 1")
        page.locator("button[data-view=desktop]").click()
        assert frames.first.bounding_box()["width"] > 900
        assert page.locator("button[data-view=desktop]").get_attribute("aria-pressed") == "true"
        assert page.locator("button[data-view=phone]").get_attribute("aria-pressed") == "false"
        page.locator("details summary").first.click()           # the Closeread source opens in place
        assert "closeread-html" in page.locator("pre.src").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.set_viewport_size({"width": 390, "height": 800})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors, errors
    finally:
        browser.close()
