"""Every page under docs/ shows what this version of dstory writes (#74, milestone 4).

The docs site is the evidence for dstory, so a bundled story there must carry
this version's runtime (story.js, story.css) and, for each scene a cookbook
recipe draws, this version's recipe. Each folder's own test checks what the
page says (its data, its claims, its verdicts); this one checks that nothing
it runs is out of date. On Dec 24 it found 13 pages that were: six of the
nine live stories still ran the runtime of an earlier release.

When it fails, run `python scripts/rebuild_docs.py` (it rebuilds the folders
with a stale page), or the command it names for each page.
"""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("rebuild_docs", ROOT / "scripts" / "rebuild_docs.py")
rebuild_docs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rebuild_docs)


def test_every_bundled_story_in_docs_is_current():
    stale = rebuild_docs.stale_pages()
    assert not stale, "stale pages under docs/:\n" + "\n".join(
        f"  docs/{rel}: {'; '.join(why)} -> {rebuild_docs.command_for(rel)}"
        for rel, why in stale.items())


def test_the_check_sees_every_story_folder():
    # A folder of stories with no builder would be checked but could not be
    # rebuilt by the script: every one has a builder or a pinned reason.
    folders = {p.relative_to(rebuild_docs.DOCS).parts[0] for p in rebuild_docs.story_pages()}
    pinned = {rel.split("/", 1)[0] for rel in rebuild_docs.PINNED}
    assert folders - pinned <= set(rebuild_docs.BUILDERS), folders
    assert {"stories", "gallery", "drafted", "figures", "focus"} <= folders


def test_pinned_pages_name_an_open_reason():
    for rel, why in rebuild_docs.PINNED.items():
        assert (rebuild_docs.DOCS / rel).exists(), rel
        assert why.startswith("#"), (rel, why)


def test_an_older_runtime_or_recipe_is_found(tmp_path):
    from dstory import build, recipe_js
    story = {"meta": {"title": "T", "sources": ["x"]},
             "datasets": {"d": [{"label": "A", "value": 1}, {"label": "B", "value": 2}]},
             "scenes": [{"id": "a", "kind": "simple", "dataset": "d", "headline": "A", "alt": "A."}]}
    html = build(story, tmp_path / "p", scenes={"a": recipe_js("waffle", "a")}, vet=False).html
    assert rebuild_docs.why_stale(html) == []
    text = html.read_text(encoding="utf-8")
    old = tmp_path / "old.html"
    old.write_text(text.replace("Only the cells", "Only cells"), encoding="utf-8")
    assert rebuild_docs.why_stale(old) == ["an older waffle recipe"]
    runtime = rebuild_docs._runtime()
    js_line = next(line for line in runtime["story.js"].splitlines() if len(line) > 40)
    old.write_text(text.replace(js_line, js_line + " "), encoding="utf-8")
    assert rebuild_docs.why_stale(old) == ["an older story.js"]


@pytest.mark.parametrize("rel,cmd", [
    ("stories/solar-got-cheap.html", "python scripts/build_stories.py --only solar-got-cheap"),
    ("drafted/metros.html", "python scripts/build_draft_example.py"),
    ("compare/dstory/britain-quit-coal.html", "python scripts/build_compare.py --stage dstory"),
])
def test_each_stale_page_names_its_rebuild(rel, cmd):
    assert rebuild_docs.command_for(rel) == cmd


def test_the_docs_home_counts_the_live_stories():
    """The home page said "8 live stories" for a week after the ninth was
    added. Every count of them there must match the stories page."""
    import json
    import re
    n = len(json.loads((ROOT / "docs" / "stories" / "results.json").read_text(encoding="utf-8"))["stories"])
    home = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    counts = re.findall(r'href="stories/index.html">(\d+) (?:live )?stories', home)
    assert counts and all(int(c) == n for c in counts), (n, counts)
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    words = {7: "seven", 8: "eight", 9: "nine", 10: "ten", 11: "eleven", 12: "twelve"}
    said = [w for w in re.findall(r"\b(\w+) (?:live )?stories on public data", readme)
            if w.isdigit() or w.lower() in words.values()]
    assert said and all(w in (words.get(n), str(n)) for w in said), (n, said)
