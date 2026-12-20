"""#90: chart labels faded with opacity, and a vetter that read them as opaque.

With a highlight set, four recipes drew the labels of the other series at
reduced opacity: slope-chart at 55%, range-dots at 45% on the row and 45%
again on the value, bump-chart at 60%, dot-timeline at 75%. As a reader sees
them that is 1.3:1 to 3.9:1 (and 4.0:1 in three themes for the timeline),
where small text needs 4.5:1. Six of the nine gallery stories carried it.

The vetter passed every one: its chart contrast check skipped a mark under
half opacity and read the others by colour, as if they were opaque.

Now the recipes mute lines and dots only, and the vetter blends a label with
the background by its effective opacity before it measures it.
"""
from __future__ import annotations

import importlib
from pathlib import Path

import pytest

from dstory import build, recipe_js
from dstory.cookbook import RECIPE_DEMOS

vet_mod = importlib.import_module("dstory.vet")

# What each recipe did up to 0.16.1, put back into today's copy. One line
# each, so the files' line endings do not matter.
OLD = {
    "slope-chart": [
        ('.attr("font-weight", d => highlight.size && lit(d) ? 600 : 400)',
         '.attr("opacity", emphasis)'),
        ('.transition().delay(REDUCE ? 0 : 750).duration(300).attr("opacity", 1);',
         '.transition().delay(REDUCE ? 0 : 750).duration(300).attr("opacity", emphasis);'),
    ],
    "range-dots": [
        ('const marks = row.append("g").attr("class", "row__marks")',
         'row.attr("opacity", d => lit(d) ? 1 : 0.45); '
         'const marks = row.append("g").attr("class", "row__marks")'),
    ],
    "bump-chart": [
        ('.attr("font-weight", emphasized(name) ? 600 : 400)',
         '.attr("font-weight", emphasized(name) ? 600 : 400)'
         '.attr("opacity", emphasized(name) ? 1 : 0.6)'),
    ],
    "dot-timeline": [
        ('.attr("opacity", 1);', '.attr("opacity", d => d && isHero(d) ? 1 : 0.75);'),
    ],
}


def old_recipe(name: str, sid: str = "s") -> str:
    js = recipe_js(name, sid)
    for new, old in OLD[name]:
        assert new in js, (name, new)
        js = js.replace(new, old)
    return js


def _demo(tmp_path, name, js, theme="warm-print"):
    demo = RECIPE_DEMOS[name]
    story = {"meta": {"title": name, "theme": theme, "published": "2026-12-20",
                      "sources": [{"name": "Demo data"}]},
             "scenes": [{"id": "s", "dataset": "d", **demo["scene"]}],
             "datasets": {"d": demo["dataset"]}}
    r = build(story, tmp_path / "p", scenes={"s": js}, vendor=True, check_claims=False, vet=False)
    return r.html, tmp_path / "p" / "data.json"


def _said(report):
    issues = [i for d in report.dimensions for i in d.issues]
    notes = [n for d in report.dimensions for n in d.notes]
    return issues, notes


# ------------------------------------------------------------ the message

def test_a_faded_label_fails_only_in_a_recipe_scene_and_only_under_3_to_1():
    hint = vet_mod.recopy_hint("s", "slope-chart")
    msg, fails = vet_mod.dimmed_label_message("s", "Gas  39.3", 2.8, 0.55, False, 6, hint)
    assert fails
    assert 'the chart label "Gas  39.3" is drawn at 55% opacity' in msg
    assert "a reader sees it at 2.80:1" in msg and "5 more labels in this chart like it" in msg
    assert "text this size needs 4.5:1" in msg
    assert "--from slope-chart --force" in msg and "0.17.0" in msg
    # Between 3:1 and 4.5:1 it is a note, as it is for a label that is opaque.
    msg, fails = vet_mod.dimmed_label_message("s", "1. Java", 3.89, 0.6, False, 2, hint)
    assert not fails and "1 more label in this chart like it" in msg
    # A scene written by hand may fade a label on purpose: always a note.
    msg, fails = vet_mod.dimmed_label_message("s", "Step two", 1.4, 0.2, False, 1, None)
    assert not fails and "more label" not in msg and "--force" not in msg
    assert "draw it at full opacity in a quieter colour" in msg
    # Large text needs 3:1.
    msg, _ = vet_mod.dimmed_label_message("s", "Big", 2.1, 0.3, True, 1, None)
    assert "text this size needs 3:1" in msg


# ------------------------------------------------------------ in a browser

@pytest.fixture(scope="module")
def browser():
    pytest.importorskip("playwright.sync_api")
    ok, why = vet_mod.browser_available()
    if not ok:
        pytest.skip(why)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def _audit(browser, html, before=None):
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.goto(html.as_uri(), wait_until="load")
    page.wait_for_selector("[data-mount='s'] svg text", state="attached", timeout=15000)
    page.wait_for_timeout(1800)
    if before:
        page.evaluate(before)
    out = page.evaluate(vet_mod.SVG_DIMMED_AUDIT_JS)
    page.close()
    return out


@pytest.mark.parametrize("name,opacity", [("slope-chart", 55), ("range-dots", 45)])
def test_vet_fails_an_old_copy_of_a_recipe_that_fades_its_labels(tmp_path, browser, name, opacity):
    html, data = _demo(tmp_path, name, old_recipe(name))
    found = _audit(browser, html)
    assert len(found) == 1 and found[0][0] == "s", found
    assert found[0][2] < 3.0 and round(found[0][3] * 100) == opacity, found
    issues, _ = _said(vet_mod.vet(html, data=data))
    hit = [i for i in issues if "% opacity" in i]
    assert len(hit) == 1, issues
    assert f"is drawn at {opacity}% opacity" in hit[0]
    assert f"--from {name} --force" in hit[0] and "0.17.0" in hit[0]


# bump-chart at 60% in brutalist is 3.9:1 and dot-timeline at 75% in
# playful-pastel is 4.0:1: short of 4.5:1, but not unreadable.
@pytest.mark.parametrize("name,theme,opacity", [("bump-chart", "brutalist", 60),
                                                ("dot-timeline", "playful-pastel", 75)])
def test_an_old_copy_that_stays_above_3_to_1_is_noted_with_the_way_out(tmp_path, browser, name,
                                                                       theme, opacity):
    html, data = _demo(tmp_path, name, old_recipe(name), theme=theme)
    issues, notes = _said(vet_mod.vet(html, data=data))
    assert not [i for i in issues if "% opacity" in i], issues
    hit = [n for n in notes if "% opacity" in n]
    assert len(hit) == 1 and f"is drawn at {opacity}% opacity" in hit[0], notes
    assert f"--from {name} --force" in hit[0]


@pytest.mark.parametrize("name", sorted(OLD))
def test_vet_says_nothing_about_the_recipes_as_shipped(tmp_path, browser, name):
    # playful-pastel is the theme with the least room: its --ink-soft and
    # accent are the closest to 4.5:1 of the eight.
    html, data = _demo(tmp_path, name, recipe_js(name, "s"), theme="playful-pastel")
    assert _audit(browser, html) == []
    issues, notes = _said(vet_mod.vet(html, data=data))
    assert not [m for m in issues + notes if "% opacity" in m], issues + notes


BY_HAND = """window.STORY.register("s", (mount) => {
  mount.innerHTML = `<svg viewBox="0 0 600 200" style="width:100%;height:auto;display:block">
    <rect x="20" y="20" width="200" height="40" fill="#222"/>
    <text id="onbar" x="30" y="45" fill="#fff" opacity="0.8" font-size="12">On a bar</text>
    <text id="faded" x="20" y="100" fill="#111" opacity="0.3" font-size="12">Faded</text>
    <g opacity="0.5"><text id="nested" x="20" y="130" fill="#111" opacity="0.5"
      font-size="12">Short…<title>The whole name</title></text></g>
    <text id="big" x="20" y="180" fill="#111" opacity="0.5" font-size="28">Big</text>
    <text id="plain" x="300" y="100" fill="#111" font-size="12">Plain</text>
    <text id="hidden" x="300" y="130" fill="#111" opacity="0" font-size="12">Not yet</text>
  </svg>`;
  return null;
});"""


@pytest.fixture(scope="module")
def by_hand(tmp_path_factory):
    d = tmp_path_factory.mktemp("by-hand")
    story = {"meta": {"title": "By hand", "theme": "minimal-light", "published": "2026-12-20",
                      "sources": [{"name": "Demo data"}]},
             "scenes": [{"id": "s", "kind": "simple", "dataset": "d", "headline": "Drawn by hand",
                         "alt": "A drawing.", "source_line": "Demo data"}],
             "datasets": {"d": [{"a": 1}]}}
    r = build(story, d / "p", scenes={"s": BY_HAND}, vendor=True, check_claims=False, vet=False)
    return r.html, d / "p" / "data.json"


def test_the_audit_counts_what_opacity_did_and_nothing_else(browser, by_hand):
    found = _audit(browser, by_hand[0])
    assert len(found) == 1, found
    sid, label, ratio, opacity, large, count = found[0]
    # The worst of the two: 0.5 inside a group at 0.5. Its <title> is not part of the label.
    assert (sid, label, large, count) == ("s", "Short…", False, 2), found
    assert abs(opacity - 0.25) < 0.01 and ratio < 2.0, found
    # Left alone: white text on a dark bar (its colour does not pass against
    # the chart background to begin with, so opacity is not what is wrong),
    # large text still over 3:1, a label at full opacity, one not shown yet.


def test_a_label_on_its_way_in_is_read_where_it_ends(browser, by_hand):
    # Both faded labels start a 2 s fade to full opacity just before the
    # audit: it waits for them, and then there is nothing to report.
    fade = """() => { for (const id of ['faded', 'nested']) {
        const t = document.getElementById(id);
        t.style.transition = 'opacity 2s linear'; t.style.opacity = 1; }
      document.getElementById('nested').parentNode.setAttribute('opacity', 1);
      return new Promise(done => setTimeout(done, 300)); }"""
    assert _audit(browser, by_hand[0], before=fade) == []
    # One that starts later and ends faded is waited for too, and reported.
    late = """() => { const t = document.getElementById('plain');
      t.style.transition = 'opacity 1s linear 0.2s'; t.style.opacity = 0.2; }"""
    found = _audit(browser, by_hand[0], before=late)
    assert len(found) == 1 and found[0][5] == 3, found
    assert found[0][1] == "Plain" and abs(found[0][3] - 0.2) < 0.01, found


def test_a_label_that_never_holds_still_is_left_out(browser, by_hand):
    pulse = """() => { document.getElementById('nested').animate(
        [{ opacity: 0.2 }, { opacity: 0.9 }],
        { duration: 700, iterations: Infinity, direction: 'alternate' }); }"""
    found = _audit(browser, by_hand[0], before=pulse)
    assert len(found) == 1 and found[0][1] == "Faded" and found[0][5] == 1, found


def test_a_scene_written_by_hand_gets_a_note_not_a_failure(browser, by_hand):
    issues, notes = _said(vet_mod.vet(by_hand[0], data=by_hand[1]))
    assert not [i for i in issues if "% opacity" in i], issues
    hit = [n for n in notes if "% opacity" in n]
    assert len(hit) == 1, notes
    assert 'the chart label "Short…" is drawn at 25% opacity' in hit[0]
    assert "1 more label in this chart like it" in hit[0]
    assert "--force" not in hit[0]


# ---------- #93: "fits" means with the gap the recipes keep ----------

GAP_PAGE = """<!doctype html><html><body>
<div data-mount="tight"><svg viewBox="0 0 400 100" width="400" height="100">
  <text class="a" x="10" y="50" font-size="11">Germa…<title>Germany</title></text>
  <text class="b" y="50" font-size="11">Brazil</text>
</svg></div>
<div data-mount="roomy"><svg viewBox="0 0 400 100" width="400" height="100">
  <text class="a" x="10" y="50" font-size="11">Germa…<title>Germany</title></text>
  <text class="b" y="50" font-size="11">Brazil</text>
</svg></div>
<div data-mount="other-row"><svg viewBox="0 0 400 100" width="400" height="100">
  <text class="a" x="10" y="50" font-size="11">Germa…<title>Germany</title></text>
  <text class="b" x="12" y="80" font-size="11">Brazil</text>
</svg></div>
<div data-mount="both-cut"><svg viewBox="0 0 400 100" width="400" height="100">
  <text class="a" x="10" y="50" font-size="11">Germa…<title>Germany</title></text>
  <text class="b" y="50" font-size="11" text-anchor="middle">Br…<title>Brazil</title></text>
</svg></div>
<div data-mount="edge"><svg viewBox="0 0 400 100" width="400" height="100">
  <text class="a" y="50" font-size="11" text-anchor="end">Germa…<title>Germany</title></text>
</svg></div>
<script>
  const width = (svg, word) => {
    const probe = svg.querySelector(".a").cloneNode(false);
    probe.textContent = word;
    svg.appendChild(probe);
    const w = probe.getComputedTextLength();
    probe.remove();
    return w;
  };
  // Put "Brazil" a set distance past where the whole word "Germany" would end.
  for (const [id, gap] of [["tight", 5.6], ["roomy", 12]]) {
    const svg = document.querySelector(`[data-mount="${id}"] svg`);
    svg.querySelector(".b").setAttribute("x", 10 + width(svg, "Germany") + gap);
  }
  // Both cut: as drawn, "Br…" is well clear of a whole "Germany"; written
  // out, "Brazil" would start 5 px after it.
  {
    const svg = document.querySelector('[data-mount="both-cut"] svg');
    svg.querySelector(".b").setAttribute("x", 10 + width(svg, "Germany") + 5 + width(svg, "Brazil") / 2);
  }
  // Whole, the name would end 1 px inside the left edge of the drawing.
  {
    const svg = document.querySelector('[data-mount="edge"] svg');
    svg.querySelector(".a").setAttribute("x", 1 + width(svg, "Germany"));
  }
</script>
</body></html>"""


def test_a_name_fits_only_with_the_gap_the_recipes_keep(browser):
    """The recipes keep 6 px between two labels on a row. A name that would
    sit 5.6 px from the next one was cut on purpose; the vetter said it
    "fits" and told the author to copy the recipe again (#93)."""
    page = browser.new_page(viewport={"width": 900, "height": 900})
    page.set_content(GAP_PAGE)
    found = page.evaluate(vet_mod.SHORTENED_AUDIT_JS)
    page.close()
    # 12 px of room, or a label on another row: the name fits, and is reported.
    # Not reported: 5.6 px from the next label; a neighbour that is cut too
    # and would touch it written out; a name that would reach the edge.
    assert found == [["roomy", "Germa…", "Germany"], ["other-row", "Germa…", "Germany"]], found


# ---------- `dstory bundle` on a data.json edited by hand ----------

def _hand_edited(tmp_path, change):
    import json

    from click.testing import CliRunner

    from dstory.cli import cli

    pytest.importorskip("pandas")
    runner = CliRunner()
    tmp_path.mkdir(parents=True, exist_ok=True)
    project = tmp_path / "my-story"
    csv = Path(__file__).resolve().parents[1] / "docs" / "evidence" / "data" / "co2-per-person-2023.csv"
    res = runner.invoke(cli, ["draft", str(csv), "--out", str(project), "--no-browser"])
    assert res.exit_code == 0, res.output
    (project / "dist" / "story.html").unlink()      # the draft's own bundle
    path = project / "data.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    text = change(data) or json.dumps(data, indent=2)
    path.write_text(text, encoding="utf-8")
    res = runner.invoke(cli, ["bundle", str(project)])
    if res.exit_code and "problem" in res.output:
        # The path is printed whole, however long it is: not cut at column 80.
        assert f"{project / 'data.json'} has " in res.output, res.output
    return res.exit_code, " ".join(res.output.split()), data


@pytest.mark.parametrize("change,field,says", [
    (lambda d: d["scenes"][0].update(kind="sticky"), "scenes.{sid}.kind",
     "Input should be 'simple', 'scrolly', 'bleed', 'pinned', 'vizzu' or 'custom' (found 'sticky')"),
    (lambda d: d["meta"].__delitem__("title"), "meta.title", "Field required"),
    (lambda d: d["meta"].update(titel="x"), "meta.titel",
     "'titel' is not a field of meta. Did you mean 'title'?"),
    (lambda d: d["scenes"][0].update(steps="one"), "scenes.{sid}.steps",
     "Input should be a valid list (found 'one')"),
    (lambda d: d.update(scenes={"a": 1}), "scenes", "Input should be a valid list"),
    (lambda d: d.update(claims=[{"id": "c-one", "scene": d["scenes"][0]["id"], "text": "x",
                                 "value": "29x", "unit": "percent"}]),
     "claims.c-one.unit", "Input should be 'ratio', 'pct' or 'pp' (found 'percent')"),
])
def test_bundle_names_the_field_of_a_hand_edit_it_refuses(tmp_path, change, field, says):
    """The README sends every author to data.json. A mistake there got the
    validation library's own text: a scene by its position, Python type
    names and a link to the library's site."""
    code, out, data = _hand_edited(tmp_path, change)
    sid = data["scenes"][0]["id"] if isinstance(data["scenes"], list) else ""
    assert code == 1 and "Bundle failed" in out, out
    assert f"- {field.format(sid=sid)}: {says}" in out, out
    assert "data.json has " in out
    for noise in ("pydantic", "input_type", "validation error for Story", "type="):
        assert noise not in out, out
    assert not (tmp_path / "my-story" / "dist" / "story.html").exists()


def test_bundle_says_where_a_data_json_stops_being_json(tmp_path):
    import json

    code, out, _ = _hand_edited(tmp_path, lambda d: json.dumps(d, indent=2)[:-2] + ",\n}")
    assert code == 1 and "data.json has 1 problem." in out, out
    assert "line " in out and "column 1: Expecting property name" in out, out
    assert "not valid JSON" in out and "trailing comma" in out
    code, out, _ = _hand_edited(tmp_path / "b", lambda d: "[1, 2]")
    assert code == 1 and "must hold one object" in out, out


def test_bundle_still_reports_other_failures_as_they_were(tmp_path):
    # A dataset no scene can find is a ValueError with its own wording.
    code, out, data = _hand_edited(
        tmp_path, lambda d: d["scenes"][-1].update(dataset="not-there", kind="scrolly"))
    assert code == 1, out
    assert "data.json validation issues (fix before bundling)" in out
    assert "references dataset 'not-there'" in out
    # And an untouched project bundles.
    code, out, _ = _hand_edited(tmp_path / "ok", lambda d: None)
    assert code == 0 and "Wrote" in out, out
