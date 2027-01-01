"""A story written as Markdown (#78, milestone 1).

One file: front matter, `##` scenes, a `::: chart` block per scene, and
`{=...}` wherever the prose states a number.

    ---
    title: Britain quit coal in twelve years
    theme: warm-print
    data: uk-electricity.csv
    source: Our World in Data, from Ember
    ---

    ## Coal's share {=pp(share_pct, source="Coal", year=2000..2024)}

    It peaked at {=max(share_pct, source="Coal")}%.

    ::: chart line-reveal x=year y=share_pct where source=Coal
    :::

`{=...}` writes a number from the data and registers the claim with its
`from`, so the author never types a statistic: the bundle and the vetter work
each one out again, and a reader can click it to see the rows behind it.
Whatever is typed by hand is still read by the vetter.

`load()` turns the file into the same story dict and scene scripts that
`build()` takes, so everything downstream (the project folder with its
data.json, the bundle, the vetter) is what every other story gets. A mistake
raises MarkdownError with the line it is on.
"""

from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from .prep import _evaluate, derive_claim_text, recompute_claim
from .tables import read_rows

# Front-matter keys that go to data.json's meta as they are.
META_KEYS = ("title", "subtitle", "deck", "author", "published", "theme", "audience", "mode",
             "lang", "dir", "description")
FRONT_KEYS = META_KEYS + ("data", "source")
# Front-matter keys with a fixed set of values (schema.Meta).
_CHOICES = {"mode": ("scroll", "slides"), "dir": ("ltr", "rtl", "auto"),
            "audience": ("executive", "general-public", "technical-peer", "student",
                         "policymaker")}
FUNCTIONS = ("value", "pct", "pp", "ratio", "share", "max", "min")
_UNIT = {"pct": "pct", "ratio": "ratio", "pp": "pp"}
# Keyword arguments of {=...} that are not columns.
_RESERVED = ("data", "scale", "rank", "place")
# Chart options that hold a list ("highlight=Coal,Gas").
_LIST_OPTIONS = ("highlight", "annotate")
_COLUMN_KEYS = ("x", "y", "label", "start", "end", "series", "value", "group")
_NOUN = {"line-reveal": "Line chart", "bar-steps": "Bar chart", "slope-chart": "Slope chart",
         "range-dots": "Dot plot of ranges", "small-multiples": "Small multiples",
         "bump-chart": "Bump chart of ranks", "waffle": "Waffle chart", "beeswarm": "Beeswarm",
         "annotated-scatter": "Scatter plot", "dot-timeline": "Timeline"}
# Past this many rows a table is worth aggregating before it goes into a page.
MANY_ROWS = 5000


class MarkdownError(ValueError):
    """A mistake in a story.md. `line` is where; str() names the file too."""

    def __init__(self, message: str, line: Optional[int] = None, name: str = "story.md"):
        self.message, self.line, self.name = message, line, name
        where = f"{name}, line {line}" if line else name
        super().__init__(f"{where}: {message}")


@dataclass
class Loaded:
    """What a story.md says, ready for `build()`."""
    story: dict[str, Any]
    scenes: dict[str, str]
    notes: list[str] = field(default_factory=list)
    # Each {=...} in the file, in order: its line, the scene it is in (None
    # for the deck), the expression, the text it wrote, its value and the id
    # of the claim it registered.
    numbers: list[dict[str, Any]] = field(default_factory=list)
    name: str = "story.md"
    # The line each scene's heading is on, by scene id, and the line of each
    # front-matter key, as "meta.<key>".
    lines: dict[str, int] = field(default_factory=dict)

    def check_theme(self) -> None:
        """Raise MarkdownError when `theme:` names no bundled theme. `build()`
        asks only when it is given no brand of its own."""
        from .brand import list_presets

        theme, presets = self.story["meta"].get("theme"), list_presets()
        if theme is not None and theme not in presets:
            raise MarkdownError(f"{theme!r} is not a theme.{_closest(theme, presets)} The "
                                f"themes are: {', '.join(presets)}.",
                                self.lines.get("meta.theme"), self.name)

    def check(self) -> None:
        """Raise MarkdownError when the words of the story contradict a
        number it states ("rose" beside a fall), naming the line. It is the
        vetter's data-fidelity check, which the bundle runs too; here its
        findings point into the file the author wrote."""
        from .vet import check_data_fidelity

        fidelity = check_data_fidelity("", self.story)
        if fidelity.passed:
            return
        by_claim = {n["claim"]: n for n in self.numbers if n.get("claim")}
        found: list[tuple[Optional[int], Optional[str], bool, str]] = []
        for issue in fidelity.issues:
            m = re.match(r"Claim '([^']+)': (.*)$", issue, re.S)
            if m and m.group(1) in by_claim:
                n = by_claim[m.group(1)]
                found.append((n["line"], n["scene"], True, f"{{={n['expression']}}}: {m.group(2)}"))
                continue
            sid = next((s for s in self.lines if f"'{s}'" in issue), None)
            text = issue.replace(f"Scene '{sid}'", "the scene") if sid else issue
            for cid, n in by_claim.items():
                text = text.replace(f"'{cid}'", f"{{={n['expression']}}}")
            found.append((self.lines.get(sid) if sid else None, sid, False,
                          text + " In a story.md, write the figure with {=...} so that it "
                                 "comes from the data."))
        own = {sid for _, sid, of_claim, _ in found if of_claim}
        kept = [f for f in found if f[2] or f[1] not in own]     # one finding per slip
        lines = [f"  - {f'line {line}, ' if line else ''}{text}" for line, _, _, text in kept]
        raise MarkdownError("The text contradicts the data.\n" + "\n".join(lines),
                            next((line for line, _, _, _ in kept if line), None), self.name)


def _closest(word: str, options: list[str]) -> str:
    close = difflib.get_close_matches(str(word), [str(o) for o in options], n=1, cutoff=0.6)
    if not close:
        lower = {str(o).lower(): str(o) for o in options}
        close = [lower[str(word).lower()]] if str(word).lower() in lower else []
    return f" Did you mean {close[0]!r}?" if close else ""


def _or(names: tuple[str, ...]) -> str:
    return ", ".join(names[:-1]) + " or " + names[-1]


def _list(names: list[Any], limit: int = 12) -> str:
    shown = [str(n) for n in names[:limit]]
    return ", ".join(shown) + (f" and {len(names) - limit} more" if len(names) > limit else "")


def _scalar(text: str) -> Any:
    """`2024` -> 2024, `0.5` -> 0.5, `"Coal"` or `Coal` -> "Coal", true/false."""
    t = text.strip()
    if len(t) >= 2 and t[0] == t[-1] and t[0] in "\"'":
        return t[1:-1]
    if len(t) >= 2 and t[0] + t[-1] in ("\u201c\u201d", "\u2018\u2019"):   # typed in a word processor
        return t[1:-1]
    if t.lower() in ("true", "false"):
        return t.lower() == "true"
    if re.fullmatch(r"[+-]?\d+", t):
        return int(t)
    if re.fullmatch(r"[+-]?(?:\d+\.\d*|\.\d+)", t):
        return float(t)
    return t


def _split(text: str, seps: str) -> list[str]:
    """Split on any of `seps` outside quotes and parentheses."""
    out, cur, quote, depth = [], [], "", 0
    for ch in text:
        if quote:
            cur.append(ch)
            quote = "" if ch == quote else quote
        elif ch in "\"'":
            quote = ch
            cur.append(ch)
        elif ch == "(":
            depth += 1
            cur.append(ch)
        elif ch == ")":
            depth -= 1
            cur.append(ch)
        elif ch in seps and depth == 0:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return out


def _same(a: Any, b: Any) -> bool:
    if a == b:
        return True
    if isinstance(a, bool) or isinstance(b, bool):
        return False
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a) == str(b)


def _fmt(v: float) -> str:
    """A level as prose states it: 39.4, 0.60, 1,250, 1.2M."""
    from .draft import _fmt_value
    return _fmt_value(float(v))


# ── front matter ──────────────────────────────────────────────────────────

def _front_matter(lines: list[str], name: str) -> tuple[dict[str, Any], dict[str, int], int]:
    """(keys, the line each key is on, index of the first body line)."""
    if not lines or lines[0].strip() != "---":
        return {}, {}, 0
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        raise MarkdownError("The front matter opened with --- on line 1 is never closed. "
                            "Put --- on a line of its own after the last key.", 1, name)
    out: dict[str, Any] = {}
    where: dict[str, int] = {}
    parent: Optional[str] = None
    for i in range(1, end):
        raw, n = lines[i], i + 1
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if ":" not in raw:
            raise MarkdownError(f"Front matter is written as `key: value`; this line has no "
                                f"colon: {raw.strip()!r}.", n, name)
        key, value = raw.split(":", 1)
        indented = raw[:1] in " \t"
        key, value = key.strip(), value.strip()
        if indented:
            if parent != "data":
                raise MarkdownError(f"Only `data:` takes indented lines (one `name: file` per "
                                    f"table); {key!r} is indented under {parent or 'nothing'!r}.",
                                    n, name)
            out["data"][key] = _scalar(value)
            where[f"data.{key}"] = n
            continue
        if key not in FRONT_KEYS:
            raise MarkdownError(f"{key!r} is not a front-matter key." + _closest(key, list(FRONT_KEYS))
                                + f" The keys are: {', '.join(FRONT_KEYS)}.", n, name)
        if key in out:
            raise MarkdownError(f"{key!r} is set twice in the front matter (first on line "
                                f"{where[key]}).", n, name)
        parent = key
        where[key] = n
        if _EXPR_OPEN in value:
            raise MarkdownError(
                f"A {{=...}} is not worked out in the front matter, so {key!r} would show it "
                "as it is typed. Put the sentence in a ## heading or a paragraph"
                + (" (the text before the first ## is the deck)." if key == "deck" else "."),
                n, name)
        if key == "data":
            out["data"] = {} if not value else _scalar(value)
        else:
            out[key] = str(_scalar(value))
    return out, where, end + 1


# ── tables ────────────────────────────────────────────────────────────────

def _read_table(path: Path, line: int, name: str) -> tuple[list[dict[str, Any]], list[str]]:
    if not path.is_file():
        raise MarkdownError(f"The data file {path.name!r} is not there (looked in "
                            f"{path.parent}). `data:` is read relative to the story file.",
                            line, name)
    suffix = path.suffix.lower()
    try:
        if suffix in (".csv", ".tsv", ".txt"):
            return read_rows(path)
        if suffix == ".json":
            from .textio import read_text
            rows = json.loads(read_text(path))
            if not (isinstance(rows, list) and all(isinstance(r, dict) for r in rows)):
                raise ValueError("a JSON data file must hold a list of objects, one per row.")
            return rows, []
        if suffix in (".xlsx", ".xls", ".parquet"):
            try:
                import pandas as pd
            except ImportError:
                raise ValueError('reading this file type needs pandas: pip install "dstory[prep]". '
                                 "A CSV needs nothing.") from None
            from .prep import to_records
            df = pd.read_parquet(path) if suffix == ".parquet" else pd.read_excel(path)
            return to_records(df), []
    except (ValueError, OSError) as e:
        raise MarkdownError(f"Could not read {path.name}: {e}", line, name) from None
    raise MarkdownError(f"{path.name}: a data file is a .csv, .tsv, .txt, .json, .xlsx or "
                        ".parquet file.", line, name)


def _columns(rows: list[dict[str, Any]]) -> list[str]:
    cols: list[str] = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    return cols


class _Tables:
    """The tables named under `data:` and what was asked of them."""

    def __init__(self, tables: dict[str, list[dict[str, Any]]], name: str):
        self.tables, self.name = tables, name
        self.default = next(iter(tables)) if len(tables) == 1 else None
        # The table the current scene's chart reads: what a {=...} in that
        # scene means when the story has several and it names none.
        self.scene: Optional[str] = None
        self.used: set[str] = set()

    def get(self, key: Optional[str], line: int, what: str) -> tuple[str, list[dict[str, Any]]]:
        if not self.tables:
            raise MarkdownError(f"{what} needs a table, and the front matter names none. Add "
                                "`data: your-file.csv` between the --- lines.", line, self.name)
        if key is None:
            key = self.default or self.scene
            if key is None:
                raise MarkdownError(f"The story has {len(self.tables)} tables "
                                    f"({_list(list(self.tables))}), so {what} must say which: "
                                    f"add data={next(iter(self.tables))}.", line, self.name)
        if key not in self.tables:
            raise MarkdownError(f"There is no table {key!r}." + _closest(key, list(self.tables))
                                + f" The front matter names: {_list(list(self.tables))}.",
                                line, self.name)
        return key, self.tables[key]

    def column(self, col: Any, rows: list[dict[str, Any]], table: str, line: int) -> str:
        cols = _columns(rows)
        if col not in cols:
            raise MarkdownError(f"{col!r} is not a column of {table!r}." + _closest(col, cols)
                                + f" Its columns are: {_list(cols)}.", line, self.name)
        return str(col)

    def having(self, rows: list[dict[str, Any]], where: dict[str, Any], table: str,
               line: int) -> list[dict[str, Any]]:
        """The rows that match `where`; a condition no row meets is an error
        that says which values the column has."""
        for col, want in where.items():
            self.column(col, rows, table, line)
            wants = want if isinstance(want, list) else [want]
            for w in wants:
                if not any(_same(r.get(col), w) for r in rows):
                    values = []
                    for r in rows:
                        if r.get(col) is not None and r[col] not in values:
                            values.append(r[col])
                    hint = _closest(w, values) if isinstance(w, str) else ""
                    raise MarkdownError(
                        f"No row of {table!r} has {col} = {w!r}.{hint} "
                        f"{col} is one of: {_list(values)}.", line, self.name)
        out = [r for r in rows
               if all(any(_same(r.get(c), w) for w in (v if isinstance(v, list) else [v]))
                      for c, v in where.items())]
        if not out:
            said = ", ".join(f"{c} = {v!r}" for c, v in where.items())
            raise MarkdownError(f"No row of {table!r} has {said} together.", line, self.name)
        return out


# ── {=...} ────────────────────────────────────────────────────────────────

@dataclass
class _Number:
    """One {=...}: what it writes and the claim behind it."""
    text: str
    value: float
    unit: Optional[str]
    spec: dict[str, Any]
    table: str
    source: str = ""


_CALL_RE = re.compile(r"^\s*([A-Za-z_]+)\s*\((.*)\)\s*(?::(.*))?$", re.S)


def _range(text: str) -> Optional[tuple[Any, Any]]:
    """`2000..2024` or `"Q1 2020".."Q4 2024"` as (before, after)."""
    t, quote = text.strip(), ""
    for i, ch in enumerate(t):
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "\"'":
            quote = ch
        elif t.startswith("..", i) and 0 < i < len(t) - 2:
            return _scalar(t[:i]), _scalar(t[i + 2:])
    return None


def _number(expr: str, tables: _Tables, line: int) -> _Number:
    name = tables.name
    m = _CALL_RE.match(expr)
    if not m:
        raise MarkdownError(f"{{={expr}}} is not a number dstory can work out. Write a function "
                            f"and its arguments, for example {{=value(sales, region=\"North\")}}. "
                            f"The functions are: {', '.join(FUNCTIONS)}.", line, name)
    fn, inside, spec_format = m.group(1), m.group(2), m.group(3)
    if fn not in FUNCTIONS:
        raise MarkdownError(f"{fn!r} is not a function of {{=...}}." + _closest(fn, list(FUNCTIONS))
                            + f" The functions are: {', '.join(FUNCTIONS)}.", line, name)
    args = [a.strip() for a in _split(inside, ",") if a.strip()]
    if not args or len(_split(args[0], "=")) > 1:
        raise MarkdownError(f"{fn}() takes the column first, then the rows: "
                            f"{{={fn}(sales, region=\"North\")}}.", line, name)
    where: dict[str, Any] = {}
    reserved: dict[str, Any] = {}
    span: Optional[tuple[str, Any, Any]] = None      # (column, before, after)
    order: list[str] = []
    for a in args[1:]:
        parts = _split(a, "=")
        if len(parts) != 2 or not parts[0].strip():
            raise MarkdownError(f"{a!r} is not a condition. Write column=value, for example "
                                'source="Coal" or year=2024.', line, name)
        key, raw = str(_scalar(parts[0])), parts[1].strip()
        if key in _RESERVED:
            reserved[key] = _scalar(raw)
            continue
        rng = _range(raw)
        if rng:
            if span:
                raise MarkdownError(f"{fn}() compares two moments, so one condition is a range "
                                    f"(year=2000..2024); this one has two ({span[0]} and {key}).",
                                    line, name)
            span = (key, rng[0], rng[1])
        else:
            where[key] = _scalar(raw)
        order.append(key)

    table, rows = tables.get(reserved.get("data"), line, f"{{={fn}(...)}}")
    tables.used.add(table)
    col_range = _range(args[0]) if fn in ("pct", "pp", "ratio") else None
    change = fn in ("pct", "pp", "ratio")
    if change and not span and not col_range:
        raise MarkdownError(f"{fn}() is a change, so it needs a before and an after: a range "
                            f"in one condition ({{={fn}({args[0]}, year=2000..2024)}}) or two "
                            f"columns ({{={fn}(start..end, ...)}}).", line, name)
    if not change and span:
        raise MarkdownError(f"{fn}() reads one moment; a range ({span[0]}={span[1]}..{span[2]}) "
                            "goes with pct(), pp() or ratio().", line, name)
    if col_range and span:
        raise MarkdownError(f"{fn}() has two ranges: the columns ({args[0]}) and {span[0]}. "
                            "Use one.", line, name)

    def operand(col: Any, extra: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        cond = {**where, **(extra or {})}
        c = tables.column(col, rows, table, line)
        tables.having(rows, cond, table, line)
        return {"sum": c, "where": cond} if cond else {"sum": c}

    spec: dict[str, Any]
    if change:
        if col_range:
            before, after = operand(col_range[0]), operand(col_range[1])
        else:
            assert span is not None
            col = _scalar(args[0])
            before, after = operand(col, {span[0]: span[1]}), operand(col, {span[0]: span[2]})
        spec = {"op": fn, "after": after, "before": before}
        if fn == "pp" and "scale" in reserved:
            spec["scale"] = reserved["scale"]
    elif fn == "share":
        col = _scalar(args[0])
        if not order:
            raise MarkdownError("share() needs the part it is the share of: "
                                '{=share(twh, source="Wind", year=2024)} is Wind\'s share of '
                                "2024. The first condition picks the part; the rest pick the "
                                "whole.", line, name)
        part = operand(col)
        rest = {k: v for k, v in where.items() if k != order[0]}
        tables.having(rows, rest, table, line)
        whole = {"sum": tables.column(col, rows, table, line), **({"where": rest} if rest else {})}
        spec = {"op": "share", "part": part, "whole": whole}
    elif fn == "value":
        spec = {"op": "value", "of": operand(_scalar(args[0]))}
    else:                                              # max, min
        col = tables.column(_scalar(args[0]), rows, table, line)
        matching = [r for r in tables.having(rows, where, table, line)
                    if isinstance(r.get(col), (int, float)) and not isinstance(r.get(col), bool)]
        if not matching:
            raise MarkdownError(f"{fn}() found no number in {col!r} for these rows.", line, name)
        best = (max if fn == "max" else min)(matching, key=lambda r: r[col])
        by = next((c for c in _columns(rows)
                   if c != col and c not in where
                   and len({json.dumps(r.get(c), default=str) for r in matching}) == len(matching)
                   and all(r.get(c) is not None for r in matching)), None)
        if by is None and len(matching) > 1:
            raise MarkdownError(f"{fn}() compares {len(matching)} rows that no one column tells "
                                "apart. Add a condition, so that one other column names each "
                                "row.", line, name)
        cond = {**where, **({by: best[by]} if by else {})}
        spec = {"op": "value", "of": {"sum": col, **({"where": cond} if cond else {})}}
        if by:
            spec["rank"] = {"by": by, "is": 1 if fn == "max" else -1}
    place = reserved.get("place", 1)
    if isinstance(place, bool) or not isinstance(place, int) or place == 0:
        raise MarkdownError(f"place={place} is not a place in a ranking: 1 is the largest, 2 "
                            "the second, -1 the smallest.", line, name)
    if "rank" in reserved:                             # rank=source: the largest of all sources
        by = tables.column(reserved["rank"], rows, table, line)
        spec["rank"] = {"by": by, "is": place}
    elif "place" in reserved:
        raise MarkdownError("place= goes with rank=<column>: rank=source, place=2 says this "
                            "is the second largest of all sources.", line, name)

    try:
        value, problem = recompute_claim(spec, rows)
    except ValueError as e:
        raise MarkdownError(f"{{={expr}}}: {e}", line, name) from None
    if value is None and fn in ("pct", "ratio") and _evaluate({"op": "value", "of": spec["before"]}, rows) == 0:
        raise MarkdownError(f"{{={expr}}}: the starting value is 0, and a change from 0 has no "
                            f"percent or ratio. State the two levels with value(), or the "
                            f"change in points with pp().", line, name)
    if value is None:
        raise MarkdownError(f"{{={expr}}} has no value: "
                            f"{problem or 'the rows hold no numbers'}.", line, name)
    if problem:
        raise MarkdownError(f"{{={expr}}}: {problem}.", line, name)

    unit = _UNIT.get(fn)
    if spec_format is not None:
        signed = bool(re.match(r"^.?[<>=^]?[+\- ]", spec_format)) or not change
        shown = value if signed else abs(value)
        try:
            text = format(shown, spec_format.strip())
        except (ValueError, TypeError):
            raise MarkdownError(f"{spec_format!r} is not a number format. Examples: "
                                "{=value(...):.1f}, {=value(...):,.0f}, {=share(...):.0%}.",
                                line, name) from None
    elif change:
        try:
            text = derive_claim_text(value, kind=unit or "auto")
        except ValueError as e:
            raise MarkdownError(f"{{={expr}}}: {e}", line, name) from None
    elif fn == "share":
        from .draft import _pct_str
        text = f"{_pct_str(value * 100)}%"
        value = round(float(value), 6)
    else:
        text = _fmt(value)
    return _Number(text, float(value), unit, spec, table)


_EXPR_OPEN = "{="


def _render(text: str, tables: _Tables, line: int) -> tuple[str, list[tuple[int, int, _Number]]]:
    """`text` with every {=...} written out, and where each one landed."""
    out: list[str] = []
    found: list[tuple[int, int, _Number]] = []
    pos = length = 0
    while True:
        start = text.find(_EXPR_OPEN, pos)
        if start < 0:
            out.append(text[pos:])
            break
        depth, quote, end = 0, "", None
        for i in range(start + 2, len(text)):
            ch = text[i]
            if quote:
                quote = "" if ch == quote else quote
            elif ch in "\"'":
                quote = ch
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            elif ch == "}" and depth <= 0:
                end = i
                break
        if end is None:
            raise MarkdownError("A {=...} is opened and never closed: "
                                f"{text[start:start + 40]!r}. End it with }}.",
                                line, tables.name)
        out.append(text[pos:start])
        length += len(text[pos:start])
        number = _number(text[start + 2:end], tables, line)
        number.source = text[start + 2:end].strip()
        out.append(number.text)
        found.append((length, length + len(number.text), number))
        length += len(number.text)
        pos = end + 1
    return "".join(out), found


_CUT_RE = re.compile(r"[,;:]\s|\s[—–-]\s|\s(?:and|while|but|whereas|then)\s")
_SENTENCE_END = re.compile(r"[.!?](?=\s+[A-ZÀ-Þ\"'“(])")
_LEAD_RE = re.compile(r"^(?:and|while|but|whereas|then)\s+", re.I)


def _claim_texts(text: str, found: list[tuple[int, int, _Number]]) -> list[str]:
    """The words that go with each number: its sentence, or its clause when a
    sentence states several. The vetter reads a claim's text for one figure,
    so each number gets a stretch of the sentence to itself."""
    if not found:
        return []
    bounds = [0] + [m.end() for m in _SENTENCE_END.finditer(text)] + [len(text)]

    def cut(left_end: int, right_start: int) -> tuple[int, int]:
        """Where the words of one number end and those of the next begin: the
        last comma, dash or conjunction between them, or right after the
        first number and its unit ("98%", "3x")."""
        gap = text[left_end:right_start]
        cuts = list(_CUT_RE.finditer(gap))
        if cuts:
            return left_end + cuts[-1].start(), left_end + cuts[-1].end()
        unit = len(gap) - len(gap.lstrip("%‰x×"))
        return left_end + unit, left_end + unit

    out = []
    for i, (start, end, _) in enumerate(found):
        lo = max(b for b in bounds if b <= start)
        hi = min(b for b in bounds if b >= end)
        if i and found[i - 1][1] > lo:                 # a number earlier in this sentence
            lo = cut(found[i - 1][1], start)[1]
        if i + 1 < len(found) and found[i + 1][0] < hi:
            hi = cut(end, found[i + 1][0])[0]
        clause = text[lo:hi].strip().strip(",;:").strip()
        out.append(_LEAD_RE.sub("", clause))
    return out


# ── the body ──────────────────────────────────────────────────────────────

@dataclass
class _Scene:
    line: int
    heading: str
    explicit_id: Optional[str] = None
    paragraphs: list[tuple[int, str]] = field(default_factory=list)
    chart: Optional[tuple[int, str, list[tuple[int, str]]]] = None   # line, opening, body


_HEADING_ID = re.compile(r"\s*\{#([A-Za-z0-9_-]+)\}\s*$")
# "- item", "* item", "1. item". A paragraph that opens with a year
# ("2024. A record.") is a sentence, so a marker has at most two digits.
_ITEM_RE = re.compile(r"^(?:[-*+]|\d{1,2}[.)])\s+")
_INLINE = [(re.compile(r"\[([^\]]+)\]\([^)]*\)"), r"\1"),
           (re.compile(r"\*\*(.+?)\*\*"), r"\1"), (re.compile(r"__(.+?)__"), r"\1"),
           (re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])"), r"\1"),
           (re.compile(r"`([^`]+)`"), r"\1")]


def _plain(text: str) -> str:
    """Inline Markdown as the words it marks: a scene's text is set as plain
    text, so emphasis and links are not drawn (their words are kept)."""
    for pattern, repl in _INLINE:
        text = pattern.sub(repl, text)
    return text


def _body(lines: list[str], first: int, name: str
          ) -> tuple[Optional[str], list[tuple[int, str]], list[_Scene]]:
    """(the # title if there is one, paragraphs before the first scene, scenes)."""
    title: Optional[str] = None
    lead: list[tuple[int, str]] = []
    scenes: list[_Scene] = []
    para: list[str] = []
    para_line = 0
    i = first

    def flush() -> None:
        nonlocal para
        if para:
            target = scenes[-1].paragraphs if scenes else lead
            target.append((para_line, " ".join(para)))
            para = []

    while i < len(lines):
        raw, n = lines[i], i + 1
        s = raw.strip()
        i += 1
        if not s:
            flush()
            continue
        if s.startswith("<!--"):
            flush()
            while "-->" not in lines[i - 1] and i < len(lines):
                i += 1
            continue
        if s.startswith("```") or s.startswith("~~~"):
            raise MarkdownError("A code block is not part of a story yet. For a chart, write "
                                "`::: chart <recipe> ...` and close it with `:::`.", n, name)
        if s.startswith(":::"):
            flush()
            opening = s[3:].strip()
            if not opening:
                raise MarkdownError("This ::: closes a block that was never opened. A block "
                                    "starts with `::: chart <recipe>`.", n, name)
            body: list[tuple[int, str]] = []
            while i < len(lines) and lines[i].strip() != ":::":
                if lines[i].strip().startswith(":::"):
                    raise MarkdownError(f"The block opened on line {n} is not closed before "
                                        "this one starts. Close it with ::: on its own line.",
                                        i + 1, name)
                if lines[i].strip():
                    body.append((i + 1, lines[i].strip()))
                i += 1
            if i >= len(lines):
                raise MarkdownError(f"The block `::: {opening}` is never closed. Put ::: on a "
                                    "line of its own after it.", n, name)
            i += 1
            if not scenes:
                raise MarkdownError("A chart belongs to a scene. Start the scene with a "
                                    "`## Heading` above this block.", n, name)
            if scenes[-1].chart:
                raise MarkdownError(f"This scene already has a chart (line {scenes[-1].chart[0]}). "
                                    "One chart per scene: start another scene with `## Heading`.",
                                    n, name)
            scenes[-1].chart = (n, opening, body)
            continue
        if s.startswith("#"):
            flush()
            marks = len(s) - len(s.lstrip("#"))
            text = s[marks:].strip()
            if marks == 1 and not scenes and title is None:
                title = text
            elif marks == 2:
                m = _HEADING_ID.search(text)
                scenes.append(_Scene(n, _HEADING_ID.sub("", text) if m else text,
                                     m.group(1) if m else None))
                if not scenes[-1].heading:
                    raise MarkdownError("A scene needs a headline: write words after the ##.",
                                        n, name)
            else:
                raise MarkdownError(f"`{'#' * marks}` headings are not part of a story yet. A "
                                    "scene starts with `## Heading`; write anything smaller "
                                    "as a paragraph.", n, name)
            continue
        if _ITEM_RE.match(s):                          # a list item is a paragraph of its own
            flush()
            s = _ITEM_RE.sub("", s)
        if not para:
            para_line = n
        para.append(s)
    flush()
    return title, lead, scenes


# ── chart blocks ──────────────────────────────────────────────────────────

def _tokens(text: str) -> list[str]:
    return [t for t in _split(text, " \t") if t]


def _option(raw: str, key: str) -> Any:
    if key in _LIST_OPTIONS:
        return [_scalar(v) for v in _split(raw, ",") if v.strip()]
    return _scalar(raw)


def _years(values: list[Any]) -> bool:
    return bool(values) and all(isinstance(v, int) and not isinstance(v, bool)
                                and 1000 <= v <= 2200 for v in values)


def _chart(scene: _Scene, sid: str, headline: str, tables: _Tables, source: str
           ) -> tuple[dict[str, Any], str, list[dict[str, Any]], str, str]:
    """(scene fields, the recipe's script, the scene's rows, the recipe, the
    table the rows come from) for a `::: chart` block."""
    from .cookbook import (
        list_recipes,
        recipe_columns,
        recipe_js,
        recipe_kind,
        recipe_optional_columns,
        recipe_options,
    )
    from .draft import _humanize

    assert scene.chart is not None
    line, opening, body = scene.chart
    name = tables.name
    words = _tokens(opening)
    recipes = [r.name for r in list_recipes()]
    if words[0] != "chart":
        raise MarkdownError(f"`::: {words[0]}` is not a block dstory knows." + _closest(words[0], ["chart"])
                            + " A chart is `::: chart <recipe> ...`.", line, name)
    if len(words) < 2 or "=" in words[1]:
        raise MarkdownError("`::: chart` needs the recipe that draws it: "
                            f"`::: chart line-reveal x=year y=value`. The recipes are: "
                            f"{', '.join(recipes)}.", line, name)
    recipe = words[1]
    if recipe not in recipes:
        raise MarkdownError(f"{recipe!r} is not a recipe." + _closest(recipe, recipes)
                            + f" The recipes are: {', '.join(recipes)}.", line, name)

    options: dict[str, tuple[Any, int]] = {}
    where: dict[str, Any] = {}
    filtering = False
    for w in words[2:]:
        if w == "where":
            filtering = True
            continue
        parts = _split(w, "=")
        if len(parts) != 2 or not parts[0]:
            raise MarkdownError(f"{w!r} is not an option. Write key=value (x=year), and put "
                                "a value with a space in quotes (x_label=\"Share of power\").",
                                line, name)
        key = str(_scalar(parts[0]))
        if not parts[1].strip():
            raise MarkdownError(f"{w!r} gives {key} no value. Write {key}=<value>, with no "
                                "space after the = sign.", line, name)
        if filtering:
            values = [_scalar(v) for v in _split(parts[1], ",") if v.strip()]
            if not values:
                raise MarkdownError(f"{w!r} keeps no rows: name at least one value "
                                    f"({key}=Coal,Gas).", line, name)
            where[key] = values if len(values) > 1 else values[0]
        else:
            options[key] = (_option(parts[1], key), line)
    for n, text in body:
        if ":" not in text:
            raise MarkdownError(f"Inside a chart block each line is `key: value` (alt: ...); "
                                f"this one has no colon: {text!r}.", n, name)
        key, raw = (part.strip() for part in text.split(":", 1))
        if key in ("alt", "source"):                    # a sentence, taken as it is written
            options[key] = (raw, n)
        elif key == "annotation":                       # annotation: x=2010 y=46 text="Peak: 46"
            note: dict[str, Any] = {}
            for w in _tokens(raw):
                parts = _split(w, "=")
                if len(parts) != 2 or not parts[0]:
                    raise MarkdownError(f"An annotation is written as key=value pairs "
                                        f"(annotation: x=2010 y=46 text=\"Peak: 46\"); {w!r} "
                                        "is not one.", n, name)
                note[str(_scalar(parts[0]))] = _scalar(parts[1])
            options[key] = (note, n)
        else:
            options[key] = (_option(raw, key), n)

    def take(key: str) -> Any:
        return options.pop(key)[0] if key in options else None

    table, rows = tables.get(take("data"), line, "A chart")
    tables.used.add(table)
    alt_line = options["alt"][1] if "alt" in options else line
    alt = take("alt")
    if alt:                                            # its numbers come from the data too
        alt = _render(str(alt), tables, alt_line)[0]
    order = take("order")
    annotation = take("annotation")
    source = take("source") or source
    if where:
        rows = tables.having(rows, where, table, line)
    rows = [dict(r) for r in rows]

    needs = recipe_columns(recipe)
    optional = recipe_optional_columns(recipe)
    config: dict[str, Any] = {}
    # A slope or a range from a long table: label=source x=year y=share start=2000 end=2024.
    if recipe in ("slope-chart", "range-dots") and ("x" in options or "y" in options):
        for key in ("label", "x", "y", "start", "end"):
            if key not in options:
                raise MarkdownError(
                    f"From a long table a {recipe} needs label, x, y, start and end: "
                    f"`::: chart {recipe} label=source x=year y=share start=2000 end=2024`. "
                    f"{key} is missing.", line, name)
        label, x, y = (tables.column(take(k), rows, table, line) for k in ("label", "x", "y"))
        first, last = take("start"), take("end")
        tables.having(rows, {x: first}, table, line)
        tables.having(rows, {x: last}, table, line)
        wide: dict[Any, dict[str, Any]] = {}
        for r in rows:
            for side, at in (("start", first), ("end", last)):
                if _same(r.get(x), at) and r.get(label) is not None:
                    wide.setdefault(r[label], {label: r[label]})[side] = r.get(y)
        rows = [r for r in wide.values() if r.get("start") is not None and r.get("end") is not None]
        if not rows:
            raise MarkdownError(f"No {label} has a {y} at both {x} = {first!r} and {x} = "
                                f"{last!r}.", line, name)
        config.update({"label": label, "start_label": str(first), "end_label": str(last)})
        used = [label, "start", "end"]
        described = f"{_humanize(y)} by {_humanize(label)}, {first} against {last}"
    else:
        used = []
        for key, default in needs.items():
            given = take(key)
            if given is None:
                if default in _columns(rows):
                    used.append(default)
                elif key not in optional:
                    raise MarkdownError(
                        f"A {recipe} reads a column for {key}: add {key}=<column>. The columns "
                        f"of {table!r} are: {_list(_columns(rows))}.", line, name)
                continue
            config[key] = tables.column(given, rows, table, line)
            used.append(config[key])
        col = lambda k: config.get(k, needs.get(k))          # noqa: E731
        first_two = [c for c in (col("y") or col("value"), col("x") or col("label")) if c]
        described = " by ".join(_humanize(c) for c in first_two)

    known = recipe_options(recipe)
    for key in list(options):
        if key in _COLUMN_KEYS and key not in needs:
            raise MarkdownError(f"A {recipe} has no {key}. It reads: "
                                f"{', '.join(needs) or 'no columns'}.", options[key][1], name)
        if key not in known:
            hint = (" To put the rows in order, write order=<column> (order=-<column> for "
                    "the largest first).") if key == "sort" else _closest(key, known)
            raise MarkdownError(f"{key!r} is not an option of {recipe}.{hint} Its options are: "
                                f"{', '.join(known)}; and for any chart: data, where, order, "
                                "alt, source, annotation.", options[key][1], name)
        config[key] = take(key)

    if order is not None:
        down = str(order).startswith("-")
        by = str(order).lstrip("+-")
        if by not in _columns(rows):
            raise MarkdownError(f"order={order}: {by!r} is not a column of the chart's rows "
                                f"({_list(_columns(rows))}).", line, name)
        rows.sort(key=lambda r: (r.get(by) is None, r.get(by) if r.get(by) is not None else 0),
                  reverse=down)
    keep = [c for c in _columns(rows) if c in used or c in where]
    rows = [{c: r.get(c) for c in keep} for r in rows]
    # A chart of the whole table, as it is, shows the table itself: one copy
    # in the page, shared with the numbers worked out from it.
    whole = rows == tables.tables[table]

    # A time axis written as years or as year-months is told to the recipe.
    xcol = config.get("x", needs.get("x"))
    if recipe == "line-reveal" and xcol and "parse" not in config:
        xs = [r.get(xcol) for r in rows if r.get(xcol) is not None]
        if _years(xs):
            for r in rows:
                if r.get(xcol) is not None:
                    r[xcol] = str(r[xcol])
            config["parse"] = "%Y"
        elif xs and all(isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}", v) for v in xs):
            config["parse"] = "%Y-%m"
        elif xs and not any(isinstance(v, str) and re.match(r"\d{4}-\d{2}-\d{2}", v)
                            for v in xs):
            # Not dates at all ("Jan", "Week 1"): labels, drawn in row order (#116).
            config["parse"] = None

    said = ", ".join(f"{_humanize(c)} {_list(v if isinstance(v, list) else [v])}"
                     for c, v in where.items())
    if not alt:
        alt = (f"{_NOUN.get(recipe, 'Chart')} of {described}" + (f", for {said}" if said else "")
               + ". " + headline.rstrip(".") + ".")
    out: dict[str, Any] = {"id": sid, "kind": recipe_kind(recipe), "headline": headline,
                           "dataset": table if whole else sid, "alt": alt}
    if config:
        out["config"] = config
    if annotation:
        out["annotation"] = annotation
    if source:
        out["source_line"] = f"Source: {str(source).rstrip('.')}."
    return out, recipe_js(recipe, sid), rows, recipe, table


# ── putting it together ───────────────────────────────────────────────────

def _slug(text: str) -> str:
    words = re.sub(r"\{=.*?\}", " ", text)
    s = re.sub(r"[^a-z0-9]+", "-", words.lower()).strip("-")
    return "-".join(s.split("-")[:5])


_STEP_LEAD = re.compile(r"^\*\*(.+?)\*\*\s*(.*)$", re.S)


def _chart_table(scene: _Scene) -> Optional[str]:
    """The table a scene's chart block names with data=, if it names one."""
    if not scene.chart:
        return None
    _, opening, body = scene.chart
    for w in _tokens(opening):
        parts = _split(w, "=")
        if len(parts) == 2 and parts[0] == "data":
            return str(_scalar(parts[1]))
    for _, text in body:
        key, _, raw = text.partition(":")
        if key.strip() == "data":
            return str(_scalar(raw))
    return None


def _spotlight(step: dict[str, Any], labels: list[str]) -> Optional[str]:
    """The bar a step is about: the label its headline names (failing that,
    its commentary). A step that names none leaves the recipe's own order."""
    for text in (step["headline"], step.get("commentary", "")):
        found = [(m.start(), -len(lab), lab) for lab in labels
                 for m in [re.search(r"(?<!\w)" + re.escape(lab) + r"(?!\w)", text, re.I)] if m]
        if found:
            return min(found)[2]
    return None


def loads(text: str, *, base: str | Path = ".", name: str = "story.md",
          tables: Optional[dict[str, list[dict[str, Any]]]] = None) -> Loaded:
    """The story a Markdown text describes. `base` is the folder `data:` is
    read from; `name` is how errors call the file. `tables` gives rows for
    table names directly, so their files are not read."""
    given = tables or {}
    base = Path(base)
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    front, at, first = _front_matter(lines, name)
    for key, allowed in _CHOICES.items():        # a value the page cannot take, said by its line
        if key in front and front[key] not in allowed:
            raise MarkdownError(f"{key}: {front[key]} is not one of the choices."
                                f"{_closest(front[key], list(allowed))} `{key}:` is "
                                f"{_or(allowed)}.", at[key], name)
    title, lead, scenes = _body(lines, first, name)

    notes: list[str] = []
    named: dict[str, list[dict[str, Any]]] = {}
    data = front.get("data")
    if isinstance(data, dict):
        if not data:
            raise MarkdownError("`data:` names no file. Write `data: sales.csv`, or one "
                                "`name: file` per line under it.", at["data"], name)
        for key, file in data.items():
            named[key], said = (given[key], []) if key in given else \
                _read_table(base / str(file), at[f"data.{key}"], name)
            notes += said
    elif data is not None:
        key = Path(str(data)).stem
        named[key], said = (given[key], []) if key in given else \
            _read_table(base / str(data), at["data"], name)
        notes += said
    for key, rows in named.items():
        if not rows:
            raise MarkdownError(f"The table {key!r} has a header line and no rows.",
                                at.get(f"data.{key}", at.get("data")), name)
        if len(rows) > MANY_ROWS:
            notes.append(f"{key} has {len(rows):,} rows, and a table a scene or a number uses "
                         "goes into the page whole. Aggregate it first if the file gets heavy.")
    tables = _Tables(named, name)

    meta: dict[str, Any] = {k: front[k] for k in META_KEYS if k in front}
    if "title" not in meta:
        if not title:
            raise MarkdownError("The story has no title. Add `title: ...` between two --- "
                                "lines at the top, or start with a `# Title` line.", 1, name)
        meta["title"] = title
    source = front.get("source", "")
    if source:
        meta["sources"] = [source]

    story: dict[str, Any] = {"meta": meta, "claims": [], "scenes": [], "datasets": {}}
    scripts: dict[str, str] = {}
    ids: list[str] = []

    numbers: list[dict[str, Any]] = []

    def wrote(found: list[tuple[int, int, _Number]], sid: Optional[str], line: int) -> None:
        numbers.extend({"line": line, "scene": sid, "expression": n.source, "writes": n.text,
                        "value": round(n.value, 6), "claim": None} for _, _, n in found)

    def state(sid: str, text: str, line: int) -> str:
        shown, found = _render(_plain(text), tables, line)
        wrote(found, sid, line)
        for k, ((_, _, number), words) in enumerate(zip(found, _claim_texts(shown, found))):
            numbers[len(numbers) - len(found) + k]["claim"] = \
                f"c-{sid.removeprefix('scene-')}-{len(story['claims']) + 1}"
            claim: dict[str, Any] = {"id": f"c-{sid.removeprefix('scene-')}-{len(story['claims']) + 1}",
                                     "text": words, "value": round(number.value, 6), "scene": sid,
                                     "from": {**number.spec, "dataset": number.table}}
            if number.unit:
                claim["unit"] = number.unit
            story["claims"].append(claim)
        return shown

    if lead and "deck" not in meta:
        parts = []
        for n, t in lead:
            shown, found = _render(_plain(t), tables, n)
            wrote(found, None, n)
            parts.append(shown)
        meta["deck"] = " ".join(parts)
    elif lead:
        raise MarkdownError("The text before the first ## is the story's deck, and the front "
                            "matter sets `deck:` too. Keep one.", lead[0][0], name)
    if not scenes:
        raise MarkdownError("The story has no scene. Start one with `## A headline`.",
                            len(lines), name)

    for k, sc in enumerate(scenes, start=1):
        sid = sc.explicit_id or f"scene-{_slug(sc.heading) or k}"
        if sid in ids:
            if sc.explicit_id:
                raise MarkdownError(f"Two scenes have the id {sid!r}.", sc.line, name)
            sid = f"{sid}-{k}"
        ids.append(sid)
        before = len(story["claims"])
        tables.scene = _chart_table(sc)
        headline = state(sid, sc.heading, sc.line)
        if sc.chart:
            entry, script, rows, recipe, charted = _chart(sc, sid, headline, tables, source)
            scripts[sid] = script
            story["datasets"][entry["dataset"]] = rows
        else:
            entry, recipe, charted = {"id": sid, "kind": "simple", "headline": headline}, None, None
        if entry["kind"] == "scrolly":
            steps = []
            for n, text in sc.paragraphs:
                m = _STEP_LEAD.match(text)
                if m:
                    head, rest = m.group(1), m.group(2)
                else:
                    cut = _SENTENCE_END.search(text)
                    head, rest = (text[:cut.end()], text[cut.end():]) if cut else (text, "")
                step = {"headline": state(sid, head.strip(), n).rstrip(".")}
                if rest.strip():
                    step["commentary"] = state(sid, rest.strip(), n)
                steps.append(step)
            if not steps:
                raise MarkdownError(f"A {recipe} steps through its chart as the reader scrolls, "
                                    "so the scene needs at least one paragraph under its "
                                    "heading: each paragraph is a step.", sc.chart[0], name)
            # Each step spotlights the bar it names.
            label = (entry.get("config") or {}).get("label", "label")
            labels = [str(r[label]) for r in rows if isinstance(r.get(label), str)]
            for step in steps:
                named_bar = _spotlight(step, labels)
                if named_bar:
                    step["state"] = named_bar
            entry["steps"] = steps
        elif sc.paragraphs:
            entry["commentary"] = " ".join(state(sid, t, n)
                                           for n, t in sc.paragraphs)
        # A number the rows of the scene's own chart give needs no other table.
        own = story["datasets"].get(entry.get("dataset", sid))
        for claim in story["claims"][before:]:
            if own is None or claim["from"]["dataset"] != charted:
                continue
            spec = {k: v for k, v in claim["from"].items() if k != "dataset"}
            try:
                same = _evaluate(spec, own) is not None and \
                    recompute_claim(spec, own) == recompute_claim(spec, named[charted])
            except ValueError:
                same = False
            if same:
                claim["from"] = spec
        story["scenes"].append(entry)

    for claim in story["claims"]:
        key = claim["from"].get("dataset")
        if key and key not in story["datasets"]:
            story["datasets"][key] = named[key]
    return Loaded(story, scripts, notes, numbers, name,
                  {**{entry["id"]: sc.line for entry, sc in zip(story["scenes"], scenes)},
                   **{f"meta.{key}": n for key, n in at.items() if key in META_KEYS}})


def load(path: str | Path) -> Loaded:
    """The story in a story.md file. Its `data:` files are read relative to it."""
    from .textio import read_text
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"{path} is not there.")
    return loads(read_text(path), base=path.parent, name=path.name)


# ── a story written out as Markdown ───────────────────────────────────────

@dataclass
class Written:
    """A story as Markdown: the text of story.md, the tables it reads
    ({path relative to story.md: file text}), and what could not be said in
    Markdown and was left out or left as typed text."""
    text: str
    files: dict[str, str]
    notes: list[str] = field(default_factory=list)

    def save(self, folder: str | Path, name: str = "story.md") -> Path:
        """Write story.md and its tables into `folder`; returns story.md."""
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        for rel, text in self.files.items():
            (folder / rel).parent.mkdir(parents=True, exist_ok=True)
            (folder / rel).write_text(text, encoding="utf-8", newline="\n")
        (folder / name).write_text(self.text, encoding="utf-8", newline="\n")
        return folder / name


_BARE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# How a figure is written, tried in this order: the first that reproduces
# the text is used.
_FORMATS = (".0f", ".1f", ".2f", ".3f", ",.0f", ",.1f", ",.2f")
_FIGURE = re.compile(r"[+\-]?\d[\d,]*(?:\.\d+)?")


def _quoted(text: str) -> Optional[str]:
    if "\n" in text:
        return None
    if '"' not in text:
        return f'"{text}"'
    return f"'{text}'" if "'" not in text else None


def _lit(v: Any) -> Optional[str]:
    """A value as {=...} and a chart line write it; None when they cannot."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v) if _same(_scalar(repr(v)), v) and not isinstance(_scalar(repr(v)), str) else None
    return _quoted(v) if isinstance(v, str) else None


def _col(name: Any) -> Optional[str]:
    return name if isinstance(name, str) and _BARE.fullmatch(name) else _lit(name)


def _word(v: Any) -> Optional[str]:
    """An option's value on a chart line: bare when that reads back the same."""
    if isinstance(v, str) and v and v != "where" and not re.search(r"[\s\"'=,]", v) \
            and _scalar(v) == v and isinstance(_scalar(v), str):
        return v
    return _lit(v)


def _expression(spec: dict[str, Any], data: Optional[str]) -> Optional[str]:
    """A claim's `from` as the inside of a {=...}; None when Markdown has no
    spelling for it."""
    op = spec.get("op")
    parts: list[Optional[str]]

    def conds(where: dict[str, Any]) -> list[Optional[str]]:
        return [None if _col(k) is None or _lit(v) is None else f"{_col(k)}={_lit(v)}"
                for k, v in where.items()]

    def where_of(operand: Any) -> dict[str, Any]:
        return dict(operand.get("where") or {}) if isinstance(operand, dict) else {}

    try:
        if op == "value":
            parts = [_col(spec["of"]["sum"])] + conds(where_of(spec["of"]))
        elif op in ("pct", "pp", "ratio"):
            a, b = spec["after"], spec["before"]
            wa, wb = where_of(a), where_of(b)
            if a["sum"] == b["sum"]:
                differs = [k for k in list(wa) + [k for k in wb if k not in wa]
                           if k not in wa or k not in wb or wa[k] != wb[k]]
                if len(differs) != 1 or differs[0] not in wa or differs[0] not in wb:
                    return None
                k = differs[0]
                lo, hi = _lit(wb[k]), _lit(wa[k])
                span = None if None in (_col(k), lo, hi) else f"{_col(k)}={lo}..{hi}"
                parts = [_col(a["sum"])] + conds({c: v for c, v in wa.items() if c != k}) + [span]
            elif wa == wb:
                cols = (_col(b["sum"]), _col(a["sum"]))
                parts = [None if None in cols else f"{cols[0]}..{cols[1]}"] + conds(wa)
            else:
                return None
            if op == "pp" and spec.get("scale") not in (None, 1, 1.0):
                parts.append(f"scale={_lit(spec['scale'])}")
        elif op == "share":
            part, whole = spec["part"], spec["whole"]
            wp, ww = where_of(part), where_of(whole)
            extra = [k for k in wp if k not in ww]
            if part["sum"] != whole["sum"] or len(extra) != 1 or \
                    any(k not in wp or wp[k] != v for k, v in ww.items()):
                return None
            parts = [_col(part["sum"])] + conds({extra[0]: wp[extra[0]]}) + conds(ww)
        else:
            return None
    except (KeyError, TypeError):
        return None
    rank = spec.get("rank")
    if isinstance(rank, dict):
        by, place = _col(rank.get("by")), rank.get("is", 1)
        if by is None or isinstance(place, bool) or not isinstance(place, int) or place == 0:
            return None
        parts.append(f"rank={by}")
        if place != 1:
            parts.append(f"place={place}")
    if data:
        parts.append(f"data={_word(data)}")
    return None if any(p is None for p in parts) else f"{op}({', '.join(p for p in parts if p)})"


def _csv_text(rows: list[dict[str, Any]]) -> Optional[str]:
    """The rows as a CSV that reads back as the same rows, or None."""
    import csv
    import io

    from .tables import rows_of

    cols = _columns(rows)
    if not cols or any(not isinstance(c, str) for c in cols):
        return None
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(cols)
    for r in rows:
        w.writerow(["" if r.get(c) is None else
                    (repr(r[c]) if isinstance(r[c], float) else r[c]) for c in cols])
    try:
        back, said = rows_of(out.getvalue())
    except ValueError:
        return None
    def alike(a: Any, b: Any) -> bool:                # 46 and 46.0 are one number
        number = (int, float)
        if isinstance(a, bool) or isinstance(b, bool):
            return False
        return a == b and (type(a) is type(b) or (isinstance(a, number) and isinstance(b, number)))

    same = not said and len(back) == len(rows) and all(
        alike(b.get(c), r.get(c)) for b, r in zip(back, rows) for c in cols)
    return out.getvalue() if same else None


def to_markdown(story: dict[str, Any], scenes: dict[str, str], *,
                data_folder: str = "data") -> Written:
    """A story dict and its recipe scripts as a story.md and the tables it
    reads. Each figure a claim backs is written as a {=...} where Markdown
    has a spelling that reproduces the sentence; a sentence it cannot
    reproduce stays as typed, and `notes` says so. `loads()` of the result
    gives the same headlines, text, charts and tables.

    Raises ValueError for a scene Markdown cannot hold yet: one that is not
    drawn by a cookbook recipe (a Vizzu chart, a figure, a script of your own).
    """
    from .cookbook import list_recipes
    from .receipts import figure_spans

    meta = story.get("meta") or {}
    datasets: dict[str, list[dict[str, Any]]] = story.get("datasets") or {}
    notes: list[str] = []
    recipes = {r.name for r in list_recipes()}

    def one_line(text: Any) -> str:
        return " ".join(str(text).split())

    def front(value: Any) -> str:
        text = one_line(value)
        if str(_scalar(text)) == text:
            return text
        q = _quoted(text)
        return q if q is not None and str(_scalar(q)) == text else text

    used = []
    for sc in story.get("scenes") or []:
        if sc.get("dataset") and sc["dataset"] not in used:
            used.append(sc["dataset"])
    for c in story.get("claims") or []:
        key = (c.get("from") or {}).get("dataset") if isinstance(c.get("from"), dict) else None
        if key and key not in used:
            used.append(key)
    for key in used:
        if key not in datasets:
            raise ValueError(f"The story names the dataset {key!r} and has no such dataset.")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", key):
            raise ValueError(f"The dataset {key!r} cannot be a table name in Markdown: use "
                             "letters, digits, '-', '_' and '.'.")
    files: dict[str, str] = {}
    paths: dict[str, str] = {}
    for key in used:
        text = _csv_text(datasets[key])
        paths[key] = f"{data_folder}/{key}.{'csv' if text is not None else 'json'}"
        files[paths[key]] = text if text is not None else \
            json.dumps(datasets[key], indent=1, ensure_ascii=False) + "\n"

    head = ["---"]
    for key in META_KEYS:
        value = meta.get(key)
        if not isinstance(value, str) or not value.strip():
            continue
        if (key, value) in (("audience", "general-public"), ("mode", "scroll"), ("dir", "ltr")):
            continue
        head.append(f"{key}: {front(value)}")
    sources = meta.get("sources") or []
    names = [s if isinstance(s, str) else (s or {}).get("name") for s in sources]
    source = names[0] if len(names) == 1 and isinstance(names[0], str) else ""
    if source:
        head.append(f"source: {front(source)}")
        if isinstance(sources[0], dict) and any(v for k, v in sources[0].items() if k != "name"):
            notes.append("meta.sources: only the source's name is kept; its link and other "
                         "details have no front-matter key yet.")
    elif sources:
        notes.append("meta.sources: Markdown names one source; the story has "
                     f"{len(sources)}, so none is written.")
    for key in meta:
        if key not in META_KEYS and key != "sources" and meta[key] not in (None, {}, [], ""):
            notes.append(f"meta.{key} has no front-matter key yet and is left out.")
    if len(paths) == 1 and Path(next(iter(paths.values()))).stem == next(iter(paths)):
        head.append(f"data: {next(iter(paths.values()))}")
    elif paths:
        head.append("data:")
        head += [f"  {key}: {path}" for key, path in paths.items()]
    head.append("---")

    tables = _Tables({k: datasets[k] for k in used}, "story.md")
    claims = [c for c in story.get("claims") or [] if isinstance(c, dict)]
    lang = meta.get("lang")
    body: list[str] = []
    taken: set[int] = set()

    def prose(text: str, sid: str, what: str) -> str:
        """`text` with the figure of each claim it states written as {=...}."""
        edits: list[tuple[int, int, str]] = []
        for i, claim in enumerate(claims):
            said = claim.get("text")
            if claim.get("scene") != sid or not isinstance(said, str) or not said \
                    or i in taken or said not in text:
                continue
            taken.add(i)
            spec = claim.get("from")
            if not isinstance(spec, dict):
                continue
            at = text.index(said)
            table = spec.get("dataset") or tables.scene
            inner = _expression({k: v for k, v in spec.items() if k != "dataset"},
                                table if table != (tables.default or tables.scene) else None)
            spans = figure_spans(said, claim, lang) if inner else []
            edit = None
            for a, b in spans[:1]:
                shown = said[a:b]
                m = _FIGURE.match(shown)
                tries = ["{=" + inner + "}"]
                if m:
                    rest = shown[m.end():]
                    tries += ["{=" + inner + ":" + f + "}" + rest for f in _FORMATS]
                    if spec.get("op") == "share" and rest.startswith("%"):
                        tries += ["{=" + inner + ":" + f[:-1] + "%}" + rest[1:] for f in _FORMATS[:3]]
                    # "29-fold" backed by a percent change, "up 40%" by a ratio:
                    # the same two operands, written as the figure the text gives.
                    other = {"pct": "ratio", "ratio": "pct"}.get(spec.get("op"))
                    if other:
                        twin = other + inner[len(spec["op"]):]
                        tries += ["{=" + twin + ":" + f + "}" + rest for f in _FORMATS]
                for candidate in tries:
                    try:
                        if _render(candidate, tables, 0)[0] == shown:
                            edit = (at + a, at + b, candidate)
                            break
                    except MarkdownError:
                        break
                if edit is None and spec.get("op") in ("pct", "pp", "ratio"):
                    try:                               # "tripled", "rose 25-fold": the whole phrase
                        phrase = _render("{=" + inner + "}", tables, 0)[0]
                    except MarkdownError:
                        phrase = ""
                    start = said.find(phrase) if phrase else -1
                    if start >= 0 and start <= a < start + len(phrase):
                        edit = (at + start, at + start + len(phrase), "{=" + inner + "}")
            if edit is None:
                notes.append(f"{sid}: the figure in {said!r} stays as typed text (Markdown has "
                             "no {=...} that writes this sentence), so it no longer follows "
                             "the data.")
            elif not any(edit[0] < e[1] and e[0] < edit[1] for e in edits):
                edits.append(edit)
        out = text
        for a, b, rep in sorted(edits, reverse=True):
            out = out[:a] + rep + out[b:]
        try:
            if _render(_plain(out), tables, 0)[0] == text:
                return out
        except MarkdownError:
            pass
        if edits:
            notes.append(f"{sid}: the {what} stays as typed text.")
        if _plain(text) != text:
            notes.append(f"{sid}: the {what} holds Markdown marks (*, `, [..](..)); they are "
                         "read as emphasis and dropped when the story is built.")
        return text

    for sc in story.get("scenes") or []:
        sid = sc.get("id") or ""
        script = scenes.get(sid, "")
        m = re.match(r"\s*// recipe: ([a-z-]+)", script)
        recipe = m.group(1) if m and m.group(1) in recipes else None
        if (sc.get("kind") or "simple") not in ("simple", "scrolly") or sc.get("figure") or \
                (sc.get("dataset") and not recipe) or (script and not recipe):
            raise ValueError(
                f"Scene {sid!r} is not drawn by a cookbook recipe (it is a "
                f"{sc.get('kind') or 'simple'} scene"
                + (" with a script of its own" if script and not recipe else "")
                + "), and a story.md holds recipe charts and text for now.")
        tables.scene = sc.get("dataset") if recipe else None
        headline = prose(one_line(sc.get("headline") or sid), sid, "headline")
        slug = f"scene-{_slug(sc.get('headline') or '')}"
        body.append(f"## {headline}" + ("" if slug == sid else f" {{#{sid}}}"))
        body.append("")
        steps = sc.get("steps") or []
        if sc.get("kind") == "scrolly":
            if one_line(sc.get("commentary") or ""):
                notes.append(f"{sid}: a stepping scene's commentary has no place in Markdown "
                             "yet; its steps are written.")
            for k, step in enumerate(steps):
                lead = one_line(step.get("headline") or "")
                lead = prose(lead, sid, f"headline of step {k + 1}")
                lead += "" if lead[-1:] in ".!?" else "."
                rest = prose(one_line(step.get("commentary") or ""), sid,
                             f"text of step {k + 1}")
                body += [f"**{lead}**" + (f" {rest}" if rest else ""), ""]
        elif one_line(sc.get("commentary") or ""):
            body += [prose(one_line(sc["commentary"]), sid, "commentary"), ""]
        if not recipe:
            continue
        words = [f"::: chart {recipe}"]
        if len(paths) > 1:
            words.append(f"data={_word(sc['dataset'])}")
        for key, value in (sc.get("config") or {}).items():
            if isinstance(value, list) and key in _LIST_OPTIONS:
                items = [_word(v) for v in value]
                if value and None not in items:
                    words.append(f"{key}={','.join(items)}")
                elif value:
                    notes.append(f"{sid}: config.{key} holds a value a chart line cannot "
                                 "write and is left out.")
            elif isinstance(value, (list, dict)) or value is None or _word(value) is None \
                    or not _BARE.fullmatch(str(key)):
                if value not in (None, [], {}):
                    notes.append(f"{sid}: config.{key} has no spelling on a chart line yet "
                                 "and is left out.")
            else:
                words.append(f"{key}={_word(value)}")
        body.append(" ".join(words))
        if sc.get("alt"):
            body.append(f"alt: {one_line(sc['alt'])}")
        line = sc.get("source_line") or ""
        own = re.fullmatch(r"Source: (.+?)\.?", line)
        if line and (not source or line != f"Source: {source.rstrip('.')}."):
            if own:
                body.append(f"source: {own.group(1)}")
            else:
                notes.append(f"{sid}: the source line {line!r} is not of the form "
                             "'Source: ...' and is left out.")
        elif source and not line:
            notes.append(f"{sid}: the scene had no source line; in Markdown it gets the "
                         "story's source.")
        note = sc.get("annotation")
        if isinstance(note, dict) and note:
            pairs = [None if not _BARE.fullmatch(str(k)) or _word(v) is None else f"{k}={_word(v)}"
                     for k, v in note.items()]
            if None in pairs:
                notes.append(f"{sid}: the annotation holds a value a chart block cannot "
                             "write and is left out.")
            else:
                body.append("annotation: " + " ".join(pairs))
        for key in ("width", "chrome", "tooltip", "a11y", "table_columns", "table_format",
                    "plain_numbers", "style"):
            if sc.get(key) not in (None, "default", True, {}, []):
                notes.append(f"{sid}: {key} has no spelling in a chart block yet and is "
                             "left out.")
        body += [":::", ""]

    text = "\n".join(head) + "\n\n" + "\n".join(body).rstrip("\n") + "\n"
    # What was written is read back: anything that reads differently is said.
    try:
        back = loads(text, tables={k: datasets[k] for k in used}).story
    except MarkdownError as e:
        raise ValueError(f"The story could not be written as Markdown: {e}") from None
    then = {s.get("id"): s for s in story.get("scenes") or []}
    for sc in back["scenes"]:
        was = then.get(sc["id"]) or {}
        for key in ("headline", "commentary", "alt"):
            if one_line(was.get(key) or "") != one_line(sc.get(key) or "") and \
                    not (key == "commentary" and sc["kind"] == "scrolly"):
                notes.append(f"{sc['id']}: the {key} reads differently once written as "
                             f"Markdown: {sc.get(key)!r}.")
        a = [(one_line(s.get("headline") or "").rstrip("."), one_line(s.get("commentary") or ""),
              s.get("state")) for s in was.get("steps") or []]
        b = [(s["headline"], s.get("commentary", ""), s.get("state")) for s in sc.get("steps") or []]
        if a != b:
            notes.append(f"{sc['id']}: the steps read differently once written as Markdown "
                         "(a step spotlights the bar its headline names).")
    return Written(text, files, notes)
