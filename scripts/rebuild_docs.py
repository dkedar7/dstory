"""Rebuild every published page under docs/ from the dstory that is installed.

The docs site is the evidence for what dstory does, so a page must show what
this version writes: its runtime, its recipes, its wording. Each folder has a
script that builds it; this runs them, in order, for the folders whose pages
are out of date (or all of them with --all), and then checks again.

Usage:
  python scripts/rebuild_docs.py            # rebuild the folders with a stale page
  python scripts/rebuild_docs.py --check    # list stale pages; exit 1 if any
  python scripts/rebuild_docs.py --all      # run every builder (release day)

On release day, run --all after the version bump, in the environment that
holds the released wheel, so the pages are built from the released package.
tests/test_docs_fresh.py fails while any page is stale, naming the command
that rebuilds it (#74, milestone 4).

What "stale" means for a bundled story: the copy of story.js or story.css it
carries is not this version's, or a scene drawn by a cookbook recipe carries
another version of that recipe. Scenes written by hand are left alone.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"

# Folder -> the command that rebuilds it. Order matters: stories and the
# gallery first, then pages that draw on them; evidence last (--all only).
BUILDERS: dict[str, list[str]] = {
    "gallery": ["scripts/build_gallery.py", "--no-screenshots"],
    "stories": ["scripts/build_stories.py"],
    "drafted": ["scripts/build_draft_example.py"],
    "markdown": ["scripts/build_markdown_example.py"],
    "agent": ["scripts/build_agent_session.py"],
    "figures": ["scripts/build_figures.py"],
    "focus": ["scripts/build_focus_example.py"],
    "compare": ["scripts/build_compare.py", "--stage", "dstory"],
    "evidence": ["scripts/build_evidence.py", "--refresh"],
}

# Pages no script rebuilds yet, with the issue that will. Each is listed by
# --check, and the test names the issue, so the exemption cannot be forgotten.
PINNED: dict[str, str] = {
    "demo/index.html": "#94: the 40-scene demo predates the scripts; its rebuild is step 3 of #94",
    "morphs/index.html": "#94: the morph showcase fails vet; it is rebuilt with the demo",
}


def _norm(text: str) -> str:
    return text.replace("\r\n", "\n")


def _runtime() -> dict[str, str]:
    import dstory
    templates = Path(dstory.__file__).parent / "templates"
    return {name: _norm((templates / name).read_text(encoding="utf-8")).strip()
            for name in ("story.js", "story.css")}


def story_pages(docs: Path = DOCS) -> list[Path]:
    """Every bundled story under docs/: a page that embeds a story's data."""
    from dstory.vet import embedded_data
    out = []
    for html in sorted(docs.rglob("*.html")):
        text = html.read_text(encoding="utf-8", errors="replace")
        try:
            data = embedded_data(text)
        except Exception:
            data = None
        if isinstance(data, dict) and data.get("scenes"):
            out.append(html)
    return out


def why_stale(html: Path, runtime: dict[str, str] | None = None) -> list[str]:
    """What in a bundled story is not this version's: [] when it is current."""
    import importlib
    vet = importlib.import_module("dstory.vet")
    from dstory.cookbook import recipe_js
    runtime = runtime or _runtime()
    text = _norm(html.read_text(encoding="utf-8", errors="replace"))
    out = [f"an older {name}" for name, body in runtime.items() if body not in text]
    old: set[str] = set()
    for body in vet._SCRIPT_BODY.findall(text):
        m = vet._RECIPE_HEADER.search(body)
        if not m:
            continue
        for sid in vet._REGISTER.findall(body):
            try:
                want = _norm(recipe_js(m.group(1), sid)).strip()
            except Exception:
                continue                      # a recipe this version no longer ships
            if body.strip() != want:
                old.add(m.group(1))
    if old:
        out.append("an older " + ", ".join(sorted(old)) + " recipe" + ("s" if len(old) > 1 else ""))
    return out


def stale_pages(docs: Path = DOCS) -> dict[str, list[str]]:
    """{page relative to docs/: reasons} for every stale page not pinned."""
    runtime = _runtime()
    out = {}
    for html in story_pages(docs):
        rel = html.relative_to(docs).as_posix()
        if rel in PINNED:
            continue
        reasons = why_stale(html, runtime)
        if reasons:
            out[rel] = reasons
    return out


def command_for(rel: str) -> str:
    folder = rel.split("/", 1)[0]
    cmd = BUILDERS.get(folder)
    if not cmd:
        return f"(no builder for docs/{folder}/; add one to scripts/rebuild_docs.py)"
    if folder == "stories":
        slug = Path(rel).stem
        return f"python scripts/build_stories.py --only {slug}"
    return "python " + " ".join(cmd)


def _run(cmd: list[str]) -> None:
    print("  $ python " + " ".join(cmd), flush=True)
    subprocess.run([sys.executable, *cmd], cwd=ROOT, check=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="list stale pages; exit 1 if any")
    ap.add_argument("--all", action="store_true", help="run every builder")
    args = ap.parse_args(argv)

    stale = stale_pages()
    if args.check:
        for rel, reasons in stale.items():
            print(f"stale  docs/{rel}: {'; '.join(reasons)}\n         rebuild: {command_for(rel)}")
        for rel, why in PINNED.items():
            print(f"pinned docs/{rel}: {why}")
        print(f"{len(stale)} stale page(s)")
        return 1 if stale else 0

    if args.all:
        for folder, cmd in BUILDERS.items():
            print(f"docs/{folder}/")
            _run(cmd)
    else:
        folders = list(dict.fromkeys(rel.split("/", 1)[0] for rel in stale))
        for folder in (f for f in BUILDERS if f in folders):
            print(f"docs/{folder}/")
            if folder == "stories":
                for rel in (r for r in stale if r.startswith("stories/")):
                    _run(["scripts/build_stories.py", "--only", Path(rel).stem])
            else:
                _run(BUILDERS[folder])
        unknown = [f for f in folders if f not in BUILDERS]
        if unknown:
            print("no builder for: " + ", ".join(f"docs/{f}/" for f in unknown))
    left = stale_pages()
    for rel, reasons in left.items():
        print(f"still stale: docs/{rel}: {'; '.join(reasons)}")
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main())
