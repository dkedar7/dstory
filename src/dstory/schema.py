"""Pydantic models for data.json — validate structure before bundle, surface
schema drift at author time rather than at vet time.
"""

from __future__ import annotations

import difflib
import re
from typing import Any, Collection, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator


SceneKind = Literal["simple", "scrolly", "bleed", "pinned", "vizzu", "custom", "focus"]
Mode      = Literal["scroll", "slides"]
Audience  = Literal["executive", "general-public", "technical-peer", "student", "policymaker"]
Width     = Literal["narrow", "default", "wide", "full"]


class Source(BaseModel):
    """One entry in meta.sources: {"name": "IEA", "url": "https://...",
    "accessed": "2026-12-01"}. Only the name is required, and a plain string
    is read as the name (#83)."""
    model_config = ConfigDict(extra="forbid")
    name: str
    url: Optional[str] = None
    accessed: Optional[str] = None


def source_dict(src: Any) -> Any:
    """A source as a dict: a plain string is its name ("IEA World Energy
    Outlook 2024"), and a bare web address is both the name and the link.
    Anything else is returned as it is."""
    if not isinstance(src, str):
        return src
    s = src.strip()
    if re.fullmatch(r"https?://\S+", s, re.I):
        return {"name": s, "url": s}
    return {"name": s}


class A11yOptions(BaseModel):
    """The reader-facing data layer under each chart, and the receipts on the
    numbers in the text. Every option defaults to on; set one to false in
    meta.a11y (whole story) or scene.a11y (one scene)."""
    model_config = ConfigDict(extra="forbid")
    table: Optional[bool] = None      # a "Data" disclosure with an accessible <table>
    download: Optional[bool] = None   # a "Download CSV" link built from the inlined rows
    explorer: Optional[bool] = None   # keyboard chart explorer + aria-live readout
    sonify: Optional[bool] = None     # a "Listen" button that plays each series as tones
    receipts: Optional[bool] = None   # a claim's figure is a link to its rows and arithmetic (#76)


class FigureSpec(BaseModel):
    """A scene's figure with a second drawing for phones (#77):
    {"src": "figures/trend.svg", "narrow": "figures/trend.narrow.svg"}. The
    narrow one is shown on screens under 560 px wide."""
    model_config = ConfigDict(extra="forbid")
    src: str
    narrow: Optional[str] = None


class RestyleOptions(BaseModel):
    """What the theme restyle of an SVG figure covers; each defaults to on.
    fonts: the text uses the story's body font. ink: black, white and greys
    follow the theme's ink and surface. palette: colours from matplotlib's
    or seaborn's default cycle become the theme's categorical colours."""
    model_config = ConfigDict(extra="forbid")
    fonts: Optional[bool] = None
    ink: Optional[bool] = None
    palette: Optional[bool] = None


class VetOptions(BaseModel):
    """Per-story vetter settings (meta.vet)."""
    model_config = ConfigDict(extra="forbid")
    # Real copy the template-text check must leave alone, e.g. "Super Bowl XXX"
    # or "TBD" in a source note (#37). Matched case-insensitively.
    allow_text: list[str] = Field(default_factory=list)
    # Numbers that are not statistics, so the number check leaves them alone
    # in every scene (#75): a phrase ("Section 230", "the 1.5C target") or a
    # bare number (230).
    plain_numbers: list[Union[str, int, float]] = Field(default_factory=list)
    # Strict vetting for this story (#75): `bundle`, `build()` and `vet` fail,
    # rather than note, a number or a change in the text that nothing
    # accounts for. The same as `--strict` / `strict=True` on every run.
    strict: bool = False


class Meta(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    subtitle: Optional[str] = ""
    deck: Optional[str] = ""
    author: Optional[str] = ""
    published: Optional[str] = ""
    theme: str = "editorial-noir"
    audience: Audience = "general-public"
    mode: Mode = "scroll"
    sources: list[Source] = Field(default_factory=list)

    @field_validator("sources", mode="before")
    @classmethod
    def _plain_string_sources(cls, v: Any) -> Any:
        if isinstance(v, str):                 # "sources": "IEA"
            v = [v]
        return [source_dict(x) for x in v] if isinstance(v, list) else v

    # Language / direction — set on <html lang dir> at bundle time and runtime.
    # lang reaches screen readers and hyphenation; dir="rtl" flips the layout.
    lang: str = "en"
    dir: Literal["ltr", "rtl", "auto"] = "ltr"

    # Sharing — emitted as <meta name="description"> + Open Graph / Twitter
    # card tags at bundle time. description falls back to deck, then subtitle.
    # share_image must be an absolute URL (data URIs don't work for og:image).
    description: Optional[str] = ""
    share_image: Optional[str] = None

    # Full-bleed hero background image. A project-relative path is inlined as
    # a data URI at bundle time; an absolute URL is left as-is. Decorative —
    # the hero text carries the content, so no alt is needed.
    hero_image: Optional[str] = None

    # The data panel under every chart (table + CSV download); all on by default.
    a11y: Optional[A11yOptions] = None

    # Vetter settings for this story.
    vet: Optional[VetOptions] = None


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    id: str
    text: str
    value: Optional[float] = None
    # What `value` measures: "ratio" (after/before, 2.0 == doubled) or "pct"
    # (signed percent change, +50.0 == up 50%) or "pp" (signed change in
    # percentage points, for shares and rates). Omit for legacy claims; the
    # vetter then guesses (0..1 is a share, otherwise percent points).
    unit: Optional[Literal["ratio", "pct", "pp"]] = None
    scene: Optional[str] = None
    # How `value` follows from a dataset (see dstory.prep.claim_from), so the
    # bundler and vetter recompute it when the data changes (#38).
    from_: Optional[dict[str, Any]] = Field(default=None, alias="from")


class Annotation(BaseModel):
    model_config = ConfigDict(extra="allow")
    text: Optional[str] = None
    target: Optional[dict[str, Any]] = None


class Step(BaseModel):
    model_config = ConfigDict(extra="allow")
    headline: str
    commentary: Optional[str] = ""
    # custom step-state hint for the renderer; bar-steps reads a label or a list of them
    state: Optional[Union[str, list[str]]] = None

    # Focus scenes (#79): where the camera goes on this step. A target is a
    # CSS selector inside the figure's SVG ("#coal") or a box [x0, y0, x1, y1]
    # in fractions of the picture from its top left corner. The camera stays
    # where a step leaves it; "scale": 1 shows the whole picture again. Only a
    # focus scene reads these, so they are checked there (focus_issues) and
    # stay free for a scene script of your own elsewhere.
    zoom_to: Optional[Any] = None       # a target: the camera frames it
    pan_to: Optional[Any] = None        # [x, y]: the point the camera centres on
    scale: Optional[Any] = None         # 1 (the whole picture) to 12
    highlight: Optional[Any] = None     # a target or a list of selectors: the rest is dimmed


class VizzuChannelConfig(BaseModel):
    """A frame's chart configuration. Pass-through to Vizzu — `extra=allow`
    so future Vizzu options work without schema updates.
    """
    model_config = ConfigDict(extra="allow")
    channels: dict[str, Any]
    geometry: Optional[Literal["rectangle", "line", "area", "circle"]] = None
    title: Optional[str] = None


class VizzuFrame(BaseModel):
    model_config = ConfigDict(extra="forbid")
    headline: str
    commentary: Optional[str] = ""
    config: VizzuChannelConfig


class SeriesSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    type: Literal["dimension", "measure"] = "dimension"


class Scene(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    kind: SceneKind = "simple"
    headline: Optional[str] = ""
    commentary: Optional[str] = ""
    source_line: Optional[str] = ""
    dataset: Optional[str] = None

    # alt: text alternative for the chart, set as role="img" + aria-label on
    # the mount. One sentence stating what the chart shows AND the takeaway,
    # e.g. "Line chart: monthly users tripled from 1,000 to 2,900 over Q1."
    alt: Optional[str] = None

    # figure: a picture of your own as the scene's chart (#77): the project
    # path of an SVG, PNG, JPEG, GIF or WebP file ("figures/trend.svg"), or
    # {"src": ..., "narrow": ...} with a second drawing for phones. build()
    # also takes a matplotlib figure here and saves it for you. It is inlined
    # at bundle time; an SVG is restyled to the theme unless restyle is false
    # (or {"fonts": ..., "ink": ..., "palette": ...} to pick).
    figure: Optional[Union[str, FigureSpec]] = None
    restyle: Optional[Union[bool, RestyleOptions]] = None

    # Layout controls
    # width: per-scene column width override.
    #   "narrow" = ~36rem (intimate text), "default" = ~56rem, "wide" = ~78rem, "full" = 100vw
    width:  Width = "default"
    # chrome: when False, the scene is rendered without h2/p/source elements;
    #   the renderer owns the entire mount. Use for kinetic typography, custom
    #   layouts, or any scene where the package's defaults get in the way.
    chrome: bool = True

    # tooltip: false turns off the value shown when a reader points at a mark.
    tooltip: Optional[bool] = None

    # scrolly: list of step text panels (chart code is in scenes/<id>.js)
    steps: Optional[list[Step]] = None

    # vizzu: declarative frame sequence
    series: Optional[list[SeriesSpec]] = None
    frames: Optional[list[VizzuFrame]] = None
    style:  Optional[dict[str, Any]] = None
    duration: Optional[float] = None  # seconds

    # arbitrary scene-specific config
    annotation: Optional[Annotation] = None
    config: Optional[dict[str, Any]] = None

    # The data panel: per-scene overrides of meta.a11y, and which dataset
    # columns its table and CSV show (default: every column, in row order).
    a11y: Optional[A11yOptions] = None
    table_columns: Optional[list[str]] = None
    # How the table shows a numeric column: "raw" (no thousands separator, for
    # years, IDs and codes) or "number". Default: integer columns named like
    # year/id/code/fips/zip, or holding only values 1000-2999, are raw.
    table_format: Optional[dict[str, Literal["raw", "number"]]] = None

    # Numbers in this scene's text that are not statistics (#75): the number
    # check holds every number a reader sees against the scene's claims and
    # data, and leaves these alone. A phrase ("Section 230") or a bare number.
    plain_numbers: Optional[list[Union[str, int, float]]] = None

    @field_validator("id")
    @classmethod
    def _id_is_slug(cls, v: str) -> str:
        if not v or not all(c.isalnum() or c in "-_" for c in v):
            raise ValueError(f"Scene id {v!r} must be a slug (alphanumeric, hyphens, underscores).")
        return v


class Story(BaseModel):
    """The full data.json contract. Use Story.parse_file('data.json') to load
    and validate; .dict() / .model_dump_json() to serialize back."""
    model_config = ConfigDict(extra="forbid")
    meta: Meta
    claims: list[Claim] = Field(default_factory=list)
    scenes: list[Scene] = Field(default_factory=list)
    datasets: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)

    # Optional: additional CSS appended to story.css at bundle time.
    # Use for layout overrides that the package's defaults don't cover —
    # e.g. ".scene--my-custom { display: grid; ... }". Avoids the workflow
    # of writing to story.css after init() runs (which is fragile).
    extra_css: Optional[str] = None

    @field_validator("scenes")
    @classmethod
    def _unique_ids(cls, v: list[Scene]) -> list[Scene]:
        ids = [s.id for s in v]
        dups = {x for x in ids if ids.count(x) > 1}
        if dups:
            raise ValueError(f"Duplicate scene ids: {sorted(dups)}")
        return v

    def dataset_keys_in_use(self) -> set[str]:
        keys = set()
        for s in self.scenes:
            if s.dataset:
                keys.add(s.dataset)
        return keys

    def validate_dataset_refs(self, own_renderer: Collection[str] = ()) -> list[str]:
        """Return a list of issues: scenes referencing missing datasets, table
        columns or (Vizzu) series the dataset does not have. `own_renderer`
        names scenes drawn by the project's own script: such a script may
        build its columns itself, so its series are not held to the dataset."""
        issues = []
        for s in self.scenes:
            if s.dataset and s.dataset not in self.datasets:
                issues.append(f"Scene {s.id!r} references dataset {s.dataset!r} which is not in data.datasets.")
            elif s.dataset and (s.table_columns or s.table_format):
                rows = self.datasets.get(s.dataset) or []
                present = {k for r in rows if isinstance(r, dict) for k in r}
                for field, named in (("table_columns", s.table_columns or []),
                                     ("table_format", list(s.table_format or {}))):
                    missing = [c for c in named if c not in present]
                    if rows and missing:
                        issues.append(f"Scene {s.id!r} {field} {missing} are not columns of "
                                      f"dataset {s.dataset!r} (it has {sorted(present)}).")
            issues.extend(_figure_issues(s))
            issues.extend(focus_issues(s, s.id in own_renderer))
            issues.extend(vizzu_shape_issues(s, self.datasets, s.id in own_renderer))
            issues.extend(_vizzu_channel_issues(s))
            if s.id not in own_renderer:
                issues.extend(_vizzu_series_issues(s, self.datasets)[0])
        return issues


def _figure_issues(scene: "Scene") -> list[str]:
    """A figure that cannot be a scene's chart: on a Vizzu scene (which draws
    its own), or a file that is not a picture."""
    if scene.figure is None:
        return []
    from .figure import figure_spec, path_issue
    if scene.kind == "vizzu":
        return [f"Scene {scene.id!r} is kind 'vizzu' and has a figure. A Vizzu scene draws its "
                "own chart from series and frames; use kind 'simple' (or 'scrolly') for a figure."]
    spec = figure_spec(scene.figure) or {}
    issues = []
    for key in ("src", "narrow"):
        if spec.get(key) is not None:
            issue = path_issue(spec[key], f"Scene {scene.id!r} figure" + ("" if key == "src" else ".narrow"))
            if issue:
                issues.append(issue)
    return issues


FOCUS_MAX_SCALE = 12
_BOX_HELP = ("a box is [x0, y0, x1, y1]: fractions of the picture from its top left corner, "
             "0 to 1, with x0 < x1 and y0 < y1")


def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _focus_target_issue(v: Any, where: str, many: bool) -> Optional[str]:
    """Why `v` is not a target for a focus step, or None."""
    if isinstance(v, str):
        return None if v.strip() else f"{where} is empty. Name a part of the figure (\"#coal\")."
    if isinstance(v, list) and len(v) == 4 and all(_number(x) for x in v):
        x0, y0, x1, y1 = v
        if all(0 <= x <= 1 for x in v) and x0 < x1 and y0 < y1:
            return None
        return f"{where} is {v}, which is not a box on the picture: {_BOX_HELP}."
    if many and isinstance(v, list) and v and all(isinstance(x, str) and x.strip() for x in v):
        return None
    what = "a CSS selector, a list of them," if many else "a CSS selector"
    return (f"{where} is {v!r}. It is {what} inside the figure's SVG (\"#coal\") or a box: "
            f"{_BOX_HELP}.")


def focus_issues(scene: "Scene", own_renderer: bool = False) -> list[str]:
    """What stops a focus scene (#79) from showing what its steps say: no
    picture, no steps, a target that is not one, a pan at scale 1 (the whole
    picture is in view, so nothing moves), or a part named on a photo."""
    if scene.kind != "focus":
        return []
    from .figure import figure_spec
    who = f"Scene {scene.id!r}"
    out: list[str] = []
    if scene.figure is None and not own_renderer:
        out.append(f"{who} is kind 'focus' and has no figure. A focus scene moves a camera over "
                   "one picture: give it \"figure\": \"figures/map.svg\" (an SVG, PNG or JPEG in "
                   "the project).")
    if not scene.steps:
        out.append(f"{who} is kind 'focus' and has no steps. Each step is a panel of text that "
                   "moves the camera: \"zoom_to\": \"#north\", \"pan_to\": [0.6, 0.8] with "
                   "\"scale\": 2, or \"highlight\": [\"#north\"].")
        return out
    spec = figure_spec(scene.figure) or {}
    photo = isinstance(spec.get("src"), str) and not spec["src"].lower().endswith(".svg")
    scale = 1.0
    for i, st in enumerate(scene.steps, 1):
        where = f"{who} step {i}"
        z, p, s, h = st.zoom_to, st.pan_to, st.scale, st.highlight
        bad = len(out)
        if s is not None and not (_number(s) and 1 <= s <= FOCUS_MAX_SCALE):
            out.append(f"{where} scale is {s!r}. It is how close the camera is: 1 shows the "
                       f"whole picture, 2 is twice as close, up to {FOCUS_MAX_SCALE}.")
        if z is not None:
            issue = _focus_target_issue(z, f"{where} zoom_to", many=False)
            if issue:
                out.append(issue)
        if h is not None:
            issue = _focus_target_issue(h, f"{where} highlight", many=True)
            if issue:
                out.append(issue)
        if p is not None and not (isinstance(p, list) and len(p) == 2 and all(_number(x) for x in p)
                                  and all(0 <= x <= 1 for x in p)):
            out.append(f"{where} pan_to is {p!r}. It is the point the camera centres on, [x, y] "
                       "in fractions of the picture from its top left corner (0 to 1).")
        if photo:
            for key, v in (("zoom_to", z), ("highlight", h)):
                named = [v] if isinstance(v, str) else [x for x in v if isinstance(x, str)] \
                    if isinstance(v, list) else []
                if named:
                    out.append(f"{where} {key} names {named[0]!r}, but the figure is a photo "
                               f"({spec['src']}), which has no parts to name. Use a box: "
                               f"{_BOX_HELP}.")
        if len(out) > bad:
            continue
        if z is not None:
            scale = float(s) if s is not None else 2.0      # a zoom comes close
        elif s is not None:
            scale = float(s)
        if p is not None and scale <= 1:
            out.append(f"{where} pans at scale 1, where the whole picture is in view, so the "
                       "camera cannot move. Give the step a scale (2 is twice as close).")
    return out


def vizzu_channel_series(value: Any) -> list[str]:
    """Series names referenced by one Vizzu channel value.

    Accepts the forms Vizzu does: "name", ["a", "b"], {"set": ...}, None.
    Aggregator expressions such as "count()" are not series names and are skipped.
    """
    if value is None:
        return []
    if isinstance(value, dict):
        return vizzu_channel_series(value.get("set"))
    if isinstance(value, str):
        return [] if "(" in value else [value]
    if isinstance(value, (list, tuple)):
        out: list[str] = []
        for v in value:
            out.extend(vizzu_channel_series(v))
        return out
    return []


def _vizzu_channel_issues(scene: "Scene") -> list[str]:
    """A frame channel naming a series the scene doesn't declare fails in the
    browser ("series not found"); catch it at build time instead."""
    if scene.kind != "vizzu" or not scene.series or not scene.frames:
        return []
    declared = {sp.name for sp in scene.series}
    issues = []
    for i, frame in enumerate(scene.frames):
        for channel, value in (frame.config.channels or {}).items():
            for name in vizzu_channel_series(value):
                if name not in declared:
                    issues.append(
                        f"Scene {scene.id!r} frame {i + 1}: channel {channel!r} uses series "
                        f"{name!r}, which is not in the scene's series "
                        f"({', '.join(sorted(declared))})."
                    )
    return issues


def vizzu_shape_issues(scene: Any, datasets: dict[str, Any], own_script: bool = False
                       ) -> list[str]:
    """A Vizzu scene without what the runtime draws from (#101): no dataset,
    no series or no frames. It used to build, pass the static vet and show an
    empty box. Each message says what to write in data.json, with the
    dataset's own columns where they are known. A scene drawn by a script of
    its own needs only the dataset: without rows the runtime never calls it."""
    get = (lambda k: scene.get(k)) if isinstance(scene, dict) else (lambda k: getattr(scene, k, None))
    if get("kind") != "vizzu" or get("figure") is not None:
        return []
    who = f"Scene {get('id')!r} is kind 'vizzu' and has no"
    dataset = get("dataset") if isinstance(get("dataset"), str) else None
    issues: list[str] = []
    if not dataset:
        keys = sorted(k for k in datasets if isinstance(k, str)) if isinstance(datasets, dict) else []
        issues.append(f"{who} dataset. A Vizzu chart is drawn from rows: set \"dataset\" to a "
                      "key of data.datasets" + (f" ({', '.join(keys)})." if keys else "."))
    if own_script:
        return issues
    rows = datasets.get(dataset) if dataset and isinstance(datasets, dict) else None
    cols = dataset_columns(rows)
    numeric = [c for c in cols
               if all(isinstance(r.get(c), (int, float)) and not isinstance(r.get(c), bool)
                      for r in rows if isinstance(r, dict) and r.get(c) is not None)]
    declared = [sp.get("name") if isinstance(sp, dict) else getattr(sp, "name", None)
                for sp in (get("series") or [])]
    if not get("series"):
        if cols:
            entries = ", ".join(
                '{"name": "%s", "type": "%s"}' % (c, "measure" if c in numeric else "dimension")
                for c in cols[:6])
            issues.append(f"{who} series. List the columns the chart draws, for example "
                          f"\"series\": [{entries}].")
        else:
            issues.append(f"{who} series. List the columns the chart draws, as \"series\": "
                          '[{"name": "<column>", "type": "dimension"}, '
                          '{"name": "<column>", "type": "measure"}].')
    if not get("frames"):
        names = [n for n in declared if isinstance(n, str)] or cols
        x = next((c for c in names if c not in numeric), "<a dimension>")
        y = next((c for c in names if c in numeric), "<a measure>")
        issues.append(f"{who} frames. Add at least one, for example \"frames\": "
                      '[{"headline": "<what it shows>", "config": {"channels": '
                      '{"x": "%s", "y": "%s"}}}].' % (x, y))
    return issues


def dataset_columns(rows: Any) -> list[str]:
    """Every column of a dataset, in the order its rows first name them."""
    cols: list[str] = []
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict):
            for k in r:
                if k not in cols:
                    cols.append(k)
    return cols


def _not_a_column(what: str, name: str, dataset: str, cols: list[str]) -> str:
    close = difflib.get_close_matches(name, cols, n=1, cutoff=0.6)
    if not close:
        lower = {c.lower(): c for c in cols}
        close = [lower[name.lower()]] if name.lower() in lower else []
    hint = f" (did you mean {close[0]!r}?)" if close else ""
    return (f"{what} {name!r} is not a column of dataset {dataset!r}{hint}. "
            f"Columns: {', '.join(cols)}.")


def _vizzu_series_issues(scene: Any, datasets: dict[str, Any]) -> tuple[list[str], list[str]]:
    """(errors, warnings) for a Vizzu scene whose series names a column its
    dataset lacks (a typo: "valeu" for "value") (#84). The chart then stays
    blank in the browser. A series some frame draws is an error; one no frame
    uses only gets a warning, because the chart may still paint."""
    get = (lambda k: scene.get(k)) if isinstance(scene, dict) else (lambda k: getattr(scene, k, None))
    if get("kind") != "vizzu" or not get("series") or not get("dataset"):
        return [], []
    cols = dataset_columns(datasets.get(get("dataset")))
    if not cols:
        return [], []
    used: set[str] = set()
    for frame in get("frames") or []:
        config = frame.get("config") if isinstance(frame, dict) else frame.config
        channels = (config.get("channels") if isinstance(config, dict)
                    else getattr(config, "channels", None)) or {}
        for value in channels.values():
            used.update(vizzu_channel_series(value))
    errors: list[str] = []
    warnings: list[str] = []
    for sp in get("series"):
        name = sp.get("name") if isinstance(sp, dict) else sp.name
        if not isinstance(name, str) or name in cols:
            continue
        msg = _not_a_column(f"Scene {get('id')!r} series", name, get("dataset"), cols)
        (errors if name in used else warnings).append(msg)
    return errors, warnings


# The config keys of a cookbook recipe that name a dataset column.
RECIPE_COLUMN_KEYS = ("x", "y", "label", "start", "end", "series", "value", "group")


def column_hints(raw: dict[str, Any], recipes: Optional[dict[str, Optional[str]]] = None
                 ) -> list[str]:
    """Warnings for a column name that is not in the scene's dataset (#84):
    a Vizzu series no frame uses, and a cookbook recipe's column key
    ("y": "rent" where the data has "rents"). `recipes` maps a scene id to
    the recipe its script was copied from (None for a script of the author's
    own, which may read anything and is left alone)."""
    out: list[str] = []
    datasets = raw.get("datasets") if isinstance(raw.get("datasets"), dict) else {}
    recipes = recipes or {}
    for sc in raw.get("scenes") or []:
        if not isinstance(sc, dict) or not isinstance(sc.get("dataset"), str):
            continue
        sid = sc.get("id", "?")
        if sc.get("kind") == "vizzu":
            errors, warnings = _vizzu_series_issues(sc, datasets)
            # With a script of its own the scene is not refused, only warned.
            for msg in warnings + (errors if sid in recipes else []):
                out.append(msg + " The chart may stay blank.")
            continue
        if not recipes.get(sid) or not isinstance(sc.get("config"), dict):
            continue
        cols = dataset_columns(datasets.get(sc["dataset"]))
        if not cols:
            continue
        for key in RECIPE_COLUMN_KEYS:
            name = sc["config"].get(key)
            if isinstance(name, str) and name and name not in cols:
                out.append(_not_a_column(f"Scene {sid!r} config.{key}", name, sc["dataset"], cols)
                           + f" The {recipes[sid]} chart will not draw it.")
    return out


# Keys people reach for that aren't the field's name (#34). A scene allows
# extra keys (renderers may read their own), so a typo would otherwise vanish.
_SCENE_ALIASES = {"source": "source_line", "sources": "source_line", "source_note": "source_line",
                  "alt_text": "alt", "alttext": "alt", "description": "alt", "aria_label": "alt",
                  "title": "headline", "heading": "headline", "subtitle": "commentary",
                  "text": "commentary", "body": "commentary", "caption": "commentary",
                  "data": "dataset", "type": "kind", "step": "steps",
                  "image": "figure", "img": "figure", "fig": "figure", "picture": "figure",
                  "plot": "figure", "svg": "figure"}
_STEP_ALIASES = {"text": "commentary", "body": "commentary", "description": "commentary",
                 "caption": "commentary", "title": "headline", "heading": "headline"}


def _did_you_mean(key: str, fields: list[str], aliases: dict[str, str]) -> Optional[str]:
    if key in aliases and aliases[key] in fields:
        return aliases[key]
    close = difflib.get_close_matches(key.lower(), fields, n=1, cutoff=0.75)
    return close[0] if close else None


def unknown_key_hints(raw: dict[str, Any]) -> list[str]:
    """One warning per unknown scene or step key that looks like a mistyped
    field ("headine", "alt_text", "source"), with a did-you-mean. Keys that
    resemble no field are left alone: a custom renderer may read them."""
    out: list[str] = []
    scene_fields = sorted(Scene.model_fields)
    step_fields = sorted(Step.model_fields)
    for sc in raw.get("scenes") or []:
        if not isinstance(sc, dict):
            continue
        sid = sc.get("id", "?")
        if sc.get("kind") != "focus":
            camera = next((k for st in sc.get("steps") or [] if isinstance(st, dict)
                           for k in ("zoom_to", "pan_to", "highlight") if k in st), None)
            if camera:
                out.append(f"Scene {sid!r}: its steps have {camera!r}, which moves the camera "
                           "of a focus scene, and this scene is kind "
                           f"{sc.get('kind') or 'simple'!r}. Set \"kind\": \"focus\" for it to "
                           "move (unless a scene script of your own reads it).")
        for key in sc:
            if key in Scene.model_fields:
                continue
            hint = _did_you_mean(key, scene_fields, _SCENE_ALIASES)
            if hint and not sc.get(hint):
                out.append(f"Scene {sid!r}: unknown key {key!r} (did you mean {hint!r}?). "
                           "It is not shown to readers.")
        for i, st in enumerate(sc.get("steps") or []):
            if not isinstance(st, dict):
                continue
            for key in st:
                if key in Step.model_fields:
                    continue
                hint = _did_you_mean(key, step_fields, _STEP_ALIASES)
                if hint and not st.get(hint):
                    out.append(f"Scene {sid!r} step {i + 1}: unknown key {key!r} (did you mean "
                               f"{hint!r}?). It is not shown to readers.")
    return out
