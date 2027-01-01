// recipe: small-multiples
// kind: simple
// summary: One mini line chart per series, shared scales — comparison without spaghetti.
//
// Dataset rows (long format): { "<x>": "2021", "<series>": "Norway", "<y>": 81.2 }
// scene.config (all optional):
//   { "x": "x", "series": "series", "y": "y",
//     "columns": 4, "parse": null,           // set parse (e.g. "%Y-%m-%d") for date x;
//                                            // without it x is a number, or a label
//                                            // ("Jan", "Week 1") kept in row order
//     "highlight": ["Norway"], "format": ",",
//     "scale": "shared" }                    // "independent": each panel gets its own
//                                            // y-axis, labelled with its min and max
//
// With negative values the panel rule sits at zero, so a negative stretch
// reads as negative (#62).
//
// Set scene.alt in data.json — one sentence: what the chart shows and the takeaway.

STORY.register("__SCENE_ID__", function draw(mount, data, scene) {
  const cfg = scene.config || {};
  const X = cfg.x || "x", S = cfg.series || "series", Y = cfg.y || "y";
  const highlight = new Set(cfg.highlight || []);
  // Whole numbers as they are; a computed 46.6666666667 to two decimals.
  const plain = d3.format(",.2~f"), small = d3.format(",.3~r");
  const fmt = cfg.format ? d3.format(cfg.format)
    : v => v !== 0 && Math.abs(v) < 1 ? small(v) : plain(v);
  // Fall back to an ISO 8601 timestamp ("2024-01-01T00:00:00", as to_records()
  // wrote before 0.14.6), read as UTC like the format itself (#43).
  const isoT = d3.utcParse("%Y-%m-%dT%H:%M:%S");
  const iso = s => /^\d{4}-\d\d-\d\dT/.test(s) ? (isoT(s) ?? d3.isoParse(s)) : null;
  const fmtParse = cfg.parse ? d3.utcParse(cfg.parse) : null;
  const parse = fmtParse ? (s => fmtParse(s) ?? iso(s)) : null;
  // A number goes through "parse" as text ("%Y" reads 2013); failing that, a
  // whole number from 1000 to 2999 is a year, as to_records() writes a year
  // column, never 2,013 ms after 1970 (#119). Other numbers stay milliseconds.
  const yearOf = v => Number.isInteger(v) && v >= 1000 && v <= 2999 ? new Date(Date.UTC(v, 0, 1)) : null;
  const when = v => typeof v === "string" ? parse(v)
    : typeof v === "number" ? (parse(String(v)) ?? yearOf(v) ?? v) : v;
  const REDUCE = matchMedia("(prefers-reduced-motion: reduce)").matches;

  const src = data.datasets?.[scene.dataset] || [];
  // Without a parse, x is a number; any value that is not one makes every x
  // a label, placed in the order the rows give (month names, #116).
  const labels = parse || src.every(d => d[X] == null || (d[X] !== "" && !isNaN(+d[X]))) ? null
    : [...new Set(src.map(d => d[X]).filter(v => v != null).map(String))];
  const xOf = v => parse ? (v == null ? null : when(v))
    : labels ? (v == null || labels.indexOf(String(v)) < 0 ? null : labels.indexOf(String(v))) : +v;
  const raw = src
    .map(d => ({ x: xOf(d[X]), series: d[S], y: +d[Y] }))
    .filter(d => d.x != null && !isNaN(d.y) && d.series != null);
  if (!raw.length) { console.warn("[small-multiples] empty dataset:", scene.dataset); return null; }

  const bySeries = d3.group(raw, d => d.series);
  const names = [...bySeries.keys()];
  // Draw at the width the reader sees (#68): a 720-wide drawing shrunk into
  // a phone's 290 px column printed its 11 px labels at 4 px. Never wider
  // than the desktop drawing, never narrower than the floor given.
  const fitWidth = (full, min) => {
    const inner = el => {
      const cs = getComputedStyle(el);
      return el.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
    };
    // The mount's content box (the chart card pads it); an empty mount
    // centred in a grid has no width yet: use its parent's.
    const r = inner(mount) || (mount.parentElement ? inner(mount.parentElement) : 0);
    return r > 0 ? Math.round(Math.max(min, Math.min(full, r))) : full;
  };
  const gapX = 24, MIN_CELL = 120;
  let gapY = 36, cellH = 120;
  let cols = cfg.columns || Math.min(4, Math.ceil(Math.sqrt(names.length)));
  let cellW = 170;
  const natural = cols * cellW + (cols - 1) * gapX + 16;
  const W = fitWidth(natural, Math.min(natural, 260));
  if (W < natural) {
    // Fewer, narrower panels per row on a narrow screen, none under MIN_CELL.
    cols = Math.max(1, Math.min(cols, Math.floor((W - 16 + gapX) / (MIN_CELL + gapX))));
    cellW = Math.floor((W - 16 - (cols - 1) * gapX) / cols);
  }
  const rowsN = Math.ceil(names.length / cols);
  // In slides mode the chart card gets the height the text leaves, and the
  // SVG is fitted into it. Seven panels on a phone are four rows, taller
  // than the card, so the fit shrank the labels to 6.7 px. Draw the rows
  // short enough to fit instead: the labels keep their size.
  const card = mount.closest(".scene__graphic");
  if (card && document.body.classList.contains("story-mode--slides")) {
    const cs = getComputedStyle(card);
    let room = card.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom);
    for (const el of card.children) if (el !== mount && !el.contains(mount)) room -= el.offsetHeight;
    if (room > 0 && rowsN * cellH + (rowsN - 1) * gapY + 24 > room) {
      gapY = 28;
      cellH = Math.max(64, Math.floor((room - 24 - (rowsN - 1) * gapY) / rowsN));
    }
  }
  const H = rowsN * cellH + (rowsN - 1) * gapY + 24;

  const svg = d3.select(mount).append("svg")
    .attr("viewBox", `0 0 ${W} ${H}`)
    .attr("aria-hidden", "true")
    .style("width", "100%").style("height", "auto").style("display", "block");


  // A long series name (#60) ends in "…" inside its panel, full name in <title>.
  const MONO = 6.7;   // 11px monospace; holds before the web font loads
  const textLen = el => {
    // The estimate is a floor only until the web fonts are in: it is 5% wider
    // than JetBrains Mono, and cut names that fit (#107).
    const m = el.getComputedTextLength();
    return m > 0 && (!document.fonts || document.fonts.status === "loaded") ? m
      : Math.max(m, el.textContent.length * MONO);
  };
  function fitTitle(sel, max) {
    max -= 4;   // slack for a fallback glyph wider than the estimate
    const run = () => sel.each(function () {
      if (this.__whole == null) this.__whole = this.textContent;
      this.textContent = this.__whole;
      if (textLen(this) <= max) return;
      let s = this.__whole;
      while (s.length > 1 && textLen(this) > max) { s = s.slice(0, -1); this.textContent = s.trimEnd() + "…"; }
      d3.select(this).append("title").text(this.__whole);
    });
    run();
    // "loaded" can be read before a web font has started to load, and a font
    // can swap in without an event reaching us: refit on every font load and
    // whenever a label's box changes size (#64). A refit that changes nothing
    // ends where it started, so the observer does not loop.
    if (document.fonts) {
      document.fonts.ready.then(run);
      document.fonts.addEventListener("loadingdone", run);
    }
    if (typeof ResizeObserver === "function") {
      const sig = () => sel.nodes().map(n => Math.round(textLen(n))).join("|");
      let last = null;
      const ro = new ResizeObserver(() => {
        if (sig() !== last) { run(); last = sig(); }
      });
      sel.each(function () { ro.observe(this); });
    }
  }

  // Shared scales by default: honest comparison across panels. "independent"
  // gives each panel its own y-range (for series of very different sizes or
  // units) and labels that range, so the reader compares shapes, not heights.
  const independent = cfg.scale === "independent";
  const gutter = independent ? 34 : 0;
  const xDomain = d3.extent(raw, d => d.x);
  const xScale = (parse ? d3.scaleUtc() : d3.scaleLinear())
    .domain(xDomain).range([gutter, cellW - 8]);
  const yFor = rows => {
    let [lo, hi] = d3.extent(rows, d => d.y);
    if (!independent) lo = Math.min(0, lo);
    else {
      // Its own range, but never so tight that a 1% wobble fills the panel.
      const minSpan = 0.1 * Math.max(Math.abs(lo), Math.abs(hi));
      if (hi - lo < minSpan) { const mid = (hi + lo) / 2; lo = mid - minSpan / 2; hi = mid + minSpan / 2; }
      if (lo >= 0 && lo - (hi - lo) * 0.25 < 0) lo = 0;   // near zero: keep the baseline
    }
    return d3.scaleLinear().domain([lo, hi]).nice().range([cellH - 28, 8]);
  };
  const shared = yFor(raw);
  const day = !STORY.tooltip ? null : parse ? STORY.dateText(raw.map(d => new Date(d.x)))
    : labels ? i => labels[i] : d3.format("");

  names.forEach((name, i) => {
    const px = (i % cols) * (cellW + gapX) + 8;
    const py = Math.floor(i / cols) * (cellH + gapY) + 8;
    const cell = svg.append("g").attr("transform", `translate(${px},${py})`);
    const pts = bySeries.get(name).slice().sort((a, b) => a.x - b.x);
    const hero = highlight.size === 0 || highlight.has(name);
    const yScale = independent ? yFor(pts) : shared;
    const line = d3.line().x(d => xScale(d.x)).y(d => yScale(d.y)).curve(d3.curveMonotoneX);
    if (independent) {
      const [lo, hi] = yScale.domain();
      [[hi, 8], [lo, cellH - 28]].forEach(([v, y]) => cell.append("text")
        .attr("class", "annotation scale-tick")
        .attr("x", gutter - 6).attr("y", y).attr("dy", "0.32em")
        .attr("text-anchor", "end").attr("fill", "var(--ink-faint)")
        .style("font-size", "10px").text(fmt(v)));
    }

    // The rule is zero whenever zero is on the scale (#62): heights are read
    // from it, so a negative value must sit below it, not just above the floor.
    const [dLo, dHi] = yScale.domain();
    const hasZero = dLo <= 0 && 0 <= dHi;
    const base = hasZero ? yScale(0) : cellH - 28;
    cell.append("line").attr("class", hasZero ? "sm-zero" : "sm-floor")
      .attr("x1", gutter).attr("x2", cellW - 8)
      .attr("y1", base).attr("y2", base)
      .attr("stroke", hasZero && dLo < 0 ? "var(--ink-soft)" : "var(--rule)")
      .attr("stroke-opacity", hasZero && dLo < 0 ? 0.8 : 0.5);
    if (hasZero && dLo < 0 && !independent && i === 0)
      cell.append("text").attr("class", "annotation sm-zero-label")
        .attr("x", gutter + 2).attr("y", base - 4)
        .attr("fill", "var(--ink-soft)").style("font-size", "10px").text("0");

    cell.append("text").attr("class", "annotation")
      .attr("x", 0).attr("y", cellH - 10)
      .attr("font-weight", hero ? 600 : 400)
      .attr("fill", hero ? "var(--ink)" : "var(--ink-soft)")
      .text(name)
      .call(sel => fitTitle(sel, cellW - 4));

    const p = cell.append("path").datum(pts)
      .attr("fill", "none")
      .attr("stroke", hero ? "var(--accent)" : "var(--ink-faint)")
      .attr("stroke-width", hero ? 2.25 : 1.5)
      .attr("d", line);
    if (!REDUCE) {
      const total = p.node().getTotalLength();
      p.attr("stroke-dasharray", total).attr("stroke-dashoffset", total)
        .transition().duration(800).delay(i * 70).ease(d3.easeCubicOut)
        .attr("stroke-dashoffset", 0);
    }

    const last = pts[pts.length - 1];
    const ex = xScale(last.x), ey = yScale(last.y);
    cell.append("circle")
      .attr("cx", ex).attr("cy", ey).attr("r", 2.5)
      .attr("fill", hero ? "var(--accent)" : "var(--ink-faint)");
    const label = cell.append("text").attr("class", "annotation sm-end")
      .attr("x", ex).attr("y", ey - 7)
      .attr("text-anchor", "end")
      .attr("fill", hero ? "var(--accent)" : "var(--ink-faint)")
      .text(fmt(last.y));
    // The value is written over the end of the line, reaching left from the
    // last point. A line that falls into its last point runs through that
    // spot and struck the figure out (#102). So measure the line where the label
    // would cover it: the label stays where it was when the line is clear of
    // it, and otherwise goes just under the line when that is clear of the
    // rule and the name, or else above the highest part of the line it covers.
    // The height of d3.curveMonotoneX at x, between points k and k + 1.
    const at = i => [xScale(pts[i].x), yScale(pts[i].y)];
    const rise = i => { const [a, c] = at(i), [b, d] = at(i + 1); return b > a ? (d - c) / (b - a) : 0; };
    const lean = i => {                          // the curve's slope at an inner point
      const w0 = at(i)[0] - at(i - 1)[0], w1 = at(i + 1)[0] - at(i)[0], s0 = rise(i - 1), s1 = rise(i);
      const mean = w0 + w1 > 0 ? (s0 * w1 + s1 * w0) / (w0 + w1) : 0;
      return (Math.sign(s0) + Math.sign(s1)) * Math.min(Math.abs(s0), Math.abs(s1), Math.abs(mean) / 2) || 0;
    };
    const curveAt = (k, x) => {
      const [x0, y0] = at(k), [x1, y1] = at(k + 1), wide = x1 - x0, end = pts.length - 1;
      if (!(wide > 0)) return y1;
      let t0 = k > 0 ? lean(k) : null, t1 = k + 1 < end ? lean(k + 1) : null;
      if (t0 === null && t1 === null) t0 = t1 = rise(k);
      if (t0 === null) t0 = (3 * rise(k) - t1) / 2;
      if (t1 === null) t1 = (3 * rise(k) - t0) / 2;
      const u = (x - x0) / wide, v = 1 - u;
      return v * v * v * y0 + 3 * v * v * u * (y0 + t0 * wide / 3)
        + 3 * v * u * u * (y1 - t1 * wide / 3) + u * u * u * y1;
    };
    const UP = 8, GAP = 5;                       // an 11 px figure is about 8 px tall
    const place = () => {
      const from = ex - textLen(label.node()) - 3;
      // The line's reach over the label's width, from the rows themselves:
      // this curve never goes past the points it joins. Walking the drawn path
      // froze the page for seconds on a few hundred points a panel (#140).
      let hi = ey, lo = ey;
      for (let k = pts.length - 2; k >= 0; k--) {
        const x = xScale(pts[k].x), y = yScale(pts[k].y);
        if (x >= from) { hi = Math.min(hi, y); lo = Math.max(lo, y); continue; }
        const cut = curveAt(k, from);            // where the line comes in under it
        hi = Math.min(hi, cut); lo = Math.max(lo, cut);
        break;
      }
      const above = Math.min(ey - 7, hi - GAP);
      const below = Math.max(ey + 7, lo + GAP) + UP;
      const crossesRule = below - UP - 2 < base && base < below + 3;
      const clear = above === ey - 7;
      label.attr("y", clear || crossesRule || below + 3 > cellH - 21 ? above : below);
    };
    // What a reader sees on pointing at a mark (#80); "tooltip": false turns it off.
    STORY.tooltip?.(cell, pts.map(d => ({ x: xScale(d.x), y: yScale(d.y),
      text: `${name}, ${day(parse ? new Date(d.x) : d.x)}: ${fmt(d.y)}` })));
    place();
    if (document.fonts) document.fonts.ready.then(place);   // a web font changes the width
  });

  return null;
});
