"""The focus scene page (#79): docs/focus/.

The page shows one script (docs/focus/britain_up_close.py), the story it
builds, what the camera shows at each step on three screens, and what the
vetter answers to three steps that are wrong on purpose. These tests hold it
to what dstory does today: the committed story is what dstory builds from
the committed drawings, byte for byte; the page is its results, rendered;
and on Python 3.12 the browser measurements and answers are taken again.
"""
from __future__ import annotations

import html as html_mod
import importlib
import importlib.util
import json
import os
import re
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("build_focus_example",
                                               ROOT / "scripts" / "build_focus_example.py")
bf = importlib.util.module_from_spec(_spec)
sys.modules["build_focus_example"] = bf
_spec.loader.exec_module(bf)
vet = importlib.import_module("dstory.vet")

RES = json.loads(bf.RESULTS.read_text(encoding="utf-8"))
STALE = "docs/focus is stale: run `python scripts/build_focus_example.py` and commit the result"


def committed(path: Path) -> str:
    """A committed file as it is served: git may check it out with CRLF."""
    return path.read_bytes().replace(b"\r\n", b"\n").decode("utf-8")


def _browser():
    if sys.version_info[:2] != (3, 12) and not os.environ.get("DSTORY_EVIDENCE_BROWSER"):
        pytest.skip("runs on Python 3.12 in CI")
    ok, why = vet.browser_available()
    if not ok:
        pytest.skip(f"no browser: {why}")


def test_the_story_is_what_dstory_builds_from_the_committed_drawings(tmp_path):
    result = bf.build_story(tmp_path / "story")
    assert result.html.read_bytes().decode("utf-8") == committed(bf.HTML), STALE
    # One number the data cannot check, on purpose (#76, milestone 3): "ending
    # 142 years of coal power in Britain". The bundle says so, and so does the
    # reader's receipt; nothing else is said.
    (warning,) = result.bundle.warnings
    assert warning.startswith("Numbers nothing accounts for: scene 'mix' says \"142\".")
    report = vet.vet(result.html, data=tmp_path / "story" / "data.json", browser=False)
    assert report.passed, [i for d in report.dimensions for i in d.issues]


def test_the_numbers_no_claim_backs_have_receipts_too():
    """Milestone 3 of #76, on real data: six figures the data holds, each
    pointing at its row, and one it cannot check."""
    from dstory.receipts import unchecked_marks
    data = vet.embedded_data(committed(bf.HTML))
    got = [(m["said"], m["kind"], m.get("rows")) for m in unchecked_marks(data)]
    rows = data["datasets"]["shares"]
    named = {said: [(rows[i]["year"], rows[i]["source"]) for i in r or []] for said, _, r in got}
    assert [g[:2] for g in got] == [("39.2%", "data"), ("11.0%", "data"), ("9.0%", "data"),
                                    ("0.7%", "data"), ("142", "none"), ("29.3%", "data"),
                                    ("30.4%", "data")]
    assert named["39.2%"] == [(2012, "Coal")] and named["0.7%"] == [(2024, "Coal")]
    assert named["30.4%"] == [(2024, "Gas")]
    assert "__DSTORY_UNCHECKED__" in committed(bf.HTML)


def test_the_story_is_a_focus_scene_over_the_chart_the_script_draws():
    data = json.loads((bf.PROJECT / "data.json").read_text(encoding="utf-8"))
    (scene,) = data["scenes"]
    assert scene["kind"] == "focus"
    assert scene["figure"] == {"src": "figures/mix.svg", "narrow": "figures/mix.narrow.svg"}
    for name in ("mix.svg", "mix.narrow.svg"):
        drawn = (bf.PROJECT / "figures" / name).read_text(encoding="utf-8")
        for part in ("coal", "wind", "gas", "coal-peak", "crossing", "coal-end"):
            assert f'id="{part}"' in drawn, (name, part)        # gid= as matplotlib wrote it
    assert [s for s in RES["steps"]] == [
        {k: st[k] for k in ("headline", "commentary", "zoom_to", "pan_to", "scale", "highlight")
         if st.get(k) is not None} for st in scene["steps"]]
    assert all(c.get("from") for c in data["claims"])           # the figure is worked out
    # The claim's figure is a receipt in the step that states it.
    html = committed(bf.HTML)
    assert ('{"claim": "c-coal", "scene": "mix", "field": "steps.3.headline", "start": 18, '
            '"end": 40, "said": "38.5 percentage points"}') in html


def test_the_page_is_its_results_rendered(tmp_path, monkeypatch):
    page = committed(bf.OUT / "index.html")
    assert RES["vet"] == {"passed": True, "complete": True, "dimensions": RES["vet"]["dimensions"]}
    assert len(RES["vet"]["dimensions"]) == 5
    for s in RES["screens"]:
        assert f"<th>{s['width']} px</th>" in page
        for st in s["steps"]:
            if st["zoom_in_view"] is not None:
                assert st["zoom_in_view"] >= 0.9, s            # the camera frames each part
    assert len(RES["mistakes"]) == len(bf.MISTAKES) == 3
    for m in RES["mistakes"]:
        assert m["says"] and html_mod.escape(m["says"][0], quote=False) in page
    assert f"{RES['lines']['script']} lines" in page
    assert RES["lines"]["script"] == sum(
        1 for line in bf.SCRIPT.read_text(encoding="utf-8").splitlines() if line.strip())
    # Written to a temp folder, so the committed file keeps its line ends.
    monkeypatch.setattr(bf, "OUT", tmp_path)
    shutil.copyfile(bf.HTML, tmp_path / bf.HTML.name)
    monkeypatch.setattr(bf, "HTML", tmp_path / bf.HTML.name)
    bf.write_page(RES)
    assert (tmp_path / "index.html").read_text(encoding="utf-8") == page, STALE


def test_the_page_makes_no_claim_the_benchmark_does_not_back():
    """The page says what the vetter checks: each check has a benchmark case
    it blocks."""
    evidence = json.loads((ROOT / "docs" / "evidence" / "results.json").read_text(encoding="utf-8"))
    cases = {c["id"]: c for c in evidence["cases"]}
    for cid in ("focus-misspelled-part", "focus-part-missing-on-phones", "focus-too-close",
                "focus-lit-out-of-view"):
        assert cases[cid]["verdict"] == "blocked", cid


def test_where_matplotlib_is_installed_the_script_still_writes_this_story(tmp_path):
    """The drawings are committed because matplotlib's SVG differs between
    versions; the story the script writes is held to the committed one."""
    pytest.importorskip("matplotlib")
    pytest.importorskip("pandas")
    project = bf.run_example(tmp_path)
    got = json.loads((project / "data.json").read_text(encoding="utf-8"))
    kept = json.loads((bf.PROJECT / "data.json").read_text(encoding="utf-8"))
    assert got == kept
    for name in ("mix.svg", "mix.narrow.svg"):
        drawn = (project / "figures" / name).read_text(encoding="utf-8")
        for part in ("coal", "wind", "gas", "coal-peak", "crossing", "coal-end"):
            assert f'id="{part}"' in drawn, (name, part)


def test_in_a_browser_the_story_vets_clean_and_the_camera_frames_each_step(tmp_path):
    _browser()
    result = bf.build_story(tmp_path / "story")
    report = vet.vet(result.html, data=tmp_path / "story" / "data.json", browser=True,
                     out_dir=tmp_path / "shots")
    assert not report.skipped, report.skipped
    assert report.passed, [i for d in report.dimensions for i in d.issues]
    # Another system lays the card out a pixel or two apart: close is the same.
    got = bf.measure(result.html)
    assert [(s["width"], len(s["steps"])) for s in got] == \
        [(s["width"], len(s["steps"])) for s in RES["screens"]], STALE
    for g, r in zip(got, RES["screens"]):
        for a, b in zip(g["steps"], r["steps"]):
            assert abs(a["scale"] - b["scale"]) <= 0.3, (g["width"], a, b, STALE)
            assert all(abs(x - y) <= 8 for x, y in zip(a["frame"], b["frame"])), (g["width"], a, b)
            assert (a["zoom_in_view"] is None) == (b["zoom_in_view"] is None), (a, b)
            if a["zoom_in_view"] is not None:
                assert abs(a["zoom_in_view"] - b["zoom_in_view"]) <= 0.05, (g["width"], a, b)


@pytest.mark.parametrize("i", range(len(bf.MISTAKES)))
def test_in_a_browser_the_vetter_still_answers_each_mistake_as_recorded(tmp_path, i):
    _browser()
    bf.build_story(tmp_path / "story")
    said = bf.answer(tmp_path / "story", bf.MISTAKES[i])
    # A share of a part in the frame may differ by a point between systems.
    digits = lambda msgs: [re.sub(r"\d+%", "#%", m) for m in msgs]  # noqa: E731
    assert digits(said) == digits(RES["mistakes"][i]["says"]), STALE
