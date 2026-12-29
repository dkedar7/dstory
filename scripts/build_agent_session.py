"""Build docs/agent/: a session with the dstory MCP server, recorded (#21).

    python scripts/build_agent_session.py          # run the session and write the page
    python scripts/build_agent_session.py --page   # write the page again from session.json

The session starts the real server (`dstory mcp --root <a temp directory>`)
and talks to it over stdio with the MCP Python client, the way Claude Code,
Claude Desktop or Cursor does. The calls are fixed in STEPS below: a script
makes them, not a language model, so the page can be built again and a test
can check it. What the page shows is what the server answered.

Two calls are wrong on purpose (a recipe given columns it does not read, a
headline that contradicts its claim), to show what comes back.

Writes docs/agent/: session.json (every call and every answer, in full),
story.html and data.json (what the session left behind), the screenshot the
last call returned, and index.html. tests/test_agent_session.py replays the
session and holds all of it to what the server answers today.
"""
from __future__ import annotations

import argparse
import base64
import html as html_mod
import json
import os
import shutil
import struct
import sys
import tempfile
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "agent"
DATA = ROOT / "docs" / "evidence" / "data"
FILES = ["china-co2-per-person.csv", "co2-per-person-2023.csv"]
PROJECT = "china-co2-per-person"
SESSION = OUT / "session.json"
SHOT = "scene-countries.png"
SOURCE = "Our World in Data, from the Global Carbon Project"

ADDED = {
    "project": PROJECT, "id": "scene-countries", "recipe": "bar-steps",
    "data_file": "co2-per-person-2023.csv",
    "headline": "China emits 1.9 times as much per person as the United Kingdom",
    "alt": ("Bar chart of CO2 emissions per person in 2023 for eight countries: the United "
            "States 14.3 tonnes, China 8.6, Japan 7.9, Germany 7.0, the United Kingdom 4.5, "
            "Brazil 2.3, India 2.1 and Nigeria 0.5."),
    "source_line": SOURCE,
    "steps": [
        {"headline": "China is second of these eight",
         "commentary": "8.6 tonnes of CO2 per person in 2023.", "state": "China"},
        {"headline": "The United States is still well ahead",
         "commentary": "14.3 tonnes per person.", "state": "United States"},
        {"headline": "The United Kingdom is below China",
         "commentary": "4.5 tonnes per person.", "state": "United Kingdom"},
    ],
}
COLUMNS = {"label": "country", "y": "tonnes_co2_per_person"}
RATIO = {"op": "ratio",
         "after": {"sum": "tonnes_co2_per_person", "where": {"country": "China"}},
         "before": {"sum": "tonnes_co2_per_person", "where": {"country": "United Kingdom"}}}

# Each step: the tool, the arguments, why the call is made, and what its
# answer says. `why` and `tells` are the page's only commentary.
STEPS: list[dict[str, Any]] = [
    {"tool": "draft_story",
     "args": {"path": "china-co2-per-person.csv", "title": "China's CO2 emissions per person",
              "source": SOURCE},
     "why": "Start from the first file: 24 rows, one per year. dstory picks the chart, writes "
            "the headline and the alt text from the data, bundles the story and vets it.",
     "tells": "One scene, and two claims with the recipe each number was worked out by. "
              "<code>self_contained</code> is false: without <code>vendor</code> the charts "
              "load d3 from a CDN, and <code>hint</code> says how to change that."},
    {"tool": "get_story", "args": {"project": PROJECT},
     "why": "Read what the draft holds before changing it.",
     "tells": "Every scene in full with the recipe its chart came from, the claims, and for "
              "each dataset its columns and first rows, without sending all the rows."},
    {"tool": "add_scene", "args": dict(ADDED),
     "why": "Add a second scene from the other file: eight countries in 2023, as a bar chart "
            "with scroll steps. This call does not say which column is which.",
     "tells": "Refused, and nothing was written. The recipe reads columns named "
              "<code>label</code> and <code>value</code>; the answer names the two config "
              "fields to set and lists the columns the file has."},
    {"tool": "add_scene", "args": dict(ADDED, config=COLUMNS),
     "why": "The same call with the two fields the answer named.",
     "tells": "Written: the scene, its eight rows, and the chart script copied from the "
              "cookbook and wired into index.html. The note under <code>fidelity</code> says "
              "the headline states a number that no claim checks yet."},
    {"tool": "set_claim",
     "args": {"project": PROJECT, "id": "china-vs-uk", "scene": "scene-countries",
              "text": "China emits {value:.1f} times as much per person as the United Kingdom",
              "compute": RATIO},
     "why": "Register that number as a claim. The assistant does not type the value: "
            "<code>compute</code> says how to work it out from the rows.",
     "tells": "dstory worked out 8.6 / 4.5 = 1.91, wrote the sentence from it, and kept the "
              "recipe as the claim's <code>from</code>, so the bundle and the vetter work "
              "it out again whenever the data changes."},
    {"tool": "update_scene",
     "args": {"project": PROJECT, "id": "scene-countries",
              "headline": "China emits 2.9 times as much per person as the United Kingdom"},
     "why": "A slip, made on purpose: the headline now says 2.9 times.",
     "tells": "The change is written, and <code>fidelity</code> reports it: the scene says "
              "2.9 times and its claim, named by id, has a ratio of 1.91."},
    {"tool": "bundle_story", "args": {"project": PROJECT, "vendor": True},
     "why": "Try to bundle the story as it stands.",
     "tells": "Refused. A story whose text contradicts its data is not bundled: the answer "
              "lists the drift as data, and the HTML file is left as it was."},
    {"tool": "update_scene",
     "args": {"project": PROJECT, "id": "scene-countries",
              "headline": "China emits 1.9 times as much per person as the United Kingdom"},
     "why": "Put the headline right.",
     "tells": "<code>fidelity.passed</code> is true again."},
    {"tool": "set_meta",
     "args": {"project": PROJECT, "title": "China's emissions per person tripled",
              "deck": "Carbon dioxide per person in China since 2000, and where that leaves "
                      "it among eight countries.",
              "theme": "warm-print", "published": "2026-12-20",
              "sources": [{"name": SOURCE, "url": "https://ourworldindata.org"}]},
     "why": "Give the story its title block, its source and another theme.",
     "tells": "What changed, field by field. The theme is applied at the next bundle."},
    {"tool": "bundle_story", "args": {"project": PROJECT, "vendor": True},
     "why": "Bundle again, with the libraries inlined.",
     "tells": "One HTML file. <code>remote</code> is empty and <code>self_contained</code> "
              "is true: the file loads nothing from the network."},
    {"tool": "vet_story", "args": {"project": PROJECT},
     "why": "Vet the file in a real browser at desktop, tablet and phone widths.",
     "tells": "Passed on all five dimensions, with nothing skipped."},
    {"tool": "get_screenshot", "args": {"project": PROJECT, "scene": "scene-countries"},
     "why": "Look at the scene the session added, as a reader sees it.",
     "tells": "A PNG image, which an assistant that can see reads directly."},
]


# ---------- the session ----------

def _relative(value: Any, root: Path) -> Any:
    """Paths under the session's temp directory, written relative to it."""
    if isinstance(value, dict):
        return {k: _relative(v, root) for k, v in value.items()}
    if isinstance(value, list):
        return [_relative(v, root) for v in value]
    if isinstance(value, str) and str(root) in value:
        return value.replace(str(root) + os.sep, "").replace(str(root), ".").replace("\\", "/")
    return value


def png_size(png: bytes) -> tuple[int, int]:
    if png[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    return struct.unpack(">II", png[16:24])


def record(root: Path) -> tuple[list[dict[str, Any]], bytes]:
    """Run STEPS against `dstory mcp --root root`. Returns each step with the
    server's answer, and the PNG the last call returned."""
    import anyio
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    root = root.resolve()
    for name in FILES:
        shutil.copy(DATA / name, root / name)
    params = StdioServerParameters(
        command=sys.executable,
        args=["-c", "from dstory.cli import cli; cli()", "mcp", "--root", str(root)])
    out: list[dict[str, Any]] = []
    shot: list[bytes] = []

    async def drive() -> None:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                for step in STEPS:
                    r = await session.call_tool(step["tool"], step["args"])
                    if r.isError:
                        raise RuntimeError(f"{step['tool']} failed: {r.content[0].text}")
                    if step["tool"] == "get_screenshot":
                        png = base64.b64decode(r.content[0].data)
                        shot.append(png)
                        w, h = png_size(png)
                        result: Any = {"image": SHOT, "mimeType": r.content[0].mimeType,
                                       "width": w, "height": h}
                    else:
                        result = r.structuredContent or json.loads(r.content[0].text)
                        result = _relative(result.get("result", result), root)
                    out.append({"tool": step["tool"], "args": step["args"], "result": result})

    anyio.run(drive)
    return out, shot[0]


def build() -> dict[str, Any]:
    import dstory

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        steps, png = record(root)
        vet = next(s["result"] for s in steps if s["tool"] == "vet_story")
        if not (vet["passed"] and vet["complete"]):
            raise SystemExit(f"The session's story did not vet clean in a browser: {vet['failures']}"
                             if vet["complete"] else
                             "No browser: the page records a browser vet. Run: playwright install chromium")
        OUT.mkdir(parents=True, exist_ok=True)
        project = root / PROJECT
        (OUT / "story.html").write_bytes((project / "dist" / "story.html").read_bytes())
        (OUT / "data.json").write_text((project / "data.json").read_text(encoding="utf-8"),
                                       encoding="utf-8", newline="\n")
        (OUT / SHOT).write_bytes(png)
    session = {"dstory": dstory.__version__, "files": FILES, "steps": steps}
    SESSION.write_text(json.dumps(session, indent=1, ensure_ascii=False) + "\n",
                       encoding="utf-8", newline="\n")
    return session


# ---------- the page ----------

def abridge(value: Any, text: int = 300, items: int = 6) -> Any:
    """A long answer shortened for the page; session.json has it whole."""
    if isinstance(value, dict):
        return {k: abridge(v, text, items) for k, v in value.items()}
    if isinstance(value, list):
        head = [abridge(v, text, items) for v in value[:items]]
        return head + [f"… {len(value) - items} more"] if len(value) > items else head
    if isinstance(value, str) and len(value) > text:
        return value[:text].rstrip() + " …"
    return value


def outcome(result: dict[str, Any]) -> tuple[str, str]:
    """(css class, label) for a step's answer."""
    if result.get("ok") is False or result.get("bundled") is False:
        return "no", "refused, nothing written"
    if isinstance(result.get("fidelity"), dict) and not result["fidelity"]["passed"]:
        return "warn", "written, drift reported"
    if result.get("passed") is False:
        return "no", "failed"
    return "ok", "ok"


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>dstory: a session with the MCP server, call by call</title>
<meta name="description" content="__N__ calls to the dstory MCP server on two public CSV files, each with the arguments sent and the answer that came back, and the story they built, live.">
<link rel="canonical" href="https://dkedar7.github.io/dstory/agent/">
<meta property="og:type" content="website">
<meta property="og:title" content="dstory: a session with the MCP server, call by call">
<meta property="og:description" content="__N__ calls to the dstory MCP server on two public CSV files, each with the arguments sent and the answer that came back, and the story they built, live.">
<meta property="og:url" content="https://dkedar7.github.io/dstory/agent/">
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
        max-height: 26rem; white-space: pre-wrap; overflow-wrap: anywhere; }
  pre code { font-size: 1em; }
  .label { font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.05em;
           color: var(--mute); margin: 0 0 0.5rem; }
  ol.steps { list-style: none; padding: 0; margin: 1.5rem 0 0; }
  ol.steps > li { max-width: none; padding: 1.5rem 0; border-top: 1px solid var(--line); }
  .head { display: flex; gap: 0.75rem; align-items: baseline; flex-wrap: wrap; margin: 0 0 0.4rem; }
  .n { font-variant-numeric: tabular-nums; color: var(--mute); font-size: 0.9rem; }
  .tool { font: 600 1.05rem ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
  .tag { font-size: 0.78rem; padding: 0.1rem 0.6rem; border-radius: 999px; border: 1px solid; }
  .tag.ok { color: #1d5c33; border-color: #9cc7aa; background: #eaf5ee; }
  .tag.no { color: #8a1f1f; border-color: #e0a8a8; background: #fbeeee; }
  .tag.warn { color: #7a4a00; border-color: #e2c48d; background: #fdf4e3; }
  .io { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.25fr); gap: 1.25rem;
        margin-top: 0.9rem; align-items: start; }
  @media (max-width: 900px) { .io { grid-template-columns: minmax(0, 1fr); } }
  .io .label { margin: 0; }
  .tells { margin: 0.9rem 0 0; }
  .frame { border: 1px solid #bbb3a6; border-radius: 8px; overflow: hidden; background: #fff;
           height: 680px; max-width: 100%; margin-top: 0.75rem; }
  .frame iframe { width: 100%; height: 100%; border: 0; display: block; }
  img.shot { display: block; width: 100%; max-width: 46rem; height: auto; margin-top: 0.75rem;
             border: 1px solid #bbb3a6; border-radius: 6px; }
  table { border-collapse: collapse; width: 100%; max-width: 46rem; font-size: 0.9rem; margin: 0.75rem 0 0; }
  th, td { text-align: left; padding: 0.45rem 0.7rem; border-bottom: 1px solid var(--line); }
  th { font-weight: 600; color: var(--mute); font-size: 0.78rem; text-transform: uppercase;
       letter-spacing: 0.04em; vertical-align: bottom; }
  td.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
  footer { margin: 4rem 0 0; color: var(--mute); font-size: 0.85rem; }
</style>
</head>
<body>
<main>
<h1>A session with the MCP server, call by call</h1>
<p><code>dstory mcp</code> serves dstory to an AI assistant over the Model Context Protocol:
Claude Code, Claude Desktop, Cursor or any other MCP client. The assistant drafts a story from
a data file, adds and edits scenes, registers the numbers the text states, and gets answers it
can act on: which field of a request was wrong, which claim the text contradicts, whether the
file needs the network, and a picture of the result.</p>
<p>This page is one session with the real server, recorded: __N__ calls on two public CSV files,
each with the arguments that were sent and the answer that came back. A script makes the calls
(<a href="https://github.com/dkedar7/dstory/blob/main/scripts/build_agent_session.py">scripts/build_agent_session.py</a>),
not a language model, so the page can be built again and a test checks it against the server.
Two of the calls are wrong on purpose, to show what the server says.</p>

<h2>What the session built</h2>
<p>The story the last bundle wrote, live: <a href="story.html">story.html</a>, __KB__ KB, one
file that loads nothing from the network. The first scene is the draft's; the second was added
by the calls below. <a href="data.json">data.json</a> is the project file the tools edited, in
the same form an author edits by hand.</p>
<div class="frame"><iframe src="story.html" title="__TITLE__: the story the session built, live"></iframe></div>

<table>
  <tr><th>Calls</th><th>Answered ok</th><th>Refused, as data</th><th>Written with a drift reported</th></tr>
  <tr><td class="num">__N__</td><td class="num">__OK__</td><td class="num">__NO__</td><td class="num">__WARN__</td></tr>
</table>

<h2>The calls</h2>
<p>The data: <a href="../evidence/data/china-co2-per-person.csv">china-co2-per-person.csv</a> and
<a href="../evidence/data/co2-per-person-2023.csv">co2-per-person-2023.csv</a> (Our World in Data,
from the Global Carbon Project). Long answers are shortened here, marked with …;
<a href="session.json">session.json</a> has every answer in full. Paths are relative to the
directory the server was started in.</p>
<ol class="steps">
__STEPS__
</ol>

<h2>Try it</h2>
<pre><code>pip install "dstory[mcp]" &amp;&amp; playwright install chromium
claude mcp add dstory -- dstory mcp            # Claude Code</code></pre>
<p>Then ask for a story from a file of your own. The tools are plain functions in
<code>dstory.agent</code>, so the same calls work from Python without a server.</p>

<footer>Recorded with dstory __VERSION__. <a href="../index.html">dstory docs</a> ·
<a href="../evidence/index.html">the vetter benchmark</a> ·
<a href="../stories/index.html">live stories</a></footer>
</main>
</body>
</html>
"""


def render(session: dict[str, Any], story_bytes: int) -> str:
    esc = html_mod.escape

    def block(value: Any) -> str:
        return esc(json.dumps(value, indent=2, ensure_ascii=False), quote=False)

    items, counts = [], {"ok": 0, "no": 0, "warn": 0}
    for i, (step, told) in enumerate(zip(session["steps"], STEPS), 1):
        css, label = outcome(step["result"])
        counts[css] += 1
        extra = (f'\n<img class="shot" src="{SHOT}" width="{step["result"]["width"]}" '
                 f'height="{step["result"]["height"]}" loading="lazy" alt="The screenshot the '
                 'server returned: the scene the session added, a bar chart of eight countries '
                 'beside the text of one of its steps.">' if step["tool"] == "get_screenshot" else "")
        items.append(f"""<li id="step-{i}">
<p class="head"><span class="n">{i} of {len(session["steps"])}</span><span class="tool">{esc(step["tool"])}</span><span class="tag {css}">{label}</span></p>
<p>{told["why"]}</p>
<div class="io">
<div><p class="label">Sent</p><pre><code>{block(step["args"])}</code></pre></div>
<div><p class="label">Came back</p><pre><code>{block(abridge(step["result"]))}</code></pre></div>
</div>
<p class="tells">{told["tells"]}</p>{extra}
</li>""")
    title = next(s["args"]["title"] for s in session["steps"] if s["tool"] == "set_meta")
    fill = {"__N__": str(len(session["steps"])), "__KB__": f"{story_bytes / 1024:.0f}", "__TITLE__": esc(title),
            "__OK__": str(counts["ok"]), "__NO__": str(counts["no"]),
            "__WARN__": str(counts["warn"]), "__STEPS__": "\n".join(items),
            "__VERSION__": esc(session["dstory"])}
    page = PAGE
    for key, value in fill.items():
        page = page.replace(key, value)
    return page


def story_size() -> int:
    """The committed story's size as it is served: git may check it out with CRLF."""
    return len((OUT / "story.html").read_bytes().replace(b"\r\n", b"\n"))


def write_page(session: Optional[dict[str, Any]] = None) -> None:
    session = session or json.loads(SESSION.read_text(encoding="utf-8"))
    (OUT / "index.html").write_text(render(session, story_size()), encoding="utf-8", newline="\n")


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--page", action="store_true",
                    help="write index.html again from the committed session.json")
    args = ap.parse_args(argv)
    session = None if args.page else build()
    write_page(session)
    session = session or json.loads(SESSION.read_text(encoding="utf-8"))
    for i, step in enumerate(session["steps"], 1):
        print(f"{i:>2}  {step['tool']:<15} {outcome(step['result'])[1]}")
    print(f"wrote {OUT.relative_to(ROOT)}/ (story.html {story_size() / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
