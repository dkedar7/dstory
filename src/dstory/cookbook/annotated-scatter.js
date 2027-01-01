// recipe: annotated-scatter
// kind: simple
// summary: An x/y scatter where the points that matter are named and the rest fade back.
//
// Dataset rows: { "<x>": 12.4, "<y>": 81.2, "<label>": "Norway" }
// scene.config (all optional):
//   { "x": "x", "y": "y", "label": "label",
//     "annotate": ["Norway", "Chad"],          // named → accent + label; others fade
//     "x_label": "GDP per capita ($k)", "y_label": "Life expectancy",
//     "x_format": ",", "y_format": "," }
//
// Set scene.alt in data.json — one sentence: what the chart shows and the takeaway.

STORY.register("__SCENE_ID__", function draw(mount, data, scene) {
  const cfg = scene.config || {};
  const X = cfg.x || "x", Y = cfg.y || "y", L = cfg.label || "label";
  const annotate = new Set(cfg.annotate || []);
  const fx = d3.format(cfg.x_format || ",");
  const fy = d3.format(cfg.y_format || ",");
  const REDUCE = matchMedia("(prefers-reduced-motion: reduce)").matches;

  const rows = (data.datasets?.[scene.dataset] || [])
    .map(d => ({ x: +d[X], y: +d[Y], label: d[L] }))
    .filter(d => !isNaN(d.x) && !isNaN(d.y));
  if (!rows.length) { console.warn("[annotated-scatter] empty dataset:", scene.dataset); return null; }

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
  const W = fitWidth(720, 260), H = Math.round(Math.max(300, Math.min(440, W * 0.8)));
  const margin = { top: 24, right: 32, bottom: 52, left: 60 };
  const w = W - margin.left - margin.right, h = H - margin.top - margin.bottom;

  const svg = d3.select(mount).append("svg")
    .attr("viewBox", `0 0 ${W} ${H}`)
    .attr("aria-hidden", "true")
    .style("width", "100%").style("height", "auto").style("display", "block");
  const g = svg.append("g").attr("transform", `translate(${margin.left},${margin.top})`);

  const x = d3.scaleLinear().domain(d3.extent(rows, d => d.x)).nice().range([0, w]);
  const y = d3.scaleLinear().domain(d3.extent(rows, d => d.y)).nice().range([h, 0]);

  g.append("g")
    .call(d3.axisLeft(y).tickValues(tickValues(y, 5, fy)).tickSize(-w).tickFormat(""))
    .call(s => s.select(".domain").remove())
    .selectAll("line").attr("stroke", "var(--rule)").attr("stroke-opacity", 0.25);
  g.append("g").attr("transform", `translate(0,${h})`)
    .call(d3.axisBottom(x).tickValues(tickValues(x, Math.max(2, Math.min(6, Math.floor(w / 80))), fx)).tickFormat(fx))
    .call(s => s.select(".domain").remove())
    .selectAll("text").attr("class", "annotation");
  g.append("g")
    .call(d3.axisLeft(y).tickValues(tickValues(y, 5, fy)).tickFormat(fy))
    .call(s => s.select(".domain").remove())
    .selectAll("text").attr("class", "annotation");

  if (cfg.x_label) {
    g.append("text").attr("class", "annotation")
      .attr("x", w).attr("y", h + 40).attr("text-anchor", "end").text(cfg.x_label);
  }
  if (cfg.y_label) {
    g.append("text").attr("class", "annotation")
      .attr("x", 0).attr("y", -10).text(cfg.y_label);
  }

  const isHero = d => annotate.has(d.label);
  g.selectAll("circle.pt").data(rows).join("circle").attr("class", "pt")
    .attr("cx", d => x(d.x)).attr("cy", d => y(d.y))
    .attr("fill", d => isHero(d) ? "var(--accent)" : "var(--ink-faint)")
    .attr("fill-opacity", d => isHero(d) ? 1 : 0.45)
    .attr("r", 0)
    .transition().duration(REDUCE ? 0 : 500).delay((_, i) => REDUCE ? 0 : i * 4)
    .ease(d3.easeCubicOut)
    .attr("r", d => isHero(d) ? 7 : 4.5);

  // Callout placement: above the point unless that runs off the top, then
  // below; anchored away from the plot edges; finally a greedy dodge pass so
  // heroes that sit near each other don't overprint.
  const callouts = rows.filter(isHero).map(d => ({
    label: d.label,
    x: x(d.x),
    y: y(d.y) - 12 < 14 ? y(d.y) + 22 : y(d.y) - 12,
    // Anchor a callout inward when centring it would cross the chart's edge.
    anchor: x(d.x) - String(d.label).length * 3.4 < -margin.left + 4 ? "start"
      : x(d.x) + String(d.label).length * 3.4 > w + margin.right - 4 ? "end" : "middle",
  })).sort((a, b) => a.y - b.y);
  for (let k = 1; k < callouts.length; k++) {
    const prev = callouts[k - 1], cur = callouts[k];
    if (Math.abs(cur.x - prev.x) < 90 && cur.y - prev.y < 15) cur.y = prev.y + 16;
  }
  g.selectAll("text.callout").data(callouts).join("text")
    .attr("class", "callout annotation annotation--strong")
    .attr("x", d => d.x).attr("y", d => d.y)
    .attr("text-anchor", d => d.anchor)
    .attr("opacity", 0).text(d => d.label)
    .transition().delay(REDUCE ? 0 : 500).duration(300).attr("opacity", 1);

  // What a reader sees on pointing at a mark (#80); "tooltip": false turns it off.
  STORY.tooltip?.(g, rows.map(d => ({ x: x(d.x), y: y(d.y),
    text: `${d.label == null ? "" : `${d.label}\n`}${cfg.x_label || X}: ${fx(d.x)}\n${cfg.y_label || Y}: ${fy(d.y)}` })));
  return null;
});
