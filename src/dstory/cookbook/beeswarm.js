// recipe: beeswarm
// kind: simple
// summary: Every data point visible — a distribution along one axis, optionally colored by group.
//
// Dataset rows: { "<label>": "Norway", "<value>": 81.2, "<group>": "Europe" }   (group optional)
// scene.config (all optional):
//   { "value": "value", "label": "label", "group": "group",
//     "radius": 5, "format": ",", "axis_label": "Life expectancy (years)",
//     "annotate": ["Norway", "Chad"] }
// The palette has 7 colors. With more than 7 groups, the 7 largest keep their
// color and the rest are drawn grey as "Other", so no two groups share a color.
//
// Set scene.alt in data.json — one sentence: what the chart shows and the takeaway.

STORY.register("__SCENE_ID__", function draw(mount, data, scene) {
  const cfg = scene.config || {};
  const V = cfg.value || "value", L = cfg.label || "label", G = cfg.group || "group";
  const R = cfg.radius || 5;
  // Whole numbers as they are; a computed 46.6666666667 to two decimals.
  const plain = d3.format(",.2~f"), small = d3.format(",.3~r");
  const fmt = cfg.format ? d3.format(cfg.format)
    : v => v !== 0 && Math.abs(v) < 1 ? small(v) : plain(v);
  const annotate = new Set(cfg.annotate || []);
  const REDUCE = matchMedia("(prefers-reduced-motion: reduce)").matches;

  const rows = (data.datasets?.[scene.dataset] || [])
    .map(d => ({ label: d[L], value: +d[V], group: d[G] }))
    .filter(d => !isNaN(d.value));
  if (!rows.length) { console.warn("[beeswarm] empty dataset:", scene.dataset); return null; }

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
  const W = fitWidth(720, 260);
  const margin = { top: 32, right: 24, bottom: 48, left: 24 };
  const w = W - margin.left - margin.right;
  let h = 340 - margin.top - margin.bottom;

  const svg = d3.select(mount).append("svg")
    .attr("aria-hidden", "true")
    .style("width", "100%").style("height", "auto").style("display", "block");
  const g = svg.append("g");

  const x = d3.scaleLinear().domain(d3.extent(rows, d => d.value)).nice().range([0, w]);
  const MAX_COLORS = 7;   // var(--cat-1)..var(--cat-7)
  let groups = [...new Set(rows.map(d => d.group).filter(v => v != null))];
  let otherGroups = new Set();
  if (groups.length > MAX_COLORS) {
    // The 7 largest groups keep a color (in data order); the rest are "Other" (#52).
    const size = d3.rollup(rows, v => v.length, d => d.group);
    const keep = new Set([...groups].sort((a, b) => size.get(b) - size.get(a)
      || groups.indexOf(a) - groups.indexOf(b)).slice(0, MAX_COLORS));
    otherGroups = new Set(groups.filter(grp => !keep.has(grp)));
    console.warn(`[beeswarm] ${groups.length} groups but the palette has ${MAX_COLORS} colors; ` +
      `${[...otherGroups].join(", ")} are drawn grey as "Other".`);
    groups = groups.filter(grp => keep.has(grp));
  }
  const palette = groups.map((_, i) => `var(--cat-${i + 1})`);
  const color = d => !groups.length ? "var(--accent)"
    : otherGroups.has(d.group) || d.group == null ? "var(--ink-faint)"
    : palette[groups.indexOf(d.group)];

  // Deterministic layout: run the simulation to completion before drawing.
  const sim = d3.forceSimulation(rows)
    .force("x", d3.forceX(d => x(d.value)).strength(1))
    .force("y", d3.forceY(h / 2).strength(0.08))
    .force("collide", d3.forceCollide(R + 1))
    .stop();
  for (let i = 0; i < 160; i++) sim.tick();
  // A narrow chart stacks the swarm higher: grow the plot to hold it (#68).
  const [top, bottom] = d3.extent(rows, d => d.y);
  if (bottom - top + 2 * R + 8 > h) {
    h = Math.ceil(bottom - top + 2 * R + 8);
    rows.forEach(d => { d.y += h / 2 - (top + bottom) / 2; });
  }

  g.append("g").attr("transform", `translate(0,${h})`)
    .call(d3.axisBottom(x).tickValues(tickValues(x, Math.max(2, Math.min(6, Math.floor(w / 80))), fmt)).tickFormat(fmt))
    .call(s => s.select(".domain").remove())
    .selectAll("text").attr("class", "annotation");
  if (cfg.axis_label) {
    g.append("text").attr("class", "annotation")
      .attr("x", w / 2).attr("y", h + 38).attr("text-anchor", "middle")
      .text(cfg.axis_label);
  }

  g.selectAll("circle.bee").data(rows).join("circle").attr("class", "bee")
    .attr("cx", d => d.x).attr("cy", d => d.y)
    .attr("fill", color).attr("fill-opacity", 0.85)
    .attr("r", 0)
    .transition().duration(REDUCE ? 0 : 600).delay((_, i) => REDUCE ? 0 : i * 6)
    .ease(d3.easeCubicOut).attr("r", R);

  // Alternate callouts above/below their dot so neighbors don't collide.
  g.selectAll("text.callout").data(rows.filter(d => annotate.has(d.label)))
    .join("text").attr("class", "callout annotation annotation--strong")
    .attr("x", d => d.x)
    .attr("y", (d, i) => i % 2 === 0 ? d.y - R - 8 : d.y + R + 8)
    .attr("dy", (d, i) => (i % 2 === 0 ? "0" : "0.7em"))
    // Anchor a callout inward when centring it would cross the chart's edge.
    .attr("text-anchor", d => {
      const half = `${d.label} ${fmt(d.value)}`.length * 3.4;
      return d.x - half < -margin.left + 4 ? "start" : d.x + half > w + margin.right - 4 ? "end" : "middle";
    })
    .text(d => `${d.label} ${fmt(d.value)}`);

  // Group legend (only when grouped)
  const legend = groups.map((grp, i) => [grp, palette[i]]);
  if (otherGroups.size) legend.push(["Other", "var(--ink-faint)"]);
  // The legend wraps onto a new line rather than run off a narrow chart.
  let legendH = 0;
  if (legend.length > 1) {
    const lg = g.append("g");
    let cx = 0, cy = 0;
    legend.forEach(([grp, fill]) => {
      const t = lg.append("text").attr("class", "annotation").attr("dy", "0.32em").text(grp);
      const tw = Math.max(t.node().getComputedTextLength(), String(grp).length * 6.7);
      if (cx > 0 && cx + 14 + tw > w) { cx = 0; cy += 18; }
      lg.append("circle").attr("cx", cx + 5).attr("cy", cy).attr("r", 5).attr("fill", fill);
      t.attr("x", cx + 14).attr("y", cy);
      cx += 14 + tw + 22;
    });
    legendH = cy;
    lg.attr("transform", `translate(0,${-24 - legendH})`);
  }
  const H = margin.top + legendH + h + margin.bottom;
  svg.attr("viewBox", `0 0 ${W} ${H}`);
  g.attr("transform", `translate(${margin.left},${margin.top + legendH})`);
  // What a reader sees on pointing at a mark (#80); "tooltip": false turns it off.
  STORY.tooltip?.(g, rows.map(d => ({ x: d.x, y: d.y,
    text: `${d.label == null ? "" : `${d.label}: `}${fmt(d.value)}${d.group == null ? "" : `\n${d.group}`}` })));
  return null;
});
