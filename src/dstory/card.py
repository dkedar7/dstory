"""`dstory card`: the picture a link to the story unfurls with (#80).

A 1200x630 PNG with the story's title, one scene's headline and that scene's
own chart, in the story's own theme and fonts. Chat apps and social sites show
it when `meta.share_image` holds its public address.
"""
from __future__ import annotations

import base64
from pathlib import Path
from typing import Any, Optional

WIDTH, HEIGHT = 1200, 630

# Each scene that has something drawn: its id, its headline, its chart's box.
_SCENES_JS = r"""() => {
  const data = window.__STORY_DATA__ || {};
  const text = s => (s.frames && s.frames[0] && s.frames[0].headline) || s.headline
    || (s.steps && s.steps[0] && s.steps[0].headline) || "";
  return (data.scenes || []).filter(Boolean).map(s => {
    const sec = document.getElementById(s.id);
    const mark = sec && sec.querySelector("svg, canvas, img.figure, .figure");
    const r = mark && mark.getBoundingClientRect();
    return { id: s.id, headline: text(s), drawn: !!r && r.width > 80 && r.height > 60 };
  });
}"""

_CARD_JS = r"""([title, headline, src]) => {
  const card = document.createElement("div");
  card.id = "dstory-card";
  const css = getComputedStyle(document.body);
  const v = (name, other) => css.getPropertyValue(name).trim() || other;
  card.style.cssText = `position:fixed;inset:0;z-index:2147483647;box-sizing:border-box;`
    + `display:grid;grid-template-columns:minmax(0,5fr) minmax(0,7fr);gap:40px;padding:48px;`
    + `align-items:center;background:${v("--bg", "#fff")};color:${v("--ink", "#111")};`
    + `border-top:12px solid ${v("--accent", "#c33")};`;
  const words = document.createElement("div");
  const h = document.createElement("div");
  h.textContent = headline || title;
  h.style.cssText = `font-family:${v("--font-display", "serif")};font-weight:700;line-height:1.1;`
    + `overflow-wrap:anywhere;font-size:56px;`;
  const t = document.createElement("div");
  t.textContent = headline ? title : "";
  t.style.cssText = `font-family:${v("--font-body", "sans-serif")};font-size:24px;line-height:1.3;`
    + `margin-top:24px;color:${v("--ink-soft", "inherit")};`;
  words.append(h, t);
  const img = document.createElement("img");
  img.src = src;
  img.style.cssText = "max-width:100%;max-height:510px;justify-self:center;display:block;";
  card.append(words, img);
  document.body.append(card);
  // The headline shrinks until the words fit: a card never cuts a sentence.
  for (let px = 56; px > 22 && words.getBoundingClientRect().height > 510; px -= 2)
    h.style.fontSize = px + "px";
  return img.decode().then(() => words.getBoundingClientRect().height <= 510);
}"""


def card(story: str | Path, out: Optional[str | Path] = None, *,
         scene: Optional[str] = None) -> Path:
    """Write a 1200x630 PNG for link previews and return its path.

    story: a project folder (its dist/story.html is used) or a story's HTML
        file. out: where to write (default: card.png beside the HTML).
    scene: the id of the scene to show. Default: the first with a chart.
    """
    path = Path(story)
    html = path / "dist" / "story.html" if path.is_dir() else path
    if not html.is_file():
        raise FileNotFoundError(f"{html} does not exist. Run `dstory bundle {path}` first."
                                if path.is_dir() else f"{html} does not exist.")
    from .vet import browser_available
    ok, why = browser_available()
    if not ok:
        raise RuntimeError(f"A card is drawn in a browser, and there is none ({why}). Run: "
                           "pip install \"dstory[vet]\" && playwright install chromium")
    from playwright.sync_api import sync_playwright

    target = Path(out) if out else html.parent / "card.png"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": WIDTH, "height": 660},
                                    device_scale_factor=2)
            page.goto(html.resolve().as_uri(), wait_until="load")
            try:
                page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:
                pass
            _settle(page)
            scenes: list[dict[str, Any]] = page.evaluate(_SCENES_JS)
            if scene is not None:
                pick = next((s for s in scenes if s["id"] == scene), None)
                if pick is None:
                    raise ValueError(f"No scene {scene!r} in {html.name}. Scenes: "
                                     + ", ".join(s["id"] for s in scenes))
                if not pick["drawn"]:
                    raise ValueError(f"Scene {scene!r} drew no chart to put on the card.")
            else:
                pick = next((s for s in scenes if s["drawn"]), None)
                if pick is None:
                    raise ValueError(f"No scene in {html.name} drew a chart to put on the card.")
            chart = page.locator(f'[id="{pick["id"]}"]').locator(
                "svg, canvas, img.figure, .figure").first
            chart.scroll_into_view_if_needed()
            page.wait_for_timeout(1800)          # a line drawing itself, a Vizzu frame
            # Only the chart: no progress bar or slide counter printed over it.
            shot = chart.screenshot(animations="disabled")
            page.set_viewport_size({"width": WIDTH, "height": HEIGHT})
            title = page.evaluate("() => ((window.__STORY_DATA__ || {}).meta || {}).title || ''")
            page.evaluate(_CARD_JS, [title, pick["headline"],
                                     "data:image/png;base64," + base64.b64encode(shot).decode()])
            target.parent.mkdir(parents=True, exist_ok=True)
            page.locator("#dstory-card").screenshot(path=str(target), scale="css")
        finally:
            browser.close()
    return target


def _settle(page) -> None:
    """Wait for the web fonts, and for charts that draw as they load."""
    try:
        page.evaluate("() => document.fonts.ready.then(() => true)")
        page.wait_for_function("() => document.querySelector('section svg, section canvas, "
                               "section img')", timeout=5000)
    except Exception:
        pass
