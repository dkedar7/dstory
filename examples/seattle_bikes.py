"""A city's raw download, turned into a data story, start to finish.

Seattle counts the bicycles and scooters that cross the Fremont Bridge, hour by
hour, since October 2012, and publishes the counts (public domain):
https://data.seattle.gov/d/65db-xm6k

    pip install "dstory[all]" && playwright install chromium
    python examples/seattle_bikes.py          # -> seattle-bikes/dist/story.html

The question: did the commute come back? So the 124,000 hourly rows become one
average day for weekdays and one for weekends, each year. dstory picks the
charts, writes the headlines and checks every number in them.
"""
import pandas as pd

import dstory

URL = "https://data.seattle.gov/api/v3/views/65db-xm6k/export.csv?accessType=DOWNLOAD"


def average_days(raw: pd.DataFrame) -> pd.DataFrame:
    """Crossings on an average weekday and weekend day, each year from 2013."""
    when = pd.to_datetime(raw["Date"], format="%m/%d/%Y %I:%M:%S %p")
    total = raw[next(c for c in raw.columns if c.endswith("Total"))]
    days = total.groupby(when.dt.normalize()).sum().rename("crossings").reset_index()
    # The latest year has no December yet, and December is a quiet month: compare
    # January to November in every year.
    days = days[(days["Date"].dt.year >= 2013) & (days["Date"].dt.month <= 11)]
    weekend = days["Date"].dt.day_name().isin(["Saturday", "Sunday"])
    days = days.assign(year=days["Date"].dt.year,
                       days=weekend.map({False: "Weekdays", True: "Weekends"}))
    return (days.groupby(["year", "days"])["crossings"].mean().round().astype(int)
            .rename("average_crossings_a_day").reset_index())


if __name__ == "__main__":
    table = average_days(pd.read_csv(URL, thousands=","))
    print(table.pivot(index="year", columns="days", values="average_crossings_a_day"))
    story = dstory.draft(table, title="Seattle's bike commute came back",
                         source="City of Seattle, Fremont Bridge bicycle and scooter counter")
    print(story.explain())
    result = dstory.build(story.story, "seattle-bikes", scenes=story.scenes, vet=True)
    print("Vet:", "passed" if result.report.passed else result.report)
    print("Open", result.html)
