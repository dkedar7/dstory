"""Dec 25 sweep: what `dstory draft` makes of month names and of daily rows.

#116: bare month names ("Jan", "Feb") were ranked as categories, so the
      README's own quickstart table was drawn Apr to Jan and Churn was dropped.
#115: daily data was compared first day to last day, so trendless noise
      became "Airport rose 152%". Days are now compared a whole month (or
      week) at a time, by the average day.
Browser checks of the charts: tests/test_e2e_matrix.py (month labels, weeks).
"""
import random

import pytest

pd = pytest.importorskip("pandas")

from dstory import draft  # noqa: E402

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _scene(d, sid):
    return next(s for s in d.story["scenes"] if s["id"] == sid)


def _claim(d, cid):
    return next(c for c in d.story["claims"] if c["id"] == cid)


def _static_vet(tmp_path, d):
    from dstory.bundle import bundle
    from dstory.vet import vet
    proj = d.to_project(tmp_path / "p")
    html = bundle(proj).out
    return vet(html, data=proj / "data.json", browser=False)


# ---- #116: month names are a time axis ---------------------------------------

def _quickstart():
    return pd.DataFrame({"month": ["Jan", "Feb", "Mar", "Apr"],
                         "Signups": [1000, 1500, 2900, 3400],
                         "Churn": [200, 240, 250, 260]})


def test_the_readme_quickstart_table_is_a_trend_not_a_ranking():
    d = draft(_quickstart(), title="Q1")
    month = next(p for p in d.profile if p.name == "month")
    assert (month.role, month.detail) == ("temporal", "month name")
    assert _claim(d, "c-trend")["text"] == "Signups rose 240% between Jan and Apr"
    assert _claim(d, "c-trend-step")["text"] == (
        "The sharpest move came in Mar, when it rose 93% from Feb.")
    # Churn is in the story now.
    assert "Churn changed least in percentage terms: it rose 30%." in [
        c["text"] for c in d.story["claims"]]
    assert "scene-rank" not in [s["id"] for s in d.story["scenes"]]


def test_the_line_takes_the_names_as_written_in_month_order():
    d = draft(_quickstart(), title="Q1")
    trend = _scene(d, "scene-trend")
    assert trend["config"]["parse"] is None          # labels, not dates
    rows = d.story["datasets"][trend["dataset"]]
    assert [r["month"] for r in rows] == ["Jan", "Feb", "Mar", "Apr"]
    assert "(note) month: month names with no year, read as one run of months in the " \
           "file's order (Jan to Apr)" in d.explain()


def test_the_quickstart_passes_the_static_vet(tmp_path):
    assert _static_vet(tmp_path, draft(_quickstart(), title="Q1")).passed


def test_a_fiscal_year_keeps_the_files_order():
    fy = MONTHS[3:] + MONTHS[:3]                      # Apr to Mar
    d = draft(pd.DataFrame({"month": fy, "revenue": [100 + 5 * i for i in range(12)]}),
              title="FY")
    assert _claim(d, "c-trend")["text"] == "Revenue rose 55% between Apr and Mar"
    rows = d.story["datasets"][_scene(d, "scene-trend")["dataset"]]
    assert [r["month"] for r in rows] == fy


def test_months_out_of_order_are_drawn_in_calendar_order():
    shuffled = sorted(MONTHS)                         # Apr, Aug, Dec, Feb, ...
    values = {m: 100 + 10 * i for i, m in enumerate(MONTHS)}
    d = draft(pd.DataFrame({"month": shuffled, "sales": [values[m] for m in shuffled]}),
              title="Sales")
    rows = d.story["datasets"][_scene(d, "scene-trend")["dataset"]]
    assert [r["month"] for r in rows] == MONTHS
    assert _claim(d, "c-trend")["text"].endswith("between Jan and Dec")
    assert "the file is not in month order" in d.explain()


def test_full_names_and_abbreviations_are_one_month_each():
    df = pd.DataFrame({"month": ["January", "Feb", "march", "Apr.", "Jan", "Feb"],
                       "region": ["N", "N", "N", "N", "S", "S"],
                       "sales": [10, 12, 15, 18, 5, 6]})
    month = next(p for p in draft(df, title="S").profile if p.name == "month")
    assert month.role == "temporal"


def test_a_long_budget_table_is_told_over_the_year():
    rows = []
    for i, m in enumerate(MONTHS):
        rows += [{"month": m, "category": "Groceries", "amount": 400 + 10 * i},
                 {"month": m, "category": "Rent", "amount": 1500},
                 {"month": m, "category": "Fun", "amount": 200 + (i % 3) * 20}]
    d = draft(pd.DataFrame(rows), title="Budget")
    texts = [c["text"] for c in d.story["claims"]]
    assert "Total amount rose 7.1% between Jan and Dec" in texts
    assert any(t.startswith("Groceries rose 27.5% between Jan and Dec") for t in texts)


def test_beside_a_year_column_month_names_join_it():
    # Year and month are one date (#117): summed by year, a year with fewer
    # months in the file read as a fall.
    df = pd.DataFrame([{"year": y, "month": m, "sales": 100 + 3 * i + 40 * (y - 2023)}
                       for y in (2023, 2024) for i, m in enumerate(MONTHS)])
    d = draft(df, title="YM")
    assert [p.name for p in d.profile if p.role == "temporal"] == ["month"]
    assert "year" not in {p.name for p in d.profile}
    assert _claim(d, "c-trend")["text"] == "Sales rose 73% between Jan 2023 and Dec 2024"


def test_names_that_are_not_months_stay_categories():
    df = pd.DataFrame({"name": ["May", "June", "Alex"], "score": [3, 4, 5]})
    assert next(p for p in draft(df, title="S").profile if p.name == "name").role == "categorical"


def test_weekday_bars_keep_the_weeks_order_and_the_text_still_ranks():
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    d = draft(pd.DataFrame({"day": days, "visits": [120, 130, 180, 150, 140, 90, 80]}),
              title="Week")
    rank = _scene(d, "scene-rank")
    assert [r["day"] for r in d.story["datasets"][rank["dataset"]]] == days
    assert rank["headline"] == "Wed leads on visits"
    assert _claim(d, "c-rank-low")["text"] == "Sun has the lowest visits, at 80."


def test_a_week_that_starts_on_sunday_keeps_its_start():
    days = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
    d = draft(pd.DataFrame({"day": days, "visits": [80, 120, 130, 180, 150, 140, 90]}),
              title="Week")
    rank = _scene(d, "scene-rank")
    assert [r["day"] for r in d.story["datasets"][rank["dataset"]]] == days


def test_bars_over_too_few_periods_for_a_line_stay_in_time_order():
    d = draft(pd.DataFrame({"year": [2023, 2024], "sales": [900, 400]}), title="Two")
    rank = _scene(d, "scene-rank")
    assert [r["year"] for r in d.story["datasets"][rank["dataset"]]] == ["2023", "2024"]


# ---- #115: days are compared a whole month (or week) at a time ----------------

def _orders(seed=2, start="2026-03-01", end="2026-08-31", stores=("Airport", "Downtown")):
    r = random.Random(seed)
    return pd.DataFrame([{"date": d.date().isoformat(), "store": s, "orders": r.randint(20, 60)}
                         for d in pd.date_range(start, end) for s in stores])


def _lead(d):
    """The first scene's headline: a claim for a change, plain words for none (#122)."""
    s = d.story["scenes"][0]
    return s.get("headline") or s["frames"][0]["headline"]


def test_the_issues_order_log_is_compared_month_by_month():
    d = draft(_orders(), title="Orders")
    texts = [c["text"] for c in d.story["claims"]]
    # The monthly totals in the issue: 2,588 in March (31 days), 2,505 in August.
    assert _lead(d) == ("Average daily orders showed no clear change between Mar 2026 and "
                        "Aug 2026")
    assert "The average was 83.5 a day in Mar 2026" in texts and "80.8 in Aug 2026" in texts
    assert not any("152%" in t or "Mar 1, 2026" in t or "Aug 31, 2026" in t for t in texts)
    assert ("(note) date: 184 days of rows, so each whole month is compared by its average "
            "per day (Mar 2026 to Aug 2026), not one day against another") in d.explain()


def test_trendless_noise_never_makes_a_big_headline():
    # Seeds 0 to 5 gave +1.1%, -24%, +112.5%, 0%, -19% and -20% day to day, and
    # one store "rose 152%". Two monthly averages of 31 days drawn from 20 to 60
    # still differ by about 7.5% at one standard deviation.
    for seed in range(6):
        d = draft(_orders(seed), title="Orders")
        for c in d.story["claims"]:
            if c["id"] in ("c-trend", "c-shift"):
                assert abs(c["value"]) < 20, (seed, c["text"])     # percent


def test_the_per_day_values_are_the_ones_the_chart_draws(tmp_path):
    d = draft(_orders(), title="Orders", opener=False)
    rows = d.story["datasets"][_scene(d, "scene-trend")["dataset"]]
    assert [r["date"] for r in rows][:2] == ["2026-03-01", "2026-04-01"]
    df = _orders()
    march = df[df.date.str.startswith("2026-03")].orders.sum() / 31
    assert rows[0]["orders"] == pytest.approx(round(march, 1))
    assert _static_vet(tmp_path, d).passed


def test_months_cut_short_at_either_end_are_left_out():
    d = draft(_orders(start="2026-03-15", end="2026-08-20"), title="Orders")
    assert "between Apr 2026 and Jul 2026" in _lead(d)
    assert "left out as partial: Mar 2026, Aug 2026" in d.explain()


def test_a_weekday_only_log_keeps_its_months_whole():
    # Mar 1, 2026 is a Sunday and Aug 31 a Monday: no weekend rows at all.
    df = _orders()
    df = df[pd.to_datetime(df.date).dt.weekday < 5]
    d = draft(df, title="Orders")
    assert "between Mar 2026 and Aug 2026" in _lead(d)
    assert "partial" not in d.explain()


def test_a_february_does_not_read_as_a_fall():
    # The same 40 orders every day: totals fall 10% from January to February.
    df = pd.DataFrame({"date": pd.date_range("2026-01-01", "2026-04-30").strftime("%Y-%m-%d"),
                       "orders": 40})
    df.loc[0, "orders"] = 41                          # one column of 40s is a constant
    d = draft(df, title="Orders")
    step = [c for c in d.story["claims"] if c["id"] == "c-trend-step"]
    assert not step or abs(step[0]["value"]) < 1, step              # percent


def test_one_row_per_order_is_added_up_per_day():
    r = random.Random(3)
    rows = [{"time": f"{d.date()} {h:02d}:{m:02d}:00", "amount": r.choice([4, 5, 6])}
            for d in pd.date_range("2026-01-01", "2026-04-30")
            for h, m in [(8, 5), (9, 40), (12, 15), (15, 30)][:r.randint(2, 4)]]
    d = draft(pd.DataFrame(rows), title="Coffee")
    assert _lead(d).startswith("Average daily amount")
    assert "between Jan 2026 and Apr 2026" in _lead(d)


def test_weekly_rows_are_already_periods():
    # One row per week (every Monday): the weeks are compared as they are.
    df = pd.DataFrame({"week": pd.date_range("2026-01-05", periods=20, freq="7D").strftime(
        "%Y-%m-%d"), "signups": [100 + 7 * i + (i % 3) * 5 for i in range(20)]})
    d = draft(df, title="Weekly")
    assert "Jan 5, 2026" in _claim(d, "c-trend")["text"]
    assert "days of rows" not in d.explain()


def test_six_weeks_of_days_are_compared_week_by_week(tmp_path):
    r = random.Random(5)
    df = pd.DataFrame([{"date": d.date().isoformat(), "orders": r.randint(20, 60)}
                       for d in pd.date_range("2026-03-04", "2026-04-20")])
    d = draft(df, title="Short")
    assert _lead(d) == ("Average daily orders showed no clear change between Mar 9–15, 2026 "
                        "and Apr 13–19, 2026")
    assert "left out as partial: Mar 2–8, 2026, Apr 20–26, 2026" in d.explain()
    # The vetter reads "Mar 9-15" as a date, not as a number nothing accounts for.
    report = _static_vet(tmp_path, d)
    assert report.passed
    assert not [n for dim in report.dimensions for n in dim.notes if "accounts for" in n]


def test_weeks_get_short_names_on_the_opener_axis():
    r = random.Random(7)
    df = pd.DataFrame([{"date": d.date().isoformat(), "store": s, "orders": r.randint(20, 60)}
                       for d in pd.date_range("2026-03-04", "2026-04-26")
                       for s in ("Airport", "Downtown", "Mall")])
    d = draft(df, title="Shortcats")
    opener = _scene(d, "scene-opener")
    periods = list(dict.fromkeys(r["date"] for r in d.story["datasets"][opener["dataset"]]))
    assert periods[:2] == ["Mar 9", "Mar 16"]
    assert opener["frames"][1]["headline"].startswith("In Apr 20–26, 2026,")
    lead = _claim(d, "c-opener-lead")
    assert lead["from"]["part"]["where"]["date"] == "Apr 20"


def test_under_three_weeks_the_days_are_the_story():
    df = pd.DataFrame({"date": pd.date_range("2026-03-02", "2026-03-16").strftime("%Y-%m-%d"),
                       "orders": [30 + (i * 7) % 11 for i in range(15)]})
    d = draft(df, title="Fortnight")
    assert "Mar 2, 2026" in _claim(d, "c-trend")["text"]


def test_a_daily_temperature_is_averaged_without_a_per_day_name():
    df = pd.DataFrame({"date": pd.date_range("2024-01-01", "2024-06-30").strftime("%Y-%m-%d")})
    df["avg_temp_c"] = [10 + i * 0.08 + (i % 5) * 0.3 for i in range(len(df))]
    d = draft(df, title="Temp")
    text = _claim(d, "c-trend")["text"]
    assert "between Jan 2024 and Jun 2024" in text
    assert not text.startswith("Average daily")
    assert "compared by its average (" in d.explain()


def test_a_store_missing_a_day_is_named_and_averaged_over_its_days():
    df = _orders()
    df = df.drop(index=df[(df.store == "Airport") & (df.date == "2026-04-10")].index)
    d = draft(df, title="Orders")
    gap = next(r for r in d.explain().splitlines() if "(gap)" in r)
    assert "Airport has no orders on Apr 10, 2026" in gap
    assert "each average is over the days that report" in gap
