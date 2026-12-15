"""The live cookbook gallery (docs/gallery/): every recipe as a real story.

The index page embeds each recipe's page in a frame, so a visitor scrolls,
hovers and tabs through the recipe itself, not a screenshot of it. These
tests keep the pages current: a recipe that changes must be rebuilt.
"""
from __future__ import annotations

import importlib
import importlib.util
import sys
from pathlib import Path

import pytest

from dstory import list_recipes, recipe_js
from dstory.cookbook import RECIPE_DEMOS

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("build_gallery", ROOT / "scripts" / "build_gallery.py")
bg = importlib.util.module_from_spec(_spec)
sys.modules["build_gallery"] = bg
_spec.loader.exec_module(bg)
vet = importlib.import_module("dstory.vet")

OUT = bg.DOCS_GALLERY
INDEX = (OUT / "index.html").read_text(encoding="utf-8")
NAMES = [r.name for r in list_recipes()]


def test_every_recipe_has_a_demo():
    assert sorted(NAMES) == sorted(RECIPE_DEMOS) and len(NAMES) >= 10


@pytest.mark.parametrize("name", NAMES)
def test_the_index_shows_the_recipe_live(name):
    assert f'<figure class="card" id="{name}">' in INDEX
    assert f'<iframe src="{name}.html" loading="lazy"' in INDEX
    assert f'<a href="{name}.html">Open full page</a>' in INDEX
    assert f"dstory scene my-story scene-x --from {name}" in INDEX
    assert f'src="{name}.png"' not in INDEX          # the recipe itself, not a picture of it


@pytest.mark.parametrize("name", NAMES)
def test_the_committed_page_is_the_recipe_as_it_is_today(name):
    """When this fails a recipe or its demo changed: run
    scripts/build_gallery.py --no-screenshots and commit."""
    page = (OUT / f"{name}.html").read_text(encoding="utf-8")
    sid = f"scene-{name}"
    assert recipe_js(name, sid) in page, "docs/gallery is stale: run scripts/build_gallery.py"
    assert vet._scene_recipes(page) == {sid: name}
    data = vet.embedded_data(page)
    demo = RECIPE_DEMOS[name]
    assert data["datasets"] == {name: demo["dataset"]}
    scene = data["scenes"][0]
    for key, want in demo["scene"].items():
        assert scene[key] == want, key
    assert data["meta"]["sources"] == [{"name": "Illustrative data, made up for this demo"}]


def test_the_page_says_the_data_is_made_up_and_points_to_real_data():
    assert "made up for the demo" in INDEX
    assert 'href="../stories/index.html"' in INDEX
    assert (ROOT / "docs" / "stories" / "index.html").exists()


# ---- in a real browser ------------------------------------------------------

def test_in_a_browser_the_chart_is_in_view_when_a_frame_opens(tmp_path):
    """A frame on the index is about 560 x 520. A full-screen title would
    fill it; the gallery pages carry a short title strip instead, so the
    chart is the first thing a visitor sees."""
    pytest.importorskip("playwright.sync_api")
    ok, why = vet.browser_available()
    if not ok:
        pytest.skip(why)
    from playwright.sync_api import sync_playwright
    bg.build_pages(tmp_path, vendor=True)              # same pages, libraries inside: no network
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 558, "height": 520})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("**/*", lambda r: r.continue_() if r.request.url.startswith("file:") else r.abort())
        for name in NAMES:
            page.goto((tmp_path / f"{name}.html").as_uri(), wait_until="load")
            page.wait_for_selector(f'[data-mount="scene-{name}"] svg', state="attached", timeout=15000)
            page.wait_for_timeout(300)
            got = page.evaluate("""(sid) => {
              const box = e => e.getBoundingClientRect();
              const hero = box(document.querySelector('.hero'));
              const h1 = document.querySelector('.hero__headline');
              const cue = document.querySelector('.hero__scrollcue');
              const svg = box(document.querySelector(`[data-mount="${sid}"] svg`));
              return { hero: Math.round(hero.height), title: h1.textContent,
                       cue: getComputedStyle(cue).display,
                       chartTop: Math.round(svg.top), chartH: Math.round(svg.height),
                       wide: document.documentElement.scrollWidth > innerWidth + 1 };
            }""", f"scene-{name}")
            assert got["title"] == f"Cookbook: {name}", got
            assert got["hero"] < 200 and got["cue"] == "none", (name, got)     # a strip, not a screen
            assert got["chartH"] > 60 and got["chartTop"] < 520, (name, got)   # the chart starts in view
            assert not got["wide"], (name, got)
        b.close()
    assert errors == []
