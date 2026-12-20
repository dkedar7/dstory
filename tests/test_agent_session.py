"""The recorded MCP session (#21, milestone 2): docs/agent/.

The page shows twelve calls to the real `dstory mcp` server and what each
one answered. These tests keep it honest: the page is exactly the committed
session, the session says what the page's commentary says it does, and (on
one Python version in CI, to keep it quick) the session is run again and
must get the same answers and write the same story.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "build_agent_session", ROOT / "scripts" / "build_agent_session.py")
bs = importlib.util.module_from_spec(_spec)
sys.modules["build_agent_session"] = bs
_spec.loader.exec_module(bs)

SESSION = json.loads(bs.SESSION.read_text(encoding="utf-8"))
STALE = "docs/agent is stale: run `python scripts/build_agent_session.py` and commit the result"


def committed(name: str) -> str:
    """A committed file as it is served: git may check it out with CRLF."""
    return (bs.OUT / name).read_bytes().replace(b"\r\n", b"\n").decode("utf-8")


def step(n: int) -> dict:
    return SESSION["steps"][n - 1]["result"]


def comparable(tool: str, result: dict) -> dict:
    """An answer without what may differ from one machine or day to the next:
    the notes of a browser vet, the date a draft stamps, the image's pixels,
    and the size of a file that holds libraries fetched when it was bundled
    (`d3@7` is whatever 7.x the CDN serves that day)."""
    def vet(rep):
        return {"passed": rep["passed"], "complete": rep["complete"], "failures": rep["failures"],
                "dimensions": [(d["name"], d["passed"]) for d in rep["dimensions"]]}

    out = json.loads(json.dumps(result))
    if tool == "vet_story":
        return vet(out)
    if tool == "draft_story":
        out["vet"] = vet(out["vet"])
    if tool == "get_story":
        out["meta"]["published"] = ""
    if tool == "set_meta":
        out["changed"].pop("published", None)
    if tool == "bundle_story":
        out.pop("bytes", None)
    return out


def test_the_page_is_the_committed_session():
    assert committed("index.html") == bs.render(SESSION, bs.story_size()), STALE
    assert [(s["tool"], s["args"]) for s in SESSION["steps"]] == [
        (s["tool"], s["args"]) for s in bs.STEPS], STALE
    page = committed("index.html")
    for name in ("story.html", "data.json", "session.json", bs.SHOT,
                 "../evidence/data/china-co2-per-person.csv",
                 "../evidence/data/co2-per-person-2023.csv"):
        assert f'"{name}"' in page and (bs.OUT / name).resolve().is_file(), name


def test_the_session_says_what_the_page_says_it_does():
    # 1: a draft without `vendor` is not called self-contained (#92).
    assert step(1)["self_contained"] is False and step(1)["remote"] and "vendor=true" in step(1)["hint"]
    assert step(1)["vet"]["passed"] is True and step(1)["vet"]["complete"] is True
    assert [s["recipe"] for s in step(2)["scenes"]] == ["line-reveal"]
    # 3: refused field by field, and nothing written.
    assert step(3)["ok"] is False and step(3)["wrote"] == []
    assert [e["field"] for e in step(3)["errors"]] == [
        "scenes.scene-countries.config.label", "scenes.scene-countries.config.y"]
    assert step(3)["errors"][0]["columns"] == ["country", "tonnes_co2_per_person"]
    assert step(4)["ok"] is True and "scenes/scene-countries.js" in step(4)["wrote"]
    assert any("no claim is tied to it" in n for n in step(4)["fidelity"]["notes"])
    # 5: the value is worked out, not typed.
    assert abs(step(5)["claim"]["value"] - 8.6 / 4.5) < 1e-9 and step(5)["claim"]["from"] == bs.RATIO
    assert step(5)["claim"]["text"] == "China emits 1.9 times as much per person as the United Kingdom"
    # 6 and 7: the slip is reported by claim id, and the bundle refuses it.
    assert step(6)["ok"] is True and step(6)["fidelity"]["passed"] is False
    assert step(6)["fidelity"]["failures"][0]["claim"] == "china-vs-uk"
    assert step(7)["bundled"] is False and "2.9 times" in step(7)["claim_drift"][0]
    assert step(8)["fidelity"]["passed"] is True
    assert step(9)["changed"]["theme"] == {"from": "editorial-noir", "to": "warm-print"}
    # 10: one file that loads nothing from the network.
    assert step(10)["bundled"] is True and step(10)["remote"] == []
    assert step(10)["self_contained"] is True and "hint" not in step(10)
    assert step(10)["bytes"] == bs.story_size()
    # 11: vetted in a browser, nothing skipped.
    assert step(11)["passed"] is True and step(11)["complete"] is True and step(11)["failures"] == []
    assert len(step(11)["dimensions"]) == 5
    assert not any(d.get("skipped") for d in step(11)["dimensions"])
    assert bs.png_size((bs.OUT / bs.SHOT).read_bytes()) == (step(12)["width"], step(12)["height"]) == (1440, 900)
    counts = [bs.outcome(s["result"])[0] for s in SESSION["steps"]]
    assert (counts.count("ok"), counts.count("no"), counts.count("warn")) == (9, 2, 1)


def test_the_committed_story_is_the_session_s(tmp_path):
    """Without a server or a browser: data.json as the session left it bundles
    to the committed story, which loads nothing from the network."""
    from dstory import agent
    vet = importlib.import_module("dstory.vet")

    html = committed("story.html")
    data = json.loads(committed("data.json"))
    assert [s["id"] for s in data["scenes"]] == ["scene-trend", "scene-countries"]
    assert data["meta"]["title"] == "China's emissions per person tripled"
    assert {c["id"] for c in data["claims"]} >= {"c-trend", "china-vs-uk"}
    assert "China emits 1.9 times as much per person as the United Kingdom" in html
    assert importlib.import_module("dstory.bundle")._remote_script_hosts(html) == []
    inside = vet.embedded_data(html)
    assert [s["headline"] for s in inside["scenes"]] == [s["headline"] for s in data["scenes"]]
    assert inside["claims"] == data["claims"] and inside["datasets"] == data["datasets"]
    story = tmp_path / "story.html"
    story.write_text(html, encoding="utf-8", newline="\n")
    (tmp_path / "data.json").write_text(json.dumps(data), encoding="utf-8")
    report = vet.vet(story, data=tmp_path / "data.json", browser=False)
    assert report.passed, [i for d in report.dimensions for i in d.issues]
    assert agent._fidelity(data)["passed"] is True


def test_the_recorded_session_is_what_the_server_answers(tmp_path):
    """The session again, against the real server over stdio. One Python
    version is enough in CI (the answers do not depend on it, and the run
    starts a browser three times); set DSTORY_EVIDENCE_BROWSER=1 to run it
    anywhere."""
    if sys.version_info[:2] != (3, 12) and not os.environ.get("DSTORY_EVIDENCE_BROWSER"):
        pytest.skip("runs on Python 3.12 in CI")
    pytest.importorskip("mcp")
    pytest.importorskip("pandas")
    vet = importlib.import_module("dstory.vet")
    ok, why = vet.browser_available()
    if not ok:
        pytest.skip(f"no browser: {why}")

    steps, png = bs.record(tmp_path)
    assert len(steps) == len(SESSION["steps"])
    for i, (now, then) in enumerate(zip(steps, SESSION["steps"]), 1):
        assert now["tool"] == then["tool"] and now["args"] == then["args"]
        assert comparable(now["tool"], now["result"]) == comparable(then["tool"], then["result"]), (
            f"step {i} ({now['tool']}): {STALE}")
    project = tmp_path / bs.PROJECT
    # The story inside the file, not its bytes: the libraries inlined beside
    # it are the CDN's of the day.
    fresh = vet.embedded_data((project / "dist" / "story.html").read_text(encoding="utf-8"))
    assert fresh and fresh == vet.embedded_data(committed("story.html")), STALE
    assert json.loads((project / "data.json").read_text(encoding="utf-8")) == json.loads(
        committed("data.json")), STALE
    assert bs.png_size(png) == (1440, 900)
