"""Sweep of 2026-12-15.

#82: the number check reads numbers the way the story's language writes
them ("7,7" is 7.7 in a German story; "38.000" is 38,000).
#83: a source written as a plain string is read as its name.
"""
from __future__ import annotations

import copy
import importlib
import json
from pathlib import Path

import pytest
from click.testing import CliRunner

import dstory
from dstory import Story
from dstory.cli import cli

vet = importlib.import_module("dstory.vet")

ROWS = [{"land": "A", "start": 40, "end": 48}, {"land": "B", "start": 60, "end": 77},
        {"land": "C", "start": 30000, "end": 38000}, {"land": "D", "start": 7, "end": 9},
        {"land": "E", "start": 3100000, "end": 3200000}]
CLAIM = {"id": "c1", "text": "A rose 20%", "value": 20.0, "unit": "pct", "scene": "s1",
         "from": {"op": "pct", "after": {"sum": "end", "where": {"land": "A"}},
                  "before": {"sum": "start", "where": {"land": "A"}}}}


def story(lang: str | None, commentary: str, *, rows: list | None = None, **scene) -> dict:
    meta = {"title": "Wachstum", "sources": [{"name": "x"}]}
    if lang:
        meta["lang"] = lang
    return {"meta": meta, "claims": [copy.deepcopy(CLAIM)],
            "datasets": {"d": copy.deepcopy(ROWS if rows is None else rows)},
            "scenes": [{"id": "s1", "kind": "simple", "dataset": "d",
                        **{"headline": "A rose 20%", "commentary": commentary,
                           "alt": "Slope chart.", **scene}}]}


def left(data: dict) -> list[str]:
    return [x for _, said in vet.unaccounted_numbers(data) for x in said]


# ---- #82: the report in the issue ------------------------------------------

@pytest.mark.parametrize("lang, text, want", [
    ("en", "B reached 7.7.", ['"7.7"']),
    ("de", "B erreichte 7,7.", ['"7,7"']),          # was silent: read as 7 and 7
    ("en", "C reached 38,000.", []),
    ("de", "C erreichte 38.000.", []),              # was reported: read as 38.0
])
def test_the_story_language_decides_how_a_number_is_read(lang, text, want):
    assert left(story(lang, text)) == want


def test_the_note_quotes_the_number_as_the_reader_sees_it():
    data = story("de", "B erreichte 7,7. C erreichte 38.000.", rows=ROWS[:3])   # no 7 in the data
    r = vet.check_data_fidelity("", data)
    notes = [n for n in r.notes if n.startswith(vet.UNACCOUNTED_NOTE)]
    assert len(notes) == 1 and r.passed
    assert 'says "7,7".' in notes[0] and "38" not in notes[0].split("No claim")[0]


# ---- how each language writes a number -------------------------------------

@pytest.mark.parametrize("lang, text", [
    ("de", "C erreichte 38.000 und B 77,0."),
    ("de", "E lag bei 3.200.000."),
    ("de", "E lag bei 3,2 Millionen."),
    ("de", "E lag bei 3,2 Mio. und C bei 38 Tsd."),
    ("de", "C erreichte rund 38.400."),                       # a hedge: within a tenth
    ("de", "B stieg von 60 auf 77, C von 30.000 auf 38.000."),
    ("fr", "C a atteint 38 000."),                            # an ordinary space
    ("fr", "C a atteint 38 000 et B 77,0."),             # a narrow no-break space
    ("fr", "E compte environ 3,1 millions."),
    ("es", "C llegó a 38.000 y E a 3,2 millones."),
    ("es", "C llegó a 38 mil."),
    ("it", "C ha raggiunto 38.000, E circa 3,1 milioni."),
    ("nl", "C kwam uit op 38.000 en E op 3,2 miljoen."),
    ("pt-BR", "C chegou a 38.000 e E a 3,2 milhões."),
    ("ru", "C: 38 000; B: 77,0."),
    ("sv", "C nådde 38 000."),
    ("de-CH", "C erreichte 38'000 und E 3.2 Millionen."),    # Swiss: apostrophe, decimal point
    ("de-CH", "C erreichte 38’000 und B 77.0."),
    ("es-MX", "C llegó a 38,000 y B a 77.0."),             # Mexico writes a decimal point
    ("en", "C reached 38 000."),                         # SI style in English
    ("en-ZA", "C reached 38 000 and B 77,0."),
])
def test_right_numbers_pass_in_each_language(lang, text):
    assert left(story(lang, text)) == []


@pytest.mark.parametrize("lang, text, want", [
    ("de", "C erreichte 39.000.", '"39.000"'),
    ("de", "C erreichte 38,000.", '"38,000"'),                # 38.0 to a German reader
    ("de", "E lag bei 4,2 Millionen.", '"4,2 Millionen"'),
    ("de", "A stieg um 28,3 Prozent.", '"28,3 Prozent"'),
    ("de", "A stieg um 28,3 %.", '"28,3 %"'),
    ("fr", "C a atteint 39 000.", '"39 000"'),
    ("fr", "C a atteint 39 000.", '"39 000"'),
    ("es", "C llegó a 39 mil.", '"39 mil"'),
    ("es-MX", "C llegó a 38.000.", '"38.000"'),             # 38.0 in Mexico
    ("pt", "B chegou a 7,7.", '"7,7"'),
    ("de-CH", "B erreichte 7.7.", '"7.7"'),
    ("de", "B erreichte 1,234,567.", '"1,234,567"'),          # plainly English; still wrong
    ("en", "C reached 39 000.", '"39 000"'),
])
def test_wrong_numbers_are_reported_in_each_language(lang, text, want):
    assert left(story(lang, text)) == [want]


@pytest.mark.parametrize("lang, text", [
    ("de", "Am 3.10.1990 fiel die Entscheidung, am 15.12. trat sie in Kraft."),
    ("de", "Am 3. Oktober und am 24. Dezember blieb alles geschlossen."),
    ("fr", "Le 3 octobre, puis le 24 décembre."),
    ("es", "El 3 de octubre y el 24 de diciembre."),
    ("it", "Il 3 ottobre e il 24 dicembre."),
    ("nl", "Op 3 oktober en 24 december."),
    ("pt", "Em 3 de outubro e 24 de dezembro."),
    ("es", "En el 2.\u00ba trimestre subi\u00f3 la demanda."),
    ("en", "Signed on 3.10.1990."),
])
def test_dates_stay_labels_in_each_language(lang, text):
    assert left(story(lang, text)) == []


def test_a_span_of_time_is_held_against_the_data_in_each_language():
    years = [{"jahr": y, "wert": v} for y, v in [(2000, 2.9), (2010, 5.6), (2024, 8.7)]]
    claim = {"id": "c1", "text": "Der Wert verdreifachte sich", "value": 3.0, "unit": "ratio",
             "scene": "s1", "from": {"op": "ratio", "after": {"sum": "wert", "where": {"jahr": 2024}},
                                     "before": {"sum": "wert", "where": {"jahr": 2000}}}}

    def data(lang, text):
        d = story(lang, text, rows=years, headline="Der Wert verdreifachte sich")
        d["claims"] = [claim]
        return d
    assert left(data("de", "In 24 Jahren stieg der Wert von 2,9 auf 8,7.")) == []
    assert left(data("fr", "En 24 ans, la valeur est passée de 2,9 à 8,7.")) == []
    assert left(data("de", "In 40 Jahren stieg der Wert.")) == ['"40"']
    assert left(data("de", "In 2 Jahrzehnten stieg der Wert auf 18,7.")) == ['"18,7"']


def test_plain_numbers_are_read_in_the_story_language():
    assert left(story("de", "C erreichte 39.000.", plain_numbers=["39.000"])) == []
    assert left(story("de", "C erreichte 39.000.", plain_numbers=[39000])) == []
    assert left(story("de", "Der Konzern zählt 39.000 Beschäftigte.",
                      plain_numbers=["39.000 Beschäftigte"])) == []
    data = story("de", "C erreichte 39.000.")
    data["meta"]["vet"] = {"plain_numbers": ["39.000"]}
    assert left(data) == []
    assert left(story("en", "C reached 39,000.", plain_numbers=["39,000"])) == []


def test_numbers_inside_text_cells_are_read_in_the_story_language():
    rows = [{"gruppe": "bis 1.500 Euro", "anteil": 31.5}, {"gruppe": "ab 1.500 Euro", "anteil": 68.5}]
    d = story("de", "Die Grenze liegt bei 1.500 Euro; 68,5 Prozent liegen darüber.", rows=rows)
    assert left(d) == []
    d = story("de", "Die Grenze liegt bei 2.500 Euro.", rows=rows)
    assert left(d) == ['"2.500"']


@pytest.mark.parametrize("lang, comma", [
    ("de", True), ("de-DE", True), ("de_AT", True), ("fr", True), ("fr-CH", True), ("es", True),
    ("es-AR", True), ("pt-BR", True), ("ru", True), ("sr-Latn-RS", True), ("en-ZA", True),
    ("en", False), ("en-US", False), ("en-GB", False), ("de-CH", False), ("it-CH", False),
    ("es-MX", False), ("es-419", False), ("ja", False), ("zh-Hant-TW", False), ("hi", False),
    ("", False), (None, False), (7, False), ("xx", False),
])
def test_which_languages_write_a_decimal_comma(lang, comma):
    assert vet.decimal_comma(lang) is comma


@pytest.mark.parametrize("lang, text, want", [
    ("de", "38.000 und 7,7 und 1.000,5", "38,000 und 7.7 und 1,000.5"),
    ("fr", "38 000 et 12 345 678,9", "38,000 et 12,345,678.9"),
    ("de", "1, 2, 3 und 0,125 sowie 2.5", "1, 2, 3 und 0.125 sowie 2.5"),
    ("de", "Version 1.2.3 vom 15.12.2024", "Version 1.2.3 vom 15.12.2024"),
    ("de", "im Jahr 2024 300 Fälle", "im Jahr 2024 300 Fälle"),    # a year is not a group
    ("en", "38.000 and 7,7 and 38 000", "38.000 and 7,7 and 38 000"),   # English: untouched
    ("en", "38 000 and 1'234'567", "38,000 and 1,234,567"),
    ("de-CH", "38'000.5", "38,000.5"),
])
def test_the_rewrite_keeps_every_character_in_place(lang, text, want):
    got = vet._english_numbers(text, lang)
    assert got == want and len(got) == len(text)


def test_english_stories_are_read_as_before():
    """No language, "en" and "en-GB" give the same answer on prose with every
    kind of number in it."""
    text = ("C reached 38,000 and B 7.7, or 12.5 percent; about 4,000 in 2015, "
            "Section 230, 3 March, $4.2M and 1.000.")
    want = left(story(None, text))
    assert want and left(story("en", text)) == want and left(story("en-GB", text)) == want


def test_bundle_warns_about_a_wrong_decimal_comma(tmp_path):
    pd = pytest.importorskip("pandas")
    d = dstory.draft(pd.DataFrame([{"jahr": y, "wert": v} for y, v in
                                   [(2000, 2.9), (2008, 4.4), (2016, 6.9), (2024, 8.7)]]),
                     title="Der Wert verdreifachte sich")
    data = copy.deepcopy(d.story)
    data["meta"]["lang"] = "de"
    assert left(data) == []                       # the draft's own "2.9" is a data value
    sc = data["scenes"][0]
    sc["commentary"] = "Der Wert stieg von 2,9 auf 18,7."
    res = dstory.build(data, tmp_path / "p", scenes=d.scenes, vet=False)
    warned = [w for w in res.bundle.warnings if w.startswith(vet.UNACCOUNTED_NOTE)]
    assert len(warned) == 1 and '"18,7"' in warned[0] and '"2,9"' not in warned[0]


# ---- #83: a source as a plain string ---------------------------------------

def base_story(sources) -> dict:
    return {"meta": {"title": "Sales by region", "sources": sources},
            "datasets": {"d": [{"region": "North", "sales": 4}, {"region": "South", "sales": 2}]},
            "scenes": [{"id": "s1", "kind": "simple", "dataset": "d", "headline": "North leads",
                        "alt": "Bar chart."}]}


def test_a_plain_string_source_is_its_name():
    s = Story.model_validate(base_story(["IEA World Energy Outlook 2024"]))
    assert [x.model_dump(exclude_none=True) for x in s.meta.sources] == [
        {"name": "IEA World Energy Outlook 2024"}]


def test_a_bare_web_address_is_the_name_and_the_link():
    s = Story.model_validate(base_story(["https://ourworldindata.org/co2", " Ember "]))
    assert s.meta.sources[0].url == s.meta.sources[0].name == "https://ourworldindata.org/co2"
    assert s.meta.sources[1].name == "Ember" and s.meta.sources[1].url is None


def test_one_string_in_place_of_the_list_and_mixed_lists():
    assert Story.model_validate(base_story("IEA")).meta.sources[0].name == "IEA"
    s = Story.model_validate(base_story([{"name": "IEA", "url": "https://www.iea.org"}, "Ember"]))
    assert [x.name for x in s.meta.sources] == ["IEA", "Ember"]


def test_a_source_of_the_wrong_kind_still_fails_with_its_path():
    from pydantic import ValidationError
    with pytest.raises(ValidationError) as e:
        Story.model_validate(base_story([42]))
    assert "sources" in str(e.value)
    with pytest.raises(ValidationError):
        Story.model_validate(base_story([{"title": "no name"}]))


def test_the_vetter_reads_a_string_source():
    """It counts as a source, its text is checked like any other, and a
    javascript: address written as a string never becomes a link."""
    data = base_story(["IEA World Energy Outlook 2024"])
    assert [t for path, t in vet._reader_fields(data) if path.startswith("meta.sources")] == [
        "IEA World Energy Outlook 2024"]
    assert vet._sources({"sources": "IEA"}) == [{"name": "IEA"}]
    assert vet._sources({"sources": ["javascript:alert(1)"]}) == [{"name": "javascript:alert(1)"}]
    assert vet._sources({}) == [] and vet._sources({"sources": None}) == []


def test_the_empty_sources_note_shows_the_shape():
    notes = vet.check_editorial("<html lang='en'><body></body></html>", base_story([])).notes
    assert any('"sources": [{"name":' in n and "plain string" in n for n in notes)
    notes = vet.check_editorial("<html lang='en'><body></body></html>", base_story(["IEA"])).notes
    assert not any("meta.sources is empty" in n for n in notes)


def test_bundle_accepts_string_sources_from_the_cli(tmp_path):
    runner = CliRunner()
    project = tmp_path / "my-story"
    assert runner.invoke(cli, ["init", str(project)]).exit_code == 0
    path = project / "data.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["meta"]["title"] = "Energy in 2024"
    data["meta"]["sources"] = ["IEA World Energy Outlook 2024", "https://ember-energy.org/data"]
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    res = runner.invoke(cli, ["bundle", str(project)])
    assert res.exit_code == 0, res.output
    assert "validation error" not in res.output
    html = (project / "dist" / "story.html").read_text(encoding="utf-8")
    assert "IEA World Energy Outlook 2024" in html


def test_in_a_browser_string_sources_are_listed_and_a_web_address_is_a_link(tmp_path):
    pytest.importorskip("playwright.sync_api")
    pd = pytest.importorskip("pandas")
    ok, why = vet.browser_available()
    if not ok:
        pytest.skip(why)
    d = dstory.draft(pd.DataFrame([{"year": y, "value": v} for y, v in
                                   [(2000, 2.9), (2008, 4.4), (2016, 6.9), (2024, 8.7)]]),
                     title="The value tripled")
    for mode in ("scroll", "slides"):
        data = copy.deepcopy(d.story)
        data["meta"]["mode"] = mode
        data["meta"]["sources"] = ["IEA World Energy Outlook 2024", "https://ember-energy.org/data",
                                   {"name": "Our World in Data", "url": "https://ourworldindata.org"},
                                   "javascript:alert(1)"]
        res = dstory.build(data, tmp_path / mode, scenes=d.scenes, vet=False)
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch()
            page = b.new_page(viewport={"width": 1280, "height": 900})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(Path(res.html).resolve().as_uri())
            page.wait_for_timeout(800)
            items = page.evaluate(
                "[...document.querySelectorAll('#sources li')].map(li => "
                "[li.textContent.trim(), (li.querySelector('a') || {}).href || ''])")
            b.close()
        assert errors == []
        assert items == [["IEA World Energy Outlook 2024", ""],
                         ["https://ember-energy.org/data", "https://ember-energy.org/data"],
                         ["Our World in Data", "https://ourworldindata.org/"],
                         ["javascript:alert(1)", ""]], (mode, items)


# ---- found by drafting real public data (the gallery, #74) -----------------

def test_a_fall_is_never_rounded_up_to_100_percent():
    """Solar module prices fell 99.91% in fifty years. "Fell 100%" would say
    nothing is left."""
    from dstory.draft import _pct_str
    from dstory.prep import _pct_phrase
    assert _pct_str(-99.9094) == "99.9" and _pct_str(-99.97) == "99.9" and _pct_str(99.5) == "99.5"
    assert _pct_str(-99.4) == "99" and _pct_str(-100.0) == "100" and _pct_str(100.2) == "100"
    assert _pct_phrase(-99.97) == "decreased by 99.9%" and _pct_phrase(-100.0) == "decreased by 100.0%"
    assert _pct_phrase(-99.9094) == "decreased by 99.9%" and _pct_phrase(99.97) == "increased by 100.0%"


def test_a_drafted_price_collapse_says_99_9_percent():
    pd = pytest.importorskip("pandas")
    rows = [{"year": y, "dollars_per_watt": v} for y, v in
            [(1975, 132.38), (1985, 15.1), (1995, 7.2), (2005, 4.9), (2015, 0.72), (2025, 0.12)]]
    d = dstory.draft(pd.DataFrame(rows), title="Solar power got cheap")
    trend = d.story["scenes"][0]
    assert "fell 99.9%" in trend["headline"] and "100%" not in trend["headline"]
    assert vet.check_data_fidelity("", d.story).passed
    assert left(d.story) == []


def test_a_rate_is_not_called_a_share():
    """Inflation is compared in points like a share, but it is not a share
    of anything."""
    pd = pytest.importorskip("pandas")
    rows = [{"year": y, "country": c, "inflation_pct": v} for c, vals in
            {"Japan": [0.5, 0.0, 2.5, 2.7], "Italy": [0.6, 1.9, 8.2, 1.0],
             "Canada": [1.9, 3.4, 6.8, 2.4]}.items()
            for y, v in zip([2019, 2021, 2022, 2024], vals)]
    d = dstory.draft(pd.DataFrame(rows), title="Inflation came and went")
    text = json.dumps(d.story["scenes"]) + json.dumps(d.story["claims"])
    assert "share rose" not in text and "share fell" not in text and "share changed" not in text
    shift = next(s for s in d.story["scenes"] if s["id"] == "scene-shift")
    said = shift["headline"] + " " + (shift.get("commentary") or "")
    assert "inflation changed least: it rose 0.4 points" in said, said
    assert vet.check_data_fidelity("", d.story).passed


def test_a_share_is_still_called_a_share():
    """By its column name ("share_pct", when the parts shown do not sum to
    100), or because the parts do sum to 100 whatever the column is called."""
    pd = pytest.importorskip("pandas")
    mix = [{"year": y, "fuel": f, "pct": v} for y, vals in
           {2000: [60, 30, 10], 2012: [45, 35, 20], 2024: [20, 30, 50]}.items()
           for f, v in zip(["Coal", "Gas", "Wind"], vals)]
    d = dstory.draft(pd.DataFrame(mix), title="Wind took over")
    shift = next(s for s in d.story["scenes"] if s["id"] == "scene-shift")
    assert " share " in shift["headline"] + " " + (shift.get("commentary") or "")
    root = Path(__file__).resolve().parent.parent
    d = dstory.draft(pd.read_csv(root / "docs" / "evidence" / "data" / "uk-electricity.csv"),
                     title="Britain quit coal in twelve years")
    shift = next(s for s in d.story["scenes"] if s["id"] == "scene-shift")
    assert shift["headline"].startswith("Coal share fell 31 points")


def test_values_that_look_like_years_are_not_dates():
    """A population of 1,438 million sits in the year range. The number
    check took the column for dates and reported the chart's own period."""
    pd = pytest.importorskip("pandas")
    rows = [{"year": y, "country": c, "population_millions": v} for y, c, v in
            [(1950, "China", 544), (1950, "India", 346), (1990, "China", 1153),
             (1990, "India", 864), (2023, "China", 1423), (2023, "India", 1438)]]
    d = dstory.draft(pd.DataFrame(rows), title="India passed China", opener=False)
    assert left(d.story) == []
    world = vet._dataset_world
    assert world([{"c": "China", "end": 1423}, {"c": "India", "end": 1438}])[1] == []
    assert world([{"c": "a", "sold": 1100}, {"c": "b", "sold": 1400}, {"c": "c", "sold": 1900}])[1] == []
    assert world([{"c": "a", "2023": 1423}, {"c": "b", "2023": 1438}, {"c": "c", "2023": 1440}])[1] == []
    # still dates: a column named for time, or three or more years close together
    assert world([{"year": 2000, "v": 1}, {"year": 2024, "v": 2}])[1] == [2000.0, 2024.0]
    assert world([{"jahr": 2000, "v": 1}, {"jahr": 2024, "v": 2}])[1] == [2000.0, 2024.0]
    assert world([{"t": 1990, "v": 1}, {"t": 1995, "v": 2}, {"t": 2000, "v": 3}])[1] == [
        1990.0, 1995.0, 2000.0]


# ---- the bundle is the same bytes on every system ---------------------------

def test_the_bundle_is_written_with_lf_line_ends(tmp_path):
    """On Windows the file was written with CRLF: 2.5% larger than the same
    story built on Linux, and a different size in the build report."""
    res = dstory.build(story(None, "B reached 77."), tmp_path / "p", vet=False,
                       scenes={"s1": "STORY.register('s1', function (m) {\n  m.textContent = 'ok';\n});\n"})
    raw = Path(res.html).read_bytes()
    assert b"\r" not in raw and raw.count(b"\n") > 100
    assert res.bundle.size_bytes == len(raw)
    # nothing else changed: the page reads back as the same text
    assert "STORY.register('s1', function (m) {\n  m.textContent = 'ok';\n});" in raw.decode("utf-8")
