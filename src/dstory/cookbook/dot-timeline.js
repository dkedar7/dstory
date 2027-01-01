// recipe: dot-timeline
// kind: simple
// summary: Events on a time axis with alternating stems — the shape of a history at a glance.
//
// Dataset rows: { "<x>": "2007-06-29", "<label>": "iPhone launches" }
// scene.config (all optional):
//   { "x": "date", "label": "label", "parse": "%Y-%m-%d",
//     "highlight": ["iPhone launches"], "tick_format": "%Y" }
// Without "tick_format", the axis follows the span ("2024 · April · July")
// and each event's date shows at the data's resolution: "2007", "Jun 2007",
// "Jun 29" (#69). Labels stack in lanes so none overlaps another or leaves
// the chart; a label wider than the chart is shortened, its full text kept
// in a tooltip.
//
// Set scene.alt in data.json — one sentence: what the chart shows and the takeaway.

STORY.register("__SCENE_ID__", function draw(mount, data, scene) {
  const cfg = scene.config || {};
  const X = cfg.x || "date", L = cfg.label || "label";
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
  const highlight = new Set(cfg.highlight || []);
  const REDUCE = matchMedia("(prefers-reduced-motion: reduce)").matches;

  const src = data.datasets?.[scene.dataset] || [];
  const rows = src
    .map(d => ({ x: d[X] == null ? null : when(d[X]), label: d[L] }))
    .filter(d => d.x != null && d.label != null)
    .sort((a, b) => a.x - b.x);
  if (!rows.length) {
    if (src.length) console.warn(`[dot-timeline] ${src.length} rows in dataset ${scene.dataset}, none with a ${X} that parses as ${FMT} and a ${L}: e.g. ${JSON.stringify(src[0])}`);
    else console.warn("[dot-timeline] empty dataset:", scene.dataset);
    return null;
  }

  // Each event's date at the resolution of the data (#69): "%Y" printed
  // "2024" eight times for eight launches in one year.
  const sameYear = rows.every(d => d.x.getUTCFullYear() === rows[0].x.getUTCFullYear());
  const allDay1 = rows.every(d => d.x.getUTCDate() === 1);
  const allJan1 = allDay1 && rows.every(d => d.x.getUTCMonth() === 0);
  const dateFmt = d3.utcFormat(cfg.tick_format ||
    (allJan1 ? "%Y" : allDay1 ? (sameYear ? "%b" : "%b %Y") : (sameYear ? "%b %-d" : "%b %-d, %Y")));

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
  const W = fitWidth(760, 260);
  const margin = { top: 16, right: 16, bottom: 16, left: 16 };
  const w = W - margin.left - margin.right;
  const STEM = 44, LANE = 34, GAP = 10, CH = 6.7;   // CH: an 11 px mono glyph
  const x = d3.scaleUtc().domain(d3.extent(rows, d => d.x)).range([0, w]).nice();
  if (rows.length === 1 || +x.domain()[0] === +x.domain()[1]) {
    const t = rows[0].x;
    x.domain([d3.utcYear.offset(t, -1), d3.utcYear.offset(t, 1)]).nice();
  }

  const svg = d3.select(mount).append("svg")
    .attr("aria-hidden", "true")
    .style("width", "100%").style("height", "auto").style("display", "block");
  const g = svg.append("g");

  // Lay out the labels: each takes the first lane, alternating above and
  // below the axis, where it clears every label already there. Widths are
  // measured, and never taken below CH per character, so a web font that
  // lands later cannot push one onto its neighbour.
  const probe = g.append("text").attr("class", "annotation annotation--strong");
  const textW = s => { probe.text(s); return Math.max(probe.node().getComputedTextLength(), s.length * CH); };
  const lanes = { "-1": [], "1": [] };
  const maxLabel = W - 8;
  rows.forEach((d, i) => {
    d.date = dateFmt(d.x);
    d.full = String(d.label);
    d.text = d.full;
    let lw = textW(d.text);
    if (lw > maxLabel) {                 // wider than the whole chart: shorten
      let n = Math.floor(maxLabel / CH) - 1;
      while (n > 1 && textW(d.full.slice(0, n) + "…") > maxLabel) n--;
      d.text = d.full.slice(0, n).trimEnd() + "…";
      lw = textW(d.text);
    }
    const half = Math.max(lw, textW(d.date)) / 2;
    const cx = x(d.x);
    // Keep the label inside the chart: slide it in from an edge.
    d.lx = Math.max(-margin.left + 4 + half, Math.min(w + margin.right - 4 - half, cx));
    const box = [d.lx - half, d.lx + half];
    const pref = i % 2 === 0 ? -1 : 1;
    for (let lane = 0; ; lane++) {
      const side = [pref, -pref].find(sd => !(lanes[sd][lane] || []).some(
        b => box[0] < b[1] + GAP && b[0] < box[1] + GAP));
      if (side !== undefined) {
        (lanes[side][lane] = lanes[side][lane] || []).push(box);
        d.dir = side; d.lane = lane;
        break;
      }
    }
  });
  probe.remove();
  const ext = sd => lanes[sd].length ? STEM + (lanes[sd].length - 1) * LANE + 30 : 30;
  const mid = margin.top + ext(-1);
  const H = mid + ext(1) + margin.bottom;
  svg.attr("viewBox", `0 0 ${W} ${H}`);
  g.attr("transform", `translate(${margin.left},0)`);

  g.append("line").attr("x1", 0).attr("x2", w).attr("y1", mid).attr("y2", mid)
    .attr("stroke", "var(--rule)");
  // Neighbouring ticks never print the same label: with a format coarser
  // than the ticks ("%Y" over a few months) only the first of a run stays.
  const tickFmt = cfg.tick_format ? d3.utcFormat(cfg.tick_format) : x.tickFormat();
  const ticks = x.ticks(Math.max(2, Math.min(6, Math.floor(w / 110))))
    .filter((t, i, all) => i === 0 || tickFmt(t) !== tickFmt(all[i - 1]));
  g.append("g").attr("class", "dot-timeline__axis").attr("transform", `translate(0,${mid})`)
    .call(d3.axisBottom(x).tickValues(ticks).tickFormat(tickFmt).tickSize(4).tickPadding(4))
    .call(s => s.select(".domain").remove())
    .call(s => s.selectAll("line").attr("stroke", "var(--rule)"))
    .selectAll("text").attr("class", "annotation");

  const isHero = d => highlight.size === 0 || highlight.has(d.full);
  const len = d => d.dir * (STEM + d.lane * LANE);
  // Stems and dots first, every label over them: a stem that rises to an
  // outer lane passes behind the labels of the inner one.
  const layer = cls => g.append("g").attr("class", cls).selectAll("g").data(rows).join("g")
    .attr("class", "event").attr("transform", d => `translate(${x(d.x)},${mid})`);
  const ev = layer("dot-timeline__marks");
  ev.append("line")
    .attr("y1", 0).attr("y2", 0)
    .attr("stroke", d => isHero(d) ? "var(--accent)" : "var(--ink-faint)")
    .attr("stroke-width", 1)
    .transition().duration(REDUCE ? 0 : 450).delay((_, i) => REDUCE ? 0 : i * 90)
    .attr("y2", d => len(d));
  ev.append("circle").attr("r", 0)
    .attr("fill", d => isHero(d) ? "var(--accent)" : "var(--ink-soft)")
    .transition().duration(REDUCE ? 0 : 300).delay((_, i) => REDUCE ? 0 : i * 90)
    .attr("r", d => isHero(d) ? 6 : 4);
  // Above the axis the date sits under the label, next to the stem's end;
  // below it, above the label.
  const tx = layer("dot-timeline__labels")
    .attr("paint-order", "stroke").attr("stroke", "var(--bg-elev, var(--bg))").attr("stroke-width", 3)
    .attr("stroke-linejoin", "round");
  const label = tx.append("text")
    .attr("class", d => isHero(d) ? "annotation annotation--strong" : "annotation")
    .attr("x", d => d.lx - x(d.x))
    .attr("y", d => len(d) + d.dir * (d.dir < 0 ? 18 : 16))
    .attr("dy", d => (d.dir < 0 ? "0" : "0.7em"))
    .attr("text-anchor", "middle")
    .attr("opacity", 0)
    .text(d => d.text);
  label.filter(d => d.text !== d.full).append("title").text(d => d.full);
  // Every label ends at full opacity: the other events are told apart by
  // colour and weight, not by fading text a reader then cannot read (#90).
  label.transition().duration(REDUCE ? 0 : 300).delay((_, i) => REDUCE ? 0 : i * 90 + 250)
    .attr("opacity", 1);
  tx.append("text").attr("class", "annotation dot-timeline__date")
    .attr("x", d => d.lx - x(d.x))
    .attr("y", d => len(d) + d.dir * 4)
    .attr("dy", d => (d.dir < 0 ? "0" : "0.7em"))
    .attr("text-anchor", "middle")
    .attr("opacity", 0)
    .text(d => d.date)
    .transition().duration(REDUCE ? 0 : 300).delay((_, i) => REDUCE ? 0 : i * 90 + 320)
    .attr("opacity", 1);

  // What a reader sees on pointing at a mark (#80); "tooltip": false turns it off.
  STORY.tooltip?.(g, rows.map(d => ({ x: x(d.x), y: mid, text: `${d.date}: ${d.full}` })));
  return null;
});
