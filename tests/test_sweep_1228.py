"""Sweep of Dec 28: a story with no scenes fails the vet (#130); a `--vendor`
file that still loads a library says so, exits 1 and fails the vet (#131);
the theme's fonts are inlined too, with a "Self-contained" verdict (#30,
milestone 2)."""
import importlib
import warnings

import pandas as pd
import pytest
from click.testing import CliRunner

import dstory
from dstory.cli import cli

bundle_mod = importlib.import_module("dstory.bundle")
vet_mod = importlib.import_module("dstory.vet")

META = {"title": "Visits", "sources": ["City"], "published": "2026-12-28"}

# Google Fonts' answer, cut down: a variable face (one file, three weights)
# in Latin and Cyrillic, and a second family.
FONTS_CSS = b"""/* cyrillic */
@font-face { font-family: 'Inter Tight'; font-style: normal; font-weight: 400;
  src: url(https://fonts.gstatic.com/s/t/cyr.woff2) format('woff2'); unicode-range: U+0400-045F, U+0490-0491; }
/* latin */
@font-face { font-family: 'Inter Tight'; font-style: normal; font-weight: 400;
  src: url(https://fonts.gstatic.com/s/t/lat.woff2) format('woff2'); unicode-range: U+0000-00FF, U+2000-206F; }
/* cyrillic */
@font-face { font-family: 'Inter Tight'; font-style: normal; font-weight: 600;
  src: url(https://fonts.gstatic.com/s/t/cyr.woff2) format('woff2'); unicode-range: U+0400-045F, U+0490-0491; }
/* latin */
@font-face { font-family: 'Inter Tight'; font-style: normal; font-weight: 600;
  src: url(https://fonts.gstatic.com/s/t/lat.woff2) format('woff2'); unicode-range: U+0000-00FF, U+2000-206F; }
/* latin */
@font-face { font-family: 'JetBrains Mono'; font-style: normal; font-weight: 400;
  src: url(https://fonts.gstatic.com/s/m/lat.woff2) format('woff2'); unicode-range: U+0000-00FF; }
"""


class Cdn:
    """A CDN and Google Fonts that answer from memory. `down` lists URL
    parts that fail; `calls` what was asked for."""

    def __init__(self):
        self.down: tuple = ()
        self.calls: list = []

    def __call__(self, url, timeout=30.0):
        self.calls.append(url)
        if any(part in url for part in self.down):
            raise OSError("HTTP Error 403: Forbidden")
        if "fonts.googleapis.com/" in url:
            return FONTS_CSS, {}
        if url.endswith(".woff2"):
            return b"wOF2:" + url.encode(), {}
        if url.endswith(".wasm"):
            return b"\0asm\x01\0\0\0", {"x-jsd-version": "0.18.7"}
        if "vizzu" in url:
            return b"class V{static options(o){V.o=o}}/* wasmUrl */export{V as default};", {
                "x-jsd-version": "0.18.7"}
        return b"/* a library */", {}


@pytest.fixture
def cdn(monkeypatch):
    state = Cdn()
    monkeypatch.setattr(bundle_mod, "_fetch_bytes", state)
    return state


def _story(text="Visits rose", scenes=True):
    sc = [{"id": "s1", "kind": "simple", "headline": text, "commentary": "Steady growth."}] if scenes else []
    return {"meta": dict(META), "scenes": sc}


def _issues(report):
    return [i for d in report.dimensions for i in d.issues]


# ---- #130: a story with no scenes ---------------------------------------------

def test_a_story_with_no_scenes_is_not_safe_to_deliver(tmp_path):
    r = dstory.build(_story(scenes=False), tmp_path / "empty", vet=True, browser=False)
    assert not r.passed
    renders = next(d for d in r.report.dimensions if d.name == "Renders correctly")
    assert not renders.passed and any("has no scenes" in i for i in renders.issues), renders.issues


def test_the_cli_says_blocked_and_marks_the_dimension_failed(tmp_path):
    r = dstory.build(_story(scenes=False), tmp_path / "empty")
    out = CliRunner().invoke(cli, ["vet", str(r.html), "--data", str(r.project / "data.json"),
                                   "--no-browser"])
    said = " ".join(out.output.split())
    assert out.exit_code != 0 and "OVERALL: BLOCKED" in said and "has no scenes" in said, said


def test_a_story_with_scenes_gets_no_such_failure(tmp_path):
    r = dstory.build(_story(), tmp_path / "one", vet=True, browser=False)
    assert not [i for i in _issues(r.report) if "no scenes" in i]


def test_the_browser_count_no_longer_counts_the_templates_own_sections():
    js = vet_mod.AUDIT_JS if hasattr(vet_mod, "AUDIT_JS") else open(vet_mod.__file__, encoding="utf-8").read()
    assert "querySelectorAll('[data-scene], .scene, .step')" in js
    assert "'[data-scene], .scene, .step, section'" not in js


# ---- #131: a library that could not be downloaded ---------------------------

@pytest.fixture
def sales(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    pd.DataFrame({"year": range(2015, 2021), "sales": [10, 12, 13, 15, 18, 17]}).to_csv(
        "sales.csv", index=False)
    return tmp_path


def test_draft_vendor_with_a_library_down_names_it_and_exits_1(sales, cdn, recwarn):
    cdn.down = ("d3@7",)
    r = CliRunner().invoke(cli, ["draft", "sales.csv", "--vendor", "--no-vet"])
    said = " ".join(r.output.split())
    # said once, by the command, not again as a raw Python warning
    assert not [w for w in recwarn if "Vendor:" in str(w.message) or "vendor=True" in str(w.message)]
    assert r.exit_code == 1, said
    assert "could not fetch https://cdn.jsdelivr.net/npm/d3@7" in said and "403" in said
    assert "Not self-contained: the charts still load their libraries from cdn.jsdelivr.net" in said
    assert "Self-contained: works" not in said
    assert (sales / "sales" / "dist" / "story.html").exists()       # the file is still there to look at


def test_bundle_vendor_exits_1_too(sales, cdn):
    assert CliRunner().invoke(cli, ["draft", "sales.csv", "--no-vet"]).exit_code == 0
    cdn.down = ("scrollama",)
    r = CliRunner().invoke(cli, ["bundle", "sales", "--vendor"])
    said = " ".join(r.output.split())
    assert r.exit_code == 1 and "Not self-contained" in said and "unpkg.com" in said, said


def test_build_warns_and_the_vet_fails_the_file(sales, cdn):
    cdn.down = ("d3@7",)
    df = pd.read_csv("sales.csv")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        r = dstory.build(df, "sales2", vendor=True, vet=True, browser=False)
    said = [str(w.message) for w in caught]
    assert any(m.startswith("Vendor: could not fetch https://cdn.jsdelivr.net/npm/d3@7") for m in said), said
    assert any("vendor=True, but the charts still load" in m for m in said), said
    assert not r.bundle.offline and r.bundle.remote == ["cdn.jsdelivr.net"]
    assert not r.passed
    assert any("Bundled with --vendor to work offline" in i and "cdn.jsdelivr.net" in i
               for i in _issues(r.report)), _issues(r.report)


def test_with_everything_downloaded_the_verdict_is_self_contained(sales, cdn):
    r = CliRunner().invoke(cli, ["draft", "sales.csv", "--vendor", "--no-vet"])
    said = " ".join(r.output.split())
    assert r.exit_code == 0, said
    assert "Self-contained: works with no network." in said and "Not self-contained" not in said
    out = dstory.bundle("sales", vendor=True)
    assert out.offline and out.remote == [] and out.remote_fonts == []
    report = dstory.vet(out.out, data="sales/data.json", browser=False)
    assert not [i for i in _issues(report) if "--vendor" in i]


def test_fonts_down_only_warns_and_the_charts_still_count_as_offline(sales, cdn):
    cdn.down = ("fonts.googleapis.com",)
    r = CliRunner().invoke(cli, ["draft", "sales.csv", "--vendor", "--no-vet"])
    said = " ".join(r.output.split())
    assert r.exit_code == 0, said
    assert "could not inline the theme's web fonts" in said
    assert "The fonts still load from fonts.googleapis.com" in said and "Not self-contained" not in said
    out = dstory.bundle("sales", vendor=True)
    assert out.remote == [] and out.remote_fonts == ["fonts.googleapis.com"] and not out.offline
    report = dstory.vet(out.out, data="sales/data.json", browser=False)
    assert report.passed or not [i for i in _issues(report) if "font" in i]
    assert any("fonts still load from fonts.googleapis.com" in n
               for d in report.dimensions for n in d.notes)


def test_a_file_bundled_without_vendor_is_not_judged_offline(sales, cdn):
    assert CliRunner().invoke(cli, ["draft", "sales.csv", "--no-vet"]).exit_code == 0
    html = (sales / "sales" / "dist" / "story.html").read_text(encoding="utf-8")
    assert bundle_mod.VENDOR_MARKER not in html
    assert vet_mod.check_offline(html) == ([], [])


def test_a_download_is_tried_three_times(monkeypatch):
    import urllib.request

    tries = []

    class Resp:
        headers = {}

        def read(self):
            return b"ok"

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def urlopen(req, timeout):
        tries.append(req.full_url)
        if len(tries) < 3:
            raise OSError("HTTP Error 403: Forbidden")
        return Resp()

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(bundle_mod, "_FETCHED", {})
    monkeypatch.setattr(bundle_mod, "_RETRY_DELAYS", (0, 0))
    assert bundle_mod._fetch_bytes("https://cdn.example/x.js")[0] == b"ok" and len(tries) == 3
    tries.clear()
    monkeypatch.setattr(bundle_mod, "_FETCHED", {})

    def never(req, timeout):
        tries.append(1)
        raise OSError("down")
    monkeypatch.setattr(urllib.request, "urlopen", never)
    with pytest.raises(OSError):
        bundle_mod._fetch_bytes("https://cdn.example/y.js")
    assert len(tries) == 3 and "https://cdn.example/y.js" not in bundle_mod._FETCHED


# ---- #30 milestone 2: the fonts ------------------------------------------------

HEAD = ('<head>\n  <link rel="preconnect" href="https://fonts.googleapis.com">\n'
        '  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
        '  <link href="https://fonts.googleapis.com/css2?family=Inter+Tight:wght@400;600&amp;'
        'family=JetBrains+Mono:wght@400&amp;display=swap" rel="stylesheet">\n</head>')


def test_only_the_character_sets_the_text_uses_go_in(cdn):
    warns, vendored = [], []
    html = bundle_mod._vendor_google_fonts(HEAD, '{"title": "Visits rose"}', warns, vendored)
    assert warns == [] and vendored == ["2 font files"]
    assert "https://fonts.gstatic.com/s/t/lat.woff2" in cdn.calls
    assert "https://fonts.gstatic.com/s/t/cyr.woff2" not in cdn.calls
    # the stylesheet URL was asked for as written, entities decoded
    assert "https://fonts.googleapis.com/css2?family=Inter+Tight:wght@400;600&family=JetBrains+Mono:wght@400&display=swap" in cdn.calls
    assert "fonts.gstatic.com/s/" not in html.replace('data-vendored="', "")
    assert 'rel="preconnect"' not in html
    assert bundle_mod._remote_style_hosts(html) == []
    # the variable face's weights share one file, which goes in once
    assert html.count("font-family: 'Inter Tight'") == 1 and "font-weight: 400 600" in html
    assert "font/woff2;base64," in html and "SIL OFL" in html


def test_a_story_in_cyrillic_gets_the_cyrillic_set_too(cdn):
    warns, vendored = [], []
    html = bundle_mod._vendor_google_fonts(HEAD, '{"title": "Посещения"}', warns, vendored)
    assert "https://fonts.gstatic.com/s/t/cyr.woff2" in cdn.calls and vendored == ["3 font files"]
    assert html.count("font-family: 'Inter Tight'") == 2


def test_a_font_download_that_fails_keeps_the_link_and_says_so(cdn):
    cdn.down = ("s/m/lat.woff2",)
    warns, vendored = [], []
    html = bundle_mod._vendor_google_fonts(HEAD, "{}", warns, vendored)
    assert html == HEAD and vendored == []                    # all of a stylesheet or none of it
    assert len(warns) == 1 and "could not inline the theme's web fonts" in warns[0] and "403" in warns[0]
    assert bundle_mod._remote_style_hosts(html) == ["fonts.googleapis.com"]


def test_unicode_ranges_are_read_as_google_writes_them():
    assert bundle_mod._unicode_ranges("U+0000-00FF, U+0131, U+4??") == [
        (0, 0xFF), (0x131, 0x131), (0x400, 0x4FF)]


def test_style_hosts_count_loads_not_links():
    hosts = bundle_mod._remote_style_hosts
    assert hosts('<link href="https://fonts.googleapis.com/css2?x" rel="stylesheet">') == ["fonts.googleapis.com"]
    assert hosts('<link rel="preconnect" href="https://fonts.gstatic.com">') == []
    assert hosts('<a href="https://example.org/">x</a>') == []
    assert hosts("<style>@import url('https://cdn.example/x.css'); .a{background:url(data:image/png;base64,AA)}</style>"
                 ) == ["cdn.example"]
    assert hosts('<style>@font-face{src:url(https://fonts.gstatic.com/a.woff2)}</style>') == ["fonts.gstatic.com"]


def test_the_agent_counts_the_fonts_in_self_contained():
    from types import SimpleNamespace

    from dstory import agent
    fonts = SimpleNamespace(self_contained=True, remote=[], remote_fonts=["fonts.googleapis.com"],
                            vendored=["d3@7"])
    out = agent._network(fonts)
    assert out["self_contained"] is False and out["remote_fonts"] == ["fonts.googleapis.com"]
    assert "vendor=true" in out["hint"] and "system fonts" in out["hint"]
    clean = SimpleNamespace(self_contained=True, remote=[], remote_fonts=[], vendored=["d3@7"])
    assert agent._network(clean) == {"self_contained": True, "remote": [], "vendored": ["d3@7"]}


# ---- #129: readings through the day -------------------------------------------

HOURS = [12, 20, 26, 31, 44, 47, 35, 30, 33, 41, 38, 24]


def _readings(days=range(1, 8), stores=None, skip=lambda d, h: False):
    rows = []
    for d in days:
        for h, v in enumerate(HOURS, 8):
            if skip(d, h):
                continue
            t = f"2026-05-{d:02d} {h:02d}:00"
            if stores:
                rows += [{"time": t, "store": s, "visits": k * v} for s, k in stores]
            else:
                rows.append({"time": t, "visits": v})
    return pd.DataFrame(rows)


def _claims(d):
    return {c["id"]: c for c in d.story["claims"]}


def _vet_static(tmp_path, d, name="p"):
    r = dstory.build(d.story, tmp_path / name, scenes=d.scenes, vet=True, browser=False)
    return r.report


def test_a_week_of_hourly_visits_is_compared_by_whole_days(tmp_path):
    from dstory.draft import draft
    d = draft(_readings(), title="Visits")
    assert d.story["scenes"], d.reasons                       # was an empty page
    text = _claims(d)["c-trend"]["text"]
    assert "held steady" in text and "May 1, 2026 and May 7, 2026" in text, text
    assert any("each whole day is compared by its total" in r for r in d.reasons), d.reasons
    rows = d.story["datasets"][d.story["scenes"][0]["dataset"]]
    assert len(rows) == 7 and rows[0]["visits"] == sum(HOURS)  # one row a day, its total
    assert _vet_static(tmp_path, d).passed


def test_two_stores_no_longer_double_from_08_00_to_19_00(tmp_path):
    from dstory.draft import draft
    d = draft(_readings(stores=[("Airport", 1), ("Downtown", 2)]), title="Visits")
    said = " ".join(c["text"] for c in d.story["claims"])
    assert "doubled" not in said and "held steady" in said, said
    assert "On May 7, 2026, Downtown made up 67% of the total" in said   # "On", not "In"
    assert _vet_static(tmp_path, d).passed


def test_partial_first_and_last_days_are_left_out():
    from dstory.draft import draft
    df = _readings(days=range(1, 10), skip=lambda d, h: (d == 1 and h < 14) or (d == 9 and h > 11))
    d = draft(df, title="Visits")
    note = next(r for r in d.reasons if "each whole day" in r)
    assert "May 2, 2026 to May 8, 2026" in note
    assert "left out as partial: May 1, 2026 (6 of 12 readings), May 9, 2026 (4 of 12 readings)" in note
    assert "May 2, 2026 and May 8, 2026" in _claims(d)["c-trend"]["text"]


def test_one_day_of_readings_is_told_by_time_of_day(tmp_path):
    from dstory.draft import draft
    df = pd.DataFrame({"time": [f"2026-05-02 {h:02d}:00" for h in range(24)],
                       "kwh": [round(3 + 2 * abs(12 - h) / 12, 2) for h in range(24)]})
    d = draft(df, title="Load")
    text = _claims(d)["c-trend"]["text"]
    assert text == "Kwh fell 3.4% between 00:00 on May 2, 2026 and 23:00 on May 2, 2026", text
    assert "May 2026 and May 2026" not in " ".join(c["text"] for c in d.story["claims"])
    rows = d.story["datasets"][d.story["scenes"][0]["dataset"]]
    assert rows[0]["time"] == "2026-05-02T00:00" and len(rows) == 24
    assert d.story["scenes"][0].get("options", {}).get("parse", "%Y-%m-%dT%H:%M") == "%Y-%m-%dT%H:%M" \
        or "%Y-%m-%dT%H:%M" in json_dump(d)
    assert any("story runs by time of day" in r for r in d.reasons)
    assert _vet_static(tmp_path, d).passed


def json_dump(d):
    import json
    return json.dumps(d.story) + " ".join(d.scenes.values())


def test_two_days_of_readings_keep_their_times(tmp_path):
    from dstory.draft import draft
    df = pd.DataFrame({"time": [f"2026-05-{d:02d} {h:02d}:00" for d in (2, 3) for h in range(24)],
                       "kwh": [3 + h / 10 + d for d in (2, 3) for h in range(24)]})
    d = draft(df, title="Load")
    assert "between 00:00 on May 2, 2026 and 23:00 on May 3, 2026" in _claims(d)["c-trend"]["text"]
    assert _vet_static(tmp_path, d).passed


def test_an_order_log_with_two_orders_one_day_adds_them_up(tmp_path):
    from dstory.draft import draft
    df = pd.DataFrame({"when": ["2026-05-01 09:13", "2026-05-02 10:01", "2026-05-02 15:40",
                                "2026-05-03 11:00", "2026-05-04 12:30", "2026-05-05 08:45"],
                       "amount": [20, 25, 10, 30, 28, 40]})
    d = draft(df, title="Orders")
    rows = d.story["datasets"][d.story["scenes"][0]["dataset"]]
    assert [r["amount"] for r in rows] == [20, 35, 30, 28, 40]
    assert _vet_static(tmp_path, d).passed


def test_daily_rows_are_untouched():
    from dstory.draft import draft
    df = pd.DataFrame({"day": [f"2026-05-{d:02d}" for d in range(1, 8)],
                       "visits": [10, 11, 12, 12, 13, 15, 16]})
    d = draft(df, title="Visits")
    assert not [r for r in d.reasons if "readings" in r]
    assert "May 1, 2026 and May 7, 2026" in _claims(d)["c-trend"]["text"]


def test_draft_refuses_rather_than_write_a_page_with_no_scenes(monkeypatch):
    draft_mod = importlib.import_module("dstory.draft")
    from dstory.draft import draft
    real = draft_mod._Drafter._self_vet

    def drop_all(self, story):
        story = real(self, story)
        story["scenes"], story["claims"] = [], []
        self.reasons.append("(dropped) scene-trend: a generated claim failed the static vet.")
        return story
    monkeypatch.setattr(draft_mod._Drafter, "_self_vet", drop_all)
    with pytest.raises(ValueError, match="no scene that passes its own checks.*scene-trend"):
        draft(pd.DataFrame({"year": [2020, 2021, 2022], "v": [1, 2, 3]}), title="X")


def test_the_cli_exits_1_with_the_reason_and_writes_no_page(tmp_path, monkeypatch):
    draft_mod = importlib.import_module("dstory.draft")
    real = draft_mod._Drafter._self_vet

    def drop_all(self, story):
        story = real(self, story)
        story["scenes"], story["claims"] = [], []
        return story
    monkeypatch.setattr(draft_mod._Drafter, "_self_vet", drop_all)
    monkeypatch.chdir(tmp_path)
    pd.DataFrame({"year": [2020, 2021, 2022], "v": [1, 2, 3]}).to_csv("v.csv", index=False)
    r = CliRunner().invoke(cli, ["draft", "v.csv", "--no-vet"])
    assert r.exit_code == 1 and "no scene that passes its own checks" in " ".join(r.output.split())
    assert not (tmp_path / "v" / "dist" / "story.html").exists()


def test_inlined_fonts_do_not_trip_the_3d_heuristic():
    """Base64 font data spells "3d" now and then: the 3D note fired on every
    vendored live story when the fonts went in, until the vetter skipped the
    fonts' stylesheet as it skips inlined libraries."""
    html = ('<html lang="en"><head><style data-vendored="https://fonts.googleapis.com/css2?x">'
            "@font-face{src:url(data:font/woff2;base64,AB+3d/webgl+CD)}</style></head><body></body></html>")
    r = vet_mod.check_static_a11y(html, {"meta": META, "scenes": []})
    assert not [n for n in r.notes if "3D" in n], r.notes
    own = html.replace(' data-vendored="https://fonts.googleapis.com/css2?x"', "")
    assert [n for n in vet_mod.check_static_a11y(own, {"meta": META, "scenes": []}).notes if "3D" in n]
