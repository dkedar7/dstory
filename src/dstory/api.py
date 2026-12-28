"""One-call build: Story → bundled HTML, notebook-friendly.

`build()` collapses the project-directory ritual (init → write data.json →
write scenes → bundle → vet) into a single call, so a data scientist can go
from DataFrames to a shippable story.html in one notebook cell:

    from dstory import Story, build
    from dstory.prep import to_records

    story = Story.model_validate({
        "meta": {"title": "Q1 Growth", "theme": "scientific-bright"},
        "scenes": [{"id": "scene-growth", "kind": "vizzu", "dataset": "users",
                    "series": [...], "frames": [...]}],
        "datasets": {"users": to_records(df)},
    })
    result = build(story, "q1-growth")
    result.html  # → q1-growth/dist/story.html

Vizzu scenes need no JavaScript at all; for bespoke D3 scenes pass their
source via `scenes={"scene-id": js_source}` (or start from a cookbook recipe).
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional, Union

from .brand import Brand, list_presets
from .bundle import bundle as bundle_project, BundleResult
from .scaffold import init, write_scene
from .schema import Story
from .vet import vet as vet_html, Report


@dataclass
class BuildResult:
    project: Path
    html: Path
    bundle: BundleResult
    report: Optional[Report] = None
    # What was assumed about the data files of a story.md (its separator, a
    # decimal comma, its encoding), one sentence each; empty otherwise.
    notes: tuple[str, ...] = ()
    # Each {=...} of a story.md, in order: its line, expression, the text it
    # wrote and its value (see dstory.markdown.Loaded.numbers).
    numbers: tuple[dict[str, Any], ...] = ()

    @property
    def passed(self) -> Optional[bool]:
        """Vet verdict — True/False when vetted, None when vet wasn't run."""
        return self.report.passed if self.report else None

    def __repr__(self) -> str:
        verdict = {True: "PASS", False: "BLOCKED", None: "not vetted"}[self.passed]
        return (f"BuildResult(html={str(self.html)!r}, "
                f"{self.bundle.size_bytes / 1024:.1f} KB, vet={verdict})")


# Bundle warnings build() passes on as Python warnings, besides mistyped keys
# and dangling claims: a library or font not downloaded, a file not found.
_SAID_WARNINGS = ("Vendor:", "Hero image not found", "Image file not found",
                  "Local reference survived bundling")


def build(
    story: Union[Story, dict[str, Any], str, Path],
    path: Union[str, Path, None] = None,
    *,
    brand: Union[Brand, str, None] = None,
    scenes: Optional[dict[str, str]] = None,
    vendor: bool = False,
    vet: bool = False,
    browser: Optional[bool] = None,
    overwrite: bool = True,
    check_claims: bool = True,
    a11y_extras: bool = True,
    receipts: bool = True,
    strict: Optional[bool] = None,
) -> BuildResult:
    """Scaffold + write + bundle (+ vet) a story in one call.

    Args:
        story: a validated Story, a plain dict matching the data.json schema,
               a pandas DataFrame (drafted first, see dstory.draft), or the
               path of a story written in Markdown (see dstory.markdown).
        path: project directory to create (re-running overwrites framework
              files; your data/scenes come from the arguments each time).
              For a story.md it defaults to a folder next to the file, named
              after it: build("coal.md") writes coal/dist/story.html.
        brand: Brand instance or preset name. Defaults to meta.theme, which
               must name a bundled preset (an unknown name raises ValueError
               listing the presets). Pass brand= to use a custom Brand.
        scenes: optional {scene_id: js_source} of custom renderers to write
                and wire. A value that is just a recipe's name
                ({"s1": "line-reveal"}) writes that cookbook recipe with the
                scene's id filled in; any other single word raises
                ValueError. Vizzu scenes don't need one, and neither does a
                scene with a "figure": a matplotlib Figure or Axes, a seaborn
                grid, a plotnine plot, or the path of an SVG or PNG file. The
                figure is saved to <path>/figures/ and inlined, restyled to
                the theme ("restyle": False keeps it as drawn).
        vendor: inline the CDN runtime libs for a fully offline bundle
                (needs network at build time; see bundle()).
        vet: run the vetter on the result and attach the Report.
        browser: browser-driven vet checks (renders, charts paint, visual).
                 None (default) runs them whenever Playwright + Chromium are
                 available and warns when they can't run; True requires them;
                 False skips them (static checks only).
        overwrite: allow writing into an existing directory (default True —
                   notebook cells re-run).
        check_claims: refuse to bundle when a claim's text contradicts its
                      value (e.g. "tripled" for 1.2). Default True.
        a11y_extras: add a collapsed "Data" panel (an accessible table plus a
                     "Download CSV" link) under every scene with a dataset.
                     Default True; tune it per scene with scene.a11y.
        receipts: make the figure each claim with a `from` states a link to
                  its proof: the rows, the arithmetic and the result,
                  recomputed in the reader's browser. Default True.
        strict: refuse to bundle (and fail vet) when the text states a
                number or a change that no claim, data value or
                `plain_numbers` entry accounts for; without it that is a
                warning. Default: the story's meta.vet.strict.

    Returns:
        BuildResult with .html (the bundled file), .bundle stats, and
        .report / .passed when vet=True.
    """
    notes: tuple[str, ...] = ()
    numbers: tuple[dict[str, Any], ...] = ()
    if isinstance(story, (str, Path)):           # a story.md (#78)
        source = Path(story)
        if source.suffix.lower() not in (".md", ".markdown"):
            raise ValueError(f"build() takes a Story, a dict, a DataFrame or the path of a "
                             f"story written in Markdown (.md); got {str(story)!r}.")
        from .markdown import load
        loaded = load(source)
        if brand is None:
            loaded.check_theme()     # a mistyped theme, by its line
        if check_claims:
            loaded.check()           # a contradiction is reported by its line in the file
        story, notes, numbers = loaded.story, tuple(loaded.notes), tuple(loaded.numbers)
        scenes = {**loaded.scenes, **(scenes or {})}
        if path is None:
            path = source.with_suffix("")
            # A folder dstory did not write is not written into unasked.
            if path.is_dir() and any(path.iterdir()) and not (path / "data.json").is_file():
                raise ValueError(
                    f"{path} already exists and is not a dstory project, so the story is not "
                    f"built into it. Say where to build it: dstory build {source} --out "
                    f"<folder>, or dstory.build({str(source)!r}, \"<folder>\").")
    if path is None:
        raise TypeError("build() needs the folder to write the project to: "
                        "build(story, \"my-story\").")
    from .draft import _maybe_draft  # a pandas DataFrame → dstory.draft() first
    story, scenes = _maybe_draft(story, path, brand=brand, scenes=scenes, vendor=vendor)
    # {"s1": "line-reveal"} names a recipe: write that recipe. A word that is
    # no recipe is refused here, before the folder is touched (#108).
    from .cookbook import scene_source
    scenes = {sid: scene_source(sid, js) for sid, js in (scenes or {}).items()}
    # A scene's "figure" may be the figure object itself (matplotlib, seaborn,
    # plotnine): save it as SVG now, write it into the project below (#77).
    from .figure import extract_figures, place_figures
    story, pending_figures = extract_figures(story)
    story_obj = (story.model_copy(deep=True) if isinstance(story, Story)
                 else Story.model_validate(story))
    meta = story_obj.meta

    if brand is None:
        presets = list_presets()
        if meta.theme not in presets:
            raise ValueError(
                f"Unknown theme preset {meta.theme!r} in meta.theme. "
                f"Available: {', '.join(presets)}. "
                "(To use a custom brand, pass brand=Brand(...).)"
            )
        brand = meta.theme

    project = init(
        path, brand=brand, audience=meta.audience, mode=meta.mode,
        title=meta.title, overwrite=overwrite,
    )
    story_obj = place_figures(project, story_obj, pending_figures)
    (project / "data.json").write_text(
        story_obj.model_dump_json(indent=2, exclude_none=True, by_alias=True), encoding="utf-8"
    )
    for scene_id, js in scenes.items():
        write_scene(project, scene_id, js)

    bundle_result = bundle_project(project, validate=True, vendor=vendor,
                                   check_claims=check_claims, a11y_extras=a11y_extras,
                                   receipts=receipts, strict=strict)

    # Mistyped scene/step keys ("headine", "alt_text") never reach the page (#34),
    # and a claim whose `scene` names no scene checks nothing (#89).
    # With vendor=True, a library or the fonts that could not be downloaded
    # (#131), and any file the page names that is not there, are said too:
    # the author asked for a file that stands on its own.
    from .vet import DANGLING_CLAIM_NOTE
    for hint in bundle_result.warnings:
        if ("(did you mean " in hint or hint.startswith(DANGLING_CLAIM_NOTE)
                or hint.startswith(_SAID_WARNINGS)):
            warnings.warn(hint, UserWarning, stacklevel=2)
    if vendor and bundle_result.remote:
        warnings.warn(
            f"vendor=True, but the charts still load their libraries from "
            f"{' and '.join(bundle_result.remote)}: offline, {bundle_result.out.name} shows no "
            "charts (result.bundle.offline is False). Check the network and build again.",
            UserWarning, stacklevel=2)

    report: Optional[Report] = None
    if vet:
        report = vet_html(bundle_result.out, data=project / "data.json", browser=browser,
                          strict=strict)
        if report.skipped and browser is not False:  # explicit False = caller's choice
            reason = next((n for d in report.dimensions if d.skipped for n in d.notes), "")
            warnings.warn(
                f"Vetting was partial: {', '.join(report.skipped)} did not run. {reason} "
                "result.passed only covers the static checks.",
                UserWarning, stacklevel=2,
            )

    return BuildResult(
        project=project, html=bundle_result.out,
        bundle=bundle_result, report=report, notes=notes, numbers=numbers,
    )
