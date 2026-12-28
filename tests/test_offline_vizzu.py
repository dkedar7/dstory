"""#30, milestone 1: `--vendor` puts Vizzu and its WebAssembly in the file.

Until 0.17 a vendored story still fetched Vizzu from its CDN, so the one
scene kind that needs no JavaScript went dark with no network, and
`dstory draft --vendor` dropped its animated opener. Now the library is
imported from a data: URL and told where its .wasm is (also a data: URL),
and the opener is kept.

The first half needs no network and no browser (the CDN is faked). The
second half downloads the libraries at build time, then opens the file in
Chromium with every request but file: and data: refused.
"""
import base64
import importlib
import json
import re
from pathlib import Path

import pytest
from click.testing import CliRunner

from dstory import build
from dstory.cli import cli

bundle_mod = importlib.import_module("dstory.bundle")
vet_mod = importlib.import_module("dstory.vet")
ROOT = Path(__file__).resolve().parent.parent

FAKE_JS = b"class V{static options(o){V.o=o}}/* wasmUrl */export{V as default};"
FAKE_WASM = b"\0asm\x01\0\0\0"
CDN_IMPORT = 'import Vizzu from "https://cdn.jsdelivr.net/npm/vizzu@0.18/dist/vizzu.min.js"'
# What Google Fonts answers, cut down: one face in two character sets (#30).
FAKE_FONTS_CSS = b"""/* cyrillic */
@font-face { font-family: 'Inter Tight'; font-style: normal; font-weight: 400;
  src: url(https://fonts.gstatic.com/s/t/cyrillic.woff2) format('woff2'); unicode-range: U+0400-045F; }
/* latin */
@font-face { font-family: 'Inter Tight'; font-style: normal; font-weight: 400;
  src: url(https://fonts.gstatic.com/s/t/latin.woff2) format('woff2'); unicode-range: U+0000-00FF; }
"""

LONG = [{"year": y, "source": s, "value": v}
        for y, vals in (("2019", (40, 300, 90)), ("2024", (120, 150, 110)))
        for s, v in zip(("Solar", "Coal", "Gas"), vals)]
VIZZU_SCENE = {
    "id": "s-vizzu", "kind": "vizzu", "dataset": "long", "headline": "Solar caught up",
    "alt": "Bars by year and source: solar rises, coal falls.", "source_line": "Test data",
    "series": [{"name": "year", "type": "dimension"}, {"name": "source", "type": "dimension"},
               {"name": "value", "type": "measure"}],
    "frames": [{"headline": "Stacked by year",
                "config": {"channels": {"x": "year", "y": ["value", "source"], "color": "source"},
                           "geometry": "rectangle"}},
               {"headline": "Side by side",
                "config": {"channels": {"x": ["year", "source"], "y": "value", "color": "source"},
                           "geometry": "rectangle"}}]}
PLAIN_SCENE = {"id": "s-words", "kind": "bleed", "headline": "A turning point",
               "commentary": "The year the curve bent."}
META = {"title": "Offline", "published": "2026-12-18", "sources": [{"name": "Test data"}]}


def story(*scenes, **meta):
    return {"meta": dict(META, **meta), "scenes": list(scenes), "datasets": {"long": LONG}}


@pytest.fixture
def cdn(monkeypatch):
    """A CDN that answers from memory. `cdn.calls` lists what was asked for;
    set `cdn.js`, `cdn.wasm`, `cdn.version` or `cdn.down` to change an answer."""
    class Cdn:
        js, wasm, version = FAKE_JS, FAKE_WASM, "0.18.7"
        down: tuple = ()
        calls: list = []

    state = Cdn()
    state.calls = []

    def fetch(url, timeout=30.0):
        state.calls.append(url)
        if any(part in url for part in state.down):
            raise OSError("no route to the CDN")
        headers = {"x-jsd-version": state.version} if state.version else {}
        if url.endswith(".wasm"):
            return state.wasm, headers
        if "vizzu" in url:
            return state.js, headers
        if "fonts.googleapis.com/" in url:
            return FAKE_FONTS_CSS, {}
        if url.endswith(".woff2"):
            return b"wOF2 a font", {}
        return b"/* a library */", {}

    monkeypatch.setattr(bundle_mod, "_fetch_bytes", fetch)
    return state


# ---- the bundler, with a faked CDN -------------------------------------------

def test_vendor_puts_vizzu_and_its_wasm_in_the_file(cdn, tmp_path):
    res = build(story(VIZZU_SCENE), tmp_path / "p", vendor=True)
    html = res.html.read_text(encoding="utf-8")
    js64, wasm64 = (base64.b64encode(b).decode() for b in (FAKE_JS, FAKE_WASM))
    assert f'import Vizzu from "data:text/javascript;base64,{js64}";' in html
    assert f'Vizzu.options({{ wasmUrl: "data:application/wasm;base64,{wasm64}" }});' in html
    assert "window.Vizzu = Vizzu;" in html                    # the bridge the runtime waits for
    # The .wasm is the one for the exact version the CDN served for "@0.18".
    assert "https://cdn.jsdelivr.net/npm/vizzu@0.18.7/dist/cvizzu.wasm" in cdn.calls
    assert 'data-vendored="https://cdn.jsdelivr.net/npm/vizzu@0.18.7/dist/vizzu.min.js"' in html
    assert "<!-- Vizzu 0.18.7 (Apache-2.0, https://github.com/vizzuhq/vizzu-lib)" in html
    # Nothing a browser would fetch is left, the fonts included (#30, milestone 2).
    assert CDN_IMPORT not in html
    assert not re.search(r'<script\b[^>]*\bsrc="https?://', html)
    assert not re.search(r'\bfrom\s+"https?://', html)
    assert "fonts.gstatic.com" not in html and res.bundle.offline
    assert res.bundle.vendored == ["d3@7", "scrollama", "motion@10", "vizzu 0.18.7 (wasm)",
                                   "1 font file"]
    assert not [w for w in res.bundle.warnings if "Vendor" in w or "Vizzu" in w], res.bundle.warnings


def test_a_story_with_no_vizzu_scene_gets_no_vizzu_at_all(cdn, tmp_path):
    res = build(story(PLAIN_SCENE), tmp_path / "p", vendor=True)
    html = res.html.read_text(encoding="utf-8")
    assert not [u for u in cdn.calls if "vizzu" in u]
    assert "import Vizzu" not in html and "application/wasm" not in html
    assert res.bundle.vendored == ["d3@7", "scrollama", "motion@10", "1 font file"]
    with_vizzu = build(story(VIZZU_SCENE, PLAIN_SCENE), tmp_path / "q", vendor=True)
    assert with_vizzu.bundle.size_bytes > res.bundle.size_bytes


def test_without_vendor_nothing_changes(cdn, tmp_path):
    res = build(story(VIZZU_SCENE), tmp_path / "p")
    html = res.html.read_text(encoding="utf-8")
    assert cdn.calls == []
    assert CDN_IMPORT in html and "wasmUrl" not in html
    assert res.bundle.vendored == []


@pytest.mark.parametrize("broken, why", [
    ({"down": ("vizzu.min.js",)}, "no route to the CDN"),
    ({"down": ("cvizzu.wasm",)}, "no route to the CDN"),
    ({"js": b"export default class{}"}, "no wasmUrl option"),
    ({"wasm": b"<html>Not found</html>"}, "is not a WebAssembly file"),
])
def test_a_download_that_fails_keeps_the_cdn_loader_and_says_so(cdn, tmp_path, broken, why):
    for k, v in broken.items():
        setattr(cdn, k, v)
    res = build(story(VIZZU_SCENE), tmp_path / "p", vendor=True)
    html = res.html.read_text(encoding="utf-8")
    assert CDN_IMPORT in html and "javascript;base64" not in html and "wasm;base64" not in html  # all or none
    warning = [w for w in res.bundle.warnings if "Vizzu could not be inlined" in w]
    assert len(warning) == 1 and why in warning[0] and "still need network" in warning[0]
    assert res.bundle.vendored == ["d3@7", "scrollama", "motion@10", "1 font file"]
    assert not res.bundle.offline and res.bundle.remote == ["cdn.jsdelivr.net"]


def test_a_cdn_that_names_no_version_still_gets_a_matching_wasm(cdn, tmp_path):
    cdn.version = ""
    res = build(story(VIZZU_SCENE), tmp_path / "p", vendor=True)
    assert "https://cdn.jsdelivr.net/npm/vizzu@0.18/dist/cvizzu.wasm" in cdn.calls
    assert res.bundle.vendored[-2:] == ["vizzu 0.18 (wasm)", "1 font file"]


def test_a_loader_an_author_rewrote_is_left_alone_with_a_warning(cdn, tmp_path):
    from dstory import init
    project = init(tmp_path / "p")
    index = project / "index.html"
    index.write_text(index.read_text(encoding="utf-8").replace(
        CDN_IMPORT, 'const { default: Vizzu } = await import("https://example.com/vizzu.js")'),
        encoding="utf-8")
    (project / "data.json").write_text(json.dumps(story(VIZZU_SCENE)), encoding="utf-8")
    res = bundle_mod.bundle(project, vendor=True)
    assert any("Vizzu could not be inlined" in w and "import Vizzu from" in w
               for w in res.warnings), res.warnings
    assert "https://example.com/vizzu.js" in res.out.read_text(encoding="utf-8")


def test_each_library_is_downloaded_once_per_process(monkeypatch):
    import urllib.request
    asked: list[str] = []

    class Reply:
        headers = {"X-Jsd-Version": "1.2.3"}

        def read(self):
            return b"bytes"

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def urlopen(req, timeout=None):
        asked.append(req.full_url)
        return Reply()

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(bundle_mod, "_FETCHED", {})
    url = "https://cdn.example/lib.js"
    assert bundle_mod._fetch_bytes(url) == (b"bytes", {"x-jsd-version": "1.2.3"})
    assert bundle_mod._fetch(url) == "bytes"
    assert asked == [url]


def test_the_static_vet_reads_a_vendored_story_like_any_other(cdn, tmp_path):
    plain = build(story(VIZZU_SCENE), tmp_path / "a", vet=True, browser=False)
    packed = build(story(VIZZU_SCENE), tmp_path / "b", vendor=True, vet=True, browser=False)
    assert plain.passed and packed.passed

    def notes(res):
        return sorted(n for d in res.report.dimensions for n in d.notes)
    assert notes(plain) == notes(packed)


# ---- draft keeps its animated opener ------------------------------------------

def _grid():
    pd = pytest.importorskip("pandas")
    return pd.DataFrame([(y, s, v + 3 * (y - 2019) * k)
                         for y in range(2019, 2025)
                         for s, v, k in (("Gas", 120, -2), ("Wind", 40, 6), ("Solar", 10, 9))],
                        columns=["year", "source", "twh"])


def test_build_from_a_dataframe_keeps_the_opener_with_vendor(cdn, tmp_path):
    res = build(_grid(), tmp_path / "power-mix", vendor=True)
    data = json.loads((res.project / "data.json").read_text(encoding="utf-8"))
    assert data["scenes"][0]["id"] == "scene-opener" and data["scenes"][0]["kind"] == "vizzu"
    assert "data:application/wasm;base64," in res.html.read_text(encoding="utf-8")
    assert res.bundle.vendored[-2:] == ["vizzu 0.18.7 (wasm)", "1 font file"]


def test_the_cli_keeps_the_opener_and_names_what_it_inlined(cdn, tmp_path):
    csv = tmp_path / "mix.csv"
    _grid().to_csv(csv, index=False)
    out = tmp_path / "mix"
    drafted = CliRunner().invoke(cli, ["draft", str(csv), "-o", str(out), "--vendor", "--no-vet"])
    assert drafted.exit_code == 0, drafted.output
    data = json.loads((out / "data.json").read_text(encoding="utf-8"))
    assert data["scenes"][0]["id"] == "scene-opener"
    assert "data:application/wasm;base64," in (out / "dist" / "story.html").read_text(encoding="utf-8")

    bundled = CliRunner().invoke(cli, ["bundle", str(out), "--vendor"])
    said = " ".join(bundled.output.split())
    assert bundled.exit_code == 0, bundled.output
    assert "images, d3@7, scrollama, motion@10, vizzu 0.18.7 (wasm)" in said
    assert "can't be inlined" not in said

    no_opener = CliRunner().invoke(cli, ["draft", str(csv), "-o", str(tmp_path / "plain"),
                                         "--vendor", "--no-opener", "--no-vet"])
    assert no_opener.exit_code == 0, no_opener.output
    plain = json.loads((tmp_path / "plain" / "data.json").read_text(encoding="utf-8"))
    assert all(s.get("kind") != "vizzu" for s in plain["scenes"])
    assert "application/wasm" not in (tmp_path / "plain" / "dist" / "story.html").read_text(encoding="utf-8")

    helps = " ".join(CliRunner().invoke(cli, ["draft", "--help"]).output.split())
    assert "always skipped" not in helps


def test_the_mcp_tool_keeps_the_opener_with_vendor(cdn, tmp_path):
    pytest.importorskip("pandas")
    from dstory import agent
    _grid().to_csv(tmp_path / "mix.csv", index=False)
    out = agent.draft_story("mix.csv", root=tmp_path, vendor=True, browser=False)
    assert out["scenes"][0]["id"] == "scene-opener"


# ---- in a real browser, with the network cut ----------------------------------

CANVAS_JS = """() => {
  const c = document.querySelector('[data-mount="%s"] canvas');
  if (!c || !c.width) return null;
  const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
  const colours = new Set(); let h = 0;
  for (let i = 0; i < d.length; i += 4) {
    h = (h * 31 + d[i] + d[i + 1] * 7 + d[i + 2] * 13) >>> 0;
    if (i %% 388 === 0) colours.add(d[i] + ',' + d[i + 1] + ',' + d[i + 2] + ',' + d[i + 3]);
  }
  return { hash: h, colours: colours.size };
}"""


@pytest.fixture(scope="module")
def pw():
    pytest.importorskip("playwright.sync_api")
    ok, why = vet_mod.browser_available()
    if not ok:
        pytest.skip(why)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def _vendored(res):
    lost = [w for w in res.bundle.warnings if "Vendor:" in w]
    if lost:
        pytest.skip(f"vendoring needs the network at build time: {lost}")
    return res


def _watch_offline(pw, html, w=1280, h=800):
    """Open `html` with every request but file: and data: refused. Returns
    (page, page errors, console errors, refused URLs)."""
    page = pw.new_page(viewport={"width": w, "height": h})
    errors, console, refused = [], [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: console.append(m.text) if m.type == "error" else None)

    def route(r):
        if r.request.url.startswith(("file:", "data:")):
            return r.continue_()
        refused.append(r.request.url)
        return r.abort()
    page.route("**/*", route)
    page.goto(html.as_uri(), wait_until="load")
    return page, errors, console, refused


def _plays(page, sid, mode):
    """The scene `sid` draws a chart, and its second frame is a different picture."""
    js = CANVAS_JS % sid
    if mode == "slides":
        page.wait_for_selector("[data-slide-controls]:not([hidden])", timeout=15000)
        for _ in range(12):
            if page.locator(".is-current").first.get_attribute("id") == sid:
                break
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(120)
        assert page.locator(".is-current").first.get_attribute("id") == sid
    else:                                # its top edge: the first step, not the middle of the scene
        page.evaluate("sid => document.getElementById(sid).scrollIntoView()", sid)
    page.wait_for_function("(js) => { const r = eval(js)(); return !!r && r.colours >= 4; }",
                           arg=js, timeout=20000)
    page.wait_for_timeout(1500)
    first = page.evaluate(js)
    if mode == "slides":
        page.keyboard.press("ArrowRight")
    else:
        page.evaluate("sid => document.querySelectorAll(`#${sid} .step`)[1]"
                      ".scrollIntoView({block: 'center'})", sid)
    page.wait_for_function("([js, was]) => { const r = eval(js)(); return !!r && r.hash !== was; }",
                           arg=[js, first["hash"]], timeout=15000)
    assert page.locator(f'[data-mount="{sid}"] .scene__fallback').count() == 0


FONTS_LOADED_JS = """async () => { await document.fonts.ready;
  return [...document.fonts].filter(f => f.status === 'loaded')
                            .map(f => f.family.replace(/["']/g, '')); }"""


def _only_fonts(refused, console):
    """Since the fonts went in too (#30, milestone 2), a vendored story asks
    the network for nothing at all. (The name is from when the web fonts
    were the one thing it still asked for.)"""
    assert refused == [], refused
    assert console == [], console


@pytest.mark.parametrize("mode", ["scroll", "slides"])
def test_offline_the_drafted_opener_plays(pw, tmp_path, mode):
    from dstory.draft import draft
    d = draft(_grid(), title="Power mix", mode=mode, source="Synthetic")
    assert d.story["scenes"][0]["kind"] == "vizzu"
    res = _vendored(build(d.story, tmp_path / mode, scenes=d.scenes, vendor=True))
    page, errors, console, refused = _watch_offline(pw, res.html)
    _plays(page, "scene-opener", mode)
    _only_fonts(refused, console)
    # The theme's own fonts draw the text with Wi-Fi off, not the system's (#30).
    loaded = page.evaluate(FONTS_LOADED_JS)
    assert {"Fraunces", "Inter Tight"} <= set(loaded), loaded
    assert not errors, errors
    page.close()


def test_offline_the_one_call_build_of_a_dataframe_plays(pw, tmp_path):
    res = _vendored(build(_grid(), tmp_path / "power-mix", vendor=True))
    page, errors, console, refused = _watch_offline(pw, res.html, 390, 844)   # on a phone
    _plays(page, "scene-opener", "scroll")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    _only_fonts(refused, console)
    assert not errors, errors
    page.close()


def test_offline_the_readme_notebook_quick_start_plays_with_vendor(pw, tmp_path, monkeypatch):
    pytest.importorskip("pandas")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = readme.split("## Quick start: notebook, zero JavaScript", 1)[1]
    code = re.search(r"```python\n(.*?)```", section, re.S).group(1)
    assert '}, "q1-growth", vet=True)' in code
    code = code.replace('}, "q1-growth", vet=True)', '}, "q1-growth", vendor=True)')
    monkeypatch.chdir(tmp_path)
    scope: dict = {}
    exec(compile(code, "README quick start", "exec"), scope)   # noqa: S102 - our own README
    res = _vendored(scope["result"])
    page, errors, console, refused = _watch_offline(pw, Path(res.html).resolve())
    _plays(page, "scene-growth", "scroll")
    _only_fonts(refused, console)
    assert not errors, errors
    page.close()


def test_the_vetter_passes_a_vendored_story_and_sees_its_chart(tmp_path):
    pytest.importorskip("playwright.sync_api")
    ok, why = vet_mod.browser_available()
    if not ok:
        pytest.skip(why)
    res = _vendored(build(story(VIZZU_SCENE, mode="slides"), tmp_path / "p", vendor=True,
                          vet=True, browser=True))
    assert res.passed, [i for d in res.report.dimensions for i in d.issues]
    assert not res.report.skipped
    assert res.bundle.size_bytes < 1500 * 1024
    assert not [w for w in res.bundle.warnings if "over" in w and "target" in w]


@pytest.mark.parametrize("theme, display, body", [
    ("warm-print", "Source Serif 4", "Hanken Grotesk"),
    ("tech-glow", "Hanken Grotesk", "JetBrains Mono"),
])
def test_offline_the_themes_own_fonts_are_in_the_file(pw, tmp_path, theme, display, body):
    """#30, milestone 2: with the network refused, the theme's fonts are
    there (document.fonts.check), so the text looks as designed offline."""
    res = _vendored(build(story(PLAIN_SCENE, theme=theme), tmp_path / theme, vendor=True))
    assert res.bundle.offline, (res.bundle.remote, res.bundle.remote_fonts)
    page, errors, console, refused = _watch_offline(pw, res.html)
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(300)
    for family in (display, body):
        assert page.evaluate(f"document.fonts.check('16px \"{family}\"')"), (theme, family)
        assert family in page.evaluate(FONTS_LOADED_JS), (theme, family)
    _only_fonts(refused, console)
    assert not errors, errors
    page.close()
