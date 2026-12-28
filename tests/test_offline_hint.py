"""`dstory draft` and `dstory bundle` say when the file needs the network.

Found by the side by side with Closeread (#74, milestone 3): with no option
dstory writes one file whose charts load from a CDN, so opened on a plane it
shows the text and no charts, and nothing told the author. The command now
says so in two lines and names the command that fixes it. `--vendor` output
gets no such lines."""
import importlib

import pandas as pd
import pytest
from click.testing import CliRunner

from dstory import bundle as bundle_story
from dstory.cli import cli
bundle_mod = importlib.import_module("dstory.bundle")   # `dstory.bundle` is the function

HINT = "so they need the network."
HOSTS = ["cdn.jsdelivr.net", "unpkg.com"]


@pytest.fixture
def cdn(monkeypatch):
    """A CDN that answers from memory, so `--vendor` needs no network here."""
    def fetch(url, timeout=30.0):
        if url.endswith(".wasm"):
            return b"\0asm\x01\0\0\0", {}
        if "vizzu" in url:
            return b"class V{static options(o){V.o=o}}/* wasmUrl */export{V as default};", {"x-jsd-version": "0.18.7"}
        if "fonts.googleapis.com/" in url:
            return (b"/* latin */ @font-face { font-family: 'Inter Tight'; font-weight: 400; "
                    b"src: url(https://fonts.gstatic.com/s/t/latin.woff2) format('woff2'); "
                    b"unicode-range: U+0000-00FF; }"), {}
        if url.endswith(".woff2"):
            return b"wOF2 a font", {}
        return b"/* a library */", {}
    monkeypatch.setattr(bundle_mod, "_fetch_bytes", fetch)


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A project drafted by the CLI with no option, and what the command said."""
    monkeypatch.chdir(tmp_path)
    rows = [(y, s, v + (y - 2018) * d) for y in range(2018, 2025)
            for s, v, d in (("North", 40, 3), ("South", 30, -2), ("West", 20, 1))]
    pd.DataFrame(rows, columns=["year", "region", "sales"]).to_csv("sales.csv", index=False)
    r = CliRunner().invoke(cli, ["draft", "sales.csv", "--no-vet"])
    assert r.exit_code == 0, r.output
    return tmp_path / "sales", " ".join(r.output.split())


def test_draft_says_the_charts_need_the_network_and_how_to_fix_it(project):
    _, said = project
    assert f"The charts load their libraries from {' and '.join(HOSTS)}, {HINT}" in said
    assert "For a file that works offline: dstory bundle sales --vendor" in said
    assert said.index("then: dstory bundle sales") < said.index(HINT)   # after the next step, not before


def test_bundle_says_it_too_and_the_result_lists_the_hosts(project):
    proj, _ = project
    r = CliRunner().invoke(cli, ["bundle", str(proj)])
    assert r.exit_code == 0, r.output
    said = " ".join(r.output.split())
    assert HINT in said and f"dstory bundle {proj} --vendor" in said.replace("\\ ", " ")
    assert bundle_story(proj).remote == HOSTS


def test_a_vendored_file_gets_no_such_line(project, cdn):
    proj, _ = project
    r = CliRunner().invoke(cli, ["bundle", str(proj), "--vendor"])
    assert r.exit_code == 0, r.output
    assert HINT not in " ".join(r.output.split()) and "works offline" not in r.output
    assert bundle_story(proj, vendor=True).remote == []


def test_with_vendor_and_no_cdn_the_warning_speaks_and_the_hint_does_not(project, monkeypatch):
    """`--vendor` with the CDN down keeps the CDN tags and warns. Telling
    the author to pass `--vendor` then would be no help."""
    def down(url, timeout=30.0):
        raise OSError("no route to the CDN")
    monkeypatch.setattr(bundle_mod, "_fetch_bytes", down)
    proj, _ = project
    r = CliRunner().invoke(cli, ["bundle", str(proj), "--vendor"])
    said = " ".join(r.output.split())
    assert "works offline" not in said and HINT not in said
    assert "no route to the CDN" in said or "could not" in said.lower(), said
    assert bundle_story(proj, vendor=True).remote                # the result still tells the truth


def test_draft_with_vendor_gets_no_such_line(tmp_path, monkeypatch, cdn):
    monkeypatch.chdir(tmp_path)
    pd.DataFrame({"year": list(range(2015, 2025)), "sales": [3, 4, 4, 5, 7, 6, 8, 9, 11, 12]}
                 ).to_csv("s.csv", index=False)
    r = CliRunner().invoke(cli, ["draft", "s.csv", "--vendor", "--no-vet"])
    assert r.exit_code == 0, r.output
    assert HINT not in " ".join(r.output.split())


def test_only_scripts_the_page_really_loads_are_counted():
    hosts = bundle_mod._remote_script_hosts
    assert hosts('<script src="https://cdn.jsdelivr.net/npm/d3@7"></script>') == ["cdn.jsdelivr.net"]
    assert hosts('<script type="module">import V from "https://cdn.jsdelivr.net/npm/vizzu@0.18/dist/vizzu.min.js";</script>'
                 ) == ["cdn.jsdelivr.net"]
    # A URL in the story's data, in a link, or in the text of an inlined library is not a load.
    assert hosts('<script type="application/json" id="story-data">{"src": "https://example.org/a.js"}</script>') == []
    assert hosts('<a href="https://example.org/">x</a><link href="https://fonts.googleapis.com/css2" rel="stylesheet">') == []
    assert hosts('<script>/* d3 */ var u = "https://d3js.org"; s.src="https://x.test/a.js";</script>') == []
    assert hosts('<script>import("https://x.test/a.js")</script>') == []
    # An inlined library keeps a note of where it came from; that is not a load either.
    assert hosts('<script data-vendored="https://cdn.jsdelivr.net/npm/d3@7">/* d3 */</script>') == []
    assert hosts('<script data-src="https://x.test/a.js">/* inlined */</script>') == []
    assert hosts('<script defer src="https://unpkg.com/scrollama"></script>') == ["unpkg.com"]
    assert hosts("") == []
