"""Structured, JSON-friendly operations for AI assistants (#21).

These are the functions behind `dstory mcp`. They take plain arguments and
return plain dicts, so the transport (MCP today) stays swappable and every
tool can be tested without a server. Every path is confined to a root
directory (the server's `--root`, default the current directory): an agent
cannot read or write outside it.
"""
from __future__ import annotations

import atexit
import copy
import difflib
import json
import queue
import re
import threading
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeout
from pathlib import Path
from typing import Any, Callable, Optional

READERS = {".csv": "read_csv", ".tsv": "read_csv", ".txt": "read_csv", ".json": "read_json",
           ".parquet": "read_parquet", ".xlsx": "read_excel", ".xls": "read_excel"}


class AgentError(ValueError):
    """A request the tool cannot carry out; the message says what to change."""


def resolve(path: str | Path, root: str | Path) -> Path:
    """`path` (absolute, or relative to `root`) as an absolute path inside root."""
    root_p = Path(root).resolve()
    p = Path(path)
    p = (p if p.is_absolute() else root_p / p).resolve()
    if p != root_p and root_p not in p.parents:
        raise AgentError(f"{path} is outside the allowed root {root_p}. Use a path inside it, "
                         "or start the server with a wider --root.")
    return p


def _project(project: str | Path, root: str | Path) -> Path:
    p = resolve(project, root)
    if not (p / "data.json").is_file() or not (p / "index.html").is_file():
        raise AgentError(f"{p} is not a dstory project (no index.html and data.json). "
                         "Create one with draft_story first.")
    return p


def _scene_summary(story: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for s in story.get("scenes", []):
        if isinstance(s, dict):
            out.append({k: s.get(k) for k in ("id", "kind", "headline", "dataset", "alt")
                        if s.get(k) is not None})
    return out


def _read_table(src: Path) -> Any:
    try:
        import pandas as pd
    except ImportError as e:  # pragma: no cover - the [mcp] extra pulls in [prep]
        raise AgentError('Reading a data file needs pandas: pip install "dstory[prep]"') from e
    reader = READERS.get(src.suffix.lower())
    if reader is None:
        raise AgentError(f"Unsupported file type {src.suffix!r}. Use one of: "
                         f"{', '.join(sorted(READERS))}.")
    try:
        if reader == "read_csv":
            from .tables import read_delimited
            df, notes = read_delimited(src)
            df.attrs["read_as"] = notes      # what was assumed: separator, decimal comma
            return df
        return getattr(pd, reader)(src)
    except Exception as e:  # pandas raises many types; pass the message on
        raise AgentError(f"Could not read {src.name}: {e}") from e


def _network(bundle: Any) -> dict[str, Any]:
    """Whether the written file stands on its own, for an assistant to read (#92).

    `self_contained` used to repeat BundleResult.self_contained, which only
    says that no local file reference survived. A file bundled without
    `vendor` loads d3 and scrollama from a CDN and shows no charts offline,
    and it was reported `self_contained: true`. Here it is true only when the
    file also loads no script from the network, and, since #30's fonts
    milestone, no web font either (`remote_fonts`)."""
    remote = list(getattr(bundle, "remote", None) or [])
    fonts = list(getattr(bundle, "remote_fonts", None) or [])
    out: dict[str, Any] = {
        "self_contained": bool(bundle.self_contained) and not remote and not fonts,
        "remote": remote,
        "vendored": list(getattr(bundle, "vendored", None) or []),
    }
    if fonts:
        out["remote_fonts"] = fonts
    if remote:
        out["hint"] = (f"The charts load their libraries from {' and '.join(remote)}, so the "
                       "file needs the network: opened offline it shows the text and no charts. "
                       "Call bundle_story with vendor=true for a file that works offline.")
    elif fonts:
        out["hint"] = (f"The fonts load from {' and '.join(fonts)}: offline, the text falls "
                       "back to system fonts. Call bundle_story with vendor=true to inline them.")
    return out


def draft_story(path: str, *, root: str | Path = ".", out: Optional[str] = None,
                title: Optional[str] = None, theme: Optional[str] = None,
                mode: str = "scroll", audience: str = "general-public",
                source: Optional[str] = None, max_scenes: int = 5,
                vendor: bool = False, opener: bool = True,
                browser: Optional[bool] = None,
                measure: Optional[str] = None, dates: str = "auto",
                agg: str = "auto", compare_periods: str = "auto") -> dict[str, Any]:
    """Draft, bundle and vet a story from a data file, like `dstory draft`."""
    from .api import build
    from .draft import draft

    src = resolve(path, root)
    if not src.is_file():
        raise AgentError(f"No such data file: {src}")
    df = _read_table(src)

    target = resolve(out or src.stem.lower().replace(" ", "-"), root)
    if title is None:
        title = src.stem.replace("_", " ").replace("-", " ").strip().capitalize() or "Untitled story"
    d = draft(df, title=title, theme=theme, audience=audience, mode=mode,
              max_scenes=max_scenes, source=source, opener=opener, measure=measure,
              dates=dates, agg=agg, compare_periods=compare_periods)
    result = build(d.story, target, scenes=d.scenes, vendor=vendor, vet=True,
                   browser=browser, overwrite=True)
    return {
        "project": str(target),
        "html": str(result.html),
        "data_json": str(target / "data.json"),
        "scenes": _scene_summary(d.story),
        "claims": d.story.get("claims", []),
        "explain": d.explain(),
        "read_as": list(df.attrs.get("read_as") or []),
        "vet": result.report.to_json() if result.report else None,
        **_network(result.bundle),
    }


def vet_story(project: str, *, root: str | Path = ".",
              browser: Optional[bool] = None, strict: Optional[bool] = None) -> dict[str, Any]:
    """Vet a project's bundled story. Same JSON as `dstory vet --json`.
    strict=True fails any number or change nothing accounts for (#75)."""
    from .vet import vet

    p = _project(project, root)
    html = p / "dist" / "story.html"
    if not html.is_file():
        raise AgentError(f"{html} does not exist yet. Run bundle_story first.")
    return vet(html, data=p / "data.json", browser=browser, strict=strict).to_json()


def bundle_story(project: str, *, root: str | Path = ".", vendor: bool = False,
                 strict: Optional[bool] = None) -> dict[str, Any]:
    """Bundle a project into dist/story.html, like `dstory bundle`.

    A claim that contradicts its value stops the bundle; the error comes back
    as `{"bundled": false, "claim_drift": [...]}` rather than an exception, so
    an agent can read which claim drifted and fix it. A data.json the schema
    refuses comes back the same way, as `{"bundled": false, "errors": [...]}`.
    Under strict (#75), a number or a change nothing accounts for stops it
    too, as `{"bundled": false, "unaccounted": [...]}`."""
    from .bundle import ClaimDriftError, UnaccountedNumbersError, bundle

    p = _project(project, root)
    errors = _schema_errors(_read_story(p), p)
    if errors:
        return {"bundled": False, "errors": errors,
                "message": "data.json does not hold a valid story; nothing was written."}
    try:
        r = bundle(p, vendor=vendor, root=Path(root).resolve(), strict=strict)
    except UnaccountedNumbersError as e:
        lines = [ln.strip()[2:] for ln in str(e).splitlines() if ln.strip().startswith("- ")]
        return {"bundled": False, "unaccounted": lines, "message": str(e).splitlines()[0]}
    except ClaimDriftError as e:
        lines = [ln.strip()[2:] for ln in str(e).splitlines() if ln.strip().startswith("- ")]
        return {"bundled": False, "claim_drift": lines, "message": str(e).splitlines()[0]}
    except ValueError as e:        # a figure file that is not there, a script that is gone
        return {"bundled": False, "message": str(e)}
    return {"bundled": True, "html": str(r.out), "bytes": r.size_bytes,
            **_network(r), "warnings": list(r.warnings)}


# ---------- one browser for the life of the process ----------

class _SharedBrowser:
    """A Chromium that is started on first use and kept, on a thread of its
    own: Playwright's sync objects belong to the thread that made them, and
    an MCP server answers each call on a different one. Launching a browser
    per screenshot cost about two seconds every time an assistant looked at
    a scene."""

    def __init__(self) -> None:
        self._jobs: "queue.Queue[Optional[tuple[Callable[..., Any], tuple, Future]]]" = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self.launches = 0

    def run(self, fn: Callable[..., Any], *args: Any) -> Any:
        """Call fn(browser, *args) on the browser's thread and return its result."""
        done: Future = Future()
        with self._lock:
            # The job goes in under the lock, so close() cannot put its stop
            # between the check and the job. Each thread has a queue of its own.
            if self._thread is None or not self._thread.is_alive():
                self._jobs = queue.Queue()
                self._jobs.put((fn, args, done))     # before the thread starts: if it
                self._thread = threading.Thread(     # cannot, this job hears why
                    target=self._loop, args=(self._jobs,), name="dstory-browser", daemon=True)
                self._thread.start()
            else:
                self._jobs.put((fn, args, done))
            thread = self._thread
        while True:
            try:
                return done.result(timeout=1.0)
            except FutureTimeout:
                if not thread.is_alive() and not done.done():
                    raise AgentError("The browser stopped before it answered. Call again; if "
                                     "it keeps happening, run: playwright install chromium")

    def _loop(self, jobs: "queue.Queue[Any]") -> None:
        failure: Optional[BaseException] = None
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as pw:
                browser = None
                while True:
                    job = jobs.get()
                    if job is None:
                        break
                    fn, args, done = job
                    try:
                        if browser is None or not browser.is_connected():
                            browser = pw.chromium.launch()
                            self.launches += 1
                        done.set_result(fn(browser, *args))
                    except BaseException as e:  # hand every failure to the caller
                        done.set_exception(e)
                if browser is not None:
                    try:
                        browser.close()
                    except Exception:
                        pass
        except BaseException as e:      # Playwright itself would not start, or stop
            failure = e
        # Nobody will serve what is still queued: say why.
        while True:
            try:
                job = jobs.get_nowait()
            except queue.Empty:
                break
            if job is not None and not job[2].done():
                job[2].set_exception(failure or AgentError("The browser was closed."))

    def close(self) -> None:
        with self._lock:
            thread, self._thread = self._thread, None
            if thread is not None and thread.is_alive():
                self._jobs.put(None)
        if thread is not None:
            thread.join(timeout=5)


_browser = _SharedBrowser()
atexit.register(_browser.close)


def _screenshot(browser: Any, html: Path, scene: Optional[str], width: int, height: int) -> bytes:
    context = browser.new_context(viewport={"width": width, "height": height})
    try:
        page = context.new_page()
        page.goto(html.as_uri(), wait_until="load")
        page.wait_for_timeout(600)
        if scene is None:
            return page.screenshot(full_page=False)
        loc = page.locator(f'section[data-scene="{scene}"]')
        if loc.count() == 0:
            ids = page.evaluate(
                "[...document.querySelectorAll('section[data-scene]')].map(s => s.dataset.scene)")
            raise AgentError(f"No scene {scene!r} in the story. Scenes: {', '.join(ids)}.")
        if page.evaluate("document.body.classList.contains('story-mode--slides')"):
            # Slides: step forward until the scene is the active slide.
            for _ in range(60):
                if loc.first.is_visible():
                    break
                page.keyboard.press("ArrowRight")
                page.wait_for_timeout(250)
        loc.first.scroll_into_view_if_needed()
        page.wait_for_timeout(1200)          # let the chart's entrance finish
        return page.screenshot(full_page=False)
    finally:
        context.close()


def get_screenshot(project: str, *, root: str | Path = ".", scene: Optional[str] = None,
                   width: int = 1440, height: int = 900) -> bytes:
    """A PNG of the bundled story as a reader sees it: the first screen, or
    the named scene scrolled into view."""
    from .vet import browser_available

    p = _project(project, root)
    html = p / "dist" / "story.html"
    if not html.is_file():
        raise AgentError(f"{html} does not exist yet. Run bundle_story first.")
    ok, why = browser_available()
    if not ok:
        raise AgentError(f"No browser for screenshots ({why}). Run: playwright install chromium")
    return _browser.run(_screenshot, html, scene, int(width), int(height))


# ---------- authoring: change a project through its data.json (#21, milestone 2) ----------
#
# Every tool here changes data.json the same way: read it, make the change on
# a copy, hold the copy against the schema, and write it only when it is
# valid. What is wrong comes back as data, not as an exception:
#
#   {"ok": false, "errors": [{"field": "scenes.scene-shift.config.start",
#                             "message": "...", "got": "begin", "columns": [...]}]}
#
# with the field named the way an author finds it in data.json, so an
# assistant can correct its request without reading prose. Nothing is written
# in that case. A change that is valid but leaves the prose and a claim
# disagreeing is written and reported under "fidelity", in the vetter's own
# words: the bundle refuses the story until the text or the claim is fixed.

NEXT_OK = "bundle_story, then vet_story"
NEXT_DRIFT = ("Fix what `fidelity.failures` lists first (update_scene or set_claim): "
              "bundle_story refuses a story whose text and claims disagree.")


def _read_story(p: Path) -> dict[str, Any]:
    from .textio import NotUTF8, read_text
    try:
        raw = json.loads(read_text(p / "data.json"))
    except json.JSONDecodeError as e:
        raise AgentError(f"{p / 'data.json'} is not valid JSON ({e}). Repair the file first.") from e
    except NotUTF8 as e:
        raise AgentError(str(e)) from e
    if not isinstance(raw, dict):
        raise AgentError(f"{p / 'data.json'} must hold a JSON object.")
    for key, kind, word in (("meta", dict, "an object"), ("scenes", list, "a list"),
                            ("claims", list, "a list"), ("datasets", dict, "an object")):
        if key in raw and not isinstance(raw[key], kind):
            raise AgentError(f"{p / 'data.json'}: `{key}` must be {word}, and it is "
                             f"{_short(raw[key], 60)}. Repair the file first.")
    return raw


def _write_story(p: Path, raw: dict[str, Any]) -> None:
    (p / "data.json").write_text(json.dumps(raw, indent=2, ensure_ascii=False), encoding="utf-8")


def _err(field: str, message: str, **more: Any) -> dict[str, Any]:
    return {"field": field, "message": message, **{k: v for k, v in more.items() if v is not None}}


def _short(value: Any, limit: int = 160) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    text = value if isinstance(value, str) else json.dumps(value, default=str, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _closest(word: Any, options: list[str]) -> Optional[str]:
    fold = {o.casefold(): o for o in options}
    hit = difflib.get_close_matches(str(word).casefold(), list(fold), n=1, cutoff=0.6)
    return fold[hit[0]] if hit else None


def _did_you_mean(word: Any, options: list[str]) -> str:
    close = _closest(word, options)
    return f" Did you mean {close!r}?" if close else ""


def _field_name(loc: tuple, raw: dict[str, Any]) -> str:
    """A pydantic error location as an author would name the field:
    ("scenes", 2, "kind") is "scenes.scene-shift.kind"."""
    parts: list[Any] = list(loc)
    if len(parts) >= 2 and parts[0] in ("scenes", "claims") and isinstance(parts[1], int):
        items = raw.get(parts[0])
        if (isinstance(items, list) and parts[1] < len(items) and isinstance(items[parts[1]], dict)
                and items[parts[1]].get("id")):
            parts[1] = items[parts[1]]["id"]
    return ".".join(str(x) for x in parts)


def _schema_errors(raw: dict[str, Any], project: Path) -> list[dict[str, Any]]:
    """What the Story schema says is wrong with `raw`, one entry per field."""
    from pydantic import ValidationError

    from .bundle import _scene_scripts
    from .schema import Claim, Meta, Story

    # Every tool asks this before it writes anything, so a value that cannot
    # be saved is refused here, not found out halfway through the writes.
    try:
        json.dumps(raw)
    except (TypeError, ValueError) as e:
        return [_err("data.json", f"The request holds a value JSON cannot store ({e}). Use "
                                  "numbers, strings, true, false, null, lists and objects.")]
    try:
        story = Story.model_validate(raw)
    except ValidationError as e:
        out = []
        for err in e.errors():
            loc = tuple(err["loc"])
            item = _err(_field_name(loc, raw), err["msg"].removeprefix("Value error, "),
                        got=None if err["type"] == "missing" else _short(err.get("input")))
            model = {"meta": Meta, "claims": Claim}.get(str(loc[0])) if loc else None
            if (err["type"] == "extra_forbidden" and model is not None
                    and len(loc) == (2 if model is Meta else 3)):
                names = sorted({f.alias or n for n, f in model.model_fields.items()})
                where = "meta" if model is Meta else "a claim"
                item["message"] = (f"{loc[-1]!r} is not a field of {where}."
                                   + _did_you_mean(loc[-1], names))
                item["allowed"] = names
            out.append(item)
        return out
    out = []
    for issue in story.validate_dataset_refs(own_renderer=_scene_scripts(project)):
        m = re.search(r"Scene '([^']+)'", issue)
        item = _err(f"scenes.{m.group(1)}" if m else "scenes", issue)
        if "which is not in data.datasets" in issue or " has no dataset. " in issue:
            item["field"] += ".dataset"
            item["datasets"] = sorted(raw.get("datasets") or {})
        elif m and " has no series. " in issue:
            item["field"] += ".series"
        elif m and " has no frames. " in issue:
            item["field"] += ".frames"
        out.append(item)
    return out


def _fidelity(raw: dict[str, Any]) -> dict[str, Any]:
    """The vetter's static data-fidelity check on the story as it now stands:
    the same check `bundle_story` runs before it writes anything."""
    from .vet import Report, check_data_fidelity

    d = check_data_fidelity("", raw)
    rep = Report("", "", [d]).to_json()
    return {"passed": d.passed,
            "failures": [{k: f[k] for k in ("message", "claim", "scene")} for f in rep["failures"]],
            "notes": list(d.notes)}


def _refused(errors: list[dict[str, Any]]) -> dict[str, Any]:
    return {"ok": False, "errors": errors, "wrote": [],
            "next": "Nothing was changed. Correct the fields under `errors` and call again."}


def _done(p: Path, raw: dict[str, Any], wrote: list[str], warnings: list[str],
          **more: Any) -> dict[str, Any]:
    fidelity = _fidelity(raw)
    return {"ok": True, "project": str(p), **more, "wrote": wrote, "warnings": warnings,
            "fidelity": fidelity, "next": NEXT_OK if fidelity["passed"] else NEXT_DRIFT}


def _scene_ids(raw: dict[str, Any]) -> list[str]:
    return [str(s["id"]) for s in raw.get("scenes") or [] if isinstance(s, dict) and s.get("id")]


def _find_scene(raw: dict[str, Any], sid: str) -> Optional[dict[str, Any]]:
    return next((s for s in raw.get("scenes") or []
                 if isinstance(s, dict) and s.get("id") == sid), None)


def _no_scene(sid: str, raw: dict[str, Any], field: str = "id") -> dict[str, Any]:
    ids = _scene_ids(raw)
    return _err(field, f"No scene {sid!r} in the story." + _did_you_mean(sid, ids),
                got=sid, scenes=ids)


def _rows_given(rows: Any, data_file: Optional[str], root: str | Path
                ) -> tuple[Optional[list[dict[str, Any]]], list[dict[str, Any]]]:
    """The rows a tool was handed, inline or as a file under the root."""
    if rows is not None and data_file:
        return None, [_err("rows", "Pass rows or data_file, not both.")]
    field = "rows"
    if data_file:
        field = "data_file"
        src = resolve(data_file, root)
        if not src.is_file():
            return None, [_err("data_file", f"No such data file: {src}", got=data_file)]
        from .prep import to_records
        try:
            rows = to_records(_read_table(src))
        except (ValueError, TypeError) as e:
            return None, [_err("data_file", f"{src.name} cannot be used as rows: {e}",
                               got=data_file)]
        if not rows:
            return None, [_err("data_file", f"{src.name} has no rows.", got=data_file)]
    elif rows is None:
        return None, []
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows) or not any(rows):
        return None, [_err(field, "rows must be a list of objects, one per row, with the "
                                  'column names as keys: [{"label": "Coal", "start": 39, '
                                  '"end": 15}, ...].', got=_short(rows))]
    try:
        json.dumps(rows, allow_nan=False)
    except (TypeError, ValueError) as e:
        return None, [_err(field, f"The rows hold a value JSON cannot store ({e}). Every cell "
                                  "must be a number, a string, true, false or null.")]
    return rows, []


def _recipe_column_errors(scene: dict[str, Any], recipe: str, raw: dict[str, Any]
                          ) -> list[dict[str, Any]]:
    """A recipe reads named columns; say so now when the dataset has others,
    in place of a chart that draws nothing."""
    from .cookbook import recipe_columns, recipe_optional_columns
    from .schema import dataset_columns

    sid, name = scene.get("id"), scene.get("dataset")
    datasets = raw.get("datasets") if isinstance(raw.get("datasets"), dict) else {}
    if not isinstance(name, str) or not name:
        return [_err(f"scenes.{sid}.dataset",
                     f"The {recipe} recipe draws a dataset and this scene has none. Pass rows, "
                     "data_file, or the name of a dataset already in the story.",
                     datasets=sorted(datasets))]
    if name not in datasets:
        return []                      # a dataset that is not there is the schema's to report
    cols = dataset_columns(datasets.get(name))
    if not cols:
        return [_err(f"scenes.{sid}.dataset", f"Dataset {name!r} has no rows for the {recipe} "
                                              "recipe to draw. Pass rows or data_file.",
                     got=name)]
    cfg = scene.get("config") if isinstance(scene.get("config"), dict) else {}
    optional = recipe_optional_columns(recipe)
    out = []
    for key, default in recipe_columns(recipe).items():
        named = cfg.get(key) not in (None, "")       # the recipes read `cfg.key || default`
        col = str(cfg[key]) if named else default
        if key in optional and not named:
            continue
        if col not in cols:
            how = f"config.{key} names" if named else f"with no config.{key} it reads"
            out.append(_err(f"scenes.{sid}.config.{key}",
                            f"The {recipe} recipe takes its {key} from a column: {how} "
                            f"{col!r}, and dataset {name!r} has no such column. Set config.{key} "
                            "to one of its columns." + _did_you_mean(col, cols),
                            got=col, columns=cols))
    return out


def _scene_warnings(raw: dict[str, Any], project: Path, sid: str) -> list[str]:
    from .bundle import _scene_scripts
    from .schema import column_hints, unknown_key_hints

    mine = f"Scene {sid!r}"
    notes = [h for h in unknown_key_hints(raw) + column_hints(raw, _scene_scripts(project))
             if h.startswith(mine)]
    scene = _find_scene(raw, sid) or {}
    if (scene.get("dataset") or scene.get("figure")) and not scene.get("alt"):
        notes.append(f"{mine} has a chart and no alt text. Set `alt`: one sentence saying what "
                     "the chart shows and the takeaway, for readers who cannot see it.")
    return notes


def _dataset_summary(raw: dict[str, Any], sample: int = 3) -> dict[str, Any]:
    from .schema import dataset_columns

    out = {}
    datasets = raw.get("datasets") if isinstance(raw.get("datasets"), dict) else {}
    for name, rows in datasets.items():
        rows = rows if isinstance(rows, list) else []
        out[name] = {"rows": len(rows), "columns": dataset_columns(rows),
                     "sample": rows[:max(0, int(sample))],
                     "used_by": [s.get("id") for s in raw.get("scenes") or []
                                 if isinstance(s, dict) and s.get("dataset") == name]}
    return out


def get_story(project: str, *, root: str | Path = ".", sample: int = 3) -> dict[str, Any]:
    """What is in a project, without its rows: meta, every scene in full (with
    the recipe its script was copied from), the claims, and for each dataset
    its columns, row count and first rows."""
    from .bundle import _scene_scripts

    p = _project(project, root)
    raw = _read_story(p)
    scripts = _scene_scripts(p)
    scenes = []
    for s in raw.get("scenes") or []:
        if isinstance(s, dict):
            sid = s.get("id")
            scenes.append({**s, "script": f"scenes/{sid}.js" if sid in scripts else None,
                           "recipe": scripts.get(sid)})
    html = p / "dist" / "story.html"
    return {"project": str(p), "meta": raw.get("meta") or {}, "scenes": scenes,
            "claims": raw.get("claims") or [], "datasets": _dataset_summary(raw, sample),
            "html": str(html) if html.is_file() else None,
            # data.json edited after the last bundle: the HTML no longer shows it.
            "stale": html.is_file() and (p / "data.json").stat().st_mtime > html.stat().st_mtime}


def add_scene(project: str, id: str, *, root: str | Path = ".", recipe: Optional[str] = None,
              kind: Optional[str] = None, headline: Optional[str] = None,
              commentary: Optional[str] = None, alt: Optional[str] = None,
              source_line: Optional[str] = None, dataset: Optional[str] = None,
              rows: Optional[list[dict[str, Any]]] = None, data_file: Optional[str] = None,
              config: Optional[dict[str, Any]] = None, steps: Optional[list[dict[str, Any]]] = None,
              after: Optional[str] = None, fields: Optional[dict[str, Any]] = None,
              force: bool = False) -> dict[str, Any]:
    """Add a scene to a project: its entry in data.json, its rows, and (with
    `recipe`) the chart script, copied from the cookbook and wired in."""
    from .cookbook import list_recipes, recipe_header, recipe_js, recipe_kind
    from .scaffold import scene_file_state, starter_scene_js, write_scene

    p = _project(project, root)
    raw = _read_story(p)
    ids = _scene_ids(raw)
    if id in ids:
        return _refused([_err("id", f"Scene {id!r} is already in the story. Change it with "
                                    "update_scene, or add this one under another id.",
                              got=id, scenes=ids)])
    known = {r.name: r for r in list_recipes()}
    if recipe is not None and recipe not in known:
        return _refused([_err("recipe", f"No recipe {recipe!r}." + _did_you_mean(recipe, list(known)),
                              got=recipe, recipes={n: r.summary for n, r in known.items()})])
    errors: list[dict[str, Any]] = []
    fields = dict(fields or {})
    if kind is None and isinstance(fields.get("kind"), str):
        kind = fields["kind"]                    # the same thing, said in `fields`
    fields.pop("kind", None)
    scene_kind = recipe_kind(recipe) if recipe else (kind or "simple")
    if recipe and kind and kind != scene_kind:
        errors.append(_err("kind", f"The {recipe} recipe is a {scene_kind!r} scene. Leave kind "
                                   f"out, or pass {scene_kind!r}.", got=kind))
    scene: dict[str, Any] = {"id": id, "kind": scene_kind}
    for key, value in (fields or {}).items():
        if key == "id":
            errors.append(_err("fields.id", "The id is the `id` argument; leave it out of fields."))
        elif value is not None:
            scene[key] = value
    for key, value in (("headline", headline), ("commentary", commentary), ("alt", alt),
                       ("source_line", source_line), ("config", config), ("steps", steps)):
        if value is not None:
            scene[key] = value

    new_rows, row_errors = _rows_given(rows, data_file, root)
    errors += row_errors
    datasets = raw.setdefault("datasets", {})
    if new_rows is not None:
        name = dataset or id.removeprefix("scene-")
        if name in datasets and datasets[name] != new_rows:
            users = [s for s in ids if (_find_scene(raw, s) or {}).get("dataset") == name]
            errors.append(_err("dataset", f"Dataset {name!r} is already in the story with other "
                                          f"rows (used by {', '.join(users) or 'no scene'}). Pass "
                                          "another dataset name for these rows, or leave rows out "
                                          "to draw the dataset as it is.", got=name))
        else:
            datasets[name] = new_rows
        scene["dataset"] = name
    elif dataset is not None:
        scene["dataset"] = dataset

    scenes = raw.setdefault("scenes", [])
    if after is None:
        scenes.append(scene)
    elif after in ids:
        scenes.insert(ids.index(after) + 1, scene)
    else:
        errors.append(_no_scene(after, raw, "after"))
        scenes.append(scene)

    if not errors:
        errors += _schema_errors(raw, p)
    if not errors and recipe:
        errors += _recipe_column_errors(scene, recipe, raw)

    # The script: a recipe, or a blank stub for a chart the author will write.
    # A scene of text alone, a figure and a Vizzu scene need none.
    js = state = None
    if recipe:
        js = recipe_js(recipe, id)
    elif scene_kind != "vizzu" and scene.get("dataset") and not scene.get("figure"):
        try:
            js = starter_scene_js(id, scene_kind)
        except ValueError:
            js = None                                   # an unknown kind: the schema said so
    if js is not None and not errors:
        state = scene_file_state(p, id, js)
        if state == "different" and not force:
            errors.append(_err("id", f"scenes/{id}.js is already in the project and is not what "
                                     "this would write (an edited file, or another recipe). Pass "
                                     "force=true to replace it (the old file is saved to "
                                     ".dstory-backup/ first), or use another id.", got=id))
    if errors:
        return _refused(errors)

    wrote = ["data.json"]
    if js is not None and state != "same":
        write_scene(p, id, js, backup=True)
        wrote += [f"scenes/{id}.js", "index.html"]
    _write_story(p, raw)
    warnings = _scene_warnings(raw, p, id)
    if js is not None and not recipe:
        warnings.append(f"scenes/{id}.js is a blank stub: it draws nothing until you write it. "
                        "Pass `recipe` for a finished chart.")
    more: dict[str, Any] = {"scene": scene}
    if recipe:
        more["recipe"] = {"name": recipe, "kind": scene_kind, "script": f"scenes/{id}.js",
                          "documentation": recipe_header(recipe)}
    return _done(p, raw, wrote, warnings, **more)


def update_scene(project: str, id: str, *, root: str | Path = ".",
                 headline: Optional[str] = None, commentary: Optional[str] = None,
                 alt: Optional[str] = None, source_line: Optional[str] = None,
                 config: Optional[dict[str, Any]] = None,
                 steps: Optional[list[dict[str, Any]]] = None,
                 rows: Optional[list[dict[str, Any]]] = None, data_file: Optional[str] = None,
                 fields: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """Change fields of one scene, and optionally the rows of its dataset.

    Only what is passed changes. `config` is merged key by key, and a key
    set to null is removed; `fields` sets any other scene field, and null
    removes it."""
    from .bundle import _scene_scripts
    from .cookbook import list_recipes

    p = _project(project, root)
    raw = _read_story(p)
    scene = _find_scene(raw, id)
    if scene is None:
        return _refused([_no_scene(id, raw)])
    scripts = _scene_scripts(p)
    before = copy.deepcopy(scene)
    errors: list[dict[str, Any]] = []
    for key, value in (fields or {}).items():
        if key == "id":
            errors.append(_err("fields.id", "A scene's id cannot be changed: its script, its "
                                            "claims and its place in index.html all use it. "
                                            "Add a scene under the new id and remove this one."))
        elif value is None:
            scene.pop(key, None)
        else:
            scene[key] = value
    for key, value in (("headline", headline), ("commentary", commentary), ("alt", alt),
                       ("source_line", source_line), ("steps", steps)):
        if value is not None:
            scene[key] = value
    if config is not None:
        merged = dict(scene.get("config") or {}) if isinstance(scene.get("config"), dict) else {}
        for key, value in config.items():
            if value is None:
                merged.pop(key, None)
            else:
                merged[key] = value
        scene["config"] = merged

    warnings: list[str] = []
    new_rows, row_errors = _rows_given(rows, data_file, root)
    errors += row_errors
    replaced = None
    if (new_rows is not None and not before.get("dataset") and id not in scripts
            and scene.get("kind") != "vizzu" and not scene.get("figure")):
        errors.append(_err("rows", f"Scene {id!r} is text only: it has no chart to draw rows "
                                   "with. Remove it and add it again with add_scene and a "
                                   "recipe."))
    elif new_rows is not None:
        name = scene.get("dataset") or id.removeprefix("scene-")
        datasets = raw.setdefault("datasets", {})
        if datasets.get(name) != new_rows:
            replaced = {"dataset": name, "rows": len(new_rows),
                        "was": len(datasets.get(name) or [])}
            others = [s for s in _scene_ids(raw)
                      if s != id and (_find_scene(raw, s) or {}).get("dataset") == name]
            if others:
                warnings.append(f"Dataset {name!r} is also drawn by {', '.join(others)}: their "
                                "charts changed too.")
        datasets[name] = new_rows
        scene["dataset"] = name

    if not errors:
        errors += _schema_errors(raw, p)
    recipe = scripts.get(id)          # the name in the script's header, if it is still a recipe
    if not errors and recipe in {r.name for r in list_recipes()}:
        errors += _recipe_column_errors(scene, recipe, raw)
    if errors:
        return _refused(errors)

    changed = {k: {"from": before.get(k), "to": scene.get(k)}
               for k in list(dict.fromkeys([*before, *scene])) if before.get(k) != scene.get(k)}
    if not changed and not replaced:
        return _done(p, raw, [], warnings + ["Nothing to change: the scene already reads this way."],
                     scene=scene, changed={})
    _write_story(p, raw)
    more: dict[str, Any] = {"scene": scene, "changed": changed}
    if replaced:
        more["rows_replaced"] = replaced
    return _done(p, raw, ["data.json"], warnings + _scene_warnings(raw, p, id), **more)


def remove_scene(project: str, id: str, *, root: str | Path = ".") -> dict[str, Any]:
    """Take a scene out of the story, with the claims tied to it. Its script
    is saved to .dstory-backup/ and unwired; its dataset goes too when no
    other scene or claim uses it."""
    from .scaffold import backup_file, wire_scenes

    p = _project(project, root)
    raw = _read_story(p)
    scene = _find_scene(raw, id)
    if scene is None:
        return _refused([_no_scene(id, raw)])
    if len(_scene_ids(raw)) == 1:
        return _refused([_err("id", f"{id!r} is the only scene. A story needs at least one: "
                                    "add the scene that replaces it first.", got=id)])
    raw["scenes"] = [s for s in raw["scenes"] if s is not scene]
    gone = [c for c in raw.get("claims") or [] if isinstance(c, dict) and c.get("scene") == id]
    if gone:
        raw["claims"] = [c for c in raw["claims"] if c not in gone]
    name, dropped = scene.get("dataset"), None
    datasets = raw.get("datasets") if isinstance(raw.get("datasets"), dict) else {}
    used = {s.get("dataset") for s in raw["scenes"] if isinstance(s, dict)}
    used |= {(c.get("from") or {}).get("dataset") for c in raw.get("claims") or []
             if isinstance(c, dict) and isinstance(c.get("from"), dict)}
    if isinstance(name, str) and name in datasets and name not in used:
        dropped = name
        del datasets[name]
    errors = _schema_errors(raw, p)
    if errors:
        return _refused(errors)

    wrote = ["data.json"]
    saved = None
    script = p / "scenes" / f"{id}.js"
    # An id from a hand-edited data.json must not walk out of scenes/.
    if script.resolve().parent == (p / "scenes").resolve() and script.is_file():
        saved = backup_file(p, script)
        script.unlink()
        index = (p / "index.html").read_text(encoding="utf-8")
        wired = re.findall(r'<script\s+src="scenes/([^"]+)\.js"\s+defer></script>',
                           re.sub(r"<!--[\s\S]*?-->", "", index))
        if id in wired:
            wire_scenes(p, [w for w in dict.fromkeys(wired) if w != id])
            wrote.append("index.html")
        wrote.append(f"scenes/{id}.js (removed)")
    _write_story(p, raw)
    return _done(p, raw, wrote, [], removed={
        "scene": id, "claims": [c.get("id") for c in gone], "dataset": dropped,
        "script_saved_to": str(saved) if saved else None})


_UNIT_OF_OP = {"pct": "pct", "ratio": "ratio", "pp": "pp"}


def _percent_text(x: float) -> str:
    """A percentage as a sentence writes it: 33, 33.3, 0.5."""
    s = f"{round(x, 1):.1f}"
    return s[:-2] if s.endswith(".0") else s


def _fill_percent(template: str, value: float, op: Optional[str], unit: Optional[str]
                  ) -> tuple[str, Optional[str]]:
    """The template with each `{value}` that a "%" follows written as the
    percentage it stands for (#105), or the reason it cannot be.

    A share is worked out from 0 to 1, so "{value}%" would read "0.33%": it is
    written "33%". A format that ends in "%" multiplies by 100, which is right
    for a share and wrong for a value that is already in percent or points. A
    ratio is not a percentage at all."""
    import string

    parts = list(string.Formatter().parse(template))
    out: list[str] = []
    for i, (literal, field, spec, conv) in enumerate(parts):
        out.append(literal.replace("{", "{{").replace("}", "}}"))
        if field is None:
            continue
        then_percent = i + 1 < len(parts) and parts[i + 1][0].startswith("%")
        spec = spec or ""
        if field == "value" and not conv:
            if unit == "ratio" and (then_percent or spec.endswith("%")):
                return template, (
                    f"{{value}} is a ratio ({value:g} is after divided by before), not a "
                    "percentage. Write {phrase} for the change in words (\"rose 8-fold\"), or "
                    "compute with op \"pct\" for a percentage change.")
            if unit in ("pct", "pp") and spec.endswith("%"):
                what = "percent" if unit == "pct" else "percentage points"
                return template, (
                    f"{{value:{spec}}} multiplies by 100, and this claim's value is already in "
                    f"{what} ({value:g}). Write {{value:.0f}}% for \"{value:.0f}%\".")
            if op == "share" and then_percent and not spec.endswith("%"):
                pct = value * 100
                try:
                    text = format(pct, spec) if spec else _percent_text(pct)
                except ValueError:
                    text = _percent_text(pct)
                out.append(text.replace("{", "{{").replace("}", "}}"))
                continue
        out.append("{" + field + ("!" + conv if conv else "") + (":" + spec if spec else "") + "}")
    return "".join(out), None


def _compute_claim(spec: Any, scene: dict[str, Any], raw: dict[str, Any]
                   ) -> tuple[Optional[float], list[dict[str, Any]]]:
    """A claim's value worked out from the data by its `compute` spec."""
    from .prep import _FROM_OPS, _same, recompute_claim
    from .schema import dataset_columns

    if (not isinstance(spec, dict) or not isinstance(spec.get("op"), str)
            or spec["op"] not in _FROM_OPS):
        return None, [_err("compute.op", "compute needs an op: " + ", ".join(
            f'"{op}" ({" and ".join(parts)})' for op, parts in _FROM_OPS.items()) + ".",
            got=_short(spec.get("op") if isinstance(spec, dict) else spec),
            example={"op": "pct", "after": {"sum": "end", "where": {"source": "Coal"}},
                     "before": {"sum": "start", "where": {"source": "Coal"}}})]
    datasets = raw.get("datasets") if isinstance(raw.get("datasets"), dict) else {}
    name = spec.get("dataset") or scene.get("dataset")
    if not isinstance(name, str) or name not in datasets:
        return None, [_err("compute.dataset", (f"No dataset {name!r} in the story." if name else
                                               f"Scene {scene.get('id')!r} has no dataset, so "
                                               "compute must name one.")
                           + (_did_you_mean(name, list(datasets)) if name else ""),
                           got=name, datasets=sorted(datasets))]
    rows = datasets[name] if isinstance(datasets[name], list) else []
    cols = dataset_columns(rows)
    errors = []
    for part in _FROM_OPS[spec["op"]]:
        o = spec.get(part)
        if not isinstance(o, dict) or not isinstance(o.get("sum"), str):
            errors.append(_err(f"compute.{part}", f'{part} must be {{"sum": "<column>", "where": '
                                                  '{"<column>": <value>}}: the sum of a column '
                                                  "over the rows that match (leave where out "
                                                  "for a total).", got=_short(o), columns=cols))
            continue
        if o["sum"] not in cols:
            errors.append(_err(f"compute.{part}.sum", f"Dataset {name!r} has no column "
                               f"{o['sum']!r}." + _did_you_mean(o["sum"], cols),
                               got=o["sum"], columns=cols))
        where = o.get("where")
        if where is not None and not isinstance(where, dict):
            errors.append(_err(f"compute.{part}.where", 'where must be an object, {"<column>": '
                                                        "<value>}: the rows to add up.",
                               got=_short(where), columns=cols))
            continue
        for col, want in (where or {}).items():
            if col not in cols:
                errors.append(_err(f"compute.{part}.where.{col}", f"Dataset {name!r} has no "
                                   f"column {col!r}." + _did_you_mean(col, cols),
                                   got=col, columns=cols))
                continue
            seen: list[Any] = []
            for r in rows:
                v = r.get(col) if isinstance(r, dict) else None
                if v not in seen:
                    seen.append(v)
            if not any(_same(v, want) for v in seen):
                errors.append(_err(f"compute.{part}.where.{col}", f"No row of {name!r} has "
                                   f"{col} = {want!r}." + _did_you_mean(want, [str(v) for v in seen]),
                                   got=want, values=seen[:20]))
    rank = spec.get("rank")
    if rank is not None and not errors:
        # A rank dstory cannot read is never checked, so the superlative it
        # stands for would pass whatever the data says.
        named = sorted({c for part in _FROM_OPS[spec["op"]]
                        for c in (spec[part].get("where") or {})})
        place = rank.get("is", 1) if isinstance(rank, dict) else None
        if not isinstance(rank, dict) or not isinstance(rank.get("by"), str):
            errors.append(_err("compute.rank", 'rank must be {"by": "<column>", "is": 1}: the '
                                               "column that names what is ranked, and its place.",
                               got=_short(rank), columns=named))
        elif rank["by"] not in named:
            errors.append(_err("compute.rank.by", "rank.by must be a column that `where` picks "
                                                  "a value of, so dstory can try every other "
                                                  "value of it." + _did_you_mean(rank["by"], named),
                               got=rank["by"], columns=named))
        elif isinstance(place, bool) or not isinstance(place, int) or place == 0:
            errors.append(_err("compute.rank.is", "rank.is is a place: 1 for first, 2 for "
                                                  "second, -1 for last.", got=_short(place)))
    if errors:
        return None, errors
    try:
        value, problem = recompute_claim(spec, rows)
    except (ValueError, TypeError, KeyError) as e:
        return None, [_err("compute", f"compute is not a spec dstory can work out: {e}",
                           got=_short(spec))]
    if value is None or problem:
        return None, [_err("compute", f"The value cannot stand as a claim: {problem or 'no value'}.",
                           got=_short(spec), value=value)]
    return float(value), []


def set_claim(project: str, id: str, *, root: str | Path = ".", text: Optional[str] = None,
              scene: Optional[str] = None, value: Optional[float] = None,
              unit: Optional[str] = None, compute: Optional[dict[str, Any]] = None,
              style: str = "auto", remove: bool = False) -> dict[str, Any]:
    """Register, change or remove a claim: a sentence the story states, the
    number behind it, and the scene whose text is held to it.

    With `compute` the number is worked out from the scene's dataset and the
    spec is kept as the claim's `from`, so the bundle and the vetter work it
    out again whenever the data changes. `text` may hold {phrase} (the change
    in words: "tripled", "fell 24 points") and {value}, with a format
    ({value:.1f}). A share is worked out from 0 to 1: write it {value:.0%},
    or {value}% (both read "33%")."""
    from .prep import derive_claim_text

    p = _project(project, root)
    raw = _read_story(p)
    claims = raw.setdefault("claims", [])
    old = next((c for c in claims if isinstance(c, dict) and c.get("id") == id), None)
    known = [str(c.get("id")) for c in claims if isinstance(c, dict)]
    if remove:
        if old is None:
            return _refused([_err("id", f"No claim {id!r} in the story." + _did_you_mean(id, known),
                                  got=id, claims=known)])
        claims.remove(old)
        errors = _schema_errors(raw, p)
        if errors:
            return _refused(errors)
        _write_story(p, raw)
        return _done(p, raw, ["data.json"], [], removed={"claim": id})

    claim = dict(old) if old else {"id": id}
    errors: list[dict[str, Any]] = []
    if scene is not None:
        claim["scene"] = scene
    target = _find_scene(raw, str(claim.get("scene"))) if claim.get("scene") else None
    if not claim.get("scene"):
        errors.append(_err("scene", "A claim is tied to a scene: the scene whose headline, "
                                    "commentary and alt text state it.", scenes=_scene_ids(raw)))
    elif target is None:
        errors.append(_no_scene(str(claim["scene"]), raw, "scene"))
    if text is None and old is None:
        errors.append(_err("text", "A new claim needs its text: the sentence as the story says "
                                   'it, or a template such as "Coal\'s share {phrase}".'))
    if value is not None and compute is not None:
        errors.append(_err("value", "Pass value or compute, not both: with compute the value is "
                                    "worked out from the data."))
    if unit is not None and unit not in ("ratio", "pct", "pp", "none"):
        errors.append(_err("unit", 'unit is "ratio" (after/before: 2.0 is doubled), "pct" '
                                   '(percent change: 50.0 is up 50%), "pp" (change in '
                                   'percentage points) or "none" (a level or a share).',
                           got=unit))
    computed = claim.get("from") if isinstance(claim.get("from"), dict) else None
    if (unit is not None and compute is None and value is None and computed
            and unit != (_UNIT_OF_OP.get(computed.get("op")) or "none")):
        errors.append(_err("unit", f"This claim's value is worked out from the data (op "
                                   f"{computed.get('op')!r}), and that sets its unit. Pass "
                                   "compute with another op, or value to type the number.",
                           got=unit))
    if style not in ("auto", "percent"):
        errors.append(_err("style", 'style is "auto" (a change in words: tripled, fell 24 '
                                    'percentage points) or "percent" (rose 200%).', got=style))
    if errors:
        return _refused(errors)

    if compute is not None:
        worked, errors = _compute_claim(compute, target or {}, raw)
        if errors:
            return _refused(errors)
        op_unit = _UNIT_OF_OP.get(compute["op"])
        if unit is not None and unit != (op_unit or "none"):
            return _refused([_err("unit", f"With compute the unit follows the op: "
                                          f"{compute['op']!r} gives {op_unit or 'none'!r}. "
                                          "Leave unit out.", got=unit)])
        claim["value"] = worked
        claim["from"] = compute
        if op_unit:
            claim["unit"] = op_unit
        else:
            claim.pop("unit", None)
    elif value is not None:
        claim["value"] = float(value)
        # A value typed by hand no longer follows from the data.
        claim.pop("from", None)
    if unit is not None and compute is None:
        if unit == "none":
            claim.pop("unit", None)
        else:
            claim["unit"] = unit
    if claim.get("value") is None:
        return _refused([_err("value", "A new claim needs a number: pass value (with unit for a "
                                       "change), or compute to work it out from the data.")])

    template = text if text is not None else claim.get("text", "")
    if text is not None and "{" in template:
        phrase = None
        if "{phrase}" in template and claim.get("unit") in ("ratio", "pct", "pp"):
            try:
                phrase = derive_claim_text(claim["value"], kind=claim["unit"], style=style)
            except ValueError as e:
                return _refused([_err("text", f"{{phrase}} cannot be written for this value: "
                                              f"{e} Write the number yourself with {{value}}.",
                                      got=template, value=claim["value"])])
        if "{phrase}" in template and phrase is None:
            return _refused([_err("text", "{phrase} writes a change in words, so the claim must "
                                          "be a change: unit ratio, pct or pp, or a compute with "
                                          "one of those ops. For a level or a share, write the "
                                          "number with {value} (for example {value:.0%}).",
                                  got=template)])
        try:
            computed = claim.get("from") if isinstance(claim.get("from"), dict) else {}
            template, why = _fill_percent(template, claim["value"], computed.get("op"),
                                          claim.get("unit"))
            if why:
                return _refused([_err("text", why, got=template, value=claim["value"])])
            claim["text"] = template.format(phrase=phrase, value=claim["value"])
        except (KeyError, IndexError, ValueError, AttributeError, TypeError) as e:
            return _refused([_err("text", "The text has a placeholder dstory cannot fill "
                                          f"({type(e).__name__}: {e}). Use {{phrase}} or {{value}} "
                                          "(with a format, {value:.1f}); write a literal brace "
                                          "as {{ or }}.", got=template)])
    elif text is not None:
        claim["text"] = text

    if old is None:
        claims.append(claim)
    else:
        claims[claims.index(old)] = claim
    errors = _schema_errors(raw, p)
    if errors:
        return _refused(errors)
    if old == claim:
        return _done(p, raw, [], ["Nothing to change: the claim already reads this way."],
                     claim=claim)
    _write_story(p, raw)
    return _done(p, raw, ["data.json"], [], claim=claim)


def set_meta(project: str, *, root: str | Path = ".", title: Optional[str] = None,
             subtitle: Optional[str] = None, deck: Optional[str] = None,
             author: Optional[str] = None, published: Optional[str] = None,
             theme: Optional[str] = None, mode: Optional[str] = None,
             audience: Optional[str] = None, sources: Optional[list[Any]] = None,
             description: Optional[str] = None, lang: Optional[str] = None,
             fields: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """Change the story's title block and settings (data.json `meta`). Only
    what is passed changes; in `fields`, null removes a key."""
    from .brand import list_presets

    p = _project(project, root)
    raw = _read_story(p)
    meta = raw.setdefault("meta", {})
    before = copy.deepcopy(meta)
    for key, value in (fields or {}).items():
        if value is None:
            meta.pop(key, None)
        else:
            meta[key] = value
    for key, value in (("title", title), ("subtitle", subtitle), ("deck", deck),
                       ("author", author), ("published", published), ("theme", theme),
                       ("mode", mode), ("audience", audience), ("sources", sources),
                       ("description", description), ("lang", lang)):
        if value is not None:
            meta[key] = value
    errors = []
    presets = list_presets()
    if ("theme" in meta and meta["theme"] != before.get("theme")
            and meta["theme"] not in presets):
        errors.append(_err("meta.theme", f"No theme {meta.get('theme')!r}."
                           + _did_you_mean(meta.get("theme"), presets),
                           got=_short(meta.get("theme")), themes=presets))
    errors += _schema_errors(raw, p)
    if errors:
        return _refused(errors)
    changed = {k: {"from": before.get(k), "to": meta.get(k)}
               for k in list(dict.fromkeys([*before, *meta])) if before.get(k) != meta.get(k)}
    if not changed:
        return _done(p, raw, [], ["Nothing to change: meta already reads this way."],
                     meta=meta, changed={})
    _write_story(p, raw)
    warnings = []
    if "theme" in changed:
        warnings.append("The new theme is applied to the project at the next bundle_story.")
    return _done(p, raw, ["data.json"], warnings, meta=meta, changed=changed)


def as_json(obj: Any) -> str:
    return json.dumps(obj, indent=2, default=str)
