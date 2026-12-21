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
    readme = (root / "README.md").read_text(encoding="utf-8")
    for page in ("stories", "figures", "compare", "agent"):
        url = f"dkedar7.github.io/dstory/{page}/"
        assert url in readme
        waiting = url in unreleased
        # Read as a reader does: the note may be wrapped over two lines.
        has_note = "from the next release" in " ".join(readme.split())
        assert has_note is waiting, (
            f"README: say that {url} is on the site from the next release" if waiting
            else f"README: {url} is released; remove the 'from the next release' notes")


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
