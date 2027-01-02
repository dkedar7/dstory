"""January 2, 2027 sweep: rows added up within a day say so, times taken and
scores are averaged (#147), the legend of a Vizzu chart names every category
in full (#87), and the README's draft() calls run (#148)."""
from __future__ import annotations

import ast
import datetime as dt
import inspect
import re
from pathlib import Path

import pytest

pd = pytest.importorskip("pandas")

import dstory  # noqa: E402
from dstory.draft import _is_level  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def _tickets(column: str, days: int = 181, team: bool = False, monthly: bool = False):
    """More tickets every day, each with a lower value than the day before."""
    rows = []
    for i in range(days):
        d, f = dt.date(2026, 1, 1) + dt.timedelta(i), i / (days - 1)
        for k in range(2 + round(6 * f)):
            row = {"opened": f"{d:%Y-%m}-01" if monthly else str(d), column: round(20 - 10 * f, 1)}
            rows.append({**row, "team": "AB"[k % 2]} if team else row)
    return pd.DataFrame(rows)


def _texts(d) -> str:
    return " | ".join(str(v) for s in d.story["scenes"] for v in
                      [s.get("headline"), s.get("alt"), s.get("commentary")]
                      + [f.get("headline") for f in s.get("frames", [])] if v)


@pytest.mark.parametrize("column", [
    "hours_to_resolve", "satisfaction", "response_time_min", "wait_minutes", "delivery_days",
    "days_open", "first_response_time", "csat"])
@pytest.mark.parametrize("shape", [{}, {"days": 12}, {"monthly": True}, {"team": True}],
                         ids=["daily", "two weeks", "monthly", "teams"])
def test_what_each_ticket_took_is_averaged_not_added_up(column, shape):
    text = _texts(dstory.draft(_tickets(column, **shape), title="Helpdesk"))
    assert re.search(r"\b(fell|halved)\b", text), text
    assert not re.search(r"\b(rose|doubled|tripled|total)\b", text, re.I), text
    assert "average" in text.lower()


@pytest.mark.parametrize("shape,said", [
    ({}, "total amount per day"), ({"team": True}, "total amount per day"),
    ({"days": 12}, "total amount"), ({"monthly": True}, "total amount")])
def test_rows_added_up_within_a_day_are_named_a_total(shape, said):
    d = dstory.draft(_tickets("amount", **shape), title="Orders")
    text = _texts(d)
    assert said in text.lower() and "average" not in text.lower(), text
    assert any("added up" in r and f'"{said}"' in r for r in d.reasons), d.reasons


def test_one_row_a_day_is_still_an_average_day():
    df = pd.DataFrame({"date": pd.date_range("2026-01-01", "2026-06-30").strftime("%Y-%m-%d")})
    df["sales"] = [100 + i + (i * 37) % 11 for i in range(len(df))]
    assert "Average daily sales" in _texts(dstory.draft(df, title="Sales"))


def test_names_that_say_a_level_and_names_that_add_up():
    level = ["hours_to_resolve", "Days to Ship", "firstResponseTime", "first_response_hours",
             "lead_time", "turnaround_hours", "response_time_min", "nps", "price"]
    adds = ["hours", "minutes_watched", "days_lost", "time_spent", "overtime_hours", "responses",
            "full_time", "on_time_deliveries", "total_wait_hours", "delivery_cost", "open_tickets"]
    assert [n for n in level if not _is_level(n)] == []
    assert [n for n in adds if _is_level(n)] == []


def test_every_draft_call_in_the_readme_has_the_arguments_it_needs():
    """#148: the one-line notebook example left out `title`."""
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    sig, seen = inspect.signature(dstory.draft), 0
    code = re.findall(r"```python\n(.*?)```", text, re.S) + re.findall(r"`([^`\n]*draft\([^`\n]+)`", text)
    for block in code:
        try:
            tree = ast.parse(block)
        except SyntaxError:
            continue                     # a fragment, such as `dstory draft`
        for call in ast.walk(tree):
            if isinstance(call, ast.Call) and ast.unparse(call.func) in ("dstory.draft", "draft"):
                if any(k.arg is None for k in call.keywords) or not (call.args or call.keywords):
                    continue
                sig.bind(*call.args, **{k.arg: 0 for k in call.keywords})
                seen += 1
    assert seen >= 2


LONG = ("Youth soccer", "Swimming lessons", "Community garden")


@pytest.mark.parametrize("mode", ["scroll", "slides"])
@pytest.mark.parametrize("extras", [True, False], ids=["extras", "plain"])
def test_the_opener_legend_names_every_category_in_full(tmp_path, mode, extras):
    """#87: Vizzu cut "Swimming lessons" to "Swimming l" at every width."""
    sync = pytest.importorskip("playwright.sync_api")
    rows = [(y, n, 100 + 40 * i + (y - 2020) * 9) for y in range(2020, 2026)
            for i, n in enumerate(LONG)]
    d = dstory.draft(pd.DataFrame(rows, columns=["year", "program", "signups"]), title="Programs")
    d.story["meta"]["mode"] = mode
    out = dstory.build(d.story, tmp_path / "s", vendor=True, a11y_extras=extras)
    with sync.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"no chromium: {e}")
        for width, height in ((1280, 720), (768, 900), (390, 780)):
            page = browser.new_page(viewport={"width": width, "height": height})
            page.goto(Path(out.html).as_uri())
            page.wait_for_timeout(800)
            if mode == "slides":
                page.keyboard.press("ArrowRight")
            else:
                page.locator(".scene--vizzu [data-mount]").first.scroll_into_view_if_needed()
            page.wait_for_timeout(1800)
            got = page.evaluate("""() => {
              const m = document.querySelector('.scene--vizzu [data-mount]'), M = m.getBoundingClientRect();
              const c = m.querySelector('canvas'), x = c.getContext('2d');
              const tools = document.querySelector('.scene--vizzu .scene-tools')?.getBoundingClientRect();
              const px = x.getImageData(0, 0, c.width, c.height).data, drawn = {};
              for (let i = 0; i < px.length; i += 4) { const k = px[i] + ',' + px[i+1] + ',' + px[i+2]; drawn[k] = (drawn[k] || 0) + 1; }
              return [...m.querySelectorAll('.vizzu-legend span')].map(s => {
                const r = s.getBoundingClientRect(), rgb = getComputedStyle(s.querySelector('i')).backgroundColor.match(/\\d+/g).join(',');
                const hit = tools && r.left < tools.right && r.right > tools.left && r.top < tools.bottom && r.bottom > tools.top;
                return { text: s.textContent, inside: r.left >= M.left && r.right <= M.right, covered: !!hit, drawn: drawn[rgb] || 0 };
              });
            }""")
            at = f"{mode} at {width}px: {got}"
            assert sorted(g["text"] for g in got) == sorted(LONG), at
            assert all(g["inside"] and not g["covered"] for g in got), at
            assert all(g["drawn"] > 200 for g in got), at    # the bars' own colours
            page.close()
        browser.close()


def _vizzu_page(tmp_path, page_fn, scene):
    sync = pytest.importorskip("playwright.sync_api")
    rows = [{"kind": k, "n": n} for k, n in (("Zebra", 30), ("Ant", 20), ("Mole", 10))]
    story = {"meta": {"title": "Order", "theme": "editorial-noir"}, "datasets": {"d": rows},
             "scenes": [{"id": "v", "kind": "vizzu", "dataset": "d", "alt": "Bars.",
                         "series": [{"name": "kind", "type": "dimension"},
                                    {"name": "n", "type": "measure"}], **scene}]}
    out = dstory.build(story, tmp_path / "s", vendor=True)
    with sync.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"no chromium: {e}")
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        page.goto(Path(out.html).as_uri())
        page.locator("[data-mount]").first.scroll_into_view_if_needed()
        page.wait_for_timeout(2500)
        got = page_fn(page)
        browser.close()
    return got


BARS = {"channels": {"x": "kind", "y": "n", "color": "kind"}}


def test_the_legend_has_each_bar_s_own_colour(tmp_path):
    """Categories out of alphabetical order, with bars of 3:2:1."""
    got = _vizzu_page(tmp_path, lambda page: page.evaluate("""() => {
      const m = document.querySelector('[data-mount]'), c = m.querySelector('canvas');
      const px = c.getContext('2d').getImageData(0, 0, c.width, c.height).data, n = {};
      for (let i = 0; i < px.length; i += 4) { const k = px[i] + ',' + px[i+1] + ',' + px[i+2]; n[k] = (n[k] || 0) + 1; }
      return Object.fromEntries([...m.querySelectorAll('.vizzu-legend span')].map(s =>
        [s.textContent, n[getComputedStyle(s.querySelector('i')).backgroundColor.match(/\\d+/g).join(',')] || 0]));
    }"""), {"frames": [{"headline": "Bars", "config": BARS}]})
    assert got["Zebra"] > got["Ant"] > got["Mole"] > 0, got
    assert got["Zebra"] == pytest.approx(3 * got["Mole"], rel=0.1), got


@pytest.mark.parametrize("scene", [
    {"frames": [{"headline": "Bars", "config": {**BARS, "legend": "color"}}]},
    {"frames": [{"headline": "Bars", "config": BARS}], "style": {"legend": {"width": 200}}},
    {"frames": [{"headline": "Bars", "config": {"channels": {"x": "kind", "y": "n", "color": "n"}}}]},
], ids=["placed", "styled", "a measure"])
def test_an_author_s_own_legend_stays_vizzu_s(tmp_path, scene):
    assert _vizzu_page(tmp_path, lambda page: page.locator(".vizzu-legend").count(), scene) == 0
