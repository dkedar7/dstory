"""examples/seattle_bikes.py: the portal's raw hourly rows become an average day."""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def test_hourly_rows_become_an_average_weekday_and_weekend_day():
    sys.path.insert(0, str(ROOT / "examples"))
    try:
        from seattle_bikes import average_days
    finally:
        sys.path.pop(0)
    hours = pd.date_range("2024-11-25", "2024-12-08 23:00", freq="h")
    raw = pd.DataFrame({"Date": hours.strftime("%m/%d/%Y %I:%M:%S %p"),
                        "Fremont Bridge Sidewalks, south of N 34th St Total":
                            [10 if t.day_of_week < 5 else 4 for t in hours],
                        "Fremont Bridge Sidewalks, south of N 34th St Cyclist West Sidewalk": 1})
    got = average_days(raw)
    # December is left out of every year, so that years compare like with like.
    assert got.to_dict("records") == [
        {"year": 2024, "days": "Weekdays", "average_crossings_a_day": 240},
        {"year": 2024, "days": "Weekends", "average_crossings_a_day": 96}]
