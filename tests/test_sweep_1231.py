"""The Dec 31 sweep: a year beside its date (#139), panels that froze the page
(#140), changes within ordinary variation (#122), a wrong year in a claim (#121),
and the week's minor findings (#114). #141 is in test_e2e_matrix.py."""
import copy
import random
import re
from pathlib import Path

import pandas as pd
import pytest

from dstory import draft
from dstory.tables import read_delimited
from dstory.vet import _wrong_years

ROOT = Path(__file__).resolve().parents[1]


def _claims(d):
    return {c["id"]: c["text"] for c in d.story["claims"]}


def _heads(d):
    return [s.get("headline") or s["frames"][0]["headline"] for s in d.story["scenes"]]


# ---- #139 ------------------------------------------------------------------

def _monthly(year=lambda d: d.year):
    d = pd.date_range("2022-01-01", "2025-02-01", freq="MS")
    return pd.DataFrame({"year": [year(x) for x in d], "date": d.strftime("%Y-%m-%d"),
                         "sales": range(1000, 1000 + 10 * len(d), 10)})


@pytest.mark.parametrize("order", [["year", "date", "sales"], ["date", "year", "sales"]])
def test_a_year_that_repeats_the_date_is_left_out(order):
    d = draft(_monthly()[order], title="t")
    assert _claims(d)["c-trend"] == "Sales rose 37% between Jan 2022 and Feb 2025"
    assert "(left out) year: the year of the date in date" in d.explain()


def test_a_fiscal_year_beside_its_date_is_left_out():
    d = draft(_monthly(lambda x: x.year + (x.month >= 7)), title="t")
    assert "between Jan 2022 and Feb 2025" in _claims(d)["c-trend"]


def test_a_year_that_is_not_the_dates_stays():
    df = pd.DataFrame({"year": range(2010, 2020), "surveyed": ["2021-03-01", "2021-04-01"] * 5,
                       "sales": range(100, 110)})
    assert "between 2010 and 2019" in _claims(draft(df, title="t"))["c-trend"]


# ---- #140 ------------------------------------------------------------------

def test_no_recipe_walks_a_drawn_path():
    # getPointAtLength in a loop is quadratic in the points drawn.
    for js in (ROOT / "src/dstory/cookbook").glob("*.js"):
        assert "getPointAtLength" not in js.read_text(encoding="utf-8"), js.name


# ---- #122 ------------------------------------------------------------------

def _orders(seed, growth=0.0, stores=("Airport", "Downtown")):
    r = random.Random(seed)
    days = pd.date_range("2026-03-01", "2026-08-31")
    return pd.DataFrame([{"date": d.date().isoformat(), "store": s,
                          "orders": round(r.randint(20, 60) * (1 + growth * i / len(days)
                                                               * (s == "Airport")))}
                         for i, d in enumerate(days) for s in stores])


def test_trendless_days_never_state_a_rise_or_fall():
    for seed in range(21):
        d = draft(_orders(seed), title="t")
        assert not {"c-trend", "c-trend-peak", "c-trend-step", "c-shift"} & set(_claims(d)), seed
        assert "showed no clear change between Mar 2026 and Aug 2026" in _heads(d)[0]
        assert "No store changed clearly between Mar 2026 and Aug 2026" in _heads(d)


def test_the_two_averages_are_checked_claims():
    d = draft(_orders(3), title="t")
    c = {x["id"]: x for x in d.story["claims"]}
    assert c["c-trend-start"]["from"]["op"] == c["c-trend-end"]["from"]["op"] == "value"
    assert c["c-trend-start"]["text"] == "The average was 86.3 a day in Mar 2026"
    assert "within ordinary day-to-day variation" in d.explain()


def test_a_real_rise_among_noisy_days_is_still_stated():
    for seed in range(10):
        text = _claims(draft(_orders(seed, growth=0.5), title="t")).get("c-shift", "")
        assert text.startswith("Airport rose"), (seed, text)


def test_one_figure_a_period_is_compared_as_before():
    df = pd.DataFrame({"year": range(2000, 2010), "sales": [50, 60, 45, 58, 49, 61, 44, 57, 50, 54]})
    assert _claims(draft(df, title="t"))["c-trend"] == "Sales rose 8% between 2000 and 2009"


# ---- #121 ------------------------------------------------------------------

SPEC = {"op": "pct", "after": {"sum": "v", "where": {"year": "2003-01-01"}},
        "before": {"sum": "v", "where": {"year": "2002-01-01"}}}


@pytest.mark.parametrize("text, wrong", [
    ("The sharpest move came in 2005, when it rose 17% from 2002.", ["2005"]),
    ("The sharpest move came in 2003, when it rose 17% from 2002.", []),
    ("It rose 17% between 2001 and 2003", ["2001"]),
    ("Sales rose 17% between Mar 2002 and Mar 2003", []),
    ("It peaked in 2004, then fell 17% by 2003.", ["2004"]),
    ("After joining the WTO in 2001, exports rose 17%", []),
    ("Exports rose 17%", []),
])
def test_a_year_the_claim_does_not_compare(text, wrong):
    assert _wrong_years(SPEC, text)[0] == wrong


def test_a_claim_and_its_prose_edited_alike_are_blocked(tmp_path):
    from dstory import vet
    df = pd.DataFrame({"year": range(2000, 2011), "co2": [2.6, 2.7, 3, 3.6, 4, 4.4, 4.9, 5.2, 5.5, 5.8, 6.3]})
    d = draft(df, title="t")
    before, after = "came in 2003", "came in 2005"
    story = copy.deepcopy(d.story)
    assert before in str(story)
    d.story = eval(repr(story).replace(before, after))        # what find-and-replace does
    p = d.to_project(tmp_path / "p")
    from dstory import bundle
    try:
        res = bundle(p)
        failures = vet(str(res.html if hasattr(res, "html") else p / "dist/story.html"),
                       data=str(p / "data.json"), browser=False).to_json()["failures"]
        said = str(failures)
    except Exception as e:                                    # bundle refuses it first
        said = str(e)
    assert "says 2005, but its `from` compares 2002 with 2003" in said, said


# ---- #114: minor findings ----------------------------------------------------

def test_fiscal_years_are_time():
    df = pd.DataFrame([(f"FY{y}", d, b + 5 * (y - 2019)) for y in range(2019, 2025)
                       for d, b in (("Roads", 50), ("Parks", 20), ("Schools", 90))],
                      columns=["fiscal_year", "dept", "spend"])
    assert _claims(draft(df, title="t"))["c-trend"] == "Total spend rose 47% between 2019 and 2024"


def test_averages_are_not_parts_of_a_whole():
    d = draft(pd.DataFrame({"ward": list("AABB"), "age": [72, 68, 28, 32]}), title="t")
    assert [s["id"] for s in d.story["scenes"]] == ["scene-rank"]


def test_a_survey_column_that_adds_up_to_100_is_not_a_whole():
    df = pd.DataFrame([["Safe", 25, 26, 49], ["Pay", 18, 13, 69], ["Recommend", 57, 17, 26]],
                      columns=["Question", "Agree", "Neutral", "Disagree"])
    assert not any("share" in h for h in _heads(draft(df, title="t")))


def test_a_blank_category_does_not_remove_the_total():
    rows = [(f"{2023 + i // 12}-{i % 12 + 1:02d}", r, b + i * s) for i in range(24)
            for r, b, s in (("North", 100, -2), ("South", 240, 10), ("East", 180, 10))]
    d = draft(pd.DataFrame(rows + [("2023-05", None, 1)], columns=["month", "region", "calls"]),
              title="t")
    assert _claims(d)["c-trend"].startswith("Total calls rose 80%")
    assert not any("Not recorded" in str(s) for s in d.story["scenes"])


def test_a_second_crossing_is_the_last_one():
    v = [-0.1 if y < 1940 else 0.1 if y < 1946 else -0.1 if y < 1977 else 0.2
         for y in range(1930, 1990)]
    d = draft(pd.DataFrame({"year": range(1930, 1990), "anomaly": v}), title="t")
    assert _heads(d)[0] == "Anomaly last turned positive in 1977"


def test_a_step_over_a_gap_is_not_the_sharpest():
    m = [k for k in pd.date_range("1963-06-01", "1965-06-01", freq="MS")
         if not "1964-02" <= str(k)[:7] <= "1964-04"]
    df = pd.DataFrame({"date": m, "co2": [318 + i * .1 + .9 * (str(k)[:7] >= "1964-05")
                                          for i, k in enumerate(m)]})
    assert "c-trend-step" not in _claims(draft(df, title="t"))


def test_dates_that_are_irregular_by_nature_keep_their_sharpest_step():
    df = pd.DataFrame({"year": [1908, 1909, 1913, 1920, 1925, 1935, 1947, 1952, 1953, 1963],
                       "minutes": [175, 166, 156, 152, 149, 146, 145, 140, 138, 134]})
    assert "c-trend-step" in _claims(draft(df, title="t"))


def test_unequal_stretches_of_time_are_not_added_up():
    df = pd.DataFrame([(y, "Old Town", y - 1915) for y in range(2015, 2024)]
                      + [(y, "Harbour", y - 1915) for y in (2024, 2025)],
                      columns=["year", "shop", "sales"])
    d = draft(df, title="t")
    assert _heads(d) == ["Harbour leads on average sales"]
    assert "not by totals over different stretches of time" in d.explain()


@pytest.mark.parametrize("text, columns, skipped", [
    ("# notes, one\n# more\n#\nyear,mean\n2020,4\n2021,5\n", ["year", "mean"], 3),
    ("# from NOAA\nyear,mean\n2020,4\n2021,5\n", ["year", "mean"], 1),
    ("#,name,total\n1,a,5\n2,b,6\n", ["#", "name", "total"], 0),
])
def test_notes_above_the_header_are_skipped(tmp_path, text, columns, skipped):
    f = tmp_path / "f.csv"
    f.write_text(text, encoding="utf-8")
    df, notes = read_delimited(f)
    assert list(df.columns) == columns and len(df) == 2
    assert bool(re.search(rf"Skipped {skipped} line", str(notes))) is (skipped > 0)
