"""Live stories on real public data: build docs/stories/.

Each story on the page is the output of ONE command, `dstory draft`, on a
small public CSV. This script runs that command for every story, copies the
single HTML file it wrote into docs/stories/, vets the file in a real
browser, and writes a page that shows each story live next to its command,
its data, how long it took, how big it is, and its vet report.

Nothing is edited by hand between the command and the page. The data comes
from scripts/fetch_story_data.py (Our World in Data, Wikipedia, the City of Seattle).

Usage:
  uv run --extra prep python scripts/build_stories.py             # rebuild docs/stories/
  uv run --extra prep python scripts/build_stories.py --no-browser  # static vet only; for a quick look, do not commit
  uv run --extra prep python scripts/build_stories.py --only SLUG   # one story again (vetted in a browser); the rest as recorded

tests/test_stories.py runs each command again and fails when what it writes
no longer matches the committed file, so the page cannot go stale.
"""

from __future__ import annotations

import argparse
import html as html_mod
import json
import shlex
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
OUT = DOCS / "stories"
RESULTS = OUT / "results.json"

OWID = "Our World in Data"
# csv is relative to docs/. flags are extra `dstory draft` options.
STORIES: list[dict[str, Any]] = [
    {"slug": "britain-quit-coal", "topic": "Energy", "csv": "evidence/data/uk-electricity.csv",
     "title": "Britain quit coal in twelve years", "theme": "warm-print", "mode": "scroll",
     "source": f"{OWID}, from Ember and the Energy Institute",
     "about": "Share of UK electricity by source, 2000 to 2024", "flags": []},
    {"slug": "solar-got-cheap", "topic": "Prices", "csv": "stories/data/solar-module-prices.csv",
     "title": "Solar power got cheap", "theme": "data-fi", "mode": "scroll",
     "source": f"{OWID}, from IRENA and others",
     "about": "Average price of solar modules in 2025 US dollars per watt, 1975 to 2025",
     "flags": []},
    {"slug": "inflation-came-and-went", "topic": "Prices", "csv": "stories/data/g7-inflation.csv",
     "title": "Inflation came and went", "theme": "scientific-bright", "mode": "slides",
     "source": f"{OWID}, from the IMF via the World Bank",
     "about": "Consumer price inflation in the G7, percent a year, 2019 to 2024", "flags": []},
    {"slug": "births-per-woman", "topic": "Population", "csv": "stories/data/births-per-woman.csv",
     "title": "South Korea's birth rate fell furthest", "theme": "minimal-light", "mode": "scroll",
     "source": f"{OWID}, from the UN and the Human Fertility Database",
     "about": "Births per woman in six countries, 1960 to 2023", "flags": []},
    {"slug": "renewable-electricity", "topic": "Energy",
     "csv": "stories/data/renewable-electricity.csv",
     "title": "Denmark's electricity went renewable", "theme": "tech-glow", "mode": "scroll",
     "source": f"{OWID}, from Ember and others",
     "about": "Share of electricity from renewables in eight countries, 2000 and 2024",
     "flags": ["--compare", "points"]},
    {"slug": "marathon-record", "topic": "Sport", "csv": "stories/data/marathon-record.csv",
     "title": "The marathon record fell below two hours", "theme": "brutalist", "mode": "slides",
     "source": "Wikipedia, Marathon world record progression",
     "about": "The men's marathon world record in minutes, 1908 to 2026", "flags": ["--vendor"]},
    {"slug": "co2-per-person", "topic": "Climate", "csv": "evidence/data/co2-per-person-2023.csv",
     "title": "An American emits 29 times what a Nigerian does", "theme": "playful-pastel",
     "mode": "scroll", "source": f"{OWID}, from the Global Carbon Project",
     "about": "CO2 emissions per person in eight countries, 2023", "flags": ["--vendor"]},
    {"slug": "life-expectancy-g7", "topic": "Health", "csv": "evidence/data/life-expectancy-g7.csv",
     "title": "Japan went from last to first", "theme": "editorial-noir", "mode": "scroll",
     "source": f"{OWID}, from the UN and the Human Mortality Database",
     "about": "Life expectancy in the G7, 1960 and 2023", "flags": []},
    # An additive measure, so the draft opens with the animated Vizzu scene;
    # --vendor puts Vizzu and its WebAssembly in the file with the rest (#30).
    {"slug": "wind-took-coals-place", "topic": "Energy", "csv": "stories/data/uk-generation.csv",
     "title": "Wind took coal's place in Britain's electricity", "theme": "editorial-noir",
     "mode": "scroll", "source": f"{OWID}, from Ember and the Energy Institute",
     "about": "Electricity generated in the United Kingdom by source, in terawatt-hours, "
              "every fifth year from 2000 to 2025",
     "flags": ["--vendor"]},
    {"slug": "seattle-bikes", "topic": "Cities", "csv": "stories/data/seattle-bikes.csv",
     "title": "Seattle's bike commute came back", "theme": "scientific-bright", "mode": "scroll",
     "source": "City of Seattle, Fremont Bridge bicycle and scooter counter",
     "about": "Bicycles and scooters crossing Seattle's Fremont Bridge on an average weekday "
              "and weekend day, January to November, 2013 to 2026", "flags": []},
]


def draft_args(story: dict[str, Any], csv: str) -> list[str]:
    """The `dstory draft` arguments for a story, as a reader would type them."""
    args = ["draft", csv, "--title", story["title"], "--source", story["source"],
            "--theme", story["theme"]]
    if story["mode"] != "scroll":
        args += ["--mode", story["mode"]]
    return args + list(story["flags"])


def _quote(arg: str) -> str:
    """Double quotes where needed: they read the same in bash, zsh,
    PowerShell and cmd, and a title may hold an apostrophe."""
    if arg and all(ch.isalnum() or ch in "-_./:" for ch in arg):
        return arg
    if any(ch in arg for ch in '"$`\\'):
        return shlex.quote(arg)
    return f'"{arg}"'


def command(story: dict[str, Any]) -> str:
    """The one command, as shown on the page."""
    return "dstory " + " ".join(_quote(a) for a in draft_args(story, Path(story["csv"]).name))


def run_draft(story: dict[str, Any], project: Path) -> tuple[Any, float]:
    """Run the story's command (plus an output folder, minus the vet, which
    is run and timed on its own). Returns (the CLI result, seconds)."""
    from click.testing import CliRunner

    from dstory.cli import cli
    args = draft_args(story, str(DOCS / story["csv"])) + ["-o", str(project), "--no-vet"]
    t0 = time.perf_counter()
    res = CliRunner().invoke(cli, args, catch_exceptions=False)
    return res, time.perf_counter() - t0


def build_one(story: dict[str, Any], tmp: Path, browser: bool) -> dict[str, Any]:
    import importlib

    import pandas as pd

    from dstory.receipts import receipt_marks
    vet_mod = importlib.import_module("dstory.vet")
    project = tmp / story["slug"]
    res, seconds = run_draft(story, project)
    if res.exit_code != 0:
        raise SystemExit(f"{story['slug']}: dstory draft failed:\n{res.output}")
    html = project / "dist" / "story.html"
    t0 = time.perf_counter()
    # Strict (#75): a number nothing accounts for fails the build of this page.
    report = vet_mod.vet(html, data=project / "data.json", browser=browser, out_dir=tmp / "shots",
                         strict=True)
    vet_seconds = time.perf_counter() - t0
    if not report.passed:
        issues = [f"[{d.name}] {i}" for d in report.dimensions for i in d.issues]
        raise SystemExit(f"{story['slug']}: the story does not vet clean:\n  " + "\n  ".join(issues))
    if browser and report.skipped:
        raise SystemExit(f"{story['slug']}: browser checks did not run: {report.skipped}")
    shutil.copyfile(html, OUT / f"{story['slug']}.html")
    data = json.loads((project / "data.json").read_text(encoding="utf-8"))
    df = pd.read_csv(DOCS / story["csv"])
    recipes = vet_mod._scene_recipes(html.read_text(encoding="utf-8"))
    charts = [recipes.get(s["id"]) or ("vizzu" if s.get("kind") == "vizzu" else s.get("kind") or "")
              for s in data["scenes"]]
    return {
        **{k: story[k] for k in ("slug", "topic", "csv", "title", "theme", "mode", "source", "about")},
        "command": command(story),
        "offline": "--vendor" in story["flags"],
        "rows": int(len(df)), "columns": int(len(df.columns)),
        "scenes": len(data["scenes"]), "claims": len(data.get("claims") or []),
        "receipts": len(receipt_marks(data)),
        "charts": charts,
        "headlines": [s.get("headline") or "" for s in data["scenes"] if s.get("headline")],
        "size_kb": round(html.stat().st_size / 1024, 1),
        "draft_seconds": round(seconds, 1), "vet_seconds": round(vet_seconds, 1),
        "vet": [{"name": d.name, "passed": d.passed, "skipped": d.skipped,
                 "notes": [n for n in d.notes if not n.startswith("Screenshot saved")]}
                for d in report.dimensions],
    }


def build_all(browser: bool, tmp: Optional[Path] = None,
              only: Optional[str] = None) -> dict[str, Any]:
    """Draft, bundle and vet every story. With `only` (a slug), that story
    alone is built again and the others keep what results.json recorded for
    them: for adding a story, or a change that reaches one, on a machine
    that should not hold eight browser runs in a row."""
    import dstory
    own = tmp is None
    tmp = tmp or Path(tempfile.mkdtemp(prefix="dstory-stories-"))
    OUT.mkdir(parents=True, exist_ok=True)
    kept: dict[str, Any] = {}
    if only is not None:
        if only not in {s["slug"] for s in STORIES}:
            raise SystemExit(f"no story named {only!r}")
        was = json.loads(RESULTS.read_text(encoding="utf-8"))
        if not was.get("browser") or not browser:
            raise SystemExit("--only keeps the other stories' browser reports: run it with a browser")
        kept = {s["slug"]: s for s in was["stories"]}
        missing = [s["slug"] for s in STORIES if s["slug"] != only and s["slug"] not in kept]
        if missing:
            raise SystemExit(f"no recorded result for {', '.join(missing)}: run the full build")
    stories = []
    try:
        for s in STORIES:
            if only is not None and s["slug"] != only:
                stories.append(kept[s["slug"]])
                continue
            r = build_one(s, tmp, browser)
            stories.append(r)
            print(f"  {r['slug']}: {r['scenes']} scene(s), {r['size_kb']:.0f} KB, drafted in "
                  f"{r['draft_seconds']} s, vetted in {r['vet_seconds']} s", flush=True)
    finally:
        if own:
            shutil.rmtree(tmp, ignore_errors=True)
    return {"dstory": dstory.__version__, "browser": browser, "stories": stories}


# ---------------------------------------------------------------- the page

def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def write_page(res: dict[str, Any]) -> None:
    esc = html_mod.escape
    stories = res["stories"]
    n = len(stories)
    themes = sorted({s["theme"] for s in stories})
    total_kb = sum(s["size_kb"] for s in stories)

    rows = "\n".join(
        f"<tr><td><a href='#{esc(s['slug'])}'>{esc(s['title'])}</a></td><td>{esc(s['topic'])}</td>"
        f"<td>{esc(s['theme'])}</td><td>{esc(s['mode'])}</td><td class='num'>{s['scenes']}</td>"
        f"<td class='num'>{s['claims']}</td><td class='num'>{s['size_kb']:.0f} KB</td>"
        f"<td class='num'>{s['draft_seconds']:.1f} s</td>"
        f"<td>{'PASS' if all(d['passed'] for d in s['vet']) else 'FAIL'}</td></tr>"
        for s in stories)

    sections = []
    for s in stories:
        dims = "".join(
            f"<li><span class='ok'>{'&#10003;' if d['passed'] else '&#10007;'}</span> {esc(d['name'])}"
            + (" <span class='mute'>(not run)</span>" if d["skipped"] else "")
            + (f" <span class='mute'>&middot; {_plural(len(d['notes']), 'note')}</span>"
               if d["notes"] else "") + "</li>"
            for d in s["vet"])
        notes = [f"{d['name']}: {x}" for d in s["vet"] for x in d["notes"]]
        notes_html = ("<details><summary>" + _plural(len(notes), "note") + " from the vetter</summary><ul>"
                      + "".join(f"<li>{esc(x)}</li>" for x in notes) + "</ul></details>") if notes else ""
        heads = "".join(f"<li>{esc(h)}</li>" for h in s["headlines"])
        offline = ("Opens with no network: the chart libraries are inside the file "
                   "(<code>--vendor</code>)"
                   + (", and so are Vizzu and its WebAssembly, so the animated opener "
                      "plays offline too. Save the file, turn off Wi-Fi and open it"
                      if "vizzu" in s["charts"] else "")
                   + ". So are the theme's fonts (since 0.18): it asks the network for "
                   "nothing."
                   if s["offline"] else
                   "Loads its chart libraries from a CDN; add <code>--vendor</code> to put them in the file.")
        csv_name = Path(s["csv"]).name
        receipts = (f"{_plural(s['receipts'], 'number')} in the text "
                    f"{'opens its' if s['receipts'] == 1 else 'open their'} rows and arithmetic, "
                    "recomputed in your browser: click one with a dotted underline."
                    if s.get("receipts") else
                    "No claim in this story has a figure to link.")
        sections.append(f"""
<section id="{esc(s['slug'])}" class="story">
  <p class="topic">{esc(s['topic'])} &middot; {esc(s['theme'])} &middot; {esc(s['mode'])}</p>
  <h2>{esc(s['title'])}</h2>
  <p class="about">{esc(s['about'])}. Source: {esc(s['source'])}.</p>
  <pre class="cmd"><code>{esc(s['command'])}</code></pre>
  <div class="cols">
    <div class="facts">
      <dl>
        <dt>Data</dt><dd><a href="../{esc(s['csv'])}">{esc(csv_name)}</a>, {s['rows']} rows, {_plural(s['columns'], 'column')}</dd>
        <dt>What it wrote</dt><dd>{_plural(s['scenes'], 'scene')} ({esc(', '.join(c for c in s['charts'] if c))}), {_plural(s['claims'], 'checked claim')}</dd>
        <dt>Receipts</dt><dd>{receipts}</dd>
        <dt>File</dt><dd><a href="{esc(s['slug'])}.html">{esc(s['slug'])}.html</a>, {s['size_kb']:.0f} KB, one file. {offline}</dd>
        <dt>Time</dt><dd>Drafted and bundled in {s['draft_seconds']:.1f} s. Vetted in {s['vet_seconds']:.1f} s{' in a real browser, at desktop, tablet and phone widths' if res['browser'] else ' (static checks only)'}.</dd>
      </dl>
      <p class="label">Headlines it wrote</p>
      <ul class="heads">{heads}</ul>
      <p class="label">Vet report</p>
      <ul class="dims">{dims}</ul>
      {notes_html}
    </div>
    <div class="live">
      <div class="bar">
        <span class="label">Live</span>
        <button type="button" data-size="desktop" aria-pressed="true">Desktop</button>
        <button type="button" data-size="phone" aria-pressed="false">Phone</button>
        <a href="{esc(s['slug'])}.html">Open full page</a>
      </div>
      <div class="frame"><iframe src="{esc(s['slug'])}.html" loading="lazy" title="{esc(s['title'])}: the story, live"></iframe></div>
    </div>
  </div>
</section>""")

    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>dstory: {n} live stories on public data, one command each</title>
<meta name="description" content="{n} data stories on public data. Each is the output of one dstory draft command, embedded as the real single HTML file, with its data, build time, size and vet report.">
<link rel="canonical" href="https://dkedar7.github.io/dstory/stories/">
<meta property="og:type" content="website">
<meta property="og:title" content="dstory: {n} live stories on public data, one command each">
<meta property="og:description" content="{n} data stories on public data. Each is the output of one dstory draft command, embedded as the real single HTML file, with its data, build time, size and vet report.">
<meta property="og:url" content="https://dkedar7.github.io/dstory/stories/">
<meta property="og:image" content="https://dkedar7.github.io/dstory/agent/scene-countries.png">
<meta name="twitter:card" content="summary_large_image">
<style>
  :root {{ color-scheme: light; --ink: #1a1a1a; --mute: #5c5c5c; --line: #e4ded4; --bg: #faf7f2; }}
  body {{ margin: 0; padding: 3rem 1.25rem; background: var(--bg); color: var(--ink);
         font: 16px/1.55 system-ui, sans-serif; }}
  main {{ max-width: 76rem; margin: 0 auto; }}
  h1 {{ font-size: 2.1rem; line-height: 1.15; margin: 0 0 0.75rem; max-width: 26ch; }}
  h2 {{ font-size: 1.5rem; line-height: 1.2; margin: 0.15rem 0 0.35rem; }}
  p {{ color: #333; max-width: 72ch; }}
  a {{ color: inherit; }}
  code {{ font: 0.85em ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
  .mute {{ color: var(--mute); }}
  .scroll {{ overflow-x: auto; }}
  table {{ border-collapse: collapse; width: 100%; font-size: 0.9rem; margin: 1rem 0 0; }}
  th, td {{ text-align: left; padding: 0.45rem 0.7rem; border-bottom: 1px solid var(--line);
           white-space: nowrap; }}
  th {{ font-weight: 600; color: var(--mute); font-size: 0.78rem; text-transform: uppercase;
       letter-spacing: 0.04em; }}
  td.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .story {{ margin: 3.5rem 0 0; padding-top: 2rem; border-top: 1px solid var(--line); }}
  .topic, .label {{ font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.05em;
                   color: var(--mute); margin: 0; }}
  .about {{ margin: 0 0 0.9rem; }}
  pre.cmd {{ background: #14110f; color: #f4efe6; padding: 0.85rem 1rem; border-radius: 6px;
            white-space: pre-wrap; overflow-wrap: anywhere; margin: 0 0 1.25rem;
            font-size: 0.92rem; }}
  .cols {{ display: grid; grid-template-columns: minmax(0, 22rem) minmax(0, 1fr); gap: 1.75rem;
          align-items: start; }}
  @media (max-width: 900px) {{ .cols {{ grid-template-columns: minmax(0, 1fr); }} }}
  dl {{ margin: 0 0 1.1rem; font-size: 0.92rem; }}
  dt {{ font-weight: 600; margin-top: 0.6rem; }}
  dd {{ margin: 0; color: #333; }}
  ul.heads, ul.dims {{ margin: 0.3rem 0 1rem; padding-left: 1.1rem; font-size: 0.92rem; }}
  ul.dims {{ list-style: none; padding-left: 0; }}
  .ok {{ display: inline-block; width: 1.1rem; font-weight: 700; }}
  details {{ font-size: 0.88rem; color: #333; }}
  details ul {{ padding-left: 1.1rem; }}
  .bar {{ display: flex; gap: 0.6rem; align-items: center; margin: 0 0 0.5rem; flex-wrap: wrap; }}
  .bar button {{ font: inherit; font-size: 0.85rem; padding: 0.2rem 0.7rem; border-radius: 999px;
                border: 1px solid #bbb3a6; background: #fff; color: var(--ink); cursor: pointer; }}
  .bar button[aria-pressed="true"] {{ background: var(--ink); color: #fff; border-color: var(--ink); }}
  .bar a {{ font-size: 0.85rem; margin-left: auto; }}
  .frame {{ border: 1px solid #bbb3a6; border-radius: 8px; overflow: hidden; background: #fff;
           height: 640px; max-width: 100%; }}
  .frame.phone {{ width: 390px; height: 720px; margin: 0 auto; border-radius: 22px; }}
  .frame iframe {{ width: 100%; height: 100%; border: 0; display: block; }}
  footer {{ margin: 4rem 0 0; color: var(--mute); font-size: 0.85rem; }}
</style>
</head>
<body>
<main>
<h1>{n} stories on public data, one command each</h1>
<p>Every story below is what <code>dstory draft</code> wrote from a small public CSV: the charts it
picked, the headlines, the alt text, the data table under each chart and the claims the vetter
checks. Nobody edited anything between the command and this page. Each story is embedded as the
real file, so you can scroll it here, switch it to a phone width, or open it on its own.</p>
<p>In every story, decks included, a number with a dotted underline is a receipt. Click it, or
tab to it and press Enter: the story shows the rows the number was worked out from and the
arithmetic, and recomputes the result in your browser from the data inside the file. At the end
of each story, a list shows how every number was checked; printed, each number is a footnote.</p>
<p>You can check all of it. The data is linked, the command is shown, and
<a href="https://github.com/dkedar7/dstory/blob/main/scripts/build_stories.py">scripts/build_stories.py</a>
rebuilds this page from scratch. A test runs every command again and fails if what it writes no
longer matches the file here.</p>
<p>Each story is vetted with <code>--strict</code>: every number and change in its text is
accounted for by a claim or by the story's data, or the build of this page
fails.</p>
<p>The stories use {len(themes)} of the bundled themes and both modes (scroll and slides). Together
the {n} files weigh {total_kb:.0f} KB.</p>

<div class="scroll"><table>
<thead><tr><th>Story</th><th>Topic</th><th>Theme</th><th>Mode</th><th>Scenes</th><th>Claims</th>
<th>Size</th><th>Draft time</th><th>Vet</th></tr></thead>
<tbody>
{rows}
</tbody></table></div>
{''.join(sections)}

<footer>
<p>Built with dstory {esc(res['dstory'])} by <code>scripts/build_stories.py</code>; data fetched by
<code>scripts/fetch_story_data.py</code>. Data: Our World in Data (CC BY 4.0), Wikipedia
(CC BY-SA 4.0), and the City of Seattle (public domain). Draft time is one run on the machine that built this page, without the vet.
See also the <a href="../evidence/index.html">vetter benchmark</a>, the
<a href="../gallery/index.html">cookbook</a> and the <a href="../index.html">docs</a>.</p>
</footer>
</main>
<script>
  // Desktop / Phone: resize the frame around the live story.
  document.querySelectorAll(".live").forEach(function (live) {{
    var frame = live.querySelector(".frame");
    live.querySelectorAll("button[data-size]").forEach(function (btn) {{
      btn.addEventListener("click", function () {{
        frame.classList.toggle("phone", btn.dataset.size === "phone");
        live.querySelectorAll("button[data-size]").forEach(function (b) {{
          b.setAttribute("aria-pressed", String(b === btn));
        }});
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
    ap.add_argument("--no-browser", action="store_true",
                    help="static vet only (a quick look; do not commit the result)")
    ap.add_argument("--page", action="store_true",
                    help="write the page again from the recorded results: nothing is drafted or vetted")
    ap.add_argument("--only", metavar="SLUG",
                    help="build this one story again; the others keep their recorded results")
    args = ap.parse_args(argv)
    if args.page:
        write_page(json.loads(RESULTS.read_text(encoding="utf-8")))
        return 0
    if not args.no_browser:
        import importlib
        ok, why = importlib.import_module("dstory.vet").browser_available()
        if not ok:
            print(f"No browser ({why}). Install it, or pass --no-browser.", file=sys.stderr)
            return 2
    res = build_all(browser=not args.no_browser, only=args.only)
    write_page(res)
    return 0


if __name__ == "__main__":
    sys.exit(main())
