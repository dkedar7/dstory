"""Zero-config drafting: a pandas DataFrame in, a vetted story draft out.

`draft(df, title=...)` profiles the columns, picks scenes from fixed rules,
maps each onto a cookbook recipe via `scene.config`, and writes headlines,
commentary and alt text from computed facts. Every number in the generated
headlines and commentary is part of a registered claim, built with
`compute_pct_change()` + `compute_claim()`, so the data-fidelity vetter checks
it against the value it came from.

Deterministic, offline, and keyless: no model calls, no network.

    import pandas as pd, dstory
    d = dstory.draft(pd.read_csv("energy.csv"), title="The grid turns")
    print(d.explain())
    dstory.build(d.story, "grid", scenes=d.scenes, vet=True)

Rules:
  * time x measure                    -> line-reveal (a summed total only over
                                         periods where every category reports)
  * 3-8 categories over time          -> small-multiples (own scales when sizes differ 10x)
  * category x first/last period      -> slope-chart (range-dots past 7 categories)
  * the top-ranked category changed   -> bump-chart
  * shares summing to ~100 (or ~1)    -> waffle
  * nothing matched                   -> one bar-steps scene (always safe)

Shares that sum to ~100, and rates or percents named so ("unemployment_rate",
"share_pct") with values within +/-100, are compared in percentage points
("fell 24 points", "rose 2 points"), never as a relative change (#67);
compare="percent" or "points" overrides. Changes across zero are described
("turned negative in 2023"), never as a percent.

pandas is optional for dstory as a whole; this module imports it lazily and
raises an ImportError pointing at the [prep] extra when it is missing.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Optional

from .brand import list_presets
from .cookbook import recipe_js
from .prep import (
    compute_claim, compute_pct_change, compute_point_change, fmt_compact, fold_phrase,
    ratio_phrase, to_long, PctChange, PointChange,
)
from .schema import Story
from .tables import decimal_comma_example, from_decimal_comma, uses_decimal_comma

_PREP_HINT = 'dstory.draft() needs pandas. Install it with: pip install "dstory[prep]"'

# Name tokens that mark a column as time-like (when its values are years).
_TIME_TOKENS = {"year", "years", "yr", "fy", "season", "period", "date", "month",
                "quarter", "time", "week", "day"}
# Name tokens that mark a measure as non-additive: summing it across
# categories would be meaningless (an average of rates, a sum of prices...).
_NON_ADDITIVE_TOKENS = {"rank", "ranking", "rate", "rates", "pct", "percent", "percentage", "share", "avg",
                        "average", "mean", "median", "index", "price", "score", "ratio",
                        "per", "expectancy", "temperature", "temp", "age", "density", "yield",
                        # Levels each person or thing has, not amounts that add up:
                        # with one row per person, a sum ranks the biggest group
                        # first ("Support leads on salary", #123).
                        "salary", "salaries", "wage", "wages", "pay", "fare", "rating",
                        "ratings", "grade", "gpa", "bmi", "height", "weight", "mass",
                        "length", "width", "depth", "mm", "cm", "kg", "lb", "lbs",
                        "duration", "speed", "pressure", "humidity", "elevation", "altitude",
                        "latitude", "longitude", "lat", "lon", "lng",
                        # How one ticket or visit went (#147).
                        "satisfaction", "csat", "nps", "ces"}
# The time one thing took ("hours_to_resolve", "response_time_min",
# "delivery_days", "days_open") is a level as well: added up, it follows how
# many tickets came in, and "hours to resolve doubled" when each took half as
# long (#147). Time spent ("hours", "minutes_watched", "days_lost") adds up.
_UNIT_TOKENS = {"ms", "sec", "secs", "second", "seconds", "min", "mins", "minute", "minutes",
                "hr", "hrs", "hour", "hours", "day", "days", "week", "weeks", "month", "months"}
_TOOK_TOKENS = {"open", "delivery", "lead", "response", "resolution", "transit", "cycle",
                "handling", "processing", "shipping", "late", "overdue", "since", "until"}
_TOOK_ALONE = {"latency", "turnaround", "wait", "waiting", "waited", "delay"}
_SPENT_TOKENS = {"total", "sum", "spent", "worked"}
_OTHER_TIMES = {"full", "part", "on", "first", "one", "over", "down", "up", "screen", "play"}
# A measure named like these already says how rows combine: no "total" or
# "average" is added to its name (#123).
_SUM_WORDS = {"total", "totals", "sum", "count", "counts", "number", "num", "n"}
_MEAN_WORDS = {"avg", "average", "mean", "median"}
_AGG = ("auto", "sum", "mean", "count")


def _is_level(name: str) -> bool:
    """Whether a measure's name says each row has its own level of it, which
    adds up to nothing: a rate, a price, a salary, a score, a time taken."""
    words = [w for w in re.split(r"[^a-z0-9]+", re.sub(
        r"(?<=[a-z])(?=[A-Z])", " ", str(name)).lower()) if w]
    tokens = set(words)
    if tokens & _NON_ADDITIVE_TOKENS:
        return True
    if tokens & _SPENT_TOKENS:
        return False
    if tokens & _TOOK_ALONE:
        return True
    for i, w in enumerate(words):
        if (w in _UNIT_TOKENS or w == "time") and words[i + 1:i + 2] == ["to"]:
            return True                  # hours to resolve, time to close
    at = words.index("time") if "time" in tokens else 0
    if at and words[at - 1] not in _OTHER_TIMES and set(words[at + 1:]) <= _UNIT_TOKENS | {"in"}:
        return True                      # response time, lead time (days); not full time
    return bool(tokens & _UNIT_TOKENS and tokens & _TOOK_TOKENS)
# Name tokens that mark a measure as a percent-unit rate or share: compared in
# percentage points, not relative percent (#67). "per" (deaths per 1,000)
# rules it out.
_PERCENT_TOKENS = {"rate", "rates", "pct", "percent", "percentage", "share", "shares"}
_COMPARE = ("auto", "points", "percent")
_ID_TOKENS = {"id", "uuid", "guid", "key"}
# A whole-number column named like a code is an identifier, not an amount
# (#133): added up or ranked, ZIP and FIPS codes made "West's total zip is 0%
# higher than North's". The same names the data table prints ungrouped
# (runtime/data-panel.js), less the year words, which are the time axis.
_CODE_NAME = re.compile(r"(?:^|[_\s-])(?:code|fips|zip|zipcode|postcode|postal|geoid|isbn"
                        r"|sku|ean|upc)s?$", re.I)
_LINES_OF_CODE = re.compile(r"(?:^|[_\s-])of[_\s-]?codes?$", re.I)
_YEAR_STR = re.compile(r"^\d{4}$")
_MONTH_STR = re.compile(r"^[A-Za-z]{3,9}\.? \d{4}$")            # "Jan 2024", "March 2024"
_QUARTER_STR = re.compile(r"^(?:(\d{4})\s*-?\s*Q([1-4])|Q([1-4])\s*-?\s*(\d{4}))$", re.I)
# Spreadsheet number formatting to strip before parsing: "$1,200", "12%", "(5)".
_NUM_JUNK = re.compile(r"[\s,$\u00a3\u20ac\u00a5%]")
_NUM_JUNK_BAR_COMMA = re.compile(r"[\s$\u00a3\u20ac\u00a5%]")
# A text column becomes a measure when at least this share of its non-blank
# values parse as numbers; the rest are dropped and reported.
NUMERIC_COERCE_MIN = 0.8
_DATE_STR = re.compile(r"^\d{4}-\d{2}(-\d{2})?([T ].*)?$")
# Month and weekday names on their own ("Jan", "March", "Wed"), read case-
# blind with or without a full stop (#116).
_MONTH_NAMES = {name: i for i, names in enumerate([
    ("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"), ("may",),
    ("jun", "june"), ("jul", "july"), ("aug", "august"), ("sep", "sept", "september"),
    ("oct", "october"), ("nov", "november"), ("dec", "december")]) for name in names}
_WEEKDAY_NAMES = {name: i for i, names in enumerate([
    ("mon", "monday"), ("tue", "tues", "tuesday"), ("wed", "weds", "wednesday"),
    ("thu", "thur", "thurs", "thursday"), ("fri", "friday"), ("sat", "saturday"),
    ("sun", "sunday")]) for name in names}

# A date written in pieces (#117): the names a piece goes by, and its largest value.
# A name qualifies when, without the words around it ("month_of_year",
# "fiscal_quarter", "week_no"), it is only the piece: "days_late" is a measure.
_DATE_PARTS = {
    "month": ({"month", "mo", "mon", "mth", "mnth"}, 12),
    "quarter": ({"quarter", "qtr", "q"}, 4),
    "day": ({"day", "dom"}, 31),
    "week": ({"week", "wk", "isoweek"}, 53),
}
_PART_WORDS = {"of", "in", "the", "no", "nr", "num", "number", "idx", "index", "year", "month",
               "fiscal", "fy", "cal", "calendar", "iso"}
# What a row with a blank category is called in the story (#118).
NOT_RECORDED = "Not recorded"
_MONTH_ABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

MAX_SLOPE_CATEGORIES = 7      # beyond this, slope-chart labels collide: use range-dots
MAX_RANGE_CATEGORIES = 15
MIN_PANELS, MAX_PANELS = 3, 8  # small multiples: one panel per category
MIN_PANEL_PERIODS = 4
INDEPENDENT_SCALE_RATIO = 10   # panels this far apart in size get their own scales
MAX_WAFFLE_CATEGORIES = 7     # the waffle palette has 7 categorical colors
MAX_BAR_ROWS = 12
MAX_BUMP_CATEGORIES = 10
MAX_OPENER_CATEGORIES = 7
MAX_OPENER_PERIODS = 20
MAX_BUMP_PERIODS = 12


# ---------- public types ----------

@dataclass
class ColumnProfile:
    """What draft() concluded about one column."""
    name: str
    role: str            # "temporal" | "categorical" | "measure" | "id" | "constant" | "other"
    cardinality: int
    detail: str = ""     # e.g. "year", "datetime", "summed per period"

    def describe(self) -> str:
        extra = f", {self.detail}" if self.detail else ""
        return f"{self.name}: {self.role} ({self.cardinality} distinct{extra})"


@dataclass
class Draft:
    """A drafted story: edit `.story` like any data.json, then build it.

    Attributes:
        story:   a plain dict valid against the Story schema (data.json shape).
        scenes:  {scene_id: js_source} for each recipe-backed scene.
        reasons: one line per scene (chosen or skipped) explaining the rule.
        profile: the column profile the rules ran on.
        shape:   a one-line description of the table shape (long / wide).
    """
    story: dict[str, Any]
    scenes: dict[str, str]
    reasons: list[str] = field(default_factory=list)
    profile: list[ColumnProfile] = field(default_factory=list)
    shape: str = ""

    def explain(self) -> str:
        """Human-readable account of the profile and why each scene was chosen."""
        lines = [f"Profile: {self.shape}"]
        lines += [f"  {p.describe()}" for p in self.profile]
        cleaned = [r for r in self.reasons if r.startswith("(cleaned)")]
        lines += [f"  {r}" for r in cleaned]
        lines.append("Scenes:")
        lines += [f"  {r}" for r in self.reasons if r not in cleaned]
        claims = self.story.get("claims", [])
        if claims:
            lines.append(f"Claims ({len(claims)}), each checked by the vetter:")
            lines += [f"  {c['id']}: {c['text']}" for c in claims]
        return "\n".join(lines)

    def to_project(self, path: str | Path, *, overwrite: bool = False) -> Path:
        """Write a normal dstory project (data.json + scenes/*.js, wired).

        Bundle and vet it afterwards like any hand-written project:
        `dstory bundle <path>` then `dstory vet <path>/dist/story.html --data <path>/data.json`.
        """
        from .scaffold import init, write_scene

        meta = self.story["meta"]
        project = init(path, brand=meta.get("theme", "editorial-noir"),
                       audience=meta.get("audience", "general-public"),
                       mode=meta.get("mode", "scroll"), title=meta["title"],
                       overwrite=overwrite)
        (project / "data.json").write_text(
            json.dumps(self.story, indent=2, ensure_ascii=False), encoding="utf-8")
        for scene_id, js in self.scenes.items():
            write_scene(project, scene_id, js)
        return project

    def to_markdown(self, path: str | Path) -> Path:
        """Write the draft as a story to edit by hand: `<path>/story.md` and
        the tables its charts draw, in `<path>/data/`. Returns story.md;
        build it with `dstory build <path>/story.md` or `dstory.build(...)`.

        The figures in the text are written as {=...}, so they follow the
        tables. A story.md holds cookbook charts and text for now: draft with
        `opener=False`, since the animated opener is a Vizzu scene.
        """
        from .markdown import to_markdown
        return to_markdown(self.story, self.scenes).save(path)

    def __repr__(self) -> str:
        ids = [s["id"] for s in self.story.get("scenes", [])]
        return f"Draft(title={self.story['meta']['title']!r}, scenes={ids})"


# ---------- entry points ----------

def draft(
    df: Any,
    *,
    title: str,
    theme: Optional[str] = None,
    audience: str = "general-public",
    mode: str = "scroll",
    max_scenes: int = 5,
    opener: bool = True,
    source: Optional[str] = None,
    compare: str = "auto",
    agg: str = "auto",
    measure: Optional[str] = None,
    dates: str = "auto",
    compare_periods: str = "auto",
) -> Draft:
    """Draft a vetted story from a DataFrame, with no configuration.

    Args:
        df: a pandas DataFrame, long (one row per observation) or wide (one
            column per series, or one column per period).
        title: the story title (meta.title).
        theme: a bundled theme preset name (see dstory.list_presets()).
        audience, mode: written to meta, as in data.json.
        max_scenes: cap on the number of scenes (rules run in a fixed order).
        opener: open with an animated Vizzu scene when the measure is additive
                across categories over time (the total stacks, then splits
                into one line per category). False keeps the D3 line chart.
        source: citation for the data; written to meta.sources and each
                scene's source_line.
        compare: how changes are worded. "auto" compares shares and rates or
                percents (a measure named like "unemployment_rate" or
                "share_pct", values within +/-100) in percentage points and
                everything else in relative percent; "points" or "percent"
                forces one.
        agg: how rows that share a period and category combine. "auto" adds
                up amounts (sales, orders) and averages levels (a salary, a
                height, a price, a rate); "sum" or "mean" forces one. Either
                way, the story names it: "total salary", "average salary".
                "count" counts the rows per date and category instead: the
                number that matters when each row is one thing that happened
                (a complaint, a visit). It is the default when no column
                holds an amount.
        measure: the column of numbers the story is about. By default it is
                the first numeric column that is an amount: a column named
                like a code (zip, fips, code) is never chosen, and one that
                holds only years (the year a shop opened) only when no other
                number is. explain() says which column was used and why.
        dates: how a date like 03/04/2023 is read. "auto" decides from the
                values (13/03/2023 is day first, 01/15/2024 month first; when
                both fit, the reading that is evenly spaced) and says so in
                explain(); "dmy" or "mdy" settles it.
        compare_periods: which two periods a change is measured between.
                "auto" is the first and the last, except when monthly or
                quarterly figures repeat a pattern each year: then the last
                period is compared with the same month (or quarter) of the
                first year that has it. "first-last" always takes the ends.

    Returns:
        A Draft with .story (dict), .scenes ({id: js}), .explain(), .to_project().
    """
    pd = _require_pandas()
    if not isinstance(df, pd.DataFrame):
        raise TypeError(f"draft() takes a pandas DataFrame, got {type(df).__name__}.")
    if not len(df.columns):
        raise ValueError("The table is empty: it has no columns and no rows.")
    if not len(df):
        names = [str(c) for c in df.columns]
        shown = ", ".join(names[:6]) + (f" and {len(names) - 6} more" if len(names) > 6 else "")
        raise ValueError(f"The table has column names ({shown}) and no rows.")
    for sep, name in ((";", "semicolons"), ("\t", "tabs")):
        # pd.read_csv(path) on a file that is not comma-separated: one column
        # named "country;tonnes", or several that each hold a piece of the header.
        if all(sep in str(c) for c in df.columns):
            raise ValueError(
                f"The table has a column named {str(df.columns[0])!r}: the file is separated "
                f"by {name} and was read as if by commas. Read it with "
                f"pd.read_csv(path, sep={sep!r}, decimal=\",\") if its numbers use a decimal "
                f"comma, or pd.read_csv(path, sep={sep!r}); `dstory draft` on the file finds "
                "the separator itself.")
    if theme is not None and theme not in list_presets():
        raise ValueError(f"Unknown theme {theme!r}. Available: {', '.join(list_presets())}")
    if max_scenes < 1:
        raise ValueError("max_scenes must be at least 1.")
    if compare not in _COMPARE:
        raise ValueError(f"compare must be one of {', '.join(_COMPARE)}, got {compare!r}.")
    if agg not in _AGG:
        raise ValueError(f"agg must be one of {', '.join(_AGG)}, got {agg!r}.")
    if compare_periods not in ("auto", "first-last"):
        raise ValueError("compare_periods must be one of auto, first-last, "
                         f"got {compare_periods!r}.")
    if agg == "count" and measure is not None:
        raise ValueError("agg=\"count\" counts the rows, so it takes no measure. Leave out "
                         f"measure={measure!r}, or pass agg=\"sum\" to add it up.")
    if dates not in ("auto",) + _DATE_ORDERS:
        raise ValueError(f"dates must be one of auto, dmy, mdy, got {dates!r}.")
    if measure is not None:
        names = [str(c).strip() for c in df.columns]
        if not isinstance(measure, str) or measure.strip() not in names:
            shown = ", ".join(names[:12]) + (f" and {len(names) - 12} more"
                                             if len(names) > 12 else "")
            raise ValueError(f"measure={measure!r} is not a column of the table. "
                             f"Columns: {shown}.")
        measure = measure.strip()
    return _Drafter(pd, df, title=title, theme=theme, audience=audience, mode=mode,
                    max_scenes=max_scenes, source=source, opener=opener,
                    compare=compare, agg=agg, measure=measure, dates=dates,
                    compare_periods=compare_periods).run()


def _is_dataframe(obj: Any) -> bool:
    t = type(obj)
    return t.__name__ == "DataFrame" and t.__module__.split(".")[0] == "pandas"


def _maybe_draft(story: Any, path: str | Path, *, brand: Any,
                 scenes: Optional[dict[str, str]],
                 vendor: bool = False) -> tuple[Any, Optional[dict[str, str]]]:
    """build() hook: a DataFrame becomes draft().story + draft().scenes.

    Anything else is returned untouched, so dict / Story input is unchanged.
    Scenes passed explicitly to build() override the drafted ones.
    """
    if not _is_dataframe(story):
        return story, scenes
    theme = brand if isinstance(brand, str) and brand in list_presets() else None
    title = re.sub(r"[-_]+", " ", Path(path).name).strip() or "Untitled story"
    # An offline build keeps the animated opener: `vendor` inlines Vizzu and
    # its WebAssembly with the other libraries (#30).
    d = draft(story, title=_sentence_case(title), theme=theme)
    return d.story, {**d.scenes, **(scenes or {})}


def _require_pandas():
    try:
        import pandas as pd  # type: ignore
    except ImportError as e:
        raise ImportError(_PREP_HINT) from e
    return pd


# ---------- prose helpers ----------

def _and(items: list[str]) -> str:
    """'A', 'A and B', 'A, B and C'."""
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _poss(name: str) -> str:
    """'Spain' -> "Spain's", 'Trust in managers' -> "Trust in managers'"."""
    return f"{name}'" if name.endswith("s") else f"{name}'s"


def _pct_pair(a: float, b: float) -> tuple[str, str]:
    """Two different percentages, worded so a reader can tell them apart:
    33.4 and 33.2 read "33.4" and "33.2", not "33" and "33"."""
    sa, sb = _pct_str(a), _pct_str(b)
    if sa == sb and round(a, 1) != round(b, 1):
        return f"{abs(a):.1f}", f"{abs(b):.1f}"
    return sa, sb


def _same(a: float, b: float) -> bool:
    """Two values a reader sees as equal: the same to six decimals, which is
    what data.json keeps (#113)."""
    return round(float(a), 6) == round(float(b), 6)


def _sentence_case(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


def _humanize(name: str) -> str:
    """Column name -> words: 'share_pct' -> 'share', 'net_twh' -> 'net twh'."""
    tokens = [t for t in re.split(r"[_\s]+", str(name).strip()) if t]
    kept = [t for t in tokens if t.lower() not in {"pct", "percent", "perc"}]
    return " ".join(kept or tokens) or str(name)


def _pct_str(p: float) -> str:
    """Magnitude of a percentage, rounded but always within the vetter's
    0.5pp tolerance of the true value."""
    mag = abs(p)
    if 99.5 <= mag < 100:
        # Never round up to 100: "fell 100%" says nothing is left, and a
        # price that fell 99.91% is still a price. Cut, do not round.
        return f"{int(mag * 10) / 10:.1f}"
    if mag >= 10:
        s = f"{mag:.0f}"
        if abs(float(s) - mag) <= 0.45:
            return s
    return f"{mag:.1f}".removesuffix(".0")


def _change(pct: float) -> str:
    """A verb phrase for a percent change: 'doubled', 'rose 42%', 'fell 7.5%',
    'rose 12-fold'."""
    word = ratio_phrase(1.0 + pct / 100.0)
    if word:
        return word
    fold = fold_phrase(1.0 + pct / 100.0)
    if fold:
        return f"rose {fold}"
    if abs(pct) < 0.05:
        return "held steady, a 0% change"
    return f"{'rose' if pct > 0 else 'fell'} {_pct_str(pct)}%"


def _points(pp: float) -> str:
    """A verb phrase for a change in percentage points: 'fell 24 points'."""
    if abs(pp) < 0.05:
        return "held steady"
    mag = _pct_str(pp)
    return f"{'rose' if pp > 0 else 'fell'} {mag} {'point' if mag == '1' else 'points'}"


def _move(change: float) -> str:
    """_points for a PointChange, _change for a percent change."""
    return _points(change) if isinstance(change, PointChange) else _change(change)


def _fmt_value(v: float) -> str:
    """A data value for alt text."""
    mag = abs(v)
    if mag >= 10_000:
        return fmt_compact(v, digits=1)
    if float(v).is_integer() or mag >= 100:
        return f"{v:,.0f}"
    if mag >= 1:
        return f"{v:,.1f}"
    return f"{v:.2f}"


def _d3_format(values: list[float]) -> str:
    m = max((abs(v) for v in values), default=0.0)
    if m >= 100_000:
        return ",.3~s"
    if all(float(v).is_integer() for v in values) or m >= 100:
        return ",.0f"
    if m >= 1:
        return ",.1f"
    return ",.2f"


def _esc(text: str) -> str:
    """Make literal text safe to pass as compute_claim's text_template."""
    return text.replace("{", "{{").replace("}", "}}")


def _clean(v: Any) -> Any:
    """Round floats so data.json stays short and free of long digit runs
    (which the vetter's PII scan could mistake for phone numbers)."""
    if isinstance(v, float):
        r = round(v, 6)
        return int(r) if r.is_integer() and abs(r) < 1e15 else r
    if hasattr(v, "item"):
        return _clean(v.item())
    return v


def _pct(after: float, before: float) -> Optional[PctChange]:
    """compute_pct_change, rounded, or None when it would mislead: a base at
    or below zero, or an end below zero (a change across zero, where "fell
    200%" means nothing to a reader)."""
    if before is None or after is None or before <= 0 or after < 0:
        return None
    return PctChange(round(compute_pct_change(after, before), 4))


def _delta(after: float, before: float, share_scale: Optional[float]):
    """The change used in prose: percentage points for shares (always
    defined), else a percent change (None when it would mislead)."""
    if share_scale:
        return PointChange(round(compute_point_change(after, before, scale=share_scale), 4))
    return _pct(after, before)


def _dip(values: list[float]) -> Optional[tuple[int, int, str]]:
    """A series whose endpoints share a sign but that crossed zero in between
    (#59): (first, last) index of the stretch on the other side, and that
    side ("negative" or "positive"). An endpoint percent ("rose 140%") would
    hide it, so callers describe the crossing instead. None otherwise."""
    vals = [v for v in values if v == v]
    if len(vals) < 3:
        return None
    v0, v1 = vals[0], vals[-1]
    if v0 >= 0 and v1 >= 0 and min(vals) < 0:
        side, other = "negative", [i for i, v in enumerate(values) if v == v and v < 0]
    elif v0 <= 0 and v1 <= 0 and max(vals) > 0:
        side, other = "positive", [i for i, v in enumerate(values) if v == v and v > 0]
    else:
        return None
    return other[0], other[-1], side


# A row label that reads as a total: "Total", "Grand total", "All regions",
# and what a spreadsheet writes in German, French, Spanish, Italian and Dutch.
_TOTAL_RE = re.compile(r"^(?:all\b.*|overall|sum|(?:.*\W)?(?:sub)?totals?(?:\W.*)?|gesamt\w*|insgesamt|"
                       r"summe|totale|totaal|suma)$", re.IGNORECASE)


def _totals_in(table, named: set[Any]) -> list[Any]:
    """The columns of `table` (one row per period) that are the sum of the
    others in every period they have a value. The arithmetic decides, within
    what rounding every value can add up to. A name that says "total" (`named`)
    is evidence; without one it takes three periods, since one sum can be a
    coincidence (3 = 1 + 2)."""
    here = table.notna()
    count = here.sum(axis=1)
    decimals = next((d for d in range(6)
                     if float((table - table.round(d)).abs().max().max()) < 1e-7), 6)
    gap = (2 * table).sub(table.sum(axis=1), axis=0).abs()      # value - (sum - value)
    slack = (table.abs() * 1e-9).add(0.5 * 10.0 ** -decimals * count, axis=0)
    tight = slack.clip(upper=table.abs() * 0.005)
    enough = ~here.mul(count < 3, axis=0).any()                 # at least two others, always
    real = here.any() & (table.fillna(0) != 0).any()
    loose_ok = ((gap <= slack) | ~here).all() & enough & real
    tight_ok = ((gap <= tight) | ~here).all() & enough & real & (here.sum() >= 3)
    return [c for c in table.columns if (loose_ok[c] if c in named else tight_ok[c])]


# Where something happened is not how much of it there was (#137).
_COORD_NAME = re.compile(r"(?:^|[_\s-])(?:lat|latitude|lng|lon|longitude"
                         r"|[xy][_\s-]?coord(?:inate)?s?(?:[_\s-]*\(.*\))?)$", re.I)
# A number written as text that the cleaning could not read ("12 kg").
_NUMBERISH = re.compile(r"^[^\w]*\d[\d.,\s]*\D{0,6}$")


def _seasonal(keys: list[Any], values: list[float]) -> Optional[int]:
    """Whether a monthly (12) or quarterly (4) series repeats each year (#136):
    its months explain far more of it, around a straight trend, than chance
    would. None for anything else, or with under two years of periods."""
    if len(keys) < 8 or not all(hasattr(k, "month") and k.day == 1 for k in keys):
        return None
    at = [k.year * 12 + k.month - 1 for k in keys]
    gaps = sorted(b - a for a, b in zip(at, at[1:]))
    step = gaps[len(gaps) // 2]
    if step not in (1, 3):
        return None
    m, n = 12 // step, len(at)
    if n < 2 * m or at[-1] - at[0] < 24 - step:
        return None
    ys = [math.log(v) for v in values] if min(values) > 0 else [float(v) for v in values]
    # Season means and a straight trend, fitted together: each is taken
    # within the seasons first, so a trend does not leak into the months.
    groups: dict[int, list[int]] = {}
    for i, a in enumerate(at):
        groups.setdefault(a % 12, []).append(i)

    def fit(sets: list[list[int]]) -> float:
        """Residual sum of squares: one level per set, one shared slope."""
        dx, dy = [], []
        for ix in sets:
            mx, my = sum(at[i] for i in ix) / len(ix), sum(ys[i] for i in ix) / len(ix)
            dx += [at[i] - mx for i in ix]
            dy += [ys[i] - my for i in ix]
        sxx = sum(x * x for x in dx)
        slope = sum(x * y for x, y in zip(dx, dy)) / sxx if sxx else 0.0
        return sum((y - slope * x) ** 2 for x, y in zip(dx, dy))
    trend, both = fit([list(range(n))]), fit(list(groups.values()))
    k = len(groups)
    if k < 3 or n - k - 1 < 1 or trend <= 1e-12 * n:
        return None
    share = 1 - both / trend
    adjusted = 1 - (1 - share) * (n - 2) / (n - k - 1)
    f = (share / (k - 1)) / (max(1 - share, 1e-12) / (n - k - 1))
    return m if adjusted >= 0.4 and f >= (3 if m == 12 else 6) else None


def _levels(days: list[tuple[Any, int, float]]) -> dict[Any, tuple[float, float]]:
    """{period: (level, standard error)} from (period, weekday, value) days.

    A shop that shuts at weekends has the same quiet Sunday every week: that
    is a pattern, not chance, and counted as chance it hid a 50% rise (#142).
    So a period's level is the average of its weekdays' averages (a month with
    five Sundays is not lower for it), and its error comes from how days
    differ from others of the same weekday: within the period when it has
    each weekday twice or more (months), else from the weekday's usual share
    of its week. Periods with under five days are left out."""
    by: dict[Any, dict[int, list[float]]] = {}
    for p, wd, v in days:
        by.setdefault(p, {}).setdefault(wd, []).append(v)
    by = {p: ws for p, ws in by.items() if sum(map(len, ws.values())) >= 5}
    if not by:
        return {}
    avg = lambda xs: sum(xs) / len(xs)  # noqa: E731
    usual = set().union(*by.values())
    if all(set(ws) == usual and min(map(len, ws.values())) >= 2 for ws in by.values()):
        out = {}
        for p, ws in by.items():
            k, n = len(ws), sum(map(len, ws.values()))
            var = sum((v - avg(vs)) ** 2 for vs in ws.values() for v in vs) / (n - k)
            out[p] = (avg([avg(vs) for vs in ws.values()]),
                      (var * sum(1 / len(vs) for vs in ws.values())) ** 0.5 / k)
        return out
    plain = {p: avg([v for vs in ws.values() for v in vs]) for p, ws in by.items()}
    ratio = all(m > 0 for m in plain.values()) and all(v >= 0 for _, _, v in days)
    if len(by) < 3:
        ratio, habit = False, {wd: 0.0 for wd in usual}      # too few to know a habit
    else:
        seen: dict[int, list[float]] = {}
        for p, ws in by.items():
            for wd, vs in ws.items():
                seen.setdefault(wd, []).extend(v / plain[p] if ratio else v - plain[p]
                                               for v in vs)
        habit = {wd: avg(xs) for wd, xs in seen.items()}
    out = {}
    lost = (len(by) / (len(by) - 1)) if len(by) >= 3 else 1.0   # spent on the habit
    for p, ws in by.items():
        n = sum(map(len, ws.values()))
        flat = [(habit[wd], v) for wd, vs in ws.items() for v in vs]
        if ratio:
            share = sum(h for h, _ in flat) / n
            level = plain[p] / share if share > 0 else plain[p]
            var = sum((v - level * h) ** 2 for h, v in flat) / (n - 1)
        else:
            level = avg([v - h for h, v in flat])
            var = sum((v - h - level) ** 2 for h, v in flat) / (n - 1)
        out[p] = (level, (var * lost / n) ** 0.5)
    return out


_RANK_NAME = re.compile(r"(?:.+ )?rank(?:ing)?(?: \d{4})?|position|pos|place|placing|standing|rk")
_COUNTER_NAME = re.compile(r"unnamed \d+|#|index|idx|row|row (?:no|number|num|id)|no|nr|num|"
                           r"(?:s|sl|sr|serial) ?(?:no|number)|level 0|")


def _place_or_count(name: str, values: Any) -> str:
    """"a rank" or "a row number" when a whole-number column is one, by its
    name and, for a name that could be an amount (a price index), by its
    values counting 0, 1, 2... or 1, 2, 3..., once or over and over."""
    vals = values.dropna().tolist()
    if not vals or any(v != int(v) or v < 0 for v in vals):
        return ""
    said = " ".join(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).lower().replace("_", " ")
                    .replace(".", " ").replace("-", " ").replace(":", " ").split())
    if _RANK_NAME.fullmatch(said) and min(vals) >= 1:
        return "a rank"
    start = vals[0]
    if _COUNTER_NAME.fullmatch(said) and start in (0, 1) and len(vals) > 1 and vals[1] == start + 1 \
            and all(b in (a + 1, start) for a, b in zip(vals, vals[1:])):
        return "a row number"
    return ""


def _name_key(v: Any) -> str:
    return str(v).strip().rstrip(".").lower()


# Dates as spreadsheets and people write them (#99): 13/03/2023, 1/15/24,
# 13.03.2023, 03/2024, Jan-24, 2024-Jan, 15 Jan 2024, Jan 15, 2024. ISO dates
# and "Jan 2024" have their own rules.
_NUM_DATE = re.compile(r"^(\d{1,2})([/.-])(\d{1,2})\2(\d{4}|\d{2})$")
_NUM_MONTH = re.compile(r"^(\d{1,2})[/.-](\d{4})$")
_NAME_DATES = [
    (re.compile(r"^(?P<mon>[A-Za-z]{3,9})\.?[-/](?P<yy>\d{4}|\d{2})$"), "month-year"),
    (re.compile(r"^(?P<y>\d{4})[-/ ](?P<mon>[A-Za-z]{3,9})\.?$"), "year-month"),
    (re.compile(r"^(?P<d>\d{1,2})[-/ ](?P<mon>[A-Za-z]{3,9})\.?[-/ ,]+(?P<y>\d{4}|\d{2})$"),
     "day month year"),
    (re.compile(r"^(?P<mon>[A-Za-z]{3,9})\.? (?P<d>\d{1,2}),? (?P<y>\d{4})$"), "month day, year"),
]
_DATE_ORDERS = ("dmy", "mdy")
# A time after such a date (#143): "01/15/2026 03:22:10 PM", as open-data
# portals write it, or "15.01.2026 15:22".
_CLOCK = re.compile(r"^(?P<date>.*?\d)(?:,? +|T)(?P<h>\d{1,2}):(?P<m>\d{2})"
                    r"(?::(?P<s>\d{2})(?:\.\d+)?)?(?: ?(?P<half>[AaPp])\.?[Mm]\.?)?$")
_LOOKS_LIKE_DATE = re.compile(r"^\d{1,2}([/.-])\d{1,2}\1(?:\d{4}|\d{2})\b")


def _split_clock(v: str) -> Optional[tuple[str, tuple[int, int, int]]]:
    """("01/15/2026", (15, 22, 10)) for "01/15/2026 03:22:10 PM"; a value with
    no time is its midnight; None when the time is not one."""
    x = _CLOCK.match(v)
    if not x:
        return v, (0, 0, 0)
    h, m, s = int(x.group("h")), int(x.group("m")), int(x.group("s") or 0)
    if x.group("half"):
        if not 1 <= h <= 12:
            return None
        h = h % 12 + (12 if x.group("half").lower() == "p" else 0)
    return (x.group("date"), (h, m, s)) if h < 24 and m < 60 and s < 60 else None


def _year_of_yy(y: str) -> int:
    """A year as written: "2024", or "24" read as 2024 ("69" and up as 19xx,
    as Python's %y reads them)."""
    n = int(y)
    return n if len(y) == 4 else (2000 + n if n < 69 else 1900 + n)


def _make_date(y: int, m: int, d: int) -> Optional[tuple[int, int, int]]:
    import calendar
    if not (1 <= m <= 12 and 1000 <= y <= 2200):
        return None
    return (y, m, d) if 1 <= d <= calendar.monthrange(y, m)[1] else None


def _evenly_spaced(dates: list[tuple[int, int, int]]) -> bool:
    """Days, weeks, months, quarters or years in a row: the gaps between the
    distinct dates, in days or in months, are all the same."""
    import datetime as dt
    ds = sorted(set(dates))
    if len(ds) < 3:
        return False
    days = {(dt.date(*b) - dt.date(*a)).days for a, b in zip(ds, ds[1:])}
    if len(days) == 1:
        return True
    months = {(b[0] * 12 + b[1]) - (a[0] * 12 + a[1]) for a, b in zip(ds, ds[1:])}
    return len(months) == 1 and len({d for _, _, d in ds}) == 1


def _read_local_dates(values: list[str], order: str = "auto"
                      ) -> tuple[Optional[dict[str, tuple[int, int, int]]], str]:
    """({value: (year, month, day)}, how it was read) for a column of dates
    written the local way, or (None, why not) when it is not one, or when
    day-first and month-first both fit and nothing settles which ("" when it
    is not a date column at all). `order` is "dmy" or "mdy" to settle it."""
    vals = [v.strip() for v in values]
    if not vals:
        return None, ""

    def every(rx):
        out = []
        for v in vals:
            x = rx.match(v)
            if not x:
                return None
            out.append(x)
        return out

    m = every(_NUM_DATE)
    # With dots the year has four digits (13.03.2023): "1.13.10" is a version.
    if m and not any(x.group(2) == "." and len(x.group(4)) == 2 for x in m):
        readings = {}
        for o in _DATE_ORDERS:
            out = {}
            for v, x in zip(vals, m):
                a, b, y = int(x.group(1)), int(x.group(3)), _year_of_yy(x.group(4))
                got = _make_date(y, b, a) if o == "dmy" else _make_date(y, a, b)
                if got is None:
                    break
                out[v] = got
            else:
                readings[o] = out
        sep = m[0].group(2)
        shape = {"dmy": f"day{sep}month{sep}year", "mdy": f"month{sep}day{sep}year"}
        if order in readings:
            return readings[order], shape[order]
        if order in _DATE_ORDERS and readings:
            # The other reading fits: the values contradict what was asked.
            for v, x in zip(vals, m):
                a, b, y = int(x.group(1)), int(x.group(3)), _year_of_yy(x.group(4))
                if (_make_date(y, b, a) if order == "dmy" else _make_date(y, a, b)) is None:
                    return None, f"{v!r} is not a date read as {shape[order]}"
        if order in _DATE_ORDERS:
            return None, ""
        if len(readings) == 1:
            o = next(iter(readings))
            return readings[o], shape[o]
        if len(readings) == 2:
            even = [o for o in _DATE_ORDERS if _evenly_spaced(list(readings[o].values()))]
            if len(even) == 1:
                return readings[even[0]], shape[even[0]] + " (the reading that is evenly spaced)"
            return None, "ambiguous"
        return None, ""
    n = every(_NUM_MONTH)
    if n:
        out = {}
        for v, x in zip(vals, n):
            got = _make_date(int(x.group(2)), int(x.group(1)), 1)
            if got is None:
                return None, ""
            out[v] = got
        return out, "month/year"
    for rx, shape in _NAME_DATES:
        if not rx.match(vals[0]):
            continue
        out = {}
        for v in vals:
            x = rx.match(v)
            mon = _MONTH_NAMES.get(x.group("mon").lower()) if x else None
            if mon is None:
                break
            parts = x.groupdict()
            y = _year_of_yy(parts.get("y") or parts.get("yy"))
            got = _make_date(y, mon + 1, int(parts.get("d") or 1))
            if got is None:
                break
            out[v] = got
        else:
            return out, shape
    return None, ""


def _cycle_order(seen: list[str], index: dict[str, int], size: int) -> tuple[list[str], bool]:
    """Month (or weekday) names, one spelling each, in the order to draw
    them: the file's own order when it runs once round the cycle from
    wherever it starts (a fiscal year from April, a week from Sunday), and
    otherwise the calendar's. The flag says which (#116)."""
    nums = [index[_name_key(v)] for v in seen]
    steps = [(b - a) % size for a, b in zip(nums, nums[1:])]
    if all(s > 0 for s in steps) and sum(steps) < size:
        return list(seen), True
    return sorted(seen, key=lambda v: index[_name_key(v)]), False


def _spellings(values: Any) -> list[str]:
    """The distinct names in a column, first spelling of each, in file order."""
    first: dict[str, str] = {}
    for v in values:
        first.setdefault(_name_key(v), str(v).strip())
    return list(first.values())


def _week_label(k: Any, pd: Any) -> str:
    """A Monday-to-Sunday week as a date range: "Mar 2–8, 2026"."""
    e = k + pd.Timedelta(days=6)
    if k.year != e.year:
        return f"{k:%b} {k.day}, {k.year}–{e:%b} {e.day}, {e.year}"
    if k.month != e.month:
        return f"{k:%b} {k.day}–{e:%b} {e.day}, {e.year}"
    return f"{k:%b} {k.day}–{e.day}, {e.year}"


def _drift(v0: float, v1: float) -> str:
    return "rose" if v1 > v0 else "fell" if v1 < v0 else "held level"


# ---------- the drafter ----------

class _Drafter:
    def __init__(self, pd, df, *, title, theme, audience, mode, max_scenes, source,
                 opener=True, compare="auto", agg="auto", measure=None, dates="auto",
                 compare_periods="auto"):
        self.opener = opener
        self.measure = measure        # the column asked for (#133), or None: chosen
        self.compare_periods = compare_periods
        self.season: Optional[int] = None   # 12 or 4 when the measure repeats yearly (#136)
        self.dates = dates            # "auto", "dmy" or "mdy": how 03/04/2023 is read (#99)
        self.date_maps: dict[str, dict[str, Any]] = {}   # column -> {value: Timestamp}
        self.compare = compare
        self.agg_choice = agg
        self.agg = "sum"              # set by _plan: how repeated rows combine
        self.combined = False         # set by _plan: some rows were combined
        self.pd = pd
        self.raw = df
        self.title = title
        self.theme = theme
        self.audience = audience
        self.mode = mode
        self.max_scenes = max_scenes
        self.source = source.strip().rstrip(".") if source else None
        self.reasons: list[str] = []
        self.claims: list[dict[str, Any]] = []
        self.scene_list: list[dict[str, Any]] = []
        self.datasets: dict[str, list[dict[str, Any]]] = {}
        self.js: dict[str, str] = {}
        self.featured: set[str] = set()   # labels already headlined by a scene
        # Labels whose change a scene has already stated (#126): the opener
        # names its leader for its share, which is not its change.
        self.changed: set[str] = set()
        self.series_melt = False          # wide-by-series table melted to long
        self.totals: set[Any] = set()     # columns of a melted table that sum the others
        self.cleaning: list[str] = []     # what _coerce_numeric_text changed
        self.daily = False                # time labels are calendar days
        self.intraday = False             # time labels are times of day (#129)
        self.rate_scale: Optional[float] = None   # set by _plan; see #111
        # How line and panel recipes read the time axis: ISO dates, or None for
        # labels drawn in row order (month names without a year, #116).
        self.x_parse: Optional[str] = "%Y-%m-%d"
        self.per_day = False              # values are averages per day of each period (#115)
        self.day_sums = False             # ...and each day is several rows added up (#147)
        self.row_means = False            # days of several rows, averaged
        # {category, or None for the whole: {period: (average, standard error)}}
        # when each value is an average of days: what ordinary variation is (#122).
        self.spread: dict[Optional[str], dict[Any, tuple[float, float]]] = {}
        self.plain: dict[Optional[str], dict[Any, float]] = {}    # the averages as told
        self.steady: list[str] = []       # what was not worded as a change
        self.blank_names: set[str] = set()   # "Not recorded": the rows with no category
        self.time_notes: list[str] = []   # how the time column was read, for explain()
        # A shorter period name for chart axes, where the prose's own is too
        # long to fit ("Mar 9" for the week of Mar 9–15, 2026); None: the same.
        self.axis_label = None

    # ----- profiling -----

    def _profile_column(self, s) -> ColumnProfile:
        pd = self.pd
        name = str(s.name)
        nonnull = s.dropna()
        card = int(nonnull.nunique())
        tokens = set(re.split(r"[^a-z0-9]+", name.lower())) - {""}
        n = len(s)

        if card <= 1:
            return ColumnProfile(name, "constant", card)
        if pd.api.types.is_datetime64_any_dtype(s):
            return ColumnProfile(name, "temporal", card, "datetime")
        if pd.api.types.is_bool_dtype(s):
            return ColumnProfile(name, "categorical", card)
        if pd.api.types.is_numeric_dtype(s):
            integral = bool((nonnull == nonnull.round()).all())
            if integral and tokens & _TIME_TOKENS and nonnull.between(1000, 2200).all():
                return ColumnProfile(name, "temporal", card, "year")
            if integral and card >= 3 and nonnull.between(1800, 2100).all() \
                    and not tokens & _ID_TOKENS:
                # No time-like name, but the values are evenly spaced years
                # (2015, 2016, ... or 2000, 2005, ...): a measure almost never is.
                gaps = set(pd.Series(sorted(nonnull.unique())).diff().dropna().astype(int))
                if len(gaps) == 1 and next(iter(gaps)) <= 10:
                    return ColumnProfile(name, "temporal", card, "year (from values)")
            if tokens & _ID_TOKENS:
                return ColumnProfile(name, "id", card)
            if integral and _CODE_NAME.search(name) and not _LINES_OF_CODE.search(name):
                return ColumnProfile(name, "id", card, "a code")
            if integral and card == n and n > 12:
                ordered = sorted(nonnull.astype("int64").tolist())
                if ordered == list(range(ordered[0], ordered[0] + n)):
                    return ColumnProfile(name, "id", card, "row counter")
            if _COORD_NAME.search(name):
                return ColumnProfile(name, "id", card, "a coordinate")
            if integral and nonnull.between(1800, 2100).all():
                # Every value could be a year (the year a shop opened): such a
                # column is charted only when no other number is (#133).
                return ColumnProfile(name, "measure", card, "years only")
            return ColumnProfile(name, "measure", card)
        # strings / objects / categories
        as_str = nonnull.astype(str)
        if as_str.str.match(_YEAR_STR).all() and as_str.astype(int).between(1000, 2200).all():
            return ColumnProfile(name, "temporal", card, "year")
        if as_str.str.match(_DATE_STR).all():
            try:
                pd.to_datetime(as_str)
                return ColumnProfile(name, "temporal", card, "datetime")
            except (ValueError, TypeError):
                pass
        local = self._local_date_column(name, list(pd.unique(as_str)))
        if local is not None:
            return local
        if as_str.str.strip().str.match(_QUARTER_STR).all():
            return ColumnProfile(name, "temporal", card, "quarter")
        if as_str.str.strip().str.match(_MONTH_STR).all():
            try:
                pd.to_datetime(as_str.str.strip(), format="mixed")
                return ColumnProfile(name, "temporal", card, "month")
            except (ValueError, TypeError):
                pass
        # "Jan", "Feb", "Mar": a time axis, even without a year (#116). Ranked
        # as categories they drew a rising year as falling bars.
        names = pd.Series(as_str.unique()).map(_name_key)    # each distinct value once
        if names.isin(_MONTH_NAMES).all() and names.map(_MONTH_NAMES).nunique() >= 2:
            return ColumnProfile(name, "temporal", card, "month name")
        # Weekdays are categories, but drawn in the week's order, not ranked.
        if names.isin(_WEEKDAY_NAMES).all() and names.map(_WEEKDAY_NAMES).nunique() >= 2:
            return ColumnProfile(name, "categorical", card, "weekday")
        if tokens & _ID_TOKENS or (card == n and n > 50):
            return ColumnProfile(name, "id", card)
        return ColumnProfile(name, "categorical", card)

    def _local_date_column(self, name: str, values: list[str]) -> Optional[ColumnProfile]:
        """A text column of dates written the local way (#99) is the time
        axis: 13/03/2023 is day first, 01/15/2024 month first, decided from
        the values and said in explain(). When both readings fit every value
        and only one is evenly spaced, that one is taken; when nothing
        settles it, the column stays text and explain() names the option."""
        pd = self.pd
        values = [v.strip() for v in values]
        clocks = {v: _split_clock(v) for v in values}
        timed = all(clocks.values()) and any(c[0] != v for v, c in clocks.items())
        if timed:
            dates, how = _read_local_dates(list(dict.fromkeys(
                c[0] for c in clocks.values())), self.dates)
            # A time belongs to a day: "Jan 2024 10:30" is not a date.
            got = ({v: dates[d] + t for v, (d, t) in clocks.items()}
                   if dates is not None and "day" in how else None)
            how = how + ", with the time" if got is not None else how if dates is None else ""
        else:
            got, how = _read_local_dates(values, self.dates)
        if got is None:
            like = [v for v in values if _LOOKS_LIKE_DATE.match(v)]
            if not how and len(like) < len(values) and len(like) >= 0.8 * len(values):
                odd = next(v for v in values if not _LOOKS_LIKE_DATE.match(v))
                note = (f"(note) {name}: most values look like dates, but {odd!r} does not, so "
                        "it is read as text; fix or remove such rows to get a time axis")
                if note not in self.time_notes:
                    self.time_notes.append(note)
            if how == "ambiguous":
                note = (f"(note) {name}: every value reads as a date day first or month first "
                        f"({values[0]!r}), so it is not read as one; pass dates=\"dmy\" / "
                        "--dates dmy or dates=\"mdy\" / --dates mdy")
                if note not in self.time_notes:
                    self.time_notes.append(note)
            elif how:
                raise ValueError(f"dates={self.dates!r}, but in {name} {how}. Leave dates out "
                                 "to decide from the values.")
            return None
        self.date_maps[name] = {v: pd.Timestamp(*d) for v, d in got.items()}
        first = min(got, key=lambda v: got[v])
        when = pd.Timestamp(*got[first])
        said = (f"{when:%b} {when.day}, {when.year}" if "day" in how
                else f"{when:%b} {when.year}")
        note = f"(note) {name}: read as {how} ({first!r} is {said})"
        if note not in self.time_notes:
            self.time_notes.append(note)
        return ColumnProfile(name, "temporal", len(got), "local date")

    def _profile(self, df) -> list[ColumnProfile]:
        prof = [self._profile_column(df[c]) for c in df.columns]
        # A rank or a row number beside an amount is not one (#144): last
        # place "led", and 300% higher than first.
        found = {p.name: _place_or_count(p.name, df[p.name]) for p in prof
                 if p.role == "measure" and p.name != self.measure}
        if any(p.role == "measure" and not found.get(p.name) and p.detail != "years only"
               for p in prof):
            for p in prof:
                if found.get(p.name):
                    p.role, p.detail = "id", found[p.name]
                    note = (f"(note) {p.name}: {found[p.name]}, not an amount, so it is not added "
                            f"up or compared (measure=\"{p.name}\" / --measure \"{p.name}\" "
                            "to chart it)")
                    if note not in self.time_notes:
                        self.time_notes.append(note)
        # Month names are the time axis only when no other column is: beside a
        # year column they are the months of each year, compared year on year.
        if sum(p.role == "temporal" for p in prof) > 1:
            for p in prof:
                if p.detail == "month name":
                    p.role, p.detail = "categorical", ""
        return prof

    def _normalize(self):
        """Profile, and melt wide tables to long via prep.to_long()."""
        pd = self.pd
        df = self.raw.copy()
        df.columns = [str(c) for c in df.columns]
        df = self._trim_spaces(df)
        df = self._coerce_numeric_text(df)
        df = self._fiscal_years(df)
        df = self._year_of_a_date(df)
        df = self._date_parts(df)
        prof = self._profile(df)
        by_role = lambda role: [p.name for p in prof if p.role == role]  # noqa: E731
        measures, cats, times = by_role("measure"), by_role("categorical"), by_role("temporal")
        shape = f"{len(df)} rows x {len(df.columns)} columns"
        if self.measure is not None:
            return df, self._ask_for(df, prof), f"{shape}, long format"
        if self.agg_choice == "count" or self._only_rows_to_count(df, prof):
            counted = self._count_rows(df, prof)
            if counted is not None:
                return counted, self._profile(counted), f"{shape}, one row per record; counted"

        # Wide by period: one column per year ("label", "2019", "2024").
        year_cols = [m for m in measures if _YEAR_STR.match(m) and 1000 <= int(m) <= 2200]
        if len(year_cols) >= 2 and not times:
            ids = [c for c in df.columns if c not in year_cols and c in cats + by_role("id")]
            var = "year" if "year" not in df.columns else "period"
            long = pd.DataFrame.from_records(
                to_long(df, id_vars=ids, value_vars=year_cols, var_name=var, value_name="value"))
            return long, self._profile(long), (
                f"{shape}, wide by period (one column per year: {', '.join(year_cols)}); "
                f"melted to long with to_long() -> {var}, value")

        # Wide by series: one time column, several comparable measures, no category.
        if len(times) == 1 and not cats and len(measures) >= 2:
            medians = [float(df[m].abs().median()) for m in measures]
            lo, hi = min(medians), max(medians)
            if lo > 0 and hi / lo <= 1000:
                # Separate columns are separate series (Signups, Churn): never
                # sum them, follow the largest instead.
                self.series_melt = True
                long = pd.DataFrame.from_records(
                    to_long(df, id_vars=times, value_vars=measures,
                            var_name="series", value_name="value"))
                return long, self._profile(long), (
                    f"{shape}, wide by series (one column per series: {', '.join(measures)}); "
                    "melted to long with to_long() -> series, value")
            shape += " (several measures on different scales; using the first)"
        return df, prof, f"{shape}, long format"

    def _only_rows_to_count(self, df, prof) -> bool:
        """A table with no column of amounts, one row per thing that happened
        (a complaint, a visit): how many rows there are is the number (#137)."""
        if self.agg_choice != "auto" or len(df) < 2:
            return False
        pd = self.pd
        if any(p.role == "measure" and p.detail != "years only" for p in prof):
            return False
        for p in prof:
            col = df[p.name].dropna()
            if p.role == "constant" and pd.api.types.is_numeric_dtype(col) and len(col):
                return False                 # an amount that never varies: say that instead
            if p.role in ("categorical", "id") and p.detail == "" and len(col) and not \
                    pd.api.types.is_numeric_dtype(col):
                # Amounts the cleaning could not read ("12 kg") are a problem
                # to report, not one to count around.
                if float(col.astype(str).str.match(_NUMBERISH).mean()) >= 0.5 and not (
                        set(re.split(r"[^a-z0-9]+", p.name.lower())) & _ID_TOKENS):
                    return False
        return True

    def _count_rows(self, df, prof):
        """Rows per period and category, as a table with an additive measure.
        A period inside the range with no rows is 0, not a gap: in a list of
        records, no row means none happened. None when every count would be
        the same single row (a table of things, not of events)."""
        pd = self.pd
        times = [p for p in prof if p.role == "temporal"]
        cats = [p for p in prof if p.role == "categorical"]
        cats.sort(key=lambda p: (not 2 <= p.cardinality <= 12, p.cardinality))
        T = times[0] if times else None
        if T is not None:                    # a hundred lines over time is not a chart
            cats = [p for p in cats if p.cardinality <= 12]
        C = cats[0].name if cats else None
        asked = self.agg_choice == "count"
        if T is None and C is None:
            if asked:
                raise ValueError("agg=\"count\" counts rows per date or category, and the table "
                                 f"has neither. Columns: {', '.join(p.describe() for p in prof)}")
            return None
        name = next(n for n in ("records", "rows counted", "number of records")
                    if n not in df.columns)
        work = df[[c for c in (T.name if T else None, C) if c]].copy()
        undated = 0
        if C is not None:
            work[C] = work[C].map(lambda v: "Not recorded" if v != v or v is None else v)
        if T is not None:
            undated = int(work[T.name].isna().sum())
            work = work.dropna(subset=[T.name])
            state = (self.daily, self.intraday, self.x_parse, self.axis_label,
                     list(self.time_notes))
            keys, _, _ = self._time_keys(work[T.name], T.detail)
            (self.daily, self.intraday, self.x_parse, self.axis_label, notes) = state
            self.time_notes[:] = notes
            stamped = hasattr(keys.iloc[0], "month")
            freq, show = None, None
            if stamped:
                days = keys.dt.normalize()
                if T.detail == "quarter":
                    freq, show = "QS", lambda k: f"{k.year} Q{(k.month - 1) // 3 + 1}"
                elif bool((keys == days).all()) and bool((days.dt.day == 1).all()):
                    freq = "YS" if bool((days.dt.month == 1).all()) else "MS"
                    show = lambda k: k.strftime("%Y-%m-%d")      # noqa: E731
                elif days.nunique() >= 3:
                    keys, freq = days, "D"
                    show = lambda k: k.strftime("%Y-%m-%d")      # noqa: E731
                else:                        # a day or two of events: by the hour
                    keys, freq = keys.dt.floor("h"), "h"
                    show = lambda k: k.strftime("%Y-%m-%dT%H:%M")    # noqa: E731
                every = list(pd.date_range(keys.min(), keys.max(), freq=freq))
            elif T.detail.startswith("year"):
                every = list(range(int(keys.min()), int(keys.max()) + 1))
                show = int
            else:                            # month names: only those the file has
                back = dict(zip(keys, work[T.name]))
                every, show = sorted(back), back.get
            work[T.name] = keys
        if T is None:
            out = work.groupby(C, sort=False).size().rename(name).reset_index()
        elif C is None:
            out = work.groupby(T.name).size().reindex(every, fill_value=0).rename(name)
            out = out.rename_axis(T.name).reset_index()
        else:
            out = (work.groupby([T.name, C]).size().unstack(C, fill_value=0)
                   .reindex(every, fill_value=0).rename_axis(T.name).stack()
                   .rename(name).reset_index())
        if T is not None:
            out[T.name] = out[T.name].map(show)
        # One row for each thing (a list of cities), not for each event. A quiet
        # log also has at most one row a day, but it has days with none.
        if not asked and int(out[name].max()) <= 1 and (
                out[name].nunique() < 2 or len(work) < 10):
            return None
        if out[name].nunique() < 2:
            raise ValueError(f"There is nothing to compare: every {C or T.name} has the same "
                             f"number of rows ({int(out[name].iloc[0]):,}).")
        by = " and ".join(c for c in (T.name if T else None, C) if c)
        ids = [p.name for p in prof if p.detail in ("a code", "a coordinate", "years only")]
        why = ("as asked" if asked else
               f"no column of amounts ({', '.join(ids[:4])} "
               + ("is a code, year or coordinate)" if len(ids) == 1 else
                  "are codes, years or coordinates)") if ids else "no column of amounts")
        self.time_notes.append(
            f"(note) {why}, so the rows are counted by {by}: {len(work):,} records"
            + (f"; {undated:,} with no {T.name} left out" if undated else "")
            + ("" if asked else "; pass measure= / --measure to chart a column instead"))
        self.agg_choice = "sum"              # counts add up
        return out

    def _ask_for(self, df, prof):
        """measure= names the column the story is about (#133): it is the
        measure whatever its name or values say, and no table is melted, since
        melting would replace it with a "value" column of every series."""
        pd = self.pd
        p = next(p for p in prof if p.name == self.measure)
        col = df[p.name]
        if not pd.api.types.is_numeric_dtype(col) or pd.api.types.is_bool_dtype(col):
            seen = col.dropna()
            such = f", such as {str(seen.iloc[0])!r}" if len(seen) else ""
            raise ValueError(f"measure={p.name!r} holds text, not numbers{such}, so there is "
                             "nothing to add up or compare.")
        if col.dropna().nunique() <= 1:
            raise ValueError(f"There is nothing to compare: {p.name} is the same in every row. "
                             "A chart needs a column of numbers that differ from row to row.")
        if p.role != "measure" or p.detail == "years only":
            was = {"id": "an identifier", "temporal": "the time axis",
                   "categorical": "a category"}.get(p.role, "a measure")
            p.detail = f"as asked; by itself read as {was}" if p.role != "measure" else "as asked"
            p.role = "measure"
        else:
            p.detail = "as asked"
        return prof

    def _trim_spaces(self, df):
        """Column names and text cells without the spaces around them (#120).
        A file written "year, region, sales" keeps a space in front of every
        name and value; the page cannot show it, and it put two spaces in the
        prose. A cell that is only spaces is blank."""
        pd = self.pd
        names = [c.strip() for c in df.columns]
        renamed = [(a, b) for a, b in zip(df.columns, names) if a != b]
        renamed = renamed if len(set(names)) == len(names) and all(names) else []
        if renamed:
            df.columns = names
        cells = []
        for c in df.columns:
            col = df[c]
            if not (pd.api.types.is_object_dtype(col) or pd.api.types.is_string_dtype(col)):
                continue
            seen = col.dropna().unique()
            fix = {v: (v.strip() or None) for v in seen
                   if isinstance(v, str) and (v != v.strip() or not v)}
            if fix:
                df[c] = col.map(lambda v: fix.get(v, v) if isinstance(v, str) else v)
                if any(v is not None for v in fix.values()):
                    cells.append(c)
        if renamed:
            shown = next(f"{a!r} is {b!r}" for a, b in renamed)
            self.cleaning.append(f"(cleaned) spaces around the column names trimmed ({shown})")
        if cells:
            self.cleaning.append(f"(cleaned) spaces around the text in {', '.join(cells[:4])}"
                                 f"{' and more' if len(cells) > 4 else ''} trimmed")
        return df

    def _fiscal_years(self, df):
        """"FY2019" is a year. Read as a name, six years were added up into
        one bar per department, and the years never mentioned."""
        for c in df.columns:
            col = df[c].dropna()
            if len(col) < 2 or self.pd.api.types.is_numeric_dtype(col):
                continue
            text = col.astype(str).str.strip()
            if text.str.fullmatch(r"(?i)FY[ -]?(?:1\d|20)\d\d").all() and text.nunique() > 1:
                df[c] = df[c].map(lambda v: v if v != v or v is None else str(v).strip()[-4:])
                self.time_notes.append(f"(note) {c}: fiscal years ({text.iloc[0]}), read as years")
        return df

    def _year_of_a_date(self, df):
        """A year column beside a full date that it only repeats is left out,
        whichever comes first (#139): as the time axis it added two months of
        2025 up against twelve of 2024. A fiscal year, always the date's year
        or always that and the next, is the same column in other words."""
        pd = self.pd
        prof = [self._profile_column(df[c]) for c in df.columns]
        dates = [p for p in prof if p.role == "temporal"
                 and not p.detail.startswith("year") and p.detail != "month name"]
        for p in prof:
            if not (p.role == "temporal" and p.detail.startswith("year")) or p.name == self.measure:
                continue
            for d in dates:
                both = df[[p.name, d.name]].dropna()
                text = both[d.name].astype(str).str.strip()
                if d.detail == "quarter":
                    of = text.str.extract(r"(\d{4})")[0].astype(int)
                elif d.detail == "local date":
                    of = pd.to_datetime(text.map(self.date_maps[d.name])).dt.year
                elif d.detail == "month":
                    of = pd.to_datetime(text, format="mixed").dt.year
                else:
                    of = pd.to_datetime(both[d.name]).dt.year
                if of.nunique() == len(both[d.name].unique()):
                    continue                 # one date a year: neither is finer
                year = both[p.name].astype(str).str.replace(r"\.0$", "", regex=True).astype(int)
                off = set((year - of).unique().tolist())
                if off and (off <= {0, 1} or off <= {-1, 0}) and df[d.name].notna().all():
                    df = df.drop(columns=[p.name])
                    self.time_notes.append(
                        f"(left out) {p.name}: the {'year' if off == {0} else 'fiscal year'} of "
                        f"the date in {d.name}, which is the time axis")
                    break
        return df

    def _date_parts(self, df):
        """A date written in pieces is one time axis (#117). Beside a year
        column, a month (1 to 12, or "Jan"), a quarter (1 to 4, or "Q1"), a day
        of the month or an ISO week number is part of the date: summed as a
        measure, it made "Total month fell 87%" the story. The pieces become one
        column, "2022-01" or "2022 Q1", and explain() says so. A month number
        with no year is a month name (#116). A piece that cannot join a date
        (a day with no month, one beside a full date column) is left out."""
        pd = self.pd

        def tokens(c):
            return set(re.split(r"[^a-z0-9]+", str(c).lower())) - {""}

        def unit_of(c):
            col = df[c].dropna()
            if col.nunique() < 2:
                return None
            for unit, (names, top) in _DATE_PARTS.items():
                core = tokens(c) - (_PART_WORDS - names)
                if not core or not core <= names:
                    continue
                if pd.api.types.is_numeric_dtype(col) and not pd.api.types.is_bool_dtype(col):
                    if bool((col == col.round()).all()) and bool(col.between(1, top).all()):
                        return unit
                    continue
                text = col.astype(str).str.strip()
                if unit == "month" and text.map(_name_key).isin(_MONTH_NAMES).all():
                    return unit
                if unit == "quarter" and text.str.fullmatch(r"[Qq][1-4]").all():
                    return unit
            return None

        parts = {}
        for c in df.columns:
            unit = unit_of(c)
            if unit and unit not in parts:
                parts[unit] = c
        if not parts:
            return df
        prof = {c: self._profile_column(df[c]) for c in df.columns if c not in parts.values()}
        def one_year(c):                       # "year" is 2024 in every row
            v = pd.to_numeric(df[c].dropna().astype(str).str.strip(), errors="coerce")
            return bool(tokens(c) & {"year", "yr", "fy"}) and len(v) > 0 and bool(
                (v.notna() & v.between(1000, 2200) & (v == v.round())).all())

        years = [c for c, p in prof.items()
                 if (p.role == "temporal" and p.detail.startswith("year"))
                 or (p.role == "constant" and one_year(c))]
        dates = [c for c, p in prof.items() if p.role == "temporal" and not p.detail.startswith("year")]

        def number(c):
            col = df[c]
            if pd.api.types.is_numeric_dtype(col):
                return col.astype("Int64")
            text = col.astype(str).str.strip()
            if c == parts.get("month"):
                return text.map(lambda v: _MONTH_NAMES.get(_name_key(v))).astype("Int64") + 1
            return pd.to_numeric(text.str[-1], errors="coerce").astype("Int64")   # "Q3" -> 3

        def leave_out(units, why):
            nonlocal df
            for u in units:
                df = df.drop(columns=[parts[u]])
                self.time_notes.append(f"(left out) {parts[u]}: {why}, not a measure")

        if dates or len(years) > 1:
            leave_out(list(parts), f"a {'piece of the date in ' + dates[0] if dates else 'date piece'}")
            return df
        def as_labels(units):
            # No year to join: a month number is a month name (#116), and a
            # week, quarter or day number is a label ("Week 3"), never summed.
            for unit in units:
                c = parts[unit]
                if not pd.api.types.is_numeric_dtype(df[c]):
                    continue
                n = number(c)
                if unit == "month":
                    df[c] = n.map(lambda m: None if pd.isna(m) else _MONTH_ABBR[int(m) - 1])
                    self.time_notes.append(f"(note) {c}: month numbers, read as month names "
                                           "(1 is Jan)")
                else:
                    word = {"week": "Week ", "quarter": "Q", "day": "Day "}[unit]
                    df[c] = n.map(lambda v: None if pd.isna(v) else f"{word}{int(v)}")
                    self.time_notes.append(f"(note) {c}: {unit} numbers with no "
                                           f"{'year' if unit != 'day' else 'month'}, read as "
                                           f"labels ({word}{int(n.dropna().min())}), not a measure")

        if not years:
            as_labels(list(parts))
            return df

        Y = years[0]
        y = pd.to_numeric(df[Y].astype(str).str.strip().str.replace(r"\.0$", "", regex=True),
                          errors="coerce").astype("Int64")
        if "month" in parts:
            m = number(parts["month"])
            used, unit = ["month"], "month"
            joined = y.astype(str) + "-" + m.map(lambda v: f"{int(v):02d}" if pd.notna(v) else "")
            if "day" in parts:
                d = number(parts["day"])
                full = pd.to_datetime(joined + "-" + d.map(
                    lambda v: f"{int(v):02d}" if pd.notna(v) else ""), errors="coerce",
                    format="%Y-%m-%d")
                if full.notna().sum() == (y.notna() & m.notna() & d.notna()).sum():
                    joined, used, unit = full.dt.strftime("%Y-%m-%d"), ["month", "day"], "date"
            ok = y.notna() & m.notna()
        elif "quarter" in parts:
            q = number(parts["quarter"])
            joined = y.astype(str) + " Q" + q.astype(str)
            used, unit, ok = ["quarter"], "quarter", y.notna() & q.notna()
        elif "week" in parts:
            w = number(parts["week"])
            when = pd.to_datetime(y.astype(str) + "-W" + w.map(
                lambda v: f"{int(v):02d}" if pd.notna(v) else "") + "-1",
                format="%G-W%V-%u", errors="coerce")
            joined, used, unit, ok = when.dt.strftime("%Y-%m-%d"), ["week"], "week", when.notna()
        else:
            as_labels(list(parts))               # a day of the month, and no month
            return df
        name = unit if unit not in df.columns or unit in [parts[u] for u in used] else "period"
        keep = [c for c in df.columns if c not in [Y] + [parts[u] for u in used]]
        at = list(df.columns).index(Y)
        out = df[keep].copy()
        out.insert(min(at, len(keep)), name, joined.where(ok, None).astype(object))
        pieces = " + ".join([Y] + [parts[u] for u in used])
        how = {"month": "months", "date": "days", "quarter": "quarters",
               "week": "ISO weeks (Monday to Sunday)"}[unit]
        self.time_notes.append(f"(note) {pieces}: read together as one time axis of {how}, "
                               f"in a column named {name}")
        df = out
        leave_out([u for u in parts if u not in used], "a date piece that does not fit")
        return df

    def _coerce_numeric_text(self, df):
        """Text columns that are really numbers ("$1,200", "12%", one typo in
        a spreadsheet export) become numeric. Unparseable cells are dropped
        and reported in explain(), never silently guessed."""
        pd = self.pd
        for c in df.columns:
            s = df[c]
            if not (pd.api.types.is_object_dtype(s) or pd.api.types.is_string_dtype(s)):
                continue
            text = s.dropna().astype(str).str.strip()
            text = text[text != ""]
            if len(text) < 2:
                continue
            # Each distinct value is read once (#104): a column of 110,000 store
            # names holds a few hundred.
            seen = pd.Series(text.unique())
            if seen.str.match(_YEAR_STR).all() or seen.str.match(_DATE_STR).all() \
                    or seen.str.match(_QUARTER_STR).all():
                continue
            neg = seen.str.match(r"^\(.*\)$")            # accounting negatives: (5)
            bare = seen.str.replace(r"^\((.*)\)$", r"\1", regex=True).str.replace(
                _NUM_JUNK_BAR_COMMA, "", regex=True)
            # "14,3" is 14.3, not 143: a comma that is not followed by exactly
            # three digits cannot be a thousands separator (#97). A column in
            # which every comma could be one ("1,234") is read as before.
            comma = uses_decimal_comma(bare)
            cleaned = bare.map(from_decimal_comma) if comma else bare.str.replace(
                ",", "", regex=False)
            read = pd.to_numeric(cleaned, errors="coerce")
            read[neg] = -read[neg]
            nums = text.map(pd.Series(read.to_numpy(), index=seen.to_numpy()))
            ok = nums.notna()
            # One stray typo is tolerated even in a short column.
            if ok.sum() < 2 or (ok.mean() < NUMERIC_COERCE_MIN and (~ok).sum() > 1):
                continue
            bad = text[~ok]
            blanks = int(s.isna().sum() + (s.dropna().astype(str).str.strip() == "").sum())
            df[c] = nums.reindex(s.index)
            parts = []
            if len(bad):
                shown = ", ".join(repr(v) for v in bad.head(3))
                more = f" and {len(bad) - 3} more" if len(bad) > 3 else ""
                parts.append(f"{len(bad)} non-numeric value{'s' if len(bad) > 1 else ''} "
                             f"dropped ({shown}{more})")
            if blanks:
                parts.append(f"{blanks} blank{'s' if blanks > 1 else ''} skipped")
            how = (f"read as numbers, with a decimal comma ({decimal_comma_example(bare)})"
                   if comma else "read as numbers")
            note = f"{how}; {'; '.join(parts)}" if parts else how
            self.cleaning.append(f"(cleaned) {c}: {note}")
        return df

    # ----- time helpers -----

    def _time_keys(self, s, detail):
        """(keys, iso(key), label(key)) for a temporal column."""
        pd = self.pd
        if detail.startswith("year"):
            keys = s.astype(str).str.replace(r"\.0$", "", regex=True).astype(int)
            return keys, (lambda k: f"{int(k):04d}-01-01"), (lambda k: str(int(k)))
        if detail == "quarter":
            def qstart(v):
                m = _QUARTER_STR.match(str(v).strip())
                y, q = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
                return pd.Timestamp(int(y), 3 * (int(q) - 1) + 1, 1)
            keys = s.map(qstart)
            return (keys, (lambda k: k.strftime("%Y-%m-%d")),
                    (lambda k: f"Q{(k.month - 1) // 3 + 1} {k.year}"))
        if detail == "month name":
            # No year to make a date of: the key is the month's place in the
            # order drawn, and the charts take the names as written (#116).
            order, as_filed = _cycle_order(_spellings(s), _MONTH_NAMES, 12)
            at = {_name_key(v): i for i, v in enumerate(order)}
            keys = s.map(lambda v: at[_name_key(v)])
            self.x_parse = None
            name = str(s.name)
            note = (f"(note) {name}: month names with no year, read as one run of months "
                    + (f"in the file's order ({order[0]} to {order[-1]})" if as_filed else
                       f"from {order[0]} to {order[-1]}: the file is not in month order"))
            if note not in self.time_notes:
                self.time_notes.append(note)
            return keys, (lambda k: order[int(k)]), (lambda k: order[int(k)])
        if detail == "local date":
            # Never left to pandas, which reads 03/04/2023 month first without
            # saying so: the map was decided from the whole column (#99).
            keys = pd.to_datetime(s.astype(str).str.strip().map(self.date_maps[str(s.name)]))
        else:
            keys = (pd.to_datetime(s.astype(str).str.strip(), format="mixed")
                    if detail == "month" else pd.to_datetime(s))
        if getattr(keys.dt, "tz", None) is not None:
            keys = keys.dt.tz_localize(None)
        if bool((keys != keys.dt.normalize()).any()):
            # Readings with a time of day (meters, sensors, web traffic): two
            # readings of one day are two points, not one date (#129).
            self.daily = self.intraday = True
            secs = bool((keys.dt.second != 0).any())
            fmt = "%Y-%m-%dT%H:%M:%S" if secs else "%Y-%m-%dT%H:%M"
            clock = "%H:%M:%S" if secs else "%H:%M"
            self.x_parse = fmt
            one_day = keys.dt.normalize().nunique() == 1
            self.axis_label = ((lambda k: k.strftime(clock)) if one_day
                               else (lambda k: f"{k:%b} {k.day} {k.strftime(clock)}"))
            return (keys, (lambda k: k.strftime(fmt)),
                    (lambda k: f"{k.strftime(clock)} on {k:%b} {k.day}, {k.year}"))
        jan1 = bool(((keys.dt.month == 1) & (keys.dt.day == 1)).all())
        first = bool((keys.dt.day == 1).all())
        if jan1:
            label = lambda k: str(k.year)  # noqa: E731
        elif first:
            label = lambda k: k.strftime("%b %Y")  # noqa: E731
        else:
            self.daily = True
            label = lambda k: f"{k.strftime('%b')} {k.day}, {k.year}"  # noqa: E731
        return keys, (lambda k: k.strftime("%Y-%m-%d")), label

    def _whole_days(self, work, T: str, C: Optional[str], M: str, additive: bool, label, iso):
        """Readings taken through the day are compared a whole day at a time
        once there are three whole days or more (#129), as #115 does for days
        in weeks: 08:00 on one day against 19:00 a week later is the time of
        day, not a change. A day's value is its total for an additive measure
        (visits, kWh), else its average (a temperature). On a regular clock
        (most days have the same number of readings), a first or last day with
        fewer is partial and left out. With fewer than three whole days the
        readings stay as they are, labelled with their time.
        Returns (work, label, iso)."""
        pd = self.pd
        days = work["__t"].dt.normalize()
        stamps = work.groupby(days)["__t"].nunique()
        if len(stamps) == 1:
            d0 = stamps.index[0]
            self.time_notes.append(
                f"(note) {T}: {len(work['__t'].unique())} readings on {d0:%b} {d0.day}, "
                f"{d0.year}, so the story runs by time of day")
            return work, label, iso
        full = int(stamps.mode().iloc[0])
        regular = full > 1 and float((stamps == full).mean()) >= 0.6
        partial = []
        if regular:
            for at in (0, -1):
                if int(stamps.iloc[at]) < full:
                    partial.append(stamps.index[at])
        whole = [d for d in stamps.index if d not in partial]
        if len(whole) < 3:
            self.time_notes.append(
                f"(note) {T}: {len(work['__t'].unique())} readings over {len(stamps)} days, "
                "too few whole days to compare a day at a time, so each reading is "
                "labelled with its time")
            return work, label, iso
        keep = days.isin(whole)
        work = work[keep].copy()
        work["__t"] = days[keep]
        by = ["__t"] + ([C] if C else [])
        out = work.groupby(by)[M].agg("sum" if additive else "mean").reset_index()
        top = float(out[M].abs().max()) if len(out) else 0.0
        out[M] = out[M].round(1 if top >= 10 else 3)
        self.intraday = False
        self.x_parse = "%Y-%m-%d"
        self.axis_label = None
        label = lambda k: f"{k:%b} {k.day}, {k.year}"  # noqa: E731
        iso = lambda k: k.strftime("%Y-%m-%d")         # noqa: E731
        each = f"{full} a day" if regular else "a varying number a day"
        how = "its total" if additive else "its average"
        first, last = whole[0], whole[-1]
        note = (f"(note) {T}: readings through the day ({each}), so each whole day is "
                f"compared by {how} ({label(first)} to {label(last)}), not one reading "
                "against another")
        if partial:
            note += "; left out as partial: " + ", ".join(
                f"{label(d)} ({int(stamps[d])} of {full} readings)" for d in partial)
        self.time_notes.append(note)
        return out, label, iso

    def _whole_periods(self, work, T: str, C: Optional[str], M: str, additive: bool, label):
        """Daily rows over weeks or months are compared a whole month (or week)
        at a time, never one day against another (#115): a single day is mostly
        noise, and "rose 152%" between two days told a flat six months as a
        surge. Each period's value is its average per day, so a 28-day February
        does not read as a fall; months cut short at either end are left out.
        Returns (work with one row per period and category, label)."""
        pd = self.pd
        days = work["__t"].dt.normalize()
        distinct = pd.Series(sorted(days.unique()))
        if len(distinct) < 2 or distinct.diff().dropna().median() > pd.Timedelta(days=1):
            return work, label           # weekly or sparser rows are already periods
        # A weekday-only log is whole without its weekends: days of the week
        # it never has do not make the first or last period partial.
        seen = set(int(d) for d in days.dt.weekday.unique())
        first, last = distinct.iloc[0], distinct.iloc[-1]
        one = pd.Timedelta(days=1)
        for _ in range(6):
            if (first - one).weekday() in seen:
                break
            first -= one
        for _ in range(6):
            if (last + one).weekday() in seen:
                break
            last += one
        for grain in ("M", "W"):
            per = days.dt.to_period(grain)               # "W": Monday to Sunday
            whole = sorted(p for p in per.unique()
                           if p.start_time >= first and p.end_time.normalize() <= last)
            if len(whole) >= 3:
                break
        else:
            return work, label           # under three whole weeks: the days are the story
        keep = per.isin(whole)
        cut = sorted(set(per[~keep]))
        work = work[keep].copy()
        work["__t"] = per[keep].dt.start_time
        work["__d"] = days[keep]
        by = ["__t"] + ([C] if C else [])
        cells = work.groupby(["__d"] + ([C] if C else [])).size()
        if additive and int(cells.max()) > 1:
            # A log (one row per order or payment): a day with no row added
            # nothing, so each period's total is shared over all its days.
            ndays = work.groupby("__t")["__d"].nunique()
            out = work.groupby(by)[M].sum().reset_index()
            out[M] = out[M] / out["__t"].map(ndays)
            self.day_sums = True
            self._measure_spread(work, C, M, log=True, whole=True)
        else:
            self._measure_spread(work, C, M, log=False, whole=additive or C is None)
            # One row per day (and category): a missing day was not reported,
            # so each period's value is the average of the days it has.
            out = work.groupby(by)[M].mean().reset_index()
            self.row_means = int(cells.max()) > 1
            if C:
                missing = cells.unstack(C).isna()
                if missing.to_numpy().any():
                    at, col = (int(i[0]) for i in missing.to_numpy().nonzero())
                    d0, c0 = missing.index[at], missing.columns[col]
                    n = int(missing.to_numpy().sum())
                    self.time_notes.append(
                        f"(gap) {c0} has no {M} on {d0:%b} {d0.day}, {d0.year}"
                        + (f" (and {n - 1} more gaps)" if n > 1 else "")
                        + "; each average is over the days that report")
        self.per_day = additive
        top = float(out[M].abs().max()) if len(out) else 0.0
        out[M] = out[M].round(1 if top >= 10 else 3)
        self.daily = False
        unit = "month" if grain == "M" else "week (Monday to Sunday)"
        label = ((lambda k: k.strftime("%b %Y")) if grain == "M"
                 else (lambda k: _week_label(k, pd)))
        if grain == "W":
            self.axis_label = lambda k: f"{k:%b} {k.day}"
        how = ("the average of its rows" if self.row_means else
               "its total per day" if self.day_sums else
               "its average per day" if additive else "its average")
        note = (f"(note) {T}: {len(distinct)} days of rows, so each whole {unit} is compared "
                f"by {how} ({label(whole[0].start_time)} to {label(whole[-1].start_time)}), "
                "not one day against another")
        if cut:
            gone = [label(p.start_time) for p in cut]
            note += (f"; left out as partial: {', '.join(gone[:4])}"
                     + (f" and {len(gone) - 4} more" if len(gone) > 4 else ""))
        self.time_notes.append(note)
        if self.day_sums:
            self.time_notes.append(
                f"(note) a day has several rows, so they are added up"
                + ("" if self.agg_choice != "auto" else f": {M} is read as an amount that adds up")
                + f", and the story says \"{self._mname(M)}\" (pass agg=\"mean\" / --agg mean "
                "for the average row)")
        return out, label

    def _measure_spread(self, work, C: Optional[str], M: str, *, log: bool, whole: bool) -> None:
        """How far a period's average may be from its true level, from how much
        its own days differ: the standard error, for each category and, when
        the parts add up (`whole`), for their total. What a weekday always
        does is not chance, so it is taken out first (see _levels)."""
        if C is None:
            daily = work.groupby("__d")[M].agg("sum" if log else "mean").to_frame()
        else:
            daily = work.groupby(["__d", C])[M].agg("sum" if log else "mean").unstack(C)
        if log:
            daily = daily.fillna(0)              # a day with no row added nothing
        # Read once for every category (a year of 300 stores, #104).
        month = work.groupby("__d")["__t"].first().reindex(daily.index)
        of_day, weekday = list(month), [d.weekday() for d in daily.index]

        def averages(s) -> dict[Any, float]:
            return s.groupby(month).mean().to_dict()

        def by_period(s) -> dict[Any, tuple[float, float]]:
            return _levels([(p, wd, v) for p, wd, v in zip(of_day, weekday, s.tolist())
                            if v == v])
        if whole:
            total = daily.sum(axis=1, min_count=daily.shape[1])
            self.spread[None] = by_period(total)
            self.plain[None] = averages(total)
        if C is not None:
            for c in daily.columns:
                self.spread[str(c)] = by_period(daily[c])
                self.plain[str(c)] = averages(daily[c])

    def _unclear(self, who: Optional[str], a: Any, b: Any, *, picked: bool = False) -> bool:
        """Whether the difference between periods a and b is no larger than the
        days inside them would give with nothing going on (#122): under three
        standard errors, which chance passes about once in 370 comparisons
        (four when one end was `picked` for being the highest or the sharpest
        of many). The periods between count too: when a line through all of
        them climbs or falls that clearly, or every one is above the one
        before, the change is real though its two ends are noisy. False when
        there are no days to judge by."""
        seen = self.spread.get(who, {})
        if a not in seen or b not in seen:
            return False
        bar = 4 if picked else 3
        (m0, e0), (m1, e1) = seen[a], seen[b]
        gap = abs(m1 - m0)
        if gap <= 1e-9 * max(abs(m0), abs(m1)):
            # Level once each weekday counts the same: what is left is a month
            # with one more Sunday. Two equal averages are simply steady.
            r0, r1 = self.plain[who][a], self.plain[who][b]
            return abs(r1 - r0) > 1e-9 * max(abs(r0), abs(r1))
        if gap >= bar * (e0 * e0 + e1 * e1) ** 0.5:
            return False
        keys = [k for k in sorted(seen) if min(a, b) <= k <= max(a, b)]
        run = [seen[k] for k in keys]
        if picked or len(run) < 4:
            return True
        if self.season:
            # The line is fitted within each month of the year (Mays with
            # Mays), or it would follow the season (#142).
            of: dict[int, list[int]] = {}
            for i, k in enumerate(keys):
                of.setdefault(k.month, []).append(i)
            off = [i - sum(of[k.month]) / len(of[k.month]) for i, k in enumerate(keys)]
            lean = sum(o * m for o, (m, _) in zip(off, run))
            error = sum((o * e) ** 2 for o, (_, e) in zip(off, run)) ** 0.5
            return not (abs(lean) >= bar * error
                        and lean * (m1 - m0) * (1 if a <= b else -1) > 0)
        steps = [y[0] - x[0] for x, y in zip(run, run[1:])]
        if len(steps) >= 4 and (all(d > 0 for d in steps) or all(d < 0 for d in steps)):
            return False
        mid = (len(run) - 1) / 2
        lean = sum((i - mid) * m for i, (m, _) in enumerate(run))
        error = sum(((i - mid) * e) ** 2 for i, (_, e) in enumerate(run)) ** 0.5
        change = (m1 - m0) * (1 if a <= b else -1)
        return not (abs(lean) >= bar * error and lean * change > 0)

    @staticmethod
    def _uneven(keys: list[Any]) -> bool:
        """Whether an otherwise regular series has a hole in it, over which a
        step is not comparable with the others. Dates that are irregular by
        nature (when a record fell) have none."""
        try:
            gaps = sorted((b - a) / (keys[1] - keys[0]) for a, b in zip(keys, keys[1:]))
        except (TypeError, ZeroDivisionError):
            return False
        if not gaps:
            return False
        usual = gaps[len(gaps) // 2]
        regular = sum(abs(g - usual) <= 0.15 * abs(usual) for g in gaps) >= 0.75 * len(gaps)
        return regular and gaps[-1] >= 1.9 * usual

    def _say_steady(self, what: str, t0: str, t1: str) -> None:
        if what in self.steady:
            return
        self.steady.append(what)
        self.reasons.append(
            f"(note) {what}: the difference between {t0} and {t1} is within ordinary "
            "day-to-day variation (under 3 standard errors, with no steady trend), so it is not told as a rise or fall")

    def _start(self, keys: list[Any]) -> Any:
        """The period the last one is compared with: the first, or, when the
        measure repeats a pattern each year, the first in the same month (or
        quarter) as the last. January against July is the season, not a
        change (#136)."""
        if self.season:
            for k in keys[:-1]:
                if k.month == keys[-1].month:
                    return k
        return keys[0]

    def _find_season(self, T: str, M: str, periods: list[Any], values: list[float],
                     label) -> None:
        if self.compare_periods != "auto" or not all(v == v for v in values):
            return
        self.season = _seasonal(periods, values)
        if self.season:
            start = self._start(periods)
            unit = "month" if self.season == 12 else "quarter"
            if start == periods[0]:
                return           # the first period is the same month already
            self.reasons.append(
                f"(note) {M} repeats a pattern each year, so {label(periods[-1])} is compared "
                f"with the same {unit} of the first year that has it ({label(start)}), not with "
                f"{label(periods[0])} (compare_periods=\"first-last\" / --compare-periods "
                "first-last to change)")

    def _subject(self, M: str, *, total: bool) -> str:
        """How the measure is named in a headline: "Total orders", or, when
        each period is its average per day, "Average daily orders" (one row a
        day) or "Total orders per day" (a day's rows added up, #147)."""
        if self.per_day:
            return _sentence_case(self._mname(M))
        return f"Total {_humanize(M)}" if total else _sentence_case(self._mname(M))

    def _mname(self, M: str) -> str:
        """The measure as the story names it. When rows were combined, the
        name says how: "total salary" or "average salary", so a sum is never
        worded as each group's own value (#123)."""
        name = _humanize(M)
        tokens = set(re.split(r"[^a-z0-9]+", M.lower()))
        if self.day_sums:
            return f"{name if tokens & _SUM_WORDS else f'total {name}'} per day"
        if self.per_day:
            return f"average daily {name}"
        if not self.combined and not self.row_means:
            return name
        if self.agg == "sum":
            return name if tokens & _SUM_WORDS else f"total {name}"
        return name if tokens & _MEAN_WORDS else f"average {name}"

    def _named(self, label: str, M: str) -> str:
        """'North sales', or "North's total sales" once the name says how
        rows were combined."""
        m = self._mname(M)
        return f"{label} {m}" if m == _humanize(M) else f"{_poss(label)} {m}"

    def _note_combined(self, work, keys: list[str], M: str, by: str) -> None:
        """Record whether rows share a key, and say how they were combined."""
        self.combined = bool(len(work)) and bool(work.duplicated(subset=keys).any())
        self.reasons = [r for r in self.reasons if not r.startswith("(note) rows that share ")]
        if not self.combined or self.per_day:
            return
        how = ("added up" if self.agg == "sum" else "averaged")
        other = "mean" if self.agg == "sum" else "sum"
        why = ("" if self.agg_choice != "auto" else
               f": {M} is an amount that adds up" if self.agg == "sum" else
               f": {M} is a level each row has, which adds up to nothing")
        self.reasons.append(
            f"(note) rows that share {'an' if by[:1].lower() in 'aeiou' else 'a'} {by} "
            f"are {how}{why}, and the story says "
            f"\"{self._mname(M)}\" (pass agg=\"{other}\" / --agg {other} to change)")

    def _at(self, label: str) -> str:
        """'in 2024', 'in Mar 2024', 'on Mar 2, 2024', 'at 08:00 on Mar 2, 2024'."""
        return f"{'at' if self.intraday else 'on' if self.daily else 'in'} {label}"

    # ----- claims -----

    def _claim(self, cid: str, text: str, value: float, scene: str, *,
               kind: str = "auto", src: Optional[dict[str, Any]] = None) -> str:
        """`src` is the claim's `from`: how the value follows from the scene's
        dataset, so bundle and vet recompute it when the data changes (#38)."""
        c = compute_claim(id=cid, text_template=_esc(_sentence_case(text)), value=value,
                          scene=scene, kind=kind, from_=src)
        self.claims.append(c)
        return c["text"]

    def _share_claim(self, cid: str, text: str, share: float, scene: str,
                     src: Optional[dict[str, Any]] = None) -> str:
        # A share is not a change, so it carries no "ratio"/"pct" unit: the
        # vetter reads a unit-less 0..1 value as a share and checks "N%" against
        # value x 100. (compute_claim would warn on the untagged float.)
        text = _sentence_case(text)
        c = {"id": cid, "text": text, "value": round(float(share), 6), "scene": scene}
        if src is not None:
            c["from"] = src
        self.claims.append(c)
        return text

    # ----- scene builders -----

    def _source_line(self) -> str:
        return f"Source: {self.source}." if self.source else ""

    def _add_scene(self, recipe: str, scene: dict[str, Any], rows: list[dict[str, Any]]) -> None:
        sid = scene["id"]
        key = sid.removeprefix("scene-")
        scene = {"kind": "simple", "dataset": key, "source_line": self._source_line(), **scene}
        scene = {k: v for k, v in scene.items() if v not in (None, "")}
        self.scene_list.append(scene)
        self.datasets[key] = [{k: _clean(v) for k, v in r.items()} for r in rows]
        self.js[sid] = recipe_js(recipe, sid)

    def _line_scene(self, T, M, series, iso, label, subject: str, why: str, *,
                    proper: bool = False, share_scale: Optional[float] = None,
                    who: Optional[str] = None) -> bool:
        """series: list of (key, value), sorted by key. `proper` means the
        subject starts with a data label, so it keeps its case mid-sentence.
        `share_scale` (1 or 100) marks the measure as a share, compared in
        percentage points."""
        sid = "scene-trend"
        in_text = subject if proper else subject[:1].lower() + subject[1:]
        pts = [(k, float(v)) for k, v in series if v == v]
        if len(pts) < 3:
            return False
        (k0, v0), (k1, v1) = pts[0], pts[-1]
        t0, t1 = label(k0), label(k1)
        values = [v for _, v in pts]
        headline, commentary, ipk, peak_drop = self._trend_text(
            pts, label, subject, share_scale, sid,
            at=lambda k: {"sum": M, "where": {T: iso(k)}}, who=who)

        alt = (f"Line chart of {in_text} from {t0} to {t1}: "
               f"it goes from {_fmt_value(v0)} to {_fmt_value(v1)}")
        annotation = None
        dip = None if share_scale else _dip(values)
        if dip is not None:
            lo_i = (min if dip[2] == "negative" else max)(range(len(values)),
                                                           key=values.__getitem__)
            alt += (f", {'dipping' if dip[2] == 'negative' else 'rising'} to "
                    f"{_fmt_value(values[lo_i])} in {label(pts[lo_i][0])}")
            annotation = {"x": iso(pts[lo_i][0]), "y": _clean(values[lo_i]),
                          "text": f"{'Low' if dip[2] == 'negative' else 'High'}: "
                                  f"{_fmt_value(values[lo_i])}"}
        elif peak_drop:
            alt += f", peaking at {_fmt_value(values[ipk])} in {label(pts[ipk][0])}"
            annotation = {"x": iso(pts[ipk][0]), "y": _clean(values[ipk]),
                          "text": f"Peak: {_fmt_value(values[ipk])}"}
        self._add_scene("line-reveal", {
            "id": sid, "headline": headline, "commentary": commentary, "alt": alt + ".",
            "config": {"x": T, "y": M, "parse": self.x_parse, "format": _d3_format(values)},
            "annotation": annotation,
        }, [{T: iso(k), M: v} for k, v in pts])
        self.reasons.append(f"scene-trend: line-reveal over {T} x {M} -- {why}")
        return True

    def _total_or_leader(self, T, C, M, wide, periods, iso, label, last_vals) -> bool:
        """The summed total over time, but only where it is a real total (#19).
        A period missing one category undercounts, so the total keeps only the
        periods where every category reports. With fewer than 3 such periods it
        follows the largest category instead. Either way explain() names the gap."""
        # One pass over the whole table (#104): a cell at a time took 12 s on
        # 110,000 rows. A period the table lacks is a gap in every column.
        cells = wide.reindex(periods).isna().to_numpy()
        gaps = int(cells.sum())
        why = f"time series detected; {M} summed across {C} per {T}"
        if not gaps:
            return self._line_scene(T, M, list(wide.sum(axis=1).loc[periods].items()), iso,
                                    label, self._subject(M, total=True), why)
        at, col = (int(i[0]) for i in cells.nonzero())       # the first, period by period
        c, t = str(wide.columns[col]), label(periods[at])
        more = f" (and {gaps - 1} more gaps)" if gaps > 1 else ""
        complete = [p for p, gap in zip(periods, cells.any(axis=1)) if not gap]
        if len(complete) >= 3:
            span = f"{label(complete[0])} to {label(complete[-1])}"
            dropped = [label(p) for p in periods if p not in complete]
            self.reasons.append(
                f"(gap) {c} has no {M} in {t}{more}; the total covers only periods where "
                f"every {C} reports ({span}; left out: {', '.join(dropped[:4])}"
                f"{', ...' if len(dropped) > 4 else ''}).")
            totals = wide.loc[complete].sum(axis=1)
            return self._line_scene(T, M, list(totals.items()), iso, label,
                                    self._subject(M, total=True),
                                    why + f", complete periods only ({span})")
        leader = str(last_vals.idxmax())
        self.featured.add(leader)
        self.changed.add(leader)
        self.reasons.append(
            f"(gap) {c} has no {M} in {t}{more}; a summed total would undercount, so the "
            f"trend follows the largest {C} ({leader}) instead.")
        return self._line_scene(
            T, M, list(wide[last_vals.idxmax()].items()), iso, label,
            self._named(leader, M),
            f"time series detected; {M} has gaps across {C}, so it follows the largest {C} "
            f"in {label(periods[-1])} ({leader})", proper=True, who=leader)

    def _trend_text(self, pts, label, subject: str, share_scale, sid: str, *, at,
                    who: Optional[str] = None):
        """Headline + commentary for a series of (key, value) points, with
        their claims registered against scene `sid`. `at(key)` is the operand
        (see prep.claim_from) that reads that point back from the scene's
        dataset. Returns (headline, commentary, index of the peak, whether a
        drop from the peak is told)."""
        def src(after, before):
            if share_scale:
                return {"op": "pp", "after": at(after), "before": at(before),
                        "scale": share_scale}
            return {"op": "pct", "after": at(after), "before": at(before)}

        k0 = self._start([k for k, _ in pts])
        v0 = next(v for k, v in pts if k == k0)
        k1, v1 = pts[-1]
        t0, t1 = label(k0), label(k1)
        values = [v for _, v in pts]
        change = _delta(v1, v0, share_scale)
        dip = None if share_scale else _dip(values)
        if dip is not None:
            change = None    # an endpoint percent would hide the crossing (#59)
        unclear = dip is None and self._unclear(who, k0, k1)
        crossed = None   # the last period where the series crossed zero
        for i in range(1, len(values)):
            if (values[i - 1] >= 0 > values[i]) or (values[i - 1] <= 0 < values[i]):
                crossed = i
        if dip is not None:
            i0, _, side = dip
            back = "recovered to" if side == "negative" else "was back to"
            headline = _sentence_case(
                f"{subject} turned {side} {self._at(label(pts[i0][0]))} and {back} "
                f"{_fmt_value(v1)} by {t1}")
        elif unclear:
            headline = _sentence_case(f"{subject} showed no clear change between {t0} and {t1}")
            self._say_steady(subject, t0, t1)
        elif change is not None:
            headline = self._claim("c-trend", f"{subject} {_move(change)} between {t0} and {t1}",
                                   change, sid, src=src(k1, k0))
        elif crossed is not None and (v0 < 0) != (v1 < 0):
            sign = "negative" if v1 < 0 else "positive"
            again = any((x < 0) == (v1 < 0) and x != 0 for x in values[:crossed])
            when = label(pts[crossed][0])
            headline = _sentence_case(
                f"{subject} {'last ' if again else ''}turned {sign} {self._at(when)}")
        else:
            headline = _sentence_case(f"{subject} {_drift(v0, v1)} between {t0} and {t1}")

        ipk = max(range(len(values)), key=values.__getitem__)
        commentary = ""
        from_peak = _delta(v1, values[ipk], share_scale) if 0 < ipk < len(values) - 1 else None
        peak_drop = from_peak is not None and (
            from_peak <= -1 if share_scale else from_peak <= -3) and not self._unclear(
            who, pts[ipk][0], k1, picked=True)
        if dip is not None:
            i0, i1, side = dip
            where = "below" if side == "negative" else "above"
            span = (self._at(label(pts[i0][0])) if i0 == i1
                    else f"from {label(pts[i0][0])} to {label(pts[i1][0])}")
            commentary = f"It was {where} zero {span}."
            peak_drop = False
        elif self.season:
            # A yearly peak and the step into it are the season again.
            peak_drop = False
            same = f"{k1:%B} is compared with {k1:%B}" if self.season == 12 else \
                "The same quarter of each year is compared"
            commentary = f"{same}, so the time of year does not count as a change."
        elif peak_drop:
            commentary = self._claim(
                "c-trend-peak",
                f"It peaked {self._at(label(pts[ipk][0]))}, then {_move(from_peak)} by {t1}.",
                from_peak, sid, src=src(k1, pts[ipk][0]))
        elif unclear:
            a, b = (f"{v:,.1f}" if max(abs(v0), abs(v1)) >= 1 else f"{v:.3g}" for v in (v0, v1))
            each = " a day" if self.per_day else ""
            for cid, text, v, k in (
                    ("c-trend-start", f"The average was {a}{each} {self._at(t0)}", v0, k0),
                    ("c-trend-end", f"{b} {self._at(t1)}", v1, k1)):
                self.claims.append({"id": cid, "text": text, "value": _clean(float(v)),
                                    "scene": sid, "from": {"op": "value", "of": at(k)}})
            commentary = (f"The average was {a}{each} {self._at(t0)} and {b} {self._at(t1)}, "
                          "a difference that ordinary ups and downs can explain.")
        else:
            steps = [(i, _delta(values[i], values[i - 1], share_scale))
                     for i in range(1, len(values))]
            # "Sharpest" only holds when every step could be measured.
            # ...and only when something actually moved.
            if self._uneven([k for k, _ in pts]):
                steps = []           # four months' change is not one month's, only larger
            if steps and all(p is not None for _, p in steps) and any(
                    abs(p) >= 0.05 for _, p in steps):
                i, p = max(steps, key=lambda ip: abs(ip[1]))
                if not self._unclear(who, pts[i - 1][0], pts[i][0], picked=True):
                    commentary = self._claim(
                        "c-trend-step",
                        f"The sharpest move came {self._at(label(pts[i][0]))}, when it "
                        f"{_move(p)} from {label(pts[i - 1][0])}.", p, sid,
                        src=src(pts[i][0], pts[i - 1][0]))
        return headline, commentary, ipk, peak_drop

    def _opener_scene(self, T, C, M, wide, periods, label, why: str) -> bool:
        """An animated Vizzu opener: the total as stacked bars, which then
        morph into one line per category. Additive measures only (the stack
        must mean something). wide: index period, columns category."""
        sid = "scene-opener"
        gaps = [(str(c), label(p)) for c in wide.columns for p in periods
                if wide[c].isna().get(p, True)]
        if gaps:
            # A stacked "total" missing one category in one period undercounts
            # it; don't animate a number that isn't the total.
            c, t = gaps[0]
            self.reasons.append(f"(skipped) vizzu opener: {c} has no {M} in {t}"
                                + (f" (and {len(gaps) - 1} more gaps)" if len(gaps) > 1 else "")
                                + "; a stacked total would undercount.")
            return False
        full = wide
        ncat, nper = full.shape[1], len(periods)
        if not (2 <= ncat <= MAX_OPENER_CATEGORIES and 3 <= nper <= MAX_OPENER_PERIODS):
            self.reasons.append(
                f"(skipped) vizzu opener: needs 2-{MAX_OPENER_CATEGORIES} {C} values in every "
                f"{T} and 3-{MAX_OPENER_PERIODS} periods (found {ncat} and {nper}).")
            return False
        if bool((full < 0).any().any()):
            self.reasons.append("(skipped) vizzu opener: negative values can't stack.")
            return False
        totals = full.sum(axis=1)
        pts = [(k, float(totals.loc[k])) for k in periods]
        t0, t1 = label(periods[0]), label(periods[-1])
        axis = self.axis_label or label
        subject = self._subject(M, total=True)
        h1, c1, _, _ = self._trend_text(pts, label, subject, None, sid,
                                        at=lambda k: {"sum": M, "where": {T: axis(k)}})
        last = full.loc[periods[-1]].sort_values(ascending=False)
        total1 = float(last.sum())
        frame2 = {"headline": "", "commentary": ""}
        lead, tied, plain = "", [], []
        if total1 > 0:
            shares = [(str(k), float(v) / total1) for k, v in last.items()]
            lead, s1 = shares[0]
            # Parts that tie are named together, as the waffle does (#113):
            # "Gadget made up 42%" then "Widget was next, at 42%" is false
            # when both are 140 of 330 (#127).
            tied = [lab for lab, sh in shares if _same(sh, s1)]

            def group(labs: list[str]) -> str:
                if len(labs) <= 3:
                    return _and(labs)
                plain.append(f"{len(labs)} {_humanize(C)} values")
                return f"{len(labs)} {_humanize(C)} values"

            def share_src(lab, rank):
                a1 = axis(periods[-1])
                return {"op": "share", "part": {"sum": M, "where": {T: a1, C: lab}},
                        "whole": {"sum": M, "where": {T: a1}}, "rank": {"by": C, "is": rank}}
            p1 = _pct_str(s1 * 100)
            if len(tied) < len(shares):
                p1, p2 = _pct_pair(s1 * 100, shares[len(tied)][1] * 100)
            when1 = self._at(t1)              # "In 2024", "On May 7, 2026" (#129)
            when1 = when1[:1].upper() + when1[1:]
            if len(tied) == len(shares):
                head = f"{when1}, {group(tied)} made up equal parts of the total: {p1}% each"
            elif len(tied) > 1:
                head = (f"{when1}, {group(tied)} "
                        + ("made up the largest parts of the total" if len(tied) <= 3
                           else "tie for the largest part of the total") + f": {p1}% each")
            else:
                head = f"{when1}, {lead} made up {p1}% of the total"
            frame2["headline"] = self._share_claim("c-opener-lead", head, s1, sid,
                                                   share_src(lead, 1))
            if len(tied) < len(shares):
                second, s2 = shares[len(tied)]
                tied2 = [lab for lab, sh in shares if _same(sh, s2)]
                frame2["commentary"] = self._share_claim(
                    "c-opener-next",
                    f"{second} was next, at {p2}%." if len(tied2) == 1 else
                    f"{group(tied2)} were next, at {p2}% each.",
                    s2, sid, share_src(second, len(tied) + 1))
            self.featured.update(tied)
        else:
            frame2["headline"] = _sentence_case(f"Each {_humanize(C)} on its own")
        # The axis title reads like the headline ("terawatt hours"), not like
        # the column ("terawatt_hours"). A column that is already words is
        # left as the plain channel it always was.
        named = self._mname(M) if self.per_day else _humanize(M)

        def measure(series: Any) -> Any:
            return series if named == M else {"set": series, "title": named}
        stacked = {"channels": {"x": T, "y": measure([C, M]), "color": C, "label": None},
                   "geometry": "rectangle"}
        split = {"channels": {"x": T, "y": measure(M), "color": C, "label": None},
                 "geometry": "line"}
        rows = [{T: axis(p), C: str(c), M: _clean(full.loc[p, c])}
                for p in periods for c in full.columns]
        cname = _humanize(C)
        alt = (f"Animated chart of {named if self.per_day else f'total {named}'} by {T}, {t0} to {t1}, as bars stacked by "
               f"{cname} (from {_fmt_value(pts[0][1])} to {_fmt_value(pts[-1][1])}), which then "
               f"split into one line per {cname}"
               + ("" if total1 <= 0 else
                  f"; in {t1} {lead} is the largest part" if len(tied) == 1 else
                  f"; in {t1} {_and(tied)} are the largest parts, equal in size"
                  if len(tied) < ncat else f"; in {t1} every part is the same size") + ".")
        scene = {
            "id": sid, "kind": "vizzu", "dataset": sid.removeprefix("scene-"),
            "source_line": self._source_line(), "alt": alt,
            "series": [{"name": T, "type": "dimension"}, {"name": C, "type": "dimension"},
                       {"name": M, "type": "measure"}],
            "frames": [{"headline": h1, "commentary": c1, "config": stacked},
                       {**frame2, "config": split}],
            "plain_numbers": list(dict.fromkeys(plain)) or None,
        }
        scene = {k: v for k, v in scene.items() if v not in (None, "")}
        scene["frames"] = [{k: v for k, v in f.items() if v not in (None, "")}
                           for f in scene["frames"]]
        self.scene_list.append(scene)
        self.datasets[scene["dataset"]] = rows
        self.reasons.append(f"scene-opener: vizzu opener, {M} stacked by {C} per {T}, then one "
                            f"line per {C} -- {why}")
        return True

    def _slope_scene(self, C, M, wide, periods, label, share_scale: Optional[float],
                     is_share: bool = True) -> bool:
        """`share_scale` says the change is worded in percentage points;
        `is_share` says the measure is a share of a whole (its parts sum to
        100), which a rate such as inflation is not."""
        sid = "scene-shift"
        p0, p1 = self._start(periods), periods[-1]
        t0, t1 = label(p0), label(p1)
        both = wide[[p0, p1]].dropna()
        if len(both) < 2:
            self.reasons.append(f"(skipped) slope-chart: fewer than 2 {C} values in both "
                                f"{t0} and {t1}.")
            return False
        recipe = "slope-chart" if len(both) <= MAX_SLOPE_CATEGORIES else "range-dots"
        # Every fact (biggest, least, crossers) is computed over ALL categories
        # present in both periods; only the chart is trimmed afterwards (#20).
        # A category with no figure at one end (a region opened later) cannot
        # be compared: the superlatives say whom they cover, and the
        # commentary names who is left out (#124).
        cname = _humanize(C)
        out_start = [str(lab) for lab in wide.index if lab not in both.index
                     and wide.at[lab, p0] != wide.at[lab, p0] and wide.at[lab, p1] == wide.at[lab, p1]]
        out_end = [str(lab) for lab in wide.index if lab not in both.index
                   and wide.at[lab, p0] == wide.at[lab, p0] and wide.at[lab, p1] != wide.at[lab, p1]]
        left_out = [str(lab) for lab in wide.index if lab not in both.index]
        no_fig = (f"no {t0} figure" if left_out == out_start else
                  f"no {t1} figure" if left_out == out_end else
                  f"no figure for {t0} or {t1}")
        qual = ("" if not left_out else
                f" with a {t0} figure" if left_out == out_start else
                f" with a {t1} figure" if left_out == out_end else
                f" with figures for both {t0} and {t1}")
        rows = [(str(lab), float(r[p0]), float(r[p1])) for lab, r in both.iterrows()]
        # A category that crossed zero between the two periods has no honest
        # endpoint percent (#59): it is described, never ranked.
        dips = {} if share_scale else {
            str(lab): d for lab, series in zip(both.index, wide.loc[both.index, periods].to_numpy())
            if (d := _dip([float(v) for v in series])) is not None}
        measured = [(lab, None if lab in dips else _delta(e, s, share_scale))
                    for lab, s, e in rows]
        movers = [(lab, p) for lab, p in measured if p is not None]
        # Superlatives ("biggest", "least") only hold when every category was measured.
        complete = len(movers) == len(rows)
        crossers = [(lab, "negative" if e < 0 else "positive") for lab, s, e in rows
                    if (s >= 0 > e) or (s <= 0 < e)]
        # A start at exactly zero is a beginning, not a change of sign: "Solar
        # started from zero in 2000", not "Solar turned positive" (#86).
        from_zero = {lab for lab, s, e in rows if s == 0 < e}

        def subj(lab: str) -> str:
            if not share_scale:
                return lab
            if is_share:
                return f"{lab} share"
            # A rate, compared in points: name it ("Japan inflation rose 2.2
            # points"), as the trend scene does. It is not a share of anything.
            name = _humanize(M)
            return (lab if self.series_melt or name.lower() in ("value", "values")
                    else self._named(lab, M))

        def src(lab: str, rank: Optional[int] = None) -> dict[str, Any]:
            spec: dict[str, Any] = {"op": "pp" if share_scale else "pct",
                                    "after": {"sum": "end", "where": {C: lab}},
                                    "before": {"sum": "start", "where": {C: lab}}}
            if share_scale:
                spec["scale"] = share_scale
            if rank is not None:
                spec["rank"] = {"by": C, "is": rank}
            return spec

        by_label0 = {lab: (s, e) for lab, s, e in rows}
        headline, commentary, highlight = "", "", []
        # A count is compared in percent, but its chart draws the change in
        # units: the slope, or the gap between two dots. A superlative says
        # which it means, and the dot chart sorts by it (#106): "the biggest
        # shift" over the shortest line on the chart misleads.
        in_pct = "" if share_scale else " in percentage terms"
        # A difference the days inside the two periods explain is not a change
        # to report, let alone the biggest one (#122).
        flat = [lab for lab, _ in movers if self._unclear(lab, p0, p1)]
        clear = [(lab, p) for lab, p in movers if lab not in flat]
        for lab in flat:
            self._say_steady(subj(lab), t0, t1)
        if movers and not clear and not crossers and not dips:
            headline = _sentence_case(
                f"No {cname}{qual} changed clearly between {t0} and {t1}")
            commentary = ("Every difference on this chart is one that ordinary day-to-day "
                          "ups and downs can explain.")
        elif clear:
            top, tp = max(clear, key=lambda lp: abs(lp[1]))
            # A tie at the top is not "the biggest" (#113).
            # Nor are two changes the reader would see worded the same: "Queens
            # tripled, the biggest change" beside "Bronx ... tripled" (#137).
            alone = not any(lab != top and (abs(abs(p) - abs(tp)) <= 1e-9 * max(1.0, abs(tp))
                                            or abs(p) > abs(tp) or _move(p) == _move(tp))
                            for lab, p in movers)
            if top in self.changed and complete and alone:
                # The trend scene already stated this change; add the comparison only.
                headline = _sentence_case(
                    f"No {cname}{qual} moved more than {top} between {t0} and {t1}" if share_scale
                    else f"No {cname}{qual} changed more than {top} in percentage terms between "
                         f"{t0} and {t1}")
            else:
                biggest = ("" if not (complete and alone) else
                           f", the biggest shift of any {cname}{qual}" if share_scale else
                           f", the biggest percentage change of any {cname}{qual}")
                headline = self._claim(
                    "c-shift", f"{subj(top)} {_move(tp)} between {t0} and {t1}{biggest}", tp, sid,
                    src=src(top, 1 if complete and alone else None))
            highlight.append(top)
            rest = [(lab, p) for lab, p in clear if lab != top]
            opposite = [(lab, p) for lab, p in rest if (p > 0) != (tp > 0) and abs(p) >= 0.05]
            # Don't restate the line scene's subject when another label can make the point.
            fresh = [(lab, p) for lab, p in opposite if lab not in self.featured]
            opposite = fresh or opposite
            if crossers:
                lab, sign = crossers[0]
                commentary = _sentence_case(
                    f"{lab} started from zero in {t0}." if lab in from_zero
                    else f"{lab} turned {sign} by {t1}.")
                highlight.append(lab)
            elif dips:
                lab, (i0, _, side) = next(iter(dips.items()))
                commentary = _sentence_case(
                    f"{lab} turned {side} {self._at(label(periods[i0]))} before ending at "
                    f"{_fmt_value(by_label0[lab][1])} in {t1}; the chart shows only the two "
                    "ends.")
                highlight.append(lab)
            elif opposite:
                lab, p = max(opposite, key=lambda lp: abs(lp[1]))
                commentary = self._claim("c-shift-contrast",
                                         f"{subj(lab)}, by contrast, {_move(p)}.", p, sid,
                                         src=src(lab))
                highlight.append(lab)
            elif flat:
                commentary = _sentence_case(
                    (f"{_and(flat)} showed" if len(flat) <= 3 else f"The other {cname} values "
                     "showed" if len(flat) == len(movers) - 1 else "Several others showed")
                    + " no clear change.")
            elif rest and complete:
                lab, p = min(rest, key=lambda lp: abs(lp[1]))
                if _move(p) != _move(tp) and not any(
                        o != lab and abs(abs(q) - abs(p)) <= 1e-9 * max(1.0, abs(p))
                        for o, q in movers):
                    commentary = self._claim("c-shift-least",
                                             f"{subj(lab)} changed least{in_pct}: it {_move(p)}.",
                                             p, sid, src=src(lab, -1))
                    highlight.append(lab)
        elif crossers:
            lab, sign = crossers[0]
            headline = _sentence_case(
                f"{lab} grew from zero between {t0} and {t1}" if lab in from_zero
                else f"{lab} turned {sign} between {t0} and {t1}")
            highlight.append(lab)
        elif dips:
            lab, (i0, _, side) = next(iter(dips.items()))
            headline = _sentence_case(f"{lab} turned {side} {self._at(label(periods[i0]))} "
                                      f"and was back by {t1}")
            highlight.append(lab)
        else:
            headline = f"Where each {cname} stood in {t0} and {t1}"
        by_label = {lab: (s, e) for lab, s, e in rows}
        focus = highlight or [rows[0][0]]
        trimmed, shown_note = "", ""
        plain: list[str] = []
        if left_out:
            one = len(left_out) == 1
            if len(left_out) <= 3:
                gone = (f"{_and(left_out)} {'has' if one else 'have'} {no_fig}, so "
                        f"{'it is' if one else 'they are'} not compared.")
            else:
                gone = (f"{len(left_out)} other {cname} values have {no_fig} and are not "
                        "compared.")
                plain.append(f"{len(left_out)} other {cname} values")
            commentary = (commentary + " " if commentary else "") + _sentence_case(gone)
        if len(rows) > MAX_RANGE_CATEGORIES:
            # Show the largest in the last period, but never drop a category
            # the text names; tell the reader the chart is a subset.
            n_all = len(rows)
            named = [r for r in rows if r[0] in highlight]
            others = sorted((r for r in rows if r[0] not in highlight), key=lambda r: -r[2])
            keep = {r[0] for r in named + others[:MAX_RANGE_CATEGORIES - len(named)]}
            extra = [lab for lab in highlight
                     if lab not in {r[0] for r in others[:MAX_RANGE_CATEGORIES]}]
            rows = [r for r in rows if r[0] in keep]
            plus = f", plus {_and(extra)}" if extra else ""
            commentary = (commentary + " " if commentary else "") + _sentence_case(
                f"The chart is limited to the largest by {self._mname(M)} in {t1}{plus}; the "
                f"text compares every {cname}{qual}.")
            shown_note = (f" It shows {len(rows)} of {n_all} {cname} values: the largest in "
                          f"{t1}{plus}.")
            # How many values the full data has is not in the trimmed dataset,
            # so the number check (#75) could not account for it: say it is ours.
            plain.append(f"{len(rows)} of {n_all} {cname} values")
            trimmed = (f"; the chart keeps {len(rows)}: the largest in {t1}{plus}, while the "
                       f"text compares all {n_all}")
            rows_present = n_all
        else:
            rows_present = len(rows)
        chart = ("Slope chart" if recipe == "slope-chart" else
                 "Dot chart, sorted by change," if share_scale else
                 "Dot chart, sorted by percent change,")
        alt = (f"{chart} of {self._mname(M)} by {cname}, {t0} versus {t1}: " + "; ".join(
            f"{lab} goes from {_fmt_value(by_label[lab][0])} to {_fmt_value(by_label[lab][1])}"
            + (f", {'below' if dips[lab][2] == 'negative' else 'above'} zero in between"
               if lab in dips else "")
            for lab in focus) + "." + shown_note)
        values = [v for _, s, e in rows for v in (s, e)]
        self._add_scene(recipe, {
            "id": sid, "headline": headline, "commentary": commentary, "alt": alt,
            "config": {"label": C, "start": "start", "end": "end", "start_label": t0,
                       "end_label": t1, "highlight": highlight, "format": _d3_format(values),
                       **({"sort": "pct"} if recipe == "range-dots" and not share_scale
                          else {})},
            **({"plain_numbers": plain} if plain else {}),
        }, [{C: lab, "start": s, "end": e} for lab, s, e in rows])
        self.reasons.append(
            f"scene-shift: {recipe} of {C}, {t0} vs {t1} -- category x first/last period "
            f"({rows_present} {C} values present in both{trimmed}"
            + (f"; left out, with {no_fig}: {_and(left_out[:4])}"
               + (f" and {len(left_out) - 4} more" if len(left_out) > 4 else "")
               if left_out else "")
            + (f"; range-dots past {MAX_SLOPE_CATEGORIES}, where slope labels collide"
               if recipe == "range-dots" else "") + ")")
        return True

    def _panels_scene(self, T, C, M, wide, periods, iso, label) -> bool:
        """Small multiples: one mini line chart per category. Panels share one
        scale unless their sizes differ by INDEPENDENT_SCALE_RATIO or more (or
        the columns are separate series), and the commentary says which.
        wide: index period, columns category."""
        sid = "scene-panels"
        cats = [c for c in wide.columns if wide[c].notna().sum() >= 2]
        if not MIN_PANELS <= len(cats) <= MAX_PANELS or len(periods) < MIN_PANEL_PERIODS:
            self.reasons.append(
                f"(skipped) small-multiples: needs {MIN_PANELS}-{MAX_PANELS} {C} values and "
                f"{MIN_PANEL_PERIODS}+ {T} periods (found {len(cats)} and {len(periods)}).")
            return False
        p0, p1 = self._start(periods), periods[-1]
        t0, t1 = label(p0), label(p1)
        from0 = label(periods[0])            # where the charts start, whatever is compared
        cname = _humanize(C)
        peaks = {str(c): float(wide[c].abs().max()) for c in cats}
        small, big = min(peaks.values()), max(peaks.values())
        independent = bool(self.series_melt) or small == 0 or (
            big / small >= INDEPENDENT_SCALE_RATIO)

        # The direction of each panel, from its first value to its last. It is
        # numberless, so it needs no claim. A move under 0.5% of the panel's
        # size is flat. A panel that starts late or ends early (a region opened
        # in 2021) is measured over its own years, and the headline then drops
        # "between {t0} and {t1}", which it does not cover (#124).
        own = {}
        for c in cats:
            col = wide[c].dropna()
            k0 = self._start(list(col.index))
            own[str(c)] = (k0, col.index[-1], float(col.loc[k0]), float(col.iloc[-1]))
        partial = [c for c, (k0, k1, _, _) in own.items() if k0 != p0 or k1 != p1]
        ends = self.pd.DataFrame({c: (v0, v1) for c, (_, _, v0, v1) in own.items()},
                                 index=[p0, p1]).T
        rose, fell = [], []
        for c, (v0, v1) in ends.iterrows():
            tol = 0.005 * max(abs(v0), abs(v1), 1e-12)
            if self._unclear(str(c), own[str(c)][0], own[str(c)][1]):
                continue
            if v1 - v0 > tol:
                rose.append(str(c))
            elif v0 - v1 > tol:
                fell.append(str(c))
        n = len(ends)
        span = "" if partial else f" between {t0} and {t1}"
        highlight: list[str] = []
        # A shared turning point is the strongest shape story: the same interior
        # peak (or trough) in every panel, or in all but one.
        turns = []
        for word, pick in (() if self.season else
                           (("peaked", "idxmax"), ("bottomed out", "idxmin"))):
            at = {str(c): getattr(wide[c].dropna(), pick)() for c in cats}
            for p in periods[1:-1]:
                hit = [c for c, k in at.items() if k == p]
                if len(hit) >= len(cats) - 1 and len(cats) >= 3:
                    odd = [c for c in at if c not in hit]
                    turns.append((len(odd), word, p, odd))
        if turns:
            _, word, p, odd = min(turns, key=lambda t: t[0])
            but = f" but {odd[0]}" if odd else ""
            headline = f"Every {cname}{but} {word} {self._at(label(p))}"
            highlight = odd
        elif n >= 2 and len(rose) == n:
            headline = f"Every {cname} rose{span}"
        elif n >= 2 and len(fell) == n:
            headline = f"Every {cname} fell{span}"
        elif n >= 3 and rose and fell and len(rose) + len(fell) == n and len(fell) == 1:
            headline = f"Every {cname} but {fell[0]} rose{span}"
            highlight = fell
        elif n >= 3 and rose and fell and len(rose) + len(fell) == n and len(rose) == 1:
            headline = f"Every {cname} but {rose[0]} fell{span}"
            highlight = rose
        elif n >= 3 and rose and len(rose) <= 2 and not fell:
            headline = f"Only {_and(rose)} rose{span}"
            highlight = rose
        elif n >= 3 and fell and len(fell) <= 2 and not rose:
            headline = f"Only {_and(fell)} fell{span}"
            highlight = fell
        else:
            headline = f"{self._mname(M)} by {cname} from {from0} to {t1}, one panel each"
        headline = _sentence_case(headline)
        rows = [{T: iso(p), C: str(c), M: float(wide.at[p, c])}
                for c in cats for p in periods if wide.at[p, c] == wide.at[p, c]]
        below = sorted({r[C] for r in rows if r[M] < 0}, key=[str(c) for c in cats].index)
        if independent:
            commentary = "Each panel has its own scale, so compare shapes, not heights."
        elif below:
            # The rule in each panel is zero (#62); say who went under it.
            commentary = ("All panels share one scale; the darker rule in each panel is zero, "
                          f"and {_and(below)} {'goes' if len(below) == 1 else 'go'} below it.")
        else:
            commentary = "All panels share one scale, so heights compare directly."
        plain: list[str] = []

        def runs(c: str) -> str:
            seen = wide[next(x for x in cats if str(x) == c)].dropna().index
            k0, k1 = seen[0], seen[-1]
            return (f"{c} runs from {label(k0)} to {label(k1)}" if k0 != periods[0] and k1 != p1 else
                    f"{c} starts in {label(k0)}" if k0 != periods[0] else f"{c} ends in {label(k1)}")
        if partial:
            if len(partial) <= 3:
                said = _and([runs(c) for c in partial])
            else:
                said = f"{len(partial)} panels cover only part of {from0} to {t1}"
                plain.append(f"{len(partial)} panels")
            commentary += " " + _sentence_case(said) + "."
        alt = (f"Small multiples, one line chart of {self._mname(M)} per {cname} from {from0} to "
               f"{t1}" + (", each on its own scale" if independent else "") + ": " + "; ".join(
                   f"{c} goes from {_fmt_value(v0)}"
                   + (f" in {label(own[str(c)][0])}" if own[str(c)][0] != periods[0] else "")
                   + f" to {_fmt_value(v1)}"
                   + (f" in {label(own[str(c)][1])}" if own[str(c)][1] != p1 else "")
                   for c, (v0, v1) in ends.iterrows()) + ".")
        self._add_scene("small-multiples", {
            "id": sid, "headline": headline, "commentary": commentary, "alt": alt,
            "config": {"x": T, "series": C, "y": M, "parse": self.x_parse,
                       "highlight": highlight, "format": _d3_format([r[M] for r in rows]),
                       "scale": "independent" if independent else "shared"},
            **({"plain_numbers": plain} if plain else {}),
        }, rows)
        why = ("separate series, so each panel has its own scale" if self.series_melt else
               f"the largest panel is {INDEPENDENT_SCALE_RATIO}x or more the smallest, so "
               "each has its own scale" if independent else
               "one shared scale")
        self.reasons.append(f"scene-panels: small-multiples of {M} by {C} over {T} -- "
                            f"{len(cats)} {C} values; {why}")
        return True

    def _bump_scene(self, T, C, M, wide, periods, label) -> bool:
        """Bump chart when the top-ranked category changed between the first
        and last period. wide: index period, columns category."""
        sid = "scene-race"
        periods = periods[periods.index(self._start(periods)):]
        if not 3 <= len(periods) <= MAX_BUMP_PERIODS:
            self.reasons.append(f"(skipped) bump-chart: needs 3 to {MAX_BUMP_PERIODS} "
                                f"{T} periods, found {len(periods)}.")
            return False
        full = wide.dropna(axis=1)   # categories present in every period
        if full.shape[1] < 3:
            self.reasons.append(f"(skipped) bump-chart: fewer than 3 {C} values present in "
                                f"every {T}.")
            return False
        if full.shape[1] > MAX_BUMP_CATEGORIES:
            keep = full.loc[periods[-1]].sort_values(ascending=False).index[:MAX_BUMP_CATEGORIES]
            full = full[keep]
        first, last = full.loc[periods[0]], full.loc[periods[-1]]
        old, new = str(first.idxmax()), str(last.idxmax())
        # A tie at the top is not an overtake.
        tie_at = [label(p) for p, row in ((periods[0], first), (periods[-1], last))
                  if (row == row.max()).sum() > 1]
        if tie_at:
            self.reasons.append(f"(skipped) bump-chart: {C} values tie for first in "
                                f"{_and(tie_at)}, so no one overtook (#127).")
            return False
        if old == new:
            self.reasons.append(f"(skipped) bump-chart: the top {C} did not change "
                                f"({new} leads in both {label(periods[0])} and "
                                f"{label(periods[-1])}).")
            return False
        t0, t1 = label(periods[0]), label(periods[-1])

        def ahead(p) -> bool:                # is the lead at p more than chance (#122)?
            (ma, ea), (mb, eb) = (self.spread.get(c, {}).get(p, (None, 0)) for c in (old, new))
            return ma is None or mb is None or abs(ma - mb) >= 3 * (ea * ea + eb * eb) ** 0.5
        if not (ahead(periods[0]) and ahead(periods[-1])):
            self.reasons.append(f"(skipped) bump-chart: {new} ranks above {old} in {t1} by no "
                                "more than ordinary day-to-day variation.")
            return False
        rank0 = {str(k): i + 1 for i, k in enumerate(first.sort_values(ascending=False).index)}
        rank1 = {str(k): i + 1 for i, k in enumerate(last.sort_values(ascending=False).index)}
        took_i = next(i for i, p in enumerate(periods) if str(full.loc[p].idxmax()) == new
                      and all(str(full.loc[q].idxmax()) == new for q in periods[i:]))
        took = label(periods[took_i])

        def lead_all(p: Any) -> Optional[str]:
            col = wide.loc[p].dropna()
            return str(col.idxmax()) if len(col) else None
        # The chart ranks the series present in every period, but "rank
        # first" is said of all of them: a series with gaps that leads (a
        # region opened later) makes it false (#124).
        if lead_all(periods[0]) != old or any(lead_all(q) != new for q in periods[took_i:]):
            first_all = lead_all(periods[0]) if lead_all(periods[0]) != old else lead_all(
                next(q for q in periods[took_i:] if lead_all(q) != new))
            self.reasons.append(f"(skipped) bump-chart: {first_all}, which is missing from "
                                f"some {T} periods, ranks first in one of them, so a ranking "
                                "of the complete series would name the wrong leader.")
            return False
        headline = _sentence_case(f"{new} overtook {old} to rank first by {t1}")
        commentary = _sentence_case(
            f"{old} led {self._at(t0)}; {new} has held the top spot since {took}."
            if took != t1 else f"{old} led {self._at(t0)}; {new} took the top spot {self._at(t1)}.")
        alt = (f"Bump chart ranking each {_humanize(C)} by {self._mname(M)} from {t0} to {t1}: "
               f"{new} climbs from rank {rank0[new]} to rank 1, and {old} slips from rank 1 "
               f"to rank {rank1[old]}.")
        rows = [{T: (self.axis_label or label)(p), C: str(c), M: full.loc[p, c]}
                for p in periods for c in full.columns]
        self._add_scene("bump-chart", {
            "id": sid, "headline": headline, "commentary": commentary, "alt": alt,
            "config": {"x": T, "series": C, "y": M, "highlight": [new]},
        }, rows)
        self.reasons.append(f"scene-race: bump-chart of {C} rank by {M} -- the top {C} changed "
                            f"({old} in {t0}, {new} in {t1})")
        return True

    def _waffle_scene(self, C, M, values: list[tuple[str, float]], period: Optional[str],
                      why: str) -> bool:
        sid = "scene-mix"
        vals = [(lab, v) for lab, v in values if v > 0]
        if len(vals) < 2:
            return False
        if len(vals) > MAX_WAFFLE_CATEGORIES:
            self.reasons.append(f"(skipped) waffle: {len(vals)} {C} values; the waffle reads "
                                f"well with at most {MAX_WAFFLE_CATEGORIES}.")
            return False
        vals.sort(key=lambda lv: -lv[1])
        total = sum(v for _, v in vals)
        shares = [(lab, v / total) for lab, v in vals]
        (lead, s1) = shares[0]
        when = (self._at(period)[:1].upper() + self._at(period)[1:] + ", ") if period else ""
        def src(lab, rank):
            return {"op": "share", "part": {"sum": M, "where": {C: lab}}, "whole": {"sum": M},
                    "rank": {"by": C, "is": rank}}
        # Shares that tie are named together (#113): "No holds the largest
        # share: 33%" beside "Yes is next, at 33%" is false when both are 33.4.
        tied = [lab for lab, sh in shares if _same(sh, s1)]
        plain: list[str] = []

        def group(labs: list[str]) -> str:
            if len(labs) <= 3:
                return _and(labs)
            plain.append(f"{len(labs)} {_humanize(C)} values")
            return f"{len(labs)} {_humanize(C)} values"

        commentary = ""
        p1 = _pct_str(s1 * 100)
        if len(tied) < len(shares):
            p1, p2 = _pct_pair(s1 * 100, shares[len(tied)][1] * 100)
        if len(tied) == len(shares):
            headline = self._share_claim(
                "c-mix-lead", f"{when}{group(tied)} hold equal shares: {p1}% "
                "each", s1, sid, src(lead, 1))
        elif len(tied) > 1:
            headline = self._share_claim(
                "c-mix-lead", f"{when}{group(tied)} "
                + ("hold the largest shares" if len(tied) <= 3 else "tie for the largest share")
                + f": {p1}% each", s1, sid, src(lead, 1))
        else:
            headline = self._share_claim(
                "c-mix-lead", f"{when}{lead} holds the largest share: {p1}%",
                s1, sid, src(lead, 1))
        if len(tied) < len(shares):
            second, s2 = shares[len(tied)]
            tied2 = [lab for lab, sh in shares if _same(sh, s2)]
            commentary = self._share_claim(
                "c-mix-next",
                f"{second} is next, at {p2}%." if len(tied2) == 1 else
                f"{group(tied2)} are next, at {p2}% each.",
                s2, sid, src(second, len(tied) + 1))
        alt = (f"Waffle chart of {self._mname(M)} by {_humanize(C)}"
               + (f" in {period}" if period else "") + ": "
               + ", ".join(f"{lab} {_pct_str(s * 100)}%" for lab, s in shares) + ".")
        self._add_scene("waffle", {
            "id": sid, "headline": headline, "commentary": commentary, "alt": alt,
            "config": {"label": C, "value": M},
            **({"plain_numbers": list(dict.fromkeys(plain))} if plain else {}),
        }, [{C: lab, M: v} for lab, v in vals])
        self.reasons.append(f"scene-mix: waffle of {C} by {M}" +
                            (f" in {period}" if period else "") + f" -- {why}")
        return True

    def _bar_scene(self, L, M, rows: list[tuple[str, float]], why: str, *,
                   in_order: bool = False, counts: Optional[dict[str, int]] = None) -> None:
        """`in_order`: draw the bars in the order given (periods, days of the
        week) rather than ranked; the text still ranks them. `counts`: how
        many rows each bar adds up, when it is a sum of rows."""
        sid = "scene-rank"
        given = list(rows)
        rows = sorted(rows, key=lambda lv: -lv[1])
        # "First" and "last" are over every row (#40). Past MAX_BAR_ROWS the
        # chart keeps the largest plus the true lowest, and says so.
        (top, vt), (bottom, vb) = rows[0], rows[-1]
        # Rows that share the top or the bottom value are all named (#113):
        # "North leads" over two bars of the same height is false.
        tops = [lab for lab, v in rows if _same(v, vt)]
        bottoms = [lab for lab, v in rows if _same(v, vb)]
        level = len(rows) > 1 and _same(vt, vb)
        Lh = _humanize(L)
        things = f"{Lh} values"
        n_all, shown_note, trimmed = len(rows), "", ""
        plain: list[str] = []

        def group(labs: list[str]) -> str:
            if len(labs) <= 3:
                return _and(labs)
            plain.append(f"{len(labs)} {things}")
            return f"{len(labs)} {things}"

        if n_all > MAX_BAR_ROWS and not level:
            low = bottoms if len(bottoms) < MAX_BAR_ROWS // 2 else bottoms[-1:]
            rows = rows[:MAX_BAR_ROWS - len(low)] + rows[-len(low):]
            lows = _and(low) if len(low) <= 3 else f"the {len(low)} lowest"
            shown_note = (f" The chart shows the {MAX_BAR_ROWS - len(low)} largest of {n_all} "
                          f"{things}, plus {lows}; the text compares all {n_all}.")
            # Counts of the full data, which the trimmed dataset cannot account
            # for in the number check (#75): say they are ours.
            plain += [f"{MAX_BAR_ROWS - len(low)} largest of {n_all} {things}",
                      f"compares all {n_all}"]
            if len(low) > 3:
                plain.append(f"the {len(low)} lowest")
            trimmed = (f" (chart keeps the {MAX_BAR_ROWS - len(low)} largest of {n_all} plus "
                       f"the lowest, {lows})")
        mname = self._mname(M)
        vt_s, vb_s = _fmt_value(vt), _fmt_value(vb)
        steps: list[dict[str, Any]] = []
        if level:
            # Every row has the same value: nothing leads.
            each = self._value_claim("c-rank", _sentence_case(
                f"{'Both' if n_all == 2 else 'Each'} {'have' if n_all == 2 else 'has'} "
                f"{mname} of {vt_s}."), vt, sid, M, L, top, rank=None)
            steps.append({"headline": f"No {Lh} leads", "commentary": each + shown_note,
                          "state": [lab for lab, _ in rows]})
            headline = _sentence_case(f"Every {Lh} has the same {mname}")
            alt = (f"Bar chart of {mname} by {Lh}: every bar is at {vt_s}." + shown_note)
        else:
            T, B = group(tops), group(bottoms)
            several_top, several_bottom = len(tops) > 1, len(bottoms) > 1
            lead_note = self._rank_comparison(L, M, sid, top, vt, bottom, vb, T, B,
                                              several_top, several_bottom, len(rows))
            if (counts and len(rows) > 1 and not several_top and not several_bottom
                    and counts.get(top) != counts.get(bottom)):
                # A total over more rows is larger for that reason alone: say
                # how many each adds up (#123).
                ct, cb = counts.get(top), counts.get(bottom)
                lead_note += (f" The totals add up {ct:,} rows for {top} and {cb:,} "
                              f"for {bottom}.")
                plain += [f"{ct:,} rows", f"{cb:,} for"]
            first = (f"{T} tie for first" if several_top else f"{top} ranks first")
            steps.append({"headline": _sentence_case(first), "commentary": lead_note,
                          "state": tops if several_top else top})
            if len(rows) > 1:
                # A plain-number claim, so an edit to data.json that moves the
                # bottom fails bundle and vet instead of keeping a stale "lowest".
                if not several_bottom:
                    text = f"{bottom} has the lowest {mname}, at {vb_s}."
                elif len(bottoms) <= 3:
                    text = f"{B} have the lowest {mname}, at {vb_s} each."
                else:
                    text = f"{B} tie for the lowest {mname}, at {vb_s}."
                low = self._value_claim("c-rank-low", _sentence_case(text), vb, sid, M, L,
                                        bottom, rank=-1)
                steps.append({"headline": _sentence_case(
                                  f"{B} tie for last" if several_bottom else f"{bottom} ranks last"),
                              "commentary": low + shown_note,
                              "state": bottoms if several_bottom else bottom})
            headline = _sentence_case(
                f"{T} lead on {mname}" if several_top and len(tops) <= 3 else
                f"{T} tie for the lead on {mname}" if several_top else
                f"{top} leads on {mname}")
            alt = (f"Bar chart of {mname} by {Lh}: {T} {'are' if several_top else 'is'} highest "
                   f"at {vt_s}"
                   + (f", {B} lowest at {vb_s}" if len(rows) > 1 else "") + "." + shown_note)
        self._add_scene("bar-steps", {
            "id": sid, "kind": "scrolly", "headline": headline,
            "alt": alt, "steps": steps,
            "config": {"label": L, "y": M, "format": _d3_format([v for _, v in rows])},
            **({"plain_numbers": list(dict.fromkeys(plain))} if plain else {}),
        }, [{L: lab, M: v} for lab, v in (given if in_order and not trimmed else rows)])
        self.reasons.append(f"scene-rank: bar-steps of {M} by {L}{trimmed} -- {why}")

    def _value_claim(self, cid: str, text: str, value: float, sid: str, M: str, L: str,
                     lab: str, *, rank: Optional[int]) -> str:
        spec: dict[str, Any] = {"op": "value", "of": {"sum": M, "where": {L: lab}}}
        if rank is not None:
            spec["rank"] = {"by": L, "is": rank}
        self.claims.append({"id": cid, "text": text, "value": float(value), "scene": sid,
                            "from": spec})
        return text

    def _rank_comparison(self, L, M, sid, top, vt, bottom, vb, T, B, several_top,
                         several_bottom, n_rows) -> str:
        """The first step's sentence: how far the top is above the bottom. A
        rate or percent is compared in percentage points (#111); a count in
        percent, or as a multiple when the gap is large."""
        mname = self._mname(M)
        if n_rows < 2:
            return f"{top} has the highest {mname}."
        single = not several_top and not several_bottom
        # With a tie, each side is named with its value: "North and South (500
        # each)"; the numbers are the data's own.
        Ts = f"{T} ({_fmt_value(vt)} each)" if several_top else T
        Bs = f"{B} ({_fmt_value(vb)} each)" if several_bottom else B
        be = "are" if several_top else "is"
        scale = self.rate_scale
        if scale:
            pp = compute_point_change(vt, vb, scale=scale)
            mag = _pct_str(pp)
            if mag == "0":
                return f"{top} has the highest {mname}." if single else \
                    _sentence_case(f"{T} have the highest {mname}.")
            pts = "point" if mag == "1" else "points"
            text = (f"{_poss(top)} {mname} is {mag} {pts} higher than {_poss(bottom)}." if single else
                    f"{Ts} {be} {mag} {pts} higher on {mname} than {Bs}.")
            spec: dict[str, Any] = {"op": "pp", "after": {"sum": M, "where": {L: top}},
                                    "before": {"sum": M, "where": {L: bottom}}}
            if scale != 1:
                spec["scale"] = scale
            return self._claim("c-rank", text, PointChange(round(pp, 4)), sid, src=spec)
        p = _pct(vt, vb)
        if p is None:
            return (f"{top} has the highest {mname}." if single else
                    _sentence_case(f"{T} have the highest {mname}."))
        fold = fold_phrase(1.0 + p / 100.0)
        if single:
            # Once the name says how rows combined, the sentence says it too:
            # "Support's total salary is 125% higher than Legal's" (#123).
            text = (f"{_poss(top)} {mname} is {fold} that of {bottom}." if fold else
                    f"{top} is {_pct_str(p)}% higher than {bottom}." if mname == _humanize(M)
                    else f"{_poss(top)} {mname} is {_pct_str(p)}% higher than {_poss(bottom)}.")
        else:
            text = (f"{Ts} {'have' if several_top else 'has'} {fold} the {mname} of {Bs}."
                    if fold else f"{Ts} {be} {_pct_str(p)}% higher on {mname} than {Bs}.")
        return self._claim("c-rank", text, p, sid,
                           src={"op": "pct", "after": {"sum": M, "where": {L: top}},
                                "before": {"sum": M, "where": {L: bottom}}})

    # ----- totals (#98) -----

    def _leave_out_totals(self, work, cats, M, T):
        """`work` without the rows that add the others up: "Total" is not one
        of the regions, cannot lead them, and counts them twice in a stack. In
        a wide table a "Total" column stays, since the trend may follow it, and
        `self.totals` keeps it out of the charts that compare the columns. There
        the name has to say so: revenue is the sum of cost and profit, and
        belongs in the comparison."""
        for C in [p.name for p in cats]:
            if T is not None:
                table = work.groupby([T, C], observed=True)[M].sum().unstack(C)
            else:
                table = work.groupby(C, observed=True)[M].sum().to_frame().T
            others = table.shape[1] - 1
            if others < 2:
                continue
            named = {c for c in table.columns if _TOTAL_RE.match(str(c).strip())}
            found = [c for c in _totals_in(table, named) if c in named or not self.series_melt]
            for lab in found[:1]:
                if self.series_melt:
                    self.totals.add(lab)
                    self.reasons.append(f"(left out) {str(lab)!r}: it is the sum of the other "
                                        f"{others} columns, so only the trend uses it")
                else:
                    work = work[work[C] != lab]
                    self.reasons.append(f"(left out) {C} {str(lab)!r}: it is the sum of the "
                                        f"other {others}"
                                        + (f" in every {T}" if T is not None else ""))
            if not found:
                self.reasons += [f"(note) {C} {str(c)!r} is not the sum of the others, so it is "
                                 "charted as one of them" for c in sorted(named, key=str)]
        return work

    def _name_blank_categories(self, work, cats, M, additive):
        """Rows with no category are counted, not dropped (#118): grouping by
        the category left them out of every total in silence, and a file whose
        total fell 53% was drafted as "Total sales rose 22%". They become their
        own category, "Not recorded"; when they are the sum of the others (an
        unlabelled total row), _leave_out_totals takes them out and says so."""
        pd = self.pd
        for p in cats:
            c = p.name
            blank = work[c].isna()
            if not blank.any() or blank.all():
                continue
            have = set(work.loc[~blank, c].astype(str))
            label = next(x for x in (NOT_RECORDED, f"{NOT_RECORDED} ({c})", f"({c} blank)")
                         if x not in have)
            work = work.copy()
            work[c] = work[c].astype(object).where(~blank, label)
            self.blank_names.add(label)
            n = int(blank.sum())
            total = float(work[M].sum())
            share = (f", {float(work.loc[blank, M].sum()) / total:.0%} of all {M}"
                     if additive and total > 0 and bool((work[M] >= 0).all()) else "")
            self.reasons.append(f"(note) {c}: {n} row{'s' if n != 1 else ''} with no {c} "
                                f"{'are' if n != 1 else 'is'} kept, as {label!r}{share}")
            p.cardinality = int(work[c].nunique())
        return work

    # ----- rules -----

    def _plan(self, df, prof) -> None:
        pd = self.pd
        role = {p.name: p for p in prof}
        times = [p for p in prof if p.role == "temporal"]
        measures = [p.name for p in prof if p.role == "measure"]
        cats = [p for p in prof if p.role == "categorical"]
        if not measures:
            if len(df) == 1:
                raise ValueError("The table has one row. A story needs at least two values "
                                 "to compare.")
            # Numbers, and the same one in every row: not a formatting problem.
            same = [p.name for p in prof if p.role == "constant"
                    and pd.api.types.is_numeric_dtype(df[p.name]) and df[p.name].notna().any()]
            if same:
                said = " and ".join(
                    f"{name} is {df[name].dropna().iloc[0]:.10g} in every row"
                    + ("" if df[name].notna().all() else " that has a value") for name in same[:3])
                raise ValueError(f"There is nothing to compare: {said}. A chart needs a column "
                                 "of numbers that differ from row to row.")
            codes = [p.name for p in prof if p.detail in ("a code", "a coordinate")]
            what = ("coordinates" if all(p.detail == "a coordinate" for p in prof
                                         if p.name in codes) else "codes")
            if codes:
                raise ValueError(
                    "The table has no column of amounts to chart: "
                    + " and ".join(codes[:3]) + (" hold" if len(codes) > 1 else " holds")
                    + f" {what}, which are not added up or compared. If "
                    + ("one is" if len(codes) > 1 else "it is") + " an amount, pass "
                    f"measure=\"{codes[0]}\" (--measure {codes[0]}). "
                    f"Columns: {', '.join(p.describe() for p in prof)}")
            raise ValueError("The table has no numeric measure column to chart. "
                             f"Columns: {', '.join(p.describe() for p in prof)}")
        if self.measure is not None:
            M = self.measure
        else:
            # An amount before a column of years (#133); "value" (a melted
            # table's) before both.
            years = {p.name for p in prof if p.detail == "years only"}
            M = min(measures, key=lambda m: (m != "value", m in years, measures.index(m)))
        others = [m for m in measures if m != M]
        years = [m for m in others if role[m].detail == "years only"]
        if self.measure is not None and others:
            self.reasons.append(f"(note) using measure {M!r}, as asked; also numeric: "
                                f"{', '.join(others)}")
        elif years:
            lo = int(min(df[m].min() for m in years))
            hi = int(max(df[m].max() for m in years))
            rest = [m for m in others if m not in years]
            self.reasons.append(
                f"(note) using measure {M!r}: {' and '.join(years)} "
                + ("holds" if len(years) == 1 else "hold") + f" only years ({lo} to {hi}), "
                f"so {'it is' if len(years) == 1 else 'they are'} not added up or ranked "
                f"(measure=\"{years[0]}\" / --measure {years[0]} to chart "
                + ("it" if len(years) == 1 else "one") + ")"
                + (f"; also numeric: {', '.join(rest)}" if rest else ""))
        elif others:
            self.reasons.append(f"(note) using measure {M!r}; also numeric: "
                                f"{', '.join(others)} (measure=\"{others[0]}\" / --measure "
                                f"{others[0]} to chart another)")
        elif role[M].detail == "years only" and self.measure is None:
            lo, hi = int(df[M].min()), int(df[M].max())
            self.reasons.append(f"(note) using measure {M!r}, though it holds only whole "
                                f"numbers from {lo} to {hi}: if they are years, not amounts, "
                                "the table has no measure to chart")
        # Prefer a category with a chartable number of levels.
        cats.sort(key=lambda p: (not 2 <= p.cardinality <= 12, p.cardinality))
        C = cats[0].name if cats else None
        T = times[0] if times else None

        tokens = set(re.split(r"[^a-z0-9]+", M.lower()))
        additive = (self.agg_choice == "sum" or self.agg_choice == "auto"
                    and not _is_level(M) and not self.series_melt)
        work = df.dropna(subset=[M]).copy()
        work[M] = pd.to_numeric(work[M], errors="coerce")
        work = work.dropna(subset=[M])
        work = self._name_blank_categories(work, cats, M, additive)
        work = self._leave_out_totals(work, cats, M, T.name if T is not None else None)
        # A rate or percent (4.0 -> 6.0 unemployment) is compared in points:
        # "rose 50%" for 2 points is the percent-of-a-percent headline (#67).
        top = float(work[M].abs().max()) if len(work) else 0.0
        rate_scale = (None if self.compare == "percent" or top > 100 else
                      (100.0 if top <= 1 else 1.0)
                      if self.compare == "points" or (tokens & _PERCENT_TOKENS
                                                      and "per" not in tokens)
                      else None)
        self.rate_scale = rate_scale
        if rate_scale and self.compare == "auto":
            self.reasons.append(
                f"(note) {M} is a rate or percent, so changes are compared in percentage "
                "points, not relative percent (pass compare=\"percent\" / --compare percent "
                "to change)")
        agg = self.agg = "sum" if additive else "mean"
        if T is not None or C is not None:
            role[M].detail = f"{'summed' if additive else 'averaged'} when rows repeat"
        planned = 0

        def room() -> bool:
            return planned < self.max_scenes

        if T is not None:
            keys, iso, label = self._time_keys(work[T.name], T.detail)
            work["__t"] = keys
            if self.intraday:
                work, label, iso = self._whole_days(work, T.name, C, M, additive, label, iso)
            if self.daily and not self.intraday:
                work, label = self._whole_periods(work, T.name, C, M, additive, label)
                if self.per_day:
                    role[M].detail = ("added up per day of each period" if self.day_sums
                                      else "averaged per day of each period")
            self._note_combined(work, ["__t"] + ([C] if C is not None else []), M,
                                f"{T.name} and {C}" if C is not None else T.name)
            self._label = label
            periods = sorted(work["__t"].unique())
            if C is not None:
                grouped = work.groupby(["__t", C])[M].agg(agg)
                wide = grouped.unstack(C)          # index: period, columns: category
                blanks = [c for c in wide.columns if str(c).startswith(NOT_RECORDED)
                          and str(c) in self.blank_names]
                if additive and blanks:
                    # No unlabelled rows in a period is none, not a missing figure.
                    wide[blanks] = wide[blanks].fillna(0)
                sums = grouped.groupby(level=0).sum()
                self._find_season(T.name, M, periods, [float(v) for v in
                                                       sums.reindex(periods)], label)
                nonneg = bool((work[M] >= 0).all())
                share_scale = (1.0 if nonneg and bool(sums.between(97, 103).all()) else
                               100.0 if nonneg and bool(sums.between(0.97, 1.03).all()) else None)
                shares = share_scale is not None
                point_scale = (None if self.compare == "percent" else
                               share_scale or rate_scale)
                last_vals = wide.loc[periods[-1]].dropna()
                if len(last_vals) > len(blanks) + 1:
                    named_vals = last_vals.drop(labels=[c for c in blanks if c in last_vals.index])
                else:
                    named_vals = last_vals
                # 1. time x measure
                if room():
                    ok = False
                    if additive and not shares and self.opener:
                        ok = self._opener_scene(
                            T.name, C, M, wide, periods, label,
                            f"time series detected; {M} is additive, so the total stacks by {C}")
                    if ok:
                        pass
                    elif additive and not shares:
                        ok = self._total_or_leader(T.name, C, M, wide, periods, iso, label,
                                                   named_vals)
                    else:
                        leader = str(named_vals.idxmax())
                        # A series that went below zero and came back is the
                        # story a reader must see; follow it, not the largest (#59).
                        dippers = [] if shares else [
                            str(c) for c in wide.columns
                            if _dip([float(v) for v in wide[c].loc[periods]])]
                        follows = "largest"
                        if dippers:
                            leader, follows = dippers[0], "crossing"
                        self.featured.add(leader)
                        self.changed.add(leader)
                        subject = (f"{leader} share" if shares else leader if self.series_melt
                                   else self._named(leader, M))
                        kind = ("a share, compared in percentage points" if shares and point_scale
                                else "a share" if shares else
                                "a rate, compared in percentage points" if point_scale else
                                "one column per series (not summed)" if self.series_melt else
                                "not additive")
                        why = (f"time series detected; {M} is {kind}, so it follows the "
                               f"largest {C} in {label(periods[-1])} ({leader})"
                               if follows == "largest" else
                               f"time series detected; {M} is {kind}, so it follows {leader}, "
                               "which crossed zero in between: its endpoints alone would hide "
                               "that")
                        col = next(c for c in wide.columns if str(c) == leader)
                        ok = self._line_scene(
                            T.name, M, list(wide[col].items()), iso, label,
                            subject, why, proper=True, share_scale=point_scale, who=leader)
                    planned += ok
                    if not ok:
                        self.reasons.append(f"(skipped) line-reveal: fewer than 3 {T.name} "
                                            "periods.")
                if self.totals:              # the trend may be the total; its parts are compared
                    wide = wide.drop(columns=list(self.totals))
                if additive and blanks and wide.shape[1] - len(blanks) >= 2:
                    part = float(wide[blanks].to_numpy().sum())
                    if nonneg and part < 0.05 * float(wide.fillna(0).to_numpy().sum()):
                        # In the total, but a handful of unlabelled rows is not
                        # one more region to compare with the others.
                        wide = wide.drop(columns=blanks)
                        self.reasons.append(f"(note) {_and([str(c) for c in blanks])} is in the "
                                            f"total, and under 5% of it, so it is not compared "
                                            f"with the other {C} values")
                # 2. one panel per category, unless the opener already split them
                if any(sc["id"] == "scene-opener" for sc in self.scene_list):
                    self.reasons.append("(skipped) small-multiples: the opener already "
                                        f"shows one line per {C}.")
                elif room():
                    planned += self._panels_scene(T.name, C, M, wide, periods, iso, label)
                # 3. category x first/last period
                if room() and len(periods) >= 2:
                    planned += self._slope_scene(C, M, wide.T, periods, label, point_scale,
                                                 is_share=shares)
                # 4. a change at the top of the ranking
                if room() and not self.series_melt:
                    planned += self._bump_scene(T.name, C, M, wide, periods, label)
                # 5. shares
                if shares and room():
                    planned += self._waffle_scene(
                        C, M, [(str(k), float(v)) for k, v in last_vals.items()],
                        label(periods[-1]),
                        f"{M} sums to ~{'100' if sums.iloc[-1] > 2 else '1'} per {T.name}")
                elif not shares:
                    self.reasons.append(f"(skipped) waffle: {M} is not a share (per-{T.name} "
                                        "totals are not ~100 or ~1).")
            else:
                series = work.groupby("__t")[M].agg(agg)
                self._find_season(T.name, M, periods, [float(v) for v in
                                                       series.reindex(periods)], label)
                if room():
                    ok = self._line_scene(T.name, M, list(series.items()), iso, label,
                                          self._subject(M, total=False), "time series detected",
                                          share_scale=rate_scale)
                    planned += ok
                    if not ok:
                        self.reasons.append(f"(skipped) line-reveal: fewer than 3 {T.name} "
                                            "periods.")
                self.reasons.append("(skipped) slope-chart, waffle: no category column.")
        elif C is not None:
            self._note_combined(work, [C], M, C)
            vals = work.groupby(C)[M].agg(agg)
            total = float(vals.sum())
            if self.combined and agg == "mean":
                self.reasons.append(f"(skipped) waffle: the values are averages of {M}, which "
                                    "are not parts of a whole.")
            elif bool((vals >= 0).all()) and self._answers_per_row(df, prof, M):
                self.reasons.append(f"(skipped) waffle: each {C} adds up to 100 across its own "
                                    f"columns, so {M} is not a share of all of them.")
            elif bool((vals >= 0).all()) and (97 <= total <= 103 or 0.97 <= total <= 1.03):
                planned += self._waffle_scene(
                    C, M, [(str(k), float(v)) for k, v in vals.items()], None,
                    f"{M} sums to ~{'100' if total > 2 else '1'} across {C}")
            else:
                self.reasons.append(f"(skipped) waffle: {M} across {C} sums to "
                                    f"{_fmt_value(total)}, not ~100 or ~1.")
            if not times:
                self.reasons.append("(skipped) line-reveal, slope-chart: no time column.")

        if planned == 0:
            self._fallback(work, prof, M, C, T, agg)

    def _answers_per_row(self, df, prof, M: str) -> bool:
        """A survey table: one row per question, one column per answer, each
        row adding up to 100 (or 1). A column's own sum means nothing then."""
        cols = [p.name for p in prof if p.role == "measure"]
        if len(cols) < 3 or M not in cols:
            return False
        rows = df[cols].dropna().sum(axis=1)
        return bool(len(rows)) and bool(rows.between(97, 103).all() or rows.between(.97, 1.03).all())

    def _fallback(self, work, prof, M, C, T, agg) -> None:
        in_order = False      # bars in the data's own order (days of the week, time)
        counts = None
        if C is not None:
            self._note_combined(work, [C], M, C)
            vals = work.groupby(C)[M].agg(agg)
            if self.combined and agg == "sum":
                counts = {str(k): int(v) for k, v in work.groupby(C)[M].size().items()}
            if T is not None and agg == "sum" and "__t" in work:
                cells = work.groupby([C, "__t"])[M].sum()
                spans = cells.groupby(level=0).size()
                if spans.nunique() > 1:
                    # Nine years of one shop against two of another is not a
                    # comparison: rank what each has in a typical period.
                    vals = cells.groupby(level=0).mean()
                    lo, hi = spans.idxmin(), spans.idxmax()
                    self.agg, self.combined, counts = "mean", True, None
                    self.reasons = [x for x in self.reasons
                                    if not x.startswith("(note) rows that share ")]
                    self.reasons.append(
                        f"(note) {hi} has {int(spans[hi])} {T.name} periods and {lo} has "
                        f"{int(spans[lo])}, so they are compared by their average {M} per "
                        f"{T.name}, not by totals over different stretches of time")
            rows, L = [(str(k), float(v)) for k, v in vals.items()], C
            if next(p for p in prof if p.name == C).detail == "weekday" \
                    and len(rows) <= MAX_BAR_ROWS:
                # Mon to Sun (or the file's own start of the week), not ranked (#116).
                order, _ = _cycle_order(_spellings(work[C]), _WEEKDAY_NAMES, 7)
                at = {_name_key(v): i for i, v in enumerate(order)}
                rows.sort(key=lambda lv: at[_name_key(lv[0])])
                in_order = True
        else:
            ids = [p.name for p in prof if p.role in ("id", "categorical")]
            if T is not None:
                L = T.name
                # One bar per period, in time order: a time axis is not a ranking.
                series = work.groupby("__t")[M].agg(agg).sort_index()
                rows = [(self._label(k), float(v)) for k, v in series.items()]
                in_order = len(rows) <= MAX_BAR_ROWS
            elif ids:
                L = ids[0]
                self.combined = False
                rows = [(str(k), float(v)) for k, v in zip(work[L], work[M])]
            else:
                L = "row"
                rows = [(f"#{i + 1}", float(v)) for i, v in enumerate(work[M])]
        if not rows:
            raise ValueError(f"draft() found no numeric values in {M!r}.")
        self._bar_scene(L, M, rows, "no rule matched; one safe bar chart of the measure"
                        + ("; bars in " + ("time" if C is None else "weekday") + " order"
                           if in_order else ""), in_order=in_order, counts=counts)

    # ----- assemble -----

    def run(self) -> Draft:
        df, prof, shape = self._normalize()
        self._plan(df, prof)
        self.reasons = self.cleaning + self.time_notes + self.reasons
        meta: dict[str, Any] = {
            "title": self.title, "theme": self.theme or "editorial-noir",
            "audience": self.audience, "mode": self.mode,
            "published": date.today().isoformat(),
        }
        if self.source:
            meta["sources"] = [{"name": self.source}]
        used = {s["dataset"] for s in self.scene_list}
        story = {
            "meta": meta,
            "claims": self.claims,
            "scenes": self.scene_list,
            "datasets": {k: v for k, v in self.datasets.items() if k in used},
        }
        story = self._self_vet(story)
        if not story["scenes"]:
            # A page with a title and no chart is not a story, and vet used
            # to pass it (#129, #130): say what happened instead of writing it.
            why = [r for r in self.reasons if r.startswith(("(dropped)", "(skipped)"))]
            raise ValueError(
                "draft() wrote no scene that passes its own checks, so there is no story to "
                "write. " + (" ".join(why[:4]) + " " if why else "")
                + "This is a dstory bug: please report it at "
                "https://github.com/dkedar7/dstory/issues with the file's first rows.")
        Story.model_validate(story)
        numbered = []
        n = 0
        for r in self.reasons:
            if r.startswith("scene-"):
                n += 1
                numbered.append(f"{n}. {r}")
            else:
                numbered.append(r)
        return Draft(story=story, scenes={k: v for k, v in self.js.items()
                                          if k in {s['id'] for s in story['scenes']}},
                     reasons=numbered, profile=prof, shape=shape)

    def _self_vet(self, story: dict[str, Any]) -> dict[str, Any]:
        """Run the static fidelity check per claim; drop any scene whose claim
        fails (a drafting bug, but never ship it). Also enforce max_scenes."""
        from .vet import check_data_fidelity

        bad_scenes = set()
        # Each scene's dataset (not its prose: one claim at a time can't
        # cover a scene's text), so each claim's `from` is recomputed (#38).
        where = [{"id": s["id"], "dataset": s.get("dataset")} for s in story["scenes"]]
        for c in story["claims"]:
            if not check_data_fidelity("", {"claims": [c], "scenes": where,
                                            "datasets": story["datasets"]}).passed:
                bad_scenes.add(c.get("scene"))
        scenes = [s for s in story["scenes"] if s["id"] not in bad_scenes]
        for sid in sorted(s for s in bad_scenes if s):
            self.reasons.append(f"(dropped) {sid}: a generated claim failed the static vet.")
        # Strict-clean by construction (#75): a scene that states a number
        # nothing accounts for is a drafting bug, and is never shipped either.
        from .vet import unaccounted_numbers
        kept = {s["id"] for s in scenes}
        found = dict(unaccounted_numbers({
            **story, "scenes": scenes,
            "claims": [c for c in story["claims"] if c.get("scene") in kept]}))
        for s in list(scenes):
            said = found.get(f"scene {s['id']!r}")
            if said:
                scenes.remove(s)
                self.reasons.append(f"(dropped) {s['id']}: it says {', '.join(said[:3])}, "
                                    "which no claim or data value accounts for.")
        dropped_cap = scenes[self.max_scenes:]
        scenes = scenes[: self.max_scenes]
        for s in dropped_cap:
            self.reasons.append(f"(dropped) {s['id']}: over max_scenes={self.max_scenes}.")
        keep = {s["id"] for s in scenes}
        story["scenes"] = scenes
        story["claims"] = [c for c in story["claims"] if c.get("scene") in keep]
        story["datasets"] = {k: v for k, v in story["datasets"].items()
                             if k in {s["dataset"] for s in scenes}}
        return story
