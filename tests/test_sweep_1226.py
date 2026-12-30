"""Dec 26 sweep: what `dstory draft` makes of dates in pieces, blank
categories and files with a space after each comma.

#117: a numeric month or quarter column beside a year was drafted as the
      measure ("Total month fell 87%"). The pieces are now one time axis.
#118: rows with a blank category were dropped without a note, so a file whose
      total fell 53% was drafted as "Total sales rose 22%".
#120: "year, region, sales" kept the spaces in its names, and dstory's own
      vetter blocked the draft ("table columns differ").
#119 (whole-number years in line-reveal) and the browser checks of all four:
tests/test_e2e_matrix.py.
"""
import pytest

pd = pytest.importorskip("pandas")

from dstory import draft  # noqa: E402


def _claim(d, cid):
    return next(c for c in d.story["claims"] if c["id"] == cid)


def _profile(d):
    return {p.name: p for p in d.profile}


def _static_vet(tmp_path, d, strict=True):
    from dstory.bundle import bundle
    from dstory.vet import vet
    proj = d.to_project(tmp_path / "p")
    html = bundle(proj).out
    return vet(html, data=proj / "data.json", browser=False, strict=strict)


# ---- #117: a date in pieces is one time axis ----------------------------------

def _orders(order=("store", "year", "month", "orders")):
    rows = [{"store": s, "year": y, "month": m, "orders": b + 100 * (y - 2022) + 17 * m}
            for s, b in (("North", 1000), ("South", 800))
            for y in range(2022, 2026) for m in range(1, 13)]
    return pd.DataFrame(rows)[list(order)]


def test_year_and_month_numbers_are_one_time_axis(tmp_path):
    d = draft(_orders(), title="Orders")
    prof = _profile(d)
    assert "year" not in prof and prof["month"].role == "temporal"
    assert prof["orders"].role == "measure"
    assert _claim(d, "c-trend")["text"] == "Total orders rose 27% between Dec 2022 and Dec 2025"  # orders climb through each year (#136)
    assert not any("Total month" in c["text"] for c in d.story["claims"])
    assert "year + month: read together as one time axis of months" in d.explain()
    rep = _static_vet(tmp_path, d)
    assert rep.passed, [i for dim in rep.dimensions for i in dim.issues]


def test_the_column_order_does_not_matter():
    a = draft(_orders(), title="O")
    b = draft(_orders(("store", "year", "orders", "month")), title="O")
    assert _claim(a, "c-trend")["text"] == _claim(b, "c-trend")["text"]


def test_a_partial_last_year_is_not_a_fall():
    # The WHO measles shape: the last year has only its first months.
    df = _orders()
    df = df[(df.year < 2025) | (df.month <= 3)]
    text = _claim(draft(df, title="O"), "c-trend")["text"]
    assert text.startswith("Total orders rose") and text.endswith("Mar 2025"), text


def test_year_and_quarter_numbers_are_quarters():
    df = pd.DataFrame([{"region": r, "year": y, "quarter": q, "sales": 100 + 10 * q + 5 * (y - 2020)}
                       for r in "AB" for y in range(2020, 2024) for q in range(1, 5)])
    d = draft(df, title="Q")
    assert _profile(d)["quarter"].detail == "quarter"
    assert _claim(d, "c-trend")["text"].endswith("between Q4 2020 and Q4 2023")


@pytest.mark.parametrize("names", [("fiscal_year", "fiscal_quarter"), ("yr", "qtr"), ("year", "q")])
def test_other_names_for_the_pieces(names):
    y, q = names
    df = pd.DataFrame([{y: yy, q: f"Q{qq}" if q == "fiscal_quarter" else qq,
                        "revenue": 100 + qq + 3 * (yy - 2022)}
                       for yy in (2022, 2023) for qq in range(1, 5)])
    d = draft(df, title="R")
    assert _claim(d, "c-trend")["text"].endswith("between Q4 2022 and Q4 2023"), d.explain()


def test_year_month_day_is_a_date_and_compared_by_whole_months():
    df = pd.DataFrame([{"year": 2024, "month": m, "day": dd, "visits": 10 + (dd * 7) % 5}
                       for m in (1, 2, 3, 4) for dd in range(1, 29)])
    d = draft(df, title="V")
    assert _profile(d)["date"].role == "temporal"
    assert "year + month + day: read together as one time axis of days" in d.explain()
    assert "each whole month is compared" in d.explain()


def test_a_single_year_with_weeks_is_iso_weeks():
    df = pd.DataFrame({"year": 2024, "week": range(1, 11),
                       "sales": [130, 128, 141, 150, 149, 160, 158, 171, 175, 169]})
    d = draft(df, title="W")
    assert "ISO weeks (Monday to Sunday)" in d.explain()
    assert _claim(d, "c-trend")["text"] == "Sales rose 30% between Jan 1, 2024 and Mar 4, 2024"


def test_a_month_number_with_no_year_is_a_month_name():
    d = draft(pd.DataFrame({"month": range(1, 13), "orders": [100 + 5 * i for i in range(12)]}),
              title="M")
    assert _profile(d)["month"].detail == "month name"
    assert _claim(d, "c-trend")["text"] == "Orders rose 55% between Jan and Dec"


def test_a_week_number_with_no_year_is_a_label_not_a_measure():
    d = draft(pd.DataFrame({"week": range(1, 9), "signups": [5, 9, 7, 12, 15, 11, 18, 20]}),
              title="W")
    assert _profile(d)["signups"].role == "measure"
    assert "week" not in {p.name for p in d.profile if p.role == "measure"}
    assert "read as labels (Week 1)" in d.explain()


def test_a_month_number_beside_a_full_date_is_left_out():
    v = [130, 128, 141, 150, 149, 160, 158, 171, 175, 169, 180, 192]
    d = draft(pd.DataFrame({"date": pd.date_range("2024-01-01", periods=12, freq="MS")
                            .strftime("%Y-%m-%d"), "month": range(1, 13), "sales": v}), title="D")
    assert "(left out) month: a piece of the date in date, not a measure" in d.explain()
    assert _claim(d, "c-trend")["text"].startswith("Sales rose 48%")


@pytest.mark.parametrize("name, values", [("days_late", [3, 5, 4, 9]),
                                          ("days", [3, 5, 4, 9]),
                                          ("months", [3, 5, 4, 9]),
                                          ("month", [13, 20, 40, 55])])
def test_measures_that_only_look_like_pieces_stay_measures(name, values):
    d = draft(pd.DataFrame({"year": [2020, 2021, 2022, 2023], name: values}), title="X")
    assert _profile(d)[name].role == "measure"


# ---- #118: blank categories are counted ----------------------------------------

BLANK = """year,region,sales
2020,North,100
2020,South,80
2020,,500
2021,North,105
2021,South,85
2021,,400
2022,North,110
2022,South,90
2022,,300
2023,North,115
2023,South,95
2023,,200
2024,North,120
2024,South,100
2024,,100
"""


def _read(tmp_path, text, name="t.csv"):
    from dstory.tables import read_delimited
    f = tmp_path / name
    f.write_text(text, encoding="utf-8")
    return read_delimited(f)[0]


def test_rows_with_a_blank_category_count_in_the_total(tmp_path):
    d = draft(_read(tmp_path, BLANK), title="S")
    # 680 -> 320 in the file: a fall, never "rose 22%".
    assert _claim(d, "c-trend")["text"] == "Total sales halved between 2020 and 2024"
    assert "region: 5 rows with no region are kept, as 'Not recorded', 60% of all sales" \
        in d.explain()
    labels = {str(r.get("region")) for rows in d.story["datasets"].values() for r in rows
              if "region" in r}
    assert "Not recorded" in labels
    rep = _static_vet(tmp_path, d)
    assert rep.passed, [i for dim in rep.dimensions for i in dim.issues]


def test_a_blank_row_that_adds_up_the_others_is_a_total_row(tmp_path):
    text = "year,region,sales\n" + "".join(
        f"{y},North,{100 + i}\n{y},South,{80 + i}\n{y},,{180 + 2 * i}\n"
        for i, y in enumerate(range(2020, 2025)))
    d = draft(_read(tmp_path, text), title="S")
    assert "(left out) region 'Not recorded': it is the sum of the other 2 in every year" \
        in d.explain()
    assert _claim(d, "c-trend")["text"] == "Total sales rose 4.4% between 2020 and 2024"


def test_a_blank_category_without_a_time_column_is_shown():
    d = draft(pd.DataFrame({"region": ["North", "South", "East", None],
                            "sales": [100, 80, 60, 500]}), title="S")
    assert "1 row with no region is kept, as 'Not recorded', 68% of all sales" in d.explain()
    rows = next(iter(d.story["datasets"].values()))
    assert len(rows) == 4


def test_a_category_already_called_not_recorded_is_not_merged():
    df = pd.DataFrame({"region": ["North", "Not recorded", None, "South"],
                       "sales": [100, 80, 60, 50]})
    assert "kept, as 'Not recorded (region)'" in draft(df, title="S").explain()


# ---- #120: spaces after the commas ---------------------------------------------

SPACED = """year, region, sales
2020, North, 100
2020, South, 80
2021, North, 105
2021, South, 85
2022, North, 110
2022, South, 90
2023, North, 115
2023, South, 95
2024, North, 120
2024, South, 100
"""


def test_the_reader_drops_the_space_after_each_comma(tmp_path):
    df = _read(tmp_path, SPACED)
    assert list(df.columns) == ["year", "region", "sales"]
    assert set(df["region"]) == {"North", "South"}


def test_a_dataframe_with_spaced_names_is_trimmed(tmp_path):
    import io
    df = pd.read_csv(io.StringIO(SPACED))            # what a user's own read_csv gives
    assert " region" in df.columns
    d = draft(df, title="S")
    assert "(cleaned) spaces around the column names trimmed (' region' is 'region')" \
        in d.explain()
    assert not any("  " in c["text"] for c in d.story["claims"])
    assert _claim(d, "c-opener-lead")["text"] == "In 2024, North made up 54.5% of the total"
    rep = _static_vet(tmp_path, d)
    assert rep.passed, [i for dim in rep.dimensions for i in dim.issues]


def test_names_that_would_collide_when_trimmed_are_left_alone():
    df = pd.DataFrame({"sales": [1, 2, 3], " sales": [4, 5, 6], "year": [2020, 2021, 2022]})
    d = draft(df, title="S")
    assert "column names trimmed" not in d.explain()


def test_the_cli_drafts_a_spaced_file(tmp_path):
    from click.testing import CliRunner

    from dstory.cli import cli
    f = tmp_path / "sales.csv"
    f.write_text(SPACED, encoding="utf-8")
    res = CliRunner().invoke(cli, ["draft", str(f), "-o", str(tmp_path / "out"), "--no-vet"])
    assert res.exit_code == 0, res.output
    import json
    data = json.loads((tmp_path / "out" / "data.json").read_text(encoding="utf-8"))
    assert all(" " not in k for rows in data["datasets"].values() for r in rows for k in r)
