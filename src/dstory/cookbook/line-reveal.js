// recipe: line-reveal
// kind: simple
// summary: A line chart that draws itself in, with direct end-labeling and an optional annotation.
//
// Dataset rows: { "<x>": "2024-01-15", "<y>": 1234 }   (x parses as %Y-%m-%d by default;
// a whole-number year such as 2024 is read as that year)
// scene.config (all optional):
//   { "x": "date", "y": "value", "parse": "%Y-%m-%d", "format": ",.2f" }
// "parse": null says x is not a date: numbers go on a linear scale, and
// anything else ("Jan", "Week 1", "FY24") is a label, drawn in row order (#116).
// Without "format", numbers below 1,000 print as plain decimals ("0.22") and
// larger ones compactly ("4.2M", "1.5B"); never an SI "m" for milli (#66).
// The y axis always includes 0 and every value, so negatives are drawn (#55).
// scene.annotation (optional): { "x": "2024-03-15", "y": 4200000, "text": "The spike" }
//
// Set scene.alt in data.json — one sentence: what the chart shows and the takeaway.

STORY.register("__SCENE_ID__", function draw(mount, data, scene) {
  const cfg = scene.config || {};
  const X = cfg.x || "date", Y = cfg.y || "value";
  const FMT = cfg.parse || "%Y-%m-%d";
  // Fall back to an ISO 8601 timestamp ("2024-01-01T00:00:00", as to_records()
  // wrote before 0.14.6), read as UTC like the format itself (#43).
  const isoT = d3.utcParse("%Y-%m-%dT%H:%M:%S");
  const iso = s => /^\d{4}-\d\d-\d\dT/.test(s) ? (isoT(s) ?? d3.isoParse(s)) : null;
  const fmtParse = d3.utcParse(FMT);
  const parse = s => fmtParse(s) ?? iso(s);
  // A number goes through "parse" as text ("%Y" reads 2013); failing that, a
  // whole number from 1000 to 2999 is a year, as to_records() writes a year
  // column, never 2,013 ms after 1970 (#119). Other numbers stay milliseconds.
  const yearOf = v => Number.isInteger(v) && v >= 1000 && v <= 2999 ? new Date(Date.UTC(v, 0, 1)) : null;
  const when = v => typeof v === "string" ? parse(v)
    : typeof v === "number" ? (parse(String(v)) ?? yearOf(v) ?? v) : v;
  const src = data.datasets?.[scene.dataset] || [];
  // "time", "number" or "label": what x is. Labels keep the rows' order.
  const KIND = cfg.parse !== null ? "time"
    : src.every(d => d[X] == null || (d[X] !== "" && !isNaN(+d[X]))) ? "number" : "label";
  const labels = KIND === "label" ? [...new Set(src.map(d => d[X]).filter(v => v != null).map(String))] : [];
  const xOf = v => v == null ? null : KIND === "time" ? when(v)
    : KIND === "number" ? +v : (labels.indexOf(String(v)) >= 0 ? labels.indexOf(String(v)) : null);
  let fmt = cfg.format ? d3.format(cfg.format) : null;
  const REDUCE = matchMedia("(prefers-reduced-motion: reduce)").matches;

  const rows = src.map(d => ({ x: xOf(d[X]), y: +d[Y] }))
    .filter(d => d.x != null && !isNaN(d.y));
  if (!rows.length) {
    if (src.length) console.warn(`[line-reveal] ${src.length} rows in dataset ${scene.dataset}, none with a ${X} that parses as ${FMT} and a numeric ${Y}: e.g. ${JSON.stringify(src[0])}`);
    else console.warn("[line-reveal] empty dataset:", scene.dataset);
    return null;
  }

  if (!fmt) {
    // ",.2s" printed 0.22 as "220m", read as millions (#66).
    const big = d3.max(rows, d => Math.abs(d.y)) >= 1000;
    const si = d3.format(".3~s"), plain = d3.format(",.3~r");
    fmt = big ? (v => si(v).replace(/G$/, "B")) : plain;
  }

  // Axis values whose labels differ (#145): on 0 to 3 in whole numbers, five
  // ticks would print 1 at both 0.5 and 1, so fewer are drawn.
  const tickValues = (scale, n, f) => {
    for (let k = n; k > 0; k--) {
      const t = scale.ticks(k);
      if (new Set(t.map(f)).size === t.length) return t;
    }
    return scale.ticks(n).filter((v, i, t) => !i || f(v) !== f(t[i - 1]));
  };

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
  const W = fitWidth(720, 260), H = Math.round(Math.max(280, Math.min(400, W * 0.75)));
  const margin = { top: 24, right: 88, bottom: 36, left: 56 };
  const w = W - margin.left - margin.right, h = H - margin.top - margin.bottom;

  const svg = d3.select(mount).append("svg")
    .attr("viewBox", `0 0 ${W} ${H}`)
    .attr("aria-hidden", "true")
    .style("width", "100%").style("height", "auto").style("display", "block");
  const g = svg.append("g").attr("transform", `translate(${margin.left},${margin.top})`);

  const x = (KIND === "time" ? d3.scaleUtc() : d3.scaleLinear())
    .domain(d3.extent(rows, d => d.x)).range([0, w]);
  // Always include 0, and every value: a negative stretch must be drawn,
  // not run off the bottom of the chart (#55).
  const [lo, hi] = d3.extent(rows, d => d.y);
  const y = d3.scaleLinear().domain([Math.min(0, lo), Math.max(0, hi)]).nice().range([h, 0]);
  if (y.domain()[0] === y.domain()[1]) y.domain([0, 1]);

  g.append("g")
    .call(d3.axisLeft(y).tickValues(tickValues(y, 4, fmt)).tickSize(-w).tickFormat(""))
    .call(s => s.select(".domain").remove())
    .selectAll("line").attr("stroke", "var(--rule)").attr("stroke-opacity", 0.3);
  const xAxis = d3.axisBottom(x);
  if (KIND === "label") {
    // As many labels as fit, counted back from the last: the latest period
    // is the one the text is about.
    const widest = d3.max(labels, s => s.length) * 7 + 14;
    const every = Math.max(1, Math.ceil(labels.length / Math.max(2, Math.floor(w / widest))));
    xAxis.tickValues(d3.range(labels.length).filter(i => (labels.length - 1 - i) % every === 0))
      .tickFormat(i => labels[i]);
  } else xAxis.ticks(Math.max(2, Math.min(6, Math.floor(w / 90))));
  g.append("g").attr("transform", `translate(0,${h})`)
    .call(xAxis)
    .call(s => s.select(".domain").remove())
    .selectAll("text").attr("class", "annotation");
  g.append("g")
    .call(d3.axisLeft(y).tickValues(tickValues(y, 4, fmt)).tickFormat(fmt))
    .call(s => s.select(".domain").remove())
    .selectAll("text").attr("class", "annotation");

  if (lo < 0 && hi > 0)       // the data crosses zero: draw the zero line
    g.append("line").attr("class", "line-reveal__zero")
      .attr("x1", 0).attr("x2", w).attr("y1", y(0)).attr("y2", y(0))
      .attr("stroke", "var(--ink-soft)").attr("stroke-width", 1);

  const line = d3.line().x(d => x(d.x)).y(d => y(d.y)).curve(d3.curveMonotoneX);
  const path = g.append("path").datum(rows)
    .attr("fill", "none").attr("stroke", "var(--accent)").attr("stroke-width", 2.5)
    .attr("d", line);

  const total = path.node().getTotalLength();
  path.attr("stroke-dasharray", total).attr("stroke-dashoffset", REDUCE ? 0 : total)
    .transition().duration(REDUCE ? 0 : 1200).ease(d3.easeCubicOut)
    .attr("stroke-dashoffset", 0);

  const last = rows[rows.length - 1];
  g.append("text").attr("class", "annotation annotation--strong")
    .attr("x", x(last.x) + 8).attr("y", y(last.y)).attr("dy", "0.32em")
    .attr("opacity", 0).text(fmt(last.y))
    .transition().delay(REDUCE ? 0 : 1100).duration(400).attr("opacity", 1);

  const a = scene.annotation;
  if (a && a.text) {
    const ax = xOf(a.x);
    g.append("circle").attr("cx", x(ax)).attr("cy", y(+a.y)).attr("r", 0)
      .attr("fill", "var(--accent)")
      .transition().delay(REDUCE ? 0 : 1200).duration(400).attr("r", 5);
    g.append("text").attr("class", "annotation annotation--strong")
      .attr("x", x(ax)).attr("y", y(+a.y) - 14).attr("text-anchor", "middle")
      .attr("opacity", 0).text(a.text)
      .transition().delay(REDUCE ? 0 : 1400).duration(400).attr("opacity", 1);
  }
  // What a reader sees on pointing at a mark (#80); "tooltip": false turns it off.
  if (STORY.tooltip) {
    const exact = cfg.format ? fmt : v => d3.format(v !== 0 && Math.abs(v) < 1 ? ",.3~r" : ",.2~f")(v);
    const day = KIND === "time" ? STORY.dateText(rows.map(d => d.x))
      : KIND === "label" ? i => labels[i] : d3.format("");
    STORY.tooltip(g, rows.map(d => ({ x: x(d.x), y: y(d.y), text: `${day(d.x)}: ${exact(d.y)}` })),
      { along: "x" });
  }
  return null;
});
