"""Generate the cookbook gallery: every recipe as a live story, plus an index
page that embeds them, written to docs/gallery/ (published via GitHub Pages).

Each recipe's demo (from dstory.cookbook.RECIPE_DEMOS) is built into a real
single-file story and saved as docs/gallery/<recipe>.html. The index page
shows each one live in a frame: scroll it, hover it, tab into the chart. A
screenshot per recipe is also kept (<recipe>.png), for the small previews on
the docs home page.

Usage:
  uv run python scripts/build_gallery.py                   # live pages, index and screenshots
  uv run python scripts/build_gallery.py --no-screenshots  # no browser: live pages and index only

Screenshots need the [vet] extra + `playwright install chromium` + network
(CDN libs). The live pages need neither.
"""

from __future__ import annotations

import argparse
import html as html_mod
import shutil
import sys
import tempfile
from pathlib import Path

from dstory import build, recipe_js, list_recipes
from dstory.cookbook import RECIPE_DEMOS

DOCS_GALLERY = Path(__file__).resolve().parent.parent / "docs" / "gallery"
THEME = "editorial-noir"
FRAME_CSS = (".hero{min-height:0;padding:2.5rem 1.5rem 0}.hero__scrollcue{display:none}"
             ".hero__headline{font-size:var(--step-2);margin:0}.story{padding-top:2rem}")


def build_pages(out_dir: Path, vendor: bool = False) -> None:
    """Build every recipe's demo into a real story: out_dir/<recipe>.html.
    The committed pages load D3 from its CDN; vendor=True puts it in the file
    (the tests use it to open a page with no network)."""
    tmp = Path(tempfile.mkdtemp(prefix="dstory-gallery-"))
    try:
        for name, demo in RECIPE_DEMOS.items():
            sid = f"scene-{name}"
            result = build(
                {"meta": {"title": f"Cookbook: {name}", "theme": THEME,
                          "sources": [{"name": "Illustrative data, made up for this demo"}]},
                 "scenes": [{"id": sid, "dataset": name, **demo["scene"]}],
                 "datasets": {name: demo["dataset"]},
                 # A demo's numbers are checked like any story's (#75).
                 "claims": [dict(c, scene=sid) for c in demo.get("claims", [])],
                 # A short title strip in place of the full-screen hero, so
                 # the chart is in view when the frame opens.
                 "extra_css": FRAME_CSS},
                tmp / name,
                scenes={sid: recipe_js(name, sid)},
                vendor=vendor,
            )
            shutil.copyfile(result.html, out_dir / f"{name}.html")
            print(f"  built {name}.html ({result.bundle.size_bytes / 1024:.0f} KB)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def render_screenshots(out_dir: Path) -> None:
    from playwright.sync_api import sync_playwright

    recipes = {r.name: r for r in list_recipes()}

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1100, "height": 900},
                                reduced_motion="reduce")
        for name in RECIPE_DEMOS:
            sid = f"scene-{name}"
            page.goto((out_dir / f"{name}.html").resolve().as_uri(), wait_until="load")
            page.wait_for_selector(f'[data-mount="{sid}"] svg', timeout=15000)

            if recipes[name].kind == "scrolly":
                # Activate the first step so the spotlight state is visible.
                page.evaluate(
                    "document.querySelector('.step').scrollIntoView({block: 'center'})")
                page.wait_for_timeout(700)
                target = page.locator(f'[data-scene="{sid}"] .scene__graphic')
            else:
                page.evaluate(
                    f"document.querySelector('[data-scene=\"{sid}\"]')"
                    ".scrollIntoView({block: 'center'})")
                page.wait_for_timeout(400)
                target = page.locator(f'[data-scene="{sid}"]')

            shot = out_dir / f"{name}.png"
            target.screenshot(path=str(shot))
            print(f"  rendered {shot.name}")
        browser.close()


def write_index(out_dir: Path) -> None:
    cards = []
    for r in list_recipes():
        esc = html_mod.escape
        cards.append(f"""\
    <figure class="card" id="{esc(r.name)}">
      <iframe src="{esc(r.name)}.html" loading="lazy" title="{esc(r.name)}: the recipe, live"></iframe>
      <figcaption>
        <h2>{esc(r.name)} <span class="kind">{esc(r.kind)}</span></h2>
        <p>{esc(r.summary)}</p>
        <code>dstory scene my-story scene-x --from {esc(r.name)}</code>
        <p class="open"><a href="{esc(r.name)}.html">Open full page</a></p>
      </figcaption>
    </figure>""")

    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Scrolling chart recipes you can copy: dstory cookbook</title>
<meta name="description" content="Live chart recipes for scrolling data stories: slope, bump, beeswarm, waffle, small multiples and more. Copy one into your project and change it.">
<link rel="canonical" href="https://dkedar7.github.io/dstory/gallery/">
<meta property="og:type" content="website">
<meta property="og:title" content="Scrolling chart recipes you can copy: dstory cookbook">
<meta property="og:description" content="Live chart recipes for scrolling data stories: slope, bump, beeswarm, waffle, small multiples and more. Copy one into your project and change it.">
<meta property="og:url" content="https://dkedar7.github.io/dstory/gallery/">
<meta property="og:image" content="https://dkedar7.github.io/dstory/agent/scene-countries.png">
<meta name="twitter:card" content="summary_large_image">
<style>
  :root {{ color-scheme: light; }}
  body {{ margin: 0; padding: 3rem 1.5rem; background: #faf7f2; color: #1a1a1a;
         font: 16px/1.55 system-ui, sans-serif; }}
  header {{ max-width: 72rem; margin: 0 auto 3rem; }}
  h1 {{ font-size: 2.2rem; margin: 0 0 0.5rem; }}
  header p {{ color: #555; max-width: 52ch; }}
  .grid {{ max-width: 72rem; margin: 0 auto; display: grid; gap: 2rem;
          grid-template-columns: repeat(auto-fill, minmax(min(100%, 30rem), 1fr)); }}
  .card {{ margin: 0; background: #fff; border: 1px solid #e4ded4; border-radius: 6px;
          overflow: hidden; }}
  .card iframe {{ width: 100%; height: 520px; border: 0; display: block; background: #14110f; }}
  .open {{ margin: 0.6rem 0 0 !important; font-size: 0.85rem; }}
  figcaption {{ padding: 1rem 1.25rem 1.25rem; }}
  h2 {{ font-size: 1.05rem; margin: 0 0 0.35rem; }}
  .kind {{ font-size: 0.75rem; font-weight: 400; color: #777; border: 1px solid #ddd;
          border-radius: 999px; padding: 0.1rem 0.5rem; vertical-align: middle; }}
  figcaption p {{ margin: 0 0 0.75rem; color: #555; font-size: 0.9rem; }}
  code {{ display: block; font-size: 0.78rem; background: #f3efe8; padding: 0.5rem 0.6rem;
         border-radius: 4px; overflow-x: auto; }}
  footer {{ max-width: 72rem; margin: 3rem auto 0; color: #777; font-size: 0.85rem; }}
  a {{ color: inherit; }}
</style>
</head>
<body>
<header>
  <h1>dstory cookbook</h1>
  <p>Complete, themed scene renderers you copy into your project and own.
     Each recipe documents its dataset columns and config options in the
     file header. Every frame below is the real story, live, in the
     <em>editorial-noir</em> theme: scroll inside it, hover the chart, or tab
     into it and use the arrow keys. The data is made up for the demo; for
     real data see the <a href="../stories/index.html">live stories</a>.</p>
</header>
<div class="grid">
{chr(10).join(cards)}
</div>
<footer>
  Generated by <code style="display:inline;padding:0.1rem 0.3rem">scripts/build_gallery.py</code> ·
  <a href="../index.html">docs</a> ·
  <a href="../themes/index.html">themes</a> ·
  <a href="../demo/index.html">demo story</a> ·
  <a href="https://github.com/dkedar7/dstory">dkedar7/dstory</a>
</footer>
</body>
</html>
"""
    (out_dir / "index.html").write_text(page, encoding="utf-8", newline="\n")
    print(f"  wrote {out_dir / 'index.html'}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--no-screenshots", action="store_true",
                    help="no browser: build the live pages and the index, keep the old PNGs")
    args = ap.parse_args(argv)
    DOCS_GALLERY.mkdir(parents=True, exist_ok=True)
    build_pages(DOCS_GALLERY)
    if not args.no_screenshots:
        render_screenshots(DOCS_GALLERY)
    write_index(DOCS_GALLERY)
    return 0


if __name__ == "__main__":
    sys.exit(main())
