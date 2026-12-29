"""Receipts, milestone 3 (#76): a receipt for the numbers no claim backs.

A figure a claim backs links to its proof (milestones 1 and 2). Every other
figure in those scenes now has a receipt too, so the reader can tell what was
checked from what was not: "In the data" with the row that holds it, or "Not
checked against the data". The bundle decides which with the strict check's
own readers (receipts.unchecked_marks); the runtime shows it; the vetter
opens each one in a browser.
"""
from __future__ import annotations

import copy
import importlib
import json
import re

import pytest

from dstory.bundle import bundle
from dstory.receipts import MATCHED_ROWS, receipt_marks, unchecked_marks

vet = importlib.import_module("dstory.vet")

ROWS = [
    {"source": "Coal", "year": 2000, "share_pct": 31.8},
    {"source": "Coal", "year": 2024, "share_pct": 0.7},
    {"source": "Wind", "year": 2000, "share_pct": 0.3},
    {"source": "Wind", "year": 2024, "share_pct": 29.3},
    {"source": "Gas", "year": 2000, "share_pct": 39.3},
    {"source": "Gas", "year": 2024, "share_pct": 30.4},
]
CLAIM = {"id": "c-coal", "text": "Coal's share fell 31.1 points between 2000 and 2024",
         "value": -31.1, "unit": "pp", "scene": "s-coal",
         "from": {"op": "pp", "dataset": "mix",
                  "after": {"sum": "share_pct", "where": {"year": 2024, "source": "Coal"}},
                  "before": {"sum": "share_pct", "where": {"year": 2000, "source": "Coal"}}}}
COMMENTARY = ("In 2000 coal made 31.8% of Britain's electricity; by 2024 wind made 29.3%. "
              "Coal had powered the grid for 142 years.")
PAINT = """window.STORY.register("%s", (mount) => {
  const box = document.createElement("div");
  box.className = "mark"; box.textContent = "chart";
  box.style.cssText = "min-height:140px;display:grid;place-items:center;";
  mount.append(box);
  return null;
});"""


def story(mode: str = "scroll", commentary: str = COMMENTARY, **scene) -> dict:
    return {
        "meta": {"title": "Britain quit coal", "published": "2026-12-29", "mode": mode,
                 "sources": [{"name": "Ember"}]},
        "datasets": {"mix": copy.deepcopy(ROWS)},
        "claims": [copy.deepcopy(CLAIM)],
        "scenes": [{"id": "s-coal", "kind": "simple", "dataset": "mix",
                    "headline": CLAIM["text"] + ".", "commentary": commentary,
                    "alt": "Coal's share of UK electricity, 2000 and 2024.",
                    "source_line": "Ember", **scene}],
    }


def kinds(data: dict) -> list[tuple[str, str]]:
    return [(m["said"], m["kind"]) for m in unchecked_marks(data)]


# ---------- which numbers, and what was found ----------

def test_each_number_no_claim_backs_says_what_was_found():
    data = story()
    marks = unchecked_marks(data)
    assert [(m["said"], m["kind"]) for m in marks] == [
        ("31.8%", "data"), ("29.3%", "data"), ("142", "none")]
    coal, wind, _ = marks
    assert (coal["dataset"], coal["rows"], coal["columns"]) == ("mix", [0], ["share_pct"])
    assert wind["rows"] == [3]
    # Offsets are into the scene's own text, like a claim's receipt.
    for m in marks:
        assert COMMENTARY[m["start"]:m["end"]] == m["said"]
        assert m["field"] == "commentary"


def test_the_claims_own_figure_is_not_marked_twice():
    data = story()
    claimed = {(m["field"], m["start"]) for m in receipt_marks(data)}
    assert claimed == {("headline", CLAIM["text"].index("31.1"))}
    assert not any(m["field"] == "headline" for m in unchecked_marks(data))


def test_a_change_no_claim_backs_is_not_checked_even_when_the_data_holds_the_number():
    # "rose 29.3%" is a change; 29.3 being a share in the data proves nothing.
    data = story(commentary="Wind rose 29.3% in a year.")
    assert kinds(data) == [("29.3%", "none")]


def test_dates_list_numbers_and_plain_numbers_are_left_alone():
    data = story(commentary="On 30 September 2024 the last plant shut, in COVID-19 "
                            "times. Ratcliffe ran 4 units.", plain_numbers=["4"])
    assert kinds(data) == []


def test_a_number_many_rows_hold_is_in_the_data_without_rows():
    rows = [{"source": f"S{i}", "year": 2024, "share_pct": 5.0} for i in range(MATCHED_ROWS + 2)]
    data = story(commentary="Each source made 5% of the total.")
    data["datasets"]["mix"] = rows + copy.deepcopy(ROWS)
    (m,) = unchecked_marks(data)
    assert m["kind"] == "data" and "rows" not in m


def test_a_total_or_share_worked_out_from_the_data_is_in_the_data():
    data = story(commentary="In 2000 the three made 71.4 in all.")     # 31.8 + 0.3 + 39.3
    (m,) = unchecked_marks(data)
    assert m["said"] == "71.4" and m["kind"] == "data" and "rows" not in m


def test_spelled_out_percents_keep_the_offsets_right():
    data = story(commentary="Coal fell ninety percent, and gas made 30.4% in 2024.")
    marks = unchecked_marks(data)
    text = data["scenes"][0]["commentary"]
    gas = next(m for m in marks if m["said"] == "30.4%")
    assert text[gas["start"]:gas["end"]] == "30.4%"
    assert gas["kind"] == "data"
    assert all(text[m["start"]:m["end"]] == m["said"] for m in marks)


def test_receipts_off_and_stories_without_a_backed_claim_have_none():
    assert unchecked_marks(story(a11y={"receipts": False})) == []
    data = story()
    data["claims"] = []
    assert unchecked_marks(data) == []


def test_the_bundle_carries_them(tmp_path):
    from dstory.scaffold import init, write_scene
    p = init(tmp_path / "s", brand="editorial-noir", title="t")
    (p / "data.json").write_text(json.dumps(story()), encoding="utf-8")
    write_scene(p, "s-coal", PAINT % "s-coal")
    html = bundle(p).out.read_text(encoding="utf-8")
    got = json.loads(re.search(r"window\.__DSTORY_UNCHECKED__ = (\[.*?\]);\n", html).group(1))
    assert [m["said"] for m in got] == ["31.8%", "29.3%", "142"]


def test_what_dstory_draft_writes_has_no_unchecked_number():
    pd = pytest.importorskip("pandas")
    import dstory
    df = pd.DataFrame({"year": [2020, 2021, 2022, 2023] * 2,
                       "region": ["North"] * 4 + ["South"] * 4,
                       "sales": [10, 14, 13, 20, 8, 9, 12, 11]})
    d = dstory.draft(df, title="Sales")
    assert [m for m in unchecked_marks(d.story) if m["kind"] == "none"] == []


# ---------- the vetter's reading of the browser audit ----------

def _findings(**audit):
    return vet._receipt_findings({"supported": True, **audit}, {})


def test_the_audit_fails_a_receipt_that_says_the_wrong_thing():
    fails, _, _ = _findings(openedOthers=[
        {"said": "142", "scene": "s", "kind": "figure", "open": True, "want": "none",
         "got": "data", "fits": True, "focus": True}])
    assert fails == ["the receipt for \"142\" in scene 's' says the number is 'data'; the "
                     "bundle found it 'none'."]


def test_the_audit_fails_a_receipt_that_does_not_open_or_a_list_that_leaves_one_out():
    fails, _, _ = _findings(
        openedOthers=[{"said": "31.8%", "scene": "s", "kind": "list", "open": False}],
        index={"present": True, "want": [], "listed": [], "others": 3, "listedOthers": 2})
    assert "the list at the end of the story leaves out 1 of the 3 numbers no claim backs." in fails
    assert ("the receipt for \"31.8%\" in scene 's' did not open from the list at the end of "
            "the story.") in fails


def test_the_audit_notes_a_number_it_could_not_attach_a_receipt_to():
    _, _, notes = _findings(others=[{"said": "142", "scene": "s", "kind": "none",
                                     "placed": False, "onPage": True}])
    assert "cannot see whether it was checked" in notes[0]


# ---------- in the browser ----------

@pytest.fixture(scope="module")
def pw():
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as e:  # pragma: no cover - no browser installed
            pytest.skip(f"no Chromium: {e}")
        yield browser
        browser.close()


def _build(tmp_path, data, name="s"):
    from dstory.scaffold import init, write_scene
    p = init(tmp_path / name, brand="editorial-noir", title="t",
             mode=data["meta"].get("mode", "scroll"), overwrite=True)
    (p / "data.json").write_text(json.dumps(data), encoding="utf-8")
    write_scene(p, "s-coal", PAINT % "s-coal")
    return bundle(p).out


def _open(pw, html, w=1280, h=800):
    page = pw.new_page(viewport={"width": w, "height": h})
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(html.as_uri())
    page.wait_for_function("document.querySelectorAll('.receipt-link').length >= 4", timeout=10000)
    if page.evaluate("document.body.classList.contains('story-mode--slides')"):
        page.wait_for_selector("[data-slide-controls]:not([hidden])", timeout=15000)
        page.keyboard.press("ArrowRight")              # the hero, then the scene
    else:
        page.locator("#s-coal").scroll_into_view_if_needed()
    page.wait_for_timeout(400)                         # the scene becomes current
    return page, errors


PANEL = """() => { const d = document.querySelector('dialog.receipt');
  return d && d.open ? {kind: d.dataset.receiptKind || null, check: d.dataset.receiptCheck,
    title: d.querySelector('.receipt__title').textContent,
    text: d.innerText, rows: d.querySelectorAll('.receipt__rows tbody tr').length,
    used: [...d.querySelectorAll('.receipt__used')].map(c => c.textContent),
    focus: d.contains(document.activeElement)} : null }"""


def test_each_number_is_a_link_that_says_what_was_found(pw, tmp_path):
    page, errors = _open(pw, _build(tmp_path, story()))
    links = page.evaluate("""[...document.querySelectorAll('.receipt-link')].map(a => [
        a.textContent, a.dataset.receiptKind || 'claim', a.dataset.receiptNote, a.title])""")
    assert links == [
        ["31.1 points", "claim", "1", "Show how this number was worked out"],
        ["31.8%", "data", "2", "Show where this number is in the data"],
        ["29.3%", "data", "3", "Show where this number is in the data"],
        ["142", "none", "4", "Not checked against the data"]]
    # Before any hover: the unchecked figure looks different: a dashed underline.
    style = page.evaluate("getComputedStyle(document.querySelector('.receipt-link--none'))"
                          ".textDecorationStyle")
    assert style == "dashed"
    page.locator(".receipt-link--data").first.click()
    got = page.evaluate(PANEL)
    assert got["kind"] == "data" and got["check"] == "matched"
    assert got["title"] == "Where “31.8%” comes from"
    assert "In the data. This number is in this row of the scene’s data." in got["text"]
    assert got["rows"] == 1 and got["used"] == ["31.8"]
    page.keyboard.press("Escape")
    page.locator(".receipt-link--none").click()
    got = page.evaluate(PANEL)
    assert got["kind"] == "none" and got["check"] == "unchecked"
    assert got["title"] == "“142” was not checked"
    assert "Not checked against the data." in got["text"]
    assert "Coal had powered the grid for 142 years." in got["text"]   # the sentence
    assert got["rows"] == 0
    assert errors == []
    page.close()


def test_keyboard_opens_it_and_focus_comes_back(pw, tmp_path):
    page, _ = _open(pw, _build(tmp_path, story()))
    link = page.locator(".receipt-link--none")
    link.focus()
    page.keyboard.press("Enter")
    assert page.evaluate(PANEL)["focus"] is True
    assert link.get_attribute("aria-expanded") == "true"
    page.keyboard.press("Escape")
    assert page.evaluate("document.activeElement.dataset.receiptKind") == "none"
    # The dialog's close event, which resets aria-expanded, is a task queued
    # after the Escape: wait for it (CI's runners are slower than a laptop).
    page.wait_for_function("document.querySelector('.receipt-link--none')"
                           ".getAttribute('aria-expanded') === 'false'", timeout=3000)
    page.close()


def test_show_this_row_opens_the_data_table_with_it_marked(pw, tmp_path):
    page, _ = _open(pw, _build(tmp_path, story()))
    page.locator(".receipt-link--data").nth(1).click()
    page.get_by_role("button", name="Show this row in the data table").click()
    marked = page.evaluate("""[...document.querySelectorAll('.scene-data tr.is-receipt-row')]
        .map(tr => tr.textContent)""")
    assert len(marked) == 1 and "Wind" in marked[0] and "29.3" in marked[0]
    page.close()


def test_the_list_at_the_end_has_them_after_the_claims(pw, tmp_path):
    page, _ = _open(pw, _build(tmp_path, story()))
    idx = page.evaluate("""(() => { const d = document.querySelector('details.receipts-index');
        d.open = true;
        return {summary: d.querySelector('summary').textContent,
                head: (d.querySelector('.receipts-index__head') || {}).textContent,
                others: [...d.querySelectorAll('.receipts-index__others li')].map(li =>
                    [li.dataset.receiptNote, li.dataset.receiptKind, li.innerText])}; })()""")
    assert idx["summary"] == "How the 4 numbers in this story were checked (1 was not)"
    assert idx["head"] == "Not worked out by a claim"
    assert [o[:2] for o in idx["others"]] == [["2", "data"], ["3", "data"], ["4", "none"]]
    assert idx["others"][2][2].startswith("“142” in “Coal had powered the grid for 142 years.” "
                                          "Not checked against the data")
    page.locator(".receipts-index__others li").nth(2).get_by_role("button", name="Why").click()
    assert page.evaluate(PANEL)["kind"] == "none"
    page.close()


def test_in_a_deck_they_open_and_the_deck_stays_put(pw, tmp_path):
    page, _ = _open(pw, _build(tmp_path, story(mode="slides")), 1280, 720)
    at = page.text_content("[data-slide-indicator]")
    page.locator(".receipt-link--none").click()
    assert page.evaluate(PANEL)["kind"] == "none"
    for key in ("ArrowRight", "PageDown", " "):
        page.keyboard.press(key)
    page.wait_for_timeout(150)
    assert page.text_content("[data-slide-indicator]") == at
    page.keyboard.press("Escape")
    assert page.evaluate("document.activeElement.dataset.receiptKind") == "none"
    page.close()


def test_print_numbers_them_after_the_claims(pw, tmp_path):
    page, _ = _open(pw, _build(tmp_path, story()))
    page.emulate_media(media="print")
    after = page.evaluate("""[...document.querySelectorAll('.receipt-link')].map(a =>
        getComputedStyle(a, '::after').content)""")
    assert after == ['"1"', '"2"', '"3"', '"4"']
    page.close()


def test_vet_opens_every_one_and_passes_the_story(tmp_path):
    pytest.importorskip("playwright.sync_api")
    data = story()
    html = _build(tmp_path, data)
    report = vet.vet(html, data=tmp_path / "s" / "data.json", browser=True)
    renders = next(d for d in report.dimensions if d.name == "Renders correctly")
    assert renders.passed, renders.issues
    assert not [n for n in renders.notes if "receipt" in n and "142" in n]
