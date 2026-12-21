"""Sweep of 2026-12-21.

#101: a `kind: "vizzu"` scene with no dataset, no series or no frames built,
passed the static vet and showed an empty box. It is refused at build time,
in data.json terms, and the static vet fails a file bundled before the fix.

#96: a data.json (or a scene script, or a stylesheet) saved with a byte-order
mark or as UTF-16 was refused by `dstory bundle`, and a file that is not
UTF-8 got a codec error that named no file. A data file in Windows-1252 or
UTF-16, which Excel and PowerShell write, was refused by `dstory draft`.
"""
from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest

from dstory import build
from dstory.bundle import bundle

ROOT = Path(__file__).resolve().parents[1]
ROWS = [{"month": "Jan", "value": 1}, {"month": "Feb", "value": 2}, {"month": "Mar", "value": 4}]
VIZZU = {
    "id": "scene-v", "kind": "vizzu", "dataset": "m", "alt": "Bar chart: sales double by March.",
    "headline": "Sales by month",
    "series": [{"name": "month", "type": "dimension"}, {"name": "value", "type": "measure"}],
    "frames": [{"headline": "Up every month",
                "config": {"channels": {"x": "month", "y": "value"}}}],
}


def _story(mode="scroll", **edit):
    scene = dict(VIZZU)
    for key, value in edit.items():
        if value is None:
            scene.pop(key)
        else:
            scene[key] = value
    return {"meta": {"title": "Sales", "theme": "warm-print", "mode": mode},
            "scenes": [scene], "datasets": {"m": ROWS, "other": [{"a": 1}]}}


# ── #101 ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("edit,says", [
    ({"frames": []}, 'has no frames. Add at least one, for example "frames": [{"headline": '
                     '"<what it shows>", "config": {"channels": {"x": "month", "y": "value"}}}].'),
    ({"frames": None}, "has no frames. Add at least one"),
    ({"series": None}, 'has no series. List the columns the chart draws, for example "series": '
                       '[{"name": "month", "type": "dimension"}, '
                       '{"name": "value", "type": "measure"}].'),
    ({"series": []}, "has no series. List the columns the chart draws"),
    ({"dataset": None}, 'has no dataset. A Vizzu chart is drawn from rows: set "dataset" to a '
                        "key of data.datasets (m, other)."),
])
def test_a_vizzu_scene_without_its_parts_is_refused_in_data_json_terms(tmp_path, edit, says):
    with pytest.raises(ValueError) as err:
        build(_story(**edit), tmp_path / "p", vet=False)
    assert "Scene 'scene-v' is kind 'vizzu' and " + says in str(err.value)
    assert not (tmp_path / "p" / "dist" / "story.html").exists()


def test_every_missing_part_is_named_at_once(tmp_path):
    with pytest.raises(ValueError) as err:
        build(_story(series=None, frames=None), tmp_path / "p", vet=False)
    said = str(err.value)
    assert "has no series." in said and "has no frames." in said
    # Without series the frame is suggested from the dataset's own columns.
    assert '"channels": {"x": "month", "y": "value"}' in said


def test_a_whole_vizzu_scene_builds_as_before(tmp_path):
    result = build(_story(), tmp_path / "p", vet=False)
    assert result.html.exists()


def _own_script_project(tmp_path, **edit):
    """A project whose Vizzu scene is drawn by a script of the author's own."""
    result = build(_story(), tmp_path / "p", vet=False)
    project = result.html.parent.parent
    (project / "scenes").mkdir(exist_ok=True)
    (project / "scenes" / "scene-v.js").write_text(
        'window.STORY.register("scene-v", (mount, data, scene) => null);\n', encoding="utf-8")
    index = project / "index.html"
    html = index.read_text(encoding="utf-8")
    assert "</body>" in html
    index.write_text(html.replace(
        "</body>", '<script defer src="scenes/scene-v.js"></script>\n</body>'), encoding="utf-8")
    data = json.loads((project / "data.json").read_text(encoding="utf-8"))
    for key, value in edit.items():
        if value is None:
            data["scenes"][0].pop(key)
        else:
            data["scenes"][0][key] = value
    (project / "data.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    return project


def test_a_scene_with_a_script_of_its_own_needs_only_the_dataset(tmp_path):
    """The script owns the chart, so series and frames are its business. The
    runtime still hands it nothing without rows."""
    project = _own_script_project(tmp_path / "a", series=None, frames=None)
    assert bundle(project).out.exists()
    project = _own_script_project(tmp_path / "b", dataset=None)
    with pytest.raises(ValueError, match="has no dataset"):
        bundle(project)


def test_the_static_vet_fails_a_file_bundled_before_the_check(tmp_path):
    """A story bundled by 0.16 with an empty Vizzu scene passed
    `dstory vet --no-browser`. It fails now, on the cause."""
    vet = importlib.import_module("dstory.vet")
    result = build(_story(), tmp_path / "p", vet=False)
    project = result.html.parent.parent
    data = json.loads((project / "data.json").read_text(encoding="utf-8"))
    data["scenes"][0].pop("frames")
    (project / "data.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    html = bundle(project, validate=False).out
    report = vet.vet(html, data=project / "data.json", browser=False).to_json()
    assert report["passed"] is False
    said = " ".join(f["message"] for f in report["failures"])
    assert "Scene 'scene-v' is kind 'vizzu' and has no frames." in said
    assert "The chart is blank." in said
    # The whole scene says nothing.
    assert vet.check_vizzu_series("", _story()) == []


def test_the_mcp_tools_name_the_field(tmp_path):
    agent = importlib.import_module("dstory.agent")
    result = build(_story(), tmp_path / "p", vet=False)
    project = result.html.parent.parent
    raw = _story(series=None, frames=None, dataset=None)
    errors = agent._schema_errors(raw, project)
    assert sorted(e["field"] for e in errors) == [
        "scenes.scene-v.dataset", "scenes.scene-v.frames", "scenes.scene-v.series"]
    assert next(e for e in errors if e["field"].endswith(".dataset"))["datasets"] == ["m", "other"]


# ── #96 ───────────────────────────────────────────────────────────────────

def _project(tmp_path):
    story = _story()
    story["meta"]["title"] = "Émissions par mois"
    result = build(story, tmp_path / "p", vet=False)
    project = result.html.parent.parent
    plain = result.html.read_bytes()
    text = (project / "data.json").read_text(encoding="utf-8")
    assert "Émissions" in text          # written as the letter, not as É
    return project, text, plain


@pytest.mark.parametrize("saved_as", ["utf-8-sig", "utf-16", "utf-16-le-marked", "bom-crlf"])
def test_bundle_reads_a_data_json_however_an_editor_saved_it(tmp_path, saved_as):
    project, text, plain = _project(tmp_path)
    path = project / "data.json"
    if saved_as == "utf-16-le-marked":
        path.write_bytes(b"\xff\xfe" + text.encode("utf-16-le"))
    elif saved_as == "bom-crlf":
        path.write_bytes(b"\xef\xbb\xbf" + text.replace("\n", "\r\n").encode("utf-8"))
    else:
        path.write_bytes(text.encode(saved_as))
    html = bundle(project).out
    assert html.read_bytes() == plain      # the same story, byte for byte


def test_a_data_json_that_is_not_utf8_is_refused_with_its_name(tmp_path):
    from click.testing import CliRunner

    from dstory.cli import cli

    project, text, _ = _project(tmp_path)
    (project / "data.json").write_bytes(text.encode("cp1252"))
    (project / "dist" / "story.html").unlink()
    res = CliRunner().invoke(cli, ["bundle", str(project)])
    assert res.exit_code == 1
    assert f"{project / 'data.json'} is not saved as UTF-8 (byte 0xc9 at position " in res.output
    assert "Save it as UTF-8 and run the command again." in " ".join(res.output.split())
    assert "codec can't decode" not in res.output
    assert not (project / "dist" / "story.html").exists()


def test_a_script_or_stylesheet_saved_with_a_mark_bundles_to_the_same_page(tmp_path):
    project = _own_script_project(tmp_path)
    plain = bundle(project).out.read_bytes()
    assert b'window.STORY.register("scene-v"' in plain
    for rel in ("scenes/scene-v.js", "theme.css", "index.html"):
        path = project / rel
        path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
    # The page is the one the unmarked files make: no mark ahead of a rule or
    # a statement. (The runtime's own CSV download writes one, on purpose.)
    assert bundle(project).out.read_bytes() == plain


def test_the_mcp_tools_read_a_marked_data_json_and_refuse_ansi_as_data(tmp_path):
    agent = importlib.import_module("dstory.agent")
    project, text, _ = _project(tmp_path)
    (project / "data.json").write_bytes(text.encode("utf-8-sig"))
    got = agent.get_story(str(project), root=str(tmp_path))
    assert got["meta"]["title"] == "Émissions par mois"
    (project / "data.json").write_bytes(text.encode("cp1252"))
    with pytest.raises(agent.AgentError, match="is not saved as UTF-8"):
        agent.get_story(str(project), root=str(tmp_path))


CSV = "country,tonnes\nUnited States,14.3\nChina,8.6\nCôte d'Ivoire,0.5\nJapan,7.9\nGermany,7.0\n"


@pytest.mark.parametrize("encoding,note", [
    ("utf-8", None),
    ("utf-8-sig", None),
    ("cp1252", "Read co2.csv as Windows-1252: it is not UTF-8. If names with accents look "
               "wrong, save the file as UTF-8."),
    ("utf-16", "Read co2.csv as UTF-16."),
])
def test_a_data_file_is_read_in_the_encoding_a_spreadsheet_wrote(tmp_path, encoding, note):
    pytest.importorskip("pandas")
    from dstory.tables import read_delimited

    path = tmp_path / "co2.csv"
    path.write_bytes(CSV.encode(encoding))
    df, notes = read_delimited(path)
    assert list(df.columns) == ["country", "tonnes"]
    assert df["country"].tolist()[2] == "Côte d'Ivoire"
    assert df["tonnes"].tolist() == [14.3, 8.6, 0.5, 7.9, 7.0]
    assert notes == ([note] if note else [])


def test_excel_unicode_text_is_read(tmp_path):
    """Excel's "Unicode Text": UTF-16, tabs, a .txt name."""
    pytest.importorskip("pandas")
    from dstory.tables import read_delimited

    path = tmp_path / "co2.txt"
    path.write_bytes(CSV.replace(",", "\t").encode("utf-16"))
    df, notes = read_delimited(path)
    assert df["country"].tolist()[2] == "Côte d'Ivoire"
    assert notes == ["Read co2.txt as UTF-16.", "Read co2.txt as separated by tabs."]


def test_draft_says_which_encoding_it_assumed_and_refuses_what_is_not_text(tmp_path):
    pytest.importorskip("pandas")
    from click.testing import CliRunner

    from dstory.cli import cli

    runner = CliRunner()
    path = tmp_path / "co2.csv"
    path.write_bytes(CSV.encode("cp1252"))
    res = runner.invoke(cli, ["draft", str(path), "--out", str(tmp_path / "out"), "--no-browser"])
    assert res.exit_code == 0, res.output
    assert "Read co2.csv as Windows-1252: it is not UTF-8." in " ".join(res.output.split())
    data = json.loads((tmp_path / "out" / "data.json").read_text(encoding="utf-8"))
    assert any(r.get("country") == "Côte d'Ivoire"
               for rows in data["datasets"].values() for r in rows)

    bad = tmp_path / "bad.csv"
    bad.write_bytes(b"country,tonnes\nA\x81B,1\nC,2\n")     # 0x81: in no Windows-1252 table
    res = runner.invoke(cli, ["draft", str(bad), "--out", str(tmp_path / "out2"), "--no-browser"])
    assert res.exit_code == 1
    said = " ".join(res.output.split())
    assert "Could not read bad.csv: the file is not UTF-8, UTF-16 or Windows-1252 text." in said
    assert "codec can't decode" not in said
    assert not (tmp_path / "out2").exists()
