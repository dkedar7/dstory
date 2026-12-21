"""Reading a delimited text file the way the person who saved it expects.

`pd.read_csv(path)` assumes commas between fields and a point in numbers. A
spreadsheet in most of Europe exports semicolons between fields and a comma
in numbers:

    country;tonnes
    United States;14,3

Read with the defaults, the header is one column, "country;tonnes"; each row
has one comma, so one field more than the header, and pandas takes the first
field as an index. What is left as the data is the digit after each decimal
comma. `dstory draft` wrote a story from those digits and vetted it (#97).

Nothing here guesses silently: `read_delimited` returns what it assumed, and
the CLI and the MCP tools pass that on.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Iterable

SEPARATORS = (",", ";", "\t", "|")
_SEP_NAME = {";": "semicolons", "\t": "tabs", "|": "vertical bars"}

# 1.234   12.345.678: a whole number grouped with points (1234 where the
# decimal mark is a comma; 1.234 where it is a point). Not 0.125.
_POINT_GROUPED = re.compile(r"[+-]?[1-9]\d{0,2}(?:\.\d{3})+")
# 14,3   -0,5   1.234,5   1.234.567,89
_COMMA_DECIMAL = re.compile(r"[+-]?(?:\d+|[1-9]\d{0,2}(?:\.\d{3})+),\d+")
# 1,234   12,345,678   1,234.5: an English thousands grouping. Not 0,125.
_COMMA_GROUPED = re.compile(r"[+-]?[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?")
_WHOLE = re.compile(r"[+-]?\d+")
_POINT_DECIMAL = re.compile(r"[+-]?\d*\.\d+(?:[eE][+-]?\d+)?")


def _cells(line: str, sep: str) -> list[str]:
    """The fields of one line. A separator inside double quotes does not split."""
    out, cur, quoted = [], [], False
    for ch in line:
        if ch == '"':
            quoted = not quoted
        elif ch == sep and not quoted:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return out


def sniff_separator(text: str) -> str:
    """The character that separates the fields of `text`, the start of a file.

    A candidate has to split the header line. One that splits every line into
    as many fields as the header beats one that does not, then the one that
    makes more columns, then a comma. So a comma-separated file stays one
    whatever its text columns hold, and a file with no separator at all (one
    column) is read as before.
    """
    lines = [ln for ln in text.splitlines() if ln.strip()][:200]
    scores = {}
    for sep in SEPARATORS:
        counts = [len(_cells(ln, sep)) - 1 for ln in lines]
        if counts and counts[0]:
            steady = sum(c == counts[0] for c in counts) >= 0.9 * len(counts)
            scores[sep] = (steady, counts[0], -SEPARATORS.index(sep))
    return max(scores, key=lambda s: scores[s]) if scores else ","


def number_style(values: Iterable[str]) -> tuple[int, int, int]:
    """How the number-like strings in `values` are written.

    Returns (proofs of a decimal comma, values only a decimal point explains,
    values that are not numbers either way). "14,3" and "1.234,5" are proofs:
    a comma that is not followed by exactly three digits cannot be a thousands
    separator. "1,234" and "1.234" are neither: each reads both ways. "7.5"
    and "1,234,567" need a decimal point.
    """
    proof = english = other = 0
    for v in values:
        if _COMMA_DECIMAL.fullmatch(v):
            proof += not _COMMA_GROUPED.fullmatch(v)
        elif _WHOLE.fullmatch(v) or _POINT_GROUPED.fullmatch(v):
            pass
        elif _POINT_DECIMAL.fullmatch(v) or _COMMA_GROUPED.fullmatch(v):
            english += 1
        else:
            other += 1
    return proof, english, other


def uses_decimal_comma(values: Iterable[str]) -> bool:
    """True when the numbers in `values` are written with a decimal comma:
    at least one can be nothing else, and none needs a decimal point."""
    proof, english, _ = number_style(values)
    return proof > 0 and english == 0


def from_decimal_comma(value: str) -> str:
    """"1.234,5" as "1234.5". Other text comes back as it is."""
    if _COMMA_DECIMAL.fullmatch(value) or _POINT_GROUPED.fullmatch(value):
        return value.replace(".", "").replace(",", ".")
    return value


def decimal_comma_example(values: Iterable[str]) -> str:
    """'"14,3" is 14.3', from the first value that proves the decimal comma."""
    for v in values:
        if _COMMA_DECIMAL.fullmatch(v) and not _COMMA_GROUPED.fullmatch(v):
            return f'"{v}" is {float(from_decimal_comma(v))}'
    return ""


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _texts(series: Any) -> list[str]:
    return [t for t in (str(v).strip() for v in series.dropna()) if t]


def read_delimited(path: str | Path) -> tuple[Any, list[str]]:
    """(DataFrame, notes) for a .csv, .tsv or .txt file.

    The separator is found from the first lines (a .tsv is tab-separated by
    name). A column in which every value is a number written with a decimal
    comma becomes numeric. In a file that has such a column, a column of
    whole numbers grouped with points ("1.200") is read as whole numbers, not
    as 1.2. `notes` says what was assumed, one sentence each, and is empty
    for a comma-separated file with decimal points.

    The file may be UTF-8 (with or without a byte-order mark), UTF-16 with
    its mark, or Windows-1252, which Excel's plain "CSV" writes (#96); the
    last two are said in `notes`.

    Raises ValueError when the rows have more fields than the header line:
    pandas would take the extra field as an index and shift every column.
    """
    import pandas as pd

    from .textio import table_encoding

    path = Path(path)
    encoding, encoding_note = table_encoding(path)
    tsv = path.suffix.lower() == ".tsv"
    if tsv:
        sep = "\t"
    else:
        with path.open("rb") as f:
            head = f.read(1 << 16)
        text = head.decode(encoding, errors="replace")
        if len(head) == 1 << 16:                 # the last line may be cut short
            text = text.rsplit("\n", 1)[0]
        sep = sniff_separator(text)
    df = pd.read_csv(path, sep=sep, encoding=encoding)
    if not isinstance(df.index, pd.RangeIndex):
        raise ValueError(
            f"the rows have more fields than the header line, which has {len(df.columns)}. "
            "A value that contains the separator must be in double quotes.")

    notes = [encoding_note] if encoding_note else []
    if sep != "," and not tsv:
        notes.append(f"Read {path.name} as separated by {_SEP_NAME[sep]}.")

    def is_text(s: Any) -> bool:
        return bool(pd.api.types.is_object_dtype(s) or pd.api.types.is_string_dtype(s))

    comma = []
    for col in df.columns:
        if is_text(df[col]):
            proof, english, other = number_style(_texts(df[col]))
            if proof and not english and not other:
                comma.append(col)
    if not comma:
        return df, notes

    # The file writes numbers with a decimal comma. Read it again as text: the
    # columns pandas already made numbers of have lost what they looked like.
    raw = pd.read_csv(path, sep=sep, dtype=str, encoding=encoding)
    for col in comma:
        df[col] = pd.to_numeric(
            raw[col].map(lambda v: v if pd.isna(v) else from_decimal_comma(v.strip())),
            errors="coerce")
    notes.append(f"Read {_and([str(c) for c in comma])} with a decimal comma: "
                 f"{decimal_comma_example(_texts(raw[comma[0]]))}.")

    grouped, example = [], ""
    for col in df.columns:
        if col in comma or not pd.api.types.is_float_dtype(df[col]):
            continue
        values = _texts(raw[col])
        marked = [v for v in values if _POINT_GROUPED.fullmatch(v)]
        if marked and all(_WHOLE.fullmatch(v) or _POINT_GROUPED.fullmatch(v) for v in values):
            df[col] = pd.to_numeric(
                raw[col].map(lambda v: v if pd.isna(v) else v.strip().replace(".", "")),
                errors="coerce")
            grouped.append(str(col))
            example = example or f'"{marked[0]}" is {marked[0].replace(".", "")}'
    if grouped:
        notes.append(f"Read {_and(grouped)} as whole numbers grouped with points: {example}.")
    return df, notes
