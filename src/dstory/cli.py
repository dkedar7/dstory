"""dstory CLI — `dstory init/bundle/vet/themes`."""

from __future__ import annotations

import json
import re
import sys
import warnings
from contextlib import contextmanager
from pathlib import Path

import click
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from .brand import Brand, list_presets
from .bundle import bundle as bundle_story
from .cookbook import list_recipes, recipe_js, recipe_kind
from .scaffold import (backup_file, init as scaffold_init, scene_file_state,
                       starter_scene_js, write_scene)
from .vet import vet as vet_story
from . import __version__

console = Console()

# Status glyphs degrade to ASCII when stdout can't encode them (e.g. Windows
# consoles on cp1252) — otherwise every success message would crash the CLI.
_UNICODE_OK = "utf" in (getattr(sys.stdout, "encoding", "") or "").lower()
CHECK, CROSS, WARN = ("✓", "✗", "⚠") if _UNICODE_OK else ("OK", "X", "!")


@click.group()
@click.version_option(__version__, prog_name="dstory")
def cli() -> None:
    """dstory — interactive scrollytelling and slide-deck data stories.

    Scaffold a project, bundle to a single HTML, and vet it for delivery.
    """
    _safe_streams()


def _safe_streams() -> None:
    """Never crash on output encoding.

    On a non-UTF-8 console (cp1252 on Windows, or redirected output there),
    recipe summaries, vet messages ("≥", "→") and echoed story text can hold
    characters the codec can't encode. Replace them with '?' instead of
    raising UnicodeEncodeError mid-report.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(errors="replace")
        except (ValueError, OSError):
            pass


@cli.command()
@click.argument("slug")
@click.option("--theme", "-t", default="editorial-noir",
              help="Preset name (e.g., editorial-noir) or path to a brand TOML.")
@click.option("--audience", "-a", default="general-public",
              type=click.Choice(["executive", "general-public", "technical-peer", "student", "policymaker"]))
@click.option("--mode", "-m", default="scroll", type=click.Choice(["scroll", "slides"]))
@click.option("--title", default="Untitled Story", help="Starter title written into data.json's meta.")
@click.option("--overwrite", is_flag=True, help="Allow writing into a non-empty directory.")
def init(slug: str, theme: str, audience: str, mode: str, title: str, overwrite: bool) -> None:
    """Scaffold a new story project at SLUG."""
    # Resolve theme: preset name OR brand TOML file
    if theme.endswith(".toml") or "/" in theme or "\\" in theme:
        brand = Brand.from_toml(theme)
        console.print(f"[dim]Brand loaded from TOML:[/dim] {brand.name}")
    else:
        if theme not in list_presets():
            console.print(f"[red]Unknown preset:[/red] {theme}")
            console.print(f"Available: {', '.join(list_presets())}")
            sys.exit(2)
        brand = Brand.from_preset(theme)

    try:
        dest = scaffold_init(slug, brand=brand, audience=audience, mode=mode,
                             title=title, overwrite=overwrite)
    except FileExistsError as e:
        console.print(f"[red]{CROSS}[/red] {escape(str(e))}")
        sys.exit(1)

    console.print(f"[green]{CHECK}[/green] Scaffolded [bold]{dest}[/bold] (theme={brand.name}, audience={audience}, mode={mode})")
    console.print()
    console.print("[dim]Next:[/dim]")
    console.print(f"  1. Populate {dest}/data.json from your raw data")
    console.print(f"  2. Author scenes in {dest}/scenes/ and wire them in {dest}/index.html")
    console.print(f"  3. Bundle:  [cyan]dstory bundle {dest}[/cyan]")
    console.print(f"  4. Vet:     [cyan]dstory vet {dest}/dist/story.html --data {dest}/data.json[/cyan]")


@cli.command()
@click.argument("slug")
@click.option("--no-validate", is_flag=True, help="Skip data.json schema validation before bundling.")
@click.option("--vendor", is_flag=True,
              help="Inline the CDN runtime libs (d3, scrollama, Motion, and Vizzu with "
                   "its WebAssembly when a scene uses it) and the theme's fonts, so the "
                   "file works with no network. Needs network now; adds ~300 KB plus the fonts (70 to 250 KB), ~1 MB "
                   "with Vizzu. Exits 1 if a library could not be downloaded.")
@click.option("--no-check-claims", is_flag=True,
              help="Bundle even when a claim's text contradicts its value.")
@click.option("--no-a11y-extras", is_flag=True,
              help="Leave out the Data panel, chart explorer and Listen button.")
@click.option("--no-receipts", is_flag=True,
              help="Leave the numbers in the text as plain text: no link to the "
                   "rows and arithmetic behind each claim.")
@click.option("--no-upgrade", is_flag=True,
              help="Keep the project's story.js / story.css even when they are "
                   "untouched copies from an older dstory.")
@click.option("--strict", is_flag=True,
              help="Fail when the text states a number or a change that no claim, data "
                   "value or plain_numbers entry accounts for (normally a warning).")
def bundle(slug: str, no_validate: bool, vendor: bool, no_check_claims: bool,
           no_a11y_extras: bool, no_receipts: bool, no_upgrade: bool, strict: bool) -> None:
    """Bundle SLUG into a single self-contained HTML file."""
    try:
        result = bundle_story(slug, validate=not no_validate, vendor=vendor,
                              check_claims=not no_check_claims,
                              a11y_extras=not no_a11y_extras,
                              receipts=not no_receipts,
                              upgrade=not no_upgrade, strict=True if strict else None)
    except (FileNotFoundError, ValueError) as e:
        problems = _data_json_problems(slug, e)
        if problems:
            n = len(problems)
            # soft_wrap: the terminal wraps the line; rich would cut the path
            # at the 80th column, in the middle of a name.
            console.print(f"[red]{CROSS} Bundle failed:[/red] "
                          f"{escape(str(Path(slug) / 'data.json'))} has {n} "
                          f"problem{'s' if n != 1 else ''}.", soft_wrap=True)
            for line in problems:
                console.print(f"  - {escape(line)}", soft_wrap=True)
        else:
            console.print(f"[red]{CROSS} Bundle failed:[/red] {escape(str(e))}", soft_wrap=True)
        sys.exit(1)

    console.print(f"[green]{CHECK}[/green] Wrote {escape(str(result.out))} ({result.size_bytes/1024:.1f} KB)")
    libs = "".join(f", {escape(v)}" for v in result.vendored)
    console.print(f"  inlined: {result.inlined_styles} styles, {result.inlined_scripts} scripts, "
                  f"{result.inlined_images} images{libs}")
    for w in result.warnings:
        console.print(f"  [yellow]{WARN}[/yellow] {escape(str(w))}")
    offline = _say_if_it_works_offline(result, vendor, f"dstory bundle {slug} --vendor")
    if not result.self_contained:
        console.print(f"[red]{CROSS} The bundle is not self-contained[/red] (see above).")
        sys.exit(1)
    if not offline:
        sys.exit(1)


def _data_json_problems(slug: str, error: Exception) -> list[str]:
    """What is wrong with a data.json edited by hand, one line a field.

    The schema's own message names a scene by its position ("scenes.0.kind"),
    quotes Python types and ends in a link to the validation library's site.
    An author needs the scene's id, what was found and what is allowed: the
    same answer the MCP tools give. Empty when `error` is some other failure,
    which is then printed as it is.
    """
    from pydantic import ValidationError

    if not isinstance(error, (ValidationError, json.JSONDecodeError)):
        return []
    project = Path(slug)
    from .textio import read_text
    try:
        raw = json.loads(read_text(project / "data.json"))
    except json.JSONDecodeError as e:
        return [f"line {e.lineno}, column {e.colno}: {e.msg}. The file is not valid JSON; "
                "a trailing comma, a missing quote or a comment is the usual cause."]
    except (OSError, ValueError):
        return []
    if not isinstance(raw, dict):
        return ['The file must hold one object: {"meta": {...}, "scenes": [...], ...}.']
    from .agent import _schema_errors

    lines = []
    for err in _schema_errors(raw, project):
        found = f" (found {err['got']!r})" if "got" in err else ""
        lines.append(f"{err['field']}: {err['message']}{found}")
    return lines


@contextmanager
def _said_by_the_command():
    """build() repeats some bundle warnings as Python warnings, for a
    notebook. The commands print those themselves, in their own words, so
    they are not said twice (once more as a raw warning on stderr)."""
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore", category=UserWarning,
            message=r"(Vendor: |vendor=True, but |Hero image not found|Image file not found"
                    r"|Local reference survived)")
        yield


def _say_if_it_works_offline(result, vendor: bool, how: str, *, warn: bool = False) -> bool:
    """After a bundle: without `--vendor`, the usual line when the charts
    need the network. With `--vendor`, which asks for a file that works
    offline, the verdict (#131, #30): "Self-contained", or what still loads
    from the network. False when a chart library is still on a CDN: offline,
    that file has no charts, so the command exits 1. Fonts left on Google
    only warn: the text falls back to system fonts. `warn` prints the
    download failures too, for commands that do not list the warnings."""
    if not vendor:
        _say_if_it_needs_the_network(result, how)
        return True
    if warn:
        for w in result.warnings:
            if w.startswith("Vendor:"):
                console.print(f"  [yellow]{WARN}[/yellow] {escape(str(w))}", soft_wrap=True)
    remote = list(getattr(result, "remote", None) or [])
    fonts = list(getattr(result, "remote_fonts", None) or [])
    if remote:
        console.print(f"[red]{CROSS} Not self-contained:[/red] "
                      + escape(f"the charts still load their libraries from {' and '.join(remote)}, "
                               "so offline the file shows no charts. Check the network and run the "
                               f"same command again ({how})."), soft_wrap=True, highlight=False)
        return False
    if fonts:
        console.print(f"  [yellow]{WARN}[/yellow] "
                      + escape(f"The fonts still load from {' and '.join(fonts)}: offline, the "
                               "text falls back to system fonts. The charts work with no network."),
                      soft_wrap=True, highlight=False)
    elif result.self_contained:
        console.print(f"[green]{CHECK}[/green] Self-contained: works with no network.")
    return True


def _say_if_it_needs_the_network(result, how: str) -> None:
    """One line when the file just written loads its chart libraries from a
    CDN: opened with no network (a plane, a locked-down laptop) it shows the
    text and no charts, and nothing else tells the author so."""
    if result.remote:
        console.print(f"  The charts load their libraries from {' and '.join(result.remote)}, "
                      f"so they need the network.", markup=False, highlight=False)
        console.print(f"  For a file that works offline: {how}",
                      markup=False, highlight=False, soft_wrap=True)


@cli.command()
@click.argument("html_path", type=click.Path(exists=True, dir_okay=False))
@click.option("--data", "data_path", required=True, type=click.Path(exists=True, dir_okay=False),
              help="Path to data.json")
@click.option("--no-browser", is_flag=True,
              help="Skip browser-driven checks (renders, screenshots, dynamic a11y).")
@click.option("--json", "as_json", is_flag=True,
              help="Print the report as JSON (for CI and AI assistants). Exit code is unchanged.")
@click.option("--strict", is_flag=True,
              help="Fail when the text states a number or a change that no claim, data "
                   "value or plain_numbers entry accounts for (normally a warning).")
def vet(html_path: str, data_path: str, no_browser: bool, as_json: bool, strict: bool) -> None:
    """Vet a bundled HTML against the 5-dimension rubric."""
    how = dict(browser=not no_browser, strict=True if strict else None)
    if as_json:
        import contextlib
        with contextlib.redirect_stdout(sys.stderr):   # stdout carries only the JSON
            report = vet_story(html_path, data=data_path, **how)
        click.echo(json.dumps(report.to_json(), indent=2))
        if not report.passed:
            sys.exit(1)
        return
    report = vet_story(html_path, data=data_path, **how)
    if not _print_report(report, Path(html_path).name):
        sys.exit(1)


@cli.command()
@click.option("--root", default=".", show_default=True,
              type=click.Path(exists=True, file_okay=False),
              help="Directory the assistant may read data from and write projects to.")
def mcp(root: str) -> None:
    """Serve dstory to an AI assistant over MCP (stdio).

    Register it once, e.g. `claude mcp add dstory -- dstory mcp`. The assistant
    can then draft, vet, look at and bundle stories, and gets structured results
    back. Needs the [mcp] extra.
    """
    try:
        from .mcp_server import run
        import mcp as _sdk  # noqa: F401
    except ImportError:
        click.echo('dstory mcp needs the MCP SDK. Install it with: pip install "dstory[mcp]"',
                   err=True)
        sys.exit(1)
    run(root)


def _print_report(report, name: str) -> bool:
    """Render a vet Report as a table plus the overall verdict; True if it passed."""
    table = Table(title=f"Vetting Report — {name}", show_header=True)
    table.add_column("Dimension")
    table.add_column("Status")
    table.add_column("Issues / Notes")

    for d in report.dimensions:
        if d.skipped and d.passed:
            status = "[yellow]skipped[/yellow]"
        else:
            status = f"[green]{CHECK}[/green]" if d.passed else f"[red]{CROSS}[/red]"
        details: list[str] = []
        for i in d.issues:
            details.append(f"[red]- {escape(str(i))}[/red]")
        for n in d.notes[:3]:
            details.append(f"· {escape(str(n))}")
        if len(d.notes) > 3:
            details.append(f"· ...and {len(d.notes) - 3} more")
        table.add_row(escape(d.name), status, "\n".join(details) or "—")

    console.print(table)
    if report.passed and report.skipped:
        console.print(f"[yellow bold]OVERALL: PASS (partial)[/yellow bold] — "
                      + escape(f"{', '.join(report.skipped)} not checked."))
    elif report.passed:
        console.print("[green bold]OVERALL: PASS[/green bold] — safe to deliver.")
    else:
        console.print("[red bold]OVERALL: BLOCKED[/red bold] — fix the issues above.")
    return report.passed


_READERS = {".csv": "read_csv", ".tsv": "read_csv", ".txt": "read_csv", ".json": "read_json",
            ".parquet": "read_parquet", ".xlsx": "read_excel", ".xls": "read_excel"}


@cli.command()
@click.argument("data_file", type=click.Path(exists=True, dir_okay=False))
@click.option("--out", "-o", "out", default=None,
              help="Project directory to write (default: the data file's name, e.g. sales.csv -> sales/).")
@click.option("--title", default=None, help="Story title (default: from the file name).")
@click.option("--theme", "-t", default=None, type=click.Choice(list_presets()),
              help="Theme preset (default: editorial-noir).")
@click.option("--mode", "-m", default="scroll", type=click.Choice(["scroll", "slides"]))
@click.option("--audience", "-a", default="general-public",
              type=click.Choice(["executive", "general-public", "technical-peer", "student", "policymaker"]))
@click.option("--source", default=None, help="Data citation, shown under each chart.")
@click.option("--max-scenes", default=5, show_default=True, help="Cap on drafted scenes.")
@click.option("--vendor", is_flag=True,
              help="Inline the runtime libs, Vizzu included, and the theme's fonts, so the "
                   "file works with no network.")
@click.option("--no-opener", is_flag=True,
              help="Skip the animated Vizzu opener.")
@click.option("--compare", default="auto", show_default=True,
              type=click.Choice(["auto", "points", "percent"]),
              help="Word changes in percentage points or relative percent. auto: points "
                   "for shares and for rates or percents (unemployment_rate 4.0 -> 6.0 "
                   "\"rose 2 points\"), percent otherwise.")
@click.option("--agg", default="auto", show_default=True,
              type=click.Choice(["auto", "sum", "mean", "count"]),
              help="How rows that share a period and category combine. auto: add up "
                   "amounts (sales, orders), average levels (salary, height, price, "
                   "rate). The story says which: \"total salary\", \"average salary\". "
                   "count: count the rows instead, for a file with one row per "
                   "event (auto does this when no column holds an amount).")
@click.option("--measure", default=None, metavar="COLUMN",
              help="The column of numbers the story is about. Default: the first "
                   "numeric column that is an amount, never one named like a code "
                   "(zip, fips, code), and one holding only years only when no "
                   "other number is.")
@click.option("--dates", default="auto", show_default=True,
              type=click.Choice(["auto", "dmy", "mdy"]),
              help="How a date like 03/04/2023 is read. auto: from the values "
                   "(13/03/2023 is day first, 01/15/2024 month first); dmy or mdy "
                   "settles a column where both fit.")
@click.option("--compare-periods", default="auto", show_default=True,
              type=click.Choice(["auto", "first-last"]),
              help="Which two periods a change is measured between. auto: the first "
                   "and the last, or the same month a year or more apart when monthly "
                   "figures repeat a pattern each year (January against July is the "
                   "season, not a change).")
@click.option("--no-receipts", is_flag=True,
              help="Leave the numbers in the text as plain text: no link to the "
                   "rows and arithmetic behind each claim.")
@click.option("--no-vet", is_flag=True, help="Skip vetting the drafted story.")
@click.option("--no-browser", is_flag=True, help="Vet with static checks only.")
@click.option("--markdown", "as_markdown", is_flag=True,
              help="Write the draft as a story.md to edit by hand, with its figures "
                   "written as {=...} so they follow the data, and build it. Leaves "
                   "out the animated opener.")
@click.option("--overwrite", is_flag=True, help="Allow writing into an existing directory.")
def draft(data_file: str, out: str | None, title: str | None, theme: str | None, mode: str,
          audience: str, source: str | None, max_scenes: int, vendor: bool, no_opener: bool,
          compare: str, agg: str, measure: str | None, dates: str,
          compare_periods: str, no_receipts: bool,
          no_vet: bool, no_browser: bool, as_markdown: bool, overwrite: bool) -> None:
    """Draft a vetted story straight from a data file (CSV, TSV, JSON, Parquet, Excel).

    Picks the charts, writes headlines and alt text from the data, bundles one
    self-contained HTML and vets it, with no configuration. The project it
    writes is a normal dstory project: edit data.json and re-run `dstory bundle`.

    With --markdown the draft is a story.md instead: prose with a chart block
    per scene. Edit it and run `dstory build <folder>/story.md`.
    """
    try:
        import pandas as pd
    except ImportError:
        console.print(f'[red]{CROSS}[/red] dstory draft needs pandas: '
                      + escape('pip install "dstory[prep]"'))
        sys.exit(1)
    from .api import build
    from .draft import draft as draft_df
    opener = not no_opener and not as_markdown    # a story.md holds recipe charts for now

    path = Path(data_file)
    reader = _READERS.get(path.suffix.lower())
    if reader is None:
        console.print(f"[red]{CROSS}[/red] Unsupported file type {path.suffix!r}. "
                      f"Use one of: {', '.join(sorted(_READERS))}.")
        sys.exit(1)
    read_as: list[str] = []
    try:
        if reader == "read_csv":
            from .tables import read_delimited
            df, read_as = read_delimited(path)
        else:
            df = getattr(pd, reader)(path)
    except Exception as e:  # pandas raises many types; surface the message
        console.print(f"[red]{CROSS}[/red] Could not read {escape(path.name)}: {escape(str(e))}", soft_wrap=True)
        sys.exit(1)
    for note in read_as:           # what was assumed about the file, before anything is drawn from it
        console.print(escape(note), soft_wrap=True, highlight=False)

    slug = out or path.stem.lower().replace(" ", "-")
    if title is None:
        title = path.stem.replace("_", " ").replace("-", " ").strip().capitalize() or "Untitled story"
    target = Path(slug)
    if target.exists() and any(target.iterdir()) and not overwrite:
        console.print(f"[red]{CROSS}[/red] {target} already exists. Pass --overwrite or --out.")
        sys.exit(1)

    try:
        d = draft_df(df, title=title, theme=theme, audience=audience, mode=mode,
                     max_scenes=max_scenes, source=source, opener=opener,
                     compare=compare, agg=agg, measure=measure, dates=dates,
                     compare_periods=compare_periods)
    except (ValueError, TypeError) as e:
        said = str(e)
        if said.startswith("The table "):          # here the table is a file with a name
            said = path.name + said.removeprefix("The table")
        console.print(f"[red]{CROSS} Draft failed:[/red] {escape(said)}", soft_wrap=True,
                      highlight=False)
        sys.exit(1)
    console.print(d.explain(), markup=False, highlight=False)

    story_md = None
    try:
        if as_markdown:
            from .markdown import to_markdown
            written = to_markdown(d.story, d.scenes)
            story_md = written.save(target)
            console.print(f"[green]{CHECK}[/green] Wrote {escape(str(story_md))} and "
                          f"{len(written.files)} table{'s' if len(written.files) != 1 else ''} "
                          f"in {escape(str(target / 'data'))}", soft_wrap=True)
            for note in written.notes:
                console.print(f"  {escape(note)}", soft_wrap=True, highlight=False)
            with _said_by_the_command():
                result = build(story_md, target / "story", vendor=vendor, vet=not no_vet,
                               browser=False if no_browser else None, receipts=not no_receipts)
        else:
            with _said_by_the_command():
                result = build(d.story, target, scenes=d.scenes, vendor=vendor, vet=not no_vet,
                               browser=False if no_browser else None, overwrite=True,
                               receipts=not no_receipts)
    except (FileNotFoundError, ValueError) as e:
        console.print(f"[red]{CROSS} Build failed:[/red] {escape(str(e))}", soft_wrap=True)
        sys.exit(1)
    console.print(f"[green]{CHECK}[/green] Wrote {escape(str(result.html))} ({result.bundle.size_bytes/1024:.1f} KB)",
                  soft_wrap=True)
    again = (f"dstory build {story_md} --vendor" if story_md is not None
             else f"dstory bundle {target} --vendor")
    offline = True
    if vendor:                       # the verdict before the report, so a blocked vet still shows why
        offline = _say_if_it_works_offline(result.bundle, vendor, again, warn=True)
    if result.report is not None and not _print_report(result.report, result.html.name):
        sys.exit(1)
    if not offline:
        sys.exit(1)
    if story_md is not None:
        console.print(f"  Edit {escape(str(story_md))}, then: dstory build {escape(str(story_md))}",
                      soft_wrap=True)
        if not vendor:
            _say_if_it_needs_the_network(result.bundle, again)
        return
    console.print(f"  Edit {escape(str(target / 'data.json'))}, then: dstory bundle {escape(str(target))}")
    if not vendor:
        _say_if_it_needs_the_network(result.bundle, again)
    if not source:
        # The vet report asks for a citation in data.json; from the command
        # line it is one flag away.
        console.print(f"  To credit the data under each chart, add --source: dstory draft "
                      f"{escape(path.name)} --source \"Who published it\" --overwrite",
                      soft_wrap=True, highlight=False)


@cli.command()
@click.argument("story_md", type=click.Path(exists=True))
@click.option("--out", "-o", "out", default=None,
              help="Project directory to write (default: a folder named after the file).")
@click.option("--vendor", is_flag=True,
              help="Inline the chart libraries and the theme's fonts, so the file works "
                   "with no network.")
@click.option("--no-receipts", is_flag=True,
              help="Leave the numbers as plain text: no link to the rows behind each one.")
@click.option("--no-vet", is_flag=True, help="Skip vetting the story.")
@click.option("--no-browser", is_flag=True, help="Vet with static checks only.")
@click.option("--strict", is_flag=True,
              help="Fail when the text states a number or a change that no claim, data "
                   "value or plain_numbers entry accounts for (normally a warning).")
def build(story_md: str, out: str | None, vendor: bool, no_receipts: bool, no_vet: bool,
          no_browser: bool, strict: bool) -> None:
    """Build a story written in Markdown: one file in, one HTML out.

    STORY_MD holds front matter (title, theme, data), a `## Heading` per scene,
    a `::: chart <recipe>` block for its chart, and {=...} wherever the text
    states a number: dstory works the number out from the data, so it cannot
    drift from it. The project it writes is a normal dstory project.

    Given a folder, it builds the story.md in it: what `dstory draft
    --markdown` writes.
    """
    from .api import build as build_story
    from .markdown import MarkdownError

    source = Path(story_md)
    if source.is_dir():
        if (source / "story.md").is_file():
            source = source / "story.md"
        else:
            if (source / "data.json").is_file():      # a project, typed where its story.md goes
                console.print(f"[red]{CROSS}[/red] {escape(str(source))} is a dstory project, "
                              "not a story written in Markdown. To build it: "
                              f"dstory bundle {escape(str(source))}", soft_wrap=True)
            else:
                console.print(f"[red]{CROSS}[/red] There is no story.md in "
                              f"{escape(str(source))}. dstory build takes a story written in "
                              "Markdown: dstory build <file>.md", soft_wrap=True)
            sys.exit(1)
    if source.suffix.lower() not in (".md", ".markdown"):
        console.print(f"[red]{CROSS}[/red] dstory build takes a story written in Markdown "
                      f"(.md); {escape(source.name)} is not one. For a data file: "
                      f"dstory draft {escape(source.name)}", soft_wrap=True)
        sys.exit(1)
    try:
        with _said_by_the_command():
            result = build_story(source, Path(out) if out else None, vendor=vendor, vet=not no_vet,
                                 browser=False if no_browser else None, receipts=not no_receipts,
                                 strict=True if strict else None)
    except MarkdownError as e:
        console.print(f"[red]{CROSS}[/red] {escape(str(e))}", soft_wrap=True, highlight=False)
        sys.exit(1)
    except (FileNotFoundError, ValueError) as e:
        console.print(f"[red]{CROSS} Build failed:[/red] {escape(str(e))}", soft_wrap=True)
        sys.exit(1)
    for note in result.notes:
        console.print(escape(note), soft_wrap=True, highlight=False)
    count = len(result.numbers)
    if count:
        console.print(f"[green]{CHECK}[/green] {count} number{'s' if count != 1 else ''} in "
                      f"the text written from the data", highlight=False)
    console.print(f"[green]{CHECK}[/green] Wrote {escape(str(result.html))} "
                  f"({result.bundle.size_bytes/1024:.1f} KB)", soft_wrap=True)
    for w in result.bundle.warnings:       # an option a recipe does not read, a library not fetched
        console.print(f"  [yellow]{WARN}[/yellow] {escape(str(w))}", soft_wrap=True)
    offline = True
    if vendor:
        offline = _say_if_it_works_offline(result.bundle, vendor, f"dstory build {source} --vendor")
    if result.report is not None and not _print_report(result.report, result.html.name):
        sys.exit(1)
    if not offline:
        sys.exit(1)
    console.print(f"  Edit {escape(str(source))}, then: dstory build {escape(str(source))}",
                  soft_wrap=True)
    if not vendor:
        _say_if_it_needs_the_network(result.bundle, f"dstory build {source} --vendor")


@cli.command()
@click.argument("slug", type=click.Path(exists=True, file_okay=False))
@click.argument("scene_id")
@click.option("--kind", "-k", default="simple",
              type=click.Choice(["simple", "scrolly", "pinned", "bleed", "custom", "vizzu",
                                 "focus"]))
@click.option("--from", "-f", "recipe",
              help="Start from a cookbook recipe instead of a blank stub "
                   "(see `dstory recipes`). Overrides --kind.")
@click.option("--figure", "figure", type=click.Path(exists=True, dir_okay=False),
              help="Use a picture of your own as the scene's chart: an SVG, PNG, JPEG, GIF "
                   "or WebP file. It is copied to SLUG/figures/ and the scene is added to "
                   "data.json; no script is written.")
@click.option("--narrow", "narrow", type=click.Path(exists=True, dir_okay=False),
              help="With --figure: a second, narrower drawing shown on phones.")
@click.option("--force", is_flag=True,
              help="Replace a scene file that is already there and differs (edited, or "
                   "another recipe). It is saved to .dstory-backup/ first.")
def scene(slug: str, scene_id: str, kind: str, recipe: str | None, figure: str | None,
          narrow: str | None, force: bool) -> None:
    """Write a scene script at SLUG/scenes/SCENE_ID.js and wire it.

    With --figure there is no script: the scene shows your own SVG or PNG,
    restyled to the theme at bundle time. --kind focus with --figure makes a
    scene that moves a camera over the picture, step by step.

    By default writes a blank stub with the correct renderer contract for
    --kind (scrolly returns onStep, pinned returns onProgress, ...). With
    --from, copies a complete cookbook recipe — a finished, themed chart you
    then own and edit.

    A scene file you have edited is never replaced unless you pass --force,
    and then your copy is saved to SLUG/.dstory-backup/scenes/ first.
    """
    if narrow and not figure:
        console.print(f"[red]{CROSS}[/red] --narrow goes with --figure.")
        sys.exit(1)
    if figure:
        _figure_scene(slug, scene_id, kind, recipe, figure, narrow)
        return
    if kind == "focus" and not recipe:
        console.print(f"[red]{CROSS}[/red] A focus scene moves a camera over a picture of your "
                      "own. Give it one: dstory scene "
                      f"{escape(slug)} {escape(scene_id)} --kind focus --figure map.svg",
                      highlight=False)
        sys.exit(1)
    if kind == "vizzu" and not recipe:
        # Vizzu scenes are declarative: a JS file would override (and blank)
        # the built-in renderer, so write nothing and show the data.json shape.
        snippet = {"id": scene_id, "kind": "vizzu", "dataset": "<dataset key>",
                   "alt": "<one sentence: what the chart shows>",
                   "series": [{"name": "<x column>", "type": "dimension"},
                              {"name": "<y column>", "type": "measure"}],
                   "frames": [{"headline": "<the insight>",
                               "config": {"channels": {"x": "<x column>", "y": "<y column>"},
                                          "geometry": "rectangle"}}]}
        console.print(f"[green]{CHECK}[/green] Vizzu scenes need no JS file; nothing written. "
                      f"Add this to scenes[] in {slug}/data.json:")
        console.print(json.dumps(snippet, indent=2), markup=False, highlight=False)
        console.print("[dim]Each frames[] entry is one animated state. For manual control "
                      "of the chart, use --kind custom.[/dim]")
        return
    try:
        if recipe:
            js, kind = recipe_js(recipe, scene_id), recipe_kind(recipe)
        else:
            js = starter_scene_js(scene_id, kind)
        # A scene file is the author's own code (#81): never replace an edited
        # one in silence. An untouched blank stub, or the same text, is safe.
        existing = Path(slug) / "scenes" / f"{scene_id}.js"
        state = scene_file_state(slug, scene_id, js)
        if state == "different" and not force:
            again = f"dstory scene {slug} {scene_id}" + (f" --from {recipe}" if recipe else
                                                        f" --kind {kind}") + " --force"
            console.print(
                f"[red]{CROSS}[/red] {escape(existing.as_posix())} is already there and is not "
                "what this would write (you edited it, or it is another recipe). "
                "Nothing was changed.", highlight=False)
            console.print(
                f"  To replace it: [bold]{escape(again)}[/bold]\n"
                f"  Your current file is saved to {escape((Path(slug) / '.dstory-backup' / 'scenes').as_posix())}/ "
                "first, so you can carry your edits over.", highlight=False)
            sys.exit(1)
        saved = backup_file(slug, existing) if state == "different" else None
        target = write_scene(slug, scene_id, js)
    except (FileNotFoundError, KeyError, ValueError) as e:
        console.print(f"[red]{CROSS}[/red] {escape(str(e))}")
        sys.exit(1)
    src_desc = f"recipe={recipe}, kind={kind}" if recipe else f"kind={kind}"
    if state == "same":
        console.print(f"[green]{CHECK}[/green] [bold]{target}[/bold] already holds this "
                      f"({src_desc}); nothing to change.")
        return
    console.print(f"[green]{CHECK}[/green] Wrote [bold]{target}[/bold] ({src_desc}) and wired it in index.html")
    if saved:
        console.print(f"  The file it replaced is saved at {escape(saved.as_posix())}.",
                      highlight=False)
    console.print(f'[dim]Next:[/dim] add {{"id": "{scene_id}", "kind": "{kind}", ...}} to scenes[] in {slug}/data.json')
    if recipe:
        console.print(f"[dim]The recipe header in {target} documents its dataset columns and config options.[/dim]")


def _figure_scene(slug: str, scene_id: str, kind: str, recipe: str | None,
                  figure: str, narrow: str | None) -> None:
    """`dstory scene --figure`: copy the picture into the project and point
    the scene at it in data.json (the scene is added when it is new)."""
    import shutil
    from .figure import FIGURES_DIR, path_issue
    project = Path(slug)
    data_path = project / "data.json"
    try:
        if recipe:
            raise ValueError("--figure and --from do not go together: a figure is the scene's "
                             "chart, a recipe draws one.")
        if kind == "vizzu":
            raise ValueError("A Vizzu scene draws its own chart. Use --kind simple (or scrolly) "
                             "for a figure.")
        if not data_path.is_file():
            raise FileNotFoundError(f"{project} is not a dstory project (no data.json).")
        if not scene_id or not all(c.isalnum() or c in "-_" for c in scene_id):
            raise ValueError(f"Scene id {scene_id!r} must be a slug (letters, digits, "
                             "hyphens, underscores).")
        rels: dict[str, str] = {}
        for key, given, tag in (("src", figure, ""), ("narrow", narrow, ".narrow")):
            if not given:
                continue
            issue = path_issue(given, "--figure" if key == "src" else "--narrow")
            if issue:
                raise ValueError(issue)
            src = Path(given)
            try:
                rels[key] = src.resolve().relative_to(project.resolve()).as_posix()
            except ValueError:
                rels[key] = f"{FIGURES_DIR}/{scene_id}{tag}{src.suffix.lower()}"
                target = project / rels[key]
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, target)
        from .textio import read_text
        data = json.loads(read_text(data_path))
        scenes = data.setdefault("scenes", [])
        value: object = rels if "narrow" in rels else rels["src"]
        entry = next((s for s in scenes if isinstance(s, dict) and s.get("id") == scene_id), None)
        added = entry is None
        if entry is None:
            entry = {"id": scene_id, "kind": kind, "headline": "", "figure": value, "alt": ""}
            if kind == "focus":
                # Two steps to start from: the camera on the middle, then back out.
                entry["steps"] = [
                    {"headline": "[Write what the reader looks at first]",
                     "zoom_to": [0.25, 0.25, 0.75, 0.75]},
                    {"headline": "[Write what the whole picture shows]", "scale": 1}]
            scenes.append(entry)
        else:
            if entry.get("kind") == "vizzu":
                raise ValueError(f"Scene {scene_id!r} is a Vizzu scene, which draws its own "
                                 "chart. Give the figure a scene of its own.")
            entry["figure"] = value
        data_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    except (FileNotFoundError, ValueError, OSError) as e:
        console.print(f"[red]{CROSS}[/red] {escape(str(e))}")
        sys.exit(1)
    console.print(f"[green]{CHECK}[/green] Scene [bold]{escape(scene_id)}[/bold] now shows "
                  f"{escape(rels['src'])}"
                  + (f" (and {escape(rels['narrow'])} on phones)" if "narrow" in rels else "")
                  + (f"; added it to {escape(data_path.as_posix())}." if added else "."),
                  highlight=False)
    if added or not entry.get("alt"):
        console.print(f"[dim]Next:[/dim] write its \"headline\" and \"alt\" (one sentence saying "
                      f"what the figure shows) in {escape(data_path.as_posix())}, then: "
                      f"dstory bundle {escape(slug)}", highlight=False)
    if entry.get("kind") == "focus":
        parts = _figure_parts(project / rels["src"])
        console.print(escape(
            "  Each step moves the camera: \"zoom_to\" a part or a box [x0, y0, x1, y1] "
            "(fractions of the picture), \"pan_to\" [x, y] with a \"scale\", and \"highlight\" "
            "parts." + (" Parts this picture names: " + ", ".join(f"#{p}" for p in parts[:12])
                        + (" ..." if len(parts) > 12 else "") + "." if parts else "")),
            highlight=False, soft_wrap=True)
    if (project / "scenes" / f"{scene_id}.js").is_file():
        console.print(f"  [yellow]{WARN}[/yellow] scenes/{escape(scene_id)}.js is this scene's "
                      "own script, and it draws the scene. Call window.STORY.figure(mount, scene) "
                      "in it to show the figure, or delete the file.", highlight=False)


_AUTO_IDS = re.compile(r"^(?:patch|line2d|text|xtick|ytick|matplotlib\.axis|axes|figure|legend|"
                       r"PathCollection|PolyCollection|LineCollection|QuadMesh|image|"
                       r"[a-z]{1,2}[0-9a-f]{8,}|DejaVu\w*|STIX\w*|glyph\w*)(?:_\d+)?(?:\.\d+)?$")


def _figure_parts(path: Path) -> list[str]:
    """The ids an SVG was drawn with that a focus step can name: matplotlib's
    own (patch_3, line2d_7, clip paths) are left out."""
    if path.suffix.lower() != ".svg" or not path.is_file():
        return []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    seen: list[str] = []
    for name in re.findall(r'\bid="([^"]+)"', text):
        if not _AUTO_IDS.match(name) and name not in seen:
            seen.append(name)
    return seen


@cli.command()
def recipes() -> None:
    """List the cookbook recipes available for `dstory scene --from`."""
    table = Table(title="dstory cookbook")
    table.add_column("Recipe")
    table.add_column("Kind")
    table.add_column("Summary")
    for r in list_recipes():
        table.add_row(r.name, r.kind, r.summary)
    console.print(table)
    console.print("[dim]Use:[/dim] dstory scene <slug> <scene-id> --from <recipe>")


@cli.command()
@click.argument("source", type=click.Path(exists=True))
@click.option("--port", "-p", default=None, type=int,
              help="Port to serve on (default: 8000, or the next free one).")
@click.option("--no-open", is_flag=True, help="Don't open a browser automatically.")
@click.option("--no-vet", is_flag=True, help="Don't vet the story after each save.")
@click.option("--no-browser", is_flag=True,
              help="Vet the text only, without the checks that need a browser.")
@click.option("--no-upgrade", is_flag=True,
              help="Keep the project's story.js/story.css even if they are untouched copies "
                   "from an older dstory (as for `dstory bundle`).")
def preview(source: str, port: int | None, no_open: bool, no_vet: bool, no_browser: bool,
            no_upgrade: bool) -> None:
    """Show a story and reload it as you save.

    SOURCE is a project folder or a story written in Markdown (story.md). The
    page is the one a reader gets. Save data.json, a scene script, story.md or
    its data file and it is built again and reloaded where it was. What
    `dstory vet` finds is listed in a corner of the page, and so is the reason
    when a build fails. dist/ is not touched: run `dstory bundle` (or `dstory
    build`) for the file to send. Ctrl+C to stop.
    """
    import webbrowser

    from .preview import Preview, serve

    try:
        story = Preview(source, vet=not no_vet, browser=False if no_browser else None,
                        upgrade=not no_upgrade, say=lambda text: console.print(f"  {escape(text)}", soft_wrap=True,
                                                       highlight=False))
    except (ValueError, FileNotFoundError) as e:
        console.print(f"[red]{CROSS}[/red] {escape(str(e))}", soft_wrap=True, highlight=False)
        sys.exit(1)
    try:
        httpd = serve(story, port)
    except OSError as e:
        story.close()
        console.print(f"[red]{CROSS}[/red] Could not bind port {port or '8000 to 8019'}: "
                      f"{escape(str(e))} (try --port)", soft_wrap=True)
        sys.exit(1)
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    try:
        story.start()
        if story.state()["error"]:
            story.say(f"not built: {story.state()['error']}")
        console.print(f"[green]{CHECK}[/green] Serving [bold]{escape(str(source))}[/bold] at {url} "
                      "- save a file and the page reloads. Ctrl+C to stop", soft_wrap=True)
        if not no_open:
            webbrowser.open(url)
        httpd.serve_forever()
    except KeyboardInterrupt:
        console.print("\n[dim]Stopped.[/dim]")
    finally:
        httpd.server_close()
        story.close()


@cli.command()
@click.argument("story", type=click.Path(exists=True))
@click.option("--scene", default=None, metavar="ID",
              help="The scene whose headline and chart to show (default: the first with a chart).")
@click.option("--out", "-o", default=None, help="Where to write (default: card.png beside the story).")
def card(story: str, scene: str | None, out: str | None) -> None:
    """Draw the 1200x630 picture a link to STORY previews with.

    STORY is a project folder or a bundled HTML file. The card shows the
    story's title, one scene's headline and that scene's chart, in the story's
    theme. Put it online beside the story and set meta.share_image.
    """
    from .card import card as draw
    try:
        target = draw(story, out, scene=scene)
    except (FileNotFoundError, RuntimeError, ValueError) as e:
        console.print(f"[red]{CROSS}[/red] {escape(str(e))}", soft_wrap=True)
        sys.exit(1)
    console.print(f"[green]{CHECK}[/green] Wrote {escape(str(target))} (1200x630)", soft_wrap=True)
    console.print(f"  Put {target.name} online beside the story, then set its address in data.json, "
                  "under \"meta\":", soft_wrap=True, markup=False)
    console.print(f'    "share_image": "https://your-site.example/{target.name}"',
                  soft_wrap=True, markup=False)
    console.print("  and run dstory bundle again. The address has to start with https://.",
                  soft_wrap=True, markup=False)


@cli.command()
@click.argument("slug", type=click.Path(exists=True, file_okay=False))
@click.argument("theme")
def theme(slug: str, theme: str) -> None:
    """Re-theme project SLUG with a preset name or a brand TOML file.

    Rewrites theme.css, the page's web fonts and meta.theme in data.json.
    Scenes and data are untouched. Then run `dstory bundle SLUG`."""
    from .scaffold import apply_theme
    try:
        if theme.endswith(".toml"):
            brand = Brand.from_toml(theme)
        elif theme in list_presets():
            brand = Brand.from_preset(theme)
        else:
            raise ValueError(f"Unknown theme {theme!r}. Available: {', '.join(list_presets())}, "
                             "or a path to a brand .toml file.")
        if not (Path(slug) / "index.html").exists():
            raise FileNotFoundError(f"{slug} is not a dstory project (no index.html).")
        name = apply_theme(slug, brand)
    except (FileNotFoundError, ValueError) as e:
        console.print(f"[red]{CROSS} Theme failed:[/red] {escape(str(e))}")
        sys.exit(1)
    console.print(f"[green]{CHECK}[/green] {slug} now uses [bold]{name}[/bold]. "
                  f"Run `dstory bundle {slug}` to rebuild.")


@cli.command()
@click.argument("slug")
@click.option("--force", is_flag=True,
              help="Also replace story.js / story.css you edited (backed up to "
                   ".dstory-backup/ first).")
def upgrade(slug: str, force: bool) -> None:
    """Bring project SLUG's story.js and story.css up to this dstory version.

    `dstory bundle` already does this for untouched copies; use this command
    to see the state, restore a deleted file, or (with --force) replace files
    you edited."""
    from .scaffold import runtime_status, upgrade_runtime
    project = Path(slug)
    if not (project / "index.html").exists():
        console.print(f"[red]{CROSS}[/red] {project} is not a dstory project (no index.html).")
        sys.exit(1)
    before = runtime_status(project)
    notes = upgrade_runtime(project, force=force)
    for name, state in before.items():
        if state == "current":
            console.print(f"[green]{CHECK}[/green] {name} is current")
    for n in notes:
        mark = f"[yellow]{WARN}[/yellow]" if "kept" in n else f"[green]{CHECK}[/green]"
        console.print(f"{mark} {n}")


@cli.command()
def themes() -> None:
    """List the bundled theme presets."""
    table = Table(title="dstory presets")
    table.add_column("Name")
    table.add_column("Accent")
    table.add_column("Description")
    for name in list_presets():
        b = Brand.from_preset(name)
        accent = b.colors.get("accent", "")
        desc = b.config.get("brand", {}).get("description", "")
        table.add_row(name, f"[on {accent}]   [/]  {accent}", desc)
    console.print(table)


if __name__ == "__main__":
    cli()
