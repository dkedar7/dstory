"""Browser regression for the line-reveal recipe's signed y domain."""
from __future__ import annotations

import re

import pytest

from dstory import build, recipe_js
from dstory.vet import browser_available


@pytest.mark.parametrize("values", [(120, -40, -90, -60), (-5, -1, -3), (2, 3, 6), (0, 0, 0)])
def test_line_reveal_fits_y_values(tmp_path, values):
    playwright = pytest.importorskip("playwright.sync_api")
    available, reason = browser_available()
    if not available:
        pytest.skip(reason)
    rows = [
        {"date": f"2024-0{i}-01", "value": value}
        for i, value in enumerate(values, start=1)
    ]
    story = {
        "meta": {"title": "Signed trend", "published": "2026-12-02",
                 "sources": [{"name": "Synthetic data"}]},
        "scenes": [{"id": "trend", "kind": "simple", "dataset": "series",
                    "headline": "Trend", "alt": "A line chart.", "source_line": "Synthetic data"}],
        "datasets": {"series": rows},
    }
    html = build(story, tmp_path / "trend", scenes={"trend": recipe_js("line-reveal", "trend")},
                 vendor=True, check_claims=False, vet=False).html
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(reduced_motion="reduce")
        page.goto(html.as_uri(), wait_until="load")
        label = page.locator("#trend svg text.annotation--strong").first
        end_y = float(label.get_attribute("y"))
        bounds = page.locator("#trend svg path[stroke-width='2.5']").evaluate(
            "(path) => { const b = path.getBBox(); return [b.y, b.y + b.height]; }"
        )
        assert 0 <= bounds[0] <= bounds[1] <= 340
        # The line's first point and direct label use the same scale.
        path = page.locator("#trend svg path[stroke-width='2.5']").get_attribute("d")
        start_y = float(re.match(r"M[\d.]+,(-?[\d.]+)", path)[1])
        assert 0 <= start_y <= 340
        assert 0 <= end_y <= 340
        if values[0] != values[-1]:
            assert (start_y < end_y) == (values[0] > values[-1])
        zero = page.locator("#trend svg line.line-reveal-zero")
        assert zero.count() == int(min(values) < 0 < max(values))
        if zero.count():
            assert start_y < float(zero.get_attribute("y1")) < end_y
        browser.close()
