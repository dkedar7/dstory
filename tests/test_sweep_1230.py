"""Sweep of Dec 30: monthly data with a season is compared like with like
(#136), and a file with one row per event is counted (#137)."""
import random

import pandas as pd
import pytest
from click.testing import CliRunner

from dstory import draft
from dstory.cli import cli
from dstory.draft import _seasonal
from dstory.vet import check_data_fidelity

YEAR = [95, 80, 60, 35, 20, 10, 8, 8, 15, 40, 70, 90]


def heads(d):
    out = {}
    for s in d.story["scenes"]:
        first = (s.get("frames") or [s])[0]
        out[s["id"]] = (first.get("headline", ""), first.get("commentary", ""))
    return out


def monthly(grow=0.0, regions=(("North", 10), ("South", 7)), end=(2025, 7)):
    rows = [(f"{y}-{m:02d}", r, v * f * (1 + grow * (y - 2022)))
            for y in range(2022, 2026) for m, v in enumerate(YEAR, 1) for r, f in regions
            if (y, m) <= end]
    return pd.DataFrame(rows, columns=["month", "region", "sales"])


# ---------- #136: a season is not a change ----------

def test_identical_years_did_not_change():
    d = draft(monthly(), title="t")
    h = heads(d)
    assert h["scene-trend"][0] == ("Total sales held steady, a 0% change between Jul 2022 "
                                   "and Jul 2025")
    assert h["scene-trend"][1] == ("July is compared with July, so the time of year does not "
                                   "count as a change.")
    assert "between Jul 2022 and Jul 2025" in h["scene-shift"][0]
    assert "92%" not in str(d.story)
    assert "sales repeats a pattern each year, so Jul 2025 is compared with the same month" \
        in d.explain()
    # The chart still shows every month, from January 2022.
    assert d.story["datasets"]["trend"][0]["month"].startswith("2022-01")
    assert check_data_fidelity("", d.story).passed


def test_growth_under_a_season_is_the_story():
    d = draft(monthly(grow=0.5, regions=(("North", 10), ("South", 7), ("East", 4))), title="t")
    h = heads(d)
    assert h["scene-trend"][0] == "Total sales rose 150% between Jul 2022 and Jul 2025"
    assert h["scene-panels"][0] == "Every region rose between Jul 2022 and Jul 2025"


def test_first_last_is_there_for_the_asking(tmp_path, monkeypatch):
    d = draft(monthly(), title="t", compare_periods="first-last")
    assert heads(d)["scene-trend"][0] == "Total sales fell 92% between Jan 2022 and Jul 2025"
    with pytest.raises(ValueError, match="compare_periods must be one of auto, first-last"):
        draft(monthly(), title="t", compare_periods="yearly")
    monkeypatch.chdir(tmp_path)
    monthly().to_csv("s.csv", index=False)
    r = CliRunner().invoke(cli, ["draft", "s.csv", "--no-vet", "--compare-periods", "first-last"])
    assert r.exit_code == 0 and "fell 92%" in " ".join(r.output.split()), r.output


def test_quarters_too():
    df = pd.DataFrame([(f"{y} Q{k}", v * (1 + .1 * (y - 2020))) for y in range(2020, 2025)
                       for k, v in enumerate((10, 30, 50, 20), 1)][:-1], columns=["q", "sales"])
    assert heads(draft(df, title="t"))["scene-trend"][0] == \
        "Sales rose 40% between Q3 2020 and Q3 2024"


def test_a_series_with_no_season_keeps_its_ends():
    rng = random.Random(7)
    df = pd.DataFrame({"month": pd.date_range("2022-01-01", periods=43, freq="MS"),
                       "sales": [100 + 2 * i + rng.gauss(0, 6) for i in range(43)]})
    assert "between Jan 2022 and Jul 2025" in heads(draft(df, title="t"))["scene-trend"][0]


def test_noise_is_rarely_taken_for_a_season():
    keys, rng = list(pd.date_range("2020-01-01", periods=36, freq="MS")), random.Random(1)
    hits = sum(_seasonal(keys, [100 + rng.gauss(0, 5) for _ in keys]) is not None
               for _ in range(300))
    assert hits <= 9          # 3%
    assert _seasonal(keys[:20], [100 + YEAR[i % 12] for i in range(20)]) is None  # under two years


# ---------- #137: one row per event ----------

def events():
    return pd.DataFrame(
        [(f"2025-{m:02d}-{i % 28 + 1:02d}", b, la + (i % 7) / 1000, -73.9 + (i % 5) / 1000)
         for m in range(1, 13) for b, la, n in (("Bronx", 40.85, 10), ("Queens", 40.72, 20))
         for i in range(n * (3 if m > 6 else 1))],
        columns=["reported_on", "borough", "latitude", "longitude"])


@pytest.mark.parametrize("cols", [["reported_on", "borough", "latitude", "longitude"],
                                  ["reported_on", "borough"]])
def test_a_file_of_events_is_counted(cols):
    d = draft(events()[cols], title="t")
    h = heads(d)
    assert h["scene-opener"][0] == ("Average daily records tripled between Jan 2025 and "
                                    "Nov 2025")
    assert h["scene-shift"][0] == "Queens tripled between Jan 2025 and Nov 2025"  # so did Bronx
    said = d.explain()
    assert "so the rows are counted by reported_on and borough: 720 records" in said
    assert "latitude" not in str(d.story)


def test_counts_by_category_alone():
    d = draft(events()[["borough"]], title="t")
    assert heads(d)["scene-rank"][0] == "Queens leads on records"
    assert {r["borough"]: r["records"] for r in d.story["datasets"]["rank"]} == \
        {"Queens": 480, "Bronx": 240}


def test_a_month_with_no_events_is_zero_not_a_gap():
    df = pd.DataFrame({"month": ["2025-01"] * 4 + ["2025-02"] * 3 + ["2025-05"] * 8})
    rows = draft(df, title="t").story["datasets"]["trend"]
    assert [r["records"] for r in rows] == [4, 3, 0, 0, 8]


def test_a_quiet_log_is_counted_too():
    # Never more than one row for a day and borough; the smoke test of the
    # 0.19.0 wheel found this one still "no numeric measure".
    df = pd.DataFrame([(f"2025-{m:02d}-{i:02d}", b) for m in range(1, 5)
                       for i in range(1, 3 * m + 1) for b in ("Queens", "Bronx")],
                      columns=["reported_on", "borough"])
    d = draft(df, title="t")
    assert "60 records" in d.explain() and d.story["claims"]
    # A complete grid with no amounts has nothing to count.
    grid = pd.DataFrame([(y, r) for y in range(2010, 2020) for r in ("N", "S")],
                        columns=["year", "region"])
    with pytest.raises(ValueError, match="no numeric measure column"):
        draft(grid, title="t")


def test_agg_count_counts_even_with_amounts(tmp_path, monkeypatch):
    df = pd.DataFrame({"shop": ["A"] * 5 + ["B"] * 2, "sales": [1, 2, 3, 4, 5, 60, 70]})
    assert heads(draft(df, title="t"))["scene-rank"][0].startswith("B")
    d = draft(df, title="t", agg="count")
    assert heads(d)["scene-rank"][0] == "A leads on records"
    with pytest.raises(ValueError, match="takes no measure"):
        draft(df, title="t", agg="count", measure="sales")
    with pytest.raises(ValueError, match="counts rows per date or category"):
        draft(df[["sales"]], title="t", agg="count")
    monkeypatch.chdir(tmp_path)
    df.to_csv("s.csv", index=False)
    r = CliRunner().invoke(cli, ["draft", "s.csv", "--no-vet", "--agg", "count"])
    assert r.exit_code == 0 and "A is 150% higher than B" in " ".join(r.output.split()), r.output


def test_undated_rows_are_left_out_and_said():
    df = events()[["reported_on", "borough"]]
    df.loc[:4, "reported_on"] = None
    assert "715 records; 5 with no reported_on left out" in draft(df, title="t").explain()


@pytest.mark.parametrize("df, why", [
    # Amounts the cleaning could not read are reported, not counted around.
    (pd.DataFrame({"shop": list("abab"), "w": ["12 kg", "13 kg", "15 kg", "9 kg"]}),
     "no numeric measure column"),
    # One row per city: every count would be 1.
    (pd.DataFrame({"city": ["A", "B", "C"], "zip": [97001, 97002, 97003]}), "zip holds codes"),
    (pd.DataFrame({"city": ["A", "B", "C"], "lat": [40.1, 41.2, 42.3]}), "lat holds coordinates"),
])
def test_what_is_not_a_file_of_events_still_says_so(df, why):
    with pytest.raises(ValueError, match=why):
        draft(df, title="t")


def test_measure_can_still_name_a_coordinate():
    d = draft(events(), title="t", measure="latitude")
    assert "latitude" in str(d.story["scenes"])
