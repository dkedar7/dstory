"""#21 milestone 2: the authoring tools, and #92.

`get_story`, `add_scene`, `update_scene`, `remove_scene`, `set_claim` and
`set_meta` change a project through its data.json. A request the schema
refuses comes back as {"ok": false, "errors": [{"field", "message", ...}]}
and nothing is written; a change that makes the prose contradict a claim is
written and named under "fidelity", and the bundle then refuses the story.

#92: `bundle_story` reported `self_contained: true` for a file whose charts
load from a CDN. It is now true only when the file loads no script from the
network, and `remote` lists the hosts when it does.

The last test drives the real stdio server with the MCP Python client, then
opens the bundled file in Chromium with the network cut off and reads the
scene the tools added.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from dstory import agent
from dstory.cookbook import (list_recipes, recipe_columns, recipe_header, recipe_js,
                             recipe_optional_columns)

ROOT = Path(__file__).resolve().parents[1]
MIX = ROOT / "docs" / "drafted" / "mix.csv"
ROWS = [{"fuel": "Coal", "y2014": 39, "y2024": 15}, {"fuel": "Gas", "y2014": 27, "y2024": 43},
        {"fuel": "Renewables", "y2014": 15, "y2024": 23}]
CONFIG = {"label": "fuel", "start": "y2014", "end": "y2024", "start_label": "2014",
          "end_label": "2024", "highlight": ["Coal"]}
COAL = {"op": "pp", "after": {"sum": "y2024", "where": {"fuel": "Coal"}},
        "before": {"sum": "y2014", "where": {"fuel": "Coal"}}}


@pytest.fixture
def project(tmp_path_factory, _drafted):
    """A fresh copy of a drafted project for each test."""
    root = tmp_path_factory.mktemp("authoring")
    shutil.copytree(_drafted, root / "mix")
    shutil.copy(MIX, root / "mix.csv")
    return root


@pytest.fixture(scope="module")
def _drafted(tmp_path_factory):
    pytest.importorskip("pandas")
    root = tmp_path_factory.mktemp("draft")
    shutil.copy(MIX, root / "mix.csv")
    agent.draft_story("mix.csv", root=root, title="Power mix", browser=False)
    return root / "mix"


def _data(root):
    return json.loads((root / "mix" / "data.json").read_text(encoding="utf-8"))


def _fields(result):
    return [e["field"] for e in result["errors"]]


def _add(root, **over):
    args = dict(recipe="slope-chart", rows=ROWS, config=CONFIG,
                headline="Coal fell 24 points while gas rose",
                alt="Slope chart: coal 39 to 15, gas 27 to 43, renewables 15 to 23.")
    args.update(over)
    return agent.add_scene("mix", "scene-two", root=root, **args)


# ---------- recipes ----------

@pytest.mark.parametrize("name", [r.name for r in list_recipes()])
def test_the_columns_a_recipe_documents_are_the_ones_its_code_reads(name):
    """add_scene refuses a dataset that lacks a recipe's columns. The defaults
    it checks come from the recipe's header, so the header must match the code."""
    cols = recipe_columns(name)
    assert cols, name
    js = recipe_js(name, "s")
    for key, default in cols.items():
        assert f'cfg.{key} || "{default}"' in js, (name, key, default)
    assert recipe_optional_columns(name) <= set(cols)
    assert recipe_header(name).startswith(f"recipe: {name}")


# ---------- get_story ----------

def test_get_story_shows_the_project_without_its_rows(project):
    got = agent.get_story("mix", root=project)
    assert got["meta"]["title"] == "Power mix"
    by_id = {s["id"]: s for s in got["scenes"]}
    assert by_id["scene-shift"]["recipe"] == "slope-chart"
    assert by_id["scene-shift"]["script"] == "scenes/scene-shift.js"
    assert by_id["scene-shift"]["headline"] and "config" in by_id["scene-shift"]
    shift = got["datasets"]["shift"]
    assert shift["columns"] == ["source", "start", "end"] and shift["rows"] == 4
    assert len(shift["sample"]) == 3 and shift["used_by"] == ["scene-shift"]
    assert got["claims"] and got["html"].endswith("story.html") and got["stale"] is False
    assert agent.get_story("mix", root=project, sample=0)["datasets"]["shift"]["sample"] == []


# ---------- add_scene ----------

def test_add_scene_writes_the_scene_its_rows_and_its_chart(project):
    r = _add(project, after="scene-trend")
    assert r["ok"] is True, r
    assert r["wrote"] == ["data.json", "scenes/scene-two.js", "index.html"]
    assert r["recipe"]["name"] == "slope-chart" and r["recipe"]["kind"] == "simple"
    assert "Dataset rows" in r["recipe"]["documentation"]
    assert r["fidelity"]["passed"] is True and r["next"] == agent.NEXT_OK
    d = _data(project)
    ids = [s["id"] for s in d["scenes"]]
    assert ids.index("scene-two") == ids.index("scene-trend") + 1
    assert d["datasets"]["two"] == ROWS
    scene = d["scenes"][ids.index("scene-two")]
    assert scene["kind"] == "simple" and scene["dataset"] == "two" and scene["config"] == CONFIG
    js = (project / "mix" / "scenes" / "scene-two.js").read_text(encoding="utf-8")
    assert 'STORY.register("scene-two"' in js and "// recipe: slope-chart" in js
    assert '<script src="scenes/scene-two.js" defer></script>' in (
        project / "mix" / "index.html").read_text(encoding="utf-8")
    # And the story still bundles and vets.
    b = agent.bundle_story("mix", root=project)
    assert b["bundled"] is True, b
    assert agent.vet_story("mix", root=project, browser=False)["passed"] is True


def test_a_recipe_given_the_wrong_columns_is_refused_field_by_field(project):
    before = (project / "mix" / "data.json").read_text(encoding="utf-8")
    r = _add(project, config=None)
    assert r["ok"] is False and r["wrote"] == []
    assert _fields(r) == ["scenes.scene-two.config.label", "scenes.scene-two.config.start",
                          "scenes.scene-two.config.end"]
    first = r["errors"][0]
    assert first["got"] == "label" and first["columns"] == ["fuel", "y2014", "y2024"]
    assert "with no config.label it reads 'label'" in first["message"]
    # Nothing was written: not the scene, not its rows, not its script.
    assert (project / "mix" / "data.json").read_text(encoding="utf-8") == before
    assert not (project / "mix" / "scenes" / "scene-two.js").exists()
    # A column named in config that is not there, with the nearest one.
    r = _add(project, config=dict(CONFIG, start="y_2014"))
    assert _fields(r) == ["scenes.scene-two.config.start"]
    assert "config.start names 'y_2014'" in r["errors"][0]["message"]
    assert "Did you mean 'y2014'?" in r["errors"][0]["message"]


def test_an_unknown_recipe_comes_back_with_the_ones_there_are(project):
    r = _add(project, recipe="slop-chart")
    assert r["ok"] is False and _fields(r) == ["recipe"]
    assert "Did you mean 'slope-chart'?" in r["errors"][0]["message"]
    assert set(r["errors"][0]["recipes"]) == {x.name for x in list_recipes()}


def test_add_scene_refuses_what_would_overwrite(project):
    r = agent.add_scene("mix", "scene-shift", root=project, headline="Again")
    assert _fields(r) == ["id"] and "update_scene" in r["errors"][0]["message"]
    # Rows under the name of a dataset another scene draws.
    r = _add(project, dataset="shift")
    assert _fields(r) == ["dataset"] and "scene-shift" in r["errors"][0]["message"]
    # A script that is already there and is the author's own.
    mine = project / "mix" / "scenes" / "scene-two.js"
    mine.write_text("// my own chart\n", encoding="utf-8")
    r = _add(project)
    assert _fields(r) == ["id"] and "force=true" in r["errors"][0]["message"]
    assert mine.read_text(encoding="utf-8") == "// my own chart\n"
    r = _add(project, force=True)
    assert r["ok"] is True
    saved = list((project / "mix" / ".dstory-backup" / "scenes").glob("scene-two.js*"))
    assert len(saved) == 1 and saved[0].read_text(encoding="utf-8") == "// my own chart\n"


def test_add_scene_reads_rows_from_a_file_under_the_root(project):
    r = agent.add_scene("mix", "scene-file", root=project, recipe="small-multiples",
                        data_file="mix.csv", headline="Four sources, one scale",
                        config={"x": "year", "series": "source", "y": "share_pct"})
    assert r["ok"] is True, r
    d = _data(project)
    assert len(d["datasets"]["file"]) == 44 and set(d["datasets"]["file"][0]) == {
        "year", "source", "share_pct"}
    assert any("no alt text" in w for w in r["warnings"])
    r = agent.add_scene("mix", "scene-none", root=project, recipe="waffle", data_file="no.csv")
    assert _fields(r) == ["data_file"]
    with pytest.raises(agent.AgentError, match="outside the allowed root"):
        agent.add_scene("mix", "scene-out", root=project, recipe="waffle",
                        data_file="../secret.csv")
    r = agent.add_scene("mix", "scene-both", root=project, recipe="waffle", rows=ROWS,
                        data_file="mix.csv")
    assert _fields(r) == ["rows"]
    r = agent.add_scene("mix", "scene-rows", root=project, recipe="waffle", rows="a,b\n1,2")
    assert _fields(r) == ["rows"] and "list of objects" in r["errors"][0]["message"]


def test_a_scene_of_text_needs_no_script_and_a_chart_without_a_recipe_gets_a_stub(project):
    r = agent.add_scene("mix", "scene-aside", root=project, kind="bleed",
                        headline="Then the plants closed", commentary="Twelve of them.")
    assert r["ok"] is True and r["wrote"] == ["data.json"], r
    assert not (project / "mix" / "scenes" / "scene-aside.js").exists()
    r = agent.add_scene("mix", "scene-own", root=project, rows=ROWS, headline="My own chart",
                        alt="A chart.")
    assert r["ok"] is True and "scenes/scene-own.js" in r["wrote"]
    assert any("blank stub" in w for w in r["warnings"])
    # The schema's own errors, by field.
    r = agent.add_scene("mix", "scene bad", root=project, kind="sideways", headline="x")
    assert r["ok"] is False
    assert set(_fields(r)) == {"scenes.scene bad.id", "scenes.scene bad.kind"}
    r = agent.add_scene("mix", "scene-k", root=project, recipe="bar-steps", kind="simple",
                        rows=[{"label": "a", "value": 1}])
    assert _fields(r) == ["kind"] and "'scrolly'" in r["errors"][0]["message"]
    r = agent.add_scene("mix", "scene-d", root=project, recipe="waffle", dataset="nope")
    assert _fields(r) == ["scenes.scene-d.dataset"] and "shift" in r["errors"][0]["datasets"]
    r = agent.add_scene("mix", "scene-a", root=project, headline="x", after="scene-trnd")
    assert _fields(r) == ["after"] and "Did you mean 'scene-trend'?" in r["errors"][0]["message"]


# ---------- update_scene ----------

def test_update_scene_changes_only_what_it_is_given(project):
    assert _add(project)["ok"]
    r = agent.update_scene("mix", "scene-two", root=project, commentary="Gas took its place.",
                           config={"highlight": ["Gas"], "end_label": None},
                           fields={"width": "wide"})
    assert r["ok"] is True, r
    assert set(r["changed"]) == {"commentary", "config", "width"}
    assert r["changed"]["commentary"] == {"from": None, "to": "Gas took its place."}
    scene = next(s for s in _data(project)["scenes"] if s["id"] == "scene-two")
    assert scene["config"] == {"label": "fuel", "start": "y2014", "end": "y2024",
                               "start_label": "2014", "highlight": ["Gas"]}
    assert scene["headline"] == "Coal fell 24 points while gas rose" and scene["width"] == "wide"
    # The same request again changes nothing and writes nothing.
    again = agent.update_scene("mix", "scene-two", root=project, commentary="Gas took its place.")
    assert again["ok"] is True and again["changed"] == {} and again["wrote"] == []
    # null in fields removes the key.
    r = agent.update_scene("mix", "scene-two", root=project, fields={"width": None})
    assert "width" not in next(s for s in _data(project)["scenes"] if s["id"] == "scene-two")


def test_update_scene_refuses_what_the_schema_refuses(project):
    before = (project / "mix" / "data.json").read_text(encoding="utf-8")
    r = agent.update_scene("mix", "scene-shift", root=project,
                           fields={"kind": "sideways", "width": "huge"})
    assert r["ok"] is False and r["wrote"] == []
    assert _fields(r) == ["scenes.scene-shift.kind", "scenes.scene-shift.width"]
    assert r["errors"][0]["got"] == "sideways" and "'scrolly'" in r["errors"][0]["message"]
    r = agent.update_scene("mix", "scene-shift", root=project, config={"start": "begin"})
    assert _fields(r) == ["scenes.scene-shift.config.start"]
    assert r["errors"][0]["columns"] == ["source", "start", "end"]
    r = agent.update_scene("mix", "scene-shift", root=project, fields={"id": "scene-new"})
    assert _fields(r) == ["fields.id"]
    r = agent.update_scene("mix", "scene-shfit", root=project, headline="x")
    assert _fields(r) == ["id"] and "Did you mean 'scene-shift'?" in r["errors"][0]["message"]
    assert (project / "mix" / "data.json").read_text(encoding="utf-8") == before
    # A key that looks like a mistyped field is written (a script may read
    # it) and named in the warnings.
    r = agent.update_scene("mix", "scene-shift", root=project, fields={"source": "Ember"})
    assert r["ok"] is True and any("did you mean 'source_line'" in w for w in r["warnings"])


def test_text_that_contradicts_a_claim_is_written_and_named(project):
    d = _data(project)
    claim = next(c for c in d["claims"] if c.get("unit") == "pp" and c["scene"] == "scene-shift")
    points = abs(round(claim["value"]))
    scene = next(s for s in d["scenes"] if s["id"] == "scene-shift")
    assert f"{points} points" in scene["headline"], scene["headline"]
    wrong = scene["headline"].replace(f"{points} points", f"{points + 30} points")
    r = agent.update_scene("mix", "scene-shift", root=project, headline=wrong)
    assert r["ok"] is True and r["wrote"] == ["data.json"]
    assert r["fidelity"]["passed"] is False and r["next"] == agent.NEXT_DRIFT
    fail = r["fidelity"]["failures"][0]
    assert fail["scene"] == "scene-shift" and fail["claim"] and f"{points + 30} points" in fail["message"]
    b = agent.bundle_story("mix", root=project)
    assert b["bundled"] is False and any(f"{points + 30} points" in ln for ln in b["claim_drift"])
    r = agent.update_scene("mix", "scene-shift", root=project, headline=scene["headline"])
    assert r["fidelity"]["passed"] is True and r["next"] == agent.NEXT_OK
    assert agent.bundle_story("mix", root=project)["bundled"] is True


def test_update_scene_replaces_rows_and_says_who_else_draws_them(project):
    d = _data(project)
    rows = [dict(r) for r in d["datasets"]["race"]][:-4]
    agent.update_scene("mix", "scene-panels", root=project, fields={"dataset": "race"})
    r = agent.update_scene("mix", "scene-race", root=project, rows=rows)
    assert r["ok"] is True, r
    assert r["rows_replaced"] == {"dataset": "race", "rows": 40, "was": 44}
    assert any("also drawn by scene-panels" in w for w in r["warnings"])
    assert len(_data(project)["datasets"]["race"]) == 40


# ---------- remove_scene ----------

def test_remove_scene_takes_its_claims_script_and_data_with_it(project):
    assert _add(project)["ok"]
    assert agent.set_claim("mix", "c-two", root=project, scene="scene-two",
                           text="Coal's share {phrase}", compute=COAL)["ok"]
    r = agent.remove_scene("mix", "scene-two", root=project)
    assert r["ok"] is True, r
    assert r["removed"]["scene"] == "scene-two" and r["removed"]["claims"] == ["c-two"]
    assert r["removed"]["dataset"] == "two"
    assert Path(r["removed"]["script_saved_to"]).is_file()
    d = _data(project)
    assert "scene-two" not in [s["id"] for s in d["scenes"]] and "two" not in d["datasets"]
    assert "c-two" not in [c["id"] for c in d["claims"]]
    assert not (project / "mix" / "scenes" / "scene-two.js").exists()
    index = (project / "mix" / "index.html").read_text(encoding="utf-8")
    assert "scenes/scene-two.js" not in index and "scenes/scene-shift.js" in index
    assert agent.bundle_story("mix", root=project)["bundled"] is True
    assert _fields(agent.remove_scene("mix", "scene-two", root=project)) == ["id"]


def test_the_last_scene_cannot_be_removed(project):
    ids = [s["id"] for s in _data(project)["scenes"]]
    for sid in ids[:-1]:
        assert agent.remove_scene("mix", sid, root=project)["ok"] is True
    r = agent.remove_scene("mix", ids[-1], root=project)
    assert r["ok"] is False and "only scene" in r["errors"][0]["message"]


# ---------- set_claim ----------

def test_set_claim_works_the_number_out_from_the_data(project):
    assert _add(project)["ok"]
    r = agent.set_claim("mix", "c-two", root=project, scene="scene-two",
                        text="Coal's share {phrase} in ten years", compute=COAL)
    assert r["ok"] is True, r
    assert r["claim"] == {"id": "c-two", "scene": "scene-two", "value": -24.0, "from": COAL,
                          "unit": "pp", "text": "Coal's share fell 24 percentage points in ten years"}
    assert r["fidelity"]["passed"] is True
    assert _data(project)["claims"][-1] == r["claim"]
    # A share, written with {value}; it has no unit.
    r = agent.set_claim("mix", "c-gas", root=project, scene="scene-two",
                        text="Gas is {value:.0%} of the three in 2024",
                        compute={"op": "share", "part": {"sum": "y2024", "where": {"fuel": "Gas"}},
                                 "whole": {"sum": "y2024"}})
    assert r["ok"] is True, r
    assert r["claim"]["text"] == "Gas is 53% of the three in 2024" and "unit" not in r["claim"]
    assert abs(r["claim"]["value"] - 43 / 81) < 1e-9
    # A superlative that does not hold is refused: gas did not fall the most.
    r = agent.set_claim("mix", "c-top", root=project, scene="scene-two", text="Gas {phrase}",
                        compute={"op": "pp", "after": {"sum": "y2024", "where": {"fuel": "Renewables"}},
                                 "before": {"sum": "y2014", "where": {"fuel": "Renewables"}},
                                 "rank": {"by": "fuel", "is": 1}})
    assert _fields(r) == ["compute"] and "Coal now does" in r["errors"][0]["message"]


def test_a_compute_the_data_cannot_answer_is_refused_field_by_field(project):
    assert _add(project)["ok"]
    before = (project / "mix" / "data.json").read_text(encoding="utf-8")

    def refused(compute, **more):
        r = agent.set_claim("mix", "c-x", root=project, scene="scene-two", text="x {phrase}",
                            compute=compute, **more)
        assert r["ok"] is False and r["wrote"] == [], r
        return r["errors"]

    e = refused(dict(COAL, after={"sum": "y2024", "where": {"fuel": "Cole"}}))
    assert [x["field"] for x in e] == ["compute.after.where.fuel"]
    assert "Did you mean 'Coal'?" in e[0]["message"] and e[0]["values"] == ["Coal", "Gas", "Renewables"]
    e = refused(dict(COAL, before={"sum": "y2041", "where": {"fule": "Coal"}}))
    assert [x["field"] for x in e] == ["compute.before.sum", "compute.before.where.fule"]
    assert e[0]["columns"] == ["fuel", "y2014", "y2024"]
    e = refused({"op": "percent", "after": COAL["after"], "before": COAL["before"]})
    assert [x["field"] for x in e] == ["compute.op"] and e[0]["example"]["op"] == "pct"
    e = refused({"op": "pct", "after": COAL["after"]})
    assert [x["field"] for x in e] == ["compute.before"]
    e = refused(dict(COAL, dataset="tow"))
    assert [x["field"] for x in e] == ["compute.dataset"] and "Did you mean 'two'?" in e[0]["message"]
    e = refused(COAL, value=3.0)
    assert [x["field"] for x in e] == ["value"]
    r = agent.set_claim("mix", "c-x", root=project, scene="scene-tow", text="x", value=1.0)
    assert _fields(r) == ["scene"] and "Did you mean 'scene-two'?" in r["errors"][0]["message"]
    r = agent.set_claim("mix", "c-x", root=project, scene="scene-two", value=1.0)
    assert _fields(r) == ["text"]
    r = agent.set_claim("mix", "c-x", root=project, scene="scene-two", text="x")
    assert _fields(r) == ["value"]
    r = agent.set_claim("mix", "c-x", root=project, scene="scene-two", text="x", value=2.0,
                        unit="times")
    assert _fields(r) == ["unit"]
    r = agent.set_claim("mix", "c-x", root=project, scene="scene-two", text="x {phrase}",
                        compute=COAL, style="plain")
    assert _fields(r) == ["style"]
    r = agent.set_claim("mix", "c-x", root=project, scene="scene-two", text="Gas {phrase}",
                        compute={"op": "value", "of": {"sum": "y2024", "where": {"fuel": "Gas"}}})
    assert _fields(r) == ["text"] and "{value}" in r["errors"][0]["message"]
    r = agent.set_claim("mix", "c-x", root=project, scene="scene-two", text="Gas {amount}",
                        value=43.0)
    assert _fields(r) == ["text"]
    assert (project / "mix" / "data.json").read_text(encoding="utf-8") == before


def test_a_drifted_claim_written_by_set_claim_fails_the_vet_by_its_id(project):
    """Acceptance criterion 4 of #21."""
    d = _data(project)
    claim = next(c for c in d["claims"] if c.get("unit") == "pp" and c["scene"] == "scene-shift")
    r = agent.set_claim("mix", claim["id"], root=project, value=claim["value"] * 3)
    assert r["ok"] is True and r["wrote"] == ["data.json"]
    assert "from" not in r["claim"]                 # typed by hand: it no longer follows the data
    assert r["fidelity"]["passed"] is False
    assert any(f["claim"] == claim["id"] for f in r["fidelity"]["failures"])
    rep = agent.vet_story("mix", root=project, browser=False)
    assert rep["passed"] is False
    assert any(f["claim"] == claim["id"] and f["dimension"] == "data_fidelity"
               for f in rep["failures"])
    # Worked out from the data again, it passes.
    r = agent.set_claim("mix", claim["id"], root=project, compute=claim["from"])
    assert r["fidelity"]["passed"] is True and r["claim"]["value"] == claim["value"]
    assert agent.bundle_story("mix", root=project)["bundled"] is True
    assert agent.vet_story("mix", root=project, browser=False)["passed"] is True


def test_set_claim_removes_a_claim(project):
    cid = _data(project)["claims"][0]["id"]
    r = agent.set_claim("mix", cid, root=project, remove=True)
    assert r["ok"] is True and r["removed"] == {"claim": cid}
    assert cid not in [c["id"] for c in _data(project)["claims"]]
    r = agent.set_claim("mix", cid, root=project, remove=True)
    assert _fields(r) == ["id"]


# ---------- set_meta ----------

def test_set_meta_changes_the_title_block_and_the_theme(project):
    r = agent.set_meta("mix", root=project, title="How Britain quit coal", author="A. Writer",
                       theme="warm-print", sources=["Ember", {"name": "DESNZ", "url": "https://x.org"}])
    assert r["ok"] is True, r
    assert set(r["changed"]) == {"title", "author", "theme", "sources"}
    assert any("next bundle_story" in w for w in r["warnings"])
    assert _data(project)["meta"]["title"] == "How Britain quit coal"
    b = agent.bundle_story("mix", root=project)
    assert b["bundled"] is True and any("Re-themed" in w for w in b["warnings"])
    html = Path(b["html"]).read_text(encoding="utf-8")
    assert "How Britain quit coal" in html and 'data-theme="warm-print"' in html
    again = agent.set_meta("mix", root=project, author="A. Writer")
    assert again["changed"] == {} and again["wrote"] == []


def test_set_meta_refuses_field_by_field(project):
    before = (project / "mix" / "data.json").read_text(encoding="utf-8")
    r = agent.set_meta("mix", root=project, theme="warm-prnt", mode="deck",
                       fields={"titel": "x"})
    assert r["ok"] is False
    assert _fields(r) == ["meta.theme", "meta.mode", "meta.titel"]
    assert "Did you mean 'warm-print'?" in r["errors"][0]["message"]
    assert "warm-print" in r["errors"][0]["themes"]
    assert r["errors"][1]["got"] == "deck" and "'slides'" in r["errors"][1]["message"]
    assert "Did you mean 'title'?" in r["errors"][2]["message"] and "title" in r["errors"][2]["allowed"]
    assert (project / "mix" / "data.json").read_text(encoding="utf-8") == before


# ---------- #92: does the file stand on its own ----------

def test_a_bundle_that_loads_from_a_cdn_is_not_called_self_contained(project):
    r = agent.bundle_story("mix", root=project)
    assert r["bundled"] is True
    assert r["remote"] == ["cdn.jsdelivr.net", "unpkg.com"] and r["vendored"] == []
    assert r["self_contained"] is False
    assert "vendor=true" in r["hint"] and "cdn.jsdelivr.net and unpkg.com" in r["hint"]


def test_self_contained_is_true_only_with_nothing_left_to_fetch():
    vendored = SimpleNamespace(self_contained=True, remote=[], vendored=["d3@7", "scrollama"])
    assert agent._network(vendored) == {"self_contained": True, "remote": [],
                                        "vendored": ["d3@7", "scrollama"]}
    # A local file that survived bundling, with every library inlined.
    local = SimpleNamespace(self_contained=False, remote=[], vendored=["d3@7"])
    assert agent._network(local)["self_contained"] is False
    # Vendoring that fell back to the CDN for one library.
    partial = SimpleNamespace(self_contained=True, remote=["cdn.jsdelivr.net"], vendored=["d3@7"])
    got = agent._network(partial)
    assert got["self_contained"] is False and "cdn.jsdelivr.net" in got["hint"]


def test_draft_story_says_whether_its_file_needs_the_network(tmp_path):
    pytest.importorskip("pandas")
    shutil.copy(MIX, tmp_path / "mix.csv")
    out = agent.draft_story("mix.csv", root=tmp_path, title="Power mix", browser=False)
    assert out["self_contained"] is False and out["remote"] and "vendor=true" in out["hint"]


def test_bundle_story_returns_a_broken_data_json_as_fields(project):
    p = project / "mix" / "data.json"
    d = _data(project)
    d["scenes"][0]["kind"] = "sideways"
    p.write_text(json.dumps(d), encoding="utf-8")
    r = agent.bundle_story("mix", root=project)
    assert r["bundled"] is False
    assert [e["field"] for e in r["errors"]] == [f"scenes.{d['scenes'][0]['id']}.kind"]
    p.write_text("{not json", encoding="utf-8")
    with pytest.raises(agent.AgentError, match="not valid JSON"):
        agent.get_story("mix", root=project)


# ---------- one browser for every screenshot ----------

def test_screenshots_share_one_browser(project):
    pytest.importorskip("playwright.sync_api")
    from dstory.vet import browser_available
    ok, why = browser_available()
    if not ok:
        pytest.skip(why)
    agent._browser.close()
    start = agent._browser.launches
    first = agent.get_screenshot("mix", root=project)
    second = agent.get_screenshot("mix", root=project, scene="scene-shift", width=390, height=844)
    assert first[:8] == second[:8] == b"\x89PNG\r\n\x1a\n" and first != second
    assert agent._browser.launches == start + 1
    with pytest.raises(agent.AgentError, match="No scene 'scene-nope'"):
        agent.get_screenshot("mix", root=project, scene="scene-nope")
    assert agent._browser.launches == start + 1        # an error does not cost the browser
    agent._browser.close()
    assert agent.get_screenshot("mix", root=project)[:4] == b"\x89PNG"
    assert agent._browser.launches == start + 2        # closed, it starts again when asked


# ---------- the real server, over stdio ----------

def test_mcp_authoring_end_to_end(tmp_path):
    pytest.importorskip("mcp")
    pytest.importorskip("pandas")
    pytest.importorskip("playwright.sync_api")
    import anyio
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    shutil.copy(MIX, tmp_path / "mix.csv")
    params = StdioServerParameters(
        command=sys.executable,
        args=["-c", "from dstory.cli import cli; cli()", "mcp", "--root", str(tmp_path)])
    seen: dict = {}

    async def drive():
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as s:
                await s.initialize()

                async def call(tool, **args):
                    r = await s.call_tool(tool, args)
                    assert not r.isError, r.content
                    out = r.structuredContent or json.loads(r.content[0].text)
                    return out.get("result", out)

                tools = {t.name: t for t in (await s.list_tools()).tools}
                assert set(tools) >= {"draft_story", "get_story", "add_scene", "update_scene",
                                      "remove_scene", "set_claim", "set_meta", "bundle_story",
                                      "vet_story", "get_screenshot"}
                # The assistant learns the recipes and their rows from the tool itself.
                assert "- slope-chart (simple):" in tools["add_scene"].description
                assert '"<start>": 42' in tools["add_scene"].description

                await call("draft_story", path="mix.csv", title="Power mix")
                story = await call("get_story", project="mix")
                assert [x["id"] for x in story["scenes"]][0] == "scene-trend"

                bad = await call("add_scene", project="mix", id="scene-two", recipe="slope-chart",
                                 rows=ROWS, headline="Coal fell 24 points while gas rose")
                assert bad["ok"] is False
                assert bad["errors"][0]["field"] == "scenes.scene-two.config.label"

                good = await call("add_scene", project="mix", id="scene-two", recipe="slope-chart",
                                  rows=ROWS, config=CONFIG, after="scene-trend",
                                  headline="Coal fell 24 points while gas rose",
                                  alt="Slope chart: coal 39 to 15, gas 27 to 43.")
                assert good["ok"] is True, good

                claim = await call("set_claim", project="mix", id="c-two", scene="scene-two",
                                   text="Coal's share {phrase}", compute=COAL)
                assert claim["claim"]["value"] == -24.0

                drift = await call("update_scene", project="mix", id="scene-two",
                                   headline="Coal fell 42 points while gas rose")
                assert drift["ok"] is True and drift["fidelity"]["passed"] is False
                assert drift["fidelity"]["failures"][0]["claim"] == "c-two"
                refused = await call("bundle_story", project="mix", vendor=True)
                assert refused["bundled"] is False and "42 points" in refused["claim_drift"][0]

                fixed = await call("update_scene", project="mix", id="scene-two",
                                   headline="Coal fell 24 points while gas rose")
                assert fixed["fidelity"]["passed"] is True
                meta = await call("set_meta", project="mix", theme="warm-print")
                assert meta["ok"] is True

                gone = await call("remove_scene", project="mix", id="scene-race")
                assert gone["removed"]["scene"] == "scene-race"

                done = await call("bundle_story", project="mix", vendor=True)
                assert done["bundled"] is True and done["remote"] == [], done
                assert done["self_contained"] is True and "hint" not in done
                seen["html"] = done["html"]

                rep = await call("vet_story", project="mix")
                assert rep["passed"] is True, rep["failures"]

                r = await s.call_tool("get_screenshot", {"project": "mix", "scene": "scene-two"})
                assert not r.isError and r.content[0].mimeType == "image/png"

                # Acceptance criterion 4 of #21: a drifted claim written with
                # set_claim makes vet_story fail, and name the claim.
                typed = await call("set_claim", project="mix", id="c-two", value=-60.0, unit="pp")
                assert typed["ok"] is True and typed["fidelity"]["passed"] is False
                rep = await call("vet_story", project="mix", browser=False)
                assert rep["passed"] is False
                assert any(f["claim"] == "c-two" and f["dimension"] == "data_fidelity"
                           for f in rep["failures"]), rep["failures"]

    anyio.run(drive)

    # What the reader gets, with every network request refused.
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        page = b.new_page(viewport={"width": 1280, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(("file:", "data:"))
                   else r.abort())
        page.goto(Path(seen["html"]).as_uri())
        page.wait_for_timeout(1200)
        ids = page.evaluate(
            "[...document.querySelectorAll('section[data-scene]')].map(s => s.dataset.scene)")
        sec = page.locator('section[data-scene="scene-two"]')
        sec.scroll_into_view_if_needed()
        page.wait_for_timeout(1500)
        headline = sec.locator("h2").inner_text()
        labels = sec.locator("svg text").all_text_contents()
        lines = sec.locator("svg g.slope line").count()
        theme = page.evaluate("document.documentElement.dataset.theme")
        b.close()
    assert not errors, errors
    assert ids.index("scene-two") == ids.index("scene-trend") + 1 and "scene-race" not in ids
    assert headline == "Coal fell 24 points while gas rose"
    assert lines == 3 and any("Coal" in t and "15" in t for t in labels), labels
    assert theme == "warm-print"


def test_the_readme_s_python_example_runs(project, monkeypatch):
    """The README shows one authoring call from Python. Here it is, run."""
    import re

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = readme.split("## From an AI assistant: `dstory mcp`", 1)[1].split("\n## ", 1)[0]
    code = re.search(r"```python\n(from dstory import agent\n.*?)```", section, re.S).group(1)
    shutil.copytree(project / "mix", project / "my-story")
    monkeypatch.chdir(project)
    scope: dict = {}
    exec(code, scope)                                    # noqa: S102 - the README's own snippet
    d = json.loads((project / "my-story" / "data.json").read_text(encoding="utf-8"))
    assert d["scenes"][-1]["id"] == "scene-vote" and d["datasets"]["vote"][0] == {"label": "Yes", "value": 62}
    assert (project / "my-story" / "scenes" / "scene-vote.js").is_file()
    assert agent.bundle_story("my-story", root=project)["bundled"] is True
    assert agent.vet_story("my-story", root=project, browser=False)["passed"] is True


# ---------- what a review of the first version found ----------

def test_rows_that_cannot_be_stored_are_refused_before_anything_is_written(project):
    import decimal

    index = (project / "mix" / "index.html").read_text(encoding="utf-8")
    for rows in ([{"fuel": "Coal", "y2014": decimal.Decimal("39"), "y2024": 15}],
                 [{"fuel": "Coal", "y2014": float("nan"), "y2024": 15}],
                 [{}], []):
        r = _add(project, rows=rows)
        assert r["ok"] is False and _fields(r) == ["rows"], (rows, r)
    # The script used to be written and wired before data.json failed to save.
    assert not (project / "mix" / "scenes" / "scene-two.js").exists()
    assert (project / "mix" / "index.html").read_text(encoding="utf-8") == index
    (project / "empty.csv").write_text("fuel,y2014,y2024\n", encoding="utf-8")
    r = _add(project, rows=None, data_file="empty.csv")
    assert _fields(r) == ["data_file"] and "no rows" in r["errors"][0]["message"]
    r = agent.update_scene("mix", "scene-shift", root=project, data_file="empty.csv")
    assert _fields(r) == ["data_file"] and len(_data(project)["datasets"]["shift"]) == 4


def test_a_kind_given_in_fields_is_the_kind(project):
    r = agent.add_scene("mix", "scene-k", root=project, recipe="slope-chart", rows=ROWS,
                        config=CONFIG, fields={"kind": "scrolly"})
    assert _fields(r) == ["kind"] and "'simple'" in r["errors"][0]["message"]
    r = agent.add_scene("mix", "scene-b", root=project, headline="Then the plants closed",
                        fields={"kind": "bleed"})
    assert r["ok"] is True and r["scene"]["kind"] == "bleed"


def test_rows_for_a_scene_of_text_are_refused(project):
    assert agent.add_scene("mix", "scene-aside", root=project, headline="An aside")["ok"]
    r = agent.update_scene("mix", "scene-aside", root=project, rows=ROWS)
    assert _fields(r) == ["rows"] and "text only" in r["errors"][0]["message"]
    assert "aside" not in _data(project)["datasets"]


def test_a_script_whose_header_names_no_recipe_does_not_stop_an_update(project):
    f = project / "mix" / "scenes" / "scene-shift.js"
    js = f.read_text(encoding="utf-8")
    assert "// recipe: slope-chart" in js
    f.write_text(js.replace("// recipe: slope-chart", "// recipe: my-own-chart"), encoding="utf-8")
    r = agent.update_scene("mix", "scene-shift", root=project, commentary="Edited.")
    assert r["ok"] is True, r
    assert agent.get_story("mix", root=project)["scenes"][2]["recipe"] == "my-own-chart"


def test_set_claim_answers_wrong_shapes_with_fields(project):
    assert _add(project)["ok"]
    before = (project / "mix" / "data.json").read_text(encoding="utf-8")

    def refused(**kw):
        r = agent.set_claim("mix", "c-x", root=project, scene="scene-two", **kw)
        assert r["ok"] is False and r["wrote"] == [], r
        return _fields(r)

    where = dict(COAL, after={"sum": "y2024", "where": "fuel = Coal"})
    assert refused(text="x {phrase}", compute=where) == ["compute.after.where"]
    assert refused(text="x", compute={"op": ["pp"]}) == ["compute.op"]
    # A rank dstory cannot read used to be stored and never checked.
    assert refused(text="x {phrase}", compute=dict(COAL, rank={"by": "fule"})) == ["compute.rank.by"]
    assert refused(text="x {phrase}", compute=dict(COAL, rank="fuel")) == ["compute.rank"]
    assert refused(text="x {phrase}", compute=dict(COAL, rank={"by": "fuel", "is": 0})) == [
        "compute.rank.is"]
    assert refused(text="x {phrase}", compute=COAL, unit="pct") == ["unit"]
    # A change across zero has no words; a placeholder Python cannot fill.
    assert refused(text="Profit {phrase}", value=-150.0, unit="pct") == ["text"]
    assert refused(text="x {value.real.imag.x}", value=2.0) == ["text"]
    assert refused(text="x {value[0]}", value=2.0) == ["text"]
    assert (project / "mix" / "data.json").read_text(encoding="utf-8") == before
    # The same value stated with {value} is fine.
    r = agent.set_claim("mix", "c-x", root=project, scene="scene-two",
                        text="Profit went from a gain to a loss ({value:+.0f}%)", value=-150.0,
                        unit="pct")
    assert r["ok"] is True and r["claim"]["text"].endswith("(-150%)")


def test_a_claim_s_unit_follows_its_value(project):
    d = _data(project)
    claim = next(c for c in d["claims"] if c.get("unit") == "pp" and c["scene"] == "scene-shift")
    # The value is worked out with op "pp": a unit alone cannot contradict it.
    r = agent.set_claim("mix", claim["id"], root=project, unit="pct")
    assert _fields(r) == ["unit"] and "'pp'" in r["errors"][0]["message"]
    # A typed level: the unit goes with "none", and the recipe goes too.
    r = agent.set_claim("mix", claim["id"], root=project, value=0.42, unit="none")
    assert r["ok"] is True and "unit" not in r["claim"] and "from" not in r["claim"]
    # A typed value without a unit keeps the one the claim has.
    r = agent.set_claim("mix", claim["id"], root=project, value=-24.0, unit="pp")
    assert r["claim"]["unit"] == "pp"
    r = agent.set_claim("mix", claim["id"], root=project, value=-25.0)
    assert r["claim"]["unit"] == "pp" and r["claim"]["value"] == -25.0


def test_removing_a_claim_from_a_story_the_schema_refuses_writes_nothing(project):
    p = project / "mix" / "data.json"
    d = _data(project)
    d["meta"].pop("title")
    p.write_text(json.dumps(d), encoding="utf-8")
    before = p.read_text(encoding="utf-8")
    r = agent.set_claim("mix", d["claims"][0]["id"], root=project, remove=True)
    assert r["ok"] is False and r["wrote"] == [] and p.read_text(encoding="utf-8") == before


@pytest.mark.parametrize("key,value", [("datasets", None), ("claims", None), ("meta", None),
                                       ("scenes", {"a": 1})])
def test_a_data_json_of_the_wrong_shape_is_named(project, key, value):
    p = project / "mix" / "data.json"
    d = _data(project)
    d[key] = value
    p.write_text(json.dumps(d), encoding="utf-8")
    for call in (lambda: agent.get_story("mix", root=project),
                 lambda: agent.add_scene("mix", "scene-n", root=project, headline="x"),
                 lambda: agent.set_claim("mix", "c-n", root=project, scene="scene-shift",
                                         text="x", value=1.0),
                 lambda: agent.set_meta("mix", root=project, title="x"),
                 lambda: agent.bundle_story("mix", root=project)):
        with pytest.raises(agent.AgentError, match=f"`{key}` must be"):
            call()


def test_an_extra_key_inside_meta_is_not_blamed_on_meta(project):
    r = agent.set_meta("mix", root=project, sources=[{"name": "IEA", "link": "https://x.org"}])
    assert r["ok"] is False and r["errors"][0]["field"].startswith("meta.sources")
    assert "not a field of meta" not in r["errors"][0]["message"] and "allowed" not in r["errors"][0]
    # null in fields removes a key, the theme included: the default applies.
    r = agent.set_meta("mix", root=project, fields={"theme": None})
    assert r["ok"] is True and "theme" not in _data(project)["meta"]
    assert agent.bundle_story("mix", root=project)["bundled"] is True


def test_a_config_value_a_recipe_reads_as_missing_is_checked_as_missing(project):
    r = _add(project, config=dict(CONFIG, start=None))
    assert _fields(r) == ["scenes.scene-two.config.start"]
    assert "with no config.start it reads 'start'" in r["errors"][0]["message"]
    r = agent.add_scene("mix", "scene-n", root=project, recipe="slope-chart", dataset="shift",
                        config={"label": "source", "start": 2014})
    assert _fields(r) == ["scenes.scene-n.config.start"] and r["errors"][0]["got"] == "2014"
    d = _data(project)
    d["datasets"]["hollow"] = []
    (project / "mix" / "data.json").write_text(json.dumps(d), encoding="utf-8")
    r = agent.add_scene("mix", "scene-h", root=project, recipe="waffle", dataset="hollow")
    assert r["ok"] is False and "no rows" in r["errors"][0]["message"]


def test_a_bundle_refused_for_another_reason_comes_back_as_data(project):
    r = agent.update_scene("mix", "scene-mix", root=project,
                           fields={"figure": "figures/not-there.svg"})
    assert r["ok"] is True
    b = agent.bundle_story("mix", root=project)
    assert b["bundled"] is False and "not-there.svg" in b["message"]


def test_a_browser_that_will_not_start_does_not_hang_the_caller(monkeypatch):
    import types

    fake = types.ModuleType("playwright.sync_api")

    def sync_playwright():
        raise RuntimeError("no playwright here")

    fake.sync_playwright = sync_playwright
    monkeypatch.setitem(sys.modules, "playwright.sync_api", fake)
    browser = agent._SharedBrowser()
    for _ in range(2):                      # and the next call gets the same answer
        with pytest.raises(RuntimeError, match="no playwright here"):
            browser.run(lambda b: 1)
    browser.close()



def test_a_value_json_cannot_store_anywhere_in_a_request_is_refused(project):
    import decimal

    r = _add(project, config=dict(CONFIG, emphasis=decimal.Decimal("0.5")))
    assert r["ok"] is False and _fields(r) == ["data.json"]
    assert not (project / "mix" / "scenes" / "scene-two.js").exists()
    r = agent.update_scene("mix", "scene-shift", root=project, fields={"note": {1, 2}})
    assert r["ok"] is False and _fields(r) == ["data.json"]
    # A recipe with an empty dataset name has nothing to draw.
    r = _add(project, rows=None, dataset="")
    assert _fields(r) == ["scenes.scene-two.dataset"]
