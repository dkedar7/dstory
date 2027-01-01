// recipe: bump-chart
// kind: simple
// summary: Rank over time — who overtook whom, with end labels and a highlight set.
//
// Dataset rows (long format): { "<x>": "2021", "<series>": "Python", "<y>": 48.2 }
// Rank is computed per period from <y> (1 = highest value).
// scene.config (all optional):
//   { "x": "period", "series": "name", "y": "value", "highlight": ["Python"] }
// The palette has 7 colors. Without a highlight and with more than 7 series,
// the 7 best-ranked in the last period keep their color and the rest are
// drawn thin and grey (each still labeled), so no two lines share a color.
//
// Labels size their margins; a very long name ends in "…" (full name on hover).
//
// Set scene.alt in data.json — one sentence: what the chart shows and the takeaway.

STORY.register("__SCENE_ID__", function draw(mount, data, scene) {
  const cfg = scene.config || {};
  const X = cfg.x || "period", S = cfg.series || "name", Y = cfg.y || "value";
  const highlight = new Set(cfg.highlight || []);
  const REDUCE = matchMedia("(prefers-reduced-motion: reduce)").matches;

  const raw = (data.datasets?.[scene.dataset] || [])
    .map(d => ({ x: String(d[X]), series: d[S], y: +d[Y] }))
    .filter(d => d.series != null && !isNaN(d.y));
  if (!raw.length) { console.warn("[bump-chart] empty dataset:", scene.dataset); return null; }

  // Rank within each period (1 = highest value).
  const periods = [...new Set(raw.map(d => d.x))];
  for (const p of periods) {
    const inP = raw.filter(d => d.x === p).sort((a, b) => b.y - a.y);
    inP.forEach((d, i) => { d.rank = i + 1; });
  }
  const bySeries = d3.group(raw, d => d.series);
  const nRanks = d3.max(raw, d => d.rank);


  // Long category names (#60): margins are sized from the measured labels,
  // up to a cap; a label still too long ends in "…" with the full name in a
  // <title>. Measured in SVG units; falls back to an estimate while hidden.
  // Annotations are 11px monospace: 0.6em a character. The larger of that and
  // the measured width holds even before the web font has loaded.
  const MONO = 6.7;
  const textLen = el => {
    // The estimate is a floor only until the web fonts are in: it is 5% wider
    // than JetBrains Mono, and cut names that fit (#107).
    const m = el.getComputedTextLength();
    return m > 0 && (!document.fonts || document.fonts.status === "loaded") ? m
      : Math.max(m, el.textContent.length * MONO);
  };
  function measure(svgSel, texts, weight) {
    const t = svgSel.append("text").attr("class", "annotation")
      .attr("font-weight", weight || 400).attr("x", -9999).attr("y", -9999);
    const out = texts.map(s => { t.text(s); return textLen(t.node()); });
    t.remove();
    return out.length ? Math.max(...out) : 0;
  }
  // build(name) makes the label text; only the name part is shortened.
  // Fit again once the web fonts load: the fallback font measures differently.
  // side is "left" or "right": the label's margin. A label that does not fit
  // first widens the chart's viewBox on its side, up to MAX_SIDE, so a font
  // that loads wider than it measured never cuts a name that fits (#64);
  // only past the cap is the name shortened.
  const extra = { left: 0, right: 0 };
  function fitText(sel, side, name, build) {
    const room = () => margin[side] - 15 + extra[side];   // 10 gap + 4 edge + 1 slack
    const run = () => sel.each(function (d) {
      if (this.__whole == null) this.__whole = this.textContent;
      this.textContent = this.__whole;              // also drops an old <title>
      const need = textLen(this) - room();
      if (need <= 0) return;
      const grow = Math.min(need + 2, MAX_SIDE - margin[side] - extra[side]);
      if (grow > 0) {
        extra[side] += grow;
        svg.attr("viewBox", `${-extra.left} 0 ${W + extra.left + extra.right} ${H}`);
      }
      if (textLen(this) <= room()) return;
      const full = String(name(d));
      let s = full;
      while (s.length > 1 && textLen(this) > room()) {
        s = s.slice(0, -1);
        this.textContent = build(d, s.trimEnd() + "…");
      }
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
  const W = fitWidth(720, 260), H = Math.max(320, nRanks * 44 + 80);
  const svg = d3.select(mount).append("svg")
    .attr("viewBox", `0 0 ${W} ${H}`)
    .attr("aria-hidden", "true")
    .style("width", "100%").style("height", "auto").style("display", "block");
  // On a narrow drawing (a phone) the names are printed once, on the right,
  // and the left shows only the starting rank: two columns of names left a
  // sliver for the lines (#68).
  const NARROW = W < 480;
  // 0.35 on a desktop drawing: at 0.3, "Wholesale and Retail Trade  1,000" was cut
  // beside slopes with room to spare (#107).
  const MAX_SIDE = Math.round(W * (NARROW ? 0.55 : W >= 600 ? 0.35 : 0.4));
  // A side is the label + 10 (gap to the dot) + 4 (edge) + 4 (fitText's slack)
  // + 2, so a label that measured as fitting is never shortened (#64).
  const ends = (pick) => [...bySeries.values()].map(pts => {
    const s = pts.slice().sort((a, b) => periods.indexOf(a.x) - periods.indexOf(b.x));
    const p = pick(s);
    return `${p.rank}. ${p.series}`;
  });
  const side = texts => Math.min(MAX_SIDE, Math.max(NARROW ? 30 : 60,
    Math.ceil(measure(svg, texts, 600)) + 20));
  const margin = { top: 24, right: side(ends(s => s[s.length - 1])), bottom: 36,
                   left: NARROW ? side([...bySeries.values()].map(() => `${nRanks}.`))
                     : side(ends(s => s[0])) };
  const w = W - margin.left - margin.right, h = H - margin.top - margin.bottom;
  const g = svg.append("g").attr("transform", `translate(${margin.left},${margin.top})`);

  const x = d3.scalePoint().domain(periods).range([0, w]);
  const y = d3.scalePoint().domain(d3.range(1, nRanks + 1)).range([0, h]);

  g.append("g").attr("transform", `translate(0,${h + 16})`)
    // Every period that has room for its label: on a narrow chart, every
    // k-th one, always keeping the first and the last.
    .call(d3.axisBottom(x).tickSize(0).tickValues((() => {
      const wide = d3.max(periods, p => String(p).length) * 6.7 + 12;
      const k = Math.max(1, Math.ceil(wide / Math.max(1, x.step())));
      const keep = periods.map((_, i) => i).filter(i => i % k === 0);
      const last = periods.length - 1;
      if (keep[keep.length - 1] !== last) {
        if (keep.length > 1 && last - keep[keep.length - 1] < k) keep.pop();
        keep.push(last);
      }
      return keep.map(i => periods[i]);
    })()))
    .call(s => s.select(".domain").remove())
    .selectAll("text").attr("class", "annotation");

  const MAX_COLORS = 7;   // var(--cat-1)..var(--cat-7)
  const seriesNames = [...bySeries.keys()];
  let colored = new Set(seriesNames);
  if (!highlight.size && seriesNames.length > MAX_COLORS) {
    // The 7 best-ranked in the last period keep a color; the rest go grey (#52).
    const lastRank = s => bySeries.get(s).find(d => d.x === periods[periods.length - 1])?.rank
      ?? Infinity;
    colored = new Set([...seriesNames].sort((a, b) => lastRank(a) - lastRank(b)
      || seriesNames.indexOf(a) - seriesNames.indexOf(b)).slice(0, MAX_COLORS));
    console.warn(`[bump-chart] ${seriesNames.length} series but the palette has ${MAX_COLORS} ` +
      `colors; ${seriesNames.filter(s => !colored.has(s)).join(", ")} are drawn grey. ` +
      `Set config.highlight to choose which series stand out.`);
  }
  const emphasized = s => highlight.size ? highlight.has(s) : colored.has(s);
  const colorIndex = new Map(seriesNames.filter(s => colored.has(s)).map((s, i) => [s, i]));
  const color = s => emphasized(s)
    ? (highlight.size ? "var(--accent)" : `var(--cat-${colorIndex.get(s) + 1})`)
    : "var(--ink-faint)";

  const line = d3.line()
    .x(d => x(d.x)).y(d => y(d.rank)).curve(d3.curveMonotoneX);

  for (const [name, points] of bySeries) {
    points.sort((a, b) => periods.indexOf(a.x) - periods.indexOf(b.x));
    const p = g.append("path").datum(points)
      .attr("fill", "none")
      .attr("stroke", color(name))
      .attr("stroke-width", emphasized(name) ? 3 : 1.5)
      .attr("opacity", emphasized(name) ? 1 : 0.45)
      .attr("d", line);
    if (!REDUCE) {
      const total = p.node().getTotalLength();
      p.attr("stroke-dasharray", total).attr("stroke-dashoffset", total)
        .transition().duration(1000).ease(d3.easeCubicOut).attr("stroke-dashoffset", 0);
    }
    g.selectAll(null).data(points).join("circle")
      .attr("cx", d => x(d.x)).attr("cy", d => y(d.rank)).attr("r", 4)
      .attr("fill", color(name)).attr("opacity", emphasized(name) ? 1 : 0.45);

    // The line and dots of a series that is not emphasised are muted; its
    // labels are not. They are --ink-soft at full opacity, lighter in weight
    // only: at 60% they were under 4.5:1 in every theme (#90).
    const first = points[0], lastP = points[points.length - 1];
    g.append("text").attr("class", "annotation")
      .attr("x", x(first.x) - 10).attr("y", y(first.rank)).attr("dy", "0.32em")
      .attr("text-anchor", "end")
      .attr("font-weight", emphasized(name) ? 600 : 400)
      .text(NARROW ? `${first.rank}.` : `${first.rank}. ${name}`)
      .call(sel => NARROW ? sel
        : fitText(sel, "left", () => name, (_, n) => `${first.rank}. ${n}`));
    g.append("text").attr("class", "annotation")
      .attr("x", x(lastP.x) + 10).attr("y", y(lastP.rank)).attr("dy", "0.32em")
      .attr("font-weight", emphasized(name) ? 600 : 400)
      .text(`${lastP.rank}. ${name}`)
      .call(sel => fitText(sel, "right", () => name, (_, n) => `${lastP.rank}. ${n}`));
  }
  // What a reader sees on pointing at a mark (#80); "tooltip": false turns it off.
  const num = d3.format(",.2~f");
  STORY.tooltip?.(g, [...bySeries].flatMap(([name, points]) => points.map(d => ({
    x: x(d.x), y: y(d.rank), text: `${name}, ${d.x}\n${num(d.y)} (number ${d.rank})` }))));
  return null;
});
