// recipe: range-dots
// kind: simple
// summary: Dumbbell rows — a before→after range per category, sorted by change.
//
// Dataset rows: { "<label>": "Norway", "<start>": 74.2, "<end>": 81.2 }
// scene.config (all optional):
//   { "label": "label", "start": "start", "end": "end",
//     "start_label": "1990", "end_label": "2020",
//     "highlight": ["Norway"], "format": ",", "sort": "delta" }
//   sort: "delta" (by change in units, the default) | "pct" (by percent change;
//   a row that starts at or below zero goes last) | "end" | "none"
//
// Set scene.alt in data.json — one sentence: what the chart shows and the takeaway.

STORY.register("__SCENE_ID__", function draw(mount, data, scene) {
  const cfg = scene.config || {};
  const L = cfg.label || "label", S = cfg.start || "start", E = cfg.end || "end";
  const highlight = new Set(cfg.highlight || []);
  // Whole numbers as they are; a computed 46.6666666667 to two decimals.
  const plain = d3.format(",.2~f"), small = d3.format(",.3~r");
  const fmt = cfg.format ? d3.format(cfg.format)
    : v => v !== 0 && Math.abs(v) < 1 ? small(v) : plain(v);
  const REDUCE = matchMedia("(prefers-reduced-motion: reduce)").matches;

  let rows = (data.datasets?.[scene.dataset] || [])
    .map(d => ({ label: d[L], start: +d[S], end: +d[E] }))
    .filter(d => d.label != null && !isNaN(d.start) && !isNaN(d.end));
  if (!rows.length) { console.warn("[range-dots] empty dataset:", scene.dataset); return null; }

  const sort = cfg.sort || "delta";
  if (sort === "delta") rows = rows.slice().sort((a, b) => (b.end - b.start) - (a.end - a.start));
  else if (sort === "pct") {
    const pct = d => d.start > 0 ? (d.end - d.start) / d.start : -Infinity;
    rows = rows.slice().sort((a, b) => pct(b) - pct(a));
  }
  else if (sort === "end") rows = rows.slice().sort((a, b) => b.end - a.end);

  const rowH = 36;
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
  const W = fitWidth(720, 260), H = rows.length * rowH + 88;
  const svg = d3.select(mount).append("svg")
    .attr("viewBox", `0 0 ${W} ${H}`)
    .attr("aria-hidden", "true")
    .style("width", "100%").style("height", "auto").style("display", "block");
  // The row labels' margin: what the longest label needs, at least 150 on a
  // desktop drawing (60 on a narrow one) and up to 40% of the width. A fixed
  // 150 cut "Mining and Extraction" beside a chart with room to spare (#107).
  // A label still too long ends in "…" with the full name in a <title>.
  const MONO = 6.7;
  const labelW = s => {
    const t = svg.append("text").attr("class", "annotation").attr("font-weight", 600).text(s);
    const m = t.node().getComputedTextLength();
    // The estimate is a floor only until the web fonts are in (#107).
    const n = m > 0 && (!document.fonts || document.fonts.status === "loaded") ? m
      : Math.max(m, String(s).length * MONO);
    t.remove();
    return n;
  };
  const longest = d3.max(rows, d => labelW(d.label)) || 0;
  const left = Math.round(Math.min(W * 0.4, Math.max(W >= 720 ? 150 : 60, longest + 18)));
  const margin = { top: 48, right: W >= 720 ? 64 : 48, bottom: 32, left };
  const w = W - margin.left - margin.right;
  const g = svg.append("g").attr("transform", `translate(${margin.left},${margin.top})`);

  const x = d3.scaleLinear()
    .domain([
      d3.min(rows, d => Math.min(d.start, d.end)),
      d3.max(rows, d => Math.max(d.start, d.end)),
    ]).nice().range([0, w]);
  // A falling row's value sits left of its end dot. When that dot is at the
  // left edge, the value would print over the row label ("Dayt10n", #61), so
  // the plot starts far enough in to hold the widest such value.
  {
    const probe = svg.append("text").attr("class", "annotation annotation--strong")
      .attr("x", -9999).attr("y", -9999);
    const widthOf = s => { probe.text(s); return Math.max(probe.node().getComputedTextLength(), s.length * 6.7); };
    let pad = 0;
    for (const d of rows) {
      if (d.end >= d.start) continue;
      const need = widthOf(fmt(d.end)) + 16 - x(d.end);
      if (need > pad) pad = need;
    }
    probe.remove();
    if (pad > 0) x.range([Math.min(pad, w / 3), w]);
  }
  const y = (_, i) => i * rowH + rowH / 2;

  g.append("g").attr("transform", `translate(0,${rows.length * rowH + 8})`)
    .call(d3.axisBottom(x).tickValues(tickValues(x, Math.max(2, Math.min(6, Math.floor(w / 70))), fmt)).tickFormat(fmt))
    .call(s => s.select(".domain").remove())
    .selectAll("text").attr("class", "annotation");

  // Start/end key, top-right.
  const keyW = 89 + String(cfg.end_label || "after").length * MONO;
  const key = g.append("g")
    .attr("transform", `translate(${Math.max(-margin.left + 8, Math.min(w - 150, w + margin.right - 4 - keyW))},-28)`);
  key.append("circle").attr("cx", 0).attr("r", 4.5)
    .attr("fill", "none").attr("stroke", "var(--ink-soft)").attr("stroke-width", 1.5);
  key.append("text").attr("class", "annotation").attr("x", 9).attr("dy", "0.32em")
    .text(cfg.start_label || "before");
  key.append("circle").attr("cx", 80).attr("r", 4.5).attr("fill", "var(--accent)");
  key.append("text").attr("class", "annotation").attr("x", 89).attr("dy", "0.32em")
    .text(cfg.end_label || "after");

  const lit = d => highlight.size === 0 || highlight.has(d.label);
  const row = g.selectAll("g.row").data(rows).join("g").attr("class", "row")
    .attr("transform", (d, i) => `translate(0,${y(d, i)})`);
  // Only the line and dots of the other rows are muted. The name and the
  // value stay at full opacity in --ink-soft: dimmed with the row they were
  // under 2:1 against the card (#90). The highlighted rows keep the accent
  // and the heavier weight.
  const marks = row.append("g").attr("class", "row__marks")
    .attr("opacity", d => lit(d) ? 1 : 0.45);

  row.append("text").attr("class", "annotation")
    .attr("x", -12).attr("dy", "0.32em").attr("text-anchor", "end")
    .attr("font-weight", d => highlight.has(d.label) ? 600 : 400)
    .text(d => d.label)
    .each(function (d) {
      const room = margin.left - 16;
      if (labelW(d.label) <= room) return;
      let s = String(d.label);
      while (s.length > 1 && labelW(s + "…") > room) s = s.slice(0, -1);
      this.textContent = s.trimEnd() + "…";
      d3.select(this).append("title").text(d.label);
    });

  marks.append("line")
    .attr("x1", d => x(d.start)).attr("x2", d => x(REDUCE ? d.end : d.start))
    .attr("stroke", "var(--ink-faint)").attr("stroke-width", 2)
    .transition().duration(REDUCE ? 0 : 700).delay((_, i) => REDUCE ? 0 : i * 60)
    .ease(d3.easeCubicOut)
    .attr("x2", d => x(d.end));

  marks.append("circle")
    .attr("cx", d => x(d.start)).attr("r", 4.5)
    .attr("fill", "var(--bg)").attr("stroke", "var(--ink-soft)").attr("stroke-width", 1.5);
  marks.append("circle")
    .attr("cx", d => x(REDUCE ? d.end : d.start)).attr("r", 4.5)
    .attr("fill", "var(--accent)")
    .transition().duration(REDUCE ? 0 : 700).delay((_, i) => REDUCE ? 0 : i * 60)
    .ease(d3.easeCubicOut)
    .attr("cx", d => x(d.end));

  row.append("text").attr("class", d => lit(d) ? "annotation annotation--strong" : "annotation")
    .attr("x", d => x(d.end) + (d.end >= d.start ? 10 : -10))
    .attr("text-anchor", d => (d.end >= d.start ? "start" : "end"))
    .attr("dy", "0.32em").attr("opacity", 0)
    .text(d => fmt(d.end))
    .transition().delay((_, i) => REDUCE ? 0 : i * 60 + 650).duration(250)
    .attr("opacity", 1);

  // What a reader sees on pointing at a mark (#80); "tooltip": false turns it off.
  STORY.tooltip?.(g, rows.map((d, i) => ({ x: Math.min(x(d.start), x(d.end)), y: y(d, i),
    w: Math.abs(x(d.end) - x(d.start)) || 1, h: 2, text: `${d.label}\n${cfg.start_label || "before"}: ${fmt(d.start)}\n` +
      `${cfg.end_label || "after"}: ${fmt(d.end)}` })), { along: "y" });
  return null;
});
