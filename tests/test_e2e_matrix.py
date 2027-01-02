"""Every scene kind x every mode x a11y extras on/off, in Chromium.

Most layout bugs so far lived where two features meet (slides x simple #8,
vizzu x the scenes after it #16, slides x vizzu #27, scrolly x headline #28).
This matrix checks the reader-visible contract for every combination:
the page has no errors, every scene shows its headline and paints its chart,
the Data panel follows a11y_extras, a slides deck can be walked end to end
with every slide inside the viewport, and a phone never scrolls sideways.
"""
import pytest

from dstory import build, recipe_js

META = {"title": "Matrix", "published": "2026-11-13", "sources": [{"name": "Test data"}]}
BARS = [{"label": "Solar", "value": 31}, {"label": "Wind", "value": 18},
        {"label": "Coal", "value": -12}]
LINE = [{"date": f"20{y}-01-01", "value": v} for y, v in zip(range(18, 24), (5, 7, 6, 9, 12, 15))]
LONG = [{"year": y, "source": s, "value": v} for y in ("2019", "2024")
        for s, v in (("Solar", 40 if y == "2019" else 120), ("Coal", 300 if y == "2019" else 150))]

PAINT = """window.STORY.register("%s", (mount, data, scene) => {
  const box = document.createElement("div");
  box.className = "matrix-mark"; box.textContent = "%s painted";
  box.style.cssText = "min-height:120px;display:grid;place-items:center;";
  mount.append(box);
  %s
});"""
JS = {
    "s-simple": recipe_js("line-reveal", "s-simple"),
    "s-scrolly": recipe_js("bar-steps", "s-scrolly"),
    "s-bleed": PAINT % ("s-bleed", "bleed", "return null;"),
    "s-pinned": PAINT % ("s-pinned", "pinned", "return { onProgress(p) { box.dataset.p = p; } };"),
    "s-custom": PAINT % ("s-custom", "custom",
                         "const h = document.createElement('h2'); h.textContent = scene.headline;"
                         " mount.prepend(h); return null;"),
}
SCENES = [
    {"id": "s-simple", "kind": "simple", "dataset": "line", "headline": "Output tripled since 2018",
     "commentary": "Most of it after 2021.", "alt": "Line rising from 5 to 15.",
     "source_line": "Test data"},
    {"id": "s-scrolly", "kind": "scrolly", "dataset": "bars", "headline": "Coal alone shrank",
     "commentary": "Everything else grew.", "alt": "Bars: Solar 31, Wind 18, Coal -12.",
     "source_line": "Test data", "config": {"label": "label", "y": "value"},
     "steps": [{"headline": "Solar grew most."}, {"headline": "Coal fell."}]},
    {"id": "s-bleed", "kind": "bleed", "headline": "A turning point",
     "commentary": "The year the curve bent."},
    {"id": "s-pinned", "kind": "pinned", "headline": "One object, pinned",
     "commentary": "It changes as you scroll."},
    {"id": "s-vizzu", "kind": "vizzu", "dataset": "long", "headline": "Solar caught up",
     "alt": "Bars by year and source.", "source_line": "Test data",
     "series": [{"name": "year", "type": "dimension"}, {"name": "source", "type": "dimension"},
                {"name": "value", "type": "measure"}],
     "frames": [{"headline": "Two sources, two years",
                 "config": {"channels": {"x": "year", "y": ["value", "source"], "color": "source"},
                            "geometry": "rectangle"}}]},
    {"id": "s-custom", "kind": "custom", "headline": "Built by hand"},
]
WITH_DATA = {"s-simple", "s-scrolly"}          # vizzu: its data panel needs Vizzu's own table
PAINTS = {"s-simple": "svg path", "s-scrolly": "svg rect", "s-bleed": ".matrix-mark",
          "s-pinned": ".matrix-mark", "s-custom": ".matrix-mark"}


@pytest.fixture(scope="module")
def pw():
    pytest.importorskip("playwright.sync_api")
    from dstory.vet import browser_available
    ok, why = browser_available()
    if not ok:
        pytest.skip(why)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = {}
    for mode in ("scroll", "slides"):
        for extras in (True, False):
            story = {"meta": dict(META, mode=mode), "scenes": SCENES,
                     "datasets": {"bars": BARS, "line": LINE, "long": LONG}}
            d = tmp_path_factory.mktemp(f"m-{mode}-{extras}")
            out[mode, extras] = build(story, d / "p", scenes=JS, vendor=True,
                                      a11y_extras=extras, check_claims=False).html
    return out


def _open(pw, html, w=1280, h=800):
    page = pw.new_page(viewport={"width": w, "height": h})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    # Offline: only the file itself, which since #30 holds Vizzu too.
    page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(("file:", "data:"))
               else r.abort())
    page.goto(html.as_uri(), wait_until="load")
    page.wait_for_selector("#s-custom .matrix-mark", state="attached", timeout=15000)
    return page, errors


@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
def test_scroll_every_kind_shows_headline_and_paints(pw, built, extras):
    page, errors = _open(pw, built["scroll", extras])
    for s in SCENES:
        sec = page.locator(f"#{s['id']}")
        sec.scroll_into_view_if_needed()
        page.wait_for_timeout(150)
        assert s["headline"] in sec.inner_text(), s["id"]
        if s.get("commentary"):
            assert s["commentary"] in sec.inner_text(), s["id"]
        if s["id"] in PAINTS:
            assert sec.locator(PAINTS[s["id"]]).count() > 0, s["id"]
        panels = sec.locator("details.scene-data").count() + page.locator(
            f'[data-scene-tools="{s["id"]}"] details.scene-data').count()
        if s["id"] in WITH_DATA:
            assert (panels > 0) == extras, (s["id"], panels)
        if not extras:
            assert panels == 0, s["id"]
    assert not errors, errors
    page.close()


@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
def test_slides_walk_every_kind_end_to_end(pw, built, extras):
    page, errors = _open(pw, built["slides", extras], 1280, 720)
    page.wait_for_selector("[data-slide-controls]:not([hidden])", timeout=15000)
    ind = lambda: page.text_content("[data-slide-indicator]")  # noqa: E731
    total = int(ind().split(" / ")[1])
    seen = set()
    for i in range(total):
        cur = page.locator(".is-current").first
        sid = cur.get_attribute("id")
        if sid in {s["id"] for s in SCENES}:
            seen.add(sid)
            s = next(x for x in SCENES if x["id"] == sid)
            if s["kind"] != "vizzu":                  # offline Vizzu shows its frame headline only
                assert s["headline"] in cur.inner_text(), sid
            if sid in PAINTS:
                mark = cur.locator(PAINTS[sid]).first
                box = mark.bounding_box()
                assert box and box["width"] > 0 and box["height"] > 0, sid
            # Everything on the slide fits the viewport: no clipped headline.
            h = cur.locator("h2:visible, h3:visible").first
            if h.count():
                hb = h.bounding_box()
                assert hb and hb["y"] >= 0 and hb["y"] + hb["height"] <= 720, (sid, hb)
        assert ind() == f"{i + 1} / {total}"
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(120)
    assert seen == {s["id"] for s in SCENES}, seen
    assert ind() == f"{total} / {total}"              # stops at the end
    for _ in range(total):
        page.keyboard.press("ArrowLeft")
    page.wait_for_timeout(120)
    assert ind() == f"1 / {total}"
    assert not errors, errors
    page.close()


@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("w,h", [(390, 844), (360, 640), (1280, 800)])
def test_the_active_step_can_be_read_beside_its_chart(pw, built, extras, w, h):
    """#135: scrolly and Vizzu x scroll x phone. The step a reader has reached
    was painted behind the pinned chart. Real scrolling, through the middle of
    the screen and up over the chart."""
    page, errors = _open(pw, built["scroll", extras], w, h)
    for sid in ("s-scrolly", "s-vizzu"):
        head = page.locator(f"#{sid} .step h3").first
        head.scroll_into_view_if_needed()
        top = head.evaluate("e => e.getBoundingClientRect().top + scrollY")
        for at in (0.5, 0.3, 0.12):
            page.evaluate("y => window.scrollTo({top: y, behavior: 'instant'})", top - h * at)
            page.wait_for_timeout(500)          # the step's 400 ms fade
            seen = head.evaluate("""e => { const r = e.getBoundingClientRect(),
                t = document.elementFromPoint(r.left + 20, r.top + r.height / 2);
                return [e.closest('.step').classList.contains('is-active'), e.contains(t)]; }""")
            assert seen == [True, True], (sid, at, seen)
        if w < 720:                             # and its chart is in sight, above it
            page.evaluate("y => window.scrollTo({top: y, behavior: 'instant'})", top - h * 0.53)
            box = page.locator(f"#{sid} .scene__graphic").bounding_box()
            assert box["y"] >= 0 and box["y"] + box["height"] <= h * 0.53, (sid, box)
    assert not errors, errors
    page.close()


@pytest.mark.parametrize("mode", ["scroll", "slides"])
def test_phone_never_scrolls_sideways(pw, built, mode):
    page, errors = _open(pw, built[mode, True], 390, 844)
    for s in SCENES:
        page.locator(f"#{s['id']}").scroll_into_view_if_needed()
    page.wait_for_timeout(200)
    over = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    assert over <= 1, f"{mode}: page is {over}px wider than the phone"
    assert not errors, errors
    page.close()


@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
def test_phone_charts_are_readable_width(pw, built, mode, extras):
    """#36: slides kept two columns on a phone, squeezing a scrolly chart to
    66 px of a 390 px screen. No chart is narrower than half the phone, and
    the active step's text sits below it, not beside it."""
    page, errors = _open(pw, built[mode, extras], 390, 844)
    if mode == "slides":
        page.wait_for_selector("[data-slide-controls]:not([hidden])", timeout=15000)
    widths = page.evaluate("""[...document.querySelectorAll('[data-mount]')].map(g => {
        const r = g.getBoundingClientRect(); return [g.dataset.mount, Math.round(r.width)]; })""")
    narrow = [(sid, w) for sid, w in widths if 0 < w < min(240, 390 / 2)]
    assert not narrow, f"{mode}: charts squeezed on a 390 px phone: {narrow}"
    for sid in ("s-scrolly", "s-vizzu"):
        g = page.locator(f"#{sid} .scene__graphic").bounding_box()
        t = page.locator(f"#{sid} .scene__text").bounding_box()
        assert g and t and t["y"] >= g["y"] + g["height"] - 1, (mode, sid, g, t)
    assert not errors, errors
    page.close()


def test_a_phone_deck_keeps_listen_and_data_off_the_chart(pw, built):
    """#87: the box sat on the top of the chart, where a legend is."""
    page, errors = _open(pw, built["slides", True], 390, 780)
    page.wait_for_selector("[data-slide-controls]:not([hidden])", timeout=15000)
    seen = set()
    for _ in range(int(page.text_content("[data-slide-indicator]").split(" / ")[1])):
        cur = page.locator(".is-current").first
        sid, tools = cur.get_attribute("id"), cur.locator("> .scene-tools")
        if sid in ("s-scrolly", "s-vizzu") and tools.count():
            box, chart = tools.bounding_box(), cur.locator(".scene__graphic").bounding_box()
            assert box["y"] + box["height"] <= chart["y"] + 1, (sid, box, chart)
            assert chart["height"] >= 0.35 * 780, (sid, chart)
            seen.add(sid)
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(120)
    assert "s-scrolly" in seen and not errors, (seen, errors)
    page.close()


def test_vet_flags_a_step_behind_its_chart(tmp_path):
    """The layout before #135, put back by hand."""
    old = ("@media (max-width: 720px) { .scene--scrolly .scene__graphic { height: 60vh "
           "!important; top: 18vh !important; } .scene--scrolly .step "
           "{ z-index: auto !important; position: static !important; } }")
    story = {"meta": META, "scenes": [SCENES[1]], "datasets": {"bars": BARS}, "extra_css": old}
    res = build(story, tmp_path / "p", scenes={"s-scrolly": JS["s-scrolly"]}, vendor=True,
                check_claims=False, vet=True)
    issues = next(d for d in res.report.dimensions if d.name == "Renders correctly").issues
    said = [i for i in issues if "behind the chart" in i]
    assert len(said) == 1 and "390x844" in said[0] and "steps 1, 2" in said[0], issues


def test_vet_flags_a_squeezed_chart(tmp_path):
    """The vetter's phone viewport catches a chart squeezed to a sliver."""
    pytest.importorskip("playwright.sync_api")
    from dstory.vet import browser_available, vet
    ok, why = browser_available()
    if not ok:
        pytest.skip(why)
    css = "<style>.scene--scrolly{grid-template-columns:1fr 5fr !important}</style>"
    story = {"meta": dict(META, mode="scroll"), "scenes": [SCENES[1]], "datasets": {"bars": BARS}}
    res = build(story, tmp_path / "p", scenes={"s-scrolly": JS["s-scrolly"]}, vendor=True,
                check_claims=False)
    html = res.html.read_text(encoding="utf-8").replace("</head>", css + "</head>", 1)
    res.html.write_text(html, encoding="utf-8")
    rep = vet(res.html, data=tmp_path / "p" / "data.json")
    renders = next(d for d in rep.dimensions if d.name.startswith("Renders"))
    assert any("390x844" in i and "squeezed" in i and "s-scrolly" in i for i in renders.issues), renders.issues


LONG_WORD = "Photovoltaikfreiflächenanlagenförderungsverordnung"
URL_WORD = "https://www.eia.gov/electricity/annual-generation-2024"


@pytest.fixture(scope="module")
def long_words(tmp_path_factory):
    """#41: one long word in a step or frame headline widened the text column
    of a 1fr/1fr grid until the chart was 54 px wide."""
    scrolly = dict(SCENES[1], steps=[{"headline": "Gas: " + LONG_WORD, "text": URL_WORD},
                                     {"headline": "Coal fell."}])
    vizzu = dict(SCENES[4], frames=[dict(SCENES[4]["frames"][0],
                                         headline="Solar: " + LONG_WORD)])
    simple = dict(SCENES[0], headline="See " + URL_WORD)
    out = {}
    for mode in ("scroll", "slides"):
        story = {"meta": dict(META, mode=mode, lang="de"),
                 "scenes": [simple, scrolly, vizzu, SCENES[5]],
                 "datasets": {"bars": BARS, "line": LINE, "long": LONG}}
        d = tmp_path_factory.mktemp(f"long-{mode}")
        out[mode] = build(story, d / "p", scenes=JS, vendor=True, check_claims=False).html
    return out


@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("w,h", [(1440, 900), (768, 1024), (390, 844)])
def test_a_long_word_wraps_and_the_chart_keeps_its_room(pw, long_words, mode, w, h):
    page, errors = _open(pw, long_words[mode], w, h)
    if mode == "slides":
        page.wait_for_selector("[data-slide-controls]:not([hidden])", timeout=15000)
    for sid in ("s-scrolly", "s-vizzu"):
        sec = page.locator(f"#{sid}")
        sec.scroll_into_view_if_needed()
        g = page.locator(f"#{sid} .scene__graphic").bounding_box()
        s = sec.bounding_box()
        assert g and s, (mode, sid)
        # Two columns: the chart keeps about half; one column (phone): all of it.
        assert g["width"] >= min(240, 0.4 * s["width"]), (mode, w, sid, g["width"], s["width"])
    over = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    assert over <= 1, f"{mode} at {w}px: page is {over}px wider than the screen"
    assert not errors, errors
    page.close()


def test_vet_names_the_long_word_that_squeezes_a_chart(tmp_path):
    """#41: when custom CSS stops a long word wrapping, the squeeze failure
    points at the scene text, not the dataset."""
    pytest.importorskip("playwright.sync_api")
    from dstory.vet import browser_available, vet
    ok, why = browser_available()
    if not ok:
        pytest.skip(why)
    css = ("<style>.scene--scrolly{grid-template-columns:1fr 1fr !important}"
           ".scene--scrolly *{overflow-wrap:normal !important}</style>")
    scene = dict(SCENES[1], steps=[{"headline": "Gas: " + LONG_WORD}, {"headline": "Coal fell."}])
    story = {"meta": dict(META, mode="scroll"), "scenes": [scene], "datasets": {"bars": BARS}}
    res = build(story, tmp_path / "p", scenes={"s-scrolly": JS["s-scrolly"]}, vendor=True,
                check_claims=False)
    html = res.html.read_text(encoding="utf-8").replace("</head>", css + "</head>", 1)
    res.html.write_text(html, encoding="utf-8")
    rep = vet(res.html, data=tmp_path / "p" / "data.json")
    renders = next(d for d in rep.dimensions if d.name.startswith("Renders"))
    assert any("squeezed" in i and LONG_WORD in i and "'s-scrolly'" in i
               for i in renders.issues), renders.issues


ISO_LINE = [dict(r, date=r["date"] + "T00:00:00") for r in LINE]   # to_records() before 0.14.6
ISO_EVENTS = [{"date": f"20{y}-06-01T00:00:00", "label": f"Event {y}"} for y in range(18, 24)]


@pytest.fixture(scope="module")
def iso_dates(tmp_path_factory):
    """#43: line-reveal and dot-timeline parsed x as %Y-%m-%d only, so the
    "2024-01-01T00:00:00" that to_records() wrote dropped every row."""
    timeline = {"id": "s-timeline", "kind": "simple", "dataset": "events",
                "headline": "Six launches", "alt": "One launch a year, 2018 to 2023.",
                "source_line": "Test data"}
    js = {"s-simple": JS["s-simple"], "s-timeline": recipe_js("dot-timeline", "s-timeline"),
          "s-custom": JS["s-custom"]}
    out = {}
    for mode in ("scroll", "slides"):
        story = {"meta": dict(META, mode=mode), "scenes": [SCENES[0], timeline, SCENES[5]],
                 "datasets": {"line": ISO_LINE, "events": ISO_EVENTS}}
        d = tmp_path_factory.mktemp(f"iso-{mode}")
        out[mode] = build(story, d / "p", scenes=js, vendor=True, check_claims=False).html
    return out


@pytest.mark.parametrize("mode", ["scroll", "slides"])
def test_iso_datetime_strings_still_draw_the_date_recipes(pw, iso_dates, mode):
    page = pw.new_page(viewport={"width": 1280, "height": 800})
    warnings, errors = [], []
    page.on("console", lambda m: m.type == "warning" and warnings.append(m.text))
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/*", lambda r: r.continue_() if r.request.url.startswith("file:") else r.abort())
    page.goto(iso_dates[mode].as_uri(), wait_until="load")
    page.wait_for_selector("#s-custom .matrix-mark", state="attached", timeout=15000)
    page.wait_for_selector("#s-simple svg path", state="attached", timeout=15000)
    page.wait_for_selector("#s-timeline svg circle", state="attached", timeout=15000)
    assert page.locator("#s-timeline svg circle").count() >= 6
    assert not [w for w in warnings if "dataset" in w], warnings
    assert not errors, errors
    page.close()


@pytest.fixture(scope="module")
def short_headlines(tmp_path_factory):
    """#48: a scene shrank to fit its text, so "Up" got a 300 px chart."""
    simple = dict(SCENES[0], headline="Up", commentary=None)
    scrolly = dict(SCENES[1], headline="Down", commentary=None,
                   steps=[{"headline": "Coal."}, {"headline": "Fell."}])
    out = {}
    for extras in (True, False):
        story = {"meta": dict(META, mode="scroll"), "scenes": [simple, scrolly, SCENES[5]],
                 "datasets": {"line": LINE, "bars": BARS}}
        d = tmp_path_factory.mktemp(f"short-{extras}")
        out[extras] = build(story, d / "p", scenes=JS, vendor=True, a11y_extras=extras,
                            check_claims=False).html
    return out


@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("w,h", [(1440, 900), (768, 1024)])
def test_scroll_scenes_fill_their_column_whatever_the_headline(pw, short_headlines, extras, w, h):
    page, errors = _open(pw, short_headlines[extras], w, h)
    page.wait_for_selector("#s-simple svg path", state="attached", timeout=15000)
    sizes = page.evaluate("""['s-simple', 's-scrolly'].map(id => {
        const s = document.getElementById(id), st = document.querySelector('.story');
        const room = Math.min(st.clientWidth, parseFloat(getComputedStyle(s).maxWidth));
        return [id, s.getBoundingClientRect().width, room,
                s.querySelector('svg').getBoundingClientRect().width]; })""")
    for sid, width, room, svg in sizes:
        assert width >= room - 1, (sid, width, room)
    simple_svg = sizes[0][3]
    assert simple_svg > min(600, w * 0.6), sizes      # was 300 px at every width
    assert not errors, errors
    page.close()


def test_vet_flags_a_scene_that_shrinks_to_its_headline(tmp_path):
    """A bundle with the pre-0.15.3 CSS fails the Renders dimension."""
    pytest.importorskip("playwright.sync_api")
    from dstory.vet import browser_available, vet
    ok, why = browser_available()
    if not ok:
        pytest.skip(why)
    simple = dict(SCENES[0], headline="Up", commentary=None)
    story = {"meta": dict(META, mode="scroll"), "scenes": [simple], "datasets": {"line": LINE}}
    res = build(story, tmp_path / "p", scenes={"s-simple": JS["s-simple"]}, vendor=True,
                check_claims=False)
    old = "<style>.scene--simple{width:auto !important}</style>"
    html = res.html.read_text(encoding="utf-8").replace("</head>", old + "</head>", 1)
    res.html.write_text(html, encoding="utf-8")
    rep = vet(res.html, data=tmp_path / "p" / "data.json")
    renders = next(d for d in rep.dimensions if d.name.startswith("Renders"))
    assert any("1440x900" in i and "s-simple" in i and "shrink to fit" in i
               for i in renders.issues), renders.issues


MIX8 = [{"label": s, "value": v} for s, v in (("Coal", 22), ("Gas", 20), ("Nuclear", 18),
        ("Hydro", 12), ("Wind", 10), ("Solar", 9), ("Oil", 5), ("Biomass", 4))]
RANKS8 = [{"year": y, "series": s, "value": v + 3 * i * (y == "2024")}
          for i, s in enumerate("ABCDEFGH") for y, v in (("2020", 80 - 10 * i), ("2024", 80 - 10 * i))]
SWARM8 = [{"label": f"{g}{k}", "value": 10 * i + k, "group": g}
          for i, g in enumerate(("N", "S", "E", "W", "NE", "NW", "SE", "SW")) for k in range(3)]


@pytest.fixture(scope="module")
def eight_categories(tmp_path_factory):
    """#52: waffle, bump-chart and beeswarm colored by i % 7, so the 8th
    category took the 1st one's color (Coal and Biomass: one blue block)."""
    scenes = [
        {"id": "s-waffle", "kind": "simple", "dataset": "mix", "headline": "Coal leads",
         "alt": "Waffle of eight sources.", "source_line": "Test data"},
        {"id": "s-bump", "kind": "simple", "dataset": "ranks", "headline": "Ranks held",
         "alt": "Bump chart of eight series.", "source_line": "Test data",
         "config": {"x": "year", "series": "series", "y": "value"}},
        {"id": "s-swarm", "kind": "simple", "dataset": "swarm", "headline": "Eight regions",
         "alt": "Beeswarm of eight groups.", "source_line": "Test data"},
    ]
    js = {"s-waffle": recipe_js("waffle", "s-waffle"), "s-bump": recipe_js("bump-chart", "s-bump"),
          "s-swarm": recipe_js("beeswarm", "s-swarm"), "s-custom": JS["s-custom"]}
    out = {}
    for extras in (True, False):
        story = {"meta": dict(META, mode="scroll"), "scenes": scenes + [SCENES[5]],
                 "datasets": {"mix": MIX8, "ranks": RANKS8, "swarm": SWARM8}}
        d = tmp_path_factory.mktemp(f"eight-{extras}")
        out[extras] = build(story, d / "p", scenes=js, vendor=True, a11y_extras=extras,
                            check_claims=False).html
    return out


@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
def test_no_two_categories_share_a_color(pw, eight_categories, extras):
    page, errors = _open(pw, eight_categories[extras])
    for sel in ("#s-waffle rect.cell", "#s-bump svg path", "#s-swarm circle.bee"):
        page.wait_for_selector(sel, state="attached", timeout=15000)
    page.wait_for_timeout(1500)               # let the entry transitions finish
    got = page.evaluate("""(() => {
      const fill = e => getComputedStyle(e).fill, faint = (() => {
        const p = document.createElement('i'); p.style.color = 'var(--ink-faint)';
        document.body.append(p); const c = getComputedStyle(p).color; p.remove(); return c; })();
      const count = els => els.reduce((m, e) => (m[fill(e)] = (m[fill(e)] || 0) + 1, m), {});
      const legend = [...document.querySelectorAll('#s-waffle g.item')].map(g =>
        [fill(g.querySelector('rect')), g.textContent]);
      const lines = [...document.querySelectorAll('#s-bump path[fill="none"]')]
        .map(p => getComputedStyle(p).stroke);
      const swarm = [...document.querySelectorAll('#s-swarm g > circle:not(.bee)')].map(fill);
      return {faint, cells: count([...document.querySelectorAll('#s-waffle rect.cell')]),
              legend, lines, swarm};
    })()""")
    faint = got["faint"]
    # Waffle: the 7 largest keep a color, Biomass goes into a grey "Other".
    assert len(got["cells"]) == 8, got["cells"]
    assert max(got["cells"].values()) == 22, got["cells"]       # Coal is no longer 26
    assert got["cells"][faint] == 4, got["cells"]
    swatches = [c for c, _ in got["legend"]]
    assert len(set(swatches)) == len(swatches) == 8, got["legend"]
    assert got["legend"][-1] == [faint, "Other — 4%"], got["legend"]
    # Bump: 7 colored lines, all different; H (ranked last) is grey.
    colored = [c for c in got["lines"] if c != faint]
    assert len(colored) == len(set(colored)) == 7, got["lines"]
    assert got["lines"][-1] == faint, got["lines"]
    # Beeswarm: 7 group colors plus a grey "Other" in the legend.
    assert len(got["swarm"]) == len(set(got["swarm"])) == 8, got["swarm"]
    assert got["swarm"][-1] == faint, got["swarm"]
    assert not errors, errors
    page.close()


# #54: in scroll mode the sticky chart of a scrolly, vizzu or pinned scene
# stayed pinned over the "Listen" / "Data" row, so a click or tap never
# reached them (the keyboard did). Real mouse and touch input, every width.
TOOLS_SCENES = [
    {"id": "t-scrolly", "kind": "scrolly", "dataset": "bars", "headline": "Coal alone shrank",
     "alt": "Bars: Solar 31, Wind 18, Coal -12.", "source_line": "Test data",
     "config": {"label": "label", "y": "value"},
     "steps": [{"headline": "Solar grew most."}, {"headline": "Coal fell."},
               {"headline": "Wind held."}]},
    {"id": "t-pinned", "kind": "pinned", "dataset": "bars", "headline": "One object, pinned",
     "alt": "Bars: Solar 31, Wind 18, Coal -12.", "source_line": "Test data"},
    {"id": "t-simple", "kind": "simple", "dataset": "line", "headline": "Output tripled",
     "alt": "Line rising from 5 to 15.", "source_line": "Test data"},
]
TOOLS_JS = {
    "t-scrolly": recipe_js("bar-steps", "t-scrolly"),
    "t-pinned": PAINT % ("t-pinned", "pinned", "return { onProgress(p) { box.dataset.p = p; } };"),
    "t-simple": recipe_js("line-reveal", "t-simple"),
}


@pytest.fixture(scope="module")
def tools_story(tmp_path_factory):
    story = {"meta": dict(META, mode="scroll"), "scenes": TOOLS_SCENES,
             "datasets": {"bars": BARS, "line": LINE}}
    d = tmp_path_factory.mktemp("tools")
    return build(story, d / "p", scenes=TOOLS_JS, vendor=True, check_claims=False).html


def _settle_at(page, sel):
    page.evaluate("s => document.querySelector(s).scrollIntoView({block: 'center'})", sel)
    page.wait_for_timeout(250)
    box = page.locator(sel).bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


@pytest.mark.parametrize("w,h", [(1440, 900), (768, 1024), (390, 844)])
def test_listen_and_data_take_a_real_click_on_every_kind(pw, tools_story, w, h):
    page = pw.new_page(viewport={"width": w, "height": h})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(tools_story.as_uri(), wait_until="load")
    for s in TOOLS_SCENES:
        page.wait_for_selector(f'[data-scene-tools="{s["id"]}"] .scene-data > summary',
                               state="attached", timeout=15000)
        summary = f'[data-scene-tools="{s["id"]}"] .scene-data > summary'
        page.mouse.click(*_settle_at(page, summary))
        assert page.locator(f'[data-scene-tools="{s["id"]}"] details.scene-data').evaluate(
            "d => d.open"), (s["id"], w)
        page.mouse.click(*_settle_at(page, summary))           # and closes again
        listen = f'[data-listen="{s["id"]}"]'
        page.mouse.click(*_settle_at(page, listen))
        assert page.locator(listen).get_attribute("aria-pressed") == "true", (s["id"], w)
        page.mouse.click(*_settle_at(page, listen))
        assert page.locator(listen).get_attribute("aria-pressed") == "false", (s["id"], w)
    assert not errors, errors
    page.close()


def test_a_tap_opens_the_data_panel_on_a_phone(pw, tools_story):
    ctx = pw.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
    page = ctx.new_page()
    page.goto(tools_story.as_uri(), wait_until="load")
    for sid in ("t-scrolly", "t-pinned"):
        summary = f'[data-scene-tools="{sid}"] .scene-data > summary'
        page.wait_for_selector(summary, state="attached", timeout=15000)
        page.touchscreen.tap(*_settle_at(page, summary))
        assert page.locator(f'[data-scene-tools="{sid}"] details.scene-data').evaluate(
            "d => d.open"), sid
    ctx.close()


# #55: line-reveal pinned its y axis at 0, so a series that went negative ran
# off the bottom of its chart. Every mode, with and without the extras.
NEGATIVE = [{"date": f"20{y}-01-01", "value": v}
            for y, v in zip(range(19, 25), (120, 80, 30, -40, -90, -60))]


@pytest.fixture(scope="module")
def negative_line(tmp_path_factory):
    out = {}
    for mode in ("scroll", "slides"):
        for extras in (True, False):
            story = {"meta": dict(META, mode=mode), "datasets": {"net": NEGATIVE},
                     "scenes": [{"id": "n", "kind": "simple", "dataset": "net",
                                 "headline": "Net income turned negative in 2022",
                                 "alt": "Line falling below zero.", "source_line": "Test data"}]}
            d = tmp_path_factory.mktemp(f"neg-{mode}-{extras}")
            out[mode, extras] = build(story, d / "p", scenes={"n": recipe_js("line-reveal", "n")},
                                      vendor=True, a11y_extras=extras, check_claims=False).html
    return out


@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
def test_a_negative_line_stays_inside_its_chart(pw, negative_line, mode, extras):
    from dstory.vet import OFFCHART_AUDIT_JS
    page = pw.new_page(viewport={"width": 1280, "height": 800})
    page.goto(negative_line[mode, extras].as_uri(), wait_until="load")
    page.wait_for_selector("[data-mount='n'] svg path", state="attached", timeout=15000)
    page.locator("[data-mount='n']").scroll_into_view_if_needed()
    page.wait_for_timeout(1800)
    assert page.evaluate(OFFCHART_AUDIT_JS) == []
    assert page.locator("[data-mount='n'] .line-reveal__zero").count() == 1
    end = page.locator("[data-mount='n'] text.annotation--strong").text_content()
    assert end.replace("−", "-") == "-60", end          # d3 writes a real minus
    page.close()


# #60 long category names, #61 a falling row ending at the axis minimum, #62
# negative values in small multiples: every mode, with and without extras.
# Nothing may be cut off or printed over another label, and the panel rule
# must be zero.
LONGNAME = "Utility-scale solar photovoltaics"
LABEL_ROWS = {
    "race": [{"period": str(y), "name": n, "value": v}
             for y in (2014, 2019, 2024)
             for n, v in (("Coal", 40 - (y - 2014)), ("Natural gas", 30),
                          (LONGNAME, 10 + 2 * (y - 2014)), ("Onshore wind", 20))],
    "shift": [{"label": n, "start": s, "end": e} for n, s, e in
              (("Coal", 40, 22), ("Natural gas", 30, 28), (LONGNAME, 10, 30), ("Onshore wind", 20, 20))],
    "dots": [{"label": c, "start": s, "end": e} for c, s, e in
             zip(["Albany", "Boise", "Camden", "Dayton", "Eugene", "Fresno", "Gary", "Hilo", "Irvine"],
                 [40, 55, 30, 62, 48, 35, 70, 44, 52], [46, 60, 38, 10, 50, 41, 75, 47, 58])],
    "panels": [{"x": y, "series": r, "y": v} for r, vals in
               (("North", [30, 20, 10, 0, -10, -20]), ("South", [25, 22, 18, 15, 12, 10]),
                ("East", [10, 5, 0, -5, -8, -12]), (LONGNAME, [40, 38, 35, 30, 28, 25]))
               for y, v in zip(range(2019, 2025), vals)],
    # #69: eight events in one year, named at length.
    "time": [{"date": d, "label": f"Event number {i + 1} with a long-ish name"} for i, d in
             enumerate(["2024-01-10", "2024-02-20", "2024-04-02", "2024-05-15", "2024-07-01",
                        "2024-08-19", "2024-10-08", "2024-11-25"])],
}
LABEL_SCENES = [
    {"id": "l-race", "kind": "simple", "dataset": "race", "headline": "Solar took the lead",
     "alt": "Ranks.", "source_line": "Test data"},
    {"id": "l-shift", "kind": "simple", "dataset": "shift", "headline": "Solar tripled",
     "alt": "Slopes.", "source_line": "Test data"},
    {"id": "l-dots", "kind": "simple", "dataset": "dots", "headline": "Dayton fell most",
     "alt": "Dots.", "source_line": "Test data", "config": {"highlight": ["Dayton"]}},
    {"id": "l-panels", "kind": "simple", "dataset": "panels", "headline": "Two regions went negative",
     "alt": "Panels.", "source_line": "Test data"},
    {"id": "l-time", "kind": "simple", "dataset": "time", "headline": "Eight launches in a year",
     "alt": "Timeline.", "source_line": "Test data"},
]
LABEL_JS = {"l-race": recipe_js("bump-chart", "l-race"), "l-shift": recipe_js("slope-chart", "l-shift"),
            "l-dots": recipe_js("range-dots", "l-dots"),
            "l-panels": recipe_js("small-multiples", "l-panels"),
            "l-time": recipe_js("dot-timeline", "l-time")}


@pytest.fixture(scope="module")
def label_stories(tmp_path_factory):
    out = {}
    for mode in ("scroll", "slides"):
        for extras in (True, False):
            story = {"meta": dict(META, mode=mode), "scenes": LABEL_SCENES, "datasets": LABEL_ROWS}
            d = tmp_path_factory.mktemp(f"labels-{mode}-{extras}")
            out[mode, extras] = build(story, d / "p", scenes=LABEL_JS, vendor=True,
                                      a11y_extras=extras, check_claims=False).html
    return out


@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("w,h", [(1440, 900), (390, 844)])
def test_labels_fit_and_never_collide(pw, label_stories, mode, extras, w, h):
    from dstory.vet import (OFFCHART_AUDIT_JS, REPEATED_TICKS_AUDIT_JS, SHORTENED_AUDIT_JS,
                            TEXT_OVERLAP_AUDIT_JS)
    page = pw.new_page(viewport={"width": w, "height": h})
    page.goto(label_stories[mode, extras].as_uri(), wait_until="load")
    for s in LABEL_SCENES:
        page.wait_for_selector(f"[data-mount='{s['id']}'] svg text", state="attached",
                               timeout=15000)
    page.evaluate("document.fonts && document.fonts.ready")
    found_off, found_overlap, found_short, found_rep, seen = [], [], [], [], set()
    ids = {s["id"] for s in LABEL_SCENES}

    def audit(sid):
        page.wait_for_timeout(1500)
        seen.add(sid)
        found_off.extend(x for x in page.evaluate(OFFCHART_AUDIT_JS) if x[0] == sid)
        found_overlap.extend(x for x in page.evaluate(TEXT_OVERLAP_AUDIT_JS) if x[0] == sid)
        found_short.extend(x for x in page.evaluate(SHORTENED_AUDIT_JS) if x[0] == sid)
        found_rep.extend(x for x in page.evaluate(REPEATED_TICKS_AUDIT_JS) if x[0] == sid)

    if mode == "slides":
        page.wait_for_selector("[data-slide-controls]:not([hidden])", timeout=15000)
        total = int(page.text_content("[data-slide-indicator]").split(" / ")[1])
        for _ in range(total):
            sid = page.locator(".is-current").first.get_attribute("id")
            if sid in ids:
                audit(sid)
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(120)
    else:
        for s in LABEL_SCENES:
            page.locator(f"#{s['id']}").scroll_into_view_if_needed()
            audit(s["id"])
    assert seen == ids, seen
    assert not found_off, found_off
    assert not found_overlap, found_overlap
    assert not found_short, found_short          # "…" only where the name can't fit (#64)
    assert not found_rep, found_rep              # no "2024, 2024, 2024" axis (#69)
    # Every event shows its own date, not the year eight times (#69).
    dates = page.locator("[data-mount='l-time'] text.dot-timeline__date").all_text_contents()
    assert dates == ["Jan 10", "Feb 20", "Apr 2", "May 15", "Jul 1", "Aug 19", "Oct 8",
                     "Nov 25"], dates
    # The long name is never lost: written whole where it fits (since #107 the
    # recipes measure the loaded font), or shortened with its full text in a
    # <title>.
    whole = page.locator("[data-mount='l-shift'] text", has_text=LONGNAME).count()
    titled = page.locator("[data-mount='l-shift'] text title", has_text=LONGNAME).count()
    assert whole + titled >= 1
    # Small multiples: the rule is zero, and North's last point sits below it.
    zero = page.locator("[data-mount='l-panels'] line.sm-zero").first
    assert zero.count() == 1
    y0 = float(zero.get_attribute("y1"))
    assert all(float(v) == y0 for v in page.locator(
        "[data-mount='l-panels'] line.sm-zero").evaluate_all("ls => ls.map(l => l.getAttribute('y1'))"))
    page.close()


# #64: an ordinary name ("Renewables", "Nuclear") that fits its margin is drawn
# whole. 0.15.10 shortened the longest label of every slope and bump chart.
SHORT_ROWS = {
    "mix": [{"source": n, "start": a, "end": b} for n, a, b in
            (("Coal", 40, 16), ("Renewables", 14, 23))],
    "two": [{"source": n, "start": a, "end": b} for n, a, b in (("Nuclear", 19, 18), ("Gas", 27, 43))],
    "rank": [{"period": str(y), "name": n, "value": v} for y in (2014, 2024)
             for n, v in (("Coal", 40 if y == 2014 else 16), ("Gas", 27 if y == 2014 else 43),
                          ("Nuclear", 19 if y == 2014 else 18),
                          ("Renewables", 14 if y == 2014 else 23))],
}
SHORT_SCENES = [
    {"id": "s-mix", "kind": "simple", "dataset": "mix", "headline": "Renewables rose",
     "alt": "Slopes.", "source_line": "Test data", "config": {"label": "source"}},
    {"id": "s-two", "kind": "simple", "dataset": "two", "headline": "Gas rose",
     "alt": "Slopes.", "source_line": "Test data", "config": {"label": "source"}},
    {"id": "s-rank", "kind": "simple", "dataset": "rank", "headline": "Gas took the lead",
     "alt": "Ranks.", "source_line": "Test data"},
]
SHORT_JS = {"s-mix": recipe_js("slope-chart", "s-mix"), "s-two": recipe_js("slope-chart", "s-two"),
            "s-rank": recipe_js("bump-chart", "s-rank")}


@pytest.fixture(scope="module")
def short_label_stories(tmp_path_factory):
    out = {}
    for mode in ("scroll", "slides"):
        for extras in (True, False):
            story = {"meta": dict(META, mode=mode), "scenes": SHORT_SCENES, "datasets": SHORT_ROWS}
            d = tmp_path_factory.mktemp(f"short-{mode}-{extras}")
            out[mode, extras] = build(story, d / "p", scenes=SHORT_JS, vendor=True,
                                      a11y_extras=extras, check_claims=False).html
    return out


@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("w,h", [(1440, 900), (390, 844)])
def test_names_that_fit_are_never_shortened(pw, short_label_stories, mode, extras, w, h):
    from dstory.vet import OFFCHART_AUDIT_JS
    page = pw.new_page(viewport={"width": w, "height": h})
    page.goto(short_label_stories[mode, extras].as_uri(), wait_until="load")
    for s in SHORT_SCENES:
        page.wait_for_selector(f"[data-mount='{s['id']}'] svg text", state="attached",
                               timeout=15000)
    page.evaluate("document.fonts && document.fonts.ready")
    page.wait_for_timeout(300)
    texts = page.locator("[data-mount] svg text").evaluate_all(
        "ts => ts.map(t => t.textContent)")
    assert not [t for t in texts if "…" in t], texts
    for name in ("Renewables", "Nuclear"):
        assert any(name in t for t in texts), (name, texts)
    assert page.evaluate(OFFCHART_AUDIT_JS) == []
    page.close()


# The font the reader gets can render wider than the one the chart measured
# with (a web font loading late, or another fallback: CI's Python 3.10 runner).
# The chart widens on that side instead of cutting a name that fits (#64).
# document.fonts.status can read "loaded" before a web font starts loading,
# so the late font is simulated with a loadingdone event.
WIDER_FONT = """
window.__fontScale = 1;
const f = SVGTextContentElement.prototype.getComputedTextLength;
SVGTextContentElement.prototype.getComputedTextLength = function () {
  const v = f.call(this);
  return this.getAttribute('x') === '-9999' ? v : v * window.__fontScale; };
"""


@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("w,h", [(1440, 900), (390, 844)])
def test_names_survive_a_font_wider_than_measured(pw, short_label_stories, mode, w, h):
    from dstory.vet import OFFCHART_AUDIT_JS
    page = pw.new_page(viewport={"width": w, "height": h})
    page.add_init_script(WIDER_FONT)
    page.goto(short_label_stories[mode, True].as_uri(), wait_until="load")
    for s in SHORT_SCENES:
        page.wait_for_selector(f"[data-mount='{s['id']}'] svg text", state="attached",
                               timeout=15000)
    page.evaluate("document.fonts && document.fonts.ready")
    # The web font arrives after the chart was drawn and fitted, 12% wider.
    page.evaluate("window.__fontScale = 1.12;"
                  " document.fonts.dispatchEvent(new Event('loadingdone'))")
    page.wait_for_timeout(300)
    texts = page.locator("[data-mount] svg text").evaluate_all(
        "ts => ts.map(t => t.textContent)")
    if [t for t in texts if "…" in t]:
        import json
        geometry = page.locator("[data-mount='s-rank'] svg").evaluate(
            "s => [s.getAttribute('viewBox'), s.querySelector('g').getAttribute('transform'),"
            " document.fonts.status, s.getBoundingClientRect().width,"
            " [...s.querySelectorAll('text')].filter(t => /\d\. /.test(t.textContent)).map(t =>"
            " [t.textContent, Math.round(t.getComputedTextLength()), t.getAttribute('x')])]")
        pytest.fail("a name that fits was shortened: " + json.dumps(geometry))
    # The labels were refitted to the wider font: the bump chart widened on both
    # sides. On a phone the names are printed on the right only (#68).
    vb = page.locator("[data-mount='s-rank'] svg").get_attribute("viewBox").split()
    if w > 600:
        assert float(vb[0]) < 0 and float(vb[2]) > 720, vb
    assert page.evaluate(OFFCHART_AUDIT_JS) == []
    page.close()


# #66: line-reveal printed 0.22 as "220m" (SI milli, read as millions).
SMALL_PRICE = [{"date": f"{y}-01-01", "value": v}
               for y, v in [(2020, 0.31), (2021, 0.29), (2022, 0.27), (2023, 0.24), (2024, 0.22)]]


@pytest.fixture(scope="module")
def small_line(tmp_path_factory):
    out = {}
    for mode in ("scroll", "slides"):
        for extras in (True, False):
            story = {"meta": dict(META, mode=mode), "datasets": {"price": SMALL_PRICE},
                     "scenes": [{"id": "p", "kind": "simple", "dataset": "price",
                                 "headline": "Power prices fell every year",
                                 "alt": "Line falling from 0.31 to 0.22.",
                                 "source_line": "Test data"}]}
            d = tmp_path_factory.mktemp(f"small-{mode}-{extras}")
            out[mode, extras] = build(story, d / "p", scenes={"p": recipe_js("line-reveal", "p")},
                                      vendor=True, a11y_extras=extras, check_claims=False).html
    return out


@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
def test_values_below_one_never_print_as_milli(pw, small_line, mode, extras):
    from dstory.vet import SI_SMALL_AUDIT_JS
    page = pw.new_page(viewport={"width": 1280, "height": 800})
    page.goto(small_line[mode, extras].as_uri(), wait_until="load")
    page.wait_for_selector("[data-mount='p'] svg path", state="attached", timeout=15000)
    page.locator("[data-mount='p']").scroll_into_view_if_needed()
    page.wait_for_timeout(1800)
    assert page.evaluate(SI_SMALL_AUDIT_JS) == []
    end = page.locator("[data-mount='p'] text.annotation--strong").text_content()
    assert end == "0.22", end
    page.close()


# #68: every cookbook recipe on a phone, in every mode, with and without the
# a11y extras. Its text is drawn at a readable size (a 720-wide drawing scaled
# into a 290 px column printed 11 px labels at 4 px), and the narrower layout
# keeps every label inside the chart and clear of the others.
def _recipe_story(mode, extras, tmp_path_factory):
    import copy
    from dstory.cookbook import RECIPE_DEMOS
    scenes, ds, js = [], {}, {}
    for name, demo in RECIPE_DEMOS.items():
        sc = copy.deepcopy(demo["scene"])
        sid = "r-" + name
        sc.update(id=sid, dataset=sid)
        scenes.append(sc)
        ds[sid] = demo["dataset"]
        js[sid] = recipe_js(name, sid)
    story = {"meta": dict(META, mode=mode), "scenes": scenes, "datasets": ds}
    d = tmp_path_factory.mktemp(f"recipes-{mode}-{extras}")
    return build(story, d / "p", scenes=js, vendor=True, a11y_extras=extras,
                 check_claims=False).html, [s["id"] for s in scenes]


@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
def test_every_recipe_is_readable_on_a_phone(pw, tmp_path_factory, mode, extras):
    from dstory.vet import (OFFCHART_AUDIT_JS, REPEATED_TICKS_AUDIT_JS, TEXT_OVERLAP_AUDIT_JS,
                            TEXT_SIZE_AUDIT_JS)
    html, ids = _recipe_story(mode, extras, tmp_path_factory)
    page = pw.new_page(viewport={"width": 390, "height": 844})
    page.goto(html.as_uri(), wait_until="load")
    page.wait_for_selector(f"[data-mount='{ids[-1]}'] svg", state="attached", timeout=15000)
    page.evaluate("document.fonts && document.fonts.ready")
    problems, seen = [], set()

    def audit(sid):
        page.wait_for_timeout(1300)
        seen.add(sid)
        for what, found in (("tiny", page.evaluate(TEXT_SIZE_AUDIT_JS, 10.0)),
                            ("overlap", page.evaluate(TEXT_OVERLAP_AUDIT_JS)),
                            ("off", page.evaluate(OFFCHART_AUDIT_JS)),
                            ("repeat", page.evaluate(REPEATED_TICKS_AUDIT_JS))):
            problems.extend([what] + list(x) for x in found if x[0] == sid)

    if mode == "slides":
        page.wait_for_selector("[data-slide-controls]:not([hidden])", timeout=15000)
        total = int(page.text_content("[data-slide-indicator]").split(" / ")[1])
        for _ in range(total):
            sid = page.locator(".is-current").first.get_attribute("id")
            if sid in ids:
                audit(sid)
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(120)
    else:
        for sid in ids:
            page.locator(f"#{sid}").scroll_into_view_if_needed()
            audit(sid)
    page.close()
    assert seen == set(ids), seen
    assert not problems, problems


# --- byline: author x date x mode -------------------------------------------
# A zero-config draft has a date and no author. The hero and the credits used
# to print a "·" with nothing on one side of it (dogfood 2026-12-14).

BYLINE_JS = r"""() => {
  const seen = el => {
    if (!el) return "";
    const pseudo = [...el.children].filter(c => getComputedStyle(c).display !== "none")
      .map(c => getComputedStyle(c, "::before").content).filter(c => c && c !== "none" && c !== "normal");
    return (el.innerText || "").trim() + (pseudo.length ? " [" + pseudo.join("") + "]" : "");
  };
  const credits = document.querySelector(".outro__credits");
  return {
    hero: seen(document.querySelector(".hero__byline")),
    credits: credits && getComputedStyle(credits).display !== "none"
      ? credits.textContent.replace(/\s+/g, " ").trim() : "",
  };
}"""


@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("author, published, hero, credits", [
    ("", "2026-12-14", "2026-12-14", "2026-12-14"),                 # what `dstory draft` writes
    ("A. Writer", "", "A. Writer", "A. Writer"),
    ("A. Writer", "2026-12-14", 'A. Writer\n2026-12-14 ["·"]', "A. Writer · 2026-12-14"),
    ("", "", "", ""),
])
def test_the_byline_has_a_dot_only_between_two_things(pw, tmp_path, mode, author, published,
                                                      hero, credits):
    meta = {"title": "Byline", "mode": mode, "sources": [{"name": "Test data"}],
            "author": author, "published": published}
    story = {"meta": meta, "scenes": [SCENES[5]], "datasets": {}}
    html = build(story, tmp_path / "p", scenes={"s-custom": JS["s-custom"]}, vendor=True,
                 check_claims=False).html
    page, errors = _open(pw, html)
    got = page.evaluate(BYLINE_JS)
    page.close()
    assert not errors, errors
    assert got["hero"].replace(" \n", "\n") == hero
    assert got["credits"] == credits


# ---- the hero's scroll cue sits in the hero's corner, clear of the text ----
#
# The cue was placed against the hero's text block, not the hero. With a deck
# or a byline it landed in the gap above them by luck; with a title only it
# was printed over the title's last line (found on 2026-12-15, building the
# live cookbook gallery).

CUE_JS = r"""() => {
  const box = e => e.getBoundingClientRect();
  const cue = document.querySelector(".hero__scrollcue");
  const hero = box(document.querySelector(".hero"));
  const shown = getComputedStyle(cue).display !== "none";
  const c = box(cue);
  const texts = [...document.querySelectorAll(".hero__eyebrow, .hero__headline, .hero__deck, .hero__byline")]
    .filter(e => e.textContent.trim());
  const over = texts.filter(e => { const t = box(e);
    return c.left < t.right && t.left < c.right && c.top < t.bottom && t.top < c.bottom; })
    .map(e => e.className);
  const h = box(document.querySelector(".hero__headline"));
  const top = document.elementFromPoint((h.left + h.right) / 2, (h.top + h.bottom) / 2);
  return { shown, over, fromBottom: Math.round(hero.bottom - c.bottom), fromLeft: Math.round(c.left - hero.left),
           inside: c.top >= hero.top && c.bottom <= hero.bottom + 1,
           headlineOnTop: !!top && top.classList.contains("hero__headline") };
}"""


@pytest.mark.parametrize("width, height", [(1280, 900), (390, 800), (844, 390)])
@pytest.mark.parametrize("extras", [
    {},                                                     # a title and nothing else
    {"published": "2026-12-15"},                            # what `dstory draft` writes
    {"deck": "A deck that runs to a second line on a phone, as decks do.",
     "author": "A. Writer", "published": "2026-12-15", "subtitle": "An eyebrow"},
])
def test_the_scroll_cue_never_sits_on_the_hero_text(pw, tmp_path, extras, width, height):
    meta = {"title": "A title that is long enough to wrap onto a second line", "mode": "scroll",
            "sources": [{"name": "Test data"}], **extras}
    story = {"meta": meta, "scenes": [SCENES[5]], "datasets": {}}
    html = build(story, tmp_path / "p", scenes={"s-custom": JS["s-custom"]}, vendor=True,
                 check_claims=False).html
    page, errors = _open(pw, html)
    page.set_viewport_size({"width": width, "height": height})
    page.evaluate("window.scrollTo(0, 0)")
    # let the hero's entrance settle: its lines slide up into place
    page.evaluate("Promise.all([...document.querySelectorAll('.hero__inner > *')]"
                  ".flatMap(e => e.getAnimations()).filter(a => a.effect && "
                  "a.effect.getComputedTiming().iterations !== Infinity).map(a => a.finished))")
    page.wait_for_timeout(1200)
    got = page.evaluate(CUE_JS)
    got["boxes"] = page.evaluate(
        "[...document.querySelectorAll('.hero, .hero__inner, .hero__byline, .hero__scrollcue')]"
        ".map(e => [e.className, Math.round(e.getBoundingClientRect().top), "
        "Math.round(e.getBoundingClientRect().bottom)])")
    page.close()
    assert not errors, errors
    assert got["shown"] and got["inside"], got
    assert got["over"] == [], got                       # never printed over the text
    assert 8 <= got["fromBottom"] <= 40 and got["fromLeft"] <= 40, got   # the hero's corner
    assert got["headlineOnTop"], got                    # the text still paints above the background


# ---- small multiples in slides mode, on a phone ----------------------------
#
# Seven panels on a 390 px screen are four rows. In slides mode the chart card
# has only the height the text leaves, so the SVG was fitted into it and its
# labels printed 6.7 px tall: `dstory draft --mode slides` wrote a story that
# failed its own vet (found on 2026-12-15, drafting G7 inflation).

PANELS_JS = r"""() => {
  const svg = document.querySelector('[data-mount="scene-panels"] svg');
  const box = svg.getBoundingClientRect();
  const vb = svg.viewBox.baseVal;
  const scale = Math.min(box.width / vb.width, box.height / vb.height);
  const sizes = [...svg.querySelectorAll("text")].filter(t => t.textContent.trim())
    .map(t => parseFloat(getComputedStyle(t).fontSize) * scale);
  const card = svg.closest(".scene__graphic").getBoundingClientRect();
  return { scale: +scale.toFixed(3), smallest: +Math.min(...sizes).toFixed(1), texts: sizes.length,
           panels: svg.querySelectorAll("path").length,
           inCard: box.bottom <= card.bottom + 1 && box.top >= card.top - 1,
           onScreen: card.bottom <= innerHeight + 1 };
}"""


@pytest.mark.parametrize("mode", ["slides", "scroll"])
@pytest.mark.parametrize("panels", [4, 7, 9])
@pytest.mark.parametrize("width, height", [(390, 844), (1280, 800)])
def test_small_multiples_keep_their_text_size(pw, tmp_path, mode, panels, width, height):
    names = ["Canada", "France", "Germany", "Italy", "Japan", "United Kingdom", "United States",
             "Spain", "Australia"][:panels]
    rows = [{"year": 2019 + i, "country": c, "rate": round(1 + ((i * 7 + k * 3) % 9) - k * 0.3, 1)}
            for k, c in enumerate(names) for i in range(6)]
    story = {"meta": {"title": "Panels", "mode": mode, "sources": [{"name": "Test data"}]},
             "datasets": {"d": rows},
             "scenes": [{"id": "scene-panels", "kind": "simple", "dataset": "d",
                         "headline": "Every country but Japan peaked in 2022",
                         "commentary": "All panels share one scale; the darker rule in each panel is zero.",
                         "alt": "Small multiples of a rate by country.",
                         "config": {"x": "year", "series": "country", "y": "rate"}}]}
    html = build(story, tmp_path / "p", vendor=True, check_claims=False,
                 scenes={"scene-panels": recipe_js("small-multiples", "scene-panels")}).html
    page = pw.new_page(viewport={"width": width, "height": height})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/*", lambda r: r.continue_() if r.request.url.startswith("file:") else r.abort())
    page.goto(html.as_uri() + ("#slide-2" if mode == "slides" else ""), wait_until="load")
    page.wait_for_selector('[data-mount="scene-panels"] svg', state="attached", timeout=15000)
    if mode == "scroll":
        page.evaluate("document.querySelector('[data-mount=\"scene-panels\"]').scrollIntoView()")
    page.wait_for_timeout(900)
    got = page.evaluate(PANELS_JS)
    page.close()
    assert not errors, errors
    assert got["panels"] >= panels and got["texts"] >= panels, got
    assert got["smallest"] >= 9, got                    # the vetter fails under 8 px
    if mode == "slides":
        assert got["inCard"] and got["onScreen"], got   # the whole chart is on the slide


# ---- small multiples: the end value is never written across its own line (#102) ----
#
# The value sat 7 px above the last point, reaching left. A line that falls
# into its last point runs through that spot: in the live G7 inflation story
# four of seven figures were struck out at 1280 px, and on a phone "30.4" on
# Britain's gas panel could not be read. The vetter passed all of it. The
# combination: small-multiples x both modes x a11y extras x shared and
# independent scales x a phone and a desktop, on the shapes that broke (a peak
# and a fall, a wobble, an end near zero, a rise).

G7 = {"Canada": [1.9, 0.7, 3.4, 6.8, 3.9, 2.4], "France": [1.3, 0.5, 2.1, 5.9, 5.7, 2.0],
      "Germany": [1.4, 0.1, 3.1, 6.9, 5.9, 2.3], "Italy": [0.6, -0.1, 1.9, 8.2, 5.6, 1.0],
      "Japan": [0.5, 0.0, -0.2, 2.5, 3.3, 2.7], "United Kingdom": [1.7, 1.0, 2.5, 7.9, 6.8, 3.3],
      "United States": [1.8, 1.2, 4.7, 8.0, 4.1, 2.9], "Wobble": [5.0, 5.6, 4.8, 5.9, 3.9, 4.4]}

END_LABELS_JS = r"""() => {
  const svg = document.querySelector('[data-mount="scene-panels"] svg');
  const vb = svg.viewBox.baseVal, out = [];
  for (const g of svg.querySelectorAll(":scope > g")) {
    const path = g.querySelector('path[fill="none"]'), label = g.querySelector("text.sm-end");
    const dot = g.querySelector("circle"), rule = g.querySelector("line.sm-zero, line.sm-floor");
    const name = [...g.querySelectorAll("text.annotation")].find(t => !t.getAttribute("text-anchor")
      && !t.classList.contains("sm-zero-label"));
    const b = label.getBBox(), n = name.getBBox();
    // An 11 px figure fills the middle of its 14 px box.
    const top = b.y + b.height * 0.18, bottom = b.y + b.height * 0.86;
    let struck = 0;
    for (let s = 0, len = path.getTotalLength(); s <= len; s += 1) {
      const p = path.getPointAtLength(s);
      if (p.x >= b.x - 1 && p.x <= b.x + b.width + 1 && p.y >= top - 1.2 && p.y <= bottom + 1.2) struck++;
    }
    const ruleY = +rule.getAttribute("y1"), m = g.transform.baseVal[0].matrix;
    out.push({ name: name.textContent, says: label.textContent, struck,
               onRule: ruleY > top && ruleY < bottom,
               onName: !(b.y + b.height <= n.y || n.y + n.height <= b.y || b.x + b.width <= n.x || n.x + n.width <= b.x),
               atTheEnd: Math.abs(b.x + b.width - +dot.getAttribute("cx")) <= 1.5,
               inside: m.f + top >= 0 && m.f + bottom <= vb.height && m.e + b.x >= 0 });
  }
  return out;
}"""


@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("scale", ["shared", "independent"])
@pytest.mark.parametrize("width, height", [(390, 844), (1280, 800)])
def test_small_multiples_never_write_the_value_across_its_line(pw, tmp_path, mode, extras, scale,
                                                              width, height):
    rows = [{"year": 2019 + i, "country": c, "rate": v} for c, vs in G7.items() for i, v in enumerate(vs)]
    config = {"x": "year", "series": "country", "y": "rate", "format": ".1f"}
    if scale == "independent":
        config["scale"] = "independent"
    story = {"meta": {"title": "Panels", "mode": mode, "sources": [{"name": "Test data"}]},
             "datasets": {"d": rows},
             "scenes": [{"id": "scene-panels", "kind": "simple", "dataset": "d",
                         "headline": "Every country but Japan peaked in 2022",
                         "alt": "Small multiples of a rate by country.", "config": config}]}
    html = build(story, tmp_path / "p", vendor=True, check_claims=False, a11y_extras=extras,
                 scenes={"scene-panels": recipe_js("small-multiples", "scene-panels")}).html
    page = pw.new_page(viewport={"width": width, "height": height})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/*", lambda r: r.continue_() if r.request.url.startswith("file:") else r.abort())
    page.goto(html.as_uri() + ("#slide-2" if mode == "slides" else ""), wait_until="load")
    page.wait_for_selector('[data-mount="scene-panels"] svg text.sm-end', state="attached", timeout=15000)
    if mode == "scroll":
        page.evaluate("document.querySelector('[data-mount=\"scene-panels\"]').scrollIntoView()")
    page.wait_for_timeout(900)
    got = page.evaluate(END_LABELS_JS)
    page.close()
    assert not errors, errors
    assert [g["name"] for g in got] == list(G7) and [g["says"] for g in got] == [
        f"{vs[-1]:.1f}" for vs in G7.values()], got
    for g in got:
        assert g["struck"] == 0, g                      # the line does not run through the figure
        assert not g["onRule"] and not g["onName"], g   # nor the rule, nor the series name
        assert g["atTheEnd"] and g["inside"], g         # still at the end of its line, in the drawing


# ---- receipts (#76): the figure a claim states is a link, in every scene kind ----

def _operand(source, year):
    return {"sum": "value", "where": {"source": source, "year": year}}


def _change(op, source):
    return {"op": op, "after": _operand(source, "2024"), "before": _operand(source, "2019")}


RECEIPT_CLAIMS = [
    {"id": "c-simple", "scene": "r-simple", "text": "Solar output tripled between 2019 and 2024",
     "value": 3.0, "unit": "ratio", "from": _change("ratio", "Solar")},
    {"id": "c-lede", "scene": "r-scrolly", "text": "Coal output halved", "value": -50.0,
     "unit": "pct", "from": _change("pct", "Coal")},
    {"id": "c-step", "scene": "r-scrolly", "text": "Solar rose 200%.", "value": 200.0,
     "unit": "pct", "from": _change("pct", "Solar")},
    {"id": "c-bleed", "scene": "r-bleed", "text": "Solar reached 120 in 2024.", "value": 120.0,
     "from": {"op": "value", "dataset": "long", "of": _operand("Solar", "2024")}},
    {"id": "c-pinned", "scene": "r-pinned", "text": "Coal stood at 150 in 2024", "value": 150.0,
     "from": {"op": "value", "dataset": "long", "of": _operand("Coal", "2024")}},
    {"id": "c-vizzu", "scene": "r-vizzu", "text": "Solar made up 44% of the two in 2024.",
     "value": 120 / 270,
     "from": {"op": "share", "part": _operand("Solar", "2024"),
              "whole": {"sum": "value", "where": {"year": "2024"}}}},
    {"id": "c-custom", "scene": "r-custom", "text": "Coal fell by 150", "value": -150.0, "unit": "pp",
     "from": {"op": "pp", "dataset": "long", "after": _operand("Coal", "2024"),
              "before": _operand("Coal", "2019")}},
]
RECEIPT_SCENES = [
    {"id": "r-simple", "kind": "simple", "dataset": "long",
     "headline": "Solar output tripled between 2019 and 2024", "alt": "Bars.", "source_line": "Test data"},
    {"id": "r-scrolly", "kind": "scrolly", "dataset": "long", "headline": "Coal output halved",
     "alt": "Bars.", "source_line": "Test data",
     "steps": [{"headline": "The other way", "commentary": "Solar rose 200%."},
               {"headline": "And then"}]},
    {"id": "r-bleed", "kind": "bleed", "headline": "A new high",
     "commentary": "Solar reached 120 in 2024."},
    {"id": "r-pinned", "kind": "pinned", "headline": "Coal stood at 150 in 2024",
     "commentary": "It changes as you scroll."},
    {"id": "r-vizzu", "kind": "vizzu", "dataset": "long", "headline": "Two sources",
     "alt": "Bars by year and source.", "source_line": "Test data",
     "series": SCENES[4]["series"],
     "frames": [{"headline": "The mix", "commentary": "Solar made up 44% of the two in 2024.",
                 "config": SCENES[4]["frames"][0]["config"]}]},
    {"id": "r-custom", "kind": "custom", "headline": "Built by hand"},
]
RECEIPT_JS = {
    "r-simple": PAINT % ("r-simple", "simple", "return null;"),
    "r-scrolly": PAINT % ("r-scrolly", "scrolly", "return { onStep() {} };"),
    "r-bleed": PAINT % ("r-bleed", "bleed", "return null;"),
    "r-pinned": PAINT % ("r-pinned", "pinned", "return { onProgress(p) { box.dataset.p = p; } };"),
    "r-custom": PAINT % ("r-custom", "custom",
                         "const b = document.createElement('b'); b.textContent = '150 fewer';"
                         " mount.append(b); window.STORY.receipt?.(b, 'c-custom');"
                         " return null;"),
}
# Where each claim's figure is linked, in scroll mode.
RECEIPT_LINKS = {"c-simple": ("r-simple", "tripled"), "c-lede": ("r-scrolly", "halved"),
                 "c-step": ("r-scrolly", "200%"), "c-bleed": ("r-bleed", "120"),
                 "c-pinned": ("r-pinned", "150"), "c-vizzu": ("r-vizzu", "44%"),
                 "c-custom": ("r-custom", "150 fewer")}


@pytest.fixture(scope="module")
def receipt_stories(tmp_path_factory):
    out = {}
    for mode in ("scroll", "slides"):
        for extras in (True, False):
            story = {"meta": dict(META, mode=mode), "claims": RECEIPT_CLAIMS,
                     "scenes": RECEIPT_SCENES, "datasets": {"long": LONG}}
            d = tmp_path_factory.mktemp(f"r-{mode}-{extras}")
            out[mode, extras] = build(story, d / "p", scenes=RECEIPT_JS, vendor=True,
                                      a11y_extras=extras, check_claims=False).html
    return out


def _open_receipts(pw, html, w=1280, h=800):
    page = pw.new_page(viewport={"width": w, "height": h})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/*", lambda r: r.continue_() if r.request.url.startswith("file:") else r.abort())
    page.goto(html.as_uri(), wait_until="load")
    page.wait_for_selector("#r-custom .matrix-mark", state="attached", timeout=15000)
    page.wait_for_timeout(300)
    return page, errors


@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("w,h", [(1280, 800), (390, 844)])
def test_every_kind_links_its_claim_and_the_receipt_opens(pw, receipt_stories, extras, w, h):
    page, errors = _open_receipts(pw, receipt_stories["scroll", extras], w, h)
    found = {el.get_attribute("data-receipt"): el for el in page.locator(".receipt-link").all()}
    assert set(found) == set(RECEIPT_LINKS)
    for cid, (sid, said) in RECEIPT_LINKS.items():
        link = found[cid]
        assert link.inner_text() == said, cid
        assert link.evaluate("(el, sid) => !!el.closest('#' + sid)", sid), cid
        link.scroll_into_view_if_needed()
        page.wait_for_timeout(120)
        link.click()                               # a real click: nothing may sit on top of it
        page.wait_for_selector("dialog.receipt[open]", timeout=5000)
        got = page.evaluate("(() => { const d = document.querySelector('dialog.receipt'), r = d.getBoundingClientRect();"
                            " return { claim: d.dataset.receiptClaim, check: d.dataset.receiptCheck,"
                            " fits: r.left >= -1 && r.right <= innerWidth + 1 && r.top >= -1 && r.bottom <= innerHeight + 1,"
                            " rows: d.querySelectorAll('.receipt__rows tbody tr').length }; })()")
        assert got == {"claim": cid, "check": "ok", "fits": True, "rows": got["rows"]} and got["rows"] >= 1, (cid, got)
        page.keyboard.press("Escape")
        page.wait_for_timeout(60)
        assert page.locator("dialog.receipt[open]").count() == 0, cid
    assert page.evaluate("document.documentElement.scrollWidth") <= w
    assert not errors, errors
    page.close()


@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
def test_in_a_deck_every_kind_links_its_claim_and_the_deck_stays_put(pw, receipt_stories, extras):
    """Receipts in slide decks (#76, milestone 2): every claim is linked as in
    scroll mode, each receipt opens on its own slide without moving the deck
    (not on a click, not on an arrow key inside the panel), the text is
    whole, and the deck still walks to its end."""
    page, errors = _open_receipts(pw, receipt_stories["slides", extras], 1280, 720)
    page.wait_for_selector("[data-slide-controls]:not([hidden])", timeout=15000)
    found = {el.get_attribute("data-receipt"): el for el in page.locator(".receipt-link").all()}
    assert set(found) == set(RECEIPT_LINKS)
    assert page.locator("#r-simple h2").text_content() == "Solar output tripled between 2019 and 2024"
    total = int(page.text_content("[data-slide-indicator]").split(" / ")[1])
    opened = set()
    for _ in range(total):
        at = page.text_content("[data-slide-indicator]")
        for cid, link in found.items():
            if cid in opened or not link.evaluate(
                    "el => !!el.closest('.is-current') && el.getClientRects().length > 0"):
                continue
            link.click()
            page.wait_for_selector("dialog.receipt[open]", timeout=5000)
            assert page.evaluate("document.querySelector('dialog.receipt').dataset.receiptCheck") == "ok", cid
            page.keyboard.press("ArrowRight")      # inside the panel: the deck stays put
            page.keyboard.press("Escape")
            page.wait_for_timeout(60)
            assert page.locator("dialog.receipt[open]").count() == 0, cid
            assert page.text_content("[data-slide-indicator]") == at, cid
            opened.add(cid)
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(120)
    assert page.text_content("[data-slide-indicator]") == f"{total} / {total}"
    assert opened == set(RECEIPT_LINKS), set(RECEIPT_LINKS) - opened
    # The list at the end has every claim, the one the custom scene hands
    # over with STORY.receipt included, and that figure has its footnote.
    assert page.locator("[data-receipts-index] li[data-receipt-note]").count() == len(RECEIPT_LINKS)
    note = found["c-custom"].get_attribute("data-receipt-note")
    assert note and page.locator(f"#receipt-note-{note}").count() == 1
    assert page.locator("[data-receipts-index] summary").text_content() == \
        f"How the {len(RECEIPT_LINKS)} numbers in this story were checked"
    assert not errors, errors
    page.close()


# ---------- figure scenes (#77): every kind x mode x a11y extras ----------
# A scene whose chart is the author's own picture. In every kind, mode and
# extras setting the picture must be in its scene, inside the viewport, with
# its text still text; a scene that also names a dataset keeps its Data panel.

from pathlib import Path  # noqa: E402

FIGURE_FILE = str(Path(__file__).parent / "fixtures" / "figure-sample.svg")
FIGURE_STEPS = [{"headline": "First the fall", "commentary": "Coal went."},
                {"headline": "Then the rise", "commentary": "Renewables came."}]
FIGURE_SCENES = [
    {"id": "f-simple", "kind": "simple", "headline": "A figure in a simple scene",
     "figure": FIGURE_FILE, "alt": "Two lines crossing."},
    {"id": "f-data", "kind": "simple", "headline": "A figure with its data", "dataset": "bars",
     "figure": FIGURE_FILE, "alt": "Two lines crossing."},
    {"id": "f-scrolly", "kind": "scrolly", "headline": "A figure that stays while steps pass",
     "figure": {"src": FIGURE_FILE, "narrow": FIGURE_FILE}, "alt": "Two lines crossing.",
     "steps": FIGURE_STEPS},
    {"id": "f-bleed", "kind": "bleed", "headline": "A figure behind a headline", "figure": FIGURE_FILE},
    {"id": "f-pinned", "kind": "pinned", "headline": "A pinned figure", "figure": FIGURE_FILE,
     "alt": "Two lines crossing."},
    {"id": "f-custom", "kind": "custom", "headline": "", "figure": FIGURE_FILE,
     "alt": "Two lines crossing."},
]
FIGURE_JS = {"f-custom": """window.STORY.register("f-custom", (mount, data, scene) => {
  window.STORY.figure(mount, scene);
  const mark = document.createElement("div");
  mark.className = "matrix-mark";
  mount.append(mark);
});"""}
FIGURE_SEEN_JS = """sid => {
  const sec = document.getElementById(sid);
  const figs = [...sec.querySelectorAll('.figure')].filter(f => f.getBoundingClientRect().width > 0);
  if (figs.length !== 1) return { shown: figs.length };
  const r = figs[0].getBoundingClientRect();
  return { shown: 1, big: r.width > 100 && r.height > 60,
           across: r.left >= -1 && r.right <= innerWidth + 1,
           down: r.top >= -1 && r.bottom <= innerHeight + 1,
           texts: figs[0].querySelectorAll('text').length };
}"""


@pytest.fixture(scope="module")
def figure_stories(tmp_path_factory):
    out = {}
    for mode in ("scroll", "slides"):
        for extras in (True, False):
            story = {"meta": dict(META, mode=mode), "scenes": FIGURE_SCENES,
                     "datasets": {"bars": BARS}}
            d = tmp_path_factory.mktemp(f"f-{mode}-{extras}")
            out[mode, extras] = build(story, d / "p", scenes=FIGURE_JS, vendor=True,
                                      a11y_extras=extras).html
    return out


def _open_figures(pw, html, w=1280, h=800):
    page = pw.new_page(viewport={"width": w, "height": h})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/*", lambda r: r.continue_() if r.request.url.startswith("file:") else r.abort())
    page.goto(html.as_uri(), wait_until="load")
    page.wait_for_selector("#f-custom .matrix-mark", state="attached", timeout=15000)
    page.wait_for_timeout(300)
    return page, errors


@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("w,h", [(1280, 800), (390, 844)])
def test_scroll_every_kind_shows_its_figure(pw, figure_stories, extras, w, h):
    page, errors = _open_figures(pw, figure_stories["scroll", extras], w, h)
    for s in FIGURE_SCENES:
        sec = page.locator(f"#{s['id']}")
        sec.scroll_into_view_if_needed()
        page.wait_for_timeout(150)
        got = page.evaluate(FIGURE_SEEN_JS, s["id"])
        assert got["shown"] == 1 and got["big"] and got["across"] and got["texts"] == 3, (s["id"], got)
        if s["headline"]:
            assert s["headline"] in sec.inner_text(), s["id"]
        panels = sec.locator("details.scene-data").count() + page.locator(
            f'[data-scene-tools="{s["id"]}"] details.scene-data').count()
        assert (panels > 0) == (extras and s["id"] == "f-data"), (s["id"], panels)
        # The keyboard explorer reads the dataset, not the chart: a figure gets it too.
        explorer = page.get_attribute(f'[data-mount="{s["id"]}"]', "tabindex")
        assert (explorer == "0") == (extras and s["id"] == "f-data"), (s["id"], explorer)
    narrow = page.evaluate("[...document.querySelectorAll('#f-scrolly .figure')]"
                           ".find(f => f.getBoundingClientRect().width > 0).id")
    assert narrow == ("fig-f-scrolly-narrow" if w < 560 else "fig-f-scrolly-wide")
    assert page.evaluate("document.documentElement.scrollWidth") <= w
    assert not errors, errors
    page.close()


@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("w,h", [(1280, 720), (390, 844)])
def test_slides_every_kind_shows_its_figure_inside_the_slide(pw, figure_stories, extras, w, h):
    page, errors = _open_figures(pw, figure_stories["slides", extras], w, h)
    page.wait_for_selector("[data-slide-controls]:not([hidden])", timeout=15000)
    total = int(page.text_content("[data-slide-indicator]").split(" / ")[1])
    seen = set()
    for _ in range(total):
        sid = page.locator(".is-current").first.get_attribute("id")
        if sid in {s["id"] for s in FIGURE_SCENES}:
            got = page.evaluate(FIGURE_SEEN_JS, sid)
            assert got == {"shown": 1, "big": True, "across": True, "down": True, "texts": 3}, (sid, got)
            seen.add(sid)
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(120)
    assert seen == {s["id"] for s in FIGURE_SCENES}, seen
    assert page.text_content("[data-slide-indicator]") == f"{total} / {total}"
    assert not errors, errors
    page.close()


# ---- #30: a Vizzu scene with no network, in the file or out of reach ----------
#
# `--vendor` puts Vizzu and its WebAssembly in the file, so the scene draws
# and morphs with the network cut. When Vizzu is not in the file (no
# --vendor, or its download failed at bundle time) the scene falls back to
# its description. That fallback has to be on the scene's first slide too:
# 0.16 added it only after a 4 s wait, so a deck opened offline started on
# an empty card.

OFFLINE_SCENES = [
    {"id": "o-vizzu", "kind": "vizzu", "dataset": "long3", "headline": "Solar caught up",
     "alt": "Bars by year and source: solar rises, coal falls.", "source_line": "Test data",
     "series": [{"name": "year", "type": "dimension"}, {"name": "source", "type": "dimension"},
                {"name": "value", "type": "measure"}],
     "frames": [{"headline": "Stacked by year",
                 "config": {"channels": {"x": "year", "y": ["value", "source"], "color": "source"},
                            "geometry": "rectangle"}},
                {"headline": "Side by side",
                 "config": {"channels": {"x": ["year", "source"], "y": "value", "color": "source"},
                            "geometry": "rectangle"}}]},
    {"id": "o-line", "kind": "simple", "dataset": "line", "headline": "Output rose",
     "alt": "Line rising from 5 to 15.", "source_line": "Test data"},
]
LONG3 = [{"year": y, "source": s, "value": v}
         for y, vals in (("2019", (40, 300, 90)), ("2024", (120, 150, 110)))
         for s, v in zip(("Solar", "Coal", "Gas"), vals)]
CANVAS_JS = """() => {
  const c = document.querySelector('[data-mount="o-vizzu"] canvas');
  if (!c || !c.width) return null;
  const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
  const colours = new Set(); let h = 0;
  for (let i = 0; i < d.length; i += 4) {
    h = (h * 31 + d[i] + d[i + 1] * 7 + d[i + 2] * 13) >>> 0;
    if (i % 388 === 0) colours.add(d[i] + ',' + d[i + 1] + ',' + d[i + 2] + ',' + d[i + 3]);
  }
  return { hash: h, colours: colours.size };
}"""


@pytest.fixture(scope="module")
def offline_stories(tmp_path_factory):
    """{(vizzu in the file?, mode, extras): html}. "Out of reach" is a
    --vendor build whose Vizzu download failed, as on a network that blocks
    the CDN: the same file 0.16 wrote for every --vendor build."""
    import importlib
    bundle_mod = importlib.import_module("dstory.bundle")
    real = bundle_mod._vendor_vizzu

    def unreachable(block):
        raise OSError("no route to the CDN")

    out = {}
    try:
        for inside in (True, False):
            bundle_mod._vendor_vizzu = real if inside else unreachable
            for mode in ("scroll", "slides"):
                for extras in (True, False):
                    story = {"meta": dict(META, mode=mode), "scenes": OFFLINE_SCENES,
                             "datasets": {"long3": LONG3, "line": LINE}}
                    d = tmp_path_factory.mktemp(f"o-{inside}-{mode}-{extras}")
                    res = build(story, d / "p", scenes={"o-line": recipe_js("line-reveal", "o-line")},
                                vendor=True, a11y_extras=extras, check_claims=False)
                    lost = [w for w in res.bundle.warnings if "Vendor:" in w]
                    if inside and lost:
                        pytest.skip(f"vendoring needs the network at build time: {lost}")
                    assert bool(lost) != inside, res.bundle.warnings
                    assert any(v.startswith("vizzu") for v in res.bundle.vendored) == inside
                    out[inside, mode, extras] = res.html
    finally:
        bundle_mod._vendor_vizzu = real
    return out


def _open_offline(pw, html, w=1280, h=800):
    page = pw.new_page(viewport={"width": w, "height": h})
    errors, blocked = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def route(r):
        if r.request.url.startswith(("file:", "data:", "blob:")):
            return r.continue_()
        blocked.append(r.request.url)
        return r.abort()
    page.route("**/*", route)
    page.goto(html.as_uri(), wait_until="load")
    return page, errors, blocked


@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("mode", ["scroll", "slides"])
def test_offline_a_vendored_vizzu_scene_draws_and_morphs(pw, offline_stories, mode, extras):
    page, errors, blocked = _open_offline(pw, offline_stories[True, mode, extras])
    if mode == "slides":
        page.wait_for_selector("[data-slide-controls]:not([hidden])", timeout=15000)
        page.keyboard.press("ArrowRight")                    # the scene's first frame
    else:                                                    # its top edge: the first step
        page.evaluate("document.getElementById('o-vizzu').scrollIntoView()")
    page.wait_for_function("(js) => { const r = eval(js)(); return !!r && r.colours >= 4; }",
                           arg=CANVAS_JS, timeout=20000)
    page.wait_for_timeout(1500)                              # let the first frame settle
    first = page.evaluate(CANVAS_JS)
    if mode == "slides":
        page.keyboard.press("ArrowRight")                    # its second frame
    else:
        page.evaluate("document.querySelectorAll('#o-vizzu .step')[1].scrollIntoView({block: 'center'})")
    page.wait_for_function("([js, was]) => { const r = eval(js)(); return !!r && r.hash !== was; }",
                           arg=[CANVAS_JS, first["hash"]], timeout=15000)
    assert page.locator('[data-mount="o-vizzu"] .scene__fallback').count() == 0
    assert page.evaluate("typeof window.Vizzu") == "function"
    # The chart libraries are all in the file. Only the web fonts are asked for.
    assert not [u for u in blocked if "fonts.googleapis" not in u and "fonts.gstatic" not in u], blocked
    assert not errors, errors
    page.close()


@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("mode", ["scroll", "slides"])
def test_offline_without_vizzu_the_description_stands_in_from_the_first_frame(
        pw, offline_stories, mode, extras):
    page, errors, blocked = _open_offline(pw, offline_stories[False, mode, extras])
    assert any("vizzu" in u for u in blocked), blocked
    if mode == "slides":
        page.wait_for_selector("[data-slide-controls]:not([hidden])", timeout=15000)
        page.keyboard.press("ArrowRight")                    # the scene's first frame
        assert page.locator(".is-current").first.get_attribute("id") == "o-vizzu"
    else:
        page.locator("#o-vizzu").scroll_into_view_if_needed()
    fallback = page.locator('[data-mount="o-vizzu"] .scene__fallback')
    # Well inside the 4 s the runtime waits for the library: the words are
    # already there, and visible.
    fallback.wait_for(state="visible", timeout=2500)
    assert "Bars by year and source" in fallback.inner_text()
    box = fallback.bounding_box()
    assert box and box["width"] > 100 and 0 <= box["y"] <= 800, box
    # Once the runtime gives up on the library, the words say why.
    page.wait_for_function(
        """() => document.querySelector('[data-mount="o-vizzu"] .scene__fallback')
                 .textContent.includes('needs an internet connection')""", timeout=8000)
    assert page.locator('[data-mount="o-vizzu"] .scene__fallback').count() == 1
    if mode == "slides":                                      # and on the second frame's slide too
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(200)
        assert page.locator(".is-current").first.get_attribute("id") == "o-vizzu"
        assert fallback.is_visible()
    # The chart after it never waited on Vizzu.
    if mode == "slides":
        page.keyboard.press("ArrowRight")
    else:
        page.locator("#o-line").scroll_into_view_if_needed()
    page.wait_for_selector('[data-mount="o-line"] svg path', state="attached", timeout=5000)
    assert not errors, errors
    page.close()


def test_online_a_vizzu_scene_shows_no_stand_in_text_before_the_chart(pw, offline_stories):
    """The description that stands in while Vizzu loads is held back for a
    moment, so a normal load never flashes text where the chart will be."""
    page = pw.new_page(viewport={"width": 1280, "height": 800})
    seen: list[str] = []
    page.expose_function("sawFallback", lambda t: seen.append(t))
    page.add_init_script("""new MutationObserver(() => {
      const f = document.querySelector('.scene__fallback');
      if (f && getComputedStyle(f).visibility === 'visible') window.sawFallback(f.textContent);
    }).observe(document, {childList: true, subtree: true, attributes: true});""")
    page.goto(offline_stories[True, "scroll", True].as_uri(), wait_until="load")
    page.locator("#o-vizzu").scroll_into_view_if_needed()
    page.wait_for_function("(js) => { const r = eval(js)(); return !!r && r.colours >= 4; }",
                           arg=CANVAS_JS, timeout=20000)
    assert seen == []
    assert page.locator(".scene__fallback").count() == 0
    page.close()



# ---- #86: a Vizzu axis with many periods, on a phone -------------------------
#
# Vizzu writes one label per category and turns them when they are tight.
# Thirteen years in a phone's plot still ran into each other. The runtime
# now skips a label that would touch the one before it, and the mount says
# how many it drew: data-axis-labels="7/13".

MANY_YEARS = [str(y) for y in range(2000, 2025, 2)]
MANY = [{"year": y, "source": s, "value": 100 + 9 * i + k * (i - 1) * 6}
        for k, y in enumerate(MANY_YEARS) for i, s in enumerate(("Solar", "Coal", "Gas"))]


def _many_scene(dataset):
    return {"id": "o-many", "kind": "vizzu", "dataset": dataset, "headline": "Year by year",
            "alt": "Bars by year and source.", "source_line": "Test data",
            "series": [{"name": "year", "type": "dimension"},
                       {"name": "source", "type": "dimension"},
                       {"name": "value", "type": "measure"}],
            "frames": [{"headline": "Stacked by year",
                        "config": {"channels": {"x": "year", "y": ["source", "value"],
                                                "color": "source"}, "geometry": "rectangle"}},
                       {"headline": "One line each",
                        "config": {"channels": {"x": "year", "y": "value", "color": "source"},
                                   "geometry": "line"}}]}


@pytest.fixture(scope="module")
def many_period_stories(tmp_path_factory):
    """{(periods, mode, extras): html}: a Vizzu scene with 13 periods, and
    the same scene with 2, in a file that carries Vizzu (so no network)."""
    out = {}
    for periods, rows in ((13, MANY), (2, LONG3)):
        for mode in ("scroll", "slides"):
            for extras in (True, False):
                story = {"meta": dict(META, mode=mode), "scenes": [_many_scene("rows")],
                         "datasets": {"rows": rows}}
                d = tmp_path_factory.mktemp(f"many-{periods}-{mode}-{extras}")
                res = build(story, d / "p", vendor=True, a11y_extras=extras, check_claims=False)
                lost = [w for w in res.bundle.warnings if "Vendor:" in w]
                if lost:
                    pytest.skip(f"vendoring needs the network at build time: {lost}")
                out[periods, mode, extras] = res.html
    return out


LABELS_JS = """() => {
  const said = document.querySelector('[data-mount="o-many"]').dataset.axisLabels || '';
  const m = said.match(/^(\\d+)\\/(\\d+)$/);
  return m ? [Number(m[1]), Number(m[2])] : null;
}"""


def _axis_labels(pw, html, mode, w, h=844):
    """[drawn, of] for the scene's first frame, then for its second."""
    page, errors, _ = _open_offline(pw, html, w=w, h=h)
    if mode == "slides":
        page.wait_for_selector("[data-slide-controls]:not([hidden])", timeout=15000)
        page.keyboard.press("ArrowRight")
    else:
        page.evaluate("document.getElementById('o-many').scrollIntoView()")
    page.wait_for_function(f"() => ({LABELS_JS})() !== null", timeout=20000)
    page.wait_for_timeout(1500)
    first = page.evaluate(LABELS_JS)
    if mode == "slides":
        page.keyboard.press("ArrowRight")
    else:
        page.evaluate("document.querySelectorAll('#o-many .step')[1].scrollIntoView({block: 'center'})")
    page.wait_for_timeout(2500)                              # the morph, then the last draw
    second = page.evaluate(LABELS_JS)
    assert not errors, errors
    page.close()
    return first, second


@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("mode", ["scroll", "slides"])
def test_on_a_phone_a_vizzu_axis_with_many_periods_drops_labels_that_would_touch(
        pw, many_period_stories, mode, extras):
    first, second = _axis_labels(pw, many_period_stories[13, mode, extras], mode, w=390)
    for drawn, of in (first, second):
        assert of == 13
        # Not all thirteen (they overlapped), and not so few the axis says nothing.
        assert 4 <= drawn <= 9, (first, second)


# Vizzu draws the labels in the order of their text, so months come as Apr,
# Aug, Dec: each was clear of the one drawn before it and sat on its real
# neighbours (#141). And the last period was labelled only by luck (#87).
MONTHS15 = [f"{m} {y}" for y in (2024, 2025) for m in (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")][:15]


@pytest.fixture(scope="module")
def monthly_stories(tmp_path_factory):
    rows = [{"year": m, "source": s, "value": 100 + 9 * i + k}
            for k, m in enumerate(MONTHS15) for i, s in enumerate(("Solar", "Coal"))]
    out = {}
    for mode in ("scroll", "slides"):
        for extras in (True, False):
            story = {"meta": dict(META, mode=mode), "scenes": [_many_scene("rows")],
                     "datasets": {"rows": rows}}
            res = build(story, tmp_path_factory.mktemp(f"months-{mode}-{extras}") / "p",
                        vendor=True, a11y_extras=extras, check_claims=False)
            if [w for w in res.bundle.warnings if "Vendor:" in w]:
                pytest.skip("vendoring needs the network at build time")
            out[mode, extras] = res.html
    return out


@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("w", [390, 768])
def test_month_labels_on_a_narrow_vizzu_axis_are_evenly_spaced_with_both_ends(
        pw, monthly_stories, mode, extras, w):
    page, errors, _ = _open_offline(pw, monthly_stories[mode, extras], w=w, h=900)
    if mode == "slides":
        page.wait_for_selector("[data-slide-controls]:not([hidden])", timeout=15000)
        page.keyboard.press("ArrowRight")
    else:
        page.evaluate("document.getElementById('o-many').scrollIntoView()")
    page.wait_for_function(f"() => ({LABELS_JS})() !== null", timeout=20000)
    page.wait_for_timeout(2000)
    shown = page.evaluate("document.querySelector('[data-mount=\"o-many\"]')"
                          ".dataset.axisShown").split("|")
    at = [MONTHS15.index(m) for m in shown]
    assert at == sorted(at) and at[0] == 0 and at[-1] == 14, shown
    steps = [b - a for a, b in zip(at, at[1:])]
    # Every nth month; only the step into the last one may differ.
    assert len(at) == 15 or (steps[0] >= 2 and len(set(steps[:-1])) == 1), shown
    assert not errors, errors
    page.close()


# ---- #140: a page with many points opens without freezing ----

def test_panels_with_hundreds_of_points_do_not_freeze_the_page(pw, tmp_path):
    import random
    r = random.Random(1)
    rows = [{"x": i, "series": f"Shop {k}", "y": r.randint(400, 1000)}
            for k in range(8) for i in range(260)]
    story = {"meta": META, "datasets": {"d": rows},
             "scenes": [{"id": "s-panels", "kind": "simple", "dataset": "d",
                         "headline": "Weekly", "alt": "Eight panels."}]}
    from dstory import recipe_js
    res = build(story, tmp_path / "p", vendor=True, check_claims=False,
                scenes={"s-panels": recipe_js("small-multiples", "s-panels")})
    page = pw.new_page(viewport={"width": 1280, "height": 800})
    page.add_init_script("window.__long = []; new PerformanceObserver(l => l.getEntries()"
                         ".forEach(e => __long.push(e.duration)))"
                         ".observe({type: 'longtask', buffered: true})")
    page.goto(res.html.resolve().as_uri())
    page.wait_for_function("() => document.querySelectorAll('.sm-end').length === 8",
                           timeout=60000)
    page.wait_for_timeout(3000)
    # Walking the drawn path took 7 s here, twice; the rows take a few ms.
    assert max(page.evaluate("__long"), default=0) < 2500
    page.close()


@pytest.mark.parametrize("mode", ["scroll", "slides"])
def test_where_there_is_room_every_vizzu_axis_label_is_drawn(pw, many_period_stories, mode):
    first, second = _axis_labels(pw, many_period_stories[13, mode, True], mode, w=1280, h=800)
    assert first == [13, 13] and second == [13, 13], (first, second)


@pytest.mark.parametrize("mode", ["scroll", "slides"])
def test_on_a_phone_a_vizzu_axis_with_two_periods_keeps_both_labels(pw, many_period_stories, mode):
    first, second = _axis_labels(pw, many_period_stories[2, mode, False], mode, w=390)
    assert first == [2, 2] and second == [2, 2], (first, second)


# ---- the page's small text can be read in every theme (WCAG 1.4.3) ----
#
# The byline, the scroll cue, the source line under a scene and the credits
# were set in --ink-faint, which is under 4.5:1 on the page background in
# seven of the eight bundled themes (2.4:1 in playful-pastel). An axe-core
# audit of a gallery story found it on 2026-12-19, building the side by side
# with Closeread; the vetter's own sample of page text covers the first
# paragraph, heading and commentary, and none of these.

CONTRAST_JS = r"""() => {
  const rgb = s => { const m = s.match(/[\d.]+/g).map(Number); return { c: m.slice(0, 3), a: m.length > 3 ? m[3] : 1 }; };
  const lum = c => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
  const behind = el => { for (let e = el; e; e = e.parentElement) {
    const b = rgb(getComputedStyle(e).backgroundColor); if (b.a > 0.99) return b.c; } return [255, 255, 255]; };
  const out = {};
  for (const sel of [".hero__author", ".hero__date", ".hero__scrollcue span", ".scene__source",
                     "#credits-author", "#credits-published"]) {
    const el = [...document.querySelectorAll(sel)].find(e => e.textContent.trim());
    if (!el) { out[sel] = null; continue; }
    const a = lum(rgb(getComputedStyle(el).color).c), b = lum(behind(el));
    out[sel] = Math.round((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05) * 100) / 100;
  }
  return out;
}"""
THEMES = ["brutalist", "data-fi", "editorial-noir", "minimal-light", "playful-pastel",
          "scientific-bright", "tech-glow", "warm-print"]


@pytest.mark.parametrize("theme", THEMES)
def test_the_small_text_of_every_theme_meets_wcag_aa(pw, tmp_path, theme):
    meta = {"title": "Small text", "theme": theme, "author": "A. Writer", "published": "2026-12-19",
            "sources": [{"name": "Test data"}]}
    story = {"meta": meta, "scenes": [SCENES[0], SCENES[5]], "datasets": {"line": LINE}}
    html = build(story, tmp_path / "p", scenes={k: JS[k] for k in ("s-simple", "s-custom")},
                 vendor=True, check_claims=False).html
    page, errors = _open(pw, html)
    got = page.evaluate(CONTRAST_JS)
    page.close()
    assert not errors, errors
    assert all(v is not None for v in got.values()), got       # every one of them is on the page
    low = {sel: v for sel, v in got.items() if v < 4.5}
    assert not low, f"{theme}: under 4.5:1 {low}"


# ---- a label is never faded to mute it (#90) ----
#
# With a highlight set, slope-chart, range-dots, bump-chart and dot-timeline
# drew the labels of the other series at 20% to 75% opacity: 1.3:1 to 4.0:1
# as a reader sees them. Only the lines and dots are muted now. Every label
# of every one of them is read here as seen: its colour blended with the
# background by its own opacity and that of everything it sits in.

SEEN_JS = r"""(sid) => {
  const rgb = s => { const m = s.match(/[\d.]+/g).map(Number); return { c: m.slice(0, 3), a: m.length > 3 ? m[3] : 1 }; };
  const lum = c => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
  const behind = el => { for (let e = el; e; e = e.parentElement) {
    const b = rgb(getComputedStyle(e).backgroundColor); if (b.a > 0.99) return b.c; } return [255, 255, 255]; };
  const mount = document.querySelector(`[data-mount="${sid}"]`), svg = mount.querySelector("svg");
  const bg = behind(svg.parentElement), labels = [];
  for (const t of svg.querySelectorAll("text")) {
    if (!t.textContent.trim()) continue;
    const cs = getComputedStyle(t), fill = rgb(cs.fill);
    let o = fill.a * +cs.fillOpacity;
    for (let e = t; e && e !== svg.parentElement; e = e.parentElement) o *= +getComputedStyle(e).opacity;
    const mix = fill.c.map((v, i) => v * o + bg[i] * (1 - o)), a = lum(mix), b = lum(bg);
    labels.push([Math.round((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05) * 100) / 100,
                 Math.round(o * 100) / 100, t.textContent.trim().slice(0, 24)]);
  }
  let muted = 0;
  for (const m of svg.querySelectorAll("line, path, circle, g")) {
    if (m.closest(".tick, .domain")) continue;
    if (+getComputedStyle(m).opacity < 0.95) muted++;
  }
  const strong = [...svg.querySelectorAll("text")].filter(t => t.textContent.trim()
    && +getComputedStyle(t).fontWeight >= 600).length;
  return { labels, muted, strong };
}"""
HL_SCENES = [
    {"id": "h-shift", "kind": "simple", "dataset": "shift", "headline": "Solar tripled",
     "alt": "Slopes.", "source_line": "Test data", "config": {"highlight": [LONGNAME]}},
    {"id": "h-dots", "kind": "simple", "dataset": "dots", "headline": "Dayton fell most",
     "alt": "Dots.", "source_line": "Test data", "config": {"highlight": ["Dayton"]}},
    {"id": "h-race", "kind": "simple", "dataset": "race", "headline": "Solar took the lead",
     "alt": "Ranks.", "source_line": "Test data", "config": {"highlight": [LONGNAME]}},
    {"id": "h-time", "kind": "simple", "dataset": "time", "headline": "Eight launches in a year",
     "alt": "Timeline.", "source_line": "Test data",
     "config": {"highlight": ["Event number 3 with a long-ish name"]}},
]
HL_JS = {"h-shift": recipe_js("slope-chart", "h-shift"), "h-dots": recipe_js("range-dots", "h-dots"),
         "h-race": recipe_js("bump-chart", "h-race"), "h-time": recipe_js("dot-timeline", "h-time")}
# How many labels each chart must show, so a chart that drew nothing cannot pass.
HL_LABELS = {"h-shift": 8, "h-dots": 18, "h-race": 8, "h-time": 16}


def _highlighted(tmp_path_factory, mode, extras, theme=None):
    meta = dict(META, mode=mode, **({"theme": theme} if theme else {}))
    story = {"meta": meta, "scenes": HL_SCENES, "datasets": LABEL_ROWS}
    d = tmp_path_factory.mktemp(f"hl-{mode}-{extras}-{theme}")
    return build(story, d / "p", scenes=HL_JS, vendor=True, a11y_extras=extras,
                 check_claims=False).html


def _labels_as_seen(pw, html, mode, w=1440, h=900):
    page = pw.new_page(viewport={"width": w, "height": h})
    page.goto(html.as_uri(), wait_until="load")
    for s in HL_SCENES:
        page.wait_for_selector(f"[data-mount='{s['id']}'] svg text", state="attached",
                               timeout=15000)
    got, ids = {}, {s["id"] for s in HL_SCENES}

    def read(sid):
        page.wait_for_timeout(1500)                  # every entrance has finished
        got[sid] = page.evaluate(SEEN_JS, sid)

    if mode == "slides":
        page.wait_for_selector("[data-slide-controls]:not([hidden])", timeout=15000)
        total = int(page.text_content("[data-slide-indicator]").split(" / ")[1])
        for _ in range(total):
            sid = page.locator(".is-current").first.get_attribute("id")
            if sid in ids:
                read(sid)
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(120)
    else:
        for s in HL_SCENES:
            page.locator(f"#{s['id']}").scroll_into_view_if_needed()
            read(s["id"])
    page.close()
    assert set(got) == ids, set(got)
    return got


def _assert_every_label_can_be_read(got, where):
    for sid, seen in got.items():
        labels = seen["labels"]
        assert len(labels) >= HL_LABELS[sid], (where, sid, len(labels))
        faded = [x for x in labels if x[1] < 0.95]
        assert not faded, f"{where} {sid}: labels drawn under full opacity {faded[:4]}"
        low = [x for x in labels if x[0] < 4.5]
        assert not low, f"{where} {sid}: labels under 4.5:1 as seen {low[:4]}"
        # The highlight is still told apart: its label is the heavier one, and
        # (except on the timeline, which uses colour and size) the marks of
        # the others are the ones that are muted.
        assert 1 <= seen["strong"] < len(labels), (where, sid, seen["strong"])
        if sid != "h-time":
            assert seen["muted"] >= 1, (where, sid)


@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
def test_a_highlight_never_fades_the_other_labels(pw, tmp_path_factory, mode, extras):
    html = _highlighted(tmp_path_factory, mode, extras)
    _assert_every_label_can_be_read(_labels_as_seen(pw, html, mode), f"{mode}/{extras}")


@pytest.mark.parametrize("theme", THEMES)
def test_the_other_labels_can_be_read_in_every_theme(pw, tmp_path_factory, theme):
    html = _highlighted(tmp_path_factory, "scroll", True, theme)
    _assert_every_label_can_be_read(_labels_as_seen(pw, html, "scroll"), theme)


def test_a_phone_reads_the_other_labels_too(pw, tmp_path_factory):
    html = _highlighted(tmp_path_factory, "scroll", True)
    got = _labels_as_seen(pw, html, "scroll", 390, 844)
    for sid, seen in got.items():
        bad = [x for x in seen["labels"] if x[1] < 0.95 or x[0] < 4.5]
        assert not bad, (sid, bad[:4])


# ---------- a label cut to keep its gap is not "shortened although it fits" (#93) ----------
#
# bar-steps at a tablet width draws its chart 273 px wide and puts eight
# country names on two rows. "Germany" would sit 5.6 px from "Brazil", under
# the 6 px the recipe keeps between labels, so the recipe cuts it. The vetter
# counted anything short of an overlap as fitting, and noted the cut with
# advice to copy the recipe again. The combination: bar-steps x a 768 px
# screen x both modes x a11y extras.

COUNTRY_ROWS = [{"country": c, "t": v} for c, v in (
    ("United States", 14.3), ("China", 8.6), ("Japan", 7.9), ("Germany", 7.0),
    ("United Kingdom", 4.5), ("Brazil", 2.3), ("India", 2.1), ("Nigeria", 0.5))]
COUNTRY_SCENE = {"id": "g-rank", "kind": "scrolly", "headline": "Eight countries",
                 "alt": "Bar chart of eight countries.", "dataset": "rank",
                 "config": {"label": "country", "y": "t"},
                 "steps": [{"headline": "China", "commentary": "Second of eight.", "state": "China"},
                           {"headline": "Nigeria", "commentary": "Last of eight.", "state": "Nigeria"}]}

CUT_LABELS_JS = r"""(sid) => {
  const g = document.querySelector(`[data-mount="${sid}"]`);
  const cats = [...g.querySelectorAll('svg text.cat')];
  const root = cats[0].ownerSVGElement;
  const svg = root.getBoundingClientRect(), k = root.getScreenCTM().a;   // px per drawing unit
  // Where a label would be drawn with its whole name.
  const whole = t => {
    const title = t.querySelector('title');
    if (!title) return t.getBoundingClientRect();
    const probe = t.cloneNode(false);
    probe.textContent = title.textContent;
    probe.setAttribute('visibility', 'hidden');
    t.parentNode.insertBefore(probe, t.nextSibling);
    const r = probe.getBoundingClientRect();
    probe.remove();
    return r;
  };
  const out = [];
  for (const t of cats) {
    const title = t.querySelector('title');
    if (!title) continue;
    const r = whole(t);
    // With every name written out: how close this one would come to another
    // on its row, and how far inside the drawing it would stay (negative).
    let gap = Infinity;
    for (const o of cats) {
      if (o === t) continue;
      const b = whole(o);
      if (Math.abs(b.top - r.top) > 4) continue;
      gap = Math.min(gap, Math.max(b.left - r.right, r.left - b.right));
    }
    out.push({ full: title.textContent, gap: Math.round(gap / k * 10) / 10,
               outside: Math.round(Math.max(svg.left - r.left, r.right - svg.right) / k * 10) / 10 });
  }
  return { cut: out, all: cats.length };
}"""


@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("w,h", [(768, 1024), (390, 844), (1440, 900)])
def test_a_label_cut_to_keep_its_gap_is_not_reported(pw, tmp_path_factory, mode, extras, w, h):
    from dstory.vet import SHORTENED_AUDIT_JS, TEXT_OVERLAP_AUDIT_JS
    story = {"meta": dict(META, mode=mode), "scenes": [COUNTRY_SCENE],
             "datasets": {"rank": COUNTRY_ROWS}}
    d = tmp_path_factory.mktemp(f"rank-{mode}-{extras}-{w}")
    html = build(story, d / "p", scenes={"g-rank": recipe_js("bar-steps", "g-rank")},
                 vendor=True, a11y_extras=extras, check_claims=False).html
    page = pw.new_page(viewport={"width": w, "height": h})
    page.goto(html.as_uri(), wait_until="load")
    page.wait_for_selector("[data-mount='g-rank'] svg text.cat", state="attached", timeout=15000)
    page.evaluate("document.fonts && document.fonts.ready")
    if mode == "slides":
        page.wait_for_selector("[data-slide-controls]:not([hidden])", timeout=15000)
        total = int(page.text_content("[data-slide-indicator]").split(" / ")[1])
        for _ in range(total):
            if page.locator(".is-current").first.get_attribute("id") == "g-rank":
                break
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(120)
        assert page.locator(".is-current").first.get_attribute("id") == "g-rank"
    else:
        page.locator("#g-rank").scroll_into_view_if_needed()
    page.wait_for_timeout(1500)
    assert page.locator("[data-mount='g-rank'] svg").first.bounding_box()["width"] > 100
    short = [x for x in page.evaluate(SHORTENED_AUDIT_JS) if x[0] == "g-rank"]
    overlap = [x for x in page.evaluate(TEXT_OVERLAP_AUDIT_JS) if x[0] == "g-rank"]
    got = page.evaluate(CUT_LABELS_JS, "g-rank")
    page.close()
    where = f"{mode}/{extras}/{w}"
    assert got["all"] == 8, (where, got)
    assert not overlap, (where, overlap)
    # The vetter says nothing: every cut here was needed.
    assert not short, (where, short, got)
    # And it was: with every name written out, each cut one would come within
    # the recipe's 6 units (measured: under 7) of the next name on its row,
    # or within 3 of the edge of the drawing.
    for c in got["cut"]:
        assert c["gap"] < 7 or c["outside"] > -3, (where, c)
    if w == 768 and mode == "scroll":
        # The combination that broke: these two are cut, by half a pixel.
        assert {"Germany", "Nigeria"} <= {c["full"] for c in got["cut"]}, (where, got)
    if w == 1440:
        assert not got["cut"], (where, got)


# ---------- a Vizzu scene with nothing to draw is refused, not shipped blank (#101) ----------
#
# A kind "vizzu" scene with no frames, no series or no dataset built in both
# modes, with and without the a11y extras, passed the static vet, and showed
# an empty box (a console error was the only sign). The combination: vizzu x
# both modes x a11y extras x each missing part. Nothing is written for any of
# them now; the same scene with all three parts is drawn (checked above).

BLANK_VIZZU = {"id": "v-blank", "kind": "vizzu", "dataset": "m", "alt": "Bars by month.",
               "headline": "By month",
               "series": [{"name": "month", "type": "dimension"},
                          {"name": "value", "type": "measure"}],
               "frames": [{"headline": "Up", "config": {"channels": {"x": "month", "y": "value"}}}]}


@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("missing", ["frames", "series", "dataset"])
def test_a_vizzu_scene_with_nothing_to_draw_is_never_written(tmp_path, mode, extras, missing):
    scene = {k: v for k, v in BLANK_VIZZU.items() if k != missing}
    story = {"meta": dict(META, mode=mode), "scenes": [scene],
             "datasets": {"m": [{"month": "Jan", "value": 1}, {"month": "Feb", "value": 2}]}}
    with pytest.raises(ValueError, match=f"is kind 'vizzu' and has no {missing}"):
        build(story, tmp_path / "p", a11y_extras=extras, check_claims=False)
    assert not (tmp_path / "p" / "dist" / "story.html").exists()
    # With the part put back, the same story builds.
    story["scenes"] = [dict(BLANK_VIZZU)]
    assert build(story, tmp_path / "q", a11y_extras=extras, check_claims=False).html.exists()


# ---------- focus scenes (#79): a camera over a picture, every mode x a11y extras ----------
#
# A focus scene holds one picture still beside its steps and moves a camera
# over it. In every mode and extras setting, at desktop and phone widths:
# each step puts the camera where it says (the part it zooms to inside the
# frame, the picture still covering the frame), lights what it highlights and
# dims the rest, and the scene after it lays out as usual. In slides each
# step is a slide. Under reduced motion the camera cuts. The scene names a
# dataset, so its Listen and Data controls must take a real click (#54 again:
# the sticky picture covered them until "focus" joined the sticky kinds).

FOCUS_FILE = str(Path(__file__).parent / "fixtures" / "focus-sample.svg")
FOCUS_SCENES = [
    {"id": "z-focus", "kind": "focus", "dataset": "bars", "headline": "A camera over a picture",
     "commentary": "It moves as you read.", "figure": FOCUS_FILE,
     "alt": "Two lines: one falls, one rises.", "source_line": "Test data",
     "steps": [
         {"headline": "The fall starts high", "zoom_to": "#peak", "highlight": "#fall"},
         {"headline": "The lower right corner", "zoom_to": [0.5, 0.5, 1.0, 1.0],
          "highlight": [0.6, 0.55, 0.7, 0.65]},
         {"headline": "Over to the left", "pan_to": [0.25, 0.75]},
         {"headline": "The whole picture", "scale": 1, "highlight": [".dot", "#rise"]},
     ]},
    {"id": "z-after", "kind": "simple", "dataset": "line", "headline": "The scene after it",
     "alt": "Line rising from 5 to 15.", "source_line": "Test data"},
]
FOCUS_JS = {"z-after": recipe_js("line-reveal", "z-after")}
# What each step shows: the camera's scale, how many SVG parts are lit, and
# whether a box is drawn. Step 1 fits #peak (80 x 40 of 400 x 300): 0.8 / 0.2.
FOCUS_EXPECT = [(4.0, 1, False), (1.6, 0, True), (1.6, 0, False), (1.0, 3, False)]
FOCUS_SEEN_JS = """sid => {
  const sec = document.getElementById(sid);
  const frame = sec.querySelector('.focus__frame').getBoundingClientRect();
  const stage = sec.querySelector('.focus__stage');
  const st = stage.getBoundingClientRect();
  const peak = document.getElementById('fig-' + sid + '-peak').getBoundingClientRect();
  const inFrame = (r) => {
    const w = Math.max(0, Math.min(r.right, frame.right) - Math.max(r.left, frame.left));
    const h = Math.max(0, Math.min(r.bottom, frame.bottom) - Math.max(r.top, frame.top));
    return w * h / Math.max(r.width * r.height, 1e-6);
  };
  const box = stage.querySelector('.focus__box:not([hidden])');
  const op = (id) => +getComputedStyle(document.getElementById('fig-' + sid + '-' + id)).opacity;
  return { step: +sec.dataset.focusStep,
           scale: +stage.style.getPropertyValue('--focus-s'),
           lit: stage.querySelectorAll('.is-focus-hl').length, box: !!box,
           peakInFrame: inFrame(peak),
           covers: st.left <= frame.left + 1 && st.top <= frame.top + 1
                   && st.right >= frame.right - 1 && st.bottom >= frame.bottom - 1,
           big: frame.width > 160 && frame.height > 100,
           across: frame.left >= -1 && frame.right <= innerWidth + 1,
           down: frame.top >= -1 && frame.bottom <= innerHeight + 1,
           fall: op('fall'), rise: op('rise'),
           text: Math.min(...[...stage.querySelectorAll('text')].map(t => +getComputedStyle(t).opacity)),
           duration: getComputedStyle(stage).transitionDuration };
}"""


@pytest.fixture(scope="module")
def focus_stories(tmp_path_factory):
    out = {}
    for mode in ("scroll", "slides"):
        for extras in (True, False):
            story = {"meta": dict(META, mode=mode), "scenes": FOCUS_SCENES,
                     "datasets": {"bars": BARS, "line": LINE}}
            d = tmp_path_factory.mktemp(f"z-{mode}-{extras}")
            out[mode, extras] = build(story, d / "p", scenes=FOCUS_JS, vendor=True,
                                      a11y_extras=extras, check_claims=False).html
    return out


def _open_focus(pw, html, w, h, reduced=False):
    ctx = pw.new_context(viewport={"width": w, "height": h},
                         reduced_motion="reduce" if reduced else "no-preference")
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(("file:", "data:"))
               else r.abort())
    page.goto(html.as_uri(), wait_until="load")
    page.wait_for_selector("#z-after svg path", state="attached", timeout=15000)
    page.wait_for_timeout(300)
    return ctx, page, errors


def _check_step(got, i, where):
    scale, lit, box = FOCUS_EXPECT[i]
    assert got["step"] == i, (where, got)
    assert abs(got["scale"] - scale) < 0.05 and got["lit"] == lit and got["box"] == box, (where, got)
    assert got["covers"] and got["big"] and got["across"], (where, got)
    if i == 0:
        assert got["peakInFrame"] > 0.95, (where, got)               # the part it zooms to
        assert got["fall"] == 1 and got["rise"] < 0.3, (where, got)  # lit, and dimmed
    assert got["text"] == 1, (where, got)                            # text is never dimmed


@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("w,h", [(1280, 800), (390, 844)])
def test_scroll_the_focus_camera_follows_each_step(pw, focus_stories, extras, w, h):
    ctx, page, errors = _open_focus(pw, focus_stories["scroll", extras], w, h)
    sec = page.locator("#z-focus")
    sec.scroll_into_view_if_needed()
    assert "A camera over a picture" in sec.inner_text()
    steps = page.locator("#z-focus .step")
    assert steps.count() == 4
    for i in range(4):
        steps.nth(i).evaluate("s => s.scrollIntoView({block: 'center'})")
        page.wait_for_timeout(1100)                    # the camera glides for 0.9 s
        got = page.evaluate(FOCUS_SEEN_JS, "z-focus")
        assert got["duration"] == "0.9s", got
        _check_step(got, i, (w, extras))
    # Back up past the first step: the whole picture again.
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(1100)
    got = page.evaluate(FOCUS_SEEN_JS, "z-focus")
    assert got["step"] == -1 and got["scale"] == 1 and got["lit"] == 0, got
    page.locator("#z-after").scroll_into_view_if_needed()
    assert page.locator("#z-after svg path").count() > 0
    assert page.evaluate("document.documentElement.scrollWidth") <= w
    assert not errors, errors
    ctx.close()


@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("w,h", [(1280, 720), (390, 844)])
def test_slides_each_focus_step_is_a_slide_inside_the_screen(pw, focus_stories, extras, w, h):
    """Under reduced motion, so the camera is where it ends at once: this
    also checks that reduced motion cuts instead of gliding."""
    ctx, page, errors = _open_focus(pw, focus_stories["slides", extras], w, h, reduced=True)
    page.wait_for_selector("[data-slide-controls]:not([hidden])", timeout=15000)
    total = int(page.text_content("[data-slide-indicator]").split(" / ")[1])
    seen = []
    for _ in range(total):
        sid = page.locator(".is-current").first.get_attribute("id")
        if sid == "z-focus":
            page.wait_for_timeout(60)
            got = page.evaluate(FOCUS_SEEN_JS, "z-focus")
            assert got["duration"] == "0s", got
            if got["step"] >= 0:
                _check_step(got, got["step"], (w, extras, "slides"))
                assert got["down"], got
                seen.append(got["step"])
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(120)
    assert seen == [0, 1, 2, 3], seen
    assert page.text_content("[data-slide-indicator]") == f"{total} / {total}"
    assert not errors, errors
    ctx.close()


@pytest.mark.parametrize("w,h", [(1440, 900), (768, 1024), (390, 844)])
def test_listen_and_data_take_a_real_click_on_a_focus_scene(pw, focus_stories, w, h):
    page = pw.new_page(viewport={"width": w, "height": h})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(focus_stories["scroll", True].as_uri(), wait_until="load")
    summary = '[data-scene-tools="z-focus"] .scene-data > summary'
    page.wait_for_selector(summary, state="attached", timeout=15000)
    page.mouse.click(*_settle_at(page, summary))
    assert page.locator('[data-scene-tools="z-focus"] details.scene-data').evaluate("d => d.open"), w
    listen = '[data-listen="z-focus"]'
    page.mouse.click(*_settle_at(page, listen))
    assert page.locator(listen).get_attribute("aria-pressed") == "true", w
    assert not errors, errors
    page.close()


# ---------- long names, real shares and tied bars, as the reader sees them (#107, #110, #113) ----------
#
# range-dots gave row names a fixed 150 units on a desktop drawing, and the
# slope and bump charts measured names with an estimate 5% wider than the
# font, so "Mining and Extraction" was cut beside a chart with room to spare.
# The waffle legend printed each category's cell count as its percentage
# (34% and 33% for two equal shares). bar-steps lit one bar of a tie. The
# combination: each scene x both modes x a11y extras, on a desktop and a phone.

INDUSTRIES = [("Construction", 745, 2440), ("Manufacturing", 734, 1814),
              ("Wholesale and Retail Trade", 1000, 2071), ("Finance", 228, 708),
              ("Education and Health", 353, 1200), ("Leisure and hospitality", 782, 1597),
              ("Government", 430, 880), ("Mining and Extraction", 19, 79)]
NAMES_SCENES = [
    {"id": "n-dots", "kind": "simple", "dataset": "dots", "headline": "Every industry rose",
     "alt": "Dot chart of eight industries.",
     "config": {"label": "industry", "start": "start", "end": "end", "start_label": "2000",
                "end_label": "2010", "highlight": ["Mining and Extraction"], "sort": "pct"}},
    {"id": "n-slope", "kind": "simple", "dataset": "slope", "headline": "Six industries",
     "alt": "Slope chart of six industries.",
     "config": {"label": "industry", "start": "start", "end": "end", "start_label": "2000",
                "end_label": "2010"}},
    {"id": "n-mix", "kind": "simple", "dataset": "mix", "headline": "Two answers tie",
     "alt": "Waffle of three answers.", "config": {"label": "answer", "value": "share"}},
    {"id": "n-rank", "kind": "scrolly", "dataset": "rank", "headline": "North and South lead",
     "alt": "Bars of four regions.", "config": {"label": "region", "y": "sales"},
     "steps": [{"headline": "North and South tie for first", "state": ["North", "South"]},
               {"headline": "East and West tie for last", "state": ["East", "West"]}]},
]
NAMES_DATA = {
    "dots": [{"industry": n, "start": a, "end": b} for n, a, b in INDUSTRIES],
    "slope": [{"industry": n, "start": a, "end": b} for n, a, b in INDUSTRIES[:6]],
    "mix": [{"answer": "No", "share": 33.4}, {"answer": "Yes", "share": 33.4},
            {"answer": "Unsure", "share": 33.2}],
    "rank": [{"region": r, "sales": v} for r, v in
             (("North", 500), ("South", 500), ("East", 200), ("West", 200))],
}
NAMES_JS = {"n-dots": recipe_js("range-dots", "n-dots"), "n-slope": recipe_js("slope-chart", "n-slope"),
            "n-mix": recipe_js("waffle", "n-mix"), "n-rank": recipe_js("bar-steps", "n-rank")}


@pytest.fixture(scope="module")
def names_stories(tmp_path_factory):
    out = {}
    for mode in ("scroll", "slides"):
        for extras in (True, False):
            story = {"meta": dict(META, mode=mode), "scenes": NAMES_SCENES, "datasets": NAMES_DATA}
            d = tmp_path_factory.mktemp(f"names-{mode}-{extras}")
            out[mode, extras] = build(story, d / "p", scenes=NAMES_JS, vendor=True,
                                      a11y_extras=extras, check_claims=False).html
    return out


def _show_scene(page, mode, sid, step=0):
    if mode == "slides":
        page.wait_for_selector("[data-slide-controls]:not([hidden])", timeout=15000)
        total = int(page.text_content("[data-slide-indicator]").split(" / ")[1])
        seen = 0
        for _ in range(total):
            cur = page.locator(".is-current").first
            if cur.get_attribute("id") == sid or sid in (cur.get_attribute("data-scene") or ""):
                if seen == step:
                    break
                seen += 1
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(150)
    else:
        sec = page.locator(f"#{sid}")
        sec.scroll_into_view_if_needed()
        steps = page.locator(f"#{sid} .step")
        if steps.count():
            steps.nth(step).scroll_into_view_if_needed()
    page.wait_for_timeout(1500)


@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("w,h", [(1440, 900), (390, 844)])
def test_long_names_and_real_shares_as_seen(pw, names_stories, mode, extras, w, h):
    from dstory.vet import SHORTENED_AUDIT_JS
    page = pw.new_page(viewport={"width": w, "height": h})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(names_stories[mode, extras].as_uri(), wait_until="load")
    page.evaluate("document.fonts && document.fonts.ready")
    where = f"{mode}/{extras}/{w}"
    for sid in ("n-dots", "n-slope"):
        _show_scene(page, mode, sid)
        page.wait_for_selector(f"[data-mount='{sid}'] svg text", state="attached", timeout=15000)
        texts = page.evaluate(f"[...document.querySelectorAll(\"[data-mount='{sid}'] svg text\")]"
                              ".map(t => [...t.childNodes].filter(n => n.nodeType === 3)"
                              ".map(n => n.data).join(''))")
        short = [x for x in page.evaluate(SHORTENED_AUDIT_JS) if x[0] == sid]
        assert not short, (where, sid, short)
        if w == 1440:
            # The combination that broke: a desktop drawing cut these names.
            assert not [t for t in texts if "…" in t], (where, sid, texts)
            joined = " | ".join(texts)
            assert "Mining and Extraction" in joined or sid == "n-slope", (where, joined)
            assert "Wholesale and Retail Trade" in joined, (where, joined)
    if w == 1440 and mode == "scroll":
        # Sorted by percent change: Mining (+316%) first, Leisure (+104%) last.
        order = page.evaluate("[...document.querySelectorAll(\"[data-mount='n-dots'] g.row\")]"
                              ".map(g => g.querySelector('text').textContent)")
        assert order[0] == "Mining and Extraction" and order[-1] == "Leisure and hospitality", order
    _show_scene(page, mode, "n-mix")
    page.wait_for_selector("[data-mount='n-mix'] g.item", state="attached", timeout=15000)
    legend = page.evaluate("[...document.querySelectorAll(\"[data-mount='n-mix'] g.item text\")]"
                           ".map(t => t.textContent)")
    assert legend == ["No — 33.4%", "Yes — 33.4%", "Unsure — 33.2%"], (where, legend)
    _show_scene(page, mode, "n-rank", step=0)
    page.wait_for_selector("[data-mount='n-rank'] rect.bar", state="attached", timeout=15000)
    page.wait_for_timeout(600)
    lit = page.evaluate("""(() => {
      const accent = (() => { const p = document.createElement('i'); p.style.color = 'var(--accent)';
        document.body.append(p); const c = getComputedStyle(p).color; p.remove(); return c; })();
      return [...document.querySelectorAll("[data-mount='n-rank'] rect.bar")]
        .map(r => getComputedStyle(r).fill === accent);
    })()""")
    assert lit == [True, True, False, False], (where, lit)
    assert page.evaluate("document.documentElement.scrollWidth") <= w + 1, where
    page.close()
    assert not errors, (where, errors)


# ---- a chart drawn at a fixed pixel width (#112) ----------------------------
# The most common habit in D3 examples: width 900. On a phone it runs off the
# screen and the page scrolls sideways; the vetter must say so, in both modes,
# with and without the a11y extras. The same chart inside an overflow-x: auto
# box is a choice and is not flagged, and no recipe ever is.

WIDE_JS = """STORY.register("%s", (mount, data, scene) => {
  const r = data.datasets.d, x = d3.scaleBand(r.map(d => d.m), [40, 880]).padding(.2),
        y = d3.scaleLinear([0, d3.max(r, d => d.v)], [360, 20]);
  const host = %s;
  const svg = d3.select(host).append("svg").attr("width", 900).attr("height", 400);
  svg.selectAll("rect").data(r).join("rect").attr("x", d => x(d.m)).attr("y", d => y(d.v))
     .attr("width", x.bandwidth()).attr("height", d => 360 - y(d.v)).attr("fill", "var(--accent)");
  return null;
});"""
WIDE_SCENE_JS = {
    "w-fixed": WIDE_JS % ("w-fixed", "mount"),
    "w-boxed": WIDE_JS % ("w-boxed", 'd3.select(mount).append("div").style("overflow-x", "auto").node()'),
    "w-nested": WIDE_JS % ("w-nested", 'd3.select(mount).append("div").node()'),
    "w-bars": recipe_js("bar-steps", "w-bars"),
}
WIDE_ROWS = [{"m": m, "v": v} for m, v in zip("Jan Feb Mar Apr May Jun Jul Aug".split(),
                                               [3, 5, 4, 7, 8, 6, 9, 12])]
WIDE_SCENES = [
    {"id": "w-fixed", "kind": "simple", "dataset": "d", "headline": "August was the best month",
     "alt": "Bars by month.", "source_line": "Test data"},
    {"id": "w-boxed", "kind": "simple", "dataset": "d", "headline": "The same, in a box that scrolls",
     "alt": "Bars by month.", "source_line": "Test data"},
    {"id": "w-nested", "kind": "simple", "dataset": "d", "headline": "The same, one box down",
     "alt": "Bars by month.", "source_line": "Test data"},
    {"id": "w-bars", "kind": "scrolly", "dataset": "bars", "headline": "Coal alone shrank",
     "alt": "Bars: Solar 31, Wind 18, Coal -12.", "source_line": "Test data",
     "config": {"label": "label", "y": "value"},
     "steps": [{"headline": "Solar grew most."}, {"headline": "Coal fell."}]},
]


@pytest.fixture(scope="module")
def wide_stories(tmp_path_factory):
    out = {}
    for mode in ("scroll", "slides"):
        for extras in (True, False):
            story = {"meta": dict(META, mode=mode), "scenes": WIDE_SCENES,
                     "datasets": {"d": WIDE_ROWS, "bars": BARS}}
            d = tmp_path_factory.mktemp(f"wide-{mode}-{extras}")
            out[mode, extras] = build(story, d / "p", scenes=WIDE_SCENE_JS, vendor=True,
                                      a11y_extras=extras, check_claims=False).html
    return out


@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("w,h", [(1440, 900), (768, 1024), (390, 844)])
def test_a_fixed_width_chart_is_flagged_where_it_runs_off(pw, wide_stories, mode, extras, w, h):
    from dstory.vet import WIDE_AUDIT_JS
    page = pw.new_page(viewport={"width": w, "height": h})
    page.goto(wide_stories[mode, extras].as_uri(), wait_until="load")
    found = {}
    for sid in ("w-fixed", "w-boxed", "w-nested", "w-bars"):
        _show_scene(page, mode, sid)
        page.wait_for_selector(f"[data-mount='{sid}'] svg rect", state="attached", timeout=15000)
        found.update({x[0]: x for x in page.evaluate(WIDE_AUDIT_JS) if x[0] == sid})
    where = f"{mode}/{extras}/{w}"
    if mode == "scroll":
        # Below 900 px the page scrolls sideways, whether or not the <svg> is
        # one box down.
        want = {"w-fixed", "w-nested"} if w < 900 else set()
        assert set(found) == want, (where, found)
        for sid in want:
            assert found[sid][1:3] == ["svg", 900] and found[sid][4] == "page", (where, found)
    else:
        # A slide fits an <svg> drawn straight into a simple scene (story.css);
        # one box down it does not, and the slide's frame cuts it.
        assert "w-fixed" not in found and "w-boxed" not in found and "w-bars" not in found, (where, found)
        room = page.evaluate("document.querySelector(\"[data-mount='w-nested']\").clientWidth")
        if room < 900:
            assert found["w-nested"][4] == "frame" and found["w-nested"][3] > 0, (where, found)
        else:
            assert "w-nested" not in found, (where, room, found)
        if w < 900:
            assert room < 900, (where, room)
    page.close()


def test_vet_fails_a_chart_wider_than_the_screen_and_says_how_to_fix_it(tmp_path):
    """#112: the repro from the issue fails "Renders correctly" at 768 and 390,
    naming the scene, and the same chart in an overflow-x: auto box passes."""
    pytest.importorskip("playwright.sync_api")
    from dstory.vet import browser_available, vet
    ok, why = browser_available()
    if not ok:
        pytest.skip(why)
    story = {"meta": dict(META, mode="scroll"), "scenes": WIDE_SCENES[:2], "datasets": {"d": WIDE_ROWS}}
    res = build(story, tmp_path / "p", scenes={k: WIDE_SCENE_JS[k] for k in ("w-fixed", "w-boxed")},
                vendor=True, check_claims=False)
    rep = vet(res.html, data=tmp_path / "p" / "data.json")
    renders = next(d for d in rep.dimensions if d.name.startswith("Renders"))
    wide = [i for i in renders.issues if "out of sight" in i]
    assert [i.split(":")[0] for i in wide] == ["viewport 768x1024", "viewport 390x844"], renders.issues
    assert all("'w-fixed'" in i and "900 px wide" in i and "scrolls sideways" in i
               and "overflow-x: auto" in i for i in wide), wide
    assert not any("w-boxed" in i for i in renders.issues), renders.issues


# ---- month names and other labels on a time axis (#116) ---------------------
# `dstory draft` ranked "Jan", "Feb", "Mar" as categories and drew a rising
# year as falling bars. Month names are now a time axis: line-reveal and
# small-multiples take "parse": null and draw the names in row order. The
# combination: both recipes x both modes x a11y extras x three widths. The
# axis shows as many names as fit, always the last one, and none overlap.

MONTH_NAMES = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
LABEL_AXIS_SCENES = [
    {"id": "m-line", "kind": "simple", "dataset": "year", "headline": "Groceries rose all year",
     "alt": "Line chart of groceries by month, Jan to Dec.", "source_line": "Test data",
     "config": {"x": "month", "y": "groceries", "parse": None},
     "annotation": {"x": "Jun", "y": 470, "text": "High"}},
    {"id": "m-panels", "kind": "simple", "dataset": "regions", "headline": "Every region rose",
     "alt": "One panel per region, Jan to Dec.", "source_line": "Test data",
     "config": {"x": "month", "series": "region", "y": "rate", "parse": None}},
    {"id": "m-num", "kind": "simple", "dataset": "weeks", "headline": "Signups by week number",
     "alt": "Line chart of signups by week number.", "source_line": "Test data",
     "config": {"x": "week", "y": "signups", "parse": None}},
]
LABEL_AXIS_DATA = {
    "year": [{"month": m, "groceries": 400 + 9 * i + (70 if m == "Jun" else 0)}
             for i, m in enumerate(MONTH_NAMES)],
    "regions": [{"month": m, "region": r, "rate": round(3 + j * 0.4 + 0.1 * i, 2)}
                for i, m in enumerate(MONTH_NAMES)
                for j, r in enumerate(["North", "South", "East", "West", "Central"])],
    "weeks": [{"week": i, "signups": 100 + 7 * i} for i in range(1, 21)],
}
LABEL_AXIS_JS = {"m-line": recipe_js("line-reveal", "m-line"),
                 "m-panels": recipe_js("small-multiples", "m-panels"),
                 "m-num": recipe_js("line-reveal", "m-num")}


@pytest.fixture(scope="module")
def label_axis_stories(tmp_path_factory):
    out = {}
    for mode in ("scroll", "slides"):
        for extras in (True, False):
            story = {"meta": dict(META, mode=mode), "scenes": LABEL_AXIS_SCENES,
                     "datasets": LABEL_AXIS_DATA}
            d = tmp_path_factory.mktemp(f"labels-{mode}-{extras}")
            out[mode, extras] = build(story, d / "p", scenes=LABEL_AXIS_JS, vendor=True,
                                      a11y_extras=extras, check_claims=False).html
    return out


# The bottom axis: its group is moved down, translate(0,h); the y axis is not.
X_TICKS = """[...document.querySelectorAll(`[data-mount='${sid}'] svg .tick`)]
  .filter(t => t.parentElement.matches('g[transform^="translate(0,"]'))"""
AXIS_TICKS_JS = "sid => " + X_TICKS + """
  .map(t => { const r = t.querySelector('text').getBoundingClientRect();
              return [t.textContent, r.left, r.right]; })"""


@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("w,h", [(1440, 900), (768, 1024), (390, 844)])
def test_month_names_are_a_time_axis_as_seen(pw, label_axis_stories, mode, extras, w, h):
    page = pw.new_page(viewport={"width": w, "height": h})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: m.type == "warning" and errors.append(m.text))
    page.goto(label_axis_stories[mode, extras].as_uri(), wait_until="load")
    page.evaluate("document.fonts && document.fonts.ready")
    where = f"{mode}/{extras}/{w}"

    _show_scene(page, mode, "m-line")
    page.wait_for_selector("[data-mount='m-line'] svg path", state="attached", timeout=15000)
    ticks = page.evaluate(AXIS_TICKS_JS, "m-line")
    names = [t[0] for t in ticks]
    # Month names, in month order, ending with the last one.
    assert names and names[-1] == "Dec", (where, names)
    assert names == [m for m in MONTH_NAMES if m in names], (where, names)
    if w >= 768:
        assert len(names) >= 6, (where, names)
    for (a, _, ar), (b, bl, _) in zip(ticks, ticks[1:]):
        assert ar <= bl, (where, a, b, ticks)
    line = page.evaluate("""(() => {
      const m = document.querySelector("[data-mount='m-line']");
      const p = [...m.querySelectorAll('svg path')].find(p => p.getAttribute('stroke') === 'var(--accent)');
      const c = m.querySelector('svg circle');
      return [p.getAttribute('d'), p.getBoundingClientRect().width, c && +c.getAttribute('cx')];
    })()""")
    assert "NaN" not in line[0] and line[1] > 100, (where, line)
    # The annotation sits at Jun: 5 of 11 steps along the line.
    lo, hi = page.evaluate("sid => { const xs = " + X_TICKS + """
        .map(t => +t.getAttribute('transform').match(/translate\\(([-\\d.]+)/)[1]);
      return [Math.min(...xs), Math.max(...xs)]; }""", "m-line")
    assert line[2] is not None and lo < line[2] < hi, (where, line, lo, hi)

    _show_scene(page, mode, "m-panels")
    page.wait_for_selector("[data-mount='m-panels'] svg path", state="attached", timeout=15000)
    paths = page.evaluate("[...document.querySelectorAll(\"[data-mount='m-panels'] svg path\")]"
                          ".map(p => [p.getAttribute('d'), p.getBoundingClientRect().width])")
    assert len(paths) == 5, (where, paths)
    assert all(d and "NaN" not in d and wd > 40 for d, wd in paths), (where, paths)

    _show_scene(page, mode, "m-num")
    page.wait_for_selector("[data-mount='m-num'] svg path", state="attached", timeout=15000)
    nums = [t[0] for t in page.evaluate(AXIS_TICKS_JS, "m-num")]
    assert nums and all(n.replace(",", "").isdigit() for n in nums), (where, nums)
    assert not [n for n in nums if n.startswith("19") and len(n) == 4], (where, nums)

    assert page.evaluate("document.documentElement.scrollWidth") <= w + 1, where
    page.close()
    assert not errors, (where, errors)


def test_a_drafted_month_name_story_and_a_weekly_opener_pass_vet(tmp_path):
    """#116 and #115 end to end: the README's quickstart table and six weeks
    of daily orders by store, drafted, built and vetted in the browser."""
    pytest.importorskip("playwright.sync_api")
    import random

    pd = pytest.importorskip("pandas")
    from dstory import draft
    from dstory.vet import browser_available, vet
    ok, why = browser_available()
    if not ok:
        pytest.skip(why)
    r = random.Random(7)
    tables = {
        "q1": pd.DataFrame({"month": ["Jan", "Feb", "Mar", "Apr"],
                            "Signups": [1000, 1500, 2900, 3400], "Churn": [200, 240, 250, 260]}),
        "weeks": pd.DataFrame([{"date": d.date().isoformat(), "store": s,
                                "orders": r.randint(20, 60)}
                               for d in pd.date_range("2026-03-04", "2026-04-26")
                               for s in ("Airport", "Downtown", "Mall")]),
    }
    for name, df in tables.items():
        d = draft(df, title=name)
        res = build(d.story, tmp_path / name, scenes=d.scenes, vendor=True)
        rep = vet(res.html, data=tmp_path / name / "data.json")
        assert rep.passed, (name, [i for dim in rep.dimensions for i in dim.issues])


# ---- #119: whole-number years on a time axis --------------------------------
# to_records() writes a year column as numbers. line-reveal read 2013 as 2,013
# ms after 1970 (".013 .014"), "parse": "%Y" did not help, and small-multiples
# (with a parse) and dot-timeline did the same.

YEARS = list(range(2013, 2020))
YEAR_SCENES = [
    {"id": "y-line", "kind": "simple", "dataset": "deaths", "headline": "Road deaths fell",
     "alt": "Line chart: road deaths fall from 290 to 248.", "source_line": "Test data",
     "config": {"x": "year", "y": "deaths"}, "annotation": {"x": 2016, "y": 269, "text": "Law"}},
    {"id": "y-parse", "kind": "simple", "dataset": "deaths", "headline": "Road deaths fell",
     "alt": "Line chart: road deaths fall from 290 to 248.", "source_line": "Test data",
     "config": {"x": "year", "y": "deaths", "parse": "%Y"}},
    {"id": "y-panels", "kind": "simple", "dataset": "cities", "headline": "Every city fell",
     "alt": "One panel per city.", "source_line": "Test data",
     "config": {"x": "year", "series": "city", "y": "deaths", "parse": "%Y"}},
    {"id": "y-dots", "kind": "simple", "dataset": "laws", "headline": "Three laws",
     "alt": "Timeline of three laws.", "source_line": "Test data",
     "config": {"x": "year", "label": "law"}},
]
YEAR_DATA = {
    "deaths": [{"year": y, "deaths": 290 - 7 * i} for i, y in enumerate(YEARS)],
    "cities": [{"year": y, "city": c, "deaths": 90 - 2 * i - 10 * j}
               for i, y in enumerate(YEARS) for j, c in enumerate(["Leeds", "York", "Hull"])],
    "laws": [{"year": 2013, "law": "Speed cameras"}, {"year": 2016, "law": "20 mph zones"},
             {"year": 2019, "law": "Helmet law"}],
}
YEAR_JS = {"y-line": recipe_js("line-reveal", "y-line"),
           "y-parse": recipe_js("line-reveal", "y-parse"),
           "y-panels": recipe_js("small-multiples", "y-panels"),
           "y-dots": recipe_js("dot-timeline", "y-dots")}


@pytest.fixture(scope="module")
def year_axis_stories(tmp_path_factory):
    out = {}
    for mode in ("scroll", "slides"):
        for extras in (True, False):
            story = {"meta": dict(META, mode=mode), "scenes": YEAR_SCENES, "datasets": YEAR_DATA}
            d = tmp_path_factory.mktemp(f"years-{mode}-{extras}")
            out[mode, extras] = build(story, d / "p", scenes=YEAR_JS, vendor=True,
                                      a11y_extras=extras, check_claims=False).html
    return out


@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("w,h", [(1440, 900), (390, 844)])
def test_whole_number_years_read_as_years(pw, year_axis_stories, mode, extras, w, h):
    page = pw.new_page(viewport={"width": w, "height": h})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: m.type == "warning" and errors.append(m.text))
    page.goto(year_axis_stories[mode, extras].as_uri(), wait_until="load")
    page.evaluate("document.fonts && document.fonts.ready")
    where = f"{mode}/{extras}/{w}"
    for sid in ("y-line", "y-parse", "y-dots"):
        _show_scene(page, mode, sid)
        page.wait_for_selector(f"[data-mount='{sid}'] svg .tick", state="attached",
                               timeout=15000)
        names = [t[0] for t in page.evaluate(AXIS_TICKS_JS, sid)]
        assert names and all(n.isdigit() and 2012 <= int(n) <= 2020 for n in names), \
            (where, sid, names)
    # The annotation at 2016 sits inside the line's span.
    cx = page.evaluate("+document.querySelector(\"[data-mount='y-line'] svg circle\")"
                       ".getAttribute('cx')")
    xs = page.evaluate("sid => " + X_TICKS + ".map(t => +t.getAttribute('transform')"
                       ".match(/translate\\(([-\\d.]+)/)[1])", "y-line")
    assert min(xs) < cx < max(xs), (where, cx, xs)
    _show_scene(page, mode, "y-panels")
    page.wait_for_selector("[data-mount='y-panels'] svg path", state="attached", timeout=15000)
    paths = page.evaluate("[...document.querySelectorAll(\"[data-mount='y-panels'] svg path\")]"
                          ".map(p => [p.getAttribute('d'), p.getBoundingClientRect().width])")
    assert len(paths) == 3 and all(d and "NaN" not in d and wd > 40 for d, wd in paths), \
        (where, paths)
    page.close()
    assert not errors, (where, errors)


def test_drafted_dates_in_pieces_blank_categories_and_spaced_files_pass_vet(tmp_path):
    """#117, #118 and #120 end to end: drafted, built and vetted in the browser."""
    pytest.importorskip("playwright.sync_api")
    pd = pytest.importorskip("pandas")
    import io

    from dstory import draft
    from dstory.vet import browser_available, vet
    ok, why = browser_available()
    if not ok:
        pytest.skip(why)
    spaced = "year, region, sales\n" + "".join(
        f"{y}, North, {100 + 5 * i}\n{y}, South, {80 + 5 * i}\n" for i, y in enumerate(range(2020, 2025)))
    tables = {
        "pieces": pd.DataFrame([{"store": s, "year": y, "month": m,
                                 "orders": b + 100 * (y - 2022) + 17 * m}
                                for s, b in (("North", 1000), ("South", 800))
                                for y in range(2022, 2025) for m in range(1, 13)]),
        "blank": pd.DataFrame([{"year": y, "region": r, "sales": v}
                               for i, y in enumerate(range(2020, 2025))
                               for r, v in (("North", 100 + 5 * i), ("South", 80 + 5 * i),
                                            (None, 500 - 100 * i))]),
        "spaced": pd.read_csv(io.StringIO(spaced)),
    }
    for name, df in tables.items():
        d = draft(df, title=name)
        res = build(d.story, tmp_path / name, scenes=d.scenes, vendor=True)
        rep = vet(res.html, data=tmp_path / name / "data.json", strict=True)
        assert rep.passed, (name, [i for dim in rep.dimensions for i in dim.issues])


# ---- #125: slope-chart labels crowded near the bottom stay on the chart ------
# Four countries that all start near zero (internet use, Our World in Data):
# the labels were each pushed 16 px down, and "Nigeria 0.1" fell below the
# chart, so `dstory draft` blocked its own story.

LOW_SCENES = [
    {"id": "low-start", "headline": "Every country started near zero",
     "alt": "Slope chart of internet use, 2000 versus 2024", "dataset": "low-start",
     "config": {"label": "country", "start": "start", "end": "end", "start_label": "2000",
                "end_label": "2024", "highlight": ["India"]}},
    {"id": "low-end", "headline": "And ended near zero",
     "alt": "Slope chart, falling to near zero", "dataset": "low-end",
     "config": {"label": "country", "start": "start", "end": "end", "start_label": "2000",
                "end_label": "2024"}},
]
LOW_DATA = {
    "low-start": [{"country": c, "start": s, "end": e} for c, s, e in (
        ("Brazil", 2.9, 84.5), ("India", 0.5, 64.9), ("Kenya", 0.3, 35.0), ("Nigeria", 0.1, 41.2))],
    "low-end": [{"country": c, "start": s, "end": e} for c, s, e in (
        ("Alpha", 90, 0.4), ("Beta", 70, 0.3), ("Gamma", 50, 0.2), ("Delta", 40, 0.1),
        ("Epsilon", 30, 0.0))],
}
LOW_JS = {"low-start": recipe_js("slope-chart", "low-start"),
          "low-end": recipe_js("slope-chart", "low-end")}


@pytest.fixture(scope="module")
def low_label_stories(tmp_path_factory):
    out = {}
    for mode in ("scroll", "slides"):
        for extras in (True, False):
            story = {"meta": dict(META, mode=mode), "scenes": LOW_SCENES, "datasets": LOW_DATA}
            d = tmp_path_factory.mktemp(f"low-{mode}-{extras}")
            out[mode, extras] = build(story, d / "p", scenes=LOW_JS, vendor=True,
                                      a11y_extras=extras, check_claims=False).html
    return out


@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("w,h", [(1440, 900), (768, 1024), (390, 844)])
def test_crowded_slope_labels_stay_on_the_chart(pw, low_label_stories, mode, extras, w, h):
    from dstory.vet import OFFCHART_AUDIT_JS, TEXT_OVERLAP_AUDIT_JS
    page = pw.new_page(viewport={"width": w, "height": h})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(low_label_stories[mode, extras].as_uri(), wait_until="load")
    page.evaluate("document.fonts && document.fonts.ready")
    where = f"{mode}/{extras}/{w}"
    for sid in ("low-start", "low-end"):
        _show_scene(page, mode, sid)
        page.wait_for_selector(f"[data-mount='{sid}'] svg text.annotation", state="attached",
                               timeout=15000)
        page.wait_for_timeout(1200)          # the end labels fade in
        off = [x for x in page.evaluate(OFFCHART_AUDIT_JS) if x[0] == sid]
        assert not off, (where, off)
        overlap = [x for x in page.evaluate(TEXT_OVERLAP_AUDIT_JS) if x[0] == sid]
        assert not overlap, (where, overlap)
        # The labels keep the data's order: the lowest value is printed lowest.
        ys = page.evaluate(
            "sid => [...document.querySelectorAll(`[data-mount='${sid}'] svg g.slope`)]"
            ".map(g => +g.querySelector('text').getAttribute('y'))", sid)
        starts = [r["start"] for r in LOW_DATA[sid]]
        by_value = [y for _, y in sorted(zip(starts, ys), key=lambda p: -p[0])]
        assert by_value == sorted(by_value), (where, sid, ys)
    page.close()
    assert not errors, (where, errors)


def test_the_internet_draft_passes_and_a_low_label_is_worded_as_low(tmp_path):
    """#125 end to end, and the vetter's advice: a label below the chart is
    too low, not too long, and copying the current recipe again would not help."""
    pytest.importorskip("playwright.sync_api")
    pd = pytest.importorskip("pandas")
    from dstory import draft
    from dstory.vet import browser_available, vet
    ok, why = browser_available()
    if not ok:
        pytest.skip(why)
    v = {"Brazil": [2.9, 40.6, 84.5], "India": [0.5, 7.5, 64.9], "Kenya": [0.3, 7.2, 35.0],
         "Nigeria": [0.1, 11.5, 41.2]}
    df = pd.DataFrame([(y, c, x) for c in v for y, x in zip((2000, 2010, 2024), v[c])],
                      columns=["year", "country", "share_pct"])
    d = draft(df, title="Internet")
    res = build(d.story, tmp_path / "net", scenes=d.scenes, vendor=True)
    rep = vet(res.html, data=tmp_path / "net" / "data.json", strict=True)
    assert rep.passed, [i for dim in rep.dimensions for i in dim.issues]
    # A hand-written scene that draws a label below its chart.
    story = {"meta": dict(META), "scenes": [dict(LOW_SCENES[0], id="hand", dataset="low-start")],
             "datasets": {"low-start": LOW_DATA["low-start"]}}
    js = {"hand": "STORY.register('hand', (mount) => { const svg = d3.select(mount).append('svg')"
                  ".attr('viewBox', '0 0 600 300').style('width', '100%');"
                  "svg.append('rect').attr('width', 600).attr('height', 300).attr('fill', 'none');"
                  "svg.append('text').attr('x', 40).attr('y', 340).text('Nigeria 0.1');"
                  " return null; });"}
    res = build(story, tmp_path / "hand", scenes=js, vendor=True, check_claims=False)
    rep = vet(res.html, data=tmp_path / "hand" / "data.json")
    said = " ".join(i for dim in rep.dimensions for i in dim.issues)
    assert "sits" in said and "below its chart" in said and "too long" not in said, said


# ---- #129: readings through the day, drafted, in both modes ------------------
# The x axis is "2026-05-02T08:00" when the readings keep their time: the line
# and panel recipes must parse it, in scroll and slides, offline (#30).

@pytest.mark.parametrize("mode", ["scroll", "slides"])
def test_drafted_readings_through_the_day_draw_and_pass_vet(tmp_path, mode):
    pytest.importorskip("playwright.sync_api")
    pd = pytest.importorskip("pandas")
    from dstory import draft
    from dstory.vet import browser_available, vet
    ok, why = browser_available()
    if not ok:
        pytest.skip(why)
    hours = [12, 20, 26, 31, 44, 47, 35, 30, 33, 41, 38, 24]
    tables = {
        "one-day": pd.DataFrame({"time": [f"2026-05-02 {h:02d}:00" for h in range(24)],
                                 "kwh": [round(3 + 2 * abs(12 - h) / 12, 2) for h in range(24)]}),
        "a-week": pd.DataFrame([{"time": f"2026-05-{d:02d} {h:02d}:00", "store": s, "visits": k * v + d}
                                for d in range(1, 8) for h, v in enumerate(hours, 8)
                                for s, k in (("Airport", 1), ("Downtown", 2))]),
    }
    for name, df in tables.items():
        d = draft(df, title=name, mode=mode, source="Synthetic")
        res = build(d.story, tmp_path / name, scenes=d.scenes, vendor=True)
        rep = vet(res.html, data=tmp_path / name / "data.json", strict=True)
        assert rep.passed, (name, mode, [i for dim in rep.dimensions for i in dim.issues])


# Whole numbers up to 3 (#145): five ticks on 0 to 3 are 0, 0.5, 1..., and the
# format prints 1 for both 0.5 and 1. Every recipe with a number axis draws
# fewer ticks instead, in a format of whole numbers.
SMALL_RECIPES = {
    "bar-steps": {"kind": "scrolly", "config": {"format": ",.0f"}},
    "line-reveal": {"kind": "simple", "config": {"format": ",.0f"}},
    "range-dots": {"kind": "simple", "config": {"format": ",.0f"}},
    "beeswarm": {"kind": "simple", "config": {"format": ",.0f"}},
    "annotated-scatter": {"kind": "simple", "config": {"x_format": ",.0f", "y_format": ",.0f"}},
}


def _small_rows(recipe, top):
    vals = [top, 1, 0, 1]
    names = ["Ajax", "PSV", "Utrecht", "Twente"]
    if recipe == "line-reveal":
        return [{"date": f"20{20 + i}-01-01", "value": v} for i, v in enumerate(vals)]
    if recipe == "range-dots":
        return [{"label": n, "start": 0, "end": v} for n, v in zip(names, vals)]
    if recipe == "annotated-scatter":
        return [{"label": n, "x": v, "y": top - v} for n, v in zip(names, vals)]
    return [{"label": n, "value": v} for n, v in zip(names, vals)]


@pytest.fixture(scope="module")
def small_number_stories(tmp_path_factory):
    scenes, data, js = [], {}, {}
    for recipe, how in SMALL_RECIPES.items():
        for top in (1, 2, 3):
            sid = f"{recipe}-{top}"
            scene = {"id": sid, "headline": f"Counts up to {top}", "dataset": sid,
                     "alt": "Small counts.", **how}
            if how["kind"] == "scrolly":
                scene["steps"] = [{"headline": n, "commentary": "One bar."}
                                  for n in ("Ajax", "PSV")]
            scenes.append(scene)
            data[sid] = _small_rows(recipe, top)
            js[sid] = recipe_js(recipe, sid)
    out = {}
    for mode in ("scroll", "slides"):
        for extras in (True, False):
            d = tmp_path_factory.mktemp(f"small-{mode}-{extras}")
            out[mode, extras] = build(
                {"meta": dict(META, mode=mode), "scenes": scenes, "datasets": data}, d / "p",
                scenes=js, vendor=True, a11y_extras=extras, check_claims=False).html
    return out


@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
@pytest.mark.parametrize("w,h", [(1440, 900), (390, 844)])
def test_small_whole_numbers_never_repeat_on_an_axis(pw, small_number_stories, mode, extras, w, h):
    from dstory.vet import REPEATED_TICKS_AUDIT_JS
    page = pw.new_page(viewport={"width": w, "height": h})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(small_number_stories[mode, extras].as_uri(), wait_until="load")
    n = len(SMALL_RECIPES) * 3
    for _ in range(40):                       # walk to the end, so that every scene draws
        drawn = page.evaluate("[...document.querySelectorAll('[data-mount]')]"
                              ".filter(m => m.querySelector('svg .tick')).length")
        if drawn == n:
            break
        page.keyboard.press("ArrowRight" if mode == "slides" else "PageDown")
        page.wait_for_timeout(200)
    assert drawn == n
    assert page.evaluate(REPEATED_TICKS_AUDIT_JS) == []
    ticks = page.evaluate("[...document.querySelectorAll(\"[data-mount='bar-steps-3'] .tick text\")]"
                          ".map(t => t.textContent)")
    assert ticks == ["0", "1", "2", "3"]
    page.close()
    assert not errors, errors
