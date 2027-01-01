"""The Jan 1 sweep: weekday patterns and yearly seasons in the ordinary-variation
check (#142), dates with a time (#143), ranks and row numbers (#144). #145, axes
of small whole numbers, is in test_e2e_matrix.py."""
import datetime as dt
import math
import random

import pandas as pd
import pytest

from dstory import draft


def _heads(df, **k):
    d = draft(df, title="T", **k)
    return d, [s.get("headline") or s["frames"][0]["headline"] for s in d.story["scenes"]]


def _days(n, value, start=dt.date(2026, 1, 1)):
    ds = [start + dt.timedelta(i) for i in range(n)]
    return pd.DataFrame({"date": [d.isoformat() for d in ds],
                         "sales": [value(i, d) for i, d in enumerate(ds)]})


# ---- #142 ------------------------------------------------------------------

def test_quiet_weekends_do_not_hide_a_rise():
    _, heads = _heads(_days(90, lambda i, d: 0 if d.weekday() > 4 else
                            {1: 1000, 2: 1250, 3: 1500}[d.month]))
    assert heads[0] == "Average daily sales rose 50% between Jan 2026 and Mar 2026"


def test_busy_weekends_do_not_hide_a_rise():
    _, heads = _heads(_days(181, lambda i, d: round(
        (1000 if d.weekday() > 4 else 200) * (1 + .12 * (d.month - 1)))))
    assert "rose" in heads[0]


def test_a_rise_by_week_with_quiet_weekends_is_stated():
    _, heads = _heads(_days(28, lambda i, d: 0 if d.weekday() > 4 else 1000 + 100 * (i // 7),
                            dt.date(2026, 1, 5)))
    assert "rose 30%" in heads[0]


def test_a_month_with_more_weekends_is_not_a_fall():
    # Every weekday is 1,000: May 2026 has ten weekend days, January nine.
    _, heads = _heads(_days(151, lambda i, d: 0 if d.weekday() > 4 else 1000))
    assert "no clear change" in heads[0]


@pytest.mark.parametrize("n,start", [(181, dt.date(2026, 1, 1)), (56, dt.date(2026, 1, 5))])
def test_noise_around_a_weekday_pattern_is_not_a_change(n, start):
    said = 0
    for seed in range(12):
        r = random.Random(seed)
        _, heads = _heads(_days(n, lambda i, d: round(
            r.gauss(50, 10) * (.3 if d.weekday() > 4 else 1), 1), start))
        said += "no clear change" not in heads[0]
    assert said <= 1


def _season(seed, growth=0.0):
    r = random.Random(seed)
    return _days(882, lambda i, d: round(
        (1000 + 400 * math.sin((i - 100) / 365.25 * 2 * math.pi)) * (1 + growth * i / 882)
        + r.gauss(0, 150)), dt.date(2024, 1, 1))


def test_a_season_does_not_turn_noise_into_a_change():
    assert sum("no clear change" not in _heads(_season(s))[1][0] for s in range(1, 9)) <= 1


def test_growth_under_a_season_is_still_stated():
    assert all("rose" in _heads(_season(s, .25))[1][0] for s in range(1, 5))


# ---- #143 ------------------------------------------------------------------

STAMPS = [dt.datetime(2026, 1, 1, 8) + dt.timedelta(hours=6 * i) for i in range(360)]


def _orders(written):
    return pd.DataFrame([{"ordered_at": s, "store": a, "sales": (100 + 50 * (t.month - 1)) * k}
                         for s, t in zip(written, STAMPS)
                         for a, k in (("Main St", 1), ("Harbour", 2))])


@pytest.mark.parametrize("fmt", [
    "%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %I:%M %p", "%m/%d/%Y %H:%M", "%m/%d/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M", "%d.%m.%Y %H:%M", "%b %d, %Y %I:%M %p", "%m/%d/%y %H:%M"])
def test_local_dates_with_a_time_tell_the_same_story_as_iso(fmt):
    _, iso = _heads(_orders([t.isoformat(" ") for t in STAMPS]))
    d, heads = _heads(_orders([t.strftime(fmt) for t in STAMPS]))
    assert heads == iso and any("doubled" in h for h in heads)
    assert "with the time" in d.explain()


def test_an_impossible_time_is_not_a_date():
    d = draft(pd.DataFrame({"at": ["01/15/2026 25:10", "01/16/2026 08:00", "01/17/2026 09:00"],
                            "n": [3, 4, 6]}), title="T")
    assert "with the time" not in d.explain()


def test_a_column_of_dates_with_one_odd_value_says_so():
    at = [f"01/{i:02d}/2026" for i in range(1, 21)]
    at[7] = "unknown"
    d = draft(pd.DataFrame({"day": at, "n": range(3, 43, 2)}), title="T")
    assert "most values look like dates, but 'unknown' does not" in d.explain()


# ---- #144 ------------------------------------------------------------------

LEAGUE = pd.DataFrame({"rank": [1, 2, 3, 4], "team": ["Ajax", "PSV", "Feyenoord", "Utrecht"],
                       "points": [72, 68, 60, 51]})


@pytest.mark.parametrize("name", ["rank", "World Rank", "Position", "No.", "#", "index", "S.No"])
def test_a_rank_or_row_number_is_not_the_measure(name):
    d, heads = _heads(LEAGUE.rename(columns={"rank": name}))
    assert heads == ["Ajax leads on points"]
    assert f"(note) {name}: a r" in d.explain()


def test_the_row_numbers_pandas_writes_are_not_the_measure():
    _, heads = _heads(pd.DataFrame({"Unnamed: 0": range(4), "team": LEAGUE["team"],
                                    "points": LEAGUE["points"]}))
    assert heads == ["Ajax leads on points"]


def test_a_rank_that_starts_again_each_year():
    d, heads = _heads(pd.DataFrame(
        [{"year": y, "rank": r, "name": n, "score": s + (y - 2022) * 4} for y in range(2022, 2026)
         for r, (n, s) in enumerate(zip(LEAGUE["team"], (90, 80, 70, 60)), 1)]))
    assert "score" in heads[0] and not any("rank" in h for h in heads)


def test_a_rank_can_still_be_asked_for():
    assert "rank" in _heads(LEAGUE, measure="rank")[1][0]


def test_an_index_or_position_that_is_an_amount_stays():
    _, heads = _heads(pd.DataFrame({"year": range(2018, 2026), "index": [
        100, 102, 105, 110, 118, 125, 128, 131]}))
    assert "ndex rose 31%" in heads[0]
    _, heads = _heads(pd.DataFrame({"desk": ["a", "b", "c"], "position": [120.5, 80.2, 3.1],
                                    "limit": [200, 210, 100]}))
    assert "position" in heads[0]
