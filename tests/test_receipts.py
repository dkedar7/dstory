"""Receipts (#76, milestone 1): the figure a claim states is a link to its proof.

The Python half finds the figure in the text (dstory/receipts.py); the browser
half (runtime/receipts.js) recomputes the claim from the inlined data and
shows the rows and the arithmetic. These tests cover both, and the vetter's
browser check that holds one against the other.
"""
from __future__ import annotations

import copy
import importlib
import json
import re

import pytest
from click.testing import CliRunner

import dstory
from dstory.bundle import bundle
from dstory.cli import cli
from dstory.receipts import figure_spans, receipt_marks, recomputed, unchecked_marks

vet = importlib.import_module("dstory.vet")

ROWS = [
    {"region": "North", "year": "2020", "sales": 120.0, "share": 0.30},
    {"region": "North", "year": "2024", "sales": 180.0, "share": 0.36},
    {"region": "South", "year": "2020", "sales": 200.0, "share": 0.50},
    {"region": "South", "year": "2024", "sales": 150.0, "share": 0.30},
    {"region": "West", "year": "2020", "sales": 80.0, "share": 0.20},
    {"region": "West", "year": "2024", "sales": 170.0, "share": 0.34},
]


def op(column: str, **where) -> dict:
    return {"sum": column, "where": where}


CLAIMS = [
    {"id": "c-pct", "text": "North sales rose 50% between 2020 and 2024", "value": 50.0,
     "unit": "pct", "scene": "s-simple",
     "from": {"op": "pct", "after": op("sales", region="North", year="2024"),
              "before": op("sales", region="North", year="2020")}},
    {"id": "c-pp", "text": "Its share of sales rose 6 points.", "value": 6.0, "unit": "pp",
     "scene": "s-simple",
     "from": {"op": "pp", "scale": 100, "after": op("share", region="North", year="2024"),
              "before": op("share", region="North", year="2020")}},
    {"id": "c-ratio", "text": "West more than doubled", "value": 2.125, "unit": "ratio",
     "scene": "s-scrolly",
     "from": {"op": "ratio", "after": op("sales", region="West", year="2024"),
              "before": op("sales", region="West", year="2020")}},
    {"id": "c-share", "text": "North made up 36% of all sales in 2024.", "value": 0.36,
     "scene": "s-scrolly",
     "from": {"op": "share", "part": op("sales", region="North", year="2024"),
              "whole": op("sales", year="2024")}},
    {"id": "c-value", "text": "South sold 150 in 2024, down from 200.", "value": 150.0,
     "scene": "s-bleed", "from": {"op": "value", "dataset": "d",
                                  "of": {**op("sales", region="South", year="2024"),
                                         "label": "The South's sales in 2024"}}},
]
PAINT = """window.STORY.register("%s", (mount) => {
  const box = document.createElement("div");
  box.className = "mark"; box.textContent = "chart";
  box.style.cssText = "min-height:140px;display:grid;place-items:center;";
  mount.append(box);
  return null;
});"""
JS = {sid: PAINT % sid for sid in ("s-simple", "s-scrolly", "s-bleed")}


def story(mode: str = "scroll", **meta) -> dict:
    return {
        "meta": {"title": "Sales by region", "published": "2026-12-16",
                 "sources": [{"name": "Test data"}], "mode": mode, **meta},
        "claims": copy.deepcopy(CLAIMS),
        "datasets": {"d": copy.deepcopy(ROWS)},
        "scenes": [
            {"id": "s-simple", "kind": "simple", "dataset": "d",
             "headline": "North sales rose 50% between 2020 and 2024",
             "commentary": "Its share of sales rose 6 points.",
             "alt": "Sales by region and year.", "source_line": "Test data"},
            {"id": "s-scrolly", "kind": "scrolly", "dataset": "d", "headline": "The West caught up",
             "alt": "Sales by region and year.", "source_line": "Test data",
             "steps": [{"headline": "West more than doubled"},
                       {"headline": "The North leads",
                        "commentary": "North made up 36% of all sales in 2024."}]},
            {"id": "s-bleed", "kind": "bleed", "headline": "The South slipped",
             "commentary": "South sold 150 in 2024, down from 200."},
        ],
    }


def said(data: dict) -> list[tuple[str, str, str]]:
    return [(m["claim"], m["field"], m["said"]) for m in receipt_marks(data)]


# ---- where the figure is ----------------------------------------------------

def test_every_kind_of_claim_gets_its_figure_in_reading_order():
    assert said(story()) == [
        ("c-pct", "headline", "50%"),
        ("c-pp", "commentary", "6 points"),
        ("c-ratio", "steps.0.headline", "more than doubled"),
        ("c-share", "steps.1.commentary", "36%"),
        ("c-value", "commentary", "150"),
    ]
    for m in receipt_marks(story()):
        scene = next(s for s in story()["scenes"] if s["id"] == m["scene"])
        node = scene
        for key in m["field"].split("."):
            node = node[int(key)] if isinstance(node, list) else node[key]
        assert node[m["start"]:m["end"]] == m["said"]


def claim(text: str, value: float, unit: str | None, kind: str) -> dict:
    ops = {"value": {"op": "value", "of": op("x")},
           "share": {"op": "share", "part": op("x"), "whole": op("y")}}
    return {"id": "c", "text": text, "value": value, **({"unit": unit} if unit else {}),
            "from": ops.get(kind, {"op": kind, "after": op("x"), "before": op("y")})}


@pytest.mark.parametrize("text, value, unit, kind, want", [
    ("Gas share fell 8.9 points between 2000 and 2024", -8.9, "pp", "pp", ["8.9 points"]),
    ("It peaked in 2010, then fell 16 points by 2024.", -15.6, "pp", "pp", ["16 points"]),
    ("held steady, a 0-point change", 0.02, "pp", "pp", ["0-point"]),
    ("Dollars per watt fell 99.9% between 1975 and 2025", -99.9094, "pct", "pct", ["99.9%"]),
    ("Prices fell 30 percent in a decade", -30.2, "pct", "pct", ["30 percent"]),
    ("when it halved from 2023", -51.85, "pct", "pct", ["halved"]),
    ("Output nearly tripled", 190.0, "pct", "pct", ["nearly tripled"]),
    ("emissions are 29-fold those of Nigeria", 2760.0, "pct", "pct", ["29-fold"]),
    ("Exports were 3 times their 2010 level", 3.02, "ratio", "ratio", ["3 times"]),
    ("Renewables made up 43% of the mix", 0.43, None, "share", ["43%"]),
    ("Nigeria has the lowest, at 0.50.", 0.5, None, "value", ["0.50"]),
    ("Revenue reached $4.2 million in 2024", 4_200_000, None, "value", ["$4.2 million"]),
    # The years of a period are never the figure.
    ("Sales rose 2,024 units between 2000 and 2024", 2024.0, None, "value", ["2,024"]),
    # The unit left out, in the claim's own sentence: the number that rounds to the value.
    ("Coal went from 31.8% to 0.7%, down 31.1", -31.1, "pp", "pp", ["31.1"]),
    ("A rise of 12 across 40 stores", 12.2, "pct", "pct", ["12"]),
    # No figure in the text: nothing to link.
    ("Coal collapsed", -31.1, "pp", "pp", []),
])
def test_the_figure_a_claim_states(text, value, unit, kind, want):
    spans = figure_spans(text, claim(text, value, unit, kind))
    assert [text[a:b] for a, b in spans] == want


def test_a_number_that_only_happens_to_be_equal_is_not_linked():
    """Outside the claim's own sentence only a figure with the claim's unit
    counts: "16 countries" is not a 16-point fall."""
    data = story()
    data["scenes"][0]["commentary"] = "Its share of sales rose 6 points. All 6 regions report yearly."
    assert [s for c, _, s in said(data) if c == "c-pp"] == ["6 points"]
    c = claim("fell 16 points", -15.6, "pp", "pp")
    assert figure_spans("16 countries reported a fall", c, own=False) == []
    assert figure_spans("a fall of 16 points in 16 countries", c, own=False) == [(10, 19)]


def test_a_percent_is_never_read_as_another_claims_ratio():
    """Found by the scene-kind matrix: "Solar rose 200%" was taken by the
    claim that coal halved, because 200% is also a ratio of 2 (and 1 / 0.5)."""
    halved = claim("Coal output halved", -50.0, "pct", "pct")
    assert figure_spans("Solar rose 200%.", halved, own=False) == []
    assert figure_spans("That is 2 times less", halved, own=False) == [(8, 15)]
    small = claim("Prices rose 0.5%", 0.5, "pct", "pct")
    assert figure_spans("Half of them, 50%, agreed", small, own=False) == []
    data = story()
    data["claims"][0].update(text="North sales rose 50% between 2020 and 2024")
    data["claims"].insert(0, {
        "id": "c-first", "text": "South fell to 0.75 times its 2020 level", "value": 0.75,
        "unit": "ratio", "scene": "s-simple",
        "from": {"op": "ratio", "after": op("sales", region="South", year="2024"),
                 "before": op("sales", region="South", year="2020")}})
    # Each claim's own sentence comes first, whatever the order of the claims.
    assert ("c-pct", "headline", "50%") in said(data)


def test_the_story_language_decides_how_the_figure_is_read():
    c = claim("B stieg um 7,7 Prozent", 7.7, "pct", "pct")
    text = c["text"]
    assert [text[a:b] for a, b in figure_spans(text, c, "de")] == ["7,7 Prozent"]
    assert figure_spans(text, c, "en") == []     # in English that is 7 and 7


def test_slides_mode_has_the_same_receipts_and_the_off_switches_leave_the_text_alone():
    # #76, milestone 2: a deck gets the receipts a scroll story gets.
    assert receipt_marks(story("slides")) == receipt_marks(story()) != []
    assert receipt_marks(story(a11y={"receipts": False})) == []
    data = story()
    data["scenes"][0]["a11y"] = {"receipts": False}
    assert {m["scene"] for m in receipt_marks(data)} == {"s-scrolly", "s-bleed"}
    data = story(a11y={"receipts": False})
    data["scenes"][2]["a11y"] = {"receipts": True}          # the scene wins
    assert {m["scene"] for m in receipt_marks(data)} == {"s-bleed"}


def test_a_claim_that_cannot_be_recomputed_gets_no_receipt():
    data = story()
    data["claims"][0]["from"]["after"]["where"]["region"] = "Nowhere"
    data["claims"][1].pop("from")
    data["claims"][2]["scene"] = "no-such-scene"
    assert {m["claim"] for m in receipt_marks(data)} == {"c-share", "c-value"}
    assert set(recomputed(data)) == {"c-share", "c-value"}


def test_text_the_page_does_not_render_gets_no_receipt():
    data = story()
    data["scenes"][0]["chrome"] = False                    # no headline, no commentary
    assert "s-simple" not in {m["scene"] for m in receipt_marks(data)}
    data = story()
    data["scenes"][0]["kind"] = "custom"                   # the renderer draws its own text
    assert "s-simple" not in {m["scene"] for m in receipt_marks(data)}


# ---- the bundle --------------------------------------------------------------

def _runtime(html: str) -> list[dict] | None:
    m = re.search(r'<script data-dstory="receipts">\s*window\.__DSTORY_RECEIPTS__ = (\[.*?\]);\n', html, re.S)
    return json.loads(m.group(1)) if m else None


def test_the_bundle_carries_the_marks_and_the_runtime(tmp_path):
    res = dstory.build(story(), tmp_path / "p", scenes=JS, check_claims=True)
    html = res.html.read_text(encoding="utf-8")
    assert _runtime(html) == receipt_marks(story())
    assert '<style data-dstory="receipts">' in html
    assert "window.STORY.receipt = receipt" in html


def test_a_story_with_no_backed_claim_is_byte_for_byte_what_it_was(tmp_path):
    data = story()
    for c in data["claims"]:
        c.pop("from")
    with_flag = dstory.build(data, tmp_path / "a", scenes=JS).html.read_bytes()
    without = dstory.build(data, tmp_path / "b", scenes=JS, receipts=False).html.read_bytes()
    assert with_flag == without and b"receipts" not in with_flag.replace(b'"receipts"', b"")


def test_a_deck_carries_receipts_and_receipts_off_carries_no_runtime(tmp_path):
    """#76, milestone 2: a deck carries the receipts runtime; with the flag
    off it carries none."""
    deck = dstory.build(story("slides"), tmp_path / "a", scenes=JS).html.read_text(encoding="utf-8")
    plain = dstory.build(story("slides"), tmp_path / "b", scenes=JS, receipts=False).html.read_text(
        encoding="utf-8")
    assert [m["said"] for m in _runtime(deck)] == [m["said"] for m in receipt_marks(story())]
    assert _runtime(plain) is None and "data-dstory=\"receipts\"" not in plain
    off = dstory.build(story(a11y={"receipts": False}), tmp_path / "c", scenes=JS).html.read_text(encoding="utf-8")
    assert _runtime(off) is None and "dstory:receipts" not in off     # the story says so itself
    one = story(a11y={"receipts": False})
    one["scenes"][2]["a11y"] = {"receipts": True}
    assert [m["said"] for m in _runtime(dstory.build(one, tmp_path / "d", scenes=JS).html.read_text(
        encoding="utf-8"))] == ["150"]


def test_no_receipts_is_a_flag_on_build_bundle_and_draft(tmp_path):
    res = dstory.build(story(), tmp_path / "p", scenes=JS, receipts=False)
    html = res.html.read_text(encoding="utf-8")
    assert _runtime(html) is None and '<meta name="dstory:receipts" content="off">' in html
    runner = CliRunner()
    out = runner.invoke(cli, ["bundle", str(res.project), "--no-receipts"])
    assert out.exit_code == 0, out.output
    assert _runtime((res.project / "dist" / "story.html").read_text(encoding="utf-8")) is None
    out = runner.invoke(cli, ["bundle", str(res.project)])
    assert out.exit_code == 0, out.output
    assert _runtime((res.project / "dist" / "story.html").read_text(encoding="utf-8"))
    assert "--no-receipts" in runner.invoke(cli, ["draft", "--help"]).output


def test_a11y_receipts_is_a_schema_option():
    data = story(a11y={"receipts": False})
    assert dstory.Story.model_validate(data).meta.a11y.receipts is False
    with pytest.raises(Exception):
        dstory.Story.model_validate(story(a11y={"reciepts": False}))


def test_everything_dstory_draft_writes_gets_a_receipt_for_every_claim(tmp_path):
    """Zero config: every claim `dstory draft` writes is backed, and its
    figure is found in the text."""
    pd = pytest.importorskip("pandas")
    frames = {
        "long": pd.DataFrame({"year": [2000, 2010, 2020] * 3,
                              "source": ["Coal"] * 3 + ["Wind"] * 3 + ["Gas"] * 3,
                              "share": [31.8, 28.0, 1.8, 0.2, 2.7, 24.0, 39.3, 46.0, 35.7]}),
        "series": pd.DataFrame({"year": list(range(2010, 2022)),
                                "price": [4.1, 3.9, 3.2, 2.9, 2.1, 1.9, 1.5, 1.1, 0.9, 0.7, 0.5, 0.4]}),
        "ranked": pd.DataFrame({"country": ["A", "B", "C", "D", "E"],
                                "tonnes": [14.3, 9.1, 4.4, 1.9, 0.5]}),
    }
    for name, df in frames.items():
        d = dstory.draft(df, title="A drafted story")
        claims = d.story.get("claims") or []
        assert claims, name
        marked = {m["claim"] for m in receipt_marks(d.story)}
        assert marked == {c["id"] for c in claims}, (name, [c["text"] for c in claims
                                                           if c["id"] not in marked])


# ---- in a browser ------------------------------------------------------------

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


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = {}
    for key, data, kw in (("scroll", story(), {}), ("slides", story("slides"), {}),
                          ("plain", story(), {"a11y_extras": False})):
        d = tmp_path_factory.mktemp(f"r-{key}")
        out[key] = dstory.build(data, d / "p", scenes=JS, vendor=True, **kw)
    return out


def _open(pw, html, w=1280, h=800):
    page = pw.new_page(viewport={"width": w, "height": h})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    # Offline: only the file itself (the web fonts are blocked, as on a plane).
    page.on("console", lambda m: errors.append(m.text)
            if m.type == "error" and "Failed to load resource" not in m.text else None)
    page.route("**/*", lambda r: r.continue_() if r.request.url.startswith("file:") else r.abort())
    page.goto(html.as_uri(), wait_until="load")
    page.wait_for_selector("#s-bleed .mark", state="attached", timeout=15000)
    page.wait_for_timeout(300)
    return page, errors


RECEIPT = """() => { const d = document.querySelector('dialog.receipt');
  return d && d.open ? { ...d.dataset, text: d.innerText, used: Array.from(
    d.querySelectorAll('.receipt__used')).map(c => c.textContent) } : null; }"""


@pytest.mark.parametrize("key", ["scroll", "plain"])
def test_every_figure_is_a_link_and_its_receipt_recomputes_the_claim(pw, built, key):
    page, errors = _open(pw, built[key].html)
    links = page.locator(".receipt-link[data-receipt]")
    assert links.count() == 5
    # "down from 200" is a number no claim backs: it has its own receipt,
    # which says the data holds it (milestone 3, tests/test_receipts_unchecked.py).
    assert page.locator(".receipt-link--data").all_text_contents() == ["200"]
    assert [(el.get_attribute("data-receipt"), el.inner_text()) for el in links.all()] == [
        ("c-pct", "50%"), ("c-pp", "6 points"), ("c-ratio", "more than doubled"),
        ("c-share", "36%"), ("c-value", "150")]
    # The text around a link is untouched.
    assert page.locator("#s-simple h2").inner_text() == "North sales rose 50% between 2020 and 2024"
    want = recomputed(story())
    shown = {
        "c-pct": ["(180 \u2212 120) \u00f7 120 \u00d7 100 = +50%", "Recomputed in your browser just now: +50%."],
        "c-pp": ["(0.36 \u2212 0.3) \u00d7 100 = +6 points", "The story writes \u201c6 points\u201d."],
        "c-ratio": ["170 \u00f7 80 = 2.13 times"],
        "c-share": ["180 \u00f7 500 \u00d7 100 = 36%", "the sum of sales over 3 rows where year is 2024"],
        "c-value": ["Recomputed in your browser just now: 150.", "The South's sales in 2024"],
    }
    for el in links.all():
        cid = el.get_attribute("data-receipt")
        el.scroll_into_view_if_needed()
        el.click()
        page.wait_for_selector("dialog.receipt[open]")
        got = page.evaluate(RECEIPT)
        assert got["receiptClaim"] == cid and got["receiptCheck"] == "ok", (cid, got)
        assert float(got["receiptValue"]) == pytest.approx(want[cid], rel=1e-12), cid
        for line in shown[cid]:
            assert line in got["text"], (cid, line, got["text"])
        assert el.get_attribute("aria-expanded") == "true"
        page.keyboard.press("Escape")
        page.wait_for_timeout(50)
        assert page.evaluate(RECEIPT) is None
        assert el.get_attribute("aria-expanded") == "false"
    assert not errors, errors
    page.close()


def test_the_receipt_shows_the_sentence_the_rows_and_the_cells_it_used(pw, built):
    page, errors = _open(pw, built["scroll"].html)
    page.locator('.receipt-link[data-receipt="c-share"]').click()
    page.wait_for_selector("dialog.receipt[open]")
    got = page.evaluate(RECEIPT)
    assert "Where “36%” comes from" in got["text"]
    assert page.locator("dialog.receipt .receipt__said mark").inner_text() == "36%"
    assert page.locator("dialog.receipt .receipt__said").inner_text() == "North made up 36% of all sales in 2024."
    assert "THE ROWS USED: 3 OF 6" in got["text"].upper()
    assert got["used"] == ["180", "150", "170"]           # the three 2024 sales cells
    rows = page.locator("dialog.receipt .receipt__rows tbody tr")
    assert rows.count() == 3 and "North" in rows.first.inner_text()
    assert "Nothing was fetched" in got["text"]
    assert not errors, errors
    page.close()


def test_keyboard_opens_it_focus_moves_in_and_comes_back(pw, built):
    page, errors = _open(pw, built["scroll"].html)
    link = page.locator('.receipt-link[data-receipt="c-pct"]')
    assert link.get_attribute("role") == "button" and link.get_attribute("tabindex") == "0"
    assert link.get_attribute("aria-haspopup") == "dialog"
    for key in ("Enter", " "):
        link.focus()
        page.keyboard.press(key)
        page.wait_for_selector("dialog.receipt[open]")
        assert page.evaluate("document.querySelector('dialog.receipt').contains(document.activeElement)")
        assert page.evaluate("document.querySelector('dialog.receipt').getAttribute('aria-labelledby')") \
            == "dstory-receipt-title"
        # Tab stays inside the panel (it is modal).
        for _ in range(6):
            page.keyboard.press("Tab")
            assert page.evaluate("(() => { const d = document.querySelector('dialog.receipt'), a = document.activeElement;"
                                 " return d.contains(a) || a === document.body || a === document.documentElement; })()")
        page.keyboard.press("Escape")
        page.wait_for_timeout(60)
        assert page.evaluate("document.activeElement.dataset.receipt") == "c-pct"
    # The close button and a click on the backdrop close it too.
    link.click()
    page.locator("dialog.receipt .receipt__close").click()
    assert page.evaluate(RECEIPT) is None
    link.click()
    page.mouse.click(5, 5)
    page.wait_for_timeout(60)
    assert page.evaluate(RECEIPT) is None
    assert not errors, errors
    page.close()


def test_show_these_rows_opens_the_data_table_with_them_marked(pw, tmp_path):
    """Also past row 50, where the table first shows only a part."""
    data = story()
    filler = [{"region": f"R{i}", "year": "2019", "sales": float(i), "share": 0.0} for i in range(70)]
    data["datasets"]["d"] = filler + data["datasets"]["d"]
    html = dstory.build(data, tmp_path / "p", scenes=JS, vendor=True).html
    page, errors = _open(pw, html)
    page.locator('.receipt-link[data-receipt="c-pct"]').click()
    page.locator("dialog.receipt .receipt__show").click()
    page.wait_for_timeout(150)
    assert page.evaluate(RECEIPT) is None
    panel = page.locator('details[data-scene-data="s-simple"]')
    assert panel.evaluate("d => d.open")
    marked = panel.locator("tr.is-receipt-row")
    assert marked.count() == 2
    assert [r.inner_text().split("\t")[:2] for r in marked.all()] == [["North", "2020"], ["North", "2024"]]
    box = marked.first.bounding_box()
    assert box and 0 <= box["y"] <= 800                       # scrolled into view
    assert page.evaluate("document.activeElement.classList.contains('scene-data__scroll')")
    # Another receipt moves the marks: none are left behind.
    page.locator('.receipt-link[data-receipt="c-pp"]').click()
    page.locator("dialog.receipt .receipt__show").click()
    page.wait_for_timeout(100)
    assert page.locator("tr.is-receipt-row").count() == 2
    assert not errors, errors
    page.close()


def test_without_the_data_panel_the_receipt_still_shows_its_rows(pw, built):
    page, errors = _open(pw, built["plain"].html)
    page.locator('.receipt-link[data-receipt="c-pct"]').click()
    page.wait_for_selector("dialog.receipt[open]")
    assert page.locator("dialog.receipt .receipt__rows tbody tr").count() == 2
    assert page.locator("dialog.receipt .receipt__show").count() == 0
    assert not errors, errors
    page.close()


@pytest.mark.parametrize("w,h", [(390, 844), (320, 568), (844, 390)])
def test_on_a_phone_the_receipt_fits_and_nothing_scrolls_sideways(pw, built, w, h):
    page, errors = _open(pw, built["scroll"].html, w, h)
    for cid in ("c-pct", "c-share"):
        link = page.locator(f'.receipt-link[data-receipt="{cid}"]')
        link.scroll_into_view_if_needed()
        link.click()
        page.wait_for_selector("dialog.receipt[open]")
        box = page.locator("dialog.receipt").bounding_box()
        assert box["x"] >= -1 and box["x"] + box["width"] <= w + 1, box
        assert box["y"] >= -1 and box["y"] + box["height"] <= h + 1, box
        assert page.evaluate("document.documentElement.scrollWidth") <= w
        # Nothing inside is wider than the panel, except the rows, which scroll.
        wide = page.evaluate("""() => { const d = document.querySelector('dialog.receipt'), r = d.getBoundingClientRect();
          return Array.from(d.querySelectorAll('.receipt__inner > *')).filter(n => !n.matches('.receipt__scroll')
            && n.getBoundingClientRect().right > r.right + 1).map(n => n.className); }""")
        assert wide == [], wide
        page.keyboard.press("Escape")
    assert not errors, errors
    page.close()


def test_in_a_deck_a_receipt_opens_and_the_deck_stays_put(pw, built):
    """#76, milestone 2: a click or Enter on a figure opens its receipt and
    does not move the deck; keys inside the panel do not move it either;
    once it is closed, the arrows walk the deck again."""
    page, errors = _open(pw, built["slides"].html, 1280, 720)
    page.wait_for_selector("[data-slide-controls]:not([hidden])", timeout=15000)
    page.wait_for_selector('.receipt-link[data-receipt="c-pct"]', state="attached", timeout=15000)
    page.keyboard.press("ArrowRight")                  # the hero, then the first scene
    page.wait_for_timeout(150)
    at = page.text_content("[data-slide-indicator]")
    link = page.locator('#s-simple .receipt-link[data-receipt="c-pct"]')
    link.click()
    page.wait_for_selector("dialog.receipt[open]")
    assert page.evaluate(RECEIPT)["receiptCheck"] == "ok"
    for key in ("ArrowRight", "PageDown", " ", "End"):
        page.keyboard.press(key)
    page.wait_for_timeout(150)
    assert page.text_content("[data-slide-indicator]") == at
    assert page.locator("dialog.receipt[open]").count() == 1
    page.keyboard.press("Escape")
    page.wait_for_timeout(100)
    assert page.locator("dialog.receipt[open]").count() == 0
    assert page.evaluate("document.activeElement.dataset.receipt") == "c-pct"
    page.keyboard.press("Enter")                       # Enter on the focused figure opens it
    page.wait_for_selector("dialog.receipt[open]")
    assert page.text_content("[data-slide-indicator]") == at
    page.keyboard.press("Escape")
    page.evaluate("document.activeElement.blur()")
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(150)
    assert page.text_content("[data-slide-indicator]") != at
    assert not errors, errors
    page.close()


@pytest.mark.parametrize("theme", ["editorial-noir", "warm-print", "data-fi", "scientific-bright",
                                   "minimal-light", "tech-glow", "brutalist", "playful-pastel"])
def test_the_receipt_is_readable_in_every_theme(pw, tmp_path, theme):
    html = dstory.build(story(theme=theme), tmp_path / theme, scenes=JS, vendor=True).html
    page, errors = _open(pw, html)
    page.locator('.receipt-link[data-receipt="c-pct"]').click()
    page.wait_for_selector("dialog.receipt[open]")
    ratios = page.evaluate("""() => {
      const lum = (c) => { const [r, g, b] = c.match(/[\\d.]+/g).slice(0, 3).map(Number).map(v => {
        v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); });
        return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
      const d = document.querySelector('dialog.receipt');
      const bg = getComputedStyle(d).backgroundColor;
      return Array.from(d.querySelectorAll('.receipt__title, .receipt__said, .receipt__sum dt, .receipt__sum dd, .receipt__equation, .receipt__check, .receipt__rows td, .receipt__show'))
        .map(n => { const a = lum(getComputedStyle(n).color), b = lum(bg);
          return [n.className, (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05), bg]; }); }""")
    assert ratios and all(r >= 4.5 for _, r, _ in ratios), [x for x in ratios if x[1] < 4.5]
    assert not errors, errors
    page.close()


# ---- a custom scene ---------------------------------------------------------

CUSTOM_JS = """window.STORY.register("s-custom", (mount, data, scene) => {
  const p = document.createElement("p");
  p.className = "mark";
  p.append("By hand: ");
  const b = document.createElement("b");
  b.id = "hand"; b.textContent = "150 units";
  p.append(b);
  mount.append(p);
  // The call the README gives: "?." because a deck, `dstory preview` and a
  // story with receipts off have no receipt() to call.
  mount.dataset.ok = String(window.STORY.receipt?.(b, "c-value"));
  mount.dataset.unknown = String(window.STORY.receipt?.(p, "no-such-claim"));
  return null;
});"""


def test_a_custom_scene_can_hand_over_its_own_element(pw, tmp_path):
    data = story()
    data["scenes"].append({"id": "s-custom", "kind": "custom", "dataset": "d"})
    data["claims"][4]["scene"] = "s-custom"
    data["scenes"][2]["commentary"] = "The South slipped behind."
    html = dstory.build(data, tmp_path / "p", scenes={**JS, "s-custom": CUSTOM_JS}, vendor=True,
                        check_claims=False).html
    page, errors = _open(pw, html)
    assert page.get_attribute("#s-custom", "data-ok") == "true"
    assert page.get_attribute("#s-custom", "data-unknown") == "false"
    page.locator("#hand").click()
    page.wait_for_selector("dialog.receipt[open]")
    got = page.evaluate(RECEIPT)
    assert got["receiptClaim"] == "c-value" and got["receiptCheck"] == "ok"
    assert "Where “150 units” comes from" in got["text"]
    assert not errors, errors
    page.close()
    # The same scene where there are no receipts: it draws, and nothing throws.
    # In a deck (#76, milestone 2) the hand-over works as in a scroll story.
    for name, kw, mode in (("off", {"receipts": False}, "scroll"), ("deck", {}, "slides")):
        other = dict(data, meta=dict(data["meta"], mode=mode))
        html = dstory.build(other, tmp_path / name, scenes={**JS, "s-custom": CUSTOM_JS}, vendor=True,
                            check_claims=False, **kw).html
        page, errors = _open(pw, html, 1280, 720)
        page.wait_for_selector("#hand", state="attached", timeout=15000)
        if name == "off":
            assert page.get_attribute("#s-custom", "data-ok") == "undefined"
            assert page.locator(".receipt-link").count() == 0
        else:
            assert page.get_attribute("#s-custom", "data-ok") == "true"
            assert page.locator("#hand.receipt-link").count() == 1
        assert not errors, (name, errors)
        page.close()


# ---- the vetter --------------------------------------------------------------

def _renders(report):
    return next(d for d in report.dimensions if d.name == "Renders correctly")


def test_vet_opens_every_receipt_and_passes_a_clean_story(built):
    pytest.importorskip("playwright.sync_api")
    ok, why = vet.browser_available()
    if not ok:
        pytest.skip(why)
    res = built["scroll"]
    report = vet.vet(res.html, data=res.project / "data.json", browser=True)
    r = _renders(report)
    assert r.passed, r.issues
    assert not [n for n in r.notes if "eceipt" in n], r.notes


def test_vet_passes_a_deck_with_receipts_and_a_ranked_claim(tmp_path):
    """#76, milestone 2: in a deck, every receipt opens without moving it,
    the list at the end has every claim, and the ranking agrees."""
    pytest.importorskip("playwright.sync_api")
    ok, why = vet.browser_available()
    if not ok:
        pytest.skip(why)
    res = dstory.build(_ranked_story("slides"), tmp_path / "p", scenes=JS, vendor=True)
    report = vet.vet(res.html, data=res.project / "data.json", browser=True)
    r = _renders(report)
    assert r.passed, r.issues
    assert not [n for n in r.notes if "eceipt" in n], r.notes


NO_LIST_JS = PAINT % "s-simple" + """
document.addEventListener("DOMContentLoaded", () => setTimeout(() => {
  document.querySelector("details.receipts-index")?.remove();
}, 400));"""


def test_vet_fails_a_missing_list_and_a_ranking_that_does_not_hold(tmp_path):
    pytest.importorskip("playwright.sync_api")
    ok, why = vet.browser_available()
    if not ok:
        pytest.skip(why)
    res = dstory.build(story(), tmp_path / "a", scenes={**JS, "s-simple": NO_LIST_JS}, vendor=True)
    r = _renders(vet.vet(res.html, data=res.project / "data.json", browser=True))
    assert any("list of checked numbers at the end of the story is missing" in i
               for i in r.issues), r.issues
    data = _ranked_story()
    next(c for c in data["claims"] if c["id"] == "c-rank")["from"]["rank"]["is"] = -1
    res = dstory.build(data, tmp_path / "b", scenes=JS, vendor=True, check_claims=False)
    r = _renders(vet.vet(res.html, data=res.project / "data.json", browser=True))
    assert any("'c-rank' ranks it differently in the browser" in i for i in r.issues), r.issues


TAMPER_JS = PAINT % "s-simple" + """
document.addEventListener("DOMContentLoaded", () => setTimeout(() => {
  const h = document.querySelector("#s-simple h2");
  if (h) h.textContent = "North sales rose 80% between 2020 and 2024";
}, 400));"""


def test_vet_fails_a_page_that_shows_another_number_than_data_json(tmp_path):
    """A scene script rewrites the headline in the browser. data.json, the
    claims and every static check still say 50%; the reader sees 80%."""
    pytest.importorskip("playwright.sync_api")
    ok, why = vet.browser_available()
    if not ok:
        pytest.skip(why)
    res = dstory.build(story(), tmp_path / "p", scenes={**JS, "s-simple": TAMPER_JS}, vendor=True)
    static = vet.vet(res.html, data=res.project / "data.json", browser=False)
    assert all(d.passed for d in static.dimensions if not d.skipped)
    report = vet.vet(res.html, data=res.project / "data.json", browser=True)
    r = _renders(report)
    assert not r.passed
    hits = [i for i in r.issues if "should say \"50%\" (claim 'c-pct'), but the page does not" in i]
    assert len(hits) == 1, r.issues                      # said once, not once per viewport


RELAID_JS = PAINT % "s-simple" + """
document.addEventListener("DOMContentLoaded", () => setTimeout(() => {
  const h = document.querySelector("#s-simple h2");
  if (h) h.innerHTML = "North sales <em>rose</em> 50% in four years";
}, 400));"""


def test_vet_notes_a_figure_it_could_not_attach_a_receipt_to(tmp_path):
    """The number is on the page, in text laid out another way: a note."""
    pytest.importorskip("playwright.sync_api")
    ok, why = vet.browser_available()
    if not ok:
        pytest.skip(why)
    res = dstory.build(story(), tmp_path / "p", scenes={**JS, "s-simple": RELAID_JS}, vendor=True)
    report = vet.vet(res.html, data=res.project / "data.json", browser=True)
    r = _renders(report)
    assert not [i for i in r.issues if "eceipt" in i or "should say" in i], r.issues
    notes = [n for n in r.notes if "no receipt could be attached to \"50%\"" in n]
    assert len(notes) == 1 and '"a11y": {"receipts": false}' in notes[0], r.notes


def test_the_audit_reads_a_receipt_that_disagrees_with_its_claim():
    fails, layout, notes = vet._receipt_findings(
        {"supported": True, "marks": [], "opened": [
            {"claim": "a", "open": True, "check": "ok", "value": 50.0, "fits": True, "focus": True, "rows": 2},
            {"claim": "b", "open": True, "check": "differs", "value": 12.0, "fits": True, "focus": True, "rows": 2},
            {"claim": "c", "open": True, "check": "ok", "value": 7.0, "fits": False, "focus": False, "rows": 2},
            {"claim": "d", "open": False},
            {"claim": "e", "open": True, "check": "missing", "value": None, "fits": True, "focus": True, "rows": 0},
        ]}, {"a": 50.0, "b": 12.0, "c": 9.0})
    assert len(fails) == 4 and len(layout) == 2 and not notes
    assert "claim 'b' recomputes 12 in the browser, which is not what the claim states" in fails[0]
    assert "claim 'c' recomputes 7 in the browser; the same data gives 9 here" in fails[1]
    assert "claim 'd' did not open" in fails[2]
    assert "claim 'e' could not recompute" in fails[3]
    assert vet._receipt_findings(None, {}) == ([], [], [])


# ---- #76, milestone 2: rankings, the list at the end, print ------------------

def _ranked_story(mode="scroll"):
    data = story(mode)
    data["claims"].append(
        {"id": "c-rank", "text": "West more than doubled", "value": 2.125, "unit": "ratio",
         "scene": "s-scrolly",
         "from": {"op": "ratio", "after": op("sales", region="West", year="2024"),
                  "before": op("sales", region="West", year="2020"),
                  "rank": {"by": "region", "is": 1}}})
    data["claims"] = [c for c in data["claims"] if c["id"] != "c-ratio"]
    return data


def test_a_ranked_claim_lists_the_ranking_it_was_checked_against(pw, tmp_path):
    html = dstory.build(_ranked_story(), tmp_path / "p", scenes=JS, vendor=True).html
    page, errors = _open(pw, html)
    page.locator('.receipt-link[data-receipt="c-rank"]').first.click()
    page.wait_for_selector("dialog.receipt[open]")
    got = page.evaluate("""() => { const d = document.querySelector('dialog.receipt');
      return { rank: d.dataset.receiptRank,
               items: [...d.querySelectorAll('.receipt__rank-list li')].map(li => li.textContent),
               me: d.querySelector('.receipt__rank-me')?.textContent,
               check: d.querySelector('.receipt__ranking .receipt__check')?.textContent }; }""")
    assert got["rank"] == "ok", got
    assert got["me"].startswith("West") and got["items"][0].startswith("West"), got
    assert len(got["items"]) == len({r["region"] for r in ROWS}), got
    assert "West ranks first of" in got["check"], got
    assert not errors, errors
    page.close()


def test_a_ranking_the_data_no_longer_supports_is_shown_as_wrong(pw, tmp_path):
    data = _ranked_story()
    next(c for c in data["claims"] if c["id"] == "c-rank")["from"]["rank"]["is"] = -1
    html = dstory.build(data, tmp_path / "p", scenes=JS, vendor=True, check_claims=False).html
    page, errors = _open(pw, html)
    page.locator('.receipt-link[data-receipt="c-rank"]').first.click()
    page.wait_for_selector("dialog.receipt[open]")
    assert page.evaluate("document.querySelector('dialog.receipt').dataset.receiptRank") == "differs"
    page.close()


@pytest.mark.parametrize("mode", ["scroll", "slides"])
def test_the_end_of_the_story_lists_every_checked_number(pw, tmp_path, mode):
    html = dstory.build(_ranked_story(mode), tmp_path / mode, scenes=JS, vendor=True).html
    page, errors = _open(pw, html, 1280, 720)
    page.wait_for_selector("details.receipts-index", state="attached", timeout=15000)
    got = page.evaluate("""() => {
      const idx = document.querySelector('details.receipts-index');
      const items = [...idx.querySelectorAll('.receipts-index__claims li[data-receipt-note]')];
      return { summary: idx.querySelector('summary').textContent, open: idx.open,
               notes: items.map(li => li.dataset.receiptNote),
               said: items.map(li => li.querySelector('.receipts-index__said').textContent),
               math: items.map(li => li.querySelector('.receipts-index__math')?.textContent || ''),
               links: [...document.querySelectorAll('[data-scene] .receipt-link[data-receipt]')]
                 .map(a => [a.dataset.receipt, a.dataset.receiptNote]) }; }""")
    marks = receipt_marks(_ranked_story(mode))
    claims = list(dict.fromkeys(m["claim"] for m in marks))
    others = unchecked_marks(_ranked_story(mode))          # milestone 3: "down from 200"
    assert [(m["said"], m["kind"]) for m in others] == [("200", "data")]
    assert got["summary"] == (f"How the {len(claims) + len(others)} numbers in this story "
                              "were checked")
    assert not got["open"] and got["notes"] == [str(i + 1) for i in range(len(claims))]
    texts = {c["id"]: c["text"] for c in _ranked_story()["claims"]}
    assert got["said"] == [texts[c] for c in claims]
    assert "= +50%" in got["math"][0] and "After:" in got["math"][0], got["math"][0]
    assert "West ranks first of" in " ".join(got["math"]), got["math"]
    # Each figure carries its claim's number.
    assert all(n == str(claims.index(c) + 1) for c, n in got["links"]), got["links"]
    # The proof opens from the list, and in a deck the deck stays put.
    if mode == "slides":
        page.keyboard.press("End")
        page.wait_for_timeout(150)
    at = page.text_content("[data-slide-indicator]") if mode == "slides" else None
    page.locator("details.receipts-index > summary").click()
    page.locator('.receipts-index__proof[data-receipt="c-share"]').click()
    page.wait_for_selector("dialog.receipt[open]")
    assert page.evaluate(RECEIPT)["receiptCheck"] == "ok"
    assert "North made up 36% of all sales in 2024." in page.evaluate(RECEIPT)["text"]
    if mode == "slides":
        assert page.text_content("[data-slide-indicator]") == at
    assert not errors, errors
    page.close()


def test_print_shows_footnote_numbers_and_the_arithmetic(pw, tmp_path):
    html = dstory.build(story(), tmp_path / "p", scenes=JS, vendor=True).html
    page, errors = _open(pw, html)
    page.emulate_media(media="print")
    page.evaluate("window.dispatchEvent(new Event('beforeprint'))")
    got = page.evaluate("""() => ({
      after: getComputedStyle(document.querySelector('.receipt-link[data-receipt="c-pct"]'), '::after').content,
      open: document.querySelector('details.receipts-index').open,
      proof: getComputedStyle(document.querySelector('.receipts-index__proof')).display,
      math: getComputedStyle(document.querySelector('.receipts-index__math')).display })""")
    assert got["after"] == '"1"' and got["open"] and got["proof"] == "none", got
    assert got["math"] != "none", got
    page.evaluate("window.dispatchEvent(new Event('afterprint'))")
    assert page.evaluate("document.querySelector('details.receipts-index').open") is False
    page.emulate_media(media="screen")
    assert page.evaluate("getComputedStyle(document.querySelector('.receipt-link'), '::after').content") \
        in ("none", "normal")
    assert not errors, errors
    page.close()
