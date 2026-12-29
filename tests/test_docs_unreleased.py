"""#32: docs that run ahead of the PyPI release must say so."""
from __future__ import annotations


def test_docs_say_mcp_is_unreleased_until_it_ships():
    """#32: the README and docs site describe `dstory mcp` before PyPI has it.
    The "Coming in 0.14" note must stay until 0.14, and go when 0.14 ships."""
    from pathlib import Path

    import dstory

    root = Path(__file__).resolve().parents[1]
    released = tuple(int(x) for x in dstory.__version__.split(".")[:2]) >= (0, 14)
    for name in ("README.md", "docs/index.html"):
        text = (root / name).read_text(encoding="utf-8")
        assert "dstory mcp" in text
        has_note = "Coming in 0.14" in text
        assert has_note is not released, (
            f"{name}: remove the 'Coming in 0.14' note now that 0.14 is out" if released
            else f"{name}: documents `dstory mcp` without saying it is not on PyPI yet")


def test_the_readme_says_when_a_gallery_page_is_not_on_the_site_yet():
    """The docs site deploys from the newest release tag, so a gallery page
    merged to main is not on the site until the next release. While its
    CHANGELOG entry is still under [Unreleased] the README must say so next
    to the link, and the note must go in the release commit that dates it."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    unreleased = changelog.split("## [Unreleased]", 1)[1].split("\n## [", 1)[0]
    # Read as a reader does: a note may be wrapped over two lines.
    readme = " ".join((root / "README.md").read_text(encoding="utf-8").split())
    for page in ("stories", "figures", "compare", "agent", "markdown", "focus"):
        url = f"dkedar7.github.io/dstory/{page}/"
        assert url in readme
        waiting = url in unreleased
        # The note belongs to the link it follows: what comes after the link,
        # up to the next one.
        notes = ["from the next release" in readme[at + len(url):at + len(url) + 400].split("](")[0]
                 for at in range(len(readme)) if readme.startswith(url, at)]
        assert all(notes) if waiting else not any(notes), (
            f"README: say that {url} is on the site from the next release, right after "
            "each link to it" if waiting
            else f"README: {url} is released; remove the 'from the next release' notes")


def test_docs_say_markdown_authoring_is_unreleased_until_it_ships():
    """#78, milestone 1: the README and the docs home describe `dstory build
    story.md` while it is on main and not on PyPI. Each section must carry a
    "coming in 0.18" note until 0.18, and lose it in the release commit. With
    0.18 the README also stops listing "the story is a Markdown document"
    among the things only Closeread does."""
    from pathlib import Path

    import dstory

    root = Path(__file__).resolve().parents[1]
    released = tuple(int(x) for x in dstory.__version__.split(".")[:2]) >= (0, 18)
    readme = (root / "README.md").read_text(encoding="utf-8")
    # The section holds a story whose scenes start with "## ", so it ends at
    # the next section by name.
    assert "\n## The cookbook" in readme.split("## Write the story in Markdown", 1)[1]
    section = readme.split("## Write the story in Markdown", 1)[1].split("\n## The cookbook", 1)[0]
    home = (root / "docs" / "index.html").read_text(encoding="utf-8")
    part = home.split('<h2 id="markdown">', 1)[1].split("<h2 ", 1)[0]
    for name, text in (("README.md", section), ("docs/index.html", part)):
        for word in ("dstory build story.md", "{=value(", "::: chart", "--markdown"):
            assert word in text, f"{name}: {word} is not documented"
        has_note = "coming in 0.18" in text.lower()
        assert has_note is not released, (
            f"{name}: remove the 'coming in 0.18' note now that 0.18 is out" if released
            else f"{name}: documents Markdown authoring without saying it is not on PyPI yet")
    only_closeread = "the story is a Markdown document" in " ".join(readme.split())
    assert only_closeread is not released, (
        "README, 'Side by side with Closeread': with 0.18 a dstory story can be a Markdown "
        "document too; rebuild docs/compare and update the sentence" if released
        else "README: the Closeread comparison describes the released version; leave it")


def test_docs_say_receipts_are_unreleased_until_they_ship():
    """#76: the README and the docs home describe receipts while they are on
    main and not on PyPI. The "Coming in 0.17" notes must stay until 0.17,
    and go in the release commit."""
    from pathlib import Path

    import dstory

    root = Path(__file__).resolve().parents[1]
    released = tuple(int(x) for x in dstory.__version__.split(".")[:2]) >= (0, 17)
    for name in ("README.md", "docs/index.html"):
        text = (root / name).read_text(encoding="utf-8").lower()
        assert "receipts" in text
        has_note = "coming in 0.17" in text
        assert has_note is not released, (
            f"{name}: remove the 'Coming in 0.17' notes now that 0.17 is out" if released
            else f"{name}: documents receipts without saying they are not on PyPI yet")


def test_docs_say_offline_vizzu_is_unreleased_until_it_ships():
    """#30: the README and the docs home say `--vendor` inlines Vizzu while
    that is on main and not on PyPI. Each must carry a "Coming in 0.17" note
    in its section until 0.17, and lose it in the release commit."""
    from pathlib import Path

    import dstory

    root = Path(__file__).resolve().parents[1]
    released = tuple(int(x) for x in dstory.__version__.split(".")[:2]) >= (0, 17)
    readme = (root / "README.md").read_text(encoding="utf-8")
    section = readme.split("## Works with no network: `--vendor`", 1)[1].split("\n## ", 1)[0]
    home = (root / "docs" / "index.html").read_text(encoding="utf-8")
    part = home.split('<h2 id="vendor">', 1)[1].split("<h2 ", 1)[0]
    for name, text in (("README.md", section), ("docs/index.html", part)):
        assert "WebAssembly" in text
        has_note = "coming in 0.17" in text.lower()
        assert has_note is not released, (
            f"{name}: remove the 'Coming in 0.17' note now that 0.17 is out" if released
            else f"{name}: says --vendor inlines Vizzu without saying that is not on PyPI yet")
    # The draft section's own note about the opener goes at the same time.
    assert ("coming\nin 0.17; until then an offline build" in readme) is not released


def test_docs_say_figures_are_unreleased_until_they_ship():
    """#77: the README and the docs home describe figure scenes while they
    are on main and not on PyPI. Each must carry a "Coming in 0.17" note in
    its figure section until 0.17, and lose it in the release commit."""
    from pathlib import Path

    import dstory

    root = Path(__file__).resolve().parents[1]
    released = tuple(int(x) for x in dstory.__version__.split(".")[:2]) >= (0, 17)
    readme = (root / "README.md").read_text(encoding="utf-8")
    section = readme.split("## Bring your own figure", 1)[1].split("\n## ", 1)[0]
    home = (root / "docs" / "index.html").read_text(encoding="utf-8")
    part = home.split('<h2 id="figure">', 1)[1].split("<h2 ", 1)[0]
    for name, text in (("README.md", section), ("docs/index.html", part)):
        assert '"figure": fig' in text
        has_note = "coming in 0.17" in text.lower()
        assert has_note is not released, (
            f"{name}: remove the 'Coming in 0.17' note now that 0.17 is out" if released
            else f"{name}: documents figure scenes without saying they are not on PyPI yet")


def test_docs_say_the_authoring_tools_are_unreleased_until_they_ship():
    """#21, milestone 2: the README and the docs home describe `add_scene`,
    `set_claim` and the other authoring tools while they are on main and not
    on PyPI. Each must carry a "coming in 0.17" note in its MCP section until
    0.17, and lose it in the release commit."""
    from pathlib import Path

    import dstory

    root = Path(__file__).resolve().parents[1]
    released = tuple(int(x) for x in dstory.__version__.split(".")[:2]) >= (0, 17)
    readme = (root / "README.md").read_text(encoding="utf-8")
    section = readme.split("## From an AI assistant: `dstory mcp`", 1)[1].split("\n## ", 1)[0]
    home = (root / "docs" / "index.html").read_text(encoding="utf-8")
    part = home.split('<h2 id="agents">', 1)[1].split("<h2 ", 1)[0]
    for name, text in (("README.md", section), ("docs/index.html", part)):
        for tool in ("get_story", "add_scene", "update_scene", "remove_scene", "set_claim",
                     "set_meta"):
            assert tool in text, f"{name}: {tool} is not documented"
        has_note = "coming in 0.17" in text.lower()
        assert has_note is not released, (
            f"{name}: remove the 'coming in 0.17' note now that 0.17 is out" if released
            else f"{name}: documents the authoring tools without saying they are not on PyPI yet")


def test_docs_say_focus_scenes_are_unreleased_until_they_ship():
    """#79, milestone 1: the README and the docs home describe focus scenes
    while they are on main and not on PyPI. Each section carries a "coming in
    0.18" note until 0.18, and loses it in the release commit. With 0.18 the
    README stops listing focus effects among the things only Closeread has,
    and the comparison page is measured again."""
    from pathlib import Path

    import dstory

    root = Path(__file__).resolve().parents[1]
    released = tuple(int(x) for x in dstory.__version__.split(".")[:2]) >= (0, 18)
    readme = (root / "README.md").read_text(encoding="utf-8")
    section = readme.split("## Focus scenes: a camera over a picture", 1)[1].split("\n## ", 1)[0]
    home = (root / "docs" / "index.html").read_text(encoding="utf-8")
    part = home.split('<h2 id="focus">', 1)[1].split("<h2 ", 1)[0]
    for name, text in (("README.md", section), ("docs/index.html", part)):
        for word in ('"kind"', "zoom_to", "pan_to", "highlight", "scale", "--kind focus"):
            assert word.strip('"') in text, f"{name}: {word} is not documented"
        has_note = "coming in 0.18" in text.lower()
        assert has_note is not released, (
            f"{name}: remove the 'coming in 0.18' note now that 0.18 is out" if released
            else f"{name}: documents focus scenes without saying they are not on PyPI yet")
    only_closeread = "there are focus effects" in " ".join(readme.split())
    assert only_closeread is not released, (
        "README, 'Side by side with Closeread': with 0.18 dstory has focus scenes too; rebuild "
        "docs/compare and update the sentence" if released
        else "README: the Closeread comparison describes the released version; leave it")


def test_docs_say_receipts_for_unbacked_numbers_are_unreleased_until_they_ship():
    """#76, milestone 3: a receipt for every number no claim backs ("In the
    data", "Not checked against the data"). The README and the docs home say
    "coming in 0.19" until 0.19, and lose it in the release commit."""
    from pathlib import Path

    import dstory

    root = Path(__file__).resolve().parents[1]
    released = tuple(int(x) for x in dstory.__version__.split(".")[:2]) >= (0, 19)
    readme = (root / "README.md").read_text(encoding="utf-8")
    section = readme.split("### Receipts: click a number", 1)[1].split("\n## ", 1)[0]
    home = (root / "docs" / "index.html").read_text(encoding="utf-8")
    part = home.split('<h3 id="receipts">', 1)[1].split("<h3 ", 1)[0]
    for name, text in (("README.md", section), ("docs/index.html", part)):
        flat = " ".join(text.split())
        assert "Not checked against the data" in flat, f"{name}: milestone 3 is not documented"
        has_note = "coming in 0.19" in flat.lower()
        assert has_note is not released, (
            f"{name}: remove the 'coming in 0.19' note now that 0.19 is out" if released
            else f"{name}: documents receipts for unbacked numbers without saying they are "
                 "not on PyPI yet")
