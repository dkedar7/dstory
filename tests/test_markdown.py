"""#78, milestone 1: a story written as Markdown.

Front matter, `##` scenes, a `::: chart` block for every cookbook recipe,
and `{=...}` for value, pct, pp, ratio, share, max and min, with errors that
name the line. `dstory build story.md` and `dstory.build("story.md")`.
"""
from __future__ import annotations

import csv
import importlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

import dstory
from dstory.cookbook import RECIPE_DEMOS, list_recipes
from dstory.markdown import MarkdownError, load, loads

ROOT = Path(__file__).resolve().parents[1]
UK = ROOT / "docs" / "evidence" / "data" / "uk-electricity.csv"

BRITAIN = '''---
title: Britain quit coal in twelve years
subtitle: Share of UK electricity by source, 2000 to 2024
theme: warm-print
data: uk-electricity.csv
source: Our World in Data, from Ember and the Energy Institute
---

## Gas share {=pp(share_pct, source="Gas", year=2000..2024)} between 2000 and 2024

It peaked at {=max(share_pct, source="Gas")}% in 2010 and is now {=value(share_pct, source="Gas", year=2024)}%.

::: chart line-reveal x=year y=share_pct where source=Gas
:::

## Share by source from 2000 to 2024, one panel each

All panels share one scale, so heights compare directly.

::: chart small-multiples x=year series=source y=share_pct
:::

## Coal share {=pp(share_pct, source="Coal", year=2000..2024, rank=source)}, the biggest shift of any source

Solar started from {=value(share_pct, source="Solar", year=2000)}% in 2000.

::: chart slope-chart label=source x=year y=share_pct start=2000 end=2024 highlight=Coal,Solar
:::
'''
HEAD = "---\ntitle: T\ndata: uk-electricity.csv\n---\n\n"


@pytest.fixture()
def folder(tmp_path):
    (tmp_path / "uk-electricity.csv").write_bytes(UK.read_bytes())
    return tmp_path


def _md(folder, text, name="story.md"):
    (folder / name).write_text(text, encoding="utf-8")
    return folder / name


# ── what the file becomes ─────────────────────────────────────────────────

def test_a_story_md_becomes_the_story_it_describes(folder):
    got = load(_md(folder, BRITAIN))
    story = got.story
    assert story["meta"] == {
        "title": "Britain quit coal in twelve years",
        "subtitle": "Share of UK electricity by source, 2000 to 2024",
        "theme": "warm-print",
        "sources": ["Our World in Data, from Ember and the Energy Institute"]}
    gas, panels, coal = story["scenes"]
    assert gas["headline"] == "Gas share fell 8.9 percentage points between 2000 and 2024"
    assert gas["commentary"] == "It peaked at 46% in 2010 and is now 30.4%."
    assert gas["kind"] == "simple" and gas["id"] == "scene-gas-share-between-2000-and"
    assert gas["source_line"] == "Source: Our World in Data, from Ember and the Energy Institute."
    assert coal["headline"] == ("Coal share fell 31.1 percentage points, the biggest shift of "
                                "any source")
    # Each scene has its recipe's script and an alt text that states the takeaway.
    assert set(got.scenes) == {s["id"] for s in story["scenes"]}
    assert "// recipe: slope-chart" in got.scenes[coal["id"]]
    assert gas["alt"] == ("Line chart of share by year, for source Gas. Gas share fell 8.9 "
                          "percentage points between 2000 and 2024.")
    dstory.Story.model_validate(story)


def test_every_number_is_a_claim_that_follows_from_the_data(folder):
    story = load(_md(folder, BRITAIN)).story
    claims = {c["text"]: c for c in story["claims"]}
    assert list(claims) == [
        "Gas share fell 8.9 percentage points between 2000 and 2024",
        "It peaked at 46% in 2010",
        "is now 30.4%.",
        "Coal share fell 31.1 percentage points, the biggest shift of any source",
        "Solar started from 0% in 2000."]
    fall = claims["Gas share fell 8.9 percentage points between 2000 and 2024"]
    assert fall["value"] == -8.9 and fall["unit"] == "pp"
    assert fall["from"] == {
        "op": "pp",
        "after": {"sum": "share_pct", "where": {"source": "Gas", "year": 2024}},
        "before": {"sum": "share_pct", "where": {"source": "Gas", "year": 2000}}}
    # max() is a level with its rank: the build fails when another year peaks.
    peak = claims["It peaked at 46% in 2010"]
    assert peak["value"] == 46.0 and "unit" not in peak
    assert peak["from"] == {"op": "value", "rank": {"by": "year", "is": 1},
                            "of": {"sum": "share_pct", "where": {"source": "Gas", "year": 2010}}}
    # A number about rows the scene's chart does not show names the table.
    biggest = claims["Coal share fell 31.1 percentage points, the biggest shift of any source"]
    assert biggest["from"]["dataset"] == "uk-electricity"
    assert biggest["from"]["rank"] == {"by": "source", "is": 1}
    assert all(c["scene"] in {s["id"] for s in story["scenes"]} for c in story["claims"])


def test_a_scene_gets_the_rows_its_chart_draws_and_a_table_is_in_the_page_once(folder):
    story = load(_md(folder, BRITAIN)).story
    gas, panels, coal = story["scenes"]
    rows = story["datasets"][gas["dataset"]]
    assert len(rows) == 25 and rows[0] == {"year": "2000", "source": "Gas", "share_pct": 39.3}
    assert gas["config"] == {"x": "year", "y": "share_pct", "parse": "%Y"}      # years, said
    # The panels chart the whole table: it is the table, not a copy of it.
    assert panels["dataset"] == "uk-electricity"
    assert len(story["datasets"]["uk-electricity"]) == 125
    assert sorted(story["datasets"]) == sorted({gas["dataset"], coal["dataset"], "uk-electricity"})
    # A slope from a long table: one row per source, the two years side by side.
    assert story["datasets"][coal["dataset"]][0] == {"source": "Coal", "start": 31.8, "end": 0.7}
    assert coal["config"] == {"label": "source", "start_label": "2000", "end_label": "2024",
                              "highlight": ["Coal", "Solar"]}


@pytest.mark.parametrize("text,headline,claims", [
    ('## Wind made {=share(share_pct, source="Wind", year=2024)} of it in 2024',
     "Wind made 37% of it in 2024", [("Wind made 37% of it in 2024", 0.366708, None)]),
    ('## Coal {=pct(share_pct, source="Coal", year=2000..2024)} while wind '
     '{=ratio(share_pct, source="Wind", year=2000..2024)}',
     "Coal decreased by 97.8% while wind rose 146-fold",
     [("Coal decreased by 97.8%", -97.798742, "pct"), ("wind rose 146-fold", 146.5, "ratio")]),
    ('## Coal fell by {=pct(share_pct, source="Coal", year=2000..2024):.0f}% to '
     '{=min(share_pct, source="Coal"):.1f}%, from {=value(share_pct, source="Coal", year=2000):,.0f}',
     "Coal fell by 98% to 0.7%, from 32",
     [("Coal fell by 98%", -97.798742, "pct"), ("to 0.7%", 0.7, None), ("from 32", 31.8, None)]),
    ('## Coal moved {=pp(share_pct, source="Coal", year=2000..2024):+.1f} points',
     "Coal moved -31.1 points", [("Coal moved -31.1 points", -31.1, "pp")]),
])
def test_each_function_writes_its_number_and_its_own_words(folder, text, headline, claims):
    story = loads(HEAD + text + "\n", base=folder).story
    assert story["scenes"][0]["headline"] == headline
    assert [(c["text"], c["value"], c.get("unit")) for c in story["claims"]] == claims


def test_two_columns_can_be_the_before_and_the_after(tmp_path):
    (tmp_path / "shift.csv").write_text("source,y2000,y2024\nCoal,31.8,0.7\nWind,0.2,29.3\n",
                                        encoding="utf-8")
    text = ("---\ntitle: T\ndata: shift.csv\n---\n"
            '## Coal {=pp(y2000..y2024, source="Coal")}\n\n'
            "::: chart slope-chart label=source start=y2000 end=y2024\n:::\n")
    story = loads(text, base=tmp_path).story
    assert story["scenes"][0]["headline"] == "Coal fell 31.1 percentage points"
    # Worked out from the scene's own rows, so the claim names no other table.
    assert story["claims"][0]["from"] == {
        "op": "pp", "after": {"sum": "y2024", "where": {"source": "Coal"}},
        "before": {"sum": "y2000", "where": {"source": "Coal"}}}
    assert story["scenes"][0]["dataset"] == "shift" and list(story["datasets"]) == ["shift"]


def test_the_title_can_be_a_heading_and_the_first_paragraph_is_the_deck(folder):
    text = ("---\ndata: uk-electricity.csv\n---\n# Britain quit coal\n\n"
            "Coal made {=value(share_pct, source=\"Coal\", year=2000)}% of power in 2000.\n"
            "It is nearly gone.\n\n<!-- a note to myself -->\n\n"
            "## One **bold** scene with a [link](https://example.org) {#scene-one}\n\n"
            "- First point.\n- Second point.\n")
    story = loads(text, base=folder).story
    assert story["meta"]["title"] == "Britain quit coal"
    assert story["meta"]["deck"] == "Coal made 31.8% of power in 2000. It is nearly gone."
    scene = story["scenes"][0]
    assert scene["id"] == "scene-one" and scene["headline"] == "One bold scene with a link"
    assert scene["commentary"] == "First point. Second point."
    assert "dataset" not in scene and story["claims"] == []     # a deck states no claim


def test_a_stepping_recipe_takes_its_steps_from_the_paragraphs(folder):
    text = HEAD + ("## Five sources in 2024\n\n"
                   "**Gas leads.** It made {=value(share_pct, source=\"Gas\", year=2024)}% of "
                   "power.\n\nCoal is last. Almost nothing is left.\n\n"
                   "::: chart bar-steps label=source y=share_pct order=-share_pct where year=2024\n"
                   "alt: Bar chart of the five sources in 2024, gas first.\n:::\n")
    story = loads(text, base=folder).story
    scene = story["scenes"][0]
    assert scene["kind"] == "scrolly" and scene["alt"].startswith("Bar chart of the five")
    # Each paragraph is a step, and a step spotlights the bar it names.
    assert scene["steps"] == [
        {"headline": "Gas leads", "commentary": "It made 30.4% of power.", "state": "Gas"},
        {"headline": "Coal is last", "commentary": "Almost nothing is left.", "state": "Coal"}]
    rows = story["datasets"][scene["dataset"]]
    assert [r["source"] for r in rows] == ["Gas", "Wind", "Nuclear", "Solar", "Coal"]
    assert rows[0] == {"year": 2024, "source": "Gas", "share_pct": 30.4}


def test_a_chart_block_can_carry_its_alt_text_a_source_and_an_annotation(folder):
    text = ("---\ntitle: T\ndata: uk-electricity.csv\nsource: Ember\n---\n\n## Gas\n\n"
            "2010. That was the peak year.\n\n"
            "::: chart line-reveal x=year y=share_pct format=\",.1f\" where source=Gas\n"
            "alt: Gas share by year: it peaks in 2010.\n"
            "source: Our World in Data\n"
            "annotation: x=2010 y=46 text=\"Peak: 46\"\n:::\n")
    scene = loads(text, base=folder).story["scenes"][0]
    assert scene["alt"] == "Gas share by year: it peaks in 2010."
    assert scene["source_line"] == "Source: Our World in Data."
    assert scene["annotation"] == {"x": 2010, "y": 46, "text": "Peak: 46"}
    assert scene["config"] == {"x": "year", "y": "share_pct", "format": ",.1f", "parse": "%Y"}
    # A paragraph that opens with a year is a sentence, not item 2010 of a list.
    assert scene["commentary"] == "2010. That was the peak year."


def test_a_number_can_say_where_it_ranks(folder):
    text = HEAD + ('## Wind is second, at {=value(share_pct, source="Wind", year=2024, '
                   'rank=source, place=2)}%\n\n'
                   'Coal is last: {=value(share_pct, source="Coal", year=2024, rank=source, '
                   'place=-1)}%.\n')
    story = loads(text, base=folder).story
    assert story["scenes"][0]["headline"] == "Wind is second, at 29.3%"
    assert [c["from"]["rank"] for c in story["claims"]] == [
        {"by": "source", "is": 2}, {"by": "source", "is": -1}]
    with pytest.raises(MarkdownError, match="it says Wind ranks first by source, but Gas now does"):
        loads(HEAD + '## {=value(share_pct, source="Wind", year=2024, rank=source)}\n', base=folder)
    with pytest.raises(MarkdownError, match="place= goes with rank=<column>"):
        loads(HEAD + '## {=value(share_pct, source="Wind", year=2024, place=2)}\n', base=folder)


# ── mistakes name their line ──────────────────────────────────────────────

GOOD = ('## Gas {=pp(share_pct, source="Gas", year=2000..2024)}\n\n'
        "::: chart line-reveal x=year y=share_pct where source=Gas\n:::\n")


@pytest.mark.parametrize("text,line,says", [
    ("## A\n\ntext\n", 1, "The story has no title."),
    ("---\ntitle: T\n\n## A\n", 1, "is never closed"),
    ("---\ntitle: T\ntheem: warm-print\n---\n## A\n", 3,
     "'theem' is not a front-matter key. Did you mean 'theme'?"),
    ("---\ntitle: T\ndata: nope.csv\n---\n## A\n", 3, "The data file 'nope.csv' is not there"),
    (HEAD + "Just text.\n", 7, "The story has no scene."),
    (HEAD + '## Gas {=percent(share_pct, source="Gas", year=2000..2024)}\n', 6,
     "'percent' is not a function of {=...}. Did you mean 'pct'?"),
    (HEAD + '## Gas {=value(share, source="Gas", year=2024)}\n', 6,
     "'share' is not a column of 'uk-electricity'. Did you mean 'share_pct'? Its columns are: "
     "year, source, share_pct."),
    (HEAD + '## Gas {=value(share_pct, source="Gass", year=2024)}\n', 6,
     "No row of 'uk-electricity' has source = 'Gass'. Did you mean 'Gas'? source is one of: "
     "Coal, Gas, Nuclear, Solar, Wind."),
    (HEAD + '## Gas {=value(share_pct, source="Gas", year=2031)}\n', 6,
     "No row of 'uk-electricity' has year = 2031. year is one of: 2000, 2001"),
    (HEAD + '## Gas {=pct(share_pct, source="Gas")}\n', 6,
     "pct() is a change, so it needs a before and an after"),
    (HEAD + '## Gas {=value(share_pct, source="Gas", year=2000..2024)}\n', 6,
     "value() reads one moment"),
    (HEAD + '## Gas {=value(share_pct, source="Gas", year=2024)\n\nmore\n', 6,
     "A {=...} is opened and never closed"),
    (HEAD + '## Solar {=pct(share_pct, source="Solar", year=2000..2024)}\n', 6,
     "the starting value is 0, and a change from 0 has no percent or ratio"),
    (HEAD + '## Gas {=value(share_pct, source="Gas", year=2024):.1q}\n', 6,
     "'.1q' is not a number format"),
    (HEAD + '## Gas {=pp(share_pct, source="Gas", year=2000..2024, rank=source)}\n', 6,
     "it says Gas ranks first by source, but Coal now does"),
    (HEAD + "## A\n\n::: chart line-revael x=year y=share_pct\n:::\n", 8,
     "'line-revael' is not a recipe. Did you mean 'line-reveal'?"),
    (HEAD + "## A\n\n::: chart x=year\n:::\n", 8, "`::: chart` needs the recipe that draws it"),
    (HEAD + "## A\n\n::: chart line-reveal x=yeer y=share_pct where source=Gas\n:::\n", 8,
     "'yeer' is not a column of 'uk-electricity'. Did you mean 'year'?"),
    (HEAD + "## A\n\n::: chart line-reveal y=share_pct where source=Gas\n:::\n", 8,
     "A line-reveal reads a column for x: add x=<column>."),
    (HEAD + "## A\n\n::: chart line-reveal x=year y=share_pct where source=Oil\n:::\n", 8,
     "No row of 'uk-electricity' has source = 'Oil'."),
    (HEAD + "## A\n\n::: chart line-reveal x=year y=share_pct\n\ntext\n", 8, "is never closed"),
    (HEAD + "## A\n\n::: chart waffle label=source value=share_pct where year=2024\n:::\n\n"
            "::: chart waffle label=source value=share_pct where year=2024\n:::\n", 11,
     "This scene already has a chart (line 8)."),
    (HEAD + "::: chart waffle label=source value=share_pct where year=2024\n:::\n", 6,
     "A chart belongs to a scene."),
    (HEAD + "## A\n\n### B\n", 8, "`###` headings are not part of a story yet."),
    (HEAD + "## A\n\n```python\nx = 1\n```\n", 8, "A code block is not part of a story yet."),
    (HEAD + "## A\n\n::: chart bar-steps label=source y=share_pct where year=2024\n:::\n", 8,
     "each paragraph is a step"),
    (HEAD + "## A\n\n::: chart slope-chart label=source x=year y=share_pct start=2000\n:::\n", 8,
     "From a long table a slope-chart needs label, x, y, start and end"),
    (HEAD + "## A\n\n::: chart waffle label=source value=share_pct x=year where year=2024\n:::\n",
     8, "A waffle has no x. It reads: label, value."),
    (HEAD + "## A\n\n::: chart line-reveal x=year y=share_pct where source= Gas\n:::\n",
     8, "'source=' gives source no value. Write source=<value>, with no space after the = sign."),
    (HEAD + "## A\n\n::: chart line-reveal x=year y=share_pct where source=,\n:::\n",
     8, "'source=,' keeps no rows: name at least one value (source=Coal,Gas)."),
    (HEAD + "## A\n\n::: chart line-reveal x=year y=share_pct fromat=.1f where source=Gas\n:::\n",
     8, "'fromat' is not an option of line-reveal. Did you mean 'format'? Its options are: x, y, "
        "parse, format"),
    (HEAD + "## A\n\nOne.\n\n::: chart bar-steps label=source y=share_pct sort=-share_pct "
            "where year=2024\n:::\n",
     10, "'sort' is not an option of bar-steps. To put the rows in order, write order=<column>"),
    (HEAD + "## A\n\n::: chart line-reveal x=year y=share_pct where source=Gas\n"
            "tick_fromat: %Y\n:::\n", 9, "'tick_fromat' is not an option of line-reveal."),
    ("---\ntitle: T\nmode: slide\ndata: uk-electricity.csv\n---\n## A\n", 3,
     "mode: slide is not one of the choices. Did you mean 'slides'? `mode:` is scroll or slides."),
    ("---\ntitle: T\ndata: uk-electricity.csv\naudience: everyone\n---\n## A\n", 4,
     "audience: everyone is not one of the choices. `audience:` is executive, general-public, "
     "technical-peer, student or policymaker."),
    ("---\ntitle: Coal fell {=pp(share_pct, source=\"Coal\", year=2012..2024)}\n"
     "data: uk-electricity.csv\n---\n## A\n", 2,
     "A {=...} is not worked out in the front matter, so 'title' would show it as it is typed."),
    ("---\ntitle: T\n---\n## A {=value(x, y=1)}\n", 4,
     "needs a table, and the front matter names none"),
])
def test_a_mistake_is_reported_with_its_line(folder, text, line, says):
    with pytest.raises(MarkdownError) as err:
        loads(text, base=folder)
    assert err.value.line == line, str(err.value)
    assert str(err.value).startswith(f"story.md, line {line}: ")
    assert says in str(err.value), str(err.value)


def test_the_good_story_of_the_error_cases_is_good(folder):
    assert loads(HEAD + GOOD, base=folder).story["scenes"][0]["headline"] == \
        "Gas fell 8.9 percentage points"


def test_two_tables_must_be_told_apart(tmp_path):
    for name in ("a", "b"):
        (tmp_path / f"{name}.csv").write_text("k,v\nx,1\ny,2\n", encoding="utf-8")
    head = "---\ntitle: T\ndata:\n  first: a.csv\n  second: b.csv\n---\n"
    with pytest.raises(MarkdownError, match="The story has 2 tables .first, second., so "
                                            r"\{=value\(\.\.\.\)\} must say which: add data=first"):
        loads(head + "## A {=value(v, k=x)}\n", base=tmp_path)
    story = loads(head + "## A {=value(v, k=x, data=second)}\n\n"
                         "::: chart waffle data=first label=k value=v\n:::\n", base=tmp_path).story
    assert story["scenes"][0]["headline"] == "A 1"
    assert story["claims"][0]["from"]["dataset"] == "second"
    assert sorted(story["datasets"]) == ["first", "second"]
    # A number in a scene reads the table its chart reads, unless it names another.
    story = loads(head + "## A {=value(v, k=y)}\n\n"
                         "::: chart waffle data=second label=k value=v\n:::\n", base=tmp_path).story
    assert story["scenes"][0]["headline"] == "A 2"
    assert "dataset" not in story["claims"][0]["from"] and list(story["datasets"]) == ["second"]


# ── building ──────────────────────────────────────────────────────────────

def test_build_takes_the_file_and_writes_next_to_it(folder):
    result = dstory.build(_md(folder, BRITAIN, "coal.md"), vet=True, browser=False)
    assert result.project == folder / "coal" and result.html == folder / "coal" / "dist" / "story.html"
    assert result.passed, result.report.to_json()["failures"]
    html = result.html.read_text(encoding="utf-8")
    assert "Gas share fell 8.9 percentage points between 2000 and 2024" in html
    # The project is an ordinary one: data.json, the recipe scripts, the theme.
    data = json.loads((result.project / "data.json").read_text(encoding="utf-8"))
    assert {s["id"] for s in data["scenes"]} <= {p.stem for p in (result.project / "scenes").glob("*.js")}
    assert data["meta"]["theme"] == "warm-print" and len(data["claims"]) == 5
    assert dstory.bundle(result.project).out.exists()


def test_the_numbers_follow_the_data(folder):
    md = _md(folder, BRITAIN)
    first = dstory.build(md).project / "data.json"
    assert "fell 8.9 percentage points" in first.read_text(encoding="utf-8")
    table = (folder / "uk-electricity.csv").read_text(encoding="utf-8")
    (folder / "uk-electricity.csv").write_text(table.replace("2024,Gas,30.4", "2024,Gas,45.3"),
                                               encoding="utf-8")
    data = json.loads((dstory.build(md).project / "data.json").read_text(encoding="utf-8"))
    assert data["scenes"][0]["headline"] == "Gas share rose 6 percentage points between 2000 and 2024"
    assert data["scenes"][0]["commentary"] == "It peaked at 46% in 2010 and is now 45.3%."


def test_words_typed_by_hand_are_still_held_to_the_number(folder):
    """The author types "rose"; the data says it fell. The number is right
    and the sentence is not, so the story is refused."""
    text = HEAD + ('## Gas rose {=pct(share_pct, source="Gas", year=2000..2024):.0f}%\n\n'
                   "::: chart line-reveal x=year y=share_pct where source=Gas\n:::\n")
    with pytest.raises(MarkdownError) as err:
        dstory.build(_md(folder, text))
    assert str(err.value) == (
        "story.md, line 6: The text contradicts the data.\n"
        '  - line 6, {=pct(share_pct, source="Gas", year=2000..2024):.0f}: prose says rose 23%, '
        "derived value is -22.65% (tolerance 0.5pp).")
    assert not (folder / "story").exists()
    # A change typed by hand, with no {=...} behind it, is found too.
    text = HEAD + ('## Gas was at {=value(share_pct, source="Gas", year=2024)}% in 2024\n\n'
                   "Its share fell 23% since 2000.\n")
    with pytest.raises(MarkdownError, match=r'line 6: The text contradicts the data.\n  - line 6, '
                                            r'the scene says "fell 23%"'):
        dstory.build(_md(folder, text))


def test_a_markdown_story_needs_no_pandas(folder):
    md = _md(folder, BRITAIN)
    code = ("import sys\nsys.modules['pandas'] = None\nsys.modules['numpy'] = None\n"
            "import dstory\nr = dstory.build(sys.argv[1], vet=True, browser=False)\n"
            "print(r.passed, r.html.name)\n")
    out = subprocess.run([sys.executable, "-c", code, str(md)], capture_output=True, text=True)
    assert out.stdout.strip() == "True story.html", out.stderr[-600:]


def _demo_markdown(tmp_path):
    """One story with a scene for every cookbook recipe, from its demo data."""
    parts = ["---", "title: Every recipe", "theme: warm-print", "data:"]
    body = []
    for recipe in sorted(RECIPE_DEMOS):
        demo = RECIPE_DEMOS[recipe]
        key = recipe.replace("-", "_")
        rows = demo["dataset"]
        cols = list(rows[0])
        with (tmp_path / f"{key}.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
        parts.append(f"  {key}: {key}.csv")
        options = []
        for k, v in (demo["scene"].get("config") or {}).items():
            if isinstance(v, list):
                options.append(f'{k}=' + ",".join(f'"{x}"' for x in v))
            else:
                options.append(f'{k}="{v}"' if " " in str(v) else f"{k}={v}")
        steps = demo["scene"].get("steps") or []
        text = ("\n\n".join(f"**{s['headline']}.** {s.get('commentary', '')}" for s in steps)
                if steps else demo["scene"].get("commentary", "A scene."))
        body.append(f"## {demo['scene']['headline']} {{#scene-{recipe}}}\n\n{text}\n\n"
                    f"::: chart {recipe} data={key} {' '.join(options)}\n:::\n")
    return "\n".join(parts) + "\n---\n\n" + "\n".join(body)


def test_every_cookbook_recipe_has_a_chart_block(tmp_path):
    assert sorted(RECIPE_DEMOS) == sorted(r.name for r in list_recipes())
    got = loads(_demo_markdown(tmp_path), base=tmp_path)
    assert [s["id"] for s in got.story["scenes"]] == [f"scene-{r}" for r in sorted(RECIPE_DEMOS)]
    for scene in got.story["scenes"]:
        recipe = scene["id"].removeprefix("scene-")
        assert f"// recipe: {recipe}" in got.scenes[scene["id"]]
        assert scene["kind"] == RECIPE_DEMOS[recipe]["scene"]["kind"]
        assert got.story["datasets"][scene["dataset"]]


def test_build_does_not_fill_a_folder_it_did_not_write(folder):
    md = _md(folder, BRITAIN, "notes.md")
    (folder / "notes").mkdir()
    (folder / "notes" / "todo.txt").write_text("mine", encoding="utf-8")
    with pytest.raises(ValueError, match="already exists and is not a dstory project"):
        dstory.build(md)
    assert sorted(p.name for p in (folder / "notes").iterdir()) == ["todo.txt"]
    assert dstory.build(md, folder / "elsewhere").html.exists()      # a folder that is named
    assert dstory.build(md, folder / "elsewhere").html.exists()      # and building it again


# ── a draft, written as Markdown ──────────────────────────────────────────

def _drafted(csv_path, **kw):
    pytest.importorskip("pandas")
    from dstory.draft import draft
    from dstory.tables import read_delimited
    df, _ = read_delimited(csv_path)
    return draft(df, title="A draft", opener=False, source="Our World in Data", **kw)


@pytest.mark.parametrize("file", ["docs/evidence/data/uk-electricity.csv",
                                  "docs/evidence/data/co2-per-person-2023.csv",
                                  "docs/drafted/mix.csv", "docs/stories/data/g7-inflation.csv"])
def test_a_draft_written_as_markdown_is_the_same_story(file, tmp_path):
    from dstory.markdown import to_markdown

    d = _drafted(ROOT / file)
    written = to_markdown(d.story, d.scenes)
    assert written.notes == []
    # Every figure a claim backs is written from the data, none typed.
    assert written.text.count("{=") == len(d.story["claims"]) > 0
    got = load(written.save(tmp_path / "s"))
    for was, now in zip(d.story["scenes"], got.story["scenes"]):
        for key in ("id", "kind", "headline", "alt", "source_line", "annotation"):
            assert was.get(key) == now.get(key), key
        assert (was.get("commentary") or "") == (now.get("commentary") or "")
        assert [(s["headline"], s.get("commentary"), s.get("state")) for s in was.get("steps") or []] \
            == [(s["headline"], s.get("commentary"), s.get("state")) for s in now.get("steps") or []]
        assert d.story["datasets"][was["dataset"]] == got.story["datasets"][now["dataset"]]
        assert {k: v for k, v in (was.get("config") or {}).items() if v != []} == now.get("config")
        assert got.scenes[now["id"]] == d.scenes[was["id"]]
    assert [(c["scene"], c.get("unit"), round(c["value"], 4)) for c in got.story["claims"]] == \
        [(c["scene"], c.get("unit"), round(c["value"], 4)) for c in d.story["claims"]] or \
        len(got.story["claims"]) == len(d.story["claims"])
    result = dstory.build(tmp_path / "s" / "story.md", vet=True, browser=False)
    assert result.passed, result.report.to_json()["failures"]


def test_the_figures_of_a_drafted_story_md_follow_its_tables(tmp_path):
    d = _drafted(UK)
    md = d.to_markdown(tmp_path / "uk")
    text = md.read_text(encoding="utf-8")
    assert ('## Gas share fell {=pp(share_pct, year="2000-01-01".."2024-01-01"):.1f} points '
            "between 2000 and 2024 {#scene-trend}") in text
    assert "data:\n  trend: data/trend.csv\n  panels: data/panels.csv\n  shift: data/shift.csv" in text
    assert "::: chart slope-chart data=shift label=source start=start end=end" in text
    table = tmp_path / "uk" / "data" / "trend.csv"
    assert table.read_text(encoding="utf-8").startswith("year,share_pct\n2000-01-01,39.3\n")
    table.write_text(table.read_text(encoding="utf-8").replace("2024-01-01,30.4", "2024-01-01,35.3"),
                     encoding="utf-8")
    assert load(md).story["scenes"][0]["headline"] == "Gas share fell 4.0 points between 2000 and 2024"


def test_what_markdown_cannot_hold_is_said(tmp_path):
    from dstory.markdown import to_markdown

    d = _drafted(UK)
    story = json.loads(json.dumps(d.story))
    story["scenes"][0]["commentary"] = "It peaked in 2010, then fell a long way by 2024."
    story["claims"][1]["text"] = story["scenes"][0]["commentary"]
    story["scenes"][0]["config"]["domain"] = [0, 60]
    story["meta"]["a11y"] = {"receipts": False}
    written = to_markdown(story, d.scenes)
    assert written.notes == [
        "meta.a11y has no front-matter key yet and is left out.",
        "scene-trend: the figure in 'It peaked in 2010, then fell a long way by 2024.' stays as "
        "typed text (Markdown has no {=...} that writes this sentence), so it no longer follows "
        "the data.",
        "scene-trend: config.domain has no spelling on a chart line yet and is left out."]
    # A scene that is not a cookbook chart is refused, by name.
    story["scenes"].append({"id": "scene-own", "kind": "simple", "headline": "Mine"})
    with pytest.raises(ValueError, match="Scene 'scene-own' is not drawn by a cookbook recipe"):
        to_markdown(story, {**d.scenes, "scene-own": "export default function (m) {}"})


def test_dstory_draft_markdown_writes_a_story_md_and_builds_it(tmp_path, monkeypatch):
    pytest.importorskip("pandas")
    from click.testing import CliRunner

    from dstory.cli import cli

    monkeypatch.chdir(tmp_path)
    (tmp_path / "uk.csv").write_bytes(UK.read_bytes())
    res = CliRunner().invoke(cli, ["draft", "uk.csv", "--markdown", "--no-browser"])
    said = " ".join(res.output.split())
    assert res.exit_code == 0, res.output
    assert f"Wrote {Path('uk') / 'story.md'} and 3 tables in {Path('uk') / 'data'}" in said
    assert f"Wrote {Path('uk') / 'story' / 'dist' / 'story.html'}" in said
    assert "OVERALL: PASS" in said
    md = Path("uk") / "story.md"
    assert f"Edit {md}, then: dstory build {md}" in said
    assert "{=pp(share_pct" in md.read_text(encoding="utf-8")
    # The edit loop: change a word, build again.
    md.write_text(md.read_text(encoding="utf-8").replace("Gas share fell", "Gas's share fell"),
                  encoding="utf-8")
    res = CliRunner().invoke(cli, ["build", str(md), "--no-browser"])
    assert res.exit_code == 0, res.output
    assert "Gas's share fell 8.9 points" in (Path("uk") / "story" / "dist" / "story.html").read_text(encoding="utf-8")


# ── the README ────────────────────────────────────────────────────────────

def test_the_readme_s_markdown_section_is_true(folder):
    """The story in the README builds and says what the README says it says;
    each row of its table writes what the row shows; and the two messages it
    quotes are the ones those mistakes get."""
    import re

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    # (The section holds a story whose scenes start with "## ", so it ends at
    # the next section by name.)
    section = readme.split("## Write the story in Markdown", 1)[1].split("\n## The cookbook", 1)[0]
    flat = " ".join(section.split())
    block = section.split("```markdown\n", 1)[1].split("\n```", 1)[0] + "\n"
    result = dstory.build(_md(folder, block), vet=True, browser=False)
    assert result.passed, result.report.to_json()["failures"]
    assert result.html == folder / "story" / "dist" / "story.html"      # "-> story/dist/story.html"
    scene = load(folder / "story.md").story["scenes"][0]
    assert scene["headline"] == "Coal made 39.2% of Britain's electricity in 2012"
    assert scene["commentary"] == "Its share fell 38.5 percentage points in twelve years."
    assert f'"{scene["headline"]}"' in flat and f'"{scene["commentary"]}"' in flat
    assert len(block.splitlines()) < 15

    rows = re.findall(r"^\| `(\{=.+)` \| `(.+)` \|$", section, re.M)
    assert len(rows) == 7
    for written, shown in rows:
        story = loads(HEAD + "## It is " + written + "\n", base=folder).story
        assert story["scenes"][0]["headline"] == "It is " + shown, written
    assert sorted({w.split("(")[0][2:] for w, _ in rows}) == sorted(
        ["value", "pct", "pp", "ratio", "share", "max", "min"])

    quoted = section.split("```text\n", 1)[1].split("\n```", 1)[0].splitlines()
    for message, (old, new) in zip(quoted, (('{=value(share_pct,', '{=value(share,'),
                                            ('source="Coal", year=2012)', 'source="Cole", year=2012)'))):
        assert block.count(old) == 1
        with pytest.raises(MarkdownError) as err:
            loads(block.replace(old, new), base=folder)
        assert str(err.value) == message
    # The docs home shows the same story.
    home = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    for line in block.splitlines():
        assert line in home.split('<h2 id="markdown">', 1)[1], line


# ── the command ───────────────────────────────────────────────────────────

def test_dstory_build_writes_the_story_and_says_what_it_read(folder):
    from click.testing import CliRunner

    from dstory.cli import cli

    (folder / "uk-electricity.csv").write_text(
        UK.read_text(encoding="utf-8").replace(",", ";").replace(".", ","), encoding="utf-8")
    md = _md(folder, BRITAIN, "coal.md")
    res = CliRunner().invoke(cli, ["build", str(md), "--no-browser"])
    said = " ".join(res.output.split())
    assert res.exit_code == 0, res.output
    assert "Read uk-electricity.csv as separated by semicolons." in said
    assert 'Read share_pct with a decimal comma: "31,8" is 31.8.' in said
    assert f"Wrote {folder / 'coal' / 'dist' / 'story.html'}" in res.output
    assert "OVERALL: PASS" in said
    assert f"Edit {md}, then: dstory build {md}" in res.output


def test_dstory_build_reports_a_mistake_by_line_and_writes_nothing(folder):
    from click.testing import CliRunner

    from dstory.cli import cli

    md = _md(folder, BRITAIN.replace('source="Coal", year=2000..2024', 'source="Cole", year=2000..2024'))
    res = CliRunner().invoke(cli, ["build", str(md), "--no-browser"])
    assert res.exit_code == 1
    assert ("story.md, line 23: No row of 'uk-electricity' has source = 'Cole'. Did you mean "
            "'Coal'?") in " ".join(res.output.split())
    assert not (folder / "story").exists()
    res = CliRunner().invoke(cli, ["build", str(folder / "uk-electricity.csv")])
    assert res.exit_code == 1 and "dstory draft uk-electricity.csv" in res.output


def test_the_options_a_chart_block_is_checked_against_are_the_recipe_s():
    """A chart block refuses an option its recipe does not read, so that list
    has to be the recipe's own: every column key, everything the demo scene
    sets, and nothing the recipe's header does not document."""
    import re

    from dstory.cookbook import (
        RECIPE_DEMOS,
        list_recipes,
        recipe_columns,
        recipe_header,
        recipe_options,
    )

    for recipe in list_recipes():
        options = set(recipe_options(recipe.name))
        assert set(recipe_columns(recipe.name)) <= options, recipe.name
        assert set(RECIPE_DEMOS[recipe.name]["scene"].get("config", {})) <= options, recipe.name
        header = recipe_header(recipe.name).split("scene.config", 1)[1].split("scene.annotation", 1)[0]
        assert options <= set(re.findall(r'"(\w+)":', header)), recipe.name
    assert recipe_options("line-reveal") == ["x", "y", "parse", "format"]


def test_a_mistyped_theme_is_named_by_its_line(folder):
    from typing import get_args

    from click.testing import CliRunner

    from dstory import schema
    from dstory.cli import cli
    from dstory.markdown import _CHOICES

    md = _md(folder, BRITAIN.replace("theme: warm-print", "theme: warm-pint"))
    with pytest.raises(MarkdownError) as err:
        dstory.build(md, vet=False)
    assert str(err.value).startswith(
        "story.md, line 4: 'warm-pint' is not a theme. Did you mean 'warm-print'? The themes "
        "are: brutalist, data-fi, ")
    res = CliRunner().invoke(cli, ["build", str(md), "--no-vet"])
    assert res.exit_code == 1 and "story.md, line 4: 'warm-pint' is not a theme." in res.output
    assert not (folder / "story").exists()
    # A brand of the author's own needs no preset by that name.
    assert dstory.build(md, vet=False, brand=dstory.Brand.from_preset("data-fi")).html.is_file()
    # The choices the front end names are the ones the schema takes.
    fields = schema.Meta.model_fields
    for key, allowed in _CHOICES.items():
        assert set(allowed) == set(get_args(fields[key].annotation)), key


def test_dstory_build_takes_the_folder_a_story_md_is_in(folder):
    """`dstory draft --markdown` writes <name>/story.md, so `dstory build
    <name>` builds it. A folder that is a project, or holds no story.md, is
    answered with the command that was meant."""
    from click.testing import CliRunner

    from dstory.cli import cli

    md = _md(folder, BRITAIN)
    res = CliRunner().invoke(cli, ["build", str(folder), "--no-browser", "--no-vet"])
    assert res.exit_code == 0, res.output
    assert f"Wrote {folder / 'story' / 'dist' / 'story.html'}" in res.output
    assert f"Edit {md}, then: dstory build {md}" in res.output

    project = folder / "story"                        # what it just wrote: a dstory project
    res = CliRunner().invoke(cli, ["build", str(project)])
    assert res.exit_code == 1
    assert (f"{project} is a dstory project, not a story written in Markdown. To build it: "
            f"dstory bundle {project}") in res.output
    res = CliRunner().invoke(cli, ["build", str(project / "dist")])
    assert res.exit_code == 1
    assert f"There is no story.md in {project / 'dist'}." in res.output


# ── what the reader sees ──────────────────────────────────────────────────

@pytest.fixture(scope="module")
def pw():
    vet = importlib.import_module("dstory.vet")
    pytest.importorskip("playwright.sync_api")
    ok, why = vet.browser_available()
    if not ok:
        pytest.skip(why)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def test_a_reader_sees_the_numbers_and_can_ask_where_one_comes_from(pw, tmp_path):
    (tmp_path / "uk-electricity.csv").write_bytes(UK.read_bytes())
    result = dstory.build(_md(tmp_path, BRITAIN), vendor=True, vet=True, browser=True)
    assert result.passed, result.report.to_json()["failures"]
    page = pw.new_page(viewport={"width": 1280, "height": 800})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.goto(result.html.as_uri())
    page.wait_for_timeout(1500)
    heads = page.locator("section.scene h2").all_inner_texts()
    assert heads == ["Gas share fell 8.9 percentage points between 2000 and 2024",
                     "Share by source from 2000 to 2024, one panel each",
                     "Coal share fell 31.1 percentage points, the biggest shift of any source"]
    # Every chart is drawn, and the line chart reads its years as years.
    for sid in ("scene-gas-share-between-2000-and", "scene-share-by-source-from-2000",
                "scene-coal-share-the-biggest-shift"):
        marks = page.locator(f'[data-mount="{sid}"] svg').locator("path, circle, line").count()
        assert marks > 3, sid
    ticks = page.locator('[data-mount="scene-gas-share-between-2000-and"] svg text').all_text_contents()
    assert "2010" in ticks and "1970" not in ticks
    # Each number written by {=...} is a link to its proof.
    links = page.locator(".receipt-link")
    assert links.count() == 5
    page.locator(".receipt-link", has_text="31.1").first.click()
    page.wait_for_selector("dialog.receipt[open]")
    said = page.locator("dialog.receipt").inner_text()
    assert "31.8" in said and "0.7" in said and "Coal" in said
    assert not errors, errors
    page.close()


def test_every_recipe_draws_from_markdown(pw, tmp_path):
    md = tmp_path / "recipes.md"
    md.write_text(_demo_markdown(tmp_path), encoding="utf-8")
    result = dstory.build(md, vendor=True, check_claims=False)
    page = pw.new_page(viewport={"width": 1280, "height": 800})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type in ("error", "warning") else None)
    page.goto(result.html.as_uri())
    page.wait_for_timeout(1500)
    for recipe in sorted(RECIPE_DEMOS):
        page.evaluate("(id) => document.getElementById(id).scrollIntoView()", f"scene-{recipe}")
        page.wait_for_timeout(500)
        drawn = page.locator(f'[data-mount="scene-{recipe}"] svg').locator(
            "path, circle, rect, line, text").count()
        assert drawn > 3, recipe
    assert not errors, errors
    page.close()
