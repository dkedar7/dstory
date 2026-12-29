"""#75, milestone 2: strict vetting.

`dstory vet --strict`, `dstory bundle --strict`, `dstory build --strict`,
`build(strict=True)`, the MCP tools' `strict`, and `meta.vet.strict` in
data.json turn what the number check could not account for into failures:
a number nothing gives, a change no claim checks, a claim tied to a scene
that does not exist. Without strict they stay notes. `dstory draft` output
is strict-clean by construction.
"""
from __future__ import annotations

import copy
import glob
import importlib
import json
from pathlib import Path

import pytest

import dstory
from dstory import build
from dstory.bundle import ClaimDriftError, UnaccountedNumbersError

vet = importlib.import_module("dstory.vet")
ROOT = Path(__file__).resolve().parent.parent

ROWS = [{"region": "North", "sales": 4150}, {"region": "South", "sales": 2716},
        {"region": "East", "sales": 2134}, {"region": "West", "sales": 1000}]
CLAIM = {"id": "c1", "text": "North leads on sales", "value": 4150, "scene": "s1",
         "from": {"op": "value", "of": {"sum": "sales", "where": {"region": "North"}}}}


def story(commentary: str = "", *, claims=None, strict=None, plain=None, **scene) -> dict:
    meta = {"title": "Sales by region", "sources": [{"name": "Example data"}],
            "published": "2026-12-25"}
    if strict is not None or plain is not None:
        meta["vet"] = {k: v for k, v in (("strict", strict), ("plain_numbers", plain))
                       if v is not None}
    return {
        "meta": meta,
        "datasets": {"d": copy.deepcopy(ROWS)},
        "scenes": [{"id": "s1", "kind": "simple", "dataset": "d", "headline": "North leads on sales",
                    "commentary": commentary, "alt": "Bars of sales by region.",
                    "source_line": "Example data", **scene}],
        "claims": [copy.deepcopy(CLAIM)] if claims is None else claims,
    }


STRAY = "It sold 2,700 more units than last year."


def _fidelity(data, **kw):
    return vet.check_data_fidelity("", data, **kw)


# ---- the check -------------------------------------------------------------

def test_a_stray_number_is_a_note_by_default_and_a_failure_when_strict():
    loose = _fidelity(story(STRAY))
    assert loose.passed
    assert any(n.startswith(vet.UNACCOUNTED_NOTE) and '"2,700"' in n for n in loose.notes)
    strict = _fidelity(story(STRAY), strict=True)
    assert not strict.passed
    [issue] = strict.issues
    assert issue.startswith(vet.UNACCOUNTED_NOTE) and '"2,700"' in issue
    assert "strict" in issue and "plain_numbers" in issue
    assert not any(n.startswith(vet.UNACCOUNTED_NOTE) for n in strict.notes)


def test_meta_vet_strict_turns_it_on_and_an_explicit_false_turns_it_off():
    assert not _fidelity(story(STRAY, strict=True)).passed
    assert _fidelity(story(STRAY, strict=True), strict=False).passed


def test_a_clean_story_passes_strict():
    assert _fidelity(story("East and West trail."), strict=True).passed
    # A number the data gives, and one the author marks as plain, are accounted for.
    assert _fidelity(story("West sold 1,000."), strict=True).passed
    assert _fidelity(story(STRAY, plain=["2,700"]), strict=True).passed
    assert _fidelity(story(STRAY, plain_numbers=["2,700 more units"]), strict=True).passed


def test_a_change_no_claim_checks_fails_strict():
    data = story()
    data["scenes"].append({"id": "s2", "kind": "text", "headline": "Sales tripled"})
    assert _fidelity(data).passed
    issues = _fidelity(data, strict=True).issues
    assert any(i.startswith(vet.UNCHECKED_PROSE_NOTE) and "'s2'" in i for i in issues), issues


def test_a_claim_tied_to_a_missing_scene_fails_strict():
    claim = dict(CLAIM, scene="s9")
    issues = _fidelity(story(claims=[claim]), strict=True).issues
    assert any(i.startswith(vet.DANGLING_CLAIM_NOTE) for i in issues), issues


def test_without_claims_strict_holds_the_numbers_to_the_data():
    # Not checked at all by default: the author has asked for nothing.
    assert vet.unaccounted_numbers(story(STRAY, claims=[])) == []
    assert _fidelity(story(STRAY, claims=[])).passed
    assert not _fidelity(story(STRAY, claims=[]), strict=True).passed
    assert _fidelity(story("West sold 1,000.", claims=[]), strict=True).passed


def test_the_other_fidelity_checks_are_unchanged_by_strict():
    wrong = story(claims=[dict(CLAIM, text="North tripled its sales", value=1.2, unit="ratio")])
    assert not _fidelity(wrong).passed
    assert len(_fidelity(wrong, strict=True).issues) >= len(_fidelity(wrong).issues)


# ---- bundle, build, the CLI and the MCP tools --------------------------------

def _project(tmp_path, data):
    res = build(data, tmp_path / "p", check_claims=False)   # write it; bundle below
    return res.html.parent.parent


def test_bundle_strict_refuses_and_writes_nothing(tmp_path):
    from dstory.bundle import bundle
    proj = _project(tmp_path, story(STRAY))
    (proj / "dist" / "story.html").unlink()
    with pytest.raises(UnaccountedNumbersError) as e:
        bundle(proj, strict=True)
    assert isinstance(e.value, ClaimDriftError)          # old handlers still catch it
    assert '"2,700"' in str(e.value) and "plain_numbers" in str(e.value)
    assert not (proj / "dist" / "story.html").exists()
    # Without strict it bundles, with the same text as a warning.
    r = bundle(proj)
    assert any('"2,700"' in w for w in r.warnings)


def test_build_strict_and_meta_vet_strict(tmp_path):
    with pytest.raises(UnaccountedNumbersError):
        build(story(STRAY), tmp_path / "a", strict=True)
    with pytest.raises(UnaccountedNumbersError):
        build(story(STRAY, strict=True), tmp_path / "b")
    assert build(story(STRAY, strict=True), tmp_path / "c", strict=False).html.exists()
    res = build(story("West sold 1,000."), tmp_path / "d", strict=True, vet=True, browser=False)
    assert res.passed


def test_vet_strict_fails_data_fidelity_only(tmp_path):
    res = build(story(STRAY), tmp_path / "p")
    data = tmp_path / "p" / "data.json"
    assert vet.vet(res.html, data=data, browser=False).passed
    rep = vet.vet(res.html, data=data, browser=False, strict=True)
    assert not rep.passed
    failed = [d.name for d in rep.dimensions if not d.passed]
    assert failed == ["Data fidelity"]


def test_the_cli_takes_strict(tmp_path, monkeypatch):
    from click.testing import CliRunner
    from dstory.cli import cli
    res = build(story(STRAY), tmp_path / "p")
    proj = res.html.parent.parent
    monkeypatch.chdir(tmp_path)
    run = CliRunner().invoke
    out = run(cli, ["bundle", "p", "--strict"])
    assert out.exit_code == 1 and "Strict" in out.output and "2,700" in out.output, out.output
    assert run(cli, ["bundle", "p"]).exit_code == 0
    html, data = str(proj / "dist" / "story.html"), str(proj / "data.json")
    assert run(cli, ["vet", html, "--data", data, "--no-browser"]).exit_code == 0
    out = run(cli, ["vet", html, "--data", data, "--no-browser", "--strict"])
    assert out.exit_code == 1, out.output
    out = run(cli, ["vet", html, "--data", data, "--no-browser", "--strict", "--json"])
    assert out.exit_code == 1
    report = json.loads(out.stdout)
    assert not report["passed"] and any("2,700" in f["message"] for f in report["failures"])


def test_a_markdown_story_builds_strict(tmp_path):
    from click.testing import CliRunner
    from dstory.cli import cli
    (tmp_path / "sales.csv").write_text("region,sales\nNorth,4150\nSouth,2716\n", encoding="utf-8")
    md = tmp_path / "story.md"
    md.write_text("---\ntitle: Sales\ndata: sales.csv\nsource: Example\n---\n\n"
                  "## North sold {=value(sales, region=\"North\")}\n\nSouth sold 9,999.\n\n"
                  "::: chart bar-steps\nlabel: region\ny: sales\n:::\n", encoding="utf-8")
    out = CliRunner().invoke(cli, ["build", str(md), "--no-browser", "--strict"])
    assert out.exit_code == 1 and "9,999" in out.output, out.output


def test_the_mcp_tools_take_strict(tmp_path):
    from dstory import agent
    build(story(STRAY), tmp_path / "p")
    r = agent.bundle_story("p", root=tmp_path, strict=True)
    assert r["bundled"] is False and any("2,700" in x for x in r["unaccounted"])
    assert agent.bundle_story("p", root=tmp_path)["bundled"] is True
    assert agent.vet_story("p", root=tmp_path, browser=False)["passed"] is True
    assert agent.vet_story("p", root=tmp_path, browser=False, strict=True)["passed"] is False


def test_meta_vet_strict_is_in_the_schema():
    from dstory import Story
    Story.model_validate(story(strict=True))
    from dstory.schema import unknown_key_hints
    assert unknown_key_hints(story(strict=True)) == []


# ---- dstory draft is strict-clean by construction ----------------------------

DOCS = sorted(glob.glob(str(ROOT / "docs" / "**" / "*.html"), recursive=True))
CSVS = sorted(glob.glob(str(ROOT / "docs" / "**" / "*.csv"), recursive=True))


@pytest.mark.parametrize("csv", CSVS, ids=[Path(c).stem for c in CSVS])
def test_every_draft_of_the_docs_data_is_strict_clean(csv):
    pd = pytest.importorskip("pandas")
    d = dstory.draft(pd.read_csv(csv), title="A drafted story", source="Example")
    r = _fidelity(d.story, strict=True)
    assert r.passed, r.issues
    assert not [x for x in d.reasons if x.startswith("(dropped)")], d.reasons


# The focus example says one number its data cannot check, on purpose: "ending
# 142 years of coal power in Britain" (the data runs 2000 to 2024). It is how
# the site shows a "not checked against the data" receipt (#76, milestone 3).
ON_PURPOSE = {"britain-up-close.html": '"142"'}


def test_every_story_in_the_docs_is_strict_clean():
    seen = 0
    for path in DOCS:
        data = vet.embedded_data(Path(path).read_text(encoding="utf-8"))
        if not data or "/demo/" in path.replace("\\", "/"):
            continue                              # the demo is pinned until #94
        seen += 1
        r = _fidelity(data, strict=True)
        said = ON_PURPOSE.get(Path(path).name)
        if said:
            assert len(r.issues) == 1 and said in r.issues[0], (path, r.issues)
            continue
        assert r.passed, (path, r.issues)
    assert seen >= 20


def test_a_drafted_scene_that_says_a_stray_number_is_dropped(monkeypatch):
    pd = pytest.importorskip("pandas")
    draft_mod = importlib.import_module("dstory.draft")
    real = draft_mod._Drafter._trend_text

    def noisy(self, *a, **kw):
        h, c, ipk, drop = real(self, *a, **kw)
        return h, (c + " " if c else "") + "It sold 9,999 boxes.", ipk, drop

    monkeypatch.setattr(draft_mod._Drafter, "_trend_text", noisy)
    df = pd.DataFrame({"year": [2020, 2021, 2022, 2023], "sales": [10, 14, 13, 20]})
    # The trend is this table's only scene, so dropping it leaves no story:
    # draft() says so, with the reason, instead of writing an empty page (#129).
    with pytest.raises(ValueError, match='\\(dropped\\) scene-trend: it says "9,999"'):
        dstory.draft(df, title="Sales")


# ---- in a real browser ------------------------------------------------------

def test_in_a_browser_strict_fails_fidelity_and_nothing_else(tmp_path):
    pytest.importorskip("playwright.sync_api")
    from dstory.vet import browser_available
    ok, why = browser_available()
    if not ok:
        pytest.skip(why)
    from dstory import recipe_js
    data_in = story(claims=[dict(CLAIM, scene="s1")])
    data_in["scenes"][0].update(kind="scrolly", config={"label": "region", "y": "sales"},
                                steps=[{"headline": "North leads", "commentary": STRAY}])
    res = build(data_in, tmp_path / "p", vendor=True, scenes={"s1": recipe_js("bar-steps", "s1")})
    data = tmp_path / "p" / "data.json"
    rep = vet.vet(res.html, data=data, strict=True)
    assert not rep.skipped
    assert [d.name for d in rep.dimensions if not d.passed] == ["Data fidelity"], \
        [(d.name, d.issues) for d in rep.dimensions]
    assert vet.vet(res.html, data=data, browser=False).passed
