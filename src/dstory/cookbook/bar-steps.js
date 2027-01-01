// recipe: bar-steps
// kind: scrolly
// summary: A sticky bar chart where each scroll step spotlights a different bar.
//
// Dataset rows: { "<label>": "Product", "<y>": -38 }   (positive or negative)
// scene.steps[i].state (optional): a bar label to spotlight, or a list of labels;
//   defaults to bar i.
// scene.config (all optional):
//   { "label": "label", "y": "value", "format": "" }   (format e.g. "+" → "+12")
//
// Set scene.alt in data.json — one sentence: what the chart shows and the takeaway.

STORY.register("__SCENE_ID__", function draw(mount, data, scene) {
  const cfg = scene.config || {};
  const L = cfg.label || "label", Y = cfg.y || "value";
  const fmt = d3.format(cfg.format || "");
  const REDUCE = matchMedia("(prefers-reduced-motion: reduce)").matches;

  const rows = (data.datasets?.[scene.dataset] || [])
    .map(d => ({ label: d[L], y: +d[Y] }))
    .filter(d => d.label != null && !isNaN(d.y));
  if (!rows.length) { console.warn("[bar-steps] empty dataset:", scene.dataset); return null; }
  const labels = rows.map(d => d.label);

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
  const W = fitWidth(520, 260), H = 380;
  const margin = { top: 24, right: 16, bottom: 36, left: 56 };
  const w = W - margin.left - margin.right, h = H - margin.top - margin.bottom;

  const svg = d3.select(mount).append("svg")
    .attr("viewBox", `0 0 ${W} ${H}`)
    .attr("width", "100%").attr("height", "100%")
    .attr("aria-hidden", "true");
  const g = svg.append("g").attr("transform", `translate(${margin.left},${margin.top})`);

  const x = d3.scaleBand().domain(labels).range([0, w]).padding(0.3);
  const yMax = d3.max(rows, d => Math.abs(d.y)) || 1;
  const hasNeg = rows.some(d => d.y < 0);
  const y = d3.scaleLinear()
    .domain(hasNeg ? [-yMax, yMax] : [0, yMax]).nice().range([h, 0]);

  g.append("line")
    .attr("x1", 0).attr("x2", w).attr("y1", y(0)).attr("y2", y(0))
    .attr("stroke", "var(--rule)").attr("stroke-opacity", 0.6);

  const bars = g.selectAll("rect.bar").data(rows).join("rect").attr("class", "bar")
    .attr("x", d => x(d.label)).attr("width", x.bandwidth())
    .attr("y", d => Math.min(y(0), y(d.y)))
    .attr("height", d => Math.abs(y(d.y) - y(0)))
    .attr("fill", "var(--ink-faint)").attr("opacity", 0.5);

  const valueLabels = g.selectAll("text.val").data(rows).join("text")
    .attr("class", "val annotation annotation--strong")
    .attr("x", d => x(d.label) + x.bandwidth() / 2)
    .attr("y", d => (d.y >= 0 ? y(d.y) - 8 : y(d.y) + 16))
    .attr("text-anchor", "middle")
    .attr("opacity", 0)
    .text(d => fmt(d.y));

  // Category labels sit at the zero line, on the side the bar does NOT
  // occupy — the standard diverging-bar treatment, and it keeps them clear
  // of the value labels at the bar ends.
  // Category names that are wider than a bar's slot alternate between two
  // rows (a narrow chart, #68). A name is shortened, its full name kept in a
  // tooltip, only when whole it would come within 6 units of the next name
  // on its row or leave the drawing (#93).
  const catW = s => Math.max(String(s).length * 6.7, 0);
  const slot = x.step();
  const stagger = d3.max(rows, d => catW(d.label)) + 6 > slot;
  const off = (i) => stagger && i % 2 ? 14 : 0;
  // The room a name has on one side: an even share of the distance to the
  // next name on its row, or all that a shorter neighbour leaves of it;
  // towards the edge of the chart, up to the edge of the drawing.
  const GAP = 6, stride = stagger ? 2 : 1;
  const mid = d => x(d.label) + x.bandwidth() / 2;
  const half = (j, edge) => {
    const even = (stride * slot - GAP) / 2;
    if (j < 0 || j >= rows.length) return Math.max(even, edge - 2);
    const theirs = catW(rows[j].label) / 2;
    return theirs < even ? stride * slot - GAP - theirs : even;
  };
  g.selectAll("text.cat").data(rows).join("text")
    .attr("class", "cat annotation")
    .attr("x", d => x(d.label) + x.bandwidth() / 2)
    .attr("y", (d, i) => (d.y >= 0 ? y(0) + 16 + off(i) : y(0) - 8 - off(i)))
    .attr("text-anchor", "middle")
    .text(d => d.label)
    .each(function (d, i) {
      const room = 2 * Math.min(half(i - stride, mid(d) + margin.left),
                                half(i + stride, w + margin.right - mid(d)));
      const full = String(d.label);
      if (catW(full) <= room) return;
      let s = full;
      while (s.length > 1 && catW(s + "…") > room) s = s.slice(0, -1);
      this.textContent = s.trimEnd() + "…";
      d3.select(this).append("title").text(full);
    });
  g.append("g")
    .call(d3.axisLeft(y).tickValues(tickValues(y, 5, fmt)).tickFormat(fmt))
    .call(s => s.select(".domain").remove())
    .selectAll("text").attr("class", "annotation");

  function spotlight(i) {
    const step = (scene.steps || [])[i];
    // state is one label, or a list of them for bars that tie (#113).
    const want = step && step.state ? [].concat(step.state).map(String) : null;
    const lit = idx => want ? want.includes(String(labels[idx])) : idx === i;
    bars.transition().duration(REDUCE ? 0 : 450).ease(d3.easeCubicOut)
      .attr("fill", (_, idx) => lit(idx) ? "var(--accent)" : "var(--ink-faint)")
      .attr("opacity", (_, idx) => lit(idx) ? 1 : 0.35);
    valueLabels.transition().duration(REDUCE ? 0 : 450)
      .attr("opacity", (_, idx) => lit(idx) ? 1 : 0);
  }

  // What a reader sees on pointing at a mark (#80); "tooltip": false turns it off.
  STORY.tooltip?.(g, rows.map(d => ({ x: x(d.label), w: x.bandwidth(),
    y: Math.min(y(0), y(d.y)), h: Math.abs(y(d.y) - y(0)), text: `${d.label}: ${fmt(d.y)}` })),
    { along: "x" });

  return { onStep(i) { spotlight(i); } };
});
