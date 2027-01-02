# dstory

**Turn a pandas DataFrame into an interactive data story, in one HTML file.** NYT-style scrollytelling or slides that you can email, host or present, in Python, with no JavaScript required.

[![A scene from a dstory story: a bar chart of CO2 per person, headed The United States is still well ahead](https://raw.githubusercontent.com/dkedar7/dstory/main/docs/agent/scene-countries.png)](https://dkedar7.github.io/dstory/agent/)

**[Documentation](https://dkedar7.github.io/dstory/)** ·
**[Live stories](https://dkedar7.github.io/dstory/stories/)**, ten stories on public data, each from one `dstory draft` command ·
[More examples](#more-examples) ·
[Roadmap](https://github.com/dkedar7/dstory/blob/main/ROADMAP.md)

`dstory` is the deterministic infrastructure for data stories: a one-call builder, a single-file bundler, a 5-dimension vetter (renders / data fidelity / editorial integrity / visual / a11y), a brand system for your colors and typography, and pydantic schemas that surface authoring bugs at build time instead of delivery time.

## In 30 seconds

```bash
pip install "dstory[all]" && playwright install chromium
dstory draft sales.csv            # -> sales/dist/story.html
```

or, in a notebook, `dstory.build(pd.read_csv("sales.csv"), "sales")`.

You get one HTML file to email or host (`--vendor` also inlines the chart
libraries and the theme's fonts, so [the file works with no
network](#works-with-no-network---vendor)).
It picks the charts and writes the
headlines from your numbers, and every number in the prose is checked against
the data before the file is written. A reader can click a number in a
headline to see the rows and the arithmetic behind it, recomputed in their
browser, or point at a mark in a chart to see its value. Every chart comes with a data table, a
CSV download, a keyboard explorer for screen readers, and a Listen button.
Add `--mode slides` for a deck. Then edit `sales/data.json` and run
`dstory bundle sales` to make it yours. The
[ten live stories on public data](#live-stories-on-public-data) show what
that one command writes, each next to its command.
[examples/seattle_bikes.py](https://github.com/dkedar7/dstory/blob/main/examples/seattle_bikes.py)
is a real task from start to finish: a city's raw download of 124,000 hourly
bike counts, a few lines of pandas, a vetted story. The rest of this page covers authoring by
hand.

## More examples

- **[▶ Bring your own figure](https://dkedar7.github.io/dstory/figures/)** — a matplotlib figure as a scene: one script, and the story it writes in three themes
- **[▶ Vetter benchmark](https://dkedar7.github.io/dstory/evidence/)** — errors planted in real-data stories, and what dstory said about each, misses included
- **[▶ Side by side with Closeread](https://dkedar7.github.io/dstory/compare/)** — one story built with Closeread on Quarto and with dstory, both live, with what a script measured
- **[▶ A session with the MCP server](https://dkedar7.github.io/dstory/agent/)** — twelve calls an AI assistant makes to `dstory mcp`, each with what was sent and what came back, and the story they built
- **[▶ A story written in Markdown](https://dkedar7.github.io/dstory/markdown/)** — one Markdown file, the story it builds, and what happens when its data changes
- **[▶ A camera over your own chart](https://dkedar7.github.io/dstory/focus/)** — a focus scene zooms, pans and highlights over one matplotlib chart as the reader scrolls
- **[▶ Cookbook gallery](https://dkedar7.github.io/dstory/gallery/)** — the chart recipes, live
- **[▶ Theme showcase](https://dkedar7.github.io/dstory/themes/)** — same story, eight personalities
- **[▶ Morph showcase](https://dkedar7.github.io/dstory/morphs/)** — bars curl into pies, live, zero JS
- **[▶ A 40-scene data essay](https://dkedar7.github.io/dstory/demo/)** — Microsoft, 1975 to 2025, built with an early version; some of its labels are too faint for today's vetter, and it is [due a rebuild](https://github.com/dkedar7/dstory/issues/94)

## Who is this for?

- **Python data scientists (no JS):** animated chart sequences via declarative [Vizzu](#vizzu-scenes-no-javascript) scenes, plus a [cookbook](#the-cookbook) of finished D3 charts you copy and own. DataFrame → story.html in one notebook cell.
- **Authors comfortable with D3:** full creative control — scenes are plain JS files you write; dstory does everything else and stays out of your chart code.
- **AI-assisted authoring:** dstory is the substrate the companion **data-storytelling** Claude skill builds on — the agent writes the bespoke D3; the vetter gates what ships.

## Status

Alpha — under active development. API may change before 1.0.

## Install

```bash
pip install dstory                     # core: schema + brand + scaffold + bundle
pip install "dstory[vet]"              # adds Playwright for browser-driven vetting
pip install "dstory[prep]"             # adds pandas for data-prep helpers
pip install "dstory[all]"              # everything

# After installing the [vet] extra, install Chromium:
playwright install chromium
```

## Quick start: notebook, zero JavaScript

One cell, DataFrame to shippable HTML:

```python
import pandas as pd
from dstory import build
from dstory.prep import to_long

df = pd.DataFrame({
    "month":   ["Jan", "Feb", "Mar", "Apr"],
    "Signups": [1000, 1500, 2900, 3400],
    "Churn":   [200, 240, 250, 260],
})

result = build({
    "meta": {"title": "Q1 Growth", "theme": "scientific-bright"},
    "scenes": [{
        "id": "scene-growth", "kind": "vizzu", "dataset": "metrics",
        "alt": "Animated bar-to-line sequence: signups more than tripled while churn stayed flat.",
        "series": [
            {"name": "month", "type": "dimension"},
            {"name": "variable", "type": "dimension"},
            {"name": "value", "type": "measure"},
        ],
        "frames": [
            {"headline": "Signups took off in March",
             # grouped bars: churn sits beside signups instead of hiding behind them
             "config": {"channels": {"x": ["month", "variable"], "y": "value", "color": "variable"},
                        "geometry": "rectangle"}},
            {"headline": "While churn barely moved",
             "config": {"channels": {"x": "month", "y": "value", "color": "variable"},
                        "geometry": "line"}},
        ],
    }],
    "datasets": {"metrics": to_long(df, id_vars="month")},
}, "q1-growth", vet=True)

result.html    # → q1-growth/dist/story.html — open it, scroll, the chart morphs
result.passed  # → True (the 5-dimension vet report)
```

With `vet=True`, `build()` runs the browser checks (does every chart paint, any
console errors, screenshots) whenever Playwright and Chromium are installed, and
warns when it can't. If that happens, `result.report.skipped` lists what wasn't
checked. Run `pip install "dstory[vet]" && playwright install chromium` to get the full gate.

`kind: "vizzu"` scenes are fully declarative — frames animate between any
chart configuration (bar → line → stacked → polar…, 40+ types; see
[`references/vizzu-chart-gallery.md`](src/dstory/references/vizzu-chart-gallery.md)).
No scene JS file exists for this story at all.

## Zero-config: `dstory draft`

Skip the dict entirely. Point dstory at a data file and get a vetted story:

```bash
dstory draft mix.csv --theme warm-print --source "Power-mix shares"
#  -> mix/dist/story.html, vetted (browser checks too when Chromium is installed)
```

`draft` profiles the table (time, category and measure columns; wide tables
are melted), picks scenes by rule, maps the columns onto cookbook recipes, and
writes headlines, commentary and alt text from computed facts. Every number in
that prose is a registered claim, so the vetter checks it against the data.
Deterministic and offline: no model, no key. It reads CSV, TSV, JSON, Parquet
and Excel; `--mode slides`, `--vendor`, `--max-scenes` and `--no-vet` work as
elsewhere. The output is a normal project: edit `mix/data.json`, then
`dstory bundle mix`.

Real exports are messy, and `draft` copes:

- Numbers stored as text ("$1,200", "12%", "(300)") are read as numbers.
- A file with semicolons between fields and a comma in its numbers, which is
  what a spreadsheet exports in most of Europe, is read as such, and `draft`
  says what it assumed before it writes anything
  (`Read tonnes with a decimal comma: "14,3" is 14.3.`). Tabs and vertical
  bars are found the same way.
- A file Excel saved as plain "CSV" (Windows-1252) or as "Unicode Text"
  (UTF-16) is read, and draft says which it took it for
  (`Read sales.csv as Windows-1252: it is not UTF-8.`).
- A stray typo or blank cell is dropped and named in `explain()`
  (`(cleaned) sales: read as numbers; 1 non-numeric value dropped ('abc')`),
  rather than aborting the draft.
- Spaces after the commas (`year, region, sales`) are dropped from names and
  values.
- Time columns are recognised from their values: "Jan 2024", "2024 Q1" or
  "Q1 2024", evenly spaced years in a column with any name, and month names
  on their own ("Jan", "Feb"), kept in the file's order.
- A date in pieces is one time axis: `year` with `month` (1 to 12 or "Jan"),
  `quarter` (1 to 4 or "Q1"), `month` and `day`, or `week` (ISO weeks), never
  "Total month" as the measure.
- Rows with a blank category stay in the totals, as "Not recorded", and
  `explain()` says how many there are and what share of the total they hold.
- Daily rows are compared a whole month (or week) at a time, by the average
  day, never one day against another; `explain()` names any month cut short.
- Readings taken through the day (a meter, a sensor, web traffic) are
  compared a whole day at a time, by the day's total or average, once there
  are three whole days; a first or last day with fewer readings is left out
  as partial. With fewer days, each reading keeps its time ("between 00:00
  on May 2, 2026 and 23:00 on May 2, 2026").

The same thing from Python, with a DataFrame:

```python
import pandas as pd, dstory

df = pd.read_csv("mix.csv")                    # year, source, share_pct
d = dstory.draft(df, title="Gas took coal's place", theme="warm-print")
print(d.explain())
result = dstory.build(d.story, "mix", scenes=d.scenes, vet=True)
result.passed                                  # True

dstory.build(df, "mix")                        # or: a DataFrame straight in
```

```text
Scenes:
  1. scene-trend: line-reveal over year x share_pct -- time series detected; share_pct is a share, compared in percentage points, so it follows the largest source in 2024 (Gas)
  2. scene-shift: slope-chart of source, 2014 vs 2024 -- category x first/last period (4 source values present in both)
  3. scene-race: bump-chart of source rank by share_pct -- the top source changed (Coal in 2014, Gas in 2024)
  4. scene-mix: waffle of source by share_pct in 2024 -- share_pct sums to ~100 per year
Claims (6), each checked by the vetter:
  c-trend: Gas share rose 16 points between 2014 and 2024
  c-shift: Coal share fell 24 points between 2014 and 2024, the biggest shift of any source
  ...
```

Rules today:

| Data | Scene |
|---|---|
| an additive measure over time, split by 2 to 7 categories | an animated **Vizzu opener**: the total as stacked bars, which morph into one line per category as you scroll |
| time x measure | `line-reveal` |
| 3 to 8 categories over 4+ periods (when the opener didn't already split them) | `small-multiples`, one panel per category ("Every metro peaked in 2021") |
| category x first/last period | `slope-chart`, or `range-dots` past 7 categories, where slope labels collide |
| the top-ranked category changed over time | `bump-chart` ("Gas overtook Coal to rank first by 2024") |
| shares summing to ~100 (or ~1) | `waffle` |
| anything else | one safe `bar-steps` scene |

The prose follows newsroom conventions so a reader can't be misled:

- Shares and rates are compared in percentage points ("fell 24 points"), not
  relative percent: an `unemployment_rate` going from 4.0 to 6.0 "rose 2 points",
  not "rose 50%". A measure counts as a rate when its name says so (`rate`,
  `pct`, `percent`, `share`) and its values lie within ±100. Pass
  `--compare points` or `--compare percent` (`compare=` in Python) to choose
  for yourself. The ranking scene follows the same rule: "Spain's unemployment
  rate is 8 points higher than Germany's".
- Big multiples read as "rose 12-fold", not "rose 1100%".
- Rows that share a category or period are added up when the measure is an
  amount (sales, orders) and averaged when it is a level each row has (a
  salary, a height, a price, a rate), and the story names which: "Legal leads
  on average salary", "North leads on total sales". A ranking of totals also
  says how many rows each adds up. Pass `--agg sum` or `--agg mean` (`agg=` in
  Python) to choose for yourself.
- The measure is the first numeric column that is an amount. A whole-number
  column named like a code (`zip`, `fips`, `postcode`, `area_code`, `sku`) is
  an identifier and is never added up. A column that holds only years (the
  year a shop opened) is charted only when no other number is, and
  `explain()` says so. Pass `--measure sales` (`measure=` in Python) to choose
  for yourself.
- Dates are read the way spreadsheets write them: `2024-01-15`, `01/15/2024`,
  `13/03/2023`, `13.03.2023`, `1/15/24`, `01/2024`, `Jan-24`, `15-Jan-24`,
  `15 Jan 2024`. Day first or month first is decided from the values
  (`13/03/2023` can only be day first) and `explain()` says which. When every
  value reads both ways, the reading that makes an evenly spaced series is
  taken; when both or neither do, nothing is guessed: pass `--dates dmy` or
  `--dates mdy` (`dates=` in Python).
- Monthly or quarterly figures that repeat a pattern each year are compared
  like with like: a file from January 2022 to July 2025 compares July with
  July, because January against July is the season and not a change. The chart
  still shows every month, and `explain()` says which two are compared. Pass
  `--compare-periods first-last` (`compare_periods=` in Python) for the ends.
- A file with one row per event (a complaint, a visit, a ticket) and no column
  of amounts is counted: "Average daily records tripled between Jan 2025 and
  Nov 2025". Latitude and longitude are never the measure, and a day with no
  rows counts as 0. Pass `--agg count` to count the rows of any file.
- A category with no figure at one end of the range (a region opened later)
  is named, not silently left out: "the biggest percentage change of any
  region with a 2020 figure. East has no 2020 figure, so it is not compared."
- A count's biggest change is ranked in percent, and says so ("the biggest
  percentage change of any industry"); the dot chart beside it is sorted the
  same way.
- Rows that tie are named together ("North and South lead on sales"; "No and
  Yes hold the largest shares: 33.4% each"), never one of them alone.
- A change across zero is described ("turned negative in 2023"), never given as
  a percent.
- Daily dates read "on Jan 2, 2024".
- Separate columns (Signups, Churn) are never summed into a total.
- The opener only stacks when the total is real: no gaps, no negative values,
  and a measure that adds up.
- A summed "Total" line covers only periods where every category reports. A
  missing or dropped cell never shows up as a fall. With fewer than 3 complete
  periods, the trend follows the largest category instead, and `explain()`
  names the gap.
- Small-multiple panels share one scale, so heights compare. When the largest
  panel is 10x the smallest (or the columns are separate series), each panel
  gets its own labelled scale and the text says "compare shapes, not heights".

An offline build (`--vendor`, or `build(df, vendor=True)`) keeps the opener:
Vizzu and its WebAssembly go into the file with the other libraries. Pass
`--no-opener` (`opener=False`) to always use the line chart.

The vetter enforces the same rules for hand-written claims:

- `unit: "pp"` claims are checked as points. Build them with
  `prep.compute_point_change()`.
- "N-fold" is checked against the ratio.
- A direction verb ("rose", "fell") must match the sign.
- A percent fall beyond 100% fails.

`d.story` is a plain data.json dict, so edit it like one;
`d.to_project("mix")` writes a normal project instead. Needs the `[prep]`
extra (`pip install "dstory[prep]"`).
**[See one CSV drafted in two themes](https://dkedar7.github.io/dstory/drafted/)**.

### Live stories on public data

**[Ten stories](https://dkedar7.github.io/dstory/stories/)**, each written
by one `dstory draft` command from a small public CSV (Our World in Data,
Wikipedia and the City of Seattle): UK electricity, solar module prices, G7 inflation, births per
woman, renewable electricity, the marathon record, CO2 per person, life
expectancy, UK electricity generation and Seattle's bike counter. Between them they use all eight
themes, both modes and six of the chart recipes. The ninth opens with the
animated Vizzu scene and is built with `--vendor`: save the file, turn off
Wi-Fi, and it still plays.

The page shows each story live in a frame, which you can switch to a phone
width, next to its command, its CSV, the size of the file, the time the draft
took and its vet report. Nothing is edited by hand between the command and
the page, and `tests/test_stories.py` runs every command again and fails when
what it writes no longer matches the committed file.

The docs site is deployed with each release. This page and the live cookbook
gallery are also in the repository: open `docs/stories/index.html` from a
checkout.

```bash
python scripts/build_stories.py       # run every command, vet in a browser, write docs/stories/
python scripts/fetch_story_data.py    # download the public data again (not needed to rebuild)
python scripts/rebuild_docs.py        # rebuild every page under docs/ that is out of date
```

Every page under `docs/` is built by a script, and none can fall behind the
package: `tests/test_docs_fresh.py` fails while any bundled story there runs
an older `story.js` or `story.css`, or draws a scene with an older version of
its recipe, and names the command that rebuilds it. `rebuild_docs.py --check`
lists them; on release day `rebuild_docs.py --all` rebuilds everything from
the released package.

## Write the story in Markdown

*New in 0.18.*

A story can be one Markdown file. Front matter names the title, the theme and
the data file; each `##` heading is a scene; a `::: chart` block draws the
scene's chart with a cookbook recipe; and `{=...}` writes a number **from the
data** into the sentence.

```markdown
---
title: Britain quit coal in twelve years
theme: warm-print
data: uk-electricity.csv
source: Our World in Data, from Ember and the Energy Institute
---

## Coal made {=value(share_pct, source="Coal", year=2012)}% of Britain's electricity in 2012

Its share {=pp(share_pct, source="Coal", year=2012..2024)} in twelve years.

::: chart line-reveal x=year y=share_pct where source=Coal
:::
```

```bash
dstory build story.md             # -> story/dist/story.html, vetted
```

or `dstory.build("story.md")` from Python. The heading comes out as "Coal made
39.2% of Britain's electricity in 2012" and the sentence as "Its share fell
38.5 percentage points in twelve years." Nobody typed 39.2 or 38.5: dstory
worked them out from `uk-electricity.csv`, registered each as a claim with the
rows behind it, and will work them out again when the file changes. A reader
who clicks one sees those rows ([receipts](#receipts-click-a-number-see-where-it-comes-from)).
A CSV, TSV or JSON data file needs nothing beyond dstory itself; Excel and
Parquet need `dstory[prep]`.

**[A story written in Markdown](https://dkedar7.github.io/dstory/markdown/)**
is a 29-line file with three charts, shown next to the story
it builds, with what it says after its data changes and what `dstory build`
answers to five mistakes. In a checkout it is `docs/markdown/index.html`.

**Numbers.** The first argument is the column; the rest say which rows.
Rows that match are added up.

| In the file | In the story |
|---|---|
| `{=value(share_pct, source="Coal", year=2012)}` | `39.2` |
| `{=pct(share_pct, source="Coal", year=2012..2024)}` | `decreased by 98.2%` |
| `{=pp(share_pct, source="Coal", year=2012..2024)}` | `fell 38.5 percentage points` |
| `{=ratio(share_pct, source="Wind", year=2012..2024):.1f} times` | `5.3 times` |
| `{=share(share_pct, source="Wind", year=2024)}` | `37%` |
| `{=max(share_pct, source="Coal")}` | `39.2` |
| `{=min(share_pct, source="Coal"):.1f}` | `0.7` |

- `pct`, `pp` and `ratio` compare two moments: a range in one condition
  (`year=2012..2024`), or two columns (`{=pp(y2012..y2024, source="Coal")}`).
  They write the change in words. `ratio` writes "tripled" or "rose 12-fold"
  when the ratio reads well that way, and the percent change otherwise.
- A format after a colon writes the bare figure, and you choose the words:
  `rose {=pct(sales, year=2020..2024):.0f}%`. The words are still checked: type
  "rose" beside a fall and the build stops.
- `share` takes the part first and what it is a share of after:
  `{=share(twh, source="Wind", year=2024)}` is wind's share of 2024.
- `rank=source` says the number is the largest of all sources (`place=2` the
  second largest, `place=-1` the smallest). The build stops when that stops
  being true, so "the largest source" cannot outlive the data. `max` and `min`
  set it for you.
- With several tables (`data:` followed by indented `name: file` lines), a
  number reads the table its scene's chart reads; `data=name` picks another.

**Charts.** `::: chart <recipe> key=value ... where column=value`, closed by
`:::`. The keys are the recipe's columns (`x=`, `y=`, `label=`, `series=`; see
`dstory recipes`) and its options (`format=",.1f"`, `highlight=Coal,Wind`).
`where` keeps the rows that match (`where source=Coal,Gas`), `order=-share_pct`
orders them, and a slope chart or a range plot takes a long table:
`::: chart slope-chart label=source x=year y=share_pct start=2000 end=2024`.
Lines inside the block set `alt:`, `source:` and `annotation:`. Without
`alt:` dstory writes the alt text from the chart and the headline. With
`bar-steps`, each paragraph or list item is a scroll step, and a step
spotlights the bar it names.

**Front matter.** `title` (or a `# Title` line), `subtitle`, `deck` (or the
text before the first `##`), `author`, `published`, `theme`, `audience`,
`mode`, `lang`, `dir`, `description`, `source` (shown under each chart) and
`data`.

**Mistakes name their line**, and nothing is written:

```text
story.md, line 8: 'share' is not a column of 'uk-electricity'. Did you mean 'share_pct'? Its columns are: year, source, share_pct.
story.md, line 8: No row of 'uk-electricity' has source = 'Cole'. Did you mean 'Coal'? source is one of: Coal, Gas, Nuclear, Solar, Wind.
```

**Start from a draft.** `dstory draft sales.csv --markdown` writes
`sales/story.md` with the tables its charts draw in `sales/data/`, and builds
it. Every figure the draft states is already a `{=...}`. Edit the file, then
`dstory build sales`. From a notebook:
`dstory.draft(df, title="Sales", opener=False).to_markdown("sales")`.

**What it is underneath.** `dstory build` writes an ordinary dstory project
(`data.json`, `scenes/*.js`, the theme), so the vetter, `--vendor`, the themes
and everything else in this README apply. The project is written again from
the Markdown on every build: keep your changes in the `.md`. For now a
`story.md` holds text and cookbook charts; a Vizzu scene, a figure of your own
or a hand-written scene script goes in a `data.json` project, which works as
before.

## The cookbook

When you want the bespoke-D3 look without writing D3 from scratch: 10 complete,
themed, responsive scene renderers — **[see them live](https://dkedar7.github.io/dstory/gallery/)**
(each recipe is a real story in a frame: scroll it, hover it, tab into the chart).

```bash
dstory recipes                                        # list: line-reveal, beeswarm, bump-chart, ...
dstory scene my-story scene-growth --from line-reveal # copy one in, wired and ready
```

From Python, name the recipe for the scene that uses it:

```python
dstory.build(story, "my-story", scenes={"scene-growth": "line-reveal"})
```

A name that is not a recipe is refused with the closest one ("Did you mean
'line-reveal'?"). To start from a recipe and change it, take its source with
`dstory.recipe_js("line-reveal", "scene-growth")`, edit it, and pass that
instead. `dstory.recipe_demo("line-reveal")` gives a scene and rows that
draw, to copy from.

A recipe is source code dropped into *your* project — edit it freely, it's
yours. Each documents its dataset columns and `scene.config` options in the
file header. All are theme-token driven and respect `prefers-reduced-motion`.

Your edits are safe: `dstory scene` will not replace a scene file that is
already there and differs from what it would write. To take a newer copy of a
recipe (the vetter sometimes suggests it), add `--force`; your current file is
saved to `my-story/.dstory-backup/scenes/` first.
Every theme has 7 categorical colors; past 7 categories the waffle and
beeswarm fold the smallest into a grey "Other" and the bump chart greys the
lowest-ranked lines, so no two categories share a color (`dstory vet` fails a
scene copied from an older recipe that would).
There is still no `BarChart()` API and never will be: recipes are starting
points, not abstractions.

## Bring your own figure

*New in 0.17.*

You may already have the chart: a matplotlib figure in a notebook, a seaborn
grid, an SVG from R, a PNG from a colleague. A scene can show it. Pass the
figure as the scene's `"figure"`:

```python
import matplotlib.pyplot as plt
import dstory

fig, ax = plt.subplots()
ax.plot([2000, 2012, 2024], [31.8, 39.2, 0.7], label="Coal")
ax.plot([2000, 2012, 2024], [0.2, 5.5, 29.3], label="Wind")
ax.legend()

dstory.build({"meta": {"title": "Wind took coal's place"}, "scenes": [
    {"id": "crossing", "headline": "Wind passed coal in 2016", "figure": fig,
     "alt": "Line chart: coal's share of UK electricity falls to under 1%; wind's rises to 29%."},
]}, "coal-to-wind")          # -> coal-to-wind/dist/story.html
```

No JavaScript and no scene script. A `Figure`, an `Axes` (what pandas and
seaborn plots return), a seaborn grid or a plotnine plot all work, and so does
the path of an SVG, PNG, JPEG, GIF or WebP file. The figure goes into the same
single HTML file as the rest of the story, and `build()` does four things to
it on the way:

- **Fonts.** Labels stay text (the figure is saved with `svg.fonttype: none`)
  and take the story's font.
- **Ink and background.** Black, white and grey become the theme's ink and
  card colour, so the figure is not a white box on a dark page.
- **Series colours.** A colour from matplotlib's or seaborn's default cycle
  becomes the theme's colour in the same position. A colour you chose yourself
  is left alone. A figure that uses more default colours than the theme has
  (7) keeps them all, and `bundle` says so.
- **Phones.** A figure wider than a phone is drawn a second time, 4.2 inches
  wide. matplotlib lays it out again, so the labels stay readable, and the
  page shows that drawing under 560 px.

**[See it live](https://dkedar7.github.io/dstory/figures/)**: one script, the
two figures as matplotlib drew them, and the story in three themes. In a
checkout it is `docs/figures/index.html`.

Everything stays yours to change:

```python
{"id": "s1", "figure": fig, "restyle": False}                  # show it exactly as drawn
{"id": "s1", "figure": fig, "restyle": {"palette": False}}     # keep my colours; also "fonts", "ink"
{"id": "s1", "figure": {"src": fig, "narrow": phone_fig}}      # my own drawing for phones
{"id": "s1", "figure": {"src": fig, "narrow": False}}          # no phone drawing
{"id": "s1", "figure": "charts/trend.svg"}                     # a file: copied into the project
```

- The project keeps each figure as it was saved, in `figures/<scene id>.svg`,
  and data.json names it: `"figure": "figures/crossing.svg"`. The restyled
  copy exists only inside `story.html`. Replace the file and run
  `dstory bundle` to change the picture.
- From the command line: `dstory scene my-story trend --figure chart.svg`
  copies the file in and adds the scene to data.json
  (`--narrow phone.svg` adds a phone drawing).
- A figure scene is an ordinary scene. It works in every kind except `vizzu`
  (`simple`, `scrolly`, `pinned`, `bleed` as a backdrop, `custom`) and in a
  slide deck. Give it a `dataset` and it gets the data table under it, and
  its claims are checked against those rows like any other scene's.
- A scene script can build on the figure:
  `window.STORY.figure(mount, scene)` puts it in the mount and returns the
  `<svg>`, ready for D3.
- A figure is a picture. Scripts, event handlers, embedded HTML and anything
  that would load from another site are cut from an SVG before it is inlined,
  and `bundle` lists what it cut.

`dstory vet` checks a figure like any chart: it must show at every width, fit
its card, and keep its text readable and its lines visible against the page.
It also fails a figure with no `alt` text, and a figure file that changed
after the story was bundled. Three limits to know:

- A figure shown as drawn (`"restyle": false`) is checked against its own
  background. matplotlib's default orange line on white has a contrast of
  2.5:1 and fails the 3:1 floor. Restyled, the line takes a theme colour, and
  every colour of every bundled theme clears 3:1 against its card.
- The vetter does not read numbers printed inside a figure. A wrong
  annotation typed into the figure itself is not caught (the
  [vetter benchmark](https://dkedar7.github.io/dstory/evidence/) lists it as
  a miss).
- Altair and Plotly figures, and a different figure for each step of a
  scrolly scene, are not supported yet.

matplotlib is not a dependency of dstory: `build()` uses the one you drew the
figure with.

## Focus scenes: a camera over a picture

*New in 0.18.*

A scene of kind `"focus"` holds one picture still beside its text and moves a
camera over it as the reader scrolls. The picture is a figure of your own: a
matplotlib chart, any SVG, or a photo. Each step can zoom to a part of it,
pan, set how close the camera is, and highlight parts, which dims the rest.

```python
import dstory, matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
years, coal, wind = [2000, 2008, 2012, 2016, 2020, 2024], [31.8, 32, 39.2, 9, 1.8, 0.7], [0.2, 1.8, 5.5, 11, 24.4, 29.3]
fig, ax = plt.subplots()
ax.plot(years, coal, gid="coal"); ax.plot(years, wind, gid="wind")     # gid= names a part
ax.add_patch(Rectangle((2014.5, 4), 3, 12, alpha=0, gid="crossing"))   # a box nobody sees
dstory.build({"meta": {"title": "Britain's power, up close"}, "scenes": [{"id": "mix", "kind": "focus",
    "figure": fig, "alt": "Line chart of coal's and wind's shares of UK electricity, 2000 to 2024.",
    "steps": [{"headline": "In 2016 wind passed coal", "zoom_to": "#crossing", "highlight": ["#coal", "#wind"]},
              {"headline": "By 2024 coal was nearly gone", "scale": 1}]}]}, "britain")
```

| Step key | What it does |
|---|---|
| `zoom_to` | The camera frames a part: a CSS selector inside the SVG (`"#coal"`, the id matplotlib writes for `gid="coal"`), or a box `[x0, y0, x1, y1]` in fractions of the picture from its top left corner. |
| `pan_to` | `[x, y]`: the point the camera centres on, in fractions of the picture. |
| `scale` | How close the camera is: 1 is the whole picture, 2 is twice as close, up to 12. With `zoom_to` and no scale, the camera fits the part. |
| `highlight` | A selector, a list of them, or a box. The rest of the picture is dimmed for this step; text in an SVG is not, so the axes still read. |

The camera stays where a step leaves it, and a step with `"scale": 1` shows
the whole picture again. A highlight lasts for its own step. In slides mode
each step is a slide. With reduced motion turned on, the camera cuts instead
of gliding. In `data.json` the figure is a file (`"figure": "figures/map.svg"`);
`dstory scene my-story map --kind focus --figure map.svg` copies the picture
in, writes two steps to start from and lists the ids the picture has. A scene
script of your own can draw on the picture and keep the camera: its `onStep`
runs after the camera moves.

The vetter checks every step on three screen widths: each part a step names is
in the picture (an id is checked without a browser, with a did-you-mean), the
part a step zooms to is in the frame, and each highlighted part can be seen.
`dstory bundle` refuses a focus scene with no picture or no steps, a target
that is neither a selector nor a box, a pan at scale 1 (where nothing can
move), and a part named on a photo.

**[A camera over your own chart](https://dkedar7.github.io/dstory/focus/)**
is one matplotlib chart of Britain's
electricity and four steps, with what the camera shows at each step on three
screens and what the vetter answers to three mistakes. In a checkout it is
`docs/focus/index.html`.

For now the camera moves over a figure. Moving it over a cookbook chart by a
data key ("the bar for Japan"), and maps, are the next milestones of #79.

## Quick start (CLI)

```bash
# 1. Scaffold a project from one of the 8 bundled themes
dstory init my-story --theme editorial-noir --audience general-public

# 2. Add scenes: from the cookbook, a blank stub, or by hand
dstory scene my-story scene-trend --from line-reveal
#    ...then edit my-story/data.json (datasets, headlines, claims, sources)

# 3. Preview while authoring: save a file and the page reloads, with what
#    vet finds listed in a corner
dstory preview my-story

# 4. Bundle to a single self-contained HTML file
dstory bundle my-story --vendor
# → my-story/dist/story.html  (--vendor inlines the chart libraries: the charts work offline)

# 5. Vet before delivery
dstory vet my-story/dist/story.html --data my-story/data.json
```

### Edit, save, see it: `dstory preview`

```bash
dstory preview my-story        # a project
dstory preview story.md        # or a story written in Markdown
```

This opens the page a reader will get. Save `data.json`, a scene script,
`story.md` or its data file and the page is built again and reloads where you
were. A corner of it lists what `dstory vet` finds: the checks of the text and
its numbers at once, the ones that need a browser when they are done. So a
headline that no longer matches the data says so as you write it, next to the
chart. If a file does not build, the last page that worked stays, with the
reason.

`dist/` is not touched; `dstory bundle` (or `dstory build`) writes the file to
send. `--no-vet` leaves the checks out, `--no-browser` keeps only the quick
ones, and the server answers this computer only.

Sources go in `meta.sources`. Each one is a name, with a link and a date if
you have them; a plain string is read as the name:

```json
"sources": [
  {"name": "IEA World Energy Outlook 2024", "url": "https://www.iea.org/reports/world-energy-outlook-2024", "accessed": "2026-12-01"},
  "Ember, Global Electricity Review 2025"
]
```

Other commands: `dstory build story.md` (a story written as Markdown, from 0.18), `dstory draft data.csv` (a vetted story from a data file, zero config), `dstory themes` (the 8 brand presets), `dstory theme my-story warm-print` (re-theme a project), `dstory upgrade my-story` (bring a project's runtime up to date), `dstory recipes` (the cookbook), `dstory --help`.

**Upgrading dstory upgrades your projects.** A project keeps its own copy of
`story.js` and `story.css`. After `pip install -U dstory`, the next
`dstory bundle` replaces copies you never touched with the new version, so
fixes reach stories you made months ago. A copy you edited is kept, and the
bundle tells you so; `dstory upgrade my-story --force` replaces it after saving
yours to `.dstory-backup/`. `--no-upgrade` on `dstory bundle` (or
`upgrade=False` in `bundle()`) keeps everything as it is.

## Works with no network: `--vendor`

*Vizzu is inlined since 0.17, the theme's fonts since 0.18. In 0.16 and
earlier `--vendor` inlines D3, scrollama and Motion, and a Vizzu scene still
needs the network.*

A story is one HTML file, but by default that file loads its chart libraries
from a CDN, and `dstory draft` and `dstory bundle` say so when they write
one. `--vendor` puts them in the file:

```bash
dstory draft sales.csv --vendor        # or: dstory bundle my-story --vendor
```

```python
dstory.build(df, "sales", vendor=True)
```

- D3, scrollama and Motion are inlined (about 300 KB).
- When a scene is `kind: "vizzu"`, Vizzu and its WebAssembly are inlined too
  (about 615 KB more), so the animated scene draws and morphs with Wi-Fi
  off. This includes the opener `dstory draft` writes, which an offline
  build used to drop. A story with no Vizzu scene gets no Vizzu at all.
- The theme's web fonts are inlined, with only the character sets the
  story's text uses: 70 to 250 KB for a story in English, by theme
  (brutalist 70 KB, editorial-noir 188 KB, warm-print 246 KB),
  more when the text also has Greek, Cyrillic or Vietnamese letters. A
  variable font's weights share one file, which goes in once.
- `dstory bundle` lists what went in and says whether the file stands alone:

  ```text
  inlined: 2 styles, 2 scripts, 0 images, d3@7, scrollama, motion@10, vizzu 0.18.0 (wasm), 3 font files
  ✓ Self-contained: works with no network.
  ```

- The libraries and fonts are downloaded when you bundle, once per session,
  so bundling needs the network even though reading does not. Each download
  is tried three times.
- **If a chart library still cannot be downloaded,** the file keeps its CDN
  reference and the command names what is missing ("✗ Not self-contained:
  the charts still load their libraries from cdn.jsdelivr.net...").
  `dstory draft`, `bundle` and `build` then exit 1, since offline that file
  would show no charts. `build(..., vendor=True)` warns,
  `result.bundle.offline` is `False`, and `dstory vet` fails the file: a
  `--vendor` file records that it was asked to work offline, so the check
  works on the file alone, even where the reader's network would hide it.
- If only the fonts cannot be downloaded, the command warns and goes on.
  Offline, the system's fonts stand in; the charts are not affected.

A file that was not built with `--vendor` and is opened with no network
shows each Vizzu scene's `alt` text and "(The animated chart needs an
internet connection.)" in place of the chart, from the first frame of the
scene, in scroll stories and in decks.

The ninth of the [live stories](https://dkedar7.github.io/dstory/stories/) is
built this way. It was opened with every network request refused in
Chromium, Firefox and WebKit: the opener drew and morphed in all three.
`tests/test_offline_vizzu.py` and `tests/test_e2e_matrix.py` repeat the
Chromium check on every change.

## Claims that can't drift from the data

```python
from dstory.prep import compute_ratio, compute_claim

ratio = compute_ratio(after=2900, before=1000)        # 2.9
claim = compute_claim(
    id="c1",
    scene="scene-signups",                            # the scene that says it
    text_template="Signups {phrase} in Q1",           # → "Signups tripled in Q1"
    value=ratio,
)
```

`compute_claim()` derives the phrase from the value using the same vocabulary
and windows the vetter checks ("doubled"…"quintupled", "rose 12-fold" from 5.5×,
"held steady" for no change, percentages otherwise; pass `style="percent"` for
"increased by N%" throughout, multiples included), so a claim
built this way cannot fail data-fidelity vetting — and a hand-written claim that
drifts from its value blocks the build: `build()` and `dstory bundle` refuse to
write it (`ClaimDriftError`; opt out with `check_claims=False` /
`--no-check-claims`). `compute_ratio()` and
`compute_pct_change()` tag their result with its unit, and the claim records it
(`"unit": "ratio"` or `"pct"`), so a 3.4× ratio is never printed as "3.4%" and a
+2% change is never called "doubled". For a plain float, pass
`kind="ratio"` or `kind="pct"`. Both refuse a negative base (`ValueError`):
dividing by a loss flips the direction, so a loss that tripled would read
"tripled". Describe that change in units instead. `compute_claim()` likewise
refuses a change across zero (100 to -50); write that text yourself ("turned
negative"). The vetter fails a claim whose `from` has a negative base.

A claim is only as good as the words the reader sees, so the vetter also checks
the prose around it. Give a claim a `scene` and every change that scene's
headline, commentary, steps or alt text states must fit one of its claims:
"doubled"…"quintupled" (and on to "decupled"), "N-fold", "5x", "x5", "three
times over", "by a factor of ten", "multiplied by five", "fell by half", "rose
by a third", a percent change
with a direction ("rose 30%", "soared 30%", "plummeted 30%", "down 4%", "a 30%
drop", "30% higher", "30% fewer", "+30%", "-30%") and a change in points ("up 2
points", "2 points lower"). Every way of saying "N times" shares one window, so "twofold",
"2x", "by a factor of two", "double its 2015 level" and "two times what it
was" mean exactly what "doubled" means; "fell to a tenth of its 2015 level",
"fell 10-fold" and "is now 10% of its 2015 level" are read as a ratio of 0.1
(and "a sixth of its level" as 0.17), and spelled-out
figures ("fell ninety percent") like digits. A hedge counts:
"nearly doubled" fits 1.9, "more than quadrupled" fits 4.8, and "nearly
doubled" at 2.3 still fails. The direction counts, so "Churn fell 30%"
against a claim that churn rose 30% stops the build, as does editing the
headline to "quintupled" and forgetting the claim. A bare figure with no
direction ("12% of users", "made up 47%") is a level or a share, not a change,
and is left alone. A percent after a verb the vetter has no direction for
("zoomed 30%") is noted, so you know it went unchecked. A claim that names one
row as first or last ("West has the lowest sales") gets a note when another
row has the same value and the text neither names it nor says they tie. If a scene states a second change, register a claim for it
too. A scene that states a change with no claim tied to it, and a claim with
no `scene`, are noted by `bundle` and `vet`: nothing checks that prose against
the data until you register a claim with that scene's id. A claim whose
`scene` is not the id of any scene (a typo) is named too, with the scene it
probably means. A registered claim whose text appears in no reader-facing prose is flagged
as well.

A claim can also say where its number comes from, so it can't go stale when
the data changes. `dstory draft` records this on every claim it writes, and you
can add it to your own with `from_=`:

```python
from dstory.prep import claim_from, compute_claim, compute_point_change, operand

claim = compute_claim(
    id="c-coal", scene="scene-shift", kind="pp",
    text_template="Coal's share {phrase}, the biggest shift of any source",
    value=compute_point_change(after=16, before=40),            # -24 points
    from_=claim_from("pp", after=operand("end", source="Coal"),
                     before=operand("start", source="Coal"),
                     rank={"by": "source", "is": 1}),            # "the biggest"
)
```

`bundle` and `vet` recompute the value from the scene's dataset. If someone
edits a row and the claim now says -24 points where the data gives -2, or
"the biggest" no longer holds, the build stops and names the claim with the
old and new numbers. An operand is the sum of a column over the rows that
match, so a total is `operand("value", year=2024)`. Ops: `pct`, `ratio`, `pp`
(with `scale=100` for 0..1 shares), `share` (`part` / `whole`; give the value
as 0.525 or 52.5) and `value`. A `value` claim states a level ("West has the
lowest revenue, at 300"), so its text must state its value: "4,214", "4.2K"
and "$4.2M" (for a value kept in millions) all count, and an edit to "at
3,000" stops the build. A level is never read as a ratio, so it cannot make
"300-fold" true.
A numeric claim on a scene with data but no `from` (a hand-written one, or one
drafted before 0.14.3) still builds, with a note from `bundle` and `vet` naming
it: edits to data.json are not checked against it until you re-run
`dstory draft` or add `from`.

### Every number accounted for

A check that reads wording only catches the wordings it knows. So dstory also
asks the question the other way round. In a story with claims, every number a
reader sees (headline, commentary, steps, annotation, alt text, title and
deck) has to be accounted for by one of:

- **a claim** tied to its scene, however the value is stated: a `+200%` claim
  accounts for "200%" and for "3 times";
- **the scene's data**: a cell ("from 2.9 to 8.7"), a number inside a text cell
  or a column name ("65+", a `2023` column), a column's total, mean or median,
  a row's share of the total, the same per category, the number of rows or of
  different values ("across 5 sources"), and a stretch of time the data
  covers ("in 24 years");
- **you**: `"plain_numbers": ["Microsoft 365", "the 1.5 degree target"]` on a
  scene, or `meta.vet.plain_numbers` for the whole story. A bare `230` marks
  every 230.

Labels are left alone: dates ("in 2015", "March 3"), list and section numbers
("Step 2", "Section 230", "No. 1"), names ("COVID-19", "S&P 500"), clock
times and age groups. A period is the exception, because it describes the
data: "between 1990 and 2024" over data that starts in 2000 is reported.

Numbers are matched as written: "8.7" fits 8.716, "about 4,000" fits 4,150,
"4.2 million" fits 4,200,000, and "43%" fits a share of 0.43.

`meta.lang` decides how a number is read, as it decides how the data table
prints one. In a German, French or Spanish story (any language that writes a
decimal comma), "7,7" is 7.7 and "38.000" or "38 000" is 38,000; the note
quotes the number as the reader sees it. The check also knows these
languages' dates ("3. Oktober", "15.12.2024"), and for German, French,
Spanish, Italian, Dutch and Portuguese their scale words ("3,2 Millionen",
"12 mil") and hedges ("rund", "environ"). Section labels ("Kapitel 3") are
only known in English, so list those in `plain_numbers`.

Whatever is left comes back as one note from `dstory bundle`, `build()` and
`dstory vet`, whatever the wording around it:

```text
Numbers nothing accounts for: the title says "quadrupled"; scene 'scene-trend'
says "18.7", "Some 2,700". No claim tied to that text and no value in its data
gives them, so nothing checked them. Fix the text; or register a claim on the
scene that states the number; or, when a number is not a statistic, list it
in the scene's "plain_numbers".
```

By default it is a note, never a failure: a story that builds today still
builds. A scene with claims is held to its own claims and dataset; a scene
with a dataset and no claims, to its dataset; the title, the deck and
text-only scenes, to every claim and dataset in the story. A story with no
claims is not checked. Everything `dstory draft` writes passes with no note.

#### Strict: make it a failure

When a story is about to go out, or in CI, ask for strict vetting and what
the check cannot account for fails instead:

```bash
dstory vet my-story/dist/story.html --data my-story/data.json --strict
dstory bundle my-story --strict        # refuses to write the file
dstory build story.md --strict         # a story written in Markdown
```

```python
dstory.build(story, "my-story", strict=True)   # raises UnaccountedNumbersError
```

Or set it once in `data.json`, and every `bundle`, `build()` and `vet` of that
story is strict:

```json
"meta": {"vet": {"strict": true}}
```

Strict fails three things that are otherwise notes: a number nothing accounts
for, a change in a scene with no claim to check it ("Sales tripled" in a text
scene), and a claim whose `scene` names no scene. A story with no claims is
held to its data: each number in it must be a value there, or listed in
`plain_numbers`. Everything else is unchanged. The MCP `vet_story` and
`bundle_story` tools take `strict` too.

Everything `dstory draft` writes passes `--strict`: a drafted scene that said a
number nothing accounts for would be dropped, as a drafted claim that fails is.
So does every story in the docs. On the [vetter benchmark](https://dkedar7.github.io/dstory/evidence/#strict),
strict turns 12 of the 23 planted errors that are noted into blocks. The
benchmark also keeps every wording that once got past the vetter ("plummeted",
"+41%", "grew to five times its level", claims with no scene), so none can
come back unseen.

### Receipts: click a number, see where it comes from

*New in 0.17.*

The figure each claim with a `from` states ("31 points", "99.9%", "halved")
is a small dotted link in the story. Click it, or tab to it and press Enter,
and a panel shows:

- the sentence, with the figure marked;
- the numbers it was worked out from, and the rows each one came from;
- the arithmetic, for example `0.7 − 31.8 = −31.1 points`;
- the result, recomputed in the reader's browser from the data inlined in the
  page: "Recomputed in your browser just now: −31.1 points. The story writes
  “31 points”.";
- a button that opens the scene's data table with those rows marked;
- for a claim that ranks ("the biggest shift of any source"), the ranking,
  worked out again for every source, with this one marked and the runners-up
  beside it: "✓ Coal ranks first of 4, recomputed in your browser."

**Numbers no claim backs have a receipt too**. In a scene
with receipts, every other figure in the text is a link as well, and says
what was found:

- **In the data.** The number is one of the scene's values (or a count,
  total, average or share of them) but no claim works it out. Its panel says
  so and shows the row that holds it ("By 2024 coal was down to 0.7%" points
  at the row for Coal in 2024), with a button that marks it in the data table.
- **Not checked against the data.** Nothing in the page accounts for it. The
  underline is dashed, and the panel says: "No claim in this story works this
  number out, and no value in this page's data gives it, so nothing could
  check it. It may well be right: the data here cannot show it."

A change stated in words ("rose 40%") that no claim backs is "not checked",
even when 40 happens to be in the data. Dates, list numbers, names with a
number in them and `plain_numbers` get no receipt, as in strict vetting. From
0.19 the [focus example](https://dkedar7.github.io/dstory/focus/) shows all
three kinds on real data: one figure worked out by a claim, six found in the
data, and "142 years of coal power", which its data (2000 to 2024) cannot
check. Everything `dstory draft` writes is backed by a
claim, so a drafted story has no "not checked" number.

At the end of the story, "How the 6 numbers in this story were checked" lists
every checked figure with its sentence and its arithmetic, each with a button
that opens its proof. The numbers no claim backs follow under "Not worked out
by a claim", and the title counts the gap: "How the 8 numbers in this story
were checked (1 was not)". Printed (or saved as PDF), each figure carries a small
footnote number and the list at the end prints open, so the arithmetic is on
paper too. Slide decks have receipts as well: the deck stays on its slide
while a panel is open, and the arrow keys move it again once the panel closes.

```bash
dstory draft sales.csv        # every figure a claim states is a receipt
```

There is nothing to configure: it is on for everything `dstory draft` writes
and for any claim built with `claim_from()`. Nothing is fetched and no library
is added. The panel runs the claim's `from` (a few sums) over the data that is
already in the file, the same recipe the vetter recomputes at build time.

To turn it off: `"a11y": {"receipts": false}` on a scene, the same under
`meta` for the whole story, or `--no-receipts` (`build(..., receipts=False)`)
for one build. A custom scene draws its own text, so it hands over the element
that shows the figure: `window.STORY.receipt?.(element, "claim-id")`. (The
`?.` matters: a deck and a story with receipts off have no
`receipt` to call, and the scene should still draw.) To name an
operand in your own words, give it a label:
`{"sum": "end", "where": {"source": "Coal"}, "label": "Coal's share in 2024"}`.

`dstory vet` opens every receipt in a browser, at desktop, tablet and phone
widths, from the text and from the list at the end. Each must open, fit the
screen, take the keyboard focus and recompute to the value its claim states,
and a ranking must come out as the claim says. In a deck, opening a receipt
must not move it. Each receipt for a number no claim backs must open and say
what the bundle found ("In the data" or "Not checked"). If data.json says a
figure is on the page and the page does not show it (a script changed the
headline in the browser), or the list at the end is missing, the vet fails.

A story with a receipt is about 47 KB larger; a story with none is byte for
byte what it was. Two of the [live stories](https://dkedar7.github.io/dstory/stories/)
are decks with receipts (inflation, and the marathon record).

## Side by side with Closeread

[Closeread](https://closeread.dev/) is a Quarto extension for scrollytelling.
The **[comparison page](https://dkedar7.github.io/dstory/compare/)** builds one
story twice from the same CSV, with the same three findings in the same words,
and shows both files live next to what a script measured. In a checkout it
is `docs/compare/index.html`.

| | Closeread 1.0.1 on Quarto 1.11.9 | dstory |
|---|---|---|
| The author writes | 63 lines in a `.qmd` (30 of Python) | 1 command |
| Build time, median of 3 | 19 s | 19 s, browser checks included |
| As one file | 1,490 KB (`embed-resources: true`) | 774 KB (`--vendor`, fonts included) |
| That file with no network | 3 of 3 charts; asks for nothing | 3 of 3 charts; asks for nothing |
| Smallest chart label on a 390 px phone | about 6.4 px (the figures are pictures) | about 11 px |
| axe-core failures, desktop and phone | 0 and 1 | 0 and 0 |
| Three errors typed into the prose | 3 published | 2 stopped, 1 built with a note |

Measured on 2027-01-02 by `scripts/build_compare.py` (the Closeread side on
2026-12-27, so the two build times were not taken back to back). The
Closeread document was written for the comparison and is in the repository
(`docs/compare/closeread/britain-quit-coal.qmd`), so anyone can check that it
is a fair one. The page also lists what Closeread does that dstory does not:
any figure R, Python, Julia or Observable can draw, code blocks, equations
and citations in the Markdown, focus effects on lines of code or text, and a
page in a Quarto website or book.

## How is this different from…?

| | dstory |
|------|------|
| **Streamlit / Dash** | No server. The output is one HTML file that works from an email attachment. Narrative-first (scroll/slides), not dashboard-first. |
| **ipyvizzu-story** | dstory's vizzu scenes cover the same ground, then add: 5 other scene kinds (scrolly D3, full-bleed, pinned…), a brand/theming system, claim-vs-data vetting, and a11y/editorial gates. |
| **Quarto** | Quarto renders documents; dstory builds bespoke *graphics-led* stories with scroll-driven chart morphs, and vets the output in a real browser before you ship. For Closeread, Quarto's scrollytelling extension, see the [side by side](#side-by-side-with-closeread). |
| **Flourish / Datawrapper** | Code-first and version-controlled; your data never leaves your machine; no per-seat licensing. But you bring the polish — dstory brings the rails. |

## Brand system

Brands let consumers fit `dstory` to their visual system without forking the package.

A brand is a TOML file (or a `Brand` Python object) defining color tokens, typography, motion personality, atmosphere, and chart palette. The 8 bundled presets are themselves brand TOMLs.

```toml
# acme-brand.toml
[brand]
name    = "Acme Corp"
extends = "minimal-light"               # inherit base; override below

[colors]
accent   = "#FF6B35"
accent_2 = "#1B4332"

[colors.categorical]
palette  = ["#FF6B35", "#1B4332", "#3A86FF", "#FFBE0B", "#8338EC", "#06A77D", "#D62828"]

[typography]
display      = "'Fraunces', Georgia, serif"
body         = "'Inter Tight', system-ui, sans-serif"
google_fonts = ["Fraunces:opsz,wght@9..144,400;9..144,700",
                "Inter+Tight:wght@400;500;600"]
```

Every color must be one CSS understands (`#RRGGBB`, `#RGB`, `rgb()`, `oklch()`,
`var()`, a named color); a typo such as `"#FF6B3"` is an error when the brand
loads, not a silently broken `theme.css`. Recipes color up to 7 categories, so
list 7 palette colors. A shorter palette is filled from the `extends` base (or
the default theme), with a warning naming the colors it took.

Use it via CLI or Python:

```bash
dstory init acme-story --theme ./acme-brand.toml
```

```python
from dstory import Brand, init
brand = Brand.from_toml("acme-brand.toml")     # or .from_preset("editorial-noir").extend(accent="#FF6B35")
init("acme-story", brand=brand)
```

To re-theme an existing project, set `meta.theme` in `data.json` and run
`dstory bundle` (it switches when `theme.css` is still the stock preset, and
warns, keeping your edits, when it isn't), or run `dstory theme my-story warm-print`
(or a brand `.toml`) to switch outright. An unknown name in `meta.theme` gets a
warning that lists the presets.

The 8 bundled presets:

| Name | Vibe |
|------|------|
| `editorial-noir` | Urgent, somber, magazine-cover serious |
| `scientific-bright` | Rigorous, optimistic, paper-like |
| `tech-glow` | Dense, dark, terminal-influenced |
| `minimal-light` | Restrained, gallery, lots of whitespace |
| `warm-print` | Print-magazine warmth, ledger feel |
| `playful-pastel` | Friendly, illustrative, kid- and student-friendly |
| `brutalist` | Raw, unapologetic, monospace-heavy |
| `data-fi` | Futurist, cinematic, chart-as-art |

## Scene kinds

A `data.json` story is composed of scenes; each declares its `kind`:

- `simple` — single chart-driven moment (headline + commentary + chart mount)
- `scrolly` — sticky chart + stepping text; chart morphs on each step (custom D3 logic). The scene's own `headline` and `commentary` open the text column, above the steps.
- `bleed` — full-viewport cinematic moment
- `pinned` — central object pinned for one scroll-section, transformed by scroll progress. The scene's `headline` and `commentary` sit above it.

Every kind except `custom` shows the scene `headline` and `commentary` you write; `"chrome": false` hides them (and the source line) on `simple`, `scrolly` and `pinned` scenes. The vetter grades only text a reader can see, so hidden text is never scored or blocked on.
- `vizzu` — animated data pivots declared as `frames[]`; supports rectangle/circle/line/area geometries × cartesian/polar coordinates × all channel combos. See [`references/vizzu-chart-gallery.md`](src/dstory/references/vizzu-chart-gallery.md) for the 40+ chart types this enables.
- `custom` — chrome-free; the renderer owns the entire `<section>` mount. Use for kinetic typography, embedded interactives, full-bleed magazine layouts, anything the four-h2-then-mount pattern doesn't fit.
- `focus` (from 0.18) — one picture of your own, sticky beside stepping text; each step moves a camera over it (zoom, pan, highlight). See [Focus scenes](#focus-scenes-a-camera-over-a-picture).

From 0.17 any kind except `vizzu` can show a picture you already have in place of a chart script: `"figure": fig` in `build()`, or `"figure": "figures/trend.svg"` in data.json. See [Bring your own figure](#bring-your-own-figure).

A scene may carry keys of its own for a custom renderer to read, so unknown
keys are allowed. One that looks like a mistyped field gets a warning from
`build()` and `dstory bundle`, because it never reaches the page:

```
⚠ Scene 's1': unknown key 'headine' (did you mean 'headline'?). It is not shown to readers.
⚠ Scene 's1': unknown key 'source' (did you mean 'source_line'?). It is not shown to readers.
⚠ Scene 's1' step 1: unknown key 'text' (did you mean 'commentary'?). It is not shown to readers.
```

### Per-scene layout overrides

| Field | Values | Effect |
|------|------|------|
| `width` | `narrow` (~36rem) / `default` (~56rem) / `wide` (~78rem) / `full` (100%) | Override the scene's max-width without touching CSS |
| `chrome` | `true` (default) / `false` | When `false`, omit the auto-generated h2/p/source elements; renderer takes full control |

### A picture for the link: `dstory card`

```bash
dstory card my-story                 # -> my-story/dist/card.png, 1200x630
dstory card my-story --scene coal    # another scene's headline and chart
```

[![The card for a story on Britain's electricity: the headline "Total terawatt hours fell 22.5% between 2000 and 2025" beside its stacked bar chart](https://raw.githubusercontent.com/dkedar7/dstory/main/docs/stories/card-wind-took-coals-place.png)](https://dkedar7.github.io/dstory/stories/wind-took-coals-place.html)

Chat apps and social sites show this picture when someone pastes the story's
link. It holds the title, a scene's headline and that scene's own chart, in the
story's theme and fonts. Put it online beside the story, set its address as
`share_image` under `meta` in `data.json`, and run `dstory bundle` again. In
Python: `dstory.card("my-story")`. It needs the browser that `dstory vet` uses.

### Reaching every reader

`meta` fields that widen who can read (and share) the story:

| Field | Effect |
|------|------|
| `lang` / `dir` | Set `<html lang dir>` — screen-reader voice, hyphenation, RTL layout |
| `description` | `<meta name="description">` + Open Graph/Twitter description (falls back to `deck`) |
| `share_image` | og:image / twitter:image for link unfurls (absolute URL); `dstory card` draws one |
| `hero_image` | Full-bleed hero photo with a theme-aware scrim; a local image inside the project is inlined at bundle time |

Per scene, set `alt` — one sentence stating what the chart shows *and* the
takeaway. It becomes `role="img"` + `aria-label` on the chart mount, and the
vetter flags chart scenes that lack it. The template also ships a
skip-to-content link, a reading progress bar, `prefers-reduced-motion`
support, a print stylesheet (browser print → clean PDF handout), and
`#slide-N` deep links in slides mode.

### Every chart ships its data

Under every scene that has a `dataset`, the bundled story carries a collapsed
**Data** panel, with no code from you:

- a real `<table>` of the rows behind the chart, with a caption and column
  headers. Screen-reader users can read every number; sighted readers can check
  a claim. Long tables show 50 rows, then "Show all".
- a **Download CSV** link built from the inlined rows as a `data:` URL, so it
  works offline. Text that a spreadsheet would run as a formula (a leading
  `=`, `+`, `-`, `@`, tab or their full-width forms) gets a `'` prefix, so a
  scraped `-2+3+cmd|...` cell cannot run; plain numbers like `-5` are kept.
- numbers formatted for `meta.lang` (`"de"` reads `1.000,5`). Years, IDs and
  codes stay ungrouped (`2020`, not `2,020`): integer columns named like
  `year`, `*_id`, `code`, `fips` or `zip`, or holding only values 1000 to 2999.
  Override per column with `"table_format": {"sold": "raw"}` (or `"number"`).
- in slides mode, a small tab in the corner; press `t` to open it.
- in print, every table opens, so a PDF handout carries the data.

It is renderer-agnostic, so it works for your own D3 and for Vizzu scenes too,
and projects made by older versions get it when you re-bundle them. The vetter
opens each story in Chromium and checks that every table and CSV matches
`data.json` (row count, columns, first and last rows).

Tune it in `data.json`:

```json
"meta":   {"a11y": {"table": true, "download": false, "explorer": true, "sonify": true}},
"scenes": [{"id": "s1", "a11y": {"table": false}, "table_columns": ["month", "value"]}]
```

or leave it out of a bundle with `dstory bundle my-story --no-a11y-extras`
(`build(..., a11y_extras=False)`). A chart scene with no `alt` *and* no table
fails the vet, however the table was turned off: a screen-reader user would get
nothing.

### Every chart reads out loud

Every chart with a `dataset` can also be read with the keyboard, again with no
code from you. Tab to a chart (it gets a focus ring) and a readout pinned to the
bottom of the screen, also announced to screen readers through an `aria-live`
region, summarises it:

> Growth was a coastal story. West, 6 points, from 100 to 171, rising; Northeast,
> 6 points, from 100 to 158, rising; …

Then:

| Key | Does |
|---|---|
| `←` `→` | previous / next point: "2020: index 108 (West), 2 of 6" |
| `↑` `↓` | previous / next series, at the same x |
| `Home` `End` | first / last point |
| `Enter` | the summary again |
| `Esc` | leave the chart (in slides mode the arrows go back to the deck) |

It reads the data, not the drawing, so it works for every recipe, your own D3
and Vizzu. It picks the columns from `scene.config` (`x`, `y`, `label`, `series`,
`start`, `end`…) or, failing that, from the data: dates become "May 2024", text
columns name the points, and a repeating text column becomes the series. The
vetter tabs into each chart, presses `Home` and `End`, and fails the story if a
chart cannot be reached or reads numbers that are not in its dataset. Turn it off
with `"a11y": {"explorer": false}` in `meta` or a scene; `--no-a11y-extras`
leaves it out along with the tables.

### Every mark says its value

Point at a mark and a small box in the story's theme names it: "Mar 2024:
1,900,000", or a bar's label and figure. Every cookbook recipe does this, and so
does every Vizzu scene. On a phone a tap shows it in a scroll story; in a deck a
tap turns the page. By keyboard, the arrow keys above read out the same values.
Turn it off with `"tooltip": false` on a scene.

A recipe copied into a project before 0.21 has none: copy it again with
`dstory scene <project> <scene> --from line-reveal --force`, or add the call
yourself. In a scene script of your own it is one line, for the elements of a D3
selection:

```js
STORY.tooltip(dots, d => `${d.name}: ${d.value}`);
```

For a line, which has no element per point, pass the places instead, in the
coordinates of the group they are drawn in:

```js
STORY.tooltip(g, rows.map(d => ({ x: x(d.date), y: y(d.value), text: `${d.value}` })),
  { along: "x" });       // the nearest point by x, wherever the pointer is
```

Bars take `w` and `h` too. The text is set as text, never as HTML.

### Every chart can be heard

Next to each chart's **Data** summary sits a **▶ Listen** button. Press it and
the chart plays as sound: every point is a short tone, higher for a bigger
value (two octaves, the lowest value to the highest) and panning left to right
as the series goes on. A chart with several series plays them one after
another, each announced first ("West, 6 points, from 100 to 171, rising"),
both to screen readers and on screen. With a chart focused, `L` plays just the
series you're on, and `Esc` stops. In scroll mode, a scrolly, Vizzu or pinned
scene puts this row just after the scene, below its sticky chart, so a click or
tap always reaches it; the vetter clicks each one with a real pointer.

It is plain Web Audio inside the HTML file, with no library and no network.
Nothing plays until a reader asks. A scatter plays along its x axis; a chart
with no numbers (a timeline of dates and labels) gets no button. The vetter
checks that every chart that can be heard has its button, plays one tone per
value, and never plays a bigger value at a lower pitch. Turn it off with
`"a11y": {"sonify": false}` in `meta` or a scene; `--no-a11y-extras` leaves it
out with the tables and the explorer.

The vetter is audience-aware too: it scores the story's prose (Flesch reading
ease) against `meta.audience` and notes when the writing is harder than that
audience should have to work for.

For project-wide CSS overrides, set `Story.extra_css` in your data:

```python
story = Story.model_validate({
    "meta": {...},
    "extra_css": ".my-special-scene { display: grid; ... }",
    ...
})
```

The bundler appends `extra_css` as a final `<style>` block, overriding anything in story.css.

## Story modes

By default the story plays as a scroll-driven essay. Set `meta.mode: "slides"` in `data.json` to flip it into a click/keyboard slide deck (arrow keys, click-to-advance, prev/next buttons, position indicator). Same scenes, same charts, same theme — different pacing.

| `meta.mode` | Feels like | Pick for |
|------|------|------|
| `"scroll"` (default) | A film | Published web essays, blogs, mobile, social shares |
| `"slides"` | A presentation | Live talks, exec briefings, screen-shared meetings, walkthroughs |

## From an AI assistant: `dstory mcp`

*New in 0.14. The authoring tools (`get_story`, `add_scene`, `update_scene`,
`remove_scene`, `set_claim`, `set_meta`) are new in 0.17.*

More and more data stories start in an AI assistant with a CSV attached.
`dstory mcp` serves dstory to Claude Code, Claude Desktop, Cursor or any MCP
client, and gives the assistant the vetter as its feedback loop: it drafts a
story, adds and edits scenes, registers each number the text states as a claim
worked out from the data, reads which field of a request was wrong or which
claim drifted as data, looks at each scene as an image, and re-bundles until
the vet passes. No key, no account, all local.

```bash
pip install "dstory[mcp]" && playwright install chromium
claude mcp add dstory -- dstory mcp            # Claude Code
```

Claude Desktop (`claude_desktop_config.json`) or Cursor (`.cursor/mcp.json`):

```json
{ "mcpServers": { "dstory": { "command": "dstory", "args": ["mcp", "--root", "/path/to/your/data"] } } }
```

Then ask: *"Here's sales.csv. Make me a scrollytelling story in warm-print and
make sure every number is right."*

**[A recorded session](https://dkedar7.github.io/dstory/agent/)** shows twelve
calls to the real server on two public CSV files, each with what was sent and
what came back, and the story they built.

| Tool | Does | Returns |
|---|---|---|
| `draft_story(path, title?, theme?, mode?, out?, source?, vendor?, opener?)` | `dstory draft` | project, html, scenes, claims, `explain`, vet report, `self_contained`, `remote` |
| `get_story(project, sample?)` | reads a project before changing it | meta, every scene with its recipe, the claims, each dataset's columns and first rows |
| `add_scene(project, id, recipe?, rows?, data_file?, dataset?, config?, headline?, alt?, steps?, after?, ...)` | adds a scene, its rows and, with `recipe`, its chart script from the cookbook | `{ok, scene, recipe: {documentation}, wrote, warnings, fidelity}` |
| `update_scene(project, id, headline?, commentary?, alt?, config?, rows?, fields?, ...)` | changes one scene; only what is passed changes | `{ok, scene, changed: {field: {from, to}}, fidelity}` |
| `remove_scene(project, id)` | removes a scene, its claims and its script (saved to `.dstory-backup/`) | `{ok, removed}` |
| `set_claim(project, id, text?, scene?, compute?, value?, unit?, remove?)` | registers a number the text states; `compute` works it out from the data | `{ok, claim, fidelity}` |
| `set_meta(project, title?, deck?, theme?, mode?, sources?, ...)` | changes the title block and settings | `{ok, meta, changed}` |
| `bundle_story(project, vendor?)` | `dstory bundle` | `{bundled, html, bytes, self_contained, remote, vendored}`, or `{bundled: false, claim_drift}` |
| `vet_story(project, browser?)` | `dstory vet` | `{passed, complete, failures: [{dimension, message, claim, scene}], dimensions}` |
| `get_screenshot(project, scene?, width?, height?)` | opens the story in Chromium | a PNG image |

What the authoring tools answer:

- **A request the schema refuses changes nothing** and comes back as
  `{"ok": false, "errors": [{"field": "scenes.scene-shift.config.start", "message": ..., "got": ..., "columns": [...]}]}`.
  The field is named the way it is written in `data.json`, with the columns,
  recipes or themes there are to choose from. A recipe given a dataset without
  the columns it reads is refused the same way, in place of a chart that draws
  nothing.
- **A number is worked out, not typed.** `set_claim` takes `compute`
  (`{"op": "pp", "after": {"sum": "share", "where": {"year": 2024}}, "before": {...}}`),
  writes `{phrase}` or `{value}` into the sentence from the result, and keeps
  the recipe as the claim's `from`, so the bundle and the vetter work it out
  again when the data changes. A share is worked out from 0 to 1: write it
  `{value:.0%}` or `{value}%`, and both read "33%".
- **Text that contradicts a claim is reported at once.** The change is written,
  `fidelity` names the claim, `bundle_story` refuses the story and `vet_story`
  fails it on that claim until they agree.
- **`self_contained` is true only when the file loads nothing from the
  network.** Without `vendor` it is false, `remote` lists the hosts the
  charts load from and `remote_fonts` the host of the web fonts.

The tools write the same `data.json` and `scenes/<id>.js` an author edits by
hand, so a story an assistant started can be finished in an editor, and the
other way round. Each tool is also a plain function:

```python
from dstory import agent

agent.add_scene("my-story", "scene-vote", recipe="waffle",
                rows=[{"label": "Yes", "value": 62}, {"label": "No", "value": 38}],
                headline="Most said yes", alt="Waffle chart: 62 of 100 said yes, 38 no.")
```

The assistant can only read and write inside `--root` (default: the directory
the server starts in), and no bundle inlines a file from outside it. Every tool is a plain function in `dstory.agent`, and
the vet JSON is also one flag away for CI: `dstory vet story.html --data
data.json --json` (same exit code as without it).

## Vetting (mandatory)

`dstory vet` (or `dstory.vet()`) grades the bundled HTML on five dimensions:

1. **Renders correctly** — headless browser at 1440/768/390 (a phone), no console errors, charts paint and stay readable (chart text is at least 8 px tall as the reader sees it; cookbook recipes draw at the reader's width, so their 11 px labels stay 11 px on a phone), no axis repeats a tick label, no line or label is cut off by its chart, and no chart runs off the screen or its slide (a chart drawn at a fixed 900 px fails on a phone; put it in a box with `overflow-x: auto` if it should scroll)
2. **Data fidelity** — every numeric claim cross-checked against `data.json` (catches "tripled" vs `value=2.4`), a note for every number a reader sees that no claim and no data value accounts for, and the datasets, scenes and claims inlined in the HTML compared with `data.json`, so a stale bundle (data.json edited, `dstory bundle` not re-run) is blocked
3. **Editorial integrity** — no slop phrases, no leftover template text (the "Untitled Story" title, `{{…}}`, `[Insert …]`, "Headline goes here", FIXME, a field that is just "TBD", each failure naming the field; a marker that can be real copy, like "Super Bowl XXX", is only a note, and `meta.vet.allow_text: ["…"]` silences it), sources present, headlines are insights
4. **Visual quality** — full-page screenshots saved at all viewports for manual review
5. **Accessibility & ethics** — color contrast (page text, and chart lines and labels against the chart card; a label faded with opacity is measured as the reader sees it, blended with the card), no PII leaks, dual-axis warnings, alt text

A bundled story is "ready to ship" only when all five pass.

**Does it work?** The [vetter benchmark](https://dkedar7.github.io/dstory/evidence/)
plants one error at a time in correct stories drafted from public data: a
flipped direction, a swapped digit, a data row changed after the prose was
written, a placeholder left in, a label that runs off the chart. It records
whether dstory blocked the story, noted the problem, or missed it, and it
lists the misses. Rebuild it with `python scripts/build_evidence.py`; a test
fails when the page no longer matches what the vetter does. Each case is a few
lines, so adding the mistake you worry about is easy.

## Project layout

```
dstory/
├── src/dstory/
│   ├── api.py          # build() — Story → bundled HTML in one call
│   ├── schema.py       # pydantic models for data.json (Story, Meta, Scene, Claim, ...)
│   ├── brand.py        # Brand class — TOML loader, preset extension, CSS emission
│   ├── scaffold.py     # init() — copy template + write theme.css
│   ├── bundle.py       # bundle() — inline CSS/JS/images/data; --vendor for offline
│   ├── vet.py          # vet() — 5-dimension report (Playwright optional)
│   ├── receipts.py     # where each claim's figure sits in the text (the receipt links)
│   ├── markdown.py     # a story written as Markdown: story.md → the story build() takes, and back
│   ├── figure.py       # a matplotlib figure or an SVG/PNG file as a scene: save, clean, restyle, inline
│   ├── runtime/        # injected at bundle time: data panel, explorer, Listen, receipts
│   ├── prep.py         # pandas helpers + compute_claim() (vetter-aligned)
│   ├── cli.py          # `dstory` CLI
│   ├── agent.py        # draft/vet/bundle/screenshot as plain JSON functions
│   ├── mcp_server.py   # `dstory mcp` (stdio MCP server over agent.py)
│   ├── cookbook/       # 10 complete scene recipes (+ registry & demos)
│   ├── themes/         # 8 preset brand TOMLs
│   └── templates/      # HTML/CSS/JS skeleton copied into new projects
├── docs/gallery/       # live cookbook gallery: every recipe as a real story (GitHub Pages)
├── docs/stories/       # live stories on public data, one `dstory draft` command each
├── docs/figures/       # a matplotlib figure as a scene: the script, the drawings, the story in three themes
├── examples/           # a real task, start to finish: seattle_bikes.py
├── docs/markdown/      # a story written as Markdown: the file, the story, and what dstory answers
├── docs/focus/         # a focus scene over one matplotlib chart: the script, the story, what the vetter checks
├── tests/              # pytest; browser e2e (kind × mode matrix included) skips without Chromium
└── pyproject.toml
```

## Why does this exist?

Data storytelling is two distinct jobs:

1. **Plumbing** — scaffolding, bundling, validating, vetting. Deterministic. Same bug shouldn't be re-fixed in every project.
2. **Creative work** — the story arc, the chart design, the annotation language, the editorial voice. Varies by piece.

`dstory` packages the plumbing so you don't reinvent it (or its bugs) per project. The creative work — written in plain JS/D3 in your `scenes/*.js` files — stays under your control. There is intentionally no `BarChart()` component in this library.

For the creative authoring guide (story arcs, audience adaptation, chart selection, scrollytelling patterns, anti-slop rules), see the companion **data-storytelling** Claude skill.

## License

MIT — see [LICENSE](LICENSE).
