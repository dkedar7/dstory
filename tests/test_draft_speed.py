"""#104: `dstory draft` on a year of daily sales for 300 stores.

It took 12 s on 110,000 rows: the search for gaps read the table a cell at a
time, the numeric-text check read every row of a column of store names, and
the slope scene looked each store up on its own. Each now reads the table
once. What the draft says is unchanged; the tests below pin both.
"""
from __future__ import annotations

import time

import pytest

pd = pytest.importorskip("pandas")
np = pytest.importorskip("numpy")

import dstory  # noqa: E402

STORES, DAYS = 300, 365


def _sales(drop=()):
    days = pd.date_range("2024-01-01", periods=DAYS).strftime("%Y-%m-%d")
    df = pd.DataFrame({"date": np.repeat(days, STORES),
                       "store": np.tile([f"store {i}" for i in range(STORES)], DAYS),
                       "sales": (np.arange(STORES * DAYS) * 7919 % 900 + 1)})
    return df.drop(index=list(drop)).reset_index(drop=True)


def test_a_year_of_300_stores_drafts_in_seconds():
    df = _sales()
    start = time.perf_counter()
    d = dstory.draft(df, title="Sales", opener=False)
    took = time.perf_counter() - start
    assert took < 8, f"{took:.1f} s for {len(df):,} rows (it took 12 s before #104)"
    # Daily rows are compared a whole month at a time, by the average day (#115).
    assert d.story["scenes"][0]["headline"].startswith("Average daily sales")


def test_the_gaps_are_named_as_before():
    # Store 5 has no sales on Jan 1 and store 7 none on Jan 3: the first gap is
    # named, day by day, and the others are counted. Since #115 the days are
    # compared month by month, so each store's month is the average of the
    # days it reports, and the gap is said, not left out.
    d = dstory.draft(_sales(drop=[5, 2 * STORES + 7, 2 * STORES + 9]), title="Sales", opener=False)
    gap = next(r for r in d.explain().splitlines() if "(gap)" in r)
    assert "store 5 has no sales on Jan 1, 2024 (and 2 more gaps)" in gap, gap
    assert "each average is over the days that report" in gap, gap


def test_a_typo_repeated_in_many_rows_is_counted_row_by_row():
    df = _sales()
    df["sales"] = df["sales"].map(lambda v: f"${v:,}").astype(object)
    df.loc[[10, 20, 30], "sales"] = "n/a"
    note = next(r for r in dstory.draft(df, title="Sales", opener=False).explain().splitlines()
                if "(cleaned) sales" in r)
    assert "3 non-numeric values dropped ('n/a', 'n/a', 'n/a')" in note, note
