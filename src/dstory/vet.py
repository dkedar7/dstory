"""Vet a bundled story HTML against five dimensions:
  1. Renders correctly (headless browser, 3 viewports down to a phone, no console errors)
  2. Data fidelity (claims cross-checked against data.json)
  3. Editorial integrity (no slop phrases, sources present, no placeholders)
  4. Visual quality (screenshots for manual review)
  5. Accessibility & ethics (contrast, PII, dual-axis warnings)

Browser checks (1, 4, parts of 5) require Playwright. Static checks (2, 3, parts of 5)
work without it. CLI/Python-API: pass `browser=False` to skip browser checks.
"""

from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator, Optional

from .prep import _operand_value, RATIO_WINDOWS, rank_ties, recompute_claim


# ---------- result types ----------

@dataclass
class Dimension:
    name: str
    passed: bool = True
    issues: list[str] = field(default_factory=list)
    notes:  list[str] = field(default_factory=list)
    # True when the dimension's checks did not run (e.g. browser=False). A
    # skipped dimension never fails, so callers should not read its `passed`
    # as "checked and clean"; see Report.skipped.
    skipped: bool = False

    def fail(self, msg: str) -> None:
        self.passed = False
        self.issues.append(msg)

    def note(self, msg: str) -> None:
        self.notes.append(msg)


@dataclass
class Report:
    html_path: str
    data_path: str
    dimensions: list[Dimension] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(d.passed for d in self.dimensions)

    @property
    def skipped(self) -> list[str]:
        """Names of dimensions whose checks did not run."""
        return [d.name for d in self.dimensions if d.skipped]

    @property
    def complete(self) -> bool:
        """True when every dimension actually ran."""
        return not self.skipped

    def to_json(self) -> dict[str, Any]:
        """The report as JSON (`dstory vet --json`, the MCP `vet_story` tool).

        `failures` flattens every issue to {dimension, message, claim, scene},
        with the claim and scene ids pulled from the message when it names
        them, so a program can act on a failure without parsing prose."""
        failures = []
        for d in self.dimensions:
            for msg in d.issues:
                claim = re.search(r"\b[Cc]laim(?:\(s\))? '([^']+)'", msg)
                scene = re.search(r"\b[Ss]cene '([^']+)'", msg)
                failures.append({"dimension": _slug(d.name), "message": msg,
                                 "claim": claim.group(1) if claim else None,
                                 "scene": scene.group(1) if scene else None})
        return {
            "html_path": self.html_path,
            "data_path": self.data_path,
            "passed": self.passed,
            "complete": self.complete,
            "skipped": self.skipped,
            "failures": failures,
            "dimensions": [
                {"name": d.name, "key": _slug(d.name), "passed": d.passed,
                 "skipped": d.skipped, "issues": d.issues, "notes": d.notes}
                for d in self.dimensions
            ],
        }


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


# ---------- color / contrast ----------

def _relative_luminance(rgb: tuple[float, float, float]) -> float:
    def chan(c: float) -> float:
        c /= 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (chan(x) for x in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast_ratio(rgb1, rgb2) -> float:
    l1, l2 = _relative_luminance(rgb1), _relative_luminance(rgb2)
    lo, hi = min(l1, l2), max(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def _parse_color(s: str) -> Optional[tuple[float, float, float]]:
    s = s.strip()
    m = re.match(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})\b", s)
    if m:
        h = m.group(1)
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    m = re.match(r"rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)", s)
    if m:
        return (float(m.group(1)), float(m.group(2)), float(m.group(3)))
    return None


# ---------- static checks (no browser) ----------

def _window(lo: float, hi: float):
    return lambda v: lo <= v <= hi


# Ratio phrases share their windows with dstory.prep (RATIO_WINDOWS), so a
# claim built with compute_claim() always satisfies these predicates. Each
# predicate takes an after/before ratio.
PHRASE_RULES: list[tuple[re.Pattern, callable]] = [
    (re.compile(rf"\b{word}\b", re.I), _window(lo, hi))
    for word, (lo, hi) in RATIO_WINDOWS.items()
]
# "majority" is about a share (0..1), not a ratio; only checked for claims
# without an explicit unit.
MAJORITY_RULE = (re.compile(r"\bmajority\b", re.I), lambda v: v >= 0.50)
PHRASE_RULES.append(MAJORITY_RULE)
PCT_TOLERANCE_PP = 0.5
# A direction verb directly before the number ("rose 12%", "decreased by 4%")
# makes the sign part of the check; without one only the magnitude is compared.
# A stem matches every word it starts ("soar" -> "soared", "soaring"), so each
# is long enough not to start an unrelated word (#70).
_UP_STEMS = ("increas", "rose", "rise", "risen", "grew", "grow", "gain", "climb", "jump",
             "soar", "surg", "spik", "skyrocket", "rocket", "leap", "rallied", "rally",
             "rallies", "rebound", "recover", "swell", "swollen", "balloon", "expand",
             "advanc", "boost", "hike", "raised", "raising")
_DOWN_STEMS = ("decreas", "fell", "fall", "drop", "declin", "lost", "lose", "shrank",
               "shrunk", "slid", "slump", "plummet", "plung", "dipped", "dipping", "dips",
               "slipped", "slipping", "slips", "crash", "eased", "easing", "contract",
               "slash", "trimmed", "trimming", "shed", "reduc", "lowered", "lowering",
               "collaps", "tumbl", "sank", "sunk", "sink", "eroded", "eroding", "retreat")
_DIRECTION = "|".join(_UP_STEMS + _DOWN_STEMS)
# A number as people write it: "1200", "1,200", "1,200.5" (#31). Digits
# joined by commas are one number, even when misgrouped ("1,2000" reads
# 12000 and is checked, not skipped), and the lookbehind keeps a match from
# starting partway through one, so "1,200%" is never read as "200%".
# Pass a match through _num().
_NUMBER = r"(?<![\d,.])\d+(?:,\d+)*(?:\.\d+)?"


def _num(s: str) -> float:
    return float(s.replace(",", ""))


_PCT_UNIT = r"(?:%|per\s?cent\b|pct\b)"   # "30%", "30 percent", "30 per cent", "30 pct"
_PCT_RE = re.compile(rf"(?:\b({_DIRECTION})\w*\s+(?:by\s+)?)?({_NUMBER})\s*{_PCT_UNIT}", re.I)
_POINTS_RE = re.compile(rf"(?:\b({_DIRECTION})\w*\s+(?:by\s+)?)?({_NUMBER})(?:\s*|-)"
                        r"(?:percentage[- ]points?|points?|pp)\b", re.I)
_FOLD_RE = re.compile(rf"\b({_NUMBER})[- ]?fold\b", re.I)


def _signed(direction: Optional[str], stated: float) -> float:
    d = (direction or "").lower()
    return -stated if any(d.startswith(s) for s in _DOWN_STEMS) else stated

SLOP_PHRASES = [
    "lorem ipsum", "[placeholder]", "[todo]", "TODO:", "as you can see",
    "as shown in the chart above", "interestingly", "studies suggest",
    "many believe", "it could be argued", "click here", "learn more →",
]

# Template text left in reader-facing fields (#35). The title `dstory init`
# writes, and patterns that only ever mean "fill this in". Markers that are
# also real words ("Super Bowl XXX", "2025 figures TBD", "table {A1}") only
# fail when nothing else could be meant (#37); otherwise they are a note.
# `meta.vet.allow_text` lists copy the check must leave alone.
SCAFFOLD_TITLES = ("untitled story", "untitled")
# Slot names a story template uses: compute_claim's, and the field names.
_TEMPLATE_SLOTS = (
    "phrase|value|pct|percent|number|figure|amount|date|year|"
    "headline|commentary|title|subtitle|deck|description|author|caption|label|"
    "source|source_line|sources|alt|alt_text|text|name|note|insight|takeaway|summary"
)
_SCAFFOLD_NOUNS = (
    "headline|title|subtitle|deck|commentary|text|copy|caption|label|description|"
    "source|source line|alt text|alt|summary|note|insight|takeaway|chart|image|link|content"
)
_PLACEHOLDER_RES = [
    (re.compile(r"\{\{[^{}]*\}\}"), "a {{template}} slot"),
    (re.compile(r"(?<![{\w])\{\s*(?:" + _TEMPLATE_SLOTS + r")\s*\}(?!\})", re.I),
     "a {template} slot"),
    (re.compile(r"\[\s*(?:insert|add|enter|your|write|tbd|tk|xxx|todo|placeholder)\b[^\]]*\]", re.I),
     "an [Insert …] slot"),
    (re.compile(r"[(<]\s*(?:TBD|XXX|TK)\s*[)>]"), "a bracketed TBD / XXX marker"),
    (re.compile(r"\b(?:your\s+)?(?:" + _SCAFFOLD_NOUNS + r")\s+go(?:es)?\s+here\b", re.I),
     "'… goes here'"),
    (re.compile(r"\byour [a-z]+(?: [a-z]+)? here\b", re.I), "'your … here'"),
    (re.compile(r"\b(?:FIXME|TKTK)\b"), "a FIXME / TKTK marker"),
    # A bare marker is template text only when it is the whole field, or opens
    # it as a note to self ("TBD: add the June number").
    (re.compile(r"^\W*(?:XXX|TBD|TK)\W*$|^\s*(?:XXX|TBD)\s*:"), "a XXX / TBD marker"),
]
# Could be template text, could be real copy: a note, never a failure.
_MAYBE_PLACEHOLDER_RES = [
    (re.compile(r"\b(?:XXX|TBD)\b"), "a XXX / TBD marker"),
    (re.compile(r"(?<![{\w])\{\s*[A-Za-z_][A-Za-z0-9_]*\s*\}(?!\})"), "a {name} slot"),
]


def _allowed_spans(text: str, allow: list[str]) -> list[tuple[int, int]]:
    low = text.lower()
    spans = []
    for a in allow:
        a = a.lower()
        if not a:
            continue
        i = low.find(a)
        while i >= 0:
            spans.append((i, i + len(a)))
            i = low.find(a, i + 1)
    return spans


def _first_match(pat: "re.Pattern[str]", text: str, spans: list[tuple[int, int]]):
    for m in pat.finditer(text):
        if not any(a <= m.start() and m.end() <= b for a, b in spans):
            return m
    return None


def _reader_fields(data: dict[str, Any]) -> Iterator[tuple[str, str]]:
    """(field path, text) for every reader-facing string in data.json."""
    meta = data.get("meta") or {}
    for k in ("title", "subtitle", "deck", "description", "author", "credits"):
        if isinstance(meta.get(k), str):
            yield f"meta.{k}", meta[k]
    for i, src in enumerate(_sources(meta)):
        if isinstance(src, dict):
            for k in ("name", "note"):
                if isinstance(src.get(k), str):
                    yield f"meta.sources[{i}].{k}", src[k]
    for s in data.get("scenes") or []:
        if not isinstance(s, dict):
            continue
        sid = f"scene {s.get('id', '?')!r}"
        keys = ("headline", "commentary", "alt", "source_line") if _scene_text_shown(s) \
            else ("alt", "source_line")
        for k in keys:
            if isinstance(s.get(k), str):
                yield f"{sid} {k}", s[k]
        for kind in ("steps", "frames"):
            for j, step in enumerate(s.get(kind) or []):
                if isinstance(step, dict):
                    for k in ("headline", "commentary"):
                        if isinstance(step.get(k), str):
                            yield f"{sid} {kind}[{j}].{k}", step[k]
        ann = s.get("annotation")
        if isinstance(ann, dict) and isinstance(ann.get("text"), str):
            yield f"{sid} annotation.text", ann["text"]


def _check_placeholders(r: "Dimension", data: dict[str, Any]) -> None:
    vet_opts = (data.get("meta") or {}).get("vet") or {}
    allow_raw = vet_opts.get("allow_text") if isinstance(vet_opts, dict) else None
    allow = [a for a in (allow_raw or []) if isinstance(a, str)]
    for where, text in _reader_fields(data):
        spans = _allowed_spans(text, allow)
        if where == "meta.title" and text.strip().lower() in SCAFFOLD_TITLES:
            if not any(a.strip().lower() == text.strip().lower() for a in allow):
                r.fail(f"meta.title is still the scaffold default {text.strip()!r}: "
                       "give the story a real title.")
            continue
        for pat, what in _PLACEHOLDER_RES:
            m = _first_match(pat, text, spans)
            if m:
                r.fail(f"{where} still has template text ({what}): {m.group(0).strip()!r}. "
                       "Replace it before publishing, or list it in meta.vet.allow_text "
                       "if it is real copy.")
                break
        else:
            for pat, what in _MAYBE_PLACEHOLDER_RES:
                m = _first_match(pat, text, spans)
                if m:
                    r.note(f"{where} has {m.group(0).strip()!r}, which can be template text "
                           f"({what}). If it is real copy, ignore this or list it in "
                           "meta.vet.allow_text.")
                    break


PII_PATTERNS = [
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "email address"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "SSN-shaped number"),
    # A phone is written with separators: "555-123-4567", "(555) 123-4567",
    # "555.123.4567", "+1 555 123 4567". A bare run of digits is far more
    # often an amount or an id than a phone, so it is not matched (#33).
    (re.compile(r"(?<![\w.+-])(?:\+?\d{1,3}[-.\s]?)?(?:\(\d{3}\)\s?|\d{3}[-.\s])"
                r"\d{3}[-.\s]\d{4}(?![\w-])"), "phone-shaped number"),
]


def _strings(node: Any, path: str = "") -> Iterator[tuple[str, str]]:
    """(path, text) for every string in data.json, keys included. Numbers are
    skipped: a JSON number is a measurement, not contact details (#33)."""
    if isinstance(node, str):
        yield path, node
    elif isinstance(node, dict):
        for k, v in node.items():
            sub = f"{path}.{k}" if path else str(k)
            yield sub, str(k)
            yield from _strings(v, sub)
    elif isinstance(node, (list, tuple)):
        for i, v in enumerate(node):
            yield from _strings(v, f"{path}[{i}]")


# ---------- readability ----------

# Minimum Flesch reading ease per audience. Below the floor, the prose is
# harder than that audience should have to work for. Notes, not failures —
# domain vocabulary can legitimately depress the score.
READING_EASE_FLOORS: dict[str, float] = {
    "student":        60.0,   # plain conversational English
    "general-public": 50.0,   # newspaper level
    "policymaker":    40.0,
    "executive":      40.0,
    # technical-peer: no floor — jargon is the shared language.
}

_VOWEL_GROUPS = re.compile(r"[aeiouy]+")


def _count_syllables(word: str) -> int:
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 0
    n = len(_VOWEL_GROUPS.findall(w))
    # Silent trailing 'e' (have, time) — but not -le (table) or -ee (free).
    if w.endswith("e") and not w.endswith(("le", "ee")) and n > 1:
        n -= 1
    return max(1, n)


def flesch_reading_ease(text: str) -> Optional[float]:
    """Flesch reading ease (higher = easier; ~60-70 is plain English).

    Returns None when there's too little text (< 40 words) to score reliably.
    English-only heuristic.
    """
    words = re.findall(r"[A-Za-z']+", text)
    sentences = [s for s in re.split(r"[.!?]+", text) if s.strip()]
    if len(words) < 40 or not sentences:
        return None
    syllables = sum(_count_syllables(w) for w in words)
    return (206.835
            - 1.015 * (len(words) / len(sentences))
            - 84.6 * (syllables / len(words)))


def _scene_text_shown(s: dict[str, Any]) -> bool:
    """Whether the template renders a scene's own headline and commentary.
    `chrome: false` hides them for simple, scrolly, focus and pinned scenes;
    every other kind shows them (custom renderers are free to draw them)."""
    return not (s.get("chrome") is False
                and (s.get("kind") or "simple") in ("simple", "scrolly", "focus", "pinned"))


def _visible_text(data: dict[str, Any]) -> str:
    """Everything in data.json a reader can see on the page: meta text, scene
    prose, source lines, credits, and dataset cells (shown in the data
    tables). Not claims, ids or config, which no reader sees."""
    meta = data.get("meta") or {}
    parts = [_reader_prose(data)]
    for k in ("author", "credits", "published"):
        if meta.get(k):
            parts.append(str(meta[k]))
    for src in _sources(meta):
        if isinstance(src, dict):
            parts += [str(src[k]) for k in ("name", "note") if src.get(k)]
    for sc in data.get("scenes", []):
        if isinstance(sc, dict) and sc.get("source_line"):
            parts.append(str(sc["source_line"]))
    for rows in (data.get("datasets") or {}).values():
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict):
                    parts += [v for v in row.values() if isinstance(v, str)]
    return "\n".join(parts)


def _story_prose(data: dict[str, Any]) -> str:
    """Collect the reader-facing prose from data.json (headlines, commentary,
    steps, frames, deck) — the text a reader actually encounters."""
    parts: list[str] = []
    meta = data.get("meta", {})
    for k in ("deck", "subtitle", "description"):
        if meta.get(k):
            parts.append(str(meta[k]))
    for s in data.get("scenes", []):
        for k in ("headline", "commentary"):
            if s.get(k) and _scene_text_shown(s):
                parts.append(str(s[k]))
        for step in (s.get("steps") or []) + (s.get("frames") or []):
            for k in ("headline", "commentary"):
                if step.get(k):
                    parts.append(str(step[k]))
    # Join with ". " so unpunctuated headlines count as their own sentences
    # instead of fusing into one run-on (which would tank the score).
    return ". ".join(parts)


def _sources(meta: dict[str, Any]) -> list[Any]:
    """meta.sources with a plain-string source read as its name (#83)."""
    from .schema import source_dict
    src = meta.get("sources") or []
    return [source_dict(x) for x in ([src] if isinstance(src, str) else src)
            ] if isinstance(src, (list, str)) else []


def _scene_texts(s: dict[str, Any]) -> list[str]:
    """Each piece of text a reader can see or hear for one scene."""
    keys = ("headline", "commentary", "alt") if _scene_text_shown(s) else ("alt",)
    parts = [str(s[k]) for k in keys if s.get(k)]
    for step in (s.get("steps") or []) + (s.get("frames") or []):
        if isinstance(step, dict):
            parts += [str(step[k]) for k in ("headline", "commentary") if step.get(k)]
    ann = s.get("annotation")
    if isinstance(ann, dict) and ann.get("text"):
        parts.append(str(ann["text"]))
    return parts


def _scene_prose(s: dict[str, Any]) -> str:
    """Everything a reader can see or hear for one scene."""
    return ". ".join(_scene_texts(s))


def _reader_prose(data: dict[str, Any]) -> str:
    """The reader-facing text in data.json: meta title/deck and every scene's
    prose. Never the claims array, which no reader sees."""
    meta = data.get("meta") or {}
    parts = [str(meta[k]) for k in ("title", "subtitle", "deck", "description") if meta.get(k)]
    parts += [_scene_prose(s) for s in data.get("scenes", []) if isinstance(s, dict)]
    return ". ".join(p for p in parts if p)


def _strip_html_for_prose(html: str) -> str:
    out = re.sub(r"<script[\s\S]*?</script>", "", html, flags=re.I)
    out = re.sub(r"<style[\s\S]*?</style>",   "", out,  flags=re.I)
    return re.sub(r"<[^>]+>", " ", out)


_EMBED_RE = re.compile(r"<script>\s*window\.__STORY_DATA__\s*=\s*")


def embedded_data(html: str) -> Optional[dict[str, Any]]:
    """The data.json that `dstory bundle` inlined into story.html, or None."""
    m = _EMBED_RE.search(html)
    if not m:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(html, m.end())
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def _first_row_diff(a: list, b: list) -> str:
    for i, (x, y) in enumerate(zip(a, b), 1):
        if x != y:
            if isinstance(x, dict) and isinstance(y, dict):
                for k in list(x) + [k for k in y if k not in x]:
                    if x.get(k) != y.get(k):
                        return (f"row {i}, {k}: {json.dumps(x.get(k))} in story.html vs "
                                f"{json.dumps(y.get(k))} in data.json")
            return f"row {i}: {json.dumps(x)[:60]} vs {json.dumps(y)[:60]}"
    return f"{len(a)} rows in story.html vs {len(b)} in data.json"


def check_bundle_matches_data(r: "Dimension", html: str, data: dict[str, Any]) -> None:
    """The file that ships must carry the data it is vetted against (#45).
    Every other check reads data.json; the reader sees the copy inlined in
    story.html. A stale bundle (data.json edited, `dstory bundle` not re-run)
    or a --data from another story fails here."""
    inlined = embedded_data(html)
    stale = " The bundle is stale or --data names another story: re-run `dstory bundle`."
    if inlined is None:
        r.note("No inlined story data found in the HTML, so it could not be compared with "
               "data.json. Bundle it with `dstory bundle`.")
        return
    mine = inlined.get("datasets") or {}
    theirs = data.get("datasets") or {}
    if isinstance(mine, dict) and isinstance(theirs, dict):
        only_html = sorted(set(mine) - set(theirs))
        only_json = sorted(set(theirs) - set(mine))
        if only_html or only_json:
            parts = ([f"only in story.html: {', '.join(map(repr, only_html))}"] if only_html else []) + \
                    ([f"only in data.json: {', '.join(map(repr, only_json))}"] if only_json else [])
            r.fail(f"Datasets in story.html differ from data.json ({'; '.join(parts)})." + stale)
        for name in sorted(set(mine) & set(theirs)):
            if mine[name] != theirs[name]:
                a, b = mine[name], theirs[name]
                where = (_first_row_diff(a, b) if isinstance(a, list) and isinstance(b, list)
                         else "different contents")
                r.fail(f"Dataset {name!r} in story.html differs from data.json ({where})." + stale)
    ids = lambda d: [s.get("id") for s in d.get("scenes") or [] if isinstance(s, dict)]
    if ids(inlined) != ids(data):
        r.fail(f"Scenes in story.html ({', '.join(map(str, ids(inlined))) or 'none'}) differ "
               f"from data.json ({', '.join(map(str, ids(data))) or 'none'})." + stale)
    else:
        by_id = {s.get("id"): s for s in data.get("scenes") or [] if isinstance(s, dict)}
        changed = [s.get("id") for s in inlined.get("scenes") or []
                   if isinstance(s, dict) and s != by_id.get(s.get("id"))]
        if changed:
            r.fail(f"Scene text or settings in story.html differ from data.json "
                   f"({', '.join(map(repr, changed[:5]))})." + stale)
    if (inlined.get("claims") or []) != (data.get("claims") or []):
        r.fail("Claims in story.html differ from data.json." + stale)


def strict_from(data: dict[str, Any]) -> bool:
    """True when data.json asks for strict vetting (`meta.vet.strict`)."""
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    opts = meta.get("vet") if isinstance(meta.get("vet"), dict) else {}
    return opts.get("strict") is True


STRICT_SUFFIX = (" (strict: every number and change a reader sees must be accounted for; "
                 "drop --strict, or meta.vet.strict, to make this a note)")


def _apply_strict(r: Dimension, strict: bool) -> None:
    """Under strict vetting (#75), what the number check could not account
    for fails instead of being noted: a number nothing gives, a change no
    claim checks, a claim tied to a scene that does not exist."""
    if not strict:
        return
    kept = []
    for n in r.notes:
        if n.startswith(STRICT_NOTES):
            r.fail(n + STRICT_SUFFIX)
        else:
            kept.append(n)
    r.notes[:] = kept


def check_data_fidelity(html: str, data: dict[str, Any], *,
                        strict: Optional[bool] = None) -> Dimension:
    """`strict` (default: data.json's meta.vet.strict) turns unaccounted
    numbers and unchecked changes into failures."""
    r = Dimension("Data fidelity")
    strict = strict_from(data) if strict is None else bool(strict)
    claims = data.get("claims", [])
    if not claims:
        r.note("No claims in data.json — skipping cross-check. Add a 'claims' array to enable.")
        _note_unchecked_prose(r, data, [], set())
        if strict:
            # Strict holds a story without claims to its data: each number
            # must be a value in it, or listed as plain.
            _note_unaccounted_numbers(r, data, None, require_claims=False)
            _apply_strict(r, strict)
        return r

    # What the reader sees: the static HTML (scripts stripped, so the inlined
    # data.json is not counted) plus the prose the runtime renders from
    # data.json. Not json.dumps(data): that contains the claims themselves,
    # so every claim would always be "found".
    prose = _strip_html_for_prose(html) + "\n" + _reader_prose(data)
    prose_lower = re.sub(r"\s+", " ", prose.lower())

    for c in claims:
        text  = c.get("text", "")
        value = c.get("value")
        cid   = c.get("id", "?")

        if not text:
            continue

        norm_text = re.sub(r"\s+", " ", text.strip().lower())
        if norm_text and norm_text not in prose_lower:
            r.note(f"Claim {cid!r} (\"{text}\") is not in any reader-facing text; the "
                   "story may say something else. Check the headline and commentary.")

        unit = c.get("unit")
        # Normalise the value to the two scales the rules need.
        if unit == "pp":
            _check_points_claim(r, cid, text, value)
            continue
        if _claim_op(c) == "value":
            _check_level_claim(r, cid, text, value)
            continue
        if value is None:
            as_ratio = actual_pct = None
        elif unit == "ratio":
            as_ratio, actual_pct = value, (value - 1.0) * 100.0
        elif unit == "pct":
            as_ratio, actual_pct = 1.0 + value / 100.0, value
        else:
            # Legacy, unit-less claim: 0..1 reads as a share, else as percent.
            as_ratio, actual_pct = value, (value * 100 if 0 <= value <= 1 else value)

        maj, maj_ok = MAJORITY_RULE
        if unit is None and maj.search(text):
            if value is None:
                r.fail(f"Claim {cid!r} uses '{maj.pattern}' but has no numeric value.")
            elif not maj_ok(as_ratio):
                r.fail(f"Claim {cid!r}: prose says \"{text}\" but value={value} fails check "
                       f"for '{maj.pattern}'. Either rephrase or fix the data.")
        # Ratio wordings, read by the same parser as scene prose (#49-#51).
        for said, judge, legacy in _ratio_mentions(text):
            if not legacy and unit not in ("pct", "ratio"):
                continue
            if value is None:
                r.fail(f"Claim {cid!r} says \"{said}\" but has no numeric value.")
                continue
            verdict = judge(as_ratio)
            if verdict == "bad":
                r.fail(f"Claim {cid!r}: prose says \"{said}\" but value={value}"
                       f"{f' ({unit})' if unit else ''} is a ratio of {as_ratio:.2f}. "
                       "Either rephrase or fix the data.")
            elif verdict == "weak":
                r.note(f"Claim {cid!r} says \"{said}\"; true, but the ratio is "
                       f"{as_ratio:.2f}, so it undersells the change.")

        if value is not None and unit in ("pct", "ratio") and actual_pct < -100:
            r.fail(f"Claim {cid!r}: a {actual_pct:.0f}% change means the value changed sign; "
                   "a percent change across zero misleads readers. Describe the swing "
                   "instead (e.g. 'turned negative', or 'turned positive' from a negative base).")

        m = _PCT_RE.search(text)
        if m and value is not None:
            direction, stated = m.group(1), _num(m.group(2))
            stated = _signed(direction, stated)
            # Without an explicit direction word, compare magnitudes only.
            got = actual_pct if direction else abs(actual_pct)
            if direction and stated == 0:
                r.note(f"Claim {cid!r} says \"{m.group(0).strip()}\": a direction with no "
                       "change reads oddly; \"held steady\" is clearer.")
            if abs(got - stated) > PCT_TOLERANCE_PP:
                r.fail(f"Claim {cid!r}: prose says {m.group(0).strip()}, derived value is "
                       f"{actual_pct:+.2f}% (tolerance {PCT_TOLERANCE_PP}pp).")


    failed = _check_scene_prose_against_claims(r, data, claims)
    _check_claim_provenance(r, data, claims)
    _note_unaccounted_numbers(r, data, failed)
    _apply_strict(r, strict)
    return r


# How far a recomputed value may sit from the stored one: prose rounds a
# percent or point change to 0.1 and a share to 0.1 point.
_FROM_TOLERANCE = {"pct": 0.05, "pp": 0.05, "share": 0.0005}


def _fmt_from(op: str, v: float) -> str:
    if op == "share":
        return f"{v * 100:.1f}%"
    if op == "pct":
        return f"{v:+.1f}%"
    if op == "pp":
        return f"{v:+.1f} points"
    if op == "ratio":
        return f"{v:.2f}x"
    return f"{v:g}"


# Starts the note for numeric claims with no `from`; bundle repeats it.
UNTIED_CLAIMS_NOTE = "Claims not tied to their scene's data:"


_PERCENT_TOKENS = {"rate", "rates", "pct", "percent", "percentage", "share", "shares"}


def _percent_unit_column(spec: dict[str, Any]) -> Optional[str]:
    """The `sum` column of a pct claim when its name marks a rate or percent
    ("unemployment_rate", "share_pct"; not "deaths_per_1000_rate") (#67)."""
    a = spec.get("after")
    col = a.get("sum") if isinstance(a, dict) else None
    if not isinstance(col, str):
        return None
    tokens = set(re.split(r"[^a-z0-9]+", col.lower()))
    return col if tokens & _PERCENT_TOKENS and "per" not in tokens else None


def _pct_hides_a_crossing(spec: dict[str, Any], rows: list) -> Optional[tuple[str, Any]]:
    """For a `from`-backed pct claim between two points of one series: the
    key (column, value) of a point in between that is on the other side of
    zero from both ends (#59). "Profit rose 140%" from 5 to 12 hides three
    years of losses. None when the operands differ in more than one key."""
    a, b = spec.get("after"), spec.get("before")
    if not (isinstance(a, dict) and isinstance(b, dict) and a.get("sum") == b.get("sum")):
        return None
    wa, wb = a.get("where") or {}, b.get("where") or {}
    if set(wa) != set(wb):
        return None
    diff = [k for k in wa if wa[k] != wb[k]]
    if len(diff) != 1:
        return None
    key, col = diff[0], a["sum"]
    lo, hi = sorted((wa[key], wb[key]), key=str)
    totals: dict[Any, float] = {}
    for row in rows:
        if not isinstance(row, dict) or any(row.get(k) != v for k, v in wa.items() if k != key):
            continue
        k, v = row.get(key), row.get(col)
        if k is None or isinstance(v, bool) or not isinstance(v, (int, float)):
            continue
        if str(lo) < str(k) < str(hi):
            totals[k] = totals.get(k, 0.0) + float(v)
    try:
        ends = [_operand_value(a, rows), _operand_value(b, rows)]
    except (ValueError, TypeError):
        return None
    if any(e is None for e in ends):
        return None
    for k in sorted(totals, key=str):
        v = totals[k]
        if (min(ends) >= 0 and v < 0) or (max(ends) <= 0 and v > 0):
            return key, k
    return None


def _check_claim_provenance(r: "Dimension", data: dict[str, Any], claims: list) -> None:
    """A claim with `from` must still follow from its dataset (#38): editing
    data.json without updating the claim fails here, in bundle and in vet."""
    if "datasets" not in data:
        return   # a claims-only check (no data to recompute from)
    datasets = data.get("datasets") or {}
    scene_ds ={s.get("id"): s.get("dataset") for s in data.get("scenes") or []
                if isinstance(s, dict)}
    untied = [c.get("id", "?") for c in claims
              if isinstance(c, dict) and "from" not in c
              and isinstance(c.get("value"), (int, float)) and not isinstance(c.get("value"), bool)
              and scene_ds.get(c.get("scene")) in datasets]
    if untied:
        shown = ", ".join(repr(x) for x in untied[:5]) + (
            f" and {len(untied) - 5} more" if len(untied) > 5 else "")
        r.note(f"{UNTIED_CLAIMS_NOTE} {shown}: an edit to data.json will not be checked "
               "against them. Re-run `dstory draft`, or add `from` (README: \"Claims that can't "
               "drift from the data\").")
    mistyped = {cid: (named, close) for cid, named, close in dangling_claims(data)}
    for c in claims:
        if not isinstance(c, dict) or not isinstance(c.get("from"), dict):
            continue
        spec, cid = c["from"], c.get("id", "?")
        where = f"Claim {cid!r}" + (f" (scene {c['scene']!r})" if c.get("scene") else "")
        ds = spec.get("dataset") or scene_ds.get(c.get("scene"))
        rows = datasets.get(ds) if ds else None
        if not isinstance(rows, list):
            if ds is None and str(cid) in mistyped:
                # The recipe reads its scene's dataset, and the scene id is a typo (#89).
                named, close = mistyped[str(cid)]
                hint = f" (did you mean {close!r}?)" if close else ""
                r.fail(f"Claim {cid!r} names scene {named!r}, which is not a scene in "
                       f"data.json{hint}, so its `from` has no dataset to read.")
            elif ds is None:
                r.fail(f"{where}: its `from` names no dataset"
                       + (" and its scene has none" if c.get("scene") else "")
                       + ". Add \"dataset\" to the claim's `from`.")
            else:
                r.fail(f"{where}: its `from` names dataset {ds!r}, which is not in data.json.")
            continue
        try:
            got, problem = recompute_claim(spec, rows)
        except (ValueError, TypeError, KeyError) as e:
            r.fail(f"{where}: its `from` is malformed ({e}).")
            continue
        if got is None:
            r.fail(f"{where} (\"{c.get('text', '')}\") no longer follows from dataset "
                   f"{ds!r}: {problem}. Update the claim, or re-run `dstory draft`.")
            continue
        value, op = c.get("value"), spec.get("op")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            tol = _FROM_TOLERANCE.get(op, 0.005 * max(abs(got), 1e-9))
            v = float(value)
            # A share is a 0..1 fraction; 52.5 for 52.5% is read the same (#73).
            if op == "share" and 1 < v <= 100 and abs(v / 100 - got) <= tol + 1e-9:
                v /= 100
            if abs(v - got) > tol + 1e-9 * abs(got):
                r.fail(f"{where} (\"{c.get('text', '')}\") no longer matches dataset {ds!r}: "
                       f"it states {_fmt_from(op, float(value))}, the data now gives "
                       f"{_fmt_from(op, got)}. Update the claim and its text, or re-run "
                       "`dstory draft`.")
                continue
        if problem:
            r.fail(f"{where} (\"{c.get('text', '')}\") no longer holds in dataset {ds!r}: "
                   f"{problem}. Update the claim and its text.")
            continue
        wrong, known = _wrong_years(spec, str(c.get("text") or ""))
        if wrong:
            r.fail(f"{where} (\"{c.get('text', '')}\") says {' and '.join(wrong)}, but its "
                   f"`from` compares {' with '.join(known)}. Correct the year in the claim and in "
                   "the scene's text, or point `from` at the period you mean.")
            continue
        if (tied := _unnamed_ties(spec, rows, c.get("text", ""))):
            rank = spec["rank"]
            pos = int(rank.get("is", 1))
            word = {1: "first", 2: "second", -1: "last"}.get(pos, f"at position {pos}")
            names = ", ".join(repr(str(k)) for k in tied[:4]) + (" ..." if len(tied) > 4 else "")
            r.note(f"{where} (\"{c.get('text', '')}\") says one {rank['by']} ranks {word}, "
                   f"but {names} {'has' if len(tied) == 1 else 'have'} the same value in "
                   f"dataset {ds!r}: a reader looking at the chart sees a tie. Name them too, "
                   "or say they tie.")
        if op == "pct" and (col := _percent_unit_column(spec)):
            r.note(f"{where} (\"{c.get('text', '')}\") gives a relative percent change of "
                   f"{col!r}, which is named like a rate or percent: 4% -> 6% reads \"rose "
                   "50%\", where a reader expects \"rose 2 points\". Use op \"pp\" "
                   "(compute_point_change) unless the relative change is the point.")
        if op == "pct" and (hidden := _pct_hides_a_crossing(spec, rows)):
            r.note(f"{where} (\"{c.get('text', '')}\") gives a percent change between two "
                   f"points, but the series crossed zero in between ({hidden[0]} = "
                   f"{hidden[1]!r}). A reader will not see the crossing; describe it "
                   "(\"turned negative in ...\") and show the whole series.")


# A year a claim's text gives for its own change: the two ends of "between 1960
# and 2023", the moment in "peaked in 2010" or "the sharpest move came in 2003",
# and "rose 17% by 2023". Any other year ("since joining the WTO in 2001") is context.
_Y = r"(?:[A-Z][a-z]{2,8}\.? (?:\d{1,2}, )?|Q[1-4] )?((?:1\d|20)\d\d)(?!\d)"
_CLAIM_YEARS = (
    re.compile(rf"\b(?:between|from) {_Y} (?:and|to) {_Y}"),
    re.compile(rf"\b(?:peaked|bottomed out|move came|(?:rise|fall|drop|jump|change) came) in {_Y}"),
    re.compile(rf"(?:%|\bpoints?|\b(?:halved|doubled|tripled|quadrupled)) (?:by|from|since) {_Y}"),
)


def _wrong_years(spec: dict[str, Any], text: str) -> tuple[list[str], list[str]]:
    """(years the text gives for the change that its `from` does not compare,
    the years it does compare) (#121). Empty unless both ends name a period."""
    known: set[str] = set()
    for end in ("after", "before"):
        where = (spec.get(end) or {}).get("where") if isinstance(spec.get(end), dict) else None
        years = {m.group(0) for v in (where or {}).values()
                 for m in re.finditer(r"(?<!\d)(?:1\d|20)\d\d(?!\d)", str(v))}
        if len(years) != 1:
            return [], []              # no period, or a name with a year in it: nothing to say
        known |= years
    said = [y for rx in _CLAIM_YEARS for m in rx.finditer(text) for y in m.groups() if y]
    return sorted(set(said) - known), sorted(known)


_TIE_WORDS = re.compile(r"\b(?:ties?|tied|tying|equal(?:ly)?|level|each|both|joint(?:ly)?)\b",
                        re.I)


def _unnamed_ties(spec: dict[str, Any], rows: list[dict[str, Any]], text: str) -> list[Any]:
    """The values that tie with the one a ranked claim names and that its
    text neither names nor admits to (#113). "North and South lead" and
    "four regions tie for the lead" are fine; "North leads" is not."""
    tied = rank_ties(spec, rows)
    if not tied or _TIE_WORDS.search(text):
        return []
    low = text.lower()
    return [k for k in tied if str(k).lower() not in low]


def _claim_op(c: dict[str, Any]) -> Optional[str]:
    spec = c.get("from")
    return spec.get("op") if isinstance(spec, dict) else None


def _claim_ratio(c: dict[str, Any]) -> Optional[float]:
    value, unit = c.get("value"), c.get("unit")
    # A level ("at 300") or a share is not a ratio: a lowest bar of 2 must
    # not let "doubled" through (#73).
    if value is None or unit == "pp" or _claim_op(c) in ("value", "share"):
        return None
    if unit == "pct":
        return 1.0 + value / 100.0
    return value


# Scene-prose drift (#25, #29). A change stated with a direction is checked
# against the scene's claims: "rose 30%", "down 4%", "a 30% drop", "5x",
# "five times over", "fell by half", "up 2 points". A bare "12%" with no
# direction may be a level or a share, so it is left alone.
_SCENE_UP = _UP_STEMS
_SCENE_DOWN = _DOWN_STEMS + ("cut",)
_NOUN_UP = ("increase", "rise", "gain", "jump", "growth", "climb", "surge")
_NOUN_DOWN = ("decrease", "drop", "decline", "fall", "loss", "cut", "slump", "plunge")
_VERB = rf"(?:(?P<verb>{'|'.join(_SCENE_UP + _SCENE_DOWN)})\w*|(?<!made )(?<!make )(?<!makes )(?<!making )(?<!ended )(?<!end )(?P<updown>up|down))"
_QUAL = r"(?P<qual>about|around|roughly|nearly|almost|over|more than|less than|under)?\s*"
_NOUN = rf"(?P<noun>{'|'.join(_NOUN_UP + _NOUN_DOWN)})\w*"
# A comparative after the number is a direction too: "30% higher", "30% fewer",
# "2 points below" (#70); so is a sign: "+30%", "-30%", "\u221230%".
_CMP_UP = ("higher", "more", "larger", "bigger", "greater", "above")
_CMP_DOWN = ("lower", "less", "smaller", "fewer", "below")
_CMP = rf"(?P<cmp>{'|'.join(_CMP_UP + _CMP_DOWN)})\b"
_BARE_NUMBER = r"\d+(?:,\d+)*(?:\.\d+)?"
_SIGN = r"(?<![\w.,%+\-\u2212])(?P<sign>[+\-\u2212])"
_POINTS_UNIT = r"(?:percentage[- ]points?|points?|pp)"
_SCENE_PCT_RE = re.compile(
    rf"\b{_VERB}\s+(?:by\s+)?{_QUAL}(?P<n>{_NUMBER})\s*{_PCT_UNIT}"
    rf"|\b{_QUAL.replace('qual', 'qual2')}(?P<n2>{_NUMBER})\s*{_PCT_UNIT}\s+{_NOUN}"
    rf"|\b{_QUAL.replace('qual', 'qual3')}(?P<n3>{_NUMBER})\s*{_PCT_UNIT}\s+{_CMP}"
    rf"|{_SIGN}(?P<n4>{_BARE_NUMBER})\s*{_PCT_UNIT}",
    re.I)
_SCENE_POINTS_RE = re.compile(
    rf"\b{_VERB}\s+(?:by\s+)?{_QUAL}(?P<n>{_NUMBER})\s*"
    rf"{_POINTS_UNIT}\b"
    rf"|\b{_QUAL.replace('qual', 'qual2')}(?P<n2>{_NUMBER})[- ]?"
    rf"{_POINTS_UNIT}\s+{_NOUN}"
    rf"|\b{_QUAL.replace('qual', 'qual3')}(?P<n3>{_NUMBER})[- ]?{_POINTS_UNIT}\s+{_CMP}"
    rf"|{_SIGN}(?P<n4>{_BARE_NUMBER})\s*{_POINTS_UNIT}\b",
    re.I)
# A percent right after a past-tense verb dstory has no direction for
# ("Churn zoomed 30%"): noted, so a gap in the word lists shows (#70).
_OTHER_VERB_PCT_RE = re.compile(
    rf"\b(?P<w>[a-z]+ed)\s+(?:by\s+)?{_QUAL}(?P<n>{_NUMBER})\s*{_PCT_UNIT}", re.I)
_LEVEL_VERBS = ("reached", "totaled", "totalled", "averaged", "hovered", "remained",
                "stayed", "peaked", "bottomed", "accounted", "represented", "exceeded",
                "topped", "passed", "crossed", "measured", "estimated", "reported",
                "recorded", "posted", "scored", "rated", "used", "said", "voted",
                "supported", "opposed", "approved", "preferred", "needed", "expected",
                "owned", "returned", "earned", "paid", "charged", "showed", "held",
                "steadied", "stabilized", "stabilised", "levelled", "leveled")
_NUM_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
              "eight": 8, "nine": 9, "ten": 10, "twenty": 20, "twice": 2}
_N_WORDS = "|".join(k for k in _NUM_WORDS if k != "twice")
# "double its level", "triple what it was" (#72): a multiple, like "two times".
_NUM_WORDS.update({"double": 2, "triple": 3, "quadruple": 4, "quintuple": 5,
                   "sextuple": 6, "septuple": 7, "octuple": 8, "decuple": 10})
_MULT_WORDS = "double|triple|quadruple|quintuple|sextuple|septuple|octuple|decuple|twice"
# What a change is measured against: "its 2015 level", "what it was" (#72).
# "Of the total" / "of their total" is a share of a whole, not a base, so
# "total" is not one; "the" counts only before a year ("the 2015 level").
_BASE_NOUN = r"(?:levels?|values?|size|amount|figure|number|count|rate)\b"
_BASE = (rf"(?:(?:its|their)\s+(?:[\w'-]+\s+){{0,3}}?{_BASE_NOUN}"
         rf"|the\s+(?:[\w'-]+\s+){{0,2}}?(?:19|20)\d\d\s+{_BASE_NOUN}"
         r"|what\s+(?:it|they)\s+(?:was|were|had\s+been)\b)")
_SPELLED_UNITS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
                  "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
                  "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
                  "seventeen": 17, "eighteen": 18, "nineteen": 19}
_SPELLED_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
                 "seventy": 70, "eighty": 80, "ninety": 90}
_SPELLED_RE = re.compile(
    rf"\b(?:(?P<tens>{'|'.join(_SPELLED_TENS)})(?:[- ](?P<unit>{'|'.join(list(_SPELLED_UNITS)[1:10])}))?"
    rf"|(?P<hundred>(?:a|one)\s+hundred)|(?P<small>{'|'.join(_SPELLED_UNITS)}))"
    r"(?=\s*(?:per\s?cent\b|percentage[- ]points?\b|points?\b))", re.I)


def _digits(text: str) -> str:
    """Spelled-out percents and points read as digits (#72): "fell ninety
    percent" -> "fell 90 percent", "up twenty-five per cent" -> "up 25 per
    cent", "a hundred percent" -> "100 percent". Only before a percent or
    points unit, so "three times" and "a third" keep their own readers."""
    def repl(m: "re.Match") -> str:
        if m.group("hundred"):
            return "100"
        if m.group("tens"):
            return str(_SPELLED_TENS[m.group("tens").lower()]
                       + (_SPELLED_UNITS[m.group("unit").lower()] if m.group("unit") else 0))
        return str(_SPELLED_UNITS[m.group("small").lower()])
    return _SPELLED_RE.sub(repl, text)

_N = rf"(?P<n>{_NUMBER}|{_N_WORDS})"
# A hedge before a ratio wording (#51): "nearly doubled", "more than 4x".
_HEDGE = (r"(?:(?P<hedge>nearly|almost|close\s+to|just\s+under|less\s+than|under|"
          r"about|around|roughly|approximately|some|"
          r"more\s+than|well\s+over|just\s+over|over|at\s+least)\s+)?")
_HEDGE_UNDER = ("nearly", "almost", "close to", "just under", "less than", "under")
_HEDGE_OVER = ("more than", "well over", "just over", "over", "at least")
_RATIO_VERBS = {"doubled": 2.0, "tripled": 3.0, "quadrupled": 4.0, "quintupled": 5.0,
                # past quintupled (#85): read as "6-fold" .. "10-fold"
                "sextupled": 6.0, "septupled": 7.0, "octupled": 8.0, "nonupled": 9.0,
                "decupled": 10.0, "halved": 0.5}
# The gerunds say the same (#70): "sales doubling in a year".
_RATIO_GERUNDS = {"doubling": "doubled", "tripling": "tripled", "quadrupling": "quadrupled",
                  "quintupling": "quintupled", "sextupling": "sextupled",
                  "septupling": "septupled", "octupling": "octupled", "nonupling": "nonupled",
                  "decupling": "decupled", "halving": "halved"}
_ANY_VERB = "|".join(_SCENE_UP + _SCENE_DOWN)
# The verb right before a multiple sets its direction (#88): "fell 6-fold" and
# "dropped 6x" are a sixth of the base, as "fell by a factor of six" is.
_DIR_VERB = rf"\b(?P<dir>(?:{_ANY_VERB})\w*|up\b|down\b)\s+(?:by\s+)?"
_DIR = rf"(?:{_DIR_VERB})?"
# Fractions of a base, "a sixth of its 2015 level" (#88).
_FRACS = {"half": 2, "third": 3, "quarter": 4, "fifth": 5, "sixth": 6, "seventh": 7,
          "eighth": 8, "ninth": 9, "tenth": 10}
_FRAC_NUMERATORS = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
                    "seven": 7, "eight": 8, "nine": 9}
# Every wording of "the value is N times what it was" (#49, #50, #51). Each
# pattern names `n` (or `verb`), and may name `hedge`, `more` and `dir`.
_RATIO_PATTERNS: list[tuple[re.Pattern, bool]] = [(re.compile(p, re.I), legacy) for p, legacy in [
    # legacy=True: also checked for a unit-less claim, as before 0.15.5.
    (rf"\b{_HEDGE}(?P<verb>{'|'.join(_RATIO_VERBS)})\b", True),
    (rf"\b{_HEDGE}(?P<verb>{'|'.join(_RATIO_GERUNDS)})\b", False),
    (rf"{_DIR}\b{_HEDGE}{_N}[- ]?fold\b", True),                  # "12-fold", "fell tenfold"
    (rf"{_DIR}(?<![\w.]){_HEDGE}(?P<n>{_NUMBER})\s*[x×](?!\w)", False),  # "5x", "dropped 6x"
    # "grew x3", "up x9", "up ×9" (#85): the sign before the number, as slides
    # write it. Only after a verb, so a name such as "x86" stays a name.
    (rf"{_DIR_VERB}(?<![\w.]){_HEDGE}(?:x|×\s?)(?P<n>{_NUMBER})(?![\w.%]|,\d)", False),
    (rf"\b{_HEDGE}(?P<n>{_NUMBER})\s+times\b(?P<more>\s+more\b)?", False),
    (rf"\b{_HEDGE}(?P<n>{_N_WORDS})[\s-]+times\s+(?:(?P<more>more)|over|as|larger|bigger|"
     r"higher|greater)\b", False),
    (rf"\b(?:{_ANY_VERB})\w*\s+{_HEDGE}(?P<n>{_N_WORDS})\s+times\b", False),  # "rose two times"
    (rf"\b{_HEDGE}(?P<n>twice)\s+as\s+(?:many|much|large|big|high|great|long)\b", False),
    # "rose by a factor of ten", "a factor of 5 increase", "fell by a factor of two"
    (rf"(?:\b(?P<dir>{_ANY_VERB}|up|down)\w*\s+)?(?:\bby\s+)?{_HEDGE}\b(?:a\s+)?factor\s+of\s+"
     rf"{_N}\b", False),
    (rf"\b{_HEDGE}multiplied\s+by\s+{_N}\b", False),
    # "grew to three times its 2015 level", "is three times what it was",
    # "is now triple its 2015 level", "rose to double its level" (#72)
    (rf"\b{_HEDGE}(?P<n>{_N_WORDS})\s+times\s+{_BASE}", False),
    (rf"\b{_HEDGE}(?P<n>{_MULT_WORDS})\s+{_BASE}", False),
    # "fell to a tenth of its 2015 level", "is half what it was" (#72)
    (rf"\b{_HEDGE}(?:(?P<fk>{'|'.join(_FRAC_NUMERATORS)})[- ])?(?P<frac>{'|'.join(_FRACS)})s?"
     rf"\s+(?:of\s+)?{_BASE}",
     False),
    # "is now 10% of its 2015 level" (#72); a bare "12% of users" stays a share.
    (rf"(?<![\w.]){_HEDGE}(?P<pctof>{_NUMBER})\s*{_PCT_UNIT}\s+of\s+{_BASE}", False),
    # "fell by half", "rose by nearly half", "cut in half"
    (rf"\b(?P<dir>{_ANY_VERB})\w*\s+(?:by\s+)?{_HEDGE}(?:a\s+|one\s+)?(?P<verb>half)\b", False),
    (r"\b(?:cut|slash|chop|reduc|slic|split)\w*\s+in\s+(?P<verb>half)\b", False),
]]
# "fell by a third", "rose by a quarter", "down two-thirds", "cut by three-quarters"
_FRACTIONS = {"third": 3, "quarter": 4, "fifth": 5}
_FRACTION_RE = re.compile(
    rf"\b{_VERB}\s+(?:by\s+)?{_QUAL}(?P<k>a|one|two|three|four)[- ]"
    rf"(?P<den>{'|'.join(_FRACTIONS)})s?\b", re.I)
_FRACTION_COUNT = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4}


def ratio_window(n: float) -> tuple[float, float]:
    """The after/before ratios a bare "N times" wording may stand for. 2 to 5
    share the windows of "doubled".."quintupled" (#50), so "twofold", "2x",
    "two times" and "by a factor of two" all mean what "doubled" means; from
    FOLD_MIN_RATIO up, N is what the ratio rounds to (prep writes "12-fold")."""
    from .prep import FOLD_MIN_RATIO
    if 0 < n < 1 and float(n) != 0.5:
        # "fell 6-fold" is a sixth: the window of 6-fold, turned over (#88).
        lo, hi = ratio_window(round(1 / n, 9))
        return (1 / hi, 1 / lo)
    word = {2.0: "doubled", 3.0: "tripled", 4.0: "quadrupled", 5.0: "quintupled",
            0.5: "halved"}.get(float(n))
    if word:
        return RATIO_WINDOWS[word]
    if n >= FOLD_MIN_RATIO:
        return (n - 0.5, n + 0.5)
    return (n * 0.95, n * 1.05)


def _judge_ratio(r: float, n: float, hedge: Optional[str]) -> str:
    """'ok', 'weak' (true but undersold: "more than doubled" at 4.8) or 'bad'
    for a ratio `r` described as `n` times, after an optional hedge (#51).
    A hedge works as it does for percents: "nearly" / "almost" accept a
    ratio up to 10% short of the window, "more than" / "over" one above it
    (short of the next whole multiple, or it undersells), "about" either."""
    lo, hi = ratio_window(n)
    h = re.sub(r"\s+", " ", (hedge or "").lower())
    up = n >= 1
    if not up:                      # "nearly halved" at 0.53: mirror the sides
        lo, hi = 1 / hi, 1 / lo
        r = 1 / r if r > 0 else float("inf")
    if not h:
        return "ok" if lo <= r <= hi else "bad"
    if h in _HEDGE_UNDER:
        if 0.9 * lo <= r <= hi:
            return "ok"
        return "weak" if h in ("less than", "under") and r < 0.9 * lo else "bad"
    if h in _HEDGE_OVER:
        if r < lo:
            return "bad"
        nxt = ratio_window((1 / n if not up else n) + 1)[0]
        return "ok" if r < nxt else "weak"
    return "ok" if 0.9 * lo <= r <= 1.1 * hi else "bad"


def _ratio_mentions(text: str) -> list[tuple[str, Callable[[float], str], bool]]:
    """Every change `text` states as a multiple or a fraction, as (the words,
    a judge of a ratio: 'ok' / 'weak' / 'bad', legacy): "doubled", "nearly
    tripled", "5x", "more than 2x", "three times over", "tenfold", "twice as
    many", "by a factor of ten", "multiplied by five", "fell by half", "cut
    in half", "rose by a third". One parser for scene prose and claim text,
    so the two can never disagree about what a phrase says (#49-#51)."""
    return [(said, judge, legacy) for _, _, said, judge, legacy in _ratio_mention_spans(text)]


def _ratio_mention_spans(text: str) -> list[tuple[int, int, str, Callable[[float], str], bool]]:
    """`_ratio_mentions` with where each one sits: (start, end, the words,
    judge, legacy). Receipts link the same stretch the drift check read (#76)."""
    found: list[tuple[int, int, str, Callable[[float], str], bool]] = []
    for pattern, legacy in _RATIO_PATTERNS:
        for m in pattern.finditer(text):
            g = m.groupdict()
            hedge = g.get("hedge")
            if g.get("frac"):
                k = _FRAC_NUMERATORS.get((g.get("fk") or "").lower(), 1)
                n = k / _FRACS[g["frac"].lower()]
                if not 0 < n < 1:
                    continue
                ns = [n]
            elif g.get("pctof"):
                n = _num(g["pctof"]) / 100
                if n <= 0:
                    continue
                ns = [n]
            elif g.get("verb"):
                v = g["verb"].lower()
                if v == "half":
                    n = 1.5 if g.get("dir") and _scene_sign(g["dir"]) > 0 else 0.5
                else:
                    n = _RATIO_VERBS[_RATIO_GERUNDS.get(v, v)]
                ns = [n]
            else:
                raw = g["n"].lower()
                n = float(_NUM_WORDS[raw]) if raw in _NUM_WORDS else _num(raw)
                if n <= 0:
                    continue
                if g.get("dir") and _scene_sign(g["dir"]) < 0 and n > 1:
                    n = 1 / n           # "fell by a factor of two"
                # "3 times more" is read both ways (3x, or 4x) to stay fair.
                ns = [n, n + 1] if g.get("more") else [n]

            def judge(r: float, ns=ns, hedge=hedge) -> str:
                verdicts = [_judge_ratio(r, x, hedge) for x in ns]
                return "ok" if "ok" in verdicts else ("weak" if "weak" in verdicts else "bad")
            found.append((m.start(), m.end(), m.group(0).strip(), judge, legacy))
    for f in _FRACTION_RE.finditer(text):
        k = _FRACTION_COUNT[f.group("k").lower()]
        frac = k / _FRACTIONS[f.group("den").lower().rstrip("s")]
        if frac >= 1:
            continue
        target = 1 + _scene_sign(f.group("verb") or f.group("updown")) * frac
        # A fraction is a round figure: "a third" fits 30-36%, a hedge widens it.
        tol = max(frac * (0.2 if f.group("qual") else 0.1), 0.02)

        def judge(r: float, target=target, tol=tol) -> str:
            return "ok" if abs(r - target) <= tol else "bad"
        found.append((f.start(), f.end(), f.group(0).strip(), judge, False))
    # One mention per stretch of text: the longest match wins.
    found.sort(key=lambda t: (t[0], -(t[1] - t[0])))
    out, end = [], -1
    for start, stop, said, judge, legacy in found:
        if start >= end:
            out.append((start, stop, said, judge, legacy))
            end = stop
    return out


# "<something> of its 2015 level" / "<something> times what it was": a
# change against a base; noted when no ratio pattern reads it (#72).
_RELATIVE_RE = re.compile(rf"(?:[\w%.-]+\s+){{1,2}}(?:of|times)\s+{_BASE}", re.I)


def _scene_sign(word: str) -> int:
    w = (word or "").lower()
    if w == "down" or any(w.startswith(s) for s in _SCENE_DOWN + _NOUN_DOWN):
        return -1
    return 1


def _stated_change(m: "re.Match") -> tuple[float, float]:
    """(signed value, tolerance) for a _SCENE_PCT_RE / _SCENE_POINTS_RE match.
    A hedge ("about", "nearly", "over") widens the tolerance to 10%."""
    g = m.groupdict()
    if g.get("n") is not None:
        n, qual = _num(g["n"]), g.get("qual")
        sign = _scene_sign(g.get("verb") or g.get("updown"))
    elif g.get("n2") is not None:
        n, qual, sign = _num(g["n2"]), g.get("qual2"), _scene_sign(g["noun"])
    elif g.get("n3") is not None:
        n, qual = _num(g["n3"]), g.get("qual3")
        sign = -1 if g["cmp"].lower() in _CMP_DOWN else 1
    else:
        n, qual, sign = _num(g["n4"]), None, (1 if g["sign"] == "+" else -1)
    tol = max(PCT_TOLERANCE_PP, 0.1 * n) if qual else PCT_TOLERANCE_PP
    return sign * n, tol


# Start the notes for prose no claim checks (#71); bundle repeats them.
UNCHECKED_PROSE_NOTE = "Changes no claim checks:"
SCENELESS_CLAIMS_NOTE = "Claims tied to no scene:"
# A claim whose `scene` is a typo checks nothing, and says nothing (#89).
DANGLING_CLAIM_NOTE = "Claims tied to a scene that does not exist:"


def dangling_claims(data: dict[str, Any]) -> list[tuple[str, str, Optional[str]]]:
    """(claim id, the scene it names, the scene it probably means or None) for
    every claim whose `scene` is not the id of a scene. Such a claim ties
    nothing: the scene it was written for goes unchecked (#89)."""
    ids = [str(s["id"]) for s in data.get("scenes") or []
           if isinstance(s, dict) and s.get("id")]
    if not ids:
        return []
    by_fold = {i.casefold(): i for i in ids}
    out: list[tuple[str, str, Optional[str]]] = []
    for c in data.get("claims") or []:
        if not isinstance(c, dict) or not c.get("scene"):
            continue
        named = str(c["scene"])
        if named in ids:
            continue
        close = difflib.get_close_matches(named.casefold(), list(by_fold), n=1, cutoff=0.6)
        out.append((str(c.get("id", "?")), named, by_fold[close[0]] if close else None))
    return out


def stated_changes(prose: str) -> list[str]:
    """Every change `prose` states with a direction or a multiple, in the
    order it says them: the wordings the drift check reads ("tripled",
    "fell 40%", "up 2 points", "a third"). A bare level ("12% of users") is
    not a change and is left out."""
    prose = _digits(prose)
    found: list[tuple[int, str]] = []
    for said, _, _ in _ratio_mentions(prose):
        found.append((prose.find(said), said))
    for rx in (_SCENE_PCT_RE, _SCENE_POINTS_RE):
        for m in rx.finditer(prose):
            found.append((m.start(), m.group(0).strip()))
    out: list[str] = []
    for _, said in sorted(found):
        if said not in out:
            out.append(said)
    return out


def _note_unchecked_prose(r: "Dimension", data: dict[str, Any],
                          claims: list[dict[str, Any]], tied: set[str]) -> None:
    """A scene that states a change with no claim tied to it is never
    checked: "Median rent tripled" over a +13% dataset would pass. Note
    each such scene, and every claim with no `scene` (which ties none),
    so the author knows what went unchecked (#71)."""
    dangling = dangling_claims(data)
    meant: dict[str, list[tuple[str, str]]] = {}
    for cid, named, close in dangling:
        hint = f" (did you mean {close!r}?)" if close else ""
        r.note(f"{DANGLING_CLAIM_NOTE} claim {cid!r} names scene {named!r}, which is not a "
               f"scene in data.json{hint}. Until it names a real scene, no headline or "
               "commentary is checked against it.")
        if close:
            meant.setdefault(close, []).append((cid, named))
    for s in data.get("scenes") or []:
        if not isinstance(s, dict) or not s.get("id") or str(s["id"]) in tied:
            continue
        said = stated_changes(_scene_prose(s))
        if not said:
            continue
        sid = str(s["id"])
        shown = " and ".join(f'"{x}"' for x in said[:3]) + (
            f" (and {len(said) - 3} more)" if len(said) > 3 else "")
        them = "them" if len(said) > 1 else "it"
        if sid in meant:
            # The author did register a claim; its `scene` is mistyped (#89).
            cid, named = meant[sid][0]
            r.note(f"{UNCHECKED_PROSE_NOTE} scene {sid!r} says {shown}, but no claim is tied "
                   f"to it, so the data never checks {them}. Claim {cid!r} names scene "
                   f"{named!r}, which does not exist: if it was written for this scene, "
                   f"change its `scene` to {sid!r}.")
            continue
        r.note(f"{UNCHECKED_PROSE_NOTE} scene {sid!r} says {shown}, but no claim is tied to "
               f"it, so the data never checks {them}. Register "
               f"a claim with scene={sid!r} (compute_claim(..., scene={sid!r})) for each "
               "change it states.")
    loose = [str(c.get("id", "?")) for c in claims
             if isinstance(c, dict) and not c.get("scene") and c.get("value") is not None]
    if loose and any(isinstance(s, dict) for s in data.get("scenes") or []):
        ids = ", ".join(repr(x) for x in loose[:5]) + (
            f" (and {len(loose) - 5} more)" if len(loose) > 5 else "")
        r.note(f"{SCENELESS_CLAIMS_NOTE} {ids} name no `scene`, so no headline or "
               "commentary is checked against them. Add scene=\"<scene id>\" to "
               "compute_claim() for the scene that states each one.")


def _check_scene_prose_against_claims(r: "Dimension", data: dict[str, Any],
                                      claims: list[dict[str, Any]]) -> dict[str, list[str]]:
    """The prose a reader sees must agree with the claims tied to its scene.

    A claim registered with compute_claim() can be right while the headline
    above the chart was edited later ("tripled" -> "quintupled", "rose 30%"
    -> "fell 30%"). For every scene with claims, each ratio word, N-fold,
    Nx, directed percent change ("fell 30%") and directed points change in
    its prose must fit at least one of those claims; otherwise the scene
    has drifted."""
    by_scene: dict[str, list[dict[str, Any]]] = {}
    for c in claims:
        if isinstance(c, dict) and c.get("scene") and c.get("value") is not None:
            by_scene.setdefault(str(c["scene"]), []).append(c)
    _note_unchecked_prose(r, data, claims, set(by_scene))
    failed: dict[str, list[str]] = {}
    if not by_scene:
        return failed
    for s in data.get("scenes", []):
        if not isinstance(s, dict) or s.get("id") not in by_scene:
            continue
        mine = by_scene[s["id"]]
        ratio_claims = [c for c in mine if _claim_ratio(c) is not None]
        ratios = [_claim_ratio(c) for c in ratio_claims]
        # Percent changes are compared only with claims that carry a unit;
        # a legacy unit-less claim may be a share, not a change.
        pcts = [(_claim_ratio(c) - 1.0) * 100.0 for c in ratio_claims
                if c.get("unit") in ("pct", "ratio")]
        unit_ratios = [_claim_ratio(c) for c in ratio_claims if c.get("unit") in ("pct", "ratio")]
        points = [float(c["value"]) for c in mine if c.get("unit") == "pp"]
        prose = _digits(_scene_prose(s))
        sid = s["id"]

        def drift(said: str, against: list[dict[str, Any]], have: str) -> None:
            failed.setdefault(str(sid), []).append(said.strip())
            ids = ", ".join(repr(c.get("id", "?")) for c in against)
            r.fail(f"Scene {sid!r} says \"{said.strip()}\", but its claim(s) {ids} "
                   f"{have}. The prose has drifted from the data: fix the text, or the "
                   "claim (register one for every change the scene states).")

        # A scene with only unit-carrying claims states no change without one
        # behind it. A legacy unit-less claim may be a share or a ratio, so
        # such scenes are only checked against the claims they have.
        strict = all(c.get("unit") is not None or _claim_op(c) in ("value", "share")
                     for c in mine)

        def have_ratio() -> str:
            return (f"have ratio {', '.join(f'{x:.2f}' for x in ratios)}" if ratios
                    else "include no ratio or percent-change claim")

        mentions = _ratio_mentions(prose)
        for m in _RELATIVE_RE.finditer(prose):
            if not any(said in m.group(0) or m.group(0).strip() in said
                       for said, _, _ in mentions):
                r.note(f"Scene {sid!r} says \"{m.group(0).strip()}\": a change relative to "
                       "an earlier level, but dstory cannot read how big, so it is not "
                       "checked against the claims. \"Fell to a tenth of its 2015 level\" "
                       "or \"is 10% of its 2015 level\" is.")
        for said, judge, legacy in mentions:
            against = ratios if legacy else unit_ratios
            if not (against or strict):
                continue
            verdicts = {judge(x) for x in against}
            if "ok" in verdicts:
                continue
            if "weak" in verdicts:
                r.note(f"Scene {sid!r} says \"{said}\"; true, but its claim(s) "
                       f"{have_ratio()}, so the wording undersells the change.")
            else:
                drift(said, mine, have_ratio())
        if pcts or strict:
            have = ("change by " + ", ".join(f"{p:+.1f}%" for p in pcts) if pcts
                    else "include no percent-change claim")
            for m in _SCENE_PCT_RE.finditer(prose):
                stated, tol = _stated_change(m)
                if not any(abs(p - stated) <= tol for p in pcts):
                    drift(m.group(0), mine, have)
            for m in _OTHER_VERB_PCT_RE.finditer(prose):
                w = m.group("w").lower()
                if w in _LEVEL_VERBS or any(w.startswith(x) for x in _SCENE_UP + _SCENE_DOWN):
                    continue
                r.note(f"Scene {sid!r} says \"{m.group(0).strip()}\": dstory does not know "
                       f"whether \"{m.group('w')}\" means up or down, so this figure is not "
                       "checked against the claims. A word such as \"rose\" or \"fell\" is.")
        if points or strict:
            have = ("change by " + ", ".join(f"{p:+.1f} points" for p in points) if points
                    else "include no percentage-point claim")
            for m in _SCENE_POINTS_RE.finditer(prose):
                stated, tol = _stated_change(m)
                if stated == 0:
                    failed.setdefault(str(sid), []).append(m.group(0).strip())
                    r.fail(f"Scene {sid!r} says \"{m.group(0).strip()}\", a direction with no "
                           "change (#53). Write \"held steady\".")
                    continue
                if not any(abs(p - stated) <= tol for p in points):
                    drift(m.group(0), mine, have)
    return failed


# A number as prose writes it: "300", "4,200", "$4.2M", "12.5K", "3 million".
_LEVEL_NUM_RE = re.compile(
    r"(?<![\w.,])(?P<hedge>(?:about|around|roughly|nearly|almost|some|over|under|"
    r"more\s+than|less\s+than|close\s+to|just\s+over|just\s+under)\s+)?"
    r"[-\u2212]?[$\u20ac\u00a3\u00a5]?(?P<int>\d{1,3}(?:,\d{3})+|\d+)(?:\.(?P<dec>\d+))?"
    r"\s?(?P<suf>[KkMBT]\b|thousand\b|million\b|billion\b|trillion\b|bn\b|mn\b)?"
    r"(?P<pct>\s?%)?(?![\w])", re.I)
_LEVEL_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6,
                "b": 1e9, "bn": 1e9, "billion": 1e9, "t": 1e12, "trillion": 1e12}


def level_mentions(text: str) -> list[tuple[str, Callable[[float], bool]]]:
    """Every number `text` states, as (the words, a test of a value). A value
    matches when it rounds to what is written ("4.2K" fits 4,150-4,250),
    within half a percent, or a tenth after a hedge ("about 4,000"); "$4.2M"
    also fits a value of 4.2 kept in millions, and "12%" a share of 0.12."""
    out: list[tuple[str, Callable[[float], bool]]] = []
    for m in _LEVEL_NUM_RE.finditer(text):
        mant = float(m.group("int").replace(",", "") + ("." + m.group("dec") if m.group("dec") else ""))
        if m.group(0).lstrip().startswith(("-", "\u2212")) or "\u2212" in m.group(0):
            mant = -mant
        scale = _LEVEL_SCALE.get((m.group("suf") or "").lower(), 1.0)
        step = 10.0 ** -len(m.group("dec") or "")
        hedged = bool(m.group("hedge"))

        def fits(v: float, mant=mant, scale=scale, step=step, hedged=hedged,
                 pct=bool(m.group("pct"))) -> bool:
            cands = [(mant * scale, step * scale / 2), (mant, step / 2)]
            if pct:
                cands.append((mant / 100, step / 200))
            for stated, half in cands:
                tol = max(half, 0.005 * abs(v), 0.1 * abs(v) if hedged else 0.0)
                if abs(v - stated) <= tol + 1e-9:
                    return True
            return False
        out.append((m.group(0).strip(), fits))
    return out


def _check_level_claim(r: "Dimension", cid: str, text: str, value: Any) -> None:
    """A level claim ("West has the lowest revenue, at 300"; `from` op
    "value"): some number in its text must be its value, so an edit to
    "at 3,000" blocks the build like a drifted percent does (#73)."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        r.fail(f"Claim {cid!r} states a level but has no numeric value.")
        return
    said = level_mentions(text)
    if not said:
        r.note(f"Claim {cid!r} (\"{text}\") states a level with no number to check.")
        return
    if not any(fits(float(value)) for _, fits in said):
        shown = ", ".join(f'"{w}"' for w, _ in said[:3])
        r.fail(f"Claim {cid!r}: prose says {shown}, but its value is {float(value):,.6g}. "
               "Fix the text, or the value (and the data).")


def _check_points_claim(r: "Dimension", cid: str, text: str, value: Optional[float]) -> None:
    """A "pp" claim: the text states a change in percentage points."""
    if value is None:
        r.fail(f"Claim {cid!r} has unit 'pp' but no numeric value.")
        return
    for pattern, _ in PHRASE_RULES:
        if pattern.search(text):
            r.fail(f"Claim {cid!r}: '{pattern.pattern}' describes a ratio, but the value is a "
                   "change in percentage points.")
    m = _POINTS_RE.search(text)
    if not m:
        r.note(f"Claim {cid!r} (unit 'pp') states no 'N points' figure to check.")
        return
    direction, stated = m.group(1), _num(m.group(2))
    if direction and stated == 0:
        r.fail(f"Claim {cid!r}: prose says \"{m.group(0).strip()}\", a direction with no "
               "change. Write \"held steady\" (compute_claim does), or state the change "
               "to more decimals.")
        return
    got = value if direction else abs(value)
    if abs(got - _signed(direction, stated)) > PCT_TOLERANCE_PP:
        r.fail(f"Claim {cid!r}: prose says {m.group(0).strip()}, value is "
               f"{value:+.2f} points (tolerance {PCT_TOLERANCE_PP}).")


# ---------- closed-world number accounting (#75) ----------
#
# The drift check reads English with patterns, so a wording it does not know
# passes in silence (#70-#73). This check asks the question the other way
# round: every number a reader sees must be accounted for by a claim, by the
# data, or by the author (`plain_numbers`), or be an ordinary label (a date,
# "Section 230", "Step 2"). Whatever is left is reported, however it is worded.

UNACCOUNTED_NOTE = "Numbers nothing accounts for:"
# What strict vetting fails rather than notes (#75, milestone 2).
STRICT_NOTES = (UNACCOUNTED_NOTE, UNCHECKED_PROSE_NOTE, DANGLING_CLAIM_NOTE)

_MONTH = (r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|"
          r"Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?")
# Nouns that turn the number after them into a label: "Section 230", "Step 2",
# "Type 2 diabetes", "rank 1", "Fortune 500". Capitalised, any of the first
# list; in lower case only the few that never take a quantity ("each day 40
# people" is a quantity, "step 2" is not).
_LABEL_NOUN_CAP = (
    r"(?:Section|Article|Chapter|Figure|Fig|Table|Chart|Exhibit|Panel|Scene|Slide|Step|Phase|"
    r"Stage|Part|Type|Tier|Level|Grade|Class|Group|Round|Rank|Option|Scenario|Rule|Item|"
    r"Version|Act|Title|Scope|Goal|Category|Zone|Area|Route|Highway|Interstate|Channel|"
    r"Flight|Room|Gate|Apollo|Fortune|Formula|Proposition|Prop|Week|Day|Month|Quarter|Year|"
    r"Page|Pages|Volume|Issue|Season|Episode|Series|Model|Number|Web|Industry|Agenda|Vision|"
    r"Appendix|Annex|Clause|Paragraph|Footnote|Question|Lesson|Module|Wave|SDG|Generation|"
    r"Gen|District|Ward|Exit|Platform|Terminal|Floor|Suite|Apartment|Apt|Unit|Building|"
    r"Line|Form|Bill|Schedule|Resolution|Regulation|Directive|Amendment)")
_LABEL_NOUN_LOWER = (
    r"(?:step|phase|stage|figure|fig|table|chart|section|chapter|article|page|pages|rank|"
    r"type|tier|grade|round|version|option|scenario|panel|slide|scene|footnote|appendix)")
_LABEL_BEFORE_RE = re.compile(
    rf"(?<![\w-])(?:(?:{_LABEL_NOUN_CAP}|{_LABEL_NOUN_LOWER})\.?\s+|(?:[Nn]os?\.\s*))$")
_MONTH_BEFORE_RE = re.compile(rf"(?<![\w-]){_MONTH}\s+(?:the\s+)?$")
# The end of a day range: "Mar 9–15", "March 9-15" (a week, #115).
_MONTH_RANGE_BEFORE_RE = re.compile(rf"(?<![\w-]){_MONTH}\s+\d{{1,2}}\s*[-\u2013]\s*$")
_MONTH_AFTER_RE = re.compile(rf"^(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH}(?![\w-])")
_ADDRESS_AFTER_RE = re.compile(
    r"^\s+(?:[A-Z][\w.'-]*\s+){1,3}(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Drive|"
    r"Way|Place|Square|Court|Plaza|Parkway|Terrace|Row|Close)\b")
_AGE_AFTER_RE = re.compile(r"^(?:\s*-\s*|\s+)(?:years?[\s-]olds?|years?\s+old|year-olds?)\b"
                           r"|^\s+and\s+(?:over|under|older|younger)\b", re.I)
_AGE_RANGE_AFTER_RE = re.compile(
    r"^\s*(?:-|\u2013|to)\s*\d+(?:\s*-\s*|\s+)(?:years?[\s-]olds?|year-olds?)\b", re.I)
_CLOCK_AFTER_RE = re.compile(r"^\s?(?:a\.m\.?|p\.m\.?|am\b|pm\b|o'clock\b)", re.I)
_PCT_WORD_AFTER_RE = re.compile(
    r"^\s*(?:percent|per\s?cent|pct|prozent|pour\s?cent|por\s+cient[oa]s?|per\s?cento|"
    r"procent|por\s+cento)(?![\w])", re.I)
_DURATION_AFTER_RE = re.compile(
    r"^(?:\s*-\s*|\s+)(?P<u>years?|yrs?|decades?|centur(?:y|ies)|months?|quarters?|weeks?|days?)"
    r"(?![\w])", re.I)
_DURATION_YEARS = {"year": 1.0, "yr": 1.0, "decade": 10.0, "century": 100.0, "centurie": 100.0,
                   "month": 1 / 12, "quarter": 0.25, "week": 7 / 365.25, "day": 1 / 365.25}
_ISO_DATE_RE = re.compile(r"^\s*(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?(?:[T\s].*)?$")
_TIME_COL_RE = re.compile(
    r"(?:^|[^a-z])(?:years?|yrs?|dates?|periods?|jahre?|datum|ann[e\u00e9]es?|a\u00f1os?|anos?|"
    r"ann[oi]|jaar|jaren|fecha|p[e\u00e9]riodes?|per[i\u00ed]odos?|zeitraum)(?:$|[^a-z])", re.I)
_CELL_NUM_RE = re.compile(r"(?<![\w.])\d+(?:,\d{3})*(?:\.\d+)?")


# ---- numbers as other languages write them (#82) ----
#
# `meta.lang` decides how a number is read, as it decides how the data table
# prints one: German "7,7" is seven and seven tenths and "38.000" thirty-eight
# thousand. The story's text is rewritten to the English form character for
# character, so every position stays put and a note can quote the number the
# way the reader sees it.

# Languages that write a decimal comma (CLDR), and the regions that do not.
_COMMA_LANGS = frozenset(
    "af az be bg bs ca cs da de el es et eu fi fo fr gl hr hu hy id is it ka kk lt lv mk "
    "nb nl nn no pl pt ro ru sk sl sq sr sv tr uk uz vi".split())
_POINT_REGIONS = {"de": {"ch", "li"}, "it": {"ch"},
                  "es": {"mx", "us", "419", "gt", "hn", "ni", "pa", "pe", "pr", "sv", "do", "cu"}}
_COMMA_REGIONS = {"en": {"za", "at", "be", "de", "dk", "fi", "nl", "se", "si"}}
_THIN = "\u00a0\u202f\u2009"                  # no-break, narrow no-break and thin space
_GROUP_MARKS = _THIN + "'\u2019"               # 38 000 and the Swiss 38'000, in any language
_ANY_GROUPED_RE = re.compile(rf"(?<![\w.,])[1-9]\d{{0,2}}(?:[{_GROUP_MARKS}]\d{{3}})+(?!\d)")
_COMMA_NUM_RE = re.compile(
    r"(?<![\w.,])(?:"
    r"(?P<en>\d{1,3}(?:,\d{3}){2,}(?:\.\d+)?)"         # 1,234,567: plainly the English way
    rf"|(?P<int>[1-9]\d{{0,2}}(?:[.{_GROUP_MARKS} ]\d{{3}})+(?!\d)|\d+)"
    r"(?:,(?P<dec>\d+)(?!,\d))?)(?!\d)")
# "15.12.2024" in any language; "15.12." where a dot cannot be a decimal point.
_DOTTED_DATE_RE = re.compile(r"(?<![\w.,])(?:0?[1-9]|[12]\d|3[01])\.\s?(?:0?[1-9]|1[0-2])\.\s?(?:1\d|20)\d\d(?!\d)")
_DOTTED_DAY_RE = re.compile(r"(?<![\w.,])(?:0?[1-9]|[12]\d|3[01])\.\s?(?:0?[1-9]|1[0-2])\.(?:\d\d)?(?![\w])")
_LOCAL_MONTH = (
    r"(?:januar|februar|m\u00e4rz|april|mai|juni|juli|august|september|oktober|november|dezember|"
    r"janvier|f\u00e9vrier|mars|avril|juin|juillet|ao\u00fbt|septembre|octobre|novembre|d\u00e9cembre|"
    r"enero|febrero|marzo|abril|mayo|junio|julio|agosto|sep?tiembre|octubre|noviembre|diciembre|"
    r"gennaio|febbraio|aprile|maggio|giugno|luglio|settembre|ottobre|dicembre|"
    r"januari|februari|maart|mei|augustus|december|"
    r"janeiro|fevereiro|mar\u00e7o|maio|junho|julho|setembro|outubro|novembro|dezembro)")
_LOCAL_MONTH_AFTER_RE = re.compile(rf"^(?:\.|\u00ba)?\s+(?:de\s+)?{_LOCAL_MONTH}(?![\w-])", re.I)
_LOCAL_HEDGE_BEFORE_RE = re.compile(
    r"(?<![\w-])(?:etwa|rund|circa|ca\.|ungef\u00e4hr|knapp|fast|nahezu|beinahe|gut|\u00fcber|unter|"
    r"mehr\s+als|weniger\s+als|environ|pr\u00e8s\s+de|presque|plus\s+de|moins\s+de|quelque|"
    r"un[oa]s|casi|cerca\s+de|m\u00e1s\s+de|menos\s+de|alrededor\s+de|aproximadamente|"
    r"quasi|oltre|pi\u00f9\s+di|meno\s+di|all'incirca|ongeveer|bijna|ruim|meer\s+dan|"
    r"minder\s+dan|zo'n|quase|mais\s+de)\s+[-\u2212]?[$\u20ac\u00a3\u00a5]?$", re.I)
# Scale words by language ("3,2 Millionen", "12 mil"). "mil" is a thousand in
# Spanish and a million in English slang, so each language has its own list.
_LOCAL_SCALES: dict[str, dict[str, float]] = {
    "de": {"tsd": 1e3, "tausend": 1e3, "mio": 1e6, "million": 1e6, "millionen": 1e6,
           "mrd": 1e9, "milliarde": 1e9, "milliarden": 1e9, "billion": 1e12, "billionen": 1e12},
    "fr": {"mille": 1e3, "million": 1e6, "millions": 1e6, "milliard": 1e9, "milliards": 1e9},
    "es": {"mil millones": 1e9, "mil": 1e3, "mill\u00f3n": 1e6, "millones": 1e6,
           "bill\u00f3n": 1e12, "billones": 1e12},
    "it": {"mila": 1e3, "milione": 1e6, "milioni": 1e6, "miliardo": 1e9, "miliardi": 1e9},
    "nl": {"duizend": 1e3, "miljoen": 1e6, "miljard": 1e9},
    "pt": {"mil milh\u00f5es": 1e9, "mil": 1e3, "milh\u00e3o": 1e6, "milh\u00f5es": 1e6,
           "bilh\u00e3o": 1e9, "bilh\u00f5es": 1e9},
}
_LOCAL_SCALE_RES = {
    k: re.compile(r"^\s?(?P<w>" + "|".join(re.escape(w).replace(r"\ ", r"\s+")
                                           for w in sorted(v, key=len, reverse=True))
                  + r")\.?(?![\w])", re.I)
    for k, v in _LOCAL_SCALES.items()}
_LOCAL_DURATIONS = (
    (r"jahrzehnt(?:e|en|s)?|d\u00e9cennies?|d[\u00e9e]cadas?|decenni[oa]?", 10.0),
    (r"jahr(?:e|en|es|s)?|ans?|ann\u00e9es?|a\u00f1os?|ann[oi]|jaar|jaren|anos?", 1.0),
    (r"monat(?:e|en|s)?|mois|mes(?:es)?|mes[ei]|maand(?:en)?|m\u00eas", 1 / 12),
    (r"wochen?|semaines?|semanas?|settiman[ae]|weken|week", 7 / 365.25),
    (r"tag(?:e|en|es|s)?|jours?|d[i\u00ed]as?|giorn[oi]|dag(?:en)?", 1 / 365.25),
)
_LOCAL_DURATION_RE = re.compile(
    r"^(?:\s*-\s*|\s+)(?:" + "|".join(f"(?P<d{i}>{rx})" for i, (rx, _) in enumerate(_LOCAL_DURATIONS))
    + r")(?![\w])", re.I)


def _lang_parts(lang: Any) -> tuple[str, str]:
    """("de", "ch") for "de-CH" or "de_CH"; ("", "") for no language."""
    if not isinstance(lang, str):
        return "", ""
    subs = re.split(r"[-_]", lang.strip().lower())
    return subs[0], next((x for x in subs[1:] if re.fullmatch(r"[a-z]{2}|\d{3}", x)), "")


def decimal_comma(lang: Any) -> bool:
    """Whether a language tag (`meta.lang`) writes a decimal comma: "de",
    "fr", "pt-BR" do; "en", "de-CH", "es-MX" and anything unknown do not."""
    primary, region = _lang_parts(lang)
    if primary in _COMMA_LANGS:
        return region not in _POINT_REGIONS.get(primary, ())
    return region in _COMMA_REGIONS.get(primary, ())


def _english_numbers(text: str, lang: Any) -> str:
    """`text` with its numbers rewritten the English way, character for
    character: "38.000" and "38 000" become "38,000", "7,7" becomes "7.7".
    Space and apostrophe groups are read in every language; the dot as a
    thousands mark and the decimal comma only where `lang` writes them."""
    def grouped(m: "re.Match") -> str:
        return re.sub(r"\D", ",", m.group())

    if not decimal_comma(lang):
        return _ANY_GROUPED_RE.sub(grouped, text)

    def local(m: "re.Match") -> str:
        if m.group("en"):
            return m.group()
        return re.sub(r"\D", ",", m.group("int")) + ("." + m.group("dec") if m.group("dec") else "")
    return _COMMA_NUM_RE.sub(local, text)


def _date_spans(text: str, lang: Any) -> list[tuple[int, int]]:
    """Where dates written with dots sit ("15.12.2024"; "15.12." in a
    language that cannot mean a decimal by it)."""
    spans = [m.span() for m in _DOTTED_DATE_RE.finditer(text)]
    if decimal_comma(lang):
        spans += [m.span() for m in _DOTTED_DAY_RE.finditer(text)]
    return spans


@dataclass
class _World:
    """What can account for a number: the values (absolute, sorted) a claim or
    a dataset gives, and the stretch of time the data covers."""
    values: list[float] = field(default_factory=list)
    years: Optional[tuple[int, int]] = None      # first and last year in the data
    span: float = 0.0                            # the same stretch, in years

    def has(self, lo: float, hi: float) -> list[float]:
        import bisect
        return self.values[bisect.bisect_left(self.values, lo):bisect.bisect_right(self.values, hi)]


def _dataset_world(rows: Any, lang: Any = None) -> tuple[set[float], list[float]]:
    """(numbers a dataset can account for, its points in time as years).

    A dataset accounts for every cell, every number inside a text cell or a
    column name ("65+", "Q3 2024", a wide "2023" column), its row count, how
    many different values each column holds, each numeric column's total,
    mean and median, each row's share of that total, and the same totals,
    means and shares per category."""
    import math
    import statistics
    vals: set[float] = set()
    times: list[float] = []
    rows = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    if not rows:
        return vals, times
    vals.add(float(len(rows)))
    cols: dict[str, list[Any]] = {}
    for r in rows:
        for k, v in r.items():
            cols.setdefault(str(k), []).append(v)
    numeric: dict[str, list[float]] = {}
    for k, col in cols.items():
        vals.update(float(m.group().replace(",", ""))
                    for m in _CELL_NUM_RE.finditer(_english_numbers(k, lang)))
        present = [v for v in col if v is not None and v != ""]
        nums = [float(v) for v in present
                if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)]
        vals.update(abs(x) for x in nums)
        for v in present:
            if not isinstance(v, str):
                continue
            d = _ISO_DATE_RE.match(v)
            if d and 1000 <= int(d.group(1)) <= 2200:
                times.append(int(d.group(1)) + (int(d.group(2) or 1) - 1) / 12
                             + (int(d.group(3) or 1) - 1) / 365.25)
                vals.add(float(d.group(1)))    # the year; "01-01" accounts for nothing
                continue
            vals.update(float(m.group().replace(",", ""))
                        for m in _CELL_NUM_RE.finditer(_english_numbers(v, lang)))
        vals.add(float(len({json.dumps(v, sort_keys=True, default=str) for v in present})))
        if nums and len(nums) == len(present):
            # A column of years holds dates, not a measure. A column NAMED for
            # a year ("2023", in a wide table) holds that year's values, even
            # when they look like years (a population of 1,438 million).
            # Unnamed, it must look like a calendar: three or more different
            # years, no more than 25 apart ("end": 1,423 and 1,438 does not).
            years = sorted(set(nums))
            if (all(x == int(x) and 1000 <= x <= 2200 for x in nums)
                    and not re.fullmatch(r"\s*(?:1\d|2[01])\d\d\s*", k)
                    and (_TIME_COL_RE.search(k) or (
                        len(years) >= 3 and max(b - a for a, b in zip(years, years[1:])) <= 25))):
                times += nums
            else:
                numeric[k] = nums
    wide_years = [float(k) for k in cols if re.fullmatch(r"\s*(?:1\d|2[01])\d\d\s*", k)]
    if len(wide_years) >= 2:
        times += wide_years

    def summarise(nums: list[float]) -> None:
        total = math.fsum(nums)
        vals.update((abs(total), abs(total / len(nums)), abs(statistics.median(nums))))

    for k, nums in numeric.items():
        summarise(nums)
        total = math.fsum(nums)
        if total > 0 and len(nums) <= 500 and all(x >= 0 for x in nums):
            vals.update(x / total * 100 for x in nums)
    if len(rows) <= 5000:
        for ck, col in cols.items():
            if ck in numeric:
                continue
            keys = {json.dumps(v, sort_keys=True, default=str) for v in col}
            if not 1 < len(keys) <= 200 or len(keys) == len(rows):
                continue                       # one row per category: the cells are the totals
            for nk in numeric:
                groups: dict[str, list[float]] = {}
                for r in rows:
                    v = r.get(nk)
                    if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
                        groups.setdefault(json.dumps(r.get(ck), sort_keys=True, default=str),
                                          []).append(float(v))
                totals = []
                for g in groups.values():
                    summarise(g)
                    vals.add(float(len(g)))
                    totals.append(math.fsum(g))
                whole = math.fsum(totals)
                if whole > 0 and all(x >= 0 for x in totals):
                    vals.update(x / whole * 100 for x in totals)
    return vals, times


def _claim_numbers(c: dict[str, Any]) -> list[float]:
    """Every way prose may state a claim's value: a +200% change is also
    "3 times" and a ratio of 0.25 "a 75% fall"; a share of 0.43 is "43%"."""
    v = c.get("value")
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return []
    v, unit, op = float(v), c.get("unit"), _claim_op(c)
    out = [v]
    if op == "value" or unit == "pp":
        return out
    if op == "share" or unit is None:
        out.append(v * 100 if abs(v) <= 1 else v / 100)
    if unit == "pct" or (unit is None and op == "pct"):
        ratio = 1 + v / 100
        out.append(ratio)
        if 0 < ratio < 1:
            out.append(1 / ratio)
    elif unit == "ratio" or (unit is None and op is None and v > 1):
        out += [(v - 1) * 100, v * 100]
        if 0 < v < 1:
            out.append(1 / v)
    return out


def _local_scale(m: "re.Match", text: str, lang: Any) -> Optional[tuple[float, int]]:
    """(the scale, where its word ends) when the number is followed by a
    scale word of the story's language: "3,2 Millionen", "12 mil"."""
    rx = _LOCAL_SCALE_RES.get(_lang_parts(lang)[0])
    if rx is None or m.group("pct"):
        return None
    digits_end = m.end("dec") if m.group("dec") else m.end("int")
    w = rx.match(text[digits_end:])
    if not w:
        return None
    word = re.sub(r"\s+", " ", w.group("w").lower())
    return _LOCAL_SCALES[_lang_parts(lang)[0]][word], digits_end + w.end("w")


def _number_parts(m: "re.Match", text: str, lang: Any = None,
                  ) -> tuple[float, float, float, bool, bool]:
    """(the number, its scale word, the last place written, hedged, percent)
    for a _LEVEL_NUM_RE match. `lang` adds the scale words and hedges of the
    story's language ("rund 3,2 Millionen")."""
    mant = float(m.group("int").replace(",", "") + ("." + m.group("dec") if m.group("dec") else ""))
    scale = _LEVEL_SCALE.get((m.group("suf") or "").lower(), 1.0)
    hedged = bool(m.group("hedge"))
    if _lang_parts(lang)[0] not in ("", "en"):
        local = _local_scale(m, text, lang)
        if local:
            scale = local[0]
        hedged = hedged or bool(_LOCAL_HEDGE_BEFORE_RE.search(text[:m.start("int")]))
    step = 10.0 ** -len(m.group("dec") or "")
    pct = bool(m.group("pct")) or bool(_PCT_WORD_AFTER_RE.match(text[m.end():]))
    return mant, scale, step, hedged, pct


def _number_fits(parts: tuple[float, float, float, bool, bool], v: float) -> bool:
    """Whether a value rounds to the number as written: "4.2K" fits
    4,150-4,250, anything within half a percent, or a tenth after a hedge
    ("about 4,000"); "$4.2M" also fits 4.2 kept in millions, "12%" 0.12."""
    mant, scale, step, hedged, pct = parts
    cands = [(mant * scale, step * scale / 2), (mant, step / 2)]
    if pct:
        cands.append((mant / 100, step / 200))
    for stated, half in cands:
        tol = max(half, 0.005 * abs(v), 0.1 * abs(v) if hedged else 0.0)
        if abs(v - stated) <= tol + 1e-9:
            return True
    return False


def _world_accounts(world: _World, parts: tuple[float, float, float, bool, bool]) -> bool:
    mant, scale, step, hedged, pct = parts
    slack = 0.1 if hedged else 0.005
    cands = [(mant * scale, step * scale / 2), (mant, step / 2)]
    if pct:
        cands.append((mant / 100, step / 200))
    for stated, half in cands:
        lo = min(stated - half, stated / (1 + slack)) - 1e-9
        hi = max(stated + half, stated / (1 - slack)) + 1e-9
        if any(_number_fits(parts, v) for v in world.has(lo, hi)):
            return True
    return False


def _year_of(m: "re.Match") -> Optional[int]:
    """The year a number stands for, when it is written like one: four
    digits, no comma, decimals, sign, currency, unit or hedge."""
    if (m.group("dec") or m.group("suf") or m.group("pct") or m.group("hedge")
            or not re.fullmatch(r"\d{4}", m.group("int"))
            or m.group(0).strip() != m.group("int")):
        return None
    y = int(m.group("int"))
    return y if 1000 <= y <= 2100 else None


_YEAR = r"(?:1\d|20)\d\d"
_PERIOD_FIRST_RE = re.compile(rf"^\s*(?:[-\u2013\u2014]\s*|\s(?:to|and|versus|vs\.?|through)\s+){_YEAR}(?!\d)", re.I)
_PERIOD_SECOND_RE = re.compile(rf"(?<!\d){_YEAR}\s*(?:[-\u2013\u2014]\s*|\s(?:to|versus|vs\.?|through)\s+)$", re.I)
_PERIOD_BETWEEN_RE = re.compile(rf"\bbetween\s+{_YEAR}\s+and\s+$", re.I)


def _in_period(text: str, m: "re.Match") -> bool:
    """Whether a year is one end of a stated period: "between 2000 and 2024",
    "from 2000 to 2024", "2000-2024", "2000 versus 2024"."""
    before, after = text[:m.start("int")], text[m.end("int"):]
    first = _PERIOD_FIRST_RE.match(after)
    if first and " and " in first.group(0).lower():
        first = re.search(r"\bbetween\s+$", before, re.I)
    return bool(first or _PERIOD_SECOND_RE.search(before) or _PERIOD_BETWEEN_RE.search(before))


def _label_number(text: str, m: "re.Match") -> bool:
    """Whether the number is a label and not a quantity: part of a name
    ("COVID-19", "mid-2010"), a time or a date ("9:30", "9/11", "March 3"),
    a list or section number ("#1", "No. 10", "Step 2", "Section 230", "[3]"),
    an address, a clock time, or an age group ("aged 65 and over")."""
    start = m.start("int")
    while start > m.start() and text[start - 1] in "-\u2212$\u20ac\u00a3\u00a5":
        start -= 1
    before, after = text[:start], text[m.end():]
    bare = not (m.group("suf") or m.group("pct") or m.group("hedge") or start != m.start("int"))
    if re.search(r"[A-Za-z][-\u2013]$", before) and bare:
        return True                                    # COVID-19, F-16, mid-2010, top-10
    if re.search(r"\d[:/]$", before) or re.match(r"[:/]\d", after):
        return True                                    # 9:30, 9/11, 24/7, 12/25/2024
    if re.search(r"(?:19|20)\d\d[-\u2013/]$", before) and re.fullmatch(r"\d\d", m.group("int")) and bare:
        return True                                    # 2023-24
    if not bare:
        return False
    if before.endswith("#") or (before.endswith("[") and after.startswith("]")):
        return True
    small = not m.group("dec") and len(m.group("int")) <= 2
    if small and re.search(r"(?:^|\n|[.!?]\s)\s*\(?$", before) and re.match(r"[.)]\s", after):
        return True                                    # "1. First..." / "(2) ..."
    if _LABEL_BEFORE_RE.search(before) and not m.group("dec"):
        return True
    if re.search(r"(?<![\w-])(?:S&P|FTSE|Nasdaq|NASDAQ|Nikkei|CAC|DAX|Stoxx|STOXX|Dow)\s+$", before):
        return True                                    # S&P 500, FTSE 100
    if small and int(m.group("int")) <= 31 and (
            _MONTH_BEFORE_RE.search(before) or _MONTH_AFTER_RE.match(after)
            or _MONTH_RANGE_BEFORE_RE.search(before)):
        return True                                    # March 3, 3 March, Mar 9-15
    if _ADDRESS_AFTER_RE.match(after) or _CLOCK_AFTER_RE.match(after):
        return True
    if _AGE_AFTER_RE.match(after) or _AGE_RANGE_AFTER_RE.match(after):
        return True
    if re.search(r"\b(?:aged|ages)\s+(?:\d+\s*(?:-|\u2013|to|and)\s*)?$", before, re.I):
        return True                                    # "aged 65"; "average age 34.2" is a statistic
    return False


def _plain_spans(text: str, plain: list[Any], lang: Any = None,
                 ) -> tuple[list[tuple[int, int]], list[float]]:
    """Where the author's `plain_numbers` phrases sit in `text`, and the bare
    numbers they listed (230 or "230" marks every 230; "38.000" is thirty-
    eight thousand in a German story)."""
    spans: list[tuple[int, int]] = []
    bare: list[float] = []
    low = text.lower()
    for p in plain or []:
        if isinstance(p, bool) or p is None:
            continue
        s = str(p).strip()
        if not s:
            continue
        if isinstance(p, (int, float)):
            bare.append(float(p))
            continue
        as_en = _english_numbers(s, lang)
        if re.fullmatch(r"\d[\d,]*(?:\.\d+)?", as_en):
            try:
                bare.append(float(as_en.replace(",", "")))
            except ValueError:
                pass
            continue
        i = low.find(s.lower())
        while i != -1:
            spans.append((i, i + len(s)))
            i = low.find(s.lower(), i + 1)
    return spans, bare


def _overlaps(spans: list[tuple[int, int]], a: int, b: int) -> bool:
    return any(a < e and s < b for s, e in spans)


def _number_verdicts(text: str, world: _World, plain: list[Any], handled: list[str],
                     lang: Any = None) -> list[tuple[int, int, str, str, Any]]:
    """[(start, end, said, verdict, parts)] for each number in `text` that is a
    figure: dates, list numbers, names with a number in them, `plain` numbers
    and the stretches in `handled` are left out. Offsets are into
    _digits(text), what the reader sees. verdict is "world" (a claim or a data
    value gives it), "none" (nothing does) or "outside" (a year in a period,
    "between 1990 and 2024", that the data does not reach); `parts` is
    what _number_parts read, for matching the number against rows."""
    seen = _digits(text)                       # what the reader sees
    text = _english_numbers(seen, lang)        # the same, numbers the English way
    spans, bare = _plain_spans(seen, plain, lang)
    spans += _date_spans(seen, lang)
    for said in handled:
        i = seen.find(said)
        while said and i != -1:
            spans.append((i, i + len(said)))
            i = seen.find(said, i + 1)
    foreign = _lang_parts(lang)[0] not in ("", "en")
    out: list[tuple[int, int, str, str, Any]] = []
    for m in _LEVEL_NUM_RE.finditer(text):
        if _overlaps(spans, m.start("int"), m.end("int")):
            continue
        parts = _number_parts(m, text, lang)
        if any(abs(parts[0] - b) < 1e-9 for b in bare) or _label_number(text, m):
            continue
        after = text[m.end():]
        if foreign and not (m.group("dec") or m.group("suf") or m.group("pct")) and (
                len(m.group("int")) <= 2 and int(m.group("int")) <= 31
                and _LOCAL_MONTH_AFTER_RE.match(after)):
            continue                               # 3. Oktober, 3 de octubre
        if foreign and re.match(r"\.?[\u00ba\u00aa]", after):
            continue                               # 2.\u00ba trimestre: an ordinal
        end = m.end()
        pct_word = _PCT_WORD_AFTER_RE.match(after)
        local = _local_scale(m, text, lang) if foreign else None
        if pct_word:
            end += pct_word.end()
        elif local:
            end = max(end, local[1])
        raw = seen[m.start():end]
        start = m.start() + len(raw) - len(raw.lstrip())
        said = raw.strip()
        end = start + len(said)
        year = _year_of(m)
        if year is not None:
            # A year is a date, and dates are left alone ("called it a cancer
            # in 2001"). The exception is a period ("between 1990 and 2024",
            # "2000-2024"): that describes the data, so it must lie inside it.
            if (world.years is None or world.years[0] <= year <= world.years[1]
                    or not _in_period(text, m)):
                continue
            if not world.has(year - 0.25, year + 0.25):    # a year is exact, not rounded
                out.append((start, end, said, "outside", parts))
            continue
        unit = None
        d = _DURATION_AFTER_RE.match(after)
        if d:
            unit = _DURATION_YEARS[d.group("u").lower().rstrip("s")]
        elif foreign:
            d = _LOCAL_DURATION_RE.match(after)
            if d:
                unit = next(u for i, (_, u) in enumerate(_LOCAL_DURATIONS) if d.group(f"d{i}"))
        if unit and world.span > 0 and not (m.group("suf") or m.group("pct")):
            if 0 < parts[0] * unit <= world.span * 1.05 + unit:
                continue                               # a stretch of the time the data covers
        out.append((start, end, said, "world" if _world_accounts(world, parts) else "none",
                    parts))
    return out


def _unaccounted_in(text: str, world: _World, plain: list[Any],
                    handled: list[str], lang: Any = None) -> list[str]:
    """The numbers in `text` that `world` does not account for, as written.
    `handled` are stretches another check has already judged; `lang` is the
    story's language, which decides how a number is read (#82)."""
    out: list[str] = []
    for _, _, said, verdict, _ in _number_verdicts(text, world, plain, handled, lang):
        item = f'"{said}"'
        if verdict == "outside":
            lo, hi = world.years
            item += f" (the data runs {lo} to {hi})" if lo != hi else f" (the data runs {lo})"
        if verdict != "world" and item not in out:
            out.append(item)
    return out


def _unfit_changes(text: str, claims: list[dict[str, Any]],
                   plain: list[Any]) -> tuple[list[str], list[str]]:
    """(changes `text` states that no claim fits, every change it states).
    For text that belongs to no scene (the title, the deck), judged against
    every claim in the story by the readers the drift check uses."""
    text = _digits(text)
    spans, _ = _plain_spans(text, plain)
    ratio_claims = [c for c in claims if _claim_ratio(c) is not None]
    ratios = [_claim_ratio(c) for c in ratio_claims]
    unit_ratios = [_claim_ratio(c) for c in ratio_claims if c.get("unit") in ("pct", "ratio")]
    pcts = [(x - 1.0) * 100.0 for x in unit_ratios]
    points = [float(c["value"]) for c in claims if c.get("unit") == "pp"]
    unfit: list[str] = []
    stated: list[str] = []

    def judged(said: str, ok: bool) -> None:
        i = text.find(said)
        if i != -1 and _overlaps(spans, i, i + len(said)):
            return
        stated.append(said)
        if not ok and said not in unfit:
            unfit.append(said)

    for said, judge, legacy in _ratio_mentions(text):
        judged(said, any(judge(x) in ("ok", "weak") for x in (ratios if legacy else unit_ratios)))
    for rx, have in ((_SCENE_PCT_RE, pcts), (_SCENE_POINTS_RE, points)):
        for m in rx.finditer(text):
            want, tol = _stated_change(m)
            judged(m.group(0).strip(), any(abs(p - want) <= tol for p in have))
    return unfit, stated


def unaccounted_numbers(data: dict[str, Any],
                        failed: Optional[dict[str, list[str]]] = None,
                        *, require_claims: bool = True,
                        ) -> list[tuple[str, list[str]]]:
    """[(where, [what it says, ...]), ...]: every number a reader sees that
    no claim, no data value and no `plain_numbers` entry accounts for.

    A scene's numbers are held against the claims tied to it and its own
    dataset; the title, deck and scenes with neither are held against every
    claim and dataset in the story. Dates, list numbers and names with a
    number in them are left alone. Empty for a story with no claims: its
    author has not asked for numbers to be checked (strict vetting passes
    require_claims=False and holds it to its data). `failed` maps a scene id
    to wordings the drift check has already failed, so they are not said twice."""
    claims = [c for c in data.get("claims") or []
              if isinstance(c, dict) and isinstance(c.get("value"), (int, float))
              and not isinstance(c.get("value"), bool)]
    if not claims and require_claims:
        return []
    failed = failed or {}
    datasets = data.get("datasets") if isinstance(data.get("datasets"), dict) else {}
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    vet_opts = meta.get("vet") if isinstance(meta.get("vet"), dict) else {}
    story_plain = vet_opts.get("plain_numbers") if isinstance(vet_opts.get("plain_numbers"), list) else []
    lang = meta.get("lang")
    cache: dict[str, tuple[set[float], list[float]]] = {}

    def world_of(names: list[str], mine: list[dict[str, Any]]) -> _World:
        vals: set[float] = set()
        times: list[float] = []
        for name in dict.fromkeys(names):
            if name not in cache:
                cache[name] = _dataset_world(datasets.get(name), lang)
            vals |= cache[name][0]
            times += cache[name][1]
        for c in mine:
            vals.update(abs(x) for x in _claim_numbers(c))
        w = _World(sorted(vals))
        if times:
            w.years = (int(min(times)), int(max(times)))
            w.span = max(times) - min(times)
        return w

    by_scene: dict[str, list[dict[str, Any]]] = {}
    for c in claims:
        if c.get("scene"):
            by_scene.setdefault(str(c["scene"]), []).append(c)
    out: list[tuple[str, list[str]]] = []

    everything: Optional[_World] = None

    def whole_story() -> _World:
        nonlocal everything
        if everything is None:
            everything = world_of([str(k) for k in datasets], claims)
        return everything

    labels = {"title": "the title", "subtitle": "the subtitle", "deck": "the deck",
              "description": "the description"}
    for key, label in labels.items():
        text = meta.get(key)
        if not isinstance(text, str) or not text.strip():
            continue
        unfit, stated = _unfit_changes(text, claims, story_plain)
        said = [f'"{x}"' for x in unfit]
        said += [x for x in _unaccounted_in(text, whole_story(), story_plain, stated, lang)
                 if x not in said]
        if said:
            out.append((label, said))

    for s in data.get("scenes") or []:
        if not isinstance(s, dict) or not s.get("id"):
            continue
        sid = str(s["id"])
        texts = [t for t in _scene_texts(s) if t.strip()]
        if not texts:
            continue
        mine = by_scene.get(sid, [])
        names = [str(s["dataset"])] if s.get("dataset") in datasets else []
        names += [str(c["from"]["dataset"]) for c in mine
                  if isinstance(c.get("from"), dict) and c["from"].get("dataset") in datasets]
        plain = list(story_plain) + (s["plain_numbers"] if isinstance(s.get("plain_numbers"), list) else [])
        # A change stated in a scene with no claims has its own note (#71).
        handled = list(failed.get(sid, [])) if mine else stated_changes(_scene_prose(s))
        world = world_of(names, mine) if (names or mine) else whole_story()
        said: list[str] = []
        for text in texts:                 # one field at a time: a list or a date never
            said += [x for x in _unaccounted_in(text, world, plain, handled, lang)   # spans two
                     if x not in said]
        if said:
            out.append((f"scene {sid!r}", said))
    return out


def _note_unaccounted_numbers(r: "Dimension", data: dict[str, Any],
                              failed: Optional[dict[str, list[str]]] = None,
                              *, require_claims: bool = True) -> None:
    found = unaccounted_numbers(data, failed, require_claims=require_claims)
    if not found:
        return
    parts = []
    for where, said in found[:6]:
        parts.append(f"{where} says " + ", ".join(said[:4])
                     + (f" (and {len(said) - 4} more)" if len(said) > 4 else ""))
    more = f"; and {len(found) - 6} more place(s)" if len(found) > 6 else ""
    one = sum(len(said) for _, said in found) == 1
    r.note(f"{UNACCOUNTED_NOTE} {'; '.join(parts)}{more}. No claim tied to that text and no "
           f"value in its data gives {'it' if one else 'them'}, so nothing checked "
           f"{'it' if one else 'them'}. Fix the text; or register a claim on the scene that "
           "states the number (compute_claim(..., scene=\"<scene id>\")); or, when a number "
           "is not a statistic, list it in the scene's \"plain_numbers\" "
           "(meta.vet.plain_numbers for the whole story).")


_OVERDRAW_GEOMETRIES = (None, "rectangle", "area")


def check_vizzu_overdraw(data: dict[str, Any]) -> list[str]:
    """Vizzu frames whose colour series would hide data.

    In Vizzu, `color` alone does not stack or group: with rectangle/area
    geometry every mark starts at zero, so when one x position has several
    colour values the taller mark covers the shorter ones. Flag a frame only
    when the scene's own data proves the overlap (some x key carries more
    than one colour value), so colour-by-category charts stay clean.

    With no axis at all and a `size`, Vizzu tiles the rectangles: a treemap,
    where nothing covers anything (#94). A channel a frame does not name keeps
    what the frame before gave it, so the axes are followed through the scene.
    """
    from .schema import vizzu_channel_series
    issues: list[str] = []
    datasets = data.get("datasets") or {}
    for scene in data.get("scenes") or []:
        if scene.get("kind") != "vizzu":
            continue
        rows = datasets.get(scene.get("dataset")) or []
        if not isinstance(rows, list) or not rows:
            continue
        axes: dict[str, Any] = {}
        for i, frame in enumerate(scene.get("frames") or []):
            config = (frame or {}).get("config") or {}
            ch = config.get("channels") or {}
            axes.update({k: ch[k] for k in ("x", "y", "size") if k in ch})
            if config.get("geometry") not in _OVERDRAW_GEOMETRIES:
                continue
            if vizzu_channel_series(axes.get("size")) and not (
                    vizzu_channel_series(axes.get("x")) or vizzu_channel_series(axes.get("y"))):
                continue
            if config.get("coordSystem") not in (None, "cartesian"):
                continue
            x_set = set(vizzu_channel_series(ch.get("x")))
            y_set = set(vizzu_channel_series(ch.get("y")))
            color = [c for c in vizzu_channel_series(ch.get("color"))
                     if c not in x_set and c not in y_set]
            if not color:
                continue
            # The categorical axis: x for vertical bars; if x is all measures
            # (horizontal bars) the y dimensions act as the key instead.
            declared = {s.get("name"): s.get("type", "dimension")
                        for s in (scene.get("series") or []) if isinstance(s, dict)}
            if declared:
                key_cols = [c for c in (x_set | y_set) if declared.get(c) == "dimension"]
            else:
                key_cols = [c for c in (x_set | y_set) if isinstance(rows[0].get(c), str)]
            seen: dict[tuple, set] = {}
            for r in rows:
                if not isinstance(r, dict):
                    continue
                k = tuple(r.get(c) for c in sorted(key_cols))
                seen.setdefault(k, set()).add(tuple(r.get(c) for c in color))
            if any(len(v) > 1 for v in seen.values()):
                cname = color[0]
                issues.append(
                    f"Scene {scene.get('id')!r} frame {i + 1}: color {cname!r} is not on the x or "
                    f"y channel, so its {config.get('geometry') or 'rectangle'} marks overdraw "
                    f"each other and smaller {cname!r} values are hidden. Stack it "
                    f"(\"y\": [\"{cname}\", <measure>]) or group it (\"x\": [<dimension>, \"{cname}\"])."
                )
    return issues


def check_vizzu_series(html: str, data: dict[str, Any]) -> list[str]:
    """A Vizzu scene that draws a series its dataset has no column for (a
    typo: "valeu" for "value") shows an empty frame: axes and a legend, no
    marks (#84). On a phone that frame holds enough ink to pass for a chart,
    so it is read from the data instead, the same at every width. A scene
    with a script of its own may build its columns itself and is left alone."""
    from .schema import _vizzu_series_issues, vizzu_shape_issues
    own = set(_REGISTER.findall(html))
    datasets = data.get("datasets") if isinstance(data.get("datasets"), dict) else {}
    out: list[str] = []
    for s in data.get("scenes") or []:
        if not isinstance(s, dict):
            continue
        # No dataset, series or frames at all (#101): nothing is drawn.
        out += [f"{e} The chart is blank."
                for e in vizzu_shape_issues(s, datasets, s.get("id") in own)]
        if s.get("id") not in own:
            out += [f"{e} The chart draws an empty frame."
                    for e in _vizzu_series_issues(s, datasets)[0]]
    return out


PALETTE_SIZE = 7   # --cat-1..--cat-7 in every theme
_SCRIPT_BODY = re.compile(r"<script\b[^>]*>([\s\S]*?)</script>", re.I)
_WRAPPING_PALETTE = re.compile(r"%\s*7\s*\)\s*\+\s*1")
_RECIPE_HEADER = re.compile(r"//\s*recipe:\s*([\w-]+)")
_REGISTER = re.compile(r"""STORY\.register\(\s*["']([^"']+)["']""")


def _finite(v: Any) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


def _recipe_scene_ids(html: str) -> set[str]:
    """Scene ids drawn by a cookbook recipe (a script with a `// recipe:` header)."""
    return set(_scene_recipes(html))


def _scene_recipes(html: str) -> dict[str, str]:
    """{scene id: recipe name} for every scene a cookbook recipe draws."""
    out: dict[str, str] = {}
    for body in _SCRIPT_BODY.findall(html):
        m = _RECIPE_HEADER.search(body)
        if m:
            for sid in _REGISTER.findall(body):
                out[sid] = m.group(1)
    return out


def _current_recipe_scenes(html: str) -> set[str]:
    """Scene ids whose script is exactly the recipe this version ships, so
    advice to copy the recipe again would change nothing (#107)."""
    from .cookbook import recipe_js
    out: set[str] = set()
    for body in _SCRIPT_BODY.findall(html):
        m = _RECIPE_HEADER.search(body)
        if not m:
            continue
        for sid in _REGISTER.findall(body):
            try:
                want = recipe_js(m.group(1), sid)
                if body.replace("\r\n", "\n").strip() == want.replace("\r\n", "\n").strip():
                    out.add(sid)
            except (KeyError, ValueError, OSError):
                pass
    return out


def recopy_hint(sid: str, recipe: str | None = None) -> str:
    """The command that copies a scene's recipe again, as a vet hint. It names
    --force and the backup, because the scene file may hold the author's own
    edits and `dstory scene` will not replace those in silence (#81)."""
    return (f"`dstory scene <project> {sid} --from {recipe or '<recipe>'} --force` "
            "(your current scene file is saved to .dstory-backup/ first; carry over "
            "any edits you made to it)")


def dimmed_label_message(sid: str, label: str, ratio: float, opacity: float, large: bool,
                         count: int, recopy: str | None) -> tuple[str, bool]:
    """What the vetter says about a chart label that opacity made hard to
    read, and whether it fails the story (#90).

    It fails only in a scene a cookbook recipe draws, and only under 3:1: the
    recipes no longer dim a label, so one that is dimmed there is an old copy
    of the recipe or an edit to it, and the fix is one command or one line.
    Anywhere else it is a note, because a scene written by hand may dim a
    label on purpose (the steps it is not on).
    """
    need = 3.0 if large else 4.5
    others = count - 1
    msg = (f'scene {sid!r}: the chart label "{label}" is drawn at {round(opacity * 100)}% '
           f"opacity, so a reader sees it at {ratio:.2f}:1 against the chart background")
    if others > 0:
        msg += f", and {others} more label{'s' if others > 1 else ''} in this chart like it"
    msg += f" (text this size needs {need:g}:1, WCAG 1.4.3)."
    quieter = ("draw it at full opacity in a quieter colour, such as var(--ink-soft), "
               "in place of fading it")
    if recopy:
        msg += (" Since 0.17.0 the recipes mute only the lines and dots of the other series "
                "and leave their labels readable: copy the recipe again with " + recopy
                + ". If you faded the label yourself, " + quieter + ".")
        return msg, ratio < 3.0
    return msg + " If a reader needs the label, " + quieter + ".", False


def _recipe_categories(recipe: str, scene: dict[str, Any], rows: list) -> list[str]:
    """The categories a pre-0.15.6 recipe colored by index, in its order."""
    cfg = scene.get("config") or {}
    rows = [r for r in rows if isinstance(r, dict)]
    if recipe == "waffle":
        L, V = cfg.get("label", "label"), cfg.get("value", "value")
        return [str(r[L]) for r in rows
                if r.get(L) is not None and (_finite(r.get(V)) or 0) > 0]
    if recipe == "bump-chart":
        if cfg.get("highlight"):
            return []          # highlighted lines share --accent by design
        S, Y = cfg.get("series", "name"), cfg.get("y", "value")
        return list(dict.fromkeys(str(r[S]) for r in rows
                                  if r.get(S) is not None and _finite(r.get(Y)) is not None))
    if recipe == "beeswarm":
        G, V = cfg.get("group", "group"), cfg.get("value", "value")
        return list(dict.fromkeys(str(r[G]) for r in rows
                                  if r.get(G) is not None and _finite(r.get(V)) is not None))
    return []


def check_palette_reuse(html: str, data: dict[str, Any]) -> list[str]:
    """Cookbook scenes copied before 0.15.6 colored category i with
    --cat-(i % 7 + 1), so an 8th category silently took the 1st one's color
    (#52): in a waffle the two merge into one block. The scene file is the
    user's copy, so `dstory bundle` cannot fix it; flag it when the data has
    more categories than the palette has colors."""
    issues: list[str] = []
    scenes = {s.get("id"): s for s in data.get("scenes") or [] if isinstance(s, dict)}
    datasets = data.get("datasets") or {}
    for body in _SCRIPT_BODY.findall(html):
        if not _WRAPPING_PALETTE.search(body):
            continue
        head = _RECIPE_HEADER.search(body)
        reg = _REGISTER.search(body)
        if not head or not reg or reg.group(1) not in scenes:
            continue
        recipe, sid = head.group(1), reg.group(1)
        rows = datasets.get(scenes[sid].get("dataset")) or []
        cats = _recipe_categories(recipe, scenes[sid], rows if isinstance(rows, list) else [])
        if len(cats) <= PALETTE_SIZE:
            continue
        pairs = [f"{cats[i - PALETTE_SIZE]} and {cats[i]}" for i in range(PALETTE_SIZE, len(cats))]
        issues.append(
            f"Scene {sid!r} ({recipe}) has {len(cats)} categories but the palette has "
            f"{PALETTE_SIZE} colors, so {'; '.join(pairs[:3])}{' …' if len(pairs) > 3 else ''} "
            "share a color and a reader cannot tell them apart. Re-copy the recipe with "
            f"`dstory scene <project> {sid} --from {recipe}` (dstory 0.15.6 or later gives "
            "extra categories a grey \"Other\"), or cut the data to "
            f"{PALETTE_SIZE} categories.")
    # A theme that defines fewer palette colors than a recipe uses (#63): the
    # missing var(--cat-N) falls back to black, invisible on a dark card.
    defined = {int(n) for n in re.findall(r"--cat-(\d+)\s*:", html)}
    size = 0
    while size + 1 in defined:
        size += 1
    if defined and size < PALETTE_SIZE:
        for body in _SCRIPT_BODY.findall(html):
            head, reg = _RECIPE_HEADER.search(body), _REGISTER.search(body)
            if not head or not reg or reg.group(1) not in scenes:
                continue
            recipe, sid = head.group(1), reg.group(1)
            rows = datasets.get(scenes[sid].get("dataset")) or []
            cats = _recipe_categories(recipe, scenes[sid], rows if isinstance(rows, list) else [])
            colored = cats[:PALETTE_SIZE]
            if len(colored) <= size:
                continue
            lost = colored[size:]
            issues.append(
                f"Scene {sid!r} ({recipe}) colors {len(colored)} categories, but the theme "
                f"defines only {size} palette colors (--cat-1..--cat-{size}), so "
                f"{', '.join(map(str, lost[:4]))}{' …' if len(lost) > 4 else ''} "
                f"{'is' if len(lost) == 1 else 'are'} drawn black. List {PALETTE_SIZE} colors "
                "in the brand's [colors.categorical] palette and regenerate theme.css "
                "(`dstory init --theme <brand.toml>`), or add --cat-"
                f"{size + 1}..--cat-{PALETTE_SIZE} to theme.css.")
    return issues


def _plural_scenes(ids: list[str]) -> str:
    """'scene-trend', 'scene-trend and scene-shift', '3 scenes (a, b and c)'."""
    if len(ids) == 1:
        return f"scene {ids[0]}"
    named = ", ".join(ids[:-1]) + f" and {ids[-1]}" if len(ids) <= 4 else \
        ", ".join(ids[:3]) + f" and {len(ids) - 3} more"
    return f"{len(ids)} scenes ({named})"


def check_editorial(html: str, data: dict[str, Any]) -> Dimension:
    r = Dimension("Editorial integrity")
    # Scan the static HTML and the text the runtime renders from data.json.
    # Not json.dumps(data): that would block a story over text no reader sees
    # (a hidden headline, a claim note, an id).
    sources = [
        _strip_html_for_prose(html),
        _visible_text(data),
    ]
    low = "\n".join(sources).lower()
    for phrase in SLOP_PHRASES:
        if phrase.lower() in low:
            r.fail(f"Slop / placeholder phrase found: {phrase!r}")
    _check_placeholders(r, data)

    meta = data.get("meta", {})
    if not meta.get("title"):
        r.fail("data.json meta.title is empty.")
    if not meta.get("published"):
        r.note("data.json meta.published is empty — add a publish date.")
    # Only demand a source_line when the scene actually references data. A
    # `simple` scene with no `dataset` is just typography or commentary; bleed
    # and custom scenes are chrome-free by design.
    unsourced = [str(s.get("id", "?")) for s in data.get("scenes", [])
                 if s.get("kind", "") not in ("bleed", "custom")
                 and (s.get("dataset") or s.get("frames")) and not s.get("source_line")]
    no_sources = not meta.get("sources")
    if no_sources:
        # One cause, one note: a story that names no source has no source
        # lines either, and a scene-by-scene list of them is noise.
        r.note("data.json meta.sources is empty — add at least one source citation, e.g. "
               '"sources": [{"name": "IEA World Energy Outlook 2024", "url": "https://..."}] '
               "(a plain string works too)."
               + (f" No source_line under {_plural_scenes(unsourced)} either. "
                  '`dstory draft --source "..."` (draft(source=...)) writes both.'
                  if unsourced else ""))

    for s in data.get("scenes", []):
        if s.get("kind", "") in ("bleed", "custom"):
            continue
        if not no_sources and str(s.get("id", "?")) in unsourced:
            r.note(f"Scene {s.get('id', '?')} has no source_line — add one for stories with data.")
        h = s.get("headline", "") if _scene_text_shown(s) else ""
        if re.search(r"\b(analysis|overview|summary|breakdown)\b\s*$", h, re.I):
            r.note(f"Scene {s.get('id', '?')} headline {h!r} reads as a topic, not an insight.")

    # Readability vs. declared audience (English prose only).
    audience = meta.get("audience", "general-public")
    lang = (meta.get("lang") or "en").lower()
    floor = READING_EASE_FLOORS.get(audience)
    if floor is not None and lang.startswith("en"):
        score = flesch_reading_ease(_story_prose(data))
        if score is not None and score < floor:
            r.note(
                f"Readability: Flesch reading ease is {score:.0f}, below the ~{floor:.0f} "
                f"target for audience '{audience}'. Consider shorter sentences and plainer words."
            )

    return r


# A library (<script>) or the theme's fonts (<style>, base64 that can spell
# "3d" or "webgl" by chance) inlined by `bundle --vendor`.
_VENDORED_SCRIPT = re.compile(r"<(script|style)\b[^>]*\bdata-vendored=[^>]*>.*?</\1>", re.I | re.S)


def _strip_vendored(html: str) -> str:
    """Drop third-party blocks inlined by `dstory bundle --vendor`: library
    scripts and the web fonts' stylesheet."""
    return _VENDORED_SCRIPT.sub("", html)


def _check_injection(r: "Dimension", html: str, data: dict[str, Any]) -> None:
    """Story data must not become markup or script in the reader's browser
    (#44): a meta.lang or extra_css that breaks out of its tag, a javascript:
    source link, or any element smuggled in before <head>."""
    from .bundle import safe_url
    meta = data.get("meta") or {}
    lang = meta.get("lang")
    if isinstance(lang, str) and re.search(r"[<>\"'&]", lang):
        r.fail(f"meta.lang {lang[:60]!r} contains markup; a language tag is letters, digits "
               "and hyphens (e.g. 'en', 'pt-BR'). Fix it in data.json.")
    css = data.get("extra_css")
    if isinstance(css, str) and re.search(r"</style", css, re.I):
        r.fail("extra_css contains \"</style\", which would end its style block and run the "
               "rest as HTML. Remove it from data.json.")
    for i, src in enumerate(_sources(meta)):
        url = src.get("url") if isinstance(src, dict) else None
        if isinstance(url, str) and url.strip() and not safe_url(url):
            r.fail(f"meta.sources[{i}].url {url[:60]!r} is not an http(s) or mailto link. "
                   "Readers must not be sent to a javascript: or data: URL.")
    # A bundled file that is not a picture (#47): `dstory bundle` before
    # 0.15.2 inlined whatever local file hero_image or an <img> named.
    hero = meta.get("hero_image")
    if (isinstance(hero, str) and re.match(r"\s*data:", hero, re.I)
            and not re.match(r"\s*data:image/", hero, re.I)):
        kind = re.split(r"[;,]", hero.strip(), maxsplit=1)[0]
        r.fail(f"meta.hero_image is a {kind[:40]!r} URI, not an image: the bundle carries a "
               "file that is not a picture. Check which file hero_image names, then re-bundle.")
    for kind in re.findall(r"<img\b[^>]*\bsrc=[\"']\s*(data:[^;,\"']*)", html, re.I):
        if not kind.lower().startswith("data:image/"):
            r.fail(f"An <img> carries a {kind[:40]!r} URI, not an image. Check which file "
                   "index.html points it at, then re-bundle.")
            break
    m = re.search(r"<html\b[^>]*>", html, re.I)
    h = re.search(r"<head\b", html, re.I)
    if m and h and h.start() > m.end():
        between = re.sub(r"<!--[\s\S]*?-->", "", html[m.end():h.start()]).strip()
        if between:
            r.fail(f"Markup before <head>: {between[:80]!r}. Something in the story data "
                   "broke out of the <html> tag (check meta.lang). Do not deliver this file.")


def check_figures(html: str, data: dict[str, Any],
                  project: Optional[Path] = None) -> tuple[list[str], list[str]]:
    """(issues, notes) for the story's figure scenes (#77).

    A scene with a figure in data.json must have its picture in story.html,
    and that picture must be the file in the project now: a figure redrawn
    after the bundle was made is a chart nobody vetted. `project` is the
    folder data.json sits in; without the figure files there, only the first
    check runs. A matplotlib SVG whose text was saved as outlines gets a note."""
    from .figure import bundled_figures, figure_scenes, file_digest, iter_figure_paths
    issues: list[str] = []
    notes: list[str] = []
    scenes = figure_scenes(data)
    if not scenes:
        return issues, notes
    shipped = bundled_figures(html)
    for s in scenes:
        sid = str(s.get("id", "?"))
        got = shipped.get(sid)
        if got is None:
            issues.append(f"Scene {sid!r} has a figure in data.json, but story.html carries no "
                          "picture for it, so the scene is blank. Re-run `dstory bundle` "
                          "(with dstory 0.17 or later).")
            continue
        paths = [rel for _, rel in iter_figure_paths(s)]
        files = [Path(project) / rel for rel in paths] if project is not None else []
        if files and all(p.is_file() for p in files):
            now = [file_digest(p) for p in files]
            if now != got["sha"]:
                changed = next((rel for rel, a, b in zip(paths, now, got["sha"] + [""] * len(now))
                                if a != b), paths[0])
                issues.append(f"Scene {sid!r}: the figure in story.html is not the one in "
                              f"{changed}. The file changed after the story was bundled, so "
                              "what readers see is not what you drew last. Re-run "
                              "`dstory bundle`.")
        if got["text_as_shapes"]:
            notes.append(f"Scene {sid!r}: the figure's text is drawn as shapes, not text, so "
                         "readers cannot search or select it, it keeps its own font, and no "
                         "check can read it. Save the figure with its text kept: "
                         "plt.rcParams[\"svg.fonttype\"] = \"none\" (build() does this when "
                         "you pass the figure itself).")
    return issues, notes


_FIGURE_TEMPLATE_RE = re.compile(
    r'<template data-dstory-figure="(?P<id>[^"]*)" data-sha="[^"]*"[^>]*>(?P<body>.*?)</template>',
    re.S)
_ID_SELECTORS = re.compile(r"^\s*#[A-Za-z_][\w-]*\s*(?:,\s*#[A-Za-z_][\w-]*\s*)*$")


def _focus_selectors(v: Any) -> list[str]:
    if isinstance(v, str):
        return [v]
    if isinstance(v, list) and not (len(v) == 4 and all(isinstance(x, (int, float)) for x in v)):
        return [x for x in v if isinstance(x, str)]
    return []


def check_focus(html: str, data: dict[str, Any]) -> list[str]:
    """Issues with focus scenes (#79) that need no browser: a step that the
    schema refuses, and a part named by id ("#coal") that the figure in
    story.html does not have, in its drawing for wide screens or for phones.
    Such a step leaves the camera where it was, under text about something
    else. Other selectors are checked in the browser."""
    import difflib
    from html import unescape

    from .schema import Scene, focus_issues
    issues: list[str] = []
    bodies = {unescape(m.group("id")): m.group("body") for m in _FIGURE_TEMPLATE_RE.finditer(html)}
    for s in data.get("scenes") or []:
        if not isinstance(s, dict) or s.get("kind") != "focus":
            continue
        sid = str(s.get("id", "?"))
        try:
            issues.extend(focus_issues(Scene.model_validate(s), own_renderer=True))
        except Exception:
            pass                                   # the schema check names it
        body = bodies.get(sid)
        if body is None:
            continue                               # check_figures: no picture at all
        roots = [r for r in re.findall(r'<svg\b[^>]*?\bid="([^"]+)"', body)
                 if r in (f"fig-{sid}", f"fig-{sid}-wide", f"fig-{sid}-narrow")]
        if not roots:
            continue
        ids = set(re.findall(r'\bid="([^"]+)"', body))
        own = sorted({i[len(r) + 1:] for r in roots for i in ids if i.startswith(r + "-")})
        for n, st in enumerate(s.get("steps") or [], 1):
            if not isinstance(st, dict):
                continue
            for key in ("zoom_to", "highlight"):
                for sel in _focus_selectors(st.get(key)):
                    if not _ID_SELECTORS.match(sel):
                        continue
                    for name in re.findall(r"#([A-Za-z_][\w-]*)", sel):
                        missing = [r for r in roots if f"{r}-{name}" not in ids]
                        if not missing:
                            continue
                        where = f"Scene {sid!r} step {n} {key} names '#{name}'"
                        if len(missing) == len(roots):
                            near = difflib.get_close_matches(name, own, n=1, cutoff=0.6)
                            issues.append(
                                f"{where}, and the figure has no part with that id, so "
                                + ("the camera does not move there." if key == "zoom_to"
                                   else "nothing is highlighted.")
                                + (f" Did you mean '#{near[0]}'?" if near else
                                   " Give the part that id when you draw it (in matplotlib, "
                                   "gid=\"" + name + "\").")
                                + (" Re-run `dstory bundle` if the figure has it now."))
                        else:
                            drawing = "phones" if missing[0].endswith("-narrow") else "wide screens"
                            issues.append(f"{where}: the drawing for {drawing} has no part with "
                                          "that id, so on those screens the step shows "
                                          "something else. Give it the same id in both drawings.")
    return issues


def check_static_a11y(html: str, data: dict[str, Any]) -> Dimension:
    r = Dimension("Accessibility & ethics (static)")
    texts = list(_strings(data))
    for pat, label in PII_PATTERNS:
        hit = next(((where, m.group(0)) for where, text in texts
                    for m in [pat.search(text)] if m), None)
        if hit:
            r.fail(f"data.json contains a {label} ({hit[1]!r} at {hit[0]}); "
                   "verify this isn't sensitive PII.")

    # Library code inlined by `bundle --vendor` (d3 defines both axisLeft and
    # axisRight, for one) must not trip the author-code heuristics below.
    author = _strip_vendored(html)
    if re.search(r"\baxisRight\b", author) and re.search(r"\baxisLeft\b", author):
        r.note("Markup references both axisLeft and axisRight — dual y-axes are usually a mistake.")
    if re.search(r"\b(three\.js|webgl|3d|rotation: ?'\w*z')", author, re.I):
        r.note("3D / WebGL content detected — make sure no chart uses 3D for value encoding.")

    _check_injection(r, html, data)

    if not re.search(r"<html\b[^>]*\blang=", html):
        r.note("<html> has no lang attribute — set meta.lang so screen readers pick the right voice.")

    # Chart-bearing scenes should carry an alt text (scene.alt → aria-label).
    # The data panel's table is the other way in; with neither, a screen-reader
    # user gets nothing at all, so that fails.
    # "Table present" is decided by what shipped, not by data.json alone: a
    # bundle made with --no-a11y-extras carries a marker and no panel runtime.
    # (A bundle from a dstory older than 0.11 has neither; it keeps the old
    # note rather than starting to fail.)
    meta_a11y = (data.get("meta") or {}).get("a11y") or {}
    panel_shipped = not re.search(r'<meta\s+name="dstory:a11y-extras"\s+content="off"', html)
    from .figure import figure_spec
    for s in data.get("scenes", []):
        has_figure = bool(figure_spec(s.get("figure")))
        references_data = bool(s.get("dataset")) or bool(s.get("frames")) or has_figure
        if not references_data or s.get("alt"):
            continue
        if has_figure and s.get("kind") == "bleed":
            continue      # the dimmed picture behind a bleed headline is decoration
        if has_figure and not s.get("dataset"):
            # A figure with no dataset has no data table to fall back on (#77).
            r.fail(f"Scene {s.get('id', '?')} shows a figure but has no 'alt' text, so "
                   "screen-reader users get nothing. Add scene.alt: one sentence saying what "
                   "the figure shows and what to take from it.")
            continue
        scene_a11y = s.get("a11y") or {}
        table = scene_a11y.get("table", meta_a11y.get("table"))
        if s.get("dataset") and (table is False or not panel_shipped):
            why = ("its data table is turned off (a11y.table: false)" if table is False else
                   "the bundle ships no data table (built with --no-a11y-extras / "
                   "a11y_extras=False)")
            r.fail(f"Scene {s.get('id', '?')} has no 'alt' text and {why}, so screen-reader "
                   "users get nothing. Add scene.alt or turn the table back on.")
        else:
            r.note(f"Scene {s.get('id', '?')} has a chart but no 'alt' text — "
                   "screen-reader users get a silent <div>. Add scene.alt.")
            if s.get("dataset") and "__DSTORY_DATA_PANEL__" not in html and table is not False:
                r.note(f"Scene {s.get('id', '?')}: this bundle predates the data panel; "
                       "re-bundle to give it an accessible data table.")
    return r


# ---------- browser-driven checks ----------

BROWSER_AUDIT_JS = r"""
(() => {
  // The page template has <section>s of its own (the title block, Sources &
  // Methodology), so only a story's scenes count here (#130).
  const sceneEls = Array.from(document.querySelectorAll('[data-scene], .scene, .step'));
  const sampleSelectors = ['p', 'h1', 'h2', '.commentary'];
  const colorSamples = [];
  for (const sel of sampleSelectors) {
    const el = document.querySelector(sel);
    if (!el) continue;
    const cs = getComputedStyle(el);
    const bg = (() => {
      let n = el;
      while (n && n !== document.body) {
        const c = getComputedStyle(n).backgroundColor;
        if (c && c !== 'rgba(0, 0, 0, 0)' && c !== 'transparent') return c;
        n = n.parentElement;
      }
      return getComputedStyle(document.body).backgroundColor;
    })();
    colorSamples.push({ selector: sel, color: cs.color, background: bg, fontSize: cs.fontSize });
  }
  return {
    sceneCount: sceneEls.length,
    svgCount: document.querySelectorAll('svg').length,
    canvasCount: document.querySelectorAll('canvas').length,
    colorSamples,
    imgsWithoutAlt: Array.from(document.querySelectorAll('img'))
      .filter(i => (!i.alt || !i.alt.trim()) && i.getAttribute('role') !== 'presentation').length,
    mountsWithoutAria: Array.from(document.querySelectorAll('[data-mount]'))
      .filter(m => !m.getAttribute('aria-label')).length,
  };
})()
"""

# Scenes that carry data (a dataset or Vizzu frames) must paint something in
# their chart mount. Returns the ids of scenes whose mount is still empty:
# no svg with marks, no sized canvas, no image, and no HTML chart either.
PAINT_AUDIT_JS = r"""
(() => {
  const data = window.__STORY_DATA__;
  if (!data || !Array.isArray(data.scenes)) return [];
  const marks = 'path, rect, circle, line, polyline, polygon, ellipse, text, image, use';
  // A canvas counts only if it holds ink: more than 1% of its pixels differ
  // from its dominant (background) colour. A blank Vizzu canvas carries only
  // a tiny watermark, which stays well under that.
  const canvasInked = (c) => {
    if (!(c.width > 0 && c.height > 0)) return false;
    try {
      const W = 120, H = Math.max(1, Math.round(120 * c.height / c.width));
      const o = document.createElement('canvas'); o.width = W; o.height = H;
      const ctx = o.getContext('2d');
      ctx.drawImage(c, 0, 0, W, H);
      const px = ctx.getImageData(0, 0, W, H).data;
      const counts = new Map();
      const keys = new Array(W * H);
      for (let i = 0, j = 0; i < px.length; i += 4, j++) {
        const k = (px[i] >> 4) << 12 | (px[i + 1] >> 4) << 8 | (px[i + 2] >> 4) << 4 | (px[i + 3] >> 4);
        keys[j] = k; counts.set(k, (counts.get(k) || 0) + 1);
      }
      let bg = 0, best = -1;
      for (const [k, n] of counts) if (n > best) { best = n; bg = k; }
      return (keys.length - best) / keys.length > 0.01;
    } catch (e) {
      return true;  // unreadable (tainted / WebGL): can't tell, don't fail it
    }
  };
  const unpainted = [];
  for (const s of data.scenes) {
    if (!s || !s.id) continue;
    // A figure scene (#77) has a chart too, with or without a dataset.
    const hasData = !!s.dataset || (Array.isArray(s.frames) && s.frames.length > 0) || !!s.figure;
    if (!hasData) continue;
    const mount = document.querySelector(`[data-mount="${CSS.escape(s.id)}"]`);
    if (!mount) { unpainted.push(s.id); continue; }
    const svgs = Array.from(mount.querySelectorAll('svg'));
    const svgPainted = svgs.some(svg => svg.querySelector(marks));
    const canvases = Array.from(mount.querySelectorAll('canvas'));
    const canvasPainted = canvases.some(canvasInked);
    // An image counts once it has loaded: a broken one draws nothing.
    const imgPainted = Array.from(mount.querySelectorAll('img'))
      .some(i => !i.complete || i.naturalWidth > 0);
    // An HTML-only chart (no svg or canvas) counts if it built any elements.
    // Mounts start empty (for kind:"custom" the mount is the bare section).
    const htmlPainted = svgs.length === 0 && canvases.length === 0 && mount.children.length > 0;
    if (!(svgPainted || canvasPainted || imgPainted || htmlPainted)) unpainted.push(s.id);
  }
  return unpainted;
})()
"""

# A chart card (.scene__graphic) whose SVG extends past its bottom edge: the
# chart then sits on the source line, under the slide controls, or off-screen.
OVERFLOW_AUDIT_JS = r"""
(() => {
  const out = [];
  for (const g of document.querySelectorAll('.scene__graphic[data-mount]')) {
    const box = g.getBoundingClientRect();
    if (box.height === 0) continue;
    for (const svg of g.querySelectorAll(':scope > svg')) {
      const r = svg.getBoundingClientRect();
      if (r.height > 0 && r.bottom > box.bottom + 2) { out.push(g.getAttribute('data-mount')); break; }
    }
  }
  return out;
})()
"""

# A chart drawn at a fixed pixel width runs off a phone (#112): a 900 px D3
# chart at 390 px shows Jan to Mar and hides the bar the headline is about.
# In scroll mode the page scrolls sideways; on a slide, the slide's frame cuts
# it. Nothing else saw it, because the label checks measure against the
# chart's own SVG. Flags an outer chart element (svg, canvas, img, video,
# iframe, table) in a scene that runs past what a reader can see: the screen's
# right edge, or the edge of a box that clips it. A box inside the scene that
# scrolls sideways (an author's overflow-x: auto) is a choice, and so is a focus camera's
# zoom or a bleed or hero background; those are left alone. Returns
# [[scene id, tag, width px, px hidden, "page" | "frame"], ...], one per scene.
WIDE_AUDIT_JS = r"""
(() => {
  const vw = document.documentElement.clientWidth, out = [], seen = new Set();
  for (const m of document.querySelectorAll('[data-mount]')) {
    const sid = m.getAttribute('data-mount');
    if (seen.has(sid) || m.closest('.scene--focus, .scene--bleed, .hero')) continue;
    let worst = null;
    for (const el of m.querySelectorAll('svg, canvas, img, video, iframe, table')) {
      if (el.ownerSVGElement) continue;
      const r = el.getBoundingClientRect();
      if (!(r.width > 0 && r.height > 0)) continue;
      let edge = vw, by = 'page', chosen = false;
      for (let p = el.parentElement; p && p !== document.body && p !== document.documentElement; p = p.parentElement) {
        const ox = getComputedStyle(p).overflowX;
        // The author's own box that scrolls sideways is a choice; a slide
        // that scrolls is not something a reader does sideways.
        if ((ox === 'auto' || ox === 'scroll') && p !== m && m.contains(p)) { chosen = true; break; }
        if (ox !== 'visible') {
          const right = p.getBoundingClientRect().right;
          if (right < edge) { edge = right; by = 'frame'; }
        }
      }
      if (chosen || r.left >= edge || r.right <= edge + 2) continue;
      const hidden = Math.round(r.right - edge);
      if (!worst || hidden > worst[3]) worst = [sid, el.tagName.toLowerCase(), Math.round(r.width), hidden, by];
    }
    if (worst) { out.push(worst); seen.add(sid); }
  }
  return out;
})()
"""

# Painting is not drawing the data: a line whose y axis was pinned at zero
# ran off the bottom of its SVG, so the negative values the headline was
# about were never seen (#55). A data mark (line, area, bar, dot, a direct
# label) that reaches well outside its own SVG is cut off. Axis ticks are
# left out. Returns [[scene id, what, px outside], ...].
OFFCHART_AUDIT_JS = r"""
(() => {
  const out = [], seen = new Set();
  const MARKS = 'path, line, polyline, polygon, rect, circle, ellipse, text';
  for (const g of document.querySelectorAll('[data-mount]')) {
    const sid = g.getAttribute('data-mount');
    for (const svg of g.querySelectorAll('svg')) {
      if (svg.parentElement.closest('svg')) continue;
      const b = svg.getBoundingClientRect();
      if (b.width < 40 || b.height < 40) continue;
      const tol = Math.max(6, 0.04 * b.height);
      let worst = 0, what = '', side = '';
      for (const m of svg.querySelectorAll(MARKS)) {
        if (m.closest('.tick, .domain, defs, clipPath, mask, marker, pattern, symbol')) continue;
        if (m.closest('[clip-path]')) continue;
        const cs = getComputedStyle(m);
        if (cs.display === 'none' || cs.visibility === 'hidden') continue;
        if (m.tagName.toLowerCase() === 'text' && !(m.textContent || '').trim()) continue;
        const r = m.getBoundingClientRect();
        if (r.width === 0 && r.height === 0) continue;
        const sides = [['above', b.top - r.top], ['below', r.bottom - b.bottom],
                       ['left of', b.left - r.left], ['right of', r.right - b.right]];
        const [where, off] = sides.reduce((a, c) => c[1] > a[1] ? c : a);
        if (off > tol && off > worst) {
          worst = off;
          side = where;
          const tag = m.tagName.toLowerCase();
          what = tag === 'text' ? `the label "${(m.textContent || '').trim().slice(0, 24)}"`
               : tag === 'path' ? 'a line or area' : `a ${tag}`;
        }
      }
      if (worst && !seen.has(sid)) { seen.add(sid); out.push([sid, what, Math.round(worst), side]); }
    }
  }
  return out;
})()
"""

# Two labels printed over each other read as neither ("Dayt10n", #61). For
# each chart, any two visible text labels (axis ticks aside) whose boxes
# overlap by more than half the shorter one's height and 3 px across.
# Returns [[scene id, label a, label b], ...], the first collision per chart.
TEXT_OVERLAP_AUDIT_JS = r"""
(() => {
  const out = [];
  for (const g of document.querySelectorAll('[data-mount]')) {
    const sid = g.getAttribute('data-mount');
    const boxes = [];
    for (const t of g.querySelectorAll('svg text')) {
      if (t.closest('.tick, defs, title')) continue;
      const txt = (t.textContent || '').trim();
      if (!txt) continue;
      let o = 1;
      for (let e = t; e && e !== g; e = e.parentElement) {
        const cs = getComputedStyle(e);
        if (cs.display === 'none' || cs.visibility === 'hidden') { o = 0; break; }
        o *= +cs.opacity;
      }
      if (o < 0.3) continue;
      const r = t.getBoundingClientRect();
      if (r.width < 1 || r.height < 1) continue;
      boxes.push([r, txt]);
      if (boxes.length > 400) break;
    }
    hit: for (let i = 0; i < boxes.length; i++) {
      const [a, ta] = boxes[i];
      for (let j = i + 1; j < boxes.length; j++) {
        const [b, tb] = boxes[j];
        const ox = Math.min(a.right, b.right) - Math.max(a.left, b.left);
        const oy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
        if (ox > 3 && oy > 0.5 * Math.min(a.height, b.height)) {
          out.push([sid, ta.slice(0, 30), tb.slice(0, 30)]);
          break hit;
        }
      }
    }
  }
  return out;
})()
"""

# d3's "s" format writes 0.22 as "220m" (milli), which readers take for
# millions; line-reveal defaulted to it until 0.15.12 (#66). Returns
# [[scene id, text], ...], the first such number per scene.
SI_SMALL_AUDIT_JS = r"""
(() => {
  const out = [];
  const re = /^[−-]?\d+(\.\d+)?[mµμunp]$/;
  for (const g of document.querySelectorAll('[data-mount]')) {
    for (const t of g.querySelectorAll('svg text')) {
      const txt = [...t.childNodes].filter(n => n.nodeType === 3).map(n => n.data).join('').trim();
      if (re.test(txt)) { out.push([g.getAttribute('data-mount'), txt]); break; }
    }
  }
  return out;
})()
"""

# Chart text as the reader sees it: its font size times the scale the SVG is
# drawn at (#68). A recipe that drew into a fixed 720-wide viewBox printed
# its 11 px labels at 4 px on a phone. Returns [[scene id, px, text], ...]:
# the smallest visible text in each scene, when it is below `floor` px.
TEXT_SIZE_FLOOR_PX = 8.0
TEXT_SIZE_AUDIT_JS = r"""
(floor) => {
  const out = [];
  for (const g of document.querySelectorAll('[data-mount]')) {
    let worst = null;
    for (const t of g.querySelectorAll('svg text')) {
      const txt = [...t.childNodes].filter(n => n.nodeType === 3).map(n => n.data).join('').trim();
      if (!txt) continue;
      const r = t.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) continue;
      const cs = getComputedStyle(t);
      if (cs.display === 'none' || cs.visibility === 'hidden') continue;
      const m = t.getScreenCTM();
      if (!m) continue;
      const px = parseFloat(cs.fontSize) * Math.sqrt(Math.abs(m.a * m.d - m.b * m.c));
      if (!(px > 0)) continue;
      if (!worst || px < worst[0]) worst = [px, txt];
    }
    if (worst && worst[0] < floor)
      out.push([g.getAttribute('data-mount'), Math.round(worst[0] * 10) / 10, worst[1]]);
  }
  return out;
}
"""

# An axis whose neighbouring ticks print the same text ("2024", "2024")
# says nothing about where its ticks are: a format coarser than the ticks,
# as dot-timeline's "%Y" over a single year was (#69). Ticks are grouped by
# axis, so small multiples repeating one axis per panel are fine.
# Returns [[scene id, text, count], ...], one per scene.
REPEATED_TICKS_AUDIT_JS = r"""
(() => {
  const out = [];
  for (const g of document.querySelectorAll('[data-mount]')) {
    const axes = new Set([...g.querySelectorAll('svg .tick')].map(t => t.parentNode));
    let hit = null;
    for (const axis of axes) {
      const texts = [...axis.children].filter(c => c.classList && c.classList.contains('tick'))
        .map(t => (t.querySelector('text')?.textContent || '').trim()).filter(Boolean);
      // Neighbours only: a time axis may print "April" once a year.
      for (let i = 1; i < texts.length && !hit; i++) {
        if (texts[i] !== texts[i - 1]) continue;
        let n = 2;
        while (i + n - 1 < texts.length && texts[i + n - 1] === texts[i]) n++;
        hit = [texts[i], n];
      }
      if (hit) break;
    }
    if (hit) out.push([g.getAttribute('data-mount'), hit[0], hit[1]]);
  }
  return out;
})()
"""

# A label ending in "…" with its full text in a <title> was shortened to
# fit. 0.15.10 recipes shortened the longest label even when the whole one
# fit (#64). This draws each full label beside the shortened one and reports
# it when it would stay inside the chart and clear of every other label.
# Returns [[scene id, shown, full], ...], one per scene.
SHORTENED_AUDIT_JS = r"""
(() => {
  const out = [];
  // A name "fits" when, with every label on the chart written out whole, it
  // would clear the others by the gap the recipes keep between two labels
  // (6 units, about a character) and stay inside the drawing. The slack on
  // top of that is the difference between a recipe's width estimate and the
  // measured width. This used to ask only that the name not overlap the
  // labels as drawn, so a label a current recipe cut to keep its gap was
  // reported, with advice to copy the recipe again (#93). The edge is 7
  // units: the recipes keep 4 to 6 from it, and measure with the advance
  // width where this reads the glyph box, so at 3 a name cut by a unit at the
  // edge of the room the recipe gives it was reported as fitting (#107).
  const GAP = 8, EDGE = 7;
  const cut = el => {
    const title = el.querySelector(':scope > title');
    const shown = [...el.childNodes].filter(n => n.nodeType === 3).map(n => n.data).join('');
    return title && shown.includes('…') ? { full: title.textContent, shown } : null;
  };
  // Where a label would be drawn with its whole name.
  const whole = (el, name) => {
    const probe = el.cloneNode(false);
    probe.textContent = name;
    probe.setAttribute('visibility', 'hidden');
    el.parentNode.insertBefore(probe, el.nextSibling);
    const r = probe.getBoundingClientRect();
    probe.remove();
    return r;
  };
  for (const g of document.querySelectorAll('[data-mount]')) {
    const sid = g.getAttribute('data-mount');
    for (const t of g.querySelectorAll('svg text')) {
      const c = cut(t);
      if (!c) continue;
      const svg = t.ownerSVGElement;
      // The drawing area is the viewBox, not the element box: a letterboxed
      // SVG (slides) is wider than what it draws.
      let box = svg.getBoundingClientRect();
      const vb = svg.viewBox && svg.viewBox.baseVal, m = svg.getScreenCTM();
      if (vb && vb.width && m) {
        const p0 = new DOMPoint(vb.x, vb.y).matrixTransform(m);
        const p1 = new DOMPoint(vb.x + vb.width, vb.y + vb.height).matrixTransform(m);
        box = { left: Math.min(p0.x, p1.x), right: Math.max(p0.x, p1.x) };
      }
      const r0 = t.getBoundingClientRect();
      if (r0.width < 1) continue;
      // The recipes lay out in the drawing's own units; a drawing shown
      // larger or smaller than its viewBox scales the gap with it.
      const k = m ? Math.hypot(m.a, m.b) || 1 : 1;
      const r = whole(t, c.full);
      if (r.left < box.left + EDGE * k || r.right > box.right - EDGE * k) continue;
      let clear = true;
      for (const o of svg.querySelectorAll('text')) {
        if (o === t || o.closest('defs')) continue;
        if (o.getBoundingClientRect().width < 1) continue;
        const oc = cut(o);
        const b = oc ? whole(o, oc.full) : o.getBoundingClientRect();
        const ox = Math.min(r.right, b.right) - Math.max(r.left, b.left);
        const oy = Math.min(r.bottom, b.bottom) - Math.max(r.top, b.top);
        if (ox > -GAP * k && oy > 0.5 * Math.min(r.height, b.height)) { clear = false; break; }
      }
      if (clear) { out.push([sid, c.shown.trim().slice(0, 40), c.full.slice(0, 60)]); break; }
    }
  }
  return out;
})()
"""

# The HTML contrast sample never looked inside a chart, so a theme that drew
# lines and labels #FFFF00 on a white card passed (#56). This reads every
# stroked line in a chart against the nearest opaque background behind the
# chart, and every SVG text against what is painted under it: the bar or
# circle it is drawn on, or that background (#95). Marks drawn in --ink-faint
# or --rule are de-emphasised context on purpose and are skipped, as are marks
# faded below half opacity. Returns [[scene id, "text"|"line", label, ratio,
# large, the shape under the text or ""], ...], the worst of each kind per
# scene.
_SVG_COLOUR_JS = r"""
  const cv = document.createElement('canvas'); cv.width = cv.height = 1;
  const cx = cv.getContext('2d', { willReadFrequently: true });
  const rgba = s => {
    if (!s || s === 'none' || s.startsWith('url(')) return null;
    cx.clearRect(0, 0, 1, 1); cx.fillStyle = '#000'; cx.fillStyle = s;
    cx.fillRect(0, 0, 1, 1);
    const d = cx.getImageData(0, 0, 1, 1).data;
    return [d[0], d[1], d[2], d[3] / 255];
  };
  const lum = c => {
    const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]);
  };
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const root = getComputedStyle(document.documentElement);
  const skip = ['--ink-faint', '--rule'].map(v => rgba(root.getPropertyValue(v).trim()))
    .filter(Boolean).map(c => c.slice(0, 3).join(','));
  const bgOf = el => {
    for (let e = el; e && e.nodeType === 1; e = e.parentElement) {
      const c = rgba(getComputedStyle(e).backgroundColor);
      if (c && c[3] > 0.99) return c;
    }
    return [255, 255, 255, 1];
  };
  const opacity = (el, stop) => {
    let o = 1;
    for (let e = el; e && e !== stop.parentElement; e = e.parentElement) o *= +getComputedStyle(e).opacity;
    return o;
  };
  // A picture that paints its own background (a figure kept as drawn, #77)
  // is read against that, not against the page: the first shape that covers
  // the whole SVG with an opaque fill.
  const ownBg = svg => {
    const box = svg.getBoundingClientRect();
    if (!(box.width > 0 && box.height > 0)) return null;
    let n = 0;
    for (const m of svg.querySelectorAll('rect, path, polygon')) {
      if (m.closest('defs, clipPath, mask, marker, pattern, symbol')) continue;
      if (++n > 3) break;
      const r = m.getBoundingClientRect();
      if (r.width < box.width * 0.98 || r.height < box.height * 0.98) continue;
      const cs = getComputedStyle(m), c = rgba(cs.fill);
      if (c && c[3] > 0.99 && +cs.fillOpacity > 0.99 && opacity(m, svg) > 0.99) return c;
    }
    return null;
  };
"""

SVG_CONTRAST_AUDIT_JS = "(() => {" + _SVG_COLOUR_JS + r"""
  // The colour of a fill: a gradient counts as the average of its stops, and
  // a pattern as nothing painted.
  const paint = (svg, fill) => {
    const m = /^url\(["']?#([^"')]+)["']?\)/.exec(fill || '');
    if (!m) return rgba(fill);
    let g = svg.querySelector('#' + CSS.escape(m[1]));
    for (let i = 0; g && i < 4 && !g.querySelector('stop'); i++) {
      const href = g.getAttribute('href') || g.getAttribute('xlink:href') || '';
      g = href[0] === '#' ? svg.querySelector('#' + CSS.escape(href.slice(1))) : null;
    }
    const stops = g ? [...g.querySelectorAll('stop')].map(s => {
      const cs = getComputedStyle(s), c = rgba(cs.stopColor);
      return c && [c[0], c[1], c[2], c[3] * +cs.stopOpacity];
    }).filter(Boolean) : [];
    if (!stops.length) return null;
    return [0, 1, 2, 3].map(i => stops.reduce((n, c) => n + c[i], 0) / stops.length);
  };
  // The filled shapes of a drawing, in the order they are painted.
  const shapesOf = svg => {
    const found = [];
    for (const el of svg.querySelectorAll('rect, circle, ellipse, path, polygon')) {
      if (el.closest('defs, clipPath, mask, marker, pattern, symbol')) continue;
      const cs = getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden') continue;
      const c = paint(svg, cs.fill), a = c ? c[3] * +cs.fillOpacity * opacity(el, svg) : 0;
      const box = el.getBoundingClientRect(), ctm = el.getScreenCTM();
      if (a < 0.02 || !ctm || !(box.width > 0 && box.height > 0)) continue;
      found.push({ el, c, a, box, inv: ctm.inverse() });
    }
    return found;
  };
  // What a label is read against, sampled over its box: at each point the
  // shapes painted before it, blended over the background. The worst quarter
  // of the label decides, so one that overflows a short bar is caught and a
  // data point behind one letter is not. A label with a halo (its own opaque
  // stroke, painted first) is read against the halo.
  const against = (m, c, svg, shapes, bg) => {
    const cs = getComputedStyle(m), halo = rgba(cs.stroke);
    if (halo && halo[3] > 0.9 && +cs.strokeOpacity > 0.9 && parseFloat(cs.strokeWidth) >= 2
        && cs.paintOrder.startsWith('stroke')) return [ratio(c, halo), ''];
    const box = m.getBoundingClientRect(), ctm = m.getScreenCTM(), b = m.getBBox();
    const near = shapes.filter(s => (s.el.compareDocumentPosition(m) & Node.DOCUMENT_POSITION_FOLLOWING)
      && s.box.left < box.right && s.box.right > box.left && s.box.top < box.bottom && s.box.bottom > box.top);
    if (!near.length || !ctm || !(b.width > 0 && b.height > 0)) return [ratio(c, bg), ''];
    const seen = [];
    for (const fy of [0.3, 0.5, 0.7]) for (let i = 0; i < 12; i++) {
      const p = svg.createSVGPoint();
      p.x = b.x + b.width * (i + 0.5) / 12; p.y = b.y + b.height * fy;
      const at = p.matrixTransform(ctm);
      let under = bg, on = '';
      for (const s of near) {
        if (!s.el.isPointInFill(at.matrixTransform(s.inv))) continue;
        under = [0, 1, 2].map(k => s.c[k] * s.a + under[k] * (1 - s.a));
        if (s.a >= 0.1) on = s.el.tagName.toLowerCase();
      }
      seen.push([ratio(c, under), on]);
    }
    seen.sort((x, y) => x[0] - y[0]);
    return seen[Math.floor(seen.length / 4)];
  };
  const out = [];
  for (const g of document.querySelectorAll('[data-mount]')) {
    const sid = g.getAttribute('data-mount');
    const worst = {};
    for (const svg of g.querySelectorAll('svg')) {
      if (svg.parentElement.closest('svg')) continue;
      // Not shown at this width (a figure's drawing for another screen size).
      const shown = svg.getBoundingClientRect();
      if (!(shown.width > 0 && shown.height > 0)) continue;
      const bg = ownBg(svg) || bgOf(svg.parentElement);
      const marks = svg.querySelectorAll('text, path, polyline');
      const shapes = shapesOf(svg);
      for (const m of marks) {
        if (m.closest('defs, clipPath, mask, marker, pattern, symbol, .domain')) continue;
        const cs = getComputedStyle(m);
        if (cs.display === 'none' || cs.visibility === 'hidden') continue;
        const isText = m.tagName.toLowerCase() === 'text';
        if (isText && !(m.textContent || '').trim()) continue;
        if (!isText && (cs.fill !== 'none' || parseFloat(cs.strokeWidth) < 1.5)) continue;
        const c = rgba(isText ? cs.fill : cs.stroke);
        if (!c || c[3] < 0.5) continue;
        if (opacity(m, svg) * +(isText ? cs.fillOpacity : cs.strokeOpacity) < 0.5) continue;
        if (skip.includes(c.slice(0, 3).join(','))) continue;
        const [r, on] = isText ? against(m, c, svg, shapes, bg) : [ratio(c, bg), ''];
        const size = parseFloat(cs.fontSize) || 0;
        const large = isText && (size >= 24 || (size >= 18.66 && +cs.fontWeight >= 700));
        const kind = isText ? 'text' : 'line';
        const label = isText ? (m.textContent || '').trim().slice(0, 24) : cs.stroke;
        if (!worst[kind] || r < worst[kind][3]) worst[kind] = [sid, kind, label, r, large, on];
      }
    }
    for (const k of ['line', 'text']) if (worst[k]) out.push(worst[k]);
  }
  return out;
})()
"""

# The check above reads a label's colour as if it were opaque, and skips a
# mark under half opacity. So a recipe that dimmed the labels of the series
# it did not highlight passed at 1.3:1 (#90). This one reads chart text whose
# colour is fine at full opacity and that opacity brings under the line: its
# own, its fill-opacity and every ancestor's inside the SVG, blended with the
# background as a screen does. Text whose colour fails on its own is the
# check above's business, and so is light text set on a dark bar (its colour
# does not pass against the chart background to begin with).
#
# A label on its way in must not be read half-way, and one that has not
# started must not be missed, so the audit first waits for entrances to end,
# up to 4 s: a d3 transition that is scheduled or running keeps a record on
# its node, a CSS one is listed by getAnimations(), and anything else shows
# as an opacity that moved between two readings. A label still moving after
# that (one that pulses) is left out. Returns [[scene id, label, ratio as
# seen, opacity, large, labels dimmed in the scene], ...], the worst per scene.
SVG_DIMMED_AUDIT_JS = "(async () => {" + _SVG_COLOUR_JS + r"""
  const seen = (c, bg, o) => ratio(c.slice(0, 3).map((v, i) => v * o + bg[i] * (1 - o)), bg);
  const eff = (m, svg) => {
    const cs = getComputedStyle(m), c = rgba(cs.fill);
    return c ? opacity(m, svg) * +cs.fillOpacity * c[3] : 0;
  };
  const words = m => Array.from(m.childNodes).filter(n => n.nodeName.toLowerCase() !== 'title')
    .map(n => n.textContent).join('').trim();
  const texts = [];
  for (const g of document.querySelectorAll('[data-mount]')) {
    const sid = g.getAttribute('data-mount');
    for (const svg of g.querySelectorAll('svg')) {
      if (svg.parentElement.closest('svg')) continue;
      const shown = svg.getBoundingClientRect();
      if (!(shown.width > 0 && shown.height > 0)) continue;
      const bg = ownBg(svg) || bgOf(svg.parentElement);
      for (const m of svg.querySelectorAll('text')) {
        if (m.closest('defs, clipPath, mask, marker, pattern, symbol')) continue;
        if (words(m)) texts.push({ sid, svg, bg, m });
      }
    }
  }
  if (!texts.length) return [];
  const inFlight = k => {
    for (let e = k.m; e && e !== k.svg.parentElement; e = e.parentElement) {
      if (e.__transition && Object.keys(e.__transition).length) return true;
      if (e.getAnimations && e.getAnimations().length) return true;
    }
    return false;
  };
  const read = () => texts.map(k => eff(k.m, k.svg));
  let was = read(), moving = [];
  for (let i = 0; i < 16; i++) {
    await new Promise(done => setTimeout(done, 250));
    const now = read();
    moving = texts.map((k, j) => inFlight(k) || Math.abs(now[j] - was[j]) > 0.02);
    was = now;
    if (!moving.some(Boolean)) break;
  }
  const worst = {}, count = {};
  texts.forEach((k, j) => {
    if (moving[j] || !k.m.isConnected) return;
    const cs = getComputedStyle(k.m);
    if (cs.display === 'none' || cs.visibility === 'hidden') return;
    const c = rgba(cs.fill), o = was[j];
    if (!c || o < 0.05 || o > 0.95) return;
    const size = parseFloat(cs.fontSize) || 0;
    const large = size >= 24 || (size >= 18.66 && +cs.fontWeight >= 700);
    const need = large ? 3 : 4.5;
    if (ratio(c, k.bg) < need) return;
    const r = seen(c, k.bg, o);
    if (r >= need) return;
    count[k.sid] = (count[k.sid] || 0) + 1;
    if (!worst[k.sid] || r < worst[k.sid][2]) worst[k.sid] = [k.sid, words(k.m).slice(0, 24), r, o, large];
  });
  return Object.values(worst).map(w => [...w, count[w[0]]]);
})()
"""

# A chart squeezed into a sliver neither overflows nor fails to paint, so
# measure it (#36): a chart column the layout sizes (scrolly / Vizzu graphic,
# pinned stage) narrower than both 240 px and half the viewport is
# unreadable. Simple scenes are sized by their own content, so they are left
# out. Returns [[scene id, width px], ...].
SQUEEZE_AUDIT_JS = r"""
(() => {
  const vw = window.innerWidth, min = Math.min(240, vw / 2), out = [];
  for (const g of document.querySelectorAll('.scene--scrolly > .scene__graphic[data-mount], .scene__pin[data-mount]')) {
    const r = g.getBoundingClientRect();
    if (!(r.width > 0 && r.height > 0 && r.width < min)) continue;
    // Name the likeliest culprit: the longest unbroken word in the scene's
    // text (a URL, a compound noun), since that is what widens the text column.
    const sec = g.closest('section') || g.parentElement;
    let word = '';
    for (const t of sec.querySelectorAll('h1, h2, h3, h4, p, li')) {
      if (g.contains(t)) continue;
      for (const w of (t.textContent || '').split(/\s+/)) if (w.length > word.length) word = w;
    }
    out.push([g.getAttribute('data-mount'), Math.round(r.width), word.length >= 20 ? word : '']);
  }
  return out;
})()
"""

# A scroll-mode scene must fill its column (#48). Before 0.15.3 a simple scene
# shrank to fit its text, so "Sales rose" got a 300 px chart with 6 px labels
# on a 1440 px screen. Flags a chart-bearing scene narrower than 3/4 of the
# room its max-width allows. Returns [[scene id, width px, room px], ...].
SHRINK_AUDIT_JS = r"""
(() => {
  if (document.body.classList.contains('story-mode--slides')) return [];
  const out = [];
  for (const sec of document.querySelectorAll('.story > section.scene')) {
    if (sec.classList.contains('scene--w-full')) continue;
    if (!sec.querySelector('[data-mount] svg, [data-mount] canvas')) continue;
    const parent = sec.parentElement, ps = getComputedStyle(parent);
    const inner = parent.clientWidth - parseFloat(ps.paddingLeft) - parseFloat(ps.paddingRight);
    const mw = parseFloat(getComputedStyle(sec).maxWidth);
    const room = Math.min(inner, isNaN(mw) ? Infinity : mw);
    const w = sec.getBoundingClientRect().width;
    if (w > 0 && room > 0 && w < room * 0.75) out.push([sec.id, Math.round(w), Math.round(room)]);
  }
  return out;
})()
"""

# The data panel (bundle a11y extras): every data scene's table and CSV must
# match the inlined dataset, so the numbers a reader can inspect are exactly
# the numbers the author supplied. Returns null when the bundle has no panel
# runtime (bundled by an older dstory, or with --no-a11y-extras).
DATA_TABLE_AUDIT_JS = r"""
(() => {
  const api = window.__DSTORY_DATA_PANEL__, data = window.__STORY_DATA__;
  if (!api || !data || !Array.isArray(data.scenes)) return null;
  const issues = [];
  const norm = t => (t || '').replace(/\s+/g, ' ').trim();
  for (const s of data.scenes) {
    if (!s || !s.id) continue;
    const rows = api.rowsOf(data, s);
    if (!rows) continue;
    const want = api.expected(s);
    if (!want.placed || (!want.table && !want.download)) continue;
    const panel = document.querySelector(`[data-scene-data="${CSS.escape(s.id)}"]`);
    if (!panel) { issues.push(`${s.id}: no Data panel under the chart.`); continue; }
    const cols = api.columnsOf(rows, s);
    if (want.table) {
      const t = panel.querySelector('table');
      if (!t) { issues.push(`${s.id}: the Data panel has no table.`); continue; }
      if (+t.dataset.rows !== rows.length)
        issues.push(`${s.id}: table says ${t.dataset.rows} rows, the dataset has ${rows.length}.`);
      const body = Array.from(t.tBodies[0]?.rows || []);
      if (body.length !== Math.min(rows.length, api.MAX_ROWS))
        issues.push(`${s.id}: table shows ${body.length} rows, expected ${Math.min(rows.length, api.MAX_ROWS)}.`);
      const head = Array.from(t.tHead?.rows[0]?.cells || []).map(c => norm(c.textContent));
      // The page cannot show the spaces around a name (#120).
      if (head.join('|') !== cols.map(norm).join('|'))
        issues.push(`${s.id}: table columns ${JSON.stringify(head)} differ from ${JSON.stringify(cols)}.`);
      const check = (i) => {
        const cells = Array.from(body[i]?.cells || []).map(c => norm(c.textContent));
        const exp = (api.cellText ? api.cellText(rows, i, cols, s)
                     : cols.map(c => api.fmt(rows[i] ? rows[i][c] : ''))).map(norm);
        if (cells.join('|') !== exp.join('|'))
          issues.push(`${s.id}: table row ${i + 1} reads ${JSON.stringify(cells)}, the data says ${JSON.stringify(exp)}.`);
      };
      if (body.length) { check(0); check(body.length - 1); }
    }
    if (want.download) {
      const a = panel.querySelector('a[download]');
      if (!a) { issues.push(`${s.id}: no Download CSV link.`); continue; }
      let text = '';
      try { text = decodeURIComponent(a.getAttribute('href').split(',').slice(1).join(',')); }
      catch (e) { issues.push(`${s.id}: the CSV link does not decode.`); continue; }
      const lines = text.replace(/^﻿/, '').split('\r\n');
      if (lines.length !== rows.length + 1)
        issues.push(`${s.id}: the CSV has ${lines.length - 1} rows, the dataset has ${rows.length}.`);
      else if (lines[lines.length - 1] !== api.csvRow(rows[rows.length - 1], cols))
        issues.push(`${s.id}: the CSV's last row differs from the dataset's.`);
    }
  }
  return issues;
})()
"""

# The keyboard explorer: every data chart is focusable and, driven with the
# keys a reader would press, speaks numbers that are in its dataset. Returns
# null when the bundle has no explorer runtime.
EXPLORER_AUDIT_JS = r"""
(() => {
  const ex = window.__DSTORY_EXPLORER__, api = window.__DSTORY_DATA_PANEL__, data = window.__STORY_DATA__;
  if (!ex || !api || !data || !Array.isArray(data.scenes)) return null;
  const live = () => (document.getElementById('dstory-explore-live') || {}).textContent || '';
  const key = (el, k) => el.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true }));
  const issues = [];
  const before = document.activeElement;
  for (const s of data.scenes) {
    if (!s || !s.id || !api.rowsOf(data, s) || !ex.expected(s)) continue;
    const m = document.querySelector(`[data-explore="${CSS.escape(s.id)}"]`);
    if (!m) { issues.push(`${s.id}: the chart cannot be explored with the keyboard.`); continue; }
    if (m.tabIndex !== 0) issues.push(`${s.id}: the chart is not in the tab order.`);
    m.focus({ preventScroll: true });
    if (!live().trim()) issues.push(`${s.id}: focusing the chart announces nothing.`);
    key(m, 'Home');
    const said = live(), want = ex.describe(s.id, 0, 0);
    if (said !== want) issues.push(`${s.id}: Home announces ${JSON.stringify(said)}, expected ${JSON.stringify(want)}.`);
    const rows = api.rowsOf(data, s), roles = ex.rolesOf(rows, api.columnsOf(rows, s), s);
    const g = ex.groupsOf(rows, roles)[0], r0 = rows[g.idx[0]] || {};
    for (const c of roles.measures)
      if (typeof r0[c] === 'number' && !said.includes(api.fmt(r0[c])))
        issues.push(`${s.id}: the first point is read as ${JSON.stringify(said)}, without its ${c} (${api.fmt(r0[c])}).`);
    key(m, 'End');
    if (g.idx.length > 1 && live() === said) issues.push(`${s.id}: End does not move to the last point.`);
    m.blur();
  }
  if (before && before.focus) before.focus({ preventScroll: true });
  return issues;
})()
"""

# "Listen": every chart that can be heard has a button, plays one tone per
# numeric point, and a higher value is never a lower pitch. Returns null when
# the bundle has no sonifier.
LISTEN_AUDIT_JS = r"""
(() => {
  const L = window.__DSTORY_LISTEN__, api = window.__DSTORY_DATA_PANEL__, data = window.__STORY_DATA__;
  if (!L || !api || !data || !Array.isArray(data.scenes)) return null;
  const issues = [];
  for (const s of data.scenes) {
    if (!s || !s.id || !api.rowsOf(data, s) || !L.expected(s)) continue;
    if (s.kind === 'custom' && document.body.classList.contains('story-mode--slides')) continue;
    if (!document.querySelector(`[data-listen="${CSS.escape(s.id)}"]`)) {
      issues.push(`${s.id}: no Listen button under the chart.`); continue;
    }
    const plan = L.plan(s.id);
    const rows = api.rowsOf(data, s);
    const want = rows.filter(r => r && typeof r[plan.measure] === 'number' && isFinite(r[plan.measure])).length;
    const got = plan.series.reduce((n, x) => n + x.notes.length, 0);
    if (got !== want) issues.push(`${s.id}: Listen plays ${got} tones for ${want} values of ${plan.measure}.`);
    const notes = plan.series.flatMap(x => x.notes);
    for (let i = 1; i < notes.length; i++) {
      const a = notes[i - 1], b = notes[i];
      if ((b.value - a.value) * (b.freq - a.freq) < 0) {
        issues.push(`${s.id}: Listen plays a higher value at a lower pitch.`); break;
      }
    }
  }
  return issues;
})()
"""

# Reader tools must take a real pointer, not just a JS .click(): a sticky
# chart drawn over the "Listen" / "Data" row swallowed every click and tap
# while the keyboard still worked (#54). POINTER_TARGETS_JS lists the
# controls; for each, the vetter scrolls it to mid-screen, arms
# POINTER_ARM_JS, clicks its centre with the mouse and reads where the click
# landed. The armed listener stops the click, so nothing opens or plays.
# Receipts (#76): every figure the bundle promised a receipt for is on the
# page as a link, and each link opens a panel that fits the screen, takes the
# keyboard focus and recomputes the claim's value. Scroll and focus are put
# back, so the checks and screenshots after it see the page as it was.
RECEIPTS_AUDIT_JS = r"""
(async () => {
  const rt = window.__DSTORY_RECEIPTS_RT__;
  if (!rt) return null;
  const out = { supported: !!rt.supported, marks: [], opened: [] };
  if (!rt.supported) return out;
  const norm = (t) => String(t || "").replace(/\s+/g, " ").trim();
  // The scene's own words: not its chart, its data table or its source line
  // (the table's caption repeats the headline as data.json has it).
  const wordsOf = (section) => {
    const copy = section.cloneNode(true);
    const skip = ".scene-tools, details.scene-data, .scene__source, svg, canvas, script, style"
      + (section.matches("[data-mount]") ? "" : ", [data-mount]");
    copy.querySelectorAll(skip).forEach(n => n.remove());
    return norm(copy.textContent);
  };
  rt.marks.forEach((m, i) => {
    const link = rt.placed[i];
    const section = document.getElementById(m.scene);
    out.marks.push({ claim: m.claim, scene: m.scene, said: m.said,
      placed: !!(link && link.isConnected && norm(link.textContent) === norm(m.said)),
      onPage: !!(section && wordsOf(section).includes(norm(m.said))) });
  });
  const x = window.scrollX, y = window.scrollY;
  // In a deck, opening a receipt must not move it (#76, milestone 2).
  const deckAt = () => location.hash + "|" + ((document.querySelector("[data-slide-indicator]") || {}).textContent || "");
  const before = deckAt();
  const openOne = async (el, claim, kind) => {
    el.click();
    await new Promise(r => setTimeout(r, 30));
    const d = document.querySelector("dialog.receipt");
    if (!d || !d.open || d.dataset.receiptClaim !== claim) return { claim, kind, open: false };
    const r = d.getBoundingClientRect();
    const got = { claim, kind, open: true, check: d.dataset.receiptCheck,
      value: d.dataset.receiptValue === undefined ? null : Number(d.dataset.receiptValue),
      rank: d.dataset.receiptRank || null,
      fits: r.left >= -1 && r.right <= window.innerWidth + 1 && r.top >= -1 && r.bottom <= window.innerHeight + 1,
      focus: d.contains(document.activeElement),
      rows: d.querySelectorAll(".receipt__rows tbody tr").length };
    d.close();
    await new Promise(r => setTimeout(r, 0));
    return got;
  };
  for (const link of document.querySelectorAll(".receipt-link[data-receipt]")) {
    out.opened.push(await openOne(link, link.dataset.receipt, "figure"));
  }
  // The numbers no claim backs (milestone 3): each is on the page with a
  // receipt that opens and says what the bundle found ("data" or "none").
  out.others = [];
  const openOther = async (el, i, kind) => {
    const m = rt.others[i];
    el.click();
    await new Promise(r => setTimeout(r, 30));
    const d = document.querySelector("dialog.receipt");
    const said = m.said, scene = m.scene;
    if (!d || !d.open || d.dataset.receiptOther !== String(i)) return { said, scene, kind, open: false };
    const r = d.getBoundingClientRect();
    const got = { said, scene, kind, open: true, want: m.kind, got: d.dataset.receiptKind,
      check: d.dataset.receiptCheck, wantRows: (m.rows || []).length,
      rows: d.querySelectorAll(".receipt__rows tbody tr").length,
      fits: r.left >= -1 && r.right <= window.innerWidth + 1 && r.top >= -1 && r.bottom <= window.innerHeight + 1,
      focus: d.contains(document.activeElement) };
    d.close();
    await new Promise(r => setTimeout(r, 0));
    return got;
  };
  if (rt.others) {
    rt.others.forEach((m, i) => {
      const link = rt.placedOther[i];
      const section = document.getElementById(m.scene);
      out.others.push({ said: m.said, scene: m.scene, kind: m.kind,
        placed: !!(link && link.isConnected && norm(link.textContent) === norm(m.said)),
        onPage: !!(section && wordsOf(section).includes(norm(m.said))) });
    });
    out.openedOthers = [];
    for (const link of document.querySelectorAll(".receipt-link[data-receipt-other]")) {
      out.openedOthers.push(await openOther(link, Number(link.dataset.receiptOther), "figure"));
    }
  }
  // The list at the end of the story (a runtime that has one): every claim
  // with a figure on the page is in it, and its button opens its receipt.
  if (rt.notes) {
    const idx = document.querySelector("details.receipts-index");
    const want = Object.keys(rt.notes);
    const listed = idx ? [...idx.querySelectorAll("li[data-receipt-note] [data-receipt]")] : [];
    out.index = { present: !!idx, want, listed: listed.map(b => b.dataset.receipt) };
    const wasOpen = idx ? idx.open : false;
    if (idx) idx.open = true;
    for (const b of listed) out.opened.push(await openOne(b, b.dataset.receipt, "list"));
    const others = idx ? [...idx.querySelectorAll("li[data-receipt-note] [data-receipt-other]")] : [];
    out.index.others = rt.others ? rt.others.length : 0;
    out.index.listedOthers = others.length;
    for (const b of others) out.openedOthers.push(await openOther(b, Number(b.dataset.receiptOther), "list"));
    if (idx) idx.open = wasOpen;
  }
  out.moved = deckAt() !== before;
  if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
  window.scrollTo(x, y);
  return out;
})()
"""


def _receipt_findings(audit: Any, values: dict[str, float]
                      ) -> tuple[list[str], list[str], list[str]]:
    """(failures, failures of this viewport's layout, notes) from one run of
    RECEIPTS_AUDIT_JS. `values` is what each claim recomputes to in Python."""
    if not isinstance(audit, dict) or not audit.get("supported"):
        return [], [], []
    fails: list[str] = []
    layout: list[str] = []
    notes: list[str] = []
    for m in audit.get("marks") or []:
        if m.get("placed"):
            continue
        if m.get("onPage"):
            notes.append(f"scene {m['scene']!r}: no receipt could be attached to \"{m['said']}\" "
                         f"(claim {m['claim']!r}), because the page lays that text out "
                         "differently from data.json. Readers see the number without its "
                         "proof. To leave it so on purpose, set \"a11y\": {\"receipts\": "
                         "false} on the scene.")
        else:
            fails.append(f"scene {m['scene']!r} should say \"{m['said']}\" (claim "
                         f"{m['claim']!r}), but the page does not: what the reader sees is "
                         "not what data.json says.")
    index = audit.get("index")
    if isinstance(index, dict) and index.get("want"):
        if not index.get("present"):
            fails.append("the list of checked numbers at the end of the story is missing.")
        else:
            gone = [c for c in index["want"] if c not in (index.get("listed") or [])]
            if gone:
                fails.append("the list of checked numbers at the end of the story leaves out "
                             + ", ".join(repr(c) for c in gone) + ".")
    if isinstance(index, dict) and index.get("others") and index.get("present") \
            and index.get("listedOthers", 0) < index["others"]:
        fails.append(f"the list at the end of the story leaves out "
                     f"{index['others'] - index.get('listedOthers', 0)} of the "
                     f"{index['others']} numbers no claim backs.")
    if audit.get("moved"):
        fails.append("opening a receipt moved the deck to another slide.")
    for o in audit.get("opened") or []:
        cid = o.get("claim")
        where = " from the list at the end of the story" if o.get("kind") == "list" else ""
        if not o.get("open"):
            fails.append(f"the receipt for claim {cid!r} did not open{where}.")
            continue
        if o.get("rank") == "differs":
            fails.append(f"the receipt for claim {cid!r} ranks it differently in the browser "
                         "from what the claim says.")
        got, want = o.get("value"), values.get(str(cid))
        if o.get("check") == "missing" or got is None:
            fails.append(f"the receipt for claim {cid!r} could not recompute its number in "
                         "the browser from the data in the page.")
        elif o.get("check") != "ok":
            fails.append(f"the receipt for claim {cid!r} recomputes {got:g} in the browser, "
                         "which is not what the claim states.")
        elif want is not None and abs(got - want) > 1e-9 * max(1.0, abs(want)):
            fails.append(f"the receipt for claim {cid!r} recomputes {got:g} in the browser; "
                         f"the same data gives {want:g} here.")
        elif not o.get("rows"):
            fails.append(f"the receipt for claim {cid!r} shows no rows.")
        if not o.get("fits"):
            layout.append(f"the receipt for claim {cid!r} does not fit the screen.")
        if not o.get("focus"):
            layout.append(f"keyboard focus does not move into the receipt for claim {cid!r}.")
    # Milestone 3: the numbers no claim backs.
    for m in audit.get("others") or []:
        if m.get("placed"):
            continue
        if m.get("onPage"):
            notes.append(f"scene {m['scene']!r}: \"{m['said']}\" has no receipt, because the "
                         "page lays that text out differently from data.json, so readers "
                         "cannot see whether it was checked.")
        else:
            fails.append(f"scene {m['scene']!r} should say \"{m['said']}\", but the page does "
                         "not: what the reader sees is not what data.json says.")
    for o in audit.get("openedOthers") or []:
        what = f"the receipt for \"{o.get('said')}\" in scene {o.get('scene')!r}"
        where = " from the list at the end of the story" if o.get("kind") == "list" else ""
        if not o.get("open"):
            fails.append(f"{what} did not open{where}.")
            continue
        if o.get("got") != o.get("want"):
            fails.append(f"{what} says the number is {o.get('got')!r}; the bundle found it "
                         f"{o.get('want')!r}.")
        elif o.get("wantRows") and o.get("rows") != o.get("wantRows"):
            fails.append(f"{what} shows {o.get('rows')} of the {o.get('wantRows')} rows that "
                         "hold the number.")
        if not o.get("fits"):
            layout.append(f"{what} does not fit the screen.")
        if not o.get("focus"):
            layout.append(f"keyboard focus does not move into {what}.")
    return fails, layout, notes


POINTER_TARGETS_JS = r"""
(() => {
  if (document.body.classList.contains('story-mode--slides')) return null;
  const out = [];
  for (const t of document.querySelectorAll('[data-scene-tools]')) {
    const sid = t.getAttribute('data-scene-tools'), q = `[data-scene-tools="${CSS.escape(sid)}"]`;
    if (t.querySelector('[data-listen]')) out.push([sid, 'Listen', `${q} [data-listen]`]);
    if (t.querySelector('.scene-data > summary')) out.push([sid, 'Data', `${q} .scene-data > summary`]);
  }
  return out;
})()
"""
POINTER_ARM_JS = r"""
async (sel) => {
  const el = document.querySelector(sel);
  if (!el) return null;
  el.scrollIntoView({ block: 'center', inline: 'nearest' });
  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(r, 120))));
  window.__dstoryPointerHit = null;
  window.__dstoryPointerStop = e => {
    window.__dstoryPointerHit = e.target;
    e.preventDefault(); e.stopImmediatePropagation();
  };
  window.addEventListener('click', window.__dstoryPointerStop, true);
  const r = el.getBoundingClientRect();
  return { x: r.left + r.width / 2, y: r.top + r.height / 2,
           visible: r.width > 0 && r.height > 0 && r.bottom > 0 && r.top < innerHeight };
}
"""
POINTER_READ_JS = r"""
(sel) => {
  window.removeEventListener('click', window.__dstoryPointerStop, true);
  const el = document.querySelector(sel), hit = window.__dstoryPointerHit;
  window.__dstoryPointerHit = window.__dstoryPointerStop = null;
  return !!(el && hit && el.contains(hit));
}
"""


def _pointer_audit(page) -> list[tuple[str, str]]:
    """(scene id, control) for each reader tool a mouse click does not reach."""
    targets = page.evaluate(POINTER_TARGETS_JS)
    missed: list[tuple[str, str]] = []
    for sid, what, sel in targets or []:
        try:
            at = page.evaluate(POINTER_ARM_JS, sel)
            if not at or not at["visible"]:
                page.evaluate(POINTER_READ_JS, sel)
                continue
            page.mouse.click(at["x"], at["y"])
            if not page.evaluate(POINTER_READ_JS, sel):
                missed.append((sid, what))
        except Exception:
            try:
                page.evaluate(POINTER_READ_JS, sel)
            except Exception:
                pass
    if targets:
        page.evaluate("window.scrollTo(0, 0)")
    return missed


# "[recipe] empty dataset: x", or "[recipe] 6 rows in dataset x, none with ..."
# when every row was dropped because a column did not parse (#43).
_EMPTY_DATASET_WARNING = re.compile(r"^\[[\w-]+\] (?:empty dataset|\d+ rows in dataset)")

# The step a reader is on must be readable where it turns active (#135). On a
# phone the chart is pinned in the same column the steps scroll through, and an
# active step used to be painted behind it. Each step is put where scrollama
# activates it (its top just past the middle of the screen) and its text is
# asked for by position. All in one task, so no scroll handler runs in between.
STEP_AUDIT_JS = r"""() => {
  if (document.body.classList.contains("story-mode--slides")) return [];
  const out = [], y0 = window.scrollY, mid = window.innerHeight * 0.5;
  for (const sec of document.querySelectorAll(".scene--scrolly")) {
    const graphic = sec.querySelector(".scene__graphic");
    if (!graphic) continue;
    sec.querySelectorAll(".step").forEach((step, i) => {
      const text = step.querySelector("h1, h2, h3, h4, p");
      if (!text || !text.textContent.trim()) return;
      const was = step.className, css = step.getAttribute("style");
      step.style.transition = "none";
      step.classList.add("is-active");
      window.scrollTo({ top: step.getBoundingClientRect().top + window.scrollY - mid + 8, behavior: "instant" });
      const range = document.createRange();
      range.selectNodeContents(text);
      const spots = Array.from(range.getClientRects())
        .filter(r => r.width > 4 && r.height > 4)
        .flatMap(r => [0.2, 0.5, 0.8].map(f => [r.left + r.width * f, r.top + r.height / 2]))
        .filter(([x, y]) => x >= 0 && x < window.innerWidth && y >= 0 && y < window.innerHeight);
      const hidden = spots.filter(([x, y]) => {
        const top = document.elementFromPoint(x, y);
        return top && !step.contains(top) && graphic.contains(top);
      });
      if (spots.length && hidden.length * 2 >= spots.length)
        out.push([sec.id || sec.dataset.scene || "", i + 1, text.textContent.trim().slice(0, 60)]);
      step.className = was;
      if (css === null) step.removeAttribute("style"); else step.setAttribute("style", css);
    });
  }
  window.scrollTo({ top: y0, behavior: "instant" });
  return out;
}"""

FOCUS_AUDIT_JS = r"""
(() => {
  // Focus scenes (#79): put the camera on each step in turn, the way the
  // reader's scroll does, and measure what the frame shows.
  const S = window.STORY;
  if (!S || typeof S.focus !== 'function') return [];
  const out = [];
  const isBox = (t) => Array.isArray(t) && t.length === 4 && t.every(v => typeof v === 'number');
  const share = (r, f) => {
    if (!r) return 0;
    const w = Math.max(0, Math.min(r.right, f.right) - Math.max(r.left, f.left));
    const h = Math.max(0, Math.min(r.bottom, f.bottom) - Math.max(r.top, f.top));
    return (w * h) / Math.max(r.width * r.height, 1e-6);
  };
  // A highlighted line can cross the frame with most of its box outside it:
  // sample points along each shape and count those in view.
  const pointsIn = (els, f) => {
    let seen = 0, inside = 0;
    for (const root of els) {
      const shapes = root instanceof SVGGeometryElement ? [root]
        : Array.from(root.querySelectorAll('path, line, polyline, polygon, rect, circle, ellipse'));
      for (const g of shapes) {
        let len = 0;
        try { len = g.getTotalLength(); } catch (_) { len = 0; }
        const m = g.getScreenCTM && g.getScreenCTM();
        if (!m || !(len > 0)) continue;
        for (let k = 0; k <= 48; k++) {
          const p = g.getPointAtLength(len * k / 48);
          const x = m.a * p.x + m.c * p.y + m.e, y = m.b * p.x + m.d * p.y + m.f;
          seen++;
          if (x >= f.left - 0.5 && x <= f.right + 0.5 && y >= f.top - 0.5 && y <= f.bottom + 0.5) inside++;
        }
      }
    }
    return seen ? inside / seen : null;
  };
  for (const scene of (window.__STORY_DATA__?.scenes || [])) {
    if (!scene || scene.kind !== 'focus') continue;
    const ctrl = S.focus(scene.id);
    if (!ctrl || typeof ctrl.inspect !== 'function') continue;
    const was = ctrl.step();
    (scene.steps || []).forEach((step, i) => {
      const r = ctrl.inspect(i);
      if (!r.picture) return;
      const f = r.frame;
      if (f.height > innerHeight + 2) out.push([scene.id, i, 'frame', '', 'tall', 0]);
      for (const t of r.targets) {
        const name = isBox(t.target) ? JSON.stringify(t.target) : String(t.target);
        if (!t.found) { out.push([scene.id, i, t.role, name, 'missing', 0]); continue; }
        if (t.role === 'zoom_to') {
          const s = share(t.rect, f);
          if (s < 0.9) out.push([scene.id, i, t.role, name, 'cut', s]);
        } else {
          const pts = isBox(t.target) ? null : pointsIn(ctrl.matches(t.target), f);
          const s = pts == null ? share(t.rect, f) : pts;
          if (s < 0.02) out.push([scene.id, i, t.role, name, 'out', s]);
        }
      }
    });
    ctrl.show(was, { instant: true });
  }
  return out;
})()
"""


SLIDES_AUDIT_JS = r"""
(() => {
  if (!document.body.classList.contains('story-mode--slides')) return null;
  const ind = document.querySelector('[data-slide-indicator]');
  return {
    hasIndicator: !!ind,
    indicatorText: ind?.textContent || '',
    hasPrev: !!document.querySelector('[data-slide-prev]'),
    hasNext: !!document.querySelector('[data-slide-next]'),
  };
})()
"""


def focus_message(w: int, h: int, sid: str, i: int, role: str, target: str, what: str,
                  share: float) -> str:
    """What the reader misses at one step of a focus scene (#79)."""
    where = f"viewport {w}x{h}: focus scene {sid!r} step {i + 1}"
    if what == "tall":
        return (f"{where}: the picture is taller than the screen, so the part the camera "
                "frames can be off screen. Give the figure a wider shape.")
    if what == "missing":
        return (f"{where} {role} {target!r} matches nothing in the figure shown at this width, "
                "so " + ("the camera does not move there." if role == "zoom_to"
                         else "nothing is highlighted.")
                + (" On a phone the figure's narrow drawing is shown: it needs the same parts."
                   if w <= 560 else ""))
    if what == "cut":
        return (f"{where} zoom_to {target!r}: only {share:.0%} of it is in the frame, so the "
                "reader sees part of what the step is about. Lower the step's scale, or leave "
                "scale out and the camera fits the target.")
    return (f"{where} highlight {target!r} is out of view: the camera is elsewhere at this "
            "step, so the reader sees nothing lit. Zoom to it, or highlight a part in view.")


def run_browser_checks(html_abs: Path, out_dir: Path) -> tuple[Dimension, Dimension, list[str], list[str]]:
    """Returns (renders, visual, dynamic_a11y_issues, dynamic_a11y_notes)."""
    renders = Dimension("Renders correctly")
    visual  = Dimension("Visual quality")
    extras: list[str] = []
    receipt_values: dict[str, float] = {}
    try:
        html_text = html_abs.read_text(encoding="utf-8", errors="replace")
        scene_recipes = _scene_recipes(html_text)
        current_recipes = _current_recipe_scenes(html_text)
        from .receipts import recomputed
        receipt_values = recomputed(embedded_data(html_text) or {})
    except OSError:
        scene_recipes, current_recipes = {}, set()
    try:
        from .figure import figure_scenes
        figure_ids = {str(s.get("id")) for s in figure_scenes(embedded_data(html_text) or {})}
    except Exception:
        figure_ids = set()
    seen_receipts: set[str] = set()
    recipe_scenes = set(scene_recipes)
    recopy = lambda sid: recopy_hint(sid, scene_recipes.get(sid))
    extra_notes: list[str] = []

    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except ImportError:
        renders.fail("Playwright not installed; run `pip install dstory[vet] && playwright install chromium`.")
        visual.fail("Skipped — Playwright unavailable.")
        return renders, visual, extras, extra_notes

    out_dir.mkdir(parents=True, exist_ok=True)
    # A phone (390 px, iPhone 12-15) is the narrowest a reader brings (#36).
    viewports = [(1440, 900), (768, 1024), (390, 844)]
    url = "file://" + str(html_abs)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        seen_si: set[str] = set()
        seen_ticks: set[str] = set()
        seen_tiny: set[str] = set()
        seen_focus: set[tuple] = set()
        for w, h in viewports:
            ctx  = browser.new_context(viewport={"width": w, "height": h})
            page = ctx.new_page()
            console_errors: list[str] = []
            empty_warnings: list[str] = []

            def on_console(msg, errs=console_errors, empties=empty_warnings):
                if msg.type == "error":
                    errs.append(f"{msg.type}: {msg.text}")
                elif msg.type == "warning" and _EMPTY_DATASET_WARNING.match(msg.text or ""):
                    empties.append(msg.text)

            page.on("pageerror", lambda exc: console_errors.append(f"pageerror: {exc}"))
            page.on("console", on_console)

            try:
                page.goto(url, wait_until="domcontentloaded", timeout=10000)
                page.wait_for_load_state("networkidle", timeout=10000)
            except Exception as e:
                renders.fail(f"viewport {w}x{h}: load error — {e}")
                ctx.close(); continue

            try:
                facts = page.evaluate(BROWSER_AUDIT_JS)
            except Exception as e:
                renders.fail(f"viewport {w}x{h}: audit error — {e}")
                ctx.close(); continue

            if console_errors:
                renders.fail(f"viewport {w}x{h}: console errors — {console_errors[:3]}")

            if facts["sceneCount"] == 0:
                renders.fail(f"viewport {w}x{h}: no scenes in DOM.")

            # "Charts paint": every data-bearing scene must draw something.
            # Renderers may be async (Vizzu), so give them a moment first.
            try:
                page.wait_for_function(f"{PAINT_AUDIT_JS.strip()}.length === 0", timeout=4000)
            except Exception:
                pass
            try:
                unpainted = page.evaluate(PAINT_AUDIT_JS)
            except Exception as e:
                unpainted = []
                renders.note(f"viewport {w}x{h}: paint check skipped — {e}")
            try:
                vizzu_ids = page.evaluate(
                    "ids => ids.filter(id => ((window.__STORY_DATA__.scenes || [])"
                    ".find(s => s && s.id === id) || {}).kind === 'vizzu')", unpainted)
            except Exception:
                vizzu_ids = []
            blank_figures = [x for x in unpainted if x in figure_ids and x not in vizzu_ids]
            if blank_figures:
                renders.fail(f"viewport {w}x{h}: the figure did not show in scene(s) "
                             f"{', '.join(blank_figures)} — re-run `dstory bundle` (the picture "
                             "is inlined then). If the scene has a script of its own, it has to "
                             "call window.STORY.figure(mount, scene) to draw the figure.")
            other_ids = [x for x in unpainted if x not in vizzu_ids and x not in figure_ids]
            if other_ids:
                renders.fail(f"viewport {w}x{h}: chart did not paint in scene(s) "
                             f"{', '.join(other_ids)} — check the dataset columns match the "
                             "renderer (scene.config) and that a renderer is registered.")
            if vizzu_ids:
                # A Vizzu scene has no scene.config: its columns are its series (#84).
                renders.fail(f"viewport {w}x{h}: chart did not paint in scene(s) "
                             f"{', '.join(vizzu_ids)} — check that every entry of the scene's "
                             "series names a column of its dataset, and that each frame's "
                             "channels name one of those series.")
            if empty_warnings:
                renders.fail(f"viewport {w}x{h}: recipe drew no rows — {empty_warnings[:3]}")
            try:
                overflowing = page.evaluate(OVERFLOW_AUDIT_JS)
            except Exception:
                overflowing = []
            if overflowing:
                renders.fail(f"viewport {w}x{h}: chart overflows its card in scene(s) "
                             f"{', '.join(overflowing)} — it covers the source line or "
                             "runs off the slide.")
            try:
                wide = page.evaluate(WIDE_AUDIT_JS)
            except Exception:
                wide = []
            for sid, tag, px, hidden, by in wide:
                what = "chart" if tag in ("svg", "canvas") else f"<{tag}>"
                cut = ("so the page scrolls sideways" if by == "page"
                       else "so the edge of its slide or box cuts it off")
                renders.fail(f"viewport {w}x{h}: scene {sid!r}: the {what} is {px} px wide on a "
                             f"{w} px screen and {hidden} px of it is out of sight, {cut}. "
                             "Draw at the mount's width (mount.clientWidth), or set a viewBox "
                             "and width: 100%. If it should scroll, put it in a box with "
                             "overflow-x: auto.")
            try:
                covered = page.evaluate(STEP_AUDIT_JS)
            except Exception as e:
                covered = []
                renders.note(f"viewport {w}x{h}: step check skipped — {str(e).splitlines()[0]}")
            for sid in dict.fromkeys(c[0] for c in covered):
                these = [c for c in covered if c[0] == sid]
                which = ("step " if len(these) == 1 else "steps ") + ", ".join(
                    str(c[1]) for c in these)
                renders.fail(f"viewport {w}x{h}: scene {sid!r}: the text of {which} is behind the "
                             f"chart when the step turns active (\"{these[0][2]}\"), so it cannot "
                             "be read. Run `dstory bundle` again with 0.19 or later, or, if the "
                             "story has its own CSS, keep .step above .scene__graphic (z-index).")
            try:
                focused = page.evaluate(FOCUS_AUDIT_JS)
            except Exception as e:
                focused = []
                renders.note(f"viewport {w}x{h}: focus check skipped — {str(e).splitlines()[0]}")
            for sid, i, role, target, what, share in focused:
                key = (sid, i, role, target, what)
                # A part named by id is checked without a browser (check_focus).
                if key in seen_focus or (what == "missing" and _ID_SELECTORS.match(target)):
                    continue
                seen_focus.add(key)
                renders.fail(focus_message(w, h, sid, i, role, target, what, share))
            try:
                overlaps = page.evaluate(TEXT_OVERLAP_AUDIT_JS)
            except Exception:
                overlaps = []
            for sid, a, b in overlaps:
                msg = (f"viewport {w}x{h}: in scene {sid!r}, the labels \"{a}\" and \"{b}\" "
                       "print over each other")
                if sid in recipe_scenes:
                    renders.fail(msg + ", so neither can be read. Copy the recipe again with "
                                 + recopy(sid) + " (fixed in 0.15.10), or shorten the labels.")
                else:
                    renders.note(msg + "; check the chart reads as intended.")
            try:
                si_small = page.evaluate(SI_SMALL_AUDIT_JS)
            except Exception:
                si_small = []
            for sid, txt in si_small:
                if sid in seen_si:
                    continue
                seen_si.add(sid)
                msg = (f"in scene {sid!r}, the chart prints a number as \"{txt}\": an SI "
                       "prefix for a value below 1 (m = milli), which readers take for "
                       "millions")
                if sid in recipe_scenes:
                    renders.fail(msg + ". Copy the recipe again with " + recopy(sid)
                                 + " (fixed in 0.15.12), or set scene.config.format, e.g. \",.2f\".")
                else:
                    renders.note(msg + "; use a fixed format such as d3.format(\",.2f\").")
            try:
                tiny = page.evaluate(TEXT_SIZE_AUDIT_JS, TEXT_SIZE_FLOOR_PX)
            except Exception:
                tiny = []
            for sid, px, txt in tiny:
                if sid in seen_tiny:
                    continue
                seen_tiny.add(sid)
                msg = (f"viewport {w}x{h}: in scene {sid!r}, chart text such as \"{txt}\" is "
                       f"drawn {px} px tall, too small to read (under "
                       f"{TEXT_SIZE_FLOOR_PX:g} px): the chart is drawn wider than the screen "
                       "and scaled down")
                if sid in recipe_scenes:
                    renders.fail(msg + ". Copy the recipe again with " + recopy(sid)
                                 + " (from 0.15.13 recipes draw at the reader's width).")
                elif sid in figure_ids:
                    renders.note(
                        f"viewport {w}x{h}: in scene {sid!r}, figure text such as \"{txt}\" is "
                        f"shown {px} px tall, too small to read (under {TEXT_SIZE_FLOOR_PX:g} "
                        "px): the figure is wider than the screen and is scaled down. Give it a "
                        "second, narrower drawing for small screens: \"figure\": {\"src\": ..., "
                        "\"narrow\": ...} (build() draws one itself when you pass the "
                        "matplotlib figure, not a file).")
                else:
                    renders.note(msg + "; size the drawing from the mount's width "
                                 "(mount.getBoundingClientRect().width).")
            try:
                repeated = page.evaluate(REPEATED_TICKS_AUDIT_JS)
            except Exception:
                repeated = []
            for sid, txt, n in repeated:
                if sid in seen_ticks:
                    continue
                seen_ticks.add(sid)
                msg = (f"in scene {sid!r}, the axis prints \"{txt}\" on {n} ticks in a row, "
                       "so the reader cannot tell them apart: the tick format is coarser than the "
                       "ticks")
                if sid in recipe_scenes:
                    renders.fail(msg + ". Copy the recipe again with " + recopy(sid)
                                 + " (newer copies draw fewer ticks instead), or remove scene.config.tick_format.")
                else:
                    renders.note(msg + "; let the scale pick the format (x.tickFormat()).")
            try:
                shortened = page.evaluate(SHORTENED_AUDIT_JS)
            except Exception:
                shortened = []
            for sid, shown, full in shortened:
                if sid in current_recipes:
                    # Copying the recipe again would change nothing (#107).
                    advice = (f" — the scene already holds the current "
                              f"{scene_recipes.get(sid)} recipe, which keeps a margin around "
                              "its labels; shorten the name in the dataset if the cut hides "
                              "what a reader needs.")
                elif sid in recipe_scenes:
                    advice = (" — copy the recipe again with " + recopy(sid)
                              + ": the recipes as shipped cut a name only when it would "
                                "touch the next label or leave the chart.")
                else:
                    advice = "."
                renders.note(f"viewport {w}x{h}: in scene {sid!r}, the label \"{shown}\" is "
                             f"shortened although \"{full}\" fits" + advice)
            try:
                offchart = page.evaluate(OFFCHART_AUDIT_JS)
            except Exception:
                offchart = []
            for sid, what, px, *where in offchart:
                where = where[0] if where else ""
                msg = (f"viewport {w}x{h}: in scene {sid!r}, {what} runs {px} px outside its "
                       "chart and is cut off")
                if what.startswith("the label") and where in ("above", "below"):
                    # Too low or too high, not too long: a shorter name would
                    # not help (#125).
                    msg = (f"viewport {w}x{h}: in scene {sid!r}, {what} sits {px} px {where} "
                           "its chart and is cut off — labels crowded near the "
                           f"{'bottom' if where == 'below' else 'top'} edge were pushed past "
                           "it, so a shorter name would not help")
                    if sid in current_recipes:
                        renders.fail(msg + f". The scene holds the current "
                                     f"{scene_recipes.get(sid)} recipe, so this is a fault in "
                                     "dstory: please report it at "
                                     "https://github.com/dkedar7/dstory/issues.")
                    elif sid in recipe_scenes:
                        renders.fail(msg + ". Copy the recipe again with " + recopy(sid)
                                     + " (fixed in 0.18.0): recipes now keep their labels "
                                       "inside the chart.")
                    else:
                        renders.fail(msg + ". After moving labels apart, keep them within "
                                     "the plot: pull the last one back and move the others up.")
                elif what.startswith("the label") and sid in recipe_scenes:
                    renders.fail(msg + " — the label is too long for the space the chart "
                                 "leaves it. Shorten the name in the dataset, or, if this scene "
                                 "was copied before 0.15.10 (dot-timeline: 0.15.13), copy the "
                                 "recipe again with " + recopy(sid) + ": recipes now keep their "
                                 "labels inside the chart.")
                elif what.startswith("the label"):
                    renders.fail(msg + " — the label is too long for the space the chart "
                                 "leaves it. Shorten it, or move it inside the chart.")
                elif what.startswith("a line") and sid in recipe_scenes:
                    renders.fail(msg + " — the scale does not cover the data (a y axis pinned "
                                 "at 0 with negative values?). Copy the recipe again with "
                                 + recopy(sid) + ", or widen the domain.")
                elif what.startswith("a line"):
                    renders.fail(msg + " — the scale does not cover the data (a y axis pinned "
                                 "at 0 with negative values?). Widen the scale's domain.")
                else:
                    renders.note(msg + ". If it is decoration, ignore this.")
            try:
                squeezed = page.evaluate(SQUEEZE_AUDIT_JS)
            except Exception:
                squeezed = []
            if squeezed:
                words = [(sid, word) for sid, _, word in squeezed if word]
                renders.fail(f"viewport {w}x{h}: chart squeezed too narrow to read in scene(s) "
                             + ", ".join(f"{sid} ({px} px wide)" for sid, px, _ in squeezed)
                             + " — the layout leaves it no room at this width."
                             + "".join(f" Scene {sid!r} text has the long unbroken word "
                                       f"\"{word[:60]}\"; if custom CSS stops it wrapping, "
                                       "shorten it or let it break." for sid, word in words))
            try:
                shrunk = page.evaluate(SHRINK_AUDIT_JS)
            except Exception:
                shrunk = []
            if shrunk:
                renders.fail(f"viewport {w}x{h}: scene(s) "
                             + ", ".join(f"{sid} ({px} of {room} px)" for sid, px, room in shrunk)
                             + " shrink to fit their text instead of filling the column, so the "
                             "chart and its labels render too small. Re-run `dstory bundle` with "
                             "dstory 0.15.3 or later; if custom CSS sets the scene's width, "
                             "remove it.")
            if facts["svgCount"] == 0 and facts["canvasCount"] == 0:
                renders.note(f"viewport {w}x{h}: no SVG or Canvas charts detected.")

            for s in facts["colorSamples"]:
                fg = _parse_color(s["color"])
                bg = _parse_color(s["background"])
                if not fg or not bg:
                    continue
                ratio = _contrast_ratio(fg, bg)
                size  = float(re.match(r"([\d.]+)", s["fontSize"]).group(1))
                threshold = 3.0 if size >= 18 else 4.5
                if ratio < threshold:
                    extras.append(
                        f"viewport {w}x{h}: {s['selector']} contrast {ratio:.2f} "
                        f"(needs ≥ {threshold:.1f}). color={s['color']} bg={s['background']}"
                    )

            if w == 1440:
                try:
                    svg_samples = page.evaluate(SVG_CONTRAST_AUDIT_JS)
                except Exception as e:
                    svg_samples = []
                    extra_notes.append(f"chart contrast check skipped — {e}")
                for sid, kind, label, ratio, large, on in svg_samples:
                    what = (f'the chart label "{label}"' if kind == "text"
                            else f"a data line ({label})")
                    under = {"": "the chart background", "rect": "the bar it is drawn on",
                             "circle": "the circle it is drawn on"}.get(
                                 on, "the shape it is drawn on")
                    msg = f"scene {sid!r}: {what} has contrast {ratio:.2f}:1 against {under}"
                    if ratio < 3.0:
                        extras.append(msg + " (needs at least 3:1, WCAG 1.4.11) — readers can "
                                      "barely see it. " +
                                      ("Give the label a colour that stands out from it, or "
                                       "move the label off it." if on
                                       else "Pick a darker colour or another theme."))
                    elif kind == "text" and not large and ratio < 4.5:
                        extra_notes.append(msg + " (small text should reach 4.5:1).")
                try:
                    dimmed = page.evaluate(SVG_DIMMED_AUDIT_JS)
                except Exception as e:
                    dimmed = []
                    extra_notes.append(f"dimmed-label check skipped — {e}")
                for sid, label, ratio, opac, large, count in dimmed:
                    msg, fails = dimmed_label_message(
                        sid, label, ratio, opac, large, count,
                        recopy(sid) if sid in recipe_scenes else None)
                    (extras if fails else extra_notes).append(msg)
                try:
                    table_issues = page.evaluate(DATA_TABLE_AUDIT_JS)
                except Exception as e:
                    table_issues = None
                    extra_notes.append(f"data-table check skipped — {e}")
                for issue in table_issues or []:
                    extras.append(f"Data panel: {issue}")
                try:
                    explorer_issues = page.evaluate(EXPLORER_AUDIT_JS)
                except Exception as e:
                    explorer_issues = None
                    extra_notes.append(f"keyboard-explorer check skipped — {e}")
                for issue in explorer_issues or []:
                    extras.append(f"Chart explorer: {issue}")
                try:
                    listen_issues = page.evaluate(LISTEN_AUDIT_JS)
                except Exception as e:
                    listen_issues = None
                    extra_notes.append(f"Listen check skipped — {e}")
                for issue in listen_issues or []:
                    extras.append(f"Listen: {issue}")
                try:
                    missed = _pointer_audit(page)
                except Exception as e:
                    missed = []
                    extra_notes.append(f"pointer check skipped — {e}")
                for sid, what in missed:
                    extras.append(f"{sid}: a click or tap on its \"{what}\" control does not "
                                  "reach it (the chart is drawn over it). Re-run `dstory bundle` "
                                  "with dstory 0.15.8 or later; if custom CSS positions the "
                                  "chart, keep it off the Listen/Data row.")

            if facts["imgsWithoutAlt"] > 0:
                extras.append(f"viewport {w}x{h}: {facts['imgsWithoutAlt']} <img> without alt text.")

            if w == 1440 and facts.get("mountsWithoutAria", 0) > 0:
                extra_notes.append(
                    f"{facts['mountsWithoutAria']} chart mount(s) have no aria-label — "
                    "set scene.alt to describe each chart for screen readers."
                )

            # Slides mode keyboard nav check + bonus screenshots
            slide_screenshots: list[tuple[str, str]] = []
            try:
                slides = page.evaluate(SLIDES_AUDIT_JS)
                if slides:
                    if not slides["hasIndicator"]:
                        renders.fail(f"viewport {w}x{h}: slides mode but indicator missing.")
                    if not (slides["hasPrev"] and slides["hasNext"]):
                        renders.fail(f"viewport {w}x{h}: slides mode but prev/next buttons missing.")
                    page.evaluate("document.body.focus()")
                    before = page.evaluate("document.querySelector('[data-slide-indicator]')?.textContent || ''")
                    page.keyboard.press("ArrowRight"); page.wait_for_timeout(700)
                    page.keyboard.press("ArrowRight"); page.wait_for_timeout(700)
                    after = page.evaluate("document.querySelector('[data-slide-indicator]')?.textContent || ''")
                    if before == after:
                        renders.fail(f"viewport {w}x{h}: ArrowRight does not advance "
                                     f"(before={before!r}, after={after!r}).")
                    elif w == 1440:
                        sub = out_dir / f"{w}-slide-mid.png"
                        try:
                            page.screenshot(path=str(sub))
                            slide_screenshots.append((sub.name, after))
                        except Exception:
                            pass
                        for _ in range(4):
                            page.keyboard.press("ArrowRight"); page.wait_for_timeout(550)
                        deeper = page.evaluate("document.querySelector('[data-slide-indicator]')?.textContent || ''")
                        sub2 = out_dir / f"{w}-slide-deep.png"
                        try:
                            page.screenshot(path=str(sub2))
                            slide_screenshots.append((sub2.name, deeper))
                        except Exception:
                            pass
                    page.keyboard.press("ArrowLeft"); page.wait_for_timeout(700)
                    back = page.evaluate("document.querySelector('[data-slide-indicator]')?.textContent || ''")
                    if not slide_screenshots and back == after:
                        renders.fail(f"viewport {w}x{h}: ArrowLeft does not go back "
                                     f"(before={before!r}, after={after!r}, back={back!r}).")
            except Exception as e:
                renders.note(f"viewport {w}x{h}: slides keyboard-nav check skipped — {e}")

            try:
                receipts_audit = page.evaluate(RECEIPTS_AUDIT_JS)
            except Exception as e:
                receipts_audit = None
                renders.note(f"viewport {w}x{h}: receipts check skipped — {e}")
            r_fails, r_layout, r_notes = _receipt_findings(receipts_audit, receipt_values)
            for issue in r_fails:
                if issue not in seen_receipts:      # the same at every width: say it once
                    seen_receipts.add(issue)
                    renders.fail(f"Receipts: {issue}")
            for issue in r_layout:
                renders.fail(f"viewport {w}x{h}: {issue}")
            for note in r_notes:
                if note not in seen_receipts:
                    seen_receipts.add(note)
                    renders.note(f"Receipts: {note}")

            shot = out_dir / f"{w}.png"
            try:
                page.screenshot(path=str(shot), full_page=True)
                rel = shot
                visual.note(f"Screenshot saved: {rel}")
            except Exception as e:
                visual.note(f"Screenshot failed at {w}x{h}: {e}")

            for name, indicator in slide_screenshots:
                visual.note(f"Screenshot saved: {name} (indicator={indicator})")

            ctx.close()
        browser.close()

    return renders, visual, extras, extra_notes


# ---------- top-level API ----------

_BROWSER_STATUS: Optional[tuple[bool, str]] = None


def _off_event_loop(fn, *args, **kwargs):
    """Call fn, in a worker thread if this thread runs an asyncio loop.

    Playwright's sync API refuses to start inside a running event loop, which
    is exactly where Jupyter/IPython cells execute. A plain thread has no loop.
    """
    import asyncio
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return fn(*args, **kwargs)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=1) as ex:
        return ex.submit(fn, *args, **kwargs).result()


def _probe_browser() -> tuple[bool, str]:
    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except ImportError:
        return (False, 'Playwright not installed (pip install "dstory[vet]")')
    try:
        with sync_playwright() as p:
            p.chromium.launch().close()
        return (True, "")
    except Exception as e:  # missing Chromium, sandbox restrictions...
        first = (str(e).strip().splitlines() or ["unknown error"])[0]
        return (False, f"Chromium could not start ({first}); run `playwright install chromium`")


def browser_available() -> tuple[bool, str]:
    """(available, reason): can Playwright launch headless Chromium here?

    Cached per process: the first call launches and closes a browser once.
    """
    global _BROWSER_STATUS
    if _BROWSER_STATUS is None:
        _BROWSER_STATUS = _off_event_loop(_probe_browser)
    return _BROWSER_STATUS


def check_offline(html_text: str) -> tuple[list[str], list[str]]:
    """(issues, notes) for a file bundled with `--vendor`, which asks for a
    file that works with no network (#131, #30). A chart library still
    loaded from a CDN fails: offline, the file has no charts, and a reader
    with the network up would never show it, so the browser check cannot
    catch it. Fonts still loaded from Google are a note: offline, the text
    falls back to system fonts. A file bundled without `--vendor` is not
    judged here; `dstory bundle` says that it needs the network."""
    from .bundle import VENDOR_MARKER, _remote_script_hosts, _remote_style_hosts

    if VENDOR_MARKER not in html_text:
        return [], []
    issues, notes = [], []
    scripts = _remote_script_hosts(html_text)
    if scripts:
        issues.append(
            f"Bundled with --vendor to work offline, but the charts still load their libraries "
            f"from {' and '.join(scripts)}: opened with no network, the file shows no charts. "
            "Bundle again with the network up (`dstory bundle <project> --vendor`).")
    fonts = _remote_style_hosts(html_text)
    if fonts:
        notes.append(
            f"Bundled with --vendor, but the fonts still load from {' and '.join(fonts)}: "
            "offline, the text falls back to system fonts. Bundle again with the network up "
            "to inline them.")
    return issues, notes


def vet(
    html: str | Path,
    *,
    data: str | Path,
    browser: Optional[bool] = True,
    out_dir: Optional[Path] = None,
    strict: Optional[bool] = None,
) -> Report:
    """Vet a bundled story. Returns a typed Report.

    browser: True runs the headless-browser checks (needs the [vet] extra and
    Chromium); False skips them; None runs them when a browser is available
    and skips them otherwise. Skipped dimensions are flagged (`Report.skipped`).
    strict: True fails, instead of noting, any number or change in the text
    that no claim, data value or `plain_numbers` entry accounts for (#75).
    None (the default) follows data.json's `meta.vet.strict`.
    """
    html_path = Path(html).resolve()
    data_path = Path(data).resolve()
    if not html_path.exists():
        raise FileNotFoundError(f"html not found: {html_path}")
    if not data_path.exists():
        raise FileNotFoundError(f"data.json not found: {data_path}")

    html_text = html_path.read_text(encoding="utf-8")
    from .textio import read_text
    data_obj  = json.loads(read_text(data_path))

    fidelity  = check_data_fidelity(html_text, data_obj, strict=strict)
    check_bundle_matches_data(fidelity, html_text, data_obj)
    for issue in check_vizzu_overdraw(data_obj):
        fidelity.fail(issue)
    for issue in check_palette_reuse(html_text, data_obj):
        fidelity.fail(issue)
    for issue in check_vizzu_series(html_text, data_obj):
        fidelity.fail(issue)
    editorial = check_editorial(html_text, data_obj)
    a11y      = check_static_a11y(html_text, data_obj)
    figure_issues, figure_notes = check_figures(html_text, data_obj, data_path.parent)
    for issue in figure_issues + check_focus(html_text, data_obj):
        fidelity.fail(issue)
    for note in figure_notes:
        a11y.note(note)

    # A story with no scenes is a title and a sources list: nothing to read.
    # The check needs no browser, so the static pass makes it too (#130).
    scenes = data_obj.get("scenes") if isinstance(data_obj, dict) else None
    no_scenes = None if scenes else (
        "The story has no scenes, so a reader sees only its title and sources. "
        "Add a scene to data.json (`dstory scene <project> <id>`), or build from "
        "data with `dstory draft`.")

    skip_reason = "browser=False"
    if browser is None:
        browser, why = browser_available()
        if not browser:
            skip_reason = f"no browser available: {why}"

    if browser:
        # Default screenshots dir: <project>/vetting/screenshots/
        if out_dir is None:
            project = html_path.parent.parent  # .../slug/dist/story.html → .../slug
            out_dir = project / "vetting" / "screenshots"
        renders, visual, dynamic_extras, dynamic_notes = _off_event_loop(
            run_browser_checks, html_path, out_dir)
        for x in dynamic_extras:
            a11y.fail(x)
        for n in dynamic_notes:
            a11y.note(n)
    else:
        renders = Dimension("Renders correctly", skipped=True)
        renders.note(f"Skipped ({skip_reason}). Charts were NOT checked in a browser.")
        visual  = Dimension("Visual quality", skipped=True)
        visual.note(f"Skipped ({skip_reason}).")
    if no_scenes:
        # One plain message instead of "no scenes in DOM" at every viewport.
        renders.issues[:] = [i for i in renders.issues if not i.endswith("no scenes in DOM.")]
        renders.fail(no_scenes)
    offline_issues, offline_notes = check_offline(html_text)
    for issue in offline_issues:
        renders.fail(issue)
    for note in offline_notes:
        renders.note(note)

    report = Report(
        html_path=str(html_path),
        data_path=str(data_path),
        dimensions=[renders, fidelity, editorial, visual, a11y],
    )

    # Persist alongside screenshots if browser ran
    if browser and out_dir:
        report_path = out_dir.parent / "report.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report.to_json(), indent=2), encoding="utf-8")

    return report
