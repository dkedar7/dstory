"""Bring your own figure (#77): a matplotlib figure, or an SVG or PNG file,
as a scene.

A scene's `figure` names a picture inside the project:

    {"id": "trend", "headline": "Coal fell to under 1%",
     "figure": "figures/trend.svg", "alt": "Line chart: ..."}

`dstory.build()` also takes the figure object itself (matplotlib, seaborn,
plotnine) and saves it there as SVG with its text kept as text. At bundle
time the picture is inlined into the one HTML file:

- an SVG is cleaned (no script, no embedded HTML, nothing loaded from outside
  the file), its ids are made unique on the page, and its fonts and colours
  are restyled to the story's theme (`"restyle": false` keeps it as drawn);
- a PNG, JPEG, GIF or WebP becomes a data URI.

The reader's page carries it as an inert <template data-dstory-figure>, which
story.js puts into the scene's chart mount. The file in the project is never
changed: it stays exactly what you drew.
"""

from __future__ import annotations

import base64
import colorsys
import hashlib
import io
import re
import shutil
import warnings
from html import escape
from pathlib import Path
from typing import Any, Callable, Iterator, Optional
from xml.etree import ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
XML_NS = "http://www.w3.org/XML/1998/namespace"

RASTER_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                ".gif": "image/gif", ".webp": "image/webp", ".avif": "image/avif"}
FIGURE_SUFFIXES = (".svg", *RASTER_TYPES)
FIGURES_DIR = "figures"
# The reader's screen width under which the `narrow` picture is shown
# (story.css uses the same number).
NARROW_BELOW_PX = 560
# The width a figure object is drawn again at for phones: at 4.2 in, 10 pt
# labels are about 10 px on a 390 px screen. Narrower figures are left alone.
NARROW_WIDTH_IN = 4.2
PALETTE_SIZE = 7

# The colour cycles a plotting library hands out when the author chose no
# colours: matplotlib's "tab10" (C0..C9) and seaborn's "deep", each also as
# seaborn's bars and boxes draw them (saturation 0.75). A colour from one of
# these was the library's choice, so the restyle swaps it for the theme's
# categorical colour in the same position. Any other colour is the author's.
_TAB10 = ("#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd",
          "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf")
_DEEP = ("#4c72b0", "#dd8452", "#55a868", "#c44e52", "#8172b3",
         "#937860", "#da8bc3", "#8c8c8c", "#ccb974", "#64b5cd")


def _desaturate(hex_color: str, prop: float) -> str:
    """seaborn.desaturate: scale the HLS saturation, keep hue and lightness."""
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    return "#" + "".join(format(round(v * 255), "02x") for v in colorsys.hls_to_rgb(h, l, s * prop))


DEFAULT_CYCLE: dict[str, int] = {}
for _cycle in (_TAB10, _DEEP):
    for _i, _c in enumerate(_cycle):
        DEFAULT_CYCLE.setdefault(_c, _i)
        DEFAULT_CYCLE.setdefault(_desaturate(_c, 0.75), _i)

_NAMED_NEUTRALS = {"black": 0, "white": 255, "gray": 128, "grey": 128, "silver": 192,
                   "lightgray": 211, "lightgrey": 211, "darkgray": 169, "darkgrey": 169,
                   "dimgray": 105, "dimgrey": 105, "gainsboro": 220, "whitesmoke": 245}
_COLOR_PROPS = ("fill", "stroke", "stop-color", "flood-color", "lighting-color", "color")

# What an inlined figure may hold. Anything else is dropped with its content:
# a figure is a picture, so it cannot run code, embed HTML or animate a link
# into a script.
_ALLOWED = frozenset("""svg g defs path rect circle ellipse line polyline polygon text tspan
textPath use symbol clipPath mask pattern linearGradient radialGradient stop image marker
title desc style a switch filter""".split())
_WARN_REMOVED = frozenset("""script foreignObject iframe object embed audio video canvas
animate animateTransform animateMotion animateColor set handler listener""".split())
_ROOT_DROPPED = frozenset(("width", "height", "viewBox", "preserveAspectRatio", "x", "y",
                           "version", "baseProfile", "id"))
_KEEP_TEXT = frozenset(("text", "tspan", "textPath", "title", "desc", "style", "a"))
_URL_RE = re.compile(r"""url\(\s*(['"]?)([^)'"]*)\1\s*\)""")
_UNITS_PX = {"": 1.0, "px": 1.0, "pt": 96 / 72, "pc": 16.0, "in": 96.0,
             "cm": 96 / 2.54, "mm": 96 / 25.4}


class FigureError(ValueError):
    """A scene's figure cannot be used: the file is missing, is not a picture,
    sits outside the project, or is not a figure dstory can save."""


# ---------- figure objects (matplotlib and its family) ----------

def _mpl_figure(obj: Any) -> Any:
    """The matplotlib Figure behind `obj`, or None: a Figure, an Axes, an
    array of Axes (plt.subplots(2, 2)), a seaborn grid, or a plotnine plot."""
    if hasattr(obj, "savefig") and hasattr(obj, "get_size_inches"):
        return obj
    module = type(obj).__module__ or ""
    if module.startswith("plotnine") and hasattr(obj, "draw"):
        return _mpl_figure(obj.draw())
    for attr in ("figure", "fig"):                     # Axes, seaborn FacetGrid / PairGrid
        fig = getattr(obj, attr, None)
        if fig is not None and hasattr(fig, "savefig") and hasattr(fig, "get_size_inches"):
            return fig
    flat = getattr(obj, "flat", None)                  # a numpy array of Axes
    if flat is not None:
        for ax in flat:
            return _mpl_figure(ax)
    return None


def is_figure_object(obj: Any) -> bool:
    """True for anything `to_svg` can save (not a path or a dict)."""
    return not isinstance(obj, (str, Path, dict, bool)) and obj is not None


def wants_narrow(obj: Any) -> bool:
    """True when a figure object is wide enough that its text would be too
    small to read once scaled down to a phone."""
    fig = _mpl_figure(obj)
    return fig is not None and float(fig.get_size_inches()[0]) > NARROW_WIDTH_IN * 1.1


def to_svg(obj: Any, *, narrow: bool = False) -> str:
    """Save a matplotlib-family figure as SVG text, as Jupyter shows it
    (tight bounding box), with its text kept as text so it can be restyled,
    searched and read. The same figure always gives the same bytes.

    With `narrow`, the figure is drawn again 4.2 in wide (and no taller than
    1.3 times that) for phones: matplotlib lays it out afresh, so the labels
    keep their point size instead of shrinking with the picture. The figure
    is given its own size back afterwards."""
    fig = _mpl_figure(obj)
    if fig is None:
        raise FigureError(
            f"A scene's figure is a {type(obj).__name__}, which dstory cannot save. Pass a "
            "matplotlib Figure or Axes, a seaborn grid, a plotnine plot, or the path of an "
            "SVG or PNG file.")
    import matplotlib
    buf = io.BytesIO()
    size = tuple(float(x) for x in fig.get_size_inches())
    try:
        if narrow:
            fig.set_size_inches(NARROW_WIDTH_IN, min(size[1], 1.3 * NARROW_WIDTH_IN),
                                forward=False)
        with matplotlib.rc_context({"svg.fonttype": "none", "svg.hashsalt": "dstory"}):
            fig.savefig(buf, format="svg", bbox_inches="tight", metadata={"Date": None})
    finally:
        if narrow:
            fig.set_size_inches(*size, forward=False)
    return buf.getvalue().decode("utf-8")


# ---------- the scene's figure in data.json ----------

def figure_spec(value: Any) -> Optional[dict[str, Any]]:
    """`scene.figure` as {"src": ..., "narrow": ...}: a bare value is the
    src. None when the scene has no figure."""
    if value is None or (isinstance(value, str) and not value):
        return None
    if isinstance(value, dict):
        return {"src": value.get("src"), "narrow": value.get("narrow")}
    if hasattr(value, "src") and hasattr(value, "narrow"):      # schema.FigureSpec
        return {"src": value.src, "narrow": value.narrow}
    return {"src": value, "narrow": None}


def figure_scenes(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [s for s in data.get("scenes") or []
            if isinstance(s, dict) and figure_spec(s.get("figure"))]


def restyle_options(value: Any) -> dict[str, bool]:
    """`scene.restyle` as {"fonts", "ink", "palette"}: true or absent turns
    all three on, false turns them off, a dict sets them one by one."""
    if value is False:
        return {"fonts": False, "ink": False, "palette": False}
    out = {"fonts": True, "ink": True, "palette": True}
    if isinstance(value, dict):
        out.update({k: bool(v) for k, v in value.items() if k in out and v is not None})
    elif value is not None and not isinstance(value, bool):
        for k in out:
            v = getattr(value, k, None)
            if v is not None:
                out[k] = bool(v)
    return out


def path_issue(path: Any, where: str) -> Optional[str]:
    """Why `path` cannot be a figure, or None."""
    if not isinstance(path, str) or not path.strip():
        return f"{where} must be the path of an SVG or PNG file."
    suffix = Path(path).suffix.lower()
    if suffix == ".json":
        return (f"{where} {path!r} is a JSON spec. Altair and Plotly figures are not supported "
                "yet (#77, milestone 2); save the chart as SVG or PNG for now.")
    if suffix not in FIGURE_SUFFIXES:
        return (f"{where} {path!r} is not a picture dstory can inline. Use one of: "
                f"{', '.join(FIGURE_SUFFIXES)}.")
    return None


# ---------- build(): figure objects and outside files into the project ----------

def extract_figures(story: Any) -> tuple[Any, dict[str, dict[str, Any]]]:
    """Take the figure objects and file paths out of a story dict, so that it
    validates and the pictures can be written once the project exists.

    Returns (story, pending): `story` is a copy whose scenes name
    figures/<scene id>[.narrow].<ext>, and `pending` maps each of those paths
    to {"svg": text} (a saved figure object).

    A figure object wider than a phone is saved twice: as drawn, and drawn
    again narrow for phones. {"src": fig, "narrow": other_fig} uses your own
    narrow drawing, and {"src": fig, "narrow": False} makes none."""
    pending: dict[str, dict[str, Any]] = {}
    if not isinstance(story, dict) or not isinstance(story.get("scenes"), list):
        return story, pending
    scenes = []
    drawn: dict[int, str] = {}
    for sc in story["scenes"]:
        spec = figure_spec(sc.get("figure")) if isinstance(sc, dict) else None
        if not spec:
            scenes.append(sc)
            continue
        sid = str(sc.get("id") or "scene")
        out: dict[str, Any] = {}
        # pyplot draws on "the current figure", so a second plot made without a
        # new figure lands on the first one, and two scenes get one picture.
        fig = _mpl_figure(spec.get("src"))
        if fig is not None:
            if id(fig) in drawn:
                warnings.warn(
                    f"Scenes {drawn[id(fig)]!r} and {sid!r} were given the same matplotlib "
                    "figure, so they show the same picture. If that is not what you meant, "
                    "the second plot was drawn onto the first: start it with "
                    "`fig, ax = plt.subplots()` and plot on that `ax` (a pandas "
                    "`Series.plot()` draws on the current axes unless you pass `ax=`).",
                    stacklevel=3)
            drawn.setdefault(id(fig), sid)
        if (spec.get("narrow") is None and is_figure_object(spec.get("src"))
                and wants_narrow(spec["src"])):
            rel = f"{FIGURES_DIR}/{sid}.narrow.svg"
            pending[rel] = {"svg": to_svg(spec["src"], narrow=True)}
            out["narrow"] = rel
        for key, tag in (("src", ""), ("narrow", ".narrow")):
            value = spec.get(key)
            if value is None or value is False:
                continue
            if is_figure_object(value):
                rel = f"{FIGURES_DIR}/{sid}{tag}.svg"
                pending[rel] = {"svg": to_svg(value)}
                out[key] = rel
            elif isinstance(value, Path):
                out[key] = str(value)
            else:
                out[key] = value
        figure: Any = out if out.get("narrow") else out.get("src")
        scenes.append({**sc, "figure": figure})
    return {**story, "scenes": scenes}, pending


def place_figures(project: Path, story: Any, pending: dict[str, dict[str, Any]]) -> Any:
    """Write the pending pictures into <project>/figures/ and copy in any
    figure file named by a path outside the project. Returns the story (a
    validated Story) with every figure path relative to the project."""
    project = Path(project)
    for rel, item in pending.items():
        target = project / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(item["svg"], encoding="utf-8", newline="\n")
    for sc in story.scenes:
        spec = figure_spec(sc.figure)
        if not spec:
            continue
        moved: dict[str, Any] = {}
        for key, tag in (("src", ""), ("narrow", ".narrow")):
            value = spec.get(key)
            if isinstance(value, str) and value:
                moved[key] = _into_project(project, value, f"{sc.id}{tag}")
        if moved.get("narrow"):
            from .schema import FigureSpec
            sc.figure = FigureSpec(**moved)
        else:
            sc.figure = moved.get("src")
    return story


def _into_project(project: Path, value: str, stem: str) -> str:
    """A figure path as the project sees it. In build() a path is read from
    the working directory first (or as an absolute path): that file is copied
    to figures/<stem>.<ext>, unless it already sits inside the project. A
    path that only exists inside the project is kept as it is."""
    src = Path(value).expanduser()
    if not src.is_file():
        return value
    try:
        return src.resolve().relative_to(project.resolve()).as_posix()
    except ValueError:
        pass
    rel = f"{FIGURES_DIR}/{stem}{src.suffix.lower()}"
    target = project / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, target)
    return rel


# ---------- colours ----------

def _parse_rgb(value: str) -> Optional[tuple[int, int, int]]:
    v = value.strip().lower()
    if v in _NAMED_NEUTRALS:
        return (_NAMED_NEUTRALS[v],) * 3
    m = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", v)
    if m:
        h = m.group(1)
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    m = re.fullmatch(r"rgb\(\s*([\d.]+%?)\s*[, ]\s*([\d.]+%?)\s*[, ]\s*([\d.]+%?)\s*\)", v)
    if m:
        out = []
        for part in m.groups():
            n = float(part[:-1]) * 2.55 if part.endswith("%") else float(part)
            out.append(max(0, min(255, round(n))))
        return out[0], out[1], out[2]
    return None


def _cycle_index(value: str) -> Optional[int]:
    """Position of a colour in a library's default cycle, greys aside."""
    rgb = _parse_rgb(value)
    if rgb is None or max(rgb) - min(rgb) <= 16:
        return None
    return DEFAULT_CYCLE.get("#%02x%02x%02x" % rgb)


def themed_color(value: str, *, ink: bool = True, palette: bool = True) -> Optional[str]:
    """The theme's colour for `value`, or None to keep it as drawn.

    - black, white and the greys between follow the theme: black is the
      theme's ink, white the surface the chart sits on, a grey the mix of the
      two in the same proportion (so a dark theme turns the figure dark);
    - a colour from matplotlib's or seaborn's default cycle becomes the
      theme's categorical colour in the same position;
    - any other colour is one the author chose, and is kept."""
    rgb = _parse_rgb(value)
    if rgb is None:
        return None
    if max(rgb) - min(rgb) <= 16:
        if not ink:
            return None
        light = round(sum(rgb) / 3 / 255 * 100)
        if light <= 3:
            return "var(--figure-ink)"
        if light >= 97:
            return "var(--figure-bg)"
        return f"color-mix(in srgb, var(--figure-bg) {light}%, var(--figure-ink))"
    i = DEFAULT_CYCLE.get("#%02x%02x%02x" % rgb)
    if palette and i is not None and i < PALETTE_SIZE:
        return f"var(--cat-{i + 1})"
    return None


def _split_declarations(css: str) -> list[str]:
    """Split a style attribute on ";", leaving url(data:...;base64) whole."""
    out, depth, start = [], 0, 0
    for i, ch in enumerate(css):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == ";" and depth == 0:
            out.append(css[start:i])
            start = i + 1
    out.append(css[start:])
    return [d for d in out if d.strip()]


_STYLE_COLOR_RE = re.compile(
    r"(?P<prop>(?<![\w-])(?:" + "|".join(_COLOR_PROPS) + r"))(?P<sep>\s*:\s*)"
    r"(?P<val>#[0-9a-fA-F]{3,8}\b|rgb\([^)]*\)|[a-zA-Z]+)")


def _walk_colors(root: ET.Element, fn: Callable[[str], Optional[str]]) -> None:
    """Call fn on every colour in the figure (presentation attributes, style
    attributes, <style> blocks) and write back whatever it returns."""
    for el in root.iter():
        if _local(el.tag) == "style":
            def repl(m: "re.Match[str]") -> str:
                new = fn(m.group("val"))
                return m.group(0) if new is None else m.group("prop") + m.group("sep") + new
            el.text = _STYLE_COLOR_RE.sub(repl, el.text or "")
            continue
        for prop in _COLOR_PROPS:
            if prop in el.attrib:
                new = fn(el.attrib[prop])
                if new is not None:
                    el.attrib[prop] = new
        style = el.attrib.get("style")
        if style:
            parts = []
            for decl in _split_declarations(style):
                name, sep, val = decl.partition(":")
                if sep and name.strip().lower() in _COLOR_PROPS:
                    new = fn(val.strip())
                    if new is not None:
                        decl = f"{name.strip()}: {new}"
                parts.append(decl.strip())
            el.attrib["style"] = "; ".join(parts)


# ---------- cleaning an SVG ----------

def _local(tag: Any) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _namespace(tag: str) -> str:
    return tag[1:].split("}", 1)[0] if tag.startswith("{") else ""


def _drop(parent: ET.Element, child: ET.Element) -> None:
    """Remove `child`, keeping the text that followed it."""
    tail = child.tail or ""
    kids = list(parent)
    i = kids.index(child)
    if tail:
        if i == 0:
            parent.text = (parent.text or "") + tail
        else:
            kids[i - 1].tail = (kids[i - 1].tail or "") + tail
    parent.remove(child)


def _bare(url: str) -> str:
    """A URL as a browser reads it: tabs and newlines dropped, leading
    controls and spaces stripped."""
    return re.sub(r"[\t\n\r]", "", url).lstrip("".join(map(chr, range(0x21))))


def _escapes_scope(css: str) -> bool:
    """True when a stylesheet closes a block it never opened. The figure's
    stylesheet is nested under the figure's id; a stray "}" would end that
    block early and let the rest restyle the whole page."""
    bare = re.sub(r"/\*.*?(?:\*/|$)", "", css, flags=re.S)
    bare = re.sub(r"""(["'])(?:\\.|(?!\1).)*(?:\1|$)""", "", bare, flags=re.S)
    depth = 0
    for ch in bare:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return True
    return False


def _clean_css(css: str, notes: dict[str, set]) -> str:
    """CSS that loads nothing from outside the file."""
    if re.search(r"@import", css, re.I):
        notes["outside"].add("@import")
        css = re.sub(r"@import[^;]*;?", "", css, flags=re.I)
    css = re.sub(r"(?:behavior|-moz-binding)\s*:[^;}]*;?", "", css, flags=re.I)

    def repl(m: "re.Match[str]") -> str:
        target = _bare(m.group(2))
        if target.startswith("#") or target.lower().startswith("data:"):
            return m.group(0)
        notes["outside"].add(target[:60])
        return "none"
    return _URL_RE.sub(repl, css)


def _clean(el: ET.Element, notes: dict[str, set]) -> None:
    for child in list(el):
        name = _local(child.tag)
        ok = (isinstance(child.tag, str) and _namespace(child.tag) in ("", SVG_NS)
              and (name in _ALLOWED or re.fullmatch(r"fe[A-Z]\w*", name)))
        if ok and not _clean_attrs(child, name, notes):
            ok = False
        if not ok:
            if name in _WARN_REMOVED:
                notes["removed"].add(name)
            _drop(el, child)
            continue
        if name == "style":
            css = _clean_css("".join(child.itertext()), notes)
            if _escapes_scope(css):
                notes["removed"].add("style")
                _drop(el, child)
                continue
            for sub in list(child):
                child.remove(sub)
            child.text = css
        elif name in ("title", "desc"):
            # A browser reads what is inside these as HTML: keep the words only.
            words = "".join(child.itertext())
            for sub in list(child):
                child.remove(sub)
            child.text = words
        _clean(child, notes)


def _clean_attrs(el: ET.Element, name: str, notes: dict[str, set]) -> bool:
    """Rewrite the element's attributes under their serialised names, without
    event handlers, foreign namespaces or links that load or run anything.
    False when the element itself has to go (it loads an outside file)."""
    attrs: dict[str, str] = {}
    for key, value in el.attrib.items():
        ns, local = _namespace(key), _local(key)
        if ns == XLINK_NS:
            out = "xlink:" + local
        elif ns == XML_NS:
            if local not in ("space", "lang"):
                continue                              # xml:base would re-point every link
            out = "xml:" + local
        elif ns in ("", SVG_NS):
            out = local
        else:
            continue                                  # inkscape:, sodipodi:, ...
        if local.lower().startswith("on") or not re.fullmatch(r"[A-Za-z_][\w.:-]*", out):
            continue
        if local == "href":
            target = _bare(value)
            if name == "a":
                if not re.match(r"(?:https?:|mailto:|#)", target, re.I):
                    continue
            elif name in ("image", "feImage"):
                if not re.match(r"data:image/", target, re.I):
                    notes["outside"].add(target[:60])
                    return False
            elif not target.startswith("#"):
                notes["outside"].add(target[:60])
                if name == "use":
                    return False
                continue
        elif local == "style":
            value = _clean_css(value, notes)
        elif "url(" in value.lower():
            value = _clean_css(value, notes)
        attrs[out] = value
    el.attrib.clear()
    el.attrib.update(attrs)
    return True


def _prefix_ids(root: ET.Element, prefix: str) -> None:
    """Make every id unique on the page: two figures both have a "patch_1",
    and a clip path found in the wrong figure cuts the wrong shape."""
    ids = {el.attrib["id"] for el in root.iter() if el.attrib.get("id")}
    if not ids:
        return
    new = lambda i: f"{prefix}-{i}"  # noqa: E731

    def urls(text: str) -> str:
        def repl(m: "re.Match[str]") -> str:
            target = m.group(2).strip()
            if target.startswith("#") and target[1:] in ids:
                return f"url(#{new(target[1:])})"
            return m.group(0)
        return _URL_RE.sub(repl, text)

    for el in root.iter():
        if _local(el.tag) == "style":
            el.text = urls(el.text or "")
        for key, value in list(el.attrib.items()):
            if key == "id":
                el.attrib[key] = new(value)
            elif key in ("href", "xlink:href"):
                if value.strip().startswith("#") and value.strip()[1:] in ids:
                    el.attrib[key] = "#" + new(value.strip()[1:])
            elif key in ("aria-labelledby", "aria-describedby"):
                el.attrib[key] = " ".join(new(i) if i in ids else i for i in value.split())
            elif "url(" in value:
                el.attrib[key] = urls(value)


def _length_px(value: Optional[str]) -> Optional[float]:
    m = re.fullmatch(r"\s*([\d.]+(?:e-?\d+)?)\s*([a-z%]*)\s*", value or "", re.I)
    if not m or m.group(2).lower() not in _UNITS_PX:
        return None
    try:
        return float(m.group(1)) * _UNITS_PX[m.group(2).lower()]
    except ValueError:
        return None


def _drop_font_families(root: ET.Element) -> None:
    """With the fonts restyle on, the figure's text inherits the story's body
    font, so the families the figure names are dropped (matplotlib repeats a
    ten-font fallback list on every label)."""
    for el in root.iter():
        el.attrib.pop("font-family", None)
        style = el.attrib.get("style")
        if not style or "font" not in style:
            continue
        parts = []
        for decl in _split_declarations(style):
            name, sep, val = decl.partition(":")
            prop = name.strip().lower()
            if prop == "font-family":
                continue
            if prop == "font" and sep:
                # "italic bold 12px/1.2 'DejaVu Sans', sans-serif": keep what
                # comes before the family as longhands.
                m = re.match(r"\s*(?P<pre>.*?)(?P<size>[\d.]+(?:px|pt|em|rem|%))(?:/\S+)?\s+\S", val)
                if m:
                    pre = m.group("pre").split()
                    parts.append(f"font-size: {m.group('size')}")
                    if any(w in ("italic", "oblique") for w in pre):
                        parts.append("font-style: italic")
                    weight = next((w for w in pre if w in ("bold", "bolder", "lighter")
                                   or w.isdigit()), None)
                    if weight:
                        parts.append(f"font-weight: {weight}")
                    continue
            parts.append(decl.strip())
        if parts:
            el.attrib["style"] = "; ".join(parts)
        else:
            del el.attrib["style"]


def _attr(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _num(x: float) -> str:
    return f"{x:.2f}".rstrip("0").rstrip(".")


def _serialise(el: ET.Element, out: list[str], keep_space: bool = False) -> None:
    name = _local(el.tag)
    keep = keep_space or name in _KEEP_TEXT
    out.append("<" + name)
    for key, value in el.attrib.items():
        if key == "d" or key == "points":
            value = " ".join(value.split())
        out.append(f' {key}="{_attr(value)}"')
    text = el.text or ""
    kids = list(el)
    if not kids and not (text if keep else text.strip()):
        out.append("/>")
        return
    out.append(">")
    if keep or text.strip():
        out.append(escape(text, quote=False))
    for kid in kids:
        _serialise(kid, out, keep)
        tail = kid.tail or ""
        if keep or tail.strip():
            out.append(escape(tail, quote=False))
    out.append(f"</{name}>")


def process_svg(source: bytes | str, scene_id: str, *, restyle: Any = None,
                variant: str = "") -> tuple[str, dict[str, Any]]:
    """An SVG file as the markup the bundle carries, and what was done to it.

    Returns (markup, info). info: "removed" (element names dropped because a
    figure may not hold them), "outside" (references to files outside the
    SVG, which were cut so the story stays one file), "text" (number of text
    elements), "text_as_shapes" (a matplotlib figure saved with its text
    drawn as outlines), "width_px" (the size it was drawn at) and "palette"
    ("theme", "kept" when the figure uses more default colours than the
    theme has, or "off")."""
    raw = source.encode("utf-8") if isinstance(source, str) else source
    if re.search(rb"<!ENTITY", raw, re.I):
        raise FigureError("The SVG declares XML entities, which dstory does not expand. "
                          "Save it again without a DTD.")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as e:
        raise FigureError(f"The file is not well-formed SVG ({e}).") from None
    if _local(root.tag) != "svg":
        raise FigureError(f"The file's root element is <{_local(root.tag)}>, not <svg>.")

    notes: dict[str, set] = {"removed": set(), "outside": set()}
    _clean_attrs(root, "svg", notes)
    _clean(root, notes)

    prefix = "fig-" + scene_id + ("-" + variant if variant else "")
    old = dict(root.attrib)
    _prefix_ids(root, prefix)

    # Size: keep the viewBox, drop the fixed width and height, and remember
    # the width the author drew it at (CSS never shows it larger in a story).
    width, height = _length_px(old.get("width")), _length_px(old.get("height"))
    view_box = old.get("viewBox")
    box = [float(x) for x in re.split(r"[\s,]+", view_box.strip())] if view_box else []
    if len(box) != 4 or box[2] <= 0 or box[3] <= 0:
        if not (width and height):
            raise FigureError("The SVG has no viewBox and no width and height, so it cannot "
                              "be scaled to the page.")
        box = [0.0, 0.0, width, height]
    natural = width or box[2]

    opts = restyle_options(restyle)
    palette = "off"
    if opts["palette"]:
        used: set[int] = set()
        _walk_colors(root, lambda v: used.add(i) if (i := _cycle_index(v)) is not None else None)
        # More series colours than the theme has: swapping only some would
        # give two series one colour, so the figure keeps all of its own.
        palette = "kept" if any(i >= PALETTE_SIZE for i in used) else "theme"
    if opts["ink"] or palette == "theme":
        _walk_colors(root, lambda v: themed_color(v, ink=opts["ink"], palette=palette == "theme"))

    if opts["fonts"]:
        _drop_font_families(root)

    texts = sum(1 for el in root.iter() if _local(el.tag) == "text")
    mpl_text_groups = any(str(el.attrib.get("id", "")).startswith(prefix + "-text_")
                          for el in root.iter())

    # Whatever the old root carried for its children (a class its stylesheet
    # names, fill="none", a font) moves to a group inside the new root.
    carried = {k: v for k, v in root.attrib.items()
               if k not in _ROOT_DROPPED and not k.startswith("xmlns")}
    kids = list(root)
    for kid in kids:
        root.remove(kid)
    text_before = root.text
    root.text = None
    root.attrib.clear()
    classes = ["figure"] + [f"figure--{k}" for k in ("ink", "fonts") if opts[k]]
    if variant:
        classes.append(f"figure--{variant}")
    root.attrib.update({"class": " ".join(classes), "id": prefix, "data-figure": scene_id,
                        "viewBox": " ".join(_num(x) for x in box),
                        "style": f"--figure-w: {_num(natural)}px"})
    if old.get("preserveAspectRatio"):
        root.attrib["preserveAspectRatio"] = old["preserveAspectRatio"]
    holder = root
    if carried:
        holder = ET.SubElement(root, "g", carried)
    holder.text = text_before
    # A stylesheet inside the figure would restyle the whole page; nesting it
    # under the figure's id keeps it to this figure.
    for kid in kids:
        holder.append(kid)
    for el in root.iter():
        if _local(el.tag) == "style" and (el.text or "").strip():
            el.text = f"#{prefix} {{ {el.text.strip()} }}"

    out: list[str] = []
    _serialise(root, out)
    info = {"removed": sorted(notes["removed"]), "outside": sorted(notes["outside"]),
            "text": texts, "text_as_shapes": texts == 0 and mpl_text_groups,
            "width_px": natural, "palette": palette}
    return "".join(out), info


# ---------- bundle ----------

def _inside(p: Path, base: Path) -> bool:
    base = base.resolve()
    return p == base or base in p.parents


def file_digest(path: Path) -> str:
    """A short hash of a figure file. An SVG is hashed with its line ends
    normalised, so a checkout that rewrites them does not look like a change."""
    data = path.read_bytes()
    if path.suffix.lower() == ".svg":
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()[:16]


def _figure_file(project: Path, rel: Any, sid: str, key: str) -> Path:
    where = f"Scene {sid!r} figure" + ("" if key == "src" else ".narrow")
    issue = path_issue(rel, where)
    if issue:
        raise FigureError(issue)
    p = (project / rel).resolve()
    if not _inside(p, project):
        raise FigureError(f"{where} {rel!r} is outside the project, so it was not inlined. "
                          "Copy it into the project folder and name it from there.")
    if not p.is_file():
        raise FigureError(f"{where} {rel!r} was not found in {project.name}/. The scene would "
                          "be blank. Check the path (it is relative to the project folder).")
    return p


def bundle_figures(project: Path, data: dict[str, Any], warnings: list[str]) -> tuple[str, int]:
    """The <template> elements that carry every figure scene's picture into
    the bundle, and how many pictures were inlined. Raises FigureError when a
    figure cannot be shipped; nothing is written in that case."""
    project = Path(project)
    blocks: list[str] = []
    count = 0
    for sc in figure_scenes(data):
        sid = str(sc.get("id", "?"))
        spec = figure_spec(sc.get("figure")) or {}
        has_narrow = bool(spec.get("narrow"))
        parts: list[str] = []
        digests: list[str] = []
        shapes = False
        for key, variant in (("src", "wide" if has_narrow else ""), ("narrow", "narrow")):
            rel = spec.get(key)
            if rel is None or (key == "narrow" and not rel):
                continue
            path = _figure_file(project, rel, sid, key)
            digests.append(file_digest(path))
            count += 1
            if path.suffix.lower() == ".svg":
                try:
                    markup, info = process_svg(path.read_bytes(), sid, restyle=sc.get("restyle"),
                                               variant=variant)
                except FigureError as e:
                    raise FigureError(f"Scene {sid!r} figure {rel!r}: {e}") from None
                parts.append(markup)
                shapes = shapes or info["text_as_shapes"]
                if info["removed"]:
                    warnings.append(
                        f"Scene {sid!r} figure {rel!r}: removed "
                        + ", ".join(f"<{n}>" for n in info["removed"])
                        + ". A figure is a picture: it cannot run code, embed HTML or animate.")
                if info["outside"]:
                    warnings.append(
                        f"Scene {sid!r} figure {rel!r} loads files from outside itself "
                        f"({', '.join(info['outside'][:3])}). They were cut so the story "
                        "stays one file; embed them in the SVG instead.")
                if info["palette"] == "kept":
                    warnings.append(
                        f"Scene {sid!r} figure {rel!r} uses more default series colours than "
                        f"the theme has ({PALETTE_SIZE}), so its series keep their own colours.")
            else:
                mime = RASTER_TYPES[path.suffix.lower()]
                b64 = base64.b64encode(path.read_bytes()).decode("ascii")
                cls = "figure" + (f" figure--{variant}" if variant else "")
                # The mount carries the alt text (role="img"); the picture
                # repeats it so it is never an image without one. Behind a
                # bleed scene's headline a picture with no alt is decoration.
                alt = sc.get("alt") if isinstance(sc.get("alt"), str) else ""
                role = ' role="presentation"' if not alt and sc.get("kind") == "bleed" else ""
                parts.append(f'<img class="{cls}" data-figure="{escape(sid, quote=True)}" '
                             f'alt="{escape(alt, quote=True)}"{role} '
                             f'src="data:{mime};base64,{b64}">')
        text_attr = ' data-text="shapes"' if shapes else ""
        blocks.append(f'<template data-dstory-figure="{escape(sid, quote=True)}" '
                      f'data-sha="{"-".join(digests)}"{text_attr}>{"".join(parts)}</template>')
    return "\n".join(blocks), count


# ---------- what the vetter reads back from a bundle ----------

_TEMPLATE_RE = re.compile(
    r'<template data-dstory-figure="(?P<id>[^"]*)" data-sha="(?P<sha>[^"]*)"(?P<rest>[^>]*)>')


def bundled_figures(html: str) -> dict[str, dict[str, Any]]:
    """{scene id: {"sha": [...], "text_as_shapes": bool}} for every figure
    the bundle carries."""
    from html import unescape
    out: dict[str, dict[str, Any]] = {}
    for m in _TEMPLATE_RE.finditer(html):
        out[unescape(m.group("id"))] = {
            "sha": [s for s in m.group("sha").split("-") if s],
            "text_as_shapes": 'data-text="shapes"' in m.group("rest"),
        }
    return out


def iter_figure_paths(scene: dict[str, Any]) -> Iterator[tuple[str, str]]:
    """(key, path) for the scene's src and, when it has one, its narrow."""
    spec = figure_spec(scene.get("figure")) or {}
    for key in ("src", "narrow"):
        if isinstance(spec.get(key), str) and spec[key]:
            yield key, spec[key]
