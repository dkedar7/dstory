"""#100: what `dstory draft` says of a table it cannot draft, in the file's terms."""
from __future__ import annotations

import pytest

pd = pytest.importorskip("pandas")

import dstory  # noqa: E402

DIFFER = "A chart needs a column of numbers that differ from row to row."
REFUSED = {
    "region,sales\n": "{0} has column names (region, sales) and no rows.",
    "region,sales\nN,5\n": "{0} has one row. A story needs at least two values to compare.",
    "region,sales\nN,5\nS,5\nE,5\n": f"There is nothing to compare: sales is 5 in every row. {DIFFER}",
    "region,sales\nN,0\nS,\nE,0\n":
        f"There is nothing to compare: sales is 0 in every row that has a value. {DIFFER}",
    "region,year\nN,2024\nS,2024\n": f"There is nothing to compare: year is 2024 in every row. {DIFFER}",
    "region,city\nN,A\nS,B\n": "{0} has no numeric measure column to chart. Columns: region: "
                               "categorical (2 distinct), city: categorical (2 distinct)",
}


@pytest.mark.parametrize("text", REFUSED, ids=["no-rows", "one-row", "same", "same-with-a-gap", "year", "text"])
def test_the_command_says_what_is_wrong_with_the_file(tmp_path, monkeypatch, text):
    from click.testing import CliRunner

    from dstory.cli import cli

    monkeypatch.chdir(tmp_path)
    (tmp_path / "sales.csv").write_text(text, encoding="utf-8")
    res = CliRunner().invoke(cli, ["draft", "sales.csv", "--no-browser"])
    assert res.exit_code == 1
    assert res.output.strip().endswith("Draft failed: " + REFUSED[text].format("sales.csv")), res.output
    assert "DataFrame" not in res.output and "draft()" not in res.output
    assert not (tmp_path / "sales").exists()


def test_python_says_the_same_of_the_table():
    with pytest.raises(ValueError, match=r"^The table has column names \(region, sales\) and no rows\.$"):
        dstory.draft(pd.DataFrame({"region": [], "sales": []}), title="T")
    with pytest.raises(ValueError, match="^The table is empty: it has no columns and no rows"):
        dstory.draft(pd.DataFrame(), title="T")
    with pytest.raises(ValueError, match="^The table has one row"):
        dstory.draft(pd.DataFrame({"region": ["N"], "sales": [5]}), title="T")
