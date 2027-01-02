"""`dstory preview`: the story as a reader gets it, rebuilt and reloaded as you save (#80).

A project (data.json and its scripts) or a story written in Markdown is bundled
into a temporary folder, so the project's own dist/ is left alone, and served on
this computer only. A file saved is a new build; the open page reloads where it
was. What `dstory vet` finds is shown in a corner of the page: the checks of the
text at once, the ones that need a browser a few seconds later. A build that
fails says why there, over the last page that worked.
"""
from __future__ import annotations

import contextlib
import functools
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import warnings
from pathlib import Path
from typing import Any, Callable, Iterator, Optional

# What the page itself never reads, or what a build writes.
_SKIP_DIRS = {"dist", "vetting", "node_modules", "__pycache__"}
_STATE = "/__dstory__/state"
_VET = """
import json, sys
from pathlib import Path
from dstory.vet import vet
html, data, shots, answer = map(Path, sys.argv[1:])
report = vet(html, data=data, browser=True, out_dir=shots).to_json()
answer.with_suffix(".part").write_text(json.dumps(report), encoding="utf-8")
answer.with_suffix(".part").replace(answer)
"""


class Preview:
    """The build and its findings. `start()` watches the files in the
    background; `state()` is what the page asks for twice a second."""

    def __init__(self, source: str | Path, *, vet: bool = True,
                 browser: Optional[bool] = None, interval: float = 0.4, upgrade: bool = True,
                 say: Callable[[str], None] = lambda text: None) -> None:
        source = Path(source).resolve()
        if source.is_dir() and not (source / "index.html").is_file() \
                and (source / "story.md").is_file():
            source = source / "story.md"
        self.markdown = source.is_file()
        if self.markdown and source.suffix.lower() not in (".md", ".markdown"):
            raise ValueError(f"{source.name} is neither a dstory project nor a story written in "
                             "Markdown (.md).")
        if not self.markdown and not (source / "index.html").is_file():
            raise FileNotFoundError(
                f"{source} holds neither a dstory project (index.html and data.json) nor a "
                "story.md.")
        self.source, self.vet, self.browser = source, vet, browser
        self.interval, self.say, self.upgrade = interval, say, upgrade
        self._tmp = tempfile.TemporaryDirectory(prefix="dstory-preview-", ignore_cleanup_errors=True)
        self.work = Path(self._tmp.name)
        self.page: Optional[bytes] = None
        self.version = 0                 # of the page served
        self._saves = 0                  # of the files, built or not
        self._lock = threading.Lock()
        self._state: dict[str, Any] = {"error": None, "vet": None}
        self._stop, self._vet_due = threading.Event(), threading.Event()
        self._seen: dict[str, tuple[int, int]] = {}
        self._threads: list[threading.Thread] = []

    # ----- files -----

    def files(self) -> Iterator[Path]:
        """The files whose change means a new build."""
        if self.markdown:
            yield self.source
            for rel in _tables_named_in(self.source):
                yield self.source.parent / rel
            return
        for root, dirs, names in os.walk(self.source):
            dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and not d.startswith(".")]
            for n in names:
                if not n.startswith(".") and not n.endswith(("~", ".tmp", ".swp", ".bak")):
                    yield Path(root) / n

    def _snapshot(self) -> dict[str, tuple[int, int]]:
        seen = {}
        for f in self.files():
            with contextlib.suppress(OSError):        # gone between the listing and the look
                s = f.stat()
                seen[str(f)] = (s.st_mtime_ns, s.st_size)
        return seen

    # ----- build and vet -----

    def rebuild(self) -> bool:
        """Build the page from the files as they are now. True if it worked."""
        before = self._snapshot()
        error = None
        try:
            page, data = self._bundle()
        except Exception as e:  # noqa: BLE001 - whatever is wrong in the files is the author's to see
            error = str(e).strip() or type(e).__name__
        # Bundling may refresh the project's runtime or theme: not a save. A
        # file saved while it ran is one, so only what bundling wrote is
        # taken as seen.
        after = self._snapshot()
        ours = {k for k in after if Path(k).name in ("story.js", "story.css", "theme.css",
                                                     "index.html")}
        self._seen = {**before, **{k: after[k] for k in ours}}
        with self._lock:
            self._saves += 1
            self._state = {"error": error, "vet": None}
            if error is None:
                self.page, self._data = page, data
                self.version += 1
        if error is None and self.vet:
            self._check(False)
            self._vet_due.set()
        return error is None

    def _bundle(self) -> tuple[bytes, Path]:
        out = self.work / "page" / "story.html"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")          # vet says them on the page
            if self.markdown:
                from .api import build
                html = build(self.source, self.work / "project", vet=False, check_claims=False).html
                return Path(html).read_bytes(), self.work / "project" / "data.json"
            from .bundle import bundle
            bundle(self.source, check_claims=False, out=out, upgrade=self.upgrade)
        return out.read_bytes(), self.source / "data.json"

    def _check(self, browser: bool) -> None:
        """Vet the page being served; what it finds is dropped if the files
        were saved again meanwhile."""
        from .vet import browser_available, vet
        with self._lock:
            saves, page, data = self._saves, self.page, self._data
        folder = self.work / ("vet-browser" if browser else "vet-text")
        folder.mkdir(exist_ok=True)
        html = folder / "story.html"
        html.write_bytes(page)
        result: dict[str, Any]
        try:
            if browser:
                found = self._in_its_own_process(html, data, folder / "screenshots")
                if found is None:
                    return               # saved again meanwhile: the next check has it
            else:
                found = vet(html, data=data, browser=False).to_json()
            more = not browser and self.browser is not False and browser_available()[0]
            result = {"passed": found["passed"], "running": more, "browser": browser,
                      "failures": [{"message": f["message"], "scene": f["scene"]}
                                   for f in found["failures"]]}
        except Exception as e:  # noqa: BLE001 - a half-saved data.json, a browser that will not start
            result = {"passed": False, "running": False, "browser": browser,
                      "failures": [{"message": f"The checks could not run: {e}", "scene": None}]}
        with self._lock:
            if saves == self._saves and self._state["error"] is None:
                self._state["vet"] = result

    def _in_its_own_process(self, html: Path, data: Path, shots: Path) -> Optional[dict[str, Any]]:
        """The full vet, which keeps a processor busy for ten seconds or more:
        in this process the page's own requests would wait for it. None when a
        save or the end of the preview made it pointless, and it was stopped."""
        answer = html.parent / "report.json"
        answer.unlink(missing_ok=True)
        with open(html.parent / "errors.txt", "w+", encoding="utf-8") as err:
            run = subprocess.Popen([sys.executable, "-c", _VET, *map(str, (html, data, shots, answer))],
                                   stdout=subprocess.DEVNULL, stderr=err, stdin=subprocess.DEVNULL,
                                   env={**os.environ, "PYTHONUTF8": "1", "PYTHONPATH": os.pathsep.join(
                                       [str(Path(__file__).parents[1]), os.environ.get("PYTHONPATH", "")])})
            while run.poll() is None:
                if self._stop.wait(0.1) or self._vet_due.is_set():
                    run.terminate()
                    run.wait()
                    return None
            if not answer.is_file():
                err.seek(0)
                raise RuntimeError((err.read().strip().splitlines() or ["no answer"])[-1])
        return json.loads(answer.read_text(encoding="utf-8"))

    # ----- threads -----

    def start(self) -> "Preview":
        self.rebuild()
        for work in (self._watch, self._vet_loop):
            t = threading.Thread(target=work, daemon=True)
            t.start()
            self._threads.append(t)
        return self

    def _watch(self) -> None:
        while not self._stop.wait(self.interval):
            now = self._snapshot()
            if now == self._seen:
                continue
            # An editor writes a file in more than one go: wait until it is still.
            while not self._stop.wait(0.1):
                later = self._snapshot()
                if later == now:
                    break
                now = later
            self.say("rebuilt" if self.rebuild() else f"not rebuilt: {self._state['error']}")

    def _vet_loop(self) -> None:
        from .vet import browser_available
        if self.browser is False or not browser_available()[0]:
            return
        while not self._stop.is_set():
            if self._vet_due.wait(0.2):
                self._vet_due.clear()
                if not self._stop.wait(1.0) and not self._vet_due.is_set():
                    self._check(True)

    def close(self) -> None:
        self._stop.set()
        for t in self._threads:
            t.join(timeout=30)
        self._tmp.cleanup()

    # ----- what the server hands out -----

    def state(self) -> dict[str, Any]:
        with self._lock:
            return {"version": self.version, **self._state}

    def html(self) -> bytes:
        """The page with the preview's own script, which no bundle carries."""
        with self._lock:
            page, version = self.page, self.version
        script = (f'<script data-dstory="preview">window.__DSTORY_PREVIEW__ = '
                  f'{{version: {version}, state: {json.dumps(_STATE)}}};\n'
                  f'{_client()}</script>').encode()
        if page is None:                 # the first build failed: only the reason to show
            page = b'<!doctype html><html lang="en"><meta charset="utf-8"><title>dstory preview' \
                   b'</title><body style="background:#f4f4f2"></body></html>'
        cut = page.rfind(b"</body>")
        return page[:cut] + script + page[cut:] if cut >= 0 else page + script


def _client() -> str:
    return (Path(__file__).parent / "runtime" / "preview.js").read_text(encoding="utf-8")


def _tables_named_in(story_md: Path) -> list[str]:
    from .markdown import _front_matter
    from .textio import read_text
    try:
        front = _front_matter(read_text(story_md).splitlines(), story_md.name)[0]
    except Exception:  # noqa: BLE001 - half-written front matter: the story itself is still watched
        return []
    data = front.get("data")
    return [str(v) for v in (data.values() if isinstance(data, dict) else
                             data if isinstance(data, list) else [data] if data else [])]


class _Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, preview: Preview, **kw: Any) -> None:
        self.preview = preview
        super().__init__(*args, **kw)

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/":
            return self._send(self.preview.html(), "text/html; charset=utf-8")
        if path == _STATE:
            return self._send(json.dumps(self.preview.state()).encode(), "application/json")
        super().do_GET()

    def _send(self, body: bytes, kind: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: Any) -> None:
        pass                             # the page asks twice a second


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    # On Windows this option lets two servers take one port, and the browser
    # gets either of them.
    allow_reuse_address = os.name != "nt"


def serve(preview: Preview, port: Optional[int] = None) -> http.server.ThreadingHTTPServer:
    """A server for `preview` on 127.0.0.1. Without a port, the first free one
    from 8000."""
    folder = preview.source.parent if preview.markdown else preview.source
    handler = functools.partial(_Handler, directory=str(folder), preview=preview)
    last: Optional[OSError] = None
    for p in ([port] if port is not None else range(8000, 8020)):
        try:
            return _Server(("127.0.0.1", p), handler)
        except OSError as e:
            last = e
    raise last or OSError("no free port")


__all__ = ["Preview", "serve"]
