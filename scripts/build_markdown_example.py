"""Build docs/markdown/: a story written as Markdown, and what dstory makes of it (#78).

    python scripts/build_markdown_example.py          # build the story and write the page
    python scripts/build_markdown_example.py --page   # write the page again from results.json

docs/markdown/britain-quit-coal.md is the whole source of the story: front
matter, three `##` scenes, a `::: chart` block each, and a `{=...}` for
every statistic the text states. This script builds it with the libraries
inlined, vets it in a browser, and records in results.json what the page
then shows: each expression and the text it wrote, what the same file says
after the data changes, and what `dstory build` answers to five edits that
are wrong on purpose.

tests/test_markdown_page.py holds all of it to what dstory answers today.
"""
from __future__ import annotations

import argparse
import html as html_mod
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "markdown"
NAME = "britain-quit-coal"
STORY = OUT / f"{NAME}.md"
TABLE = OUT / "uk-electricity.csv"
HTML = OUT / f"{NAME}.html"
RESULTS = OUT / "results.json"
QMD = ROOT / "docs" / "compare" / "closeread" / f"{NAME}.qmd"

# The data changes: one cell of the table, and what the same story.md then says.
CHANGES: list[dict[str, Any]] = [
    {"cell": "Wind's share in 2024", "find": "2024,Wind,29.3", "replace": "2024,Wind,29.9",
     "tells": "The two numbers that depend on the cell are written again. Nobody edited the text."},
    {"cell": "Wind's share in 2024", "find": "2024,Wind,29.3", "replace": "2024,Wind,31.0",
     "tells": "Now wind is ahead of gas, and the third scene still calls gas the largest "
              "source. Its number was written with <code>rank=source</code>, which says it "
              "is the largest of all sources, so the story is not built."},
    {"cell": "Coal's share in 2013", "find": "2013,Coal,36.4", "replace": "2013,Coal,40.1",
     "tells": "The first scene says no year had a higher share than 2012, and its number "
              "carries <code>rank=year</code>. With this cell that is no longer true."},
]

# The file is wrong: one edit each, and what `dstory build` answers.
MISTAKES: list[dict[str, Any]] = [
    {"what": "A column name is misspelled",
     "find": '{=pp(share_pct, source="Wind", year=2012..2024)}',
     "replace": '{=pp(share, source="Wind", year=2012..2024)}'},
    {"what": "A value is misspelled",
     "find": '{=value(share_pct, source="Wind", year=2024)}',
     "replace": '{=value(share_pct, source="Wnid", year=2024)}'},
    {"what": "A year the table does not have",
     "find": '{=value(share_pct, source="Solar", year=2000)}',
     "replace": '{=value(share_pct, source="Solar", year=1999)}'},
    {"what": "A recipe name is misspelled",
     "find": "::: chart small-multiples", "replace": "::: chart small-multiple"},
    {"what": "A word typed by hand contradicts the number beside it",
     "find": 'Its share {=pp(share_pct, source="Coal", year=2012..2024)} in',
     "replace": 'Its share rose {=pp(share_pct, source="Coal", year=2012..2024):.1f} points in'},
]


def source_text() -> str:
    """The story file as it is served: git may check it out with CRLF."""
    return STORY.read_bytes().replace(b"\r\n", b"\n").decode("utf-8")


def table_text() -> str:
    return TABLE.read_bytes().replace(b"\r\n", b"\n").decode("utf-8")


def _once(text: str, find: str, replace: str) -> str:
    if text.count(find) != 1:
        raise SystemExit(f"{find!r} is in the file {text.count(find)} times; the edit needs it once.")
    return text.replace(find, replace)


def attempt(story: str, table: str, tmp: Path) -> dict[str, Any]:
    """Build `story` over `table` in `tmp`, static checks only. Returns what
    each {=...} wrote, or what the build said when it refused."""
    import dstory
    from dstory.markdown import MarkdownError

    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    (tmp / STORY.name).write_text(story, encoding="utf-8", newline="\n")
    (tmp / TABLE.name).write_text(table, encoding="utf-8", newline="\n")
    try:
        result = dstory.build(tmp / STORY.name, tmp / "out", vet=True, browser=False)
    except MarkdownError as e:
        return {"built": False, "says": str(e)}
    except ValueError as e:
        return {"built": False, "says": str(e)}
    if not result.passed:
        return {"built": False, "says": "; ".join(result.report.to_json()["failures"])}
    return {"built": True, "writes": [n["writes"] for n in result.numbers]}


def measure(tmp: Path) -> dict[str, Any]:
    """Everything on the page that does not need a browser."""
    from dstory.markdown import load

    story, table = source_text(), table_text()
    loaded = load(STORY)
    numbers = [{"line": n["line"], "expression": n["expression"], "writes": n["writes"]}
               for n in loaded.numbers]
    base = attempt(story, table, tmp / "base")
    if not base["built"]:
        raise SystemExit(f"The story does not build: {base['says']}")
    changes = []
    for c in CHANGES:
        got = attempt(story, _once(table, c["find"], c["replace"]), tmp / "change")
        entry = {"cell": c["cell"], "from": c["find"].rsplit(",", 1)[1],
                 "to": c["replace"].rsplit(",", 1)[1], "built": got["built"]}
        if got["built"]:
            entry["rewritten"] = [{"line": n["line"], "expression": n["expression"],
                                   "was": n["writes"], "now": now}
                                  for n, now in zip(numbers, got["writes"]) if now != n["writes"]]
        else:
            entry["says"] = got["says"]
        changes.append(entry)
    mistakes = []
    for m in MISTAKES:
        got = attempt(_once(story, m["find"], m["replace"]), table, tmp / "mistake")
        if got["built"]:
            raise SystemExit(f"{m['what']}: the build went through; the page says it does not.")
        mistakes.append({"what": m["what"], "find": m["find"], "replace": m["replace"],
                         "says": got["says"].replace(str(tmp / "mistake") + "\\", "")})
    return {
        # Blank lines are not counted for the comparison, as on docs/compare.
        "lines": {"markdown": len(story.splitlines()),
                  "markdown_written": sum(1 for line in story.splitlines() if line.strip()),
                  "closeread_qmd_written": sum(
                      1 for line in QMD.read_bytes().decode("utf-8").splitlines() if line.strip())},
        "scenes": [{"id": s["id"], "headline": s["headline"], "text": s.get("commentary", ""),
                    "alt": s.get("alt", "")} for s in loaded.story["scenes"]],
        "numbers": numbers, "changes": changes, "mistakes": mistakes,
    }


def build() -> dict[str, Any]:
    import dstory

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        results = measure(root)
        shutil.copy(STORY, root / STORY.name)
        shutil.copy(TABLE, root / TABLE.name)
        result = dstory.build(root / STORY.name, root / "live", vendor=True, vet=True, browser=True)
        report = result.report.to_json()
        if not (report["passed"] and report["complete"]):
            raise SystemExit(f"The story did not vet clean in a browser: {report['failures']}"
                             if report["complete"] else
                             "No browser: the page records a browser vet. Run: playwright install chromium")
        HTML.write_bytes(result.html.read_bytes())
        results["vet"] = {"passed": True, "complete": True,
                          "dimensions": [d["name"] for d in report["dimensions"]]}
    results = {"dstory": dstory.__version__, **results}
    RESULTS.write_text(json.dumps(results, indent=1, ensure_ascii=False) + "\n",
                       encoding="utf-8", newline="\n")
    return results


# ---------- the page ----------

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>dstory: a story written in Markdown</title>
<meta name="description" content="One Markdown file of __MD_LINES__ lines, built into a vetted scrollytelling story with dstory build. Every statistic in the text is worked out from the data, so it changes when the data does.">
<link rel="canonical" href="https://dkedar7.github.io/dstory/markdown/">
<meta property="og:type" content="website">
<meta property="og:title" content="dstory: a story written in Markdown">
<meta property="og:description" content="One Markdown file of __MD_LINES__ lines, built into a vetted scrollytelling story with dstory build. Every statistic in the text is worked out from the data, so it changes when the data does.">
<meta property="og:url" content="https://dkedar7.github.io/dstory/markdown/">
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
  h3 { font-size: 1.02rem; margin: 1.75rem 0 0.25rem; }
  p, li { color: #333; max-width: 72ch; }
  a { color: inherit; }
  code { font: 0.85em ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
  pre { background: #14110f; color: #f4efe6; padding: 0.9rem 1rem; border-radius: 6px;
        overflow: auto; font-size: 0.8rem; line-height: 1.5; margin: 0.35rem 0 0;
        white-space: pre-wrap; overflow-wrap: anywhere; }
  pre code { font-size: 1em; }
  pre .l { display: block; padding-left: 2.6em; text-indent: -2.6em; min-height: 1.5em; }
  pre .n { color: #8f867a; user-select: none; display: inline-block; width: 2.6em; text-indent: 0; }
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
  .two .label { margin: 0; }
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
  .tag.ok { color: #1d5c33; border-color: #9cc7aa; background: #eaf5ee; }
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
<h1>A story written in Markdown</h1>
<p><code>dstory build story.md</code> turns one Markdown file into a scrollytelling story: front
matter for the title, the theme and the data file, a <code>##</code> heading for each scene, a
<code>::: chart</code> block for its chart, and <code>{=...}</code> wherever the text states a
statistic. dstory works each of those out from the data and writes it into the sentence, so
the author does not type a statistic, and the story changes when the data does.</p>
<p>The file below is the whole source of the story beside it: __MD_LINES__ lines, __MD_WRITTEN__ of
them not blank, with no Python and no JavaScript. It is in the repository as
<a href="__NAME__.md">__NAME__.md</a>, next to its data,
<a href="uk-electricity.csv">uk-electricity.csv</a> (Our World in Data, from Ember and the
Energy Institute). A script builds this page
(<a href="https://github.com/dkedar7/dstory/blob/main/scripts/build_markdown_example.py">scripts/build_markdown_example.py</a>)
and a test checks every answer on it against dstory.</p>

<div class="two">
<div><p class="label">__NAME__.md, all of it</p>
<pre><code>__SOURCE__</code></pre></div>
<div><p class="label">What it builds, live (<a href="__NAME__.html">open it</a>, __KB__ KB, one file, no network)</p>
<div class="frame"><iframe src="__NAME__.html" title="Britain quit coal in twelve years: the story built from the Markdown file, live"></iframe></div></div>
</div>

<h2>What each <code>{=...}</code> wrote</h2>
<p>__N__ expressions, highlighted in the file above. Each one is also registered as a claim with
the rows it was worked out from: the bundle and the vetter work it out again, and a reader who
clicks the number in the story sees those rows and the arithmetic. <code>pp()</code>,
<code>pct()</code> and <code>ratio()</code> write the change in words ("fell 38.5 percentage
points"); add a format, as line 10 does with <code>:.1f</code>, to write the bare figure and
choose the words yourself. The vetter passed the story on all __DIMS__ dimensions in a browser,
with nothing skipped.</p>
<table>
  <tr><th>Line</th><th>In the file</th><th>In the story</th></tr>
__NUMBERS__
</table>

<h2>When the data changes</h2>
<p>The same file, built again after one cell of the table is changed. Nothing in the Markdown
is edited.</p>
<ol class="cases">
__CHANGES__
</ol>

<h2>When the file is wrong</h2>
<p>One edit each, and what <code>dstory build</code> answers. A mistake is reported with the line
it is on, and no file is written.</p>
<ol class="cases">
__MISTAKES__
</ol>

<h2>The same story in Quarto with Closeread</h2>
<p>The <a href="../compare/index.html">side-by-side comparison</a> builds this story's three
charts with Quarto and Closeread from the same table. Its source,
<a href="https://github.com/dkedar7/dstory/blob/main/docs/compare/closeread/__NAME__.qmd">__NAME__.qmd</a>,
is __QMD_LINES__ lines without the blank ones, with the plotting code in Python cells and each
number in the text typed by hand. The file on this page is __MD_WRITTEN__ lines counted the same
way. The comparison page has the measured sizes, build times and accessibility results for
both; it was measured with the released dstory, which is given the table and one command.</p>
<table style="max-width: 46rem">
  <tr><th></th><th>dstory, Markdown</th><th>Quarto with Closeread</th></tr>
  <tr><td>Lines in the source, blank lines left out</td><td class="num">__MD_WRITTEN__</td><td class="num">__QMD_LINES__</td></tr>
  <tr><td>Languages in the source</td><td>Markdown</td><td>Markdown, YAML, Python</td></tr>
  <tr><td>Statistics in the text</td><td>__N__, each worked out from the table</td><td>typed by hand</td></tr>
  <tr><td>A sentence the data contradicts</td><td>the build stops and names the line</td><td>renders as written</td></tr>
</table>

<h2>Try it</h2>
<pre><code>pip install dstory &amp;&amp; playwright install chromium
dstory build story.md                       # writes story/dist/story.html and vets it
dstory draft sales.csv --markdown           # or start from a draft: writes sales/story.md</code></pre>
<p>From Python it is <code>dstory.build("story.md")</code>. The project it writes is an ordinary
dstory project, with the <code>data.json</code> and the scene scripts an author can edit by
hand. The <a href="https://github.com/dkedar7/dstory#write-the-story-in-markdown">README</a>
lists the front-matter keys, the chart options and the seven functions of
<code>{=...}</code>.</p>

<footer>Built with dstory __VERSION__. <a href="../index.html">dstory docs</a> ·
<a href="../compare/index.html">the side-by-side comparison</a> ·
<a href="../evidence/index.html">the vetter benchmark</a> ·
<a href="../stories/index.html">live stories</a></footer>
</main>
</body>
</html>
"""


def _marked(line: str) -> str:
    """One line of the story file, escaped, with each {=...} highlighted."""
    esc = html_mod.escape
    out, pos = [], 0
    while True:
        start = line.find("{=", pos)
        end = line.find("}", start) if start >= 0 else -1
        if start < 0 or end < 0:
            out.append(esc(line[pos:], quote=False))
            return "".join(out)
        out.append(esc(line[pos:start], quote=False))
        out.append("<mark>" + esc(line[start:end + 1], quote=False) + "</mark>")
        pos = end + 1


def render(results: dict[str, Any], story_bytes: int) -> str:
    esc = html_mod.escape
    source = "".join(f'<span class="l"><span class="n">{i}</span>{_marked(line)}</span>'
                     for i, line in enumerate(source_text().splitlines(), 1))
    numbers = "\n".join(
        f'  <tr><td class="num">{n["line"]}</td><td><code>{{={esc(n["expression"], quote=False)}}}</code></td>'
        f'<td>{esc(n["writes"], quote=False)}</td></tr>' for n in results["numbers"])

    changes = []
    for c, told in zip(results["changes"], CHANGES):
        if c["built"]:
            rows = "\n".join(
                f'  <tr><td class="num">{r["line"]}</td><td><code>{{={esc(r["expression"], quote=False)}}}</code></td>'
                f'<td>{esc(r["was"], quote=False)}</td><td><strong>{esc(r["now"], quote=False)}</strong></td></tr>'
                for r in c["rewritten"])
            answer = ('<table>\n  <tr><th>Line</th><th>In the file</th><th>Was</th><th>Now</th></tr>\n'
                      f'{rows}\n</table>')
            tag = '<span class="tag ok">built</span>'
        else:
            answer = (f'<p class="label" style="margin-top: 0.9rem">dstory build says</p>\n'
                      f'<pre class="says"><code>{esc(c["says"], quote=False)}</code></pre>')
            tag = '<span class="tag no">not built</span>'
        changes.append(f"""<li>
<p class="head"><strong>{esc(c["cell"])}: {esc(c["from"])} becomes {esc(c["to"])}</strong>{tag}</p>
<p>{told["tells"]}</p>
{answer}
</li>""")

    mistakes = []
    for m in results["mistakes"]:
        mistakes.append(f"""<li>
<p class="head"><strong>{esc(m["what"])}</strong><span class="tag no">not built</span></p>
<pre class="diff"><code><span class="del">- {esc(m["find"], quote=False)}</span>
<span class="add">+ {esc(m["replace"], quote=False)}</span></code></pre>
<p class="label" style="margin-top: 0.9rem">dstory build says</p>
<pre class="says"><code>{esc(m["says"], quote=False)}</code></pre>
</li>""")

    fill = {"__SOURCE__": source, "__NUMBERS__": numbers, "__CHANGES__": "\n".join(changes),
            "__MISTAKES__": "\n".join(mistakes), "__N__": str(len(results["numbers"])),
            "__MD_LINES__": str(results["lines"]["markdown"]),
            "__MD_WRITTEN__": str(results["lines"]["markdown_written"]),
            "__QMD_LINES__": str(results["lines"]["closeread_qmd_written"]),
            "__DIMS__": str(len(results["vet"]["dimensions"])),
            "__KB__": f"{story_bytes / 1024:.0f}", "__NAME__": NAME,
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
    ap.add_argument("--page", action="store_true",
                    help="write index.html again from the committed results.json")
    args = ap.parse_args(argv)
    results = None if args.page else build()
    write_page(results)
    results = results or json.loads(RESULTS.read_text(encoding="utf-8"))
    for n in results["numbers"]:
        print(f"line {n['line']:>2}  {{={n['expression']}}}  ->  {n['writes']}")
    for c in results["changes"]:
        print(f"change  {c['cell']}: {c['from']} -> {c['to']}: {'built' if c['built'] else 'not built'}")
    for m in results["mistakes"]:
        print(f"mistake {m['what']}: {m['says'].splitlines()[0][:110]}")
    print(f"wrote {OUT.relative_to(ROOT)}/ ({HTML.name} {story_size() / 1024:.0f} KB, "
          f"{results['lines']['markdown']} lines of Markdown)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
