"""Build docs/focus/: a camera that moves over one matplotlib chart (#79).

    python scripts/build_focus_example.py            # build the story and the page from the committed drawings
    python scripts/build_focus_example.py --draw     # run the example first (needs matplotlib)
    python scripts/build_focus_example.py --page     # write the page again from results.json

docs/focus/britain_up_close.py is an ordinary script: pandas, one matplotlib
chart whose parts carry a gid=, and one `dstory.build()` call with a scene of
kind "focus". This script keeps what the example writes (data.json and the
two drawings, as matplotlib drew them) in docs/focus/britain-up-close/,
builds the story from those files, vets it in a browser, measures what the
camera shows at each step on three screens, and records what the vetter
answers to three steps that are wrong on purpose.

The drawings are committed because matplotlib's SVG can differ from one
version or platform to the next; everything after the drawing is the same
bytes everywhere. tests/test_focus_page.py holds the page to what dstory
builds and answers today.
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
OUT = ROOT / "docs" / "focus"
SCRIPT = OUT / "britain_up_close.py"
CSV = OUT / "uk-electricity.csv"
SLUG = "britain-up-close"
PROJECT = OUT / SLUG                       # what the example wrote: data.json and figures/
HTML = OUT / f"{SLUG}.html"
RESULTS = OUT / "results.json"
SCREENS = [(1280, 800), (768, 1024), (390, 844)]

# Steps that are wrong on purpose, and what the vetter answers to each.
MISTAKES: list[dict[str, Any]] = [
    {"what": "A part the chart does not have", "step": 0, "set": {"highlight": "#cole"},
     "tells": "The id is misspelled. This is found without a browser, from the figure "
              "inlined in the file, with the nearest id the chart does have."},
    {"what": "A scale that leaves the part out of view", "step": 0, "set": {"scale": 12},
     "tells": "Twelve times closer than the whole chart, the camera shows a sliver of the "
              "years the step is about. Without a scale, the camera fits the part."},
    {"what": "A highlight the camera is not on", "step": 2, "set": {"highlight": "#gas"},
     "tells": "The camera is on coal near zero in 2024; the gas line is far above the frame, "
              "so the reader sees nothing lit."},
]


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
    """Run the example and keep its data.json and its drawings."""
    with tempfile.TemporaryDirectory(prefix="dstory-focus-") as t:
        project = run_example(Path(t))
        if PROJECT.exists():
            shutil.rmtree(PROJECT)
        (PROJECT / "figures").mkdir(parents=True)
        names = ["data.json"] + [f"figures/{p.name}" for p in sorted((project / "figures").iterdir())]
        for name in names:
            text = (project / name).read_text(encoding="utf-8")
            (PROJECT / name).write_text(text, encoding="utf-8", newline="\n")
            print(f"  kept {SLUG}/{name}")


# ---------------------------------------------------------------- building

def committed_story() -> dict[str, Any]:
    """The story the example wrote, with its figure named by the committed files."""
    story = json.loads((PROJECT / "data.json").read_text(encoding="utf-8"))
    for sc in story["scenes"]:
        fig = sc.get("figure")
        if isinstance(fig, dict):
            sc["figure"] = {k: str(PROJECT / v) for k, v in fig.items() if v}
        elif fig:
            sc["figure"] = str(PROJECT / fig)
    return story


def build_story(project: Path) -> Any:
    """Build the story into `project`. No vet: the caller does it."""
    import dstory
    return dstory.build(committed_story(), project, vet=False)


MEASURE_JS = """(n) => {
  const c = window.STORY.focus('mix');
  const out = [];
  for (let i = 0; i < n; i++) {
    const r = c.inspect(i);
    const f = r.frame;
    const share = (t) => {
      if (!t.rect) return 0;
      const w = Math.max(0, Math.min(t.rect.right, f.right) - Math.max(t.rect.left, f.left));
      const h = Math.max(0, Math.min(t.rect.bottom, f.bottom) - Math.max(t.rect.top, f.top));
      return (w * h) / Math.max(t.rect.width * t.rect.height, 1e-6);
    };
    out.push({scale: r.camera.s, frame: [Math.round(f.width), Math.round(f.height)],
              targets: r.targets.map(t => ({role: t.role, target: String(t.target),
                                            found: t.found, share: share(t)}))});
  }
  c.show(-1, {instant: true});
  return out;
}"""


def measure(html: Path) -> list[dict[str, Any]]:
    """What the camera shows at each step, on each screen: how close it is,
    and how much of the part a step zooms to is in the frame."""
    from playwright.sync_api import sync_playwright
    steps = len(json.loads((PROJECT / "data.json").read_text(encoding="utf-8"))["scenes"][0]["steps"])
    screens = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for w, h in SCREENS:
            page = browser.new_page(viewport={"width": w, "height": h})
            page.goto(html.resolve().as_uri())
            page.wait_for_timeout(600)
            got = page.evaluate(MEASURE_JS, steps)
            screens.append({"width": w, "height": h, "steps": [
                {"scale": round(s["scale"], 1), "frame": s["frame"],
                 "zoom_in_view": next((round(t["share"], 2) for t in s["targets"]
                                       if t["role"] == "zoom_to"), None)}
                for s in got]})
            page.close()
        browser.close()
    return screens


def answer(project: Path, mistake: dict[str, Any]) -> list[str]:
    """What the vetter says about the story with one step changed."""
    import importlib

    from dstory.bundle import bundle
    vet_mod = importlib.import_module("dstory.vet")
    data = json.loads((project / "data.json").read_text(encoding="utf-8"))
    data["scenes"][0]["steps"][mistake["step"]].update(mistake["set"])
    (project / "data.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    bundle(project)
    report = vet_mod.vet(project / "dist" / "story.html", data=project / "data.json",
                         browser=True, out_dir=project / "vetting")
    said = [i for d in report.dimensions for i in d.issues]
    if not said:
        raise SystemExit(f"{mistake['what']}: the vetter passed it; the page says it does not.")
    return said


def build() -> dict[str, Any]:
    import importlib

    import dstory
    vet_mod = importlib.import_module("dstory.vet")
    ok, why = vet_mod.browser_available()
    if not ok:
        raise SystemExit(f"No browser ({why}): the page records a browser vet. "
                         "Run: playwright install chromium")
    with tempfile.TemporaryDirectory(prefix="dstory-focus-") as t:
        tmp = Path(t).resolve()
        result = build_story(tmp / "story")
        report = vet_mod.vet(result.html, data=tmp / "story" / "data.json", browser=True,
                             out_dir=tmp / "vetting")
        rep = report.to_json()
        if not (rep["passed"] and rep["complete"]):
            raise SystemExit(f"The story did not vet clean in a browser: {rep['failures']}")
        HTML.write_bytes(result.html.read_bytes())
        screens = measure(HTML)
        mistakes = []
        for m in MISTAKES:
            shutil.copytree(tmp / "story", tmp / "mistake")
            mistakes.append({"what": m["what"], "step": m["step"], "set": m["set"],
                             "says": answer(tmp / "mistake", m)})
            shutil.rmtree(tmp / "mistake")
    story = json.loads((PROJECT / "data.json").read_text(encoding="utf-8"))
    results = {
        "dstory": dstory.__version__,
        "vet": {"passed": True, "complete": True,
                "dimensions": [d["name"] for d in rep["dimensions"]]},
        "steps": [{k: st[k] for k in ("headline", "commentary", "zoom_to", "pan_to", "scale",
                                      "highlight") if st.get(k) is not None}
                  for st in story["scenes"][0]["steps"]],
        "screens": screens, "mistakes": mistakes,
        "lines": {"script": sum(1 for line in SCRIPT.read_text(encoding="utf-8").splitlines()
                                if line.strip())},
    }
    RESULTS.write_text(json.dumps(results, indent=1, ensure_ascii=False) + "\n",
                       encoding="utf-8", newline="\n")
    return results


# ---------------------------------------------------------------- the page

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>dstory: a camera over your own chart</title>
<meta name="description" content="A focus scene moves a camera over one picture as the reader scrolls: zoom to a part, pan, and highlight. Here it is over a matplotlib chart of Britain's electricity, with what the vetter checks at every step.">
<link rel="canonical" href="https://dkedar7.github.io/dstory/focus/">
<meta property="og:type" content="website">
<meta property="og:title" content="dstory: a camera over your own chart">
<meta property="og:description" content="A focus scene moves a camera over one picture as the reader scrolls: zoom to a part, pan, and highlight. Here it is over a matplotlib chart of Britain's electricity, with what the vetter checks at every step.">
<meta property="og:url" content="https://dkedar7.github.io/dstory/focus/">
<meta property="og:image" content="https://dkedar7.github.io/dstory/agent/scene-countries.png">
<meta name="twitter:card" content="summary_large_image">
<style>
  :root { color-scheme: light; --ink: #1a1a1a; --mute: #5c5c5c; --line: #e4ded4; --bg: #faf7f2; }
  body { margin: 0; padding: 3rem 1.25rem; background: var(--bg); color: var(--ink);
         font: 16px/1.55 system-ui, sans-serif; }
  main { max-width: 76rem; margin: 0 auto; }
  h1 { font-size: 2.1rem; line-height: 1.15; margin: 0 0 0.75rem; max-width: 26ch; }
  h2 { font-size: 1.4rem; line-height: 1.2; margin: 3rem 0 0.5rem; padding-top: 2rem;
       border-top: 1px solid var(--line); }
  p, li { color: #333; max-width: 72ch; }
  a { color: inherit; }
  code { font: 0.85em ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
  pre { background: #14110f; color: #f4efe6; padding: 0.9rem 1rem; border-radius: 6px;
        overflow: auto; font-size: 0.8rem; line-height: 1.5; margin: 0.35rem 0 0;
        white-space: pre-wrap; overflow-wrap: anywhere; }
  pre code { font-size: 1em; }
  pre mark { background: #5b4a12; color: #fff3c4; border-radius: 2px; }
  pre.says { background: #fbeeee; color: #6d1818; border: 1px solid #e0a8a8; }
  pre.diff { background: #fff; color: var(--ink); border: 1px solid var(--line); }
  pre.diff .del { color: #8a1f1f; }
  pre.diff .add { color: #1d5c33; }
  .label { font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.05em;
           color: var(--mute); margin: 0 0 0.5rem; }
  .two { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 1.5rem;
         margin-top: 1rem; align-items: start; }
  @media (max-width: 900px) { .two { grid-template-columns: minmax(0, 1fr); } }
  .frame { border: 1px solid #bbb3a6; border-radius: 8px; overflow: hidden; background: #fff;
           height: 46rem; max-width: 100%; margin-top: 0.35rem; }
  .frame iframe { width: 100%; height: 100%; border: 0; display: block; }
  table { border-collapse: collapse; width: 100%; font-size: 0.9rem; margin: 0.75rem 0 0; }
  th, td { text-align: left; padding: 0.45rem 0.7rem; border-bottom: 1px solid var(--line);
           vertical-align: top; }
  th { font-weight: 600; color: var(--mute); font-size: 0.78rem; text-transform: uppercase;
       letter-spacing: 0.04em; vertical-align: bottom; }
  td.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
  td code { overflow-wrap: anywhere; }
  .tag { font-size: 0.78rem; padding: 0.1rem 0.6rem; border-radius: 999px; border: 1px solid;
         white-space: nowrap; }
  .tag.no { color: #8a1f1f; border-color: #e0a8a8; background: #fbeeee; }
  ol.cases { list-style: none; padding: 0; margin: 1rem 0 0; }
  ol.cases > li { max-width: none; padding: 1.25rem 0; border-top: 1px solid var(--line); }
  .head { display: flex; gap: 0.75rem; align-items: baseline; flex-wrap: wrap; margin: 0 0 0.4rem; }
  .head strong { font-size: 1.02rem; }
  footer { margin: 4rem 0 0; color: var(--mute); font-size: 0.85rem; }
</style>
</head>
<body>
<main>
<h1>A camera over your own chart</h1>
<p>A scene of kind <code>"focus"</code> holds one picture still beside its text and moves a
camera over it as the reader scrolls: each step can zoom to a part of the picture, pan to a
point, set how close the camera is, and highlight parts, which dims the rest. The picture is a
figure of your own: a matplotlib chart, any SVG, or a photo. In slides mode each step is a
slide. With reduced motion turned on, the camera cuts from one place to the next instead of
gliding.</p>
<p>The story beside the code is __STEPS__ steps over one matplotlib chart of Britain's
electricity, 2000 to 2024 (Our World in Data, from Ember and the Energy Institute:
<a href="uk-electricity.csv">uk-electricity.csv</a>). The script that makes it is
<a href="__SCRIPT__">__SCRIPT__</a>, __SCRIPT_LINES__ lines without the blank ones. A script
builds this page
(<a href="https://github.com/dkedar7/dstory/blob/main/scripts/build_focus_example.py">scripts/build_focus_example.py</a>)
and a test holds every answer on it to what dstory does today.</p>

<div class="two">
<div><p class="label">The chart: <code>gid=</code> names the parts a step goes to</p>
<pre><code>__CHART__</code></pre>
<p class="label" style="margin-top: 1.25rem">The scene's steps, as data.json holds them</p>
<pre><code>__STEPS_JSON__</code></pre></div>
<div><p class="label">What it builds, live (<a href="__HTML__">open it</a>, __KB__ KB, one file)</p>
<div class="frame"><iframe src="__HTML__" title="Britain's power, up close: the focus story, live"></iframe></div></div>
</div>

<h2>Click a number</h2>
<p>Every number in the story's text has a receipt. &ldquo;38.5 percentage points&rdquo; is
worked out by a claim, and its panel recomputes it from the rows in your browser. Six more
(39.2%, 11.0%, 9.0%, 0.7%, 29.3%, 30.4%) are in the data but no claim works them out, so
their panels say so and point at the row that holds each one. One is not checked against the
data: &ldquo;ending 142 years of coal power in Britain&rdquo; is true (Britain's first coal
power station opened in 1882), but the data starts in 2000, so nothing on the page can check
it. Its underline is dashed, and its panel says &ldquo;Not checked against the data&rdquo;. The
list at the end of the story counts all eight.</p>

<h2>What the camera shows at each step</h2>
<p>A target is a CSS selector inside the SVG (<code>"#coal"</code>, the id matplotlib wrote
for <code>gid="coal"</code>) or a box <code>[x0, y0, x1, y1]</code> in fractions of the picture.
Without a scale the camera fits the part it zooms to; the camera then stays where the step
left it, and <code>"scale": 1</code> shows the whole picture again. The figures below were
measured in Chromium, on the drawing each screen shows: on a phone that is the narrower
drawing <code>build()</code> makes from the same matplotlib figure. The vetter passed the story
on all __DIMS__ dimensions in a browser, with nothing skipped.</p>
<table>
  <tr><th>Step</th><th>Text</th><th>Goes to</th>__SCREEN_HEADS__</tr>
__STEP_ROWS__
</table>
<p>Each cell is how close the camera is (1 is the whole chart) and, for a step that zooms,
how much of the part is in the frame.</p>

<h2>What the vetter checks</h2>
<p>For every step of a focus scene, on three screen widths: every part a step names is in the
picture, the part it zooms to is in the frame, and each highlighted part can be seen. Below,
one step of the story above is changed, and the vetter answers.</p>
<ol class="cases">
__MISTAKES__
</ol>

<h2>Try it</h2>
<pre><code>pip install "dstory[prep]" matplotlib &amp;&amp; playwright install chromium
python britain_up_close.py              # writes britain-up-close/dist/story.html and vets it
dstory scene my-story map --kind focus --figure map.svg   # or start one from the command line</code></pre>
<p>The project it writes is an ordinary dstory project: the scene and its steps are in
<code>data.json</code>, which you can edit by hand. A scene script of your own can draw on the
picture (<code>window.STORY.figure(mount, scene)</code>) and still have the camera; its
<code>onStep</code> is called after the camera moves. The
<a href="https://github.com/dkedar7/dstory#focus-scenes-a-camera-over-a-picture">README</a>
lists every key. Quarto's Closeread extension offers the same four moves
(<code>zoom-to</code>, <code>pan-to</code>, <code>scale-by</code>, <code>highlight</code>);
the <a href="../compare/index.html">side-by-side comparison</a> builds one story with both.</p>

<footer>Built with dstory __VERSION__. <a href="../index.html">dstory docs</a> ·
<a href="../figures/index.html">figures as scenes</a> ·
<a href="../evidence/index.html">the vetter benchmark</a> ·
<a href="../stories/index.html">live stories</a></footer>
</main>
</body>
</html>
"""


def _chart_lines() -> str:
    """The chart part of the example, escaped, with each gid= highlighted."""
    esc = html_mod.escape
    text = SCRIPT.read_text(encoding="utf-8")
    start = text.index("fig, ax = plt.subplots")
    end = text.index("ax.legend(")
    end = text.index("\n", end)
    out = []
    for line in text[start:end].splitlines():
        out.append(re.sub(r"gid=(?:&quot;|\")[^\"&]*(?:&quot;|\")|gid=source\.lower\(\)",
                          lambda m: f"<mark>{m.group(0)}</mark>", esc(line, quote=False)))
    return "\n".join(out)


def _target(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False)


def render(results: dict[str, Any], story_bytes: int) -> str:
    esc = html_mod.escape
    steps = results["steps"]
    heads = "".join(f'<th>{s["width"]} px</th>' for s in results["screens"])
    rows = []
    for i, st in enumerate(steps):
        moves = [f'{k} <code>{esc(_target(st[k]), quote=False)}</code>'
                 for k in ("zoom_to", "pan_to", "scale", "highlight") if k in st]
        cells = []
        for s in results["screens"]:
            got = s["steps"][i]
            cell = f'{got["scale"]:g}&times;'
            if got["zoom_in_view"] is not None:
                cell += f', {got["zoom_in_view"]:.0%} in view'
            cells.append(f'<td class="num">{cell}</td>')
        rows.append(f'  <tr><td class="num">{i + 1}</td><td><strong>{esc(st["headline"])}</strong>'
                    f'<br>{esc(st.get("commentary", ""))}</td><td>{"<br>".join(moves)}</td>'
                    f'{"".join(cells)}</tr>')
    mistakes = []
    for m, told in zip(results["mistakes"], MISTAKES):
        before = {k: steps[m["step"]].get(k) for k in m["set"]}
        diff = "\n".join(
            (f'<span class="del">- "{k}": {esc(_target(before[k]), quote=False)}</span>\n'
             if before[k] is not None else "")
            + f'<span class="add">+ "{k}": {esc(_target(v), quote=False)}</span>'
            for k, v in m["set"].items())
        says = "\n".join(esc(s, quote=False) for s in m["says"])
        mistakes.append(f"""<li>
<p class="head"><strong>{esc(m["what"])}</strong><span class="tag no">blocked</span></p>
<p>Step {m["step"] + 1}. {told["tells"]}</p>
<pre class="diff"><code>{diff}</code></pre>
<p class="label" style="margin-top: 0.9rem">dstory vet says</p>
<pre class="says"><code>{says}</code></pre>
</li>""")
    fill = {"__CHART__": _chart_lines(),
            "__STEPS_JSON__": esc(json.dumps(steps, indent=1, ensure_ascii=False), quote=False),
            "__STEP_ROWS__": "\n".join(rows), "__SCREEN_HEADS__": heads,
            "__MISTAKES__": "\n".join(mistakes), "__STEPS__": str(len(steps)),
            "__SCRIPT__": SCRIPT.name, "__SCRIPT_LINES__": str(results["lines"]["script"]),
            "__HTML__": HTML.name, "__KB__": f"{story_bytes / 1024:.0f}",
            "__DIMS__": str(len(results["vet"]["dimensions"])),
            "__VERSION__": esc(results["dstory"])}
    page = PAGE
    for key, value in fill.items():
        page = page.replace(key, value)
    return page


def story_size() -> int:
    """The committed story's size as it is served: git may check it out with CRLF."""
    return len(HTML.read_bytes().replace(b"\r\n", b"\n"))


def write_page(results: Optional[dict[str, Any]] = None) -> None:
    results = results or json.loads(RESULTS.read_text(encoding="utf-8"))
    (OUT / "index.html").write_text(render(results, story_size()), encoding="utf-8", newline="\n")


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--draw", action="store_true", help="run the example again first (needs matplotlib)")
    ap.add_argument("--page", action="store_true",
                    help="write index.html again from the committed results.json")
    args = ap.parse_args(argv)
    if args.draw:
        draw()
    results = None if args.page else build()
    write_page(results)
    results = results or json.loads(RESULTS.read_text(encoding="utf-8"))
    for s in results["screens"]:
        print(f"{s['width']:>5} px: " + "  ".join(
            f"{st['scale']:g}x" + (f" ({st['zoom_in_view']:.0%})" if st["zoom_in_view"] is not None else "")
            for st in s["steps"]))
    for m in results["mistakes"]:
        print(f"mistake {m['what']}: {m['says'][0][:110]}")
    print(f"wrote {OUT.relative_to(ROOT)}/ ({HTML.name} {story_size() / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
