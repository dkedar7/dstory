"""Bring your own figure (#77, milestone 1): a matplotlib figure, or an SVG or
PNG file, is a scene.

The Python half (dstory/figure.py) saves, cleans and restyles the picture and
the bundler inlines it; story.js puts it into the scene. These tests cover
both, the `dstory scene --figure` command, and what the vetter says about a
figure scene.
"""
from __future__ import annotations

import importlib
import json
import re
import struct
import warnings
import zlib
from pathlib import Path

import pytest
from click.testing import CliRunner

import dstory
from dstory.bundle import bundle
from dstory.cli import cli
from dstory.figure import (DEFAULT_CYCLE, FigureError, bundled_figures, process_svg,
                           restyle_options, themed_color)
from dstory.schema import Story, unknown_key_hints

vet = importlib.import_module("dstory.vet")

SAMPLE = Path(__file__).parent / "fixtures" / "figure-sample.svg"
ALT = "Line chart: coal's share of electricity fell while renewables rose."
META = {"title": "Figures", "published": "2026-12-17", "sources": [{"name": "Test data"}]}


def png_bytes(w: int = 60, h: int = 40, rgb: tuple[int, int, int] = (200, 30, 30)) -> bytes:
    """A real, solid-colour PNG, written by hand so the tests need no imaging library."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))
    row = b"\x00" + bytes(rgb) * w
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(row * h)) + chunk(b"IEND", b""))


def story(scenes: list[dict], **meta) -> dict:
    return {"meta": {**META, **meta}, "scenes": scenes}


def project(tmp_path: Path, scenes: list[dict], files: dict[str, bytes], **kw) -> Path:
    """A project whose figure files are already inside it, as `dstory bundle` sees it."""
    p = dstory.init(tmp_path / "p", title="Figures")
    data = json.loads((p / "data.json").read_text(encoding="utf-8"))
    data["meta"].update({k: v for k, v in META.items() if k != "title"}, **kw)
    data["scenes"] = scenes
    (p / "data.json").write_text(json.dumps(data), encoding="utf-8")
    for rel, content in files.items():
        (p / rel).parent.mkdir(parents=True, exist_ok=True)
        (p / rel).write_bytes(content)
    return p


def run(*args: str):
    return CliRunner().invoke(cli, list(args))


# ---------- the theme restyle ----------

def test_library_default_colours_follow_the_theme_and_chosen_ones_are_kept():
    assert themed_color("#1f77b4") == "var(--cat-1)"            # matplotlib C0
    assert themed_color("#FF7F0E") == "var(--cat-2)"            # C1, any letter case
    assert themed_color("rgb(44, 160, 44)") == "var(--cat-3)"   # C2 written as rgb()
    assert themed_color("#4c72b0") == "var(--cat-1)"            # seaborn "deep"
    assert themed_color("#3274a1") == "var(--cat-1)"            # C0 as seaborn's bars draw it
    assert themed_color("crimson") is None                      # the author's choice
    assert themed_color("#123456") is None
    assert themed_color("none") is None and themed_color("url(#g)") is None
    assert themed_color("#17becf") is None                      # C9: the theme has 7 colours
    assert "#3274a1" in DEFAULT_CYCLE


def test_black_white_and_grey_follow_the_ink_and_the_surface():
    assert themed_color("#000000") == "var(--figure-ink)"
    assert themed_color("black") == "var(--figure-ink)"
    assert themed_color("#fff") == "var(--figure-bg)"
    assert themed_color("#b0b0b0") == "color-mix(in srgb, var(--figure-bg) 69%, var(--figure-ink))"
    assert themed_color("#eaeaf2").startswith("color-mix(")     # seaborn's grey-blue panel
    assert themed_color("#000000", ink=False) is None
    assert themed_color("#1f77b4", palette=False) is None


def test_restyle_is_all_none_or_one_by_one():
    assert restyle_options(None) == restyle_options(True) == {"fonts": True, "ink": True, "palette": True}
    assert restyle_options(False) == {"fonts": False, "ink": False, "palette": False}
    assert restyle_options({"palette": False}) == {"fonts": True, "ink": True, "palette": False}


def test_a_matplotlib_svg_is_restyled_scaled_and_given_its_own_ids():
    out, info = process_svg(SAMPLE.read_bytes(), "trend")
    assert out.startswith('<svg class="figure figure--ink figure--fonts" id="fig-trend" '
                          'data-figure="trend" viewBox="0 0 360 270" style="--figure-w: 480px">')
    assert "width=" not in out.split(">", 1)[0] and "<metadata" not in out and "<?xml" not in out
    assert "stroke: var(--cat-1)" in out and "stroke: var(--cat-2)" in out
    assert "fill: #dc143c" in out                                # crimson was chosen: kept
    assert "fill: var(--figure-bg)" in out and "stroke: var(--figure-ink)" in out
    assert "#1f77b4" not in out and "#000000" not in out
    assert "font-family" not in out and "font-size: 10px" in out  # inherits the story's font
    assert ">Coal &lt; 1%</text>" in out                         # text stays text
    assert 'id="fig-trend-pclip"' in out and out.count("url(#fig-trend-pclip)") == 3
    assert 'xlink:href="#fig-trend-mtick"' in out and 'id="pclip"' not in out
    assert "#fig-trend { *{stroke-linejoin: round; stroke-linecap: butt} }" in out
    assert info["text"] == 3 and info["palette"] == "theme" and not info["text_as_shapes"]
    assert process_svg(SAMPLE.read_bytes(), "trend")[0] == out   # the same bytes every time


def test_restyle_false_keeps_the_figure_as_drawn():
    out, info = process_svg(SAMPLE.read_bytes(), "trend", restyle=False)
    assert '<svg class="figure" id="fig-trend"' in out
    assert "stroke: #1f77b4" in out and "fill: #ffffff" in out and "'DejaVu Sans'" in out
    assert "var(--" not in out.split(">", 1)[1] and info["palette"] == "off"
    keep, _ = process_svg(SAMPLE.read_bytes(), "trend", restyle={"palette": False})
    assert "stroke: #1f77b4" in keep and "fill: var(--figure-bg)" in keep and "font-family" not in keep


def test_more_series_colours_than_the_theme_has_keeps_them_all():
    svg = SAMPLE.read_text(encoding="utf-8").replace("#dc143c", "#17becf")   # C9
    out, info = process_svg(svg, "many")
    assert info["palette"] == "kept"
    assert "stroke: #1f77b4" in out and "fill: #17becf" in out   # no two series share a colour
    assert "stroke: var(--figure-ink)" in out                    # the ink still follows the theme


def test_a_stylesheet_that_names_the_root_class_still_applies():
    """R's svglite styles everything through `.svglite ...`; the class moves to
    a group inside the new root so those rules still match."""
    svg = ("<svg xmlns='http://www.w3.org/2000/svg' class='svglite' width='200pt' height='100pt' "
           "viewBox='0 0 200 100' fill='none'><defs><style type='text/css'><![CDATA[.svglite line "
           "{ stroke: #000000; } .svglite text { white-space: pre; }]]></style></defs>"
           "<line x1='0' y1='0' x2='10' y2='10'/><text x='5' y='5' style='font-size: 8.8px; "
           "font-family: \"Arial\";'>a &amp; b</text></svg>")
    out, _ = process_svg(svg, "r")
    assert '<g class="svglite" fill="none">' in out
    assert "#fig-r { .svglite line { stroke: var(--figure-ink); }" in out
    assert ">a &amp; b</text>" in out and "Arial" not in out


def test_an_svg_without_a_viewbox_gets_one_from_its_size():
    out, info = process_svg("<svg xmlns='http://www.w3.org/2000/svg' width='300' height='150'>"
                            "<rect width='300' height='150' fill='red'/></svg>", "x")
    assert 'viewBox="0 0 300 150"' in out and info["width_px"] == 300
    with pytest.raises(FigureError, match="no viewBox"):
        process_svg("<svg xmlns='http://www.w3.org/2000/svg'><rect/></svg>", "x")


# ---------- a figure is a picture: nothing in it runs or loads ----------

HOSTILE = """<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
 viewBox="0 0 100 100" onload="alert(1)">
 <script>alert(2)</script>
 <foreignObject width="100" height="100"><div xmlns="http://www.w3.org/1999/xhtml"><img src="x" onerror="alert(3)"/></div></foreignObject>
 <a xlink:href="javascript:alert(4)"><text x="1" y="9">click</text></a>
 <a href="https://example.org/data"><text x="1" y="19">source</text></a>
 <rect width="10" height="10" onclick="alert(5)" style="fill: url(https://evil.example/x.svg#p); behavior: url(x.htc)"/>
 <image xlink:href="https://evil.example/track.png" width="1" height="1"/>
 <image href="data:image/png;base64,AAAA" width="1" height="1"/>
 <use xlink:href="https://evil.example/sprite.svg#a"/>
 <animate attributeName="href" to="javascript:alert(6)"/>
 <set attributeName="onclick" to="alert(7)"/>
 <style>@import url(https://evil.example/a.css); rect { fill: red }</style>
 <div>html</div><p>para</p>
</svg>"""


def test_nothing_that_runs_or_loads_survives():
    out, info = process_svg(HOSTILE, "h")
    for bad in ("script", "alert", "onload", "onclick", "onerror", "foreignObject", "javascript:",
                "evil.example", "@import", "behavior", "<div", "<p>", "<img", "animate", "<set"):
        assert bad not in out, bad
    assert 'href="https://example.org/data"' in out              # an ordinary link is fine
    assert 'href="data:image/png;base64,AAAA"' in out            # an embedded image is fine
    assert ">click</text>" in out and ">source</text>" in out    # the text itself is kept
    assert {"script", "foreignObject", "animate", "set"} <= set(info["removed"])
    assert any("evil.example" in o for o in info["outside"])


def test_a_stylesheet_cannot_leave_its_figure_and_titles_are_words_only():
    svg = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 9 9' xml:base='https://evil.example/' "
           "xml:lang='en'><title>Coal <a href='https://example.org'>and <style>p{}</style>wind</a></title>"
           "<desc>x<image href='data:image/png;base64,AAAA'/></desc>{style}<rect width='9' height='9'/></svg>")
    out, info = process_svg(svg.replace("{style}", "<style>rect { fill: red } } body { display: none } .x {</style>"), "s")
    assert "display" not in out and "<style" not in out and info["removed"] == ["style"]
    assert "<title>Coal and p{}wind</title>" in out and "<desc>x</desc>" in out
    assert "xml:base" not in out and "evil.example" not in out and 'xml:lang="en"' in out
    # A brace inside a string or a comment is not a block ending; an unclosed block stays inside.
    ok, info = process_svg(svg.replace("{style}", "<style>/* } */ text::after { content: '}' } @media print { rect { fill: red }</style>"), "s")
    assert "#fig-s { /* } */ text::after { content: '}' } @media print { rect { fill: red } }" in ok
    assert info["removed"] == []


def test_entities_and_broken_files_are_refused_with_a_reason():
    with pytest.raises(FigureError, match="entities"):
        process_svg('<!DOCTYPE svg [<!ENTITY a "aaaa">]><svg xmlns="http://www.w3.org/2000/svg" '
                    'viewBox="0 0 1 1"><text>&a;</text></svg>', "e")
    with pytest.raises(FigureError, match="not well-formed"):
        process_svg("<svg><g></svg>", "e")
    with pytest.raises(FigureError, match="not <svg>"):
        process_svg("<html><body/></html>", "e")


# ---------- bundle ----------

def test_bundle_inlines_the_figure_as_a_template_and_leaves_the_file_alone(tmp_path):
    before = SAMPLE.read_bytes()
    p = project(tmp_path, [{"id": "trend", "headline": "Coal fell", "figure": "figures/trend.svg",
                            "alt": ALT}], {"figures/trend.svg": before})
    res = bundle(p)
    html = res.out.read_text(encoding="utf-8")
    assert re.search(r'<template data-dstory-figure="trend" data-sha="[0-9a-f]{16}">'
                     r'<svg class="figure figure--ink figure--fonts" id="fig-trend"', html)
    assert html.index("<template data-dstory-figure") < html.rindex("</body>")
    assert (p / "figures" / "trend.svg").read_bytes() == before
    assert vet.embedded_data(html)["scenes"][0]["figure"] == "figures/trend.svg"
    assert res.inlined_images == 1 and res.self_contained and not res.warnings
    assert bundle(p).out.read_text(encoding="utf-8") == html     # deterministic


def test_a_png_becomes_a_data_uri_with_the_scene_alt(tmp_path):
    p = project(tmp_path, [{"id": "photo", "headline": "The plant", "figure": "figures/photo.png",
                            "alt": 'The "last" coal plant & its towers'},
                           {"id": "back", "kind": "bleed", "headline": "Closed",
                            "figure": "figures/photo.png"}],
                {"figures/photo.png": png_bytes()})
    html = bundle(p).out.read_text(encoding="utf-8")
    assert ('<img class="figure" data-figure="photo" alt="The &quot;last&quot; coal plant &amp; '
            'its towers" src="data:image/png;base64,') in html
    assert '<img class="figure" data-figure="back" alt="" role="presentation" src="data:image/png' in html
    assert set(bundled_figures(html)) == {"photo", "back"}


def test_a_figure_with_a_narrow_drawing_carries_both(tmp_path):
    p = project(tmp_path, [{"id": "trend", "headline": "Coal fell", "alt": ALT,
                            "figure": {"src": "figures/trend.svg", "narrow": "figures/trend.narrow.svg"}}],
                {"figures/trend.svg": SAMPLE.read_bytes(),
                 "figures/trend.narrow.svg": SAMPLE.read_bytes().replace(b'width="360pt"', b'width="300pt"')})
    html = bundle(p).out.read_text(encoding="utf-8")
    assert 'class="figure figure--ink figure--fonts figure--wide" id="fig-trend-wide"' in html
    assert 'class="figure figure--ink figure--fonts figure--narrow" id="fig-trend-narrow"' in html
    assert 'id="fig-trend-wide-pclip"' in html and 'id="fig-trend-narrow-pclip"' in html
    assert len(bundled_figures(html)["trend"]["sha"]) == 2


@pytest.mark.parametrize("figure,files,said", [
    ("figures/gone.svg", {}, "was not found in p/. The scene would be blank"),
    ("../secret.svg", {}, "outside the project"),
    ("figures/notes.txt", {"figures/notes.txt": b"hi"}, "not a picture dstory can inline"),
    ("figures/chart.json", {"figures/chart.json": b"{}"}, "Altair and Plotly figures are not supported yet"),
    ("figures/bad.svg", {"figures/bad.svg": b"<svg><g></svg>"}, "Scene 'x' figure 'figures/bad.svg': The file is not well-formed SVG"),
])
def test_a_figure_that_cannot_ship_stops_the_bundle(tmp_path, figure, files, said):
    (tmp_path / "secret.svg").write_bytes(SAMPLE.read_bytes())
    p = project(tmp_path, [{"id": "x", "headline": "X", "figure": figure, "alt": ALT}], files)
    with pytest.raises(ValueError, match=re.escape(said)):
        bundle(p)
    assert not (p / "dist" / "story.html").exists()              # nothing was written


def test_a_vizzu_scene_cannot_also_have_a_figure(tmp_path):
    p = project(tmp_path, [{"id": "v", "kind": "vizzu", "figure": "figures/trend.svg"}],
                {"figures/trend.svg": SAMPLE.read_bytes()})
    with pytest.raises(ValueError, match="A Vizzu scene draws its own chart"):
        bundle(p)


def test_bundle_warns_about_what_it_cut_and_about_an_old_runtime(tmp_path):
    p = project(tmp_path, [{"id": "h", "headline": "H", "figure": "figures/h.svg", "alt": ALT}],
                {"figures/h.svg": HOSTILE.encode()})
    js = p / "story.js"
    js.write_text(js.read_text(encoding="utf-8").replace("data-dstory-figure", "data-old"),
                  encoding="utf-8")                              # an edited, older runtime
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        notes = "\n".join(bundle(p).warnings)
    assert "removed <animate>, <foreignObject>, <script>, <set>" in notes
    assert "loads files from outside itself" in notes and "stays one file" in notes
    assert "figures will not show. Run `dstory upgrade p --force`" in notes


def test_a_mistyped_figure_key_gets_a_hint():
    hints = unknown_key_hints({"scenes": [{"id": "a", "image": "figures/a.png"}]})
    assert hints == ["Scene 'a': unknown key 'image' (did you mean 'figure'?). It is not shown to readers."]


def test_the_schema_takes_a_path_or_a_pair_and_nothing_else():
    ok = Story.model_validate(story([{"id": "a", "figure": "figures/a.svg", "restyle": {"palette": False}},
                                     {"id": "b", "figure": {"src": "figures/b.svg", "narrow": "figures/b.n.svg"}}]))
    assert ok.scenes[1].figure.narrow == "figures/b.n.svg" and ok.scenes[0].restyle.palette is False
    with pytest.raises(ValueError):
        Story.model_validate(story([{"id": "a", "figure": {"src": "a.svg", "wide": "b.svg"}}]))
    with pytest.raises(ValueError):
        Story.model_validate(story([{"id": "a", "figure": "a.svg", "restyle": {"colour": False}}]))


# ---------- build(): files from the working directory, and figure objects ----------

def test_build_copies_a_file_given_by_path_into_the_project(tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    (work / "chart.svg").write_bytes(SAMPLE.read_bytes())
    (work / "photo.png").write_bytes(png_bytes())
    monkeypatch.chdir(work)
    s = story([{"id": "trend", "headline": "Coal fell", "figure": "chart.svg", "alt": ALT},
               {"id": "plant", "headline": "The plant", "figure": str(work / "photo.png"), "alt": "A photo."}])
    r = dstory.build(s, "out")
    data = json.loads((r.project / "data.json").read_text(encoding="utf-8"))
    assert [sc["figure"] for sc in data["scenes"]] == ["figures/trend.svg", "figures/plant.png"]
    assert (r.project / "figures" / "trend.svg").read_bytes() == SAMPLE.read_bytes()
    assert set(bundled_figures(r.html.read_text(encoding="utf-8"))) == {"trend", "plant"}
    # Re-running the cell picks up a redrawn file, and a validated Story works too.
    (work / "chart.svg").write_bytes(SAMPLE.read_bytes().replace(b"2024", b"2025"))
    r2 = dstory.build(Story.model_validate(s), "out")
    assert ">2025</text>" in r2.html.read_text(encoding="utf-8")


def test_build_names_the_file_it_could_not_find(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match=r"figure 'nowhere.svg' was not found in out/"):
        dstory.build(story([{"id": "a", "headline": "A", "figure": "nowhere.svg", "alt": ALT}]), "out")


def test_build_says_what_it_can_save_when_given_something_else(tmp_path):
    with pytest.raises(FigureError, match="is a int, which dstory cannot save. Pass a matplotlib Figure"):
        dstory.build(story([{"id": "a", "headline": "A", "figure": 42, "alt": ALT}]), tmp_path / "o")


@pytest.fixture()
def plt():
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    import matplotlib.pyplot as pyplot
    yield pyplot
    pyplot.close("all")


def line_figure(plt, **kw):
    fig, ax = plt.subplots(**kw)
    ax.plot([2000, 2012, 2024], [31.8, 39.0, 0.7], label="Coal")
    ax.plot([2000, 2012, 2024], [2.8, 11.3, 50.4], label="Renewables")
    ax.set_ylabel("Share of electricity (%)")
    ax.legend()
    return fig, ax


def test_a_matplotlib_figure_is_a_scene_in_one_call(tmp_path, plt):
    fig, ax = line_figure(plt)
    size = tuple(fig.get_size_inches())
    r = dstory.build(story([{"id": "trend", "headline": "Coal fell to under 1%", "figure": fig,
                             "alt": ALT}]), tmp_path / "coal")
    data = json.loads((r.project / "data.json").read_text(encoding="utf-8"))
    assert data["scenes"][0]["figure"] == {"src": "figures/trend.svg", "narrow": "figures/trend.narrow.svg"}
    wide = (r.project / "figures" / "trend.svg").read_text(encoding="utf-8")
    narrow = (r.project / "figures" / "trend.narrow.svg").read_text(encoding="utf-8")
    assert ">Renewables</text>" in wide and ">Renewables</text>" in narrow   # text kept as text
    width = lambda svg: float(re.search(r'<svg[^>]*\bwidth="([\d.]+)pt"', svg).group(1))  # noqa: E731
    assert width(wide) > 380 and width(narrow) < 330             # drawn again for a phone
    assert tuple(fig.get_size_inches()) == size                  # and given its size back
    html = r.html.read_text(encoding="utf-8")
    assert "stroke: var(--cat-1)" in html and "stroke: var(--cat-2)" in html
    assert 'id="fig-trend-wide"' in html and 'id="fig-trend-narrow"' in html
    # The same figure gives the same file, byte for byte.
    assert dstory.build(story([{"id": "trend", "headline": "Coal fell to under 1%", "figure": fig,
                                "alt": ALT}]), tmp_path / "again").html.read_bytes() == r.html.read_bytes()


def test_axes_grids_and_small_figures(tmp_path, plt):
    fig, ax = line_figure(plt, figsize=(4, 3))                   # already phone-sized
    _, axs = plt.subplots(1, 2)
    wide_fig, _ = line_figure(plt)
    wide_too, _ = line_figure(plt)
    mine, _ = line_figure(plt, figsize=(3.5, 4))
    r = dstory.build(story([
        {"id": "small", "headline": "Small", "figure": ax, "alt": ALT},          # an Axes
        {"id": "grid", "headline": "Grid", "figure": axs, "alt": ALT},           # an array of Axes
        {"id": "once", "headline": "Once", "figure": {"src": wide_fig, "narrow": False}, "alt": ALT},
        {"id": "own", "headline": "Own", "figure": {"src": wide_too, "narrow": mine}, "alt": ALT},
    ]), tmp_path / "p")
    figs = {s["id"]: s["figure"] for s in json.loads((r.project / "data.json").read_text())["scenes"]}
    assert figs == {"small": "figures/small.svg",
                    "grid": {"src": "figures/grid.svg", "narrow": "figures/grid.narrow.svg"},
                    "once": "figures/once.svg",
                    "own": {"src": "figures/own.svg", "narrow": "figures/own.narrow.svg"}}


# ---------- the CLI ----------

def test_scene_figure_copies_the_file_and_adds_the_scene(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "chart.svg").write_bytes(SAMPLE.read_bytes())
    (tmp_path / "phone.svg").write_bytes(SAMPLE.read_bytes())
    assert run("init", "s", "--title", "CLI").exit_code == 0
    out = run("scene", "s", "trend", "--figure", "chart.svg")
    assert out.exit_code == 0 and "now shows figures/trend.svg" in " ".join(out.output.split())
    assert '"alt"' in out.output
    data = json.loads(Path("s/data.json").read_text(encoding="utf-8"))
    assert data["scenes"] == [{"id": "trend", "kind": "simple", "headline": "",
                               "figure": "figures/trend.svg", "alt": ""}]
    assert not Path("s/scenes/trend.js").exists()                # no script is needed
    # Again, with a phone drawing: the scene is updated, what the author wrote is kept.
    data["scenes"][0].update(headline="Coal fell", alt=ALT)
    Path("s/data.json").write_text(json.dumps(data), encoding="utf-8")
    out = run("scene", "s", "trend", "--figure", "chart.svg", "--narrow", "phone.svg")
    assert out.exit_code == 0 and "figures/trend.narrow.svg on phones" in " ".join(out.output.split())
    scene = json.loads(Path("s/data.json").read_text(encoding="utf-8"))["scenes"][0]
    assert scene == {"id": "trend", "kind": "simple", "headline": "Coal fell", "alt": ALT,
                     "figure": {"src": "figures/trend.svg", "narrow": "figures/trend.narrow.svg"}}
    assert run("bundle", "s").exit_code == 0
    assert "fig-trend-narrow" in Path("s/dist/story.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("args,said", [
    (["--figure", "notes.txt"], "is not a picture dstory can inline"),
    (["--figure", "chart.svg", "--from", "bar-race"], "do not go together"),
    (["--figure", "chart.svg", "--kind", "vizzu"], "A Vizzu scene draws its own chart"),
    (["--narrow", "chart.svg"], "--narrow goes with --figure"),
])
def test_scene_figure_refuses_what_it_cannot_do(tmp_path, monkeypatch, args, said):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "chart.svg").write_bytes(SAMPLE.read_bytes())
    (tmp_path / "notes.txt").write_text("x")
    run("init", "s")
    before = Path("s/data.json").read_text(encoding="utf-8")
    out = run("scene", "s", "trend", *args)
    assert out.exit_code == 1 and said in out.output.replace("\n", " ")
    assert Path("s/data.json").read_text(encoding="utf-8") == before


# ---------- the vetter (static) ----------

def static(p: Path) -> "vet.Report":
    return vet.vet(p / "dist" / "story.html", data=p / "data.json", browser=False)


def said(report, name: str) -> tuple[list[str], list[str]]:
    d = next(d for d in report.dimensions if d.name.startswith(name))
    return d.issues, d.notes


def test_vet_passes_a_figure_scene_and_wants_an_alt(tmp_path):
    scenes = [{"id": "trend", "headline": "Coal fell to under 1%", "figure": "figures/trend.svg", "alt": ALT},
              {"id": "back", "kind": "bleed", "headline": "Closed", "figure": "figures/photo.png"}]
    p = project(tmp_path, scenes, {"figures/trend.svg": SAMPLE.read_bytes(),
                                   "figures/photo.png": png_bytes()})
    bundle(p)
    report = static(p)
    assert all(d.passed for d in report.dimensions if not d.skipped), report.to_json()
    scenes[0].pop("alt")
    p2 = project(tmp_path / "b", scenes, {"figures/trend.svg": SAMPLE.read_bytes(),
                                          "figures/photo.png": png_bytes()})
    bundle(p2)
    issues, _ = said(static(p2), "Accessibility")
    assert issues == ["Scene trend shows a figure but has no 'alt' text, so screen-reader users get "
                      "nothing. Add scene.alt: one sentence saying what the figure shows and what "
                      "to take from it."]


def test_vet_catches_a_figure_redrawn_after_the_bundle(tmp_path):
    p = project(tmp_path, [{"id": "trend", "headline": "Coal fell", "figure": "figures/trend.svg",
                            "alt": ALT}], {"figures/trend.svg": SAMPLE.read_bytes()})
    bundle(p)
    assert said(static(p), "Data fidelity")[0] == []
    (p / "figures" / "trend.svg").write_bytes(SAMPLE.read_bytes().replace(b"M 45 60 L 345 220", b"M 45 220 L 345 60"))
    issues, _ = said(static(p), "Data fidelity")
    assert issues == ["Scene 'trend': the figure in story.html is not the one in figures/trend.svg. "
                      "The file changed after the story was bundled, so what readers see is not "
                      "what you drew last. Re-run `dstory bundle`."]
    bundle(p)
    assert said(static(p), "Data fidelity")[0] == []
    # Line ends rewritten by a checkout are not a change.
    # (On a Windows checkout the sample already has them: start from "\n".)
    unix = (p / "figures" / "trend.svg").read_bytes().replace(b"\r\n", b"\n")
    (p / "figures" / "trend.svg").write_bytes(unix.replace(b"\n", b"\r\n"))
    assert said(static(p), "Data fidelity")[0] == []


def test_vet_catches_a_bundle_with_no_picture_for_the_scene(tmp_path):
    p = project(tmp_path, [{"id": "trend", "headline": "Coal fell", "figure": "figures/trend.svg",
                            "alt": ALT}], {"figures/trend.svg": SAMPLE.read_bytes()})
    out = bundle(p).out
    out.write_text(re.sub(r"<template data-dstory-figure.*?</template>\n", "",
                          out.read_text(encoding="utf-8"), flags=re.S), encoding="utf-8")
    issues, _ = said(static(p), "Data fidelity")
    assert issues == ["Scene 'trend' has a figure in data.json, but story.html carries no picture "
                      "for it, so the scene is blank. Re-run `dstory bundle` (with dstory 0.17 or later)."]


def test_vet_notes_text_saved_as_shapes(tmp_path):
    shapes = re.sub(r"<text[^>]*>[^<]*</text>", '<g><use xlink:href="#mtick"/></g>',
                    SAMPLE.read_text(encoding="utf-8"))
    p = project(tmp_path, [{"id": "trend", "headline": "Coal fell", "figure": "figures/trend.svg",
                            "alt": ALT}], {"figures/trend.svg": shapes.encode()})
    bundle(p)
    report = static(p)
    _, notes = said(report, "Accessibility")
    assert any("the figure's text is drawn as shapes, not text" in n and 'svg.fonttype' in n for n in notes)
    assert report.passed                                         # a note, not a failure


# ---------- in the browser: what the reader sees ----------

@pytest.fixture(scope="module")
def pw():
    pytest.importorskip("playwright.sync_api")
    ok, why = vet.browser_available()
    if not ok:
        pytest.skip(why)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


OVERLAY_JS = """window.STORY.register("own", (mount, data, scene) => {
  const svg = window.STORY.figure(mount, scene);
  const note = document.createElement("p");
  note.className = "own-note";
  note.textContent = svg && svg.tagName.toLowerCase() === "svg" ? "drawn on top" : "no figure";
  mount.append(note);
});"""


@pytest.fixture(scope="module")
def stories(tmp_path_factory):
    out = {}
    for mode in ("scroll", "slides"):
        d = tmp_path_factory.mktemp(f"fig-{mode}")
        scenes = [
            {"id": "trend", "headline": "Coal fell to under 1%", "figure": "figures/trend.svg", "alt": ALT},
            {"id": "pair", "kind": "scrolly", "headline": "Two drawings", "alt": ALT,
             "figure": {"src": "figures/trend.svg", "narrow": "figures/narrow.svg"},
             "steps": [{"headline": "First", "commentary": "One."}, {"headline": "Then", "commentary": "Two."}]},
            {"id": "asis", "headline": "As drawn", "figure": "figures/trend.svg", "restyle": False, "alt": ALT},
            {"id": "photo", "headline": "The plant", "figure": "figures/photo.png", "alt": "A red field."},
            {"id": "own", "headline": "With a script", "figure": "figures/trend.svg", "alt": ALT},
            {"id": "tall", "kind": "scrolly", "headline": "Taller than the card", "alt": ALT,
             "figure": "figures/tall.svg", "steps": [{"headline": "Only step", "commentary": "One."}]},
        ]
        p = project(d, scenes, {
            "figures/trend.svg": SAMPLE.read_bytes(),
            "figures/narrow.svg": SAMPLE.read_bytes().replace(b'width="360pt" height="270pt" viewBox="0 0 360 270"',
                                                              b'width="270pt" height="270pt" viewBox="90 0 270 270"'),
            "figures/tall.svg": SAMPLE.read_bytes().replace(b'width="360pt" height="270pt" viewBox="0 0 360 270"',
                                                            b'width="360pt" height="900pt" viewBox="0 -315 360 900"'),
            "figures/photo.png": png_bytes(600, 400)}, mode=mode, theme="editorial-noir")
        dstory.write_scene(p, "own", OVERLAY_JS)
        out[mode] = bundle(p, vendor=True).out
    return out


def open_page(pw, html, w=1280, h=800):
    page = pw.new_page(viewport={"width": w, "height": h})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/*", lambda r: r.continue_() if r.request.url.startswith("file:") else r.abort())
    page.goto(html.as_uri(), wait_until="load")
    page.wait_for_selector("#own .own-note", state="attached", timeout=15000)
    page.wait_for_timeout(300)
    return page, errors


LOOK_JS = """() => {
  const css = (el, p) => getComputedStyle(el).getPropertyValue(p).trim();
  const probe = document.createElement('span');
  document.body.append(probe);
  const colour = v => { probe.style.color = v; return getComputedStyle(probe).color; };
  const root = document.documentElement;
  const fig = id => [...document.querySelectorAll(`[data-mount="${id}"] > .figure`)]
    .filter(f => f.getBoundingClientRect().width > 0);
  const one = id => {
    const f = fig(id)[0], m = document.querySelector(`[data-mount="${id}"]`);
    if (!f) return null;
    const r = f.getBoundingClientRect(), mr = m.getBoundingClientRect();
    const texts = [...f.querySelectorAll('text')];
    const px = texts.map(t => parseFloat(getComputedStyle(t).fontSize) * Math.sqrt(Math.abs(
      t.getScreenCTM().a * t.getScreenCTM().d - t.getScreenCTM().b * t.getScreenCTM().c)));
    return { tag: f.tagName.toLowerCase(), id: f.id, width: Math.round(r.width), height: Math.round(r.height),
             inside: r.left >= mr.left - 1 && r.right <= mr.right + 1 && r.bottom <= mr.bottom + 1,
             shown: fig(id).length, texts: texts.map(t => t.textContent),
             minText: px.length ? Math.min(...px) : null,
             font: texts[0] ? css(texts[0], 'font-family') : null,
             textFill: texts[0] ? css(texts[0], 'fill') : null,
             line: f.querySelector('[id$="line2d_1"] path') ? css(f.querySelector('[id$="line2d_1"] path'), 'stroke') : null,
             bar: f.querySelector('[id$="patch_3"] path') ? css(f.querySelector('[id$="patch_3"] path'), 'fill') : null,
             back: f.querySelector('[id$="patch_1"] path') ? css(f.querySelector('[id$="patch_1"] path'), 'fill') : null,
             join: f.querySelector('path') ? css(f.querySelector('path'), 'stroke-linejoin') : null,
             role: m.getAttribute('role'), label: m.getAttribute('aria-label') };
  };
  const out = { body: css(document.body, 'font-family'), ink: colour(css(root, '--ink')),
                cat1: colour(css(root, '--cat-1')), surface: colour(css(root, '--bg-elev')),
                sideways: document.documentElement.scrollWidth > innerWidth,
                trend: one('trend'), pair: one('pair'), asis: one('asis'), photo: one('photo'), own: one('own'),
                tall: one('tall'),
                img: (() => { const i = document.querySelector('[data-mount="photo"] img');
                              return i ? { loaded: i.naturalWidth, alt: i.alt } : null; })(),
                note: document.querySelector('#own .own-note')?.textContent,
                otherPaths: (() => {
                  const ns = 'http://www.w3.org/2000/svg', s = document.createElementNS(ns, 'svg');
                  const p = s.appendChild(document.createElementNS(ns, 'path'));
                  document.body.append(s);
                  const v = css(p, 'stroke-linejoin'); s.remove(); return v; })() };
  probe.remove();
  return out;
}"""


def test_the_reader_sees_the_figure_in_the_storys_own_look(pw, stories):
    page, errors = open_page(pw, stories["scroll"])
    got = page.evaluate(LOOK_JS)
    t = got["trend"]
    assert t["tag"] == "svg" and t["id"] == "fig-trend" and t["inside"] and t["shown"] == 1
    assert t["texts"] == ["2000", "2024", "Coal < 1%"]            # text is text
    assert t["font"] == got["body"]                               # the story's font
    assert t["textFill"] == got["ink"]                            # black became the theme's ink
    assert t["line"] == got["cat1"]                               # matplotlib's blue became the theme's first colour
    assert t["bar"] == "rgb(220, 20, 60)"                         # the colour the author chose stayed
    assert t["back"] == got["surface"]                            # white became the card's surface
    assert t["width"] == 480 and t["minText"] > 12                # as drawn (360 pt), never larger
    assert t["role"] == "img" and t["label"] == ALT
    assert t["join"] == "round" and got["otherPaths"] == "miter"  # its stylesheet stays inside it
    a = got["asis"]                                               # restyle: false
    assert a["textFill"] == "rgb(0, 0, 0)" and a["line"] == "rgb(31, 119, 180)" and a["back"] == "rgb(255, 255, 255)"
    assert a["font"] != got["body"]
    assert got["pair"]["id"] == "fig-pair-wide" and got["pair"]["shown"] == 1 and got["pair"]["inside"]
    assert got["photo"]["tag"] == "img" and got["img"] == {"loaded": 600, "alt": "A red field."}
    assert got["photo"]["width"] == 600                           # a raster picture at its own size
    assert got["own"]["id"] == "fig-own" and got["note"] == "drawn on top"   # a script can build on it
    assert got["tall"]["inside"] and got["tall"]["height"] <= 0.8 * 800      # fitted to its card
    assert not got["sideways"] and not errors, errors
    page.close()


def test_on_a_phone_the_narrow_drawing_is_shown_and_nothing_scrolls_sideways(pw, stories):
    page, errors = open_page(pw, stories["scroll"], 390, 844)
    got = page.evaluate(LOOK_JS)
    assert got["pair"]["id"] == "fig-pair-narrow" and got["pair"]["shown"] == 1
    for sid in ("trend", "pair", "asis", "photo", "own", "tall"):
        assert got[sid]["inside"] and got[sid]["width"] <= 390, (sid, got[sid])
    assert got["trend"]["minText"] >= vet.TEXT_SIZE_FLOOR_PX      # a 5 in figure stays readable
    assert got["pair"]["minText"] > got["trend"]["minText"]       # the narrow one more so
    assert not got["sideways"] and not errors, errors
    page.close()


@pytest.mark.parametrize("w,h", [(1280, 720), (390, 844)])
def test_a_deck_shows_each_figure_inside_its_slide(pw, stories, w, h):
    page, errors = open_page(pw, stories["slides"], w, h)
    page.wait_for_selector("[data-slide-controls]:not([hidden])", timeout=15000)
    total = int(page.text_content("[data-slide-indicator]").split(" / ")[1])
    seen = set()
    for _ in range(total):
        sid = page.evaluate("document.querySelector('.scene.is-current')?.id || ''")
        if sid:
            box = page.evaluate("""sid => { const f = [...document.querySelectorAll(`#${sid} .figure`)]
              .find(f => f.getBoundingClientRect().width > 0); if (!f) return null;
              const r = f.getBoundingClientRect();
              return [r.width > 100, r.height > 80, r.left >= -1, r.right <= innerWidth + 1, r.top >= -1, r.bottom <= innerHeight + 1]; }""", sid)
            assert box == [True] * 6, (sid, box)
            seen.add(sid)
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(120)
    assert seen == {"trend", "pair", "asis", "photo", "own", "tall"}
    assert page.text_content("[data-slide-indicator]") == f"{total} / {total}"
    assert not errors, errors
    page.close()


def test_preview_shows_the_figure_from_the_project_files(pw, tmp_path):
    """Dev mode (`dstory preview`) has no template: story.js fetches the file."""
    import functools
    import http.server
    import threading
    p = project(tmp_path, [{"id": "trend", "headline": "Coal fell", "figure": "figures/trend.svg", "alt": ALT},
                           {"id": "photo", "headline": "Plant", "figure": "figures/photo.png", "alt": "Red."},
                           {"id": "lost", "headline": "Lost", "figure": "figures/lost.svg", "alt": "Gone."}],
                {"figures/trend.svg": SAMPLE.read_bytes(), "figures/photo.png": png_bytes()})
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(p))
    handler.log_message = lambda *a, **k: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        page = pw.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("**/*", lambda r: r.continue_() if "127.0.0.1" in r.request.url else r.abort())
        page.goto(f"http://127.0.0.1:{server.server_address[1]}/", wait_until="load")
        page.wait_for_selector('[data-mount="trend"] > svg.figure', timeout=15000)
        page.wait_for_selector('[data-mount="lost"] .scene__fallback', timeout=15000)
        assert page.locator('[data-mount="trend"] svg text').all_text_contents() == ["2000", "2024", "Coal < 1%"]
        assert page.evaluate("document.querySelector('[data-mount=\"photo\"] img').naturalWidth") == 60
        assert page.text_content('[data-mount="lost"] .scene__fallback') == "Gone."
        assert not errors, errors
        page.close()
    finally:
        server.shutdown()
        server.server_close()


# ---------- the vetter, in a browser ----------

def browser_vet(p: Path):
    return vet.vet(p / "dist" / "story.html", data=p / "data.json", browser=True,
                   out_dir=p / "vetting" / "screenshots")


def test_vet_passes_a_restyled_figure_story_at_every_width(pw, tmp_path):
    p = project(tmp_path, [
        {"id": "trend", "headline": "Coal fell to under 1%", "figure": "figures/trend.svg", "alt": ALT},
        {"id": "plant", "headline": "The last plant closed", "figure": "figures/photo.png", "alt": "A red field."},
    ], {"figures/trend.svg": SAMPLE.read_bytes(), "figures/photo.png": png_bytes(600, 400)})
    bundle(p, vendor=True)
    report = browser_vet(p)
    assert report.passed and not report.skipped, [d.issues for d in report.dimensions]
    renders, notes = said(report, "Renders")
    assert renders == [] and not any("too small to read" in n for n in notes)


def test_vet_reads_an_unrestyled_figure_against_its_own_background(pw, tmp_path):
    """On a dark theme a figure kept as drawn is black on its own white: that
    is readable, and matplotlib's default orange line on white is not (2.5:1)."""
    blue_only = SAMPLE.read_bytes().replace(b"#ff7f0e", b"#1f77b4")
    p = project(tmp_path, [{"id": "ok", "headline": "As drawn", "figure": "figures/ok.svg", "restyle": False, "alt": ALT},
                           {"id": "pale", "headline": "As drawn too", "figure": "figures/pale.svg", "restyle": False, "alt": ALT}],
                {"figures/ok.svg": blue_only, "figures/pale.svg": SAMPLE.read_bytes()}, theme="editorial-noir")
    bundle(p, vendor=True)
    issues, _ = said(browser_vet(p), "Accessibility")
    assert len(issues) == 1 and "scene 'pale': a data line (rgb(255, 127, 14)) has contrast 2.5" in issues[0]


def test_vet_fails_a_figure_that_never_shows_and_notes_tiny_text(pw, tmp_path):
    wide = SAMPLE.read_bytes().replace(b'width="360pt" height="270pt" viewBox="0 0 360 270"',
                                       b'width="900pt" height="270pt" viewBox="-270 0 900 270"')
    p = project(tmp_path, [{"id": "wide", "headline": "Too wide for a phone", "figure": "figures/wide.svg", "alt": ALT},
                           {"id": "blank", "headline": "Never shown", "figure": "figures/trend.svg", "alt": ALT}],
                {"figures/wide.svg": wide, "figures/trend.svg": SAMPLE.read_bytes()})
    out = bundle(p, vendor=True).out
    html = out.read_text(encoding="utf-8")
    cut = re.search(r'<template data-dstory-figure="blank".*?</template>', html, re.S)
    out.write_text(html.replace(cut.group(0), re.sub(r">.*</template>", "></template>", cut.group(0), flags=re.S)),
                   encoding="utf-8")
    report = browser_vet(p)
    issues, notes = said(report, "Renders")
    assert any("the figure did not show in scene(s) blank" in i and "window.STORY.figure(mount, scene)" in i
               for i in issues), issues
    tiny = [n for n in notes if "'wide'" in n and "too small to read" in n]
    assert len(tiny) == 1 and '"narrow"' in tiny[0]                # said once, with the way out
    assert not report.passed


def test_two_scenes_given_one_figure_get_a_warning(tmp_path, plt):
    """pyplot draws on the current figure: a second plot made without a new
    figure lands on the first, and both scenes would show the same picture."""
    fig, ax = line_figure(plt)
    ax.barh(["a", "b"], [1, 2])                                  # meant as a second chart
    with pytest.warns(UserWarning, match=r"Scenes 'one' and 'two' were given the same matplotlib figure.*plt\.subplots\(\)"):
        dstory.build(story([{"id": "one", "headline": "One", "figure": fig, "alt": ALT},
                            {"id": "two", "headline": "Two", "figure": ax, "alt": ALT}]), tmp_path / "p")
    other, _ = line_figure(plt)
    with warnings.catch_warnings():
        warnings.simplefilter("error")                           # two figures: nothing to say
        dstory.build(story([{"id": "one", "headline": "One", "figure": fig, "alt": ALT},
                            {"id": "two", "headline": "Two", "figure": other, "alt": ALT}]), tmp_path / "q")


def test_every_theme_colour_a_figure_can_take_is_visible_on_its_card():
    """The README says a restyled line clears the 3:1 floor in every bundled
    theme: each of the seven colours, the ink, and matplotlib's mid grey
    (which becomes an even mix of ink and card)."""
    try:
        import tomllib
    except ImportError:                                          # Python 3.10
        import tomli as tomllib
    def rgb(colour: str) -> tuple:
        return tuple(int(colour.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    themes = sorted((Path(dstory.__file__).parent / "themes").glob("*.toml"))
    assert len(themes) == 8
    for path in themes:
        colors = tomllib.loads(path.read_text(encoding="utf-8"))["colors"]
        card, ink = rgb(colors["bg_elev"]), rgb(colors["ink"])
        grey = tuple((a + b) / 2 for a, b in zip(card, ink))
        for name, colour in [("ink", ink), ("grey", grey)] + [
                (f"cat-{i}", rgb(c)) for i, c in enumerate(colors["categorical"]["palette"], 1)]:
            assert vet._contrast_ratio(colour, card) >= 3, (path.stem, name)


def test_the_readme_example_runs_as_written(tmp_path, monkeypatch, plt):
    """The first code block of the README's figure section, run in an empty
    folder: it must write a story that vets, in ten lines."""
    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    section = readme.split("## Bring your own figure", 1)[1]
    code = re.search(r"```python\n(.*?)```", section, re.S).group(1)
    assert len([ln for ln in code.splitlines() if ln.strip()]) <= 10
    monkeypatch.chdir(tmp_path)
    exec(compile(code, "README.md", "exec"), {"__name__": "readme"})
    project = tmp_path / "coal-to-wind"
    html = (project / "dist" / "story.html").read_text(encoding="utf-8")
    assert 'data-dstory-figure="crossing"' in html and ">Wind</text>" in html
    report = vet.vet(project / "dist" / "story.html", data=project / "data.json", browser=False)
    assert report.passed, [i for d in report.dimensions for i in d.issues]
