"""#86: rough edges in the drafted Vizzu opener, found on real data.

The axis title is worded like the headline, an acronym in a column name
keeps its capitals in the description, and a category that starts at
zero is said to start from zero, not to "turn positive". The fourth part
of #86 (year labels running into each other on a phone) is a runtime fix,
tested in a browser in tests/test_e2e_matrix.py."""
import pytest

pd = pytest.importorskip("pandas")

from dstory import build, draft  # noqa: E402
from dstory.schema import Story  # noqa: E402
from dstory.vet import check_data_fidelity, check_vizzu_overdraw  # noqa: E402

YEARS = [2000, 2005, 2010, 2015, 2020, 2025]
SERIES = {"Coal": [120, 135, 108, 76, 5, 1],
          "Gas": [148, 153, 176, 100, 111, 91],
          "Wind": [1, 3, 10, 40, 75, 85],
          "Solar": [0, 0, 0, 8, 13, 19]}


def _grid(measure="terawatt_hours", series=SERIES):
    return pd.DataFrame([{"year": y, "source": s, measure: v}
                         for s, vals in series.items() for y, v in zip(YEARS, vals)])


def _opener(d):
    scene = d.story["scenes"][0]
    assert scene["id"] == "scene-opener" and scene["kind"] == "vizzu"
    return scene


# ---------- the axis title ----------

def test_the_openers_axis_title_is_worded_like_its_headline():
    d = draft(_grid(), title="Grid")
    f1, f2 = _opener(d)["frames"]
    assert "terawatt hours" in f1["headline"] and "terawatt_hours" not in f1["headline"]
    assert f1["config"]["channels"]["y"] == {"set": ["source", "terawatt_hours"],
                                             "title": "terawatt hours"}
    assert f2["config"]["channels"]["y"] == {"set": "terawatt_hours", "title": "terawatt hours"}
    # The longer form is one Vizzu takes, and every reader of a channel follows it.
    Story.model_validate(d.story)
    assert check_vizzu_overdraw(d.story) == []
    assert check_data_fidelity("", d.story).passed


def test_a_column_that_is_already_words_keeps_the_plain_channel():
    """Nothing changes for a story whose column needs no rewording: the
    config is byte for byte what earlier versions wrote."""
    f1, f2 = _opener(draft(_grid("twh"), title="Grid"))["frames"]
    assert f1["config"] == {"channels": {"x": "year", "y": ["source", "twh"], "color": "source",
                                         "label": None}, "geometry": "rectangle"}
    assert f2["config"]["channels"]["y"] == "twh"


# ---------- the description ----------

def test_the_openers_description_keeps_an_acronyms_capitals():
    alt = _opener(draft(_grid("TWh"), title="Grid"))["alt"]
    assert alt.startswith("Animated chart of total TWh by year, 2000 to 2025")
    assert "twh" not in alt


def test_the_openers_description_words_the_column_as_the_headline_does():
    alt = _opener(draft(_grid(), title="Grid"))["alt"]
    assert alt.startswith("Animated chart of total terawatt hours by year")


# ---------- a start from zero ----------

def _shift(d):
    return next(s for s in d.story["scenes"] if s["id"] == "scene-shift")


def test_a_category_that_starts_at_zero_is_said_to_start_from_zero():
    d = draft(_grid(), title="Grid")
    shift = _shift(d)
    assert shift["commentary"] == "Solar started from zero in 2000."
    assert "turned positive" not in str(d.story["scenes"])
    assert check_data_fidelity("", d.story).passed


def test_a_real_change_of_sign_is_still_called_one():
    series = dict(SERIES, Solar=[-4, -2, 0, 8, 13, 19])
    text = str(draft(_grid("net_flow", series), title="Grid", opener=False).story["scenes"])
    assert "Solar turned positive" in text and "from zero" not in text


def test_when_nothing_else_moved_the_headline_says_grew_from_zero():
    """No category has a percent change to rank (each starts at zero or
    crosses it), so the from-zero one makes the headline."""
    series = {"Solar": [0, 2, 5, 8, 13, 19], "Storage": [0, 0, 1, 2, 4, 6]}
    d = draft(_grid("terawatt_hours", series), title="Grid", opener=False)
    shift = _shift(d)
    assert shift["headline"] == "Solar grew from zero between 2000 and 2025"
    assert check_data_fidelity("", d.story).passed


def test_the_story_with_all_three_fixes_passes_the_vetter(tmp_path):
    res = build(_grid(), tmp_path / "p", vet=True, browser=False)
    assert res.passed, [(d.name, d.issues) for d in res.report.dimensions if not d.passed]
    fidelity = next(d for d in res.report.dimensions if d.name == "Data fidelity")
    assert fidelity.notes == [], fidelity.notes
