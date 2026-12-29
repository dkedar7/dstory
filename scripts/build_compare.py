"""Build docs/compare/: one story built twice, with Closeread and with dstory.

The same dataset (share of UK electricity by source, 2000 to 2024) and the
same three findings, once as a Closeread document rendered by Quarto and once
as the output of `dstory draft`. This script builds both, measures them, and
writes a page with the two files live and the measurements in a table:

  - what the author writes (lines) and the steps from a machine with Python
  - build time (median of three runs)
  - what comes out, with defaults and as one file
  - what the one-file build shows with no network
  - what a 390 px phone shows
  - an axe-core accessibility audit at desktop and phone widths
  - what happens when a word or a number in the prose is wrong

The Closeread source is docs/compare/closeread/britain-quit-coal.qmd. It was
written for this comparison, so read it: if it is not a fair use of
Closeread, the page is wrong and should be fixed.

Run from the repo root:

  uv run --extra all python scripts/build_compare.py             # everything
  uv run --extra all python scripts/build_compare.py --stage dstory     # the dstory side only
  uv run --extra all python scripts/build_compare.py --stage closeread  # the Closeread side only
  uv run --extra all python scripts/build_compare.py --refresh   # write the page from results.json

Everything needs: Quarto (on PATH, or --quarto / $QUARTO), a Python with
jupyter, matplotlib and pandas for Quarto to run the code cells ($QUARTO_PYTHON),
the network (the Closeread extension from GitHub, axe-core from jsDelivr unless
--axe FILE is given, and the chart libraries `--vendor` inlines) and Chromium
(`playwright install chromium`). The dstory side needs Chromium and axe-core
only. --refresh needs nothing: tests/test_compare.py uses it to check that the
committed page is what results.json says.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html as html_mod
import json
import os
import platform
import re
import shutil
import statistics
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
OUT = DOCS / "compare"
RESULTS = OUT / "results.json"
QMD = OUT / "closeread" / "britain-quit-coal.qmd"
CSV = DOCS / "evidence" / "data" / "uk-electricity.csv"
NAME = "britain-quit-coal"

CLOSEREAD = "qmd-lab/closeread@v1.0.1"
AXE_VERSION = "4.14.1"
AXE_URL = f"https://cdn.jsdelivr.net/npm/axe-core@{AXE_VERSION}/axe.min.js"
RUNS = 3
VIEWPORTS = {"desktop": (1280, 800), "phone": (390, 844)}

TITLE = "Britain quit coal in twelve years"
SOURCE = "Our World in Data, from Ember and the Energy Institute"
# The one command. `--vendor` puts the chart libraries in the file, as
# `embed-resources: true` does for the Closeread document.
DRAFT_ARGS = ["draft", "uk-electricity.csv", "--title", TITLE, "--source", SOURCE,
              "--theme", "warm-print", "--vendor"]

# The three findings both stories state, word for word.
SENTENCES = ["Gas share fell 8.9 points between 2000 and 2024",
             "Share by source from 2000 to 2024, one panel each",
             "Coal share fell 31 points between 2000 and 2024, the biggest shift of any source"]
# Errors planted in the prose, one at a time: (what it is, the words, what they become).
EDITS = [("The direction is flipped", "Gas share fell 8.9 points", "Gas share rose 8.9 points"),
         ("Two digits are swapped", "Coal share fell 31 points", "Coal share fell 13 points"),
         ("The year is wrong", "It peaked in 2010", "It peaked in 2016")]

STEPS = {
    "closeread": [
        "Install Quarto (its own installer, or <code>pip install quarto-cli</code>)",
        "<code>pip install jupyter matplotlib pandas</code>",
        "<code>quarto add qmd-lab/closeread</code>",
        "Write the document: the prose, the alt text and the plotting code",
        "<code>quarto render britain-quit-coal.qmd</code>",
    ],
    "dstory": [
        "<code>pip install \"dstory[all]\"</code>",
        "<code>playwright install chromium</code> (for the checks in a browser)",
        "The command above",
    ],
}


# ------------------------------------------------------------------ helpers

def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def run(cmd: list[str], cwd: Optional[Path] = None, env: Optional[dict[str, str]] = None,
        ) -> tuple[int, str, float]:
    """(exit code, output, seconds) of one command."""
    t = time.perf_counter()
    p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or ""), time.perf_counter() - t


def qmd_lines(text: str) -> dict[str, int]:
    """Non-blank lines of a .qmd, by what they are."""
    counts = {"settings": 0, "prose": 0, "code": 0, "markup": 0}
    in_yaml = in_code = False
    for i, line in enumerate(text.splitlines()):
        s = line.strip()
        if not s:
            continue
        if s == "---" and (i == 0 or in_yaml):
            in_yaml = not in_yaml
            counts["settings"] += 1
        elif in_yaml:
            counts["settings"] += 1
        elif s.startswith("```"):
            in_code = not in_code
            counts["markup"] += 1
        elif in_code:
            counts["code"] += 1               # Python, and the `#|` lines that carry the alt text
        elif s.startswith(":::"):
            counts["markup"] += 1
        else:
            counts["prose"] += 1
    counts["total"] = sum(counts.values())
    return counts


def axe_source(path: Optional[str]) -> str:
    if path:
        return Path(path).read_text(encoding="utf-8")
    cache = Path(tempfile.gettempdir()) / "dstory-compare" / f"axe-{AXE_VERSION}.min.js"
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(AXE_URL, timeout=60) as r:      # noqa: S310 (a fixed https URL)
            cache.write_bytes(r.read())
    return cache.read_text(encoding="utf-8")


def png_dpi(data: bytes) -> Optional[float]:
    """Dots per inch from a PNG's pHYs chunk (matplotlib writes it)."""
    i = 8
    while i + 8 <= len(data):
        n, kind = struct.unpack(">I4s", data[i:i + 8])
        if kind == b"pHYs":
            x, _, unit = struct.unpack(">IIB", data[i + 8:i + 17])
            return round(x * 0.0254, 1) if unit == 1 else None
        if kind == b"IDAT":
            return None
        i += 12 + n
    return None


# What the reader gets, read from the page. `kind` picks how a chart is found.
INFO_JS = r"""([kind, sentences]) => {
  const text = document.body.innerText.replace(/\s+/g, " ");
  const said = sentences.filter(s => text.includes(s)).length;
  let charts, of, smallest = null, imgs = [];
  if (kind === "closeread") {
    const all = [...document.querySelectorAll(".sticky img, img.figure-img, figure img")];
    of = 3;
    charts = all.filter(i => i.complete && i.naturalWidth > 0).length;
    imgs = all.filter(i => i.naturalWidth > 0).map(i => ({ natural: i.naturalWidth,
      shown: Math.round(i.getBoundingClientRect().width), src: i.currentSrc.slice(0, 40) }));
  } else {
    const scenes = [...document.querySelectorAll("section.scene")];
    of = scenes.length || 3;
    charts = scenes.filter(s => s.querySelectorAll("svg path, svg line, svg circle, svg rect").length >= 3).length;
    for (const t of document.querySelectorAll("section.scene svg text")) {
      if (!t.textContent.trim()) continue;
      const r = t.getBoundingClientRect();
      let box; try { box = t.getBBox(); } catch (_) { continue; }
      if (!r.height || !box.height) continue;
      const px = parseFloat(getComputedStyle(t).fontSize) * (r.height / box.height);
      if (smallest === null || px < smallest) smallest = px;
    }
  }
  const styled = kind !== "closeread" ||
    !!document.querySelector(".sticky-col-stack") &&
    getComputedStyle(document.querySelector(".sticky-col-stack")).position === "sticky";
  return { said, charts, of, styled, imgs,
           smallest: smallest === null ? null : Math.round(smallest * 10) / 10,
           wide: document.documentElement.scrollWidth, screen: window.innerWidth };
}"""

AXE_JS = r"""() => axe.run(document, { resultTypes: ["violations", "incomplete"] }).then(r => ({
  violations: r.violations.map(v => ({ id: v.id, impact: v.impact, help: v.help, nodes: v.nodes.length,
    first: v.nodes[0].target.join(" ").slice(0, 80) })),
  incomplete: r.incomplete.reduce((n, v) => n + v.nodes.length, 0),
  unsure: r.incomplete.map(v => ({ id: v.id, nodes: v.nodes.length,
    why: [...new Set(v.nodes.map(n => (n.any[0] && n.any[0].data && n.any[0].data.messageKey) || ""))].sort() })),
  passes: r.passes.length }))"""


def look(browser: Any, page_path: Path, kind: str, axe: Optional[str]) -> dict[str, Any]:
    """Open one file with the network off, at each width: what shows, what it
    asked the network for, and (with `axe`) the audit."""
    out: dict[str, Any] = {}
    for name, (w, h) in VIEWPORTS.items():
        ctx = browser.new_context(viewport={"width": w, "height": h}, offline=True)
        page = ctx.new_page()
        asked: set[str] = set()                           # hosts it tried to reach
        missing: set[str] = set()                         # files it expected beside it
        errors: list[str] = []
        page.on("requestfailed", lambda r: (asked.add(re.sub(r"^https?://([^/]+).*", r"\1", r.url))
                                            if r.url.startswith("http") else missing.add(r.url)))
        page.on("pageerror", lambda e: errors.append(str(e)[:160]))
        page.goto(page_path.resolve().as_uri(), wait_until="load")
        page.wait_for_timeout(1500)
        total = page.evaluate("document.documentElement.scrollHeight")
        y = 0
        while y < total:                                  # every scene gets its turn on screen
            page.evaluate(f"window.scrollTo(0, {y})")
            page.wait_for_timeout(200)
            y += h // 2
        page.wait_for_timeout(600)
        info = page.evaluate(INFO_JS, [kind, SENTENCES])
        got = {"sentences": info["said"], "charts": info["charts"], "charts_of": info["of"],
               "styled": info["styled"], "page_errors": len(errors),
               "asked_network_for": sorted(asked), "missing_files": len(missing),
               "page_width": info["wide"], "screen_width": info["screen"]}
        if kind == "closeread":
            got["images"] = [{"natural": i["natural"], "shown": i["shown"]} for i in info["imgs"]]
        else:
            got["smallest_chart_text_px"] = info["smallest"]
        if axe:
            page.add_script_tag(content=axe)
            got["axe"] = page.evaluate(AXE_JS)
        out[name] = got
        ctx.close()
    return out


def first_png_dpi(html: str) -> Optional[float]:
    import base64
    m = re.search(r'src="data:image/png;base64,([^"]+)"', html)
    return png_dpi(base64.b64decode(m.group(1)[:4096] + "=" * (-len(m.group(1)[:4096]) % 4))) if m else None


# ------------------------------------------------------------ the two sides

def closeread_side(work: Path, quarto: str, pw: Any, axe: str) -> dict[str, Any]:
    d = work / "closeread"
    d.mkdir(parents=True)
    src = QMD.read_text(encoding="utf-8")
    (d / f"{NAME}.qmd").write_text(src, encoding="utf-8", newline="\n")
    shutil.copyfile(CSV, d / CSV.name)
    code, said, _ = run([quarto, "add", CLOSEREAD, "--no-prompt"], cwd=d)
    if code:
        raise SystemExit(f"quarto add failed:\n{said}")
    ext = (d / "_extensions" / "qmd-lab" / "closeread" / "_extension.yml").read_text(encoding="utf-8")
    seconds = []
    for i in range(RUNS + 1):                # the first run warms up, and is not counted
        code, said, took = run([quarto, "render", f"{NAME}.qmd"], cwd=d)
        if code:
            raise SystemExit(f"quarto render failed:\n{said}")
        if i:
            seconds.append(round(took, 1))
    one = d / f"{NAME}.html"
    built = OUT / "closeread" / f"{NAME}.html"
    built.write_bytes(one.read_bytes().replace(b"\r\n", b"\n"))

    # What Quarto writes with no option: a page and a folder beside it.
    (d / "default.qmd").write_text(src.replace("    embed-resources: true\n", ""),
                                   encoding="utf-8", newline="\n")
    code, said, _ = run([quarto, "render", "default.qmd"], cwd=d)
    if code:
        raise SystemExit(f"quarto render (default) failed:\n{said}")
    beside = [p for p in (d / "default_files").rglob("*") if p.is_file()]
    alone = work / "closeread-alone"
    alone.mkdir()
    shutil.copyfile(d / "default.html", alone / "default.html")

    # The three errors, typed into the prose. Quarto is asked to render them.
    wrong = src
    for _, old, new in EDITS:
        assert old in wrong, old
        wrong = wrong.replace(old, new)
    (d / "wrong.qmd").write_text(wrong, encoding="utf-8", newline="\n")
    code, said, _ = run([quarto, "render", "wrong.qmd"], cwd=d)
    page = (d / "wrong.html").read_text(encoding="utf-8") if (d / "wrong.html").exists() else ""
    flat = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", page))
    edits = [{"what": what, "before": old, "after": new,
              "verdict": "stopped" if code else ("published" if new in flat else "dropped"),
              "said": []} for what, old, new in EDITS]

    py = os.environ.get("QUARTO_PYTHON") or sys.executable
    _, mpl, _ = run([py, "-c", "import matplotlib as m, pandas as p; "
                               "print(m.__version__, p.__version__, m.rcParams['font.size'])"])
    mpl_version, pandas_version, font_pt = (mpl.split() + ["", "", "10"])[:3]
    browser = pw.chromium.launch()           # only now: nothing else runs while a build is timed
    seen = look(browser, built, "closeread", axe)
    alone_seen = look(browser, alone / "default.html", "closeread", None)["desktop"]
    browser.close()
    dpi = first_png_dpi(built.read_text(encoding="utf-8"))
    for got in seen.values():
        # A figure is a picture: its labels shrink with it. matplotlib's
        # default label is `font.size` points tall in a picture of `dpi`.
        sizes = [float(font_pt) * dpi / 72 * i["shown"] / i["natural"] for i in got["images"]] if dpi else []
        got["smallest_chart_text_px"] = round(min(sizes), 1) if sizes else None
    return {
        "tool": "Closeread",
        "versions": {"quarto": run([quarto, "--version"])[1].strip(),
                     "closeread": re.search(r"^version:\s*(\S+)", ext, re.M).group(1),
                     "matplotlib": mpl_version, "pandas": pandas_version},
        "source": f"closeread/{NAME}.qmd", "source_sha256": sha(QMD),
        "lines": qmd_lines(src),
        "build_seconds": seconds, "build_median": round(statistics.median(seconds), 1),
        "file": f"closeread/{NAME}.html", "bytes": built.stat().st_size, "sha256": sha(built),
        "default": {"files": 1 + len(beside),
                    "bytes": (d / "default.html").stat().st_size + sum(p.stat().st_size for p in beside),
                    "alone": alone_seen},
        "figure": {"dpi": dpi, "label_pt": float(font_pt)},
        "seen": seen,
        "edits": edits,
        "edits_exit_code": code,
    }


def unreleased_changes() -> bool:
    """True while CHANGELOG.md lists changes under [Unreleased]. The dstory
    measured is then the main branch, ahead of the version it reports, and
    the page says so instead of naming a release that does not have them."""
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    part = text.split("## [Unreleased]", 1)[-1].split("\n## [", 1)[0]
    return any(line.startswith("- ") for line in part.splitlines())


def _dstory_label(versions: dict, long: bool = False) -> str:
    v = versions["dstory"]
    if not versions.get("unreleased"):
        return f"dstory {v}"
    if long:
        return (f"dstory from its main branch, after {v} (with the changes its changelog "
                f"lists as unreleased)")
    return f"dstory (main, after {v})"


def _dstory(args: list[str], cwd: Path) -> tuple[int, str, float]:
    return run([sys.executable, "-c", "from dstory.cli import cli; cli()"] + args, cwd=cwd,
               env={**os.environ, "PYTHONIOENCODING": "utf-8", "NO_COLOR": "1", "COLUMNS": "200"})


def dstory_side(work: Path, pw: Any, axe: str) -> dict[str, Any]:
    import dstory
    d = work / "dstory"
    d.mkdir(parents=True)
    shutil.copyfile(CSV, d / CSV.name)
    seconds = []
    for i in range(RUNS + 1):                # the first run warms up, and is not counted
        code, said, took = _dstory(DRAFT_ARGS + ["-o", f"run{i}"], d)
        if code:
            raise SystemExit(f"dstory draft failed:\n{said}")
        if i:
            seconds.append(round(took, 1))
    project = d / "run0"
    built = OUT / "dstory" / f"{NAME}.html"
    built.parent.mkdir(parents=True, exist_ok=True)
    built.write_bytes((project / "dist" / "story.html").read_bytes())
    story = json.loads((project / "data.json").read_text(encoding="utf-8"))

    # With no option: one file that fetches its chart libraries.
    code, said, _ = _dstory([a for a in DRAFT_ARGS if a != "--vendor"] + ["-o", "plain", "--no-vet"], d)
    if code:
        raise SystemExit(f"dstory draft (default) failed:\n{said}")
    plain = d / "plain" / "dist" / "story.html"

    # The same three errors, one at a time, in the scene's own words. The
    # claims are left as `dstory draft` registered them.
    edits = []
    for n, (what, old, new) in enumerate(EDITS):
        proj = d / f"wrong{n}"
        shutil.copytree(project, proj)
        data = json.loads((proj / "data.json").read_text(encoding="utf-8"))
        hit = 0
        for s in data["scenes"]:
            for holder in [s] + list(s.get("steps") or []):
                for k in ("headline", "commentary"):
                    if isinstance(holder.get(k), str) and old in holder[k]:
                        holder[k] = holder[k].replace(old, new)
                        hit += 1
        assert hit == 1, (old, hit)
        (proj / "data.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
        code, said, _ = _dstory(["bundle", proj.name, "--vendor"], d)
        if code:
            # "✗ Bundle failed: ...:" and then one "  - " line per scene that drifted.
            bullets = [re.sub(r"\s+", " ", b).strip() for b in re.split(r"\n\s+- ", said)[1:]]
            verdict, lines = "stopped", bullets[:1]
        else:
            # Built. Does the vetter say anything about it?
            _, report, _ = _dstory(["vet", f"{proj.name}/dist/story.html", "--data",
                                    f"{proj.name}/data.json", "--no-browser", "--json"], d)
            notes = [n for dim in json.loads(report[report.index("{"):])["dimensions"]
                     for n in dim["notes"] + dim.get("issues", []) if old in n or new in n]
            verdict, lines = ("noted" if notes else "published"), notes[:1]
        edits.append({"what": what, "before": old, "after": new, "verdict": verdict, "said": lines})

    browser = pw.chromium.launch()
    seen = look(browser, built, "dstory", axe)
    plain_seen = look(browser, plain, "dstory", None)["desktop"]
    browser.close()
    return {
        "tool": "dstory",
        "versions": {"dstory": dstory.__version__, "unreleased": unreleased_changes()},
        "command": "dstory " + " ".join(f'"{a}"' if " " in a else a for a in DRAFT_ARGS),
        "lines": {"total": 1},
        "drafted": {"scenes": len(story["scenes"]), "claims": len(story.get("claims") or [])},
        "build_seconds": seconds, "build_median": round(statistics.median(seconds), 1),
        "file": f"dstory/{NAME}.html", "bytes": built.stat().st_size, "sha256": sha(built),
        "default": {"files": 1, "bytes": plain.stat().st_size, "alone": plain_seen},
        "seen": seen,
        "edits": edits,
    }


# ------------------------------------------------------------------ the page

def _kb(n: int) -> str:
    return f"{n / 1024:,.0f} KB"


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _axe_cell(seen: dict[str, Any]) -> str:
    esc = html_mod.escape
    parts = []
    for name in VIEWPORTS:
        a = seen[name]["axe"]
        v = a["violations"]
        nodes = sum(x["nodes"] for x in v)
        line = (f"<strong>{name.capitalize()}:</strong> "
                + ("no failures" if not v else f"{_plural(len(v), 'rule')} failed on {_plural(nodes, 'element')}"))
        if v:
            line += " (" + "; ".join(f"{esc(x['id'])}, {esc(x['impact'] or 'n/a')}" for x in v) + ")"
        line += f". {a['passes']} rules passed"
        if a["incomplete"]:
            line += f", {_plural(a['incomplete'], 'element')} it could not judge"
        parts.append(line + ".")
    return "<br>".join(parts)


def _offline_cell(seen: dict[str, Any]) -> str:
    esc = html_mod.escape
    d = seen["desktop"]
    asked = d["asked_network_for"]
    line = (f"{d['charts']} of {d['charts_of']} charts drawn, {d['sentences']} of {len(SENTENCES)} "
            f"findings shown, {_plural(d['page_errors'], 'script error')}. ")
    line += ("It asked the network for nothing." if not asked else
             "It asked the network for: " + ", ".join(f"<code>{esc(h)}</code>" for h in asked) + ".")
    return line


def _alone_cell(default: dict[str, Any], what: str) -> str:
    a = default["alone"]
    return (f"{_plural(default['files'], 'file')}, {_kb(default['bytes'])}. {what} it shows "
            f"{a['sentences']} of {len(SENTENCES)} findings and {a['charts']} of "
            f"{a['charts_of']} charts.")


def _phone_cell(seen: dict[str, Any], note: str) -> str:
    p = seen["phone"]
    fits = p["page_width"] <= p["screen_width"] + 1
    size = p.get("smallest_chart_text_px")
    line = ("Fits the screen. " if fits else
            f"The page is {p['page_width']} px wide on a {p['screen_width']} px screen. ")
    if size is not None:
        line += f"Smallest chart label: about {size:g} px. "
    return line + note


def _edits_cell(side: dict[str, Any]) -> str:
    esc = html_mod.escape
    items = []
    for e in side["edits"]:
        said = f" <span class='mute'>{esc(e['said'][0])}</span>" if e["said"] else ""
        if e["verdict"] == "stopped":
            items.append(f"<li><strong>Stopped.</strong> No file is written.{said}</li>")
        elif e["verdict"] == "noted":
            items.append("<li><strong>Built, with a note.</strong> The page says "
                         f"&ldquo;{esc(e['after'])}&rdquo;; <code>dstory vet</code> says:{said}</li>")
        elif e["verdict"] == "published":
            items.append("<li><strong>Published.</strong> The page says "
                         f"&ldquo;{esc(e['after'])}&rdquo;, and nothing is reported.</li>")
        else:
            items.append("<li>Not on the page, and nothing is reported.</li>")
    return "<ol>" + "".join(items) + "</ol>"


def write_page(res: dict[str, Any]) -> None:
    esc = html_mod.escape
    c, d = res["closeread"], res["dstory"]
    cl = c["lines"]
    cv, dv = c["versions"], d["versions"]
    edits_head = "".join(
        f"<li>{esc(e['what'])}: &ldquo;{esc(e['before'])}&rdquo; becomes &ldquo;{esc(e['after'])}&rdquo;</li>"
        for e in d["edits"])
    steps = {k: "<ol>" + "".join(f"<li>{s}</li>" for s in v) + "</ol>" for k, v in STEPS.items()}
    cn = [e["verdict"] for e in c["edits"]]
    dn = [e["verdict"] for e in d["edits"]]
    c_sum = (f"Quarto renders what the author typed: exit code {c['edits_exit_code']}, and "
             f"{cn.count('published')} of the {len(cn)} wrong sentences are on the page.")
    d_sum = (f"Here it stopped {dn.count('stopped')} of the {len(dn)} builds"
             + (f" and built {dn.count('noted')} with a note that the claim's sentence is no "
                "longer in the story" if dn.count("noted") else "")
             + (f"; {dn.count('published')} went through with nothing said" if dn.count("published") else "")
             + ". A note is weaker than a stop: the file is written.")
    fig = c["figure"]
    phone_scale = min((i["shown"] / i["natural"] for i in c["seen"]["phone"]["images"]), default=0)
    rows = [
        ("What the author writes",
         f"{cl['total']} lines in one .qmd file (shown above): {cl['code']} of Python "
         f"(with the alt text), {cl['prose']} of prose, {cl['settings']} of settings and "
         f"{cl['markup']} of markup.",
         f"1 command. dstory picks the charts and writes the headlines, the alt text and the claims "
         f"from the CSV ({_plural(d['drafted']['scenes'], 'scene')}, {_plural(d['drafted']['claims'], 'claim')}). "
         "They are text in <code>data.json</code>, to edit."),
        ("Steps, from a machine with Python", steps["closeread"], steps["dstory"]),
        (f"Build time (median of {RUNS}, after a warm-up run)",
         f"{c['build_median']:g} s for <code>quarto render</code>. The {RUNS} runs: "
         f"{', '.join(f'{s:g}' for s in c['build_seconds'])} s.",
         f"{d['build_median']:g} s for <code>dstory draft</code>, which also opens the story in a "
         f"browser at three widths and checks it. The {RUNS} runs: "
         f"{', '.join(f'{s:g}' for s in d['build_seconds'])} s."),
        ("What comes out, with no option",
         _alone_cell(c["default"], "A page and a folder beside it. Sent on its own, as an email "
                                   "attachment would be, the page has lost its styles, scripts "
                                   "and figures:"),
         _alone_cell(d["default"], "Its chart libraries come from a CDN, so with no network")),
        ("As one file",
         f"<code>embed-resources: true</code>: {_kb(c['bytes'])}.",
         f"<code>--vendor</code>: {_kb(d['bytes'])}."),
        ("That file, opened with no network", _offline_cell(c["seen"]),
         _offline_cell(d["seen"]) + (
             " Those are the theme's web fonts: without them the system's fonts stand in."
             if d["seen"]["desktop"]["asked_network_for"] else
             " The theme's fonts are in the file too (since 0.18).")),
        ("On a 390 px phone",
         _phone_cell(c["seen"], "The figures are pictures, so their labels shrink with them "
                                "(calculated; see the notes). Without the style line in the "
                                "document's settings the page is wider than the screen."),
         _phone_cell(d["seen"], "The charts are drawn again for the width, and "
                                "<code>dstory draft</code> stops when a label would be too small "
                                "to read.")),
        (f"Accessibility audit (axe-core {res['axe']})", _axe_cell(c["seen"]), _axe_cell(d["seen"])),
        ("A wrong word or number in the prose (see below)", _edits_cell(c), _edits_cell(d)),
    ]
    table = "\n".join(f"<tr><th scope='row'>{h}</th><td>{a}</td><td>{b}</td></tr>" for h, a, b in rows)

    frames = "\n".join(f"""    <div class="side">
      <p class="label">{esc(s['tool'])} &middot; {_kb(s['bytes'])} &middot; <a href="{esc(s['file'])}">open full page</a></p>
      <div class="frame phone"><iframe src="{esc(s['file'])}" loading="lazy" title="The story built with {esc(s['tool'])}, live"></iframe></div>
    </div>""" for s in (c, d))

    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>dstory: the same story built with Closeread and with dstory</title>
<meta name="description" content="One dataset and one story, built with Closeread on Quarto and with dstory. Both files are live on the page, next to what the author wrote, the build time, the size, what shows offline and on a phone, an axe-core audit, and what happens when the prose is wrong.">
<link rel="canonical" href="https://dkedar7.github.io/dstory/compare/">
<meta property="og:type" content="website">
<meta property="og:title" content="dstory: the same story built with Closeread and with dstory">
<meta property="og:description" content="One dataset and one story, built with Closeread on Quarto and with dstory. Both files are live on the page, next to what the author wrote, the build time, the size, what shows offline and on a phone, an axe-core audit, and what happens when the prose is wrong.">
<meta property="og:url" content="https://dkedar7.github.io/dstory/compare/">
<meta property="og:image" content="https://dkedar7.github.io/dstory/agent/scene-countries.png">
<meta name="twitter:card" content="summary_large_image">
<style>
  :root {{ color-scheme: light; --ink: #1a1a1a; --mute: #5c5c5c; --line: #e4ded4; --bg: #faf7f2; }}
  body {{ margin: 0; padding: 3rem 1.25rem; background: var(--bg); color: var(--ink);
         font: 16px/1.55 system-ui, sans-serif; }}
  main {{ max-width: 76rem; margin: 0 auto; }}
  h1 {{ font-size: 2.1rem; line-height: 1.15; margin: 0 0 0.75rem; max-width: 26ch; }}
  h2 {{ font-size: 1.5rem; line-height: 1.2; margin: 3rem 0 0.5rem; }}
  p, li {{ color: #333; }}
  p {{ max-width: 72ch; }}
  a {{ color: inherit; }}
  code {{ font: 0.85em ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
  .mute {{ color: var(--mute); }}
  pre.cmd {{ background: #14110f; color: #f4efe6; padding: 0.85rem 1rem; border-radius: 6px;
            white-space: pre-wrap; overflow-wrap: anywhere; margin: 0.5rem 0 1.25rem; font-size: 0.92rem; }}
  pre.src {{ background: #fff; border: 1px solid var(--line); border-radius: 6px; padding: 0.85rem 1rem;
            font-size: 0.8rem; line-height: 1.45; overflow-x: auto; max-height: 30rem; margin: 0.5rem 0 0; }}
  details {{ font-size: 0.92rem; margin: 0 0 1.25rem; }}
  summary {{ cursor: pointer; }}
  .label {{ font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.05em; color: var(--mute);
           margin: 0 0 0.4rem; }}
  .bar {{ display: flex; gap: 0.6rem; align-items: center; margin: 1.5rem 0 0.75rem; flex-wrap: wrap; }}
  .bar button {{ font: inherit; font-size: 0.85rem; padding: 0.2rem 0.7rem; border-radius: 999px;
                border: 1px solid #bbb3a6; background: #fff; color: var(--ink); cursor: pointer; }}
  .bar button[aria-pressed="true"] {{ background: var(--ink); color: #fff; border-color: var(--ink); }}
  .sides {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1.5rem; }}
  .sides.desktop {{ grid-template-columns: minmax(0, 1fr); }}
  @media (max-width: 860px) {{ .sides {{ grid-template-columns: minmax(0, 1fr); }} }}
  .frame {{ border: 1px solid #bbb3a6; border-radius: 8px; overflow: hidden; background: #fff;
           height: 640px; max-width: 100%; }}
  .frame.phone {{ width: 390px; height: 720px; margin: 0 auto; border-radius: 22px; }}
  .frame iframe {{ width: 100%; height: 100%; border: 0; display: block; }}
  .scroll {{ overflow-x: auto; }}
  table {{ border-collapse: collapse; width: 100%; font-size: 0.92rem; margin: 1rem 0 0; min-width: 44rem; }}
  th, td {{ text-align: left; vertical-align: top; padding: 0.7rem 0.8rem; border-bottom: 1px solid var(--line); }}
  thead th {{ font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.04em; color: var(--mute); }}
  tbody th {{ font-weight: 600; width: 22%; }}
  td {{ width: 39%; color: #333; }}
  td ol, td ul {{ margin: 0; padding-left: 1.2rem; }}
  .two {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 2rem; }}
  @media (max-width: 860px) {{ .two {{ grid-template-columns: minmax(0, 1fr); }} }}
  .two h3 {{ font-size: 1.05rem; margin: 0 0 0.4rem; }}
  .two ul {{ margin: 0; padding-left: 1.2rem; }}
  footer {{ margin: 4rem 0 0; color: var(--mute); font-size: 0.85rem; }}
</style>
</head>
<body>
<main>
<h1>The same story, built with Closeread and with dstory</h1>
<p><a href="https://closeread.dev/">Closeread</a> is a Quarto extension for scrollytelling. This
page takes one small public dataset (the share of UK electricity by source, 2000 to 2024,
<a href="../evidence/data/uk-electricity.csv">125 rows</a>) and one story (three charts, three
findings, the same sentences) and builds it with both. The two files are below, live. Under them
is what a script measured.</p>
<p>The Closeread document was written by the dstory project for this page, so check it. If it is
not a fair use of Closeread, <a href="https://github.com/dkedar7/dstory/issues">say so</a> and
this page will be rebuilt. Each tool is given the one option that makes a single file.</p>

<div class="two">
<div>
<p class="label">Closeread: what the author wrote</p>
<p><a href="https://github.com/dkedar7/dstory/blob/main/docs/compare/{esc(c['source'])}">{esc(Path(c['source']).name)}</a>,
{cl['total']} lines, and then</p>
<pre class="cmd"><code>quarto render {esc(Path(c['source']).name)}</code></pre>
<details><summary>Read the {cl['total']} lines</summary>
<pre class="src"><code>{esc(QMD.read_text(encoding="utf-8"))}</code></pre></details>
</div>
<div>
<p class="label">dstory: what the author wrote</p>
<pre class="cmd"><code>{esc(d['command'])}</code></pre>
</div>
</div>

<div class="bar" role="group" aria-label="Screen size">
  <button type="button" data-view="phone" aria-pressed="true">Phone</button>
  <button type="button" data-view="desktop" aria-pressed="false">Desktop</button>
  <span class="mute">Scroll inside each frame.</span>
</div>
<div class="sides" id="sides">
{frames}
</div>

<h2>What was measured</h2>
<div class="scroll">
<table>
<thead><tr><th scope="col"></th><th scope="col">Closeread {esc(cv['closeread'])} on Quarto {esc(cv['quarto'])}</th><th scope="col">{esc(_dstory_label(dv))}</th></tr></thead>
<tbody>
{table}
</tbody>
</table>
</div>

<h2>When the prose is wrong</h2>
<p>Three errors of the kind an edit leaves behind, typed into the prose of each story, one at a
time for dstory and together for Quarto:</p>
<ol>{edits_head}</ol>
<p>{c_sum} It has a way to avoid typing a number at all: an
<a href="https://quarto.org/docs/computations/inline-code.html">inline expression</a> such as
<code>`{{python}} change`</code> prints a value computed in a code cell. That keeps a figure in step
with the data. It does not check the words around it (&ldquo;fell&rdquo;, &ldquo;the biggest
shift&rdquo;, &ldquo;peaked in&rdquo;), or a number the author still types.</p>
<p>dstory registers a claim for each finding it drafts, with the rows it comes from, and checks
every scene's words against its claims each time the story is built. {d_sum} The
<a href="../evidence/index.html">vetter benchmark</a> has the full list of what it catches and
what it misses.</p>

<h2>What each does that the other does not</h2>
<p>This part is not measured. It is here so the table above is not read as the whole picture.</p>
<div class="two">
<div>
<h3>Closeread</h3>
<ul>
<li>The story is a Markdown document. Any figure R, Python, Julia or Observable can draw goes in
it, with code blocks, equations, citations and everything else Quarto renders.</li>
<li>Focus effects: zoom into part of a figure, pan across it, highlight lines of code or text as
the reader scrolls. Scroll progress is available to Observable code.</li>
<li>It is a Quarto document, so it can be a page of a Quarto website or book.</li>
</ul>
</div>
<div>
<h3>dstory</h3>
<ul>
<li>A first draft from the data: charts, headlines, alt text and claims, from one command.</li>
<li>Checks before the file is written: the prose against the data, the layout at three widths in
a browser, alt text, sources, leftovers.</li>
<li>Charts drawn in the page, so they are redrawn for a phone, and each one carries its data as
a table a screen reader can use.</li>
<li>The same story as a slide deck (<code>--mode slides</code>), and eight themes.</li>
</ul>
</div>
</div>
<p>Since 0.18 dstory also takes a story written in Markdown (<code>dstory build story.md</code>,
with each number written from the data) and has focus scenes (zoom, pan and highlight over one
figure as the reader scrolls). Neither goes as far as Quarto's: dstory's Markdown has no code
blocks, equations or citations, and its focus scenes do not highlight lines of code or text.</p>

<h2>How this was measured</h2>
<ul>
<li><a href="https://github.com/dkedar7/dstory/blob/main/scripts/build_compare.py"><code>scripts/build_compare.py</code></a>
builds both stories, times each build {RUNS} times after a warm-up run, and opens the files in headless Chromium with
the network switched off, at 1280 and 390 px. <a href="results.json">results.json</a> has every
number on this page.</li>
<li>Versions: Quarto {esc(cv['quarto'])}, Closeread {esc(cv['closeread'])}, matplotlib
{esc(cv['matplotlib'])}, pandas {esc(cv['pandas'])}, {esc(_dstory_label(dv, long=True))}, axe-core
{esc(res['axe'])}. Built on {esc(res['built'])} on {esc(res['machine'])}. Build times depend on
the machine and on what else it is doing, so each run is shown and the two tools are timed one
after the other; the other numbers do not.</li>
<li>The audit is <a href="https://github.com/dequelabs/axe-core">axe-core</a> with its default
rules, run after scrolling through each story. axe-core cannot read text inside a picture, so it
does not judge the labels of a matplotlib figure. The elements it could not judge in the dstory
file are chart labels drawn as SVG text and the title over the hero's gradient.</li>
<li>The label size in a Closeread figure is calculated: matplotlib's default label is
{fig['label_pt']:g} points, the picture is saved at {fig['dpi']:g} dots per inch, and on the
phone it is shown at {phone_scale:.0%} of its pixels. The dstory figure is read from the page.</li>
<li>Running this audit on dstory's own file found a real failure: the date in the footer was
3.9:1 against its background, under the 4.5:1 that WCAG asks for. It is fixed in the version
measured here.</li>
</ul>

<footer>
<p>Closeread is by Andrew Bray and James Goldie (MIT). Quarto is by Posit (MIT). The data is from
Our World in Data, from Ember and the Energy Institute (CC BY 4.0). See also the
<a href="../stories/index.html">live stories</a>, the <a href="../evidence/index.html">vetter
benchmark</a> and the <a href="../index.html">docs</a>.</p>
</footer>
</main>
<script>
  const sides = document.getElementById("sides");
  for (const b of document.querySelectorAll(".bar button")) b.addEventListener("click", () => {{
    const phone = b.dataset.view === "phone";
    sides.classList.toggle("desktop", !phone);
    for (const f of sides.querySelectorAll(".frame")) f.classList.toggle("phone", phone);
    for (const o of document.querySelectorAll(".bar button")) o.setAttribute("aria-pressed", String(o === b));
  }});
</script>
</body>
</html>
"""
    (OUT / "index.html").write_text(page, encoding="utf-8", newline="\n")


# ---------------------------------------------------------------------- main

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--refresh", action="store_true", help="write the page from results.json")
    ap.add_argument("--stage", choices=["closeread", "dstory"], help="build and measure one side only")
    ap.add_argument("--quarto", default=os.environ.get("QUARTO") or shutil.which("quarto"))
    ap.add_argument("--axe", help="a local axe.min.js, to skip the download")
    args = ap.parse_args()

    res: dict[str, Any] = json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}
    if not args.refresh:
        if args.stage != "dstory" and not args.quarto:
            raise SystemExit("Quarto was not found: install it, or pass --quarto PATH.")
        from playwright.sync_api import sync_playwright
        axe = axe_source(args.axe)
        with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
            if args.stage != "dstory":
                res["closeread"] = closeread_side(Path(tmp), args.quarto, pw, axe)
                print(f"  Closeread: {res['closeread']['bytes'] / 1024:.0f} KB, "
                      f"{res['closeread']['build_median']} s")
            if args.stage != "closeread":
                res["dstory"] = dstory_side(Path(tmp), pw, axe)
                print(f"  dstory: {res['dstory']['bytes'] / 1024:.0f} KB, "
                      f"{res['dstory']['build_median']} s")
        res["axe"] = AXE_VERSION
        res["built"] = dt.date.today().isoformat()
        res["machine"] = (f"{platform.system()}, Python "
                          f"{sys.version_info.major}.{sys.version_info.minor}")
        RESULTS.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8", newline="\n")
    if not {"closeread", "dstory"} <= set(res):
        raise SystemExit("results.json does not hold both sides yet: run both stages.")
    write_page(res)
    print(f"  wrote {OUT / 'index.html'}")


if __name__ == "__main__":
    main()
