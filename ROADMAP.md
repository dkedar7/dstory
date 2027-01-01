# Objectives and roadmap

## What dstory is for

Someone with a table of data and some Python should be able to publish an
interactive story that is readable, honest and entirely theirs, as one HTML
file, without writing JavaScript.

## Objectives, in order

When two of these conflict, the higher one wins.

1. **What it says is true.** `dstory draft` never writes a wrong or misleading
   number, and `dstory vet` stops one that a person typed. The
   [benchmark](https://dkedar7.github.io/dstory/evidence/) shows what the vetter
   catches and what it misses.
2. **Everyone can read it.** On a phone, on a laptop, offline, by keyboard and
   with a screen reader.
3. **It works in the first ten minutes.** Install, one command, a story worth
   sharing from the file you already have. Errors say what to do next.
4. **It stays yours.** Every default has a way out: plain JavaScript scenes,
   your own figures, your own theme, a `data.json` you can edit by hand.
5. **It is worth choosing over the alternatives,** shown with live examples and
   measurements, not adjectives.

We know it is working when people outside the project publish stories with it
and tell us what got in their way. Fixing what they hit comes before the list
below.

## What will not change

- A story is one self-contained HTML file.
- Existing projects keep building. Things are deprecated before they are removed.
- The core install gains no new dependencies. Larger ones are optional extras.

## Next, in order

1. **A preview that reloads as you save**, with what `vet` found on the page, for
   projects and Markdown stories
   ([#80](https://github.com/dkedar7/dstory/issues/80)).
2. **The story in the file without JavaScript**: headlines, numbers and tables as
   plain HTML, for search, AI crawlers, link previews and archives
   ([#146](https://github.com/dkedar7/dstory/issues/146)).
3. **What happened in between**: a draft should name the deepest fall or the
   highest rise inside the range, not only compare its two ends.
4. **Maps** ([#79](https://github.com/dkedar7/dstory/issues/79)): choropleth and
   symbol-map recipes that `draft` can pick.
5. **Altair and Plotly figures as scenes**
   ([#77](https://github.com/dkedar7/dstory/issues/77)).
6. **The 40-scene demo rebuilt** so that it passes the vetter
   ([#94](https://github.com/dkedar7/dstory/issues/94)).
7. **Chapters, speaker notes and `dstory publish`**
   ([#80](https://github.com/dkedar7/dstory/issues/80)), and steps and slides in
   Markdown stories ([#78](https://github.com/dkedar7/dstory/issues/78)).
8. **A story drafted start to finish by an AI assistant**
   ([#21](https://github.com/dkedar7/dstory/issues/21)).

Bugs go first: wrong numbers and unreadable pages the same day, the rest oldest
first. Releases are weekly, or the same day for a serious bug. The
[changelog](CHANGELOG.md) has what is already done.

Want something that is not here, or in a different order?
[Open an issue](https://github.com/dkedar7/dstory/issues) and say what you are
trying to publish.
