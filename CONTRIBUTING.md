# Contributing to dstory

Bug reports, ideas, stories and pull requests are welcome.

## Show us a story

The most useful thing you can send is a story you made, or tried to make. If something got in the way,
[open an issue](https://github.com/dkedar7/dstory/issues/new) and say what you were trying to publish.
Fixing what people hit comes before the rest of the [roadmap](ROADMAP.md).

## Report a bug

Include:

- a few rows of data that show it. Made-up numbers are fine, and please leave out anything private
- the command or code you ran
- what you expected and what you got, with a screenshot if the page looks wrong
- your dstory version and, for a page problem, the browser and screen width

A wrong number or a misleading headline is the most serious kind of bug here, so say so if that is
what you found.

## Set up and test

You need [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/dkedar7/dstory
cd dstory
uv sync --all-extras --dev
.venv/bin/python -m playwright install chromium
.venv/bin/python -m pytest -q tests/test_draft.py      # one file, while you work
```

On Windows, use `.venv\Scripts\python`. The full suite is `.venv/bin/python -m pytest -q`. Its browser
tests take close to half an hour, so you can leave that to the checks on your pull request, which run
it on Python 3.10 to 3.13.

The code is in `src/dstory`: `draft.py` picks the charts and writes the headlines, `vet.py` checks a
finished story, and `runtime/` is what runs in the reader's browser.

## Send a pull request

- Comment on the issue first, so two people don't do the same work. For something bigger than a fix,
  ask there before you write it.
- Keep it to one change, and add a test that fails without it.
- Add a line under **[Unreleased]** in `CHANGELOG.md`.
- If you add a story or an example, use public data and link its source.

Using an AI assistant to write code is fine. Run the tests yourself, and be ready to explain the
change.

By contributing, you agree that your work is released under the project's [MIT license](LICENSE).
