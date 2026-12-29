"""A matplotlib figure as a scene (#77): docs/figures/.

docs/figures/coal_to_wind.py is an ordinary script: pandas, two matplotlib
figures and one `dstory.build()` call. This script keeps what that script
writes (data.json and the two figures, as matplotlib drew them) in
docs/figures/coal-to-wind/, builds the story from those files in three
themes, vets each in a browser and writes the page.

Usage:
  uv run --extra prep python scripts/build_figures.py              # the stories and the page, from the committed drawings
  uv run --extra prep python scripts/build_figures.py --draw       # run the example again first (needs matplotlib)
  uv run --extra prep python scripts/build_figures.py --refresh    # no browser: build the stories again, keep the
                                                                   # vet reports of the last browser run
  uv run --extra prep python scripts/build_figures.py --no-browser # static vet only (a quick look; do not commit)
  uv run --extra prep python scripts/build_figures.py --page       # write the page again from results.json

The drawings are committed because matplotlib's SVG can differ from one
version or platform to the next. Everything after the drawing is the same
bytes everywhere: tests/test_figures_page.py builds the stories again from
the committed drawings and compares, and, where matplotlib is installed, runs
the example and checks it still writes this story. CI also vets the three
committed stories in a browser, which is what makes --refresh safe on a
machine that cannot spare the memory for Chromium.
"""

from __future__ import annotations

import argparse
import copy
import html as html_mod
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "figures"
SCRIPT = OUT / "coal_to_wind.py"
PROJECT = OUT / "coal-to-wind"                      # what the script wrote: data.json and figures/
CSV = ROOT / "docs" / "evidence" / "data" / "uk-electricity.csv"
RESULTS = OUT / "results.json"
SLUG = "coal-to-wind"
THEMES = ["warm-print", "editorial-noir", "data-fi"]   # the first is the one the script asks for


def story_file(theme: str) -> str:
    return f"{SLUG}.{theme}.html"


# ---------------------------------------------------------------- drawing

def run_example(tmp: Path) -> Path:
    """Run the example as a reader would: next to the CSV, in an empty
    folder. Returns the project it wrote."""
    shutil.copyfile(CSV, tmp / CSV.name)
    env = {**os.environ, "MPLBACKEND": "Agg", "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([sys.executable, str(SCRIPT)], cwd=tmp, env=env, capture_output=True,
                          text=True, encoding="utf-8")
    if done.returncode != 0:
        raise SystemExit(f"{SCRIPT.name} failed:\n{done.stdout}\n{done.stderr}")
    return tmp / SLUG


def draw() -> None:
    """Run the example and keep its data.json and its figures."""
    with tempfile.TemporaryDirectory(prefix="dstory-figures-") as t:
        project = run_example(Path(t))
        if PROJECT.exists():
            shutil.rmtree(PROJECT)
        (PROJECT / "figures").mkdir(parents=True)
        for name in ["data.json"] + [f"figures/{p.name}" for p in sorted((project / "figures").iterdir())]:
            text = (project / name).read_text(encoding="utf-8")
            (PROJECT / name).write_text(text, encoding="utf-8", newline="\n")
            print(f"  kept {SLUG}/{name}")


# ---------------------------------------------------------------- building

def committed_story(theme: str) -> dict[str, Any]:
    """The story the example wrote, with each figure named by its committed
    file, in `theme`."""
    story = json.loads((PROJECT / "data.json").read_text(encoding="utf-8"))
    story["meta"]["theme"] = theme

    def absolute(rel: str) -> str:
        return str(PROJECT / rel)
    for sc in story["scenes"]:
        fig = sc.get("figure")
        if isinstance(fig, dict):
            sc["figure"] = {k: absolute(v) for k, v in fig.items() if v}
        elif fig:
            sc["figure"] = absolute(fig)
    return story


def build_story(theme: str, project: Path) -> Any:
    """Build one theme's story into `project`. No vet: the caller does it."""
    import dstory
    return dstory.build(committed_story(theme), project, vet=False)


def figure_facts() -> list[dict[str, Any]]:
    """What dstory did with each drawing, read from the drawing itself."""
    from dstory.figure import figure_spec, process_svg
    story = json.loads((PROJECT / "data.json").read_text(encoding="utf-8"))
    facts = []
    for sc in story["scenes"]:
        spec = figure_spec(sc.get("figure"))
        if not spec:
            continue
        wide = (PROJECT / spec["src"]).read_text(encoding="utf-8")
        markup, info = process_svg(wide, sc["id"])
        fact = {"scene": sc["id"], "headline": sc.get("headline") or "", "file": spec["src"],
                "kb": round(len(wide.encode("utf-8")) / 1024, 1),
                "width_px": round(info["width_px"]), "text_labels": info["text"],
                "theme_colours": sorted(set(re.findall(r"var\(--cat-(\d)\)", markup))),
                "kept_colours": sorted(set(re.findall(r"(?:fill|stroke): (#[0-9a-f]{6})", markup))),
                "narrow": None}
        if spec.get("narrow"):
            narrow = (PROJECT / spec["narrow"]).read_text(encoding="utf-8")
            _, n_info = process_svg(narrow, sc["id"], variant="narrow")
            fact["narrow"] = {"file": spec["narrow"], "width_px": round(n_info["width_px"]),
                              "kb": round(len(narrow.encode("utf-8")) / 1024, 1)}
        facts.append(fact)
    return facts


def build_all(browser: bool) -> dict[str, Any]:
    import importlib

    import dstory
    vet_mod = importlib.import_module("dstory.vet")
    stories = []
    with tempfile.TemporaryDirectory(prefix="dstory-figures-") as t:
        for theme in THEMES:
            project = Path(t) / theme
            result = build_story(theme, project)
            report = vet_mod.vet(result.html, data=project / "data.json", browser=browser,
                                 out_dir=Path(t) / "shots")
            if not report.passed:
                issues = [f"[{d.name}] {i}" for d in report.dimensions for i in d.issues]
                raise SystemExit(f"{theme}: the story does not vet clean:\n  " + "\n  ".join(issues))
            if browser and report.skipped:
                raise SystemExit(f"{theme}: browser checks did not run: {report.skipped}")
            if result.bundle.warnings:
                raise SystemExit(f"{theme}: the bundle warned:\n  " + "\n  ".join(result.bundle.warnings))
            (OUT / story_file(theme)).write_text(result.html.read_text(encoding="utf-8"),
                                                 encoding="utf-8", newline="\n")
            stories.append({
                "theme": theme, "file": story_file(theme),
                "size_kb": round(result.html.stat().st_size / 1024, 1),
                "vet": [{"name": d.name, "passed": d.passed, "skipped": d.skipped,
                         "notes": [n for n in d.notes if not n.startswith("Screenshot saved")]}
                        for d in report.dimensions]})
            print(f"  {theme}: {stories[-1]['size_kb']:.0f} KB, vetted", flush=True)
    data = json.loads((PROJECT / "data.json").read_text(encoding="utf-8"))
    return {"dstory": dstory.__version__, "browser": browser, "title": data["meta"]["title"],
            "claims": len(data.get("claims") or []), "scenes": len(data["scenes"]),
            "figures": figure_facts(), "stories": stories}


def refresh() -> dict[str, Any]:
    """Build the stories again without a browser and keep the vet reports of
    the last browser run. For a change to the bundled runtime on a machine
    short of memory: the static checks run now, and CI vets the committed
    stories in a browser (tests/test_figures_page.py)."""
    old = json.loads(RESULTS.read_text(encoding="utf-8"))
    if not old.get("browser"):
        raise SystemExit("results.json is not from a browser run: do one full run first.")
    recorded = {s["theme"]: s for s in old["stories"]}
    new = build_all(browser=False)
    for s in new["stories"]:
        if s["theme"] not in recorded:
            raise SystemExit(f"{s['theme']} has never been vetted in a browser: do a full run.")
        s["vet"] = recorded[s["theme"]]["vet"]
    return {**new, "browser": True}


# ---------------------------------------------------------------- the page

def write_page(res: dict[str, Any]) -> None:
    esc = html_mod.escape
    script = SCRIPT.read_text(encoding="utf-8")
    first = res["stories"][0]
    lines = len(script.splitlines())

    drawn = "\n".join(
        f"""  <figure class="drawn">
    <img src="{SLUG}/{esc(f['file'])}" alt="The figure for scene {esc(f['scene'])}, as matplotlib drew it: white background, DejaVu Sans, the default blue and orange." loading="lazy">
    <figcaption><a href="{SLUG}/{esc(f['file'])}">{esc(f['file'])}</a>, {f['kb']:.0f} KB, as matplotlib saved it</figcaption>
  </figure>""" for f in res["figures"])

    def colours(f: dict[str, Any]) -> str:
        n = len(f["theme_colours"])
        themed = f"{n} default series colour{'' if n == 1 else 's'} to the theme's" if n else "none to change"
        kept = f"; {', '.join(f['kept_colours'])} kept" if f["kept_colours"] else ""
        return themed + kept

    rows = "\n".join(
        f"<tr><td><code>{esc(f['scene'])}</code></td><td class='num'>{f['width_px']} px</td>"
        f"<td class='num'>{f['text_labels']}</td><td>{esc(colours(f))}</td>"
        f"<td>{'drawn again ' + str(f['narrow']['width_px']) + ' px wide' if f['narrow'] else 'not needed'}</td></tr>"
        for f in res["figures"])

    buttons = "".join(
        f'<button type="button" data-theme="{esc(s["file"])}" aria-pressed="{"true" if i == 0 else "false"}">'
        f'{esc(s["theme"])}</button>' for i, s in enumerate(res["stories"]))

    def vet_cell(s: dict[str, Any]) -> str:
        ok = all(d["passed"] for d in s["vet"])
        notes = sum(len(d["notes"]) for d in s["vet"])
        return ("PASS" if ok else "FAIL") + (f", {notes} note{'' if notes == 1 else 's'}" if notes else ", no notes")

    themes = "\n".join(
        f"<tr><td><a href='{esc(s['file'])}'>{esc(s['theme'])}</a></td><td class='num'>{s['size_kb']:.0f} KB</td>"
        f"<td>{vet_cell(s)}</td></tr>" for s in res["stories"])
    dims = "".join(f"<li><span class='ok'>{'&#10003;' if d['passed'] else '&#10007;'}</span> {esc(d['name'])}</li>"
                   for d in first["vet"])
    how = ("in a real browser, at desktop, tablet and phone widths" if res["browser"]
           else "with the static checks only")

    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>dstory: a matplotlib figure as a scene</title>
<meta name="description" content="A {lines}-line Python script draws two matplotlib figures and passes them to dstory.build(). The page shows the script, the figures as matplotlib drew them, and the story a reader gets, live, in three themes.">
<link rel="canonical" href="https://dkedar7.github.io/dstory/figures/">
<meta property="og:type" content="website">
<meta property="og:title" content="dstory: a matplotlib figure as a scene">
<meta property="og:description" content="A {lines}-line Python script draws two matplotlib figures and passes them to dstory.build(). The page shows the script, the figures as matplotlib drew them, and the story a reader gets, live, in three themes.">
<meta property="og:url" content="https://dkedar7.github.io/dstory/figures/">
<meta property="og:image" content="https://dkedar7.github.io/dstory/agent/scene-countries.png">
<meta name="twitter:card" content="summary_large_image">
<style>
  :root {{ color-scheme: light; --ink: #1a1a1a; --mute: #5c5c5c; --line: #e4ded4; --bg: #faf7f2; }}
  body {{ margin: 0; padding: 3rem 1.25rem; background: var(--bg); color: var(--ink);
         font: 16px/1.55 system-ui, sans-serif; }}
  main {{ max-width: 76rem; margin: 0 auto; }}
  h1 {{ font-size: 2.1rem; line-height: 1.15; margin: 0 0 0.75rem; max-width: 26ch; }}
  h2 {{ font-size: 1.4rem; line-height: 1.2; margin: 3rem 0 0.5rem; padding-top: 2rem;
       border-top: 1px solid var(--line); }}
  p, li {{ color: #333; max-width: 72ch; }}
  a {{ color: inherit; }}
  code {{ font: 0.85em ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
  pre {{ background: #14110f; color: #f4efe6; padding: 1rem 1.1rem; border-radius: 6px;
        overflow-x: auto; font-size: 0.86rem; line-height: 1.5; margin: 0.75rem 0 1rem; }}
  pre code {{ font-size: 1em; }}
  .scroll {{ overflow-x: auto; }}
  table {{ border-collapse: collapse; width: 100%; font-size: 0.9rem; margin: 0.75rem 0 0; }}
  th, td {{ text-align: left; padding: 0.45rem 0.7rem; border-bottom: 1px solid var(--line); }}
  th {{ font-weight: 600; color: var(--mute); font-size: 0.78rem; text-transform: uppercase;
       letter-spacing: 0.04em; white-space: nowrap; }}
  td.num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
  .label {{ font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.05em;
           color: var(--mute); margin: 0 0 0.5rem; }}
  .cols {{ display: grid; grid-template-columns: minmax(0, 24rem) minmax(0, 1fr); gap: 1.75rem;
          align-items: start; margin-top: 1rem; }}
  @media (max-width: 900px) {{ .cols {{ grid-template-columns: minmax(0, 1fr); }} }}
  figure.drawn {{ margin: 0 0 1.25rem; }}
  figure.drawn img {{ display: block; width: 100%; height: auto; border: 1px solid #bbb3a6;
                     border-radius: 6px; background: #fff; }}
  figcaption {{ font-size: 0.85rem; color: var(--mute); margin-top: 0.35rem; }}
  .bar {{ display: flex; gap: 0.6rem; align-items: center; margin: 0 0 0.5rem; flex-wrap: wrap; }}
  .bar button {{ font: inherit; font-size: 0.85rem; padding: 0.2rem 0.7rem; border-radius: 999px;
                border: 1px solid #bbb3a6; background: #fff; color: var(--ink); cursor: pointer; }}
  .bar button[aria-pressed="true"] {{ background: var(--ink); color: #fff; border-color: var(--ink); }}
  .bar .gap {{ width: 0.6rem; }}
  .bar a {{ font-size: 0.85rem; margin-left: auto; }}
  .frame {{ border: 1px solid #bbb3a6; border-radius: 8px; overflow: hidden; background: #fff;
           height: 680px; max-width: 100%; }}
  .frame.phone {{ width: 390px; height: 720px; margin: 0 auto; border-radius: 22px; }}
  .frame iframe {{ width: 100%; height: 100%; border: 0; display: block; }}
  ul.dims {{ list-style: none; padding-left: 0; margin: 0.3rem 0 1rem; font-size: 0.92rem; }}
  .ok {{ display: inline-block; width: 1.1rem; font-weight: 700; }}
  footer {{ margin: 4rem 0 0; color: var(--mute); font-size: 0.85rem; }}
</style>
</head>
<body>
<main>
<h1>A matplotlib figure as a scene</h1>
<p>You may already have the chart: a matplotlib figure in a notebook, a seaborn grid, an SVG from R,
a PNG from a colleague. From dstory 0.17 a scene can show it. Pass the figure to
<code>dstory.build()</code> as the scene's <code>"figure"</code>, or name an SVG or PNG file in
data.json. The figure goes into the same single HTML file as the rest of the story, in the story's
fonts and colours, at a size a phone can read, and the vetter checks it like any other chart.</p>
<p>Everything on this page comes from one script, shown in full below. It reads a public CSV,
draws two figures the usual way and calls <code>dstory.build()</code> once. Nobody edited anything
between the script and this page.</p>

<h2>The script</h2>
<p><a href="coal_to_wind.py">coal_to_wind.py</a>, {lines} lines, with
<a href="../evidence/data/uk-electricity.csv">uk-electricity.csv</a> (Our World in Data, from Ember
and the Energy Institute). Neither figure sets a font or a colour for its lines.</p>
<pre><code>{esc(script)}</code></pre>

<h2>What matplotlib drew, and what the reader sees</h2>
<p>On the left, the two figures as matplotlib saved them. On the right, the story the script
wrote, live: scroll it, switch the theme, or switch to a phone width. The story file is rebuilt
for each theme from the same two drawings; only <code>meta.theme</code> differs.</p>
<div class="cols">
<div>
  <p class="label">As drawn</p>
{drawn}
</div>
<div class="live">
  <div class="bar">
    <span class="label" style="margin:0">Live</span>
    {buttons}
    <span class="gap"></span>
    <button type="button" data-size="desktop" aria-pressed="true">Desktop</button>
    <button type="button" data-size="phone" aria-pressed="false">Phone</button>
    <a href="{esc(first['file'])}" data-open>Open full page</a>
  </div>
  <div class="frame"><iframe src="{esc(first['file'])}" title="{esc(res['title'])}: the story, live"></iframe></div>
</div>
</div>

<h2>What dstory did with each figure</h2>
<ul>
<li><strong>Fonts.</strong> The labels are still text, so they take the story's font, a reader can
select them and a screen reader's user can zoom them. dstory saves the figure with
<code>svg.fonttype: none</code> for this.</li>
<li><strong>Ink and background.</strong> Black, white and grey become the theme's ink and its card
colour, so the figure is not a white box on a dark page.</li>
<li><strong>Series colours.</strong> A colour from matplotlib's or seaborn's default cycle becomes
the theme's colour in the same position. A colour you chose yourself is left alone.</li>
<li><strong>Phones.</strong> A figure wider than a phone is drawn a second time, 4.2 inches wide.
matplotlib lays it out again, so the labels stay a readable size, and the page shows that drawing
under 560 px.</li>
<li><strong>Safety.</strong> A figure is a picture. Scripts, event handlers and anything that
would load from another site are cut from an SVG before it is inlined.</li>
</ul>
<div class="scroll"><table>
<thead><tr><th>Scene</th><th>Width as drawn</th><th>Text labels</th><th>Colours changed</th><th>Phone drawing</th></tr></thead>
<tbody>
{rows}
</tbody></table></div>

<h2>What stays yours</h2>
<ul>
<li>The project keeps each figure as matplotlib saved it, in
<a href="{SLUG}/figures/{esc(Path(res['figures'][0]['file']).name)}"><code>figures/</code></a>. The
restyled copy exists only inside the story file. Replace a file and run <code>dstory bundle</code>
to change the picture.</li>
<li><code>"restyle": false</code> on a scene shows the figure exactly as drawn.
<code>{{"palette": false}}</code>, <code>{{"fonts": false}}</code> and <code>{{"ink": false}}</code>
turn one part off.</li>
<li><code>{{"src": fig, "narrow": phone_fig}}</code> uses your own phone drawing, and
<code>"narrow": False</code> makes none.</li>
<li>The scene is an ordinary scene in <a href="{SLUG}/data.json">data.json</a>. Its headline, alt
text, dataset and claims are edited there, by hand if you like, and a script in
<code>scenes/</code> can draw on top of the figure with
<code>window.STORY.figure(mount, scene)</code>.</li>
</ul>

<h2>Checked like any other scene</h2>
<p>Both scenes name the rows behind their figure, so the reader gets the data table under each
one, and the two changes in the first headline are claims the vetter recomputes from those rows
(click a number with a dotted underline). Each of the three files below was vetted {how}:
the figure must show, fit its card with no sideways scroll, and keep its text readable and its
lines visible against the theme.</p>
<div class="scroll"><table>
<thead><tr><th>Theme</th><th>File size</th><th>Vet</th></tr></thead>
<tbody>
{themes}
</tbody></table></div>
<ul class="dims">{dims}</ul>
<p>What the vetter does not do yet: read the numbers printed inside a figure. A wrong annotation
typed into the figure itself is not caught; the <a href="../evidence/index.html">vetter benchmark</a>
lists that case as a miss. Altair and Plotly figures, and a different figure for each step of a
scrolly scene, are the next milestones.</p>

<footer>
<p>Built with dstory {esc(res['dstory'])} by
<a href="https://github.com/dkedar7/dstory/blob/main/scripts/build_figures.py">scripts/build_figures.py</a>.
The drawings are committed as matplotlib wrote them; a test rebuilds the three stories from them and
fails if a byte differs, and runs the script again where matplotlib is installed. Data: Our World
in Data (CC BY 4.0). See also the <a href="../stories/index.html">live stories</a>, the
<a href="../evidence/index.html">vetter benchmark</a> and the <a href="../index.html">docs</a>.</p>
</footer>
</main>
<script>
  // Theme and Desktop / Phone: swap the story in the frame, or resize the frame around it.
  document.querySelectorAll(".live").forEach(function (live) {{
    var frame = live.querySelector(".frame"), iframe = frame.querySelector("iframe");
    var open = live.querySelector("a[data-open]");
    function press(group, btn) {{
      live.querySelectorAll("button[" + group + "]").forEach(function (b) {{
        b.setAttribute("aria-pressed", String(b === btn));
      }});
    }}
    live.querySelectorAll("button[data-theme]").forEach(function (btn) {{
      btn.addEventListener("click", function () {{
        iframe.src = btn.dataset.theme;
        open.href = btn.dataset.theme;
        press("data-theme", btn);
      }});
    }});
    live.querySelectorAll("button[data-size]").forEach(function (btn) {{
      btn.addEventListener("click", function () {{
        frame.classList.toggle("phone", btn.dataset.size === "phone");
        press("data-size", btn);
      }});
    }});
  }});
</script>
</body>
</html>
"""
    (OUT / "index.html").write_text(page, encoding="utf-8", newline="\n")
    RESULTS.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8",
                       newline="\n")
    print(f"  wrote {OUT / 'index.html'} and results.json")


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--draw", action="store_true",
                    help="run docs/figures/coal_to_wind.py again and keep what it draws (needs matplotlib)")
    ap.add_argument("--refresh", action="store_true",
                    help="no browser: build the stories again and keep the vet reports of the last browser run")
    ap.add_argument("--no-browser", action="store_true",
                    help="static vet only (a quick look; do not commit the result)")
    ap.add_argument("--page", action="store_true",
                    help="write the page again from the recorded results: nothing is built or vetted")
    args = ap.parse_args(argv)
    if args.page:
        write_page(json.loads(RESULTS.read_text(encoding="utf-8")))
        return 0
    if args.refresh:
        if args.draw:
            ap.error("--draw changes the drawings: vet them in a browser (no --refresh)")
        write_page(refresh())
        return 0
    if not args.no_browser:
        import importlib
        ok, why = importlib.import_module("dstory.vet").browser_available()
        if not ok:
            print(f"No browser ({why}). Install it, or pass --no-browser.", file=sys.stderr)
            return 2
    if args.draw:
        draw()
    res = build_all(browser=not args.no_browser)
    write_page(res)
    return 0


if __name__ == "__main__":
    sys.exit(main())
