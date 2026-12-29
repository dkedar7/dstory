"""Sweep 2026-12-29.

#133: a column of years or codes that is not the time axis (the year a shop
opened, a ZIP code) was drafted as the measure: "Airport leads on opened",
"West's total zip is 0% higher than North's". Codes are identifiers now, a
column of years is charted only when no other number is, and `measure=` /
`--measure` names the column outright.
"""
from __future__ import annotations

import io

import pytest

pd = pytest.importorskip("pandas")

from click.testing import CliRunner  # noqa: E402

from dstory import draft  # noqa: E402
from dstory.cli import cli  # noqa: E402

SHOPS = "shop,opened,sales\nMain St,2009,820\nHarbour,2015,510\nStation,2018,390\nMall,2021,600\nAirport,2022,350\n"
ZIPS = "zip,area,sales\n60601,North,10\n60602,North,40\n60603,South,20\n60604,South,30\n60605,West,11\n60606,West,12\n"
CITY = ("shop,city,opened,sales\nMain St,Leeds,2009,820\nHarbour,Leeds,2015,510\n"
        "Station,Hull,2018,390\nMall,York,2021,600\nAirport,Bath,2022,350\n")


def _df(text: str):
    return pd.read_csv(io.StringIO(text))


def _claims(d) -> list[str]:
    return [c["text"] for c in d.story["claims"]]


# ---------- the issue's tables ----------

def test_a_year_a_shop_opened_is_not_the_measure():
    d = draft(_df(SHOPS), title="Shops")
    said = " ".join(_claims(d))
    assert "opened" not in said.lower()
    assert "Main St" in said and "Airport" in said       # highest and lowest sales
    assert "134% higher" in said                          # 820 / 350
    assert ("using measure 'sales': opened holds only years (2009 to 2022), so it is not "
            "added up or ranked") in d.explain()
    assert "--measure opened" in d.explain()


def test_zip_codes_are_never_added_up():
    d = draft(_df(ZIPS), title="Zips")
    said = " ".join(_claims(d))
    assert "zip" not in said.lower()
    assert "North and South (50 each) are 117% higher on total sales than West" in said
    assert "zip: id (6 distinct, a code)" in d.explain()


def test_years_are_not_summed_per_city_either():
    d = draft(_df(CITY), title="Cities")
    said = " ".join(_claims(d))
    assert "opened" not in said.lower()
    assert "Leeds' total sales is 280% higher than Bath's" in said       # 1,330 / 350


def test_the_measure_first_still_works():
    d = draft(_df("shop,sales,opened\nA,820,2009\nB,510,2015\nC,390,2018\n"), title="t")
    assert "sales" in " ".join(_claims(d))


@pytest.mark.parametrize("name", ["zip", "ZIP", "zip_code", "Zip Code", "fips", "county_fips",
                                  "postcode", "area_code", "sku", "GEOID"])
def test_names_that_mark_a_code(name):
    df = pd.DataFrame({name: [60601, 60602, 60603, 60604], "region": list("NNSS"),
                       "sales": [10, 40, 20, 30]})
    d = draft(df, title="t")
    prof = {p.name: p for p in d.profile}
    assert prof[name].role == "id"
    assert name.lower() not in " ".join(_claims(d)).lower()


def test_lines_of_code_is_still_an_amount():
    df = pd.DataFrame({"team": list("ABCD"), "lines_of_code": [1200, 5400, 300, 2200]})
    d = draft(df, title="t")
    assert {p.name: p.role for p in d.profile}["lines_of_code"] == "measure"


def test_a_code_with_decimals_is_not_a_code():
    # Only whole numbers are codes: "error_code" with fractions is something else.
    df = pd.DataFrame({"team": list("ABC"), "code": [1.5, 2.25, 0.75]})
    assert {p.name: p.role for p in draft(df, title="t").profile}["code"] == "measure"


def test_amounts_that_look_like_years_are_still_charted_alone():
    # Values alone cannot decide: sales of 1,900 to 2,050 are sales. With no
    # other number the column is used, and explain() says what to check.
    df = pd.DataFrame({"shop": list("ABC"), "sales": [1900, 2050, 1975]})
    d = draft(df, title="t")
    assert "sales" in " ".join(_claims(d))
    assert ("though it holds only whole numbers from 1900 to 2050: if they are years, "
            "not amounts, the table has no measure to chart") in d.explain()


def test_a_melted_value_column_still_wins():
    # Wide by period: the melted "value" is the measure, as before.
    df = pd.DataFrame({"country": ["A", "B", "C"], "2019": [5, 7, 9], "2024": [6, 9, 8]})
    d = draft(df, title="t")
    assert any("value" in p.describe() for p in d.profile)


def test_only_codes_says_so_and_how_to_override():
    with pytest.raises(ValueError, match=r'zip holds codes, which are not added up or compared\. '
                                         r'If it is an amount, pass measure="zip" \(--measure zip\)'):
        draft(_df("zip,area\n60601,North\n60602,North\n60603,South\n"), title="t")


# ---------- measure= ----------

def test_measure_names_the_column():
    d = draft(_df(SHOPS), title="t", measure="opened")
    assert "opened" in " ".join(_claims(d)).lower()
    assert "using measure 'opened', as asked; also numeric: sales" in d.explain()


def test_measure_overrides_a_code():
    d = draft(_df(ZIPS), title="t", measure="zip")
    assert "zip" in " ".join(_claims(d)).lower()


def test_measure_keeps_a_wide_table_as_it_is():
    # Asked for one series of a wide-by-series table: no melt into "value".
    df = pd.DataFrame({"year": [2020, 2021, 2022, 2023], "signups": [10, 14, 19, 25],
                       "churn": [3, 4, 4, 6]})
    d = draft(df, title="t", measure="churn")
    said = " ".join(_claims(d)).lower()
    assert "churn" in said and "signups" not in said
    assert "wide by series" not in d.explain()


def test_measure_must_be_a_column():
    with pytest.raises(ValueError, match=r"measure='revenue' is not a column of the table\. "
                                         r"Columns: shop, opened, sales\."):
        draft(_df(SHOPS), title="t", measure="revenue")


def test_measure_must_hold_numbers():
    with pytest.raises(ValueError, match=r"measure='shop' holds text, not numbers, such as "
                                         r"'Main St'"):
        draft(_df(SHOPS), title="t", measure="shop")


def test_measure_with_spaces_around_the_name():
    df = pd.read_csv(io.StringIO("shop, opened, sales\nA, 2009, 820\nB, 2015, 510\nC, 2018, 390\n"))
    d = draft(df, title="t", measure=" sales ")
    assert "sales" in " ".join(_claims(d))


def test_measure_the_same_in_every_row():
    df = pd.DataFrame({"shop": list("ABC"), "sales": [5, 7, 9], "flag": [1, 1, 1]})
    with pytest.raises(ValueError, match="flag is the same in every row"):
        draft(df, title="t", measure="flag")


# ---------- the CLI and the agent ----------

def test_cli_measure(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "shops.csv").write_text(SHOPS, encoding="utf-8")
    r = CliRunner().invoke(cli, ["draft", "shops.csv", "--no-vet", "--measure", "opened"])
    assert r.exit_code == 0, r.output
    assert "using measure 'opened', as asked" in r.output

    r = CliRunner().invoke(cli, ["draft", "shops.csv", "--no-vet", "--overwrite",
                                 "--measure", "revenue"])
    assert r.exit_code == 1
    assert "measure='revenue' is not a column of the table" in r.output


def test_cli_default_says_why(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "shops.csv").write_text(SHOPS, encoding="utf-8")
    r = CliRunner().invoke(cli, ["draft", "shops.csv", "--no-vet"])
    assert r.exit_code == 0, r.output
    assert "opened holds only years" in " ".join(r.output.split())
    assert "--measure" in CliRunner().invoke(cli, ["draft", "--help"]).output


def test_agent_draft_takes_a_measure(tmp_path):
    from dstory import agent
    (tmp_path / "shops.csv").write_text(SHOPS, encoding="utf-8")
    out = agent.draft_story("shops.csv", root=tmp_path, measure="opened", browser=False)
    assert "using measure 'opened', as asked" in out["explain"]


def test_combining_note_says_an_area():
    assert "rows that share an area are added up" in draft(_df(ZIPS), title="t").explain()


# ---------- #126: the slope headline names the top mover's change ----------

SHEETS = ('Month,Region,Revenue,Margin\n'
          'Jan 2024,North,"$1,234.50",12.5%\nJan 2024,South,"$980.00",9.1%\n'
          'Feb 2024,North,"$1,310.20",13.0%\nFeb 2024,South,"$1,020.40",9.4%\n'
          'Mar 2024,North,"$1,498.00",13.8%\nMar 2024,South,"$1,060.10",9.8%\n'
          'Apr 2024,North,"$1,702.40",14.9%\nApr 2024,South,"$1,105.60",10.2%\n')


def test_the_opener_naming_a_share_does_not_hide_the_top_movers_change():
    # The opener says North's share; no scene said North's change. The slope
    # headline used to drop it: "No Region changed more than North".
    df = pd.read_csv(io.StringIO(SHEETS))
    df["Revenue"] = df["Revenue"].str.replace(r"[$,]", "", regex=True).astype(float)
    df["Margin"] = df["Margin"].str.rstrip("%").astype(float)
    d = draft(df, title="Revenue")
    claims = {c["id"]: c["text"] for c in d.story["claims"]}
    assert claims["c-opener-lead"] == "In Apr 2024, North made up 61% of the total"
    assert claims["c-shift"] == ("North rose 38% between Jan 2024 and Apr 2024, the biggest "
                                 "percentage change of any Region")
    shift = next(s for s in d.story["scenes"] if s["id"] == "scene-shift")
    assert not shift["headline"].startswith("No Region")


def test_a_change_the_trend_stated_is_still_not_said_twice():
    # With fewer than 3 complete years the trend follows the largest region
    # and states its change; the slope scene then only adds the comparison.
    df = pd.DataFrame({"year": [2020, 2021, 2022, 2023] * 3,
                       "region": ["A"] * 4 + ["B"] * 4 + ["C"] * 4,
                       "sales": [100, 120, 150, 200, 50, None, None, 55, 40, 41, 42, 44]})
    d = draft(df, title="t", opener=False)
    heads = {s["id"]: s.get("headline") for s in d.story["scenes"]}
    assert heads["scene-trend"] == "A sales doubled between 2020 and 2023"
    assert heads["scene-shift"] == ("No region changed more than A in percentage terms "
                                    "between 2020 and 2023")


# ---------- #99: dates written the local way are the time axis ----------

def _visits(dates: list[str], col: str = "date") -> "pd.DataFrame":
    return pd.DataFrame({col: dates, "visits": [100, 120, 150, 90, 160][:len(dates)]})


@pytest.mark.parametrize("dates, first, last, how", [
    (["13/03/2023", "14/03/2023", "15/03/2023", "16/03/2023", "17/03/2023"],
     "Mar 13, 2023", "Mar 17, 2023", "day/month/year ('13/03/2023' is Mar 13, 2023)"),
    (["13.03.2023", "14.03.2023", "15.03.2023", "16.03.2023", "17.03.2023"],
     "Mar 13, 2023", "Mar 17, 2023", "day.month.year ('13.03.2023' is Mar 13, 2023)"),
    (["01/15/2024", "02/15/2024", "03/15/2024", "04/15/2024", "05/15/2024"],
     "Jan 15, 2024", "May 15, 2024", "month/day/year ('01/15/2024' is Jan 15, 2024)"),
    (["1/15/24", "2/15/24", "3/15/24", "4/15/24", "5/15/24"],
     "Jan 15, 2024", "May 15, 2024", "month/day/year ('1/15/24' is Jan 15, 2024)"),
    (["01/2024", "02/2024", "03/2024", "04/2024", "05/2024"],
     "Jan 2024", "May 2024", "month/year ('01/2024' is Jan 2024)"),
    (["Jan-24", "Feb-24", "Mar-24", "Apr-24", "May-24"],
     "Jan 2024", "May 2024", "month-year ('Jan-24' is Jan 2024)"),
    (["Jan-2024", "Feb-2024", "Mar-2024", "Apr-2024", "May-2024"],
     "Jan 2024", "May 2024", "month-year ('Jan-2024' is Jan 2024)"),
    (["15-Jan-24", "15-Feb-24", "15-Mar-24", "15-Apr-24", "15-May-24"],
     "Jan 15, 2024", "May 15, 2024", "day month year ('15-Jan-24' is Jan 15, 2024)"),
    (["2024-Jan", "2024-Feb", "2024-Mar", "2024-Apr", "2024-May"],
     "Jan 2024", "May 2024", "year-month ('2024-Jan' is Jan 2024)"),
    (["15 Jan 2024", "15 Feb 2024", "15 Mar 2024", "15 Apr 2024", "15 May 2024"],
     "Jan 15, 2024", "May 15, 2024", "day month year ('15 Jan 2024' is Jan 15, 2024)"),
])
def test_local_dates_are_a_time_axis(dates, first, last, how):
    d = draft(_visits(dates), title="Visits")
    assert d.story["claims"][0]["text"] == f"Visits rose 60% between {first} and {last}"
    assert f"(note) date: read as {how}" in d.explain()
    assert {p.name: p.role for p in d.profile}["date"] == "temporal"


@pytest.mark.parametrize("dates, how, first", [
    # Day first: the 1st of Nov, Dec, Jan, Feb. Month first: Jan 11 and 12,
    # 2023, then Jan 1 and 2, 2024. Only the first is evenly spaced.
    (["01/11/2023", "01/12/2023", "01/01/2024", "01/02/2024"], "day/month/year", "Nov 2023"),
    (["11/01/2023", "12/01/2023", "01/01/2024", "02/01/2024"], "month/day/year", "Nov 2023"),
])
def test_a_reading_only_one_way_spaces_evenly_is_taken(dates, how, first):
    d = draft(_visits(dates), title="t")
    assert f"(note) date: read as {how} (the reading that is evenly spaced)" in d.explain()
    assert d.story["claims"][0]["text"].startswith(f"Visits fell 10% between {first}")


def test_when_both_readings_space_evenly_nothing_is_guessed():
    # Feb 1 to 5, or the 2nd of Jan to May: both evenly spaced.
    dates = ["01/02/2024", "02/02/2024", "03/02/2024", "04/02/2024", "05/02/2024"]
    assert "day first or month first" in draft(_visits(dates), title="t").explain()


def test_when_both_readings_fit_nothing_is_guessed_and_dates_settles_it():
    amb = ["03/04/2023", "03/05/2023", "03/06/2023", "03/07/2023", "03/08/2023"]
    d = draft(_visits(amb), title="t")
    assert ('(note) date: every value reads as a date day first or month first '
            '(\'03/04/2023\'), so it is not read as one; pass dates="dmy" / --dates dmy or '
            'dates="mdy" / --dates mdy') in d.explain()
    mdy = draft(_visits(amb), title="t", dates="mdy")
    assert mdy.story["claims"][0]["text"] == "Visits rose 60% between Mar 4, 2023 and Mar 8, 2023"
    dmy = draft(_visits(amb), title="t", dates="dmy")
    assert dmy.story["claims"][0]["text"] == "Visits rose 60% between Apr 3, 2023 and Aug 3, 2023"


def test_dates_asked_for_leaves_text_columns_alone():
    d = draft(pd.DataFrame({"code": ["13/13/2023", "14/03/2023", "15/03/2023"],
                            "region": ["North", "South", "West"], "qty": [1, 2, 3]}),
              title="t", dates="dmy")
    assert {p.name: p.role for p in d.profile}["code"] != "temporal"


def test_dates_that_the_values_contradict():
    with pytest.raises(ValueError, match=r"dates='dmy', but in date '01/15/2024' is not a date "
                                         r"read as day/month/year"):
        draft(_visits(["01/15/2024", "02/15/2024", "03/15/2024"]), title="t", dates="dmy")
    with pytest.raises(ValueError, match="dates must be one of auto, dmy, mdy"):
        draft(_visits(["01/15/2024", "02/15/2024", "03/15/2024"]), title="t", dates="ymd")


@pytest.mark.parametrize("values", [
    ["12/03/2023-A", "12/04/2023-B", "12/05/2023-C"],      # part numbers
    ["1.13.10", "1.14.02", "1.15.07"],                      # versions
    ["13/13/2023", "14/03/2023", "15/03/2023"],             # not a date either way
    ["Mar 15", "Apr 12", "May 20"],                         # a day, or a year? no guess
])
def test_text_that_only_looks_like_dates_stays_text(values):
    d = draft(pd.DataFrame({"code": values, "qty": [10, 12, 15]}), title="t")
    assert {p.name: p.role for p in d.profile}["code"] != "temporal"


def test_us_dates_with_a_category_keep_their_dates():
    # The dogfood's household bills: two categories, month-first dates.
    df = pd.DataFrame({"Date": ["01/15/2024", "01/15/2024", "02/15/2024", "02/15/2024",
                                "03/15/2024", "03/15/2024", "04/15/2024", "04/15/2024"],
                       "Category": ["Power", "Water"] * 4,
                       "Amount": [120, 40, 130, 42, 110, 45, 100, 44]})
    d = draft(df, title="Bills")
    said = " ".join(c["text"] for c in d.story["claims"])
    assert "Jan 15, 2024" in said and "Apr 15, 2024" in said
    assert "01/15/2024" not in said


def test_cli_dates(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "v.csv").write_text(
        "date,visits\n03/04/2023,10\n03/05/2023,12\n03/06/2023,15\n03/07/2023,9\n03/08/2023,16\n",
        encoding="utf-8")
    r = CliRunner().invoke(cli, ["draft", "v.csv", "--no-vet", "--dates", "mdy"])
    assert r.exit_code == 0, r.output
    assert "read as month/day/year" in " ".join(r.output.split())
