"""Dec 24 sweep: what `dstory draft` writes about ties, rates, shares and
percent changes, and what the vetter says about them.

#113: a tie at the top or bottom was named as one row ("North leads").
#111: the ranking scene compared rates in relative percent.
#110: the waffle legend printed cell counts as percentages (browser: e2e matrix).
#106: "the biggest shift" ranked by percent over a chart drawn in units.
#107: range-dots, slope and bump charts cut names that fit; vet advised a no-op.
"""
import pytest

pd = pytest.importorskip("pandas")

from dstory import draft  # noqa: E402
from dstory.prep import rank_ties  # noqa: E402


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


def _notes(report):
    return [n for dim in report.dimensions for n in dim.notes]


def _issues(report):
    return [i for dim in report.dimensions for i in dim.issues]


# ---------- #113: ties ----------

TIE = pd.DataFrame({"region": ["North", "South", "East", "West"], "sales": [500, 500, 200, 200]})


def test_a_tie_at_the_top_and_bottom_names_every_row(tmp_path):
    d = draft(TIE, title="T", source="x")
    sc = _scene(d, "scene-rank")
    assert sc["headline"] == "North and South lead on sales"
    assert [s["headline"] for s in sc["steps"]] == ["North and South tie for first",
                                                    "East and West tie for last"]
    assert sc["steps"][0]["state"] == ["North", "South"]
    assert sc["steps"][1]["state"] == ["East", "West"]
    assert _claim(d, "c-rank-low")["text"] == "East and West have the lowest sales, at 200 each."
    assert _claim(d, "c-rank")["text"] == ("North and South (500 each) are 150% higher on sales "
                                           "than East and West (200 each).")
    assert "North and South are highest at 500, East and West lowest at 200" in sc["alt"]
    r = _static_vet(tmp_path, d)
    assert not _issues(r), _issues(r)
    assert not [n for n in _notes(r) if "tie" in n], _notes(r)


def test_more_than_three_tied_are_counted():
    df = pd.DataFrame({"region": list("ABCDE"), "sales": [9, 9, 9, 9, 2]})
    sc = _scene(draft(df, title="T", source="x"), "scene-rank")
    assert sc["headline"] == "4 region values tie for the lead on sales"
    assert "4 region values" in sc["plain_numbers"]


def test_every_row_level_says_nothing_leads():
    # A constant column is refused; rows that sum to the same total are not.
    df = pd.DataFrame({"region": ["A", "A", "B", "C"], "sales": [3, 4, 7, 7]})
    d = draft(df, title="T", source="x")
    sc = _scene(d, "scene-rank")
    assert sc["headline"] == "Every region has the same sales"
    assert sc["steps"][0]["headline"] == "No region leads"
    assert "leads" not in sc["alt"] and "highest" not in sc["alt"]


def test_one_leader_reads_as_before():
    df = pd.DataFrame({"region": ["North", "South", "East"], "sales": [500, 400, 200]})
    d = draft(df, title="T", source="x")
    sc = _scene(d, "scene-rank")
    assert sc["headline"] == "North leads on sales"
    assert [s["state"] for s in sc["steps"]] == ["North", "East"]
    assert _claim(d, "c-rank")["text"] == "North is 150% higher than East."
    assert _claim(d, "c-rank-low")["text"] == "East has the lowest sales, at 200."


def test_tied_shares_are_named_together_and_told_apart_from_the_next():
    df = pd.DataFrame({"year": [2020] * 3 + [2024] * 3,
                       "answer": ["Yes", "No", "Unsure"] * 2,
                       "share_pct": [40, 30, 30, 33.4, 33.4, 33.2]})
    d = draft(df, title="T", source="x")
    assert _claim(d, "c-mix-lead")["text"] == "In 2024, No and Yes hold the largest shares: 33.4% each"
    assert _claim(d, "c-mix-next")["text"] == "Unsure is next, at 33.2%."
    assert _claim(d, "c-mix-next")["from"]["rank"]["is"] == 3


def test_equal_shares_say_so():
    df = pd.DataFrame({"answer": ["Yes", "Yes", "No", "Unsure"], "votes": [10, 23.4, 33.4, 33.4]})
    d = draft(df, title="T", source="x")
    assert _claim(d, "c-mix-lead")["text"] == "No, Unsure and Yes hold equal shares: 33% each"
    assert not any(c["id"] == "c-mix-next" for c in d.story["claims"])


ROWS = [{"region": r, "sales": v} for r, v in
        (("North", 500), ("South", 500), ("East", 200), ("West", 200))]
LOW = {"op": "value", "of": {"sum": "sales", "where": {"region": "West"}},
       "rank": {"by": "region", "is": -1}}


def test_rank_ties_finds_the_rows_that_share_the_rank():
    assert rank_ties(LOW, ROWS) == ["East"]
    assert rank_ties({**LOW, "rank": {"by": "region", "is": 1},
                      "of": {"sum": "sales", "where": {"region": "North"}}}, ROWS) == ["South"]
    assert rank_ties({k: v for k, v in LOW.items() if k != "rank"}, ROWS) == []
    assert rank_ties(LOW, [r for r in ROWS if r["region"] != "East"]) == []


def _hand_written(tmp_path, text):
    from dstory import build
    story = {"meta": {"title": "T", "sources": ["x"]},
             "datasets": {"d": ROWS},
             "scenes": [{"id": "s1", "kind": "simple", "dataset": "d", "headline": text,
                         "alt": "Bars of four regions."}],
             "claims": [{"id": "c1", "text": text, "value": 200, "scene": "s1", "from": LOW}]}
    from dstory import recipe_js
    r = build(story, tmp_path / "p", scenes={"s1": recipe_js("bar-steps", "s1")}, vet=False)
    from dstory.vet import vet
    return vet(r.html, data=r.project / "data.json", browser=False)


def test_the_vetter_notes_a_superlative_that_hides_a_tie(tmp_path):
    r = _hand_written(tmp_path, "West has the lowest sales, at 200.")
    tie = [n for n in _notes(r) if "same value" in n]
    assert len(tie) == 1, _notes(r)
    assert "'East'" in tie[0] and "ranks last" in tie[0] and "say they tie" in tie[0]


@pytest.mark.parametrize("text", ["East and West have the lowest sales, at 200.",
                                  "West ties East for the lowest sales, at 200."])
def test_the_vetter_is_quiet_when_the_tie_is_said(tmp_path, text):
    r = _hand_written(tmp_path, text)
    assert not [n for n in _notes(r) if "same value" in n], _notes(r)


# ---------- #111: rates are compared in points ----------

UNEMP = pd.DataFrame({"country": ["Spain", "Italy", "France", "Germany"],
                      "unemployment_rate": [11.4, 6.6, 7.4, 3.4]})


@pytest.mark.parametrize("compare", ["auto", "points"])
def test_a_rate_ranking_is_compared_in_points(tmp_path, compare):
    d = draft(UNEMP, title="T", source="x", compare=compare)
    c = _claim(d, "c-rank")
    assert c["text"] == "Spain's unemployment rate is 8 points higher than Germany's."
    assert c["from"]["op"] == "pp" and "scale" not in c["from"]
    assert c["value"] == pytest.approx(8.0)
    r = _static_vet(tmp_path, d)
    assert not _issues(r), _issues(r)
    assert not [n for n in _notes(r) if "relative percent" in n], _notes(r)


def test_compare_percent_keeps_the_relative_wording():
    d = draft(UNEMP, title="T", source="x", compare="percent")
    assert _claim(d, "c-rank")["text"] == "Spain is 235% higher than Germany."


def test_fractions_are_compared_in_points_too():
    df = pd.DataFrame({"team": ["A", "B", "C"], "win_rate": [0.62, 0.48, 0.31]})
    c = _claim(draft(df, title="T", source="x"), "c-rank")
    assert c["text"] == "A's win rate is 31 points higher than C's."
    assert c["from"]["scale"] == 100.0


def test_a_name_ending_in_s_takes_an_apostrophe_only():
    df = pd.DataFrame({"item": ["Trust in managers", "Fair pay", "Good tools"],
                       "agree_pct": [72.4, 38.9, 55.0]})
    c = _claim(draft(df, title="T", source="x"), "c-rank")
    assert c["text"] == "Trust in managers' agree is 33.5 points higher than Fair pay's."


# ---------- #106: a percent superlative says it is one ----------

JOBS = pd.DataFrame(
    [(2000, n, a) for n, a, _ in (
        ("Construction", 745, 0), ("Manufacturing", 734, 0), ("Wholesale and Retail Trade", 1000, 0),
        ("Finance", 228, 0), ("Education and Health", 353, 0), ("Leisure and hospitality", 782, 0),
        ("Government", 430, 0), ("Mining and Extraction", 19, 0))]
    + [(2010, n, b) for n, b in (
        ("Construction", 2440), ("Manufacturing", 1814), ("Wholesale and Retail Trade", 2071),
        ("Finance", 708), ("Education and Health", 1200), ("Leisure and hospitality", 1597),
        ("Government", 880), ("Mining and Extraction", 79))],
    columns=["year", "industry", "unemployed"])


def test_a_count_shift_says_percentage_and_the_dots_sort_by_it(tmp_path):
    d = draft(JOBS, title="T", source="BLS")
    sc = _scene(d, "scene-shift")
    assert sc["headline"] == ("Mining and Extraction rose 316% between 2000 and 2010, the biggest "
                              "percentage change of any industry")
    assert sc["commentary"] == "Leisure and hospitality changed least in percentage terms: it doubled."
    assert sc["config"]["sort"] == "pct"
    assert sc["alt"].startswith("Dot chart, sorted by percent change,")
    r = _static_vet(tmp_path, d)
    assert not _issues(r), _issues(r)


def test_a_share_shift_keeps_its_wording_and_sort():
    df = pd.DataFrame({"year": [2015] * 3 + [2024] * 3,
                       "source": ["Coal", "Gas", "Wind"] * 2,
                       "share_pct": [40, 35, 25, 16, 39, 45]})
    sc = _scene(draft(df, title="T", source="x"), "scene-shift")
    assert "the biggest shift of any source" in sc["headline"]
    assert "sort" not in sc["config"]


def test_a_tie_for_the_biggest_change_is_not_the_biggest():
    df = pd.DataFrame({"year": [2000] * 3 + [2010] * 3, "region": ["A", "B", "C"] * 2,
                       "people": [100, 200, 300, 200, 400, 330]})
    sc = _scene(draft(df, title="T", source="x"), "scene-shift")
    assert "biggest" not in sc["headline"], sc["headline"]


# ---------- #107: no copy-again advice for a current recipe ----------

def test_a_current_recipe_is_recognised(tmp_path):
    from dstory import build, recipe_js
    from dstory.vet import _current_recipe_scenes
    story = {"meta": {"title": "T", "sources": ["x"]},
             "datasets": {"d": [{"label": "A", "start": 1, "end": 2}]},
             "scenes": [{"id": "a", "kind": "simple", "dataset": "d", "headline": "A", "alt": "A."},
                        {"id": "b", "kind": "simple", "dataset": "d", "headline": "B", "alt": "B."}]}
    old = recipe_js("range-dots", "b").replace("const rowH = 36;", "const rowH = 40;")
    r = build(story, tmp_path / "p", scenes={"a": recipe_js("range-dots", "a"), "b": old},
              vet=False)
    assert _current_recipe_scenes(r.html.read_text(encoding="utf-8")) == {"a"}


# ---------- Thursday's wording batch: #85 (x3, septupled), #88 (direction of a multiple) ----------

def _wind(tmp_path, headline, value=6.0, text="Wind rose 6-fold"):
    import dstory
    spec = {"meta": {"title": "T"},
            "claims": [{"id": "c", "text": text, "value": value, "unit": "ratio", "scene": "s"}],
            "scenes": [{"id": "s", "headline": headline, "commentary": text + "."}]}
    return dstory.build(spec, tmp_path / "w", vet=False)


@pytest.mark.parametrize("headline", [
    "Wind grew x3 in a decade", "Wind is up x9 since 2015", "Wind septupled in a decade",
    "Wind decupled in a decade", "Wind sextupled, then septupled",
    "Wind fell 6-fold", "Wind fell sixfold", "Wind dropped 6x",
    "Wind is now a sixth of its 2015 level", "Wind is a sixth of what it was",
    "Wind rose nine-times over"])
def test_a_wording_that_disagrees_with_a_6x_rise_is_blocked(tmp_path, headline):
    from dstory.bundle import ClaimDriftError
    with pytest.raises(ClaimDriftError):
        _wind(tmp_path, headline)


@pytest.mark.parametrize("headline", [
    "Wind sextupled in a decade", "Wind is up x6 since 2015", "Wind grew 6x", "Wind rose sixfold",
    "Wind rose 6-fold, from a small base"])
def test_a_wording_that_agrees_with_a_6x_rise_builds(tmp_path, headline):
    assert _wind(tmp_path, headline).html.exists()


@pytest.mark.parametrize("headline", ["Coal fell 6-fold", "Coal dropped 6x",
                                      "Coal is now a sixth of its 2015 level"])
def test_a_fall_to_a_sixth_may_be_said_as_a_fold(tmp_path, headline):
    # "fell 6-fold" was blocked against a real fall to a sixth (#88).
    assert _wind(tmp_path, headline, value=1 / 6,
                 text="Coal fell to a sixth of its 2015 level").html.exists()


@pytest.mark.parametrize("headline", ["Coal rose 6-fold", "Coal is six times its 2015 level"])
def test_a_rise_against_a_fall_to_a_sixth_is_blocked(tmp_path, headline):
    from dstory.bundle import ClaimDriftError
    with pytest.raises(ClaimDriftError):
        _wind(tmp_path, headline, value=1 / 6, text="Coal fell to a sixth of its 2015 level")


@pytest.mark.parametrize("text", ["The chip runs x86 code", "Model x1000 sold well",
                                  "a 3x3 grid of panels"])
def test_a_name_with_an_x_is_not_a_multiple(text):
    import importlib
    V = importlib.import_module("dstory.vet")
    assert V._ratio_mentions(text) == []
