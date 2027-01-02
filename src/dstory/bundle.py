"""Bundle a story project into a single self-contained HTML file.

Inlines local CSS/JS, embeds data.json as window.__STORY_DATA__, base64-encodes
referenced images. CDN-hosted libraries and web fonts are left as external
references, unless `vendor=True` inlines them too.

This is the Python equivalent of the old `bundle_story.sh` — same regex strategy
but with a tighter, testable interface and a typed result.
"""

from __future__ import annotations

import base64
import json
import mimetypes
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .schema import Story
from .textio import read_text


@dataclass
class BundleResult:
    out: Path
    size_bytes: int
    inlined_styles: int
    inlined_scripts: int
    inlined_images: int
    warnings: list[str]
    # What `vendor=True` put in the file, as a reader would name it:
    # ["d3@7", "scrollama", "motion@10", "vizzu 0.18.0 (wasm)"].
    vendored: list[str] = field(default_factory=list)
    # Hosts the written file still loads scripts from when it is opened
    # (["cdn.jsdelivr.net", "unpkg.com"] without `vendor=True`). While this
    # is not empty the charts need the network.
    remote: list[str] = field(default_factory=list)
    # Hosts the file still loads stylesheets or fonts from (the theme's web
    # fonts at fonts.googleapis.com without `vendor=True`). Offline, the text
    # falls back to system fonts; the charts are not affected (#30).
    remote_fonts: list[str] = field(default_factory=list)

    @property
    def offline(self) -> bool:
        """True when the file loads nothing from the network and needs no
        other file: it works opened from an email attachment with Wi-Fi off."""
        return self.self_contained and not self.remote and not self.remote_fonts

    @property
    def self_contained(self) -> bool:
        """False when a local file reference survived bundling: the HTML
        would depend on files that don't ship with it."""
        return not any(w.startswith("Local reference survived bundling") for w in self.warnings)


class ClaimDriftError(ValueError):
    """A claim's text contradicts its value ("tripled" for 1.2). Raised by
    bundle() before anything is written; pass check_claims=False (CLI:
    --no-check-claims) to bundle anyway."""


class UnaccountedNumbersError(ClaimDriftError):
    """Strict bundling (#75): the text states a number or a change that no
    claim, data value or `plain_numbers` entry accounts for. Raised by
    bundle(strict=True), or for a story with meta.vet.strict, before
    anything is written."""


def bundle(slug: str | Path, *, validate: bool = True, vendor: bool = False,
           check_claims: bool = True, a11y_extras: bool = True,
           upgrade: bool = True, root: Optional[str | Path] = None,
           receipts: bool = True, strict: Optional[bool] = None,
           out: Optional[str | Path] = None) -> BundleResult:
    """Bundle <slug>/index.html → <slug>/dist/story.html.

    Args:
        slug: project directory.
        validate: if True (default), validate data.json against the Story schema
                  before bundling and raise on errors.
        vendor: if True, download the CDN-hosted runtime libraries (d3,
                scrollama, Motion) and inline them, so the charts work with
                no network. A story with a vizzu scene also gets Vizzu and
                its WebAssembly inlined (about 615 KB more), so the animated
                scene plays offline too; a story without one gets no Vizzu
                at all. The theme's web fonts are inlined too, only the
                character sets the story's text uses (70 to 250 KB for
                Latin). Requires network at bundle time; adds ~300 KB plus
                the fonts. A library that cannot be downloaded (after two
                retries) stays a CDN reference and is named in `warnings`;
                `offline` is then False and `dstory vet` fails the file.
                Theme fonts still come from Google Fonts for now.
        check_claims: if True (default), run the static claim cross-check
                and raise ClaimDriftError when a claim's text contradicts its
                value. Nothing is written in that case.
        strict: if True, also raise UnaccountedNumbersError when the text
                states a number or a change that nothing accounts for (no
                claim tied to its scene, no value in its data, no
                `plain_numbers` entry), which is otherwise a warning. None
                (the default) follows data.json's meta.vet.strict. Needs
                check_claims.
        a11y_extras: if True (default), every scene with a dataset gets a
                collapsed "Data" panel (an accessible table of its rows and a
                "Download CSV" link built from the inlined data) and a keyboard
                chart explorer (arrow keys step through the rows, read out by
                an aria-live region) and a "Listen" button that plays each
                series as tones. Tune it with meta.a11y / scene.a11y in
                data.json; False leaves all three out.
        receipts: if True (default), the figure each claim with a `from`
                states ("31 points", "99.9%", "halved") becomes a small link
                in the text. A click shows the rows it was worked out from,
                the arithmetic and the result, recomputed in the reader's
                browser from the inlined data. Scroll mode only for now. Turn
                it off for one scene with scene.a11y.receipts, for the story
                with meta.a11y.receipts, or here.
        out: where to write the file, instead of <slug>/dist/story.html.
        upgrade: if True (default), a project's story.js / story.css that are
                untouched copies from an older dstory release are refreshed
                to this version first, so runtime fixes reach old projects.
                Edited copies are kept, with a warning.
        root: when set (`dstory mcp --root`), no local file outside it is
                ever inlined. Without it, a stylesheet, script or <img> in
                index.html that lives outside the project is still inlined,
                with a deprecation warning. meta.hero_image (from data.json)
                is inlined only from inside the project, and only when it is
                an image.
    """
    project = Path(slug)
    if not project.is_dir():
        raise FileNotFoundError(f"Project directory not found: {project}")

    index = project / "index.html"
    if not index.exists():
        raise FileNotFoundError(f"index.html not found in {project}")

    data_json = project / "data.json"
    if not data_json.exists():
        raise FileNotFoundError(f"data.json not found in {project}")

    if validate:
        raw = json.loads(read_text(data_json))
        story = Story.model_validate(raw)
        issues = story.validate_dataset_refs(own_renderer=_scene_scripts(project))
        if issues:
            raise ValueError(
                "data.json validation issues (fix before bundling):\n  - "
                + "\n  - ".join(issues)
            )

    theme_notes = _sync_theme(project, json.loads(read_text(data_json)))
    from .schema import unknown_key_hints
    theme_notes = unknown_key_hints(json.loads(read_text(data_json))) + theme_notes
    from .schema import column_hints
    theme_notes = column_hints(json.loads(read_text(data_json)),
                               _scene_scripts(project)) + theme_notes
    if upgrade:
        from .scaffold import upgrade_runtime
        theme_notes = upgrade_runtime(project, restore_missing=False) + theme_notes

    if check_claims:
        from .vet import check_data_fidelity  # local import: vet is heavier
        story_data = json.loads(read_text(data_json))
        fidelity = check_data_fidelity("", story_data, strict=False)
        if not fidelity.passed:
            raise ClaimDriftError(
                "Claims contradict their values (fix the text or the data, or pass "
                "check_claims=False / --no-check-claims):\n  - "
                + "\n  - ".join(fidelity.issues)
            )
        from .vet import STRICT_NOTES, STRICT_SUFFIX, strict_from
        if strict_from(story_data) if strict is None else strict:
            # Run strict on its own: it also holds a story with no claims to its data.
            unchecked = [i.removesuffix(STRICT_SUFFIX) for i in
                         check_data_fidelity("", story_data, strict=True).issues
                         if i.startswith(STRICT_NOTES)]
            if unchecked:
                raise UnaccountedNumbersError(
                    "Strict: the text states numbers or changes nothing accounts for (fix "
                    "the text, add a claim, or list a number that is not a statistic in "
                    "plain_numbers; without strict this is a warning):\n  - "
                    + "\n  - ".join(unchecked)
                )

    html = read_text(index)
    warnings: list[str] = list(theme_notes)
    if check_claims:
        from .vet import (DANGLING_CLAIM_NOTE, SCENELESS_CLAIMS_NOTE, UNACCOUNTED_NOTE,
                          UNCHECKED_PROSE_NOTE, UNTIED_CLAIMS_NOTE)
        shown = (UNTIED_CLAIMS_NOTE, DANGLING_CLAIM_NOTE, UNCHECKED_PROSE_NOTE,
                 SCENELESS_CLAIMS_NOTE, UNACCOUNTED_NOTE)
        warnings.extend(n for n in fidelity.notes if n.startswith(shown))
    from .vet import SCAFFOLD_TITLES
    title = (json.loads(read_text(data_json)).get("meta") or {}).get("title")
    if isinstance(title, str) and title.strip().lower() in SCAFFOLD_TITLES:
        warnings.append(f"meta.title is still the scaffold default {title.strip()!r}; "
                        "set a real title in data.json (`dstory vet` fails until you do).")
    counts = {"styles": 0, "scripts": 0, "images": 0}

    # 1. Inline <link rel="stylesheet" href="LOCAL.css">
    def repl_css(m: re.Match) -> str:
        href = m.group("href")
        if _is_remote(href):
            return m.group(0)
        p = (project / href).resolve()
        if not p.exists():
            warnings.append(f"CSS file not found: {href}")
            return m.group(0)
        if not _local_asset_ok(p, href, "stylesheet", project, root, warnings):
            return ""
        counts["styles"] += 1
        return _inline_style(p)

    # Two attribute orders for stylesheets
    html = re.sub(
        r'<link\s+[^>]*rel="stylesheet"[^>]*href="(?P<href>[^"]+)"[^>]*/?>',
        repl_css, html, flags=re.IGNORECASE,
    )
    html = re.sub(
        r'<link\s+[^>]*href="(?P<href>[^"]+)"[^>]*rel="stylesheet"[^>]*/?>',
        repl_css, html, flags=re.IGNORECASE,
    )

    # 2. Inline <script src="LOCAL.js"> (and type="module" variants)
    def repl_script(m: re.Match) -> str:
        full = m.group(0)
        src  = m.group("src")
        if _is_remote(src):
            return full
        p = (project / src).resolve()
        if not p.exists():
            # A tag pointing at a deleted file would 404 in every reader's
            # browser; drop it so the output stays self-contained.
            warnings.append(f"Script file not found: {src} — dropped its <script> tag. "
                            "Remove the tag from index.html to silence this.")
            return ""
        if not _local_asset_ok(p, src, "script", project, root, warnings):
            return ""
        counts["scripts"] += 1
        is_module = 'type="module"' in full or "type='module'" in full
        return _inline_script(p, is_module=is_module)

    html = re.sub(
        r'<script\b[^>]*\bsrc="(?P<src>[^"]+)"[^>]*></script>',
        repl_script, html, flags=re.IGNORECASE,
    )

    # 3. Inject data.json on window.__STORY_DATA__ just before </head>
    raw_data = json.loads(read_text(data_json))

    # 3-pre. Inline a project-local hero image as a data URI so the bundle
    # stays self-contained (story.js reads meta.hero_image at runtime).
    meta = raw_data.get("meta") or {}
    hero_image = meta.get("hero_image")
    if (isinstance(hero_image, str) and hero_image
            and not _is_remote(hero_image) and not hero_image.startswith("data:")):
        p = (project / hero_image).resolve()
        if not p.exists():
            warnings.append(f"Hero image not found: {hero_image}")
        elif _local_asset_ok(p, hero_image, "hero image", project, None, warnings,
                             strict=True):
            meta["hero_image"] = _data_uri(p)
            counts["images"] += 1
        else:
            # Never ship a path into the reader's page either.
            del meta["hero_image"]

    # 3-pre-b. Figure scenes (#77): each scene.figure (an SVG or PNG inside
    # the project) is inlined as an inert <template> that story.js puts into
    # the scene. A figure that cannot be shipped stops the bundle: the scene
    # would be blank.
    from .figure import bundle_figures
    figure_templates, n_figures = bundle_figures(project, raw_data, warnings)
    counts["images"] += n_figures

    embed = _json_for_script(raw_data)
    inject = f"<script>window.__STORY_DATA__ = {embed};</script>"
    if "</head>" in html:
        html = html.replace("</head>", f"{inject}\n</head>", 1)
    else:
        html = inject + html

    # 3-post. The data panel: a table + CSV download under every data scene.
    # It is injected here (not shipped in the project's story.js) so projects
    # created by older versions get it too when they are re-bundled.
    if a11y_extras:
        css, js = _data_panel_assets()
        style = f'<style data-dstory="data-panel">\n{css}\n</style>'
        html = (html.replace("</head>", f"{style}\n</head>", 1) if "</head>" in html
                else style + html)
        script = f'<script data-dstory="data-panel">\n{js}\n</script>'
        cut = html.rfind("</body>")     # the last one: inlined JS may mention "</body>"
        html = html[:cut] + f"{script}\n" + html[cut:] if cut >= 0 else html + script
    else:
        # Tell the vetter the tables were left out on purpose (an older bundle
        # has neither the panel nor this marker).
        mark = '<meta name="dstory:a11y-extras" content="off">'
        html = (html.replace("</head>", f"{mark}\n</head>", 1) if "</head>" in html
                else mark + html)

    # 3-post-b. Receipts (#76): the figure a claim states links to its proof.
    # Only a scroll story with a claim that can be recomputed carries the
    # runtime; a deck, and a story with no such claim, is left as it was.
    # Since milestone 3 every other figure in those scenes has a receipt too,
    # which says whether the data holds it or nothing checked it.
    from .receipts import receipt_marks, runtime_wanted, unchecked_marks
    if runtime_wanted(raw_data):
        if receipts:
            css, js = _receipt_assets()
            style = f'<style data-dstory="receipts">\n{css}\n</style>'
            html = (html.replace("</head>", f"{style}\n</head>", 1) if "</head>" in html
                    else style + html)
            marks = receipt_marks(raw_data)
            script = (f'<script data-dstory="receipts">\nwindow.__DSTORY_RECEIPTS__ = '
                      f'{_json_for_script(marks)};\nwindow.__DSTORY_UNCHECKED__ = '
                      f'{_json_for_script(unchecked_marks(raw_data, marks))};\n{js}\n</script>')
            cut = html.rfind("</body>")
            html = html[:cut] + f"{script}\n" + html[cut:] if cut >= 0 else html + script
        else:
            mark = '<meta name="dstory:receipts" content="off">'
            html = (html.replace("</head>", f"{mark}\n</head>", 1) if "</head>" in html
                    else mark + html)

    # 3a. If data.json includes Story.extra_css, append it as a final <style>
    # block so it overrides anything in story.css. This is the supported way
    # to ship custom layout overrides without touching theme/brand CSS.
    extra_css = raw_data.get("extra_css")
    if isinstance(extra_css, str) and extra_css.strip():
        if re.search(r"</style", extra_css, re.IGNORECASE):
            warnings.append('extra_css contains "</style"; it was neutralised so it cannot '
                            "end the style block. Remove it from data.json.")
        extra_inject = f'<style data-src="story.extra_css">\n{_safe_css(extra_css)}\n</style>'
        if "</head>" in html:
            html = html.replace("</head>", f"{extra_inject}\n</head>", 1)
        else:
            html = extra_inject + html

    # 4. Inline <img src="LOCAL.*"> as base64 data URIs
    def repl_img(m: re.Match) -> str:
        pre, src, post = m.group(1), m.group(2), m.group(3)
        if _is_remote(src) or src.startswith("data:"):
            return m.group(0)
        p = (project / src).resolve()
        if not p.exists():
            warnings.append(f"Image file not found: {src}")
            return m.group(0)
        if not _local_asset_ok(p, src, "image", project, root, warnings):
            return f"{pre}{post}"
        counts["images"] += 1
        return f"{pre}{_data_uri(p)}{post}"

    html = re.sub(
        r'(<img\b[^>]*\bsrc=")([^"]+)(")',
        repl_img, html, flags=re.IGNORECASE,
    )

    # 4b. The figure templates go in after the <img> pass (they are already
    # data URIs) and before </body>.
    if figure_templates:
        # story.js names the attribute it looks the template up by.
        runtime_knows = "data-dstory-figure" in html
        cut = html.rfind("</body>")
        html = (html[:cut] + f"{figure_templates}\n" + html[cut:] if cut >= 0
                else html + figure_templates)
        if not runtime_knows:
            warnings.append(
                "This project's story.js is an edited copy from before figure scenes, so the "
                f"figures will not show. Run `dstory upgrade {project.name} --force` (your copy "
                "is backed up first).")

    # 5. Patch <title> from meta.title (template ships a default placeholder).
    title = meta.get("title")
    if isinstance(title, str) and title.strip():
        from html import escape as _escape
        safe_title = _escape(title.strip())
        html = re.sub(
            r"<title>.*?</title>",
            lambda _m: f"<title>{safe_title}</title>",
            html, count=1, flags=re.S,
        )

    # 6. Patch <html lang dir> from meta (template defaults to lang="en").
    lang = meta.get("lang")
    if isinstance(lang, str) and lang.strip() and not LANG_TAG_RE.fullmatch(lang.strip()):
        warnings.append(f"meta.lang {lang.strip()[:40]!r} is not a language tag (e.g. 'en', "
                        "'pt-BR'), so screen readers can't use it. It was escaped as written.")
    from .schema import source_dict
    raw_sources = meta.get("sources") or []
    for i, src in enumerate(raw_sources if isinstance(raw_sources, list) else [raw_sources]):
        src = source_dict(src)
        url = src.get("url") if isinstance(src, dict) else None
        if isinstance(url, str) and url.strip() and not safe_url(url):
            warnings.append(f"meta.sources[{i}].url {url[:40]!r} is not an http(s) or mailto "
                            "link, so the source is shown without a link.")
    html = _patch_lang_dir(html, lang=lang, dir_=meta.get("dir"))

    # 7. Inject <meta name="description"> + Open Graph / Twitter card tags so
    # shared links unfurl with the story's title and dek instead of nothing.
    social = _social_meta_tags(meta)
    if social and "</head>" in html:
        html = html.replace("</head>", f"{social}\n</head>", 1)

    # 8. Vendor CDN runtime libraries for full offline self-containment.
    vendored: list[str] = []
    if vendor:
        html = _vendor_remote_scripts(html, raw_data, warnings, vendored)
        html = _vendor_google_fonts(html, json.dumps(raw_data, ensure_ascii=False),
                                    warnings, vendored)
        # The file says it was asked to work offline, so `dstory vet` can
        # fail one that still loads a library from a CDN (#131, #30).
        if "<head>" in html:
            html = html.replace("<head>", "<head>\n  " + VENDOR_MARKER, 1)

    # 9. Anything we inline (<script src>, stylesheet <link>, <img src>) that
    # still points at a local file means the inlining regexes missed it (odd
    # quoting, multiline tag) — the "self-contained" file would silently
    # depend on files that won't ship with it. Warn loudly.
    for ref in _leftover_local_refs(html):
        warnings.append(
            f"Local reference survived bundling: {ref} — the output is NOT "
            "self-contained. Check the tag's quoting/format in index.html."
        )

    # Write output
    out = Path(out) if out is not None else project / "dist" / "story.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    # LF line ends on every system: the same story is the same bytes (and
    # the same size) wherever it is built. Windows would write CRLF.
    out.write_text(html, encoding="utf-8", newline="\n")

    size = out.stat().st_size
    size_target_kb = 1500 if vendor else 500
    if any(v.startswith("vizzu") for v in vendored):
        size_target_kb += 650                      # Vizzu and its WebAssembly
    if size > size_target_kb * 1024:
        warnings.append(
            f"Bundle is {size/1024:.1f} KB — over {size_target_kb} KB target. "
            "Consider trimming images/data."
        )

    return BundleResult(
        out=out, size_bytes=size,
        inlined_styles=counts["styles"],
        inlined_scripts=counts["scripts"],
        inlined_images=counts["images"],
        warnings=warnings,
        vendored=vendored,
        remote=_remote_script_hosts(html),
        remote_fonts=_remote_style_hosts(html),
    )


# ---------- helpers ----------

def _sync_theme(project: Path, data: dict) -> list[str]:
    """Make meta.theme in data.json mean something: when it names another
    preset and theme.css is untouched, switch the project to it. Returns
    notes for the author (printed by `dstory bundle`)."""
    from .brand import list_presets
    from .scaffold import apply_theme, project_theme, theme_css_is_pristine
    wanted = ((data.get("meta") or {}).get("theme") or "").strip()
    current = project_theme(project)
    if not wanted or current is None or wanted == current:
        return []
    presets = list_presets()
    if current not in presets:
        return []          # a custom brand (TOML): theme.css is the source of truth
    if wanted not in presets:
        return [f"Unknown theme {wanted!r} in meta.theme; the story keeps the {current!r} "
                f"look. Available: {', '.join(presets)}. (This will become an error.)"]
    if not theme_css_is_pristine(project):
        return [f"meta.theme is {wanted!r} but theme.css has been edited, so it was kept "
                f"({current!r}). Run `dstory theme {project} {wanted}` to switch anyway."]
    apply_theme(project, wanted, update_data=False)
    return [f"Re-themed the project from {current!r} to {wanted!r} (meta.theme)."]


_REGISTER_RE = re.compile(r"""STORY\.register\(\s*["']([^"']+)["']""")
_RECIPE_HEADER_RE = re.compile(r"//\s*recipe:\s*([\w-]+)")


def _scene_scripts(project: Path) -> dict[str, Optional[str]]:
    """{scene id: the cookbook recipe its script was copied from, or None for
    a script of the author's own}, read from the project's scenes/*.js."""
    out: dict[str, Optional[str]] = {}
    folder = project / "scenes"
    for p in sorted(folder.glob("*.js")) if folder.is_dir() else []:
        try:
            src = read_text(p)
        except (OSError, ValueError):
            continue
        recipe = _RECIPE_HEADER_RE.search(src)
        for sid in _REGISTER_RE.findall(src):
            out[sid] = recipe.group(1) if recipe else None
    return out


def _data_panel_assets() -> tuple[str, str]:
    from importlib import resources
    base = resources.files("dstory.runtime")
    read = lambda name: base.joinpath(name).read_text(encoding="utf-8")  # noqa: E731
    # The explorer reuses the panel's formatting, so it is loaded after it.
    parts = ("data-panel", "explorer", "listen")
    return ("\n".join(read(f"{p}.css") for p in parts),
            "\n".join(read(f"{p}.js") for p in parts))


def _receipt_assets() -> tuple[str, str]:
    from importlib import resources
    base = resources.files("dstory.runtime")
    return (base.joinpath("receipts.css").read_text(encoding="utf-8"),
            base.joinpath("receipts.js").read_text(encoding="utf-8"))


def _json_for_script(obj: object) -> str:
    """Serialize `obj` as JSON that is inert inside an inline <script>.

    json.dumps leaves "</script>" and "<!--" intact, so story text or data
    containing them would close the script element (or open a comment) and
    let the rest run as markup/script. Escaping every "<" as \\u003c is still
    valid JSON/JS and covers both. U+2028/U+2029 are escaped for older JS
    engines that treat them as line terminators inside string literals.
    """
    s = json.dumps(obj, ensure_ascii=False)
    return (s.replace("<", "\\u003c")
             .replace(" ", "\\u2028")
             .replace(" ", "\\u2029"))


def _is_remote(url: str) -> bool:
    return url.startswith(("http://", "https://", "//"))


def _patch_lang_dir(html: str, *, lang: Optional[str], dir_: Optional[str]) -> str:
    """Set lang (and dir, when not the ltr default) on the <html> root tag."""
    def repl(m: re.Match) -> str:
        tag = m.group(0)
        if isinstance(lang, str) and lang.strip():
            from html import escape as _escape
            safe = _escape(lang.strip(), quote=True)   # #44: never raw into the tag
            if re.search(r'\blang="[^"]*"', tag):
                tag = re.sub(r'\blang="[^"]*"', lambda _m: f'lang="{safe}"', tag)
            else:
                tag = tag[:-1] + f' lang="{safe}">'
        if dir_ in ("rtl", "auto"):
            if re.search(r'\bdir="[^"]*"', tag):
                tag = re.sub(r'\bdir="[^"]*"', f'dir="{dir_}"', tag)
            else:
                tag = tag[:-1] + f' dir="{dir_}">'
        return tag
    return re.sub(r"<html\b[^>]*>", repl, html, count=1)


def _social_meta_tags(meta: dict) -> str:
    """Build description + Open Graph + Twitter card tags from story meta.

    description falls back to deck, then subtitle. share_image must be an
    absolute URL — og:image scrapers don't resolve data URIs.
    """
    from html import escape

    def clean(key: str) -> str:
        v = meta.get(key)
        return v.strip() if isinstance(v, str) else ""

    title  = clean("title")
    desc   = clean("description") or clean("deck") or clean("subtitle")
    author = clean("author")
    image  = clean("share_image")

    tags: list[str] = []
    def tag(attr: str, name: str, content: str) -> None:
        tags.append(f'<meta {attr}="{name}" content="{escape(content, quote=True)}">')

    if desc:   tag("name", "description", desc)
    if author: tag("name", "author", author)
    if title:
        tag("property", "og:title", title)
        tag("name", "twitter:title", title)
    if desc:
        tag("property", "og:description", desc)
        tag("name", "twitter:description", desc)
    if title or desc:
        tag("property", "og:type", "article")
        tag("name", "twitter:card", "summary_large_image" if image else "summary")
    if image:
        tag("property", "og:image", image)
        tag("name", "twitter:image", image)
    return "\n".join(tags)


# A language tag, loosely BCP 47: "en", "pt-BR", "zh-Hant-TW", "en_US".
LANG_TAG_RE = re.compile(r"[A-Za-z]{1,8}(?:[-_][A-Za-z0-9]{1,8})*")
# A sources link a reader can safely follow (#44): http(s), mailto, or a
# relative link. Anything else with a scheme (javascript:, data:) is not.
_URL_SCHEME_RE = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*):")


def safe_url(url: str) -> bool:
    # As a browser reads it: tabs/newlines dropped anywhere, leading controls
    # and spaces stripped ("java\tscript:" is javascript:).
    bare = re.sub(r"[\t\n\r]", "", url).lstrip("".join(map(chr, range(0x21))))
    m = _URL_SCHEME_RE.match(bare)
    return m is None or m.group(1).lower() in ("http", "https", "mailto")


def _safe_css(css: str) -> str:
    """CSS can never close its own <style> element (#44): "</style" in a
    comment or string would end the block and let the rest run as HTML.
    Inside a CSS string or comment, "<\\/style" means the same."""
    return re.sub(r"</(style)", r"<\\/\1", css, flags=re.IGNORECASE)


def _inline_style(p: Path) -> str:
    return f'<style data-src="{p.name}">\n{_safe_css(read_text(p))}\n</style>'


def _inline_script(p: Path, *, is_module: bool) -> str:
    type_attr = ' type="module"' if is_module else ""
    return f'<script{type_attr}>\n{read_text(p)}\n</script>'


_ASSET_SUFFIXES = {"stylesheet": (".css",), "script": (".js", ".mjs", ".cjs")}


def _inside(p: Path, base: Path) -> bool:
    base = base.resolve()
    return p == base or base in p.parents


def _local_asset_ok(p: Path, ref: str, kind: str, project: Path,
                    root: Optional[str | Path], warnings: list[str], *,
                    strict: bool = False) -> bool:
    """May the local file `p` (named `ref`) be inlined into the story? (#47)

    The bundle is a file people share, so it must never carry a file the
    author did not mean to ship: the type has to match what references it
    (an image for <img> and hero_image, .css / .js for the tags), and the
    file has to sit inside the project. Outside the project, index.html
    assets are still inlined with a deprecation warning unless `root` is
    set (the MCP sandbox) or `strict` (data.json's hero_image)."""
    if kind in _ASSET_SUFFIXES:
        type_ok = p.suffix.lower() in _ASSET_SUFFIXES[kind]
    else:
        mime, _ = mimetypes.guess_type(p.name)
        type_ok = bool(mime) and mime.startswith("image/")
    if not type_ok:
        warnings.append(f"{kind.capitalize()} {ref!r} is not a {kind} file: not inlined. "
                        "Point it at the file you meant to ship.")
        return False
    if _inside(p, project):
        return True
    if root is not None and not _inside(p, Path(root)):
        warnings.append(f"{kind.capitalize()} {ref!r} is outside the allowed root: not inlined.")
        return False
    if strict:
        warnings.append(f"Hero image {ref!r} is outside the project: not inlined. "
                        "Copy it into the project folder and name it from there.")
        return False
    if root is None:
        warnings.append(f"{kind.capitalize()} {ref!r} is outside the project. It was inlined, "
                        "but this is deprecated: copy it into the project folder.")
    return True


def _data_uri(p: Path) -> str:
    mime, _ = mimetypes.guess_type(p.name)
    mime = mime or "application/octet-stream"
    data = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{data}"


# ---------- vendoring ----------

# Motion is loaded as an ESM module in the template (with a window.MOTION
# bridge); to vendor it we swap in the UMD build and recreate the bridge.
_MOTION_UMD_URL = "https://cdn.jsdelivr.net/npm/motion@10/dist/motion.min.js"
_MOTION_BRIDGE = (
    "window.MOTION = { animate: Motion.animate, stagger: Motion.stagger, "
    "inView: Motion.inView, scroll: Motion.scroll, spring: Motion.spring };\n"
    'window.dispatchEvent(new Event("motion:ready"));'
)


# One download per library per process: a session that bundles ten stories
# (a notebook, the MCP server, a test run) asks the CDN once.
_FETCHED: dict[str, tuple[bytes, dict[str, str]]] = {}


# Google Fonts serves WOFF2, the smallest format, only to a browser it knows.
_FONTS_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
_RETRY_DELAYS = (0.5, 1.5)   # a CDN that answers 403 or times out once often answers the next time


def _fetch_bytes(url: str, timeout: float = 30.0) -> tuple[bytes, dict[str, str]]:
    """(the bytes at `url`, its response headers in lower case). Tries
    three times before it gives up (#131); a failure is not cached."""
    if url not in _FETCHED:
        import time
        import urllib.request
        ua = _FONTS_UA if "fonts.googleapis.com/" in url else "dstory-bundler"
        req = urllib.request.Request(url, headers={"User-Agent": ua})
        for attempt in range(len(_RETRY_DELAYS) + 1):
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    _FETCHED[url] = (resp.read(), {k.lower(): v for k, v in resp.headers.items()})
                break
            except Exception:
                if attempt == len(_RETRY_DELAYS):
                    raise
                time.sleep(_RETRY_DELAYS[attempt])
    return _FETCHED[url]


def _fetch(url: str, timeout: float = 30.0) -> str:
    return _fetch_bytes(url, timeout)[0].decode("utf-8")


def _lib_name(url: str) -> str:
    """"d3@7" for https://cdn.jsdelivr.net/npm/d3@7, "scrollama" for
    https://unpkg.com/scrollama: what the bundle message calls a library."""
    m = re.search(r"/(?:npm/)?((?:@[\w.-]+/)?[\w.-]+(?:@[\w.^~*-]+)?)(?:/|$)", url.split("//", 1)[-1])
    return m.group(1) if m else url


# `import Vizzu from "https://cdn.jsdelivr.net/npm/vizzu@0.18/dist/vizzu.min.js";`
_VIZZU_IMPORT_RE = re.compile(
    r"""import\s+(?P<name>[\w$]+)\s+from\s+(?P<q>["'])(?P<url>https?://[^"']*vizzu[^"']*\.m?js)(?P=q)\s*;?""")
_VIZZU_LICENCE = "Apache-2.0, https://github.com/vizzuhq/vizzu-lib"


def _vendor_vizzu(block: str) -> tuple[str, str]:
    """(the Vizzu loader with the library and its WebAssembly inside it,
    the version inlined). The module is imported from a data: URL and told
    where its .wasm is with `Vizzu.options({wasmUrl})`, also a data: URL, so
    nothing is fetched when the story opens (#30). Raises when the download
    fails or is not what this rewrite needs; the caller keeps the CDN loader."""
    m = _VIZZU_IMPORT_RE.search(block)
    if not m:
        raise ValueError("no `import Vizzu from \"https://...\"` line to rewrite")
    url = m.group("url")
    js, headers = _fetch_bytes(url)
    if b"wasmUrl" not in js:
        raise ValueError("this Vizzu build has no wasmUrl option (0.9 or later is needed)")
    # "vizzu@0.18" is a range: ask for the .wasm of the exact version the
    # CDN just served, so the two halves always match.
    version = headers.get("x-jsd-version", "").strip()
    exact = url
    if re.fullmatch(r"\d+\.\d+\.\d+[\w.-]*", version):
        exact = re.sub(r"(/vizzu@)[^/]+", lambda v: v.group(1) + version, url, count=1)
    else:
        version = (re.search(r"/vizzu@([^/]+)", url) or [None, ""])[1]
    wasm_url = exact.rsplit("/", 1)[0] + "/cvizzu.wasm"
    wasm, _ = _fetch_bytes(wasm_url)
    if wasm[:4] != b"\0asm":
        raise ValueError(f"{wasm_url} is not a WebAssembly file")
    name = m.group("name")
    loader = (
        f'import {name} from "data:text/javascript;base64,{base64.b64encode(js).decode("ascii")}";\n'
        f'    {name}.options({{ wasmUrl: "data:application/wasm;base64,'
        f'{base64.b64encode(wasm).decode("ascii")}" }});'
    )
    out = block[:m.start()] + loader + block[m.end():]
    out = re.sub(r"<script\s+type=\"module\">", lambda _m: (
        f"<!-- Vizzu {version} ({_VIZZU_LICENCE}) and its WebAssembly, inlined by "
        f"`dstory bundle --vendor`. -->\n  <script type=\"module\" data-vendored=\"{exact}\">"),
        out, count=1)
    return out, version


def _vendor_remote_scripts(html: str, raw_data: dict, warnings: list[str],
                           vendored: Optional[list[str]] = None) -> str:
    """Inline CDN-hosted runtime libs so the bundle works offline.

    - UMD <script src="https://..."> tags (d3, scrollama): fetched and inlined.
    - The Motion ESM-bridge module: replaced with the UMD build + bridge.
    - The Vizzu ESM module: inlined with its WebAssembly when the story has a
      vizzu scene (#30), dropped when it has none.
    `vendored` collects the name of each library that went in.
    """
    vendored = vendored if vendored is not None else []

    # 1. UMD scripts.
    def repl_remote(m: re.Match) -> str:
        url = m.group("src")
        try:
            js = _fetch(url)
        except Exception as e:
            warnings.append(f"Vendor: could not fetch {url} ({e}) — left as CDN reference.")
            return m.group(0)
        vendored.append(_lib_name(url))
        return f'<script data-vendored="{url}">\n{js}\n</script>'

    html = re.sub(
        r'<script\b[^>]*\bsrc="(?P<src>https?://[^"]+)"[^>]*></script>',
        repl_remote, html, flags=re.IGNORECASE,
    )

    # 2. Module blocks. Find each <script type="module">…</script> and decide
    # by its import URL.
    module_blocks = re.findall(r'<script\s+type="module">[\s\S]*?</script>', html)
    has_vizzu_scenes = any(
        s.get("kind") == "vizzu" for s in raw_data.get("scenes", [])
    )
    for block in module_blocks:
        if "/npm/motion@" in block:
            try:
                js = _fetch(_MOTION_UMD_URL)
                replacement = (
                    f'<script data-vendored="{_MOTION_UMD_URL}">\n{js}\n</script>\n'
                    f"<script>\n{_MOTION_BRIDGE}\n</script>"
                )
                html = html.replace(block, replacement, 1)
                vendored.append("motion@10")
            except Exception as e:
                warnings.append(
                    f"Vendor: could not fetch Motion UMD build ({e}) — left as CDN module."
                )
        elif "vizzu" in block.lower():
            if not has_vizzu_scenes:
                html = html.replace(block, "", 1)
                continue
            try:
                replacement, version = _vendor_vizzu(block)
            except Exception as e:
                warnings.append(
                    f"Vendor: Vizzu could not be inlined ({e}) — vizzu scenes still need "
                    "network access."
                )
                continue
            html = html.replace(block, replacement, 1)
            vendored.append(f"vizzu {version} (wasm)".replace("  ", " "))

    return html


VENDOR_MARKER = '<meta name="dstory-vendor" content="offline">'

_FONTS_LINK_RE = re.compile(
    r'<link\b[^>]*\bhref="(?P<href>https://fonts\.googleapis\.com/[^"]+)"[^>]*>\s*', re.IGNORECASE)
_FONTS_PRECONNECT_RE = re.compile(
    r'<link\b(?=[^>]*\brel="preconnect")[^>]*\bhref="https://fonts\.(?:googleapis|gstatic)\.com/?"'
    r'[^>]*>\s*', re.IGNORECASE)
_FONT_FACE_RE = re.compile(r"(?:/\*\s*(?P<subset>[\w-]+)\s*\*/\s*)?(?P<body>@font-face\s*\{[^}]*\})")


def _unicode_ranges(spec: str) -> list[tuple[int, int]]:
    """[(0x0, 0xFF), (0x131, 0x131)] for "U+0000-00FF, U+0131"."""
    out = []
    for part in spec.split(","):
        m = re.fullmatch(r"\s*U\+([0-9A-Fa-f?]+)(?:-([0-9A-Fa-f]+))?\s*", part)
        if not m:
            continue
        lo = m.group(1)
        if "?" in lo:                                  # U+4?? is a range of its own
            out.append((int(lo.replace("?", "0"), 16), int(lo.replace("?", "F"), 16)))
        else:
            out.append((int(lo, 16), int(m.group(2) or lo, 16)))
    return out


def _vendor_google_fonts(html: str, text: str, warnings: list[str],
                         vendored: list[str]) -> str:
    """Inline the theme's Google Fonts stylesheet and its WOFF2 files (#30).

    Only the character sets the story's text uses go in (Google splits each
    font into Latin, Latin Extended, Cyrillic, Greek, Vietnamese...), so a
    story in English carries 70 to 250 KB of fonts, by theme. A variable font's
    weights share one file, which goes in once. If anything cannot be
    downloaded the link stays, with a warning: offline, the text then falls
    back to system fonts, and the charts are not affected."""
    import html as htmllib

    links = [m for m in _FONTS_LINK_RE.finditer(html)
             if re.search(r'\brel="stylesheet"', m.group(0), flags=re.IGNORECASE)]
    if not links:
        return html
    used = {ord(c) for c in text} | set(range(0x20, 0x7F))
    files = 0
    for m in links:
        href = htmllib.unescape(m.group("href"))
        try:
            css = _fetch_bytes(href)[0].decode("utf-8")
            faces = []          # [declarations, url, weights] per font file
            by_url: dict[str, list] = {}
            for face in _FONT_FACE_RE.finditer(css):
                body = face.group("body")
                rng = re.search(r"unicode-range:\s*([^;}]+)", body)
                if rng and not any(lo <= cp <= hi for lo, hi in _unicode_ranges(rng.group(1))
                                   for cp in used):
                    continue
                src = re.search(r"url\((https://[^)\s]+)\)", body)
                if not src:
                    continue
                weight = (re.search(r"font-weight:\s*([^;}]+)", body) or [None, "400"])[1].strip()
                if src.group(1) in by_url:
                    by_url[src.group(1)][2].append(weight)
                    continue
                entry = [body, src.group(1), [weight]]
                by_url[src.group(1)] = entry
                faces.append(entry)
            if not faces:
                raise ValueError("the stylesheet has no @font-face for this story's text")
            blocks = []
            for body, url, weights in faces:
                data, _ = _fetch_bytes(url)
                mime = "font/woff2" if url.endswith(".woff2") else (
                    mimetypes.guess_type(url)[0] or "font/ttf")
                body = body.replace(url, f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}")
                nums = sorted({int(w) for w in weights if w.isdigit()})
                if len(nums) > 1:                     # one variable file serves every weight
                    body = re.sub(r"font-weight:\s*[^;}]+", f"font-weight: {nums[0]} {nums[-1]}", body, count=1)
                blocks.append(body)
        except Exception as e:
            warnings.append(f"Vendor: could not inline the theme's web fonts ({e}) — left as "
                            "a link to fonts.googleapis.com; offline, the text falls back to "
                            "system fonts.")
            continue
        families = sorted(set(re.findall(r"font-family:\s*'([^']+)'", " ".join(blocks))))
        style = (f'<style data-vendored="{htmllib.escape(href, quote=True)}">\n'
                 f"/* {', '.join(families)}: Google Fonts, each under its own open licence "
                 "(SIL OFL or Apache 2.0), inlined by `dstory bundle --vendor`. */\n"
                 + "\n".join(blocks) + "\n</style>\n")
        html = html.replace(m.group(0), style, 1)
        files += len(blocks)
    if files:
        html = _FONTS_PRECONNECT_RE.sub("", html)
        vendored.append(f"{files} font file{'s' if files != 1 else ''}")
    return html


def _remote_style_hosts(html: str) -> list[str]:
    """Hosts the bundled file loads stylesheets or fonts from when it is
    opened: a `<link rel="stylesheet" href="https://...">`, or an `@import`
    or `url(https://...)` in a `<style>` block. A link to a page is not a load."""
    hosts: set[str] = set()
    for m in re.finditer(r"<link\b[^>]*>", html, flags=re.IGNORECASE):
        tag = m.group(0)
        if re.search(r'\brel="stylesheet"', tag, flags=re.IGNORECASE):
            hosts.update(re.findall(r'\bhref="https?://([^/"]+)', tag, flags=re.IGNORECASE))
    for m in re.finditer(r"<style\b[^>]*>([\s\S]*?)</style>", html, flags=re.IGNORECASE):
        hosts.update(re.findall(r"""(?:@import\s+(?:url\()?|url\()\s*["']?https?://([^/"')\s]+)""",
                                m.group(1)))
    return sorted(hosts)


def _remote_script_hosts(html: str) -> list[str]:
    """Hosts the bundled file loads scripts from when a reader opens it: a
    `<script src="https://...">`, or an `import ... from "https://..."` in a
    module block. Inlined libraries and the story's own data are not read."""
    hosts: set[str] = set()
    for m in re.finditer(r"<script\b([^>]*)>([\s\S]*?)</script>", html, flags=re.IGNORECASE):
        attrs, body = m.group(1), m.group(2)
        src = re.search(r'(?:^|\s)src="https?://([^/"]+)', attrs, flags=re.IGNORECASE)
        if src:
            hosts.add(src.group(1))
        elif re.search(r'\btype="module"', attrs, flags=re.IGNORECASE):
            hosts.update(re.findall(r"""\bfrom\s+["']https?://([^/"']+)""", body))
    return sorted(hosts)


def _leftover_local_refs(html: str) -> list[str]:
    """Local file references in tags the bundler should have inlined.

    Matches both quote styles deliberately — the inlining regexes only handle
    double quotes, so a single-quoted attribute is exactly the case this
    safety net exists to catch.
    """
    refs: list[str] = []
    for pattern in (
        r'<script\b[^>]*\bsrc=(["\'])(?P<ref>[^"\']+)\1',
        r'<link\b[^>]*\brel=(["\'])stylesheet\1[^>]*\bhref=(["\'])(?P<ref>[^"\']+)\2',
        r'<link\b[^>]*\bhref=(["\'])(?P<ref>[^"\']+)\1[^>]*\brel=(["\'])stylesheet\3',
        r'<img\b[^>]*\bsrc=(["\'])(?P<ref>[^"\']+)\1',
    ):
        for m in re.finditer(pattern, html, flags=re.IGNORECASE):
            ref = m.group("ref")
            if not _is_remote(ref) and not ref.startswith(("data:", "#")):
                refs.append(ref)
    return sorted(set(refs))
