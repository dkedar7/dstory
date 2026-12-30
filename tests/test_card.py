"""`dstory card`: the 1200x630 picture a link previews with (#80)."""
import struct
from pathlib import Path

import pytest
from click.testing import CliRunner

import dstory
from dstory import build
from dstory.cli import cli

BARS = [{"label": "Solar", "value": 31}, {"label": "Wind", "value": 18}]


def _story():
    return {"meta": {"title": "Clean power", "published": "2026-12-30", "sources": [{"name": "T"}]},
            "scenes": [{"id": "words", "kind": "bleed", "headline": "No chart here"},
                       {"id": "bars", "kind": "simple", "dataset": "d", "headline": "Solar leads",
                        "alt": "Bars.", "config": {"label": "label", "y": "value"}}],
            "datasets": {"d": BARS}}


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    from dstory.vet import browser_available
    ok, why = browser_available()
    if not ok:
        pytest.skip(why)
    # A plain renderer: red bars, so the picture can be checked for the chart.
    js = {"bars": """window.STORY.register("bars", (mount) => {
      mount.innerHTML = '<svg viewBox="0 0 400 300" width="400" height="300">'
        + '<rect x="0" y="0" width="400" height="300" fill="#ff0000"/></svg>'; return null; });"""}
    p = tmp_path_factory.mktemp("card") / "p"
    build(_story(), p, scenes={**js, "words": 'window.STORY.register("words", () => null);'},
          vendor=True, check_claims=False)
    return p


def _size(png: Path):
    raw = png.read_bytes()
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", raw[16:24])


def test_the_card_has_the_size_and_the_scenes_chart(project):
    out = dstory.card(project)
    assert out == project / "dist" / "card.png" and _size(out) == (1200, 630)
    # Read the picture back in a browser: the chart is in it, on the right.
    from playwright.sync_api import sync_playwright
    import base64
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        red = page.evaluate("""async src => { const i = new Image(); i.src = src; await i.decode();
          const c = document.createElement('canvas'); c.width = i.width; c.height = i.height;
          const x = c.getContext('2d'); x.drawImage(i, 0, 0);
          const at = (a, b) => Array.from(x.getImageData(a, b, 1, 1).data).slice(0, 3);
          return [at(840, 320), at(100, 600)]; }""",
                            "data:image/png;base64," + base64.b64encode(out.read_bytes()).decode())
        b.close()
    assert red[0] == [255, 0, 0] and red[1] != [255, 0, 0], red


def test_the_command_says_what_to_do_with_it(project, tmp_path):
    out = tmp_path / "x" / "c.png"
    r = CliRunner().invoke(cli, ["card", str(project), "--scene", "bars", "-o", str(out)])
    assert r.exit_code == 0, r.output
    assert _size(out) == (1200, 630) and '"share_image": "https://' in r.output


@pytest.mark.parametrize("scene, said", [("words", "drew no chart"), ("nope", "No scene 'nope'")])
def test_a_scene_it_cannot_show(project, scene, said):
    r = CliRunner().invoke(cli, ["card", str(project), "--scene", scene])
    assert r.exit_code == 1 and said in " ".join(r.output.split()), r.output


def test_before_the_story_is_bundled(tmp_path):
    r = CliRunner().invoke(cli, ["card", str(tmp_path)])
    assert r.exit_code == 1 and "dstory bundle" in r.output, r.output


def test_no_browser_says_how_to_get_one(tmp_path, monkeypatch):
    import importlib
    html = tmp_path / "s.html"
    html.write_text("<html></html>", encoding="utf-8")
    monkeypatch.setattr(importlib.import_module("dstory.vet"), "browser_available",
                        lambda: (False, "Playwright is not installed"))
    r = CliRunner().invoke(cli, ["card", str(html)])
    assert r.exit_code == 1 and "playwright install chromium" in " ".join(r.output.split())
