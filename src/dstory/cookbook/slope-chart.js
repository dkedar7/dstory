// recipe: slope-chart
// kind: simple
// summary: Two-period comparison — what rose, what fell, and by how much, with direct labels.
//
// Dataset rows: { "<label>": "Product", "<start>": 42, "<end>": 61 }
// scene.config (all optional):
//   { "label": "label", "start": "start", "end": "end",
//     "start_label": "2020", "end_label": "2024",
//     "highlight": ["Product"], "format": "," }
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

  const rows = (data.datasets?.[scene.dataset] || [])
    .map(d => ({ label: d[L], start: +d[S], end: +d[E] }))
    .filter(d => d.label != null && !isNaN(d.start) && !isNaN(d.end));
  if (!rows.length) { console.warn("[slope-chart] empty dataset:", scene.dataset); return null; }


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
  const W = fitWidth(720, 260), H = Math.max(360, rows.length * 44 + 96);
  const svg = d3.select(mount).append("svg")
    .attr("viewBox", `0 0 ${W} ${H}`)
    .attr("aria-hidden", "true")
    .style("width", "100%").style("height", "auto").style("display", "block");
  // On a narrow drawing (a phone) the names are printed once, on the right,
  // and the left shows only the values: two columns of names left a sliver
  // for the slopes (#68).
  const NARROW = W < 480;
  // 0.35 on a desktop drawing: at 0.3, "Wholesale and Retail Trade  1,000" was cut
  // beside slopes with room to spare (#107).
  const MAX_SIDE = Math.round(W * (NARROW ? 0.55 : W >= 600 ? 0.35 : 0.4));
  // A side is the label + 10 (gap to the dot) + 4 (edge) + 4 (fitText's slack)
  // + 2, so a label that measured as fitting is never shortened (#64).
  const side = (texts, wt) => Math.min(MAX_SIDE, Math.max(NARROW ? 36 : 80,
    Math.ceil(measure(svg, texts, wt)) + 20));
  const margin = { top: 48, bottom: 24,
                   left: NARROW ? side(rows.map(d => fmt(d.start)), highlight.size ? 600 : 400)
                     : side(rows.map(d => `${d.label}  ${fmt(d.start)}`), highlight.size ? 600 : 400),
                   right: side(rows.map(d => `${fmt(d.end)}  ${d.label}`), 600) };
  const w = W - margin.left - margin.right, h = H - margin.top - margin.bottom;
  const g = svg.append("g").attr("transform", `translate(${margin.left},${margin.top})`);

  const y = d3.scaleLinear()
    .domain([
      Math.min(0, d3.min(rows, d => Math.min(d.start, d.end))),
      d3.max(rows, d => Math.max(d.start, d.end)),
    ]).nice().range([h, 0]);

  // Period rails + headers
  for (const [px, name] of [[0, cfg.start_label || "Before"], [w, cfg.end_label || "After"]]) {
    g.append("line").attr("x1", px).attr("x2", px).attr("y1", 0).attr("y2", h)
      .attr("stroke", "var(--rule)").attr("stroke-opacity", 0.5);
    g.append("text").attr("class", "annotation").attr("x", px).attr("y", -20)
      .attr("text-anchor", "middle").attr("font-weight", 600).text(name);
  }

  const lit = d => highlight.size === 0 || highlight.has(d.label);
  const color = d => lit(d) ? "var(--accent)" : "var(--ink-faint)";
  // Only the lines and dots of the other series are muted. Their labels stay
  // at full opacity in --ink-soft: at 55% a label was under 3:1 against the
  // card, and a label nobody can read is not a label (#90). The highlighted
  // series keeps the accent and the heavier weight, so it still stands out.
  const emphasis = d => lit(d) ? 1 : 0.55;

  // Dodge label rows that would overlap, keeping their order and keeping
  // them inside [top, bottom]. Labels pushed down past the bottom (four
  // countries that all start near zero) are pulled back up, and the ones
  // above them move up in turn (#125). The chart is at least 44 px a row
  // tall, so `gap` always fits; if it ever did not, the rows share the room.
  function dodge(values, gap, top, bottom) {
    const idx = values.map((v, i) => ({ v, i })).sort((a, b) => a.v - b.v);
    for (let k = 1; k < idx.length; k++) {
      if (idx[k].v - idx[k - 1].v < gap) idx[k].v = idx[k - 1].v + gap;
    }
    const n = idx.length;
    if (n && idx[n - 1].v > bottom) {
      idx[n - 1].v = bottom;
      for (let k = n - 2; k >= 0; k--) {
        if (idx[k + 1].v - idx[k].v < gap) idx[k].v = idx[k + 1].v - gap;
      }
    }
    if (n > 1 && idx[0].v < top) {
      const step = (bottom - top) / (n - 1);
      idx.forEach((d, k) => { d.v = top + k * Math.min(gap, step); });
    }
    const out = new Array(values.length);
    idx.forEach(d => { out[d.i] = d.v; });
    return out;
  }
  // A label is centred on its y (dy 0.32em): 8 px into the bottom margin is
  // still on the card, and -4 keeps it clear of the period headers.
  const startLabelY = dodge(rows.map(d => y(d.start)), 16, -4, h + 8);
  const endLabelY   = dodge(rows.map(d => y(d.end)), 16, -4, h + 8);

  const slope = g.selectAll("g.slope").data(rows).join("g").attr("class", "slope");
  slope.append("line")
    .attr("x1", 0).attr("y1", d => y(d.start))
    .attr("x2", REDUCE ? w : 0).attr("y2", d => y(REDUCE ? d.end : d.start))
    .attr("stroke", color).attr("stroke-width", 2).attr("opacity", emphasis)
    .transition().duration(REDUCE ? 0 : 800).ease(d3.easeCubicOut)
    .attr("x2", w).attr("y2", d => y(d.end));
  slope.append("circle").attr("cx", 0).attr("cy", d => y(d.start)).attr("r", 3.5)
    .attr("fill", color).attr("opacity", emphasis);
  slope.append("circle").attr("cx", w).attr("cy", d => y(d.end)).attr("r", 3.5)
    .attr("fill", color).attr("opacity", 0)
    .transition().delay(REDUCE ? 0 : 700).duration(200).attr("opacity", emphasis);

  slope.append("text").attr("class", "annotation")
    .attr("x", -10).attr("y", (d, i) => startLabelY[i]).attr("dy", "0.32em")
    .attr("text-anchor", "end")
    .attr("font-weight", d => highlight.size && lit(d) ? 600 : 400)
    .text(d => NARROW ? fmt(d.start) : `${d.label}  ${fmt(d.start)}`)
    .call(sel => NARROW ? sel
      : fitText(sel, "left", d => d.label, (d, n) => `${n}  ${fmt(d.start)}`));
  slope.append("text").attr("class", d => lit(d) ? "annotation annotation--strong" : "annotation")
    .attr("x", w + 10).attr("y", (d, i) => endLabelY[i]).attr("dy", "0.32em")
    .attr("opacity", 0)
    .text(d => `${fmt(d.end)}  ${d.label}`)
    .call(sel => fitText(sel, "right", d => d.label, (d, n) => `${fmt(d.end)}  ${n}`))
    .transition().delay(REDUCE ? 0 : 750).duration(300).attr("opacity", 1);

  // What a reader sees on pointing at a mark (#80); "tooltip": false turns it off.
  STORY.tooltip?.(g, rows.flatMap(d => [[0, d.start], [w, d.end]].map(([px, v]) => ({
    x: px, y: y(v), text: `${d.label}\n${cfg.start_label || "Before"}: ${fmt(d.start)}\n` +
      `${cfg.end_label || "After"}: ${fmt(d.end)}` }))));
  return null;
});
