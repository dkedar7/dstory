"""The closed-world number check (#75, milestone 1).

Every number a reader sees must be accounted for by a claim tied to its
scene, by a value in the scene's data, or by the author (`plain_numbers`),
or be an ordinary label (a date, "Section 230", "Step 2"). What is left is
noted, whatever the wording. Notes only: nothing here fails a build.
"""
from __future__ import annotations

import copy
import glob
import importlib
import json
from pathlib import Path

import pytest

import dstory
from dstory import Story

vet = importlib.import_module("dstory.vet")
ROOT = Path(__file__).resolve().parent.parent

REGIONS = [
    {"region": "North", "sales": 4150, "share": 41.5},
    {"region": "South", "sales": 2716, "share": 27.16},
    {"region": "East", "sales": 2134, "share": 21.34},
    {"region": "West", "sales": 1000, "share": 10.0},
]
YEARS = [{"year": y, "value": v} for y, v in
         [(2000, 2.9), (2005, 4.1), (2010, 5.6), (2015, 7.2), (2020, 8.1), (2024, 8.716)]]


def story(commentary: str = "", *, headline: str = "North leads on sales", alt: str = "",
          title: str = "Sales by region", claims: list | None = None, rows: list | None = None,
          **scene) -> dict:
    return {
        "meta": {"title": title, "sources": [{"name": "Example data"}]},
        "datasets": {"d": copy.deepcopy(REGIONS if rows is None else rows)},
        "scenes": [{"id": "s1", "kind": "simple", "dataset": "d", "headline": headline,
                    "commentary": commentary, "alt": alt, **scene}],
        "claims": [{"id": "c1", "text": "North leads on sales", "value": 4150, "scene": "s1",
                    "from": {"op": "value", "of": {"sum": "sales", "where": {"region": "North"}}}}]
        if claims is None else claims,
    }


def left(data: dict) -> list[str]:
    """What the check reports, flattened: ['scene 's1': "2,700"', ...]."""
    return [f"{where}: {x}" for where, said in vet.unaccounted_numbers(data) for x in said]


# ---- ordinary numbers stay quiet -------------------------------------------

ORDINARY = [
    "In 2015 the law changed, and again in 2021.",
    "On March 3, 2021 the rule took effect.",
    "The 3 March deadline passed; so did the one on Dec. 25.",
    "Section 230 protects platforms.",
    "See Figure 2 and Table 1 for detail.",
    "Step 2 is the hard part.",
    "COVID-19 changed how people commute.",
    "The F-16 programme was cut after 9/11.",
    "The helpline is open 24/7.",
    "The meeting ran from 9:30 to 11:00.",
    "It ranked No. 1 in its class, and stayed #1.",
    "The office at 10 Downing Street confirmed it.",
    "Adults aged 65 and over were left out.",
    "Most buyers are 18-24 year-olds.",
    "A 30-year-old buyer is typical.",
    "The 2023-24 season was the best yet.",
    "Type 2 diabetes is rising.",
    "The S&P 500 was flat, like the Fortune 500 list.",
    "The G7 met in June to discuss CO2 and PM2.5.",
    "The 1990s were different; so is the 21st century.",
    "It made the top-10 list in the mid-2010s.",
    "A footnote [3] explains the method.",
    "At 5 p.m. the market closed.",
    "Phase 3 trials began, and Chapter 11 followed.",
    "Take Route 66 to Exit 12.",
    "Gas moved from rank 2 to rank 1.",
    "Pre-2008 figures are not comparable.",
    "Sales are up, as page 4 of the report shows.",
    "The campaign ran Mar 9–15, 2026, and again March 23-29.",
]


@pytest.mark.parametrize("sentence", ORDINARY)
def test_ordinary_numbers_are_left_alone(sentence):
    assert left(story(sentence)) == []


def test_a_list_is_not_a_set_of_statistics():
    assert left(story("1. North leads.\n2. West trails.\n(3) East is steady.")) == []


# ---- numbers nothing accounts for are reported -----------------------------

@pytest.mark.parametrize("sentence, said", [
    ("It sold 2,700 units last year.", '"2,700"'),
    ("Revenue hit $9.3M.", '"$9.3M"'),
    ("Fifty-five percent of buyers came back.", '"55 percent"'),
    ("Some 31% of users agreed.", '"Some 31%"'),
    ("Each day 40 people sign up.", '"40"'),
    ("The plan covers 7 regions.", '"7"'),
    ("That is a gap of 3,150.", '"3,150"'),
    ("Prices sit near 1.5 dollars.", '"1.5"'),
])
def test_an_unaccounted_number_is_reported(sentence, said):
    assert left(story(sentence)) == [f"scene 's1': {said}"]


@pytest.mark.parametrize("sentence, said", [
    ("Highest: 39. Lowest: 0.58.", ['"39"', '"0.58"']),         # not a numbered list
    ("The average age is 34.2 here.", ['"34.2"']),               # an age can be a statistic
    ("Average age 34.2, up from last year.", ['"34.2"']),
    ("In May 40 people left.", ['"40"']),                        # not a day of the month
    ("They sold 4,150 in March and 77 June orders.", ['"77"']),
])
def test_a_quantity_that_looks_like_a_label_is_still_checked(sentence, said):
    assert left(story(sentence)) == [f"scene 's1': {x}" for x in said]


def test_a_label_value_list_is_checked():
    # telegraphic alt text: every figure is a statistic
    out = left(story(alt="Bar chart: North 4,150, South 2,716, East 2,134, West 9,100."))
    assert out == ["scene 's1': \"9,100\""]


def test_each_number_is_reported_once_and_in_order():
    out = left(story("It sold 2,700 units. Then 2,700 more, and 88 after that."))
    assert out == ["scene 's1': \"2,700\"", "scene 's1': \"88\""]


# ---- the data accounts for numbers -----------------------------------------

@pytest.mark.parametrize("sentence", [
    "North sold 4,150 and West 1,000.",                 # cells
    "North sold about 4,000.",                           # a hedge: within a tenth
    "North sold 4.2K, or $4.15 thousand.",               # compact
    "The 4 regions sold 10,000 in all.",                 # row count, column total
    "The average region sold 2,500.",                    # mean
    "The median region sold 2,425.",                     # median
    "North holds 41.5% of sales, West 10%.",             # each row's share of the total
    "South's share is 27 percent.",                      # rounded as written
])
def test_data_values_account_for_numbers(sentence):
    assert left(story(sentence)) == []


def test_text_cells_column_names_and_groups_count_as_data():
    rows = [{"group": "65+", "q": "Q3 2024", "kind": "a", "1960": 10, "2023": 30},
            {"group": "18-24", "q": "Q4 2024", "kind": "a", "1960": 20, "2023": 50},
            {"group": "25-64", "q": "Q4 2024", "kind": "b", "1960": 5, "2023": 15}]
    ok = ("The 65+ group and the 18 to 24 group differ. Kind a totals 80 in 2023 across "
          "2 groups; the 2 kinds split 84% to 16%.")
    assert left(story(ok, rows=rows)) == []
    assert left(story("Kind a totals 85.", rows=rows)) == ["scene 's1': \"85\""]


def test_rounding_follows_what_is_written():
    assert left(story("It reached 8.7 by 2024.", rows=YEARS)) == []
    assert left(story("It reached 8.72 by 2024.", rows=YEARS)) == []
    assert left(story("It reached 8.9 by 2024.", rows=YEARS)) == ["scene 's1': \"8.9\""]
    assert left(story("It goes from 2.9 to 18.7.", rows=YEARS)) == ["scene 's1': \"18.7\""]


# ---- claims account for numbers --------------------------------------------

def claim(value, unit=None, text="x", **extra):
    return {"id": "c", "text": text, "value": value, "scene": "s1", **({"unit": unit} if unit else {}),
            **extra}


@pytest.mark.parametrize("c, sentence", [
    (claim(200.0, "pct"), "Output is now 3 times its old level, a 200% rise."),
    (claim(-75.0, "pct"), "It is 4 times smaller: a 75% fall."),
    (claim(-31.1, "pp"), "A swing of 31 points."),
    (claim(0.25, "ratio"), "It kept 25% of its value, down 75%."),
    (claim(28.6, "ratio"), "A 29-fold gap."),
    (claim(0.43, from_={"op": "share"}), "The largest share: 43%."),
    (claim(52.5, from_={"op": "share"}), "The largest share: 52.5%."),
    (claim(8716.0, from_={"op": "value"}), "It stands at 8.7K."),
])
def test_a_claim_accounts_for_its_value_however_it_is_stated(c, sentence):
    c = dict(c)
    if "from_" in c:
        c["from"] = c.pop("from_")
    data = story(sentence, claims=[c], rows=[{"k": "a", "v": 1.0}])
    assert left(data) == []


def test_a_claim_on_another_scene_does_not_account_for_this_one():
    data = story("Sales fell 12 points here.")
    data["scenes"].append({"id": "s2", "kind": "simple", "dataset": "d",
                           "headline": "West trails", "commentary": "The gap is 12 points."})
    data["claims"].append({"id": "c2", "text": "Sales fell 12 points here.", "value": -12.0,
                           "unit": "pp", "scene": "s1"})
    # s1 has the claim; s2 states the same figure with nothing behind it
    assert left(data) == ["scene 's2': \"12\""]


# ---- periods and stretches of time -----------------------------------------

def test_a_period_must_lie_inside_the_data():
    assert left(story("Between 2000 and 2024 it tripled.", rows=YEARS,
                      claims=[claim(200.0, "pct")])) == []
    out = left(story("Between 1990 and 2024 it tripled.", rows=YEARS, claims=[claim(200.0, "pct")]))
    assert out == ["scene 's1': \"1990\" (the data runs 2000 to 2024)"]
    out = left(story(alt="Line chart, 2000-2030.", rows=YEARS))
    assert out == ["scene 's1': \"2030\" (the data runs 2000 to 2024)"]


def test_a_single_year_is_a_date_even_outside_the_data():
    assert left(story("The company that called it a cancer in 2001 now ships it. "
                      "The target year is 2050.", rows=[{"year": 2014, "v": 1},
                                                        {"year": 2024, "v": 2}])) == []


def test_a_stretch_of_time_is_held_against_the_span_of_the_data():
    assert left(story("In 24 years it tripled; the last 2 decades did most of it.",
                      rows=YEARS, claims=[claim(200.0, "pct")])) == []
    out = left(story("In 40 years it tripled.", rows=YEARS, claims=[claim(200.0, "pct")]))
    assert out == ["scene 's1': \"40\""]
    # ISO dates count as time too
    monthly = [{"month": f"2024-{m:02d}-01", "v": m} for m in range(1, 13)]
    assert left(story("Over 11 months it rose.", rows=monthly)) == []


# ---- the author's escape hatch ---------------------------------------------

def test_plain_numbers_on_the_scene():
    text = "Microsoft 365 subscribers passed 90 on Windows 11."
    assert left(story(text)) == ["scene 's1': \"365\"", "scene 's1': \"90\"", "scene 's1': \"11\""]
    assert left(story(text, plain_numbers=["Microsoft 365", "Windows 11"])) == ["scene 's1': \"90\""]
    assert left(story(text, plain_numbers=["Microsoft 365", "windows 11", 90])) == []
    # a bare number marks that number, not every number that contains it
    assert left(story("It sold 90 and then 1,900.", plain_numbers=["90"])) == ["scene 's1': \"1,900\""]


def test_plain_numbers_for_the_whole_story():
    data = story("The 1.5 degree target stands.", title="Holding to 1.5 degrees")
    assert left(data) == ["the title: \"1.5\"", "scene 's1': \"1.5\""]
    data["meta"]["vet"] = {"plain_numbers": ["1.5 degree"]}
    assert left(data) == []


def test_the_schema_knows_both_keys():
    data = story("Microsoft 365 grew.", plain_numbers=["Microsoft 365", 42])
    data["meta"]["vet"] = {"plain_numbers": ["1.5 degree", 230]}
    s = Story.model_validate(data)
    assert s.scenes[0].plain_numbers == ["Microsoft 365", 42]
    assert s.meta.vet.plain_numbers == ["1.5 degree", 230]
    from dstory.schema import unknown_key_hints
    assert unknown_key_hints(data) == []


# ---- the title and the deck ------------------------------------------------

TRIPLED = [claim(200.0, "pct", text="It tripled between 2000 and 2024")]


def test_a_change_in_the_title_must_fit_some_claim():
    ok = story(title="Emissions per person tripled", rows=YEARS, claims=TRIPLED,
               headline="It tripled between 2000 and 2024")
    assert left(ok) == []
    bad = copy.deepcopy(ok)
    bad["meta"]["title"] = "Emissions per person quadrupled"
    assert left(bad) == ["the title: \"quadrupled\""]
    bad["meta"]["title"] = "Emissions per person fell 40%"
    assert left(bad) == ["the title: \"fell 40%\""]
    bad["meta"]["title"] = "Emissions per person"
    bad["meta"]["deck"] = "It rose 12 points, to 9.9 tonnes."
    assert left(bad) == ["the deck: \"rose 12 points\"", "the deck: \"9.9\""]


def test_a_number_in_the_title_may_come_from_any_dataset():
    data = story(title="How 4 regions sold 10,000 units")
    assert left(data) == []
    data["meta"]["title"] = "How 4 regions sold 12,000 units"
    assert left(data) == ["the title: \"12,000\""]


# ---- scope -----------------------------------------------------------------

def test_a_story_with_no_claims_is_not_checked():
    data = story("It sold 2,700 units.", claims=[])
    assert vet.unaccounted_numbers(data) == []
    notes = vet.check_data_fidelity("", data).notes
    assert not any(n.startswith(vet.UNACCOUNTED_NOTE) for n in notes)


def test_a_scene_with_no_claims_is_held_against_its_data():
    data = story()
    data["scenes"].append({"id": "s2", "kind": "simple", "dataset": "d", "headline": "West",
                           "commentary": "West sold 1,000; East sold 2,200."})
    assert left(data) == ["scene 's2': \"2,200\""]


def test_a_text_scene_is_held_against_the_whole_story():
    data = story()
    data["datasets"]["other"] = [{"k": "a", "v": 77}]
    data["scenes"].insert(0, {"id": "intro", "kind": "simple", "headline": "Four regions",
                              "commentary": "North sold 4,150. Elsewhere, 77. Nobody sold 5,555."})
    assert left(data) == ["scene 'intro': \"5,555\""]


def test_hidden_text_is_not_read():
    data = story("It sold 2,700 units.", chrome=False, alt="Bar chart of sales.")
    assert left(data) == []


def test_what_another_check_already_said_is_not_said_twice():
    # drift: the scene says "fell 13 points" against a -31.1 point claim
    data = story("Coal share fell 13 points.", headline="Coal",
                 claims=[claim(-31.1, "pp", text="Coal share fell 31 points")])
    r = vet.check_data_fidelity("", data)
    assert any("fell 13 points" in i for i in r.issues)
    assert not any(n.startswith(vet.UNACCOUNTED_NOTE) for n in r.notes)
    # a change in a scene with no claims has its own note (#71)
    data = story()
    data["scenes"].append({"id": "s2", "kind": "simple", "dataset": "d", "headline": "West",
                           "commentary": "West fell 55% in a year."})
    r = vet.check_data_fidelity("", data)
    assert any(n.startswith(vet.UNCHECKED_PROSE_NOTE) and "fell 55%" in n for n in r.notes)
    assert not any(n.startswith(vet.UNACCOUNTED_NOTE) for n in r.notes)


# ---- how it is reported ----------------------------------------------------

def test_it_is_one_note_and_never_a_failure(tmp_path):
    data = story("It sold 2,700 units and 88 more.", title="How 4 regions sold 12,000 units")
    r = vet.check_data_fidelity("", data)
    assert r.passed
    notes = [n for n in r.notes if n.startswith(vet.UNACCOUNTED_NOTE)]
    assert len(notes) == 1
    assert 'the title says "12,000"' in notes[0]
    assert "scene 's1' says \"2,700\", \"88\"" in notes[0]
    assert "plain_numbers" in notes[0] and "compute_claim" in notes[0]

    # bundle repeats it as a warning; the build still succeeds
    res = dstory.build(data, tmp_path / "p", vet=False)
    assert any(w.startswith(vet.UNACCOUNTED_NOTE) for w in res.bundle.warnings)
    assert Path(res.html).is_file()


def test_a_long_list_is_cut_short():
    data = story(" ".join(f"It sold {1111 * i:,} units." for i in range(1, 8)))
    for i in range(2, 10):
        data["scenes"].append({"id": f"s{i}", "kind": "simple", "dataset": "d", "headline": "x",
                               "commentary": f"A stray {7000 + i}."})
    note = next(n for n in vet.check_data_fidelity("", data).notes
                if n.startswith(vet.UNACCOUNTED_NOTE))
    assert "(and 3 more)" in note and "and 3 more place(s)" in note
    assert len(note) < 900


# ---- no false alarms on what dstory itself writes --------------------------

DOCS = sorted(glob.glob(str(ROOT / "docs" / "**" / "*.html"), recursive=True))
CSVS = sorted(glob.glob(str(ROOT / "docs" / "**" / "*.csv"), recursive=True))


# The focus example says one true number its data cannot check, so the page
# shows a receipt of each kind (#76, milestone 3). Nothing else may.
ON_PURPOSE = {"britain-up-close.html": [("scene 'mix'", ['"142"'])]}


def test_every_story_in_the_docs_is_clean():
    seen = 0
    for path in DOCS:
        data = vet.embedded_data(Path(path).read_text(encoding="utf-8"))
        if not data:
            continue
        seen += 1
        assert vet.unaccounted_numbers(data) == ON_PURPOSE.get(Path(path).name, []), path
    assert seen >= 6


@pytest.mark.parametrize("csv", CSVS, ids=[Path(c).stem for c in CSVS])
def test_every_draft_of_the_docs_data_is_clean(csv):
    pd = pytest.importorskip("pandas")
    d = dstory.draft(pd.read_csv(csv), title="A drafted story", source="Example")
    assert vet.unaccounted_numbers(d.story) == []
    assert len(CSVS) >= 7


def test_a_trimmed_draft_marks_its_own_counts():
    """Past a chart's row limit, draft says "the 11 largest of 15 ... values".
    The 15 is not in the trimmed dataset, so draft marks it as its own."""
    pd = pytest.importorskip("pandas")
    states = pd.DataFrame({"state": [f"S{i:02d}" for i in range(15)],
                           "population": [39 - 2.5 * i if i < 14 else 0.58 for i in range(15)]})
    d = dstory.draft(states, title="States")
    rank = next(s for s in d.story["scenes"] if s["id"] == "scene-rank")
    assert "largest of 15 state values" in rank["alt"]
    assert rank["plain_numbers"] == ["11 largest of 15 state values", "compares all 15"]
    assert vet.unaccounted_numbers(d.story) == []
    Story.model_validate(d.story)

    rows = [{"city": f"City{i:02d}", "year": y, "pop": 1000 + 37 * i + (50 + 3 * i if y == 2023 else 0)}
            for i in range(19) for y in (2019, 2023)]
    rows += [{"city": "Smallville", "year": 2019, "pop": 10},
             {"city": "Smallville", "year": 2023, "pop": 80}]
    d = dstory.draft(pd.DataFrame(rows), title="Cities")
    shift = next(s for s in d.story["scenes"] if s["id"] == "scene-shift")
    assert shift["plain_numbers"] == ["15 of 20 city values"]
    assert vet.unaccounted_numbers(d.story) == []
    # an untrimmed draft carries no such key
    small = dstory.draft(states.head(6), title="States")
    assert all("plain_numbers" not in s for s in small.story["scenes"])


# ---- in a real browser ------------------------------------------------------

def test_in_a_browser_the_story_renders_and_vet_carries_the_note(tmp_path):
    """`plain_numbers` reaches the page as part of the story data and must not
    disturb it; the full vet passes and reports the one stray number."""
    pytest.importorskip("playwright.sync_api")
    pd = pytest.importorskip("pandas")
    from dstory.vet import browser_available
    ok, why = browser_available()
    if not ok:
        pytest.skip(why)
    d = dstory.draft(pd.read_csv(ROOT / "docs" / "evidence" / "data" / "china-co2-per-person.csv"),
                     title="China's emissions per person tripled", source="Our World in Data")
    data = copy.deepcopy(d.story)
    trend = data["scenes"][0]
    trend["commentary"] = ((trend.get("commentary") or "")
                           + " Microsoft 365 has nothing to do with it; some 2,700 plants do.").strip()
    trend["plain_numbers"] = ["Microsoft 365"]
    data["meta"]["vet"] = {"plain_numbers": ["Agenda 21"]}

    res = dstory.build(data, tmp_path / "p", scenes=d.scenes, vet=True, browser=True)
    assert res.report.passed, [i for dim in res.report.dimensions for i in dim.issues]
    renders = next(dim for dim in res.report.dimensions if dim.name == "Renders correctly")
    assert not renders.skipped and renders.passed
    fidelity = next(dim for dim in res.report.dimensions if dim.name == "Data fidelity")
    notes = [n for n in fidelity.notes if n.startswith(vet.UNACCOUNTED_NOTE)]
    assert len(notes) == 1 and '"some 2,700"' in notes[0] and "365" not in notes[0]

    # what the reader sees: the sentence is on the page, the key is not shown
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 1280, "height": 900})
        page.goto(Path(res.html).resolve().as_uri())
        page.wait_for_timeout(800)
        body = page.inner_text("body")
        svgs = page.locator("[data-mount] svg").count()
        b.close()
    assert "some 2,700 plants do" in body
    assert "plain_numbers" not in body and svgs >= 1
