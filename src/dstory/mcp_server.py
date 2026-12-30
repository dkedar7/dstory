"""`dstory mcp`: dstory as an MCP server over stdio (#21).

An AI assistant drafts a story from a data file, reads what is in it, adds
and edits scenes, registers the claims the prose makes, vets it, looks at it
and bundles it, and gets structured results back: which field of a request
was wrong, which claim drifted, which dimension failed, and a screenshot it
can see. The tools are thin wrappers over dstory.agent; this module only
adds the transport. Needs the [mcp] extra.
"""
from __future__ import annotations

import contextlib
import sys
from pathlib import Path
from typing import Any, Optional

from . import agent

try:  # the [mcp] extra; module-level so FastMCP can resolve the tool annotations
    from mcp.server.fastmcp import FastMCP, Image
except ImportError:  # pragma: no cover - `dstory mcp` prints an install hint
    FastMCP = Image = None

INSTRUCTIONS = """\
dstory turns a data file into a single HTML data story whose numbers are
checked against the data.

Start: draft_story on the user's file. It picks the charts, writes the text
from the data, bundles and vets.

Change it: get_story shows what is in the project (scenes, claims, the
columns of each dataset). add_scene, update_scene, remove_scene, set_claim
and set_meta edit it. Each one validates the request first: a wrong field
comes back as {"ok": false, "errors": [{"field", "message", ...}]} and
nothing is written, so correct that field and call again. Each one also
returns `fidelity`, the vetter's check of the text against the claims.

Every number the prose states should be a claim. Register it with set_claim
and `compute`, so dstory works the number out from the data, and write the
sentence with {phrase} or {value} so the words cannot drift from it.

Finish: bundle_story, then vet_story until `passed` is true, and
get_screenshot to look at a scene. Never hand back a story whose vet failed.
bundle_story with vendor=true writes a file that works with no network;
without it `self_contained` is false and `remote` lists the hosts it needs.
"""

ADD_SCENE = """\
Add a scene to a project: its entry in data.json, its rows, and its chart.

Pass `recipe` for a finished chart from the cookbook; its script is copied to
scenes/<id>.js and wired in. Give the scene its data as `rows` (a list of
objects), as `data_file` (a CSV, TSV, JSON, Parquet or Excel file under the
server root), or as `dataset` (the name of a dataset already in the story;
see get_story). A recipe reads named columns: when yours are named
differently, say which is which in `config` ({"label": "fuel", "start":
"y2014", "end": "y2024"}).

Recipes, with the rows each draws:
%s

Without `recipe` the scene is text only (headline and commentary), or, when
it has a dataset, gets a blank script for you to write. `kind` is simple,
scrolly, pinned, bleed, custom, vizzu or focus; a recipe sets it. `steps` is
the list of {"headline", "commentary"} panels of a scrolly or focus scene. A
focus scene moves a camera over a picture (fields={"figure":
"figures/map.svg"}): a step may "zoom_to" a target, "pan_to" [x, y] with a
"scale" (1 is the whole picture, up to 12), and "highlight" targets. A target
is a CSS selector inside the SVG ("#coal": an id it was drawn with) or a box
[x0, y0, x1, y1] in fractions of the picture from its top left. `after` is the
id of the scene to put it after (default: last). `fields` sets any other
scene field (width, annotation, series and frames for vizzu, ...).

Write `headline` as the finding and `alt` as one sentence saying what the
chart shows. Returns {"ok": true, scene, recipe: {documentation}, wrote,
warnings, fidelity}, or {"ok": false, errors: [{field, message, ...}]} with
nothing written.
"""


def _recipe_lines() -> str:
    from .cookbook import list_recipes, recipe_header

    lines = []
    for r in list_recipes():
        rows = next((ln.split(":", 1)[1].strip() for ln in recipe_header(r.name).splitlines()
                     if ln.startswith("Dataset rows")), "")
        lines.append(f"- {r.name} ({r.kind}): {r.summary} Rows: {rows}")
    return "\n".join(lines)


def _quiet(fn, *args, **kwargs):
    """Run fn with stdout sent to stderr: stdout is the MCP channel."""
    with contextlib.redirect_stdout(sys.stderr):
        return fn(*args, **kwargs)


def make_server(root: str | Path = "."):
    if FastMCP is None:
        raise ImportError('dstory mcp needs the MCP SDK: pip install "dstory[mcp]"')

    root = Path(root).resolve()
    server = FastMCP("dstory", instructions=INSTRUCTIONS)

    @server.tool()
    def draft_story(path: str, title: Optional[str] = None, theme: Optional[str] = None,
                    mode: str = "scroll", out: Optional[str] = None,
                    source: Optional[str] = None, vendor: bool = False,
                    opener: bool = True, measure: Optional[str] = None,
                    dates: str = "auto", agg: str = "auto",
                    compare_periods: str = "auto") -> dict[str, Any]:
        """Draft a vetted data story from a data file (CSV, TSV, JSON, Parquet, Excel).

        Picks the charts, writes headlines and alt text from the data, bundles one
        HTML file and vets it. Returns the project directory, the HTML path, the
        scenes, the claims (each number the prose states, tied to the data), a
        plain-English explanation of every choice, and the vet report. `path` and
        `out` are relative to the server root. mode: "scroll" or "slides".
        vendor=True inlines the runtime libraries so the file works offline;
        without it `self_contained` is false and `remote` lists the hosts the
        charts load from. `read_as` says what was assumed about a file that is
        not comma-separated with decimal points (semicolons, a decimal comma).
        measure names the column of numbers the story is about; by default it is
        the first numeric column that is an amount (`explain` says which).
        dates: "dmy" or "mdy" settles how 03/04/2023 is read when the values
        do not (by default they decide, and `explain` says how).
        agg: how repeated rows combine: "sum", "mean", or "count" to count the
        rows of a file with one row per event (the default when no column holds
        an amount).
        compare_periods: "first-last" compares the ends of monthly data even
        when it repeats a pattern each year; by default the last month is then
        compared with the same month of an earlier year.
        """
        return _quiet(agent.draft_story, path, root=root, out=out, title=title, theme=theme,
                      mode=mode, source=source, vendor=vendor, opener=opener,
                      measure=measure, dates=dates, agg=agg,
                      compare_periods=compare_periods)

    @server.tool()
    def get_story(project: str, sample: int = 3) -> dict[str, Any]:
        """Read a project before changing it: meta, every scene in full (with the
        recipe its chart was copied from), the claims, and for each dataset its
        columns, its row count and its first `sample` rows. `stale` is true when
        data.json was edited after the last bundle."""
        return _quiet(agent.get_story, project, root=root, sample=sample)

    @server.tool(description=ADD_SCENE % _recipe_lines())
    def add_scene(project: str, id: str, recipe: Optional[str] = None,
                  headline: Optional[str] = None, commentary: Optional[str] = None,
                  alt: Optional[str] = None, source_line: Optional[str] = None,
                  rows: Optional[list[dict[str, Any]]] = None, data_file: Optional[str] = None,
                  dataset: Optional[str] = None, config: Optional[dict[str, Any]] = None,
                  steps: Optional[list[dict[str, Any]]] = None, kind: Optional[str] = None,
                  after: Optional[str] = None, fields: Optional[dict[str, Any]] = None,
                  force: bool = False) -> dict[str, Any]:
        return _quiet(agent.add_scene, project, id, root=root, recipe=recipe, kind=kind,
                      headline=headline, commentary=commentary, alt=alt,
                      source_line=source_line, dataset=dataset, rows=rows, data_file=data_file,
                      config=config, steps=steps, after=after, fields=fields, force=force)

    @server.tool()
    def update_scene(project: str, id: str, headline: Optional[str] = None,
                     commentary: Optional[str] = None, alt: Optional[str] = None,
                     source_line: Optional[str] = None,
                     config: Optional[dict[str, Any]] = None,
                     steps: Optional[list[dict[str, Any]]] = None,
                     rows: Optional[list[dict[str, Any]]] = None,
                     data_file: Optional[str] = None,
                     fields: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """Change one scene. Only what you pass changes.

        `config` is merged key by key (a key set to null is removed). `rows` or
        `data_file` replace the rows of the scene's dataset. `fields` sets any
        other scene field; null removes it. Returns {"ok": true, scene, changed:
        {field: {from, to}}, fidelity}, or {"ok": false, errors: [{field,
        message, ...}]} with nothing written. If `fidelity.passed` is false the
        new text contradicts a claim: fix the text, or the claim with set_claim.
        """
        return _quiet(agent.update_scene, project, id, root=root, headline=headline,
                      commentary=commentary, alt=alt, source_line=source_line, config=config,
                      steps=steps, rows=rows, data_file=data_file, fields=fields)

    @server.tool()
    def remove_scene(project: str, id: str) -> dict[str, Any]:
        """Take a scene out of the story, with the claims tied to it. Its script is
        saved to .dstory-backup/ first; its dataset is removed too when nothing
        else uses it. Returns what was removed."""
        return _quiet(agent.remove_scene, project, id, root=root)

    @server.tool()
    def set_claim(project: str, id: str, text: Optional[str] = None,
                  scene: Optional[str] = None, compute: Optional[dict[str, Any]] = None,
                  value: Optional[float] = None, unit: Optional[str] = None,
                  style: str = "auto", remove: bool = False) -> dict[str, Any]:
        """Register, change or remove a claim: a sentence the story states, the
        number behind it, and the scene whose text is held to it.

        Prefer `compute`: dstory works the number out from the scene's dataset
        and keeps the recipe, so the bundle and the vetter work it out again
        whenever the data changes. compute is {"op", ...operands}:
          {"op": "pct",   "after": A, "before": B}   percent change
          {"op": "ratio", "after": A, "before": B}   after / before (2.0 is doubled)
          {"op": "pp",    "after": A, "before": B}   change in percentage points
          {"op": "share", "part": A, "whole": B}     part / whole, 0 to 1
          {"op": "value", "of": A}                   a level
        An operand is {"sum": "<column>", "where": {"<column>": <value>}}: the sum
        of a column over the rows that match (leave `where` out for a total).
        Optional: "dataset" (default: the scene's), and "rank": {"by":
        "<column>", "is": 1} to state a superlative ("the biggest fall of any
        source"), which is then checked against every other value of that column.

        `text` is the sentence. {phrase} is replaced by the change in words
        ("tripled", "fell 24 percentage points") and {value} by the number
        ({value:.0%} or {value}% for a share, which is worked out from 0 to 1;
        both read "33%"). style="percent" writes {phrase} as a
        percentage ("rose 200%") in place of words. Or pass `value` with `unit`
        ("ratio", "pct", "pp", or "none" for a level or a share) to state a
        number yourself.

        Returns {"ok": true, claim, fidelity}. A claim the scene's text
        contradicts is still written, and `fidelity.failures` names it:
        bundle_story will refuse the story until they agree. remove=true deletes
        the claim.
        """
        return _quiet(agent.set_claim, project, id, root=root, text=text, scene=scene,
                      value=value, unit=unit, compute=compute, style=style, remove=remove)

    @server.tool()
    def set_meta(project: str, title: Optional[str] = None, subtitle: Optional[str] = None,
                 deck: Optional[str] = None, author: Optional[str] = None,
                 published: Optional[str] = None, theme: Optional[str] = None,
                 mode: Optional[str] = None, audience: Optional[str] = None,
                 sources: Optional[list[Any]] = None, description: Optional[str] = None,
                 lang: Optional[str] = None,
                 fields: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """Change the story's title block and settings. Only what you pass changes.

        theme is one of the bundled themes (an unknown name comes back with the
        list); it is applied at the next bundle_story. mode is "scroll" or
        "slides". sources is a list of names or {"name", "url"} objects.
        `fields` sets any other meta field (dir, share_image, hero_image, a11y,
        vet); null removes it. Returns {"ok": true, meta, changed}, or {"ok":
        false, errors} with nothing written.
        """
        return _quiet(agent.set_meta, project, root=root, title=title, subtitle=subtitle,
                      deck=deck, author=author, published=published, theme=theme, mode=mode,
                      audience=audience, sources=sources, description=description, lang=lang,
                      fields=fields)

    @server.tool()
    def vet_story(project: str, browser: bool = True, strict: bool = False) -> dict[str, Any]:
        """Vet a project's bundled story (dist/story.html) on five dimensions:
        renders, data fidelity, editorial integrity, visual quality, accessibility.

        Returns {passed, complete, failures: [{dimension, message, claim, scene}],
        dimensions: [...]}, the same JSON as `dstory vet --json`. browser=False
        runs only the static checks (fast; renders and visual are skipped).
        strict=true fails, instead of noting, any number or change in the text
        that no claim and no data value accounts for: use it before you hand
        the story over. data.json's meta.vet.strict turns it on for good.
        """
        return _quiet(agent.vet_story, project, root=root, browser=None if browser else False,
                      strict=True if strict else None)

    @server.tool()
    def bundle_story(project: str, vendor: bool = False, strict: bool = False) -> dict[str, Any]:
        """Bundle a project's index.html + data.json into dist/story.html after
        you change it. Returns {bundled, html, bytes, self_contained, remote,
        vendored, warnings}.

        `self_contained` is true only when the file needs nothing else: no local
        file, no script and no web font from the network. Without vendor=true
        the charts load d3 and scrollama from a CDN: `remote` lists the hosts,
        `remote_fonts` the fonts' host, `self_contained` is false and `hint`
        says how to fix it. vendor=true inlines the libraries and the fonts. If a claim contradicts its
        value, nothing is written and the result lists the drift ({"bundled":
        false, "claim_drift": [...]}); a data.json the schema refuses comes back
        as {"bundled": false, "errors": [...]}. With strict=true, a number or a
        change nothing accounts for stops it too ({"bundled": false,
        "unaccounted": [...]}).
        """
        return _quiet(agent.bundle_story, project, root=root, vendor=vendor,
                      strict=True if strict else None)

    @server.tool()
    def get_screenshot(project: str, scene: Optional[str] = None,
                       width: int = 1440, height: int = 900) -> Image:
        """A PNG of the bundled story as a reader sees it: the first screen, or the
        named scene (its id, e.g. "scene-shift") scrolled into view. Use a width
        of 390 to check the phone layout."""
        png = _quiet(agent.get_screenshot, project, root=root, scene=scene,
                     width=width, height=height)
        return Image(data=png, format="png")

    return server


def _preload() -> None:
    """Import the heavy optional modules before the server starts.

    Imported lazily inside a tool call, numpy's extension module can stall on
    Windows once the stdio transport's threads are running; loading it up
    front also makes the first draft_story call faster."""
    for name in ("pandas", "playwright.sync_api"):
        try:
            __import__(name)
        except ImportError:
            pass
    from . import api, draft, vet  # noqa: F401


def run(root: str | Path = ".") -> None:
    _preload()
    make_server(root).run()
