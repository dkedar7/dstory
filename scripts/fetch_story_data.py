"""Fetch the public datasets behind the live stories (docs/stories/).

Each dataset is downloaded from its public source, cut down to the few rows
and columns the story needs, and written as a small tidy CSV to
docs/stories/data/. Nothing is edited by hand: this script is the record of
where every number on the page comes from.

Sources:
  Our World in Data (CC BY 4.0), https://ourworldindata.org/grapher/<chart>
  Wikipedia (CC BY-SA 4.0), "Marathon world record progression"
  City of Seattle (public domain), Fremont Bridge bicycle and scooter counter

Usage:
  uv run --extra prep python scripts/fetch_story_data.py              # download and write
  uv run --extra prep python scripts/fetch_story_data.py --cache DIR  # keep raw downloads in DIR and reuse them

Needs network. It is not run in CI: the CSVs are committed, and
scripts/build_stories.py builds the page from them.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "stories" / "data"
OWID = "https://ourworldindata.org/grapher/{chart}.csv?v=1&csvType=full&useColumnShortNames=true"
WIKI = "https://en.wikipedia.org/w/api.php?action=parse&prop=wikitext&format=json&formatversion=2&page={page}"
AGENT = "Mozilla/5.0 (compatible; data-fetch/1.0)"

G7 = ["Canada", "France", "Germany", "Italy", "Japan", "United Kingdom", "United States"]


def fetch(url: str, name: str, cache: Optional[Path]) -> str:
    if cache and (cache / name).exists():
        return (cache / name).read_text(encoding="utf-8")
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=60) as r:
        text = r.read().decode("utf-8")
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
        (cache / name).write_text(text, encoding="utf-8")
    return text


def owid(chart: str, cache: Optional[Path]) -> pd.DataFrame:
    return pd.read_csv(io.StringIO(fetch(OWID.format(chart=chart), f"{chart}.csv", cache)))


def write(name: str, df: pd.DataFrame) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    df.to_csv(DATA / name, index=False, lineterminator="\n")
    print(f"  wrote {name}: {len(df)} rows, columns {list(df.columns)}")


def solar(cache):
    """Average price of solar modules, constant 2025 US dollars per watt."""
    df = owid("solar-pv-prices", cache)
    df = df[df["entity"] == "World"]
    write("solar-module-prices.csv", pd.DataFrame({
        "year": df["year"].astype(int), "dollars_per_watt": df["cost"].round(2)}))


def inflation(cache):
    """Consumer price inflation in the G7, 2019 to 2024, percent a year."""
    df = owid("inflation-of-consumer-prices", cache)
    df = df[df["entity"].isin(G7) & df["year"].between(2019, 2024)].sort_values(["year", "entity"])
    write("g7-inflation.csv", pd.DataFrame({
        "year": df["year"].astype(int), "country": df["entity"],
        "inflation_pct": df["fp_cpi_totl_zg"].round(1)}))


def fertility(cache):
    """Births per woman in six countries, every fifth year from 1960, and 2023."""
    df = owid("children-born-per-woman", cache)
    keep = ["South Korea", "Japan", "Italy", "France", "United States", "Nigeria"]
    years = list(range(1960, 2021, 5)) + [2023]
    df = df[df["entity"].isin(keep) & df["year"].isin(years)].sort_values(["year", "entity"])
    write("births-per-woman.csv", pd.DataFrame({
        "year": df["year"].astype(int), "country": df["entity"],
        "births_per_woman": df["fertility_rate_hist"].round(2)}))


def renewables(cache):
    """Share of electricity from renewables in eight countries, 2000 and 2024."""
    df = owid("share-electricity-renewables", cache)
    keep = ["Denmark", "Germany", "United Kingdom", "Spain", "United States", "China", "India", "Japan"]
    df = df[df["entity"].isin(keep) & df["year"].isin([2000, 2024])]
    wide = df.pivot(index="entity", columns="year", values="renewable_share_of_electricity__pct").round(1)
    wide = wide.reset_index().rename(columns={"entity": "country", 2000: "2000", 2024: "2024"})
    write("renewable-electricity.csv", wide[["country", "2000", "2024"]])


def generation(cache):
    """Electricity generated in the United Kingdom by source, terawatt-hours,
    every fifth year from 2000 to 2025. Hydro, oil and other renewables,
    each a few percent at most, are added up as "Other"."""
    df = owid("electricity-prod-source-stacked", cache)
    df = df[(df["entity"] == "United Kingdom") & df["year"].isin(range(2000, 2026, 5))].sort_values("year")
    cols = {"Coal": ["coal_generation__twh"], "Gas": ["gas_generation__twh"],
            "Nuclear": ["nuclear_generation__twh"], "Wind": ["wind_generation__twh"],
            "Solar": ["solar_generation__twh"], "Bioenergy": ["bioenergy_stacked_generation__twh"],
            "Other": ["hydro_generation__twh", "oil_generation__twh", "other_renewables_generation__twh"]}
    rows = [{"year": int(r["year"]), "source": name,
             "terawatt_hours": round(float(sum(r[c] for c in parts)), 1)}
            for _, r in df.iterrows() for name, parts in cols.items()]
    write("uk-generation.csv", pd.DataFrame(rows))


_MONTHS = ("January|February|March|April|May|June|July|August|September|October|November|December")


def marathon(cache):
    """The men's marathon world record at the end of each year it fell, in minutes."""
    page = "Marathon_world_record_progression"
    raw = fetch(WIKI.format(page=urllib.parse.quote(page)), f"{page}.json", cache)
    text = json.loads(raw)["parse"]["wikitext"]
    start = text.index("==Men==")
    table = text[text.index("{|", start):text.index("\n|}", start)]
    best: dict[int, float] = {}
    for row in table.split("\n|-")[2:]:
        t = re.search(r"\|\s*(\d):(\d\d):(\d\d(?:\.\d+)?)", row)
        d = re.search(rf"(?:{_MONTHS})\s+\d{{1,2}},\s+(\d{{4}})", row)
        if not (t and d):
            raise SystemExit(f"could not read a row of the marathon table: {row[:120]!r}")
        minutes = int(t.group(1)) * 60 + int(t.group(2)) + float(t.group(3)) / 60
        year = int(d.group(1))
        best[year] = min(minutes, best.get(year, 1e9))
    rows, record = [], 1e9
    for year in sorted(best):
        if best[year] < record:                # a record, by definition, only falls
            record = best[year]
            rows.append({"year": year, "record_minutes": round(record, 2)})
    write("marathon-record.csv", pd.DataFrame(rows))


def bikes(cache):
    """Crossings of Seattle's Fremont Bridge on an average weekday and weekend
    day, 2013 to 2026, as examples/seattle_bikes.py works them out."""
    sys.path.insert(0, str(ROOT / "examples"))
    from seattle_bikes import URL as EXPORT, average_days
    raw = pd.read_csv(io.StringIO(fetch(EXPORT, "fremont-bridge.csv", cache)), thousands=",")
    write("seattle-bikes.csv", average_days(raw))


ALL = [solar, inflation, fertility, renewables, marathon, generation, bikes]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cache", type=Path, help="keep raw downloads here and reuse them")
    ap.add_argument("--only", choices=[f.__name__ for f in ALL], help="fetch one dataset")
    args = ap.parse_args(argv)
    for fn in ALL:
        if args.only and fn.__name__ != args.only:
            continue
        fn(args.cache)
    return 0


if __name__ == "__main__":
    sys.exit(main())
