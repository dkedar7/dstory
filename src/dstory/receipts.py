"""Receipts (#76): where each claim's figure sits in the text a reader sees.

A claim with a `from` can be recomputed from the data inlined in the page.
The runtime (runtime/receipts.js) turns the figure into a small link; a click
shows the rows, the arithmetic and the result, recomputed in the reader's
browser. This module finds the figure. It reads the text with the vetter's
own readers, so the link sits on exactly the number the vetter checked.
"""

from __future__ import annotations

import importlib
import re
from typing import Any, Optional

from .prep import _FROM_OPS, recompute_claim

# What milestone 1 shows a receipt for. A claim with a `rank` gets the
# receipt of its number; the ranking itself is checked at build time.
RECEIPT_OPS = ("pct", "pp", "ratio", "value", "share")

_POINTS_AFTER_RE = re.compile(r"^(?:\s*|-)(?:percentage[- ]points?|points?|pp)\b", re.I)
_RATIO_AFTER_RE = re.compile(r"^(?:[- ]?fold\b|\s?times\b|x\b|×)", re.I)


def receipts_wanted(data: dict[str, Any], scene: dict[str, Any]) -> bool:
    """scene.a11y.receipts, then meta.a11y.receipts; on unless set to false."""
    for holder in (scene, data.get("meta") or {}):
        opts = holder.get("a11y") if isinstance(holder, dict) else None
        if isinstance(opts, dict) and opts.get("receipts") is not None:
            return opts["receipts"] is not False
    return True


def scene_fields(scene: dict[str, Any]) -> list[tuple[str, str]]:
    """[(path, text)] for each piece of a scene's text the runtime renders
    as a heading or a paragraph: "headline", "commentary", "steps.0.headline",
    "frames.1.commentary". A custom scene draws its own text and has none."""
    kind = scene.get("kind") or "simple"
    if kind == "custom":
        return []
    out: list[tuple[str, str]] = []
    chrome = scene.get("chrome") is not False
    own = {"simple": chrome, "scrolly": chrome, "focus": chrome, "pinned": chrome,
           "bleed": True}.get(kind, False)
    keys = ("headline", "commentary") if own else (("headline",) if kind == "vizzu" else ())
    for k in keys:
        if isinstance(scene.get(k), str) and scene[k].strip():
            out.append((k, scene[k]))
    for group in (("steps",) if kind in ("scrolly", "focus") else ("frames",) if kind == "vizzu"
                  else ()):
        for i, step in enumerate(scene.get(group) or []):
            if isinstance(step, dict):
                for k in ("headline", "commentary"):
                    if isinstance(step.get(k), str) and step[k].strip():
                        out.append((f"{group}.{i}.{k}", step[k]))
    return out


def _stated(claim: dict[str, Any], v: Any) -> dict[Optional[str], list[float]]:
    """What a figure must round to, by how it is written: {"pct": [...],
    "pp": [...], "ratio": [...], None: [...]} (None is a bare number). A
    percent is only held against the percent, a multiple against the ratio:
    "200%" never stands for a ratio of 2, nor "50%" for a change of 0.5%.
    A bare number is held against the claim's value as it is stored; it only
    counts in the claim's own sentence (see figure_spans)."""
    value, op, unit = float(claim["value"]), claim["from"]["op"], claim.get("unit")
    bare = [abs(value)]
    if unit == "pp" or op == "pp":
        return {"pp": [abs(value)], None: bare}
    if op == "value":
        return {None: bare, "pct": [abs(value)]}
    if op == "share":
        frac = value / 100 if 1 < abs(value) <= 100 else value     # 52.5 for 52.5% (#73)
        return {"pct": [abs(frac) * 100], None: sorted({abs(frac), abs(value)})}
    if unit == "pct" or (unit is None and op == "pct"):
        pct, ratio = value, 1 + value / 100
    else:
        pct, ratio = (value - 1) * 100, value
    return {"pct": [abs(pct)], "ratio": [ratio] + ([1 / ratio] if 0 < ratio < 1 else []),
            None: bare}


def _candidates(text: str, claim: dict[str, Any], lang: Any
                ) -> list[tuple[int, int, bool, bool]]:
    """Every stretch of `text` that may state the claim's value, as (start,
    end, marked, year). marked: it carries the claim's own unit ("31 points"
    for a point change, "12%", "3 times", "tripled"), so it states this kind
    of figure and not some other number that happens to be equal."""
    # The vetter's readers. Imported late (vet is heavy) and by name: the
    # package exports a function called vet, which hides the module.
    v = importlib.import_module("dstory.vet")

    op = claim["from"]["op"]
    stated = _stated(claim, v)
    eng = v._english_numbers(text, lang)    # same length as text
    dates = v._date_spans(text, lang)
    found: list[tuple[int, int, bool, bool]] = []
    for m in v._LEVEL_NUM_RE.finditer(eng):
        if v._overlaps(dates, m.start("int"), m.end("int")) or v._label_number(eng, m):
            continue
        start = m.start("int")
        while start > m.start() and eng[start - 1] in "-\u2212$\u20ac\u00a3\u00a5":
            start -= 1
        end, after = m.end(), eng[m.end():]
        kind: Optional[str] = None
        word = v._PCT_WORD_AFTER_RE.match(after)
        if m.group("pct") or word:
            kind, end = "pct", end + (word.end() if word and not m.group("pct") else 0)
        elif (w := _POINTS_AFTER_RE.match(after)):
            kind, end = "pp", end + w.end()
        elif (w := _RATIO_AFTER_RE.match(after)) and not m.group("suf"):
            kind, end = "ratio", end + w.end()
        else:
            local = v._local_scale(m, eng, lang) if v._lang_parts(lang)[0] not in ("", "en") else None
            if local:
                end = max(end, local[1])
        if kind not in stated:
            continue
        mant, scale, step, hedged, _pct = v._number_parts(m, eng, lang)
        if not any(v._number_fits((mant, scale, step, hedged, False), n) for n in stated[kind]):
            continue
        marked = kind is not None and op != "value"
        found.append((start, end, marked, v._year_of(m) is not None))
    ratio = v._claim_ratio(claim)
    if ratio is not None and "ratio" in stated:
        for start, end, _said, judge, _legacy in v._ratio_mention_spans(text):
            if judge(ratio) in ("ok", "weak"):
                # The wording wins over a number inside it ("rose 12-fold").
                found = [f for f in found if f[1] <= start or f[0] >= end]
                found.append((start, end, True, False))
    return sorted(found)


def figure_spans(text: str, claim: dict[str, Any], lang: Any = None, *,
                 own: bool = True) -> list[tuple[int, int]]:
    """Where `text` states the claim's figure, as (start, end) offsets.

    own=True is the claim's own sentence: a figure with the claim's unit is
    taken, and failing that the first number that rounds to its value.
    own=False is other text in the scene: only a figure with the claim's
    unit counts, so "16 countries" is never linked to a 16-point fall."""
    cands = _candidates(text, claim, lang)
    marked = [(a, b) for a, b, m, _ in cands if m]
    if marked or not own:
        return marked
    plain = [(a, b) for a, b, _, year in cands if not year]
    if plain:
        return plain[:1]
    if claim["from"]["op"] == "value":      # "the record came in 2019": a year can be a level
        return [(a, b) for a, b, _, _ in cands][:1]
    return []


def _backed(data: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """[(claim, its scene)] for every claim a receipt can be shown for: it
    has a `from` of a known op, a numeric value, a scene, and it still
    follows from the dataset."""
    datasets = data.get("datasets") if isinstance(data.get("datasets"), dict) else {}
    scenes = {s.get("id"): s for s in data.get("scenes") or [] if isinstance(s, dict)}
    out = []
    for c in data.get("claims") or []:
        if not isinstance(c, dict) or not isinstance(c.get("from"), dict) or not c.get("id"):
            continue
        spec, value = c["from"], c.get("value")
        if spec.get("op") not in RECEIPT_OPS or spec.get("op") not in _FROM_OPS:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        scene = scenes.get(c.get("scene"))
        if scene is None:
            continue
        rows = datasets.get(spec.get("dataset") or scene.get("dataset"))
        if not isinstance(rows, list):
            continue
        try:
            got, _ = recompute_claim(spec, rows)
        except (ValueError, TypeError, KeyError):
            continue
        if got is not None:
            out.append((c, scene))
    return out


def runtime_wanted(data: dict[str, Any]) -> bool:
    """Whether a bundle of this story carries the receipts runtime: a scroll
    story with a claim a receipt can be shown for, in a scene that has not
    turned receipts off. Any other story is byte for byte what it was."""
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    if meta.get("mode") == "slides":        # milestone 2 of #76
        return False
    return any(receipts_wanted(data, scene) for _, scene in _backed(data))


def receipt_marks(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Every figure the runtime turns into a receipt link, in reading order:
    [{"claim", "scene", "field", "start", "end", "said"}, ...].

    `field` is a path into the scene ("headline", "steps.0.commentary") and
    start/end are offsets into that text. Empty in slides mode (milestone 2)
    and for scenes with "a11y": {"receipts": false}."""
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    if meta.get("mode") == "slides":
        return []
    lang = meta.get("lang")
    order = {s.get("id"): i for i, s in enumerate(data.get("scenes") or []) if isinstance(s, dict)}
    marks: list[dict[str, Any]] = []
    taken: dict[tuple[Any, str], list[tuple[int, int]]] = {}

    def take(claim: dict[str, Any], scene: dict[str, Any], path: str, field: str,
             spans: list[tuple[int, int]]) -> None:
        used = taken.setdefault((scene.get("id"), path), [])
        for a, b in sorted(set(spans)):
            if any(a < y and x < b for x, y in used):
                continue                    # another claim already has this stretch
            used.append((a, b))
            marks.append({"claim": claim["id"], "scene": scene.get("id"), "field": path,
                          "start": a, "end": b, "said": field[a:b]})

    backed = [(c, s) for c, s in _backed(data) if receipts_wanted(data, s)]
    # Each claim's own sentence first, so no other claim can take its figure.
    own: dict[tuple[Any, str, str], tuple[int, int]] = {}
    for claim, scene in backed:
        text = str(claim.get("text") or "")
        for path, field in scene_fields(scene):
            at = field.find(text) if text.strip() else -1
            if at != -1:
                own[claim["id"], scene.get("id"), path] = (at, at + len(text))
                take(claim, scene, path, field,
                     [(at + a, at + b) for a, b in figure_spans(text, claim, lang, own=True)])
    # Then the same figure elsewhere in the scene, when it carries the unit.
    for claim, scene in backed:
        for path, field in scene_fields(scene):
            lo, hi = own.get((claim["id"], scene.get("id"), path), (0, 0))
            take(claim, scene, path, field,
                 [(a, b) for a, b in figure_spans(field, claim, lang, own=False)
                  if b <= lo or a >= hi])
    places = {(s.get("id"), path): i for s in data.get("scenes") or [] if isinstance(s, dict)
              for i, (path, _) in enumerate(scene_fields(s))}
    marks.sort(key=lambda m: (order.get(m["scene"], 0), places.get((m["scene"], m["field"]), 0),
                              m["start"]))
    return marks


def recomputed(data: dict[str, Any]) -> dict[str, float]:
    """{claim id: its value recomputed from the data} for every claim a
    receipt can be shown for. The vetter holds what the reader's browser
    works out against this."""
    datasets = data.get("datasets") if isinstance(data.get("datasets"), dict) else {}
    out: dict[str, float] = {}
    for claim, scene in _backed(data):
        spec = claim["from"]
        got, _ = recompute_claim(spec, datasets[spec.get("dataset") or scene.get("dataset")])
        if got is not None:
            out[str(claim["id"])] = float(got)
    return out
