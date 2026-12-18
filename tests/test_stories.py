"""Live stories on real public data (#74, milestone 2): docs/stories/.

Each story on the page is what one `dstory draft` command writes from a
public CSV. These tests keep the page honest: every command is run again
and must still write what is committed.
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

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("build_stories", ROOT / "scripts" / "build_stories.py")
bs = importlib.util.module_from_spec(_spec)
sys.modules["build_stories"] = bs
_spec.loader.exec_module(bs)
vet = importlib.import_module("dstory.vet")

RES = json.loads(bs.RESULTS.read_text(encoding="utf-8"))
BY = {s["slug"]: s for s in RES["stories"]}
PAGE = (bs.OUT / "index.html").read_text(encoding="utf-8")
IDS = [s["slug"] for s in bs.STORIES]


def committed(slug: str) -> str:
    return (bs.OUT / f"{slug}.html").read_text(encoding="utf-8")


def test_the_gallery_covers_what_it_says():
    stories = bs.STORIES
    assert 6 <= len(stories) <= 10 and len(set(IDS)) == len(IDS)
    assert {s["mode"] for s in stories} == {"scroll", "slides"}
    assert len({s["theme"] for s in stories}) >= 5
    assert len({s["topic"] for s in stories}) >= 5
    assert any("--vendor" in s["flags"] for s in stories)          # at least one opens offline
    assert len({c for s in RES["stories"] for c in s["charts"]}) >= 5   # not one chart, eight times


def test_the_page_was_vetted_in_a_browser_and_every_story_passed():
    assert RES["browser"] is True, "rebuild without --no-browser before committing"
    assert [s["slug"] for s in RES["stories"]] == IDS
    for s in RES["stories"]:
        assert len(s["vet"]) == 5, s["slug"]
        for d in s["vet"]:
            assert d["passed"] and not d["skipped"], (s["slug"], d["name"])


@pytest.mark.parametrize("story", bs.STORIES, ids=IDS)
def test_the_page_shows_the_story_its_command_its_data_and_its_file(story):
    slug, r = story["slug"], BY[story["slug"]]
    assert f'id="{slug}"' in PAGE
    assert html_mod.escape(bs.command(story)) in PAGE and r["command"] == bs.command(story)
    assert f'<iframe src="{slug}.html" loading="lazy"' in PAGE
    csv = bs.DOCS / story["csv"]
    assert csv.exists() and f'href="../{story["csv"]}"' in PAGE
    assert sum(1 for _ in csv.open(encoding="utf-8")) - 1 == r["rows"]
    f = bs.OUT / f"{slug}.html"
    # the size of the file as built and served (LF line ends); a Windows
    # checkout may hold the same file with CRLF
    served = len(f.read_bytes().replace(b"\r\n", b"\n"))
    assert abs(served / 1024 - r["size_kb"]) < 0.11
    assert f"{r['size_kb']:.0f} KB" in PAGE
    # the command is one line a reader can paste: the CSV by name, no paths, no build flags
    assert r["command"].startswith(f"dstory draft {csv.name} --title ")
    assert "--no-vet" not in r["command"] and "-o " not in r["command"]


@pytest.mark.parametrize("story", bs.STORIES, ids=IDS)
def test_the_committed_story_is_what_the_command_writes_today(story, tmp_path):
    """Run the command again. The story it writes (scenes, headlines, claims,
    data) must be the one embedded in the committed file. When this fails,
    `dstory draft` changed: run scripts/build_stories.py and commit."""
    pytest.importorskip("pandas")
    res, _ = bs.run_draft(story, tmp_path / "p")
    assert res.exit_code == 0, res.output
    fresh = vet.embedded_data((tmp_path / "p" / "dist" / "story.html").read_text(encoding="utf-8"))
    kept = vet.embedded_data(committed(story["slug"]))
    assert fresh and kept
    for d in (fresh, kept):
        d["meta"].pop("published", None)            # the day it was built
    assert fresh == kept, "docs/stories is stale: run scripts/build_stories.py"
    r = BY[story["slug"]]
    assert r["scenes"] == len(kept["scenes"]) and r["claims"] == len(kept.get("claims") or [])
    assert r["headlines"] == [s["headline"] for s in kept["scenes"] if s.get("headline")]


@pytest.mark.parametrize("slug", IDS)
def test_every_number_in_a_committed_story_is_accounted_for(slug):
    """Real data, no hand edits: the claims hold, and the number check has
    nothing to say."""
    data = vet.embedded_data(committed(slug))
    fidelity = vet.check_data_fidelity(committed(slug), data)
    assert fidelity.passed, fidelity.issues
    assert vet.unaccounted_numbers(data) == []
    assert data["claims"], "a story with no claims checks nothing"
    assert data["meta"]["sources"] and all(s.get("source_line") for s in data["scenes"])


@pytest.mark.parametrize("story", bs.STORIES, ids=IDS)
def test_every_claim_in_a_scroll_story_has_a_receipt(story):
    """#76: with no configuration, every claim `dstory draft` wrote is a
    link to its rows and arithmetic. Slide decks get them in milestone 2."""
    from dstory.receipts import receipt_marks, recomputed
    slug = story["slug"]
    html = committed(slug)
    data = vet.embedded_data(html)
    marks = receipt_marks(data)
    m = re.search(r"window\.__DSTORY_RECEIPTS__ = (\[.*?\]);\n", html, re.S)
    assert BY[slug]["receipts"] == len(marks)
    if story["mode"] == "slides":
        assert marks == [] and m is None and 'data-dstory="receipts"' not in html
        assert "receipts are in scroll stories for now" in PAGE
        return
    assert m and json.loads(m.group(1)) == marks          # the page carries what is computed today
    assert {x["claim"] for x in marks} == {c["id"] for c in data["claims"]}
    assert set(recomputed(data)) == {c["id"] for c in data["claims"]}
    for x in marks:                                        # the link is on a number, not on prose
        assert re.search(r"\d|halved|doubled|tripled|quadrupled", x["said"]), x


def test_the_page_tells_a_visitor_about_receipts():
    assert "a number with a dotted underline is a receipt" in PAGE
    assert PAGE.count("<dt>Receipts</dt>") == len(bs.STORIES)
    assert sum(s["receipts"] for s in RES["stories"]) >= 12


def test_offline_stories_carry_their_libraries():
    for s in bs.STORIES:
        html = committed(s["slug"])
        remote = re.findall(r'<script[^>]+src="https?://[^"]+"', html)    # libraries from a CDN
        assert bool(remote) != ("--vendor" in s["flags"]), (s["slug"], remote)
        assert BY[s["slug"]]["offline"] == ("--vendor" in s["flags"])


def test_the_docs_home_and_the_readme_point_to_the_page():
    home = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    assert 'href="stories/index.html"' in home
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "dkedar7.github.io/dstory/stories/" in readme


# ---- in a real browser ------------------------------------------------------

def test_in_a_browser_each_story_is_live_on_the_page_and_resizes_to_a_phone():
    """What a visitor sees: the stories are real pages inside the gallery,
    the charts draw, and Phone narrows the frame to 390 px."""
    pytest.importorskip("playwright.sync_api")
    ok, why = vet.browser_available()
    if not ok:
        pytest.skip(why)
    from playwright.sync_api import sync_playwright
    offline = [s for s in bs.STORIES if "--vendor" in s["flags"]]      # no network needed
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 1280, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto((bs.OUT / "index.html").resolve().as_uri())
        assert page.locator("iframe").count() == len(bs.STORIES)
        receipts_seen = 0
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        for s in offline:
            sec = page.locator(f"#{s['slug']}")
            sec.scroll_into_view_if_needed()
            frame = page.frame_locator(f"#{s['slug']} iframe")
            frame.locator("[data-mount] svg").first.wait_for(state="attached", timeout=15000)
            assert s["title"] in frame.locator("h1").first.inner_text()
            box = sec.locator(".frame").bounding_box()
            assert box["width"] > 600
            sec.locator("button[data-size=phone]").click()
            assert abs(sec.locator(".frame").bounding_box()["width"] - 390) <= 2
            assert sec.locator("button[data-size=phone]").get_attribute("aria-pressed") == "true"
            assert sec.locator("button[data-size=desktop]").get_attribute("aria-pressed") == "false"
            # the story reflows inside the narrow frame instead of overflowing it
            assert frame.locator("body").evaluate(
                "b => b.ownerDocument.documentElement.scrollWidth <= b.ownerDocument.defaultView.innerWidth + 1")
            sec.locator("button[data-size=desktop]").click()
            assert sec.locator(".frame").bounding_box()["width"] > 600
            # a number in the story opens its receipt, inside the frame (#76)
            if s["mode"] == "scroll":
                link = frame.locator(".receipt-link").first
                link.scroll_into_view_if_needed()
                link.click()
                panel = frame.locator("dialog.receipt[open]")
                panel.wait_for(timeout=5000)
                assert "Recomputed in your browser just now" in panel.inner_text()
                assert panel.get_attribute("data-receipt-check") == "ok"
                assert panel.locator(".receipt__rows tbody tr").count() >= 1
                page.keyboard.press("Escape")
                receipts_seen += 1
        assert receipts_seen >= 1
        page.set_viewport_size({"width": 390, "height": 800})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        # the docs home page leads here, and it too fits a phone: a call
        # signature kept on one line in a table made the whole page scroll sideways
        page.route("**/*", lambda r: r.continue_() if r.request.url.startswith("file:") else r.abort())
        page.goto((ROOT / "docs" / "index.html").resolve().as_uri())
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        link = page.locator('.hero a[href="stories/index.html"]')
        assert link.count() == 1 and link.is_visible()
        b.close()
    assert errors == []
