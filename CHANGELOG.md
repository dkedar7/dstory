# Changelog

All notable changes to `dstory` are documented here. This project adheres to
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.21.0] - 2027-01-02

### Added

- **`dstory preview` rebuilds, reloads and vets as you save** (#80). It takes a
  project or a `story.md`, shows the page a reader will get, keeps your place,
  and lists what `vet` finds in a corner of the page. A file that does not build
  leaves the last good page up, with the reason. It used to serve the unbundled
  project and had to be reloaded by hand. Without `--port` it takes the next free
  port from 8000.
- `bundle(out=...)` writes the file somewhere other than `dist/story.html`.

- **Tooltips** (#80). Pointing at a mark of any cookbook recipe or Vizzu scene
  shows its name and value, in the story's theme; on a phone, a tap does in a
  scroll story. `STORY.tooltip(selection, d => "text")` gives a scene script of
  your own the same. `"tooltip": false` on a scene turns it off. Recipes already
  copied into a project get it when copied again.
- `examples/seattle_bikes.py`: a real task from start to finish, from a city's
  raw download of 124,000 hourly bike counts to a vetted story. It is also the
  tenth live story.

### Fixed

- **What one ticket took is averaged, not added up** (#147). `hours_to_resolve`,
  `response_time_min`, `delivery_days`, `satisfaction` and the like were summed
  over a day's rows, so "average daily hours to resolve doubled" when every
  ticket took half as long.
- **A sum within a day says so** (#147): "total amount per day" in the headline,
  the axis, the chart's description and `explain()`, where it said "average daily
  amount". Under three weeks of rows, where it said nothing, it is "total
  amount".
- **The legend of a Vizzu chart names every category in full** (#87). It is now a
  row above the plot, which gets the full width; Vizzu cut "Swimming lessons" to
  "Swimming l" at any width. A legend you style or place yourself stays as it is.
- In a deck on a phone, the "Listen" and "Data" box covered the top of the chart.
- The README's notebook line for a draft in Markdown left out `title` and raised a
  TypeError (#148, by @hcyinnn in #150).
- In slides, a click on a chart turned the page and also left the arrow keys with
  that chart, so they no longer moved the deck. They belong to the chart only
  when it is reached with Tab.

## [0.20.1] - 2027-01-01

### Fixed

- **A rise hidden by quiet weekends.** The ordinary-variation check added in
  0.20.0 counted the difference between weekdays and weekends as chance, so a
  café closed at weekends whose sales rose 50% "showed no clear change". What a
  weekday always does is now taken out first (#142).
- **A fall made of noise in seasonal data.** Over whole years the check's trend
  line followed the season: 12 of 20 files with a season and no trend stated a
  change. It now compares Mays with Mays; none of the 20 does (#142).
- **Local dates with a time** ("01/15/2026 03:22:10 PM", as open-data portals
  export them, or "15.01.2026 15:22") are read as time. They were ranked as
  categories. When nearly every value of a column looks like a date, `explain()`
  names one that does not (#143).
- **A rank or a row number is not charted as the amount** when the table has
  one: "Utrecht leads on rank" was said of last place, and pandas' unnamed row
  numbers became the story. `--measure rank` still charts it (#144).
- **Axes of small whole numbers** printed the same number twice, so `draft`
  blocked its own story when the tallest bar was 2 or 3. Five recipes now draw
  fewer ticks instead (#145). In an existing project, copy the recipe again:
  `dstory scene <project> <scene> --from bar-steps --force`.

## [0.20.0] - 2026-12-31

### Added

- **No headline for ordinary variation** (#122). When `dstory draft` compares
  daily data a month or a week at a time, it now checks whether the change is
  larger than the days inside those periods would give by chance (three
  standard errors, or a clear trend through all of them). If not, the story
  says "showed no clear change between Mar 2026 and Aug 2026" with both
  averages, and `explain()` says why. Peaks, "biggest change" and overtakes
  follow the same rule. On trendless random data, none of 42 drafts states a
  rise or fall. Data with one figure per period is compared as before.
- `dstory vet` fails a claim whose text gives a year its `from` does not
  compare: "the sharpest move came in 2005" over 2003's figures (#121).

### Fixed

- **`dstory draft` with a `year` column beside a full date** used the year when
  it came first, so a last year with two months in it read as a 78% fall. The
  date is the time axis whatever the column order (#139).
- **Small multiples froze the page** for seconds with a few hundred points a
  panel, and made `draft` look hung (#140). A project keeps its own copy of
  the recipe: run `dstory scene <project> <scene> --from small-multiples
  --force` to update one, or draft again.
- **Month labels on a phone or tablet ran into each other** in animated scenes
  (#141). Labels are evenly spaced, and the first and last period are always
  labelled (#87). Run `dstory bundle` again to update a published story.
- From the week's minor findings (#114):
  - "FY2019" is read as a year.
  - Averages are never drawn as shares of a whole, nor is one answer column of
    a survey table.
  - A few rows with a blank category no longer remove the total from the story,
    and "Not recorded" is never the category a trend follows.
  - Categories that cover different numbers of periods are compared by their
    average per period, not by totals over different stretches of time.
  - "The sharpest move" is left out when a regular series has a gap, and a series that
    was positive before "last turned positive".
  - A CSV may start with `#` lines of notes.
  - Recipes round a computed 46.6666666667 to 46.67, and `line-reveal` labels
    114,900 as 115k, not 110k.

## [0.19.0] - 2026-12-30

### Added

- **`dstory card my-story`** (#80) draws the picture a link to the story
  previews with in chat apps and on social sites: a 1200x630 PNG with the
  title, a scene's headline and that scene's own chart, in the story's theme.
  `--scene ID` picks the scene. Put it online and set `meta.share_image`.

- **`dstory draft` counts the rows of a file with one row per event** (#137): a
  complaint, a visit, a ticket. With no column of amounts it used to stop with
  an error, or chart the latitude ("Bronx latitude held steady" while reports
  tripled). It now counts rows per date and category, with 0 for a day that
  has none, and `explain()` says so. `--agg count` (`agg="count"`) counts the
  rows of any file. Columns of coordinates (`latitude`, `lon`,
  `x_coordinate`) are never the measure unless `--measure` names one.
- **`dstory draft --compare-periods first-last`** (`compare_periods=`) turns
  off the like-with-like comparison below. `agg` and `compare_periods` are on
  the MCP `draft_story` tool too.
- **The vetter checks that each step can be read where it turns active**
  (#135): "the text of steps 1, 2 is behind the chart". The benchmark has the
  case.

- **`dstory draft --dates dmy|mdy`** (`draft(dates=)`, and `dates` on the MCP
  `draft_story` tool) settles how a date like `03/04/2023` is read when the
  values do not (#99).
- **A receipt for every number no claim backs** (#76, milestone 3, the last).
  In a scene with receipts, every other figure in the text is a link too, and
  says what was found. "In the data": the number is one of the scene's values
  (or a count, total, average or share of them) but no claim works it out;
  the panel shows the row that holds it, chosen by the labels the sentence
  names ("By 2024 coal was down to 0.7%" points at Coal, 2024). "Not checked
  against the data": nothing in the page accounts for it; the underline is
  dashed and the panel says so. A change in words ("rose 40%") that no claim
  backs is "not checked" even when 40 is in the data. The list at the end
  counts them after the claims ("How the 8 numbers in this story were checked
  (1 was not)"), and in print they are footnotes too.
  - The bundle decides with the strict check's own readers
    (`receipts.unchecked_marks()`), so the reader sees what `dstory vet
    --strict` would say. `dstory vet` opens each of these receipts in a
    browser and fails one that does not open, says the wrong thing, or is
    missing from the list at the end.
  - Nothing to configure, and the same off switches as receipts
    (`"a11y": {"receipts": false}`, `--no-receipts`). A story with no claim a
    receipt can be shown for is bundled exactly as before. Receipts now add
    about 47 KB to a story (35 KB before).
  - Everything `dstory draft` writes is backed by claims, so a drafted story
    has no "not checked" number. The focus example on the site shows all
    three kinds on real data: one figure worked out by a claim, six found in
    the data, and "ending 142 years of coal power in Britain", which its data
    (2000 to 2024) cannot check.
  - The vetter benchmark's verdicts are unchanged (88 cases: 62 blocked, 23
    noted, 3 missed): this milestone shows readers what the strict check
    already found, and adds no new kind of error to catch.

- **`dstory draft --measure COLUMN`** (`draft(..., measure=)`, and `measure`
  on the MCP `draft_story` tool) names the column of numbers the story is
  about. Until now the only way to choose was to reorder or drop columns.

### Fixed

- **On a phone, the active step's text is no longer behind the chart** (#135).
  In `scrolly` and `vizzu` scenes at 720 px or less, each step was painted
  behind the pinned chart as its turn came, and `dstory vet` passed it. The
  chart is now pinned to the top half of the screen, a step turns active in
  clear space below it, and its text then passes over the chart on a solid
  card. Run `dstory bundle` on a story you have already published to get it.
- **A season is not told as a change** (#136). Monthly data from January to
  July was compared January with July, so identical years read "Total sales
  fell 92%". Monthly and quarterly figures that repeat a pattern each year
  are now compared with the same month (or quarter) of the first year that
  has it, and `explain()` says so. Data with no yearly pattern is compared as
  before.
- A change is no longer called the biggest (or the least) when another reads
  the same: "Queens tripled, the biggest change" beside "Bronx tripled".
- **Dates written the local way are a time axis, not categories** (#99). Only
  ISO dates (`2024-01-15`) were read as time: `01/15/2024`, `13/03/2023`,
  `13.03.2023`, `1/15/24`, `01/2024`, `Jan-24`, `Jan-2024`, `2024-Jan`,
  `15-Jan-24` and `15 Jan 2024` were ranked as categories ("5/31/2024 leads
  on visits"), or dropped out of a story with a category column, and vet
  passed. They now draw a line in date order. Day first or month first comes
  from the values, never from pandas' default, and `explain()` says it:
  `date: read as day/month/year ('13/03/2023' is Mar 13, 2023)`. When every
  value reads both ways, the one reading that is evenly spaced is taken; when
  both or neither are, the column stays text and `explain()` names `--dates`.
  Part numbers (`12/03/2023-A`), versions (`1.13.10`) and "Mar 15" (a day or
  a year?) stay text.
- **A year or a ZIP code column is no longer drafted as the measure** (#133).
  With the year each shop opened before its sales, `dstory draft` wrote
  "Airport leads on opened" and ranked the years; with ZIP codes it added
  them up ("West's total zip is 0% higher than North's"). Both passed `dstory
  vet --strict`, because the numbers matched the column they came from. Now a
  whole-number column named like a code (`zip`, `fips`, `code`, `postcode`,
  `geoid`, `sku`, the names the data table already prints ungrouped) is an
  identifier, and a column that holds only years is charted only when no
  other number is. `explain()` says which column was used and how to pick
  another. A table whose only numbers are codes stops with a message naming
  `--measure`.
- **The slope scene names the top mover's change** (#126). When the opener
  named a part for its share ("In Apr 2024, North made up 61% of the total"),
  the slope headline took that as its change already stated and wrote only
  "No Region changed more than North", so no scene said North rose 38%. It now
  writes "North rose 38% between Jan 2024 and Apr 2024, the biggest
  percentage change of any Region"; the short form stays for a change the
  trend scene did state.
- `explain()` says "rows that share an area", not "a area".

Thanks to @9jaDevo, who found the cause of #130 (a story with no scenes passed
the vet) and sent a fix with tests in #132. 0.18.0 had shipped the same check
by the time we looked.

## [0.18.0] - 2026-12-28

### Added

- **Strict vetting: a number nothing accounts for fails** (#75, milestone 2).
  `dstory vet --strict`, `dstory bundle --strict`, `dstory build --strict`,
  `build(strict=True)`, `vet(strict=True)`, the MCP `vet_story` and
  `bundle_story` tools' `strict`, and `"strict": true` in `meta.vet` turn
  three notes into failures: a number nothing accounts for, a change in a
  scene with no claim to check it, and a claim tied to a scene that does not
  exist. `bundle` refuses to write the file (`UnaccountedNumbersError`, a
  `ClaimDriftError`, so existing handlers catch it); `vet` fails "Data
  fidelity". A story with no claims is held to its data. Without strict
  nothing changes: they stay notes.
  - Everything `dstory draft` writes passes strict, and a drafted scene that
    said a number nothing accounts for would be dropped and named in
    `explain()`, like a drafted claim that fails. Every story in the docs
    passes too, and tests keep both so.
  - Strict found four wrong numbers in the cookbook's own demos, now fixed:
    the line-reveal demo's alt text said volume reached 4.2M (it peaks at
    4.1M and ends at 3.9M), range-dots said gains ran "from 4 to 17 years"
    (13.2 at most), annotated-scatter counted 20 systems (there are 18), and
    beeswarm said three outliers above 85 among about forty counties (two,
    among 32). The line-reveal and bar-steps demos now carry claims, so their
    "tripled" and "fell 38%" are checked, and the gallery shows them as
    receipts.
  - The vetter benchmark records each case's verdict under `--strict`: 12 of
    the 23 noted cases are blocked, 74 of 88 in all (84%, against 62 without
    it). A test builds those 12 with `strict=True` to confirm it.

- **Receipts in slide decks, for rankings, at the end of the story and on
  paper** (#76, milestone 2). Receipts (click a number, see the rows and the
  arithmetic behind it) now cover:
  - **Slide decks.** A deck gets the same receipts as a scroll story. The deck
    stays on its slide while a panel is open, whatever key is pressed, and
    Escape hands the focus back to the figure. Two live stories are decks
    with receipts: inflation and the marathon record.
  - **Rankings.** A claim that ranks ("the biggest shift of any source", "the
    lowest") lists the ranking, worked out again in the reader's browser for
    every source, with this one marked and the runners-up beside it, and
    says whether it still holds.
  - **The end of the story.** "How the 6 numbers in this story were checked"
    lists every checked figure with its sentence and arithmetic, each with a
    button that opens its proof. A figure a custom scene hands over with
    `STORY.receipt(el, "claim-id")` is listed too.
  - **Print.** Each figure carries a footnote number, and the list at the end
    prints open, so the arithmetic is on the page.
  - `dstory vet` opens each receipt from the list too, fails a ranking the
    browser works out differently, a list that is missing, and a receipt that
    moves the deck. The vetter benchmark has a case for the missing list
    (`proof-list-removed`, blocked).
  - Nothing to configure, and the same off switches: `"a11y": {"receipts":
    false}` or `--no-receipts`. A deck that had no receipts gains them; build
    it with `--no-receipts` to keep it as it was.

- **The vetter benchmark keeps every wording that once got past it** (#75,
  milestone 3). A new table, "Wordings that got past the vetter once", has 11
  cases from the bug reports #70 to #73 and the limits #75 named:
  "plummeted" and "surged", a signed "+41%", "a doubling", "500% of its 2000
  level", "grew to five times its level", "five times what it was", claims
  registered with no scene, a wrong year inside the data's range, a wrong
  level with no change word, and a figure from nowhere that looks like a year
  ("1500 coal plants"). Seven are blocked and four noted, three of which
  `--strict` blocks; none is missed. The wrong year is noted only because the
  claim's text no longer appears on the page. With the receipts case below
  and the two from #130 and #131, the benchmark has 88 cases: 62 blocked, 23
  noted, 3 missed, so 85 caught (97%).

- **No page in the docs can fall behind the package** (#74, milestone 4).
  `tests/test_docs_fresh.py` checks every bundled story under `docs/`: it
  fails while one runs an older `story.js` or `story.css`, or draws a scene
  with an older version of its cookbook recipe, and names the command that
  rebuilds it. `scripts/rebuild_docs.py` rebuilds the folders with a stale
  page (`--check` lists them, `--all` runs every builder, for release day).
  The first run found 13 such pages, among them six of the nine live stories;
  all are rebuilt. The morph showcase, which still ran the 0.5.1 runtime,
  is rebuilt by its own script. The README's live demo is the one page left
  pinned, until step 3 of #94 rebuilds it.

- **Focus scenes: a camera over a picture** (#79, milestone 1). A scene of
  kind `"focus"` holds one picture of your own (a matplotlib figure, an SVG or
  a photo) still beside its steps, and each step moves a camera over it:
  `zoom_to` a part, `pan_to` a point `[x, y]`, a `scale` from 1 (the whole
  picture) to 12, and `highlight`, which dims the rest of an SVG for that step
  (its text stays, so the axes still read) or the rest of a photo around a
  box. A part is a CSS selector inside the SVG, such as `"#coal"` for a
  matplotlib artist drawn with `gid="coal"`, or a box `[x0, y0, x1, y1]` in
  fractions of the picture. Without a scale the camera fits the part it zooms
  to; the camera stays where a step leaves it. In slides mode each step is a
  slide; under reduced motion the camera cuts instead of gliding. It works
  through `build()` (`"figure": fig`), `data.json`, `dstory scene SLUG ID
  --kind focus --figure map.svg` (which writes two starting steps and lists
  the ids the picture has) and the MCP `add_scene` tool. A scene script of
  your own can draw on the picture and keep the camera.
  - `dstory bundle` refuses a focus scene with no picture or no steps, a
    target that is neither a selector nor a box, a pan at scale 1, and a part
    named on a photo. Camera keys on a step of another kind get a warning.
  - The vetter checks every step on three screen widths: each part a step
    names is in the picture (an id without a browser, from the figure in the
    file, with a did-you-mean, in both drawings when the figure has one for
    phones), the part a step zooms to is in the frame, and each highlighted
    part can be seen. The vetter benchmark has a case for each.
  - [A camera over your own chart](https://dkedar7.github.io/dstory/focus/):
    one matplotlib chart of Britain's electricity and four steps, with what
    the camera shows on three screens and what the vetter answers to three
    mistakes. Built by `scripts/build_focus_example.py`.
- **Write the story in Markdown** (#78, milestone 1). `dstory build story.md`,
  or `dstory.build("story.md")`, builds a vetted story from one file: front
  matter (`title`, `theme`, `data`, `source` and the other meta fields), a
  `##` heading per scene, a `::: chart <recipe> ...` block for its chart, and
  `{=...}` wherever the text states a number.
  - `{=value(...)}`, `pct`, `pp`, `ratio`, `share`, `max` and `min` work the
    number out from the data file, write it into the sentence and register
    the claim with its `from`. The author types no statistic: the bundle and
    the vetter work each one out again, a reader can click it to see the rows
    behind it, and it changes when the data does. A format
    (`{=pct(...):.0f}%`) writes the bare figure; the words typed around it are
    still checked. `rank=source` says a number is the largest of all sources
    (`place=2` the second), and the build stops when that stops being true.
  - A chart block takes any of the ten cookbook recipes, with the recipe's
    columns and options as `key=value`, `where` to keep rows, `order=`, and a
    long table for `slope-chart` and `range-dots` (`x= y= start= end=`). The
    alt text is written from the chart and the headline unless the block has
    an `alt:` line. With `bar-steps`, each paragraph is a scroll step and
    spotlights the bar it names.
  - A mistake is reported with the file and the line, with the nearest match
    and what there is to choose from, and nothing is written:
    `story.md, line 12: 'share' is not a column of 'uk-electricity'. Did you
    mean 'share_pct'?` A sentence the data contradicts is reported the same
    way. So are an option the recipe does not read (`fromat=`), and a
    `theme:`, `mode:` or `audience:` that is not one of the choices.
  - `dstory draft sales.csv --markdown` writes `sales/story.md` and, in
    `sales/data/`, the tables its charts draw, with every figure the draft
    states already a `{=...}`, and builds it; `dstory build sales` builds it
    again after an edit. `Draft.to_markdown(path)` writes the same from
    Python. A story.md holds text and cookbook charts for now, so this draft
    leaves out the animated opener.
  - A CSV, TSV or JSON data file is read without pandas (`tables.read_rows`),
    with the separator, a decimal comma and the encoding handled as
    `dstory draft` handles them. `cookbook.recipe_options(name)` lists the
    options a recipe reads.
  - The project `dstory build` writes is an ordinary one (`data.json`, scene
    scripts, theme). `build()` returns `notes` (what was assumed about the
    data files) and `numbers` (each `{=...}`, its line and what it wrote). A
    folder that exists and is not a dstory project is not written into unless
    it is named with `--out`.
  - Gallery: https://dkedar7.github.io/dstory/markdown/ shows a 29-line
    story.md on UK electricity data next to the story it builds, what the
    file says after one cell of the data changes, and what `dstory build`
    answers to five mistakes (`scripts/build_markdown_example.py`; a test
    holds every answer on the page to what dstory says today).

- **`--vendor` files are fully offline, and say so** (#30, milestone 2).
  - The theme's web fonts are inlined too, with only the character sets the
    story's text uses: 70 to 250 KB for a story in English, by theme
    (editorial-noir, the default, 188 KB). Greek, Cyrillic
    or Vietnamese letters bring their own set. A variable font's weights
    share one file, which goes in once. Opened with every network request
    refused, a vendored story asks for nothing; it used to ask Google for its
    fonts. The side by side with Closeread says so: dstory's one file is now
    746 KB (warm-print's fonts are 246 KB of it) and, like Closeread's, asks
    the network for nothing.
  - `dstory draft --vendor`, `dstory bundle --vendor` and `dstory build
    --vendor` end with a verdict: "✓ Self-contained: works with no network.",
    or what still loads from where.
  - `BundleResult` has `offline` (nothing loaded, no file needed) and
    `remote_fonts`. The MCP tools' `self_contained` counts the fonts too and
    adds `remote_fonts` when they are not inlined.
  - A `--vendor` file records that it was asked to work offline. `dstory vet`
    fails one that still loads a chart library from a CDN, from the file
    alone, even where the reader's network would hide the problem. Fonts left
    on Google are a note. The vetter benchmark has the case
    (`vendor-download-failed`, blocked), and one for a story with no scenes
    (`no-scenes`, blocked, #130).

### Changed

- A story that names no source gets one note from `dstory vet`, not one per
  scene. A first `dstory draft` without `--source` used to end with a note
  asking for a citation in data.json, then "Scene scene-trend has no
  source_line", once for each chart. The note now says both at once and that
  `--source "..."` writes them, and `dstory draft` prints the command to run
  again with it. A story with a source still names each scene that lacks a
  source line.

- `dstory draft` says what is wrong with a table it cannot draft, in the
  terms of the file (#100): `sales.csv has column names (region, sales) and
  no rows.`, `sales.csv has one row. A story needs at least two values to
  compare.`, and `There is nothing to compare: sales is 5 in every row.` The
  first said "draft() got an empty DataFrame", the other two that there is
  "no numeric measure column", which sent the reader looking for a
  formatting problem. `dstory.draft()` and the MCP `draft_story` say the
  same of "the table".

### Fixed

- **Readings taken through the day made an empty page or a false headline**
  (#129). `dstory draft` dropped the time from timestamps, so the 12
  readings of one day became one date. A claim then added up a whole day
  against a single reading. With one series, the only scene failed the
  drafter's own check and an empty story was written. With two stores, the
  08:00 reading on May 1 was compared with the 19:00 reading on May 7 as
  "Airport doubled", though every day was the same.
  - Three whole days or more are now compared a day at a time, by each
    day's total (visits, kWh) or average (a temperature): "Visits held
    steady, a 0% change between May 1, 2026 and May 7, 2026". On a regular
    clock, a first or last day with fewer readings is left out as partial,
    and `explain()` says so.
  - With fewer days, each reading keeps its time: "Kwh fell 3.4% between
    00:00 on May 2, 2026 and 23:00 on May 2, 2026".
  - A day is now "On May 7, 2026" in the opener and the waffle, not "In May
    7, 2026".
  - If every scene ever fails the drafter's own checks, `draft` stops with
    the reasons and exits 1, and no page is written.

- **The vetter passed a story with no scenes** (#130). A title and a sources
  list were "safe to deliver": the browser check counted the page's own
  `<section>`s as scenes. The count now covers only the story's scenes, and
  "Renders correctly" fails a story whose data.json has none, in the static
  pass too. `dstory vet` marks that dimension ✗ even when the browser checks
  were skipped.

- **`--vendor` said nothing when a library could not be downloaded** (#131).
  The file kept the CDN reference, had no charts offline, and the command
  exited 0. Each download is now tried three times. If a chart library still
  fails, `dstory draft`, `bundle` and `build` name it ("✗ Not
  self-contained: the charts still load their libraries from
  cdn.jsdelivr.net...") and exit 1. `build(..., vendor=True)` warns, and
  `result.bundle.offline` is False. `dstory vet` fails the file (see above).
  `build()` also passes on "Hero image not found" and "Image file not found"
  as warnings; it used to keep them in `result.bundle.warnings` only.

- **The opener called a tied part "next"** (#127). With Gadget and Widget
  both at 140 units, the second frame said "In Q1 2024, Gadget made up 42% of
  the total" and "Widget was next, at 42%". Tied parts are now named
  together, as the waffle has done since #113: "Gadget and Widget made up the
  largest parts of the total: 42% each", then "Doohickey was next, at 15%".
  When every part ties, the frame says so; past three tied parts, it gives a
  count. Two shares that round alike are told apart ("33.4%", "33.2%"). The
  alt text follows, and the bump chart's skip line no longer says one part
  "leads in both" periods when there is a tie.

- **`dstory draft` added up salaries, so the biggest group "led"** (#123).
  With one row per person, `department, salary` was summed per department:
  "Support leads on salary" when Legal pays three times more, and vet passed.
  The same happened to `bill_length_mm` on the penguins data and
  `total_bill` on the tips data. Two changes:
  - Whenever rows are combined, the story says how: "Legal leads on average
    salary", "Support's total salary is 125% higher than Legal's", in the
    headline, steps, alt text and claims. A ranking of totals adds how many
    rows each adds up ("The totals add up 157 rows for Male and 87 for
    Female"), and `explain()` says what was done and how to change it.
  - Levels each row has are averaged, not summed: salary, wage, pay, fare,
    rating, grade, BMI, height, weight, mass, length, width, depth, mm, cm,
    kg, lb, duration, speed, pressure, humidity, elevation, latitude and
    longitude join price, age, score and rate. `--agg sum` or `--agg mean`
    (`agg=` in Python) chooses for yourself. Data with one row per category
    and period reads as before.

- **"The biggest change of any region" left out regions with no first-year
  figure** (#124). A region that opened in 2021 was dropped from the
  comparison without a word, and the panels said "Every region rose between
  2020 and 2024" over it. On World Bank GDP, "the biggest shift of any
  Country Name" covered 149 of 262. Now the superlative says whom it covers
  ("...the biggest percentage change of any region with a 2020 figure"), the
  commentary names who is left out ("East has no 2020 figure, so it is not
  compared", or "113 other Country Name values have no figure for 1960 or
  2025..."), and each panel is measured over its own years ("Every region
  rose. ... East starts in 2021."). The bump chart, which ranks only the
  series present every year, is skipped when a series with gaps would lead.

- **slope-chart pushed crowded labels off the bottom of the chart** (#125).
  Four countries that all start near zero (internet use) left "Nigeria 0.1"
  27 px below the chart, so `dstory draft` blocked its own story at every
  width. Labels are now kept between the chart's top and bottom: the lowest
  is pulled back up and the others move up in turn, still in the data's
  order. The vetter also words this case for what it is: a label that "sits
  27 px below its chart" because crowded labels were pushed past the edge,
  where a shorter name would not help, instead of "too long". Copy the
  recipe again with `dstory scene <project> <id> --from slope-chart --force`.

- **`dstory draft` took a month number for the measure** (#117). With
  `store, year, month, orders`, the month (1 to 12) was the first numeric
  column, so the story was "Total month held steady" and orders were left
  out. On WHO's monthly measles counts it said "Total month fell 87%". A
  date written in pieces is now one time axis: a year with a month (1 to 12,
  or "Jan"), a quarter (1 to 4, or "Q1"), a month and a day, or an ISO week
  becomes "Jan 2022", "Q1 2022", a day or a week, and `explain()` says so.
  The same file now drafts "Total orders rose 53% between Jan 2022 and Dec
  2025". A month number with no year is a month name; a week, quarter or day
  number with nothing to join is a label ("Week 3"), never a measure; and one
  beside a full date column is left out and named. A name counts only when
  it is just the piece ("fiscal_quarter", "month_of_year", "qtr"), so
  `days_late` or `months` stays a measure.

- **`dstory draft` dropped rows with a blank category in silence** (#118).
  Grouping by region left out every row with no region, and nothing said so:
  a file whose total fell 53% was drafted as "Total sales rose 22%", and NYC's
  crashes by borough, where the borough is often not recorded, rose 2.9%
  instead of falling 18%. Those rows are now their own category, "Not
  recorded", and `explain()` gives their count and share. When they add up
  the others (a total row with no label), they are left out as a total row,
  and `explain()` says that instead.

- **A CSV with a space after each comma could not be drafted** (#120).
  `year, region, sales` kept the spaces in its column names, and dstory's
  own vetter blocked the draft: `table columns ["year","region","sales"]
  differ from ["year"," region"," sales"]`. The text also had doubled spaces
  ("In 2024,  North"). Files are now read without the space after each
  separator, and `draft()` trims the spaces around column names and text
  cells of a DataFrame, saying so in `explain()`. The vetter compares a Data
  panel's column names without the spaces a page cannot show.

- **`line-reveal` read whole-number years as milliseconds** (#119). With
  `{"year": 2013}`, as `to_records()` writes a year column, the axis read
  ".013 .014 .015", and `"parse": "%Y"` changed nothing because it only read
  text. A number now goes through `parse` as text, and failing that a whole
  number from 1000 to 2999 is a year. `small-multiples` (with a `parse`) and
  `dot-timeline` had the same fault and read years the same way. Other
  numbers are read as before.

- **`build(scenes={"s1": "line-reveal"})` shipped a blank chart** (#108). The
  recipe's name was written to the scene file as its JavaScript, and the vet
  failed it as "line is not defined". A value that is just a recipe's name
  now writes that recipe with the scene's id filled in. Any other single
  word is refused before anything is written, with the closest recipe ("Did
  you mean 'line-reveal'?") and the list. JavaScript sources are written as
  before, byte for byte. The README's cookbook section shows it.

- **`dstory draft` ranked month names as categories** (#116). A column of
  "Jan", "Feb", "Mar", like the README's own quickstart table, was read as
  four labels: the bars ran Apr to Jan, so a year that rose every month was
  drawn falling ("Apr leads on Signups"), and every measure but the first was
  left out. Month names, short or full, are now a time axis: the quickstart
  says "Signups rose 240% between Jan and Apr", names the sharpest month and
  compares Churn. The months keep the file's order when it runs once round
  the year, so a fiscal year from April stays April to March; otherwise they
  go January to December, and `explain()` says which. Beside a year column
  they join it as one time axis (#117). Weekday names stay
  categories, but their bars keep the week's order instead of being ranked;
  the text still names the busiest day. A time column with too few periods
  for a line is drawn in time order too.
  - `line-reveal` and `small-multiples` draw an axis of labels: with
    `"parse": null`, x values that are not numbers ("Jan", "Week 1", "FY24")
    are placed in row order, and the axis shows as many as fit, counted back
    from the last. Markdown authoring sets it for such an axis.

- **`dstory draft` compared daily data one day against another** (#115).
  Six months of trendless daily orders came out as "Airport rose 152%
  between Mar 1, 2026 and Aug 31, 2026": two single days, mostly noise, and
  the slope chart drew only those two days. Daily rows are now compared a
  whole month at a time when they cover three whole months, or a whole week
  (Monday to Sunday, written "Mar 9–15, 2026") when they cover three whole
  weeks. Each period's value is its average per day ("Average daily orders
  fell 3.2% between Mar 2026 and Aug 2026"), so a 28-day February does not
  read as a fall. Months cut short at either end are left out and named in
  `explain()`; a log with no weekend rows keeps its months whole. A log with
  one row per order is added up per day first. A table with one row per day
  and store averages the days each store reports, and `explain()` names the
  missing days. Weekly rows, or fewer than three whole weeks of days, are
  compared as they are.
  - The vetter reads a day range after a month ("Mar 9–15") as a date, not
    as a number nothing accounts for.

- **The vetter passed a chart wider than the screen** (#112). A custom D3
  chart drawn at a fixed 900 px, the habit of most D3 examples, made the page
  scroll sideways on a phone, so a reader saw Jan to Mar and not the August
  bar the headline was about, and `dstory vet` said nothing: its label checks
  measure against the chart's own SVG. "Renders correctly" now fails, naming
  the scene, the viewport and how much is out of sight, when a chart runs past
  the screen's edge or is cut by its slide. A chart inside the author's own
  `overflow-x: auto` box is left alone, as are focus scenes and bleed
  backgrounds. A slide already fits an `<svg>` drawn straight into a simple
  scene. The vetter benchmark has the case (74 cases: 71 caught); no recipe,
  docs page or fresh draft trips it.

- **Ties were named as one row** (#113). With North and South both at 500,
  `dstory draft` wrote "North leads on sales" and "West has the lowest sales"
  beside bars of the same height, and the share scene said "No holds the
  largest share: 33%" then "Yes is next, at 33%". Tied rows are now named
  together ("North and South lead on sales", "East and West have the lowest
  sales, at 200 each"; past three, "4 region values tie for the lead"), a tie
  at the biggest or least change drops the superlative, and every tied bar is
  lit (`bar-steps` reads a list of labels in a step's `state`). Two shares that
  differ but would round alike are told apart ("33.4%", "33.2%"). The vetter
  notes a claim that names one row as first or last when another has the same
  value and the text neither names it nor says they tie.
- **The ranking scene compared rates in relative percent** (#111). "Spain is
  235% higher than Germany" for unemployment of 11.4 and 3.4, even with
  `--compare points`, and the vetter then noted dstory's own sentence. It now
  reads "Spain's unemployment rate is 8 points higher than Germany's", as a
  `pp` claim; `--compare percent` keeps the old wording.
- **The waffle legend printed cell counts as percentages** (#110). Two equal
  shares read 34% and 33%, 51.47 read "52%" under a "51.5%" headline, and 0.4
  read "0%". The legend now prints each real share, rounded as the prose is
  ("51.5%", "0.4%"); only the cells are apportioned to make 100, and two
  shares that differ never print the same.
- **"The biggest shift" ranked by percent over a chart drawn in units**
  (#106). On BLS data, Mining's 19 to 79 was "the biggest shift of any
  industry" over the shortest line on the chart. A count's superlative now
  says "the biggest percentage change", "changed least in percentage terms",
  and the dot chart sorts by percent change (`range-dots` has a new
  `"sort": "pct"`), with alt text to match. Shares and rates, compared in
  points, keep "the biggest shift".
- **Long names were cut beside charts with room for them** (#107). `range-dots`
  gave names a fixed 150 units on a desktop drawing; it now sizes the margin
  from the longest name, up to 40% of the width. `slope-chart`, `bump-chart`,
  `small-multiples` and `range-dots` measured names with an estimate 5% wider
  than the font even after it had loaded; they now use the measured width,
  and the slope and bump charts give names up to 35% of a desktop drawing
  (was 30%). When a scene already holds the current recipe, the vetter no
  longer tells you to copy it again.
- **Multiples the vetter did not read** (#85, #88). "grew x3" and "up x9", and
  "sextupled" to "decupled", were passed against a 6-fold claim. A falling verb
  before a multiple was ignored, so "fell 6-fold" passed a 6-fold rise and was
  refused for a real fall to a sixth; "a sixth (to a ninth) of its 2015 level"
  was not read at all. All are now read and checked, and the vetter benchmark
  has a case for each (73 cases: 70 caught).

- **`set_claim` wrote a share as "0.33%"** (#105). A share is worked out from
  0 to 1, so the template "Wind now makes {value}% of the power" became
  "0.33%", and the vetter then refused the sentence dstory had written. A
  `{value}` that a "%" follows is now written as the percentage ("33%"), as
  `{value:.0%}` already was. A template that cannot come out right is refused
  before anything is written, with the one to use: a ratio written as a
  percentage, or `{value:.0%}` on a value that is already in percent or
  points. The README and both docstrings say how to write a share.
- **`dstory draft` took 12 seconds on 110,000 rows** (#104). A year of daily
  sales for 300 stores now drafts in about a second. The search for gaps, the
  check for numbers stored as text and the slope scene each read the table
  once instead of a cell, a row or a store at a time. What the draft says is
  unchanged: 26 tables draft the same story as before.
- **`dstory draft` ranked a "Total" row as one of the categories** (#98). A
  report exported with its totals row was drafted as "Total leads on sales",
  with the total as the tallest bar beside its own parts; over time, the
  stack counted every region twice. A row that is the sum of the others is
  now left out, and the draft says so:
  `(left out) region 'Total': it is the sum of the other 4`. The arithmetic
  decides, within rounding. A row named Total that does not add up stays,
  with a note, and a row with any other name ("World") is left out only when
  it is the sum in at least three periods. In a wide table the trend still
  follows the Total column, and the charts that compare the columns leave it
  out.
- **The vetter measured a label on a bar or a circle against the chart's
  background** (#95). White text on a dark bar was reported at 1.00:1 and
  failed the story, where a reader sees 11.4:1; dark text on a dark bar
  passed. Each chart label is now measured against what is painted under it:
  the shapes drawn before it, with their opacity, blended over the
  background. The worst quarter of the label decides, so a name that
  overflows its bubble is caught, and a data point behind one letter is not.
  The message says which it was
  (`has contrast 1.53:1 against the bar it is drawn on`). No verdict on the
  30 stories in the docs changes other than the live demo's, where the
  labels it now names are the ones a reader cannot read. The benchmark gains
  a dark label on a dark bar, which passed before: 61 of 64 caught (95%).
- The vetter failed a Vizzu treemap (#94): a frame with both axes off and a
  `size` was reported as rectangles that "overdraw each other", where Vizzu
  tiles them. The morph showcase failed for this. A test now runs the vetter
  over every story in the docs, in a browser too; the live demo, bundled with
  0.5.1, is the one page that does not pass yet.
- **`small-multiples` wrote a panel's last value across its own line** (#102).
  The value sat 7 px above the last point, reaching left, which is where a
  line that falls into its last point runs. In the gallery's G7 inflation
  story four of seven figures were struck out at 1280 px, and on a phone
  "30.4" on Britain's gas panel could not be read; `dstory draft` wrote all
  of them and the vetter passed them. The recipe now measures its own line
  under the label: the value stays where it was when the line is clear of
  it, and otherwise goes just under the end of the line, or above the
  highest part of the line it covers when the zero rule or the series name
  is in the way. A project gets the fix by copying the recipe again:
  `dstory scene <project> <scene> --from small-multiples --force`.

## [0.17.0] - 2026-12-21

### Added

- **An assistant can author a story, not only draft one** (#21, milestone 2).
  `dstory mcp` gains six tools. `get_story` shows what is in a project: every
  scene with the recipe its chart came from, the claims, and each dataset's
  columns and first rows. `add_scene` adds a scene, its rows (in the call, or
  from a CSV, JSON, Parquet or Excel file under the server root) and, with
  `recipe`, the chart script from the cookbook, wired in. `update_scene`,
  `remove_scene`, `set_claim` and `set_meta` change the rest.
  - A request the schema refuses changes nothing and comes back as
    `{"ok": false, "errors": [{"field", "message", "got", ...}]}`. The field
    is named the way it is written in data.json
    (`scenes.scene-shift.config.start`), with the columns, recipes, scenes or
    themes there are to choose from and the nearest match.
  - A recipe given a dataset without the columns it reads is refused the same
    way, in place of a chart that draws nothing.
  - `set_claim` takes `compute`, a recipe for the number
    (`{"op": "pp", "after": {...}, "before": {...}}`). dstory works the value
    out, writes `{phrase}` or `{value}` into the sentence, and keeps the
    recipe as the claim's `from`, so the bundle and the vetter work it out
    again when the data changes. A column, a row or a dataset the data does
    not have is named in `errors`, and so is a `rank` dstory could not check.
    A number typed by hand goes in `value`, with `unit` ("ratio", "pct",
    "pp", or "none" for a level).
  - A change that makes the text contradict a claim is written and reported
    under `fidelity` by claim id. `bundle_story` then refuses the story, and
    `vet_story` fails it on that claim.
  - The tools write the same data.json and `scenes/<id>.js` an author edits by
    hand, and each is a plain function in `dstory.agent`. A script an
    assistant would overwrite is saved to `.dstory-backup/` first.
  - `dstory.cookbook` gains `recipe_columns(name)`, the columns a recipe
    reads and their default names, and `recipe_header(name)`.
  - A recorded session with the real server, twelve calls on two public CSV
    files with every answer and the story they built, is at
    [dkedar7.github.io/dstory/agent](https://dkedar7.github.io/dstory/agent/)
    (`docs/agent/`). A test replays it against the server.
- `bundle_story` returns a data.json the schema refuses as
  `{"bundled": false, "errors": [...]}`, field by field. It raised before.
- `get_screenshot` keeps one browser for the life of the server, in place of
  starting one for every picture: a screenshot of a scene took 4.4 s and takes
  3.1 s on the machine it was measured on.

- **Side by side with Closeread** (#74, milestone 3). `docs/compare/` builds
  one story twice from the same CSV, with the same three findings in the same
  words: as a Closeread 1.0.1 document rendered by Quarto 1.11.9, and with
  `dstory draft`. Both files are live on the page, next to what
  `scripts/build_compare.py` measured:
  - the author writes 63 lines (30 of them Python), or one command;
  - the build takes 19 s, or 17 s with dstory's browser checks included
    (timed one after the other; the page shows each run);
  - as one file it is 1,490 KB (`embed-resources: true`) or 472 KB
    (`--vendor`). With no network both draw all three charts. The Closeread
    file asks the network for nothing; dstory's asks for its web fonts;
  - on a 390 px phone the smallest chart label is about 6.4 px in the
    Closeread figures, which are pictures, and about 11 px in dstory's;
  - axe-core 4.14.1 finds no failures at desktop width in either file. On a
    phone it finds one in the Closeread file (the contrast of the text boxes
    over the figure) and none in dstory's;
  - of three errors typed into the prose, Quarto publishes all three. dstory
    stops two builds and writes the third with a note.

  The page also says what Closeread does that dstory does not: the story is a
  Markdown document, any chart library works, there are focus effects, and
  its one-file build fetches nothing. The Closeread document is in the
  repository (`docs/compare/closeread/britain-quit-coal.qmd`) and shown on
  the page, so anyone can check that it is a fair one. Live at
  [dkedar7.github.io/dstory/compare](https://dkedar7.github.io/dstory/compare/).
- `dstory draft` and `dstory bundle` say when the file they wrote needs the
  network. Without `--vendor` a story is one file whose charts load their
  libraries from a CDN, so opened with no network it shows the text and no
  charts, and nothing told the author. The command now ends with two lines:
  which hosts the charts load from, and the command that writes a file that
  works offline (`dstory bundle my-story --vendor`). In Python,
  `BundleResult.remote` lists the hosts (empty for a vendored file). Found
  by the side by side with Closeread.
- **`--vendor` inlines Vizzu and its WebAssembly** (#30, milestone 1). A
  story with a `kind: "vizzu"` scene, bundled with `--vendor` (or
  `vendor=True`), now draws and morphs that scene with no network. Until now
  the bundle said "Vizzu can't be inlined" and the scene showed its alt text
  offline.
  - The library is imported from a `data:` URL and told where its `.wasm` is
    with `Vizzu.options({wasmUrl})`, also a `data:` URL. Nothing is fetched
    when the story opens. The `.wasm` is the one for the exact version the
    CDN served for `vizzu@0.18`. About 615 KB more; a story with no Vizzu
    scene gets no Vizzu at all, as before.
  - `dstory draft --vendor`, `build(df, vendor=True)` and the MCP
    `draft_story(vendor=True)` keep the animated opener. They used to drop
    it for an offline build.
  - `dstory bundle` lists what it inlined (`d3@7, scrollama, motion@10,
    vizzu 0.18.0 (wasm)`), and `BundleResult.vendored` holds the same list.
  - Each library is downloaded once per process, not once per bundle.
  - If Vizzu cannot be downloaded, or the download is not what the rewrite
    needs, the bundle keeps the CDN loader and says so. It never writes half
    of the pair.
  - Checked with every network request refused in Chromium, Firefox 148 and
    WebKit 26.4: the opener drew and morphed in all three. The Chromium
    check runs in CI (`tests/test_offline_vizzu.py`, and four more
    combinations in `tests/test_e2e_matrix.py`).
  - Theme fonts still come from Google Fonts. Inlining them and a
    "self-contained" check are milestone 2.
  - Evidence: a ninth [live story](https://dkedar7.github.io/dstory/stories/),
    UK electricity generation by source (Our World in Data), one
    `dstory draft --vendor` command, 1,051 KB, with the animated opener.
    `python scripts/build_stories.py --only SLUG` rebuilds one story and
    keeps the others' recorded results.
- **Bring your own figure** (#77, milestone 1). A scene can show a picture
  you already have in place of a chart script: `"figure": fig` in `build()`
  takes a matplotlib `Figure` or `Axes` (so pandas and seaborn plots), a
  seaborn grid or a plotnine plot, and `"figure": "figures/trend.svg"` in
  data.json names an SVG, PNG, JPEG, GIF or WebP file. No JavaScript, and
  matplotlib does not become a dependency.
  - The figure is inlined in the single HTML file and restyled to the theme:
    labels stay text and take the story's font; black, white and grey become
    the theme's ink and card colour; colours from matplotlib's and seaborn's
    default cycles become the theme's colours in the same position. A colour
    the author chose is left alone, and a figure that uses more default
    colours than the theme has keeps them all, with a note from `bundle`.
  - A figure wider than a phone is drawn a second time, 4.2 inches wide, and
    the page shows that drawing under 560 px, so labels stay readable.
  - Escape hatches: `"restyle": false` (or `{"palette": false}`,
    `{"fonts": false}`, `{"ink": false}`); `{"src": fig, "narrow": phone_fig}`
    or `"narrow": False`; the project keeps each figure as saved in
    `figures/`, and the restyled copy exists only in `story.html`; a scene
    script can build on the figure with `window.STORY.figure(mount, scene)`.
  - `dstory scene SLUG ID --figure FILE [--narrow FILE]` copies a file in and
    adds the scene to data.json.
  - Works in every scene kind except `vizzu`, and in slide decks. With a
    `dataset` the scene keeps its data table, claims and receipts.
  - An SVG is cleaned before it is inlined: scripts, event handlers, embedded
    HTML, animation and anything that loads from another site are cut, and
    `bundle` lists what it cut. Its ids and stylesheet are scoped to the
    figure, so two figures never restyle each other or the page.
  - `dstory vet` checks a figure like any chart (it shows, fits, is readable
    and visible at three widths) and adds: a figure with no `alt` text and no
    data table fails; a figure file changed after the bundle fails; a figure
    the page never shows fails; text saved as outlines is noted; text too
    small on a phone is noted with the way out. A figure shown as drawn is
    contrast-checked against its own background.
  - `build()` warns when two scenes are given the same matplotlib figure (a
    second plot drawn onto the first, as a pandas `Series.plot()` does
    without `ax=`).
  - Live example: [dkedar7.github.io/dstory/figures](https://dkedar7.github.io/dstory/figures/),
    one script on Our World in Data's UK electricity series, with the figures
    as matplotlib drew them and the story in three themes.
  - The vetter benchmark has a fifth story (one with a figure) and 8 new
    cases: 4 blocked, 3 noted and 1 missed. Three of them need a browser to
    see: a scene script that never shows the figure (blocked), a wide figure
    with no drawing for phones (noted) and a figure kept as drawn with a
    line too pale to see (blocked). The miss is published: the vetter does
    not read numbers printed inside a figure. With one more case (a typo in
    a claim's scene id, then an edited headline: blocked) it stands at 58
    of 61 caught (95%).
  - Not yet: Altair and Plotly figures, a figure per step of a scrolly
    scene, and the restyle in `dstory preview` (it shows the figure as drawn).
- **Receipts: click a number, see where it comes from** (#76, milestone 1).
  The figure each claim with a `from` states ("31 points", "99.9%",
  "halved", "29-fold") is a small dotted link in the story. A click, or
  Enter, opens a panel with the sentence, the numbers and the rows they came
  from, the arithmetic, and the result recomputed in the reader's browser
  from the data inlined in the page. A button opens the scene's data table
  with those rows marked. Nothing is fetched and no library is added.
  - On by default, with nothing to configure, for everything `dstory draft`
    writes and any claim built with `claim_from()`. Covers `pct`, `pp`,
    `ratio`, `value` and `share` claims, in scroll mode.
  - Off with `"a11y": {"receipts": false}` on a scene or under `meta`, with
    `dstory bundle --no-receipts` / `dstory draft --no-receipts`, or
    `build(..., receipts=False)`.
  - A custom scene hands over its own element:
    `window.STORY.receipt?.(element, "claim-id")`. An operand may carry a
    `"label"` that names it in the panel.
  - The link sits on the stretch of text the vetter read: `dstory.receipts`
    finds it with the vetter's own readers, in the story's language. A
    number that only happens to equal a claim's value is not linked.
  - Keyboard and screen readers: the link is a button, the panel is a modal
    dialog named by its title, Escape closes it and focus returns to the
    link. On a phone the panel is a sheet at the bottom of the screen.
  - `dstory vet` opens every receipt in a browser at three widths: it must
    open, fit the screen, take the focus and recompute to the value the claim
    states. A figure data.json says is on the page, and the page does not
    show (a script changed the headline in the browser), fails the vet. That
    is a new case in the vetter benchmark, and it is blocked.
  - A story with a receipt is about 25 KB larger. A slide deck, and a story
    with no such claim, is byte for byte what it was.
- **Live stories on public data** (#74, milestone 2):
  [dkedar7.github.io/dstory/stories](https://dkedar7.github.io/dstory/stories/).
  Eight stories, each the output of one `dstory draft` command on a small
  public CSV (Our World in Data, Wikipedia): UK electricity, solar module
  prices, G7 inflation, births per woman, renewable electricity, the marathon
  record, CO2 per person and life expectancy. The page shows each story live
  in a frame (with a switch to a phone width) next to its command, its CSV,
  its file size, the time the draft took and its vet report. Nothing is
  edited by hand. `scripts/build_stories.py` rebuilds the page and refuses a
  story that does not vet clean in a browser; `tests/test_stories.py` runs
  every command again and fails when the output no longer matches the
  committed file. `scripts/fetch_story_data.py` downloads the data again.
- **The cookbook gallery is live.** Each recipe on
  [the gallery page](https://dkedar7.github.io/dstory/gallery/) is now the
  real story in a frame, not a screenshot: scroll it, hover the chart, tab
  into it. `tests/test_gallery.py` fails when a recipe changes and its page
  was not rebuilt.
- The docs home page has a section on `dstory draft`. It had none.

### Fixed

- **A Vizzu scene with nothing to draw built, passed the static vet and
  showed an empty box** (#101). A `kind: "vizzu"` scene with no `frames`, no
  `series` or no `dataset` is now refused by `build()`, `dstory bundle` and
  the MCP tools, with what to write in data.json and the dataset's own
  columns: `Scene 'scene-v' is kind 'vizzu' and has no frames. Add at least
  one, for example "frames": [{"headline": "<what it shows>", "config":
  {"channels": {"x": "month", "y": "value"}}}].` A scene drawn by a script of
  its own needs only the dataset. `dstory vet --no-browser` fails a file
  that was bundled before this check.
- **`dstory bundle` refused a data.json saved with a byte-order mark, and a
  file that was not UTF-8 got a codec error that named no file** (#96).
  Windows PowerShell 5.1 writes a mark with `Set-Content -Encoding utf8` and
  UTF-16 with `>`. data.json, scene scripts and stylesheets are now read as
  UTF-8 with or without a mark, or as UTF-16 with its mark, by `bundle`,
  `vet`, `scene`, `--theme` and the MCP tools, and bundle to the same bytes.
  Anything else is refused by name: `my-story\data.json is not saved as
  UTF-8 (byte 0xc9 at position 34). Save it as UTF-8 and run the command
  again.`
- **`dstory draft` refused a CSV saved by Excel as plain "CSV" or as
  "Unicode Text"** (#96). A data file in Windows-1252 or in UTF-16 is now
  read, and the command says so before the profile
  (`Read sales.csv as Windows-1252: it is not UTF-8. If names with accents
  look wrong, save the file as UTF-8.`); `draft_story` returns it in
  `read_as`. A file that is none of these is refused with what to do.
- **`dstory draft` wrote a story of wrong numbers from a file that is not
  comma-separated** (#97). A CSV with semicolons between fields and a comma
  in its numbers is what a spreadsheet exports in most of Europe. Its header
  was read as one column, `country;tonnes`; each row then had one field more
  than the header, pandas took the first as an index, and the story charted
  the digit after each decimal comma, vetted. `dstory draft`, and
  `draft_story`, `add_scene` and `update_scene` over MCP, now find the
  separator from the first lines (comma, semicolon, tab or vertical bar),
  read `14,3` as 14.3 and `1.234,5` as 1234.5, and say what they assumed: in
  the command's output before the profile, and as `read_as` in the MCP
  answer. A comma-separated file is read as before. A file whose rows have
  more fields than its header line is refused.
- **`dstory.draft()` read `14,3` in a table it was handed as 143.** A text
  column of numbers has its commas stripped as thousands separators. A comma
  that is not followed by exactly three digits cannot be one, so it is now
  read as a decimal mark, and `explain()` says so
  (`read as numbers, with a decimal comma ("14,3" is 14.3)`). A column where
  every comma can group thousands (`1,234`) is read as before. A table read
  with the wrong separator, one column named `country;tonnes`, is refused
  with the `pd.read_csv` call that reads it.
- **`bundle_story` and `draft_story` said `self_contained: true` for a file
  whose charts load from a CDN** (#92). The MCP tools repeated the bundle's
  narrow meaning of the word: no reference to a local file survived. They now
  say true only when the file also loads no script from the network, and
  return `remote` (the hosts it loads from), `vendored` (the libraries
  inlined) and, when the file needs the network, a `hint` naming
  `vendor=true`. `BundleResult.self_contained` in Python keeps its meaning,
  and `BundleResult.remote` is the list.
- The vetter no longer says a label "is shortened although it fits" when a
  recipe cut it to keep its gap (#93). The check asked only that the whole
  name not overlap the labels as drawn, while the recipes keep 6 px between
  two labels. On a bar chart of eight countries at a tablet width it
  reported "Germa…", where "Germany" would sit 5.6 px from "Brazil", and
  told the author to copy the recipe again, which changes nothing. It now
  asks what the recipes ask: with every name written out, the label clears
  the others by that gap and stays inside the drawing. The note was on one
  of the live stories.
- bar-steps gives a label the room a shorter neighbour leaves, in place of
  the same share for every label: on a phone "United…" is now "United S…".
  No label that was whole is cut.
- `dstory bundle` names the field of a `data.json` it refuses. A mistake
  made editing the file by hand was answered with the validation library's
  own text: the scene by its position (`scenes.0.kind`), Python type names
  and a link to the library's site. It now reads
  `scenes.scene-rank.kind: Input should be 'simple', 'scrolly', ... (found
  'sticky')`, the answer the MCP tools give, and a file that is not valid
  JSON is reported with its line and column. `dstory.bundle()` in Python
  raises what it raised before.
- The labels of the series a chart does not highlight can be read (#90).
  With a `highlight` set, slope-chart, range-dots, bump-chart and
  dot-timeline faded those labels with opacity. As a reader sees them that
  was 1.3:1 to 4.0:1 against the chart card, where text this size needs
  4.5:1, and six of the nine gallery stories carried it. Now only the lines
  and dots of the other series are muted. Their labels are `--ink-soft` at
  full opacity in normal weight, and the highlighted series keeps the accent
  and the heavier weight. Measured in all eight themes, the lowest label is
  4.7:1. A project drafted before this release keeps its old scene files:
  `dstory vet` names the label and the command that copies the recipe again.
- `dstory vet` measures a faded chart label as the reader sees it (#90). The
  chart contrast check read a label's colour as if it were opaque, and
  skipped anything under half opacity, so it passed every label above. It
  now blends the colour with the chart card by the label's effective opacity
  (its own, its `fill-opacity` and that of every group it sits in), once the
  chart's entrance animations have finished:
  `the chart label "Gas  39.3" is drawn at 55% opacity, so a reader sees it
  at 2.80:1 against the chart background, and 5 more labels in this chart
  like it`. Under 3:1 in a scene a cookbook recipe draws, it fails the
  story. From 3:1 to 4.5:1 it is a note, as it is for an opaque label. In a
  scene written by hand it is always a note, because such a scene may fade a
  label on purpose. Text set on a bar, and text whose colour fails with no
  fading at all, are left to the check that was already there. Two cases
  join the vetter benchmark (an old copy of slope-chart, and an annotation
  added at 30% opacity; both blocked): 60 of 63 caught (95%).
- The small text of a story can be read in every theme. The byline, the
  scroll cue, the source line under a chart and the credits were set in
  `--ink-faint`, which is under the 4.5:1 that WCAG asks of text in seven of
  the eight bundled themes (2.4:1 in playful-pastel). They are now set in
  `--ink-soft`, which is 6.9:1 or better in all eight. An axe-core audit, run
  for the side by side with Closeread, found it; the vetter's own sample of
  page text covers the first paragraph, heading and commentary, and none of
  these (#91).
- A claim whose `scene` names no scene is no longer passed over in silence
  (#89). A typo there (`scene-sales` for `scene-saels`) left the scene
  checked against nothing, and the only note told the author to "register a
  claim" they had already registered. `dstory bundle`, `dstory vet` and
  `build()` now name the claim and the scene it probably means:
  `claim 'c' names scene 'scene-sales', which is not a scene in data.json
  (did you mean 'scene-saels'?)`. The story still builds, so an old project
  with a stale claim keeps working. A claim with a `from` recipe and no
  dataset of its own already stopped the build in this case; its message
  said "names dataset None" and now names the scene too.
- A deck opened with no network no longer starts a Vizzu scene on an empty
  slide (#30). When Vizzu is not in the file, the scene's description now
  stands in from its first frame, in decks and in scroll stories, and
  "(The animated chart needs an internet connection.)" is added once the
  runtime has given up on the library. The description used to appear only
  after a 4 second wait, so the scene's first slide was blank.
- A Vizzu scene with many periods no longer runs its axis labels into each
  other on a phone (#86). Vizzu writes a label under every category and
  turns them when they are tight; thirteen years in a 390 px screen still
  collided. The runtime now skips a label that would touch the one before
  it, so the axis reads 2000, 2004, 2008 and so on. Where there is room,
  every label is drawn, as before. The labels are measured as Vizzu draws
  them, so a scene `style` that makes them smaller or steeper gets more of
  them. The scene's mount records the count as `data-axis-labels="7/13"`.
- The drafted opener's value axis is titled as its headline is worded
  ("terawatt hours"), not with the raw column name (`terawatt_hours`) (#86).
  A column that is already words keeps the plain channel, so its `data.json`
  is unchanged.
- The drafted opener's description keeps an acronym's capitals: a column
  named `TWh` was described as "total twh" (#86).
- A category that starts at exactly zero is said to start there ("Solar
  started from zero in 2000."), not to have "turned positive" (#86). A real
  change of sign is still worded as one.
- A Vizzu scene whose `series` names a column its dataset does not have (a
  typo: `valeu` for `value`) is refused at build time, with the column named
  and the nearest one suggested (#84). It used to bundle with no warning and
  show an empty chart frame. A series no frame draws, and a scene drawn by
  the project's own script, get a warning instead, so nothing that paints
  today stops building.
- The vetter names that column too, from the data, at every width. At 390 px
  Vizzu's empty frame (a legend and axis labels) held enough ink to pass the
  paint check, so a phone could show a blank chart with no report. Its
  "did not paint" message for a Vizzu scene no longer points at
  `scene.config`, which such scenes do not have.
- A cookbook scene whose config names a column the dataset lacks
  (`"y": "rent"` where the data has `rents`) gets a warning from
  `dstory bundle`, with the nearest column name.
- The docs home page no longer scrolls sideways on a phone: a call signature
  in the Python API table was kept on one line, 493 px wide on a 390 px screen.
- The bundled `dist/story.html` is the same bytes on every system. On
  Windows it was written with CRLF line ends, about 2.5% larger than the
  same story built on Linux or macOS, so the size `dstory bundle` reported
  depended on where it ran.

## [0.16.1] - 2026-12-15

### Fixed

- The number check reads numbers the way the story's language writes them
  (#82). It used to read every number the English way, so in a German or
  French story a wrong "7,7" (the data says 77) passed in silence, because it
  was read as two sevens, and a correct "38.000" was reported, because it was
  read as 38. Now `meta.lang` decides: where a language writes a decimal
  comma, "7,7" is 7.7 and "38.000", "38 000" or "38'000" is 38,000. The
  note quotes the number as the reader sees it. `de-CH`, `es-MX` and the
  other regions that write a decimal point are read that way. The check also
  knows dates written with dots ("15.12.2024", "3. Oktober") and, for German,
  French, Spanish, Italian, Dutch and Portuguese, month names, scale words
  ("3,2 Millionen", "12 mil"), hedges ("rund", "environ"), percent words and
  spans of time ("in 24 Jahren"). `plain_numbers` entries are read the same
  way. English stories are read as before, with one addition: a thin or
  no-break space or an apostrophe between groups ("38 000", "38'000") is
  read as a thousands mark in every language.
- `dstory draft` never rounds a fall up to 100%. A price that fell 99.91%
  was written as "fell 100%", which says nothing is left; it now reads "fell
  99.9%". `compute_claim` phrases ("decreased by 99.9%") follow the same rule.
  Found by drafting real solar-price data for the gallery (#74).
- `dstory draft` no longer calls a rate a share. Inflation in seven countries
  was drafted as "Japan share rose 2.2 points"; it now reads "Japan inflation
  rose 2.2 points". A measure is called a share when its parts sum to 100 or
  its column says so (`share_pct`).
- The number check no longer takes a measure for a column of years. A
  population of 1,438 million sits in the range of years, so the check read
  the column as dates and reported the chart's own period ("1950 (the data
  runs 1423 to 1438)") in a story `dstory draft` had just written. A column
  is dates when its name says so (year, date, period, and now Jahr, année,
  año, anno, jaar) or when it holds three or more years no more than 25
  apart; a column named for a year ("2023") never is.
- Small multiples keep their text size in slides mode on a phone. Seven
  panels on a 390 px screen are four rows, taller than the slide's chart
  card, so the chart was shrunk to fit and its labels printed 6.7 px tall:
  `dstory draft --mode slides` wrote a story that failed its own vet. The
  `small-multiples` recipe now draws rows short enough to fit the card. To
  get it in an existing project: `dstory scene <project> <scene> --from
  small-multiples --force`.
- The hero's "Scroll" cue sits in the bottom corner of the hero. It was
  placed against the text block, so a story with a title and no deck, author
  or date had the cue printed over the last line of its title. Stories with
  a byline were spared by luck: the cue landed in the gap above it.
- A source written as a plain string no longer stops the build with a bare
  pydantic error (#83). `"sources": ["IEA World Energy Outlook 2024"]` is
  read as `{"name": ...}`, and a bare web address becomes the name and the
  link. The README now shows the full shape once, and the vetter's "no
  sources" note gives an example.

## [0.16.0] - 2026-12-14

### Added

- A closed-world number check (#75, milestone 1). In a story with claims,
  every number a reader sees (headline, commentary, steps, annotation, alt
  text, title, deck) must be accounted for by a claim tied to its scene, by a
  value in the scene's dataset (a cell, a total, a mean or median, a row's
  share, a count of rows or categories, a stretch of time the data covers), or
  by the author. Dates, list and section numbers and names with a number in
  them are left alone. Whatever is left is listed in one note from `bundle`,
  `build()` and `vet`, so a wording the drift check does not know no longer
  passes in silence: "it goes from 2.9 to 18.7" over data that ends at 8.7, a
  title that says "quadrupled" over a claim that says tripled, "between 1990
  and 2024" over data that starts in 2000, "all 9 countries" over 7 rows. It
  is a note, never a failure, so nothing that builds today stops building.
- `plain_numbers`, the escape hatch for that check: a scene key, and
  `meta.vet.plain_numbers` for the whole story. List a phrase
  (`"Microsoft 365"`) or a bare number (`230`) that is not a statistic.
- `from dstory.vet import unaccounted_numbers`: `unaccounted_numbers(story)`
  returns what the check found, as
  `[(where, [what it says, ...]), ...]`.
- A public vetter benchmark, the first part of the evidence gallery (#74).
  `scripts/build_evidence.py` drafts four stories from public data (Our World
  in Data), plants one error at a time in a copy (a flipped direction, a
  swapped digit, a wrong multiple, a data row changed after the prose was
  written, a placeholder left in, script in `meta.lang`, a label that runs off
  the chart, text too small on a phone), builds and vets each one, and writes
  `docs/evidence/`: a table of every error, what changed, and what dstory said.
  Each case is blocked, noted or missed, and the misses are listed at the top
  of the page. `tests/test_evidence.py` re-runs the cases and fails when a
  verdict no longer matches the page, or when a case that was caught becomes a
  miss.

### Changed

- `dstory draft` marks its own "the 11 largest of 15 values" chart notes with
  `plain_numbers`, so a trimmed chart passes the number check with no note.
- The docs demo story lists "Microsoft 365" under `plain_numbers`.

### Fixed

- A story with a date and no author (what `dstory draft` writes) no longer
  shows a stray "·" in its hero byline and in the credits line. The dot now
  appears only between an author and a date, and the credits line is hidden
  when the story has neither. Found by the nightly dogfood run. `dstory
  bundle` brings an untouched `story.js` / `story.css` up to date as usual.
- `dstory scene` no longer replaces an existing scene file in silence (#81).
  When `scenes/SCENE_ID.js` is already there and differs from what the command
  would write (you edited it, or it is another recipe), the command stops,
  changes nothing, and prints the command to run. `--force` replaces the file
  after saving your copy to `.dstory-backup/scenes/`. An untouched blank stub
  is still replaced freely, and writing the same recipe again is a no-op.
  The vetter's "copy the recipe again" hints now give the full command with
  the scene id, the recipe name and `--force`, and say where the old file
  goes. `write_scene()` in Python still replaces, as documented, and gains
  `backup=True`.

## [0.15.16] - 2026-12-13

### Fixed

- A claim that states a level is checked against its own text (#73).
  `dstory draft` writes "West has the lowest revenue, at 300." with value 300;
  editing the text to "at 3,000" used to bundle and vet PASS. Now a claim
  whose `from` op is `value` must state its value in its text, read as
  writers write it ("4,214", "4.2K", "$4.2M" for a value kept in millions,
  "12%" for 0.12, a tenth either way after "about"), or the build stops.
- A level or a share is no longer read as a ratio (#73). A lowest bar of 300
  made "300-fold" pass the drift check, and a level of 2 let "doubled"
  through; the vetter's own message listed the level as "ratio 300.00".
- A share claim may give its value as a fraction (0.525) or a percent (52.5);
  the `from` check used to fail 52.5 as "5250.0%".

## [0.15.15] - 2026-12-12

### Fixed

- The drift check reads three more ways of stating a change (#72). Against a
  claim that coal fell 50%, "fell ninety percent", "fell to a tenth of its
  2015 level" and "is now 10% of its 2015 level" all used to pass vet; so did
  "grew to three times its 2015 level", "is three times what it was", "is now
  triple its 2015 level" and "rose to double its 2015 level" against an 8.8x
  claim. Spelled-out percents and points are now read like digits; "a tenth /
  a third / two-thirds / half of its ... level" and "N% of its ... level" are
  read as ratios; and every "N times / double / triple its level" or "what it
  was" shares the "N times" window. A change against an earlier level that
  vet cannot size ("a fraction of its 2015 level") is noted as unchecked. A
  bare share ("12% of users") is still left alone.

## [0.15.14] - 2026-12-11

### Fixed

- A scene with no claim of its own is no longer silently unchecked (#71).
  "Median rent tripled, then fell 40%" over a dataset that rose 13% vetted
  PASS with no note, because the drift check read only scenes a claim names
  with `scene`. Now `dstory bundle` and `dstory vet` name every scene that
  states a change ("tripled", "fell 40%", "up 2 points", "+13%") with no
  claim tied to it, so you know it went unchecked, and say how to register
  one. It is a note, not a failure, so hand-written stories still build. A
  claim with no `scene` gets a hint too: it ties no prose to the data. The
  README's first claim example now passes `scene`.
- The vetter's hint for a recipe chart drawn too small names the right
  version (0.15.13).

## [0.15.13] - 2026-12-10

### Fixed

- The drift check reads the words newsrooms use for big moves (#70).
  "Churn plummeted 30%" against a claim that churn rose 30% used to pass vet,
  as did "soared", "surged", "crashed", "slashed", "30% higher", "30% fewer",
  "+30%" and "-30%". Each is now checked for its direction and its size, like
  "rose" and "fell". So are "2 points lower" and "+2 pp", and "doubling" and
  "tripling" are read like "doubled" and "tripled". A percent after a verb
  the vetter has no direction for ("zoomed 30%") is noted.
- Cookbook charts stay readable on a phone (#68). Every recipe drew into a
  fixed 720-unit viewBox, so on a 390 px screen its 11 px labels came out at
  about 4 px. Recipes now draw at the width the reader sees: unchanged on a
  desktop, and on a phone their text stays at about 11 px. Narrow layouts
  adapt: the slope and bump charts print names once, on the right; waffle
  puts its legend under the grid; small multiples use fewer panels per row;
  the beeswarm grows taller and wraps its legend; range-dots sizes its label
  margin; and axes use fewer ticks. The `dstory init` starter scenes do the
  same. `dstory vet` fails a recipe chart whose text is drawn under 8 px tall
  (a note for custom charts), with a hint to copy the recipe again.
- `dot-timeline` shows each event's own date (#69). Eight launches in one year
  all read "2024": the axis now follows the span ("2024 · April · July"), and
  each date shows at the data's resolution ("Jan 10", "Jun 2007", "2015").
  Labels stack in lanes so none overlaps another or runs off the chart; a
  label wider than the chart is shortened and keeps its full text in a
  tooltip. An explicit `tick_format` is still used, and neighbouring axis
  ticks never repeat a label. `dstory vet` fails a recipe chart whose axis
  prints the same label on neighbouring ticks (a note for custom charts).

## [0.15.12] - 2026-12-08

### Fixed

- `draft()` compares a rate or percent in percentage points even when it does
  not sum to 100 (#67): `unemployment_rate` 4.0 -> 6.0 now reads "rose 2
  points", not "rose 50%". A measure counts as a rate when its name says so
  (`rate`, `pct`, `percent`, `share`, but not `per`) and its values lie within
  ±100; fractions (0..1) are scaled. New `compare="auto"|"points"|"percent"`
  option (`dstory draft --compare`) overrides the choice, and `explain()` says
  why. `dstory vet` notes a hand-written percent claim on a column named like
  a rate.
- `line-reveal` no longer prints values below 1 with an SI milli prefix (#66):
  a $0.22 price read "220m". Without `config.format` it now prints plain
  decimals below 1,000 ("0.22") and compact numbers above ("4.2M", "1.5B").
  The `dstory init` starter scene does the same for dollars. `dstory vet`
  fails a recipe chart that prints a number like "220m" (a note for custom
  charts).

## [0.15.11] - 2026-12-07

### Fixed

- `slope-chart` and `bump-chart` no longer shorten a name that fits (#64): in
  0.15.10 the longest label of every chart was cut ("Renewabl…") even with
  room to spare, because the fit budget was a few units narrower than the
  margin built for it. When the reader's font renders wider than the one
  measured, the chart now widens on that side (up to its cap) before it
  shortens a name, and `slope-chart`, `bump-chart` and `small-multiples`
  refit their labels whenever a web font loads or a label changes size
  (0.15.10 could skip the refit when the font arrived late). `dstory vet` notes a label shortened although its full
  text fits, with a hint to copy the recipe again.
- `compute_claim(style="percent")` and `derive_claim_text(style="percent")`
  write "increased by N%" for multiples too (#65): a 2.9× change read
  "tripled" whatever the style. The default wording is unchanged.

## [0.15.10] - 2026-12-06

### Fixed

- `draft()` no longer writes "Profit rose 140%, the biggest shift" for a series
  that went below zero between its endpoints (#59). It describes the crossing
  ("Profit turned negative in 2018 and recovered to 12 by 2024"), the trend
  scene follows that series so the loss is drawn, and the slope scene never
  ranks it. `dstory vet` notes a `from`-backed percent claim whose series
  crossed zero between its two points.
- `bump-chart`, `slope-chart` and `small-multiples` fit long category names
  (#60): margins are sized from the measured labels, and a name still too long
  ends in "…" with the full name in a `<title>`. A drafted story with "Utility-
  scale solar photovoltaics" no longer blocks itself. The vet message for a
  cut-off label now says the label is too long, instead of pointing at the
  y axis.
- `range-dots` no longer prints a falling row's value over its row label when
  the row ends at the axis minimum ("Dayt10n", #61). `dstory vet` fails a
  recipe chart whose labels print over each other (a note for custom charts).
- `small-multiples` draws each panel's rule at zero, not at the bottom of the
  scale, so negative values read as negative (#62). With negatives, the draft
  says where zero is and which panels go below it instead of "heights compare
  directly".
- Brand colors are validated (#63): a malformed hex or unknown word is an
  error naming the token. A palette shorter than 7 is filled from the
  `extends` base with a warning, and `theme.css` always defines `--cat-1..7`.
  Before, the 4th category of a 3-color brand was drawn black, invisible on a
  dark theme. `dstory vet` fails a recipe scene with more categories than the
  bundled theme defines colors.

Projects that copied these recipes earlier keep their copies: re-copy with
`dstory scene <project> <scene> --from <recipe>`; `dstory vet` flags the
affected charts.

## [0.15.9] - 2026-12-02

### Fixed

- `line-reveal` drew its y axis from 0 to the maximum, so negative values ran
  off the bottom of the chart: `dstory draft` on net income that turned
  negative showed no negative (#55). The axis now covers every value and 0,
  with a zero line when the data crosses it. Projects that copied the recipe
  before keep the old copy: `dstory vet` now fails it, and `dstory scene
  --from line-reveal` writes the new one.
- `dstory vet` fails a chart whose line, area or direct label runs well
  outside its own SVG (#55). A cut-off dot or bar is a note, since it can be
  decoration.
- The `brutalist` theme drew chart lines and labels in #FFFF00 on a white card
  (1.07:1), and `playful-pastel`'s palette and accent were under 3:1 (#56).
  Brutalist's accent is now #0000FF and its palette drops the neon yellow,
  cyan, green and orange for darker pure hues. Playful-pastel uses the 600
  shades of the same hues. Warm-print's tan is darker. Every bundled theme's
  accent now reaches 4.5:1 and every palette colour 3:1 against its chart card.
- `dstory vet` checks chart text and data lines inside SVG against the chart's
  background, not just page text (#56): under 3:1 fails, small text under
  4.5:1 is a note. Marks in `--ink-faint` or `--rule` (deliberate context)
  and faded marks are skipped.

## [0.15.8] - 2026-12-01

### Fixed

- In scroll mode, a click or tap on **▶ Listen** or the **Data** summary of a
  `scrolly`, `vizzu` or `pinned` scene did nothing: the row sat inside the
  scene, under its sticky chart, and only the keyboard reached it (#54). The
  row now sits just after those scenes. Re-run `dstory bundle` to pick it up.
  `simple` scenes and slides mode are unchanged.
- `dstory vet` clicks every Listen and Data control with a real mouse at its
  on-screen position and fails the story when the click lands elsewhere (#54).

## [0.15.7] - 2026-11-30

### Fixed

- `compute_claim(kind="pp")` writes "held steady, a 0-point change" when a
  percentage-point change rounds to 0, as the ratio and percent paths and
  `draft()` already did (#53). It used to write "rose 0 percentage points", or
  "fell 0" for -0.02.
- The claim drift check fails a direction verb on a 0-point change ("rose 0
  points") in a pp claim's text or in scene prose (#53), and reads a
  hyphenated "N-point" in claim text. For percents, "increased by 0.0%" (what
  `style="percent"` still writes) gets a note, not a failure.

## [0.15.6] - 2026-11-29

### Fixed

- The `waffle`, `bump-chart` and `beeswarm` recipes no longer give the 8th
  category the 1st one's color (#52). With Coal 22% and Biomass 4% in an
  8-source waffle, the grid showed one 26-cell blue block. Past the palette's
  7 colors, the waffle keeps the 7 largest categories and folds the rest into
  a grey "Other"; the beeswarm does the same for groups; the bump chart, when
  no `highlight` is set, colors the 7 best-ranked lines in the last period and
  draws the rest thin and grey, each still labeled. Each recipe warns in the
  console and documents the limit in its header.
- `dstory vet` fails a scene copied from an older one of these recipes when its
  data has more than 7 categories, naming the pairs that share a color and the
  `dstory scene ... --from` command that re-copies the recipe (#52). The new
  `vet.check_palette_reuse(html, data)` runs without a browser.

## [0.15.5] - 2026-11-28

### Fixed

- The claim drift check reads "by a factor of N" and "multiplied by N" (#50).
  "Sales rose by a factor of ten" over a 1.9x rise used to pass.
- "N-fold", "Nx" and "N times" for N from 2 to 5 use the windows of
  "doubled".."quintupled" (#50), so "rose twofold" at 1.6 fails as "doubled"
  does. From 5.5x up, N is still what the ratio rounds to. A new
  `vet.ratio_window(n)` is the one table every ratio wording goes through.
- A hedge before a ratio wording counts (#51), as it already did for percents.
  "Nearly / almost doubled" fits a ratio up to 10% short of doubled's window,
  "more than / over" one above it, and "about / roughly" either side. The true
  "nearly doubled" at 1.9 no longer blocks the build, and "nearly doubled" at
  2.3 still does. True but weak wording ("more than doubled" at 4.8) is a
  note. The error quotes the whole phrase, hedge included.

## [0.15.4] - 2026-11-27

### Fixed

- The claim drift check now reads the common ways of stating a change that it
  used to miss (#49): "cut in half", fractions ("fell by a third", "rose by a
  quarter", "down two-thirds", "three-quarters"), "per cent" and "pct",
  one-word "tenfold" / "threefold", and "twice as many". A headline that says
  "cut in half" over a 20% fall now stops `dstory bundle` and fails
  `dstory vet`.
- A claim's own `text` is held to the same phrases as scene prose: one parser
  reads both, so "fell by half", "three times higher" or "ten-fold" in a
  claim that contradicts its value now blocks the build too.

## [0.15.3] - 2026-11-26

### Fixed

- In scroll mode a `simple` scene now fills its column (56rem, or its
  `width`) whatever its headline (#48). It used to shrink to fit its text, so
  a short headline like "Sales rose" got a 300 px chart with 6 px labels on a
  1440 px screen, and charts changed width from scene to scene. Scrolly
  scenes get the same fix. Re-run `dstory bundle` to pick it up.
- `dstory vet` fails a scroll-mode scene that is narrower than 3/4 of its
  column, so bundles made by 0.15.2 or older are caught.

## [0.15.2] - 2026-11-25

### Security

- `dstory bundle` no longer inlines any file that `meta.hero_image` names
  (#47). A `data.json` could point it at `../../.aws/credentials` or an
  absolute path, and the file shipped base64-encoded inside the story.
  `hero_image` is now inlined only from inside the project, and only when it
  is an image; otherwise it is dropped with a warning.
- Local files that `index.html` inlines must match their tag: `.css` for a
  stylesheet, `.js` for a script, an image for `<img>`. Under `dstory mcp`,
  none may come from outside `--root`. From the CLI, an asset outside the
  project is still inlined, with a deprecation warning.
- `dstory vet` fails a bundle whose `hero_image` or `<img>` carries a data
  URI that is not an image, which catches stories bundled by 0.15.1 or older.

## [0.15.1] - 2026-11-24

### Fixed
- `dstory vet --data data.json` now checks that the file it vets carries that
  data (#45). Every check read `data.json`, but readers see the copy inlined
  in story.html, so a stale bundle (data.json edited, `dstory bundle` not
  re-run), or `--data` from another story, got "safe to deliver". Data
  fidelity now compares the inlined datasets, scenes and claims with
  `data.json` and names the first difference: "Dataset 'rev' in story.html
  differs from data.json (row 1, value: 100 in story.html vs 900 in
  data.json). The bundle is stale ...: re-run `dstory bundle`."
- `to_records()` writes null for `pd.NA` from pandas' nullable dtypes
  (`Int64`, `Float64`, `string`, `boolean`, as from `convert_dtypes()` or
  `read_csv(dtype_backend="numpy_nullable")`) and for NaN in numpy float32
  columns (#46). `build()` crashed with `PydanticSerializationError` before.

## [0.15.0] - 2026-11-23

### Security
- Story data can no longer run script in the reader's browser (#44).
  `meta.lang` went into `<html lang="...">` unescaped, and `extra_css` could
  close its own `<style>` block, so a data.json written by someone else (a
  teammate, an AI agent, a scraped config) could inject a `<script>`, and
  `dstory vet` still said "safe to deliver". `meta.lang` is now
  attribute-escaped, with a warning when it is not a language tag. "</style"
  in any inlined CSS is neutralised, with a warning for `extra_css`. A source
  `url` that is not http(s), mailto or relative (`javascript:`, `data:`) is
  shown as plain text. The vetter fails each of these, and any markup between
  `<html>` and `<head>`.

### Added
- A mistyped scene or step key is no longer dropped without a word (#34).
  `build()` (as a UserWarning) and `dstory bundle` warn once per unknown key
  that looks like a field, with a did-you-mean: `headine` -> `headline`,
  `alt_text` -> `alt`, `source` -> `source_line`, a step's `text` ->
  `commentary`. Keys that resemble no field stay silent, since custom
  renderers may read their own.

### Changed
- `compute_claim()` now writes claims the way `dstory draft` does (#39). A
  change of 5.5x or more reads "rose 12-fold" instead of "increased by
  1100.0%", and a change that rounds to 0.0% reads "held steady, a 0% change"
  instead of "increased by 0.0%". Both forms pass the vetter. Pass
  `style="percent"` (also on `derive_claim_text`) to keep the old wording.

### Fixed
- The CLI no longer drops text in square brackets. Without Playwright,
  `dstory vet` and `dstory draft` told you to run `pip install "dstory"`
  because the console read `[vet]` as styling; it now says
  `pip install "dstory[vet]"`. Vet issues, notes, bundle warnings and output
  paths are printed as written.
- A numeric claim with no `from` (hand-written, or drafted before 0.14.3)
  now gets a note from `dstory vet` and a warning from `dstory bundle` naming
  it: edits to data.json are not checked against it. It still builds; re-run
  `dstory draft` or add `from` to tie it to the data.
- The docs site now deploys from the latest release tag instead of main, so it
  no longer documents features PyPI does not have yet (#32).

## [0.14.6] - 2026-11-22

### Fixed
- A percent change or ratio from a negative base no longer flips the story
  (#42). `compute_pct_change(after=-300, before=-100)` returned +200, so
  `compute_claim()` wrote "Net income tripled" under a loss that tripled, and
  the vetter passed it. `compute_pct_change()` and `compute_ratio()` now raise
  `ValueError` for a negative base, as they already did for zero, and as
  `dstory draft` already refused one. `compute_claim()` raises for a change
  across zero (100 to -50, "-150%") instead of writing a claim the vetter
  blocks. The vetter fails a claim whose `from` has a negative base, and its
  sign-change message now mentions "turned positive" too.
- `to_records()` and `to_long()` write a date column (every value midnight,
  no timezone) as "2024-01-01", not "2024-01-01T00:00:00" (#43), and `NaT`
  as null instead of "NaT". The line-reveal, dot-timeline and small-multiples
  recipes also read "2024-01-01T00:00:00", so data written by older versions
  still draws. When a recipe drops every row, it now says how many rows it
  had, which format it expected and a sample row, instead of "empty dataset".

## [0.14.5] - 2026-11-21

### Fixed
- One long word no longer squeezes a chart to a sliver (#41). In scrolly and
  Vizzu scenes, a German compound ("Photovoltaikfreiflächenanlagen...") or a
  URL in a step or frame headline widened the text column until the chart was
  54 px wide at 768 px, and the page scrolled sideways. The two columns now
  keep their halves (`minmax(0, 1fr)`, also in slides mode and on phones), and
  headings, steps and prose break a word only when it can't fit. When custom
  CSS still crowds a chart, `dstory vet` names the long word in that scene's
  text instead of pointing at the data.

## [0.14.4] - 2026-11-20

### Fixed
- A drafted bar chart of more than 12 rows no longer names the wrong row as
  lowest (#40). `dstory draft` kept only the 12 largest, then wrote "X ranks
  last" and "X has the lowest ..." about the 12th, and the vetter passed it.
  The text now ranks every row, the chart keeps the 11 largest plus the true
  lowest, and both the step and the alt text tell the reader the chart is a
  subset. The "lowest" statement is a claim (`c-rank-low`) whose `from`
  ranking is rechecked by bundle and vet, so an edit to data.json that moves
  the bottom fails. A gap of 5.5x or more now reads "CA's population is
  67-fold that of WY" instead of "6624% higher".

## [0.14.3] - 2026-11-19

### Fixed
- Claims can no longer go stale when the data changes (#38). Edit a drafted
  story's data.json as the README says, and a headline like "Coal share fell
  24 points, the biggest shift of any source" used to ship next to a chart
  showing a 2-point fall. Every claim `dstory draft` writes now records where
  its number comes from (`"from"`: dataset rows, the operation, and any
  "biggest" / "largest" / "least" ranking). `dstory bundle` (ClaimDriftError)
  and `dstory vet` (Data fidelity) recompute it and fail on a mismatch, naming
  the claim with the old and new numbers. Hand-written claims opt in with
  `compute_claim(..., from_=claim_from(...))`.

## [0.14.2] - 2026-11-18

### Fixed
- The template-text check from 0.14.1 no longer blocks real prose (#37).
  "Super Bowl XXX", "2025 figures TBD", "most new capacity goes here" and
  "table {A1}" pass. A field that is only a marker ("TBD", "XXX"), a note to
  self ("TBD: the June number"), a bracketed marker ("[TBD]", "(XXX)"),
  `{{…}}`, `[Insert …]`, a template slot such as `{phrase}` or `{headline}`,
  "Headline goes here" and FIXME / TKTK still fail. A marker that could be
  either is now a note, and `meta.vet.allow_text: ["Super Bowl XXX"]`
  silences the check for copy you mean.
- `Report.to_json()` / `dstory vet --json` now fill `scene` for editorial
  failures, so an agent can route the fix without parsing the message (#37).
- Slides on a phone stack the chart over the text, as scroll mode does (#36).
  Scrolly and Vizzu slides kept two columns at every width, squeezing the
  chart to 66 px of a 390 px screen.
- The vetter renders at a 390 px phone instead of 480 px and fails a chart
  squeezed narrower than 240 px and half the screen, which neither overflows
  nor fails to paint, so it used to pass (#36).

## [0.14.1] - 2026-11-17

### Fixed
- The vetter fails a story that still has template text in it (#35). The
  "Untitled Story" title that `dstory init` writes, `{{source}}` or `{pct}`
  slots, `[Insert headline here]`, "Your commentary goes here.", and bare
  XXX / TBD / FIXME / TKTK markers in any reader-facing field (meta title,
  subtitle, deck, author, credits, source names; scene headline, commentary,
  alt, source line, steps, frames, annotations) now fail Editorial integrity,
  and each failure names the field, e.g. `scene 'scene-trend' headline still
  has template text`. Text a scene hides (`chrome: false`) is not checked.
  `dstory bundle` also warns when `meta.title` is still the default.

## [0.14.0] - 2026-11-16

### Added
- `dstory mcp`: dstory as an MCP server, so Claude Code, Claude Desktop, Cursor
  or any MCP client can draft, vet, look at and bundle a story, with the
  vetter as its feedback loop (#21, milestone 1). Tools: `draft_story`,
  `vet_story`, `get_screenshot` (an image the assistant can see) and
  `bundle_story` (a drifted claim comes back as data, not a traceback).
  Paths are confined to `--root`. Install with `pip install "dstory[mcp]"`;
  without it, `dstory mcp` prints the install line.
- `dstory vet --json`: the report as JSON, the same schema `vet_story`
  returns, with a flat `failures` list naming the claim and scene behind each
  failure. The exit code is unchanged. `Report.to_json()` gains `skipped`,
  `failures` and a `key` per dimension; existing fields are unchanged.
- `dstory.agent`: the tools as plain functions returning dicts.

### Fixed
- The vetter's PII check no longer blocks ordinary numbers (#33). It scanned
  all of data.json as text, so an 11-digit budget ($12.5B) or a computed mean
  such as 14285.714285714286 failed as a "phone-shaped number" and stopped
  `dstory draft` and `build(vet=True)`. It now reads only strings (numbers are
  measurements, not contact details), matches phones as people write them
  (`555-123-4567`, `(555) 123-4567`, `555.123.4567`, `+1 555 123 4567`, which
  it used to miss), and names the value and where it is, e.g.
  `'555-123-4567' at datasets.d[1].contact`.

## [0.13.2] - 2026-11-15

### Fixed
- A thousands separator no longer splits a number in the vetter (#31).
  "Revenue fell 1,200%" against a +1200% claim passed and bundled, while a
  correct "a 1,200% increase" was blocked as "200%", and so was a correct
  hand-written claim. Claim text and scene prose now read "1,200" as 1200 in
  every check (percent, points, N-fold, Nx, N times), and a misgrouped
  "1,2000%" is checked as 12000 rather than skipped.
- CLI error messages and install hints keep their square brackets. Rich read
  `[prep]` as markup, so `dstory draft` without pandas told you to run
  `pip install "dstory"`, which installs nothing new; it now says
  `pip install "dstory[prep]"`. Any error text with brackets in it (claim ids,
  extras) is printed as written.

## [0.13.1] - 2026-11-14

### Fixed
- The vetter now catches scene prose that contradicts its claim in percent,
  "Nx" / "N times" or direction, not only in ratio words (#29). "Churn fell
  30%" against a claim that churn rose 30%, "Signups grew 5x" against a 2.9x
  ratio, or "up 5 points" against a 2-point claim now fail data fidelity, and
  `build()` / `dstory bundle` stop with `ClaimDriftError`. A scene whose claims
  are all in points (as drafted stories' are) can no longer say "quintupled"
  or "rose 30%" with no claim of that kind behind it. Figures with no
  direction (a level or a share) are not checked. If a scene states a change
  you have no claim for, register one, or bundle with `--no-check-claims`.

## [0.13.0] - 2026-11-13

### Added
- **Every chart can be heard** (#14, milestone 3, which completes #14). Every
  chart with a numeric series gets a **▶ Listen** button beside its Data
  summary, with no code changes. Each point plays as a short tone: pitch
  follows the value over two octaves, pan follows its position left to right.
  Series play one after another, each announced first through the explorer's
  `aria-live` readout (also shown on screen while it plays). With a chart
  focused, `L` plays the current series; `Esc` stops.
  - Web Audio only: no library, no network, never autoplays. A scatter plays
    along x. Charts with no numbers get no button.
  - `a11y.sonify` (meta or scene) turns it off; `--no-a11y-extras` leaves it
    out with the tables and the explorer.
  - The vetter checks every chart that can be heard has its button, plays one
    tone per value, and never maps a bigger value to a lower pitch.
- `dstory theme SLUG THEME`: re-theme a project from a preset or brand TOML.
- **Upgrading dstory upgrades your projects.** `dstory bundle` (and
  `bundle()`) now refreshes a project's `story.js` / `story.css` when they are
  untouched copies from any earlier release, so runtime fixes (#27, #28)
  reach existing projects with no action. Edited copies are kept with a
  warning. New `dstory upgrade SLUG [--force]` shows the state, restores a
  deleted file, or replaces edited ones after backing them up to
  `.dstory-backup/`. `--no-upgrade` / `upgrade=False` opts out.

### Changed
- The Data panel now sits in a `.scene-tools` row under the chart, shared with
  the Listen button. Themes that styled `.scene > .scene-data` should target
  `.scene-tools` for placement; the panel itself is unchanged.

### Fixed
- The vetter catches prose that has drifted from its claim: a headline edited
  to "quintupled" while the registered claim (value 2.9) still says
  "tripled". Every ratio word or N-fold in a scene's headline, commentary,
  steps, frames, alt or annotation must fit one of the claims tied to that
  scene, or data fidelity fails, and `build()` / `dstory bundle` stop with
  `ClaimDriftError`. The "claim not found in prose" check now searches only
  reader-facing text; it used to search the inlined data.json, so it always
  found the claim itself and never fired (#25).
- `dstory bundle` honours `meta.theme` in a CLI project. When it names another
  preset and `theme.css` is the stock preset, the project switches; when
  `theme.css` was edited, it is kept with a warning; an unknown name warns with
  the preset list (it will become an error). New `dstory theme SLUG THEME`
  re-themes a project from a preset or a brand TOML and updates `meta.theme`
  (#26).
- Slides mode: a deck with a Vizzu scene is navigable as soon as the page is
  ready. Arrow keys used to do nothing (counter "0 / 0") until Vizzu loaded,
  4 s offline, and presses were dropped. A Vizzu slide now applies its frame
  when its controller arrives. New projects and `build()` get it directly; an
  existing CLI project gets it on its next `dstory bundle` (#27).
- Scrolly and pinned scenes show their own `headline` and `commentary`. They
  were accepted but never rendered, so the scene `dstory draft` writes for a
  plain ranking ("Red leads on wins") shipped without its headline. They now
  open the text column of a scrolly scene and sit above a pinned graphic (and
  above the active step on a slide); `"chrome": false` still hides them. The
  vetter now grades only text a reader can see: the placeholder scan reads the
  page, the scene prose and the data tables instead of the raw data.json, and
  hidden headlines are not scored. Existing CLI projects get it on their next
  `dstory bundle` (#28).

## [0.12.0] - 2026-11-10

### Added
- **Every chart reads out loud** (#14, milestone 2). Every scene with a
  `dataset` gets a keyboard chart explorer, with no code changes. Tab to a
  chart and an `aria-live` readout (also shown on screen while the chart has
  focus) summarises each series: "West, 6 points, from 100 to 171, rising".
  The arrow keys step through the points ("Jan 2024: 1,200,000, 1 of 6"); up
  and down switch series at the same x; `Home`, `End`, `Enter` (summary) and
  `Esc` (leave) also work. In slides mode the arrows belong to the focused
  chart until `Esc`.
  - It reads the data, not the drawing: columns come from `scene.config` or
    are inferred, ISO dates are read as "May 2024" in `meta.lang`. It works for
    recipes, custom D3 in a recipe-style mount, and Vizzu. Scenes of
    `kind: "custom"` keep the table but get no explorer.
  - It is injected by the bundler, so older projects get it on re-bundle.
  - `a11y.explorer` (meta or scene) turns it off; `--no-a11y-extras` leaves
    it out with the tables.
  - The vetter tabs into each chart, presses `Home` and `End`, and fails a
    chart that cannot be reached or that reads numbers missing from its
    dataset.

### Changed
- A chart mount with a dataset is now `role="application"` with
  `aria-roledescription="chart"` (it was `role="img"`), so screen readers pass
  the arrow keys to the explorer. Its `aria-label` (`scene.alt`) is unchanged;
  with the explorer off it stays `role="img"`.

### Fixed
- The Data panel's CSV now neutralises formulas that start with `-` (and the
  full-width `＝ ＋ － ＠`), not just `=`, `+`, `@`: a scraped
  `-2+3+cmd|' /C calc'!A0` cell no longer reaches a spreadsheet as a live
  formula. Numbers stored as text (`"-5"`, `"-1.2%"`) are left as they are (#23).
- The Data table no longer shows years and IDs as quantities (`2,020`,
  `10,001`). Integer columns named like a year, ID or code, or holding only
  values 1000 to 2999, are shown ungrouped. New `scene.table_format`
  (`{"col": "raw" | "number"}`) overrides it per column. The vetter's table
  check uses the same rule (#24).
- `dstory vet` now fails a chart with no `alt` when the bundle was made with
  `--no-a11y-extras` / `a11y_extras=False`, as documented. Such bundles now
  carry a `<meta name="dstory:a11y-extras" content="off">` marker; bundles
  from before 0.11 keep the old note and a hint to re-bundle (#22).

## [0.11.0] - 2026-11-09

### Added
- **Every chart ships its data** (#14, milestone 1). Every scene with a
  `dataset` now gets a collapsed **Data** panel in the bundled story, with no
  code changes:
  - an accessible `<table>` of its rows: caption, column headers, row
    headers, 50 rows then "Show all", numbers formatted for `meta.lang`;
  - a **Download CSV** link built from the inlined rows (a `data:` URL, so it
    works offline). Text a spreadsheet would run as a formula is quoted.
  - In slides mode it is a corner tab, and `t` toggles it. Print opens every
    table.
  - It is injected by the bundler, so it works for custom D3 and Vizzu scenes,
    and for projects made by older versions once they are re-bundled.
- `meta.a11y` / `scene.a11y` (`{"table": bool, "download": bool}`) and
  `scene.table_columns` to tune it. `validate_dataset_refs()` reports
  `table_columns` that aren't in the dataset.
- `dstory bundle --no-a11y-extras`, `bundle(a11y_extras=False)` and
  `build(a11y_extras=False)` leave the panel out.
- **The vetter checks the data a reader sees.** In Chromium, every data
  scene's table and CSV must match `data.json`: row count, columns, and the
  first and last rows. A scene with no `alt` and its table turned off now
  fails "Accessibility & ethics": a screen-reader user would get nothing.

### Fixed
- **No false superlatives when range-dots trims categories** (#20). Past 15
  categories, "the biggest shift of any city" and "changed least" were
  computed over the 15 shown, so a dropped city that rose 8-fold went unseen.
  They are now computed over every category in both periods. The chart keeps
  the 15 largest in the last period, plus any category the text names. The
  commentary and alt text say the chart is a subset, and `explain()` reports
  the real count. (0.10.0's CHANGELOG said range-dots "keeps up to 15, sorted
  by change". It kept the 15 largest by final value, then sorted those by
  change.)

## [0.10.0] - 2026-11-08

### Added
- **Small multiples in drafts** (#11, final milestone). With 3 to 8
  categories over 4 or more periods, `draft()` and `dstory draft` add a
  `scene-panels` scene: one mini line chart per category. The headline is
  the shape the panels share ("Every metro peaked in 2021", "Every city but
  Tulsa rose between 2018 and 2023"). The scene is skipped when the Vizzu
  opener already splits the lines.
- **Independent scales.** The `small-multiples` recipe takes
  `config.scale: "independent"`. Each panel then gets its own y-range,
  labelled with its min and max. `draft()` uses it when the largest panel is
  10x the smallest, or when the columns are separate series. The commentary
  then says so: "Each panel has its own scale, so compare shapes, not
  heights." The default stays `"shared"`.
- **Range-dots for many categories.** The before/after scene uses
  `range-dots` instead of `slope-chart` past 7 categories, where slope labels
  collide. It keeps up to 15, sorted by change.
- Docs: a third drafted gallery example (`docs/drafted/metros.html`). It shows
  8 metros of very different sizes, built offline with `--vendor`.

### Changed
- `draft()` now hands 8 to 10 categories to `range-dots`; 0.9.0 used
  `slope-chart` for them.

### Fixed
- **A missing cell no longer reads as a fall in the "Total" headline** (#19).
  A period where one category had no value (a blank, a missing row, or a
  typo `draft()` dropped) used to be summed anyway. That gave headlines like
  "Total sales fell 40%" while every region grew. The total now covers only
  periods where every category reports. With fewer than 3 such periods, it
  follows the largest category instead, and `explain()` names the gap.

## [0.9.0] - 2026-11-07

### Added
- **The animated opener** (#11, milestone 3). When a measure adds up across 2
  to 7 categories over time, `draft()` and `dstory draft` open with a Vizzu
  scene. The first frame shows the total as stacked bars ("Total gwh rose 29%
  between 2015 and 2024"). It then morphs into one line per category ("In
  2024, Gas made up 38% of the total"). Every number is a vetted claim.
  - It is skipped when the stack wouldn't be a real total: a missing value,
    negative values, shares, or a measure that doesn't add up.
  - It is also skipped for `--vendor` builds, because Vizzu can't be inlined.
  - Opt out with `opener=False` or `--no-opener`.
- **Messy spreadsheet numbers.**
  - `draft()` reads text columns that are numbers ("$1,200", "12%", "(300)")
    as numbers.
  - It drops a stray typo or blank cell and names it in `explain()`, instead
    of failing with "no numeric measure column".
  - A column becomes a measure when at least 80% of its non-blank values
    parse, or when only one value doesn't.
- **Time columns from values.** Month names ("Jan 2024"), quarters ("2024 Q1",
  "Q1 2024", "2024-Q1") and evenly spaced years in a column of any name are
  read as time. Quarters are labelled "Q1 2024" in the prose.
- `BundleResult.self_contained`: False when a local file reference survived
  bundling.
- Docs: a second drafted gallery example (`docs/drafted/generation.html`), a
  spreadsheet export with the animated opener.

### Changed
- `dstory scene <slug> <id> --kind vizzu` no longer writes a JS stub (#18).
  Vizzu scenes are declarative, and a registered renderer replaced the
  built-in one and left the chart blank. The command now prints the data.json
  snippet to add. `starter_scene_js(id, "vizzu")` is unchanged for API users;
  its comment now warns about the override.
- `dstory bundle` exits 1 when the output is not self-contained.
- "The sharpest move" commentary is skipped when nothing moved.

### Fixed
- **A blank Vizzu canvas now fails "Renders correctly"** (#18). The paint
  audit samples each canvas and requires real ink: more than 1% of pixels
  differ from the background. Previously any canvas with a size counted as
  painted, so a blank chart passed the vet.
- **Deleting a scene's JS file no longer breaks the bundle** (#18). `bundle()`
  drops a `<script src>` tag whose file is missing and warns, instead of
  shipping a tag that fails to load in every reader's browser.

## [0.8.0] - 2026-11-06

### Added
- **`dstory draft <file>`: the zero-config story, no Python needed** (#11,
  milestone 2). Reads CSV, TSV, JSON, Parquet or Excel and drafts the story. It
  then bundles one self-contained HTML and vets it, browser checks included
  when Chromium is installed. It prints `explain()` and the vet table, and
  exits 1 when the vet blocks. Options: `--title`, `--theme`, `--mode`,
  `--audience`, `--source`, `--max-scenes`, `--vendor`, `--no-vet`,
  `--no-browser`, `--out` and `--overwrite`.
- **New draft rule, `bump-chart`**: when the top-ranked category changes over
  time (3 to 12 periods), `draft()` adds a race scene, for example "Gas
  overtook Coal to rank first by 2024", with the new leader highlighted.
- **Percentage-point claims**: `prep.compute_point_change()`, a `PointChange`
  value and claim `unit: "pp"`. The vetter checks "fell 24 points" against
  the value and its sign.
- **"N-fold" phrasing**: ratios of 5.5 or more read as "rose 12-fold"
  (`prep.fold_phrase()`), and the vetter checks the multiple against the
  ratio.
- `draft()` sets `meta.published` to the draft date.

### Changed
- `draft()` compares shares in percentage points rather than relative percent
  ("Coal share fell 24 points", not "fell 61.5%").
- **Wide tables are no longer summed.** One column per series (Signups,
  Churn) now follows the largest series instead of adding unlike measures
  into a "Total value".
- **The no-number fallback headline states a direction.** It reads "Net
  income fell between 2020 and 2023" instead of "How net income has moved".
- **Daily dates read as dates**: "on Jan 2, 2024", not "in 2024-01-02".
- When the trend scene already names the biggest mover, the slope scene
  states the comparison ("No source moved more than Gas") instead of
  repeating the trend headline.
- **The vetter checks direction verbs.** "rose 12%" with a negative value now
  fails; previously only "increased" and "decreased" were checked. The full
  list is: rose, fell, grew, gained, climbed, jumped, dropped, declined, lost,
  shrank, slid and slumped.

### Fixed
- **`draft()` no longer writes a percent change across zero** (#17).
  - A series that ends negative gets "Net income turned negative in 2023"
    instead of "fell 200%".
  - The slope scene drops "the biggest shift of any X" when a category
    couldn't be measured on the same scale. A category that crossed zero is
    named ("E turned negative by 2024").
  - "Sharpest move" commentary is only written when every step was
    measurable.
  - The vetter fails any percent claim below -100%.

## [0.7.0] - 2026-11-05

### Added
- **`dstory.draft(df, title=...)`: zero-config DataFrame to vetted story**
  (#11, milestone 1). Profiles columns (temporal / categorical / measure,
  cardinality, ID-like), melts wide tables with `to_long()`, and picks scenes
  by rule: time x measure → `line-reveal`, category x first/last period →
  `slope-chart`, shares summing to ~100 (or ~1) → `waffle`, otherwise one safe
  `bar-steps` scene. Headlines, commentary and alt text come from computed
  facts; every number in the prose is a `compute_claim()` claim the vetter
  checks. Returns a `Draft` with `.story`, `.scenes`, `.explain()` and
  `.to_project(path)`. Deterministic and offline; needs the `[prep]` extra.
- **`build()` accepts a pandas DataFrame**: it drafts first, then builds.
  Dict and `Story` input behave exactly as before.
- Docs: a gallery example drafting one CSV in two themes (`docs/drafted/`,
  generated by `scripts/build_draft_example.py`).

### Changed
- **`build(vet=True)` now runs the browser checks by default** (#12) whenever
  Playwright and Chromium are available, including inside Jupyter (the checks
  run off the notebook's event loop). When they can't run, `build()` warns, the
  skipped dimensions are flagged (`report.skipped`, `report.complete`, and
  `"skipped"` in the JSON report), and `dstory vet --no-browser` prints
  `PASS (partial)`. Pass `browser=False` to keep static-only vetting.
- **Drifted claims block the build** (#9), as the README promised.
  `build()` and `dstory bundle` raise `ClaimDriftError` before writing
  anything; opt out with `check_claims=False` / `--no-check-claims`.
- **An unknown `meta.theme` is an error** (#13) listing the presets, instead
  of a silent fallback to `editorial-noir`.

### Fixed
- **Vizzu overdraw:** the README quickstart now groups its bars, so churn is
  visible next to signups. The vetter fails any Vizzu bar/area frame whose
  `color` series isn't stacked or grouped when the data shows the marks
  overlapping (#7).
- **Vizzu channel typos fail at build time:** a frame channel naming a series
  the scene doesn't declare is a validation error, not a browser crash (#12).
- **Slides mode:** charts fit their card at laptop sizes (1280×720 and up) for
  every cookbook recipe; the source line clears the slide controls. The
  browser vetter fails a chart that overflows its card (#8).
- **Vizzu scenes no longer hold back the charts after them** (#16). Non-Vizzu
  scenes paint immediately, and Vizzu scenes start up in parallel. Offline, a
  Vizzu mount shows its `alt` text instead of an empty box.
- `fmt_compact(999_999)` is `"1M"`, not `"1000K"` (#10), and `digits=0` no longer
  strips significant zeros (`10` stayed `"1"`).

## [0.6.0] - 2026-11-02

### Fixed
- **Security: story text can no longer break out of the bundled data script**
  (#1). `data.json` is embedded with every `<` escaped as `<` (plus
  U+2028/U+2029), so a `</script>` in a title or dataset value stays inert.
- **`compute_claim()` claims always pass vetting, and never state the wrong
  unit** (#2). `compute_ratio()` / `compute_pct_change()` return unit-tagged
  floats (`Ratio`, `PctChange`); claims record `"unit": "ratio" | "pct"`; prep
  and vet share one phrase-window table (`RATIO_WINDOWS`). A 3.4× ratio now
  reads "increased by 240.0%", not "3.4%"; a +2% change is never "doubled".
  The vetter honours `unit`, checks "increased/decreased by N%" direction, and
  no longer fails correct "decreased by N%" claims. `compute_claim()` takes a
  `kind=` argument and warns on an untagged float.
- **The browser vetter checks that charts paint** (#3). Every scene with a
  `dataset` or `frames` must draw something in its mount (svg marks, a sized
  canvas, an image, or HTML), and a recipe's `empty dataset` warning fails
  "Renders correctly".
- **The CLI no longer crashes on non-UTF-8 consoles** (#4). Unencodable
  characters print as `?` instead of raising `UnicodeEncodeError`.
- **No false dual-axis / 3D notes on `--vendor` bundles** (#5). Static checks
  skip `<script data-vendored>` library code.

## [0.5.1] - 2026-06-13

### Fixed
- **Vizzu scenes no longer queue a backlog of morphs on fast scrolling.**
  `chart.animate()` queues animations, so scrolling quickly through N steps
  played N back-to-back ~1s morphs while the text ran ahead of the chart.
  The runtime now uses a latest-wins scheduler: while a morph is in flight,
  only the newest requested frame is kept and stale intermediates are skipped.
  Same fix applies in slides mode (rapid arrow-keying). Authoring note:
  frames should stay self-contained (set `geometry`, `coordSystem`, and any
  `align`/`split` resets explicitly in every frame), since intermediate
  frames may be skipped. The prebuilt demo story on the docs site was
  patched in place; the morph showcase was rebuilt from the new template.

## [0.5.0] - 2026-06-12

The on-ramp release: pure-Python authors can now go DataFrame → story.html
without writing JavaScript, and authors who want the bespoke-D3 look start
from finished recipes instead of a blank file.

### Added — cookbook
- 10 complete, themed, responsive scene renderers shipped as package data:
  `line-reveal`, `slope-chart`, `beeswarm`, `bump-chart`, `annotated-scatter`,
  `waffle`, `dot-timeline`, `small-multiples`, `bar-steps` (scrolly),
  `range-dots`. All theme-token driven, `prefers-reduced-motion` aware, with
  dataset/config contracts documented in each file header.
- `dstory scene <slug> <id> --from <recipe>` copies a recipe in (wired,
  scene-id filled); `dstory recipes` lists them. Python: `recipe_js()`,
  `list_recipes()`, `recipe_demo()` (a runnable scene + dataset per recipe —
  also the fixture the gallery and e2e tests are built from).
- Rendered gallery at `docs/gallery/` (GitHub Pages), generated by
  `scripts/build_gallery.py`. Every recipe is browser-verified: the e2e suite
  builds a story containing all 10 demos and asserts each paints real marks
  with no page errors.

### Added — one-call build
- `dstory.build(story, path, *, scenes=, vendor=, vet=, browser=)` — Story
  (or plain dict) → scaffold + data.json + scene files + bundle (+ vet) in a
  single call. Returns `BuildResult` with `.html`, `.bundle`, `.report`,
  `.passed`. Makes the notebook path one cell.

### Added — offline self-containment
- `dstory bundle --vendor` (Python: `bundle(vendor=True)`) downloads and
  inlines the CDN runtime libs (d3, scrollama, Motion incl. a UMD bridge), so
  the bundled story works with no network at all. Vizzu can't be vendored (it
  streams WebAssembly); its loader is dropped when the story has no vizzu
  scenes, kept with a warning when it does.
- The bundler now warns loudly when a local `<script src>` / stylesheet
  `<link>` / `<img>` survives bundling (e.g. single-quoted attributes that
  dodge the inlining regexes) — previously this produced a silently
  non-self-contained file.

### Fixed
- `references/vizzu-chart-gallery.md` had snippets that break on Vizzu 0.18
  (the version the template loads): `align`/`split` belong on the axis
  *channel*, not the config root (root-level `align` errors out and kills the
  frame sequence), and stacking is explicit — composition charts (pie, donut,
  stacked column/area, streamgraph, waterfall, violin) need
  `[dimension, measure]` on the stacking axis or the marks silently overdraw.
  All affected snippets corrected; a "gotchas" section documents both traps.

### Changed
- README repositioned around the no-JavaScript path (Vizzu scenes + cookbook
  + `build()`), with an honest comparison table (Streamlit, ipyvizzu-story,
  Quarto, Flourish).
- CI gains a browser e2e job (installs Chromium; the Playwright tests no
  longer silently skip on every push).
- Dev environment pins `greenlet<3.5` on Windows (3.5.x wheels DLL-fail on
  some setups, breaking Playwright).

## [0.4.0] - 2026-06-12

### Added — audience reach & accessibility
- `meta.lang` and `meta.dir` (`ltr`/`rtl`/`auto`) — applied to `<html lang dir>`
  at bundle time and runtime. RTL stories now render correctly.
- `scene.alt` — text alternative for charts, wired to `role="img"` +
  `aria-label` on the chart mount. The vetter (static and browser-side) notes
  chart-bearing scenes that lack it.
- Skip-to-content link (visible on keyboard focus) and `aria-live` on the
  slides position indicator.
- Audience-aware readability check: the vetter scores story prose with Flesch
  reading ease and notes when it's harder than the declared `meta.audience`
  warrants (advisory note, not a failure; English prose only).
- Print stylesheet — browser print now yields a clean PDF handout (no
  atmosphere overlays, unpinned scrollytelling, page-break hints).

### Added — visual polish
- Reading progress bar in scroll mode (thin accent rail, top of viewport).
- Gentle entry reveal for `simple` scenes (headline → commentary → chart);
  honors `prefers-reduced-motion`.
- `meta.hero_image` — full-bleed hero background image with a theme-aware
  scrim for headline legibility. Project-local paths are inlined as data URIs
  at bundle time; remote URLs pass through.

### Added — sharing & delivery
- Bundler injects `<meta name="description">` + Open Graph + Twitter card
  tags from story meta (`meta.description` falls back to deck, then subtitle;
  optional `meta.share_image` for the card image).
- `Brand.favicon` is now wired in: inlined as a data-URI `<link rel="icon">`
  at scaffold time (it was previously parsed but unused).
- Slides mode deep-linking: the URL hash tracks `#slide-N` so a specific
  slide can be shared/bookmarked; incoming `#slide-N` links are honored.

### Added — claims & prep
- `quintupled` added to the claim vocabulary in **both** `prep` and the
  vetter (kept in sync, as with the existing phrases).
- `prep.fmt_compact()` (1234567 → "1.2M") and `prep.fmt_pct()` formatting
  helpers — no pandas required.

### Added — CLI & DX
- `dstory preview <slug>` — local dev server (unbundled projects fetch
  data.json, which browsers block under `file://`).
- `dstory scene <slug> <id> --kind <kind>` — write a starter scene script
  with the correct renderer contract for its kind (scrolly → `onStep`,
  pinned → `onProgress`, …) and wire it into index.html. Also available as
  `dstory.starter_scene_js()`.

### Changed
- **Playwright removed from core dependencies** — it was both a core dep and
  the `[vet]` extra; the README always documented it as optional. Core
  install is now pydantic + click + rich only.
- Browser vetting additionally flags chart mounts without `aria-label`
  (as notes) and `vet.run_browser_checks()` now returns a 4-tuple
  `(renders, visual, issues, notes)`.

## [0.3.1] - 2026-06-02

### Fixed
- **Bundler now sets `<title>` from `meta.title`.** Previously every bundled
  story shipped with the template default `<title>Untitled Story</title>`.
  The title is HTML-escaped before injection.
- **Repaired a corrupted `templates/index.html`** that had accumulated ~1,000
  duplicate `<title>` lines. Collapsed back to the intended 92-line skeleton.
- **Repaired a corrupted `.gitignore`** that had thousands of duplicate
  `.python-version` lines.

### Added
- `LICENSE` file (MIT) — previously declared in `pyproject.toml` and linked
  from the README but missing from the tree.
- Regression tests for the title patch (incl. HTML escaping) and for
  template-skeleton integrity (guards against the duplicate-line corruption
  returning). Suite is now 70 tests.

## [0.3.0]

### Added
- `kind: "custom"` scenes — chrome-free; the renderer owns the entire
  `<section>` mount. For kinetic typography, embedded interactives, and
  full-bleed layouts that the default four-h2-then-mount pattern doesn't fit.
- Per-scene `width` field (`narrow` / `default` / `wide` / `full`).
- Per-scene `chrome` flag (`false` omits the auto-generated h2/p/source).
- `Story.extra_css` — appended as a final `<style>` block at bundle time,
  overriding `story.css`.
- `references/vizzu-chart-gallery.md` documenting 40+ Vizzu chart types.
- `wire_scenes()` / `write_scene()` scaffold helpers and `init(merge=True)`.

### Fixed
- Vetter no longer false-positives on missing `source_line` for chrome-free
  (`bleed` / `custom`) scenes.
- Long-page layout-settle now uses `setTimeout` rather than
  `requestAnimationFrame`, which could starve on very tall pages.
