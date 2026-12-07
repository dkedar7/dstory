"""Sweep 2026-12-07.

#64: slope and bump charts shortened a label that fit ("Renewabl…"); vet
     now notes a label shortened although its full text fits.
#65: style="percent" writes "increased by N%" in the multiple windows too.
"""
from __future__ import annotations

import pytest

from dstory.prep import (compute_claim, compute_pct_change, compute_ratio, derive_claim_text,
                         fmt_pct)
from dstory.vet import check_data_fidelity


# ---------- #65 ----------

@pytest.mark.parametrize("v,want", [
    (2.0, "increased by 100.0%"), (2.9, "increased by 190.0%"), (3.0, "increased by 200.0%"),
    (5.0, "increased by 400.0%"), (12.0, "increased by 1100.0%"), (0.5, "decreased by 50.0%"),
    (1.0, "increased by 0.0%"),
])
def test_percent_style_holds_inside_the_multiple_windows(v, want):
    assert derive_claim_text(v, kind="ratio", style="percent") == want
    assert derive_claim_text((v - 1) * 100, kind="pct", style="percent") == want


def test_the_issue_repro():
    assert derive_claim_text(190.0, kind="pct", style="percent") == "increased by 190.0%"
    # An untagged float in a ratio window is read as a ratio, as "auto" reads it.
    assert derive_claim_text(2.0, style="percent") == "increased by 100.0%"
    assert derive_claim_text(2.0) == "doubled"
    claim = compute_claim(id="c", text_template="Signups {phrase}",
                          value=compute_ratio(2000, 1000), style="percent")
    assert claim["text"] == "Signups increased by 100.0%"


def test_auto_style_is_unchanged():
    assert derive_claim_text(2.9, kind="ratio") == "tripled"
    assert derive_claim_text(5.0, kind="ratio") == "quintupled"
    assert derive_claim_text(12.0, kind="ratio") == "rose 12-fold"


@pytest.mark.parametrize("after", [150, 200, 290, 300, 500, 1200, 40, 100])
@pytest.mark.parametrize("compute", [compute_ratio, compute_pct_change])
def test_every_percent_phrase_passes_vet(compute, after):
    claim = compute_claim(id="c", text_template="Sales {phrase}",
                          value=compute(after=after, before=100), style="percent")
    assert "%" in claim["text"]
    assert check_data_fidelity("", {"claims": [claim]}).passed, claim


def test_fmt_pct_docstring_matches_behaviour():
    assert fmt_pct(7.26) == "7.3%"
    assert fmt_pct(7.25) == "7.2%"          # half to even, as documented


# ---------- #64: the vet note ----------

PAGE = """<!doctype html><html><body>
<div data-mount="old"><svg viewBox="0 0 720 360" width="720" height="360">
  <text x="100" y="100" text-anchor="end" font-size="11">Renewabl…  14<title>Renewables  14</title></text>
  <text x="100" y="200" text-anchor="end" font-size="11">Coal  40</text>
</svg></div>
<div data-mount="needed"><svg viewBox="0 0 200 100" width="200" height="100">
  <text x="60" y="50" text-anchor="end" font-size="11">Utility…<title>Utility-scale solar photovoltaics</title></text>
</svg></div>
</body></html>"""


def test_vet_notes_a_label_shortened_although_it_fits():
    pytest.importorskip("playwright.sync_api")
    from dstory.vet import SHORTENED_AUDIT_JS, browser_available
    ok, why = browser_available()
    if not ok:
        pytest.skip(why)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 900, "height": 900})
        page.set_content(PAGE)
        found = page.evaluate(SHORTENED_AUDIT_JS)
        b.close()
    # The full "Renewables  14" fits; the 33-character name does not.
    assert found == [["old", "Renewabl…  14", "Renewables  14"]], found
