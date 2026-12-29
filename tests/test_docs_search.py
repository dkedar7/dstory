"""What a search engine reads on the docs site: docs/sitemap.xml and each page's head.

Each builder writes its page's title, description, canonical address and share
tags. A new folder under docs/ needs the same tags and a line in the sitemap.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

DOCS = Path(__file__).resolve().parent.parent / "docs"
SITE = "https://dkedar7.github.io/dstory/"

# Stories, not pages of the site: dstory writes their heads. The demo is also
# left out of the sitemap until it is rebuilt (#94).
STORIES = {"morphs", "demo"}
NOT_LISTED = {"demo"}


def head(page: Path) -> str:
    text = page.read_text(encoding="utf-8")
    return text[:text.index("</head>")]


def folders() -> list[str]:
    return sorted(p.parent.relative_to(DOCS).as_posix() for p in DOCS.glob("**/index.html"))


def address(folder: str) -> str:
    return SITE if folder == "." else f"{SITE}{folder}/"


@pytest.mark.parametrize("folder", [f for f in folders() if f not in STORIES])
def test_every_page_says_what_it_is(folder):
    text = head(DOCS / folder / "index.html")
    assert f'<link rel="canonical" href="{address(folder)}">' in text
    for tag in ('name="description"', 'property="og:title"', 'property="og:description"',
                'property="og:image"'):
        assert len(re.findall(f'<meta {tag} content="[^"]+">', text)) == 1, tag


def test_no_two_pages_share_a_title_or_a_description():
    pages = [head(DOCS / f / "index.html") for f in folders() if f not in STORIES]
    for pattern in ("<title>(.*?)</title>", '<meta name="description" content="(.*?)">'):
        found = [re.search(pattern, text).group(1) for text in pages]
        assert len(set(found)) == len(found), pattern


def test_the_sitemap_lists_every_page():
    listed = re.findall("<loc>(.*?)</loc>", (DOCS / "sitemap.xml").read_text(encoding="utf-8"))
    want = {address(f) for f in folders() if f not in NOT_LISTED}
    assert set(listed) == want, "add or remove the line in docs/sitemap.xml"
    assert len(listed) == len(want)


def test_the_share_picture_is_on_the_site():
    picture = re.search('og:image" content="(.*?)"', head(DOCS / "index.html")).group(1)
    assert (DOCS / picture.removeprefix(SITE)).is_file()
