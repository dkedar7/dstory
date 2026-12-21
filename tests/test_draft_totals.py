"""#98: a row that adds up the others is not one of them."""
from __future__ import annotations

import io

import pytest

pd = pytest.importorskip("pandas")

import dstory  # noqa: E402
from dstory.draft import _TOTAL_RE  # noqa: E402

REGIONS = "region,sales\nNorth,120\nSouth,80\nEast,60\nWest,40\n"
WORLD = ("year,region,sales\n2020,N,10\n2020,S,20\n2020,E,25\n2020,World,55\n2021,N,12\n2021,S,22\n"
         "2021,E,20\n2021,World,54\n2022,N,15\n2022,S,30\n2022,E,18\n2022,World,63\n")


def _draft(text, **kw):
    return dstory.draft(pd.read_csv(io.StringIO(text)), title="Sales", **kw)


def _shown(d):
    """Every category a chart of the story draws."""
    return {str(v) for rows in d.story["datasets"].values() for r in rows for v in r.values()}


def _prose(d):
    parts = [p for s in d.story["scenes"] for p in (s, *(s.get("frames") or []), *(s.get("steps") or []))]
    return " ".join(str(p.get(k) or "") for p in parts for k in ("headline", "commentary", "alt")) \
        + " ".join(c["text"] for c in d.story["claims"])


def test_the_command_does_not_let_the_total_lead_its_own_parts(tmp_path, monkeypatch):
    from click.testing import CliRunner

    from dstory.cli import cli

    monkeypatch.chdir(tmp_path)
    (tmp_path / "sales.csv").write_text(REGIONS + "Total,300\n", encoding="utf-8")
    res = CliRunner().invoke(cli, ["draft", "sales.csv", "--no-browser"])
    said = " ".join(res.output.split())
    assert res.exit_code == 0, res.output
    assert "(left out) region 'Total': it is the sum of the other 4" in said
    assert "sums to 300" in said                       # not 600: every region was counted twice
    page = (tmp_path / "sales" / "data.json").read_text(encoding="utf-8")
    assert "Total" not in page and "North" in page


def test_the_story_is_the_one_without_the_row():
    assert _draft(REGIONS + "Total,300\n").story == _draft(REGIONS).story


@pytest.mark.parametrize("rows,why", [
    ("Total,350\n", "a total that does not add up"),
    ("Centre,300\n", "one sum can be a coincidence, and nothing in the name says it is a total"),
    ("Centre,200\n", "the sum of two of the others"),
])
def test_a_row_that_may_be_a_region_stays(rows, why):
    d = _draft(REGIONS + rows)
    name = rows.split(",")[0]
    assert name in _shown(d), why
    assert ("is not the sum of the others, so it is charted as one of them" in d.explain()) \
        is (name == "Total")


def test_over_time_the_total_is_not_stacked_on_its_parts():
    d = _draft(WORLD)
    assert "(left out) region 'World': it is the sum of the other 3 in every year" in d.explain()
    assert "World" not in _shown(d) and "World" not in _prose(d)
    claim = next(c for c in d.story["claims"] if c["id"] == "c-trend")
    assert claim["value"] == pytest.approx((63 / 55 - 1) * 100, abs=0.01)      # 55 -> 63
    # The same table with the row off by one in one year: a region like the others.
    assert "World" in _shown(_draft(WORLD.replace("World,54", "World,56")))


def test_a_total_in_each_of_two_categories():
    d = _draft("region,product,sales\nN,a,10\nN,b,20\nN,Total,30\nS,a,5\nS,b,8\nS,Total,13\n"
               "E,a,9\nE,b,1\nE,Total,10\nTotal,a,24\nTotal,b,29\nTotal,Total,53\n")
    assert "Total" not in _shown(d) and "sums to 53" in d.explain()


def test_in_a_wide_table_the_trend_follows_the_total_and_the_comparison_does_not():
    d = _draft("year,North,South,Total\n2020,100,80,180\n2021,110,90,200\n2022,115,100,215\n")
    scenes = {s["id"]: s for s in d.story["scenes"]}
    assert scenes["scene-trend"]["headline"] == "Total rose 19% between 2020 and 2022"
    slope = {str(v) for r in d.story["datasets"][scenes["scene-shift"]["dataset"]] for v in r.values()}
    assert {"North", "South"} <= slope and "Total" not in slope
    # Revenue is the sum of cost and profit, and is one of the three to compare.
    d = _draft("year,revenue,cost,profit\n2020,100,80,20\n2021,120,90,30\n2022,150,100,50\n")
    assert "left out" not in d.explain() and "revenue" in _shown(d)


def test_rounded_shares_still_add_up():
    d = _draft("region,share_pct\nN,33.3\nS,33.3\nE,33.3\nTotal,100\n")
    assert "Total" not in _shown(d)
    assert d.story["scenes"][0]["id"] == "scene-mix"   # the waffle, which needs shares of 100


def test_a_large_table_is_checked_in_one_pass():
    """The first version looked at every label against every other in every
    period: a year of 50 stores did not finish in two minutes."""
    import time

    from dstory.draft import _totals_in

    days, stores = 365, 400
    table = pd.DataFrame({f"s{i}": [(i * 7 + d * 3) % 900 + 1 for d in range(days)] for i in range(stores)})
    table["Everything"] = table.sum(axis=1)
    start = time.perf_counter()
    assert _totals_in(table, set()) == ["Everything"]
    assert time.perf_counter() - start < 5


def test_the_names_that_read_as_a_total():
    for name in ("Total", "TOTAL", "Grand total", "Total sales", "Totals", "Sub-total", "All",
                 "All regions", "Overall", "Gesamt", "Summe", "Totaal"):
        assert _TOTAL_RE.match(name), name
    for name in ("North", "Totally Tea", "Allied", "Summer", "Wall", "Overalls"):
        assert not _TOTAL_RE.match(name), name
