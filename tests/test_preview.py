"""`dstory preview`: rebuild, reload and vet on the page as files are saved (#80)."""
from __future__ import annotations

import json
import threading
import time
import urllib.request

import pytest
from click.testing import CliRunner

import dstory
from dstory.cli import cli
from dstory.preview import Preview, serve

ROWS = [{"year": str(y), "sales": v} for y, v in ((2021, 100), (2022, 120), (2023, 150))]


def _project(tmp_path, scenes: int = 1):
    story = {"meta": {"title": "Sales", "theme": "editorial-noir", "sources": ["Our books"]},
             "datasets": {"d": ROWS},
             "claims": [{"id": "up", "text": "Sales rose 50%", "value": 1.5, "unit": "ratio",
                         "scene": "s0"}],
             "scenes": [{"id": f"s{i}", "kind": "simple", "dataset": "d", "headline": "Sales rose 50%",
                         "alt": "Line chart of sales, 100 to 150.",
                         "config": {"x": "year", "y": "sales", "parse": "%Y"}} for i in range(scenes)]}
    dstory.build(story, tmp_path / "p", scenes={f"s{i}": "line-reveal" for i in range(scenes)})
    return tmp_path / "p"


@pytest.fixture
def running():
    """start(source, ...) -> (Preview, url); everything is stopped afterwards."""
    open_ = []

    def start(source, **kw):
        kw.setdefault("browser", False)
        p = Preview(source, interval=0.1, **kw)
        httpd = serve(p)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        open_.append((p, httpd))
        p.start()
        return p, f"http://127.0.0.1:{httpd.server_address[1]}/"
    yield start
    for p, httpd in open_:
        httpd.shutdown()
        httpd.server_close()
        p.close()


def _get(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return r.read().decode("utf-8")


def _until(p, want, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        if want(p.state()):
            return p.state()
        time.sleep(0.05)
    raise AssertionError(p.state())


def _save(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_a_saved_project_is_rebuilt_and_dist_is_left_alone(tmp_path, running):
    project = _project(tmp_path)
    dist = (project / "dist" / "story.html").read_bytes()
    p, url = running(project)
    assert p.state()["version"] == 1 and p.state()["vet"]["passed"], p.state()
    assert "Sales rose 50%" in _get(url) and "__DSTORY_PREVIEW__" in _get(url)
    time.sleep(0.5)
    assert p.state()["version"] == 1                 # its own writes are not saves
    _save(project / "data.json", '"title": "Sales"', '"title": "Shop sales"')
    _until(p, lambda s: s["version"] == 2)
    assert "Shop sales" in _get(url)
    _save(next((project / "scenes").glob("s0*.js")), "STORY.register", "/* mine */ STORY.register")
    _until(p, lambda s: s["version"] == 3)
    assert "/* mine */" in _get(url)
    assert (project / "dist" / "story.html").read_bytes() == dist


def test_what_vet_finds_is_in_the_state(tmp_path, running):
    project = _project(tmp_path)
    p, _ = running(project)
    _save(project / "data.json", '"text": "Sales rose 50%"', '"text": "Sales fell 50%"')
    s = _until(p, lambda s: s["version"] == 2 and s["vet"])
    assert not s["vet"]["passed"] and any("up" in f["message"] for f in s["vet"]["failures"])


def test_a_broken_save_keeps_the_last_page_and_says_why(tmp_path, running):
    project = _project(tmp_path)
    p, url = running(project)
    good = (project / "data.json").read_text(encoding="utf-8")
    (project / "data.json").write_text(good[:-20], encoding="utf-8")
    s = _until(p, lambda s: s["error"])
    assert s["version"] == 1 and "Sales rose 50%" in _get(url)
    (project / "data.json").write_text(good, encoding="utf-8")
    assert _until(p, lambda s: s["version"] == 2)["error"] is None


def test_a_markdown_story_and_its_table_are_watched(tmp_path, running):
    (tmp_path / "sales.csv").write_text("year,sales\n2021,100\n2022,120\n2023,150\n")
    md = tmp_path / "story.md"
    md.write_text("---\ntitle: Sales\ndata: sales.csv\nsource: Our books\n---\n\n"
                  "## Sales reached {=value(sales, year=2023)}\n\n"
                  "::: chart line-reveal\nx: year\ny: sales\n:::\n", encoding="utf-8")
    p, url = running(md)
    assert p.state()["error"] is None and "Sales reached 150" in _get(url)
    (tmp_path / "sales.csv").write_text("year,sales\n2021,100\n2022,120\n2023,190\n")
    _until(p, lambda s: s["version"] == 2)
    assert "Sales reached 190" in _get(url)
    _save(md, "data: sales.csv", "dta: sales.csv")
    assert "dta" in _until(p, lambda s: s["error"])["error"]
    assert sorted(f.name for f in tmp_path.iterdir()) == ["sales.csv", "story.md"]


def test_a_taken_port_moves_to_the_next_and_a_wrong_source_says_so(tmp_path, running):
    _, a = running(_project(tmp_path))
    _, b = running(tmp_path / "p")
    assert a != b
    r = CliRunner().invoke(cli, ["preview", str(tmp_path), "--no-open"])
    assert r.exit_code == 1 and "story.md" in r.output


def test_the_open_page_reloads_in_place_and_lists_findings(tmp_path, running):
    sync = pytest.importorskip("playwright.sync_api")
    project = _project(tmp_path, scenes=4)
    p, url = running(project)
    with sync.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"no chromium: {e}")
        page = browser.new_page(viewport={"width": 1000, "height": 700})
        page.goto(url)
        panel = page.locator("[data-dstory-preview]")
        page.wait_for_function("document.querySelector('[data-dstory-preview]').shadowRoot.textContent.includes('passes')")
        page.wait_for_timeout(500)
        page.evaluate("window.scrollTo({top: 1500, behavior: 'instant'})")
        _save(project / "data.json", '"headline": "Sales rose 50%"', '"headline": "Sales rose 70%"')
        page.wait_for_function("document.body.innerText.includes('Sales rose 70%')", timeout=20000)
        page.wait_for_function("document.querySelector('[data-dstory-preview]')?.shadowRoot.textContent.includes('to fix')")
        page.wait_for_timeout(600)
        assert abs(page.evaluate("scrollY") - 1500) < 40
        assert "70%" in panel.evaluate("e => e.shadowRoot.textContent")
        data = project / "data.json"
        data.write_text(data.read_text(encoding="utf-8")[:-9], encoding="utf-8")
        page.wait_for_function("document.querySelector('[data-dstory-preview]').shadowRoot.textContent.includes('last version that worked')", timeout=20000)
        browser.close()


def test_the_checks_that_need_a_browser_follow(tmp_path, running):
    from dstory.vet import browser_available
    if not browser_available()[0]:
        pytest.skip("no browser")
    p, _ = running(_project(tmp_path), browser=None)
    assert p.state()["vet"]["running"]
    s = _until(p, lambda s: s["vet"] and s["vet"]["browser"], seconds=90)
    assert s["vet"]["passed"] and not s["vet"]["running"], s


def test_no_bundle_carries_the_preview_script(tmp_path):
    project = _project(tmp_path)
    assert "__DSTORY_PREVIEW__" not in (project / "dist" / "story.html").read_text(encoding="utf-8")
    other = tmp_path / "elsewhere" / "s.html"
    assert dstory.bundle(project, out=other).out == other and other.is_file()
    assert json.loads((project / "data.json").read_text(encoding="utf-8"))["meta"]["title"] == "Sales"
