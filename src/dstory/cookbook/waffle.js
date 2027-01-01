// recipe: waffle
// kind: simple
// summary: Part-of-whole as a 10×10 grid — percentages people can count.
//
// Dataset rows: { "<label>": "Renewables", "<value>": 34 }   (values are shares; any units)
// scene.config (all optional):
//   { "label": "label", "value": "value" }
// The palette has 7 colors. With more than 7 categories, the 7 largest keep
// their color and the rest are folded into one grey "Other" cell block, so no
// two categories ever share a color.
//
// Set scene.alt in data.json — one sentence: what the chart shows and the takeaway.

STORY.register("__SCENE_ID__", function draw(mount, data, scene) {
  const cfg = scene.config || {};
  const L = cfg.label || "label", V = cfg.value || "value";
  const REDUCE = matchMedia("(prefers-reduced-motion: reduce)").matches;

  const MAX_COLORS = 7;   // var(--cat-1)..var(--cat-7)
  let rows = (data.datasets?.[scene.dataset] || [])
    .map(d => ({ label: d[L], value: +d[V] }))
    .filter(d => d.label != null && !isNaN(d.value) && d.value > 0);
  if (!rows.length) { console.warn("[waffle] empty dataset:", scene.dataset); return null; }
  if (rows.length > MAX_COLORS) {
    // Keep the 7 largest (in data order) and fold the rest, plus any row
    // already called "Other", into one grey "Other" (#52).
    const isOther = d => String(d.label).trim().toLowerCase() === "other";
    const keep = new Set(rows.filter(d => !isOther(d))
      .map((d, i) => ({ d, i })).sort((a, b) => b.d.value - a.d.value || a.i - b.i)
      .slice(0, MAX_COLORS).map(({ d }) => d));
    const folded = rows.filter(d => !keep.has(d));
    console.warn(`[waffle] ${rows.length} categories but the palette has ${MAX_COLORS} colors; ` +
      `folded ${folded.map(d => d.label).join(", ")} into "Other".`);
    rows = rows.filter(d => keep.has(d))
      .concat([{ label: "Other", value: d3.sum(folded, d => d.value), other: true }]);
  }

  // Largest-remainder apportionment of 100 cells.
  const total = d3.sum(rows, d => d.value);
  const exact = rows.map(d => (d.value / total) * 100);
  const cells = exact.map(Math.floor);
  let leftover = 100 - d3.sum(cells);
  exact.map((e, i) => ({ i, frac: e - cells[i] }))
    .sort((a, b) => b.frac - a.frac)
    .slice(0, leftover)
    .forEach(({ i }) => { cells[i] += 1; });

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
  // Side by side on a wide screen; on a narrow one the legend goes under the
  // grid, and the grid fills the width.
  const W = fitWidth(720, 260);
  const stacked = W < 600;
  const grid = 10, gap = stacked ? 3 : 4;
  const left = stacked ? 8 : 36, top = stacked ? 8 : 36;
  const cell = stacked ? Math.floor((W - 2 * left - (grid - 1) * gap) / grid) : 30;
  const gridSize = grid * cell + (grid - 1) * gap;
  const H = stacked ? top + gridSize + 28 + rows.length * 26 : 420;

  const svg = d3.select(mount).append("svg")
    .attr("viewBox", `0 0 ${W} ${H}`)
    .attr("aria-hidden", "true")
    .style("width", "100%").style("height", "auto").style("display", "block");
  const g = svg.append("g").attr("transform", `translate(${left},${top})`);

  // One flat list of 100 cells, category index per cell (fills bottom-up).
  const flat = [];
  cells.forEach((n, ci) => { for (let k = 0; k < n; k++) flat.push(ci); });
  const palette = rows.map((d, i) => d.other ? "var(--ink-faint)" : `var(--cat-${i + 1})`);

  g.selectAll("rect.cell").data(flat).join("rect").attr("class", "cell")
    .attr("x", (_, i) => (i % grid) * (cell + gap))
    .attr("y", (_, i) => gridSize - cell - Math.floor(i / grid) * (cell + gap))
    .attr("width", cell).attr("height", cell).attr("rx", 3)
    .attr("fill", ci => palette[ci])
    .attr("opacity", 0)
    .transition().duration(REDUCE ? 0 : 350)
    .delay((_, i) => REDUCE ? 0 : i * 8).attr("opacity", 1);

  // The legend prints each category's real share, rounded as dstory's prose
  // rounds it (51.47 -> "51.5", 33.4 -> "33", 0.4 -> "0.4"). Only the cells
  // are apportioned to make 100; printing the cell count put 34% and 33% on
  // two equal shares and 0% on a small one (#110).
  const pctText = p => {
    if (p >= 99.5 && p < 100) return (Math.floor(p * 10) / 10).toFixed(1);
    if (p >= 10 && Math.abs(Math.round(p) - p) <= 0.45) return String(Math.round(p));
    const s = p.toFixed(1).replace(/\.0$/, "");
    return s === "0" && p > 0 ? "<0.1" : s;
  };

  // Legend, right of the grid.
  const lg = svg.append("g")
    .attr("transform", stacked ? `translate(${left},${top + gridSize + 28})`
      : `translate(${left + gridSize + 48},${top + 8})`);
  // Two different shares never print the same: 33.4 and 33.2 read "33.4%"
  // and "33.2%", not "33%" twice.
  let pcts = exact.map(pctText);
  if (pcts.some((t, i) => pcts.some((u, j) => j !== i && u === t &&
      exact[i].toFixed(1) !== exact[j].toFixed(1))))
    pcts = exact.map(e => (e >= 0.05 && !(e >= 99.95 && e < 100) ? e.toFixed(1) : pctText(e)));
  const rowsWithPct = rows.map((d, i) => ({ ...d, pct: pcts[i], color: palette[i] }));
  const item = lg.selectAll("g.item").data(rowsWithPct).join("g")
    .attr("class", "item")
    .attr("transform", (_, i) => `translate(0,${i * (stacked ? 26 : 30)})`);
  item.append("rect").attr("width", 14).attr("height", 14).attr("rx", 3)
    .attr("y", -7).attr("fill", d => d.color);
  item.append("text").attr("class", "annotation")
    .attr("x", 22).attr("dy", "0.32em")
    .text(d => `${d.label} — ${d.pct}%`);

  // What a reader sees on pointing at a mark (#80); "tooltip": false turns it off.
  const num = d3.format(",.2~f");
  STORY.tooltip?.(g, rowsWithPct.map((d, ci) => ({ text: `${d.label}: ${d.pct}%` +
      (Math.abs(total - 100) < 0.5 || Math.abs(total - 1) < 0.005 ? "" : `\n${num(d.value)}`),
    boxes: flat.flatMap((c, i) => c !== ci ? [] : [{ x: (i % grid) * (cell + gap),
      y: gridSize - cell - Math.floor(i / grid) * (cell + gap), w: cell, h: cell }]) }))
    .filter(d => d.boxes.length));
  return null;
});
