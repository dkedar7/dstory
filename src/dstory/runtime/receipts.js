// dstory receipts: click a number, see its proof (#76).
//
// Injected by `dstory bundle` (and build()) into every story that has a claim
// with a `from`. The figure such a claim states ("31 points", "99.9%",
// "halved") becomes a small link. A click, or Enter, opens a panel with the
// sentence, the rows the number was worked out from, the arithmetic, and the
// result recomputed here, in the reader's browser, from the data inlined in
// the page. No network, no library: the `from` spec is a few sums.
//
// Where each figure sits is worked out at bundle time by the vetter's own
// readers (dstory/receipts.py) and handed over as window.__DSTORY_RECEIPTS__,
// so the link is on exactly the number the vetter checked.
//
// Milestone 2: slides mode too (the deck stays put while a panel is open),
// "the biggest" claims list the ranking they were checked against, the end
// of the story lists every checked number, and print turns each figure into
// a footnote whose arithmetic is printed at the end.
//
// Milestone 3: every other figure in those scenes, one no claim backs, has a
// receipt too (window.__DSTORY_UNCHECKED__, from receipts.unchecked_marks).
// It says whether the data in the page holds the number ("In the data", with
// the row) or nothing checked it ("Not checked against the data"), so the
// reader can tell a checked number from an unchecked one.
//
// Turn it off in data.json:  "meta": {"a11y": {"receipts": false}}
// or per scene:              {"id": "s1", "a11y": {"receipts": false}}
// or for the whole bundle:   dstory bundle my-story --no-receipts
// A custom scene can add one itself:  window.STORY.receipt(element, "claim-id")
(() => {
  "use strict";
  if (window.__DSTORY_RECEIPTS_RT__) return;
  const MARKS = Array.isArray(window.__DSTORY_RECEIPTS__) ? window.__DSTORY_RECEIPTS__ : [];
  const OTHERS = Array.isArray(window.__DSTORY_UNCHECKED__) ? window.__DSTORY_UNCHECKED__ : [];
  const dataOf = () => window.__STORY_DATA__ || null;
  const supported = typeof HTMLDialogElement === "function"
    && typeof HTMLDialogElement.prototype.showModal === "function";
  // A deck moves on a click or an arrow key: the links and the panel keep
  // theirs to themselves (milestone 2).
  const slidesMode = () => !!(dataOf() && dataOf().meta && dataOf().meta.mode === "slides");

  // ---- the arithmetic: a port of dstory.prep (_same, _operand_value, _evaluate)
  const OPS = { pct: ["after", "before"], ratio: ["after", "before"], pp: ["after", "before"],
                share: ["part", "whole"], value: ["of"] };
  const NUMERIC = /^\s*[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?\s*$/;
  const toNum = (v) => typeof v === "number" ? (Number.isFinite(v) ? v : null)
    : (typeof v === "string" && NUMERIC.test(v)) ? Number(v) : null;
  const same = (a, b) => {
    if (a === b) return true;
    if (a == null || b == null) return a == null && b == null;
    if (typeof a === "boolean" || typeof b === "boolean") return false;
    const x = toNum(a), y = toNum(b);
    if (x !== null && y !== null) return x === y;
    return String(a) === String(b);
  };
  // The sum of one column over the rows that match `where`, and which rows.
  const operand = (o, rows) => {
    if (!o || typeof o !== "object" || typeof o.sum !== "string") return null;
    const where = o.where && typeof o.where === "object" ? o.where : {};
    const keys = Object.keys(where);
    let total = 0;
    const used = [];
    rows.forEach((r, i) => {
      if (!r || typeof r !== "object" || !keys.every(k => same(r[k], where[k]))) return;
      const v = toNum(r[o.sum]);
      if (v === null) return;
      total += v;
      used.push(i);
    });
    return used.length ? { value: total, rows: used } : null;
  };
  const claimOf = (id) => {
    const data = dataOf();
    return ((data && data.claims) || []).find(c => c && c.id === id) || null;
  };
  const sceneOf = (id) => {
    const data = dataOf();
    return ((data && data.scenes) || []).find(s => s && s.id === id) || null;
  };
  // Everything a receipt shows: the rows, each operand and the result.
  function compute(claim) {
    const data = dataOf();
    const spec = claim && claim.from;
    if (!data || !spec || typeof spec !== "object" || !OPS[spec.op]) return null;
    const scene = sceneOf(claim.scene);
    const dataset = spec.dataset || (scene && scene.dataset) || null;
    const rows = dataset && data.datasets ? data.datasets[dataset] : null;
    if (!Array.isArray(rows)) return null;
    const parts = OPS[spec.op].map(name => ({ name, spec: spec[name], got: operand(spec[name], rows) }));
    const out = { op: spec.op, scale: toNum(spec.scale) || 1, dataset, rows, scene, parts, value: null };
    if (parts.some(p => !p.got)) return out;
    const a = parts[0].got.value, b = parts.length > 1 ? parts[1].got.value : null;
    if (spec.op === "value") out.value = a;
    else if (spec.op === "pp") out.value = (a - b) * out.scale;
    else if (b === 0) out.value = null;
    else if (spec.op === "pct") out.value = (a - b) / b * 100;
    else out.value = a / b;                       // ratio, share
    return out;
  }
  // "The biggest shift of any source": the same arithmetic for every value
  // of the `by` column, ordered as dstory.prep ranks them (by size of change
  // for pct / pp / ratio, by value for share / value). A port of prep._ranked.
  const magnitude = (op, v) => op === "pct" || op === "pp" ? Math.abs(v)
    : op === "ratio" ? (v > 0 ? Math.abs(Math.log(v)) : Infinity) : v;
  function ranking(claim, r) {
    const spec = claim.from, rank = spec && spec.rank;
    if (!rank || typeof rank !== "object" || typeof rank.by !== "string" || !r) return null;
    const by = rank.by, pos = parseInt(rank.is == null ? 1 : rank.is, 10) || 1;
    const names = OPS[spec.op];
    const holder = names.map(n => spec[n]).find(o => o && o.where && by in o.where);
    if (!holder) return null;
    const me = holder.where[by];
    const keys = [];
    for (const row of r.rows) {
      const k = row && typeof row === "object" ? row[by] : null;
      if (k != null && !keys.some(x => same(x, k))) keys.push(k);
    }
    const scored = [];
    for (const k of keys) {
      const sub = { ...spec };
      for (const n of names) {
        const o = spec[n];
        sub[n] = o && o.where && by in o.where ? { ...o, where: { ...o.where, [by]: k } } : o;
      }
      const got = compute({ ...claim, from: sub });
      if (got && got.value !== null) scored.push({ key: k, value: got.value, m: magnitude(spec.op, got.value) });
    }
    scored.sort((a, b) => b.m - a.m);
    const at = scored.findIndex(x => same(x.key, me));
    const want = pos > 0 ? pos - 1 : scored.length + pos;
    const tol = (x) => 1e-9 * Math.max(1, Math.abs(x));
    const ok = at !== -1 && want >= 0 && want < scored.length
      && Math.abs(scored[at].m - scored[want].m) <= tol(scored[want].m);
    return { by, pos, me, scored, at, ok };
  }
  const ordinal = (n) => {
    const w = { 1: "first", 2: "second", 3: "third" }[n];
    return w || `${n}th`;
  };
  function rankBlock(rk, op, said) {
    const n = rk.scored.length;
    const wrap = h("div", { class: "receipt__ranking" });
    const where = rk.pos > 0 ? ordinal(rk.pos) : rk.pos === -1 ? "last" : `${ordinal(n + rk.pos + 1)}`;
    // The top five for "the biggest", the bottom five for "the lowest", and
    // the claim's own entry wherever it falls.
    const order = rk.pos > 0 ? rk.scored.map((x, i) => i) : rk.scored.map((x, i) => n - 1 - i);
    const shown = order.slice(0, 5);
    if (rk.at !== -1 && !shown.includes(rk.at)) shown.push(rk.at);
    const list = h("ol", { class: "receipt__rank-list" });
    for (const i of shown) {
      const x = rk.scored[i];
      const li = h("li", { value: String(i + 1) }, h("span", {}, String(x.key)),
        h("span", { class: "num" }, resultText(op, x.value, said, true)));
      if (i === rk.at) { li.classList.add("receipt__rank-me"); li.setAttribute("aria-current", "true"); }
      list.append(li);
    }
    wrap.append(h("h3", { class: "receipt__label" }, `The ranking, by ${rk.by}`), list);
    if (n > shown.length) {
      wrap.append(h("p", { class: "receipt__more" }, `${n} ${rk.by} values in all; ${n - shown.length} more not shown`));
    }
    wrap.append(h("p", { class: "receipt__check receipt__check--" + (rk.ok ? "ok" : "bad") },
      rk.ok ? h("span", { class: "receipt__tick", "aria-hidden": "true" }, "✓ ") : null,
      rk.ok ? `${rk.me} ranks ${where} of ${n}, recomputed in your browser.`
        : `The story ranks ${rk.me} ${where}; the data in this page puts it ${rk.at === -1 ? "nowhere" : ordinal(rk.at + 1)} of ${n}.`));
    return wrap;
  }

  // How far a recomputed value may sit from the stored one (vet._FROM_TOLERANCE).
  const TOLERANCE = { pct: 0.05, pp: 0.05, share: 0.0005 };
  function agrees(claim, got) {
    let v = toNum(claim.value);
    if (v === null || got === null) return false;
    const op = claim.from.op;
    const tol = TOLERANCE[op] !== undefined ? TOLERANCE[op] : 0.005 * Math.max(Math.abs(got), 1e-9);
    if (op === "share" && v > 1 && v <= 100 && Math.abs(v / 100 - got) <= tol + 1e-9) v /= 100;
    return Math.abs(v - got) <= tol + 1e-9 * Math.abs(got);
  }

  // ---- words and numbers
  const lang = () => (dataOf() && dataOf().meta && dataOf().meta.lang) || undefined;
  const formats = {};
  const nf = (digits) => {
    if (!formats[digits]) {
      try { formats[digits] = new Intl.NumberFormat(lang(), { maximumFractionDigits: digits }); }
      catch (e) { formats[digits] = new Intl.NumberFormat(undefined, { maximumFractionDigits: digits }); }
    }
    return formats[digits];
  };
  const MINUS = "−";
  const num = (v, digits = 6) => (v < 0 ? MINUS : "") + nf(digits).format(Math.abs(v));
  const signed = (v, digits) => {
    const t = nf(digits).format(Math.abs(v));
    return (/[1-9]/.test(t) ? (v > 0 ? "+" : MINUS) : "") + t;
  };
  const inBrackets = (v) => (v < 0 ? `(${num(v)})` : num(v));
  // As many decimals as the story wrote, and at least one.
  const decimalsOf = (said) => {
    const m = /\d[.,](\d{1,4})(?!\d)/.exec(String(said || ""));
    return Math.max(1, m ? m[1].length : 0);
  };
  function resultText(op, v, said, bare) {
    const d = decimalsOf(said);
    if (op === "pp") return `${signed(v, d)} ${nf(d).format(Math.abs(v)) === nf(d).format(1) ? "point" : "points"}`;
    if (op === "pct") {
      // "29-fold" or "halved" in the story: give the multiple next to the percent.
      const asMultiple = !bare && said && !/%|per\s?cent|pct/i.test(said) && v > -100;
      return `${signed(v, d)}%` + (asMultiple ? ` (${num(1 + v / 100, 2)} times the earlier value)` : "");
    }
    if (op === "ratio") return `${num(v, Math.max(2, d))} times`;
    if (op === "share") return `${num(v * 100, d)}%`;
    return num(v);
  }
  function equation(r, said) {
    const v = r.parts.map(p => p.got.value);
    const res = resultText(r.op, r.value, said, true);
    if (r.op === "pp") {
      return r.scale !== 1 ? `(${num(v[0])} ${MINUS} ${inBrackets(v[1])}) × ${num(r.scale)} = ${res}`
        : `${num(v[0])} ${MINUS} ${inBrackets(v[1])} = ${res}`;
    }
    if (r.op === "pct") return `(${num(v[0])} ${MINUS} ${inBrackets(v[1])}) ÷ ${inBrackets(v[1])} × 100 = ${res}`;
    if (r.op === "ratio") return `${num(v[0])} ÷ ${inBrackets(v[1])} = ${res}`;
    if (r.op === "share") return `${num(v[0])} ÷ ${inBrackets(v[1])} × 100 = ${res}`;
    return null;
  }
  const NAMES = { after: "After", before: "Before", part: "Part", whole: "Whole", of: "Value" };

  function h(tag, attrs, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) n.setAttribute(k, v);
    for (const k of kids) if (k != null) n.append(typeof k === "string" ? document.createTextNode(k) : k);
    return n;
  }
  // "end where source is Coal", "the sum of value over 12 rows where year is 2024"
  function operandLabel(part, total) {
    const o = part.spec || {};
    if (typeof o.label === "string" && o.label.trim()) return [o.label.trim()];
    const where = Object.entries(o.where && typeof o.where === "object" ? o.where : {});
    const n = part.got ? part.got.rows.length : 0;
    const bits = [];
    if (n > 1) bits.push(`the sum of `);
    bits.push(h("strong", {}, String(o.sum)));
    if (n > 1) bits.push(n === total ? ` over all ${n} rows` : ` over ${n} rows`);
    if (where.length) {
      bits.push(" where " + where.map(([k, v]) => `${k} is ${typeof v === "number" ? String(v) : v}`).join(" and "));
    }
    return bits;
  }

  // ---- the panel
  const SHOWN_ROWS = 8;
  let dlg = null, opener = null, serial = 0;
  const release = () => { if (opener) opener.setAttribute("aria-expanded", "false"); opener = null; };
  function dialog() {
    if (dlg) return dlg;
    dlg = h("dialog", { class: "receipt", "aria-labelledby": "dstory-receipt-title" });
    // A click on the backdrop closes it; a click inside never reaches the page.
    dlg.addEventListener("click", (e) => { e.stopPropagation(); if (e.target === dlg) dlg.close(); });
    // Nor a key: in slides mode an arrow or the space bar would move the deck
    // behind the panel. Escape still closes it (the dialog's own cancel).
    dlg.addEventListener("keydown", (e) => { if (e.key !== "Escape") e.stopPropagation(); });
    // The browser hands focus back to the link when the panel closes.
    dlg.addEventListener("close", () => { if (!dlg.open) release(); });
    document.body.append(dlg);
    return dlg;
  }

  function usedTable(r) {
    const cols = [];
    for (const p of r.parts) {
      for (const k of Object.keys((p.spec && p.spec.where) || {})) if (!cols.includes(k)) cols.push(k);
    }
    for (const p of r.parts) if (p.spec && !cols.includes(p.spec.sum)) cols.push(p.spec.sum);
    const idx = Array.from(new Set(r.parts.flatMap(p => (p.got ? p.got.rows : [])))).sort((a, b) => a - b);
    const panel = window.__DSTORY_DATA_PANEL__;
    const cells = (i) => (panel && r.scene) ? panel.cellText(r.rows, i, cols, r.scene)
      : cols.map(c => { const v = r.rows[i] ? r.rows[i][c] : ""; return v == null ? "" : String(v); });
    const numeric = cols.map(c => idx.every(i => r.rows[i] == null || r.rows[i][c] == null || typeof r.rows[i][c] === "number"));
    const table = h("table", { class: "receipt__rows", "data-receipt-rows": idx.join(",") });
    table.append(h("caption", {}, `The rows used: ${idx.length.toLocaleString()} of ${r.rows.length.toLocaleString()}`));
    const hr = h("tr");
    cols.forEach((c, j) => hr.append(h("th", { scope: "col", class: numeric[j] ? "num" : "" }, c)));
    table.append(h("thead", {}, hr));
    const tbody = h("tbody");
    for (const i of idx.slice(0, SHOWN_ROWS)) {
      const tr = h("tr");
      cells(i).forEach((text, j) => {
        const used = r.parts.some(p => p.got && p.spec.sum === cols[j] && p.got.rows.includes(i));
        const cell = h(j === 0 ? "th" : "td", j === 0 ? { scope: "row" } : {}, text);
        if (numeric[j]) cell.classList.add("num");
        if (used) cell.classList.add("receipt__used");
        tr.append(cell);
      });
      tbody.append(tr);
    }
    table.append(tbody);
    const more = idx.length > SHOWN_ROWS
      ? h("p", { class: "receipt__more" }, `and ${(idx.length - SHOWN_ROWS).toLocaleString()} more rows`) : null;
    return { table, more, idx };
  }

  // Open the scene's own data table with the rows a receipt used marked.
  function showInTable(sceneId, idx) {
    const details = document.querySelector(`details[data-scene-data="${CSS.escape(sceneId)}"]`);
    const tbody = details && details.querySelector("tbody");
    if (!tbody) return false;
    details.open = true;
    const all = details.querySelector(".scene-data__all");
    if (all && idx.some(i => i >= tbody.rows.length)) all.click();
    document.querySelectorAll(".scene-data tr.is-receipt-row").forEach(tr => tr.classList.remove("is-receipt-row"));
    const rows = idx.map(i => tbody.rows[i]).filter(Boolean);
    rows.forEach(tr => tr.classList.add("is-receipt-row"));
    const region = details.querySelector(".scene-data__scroll");
    if (rows[0]) rows[0].scrollIntoView({ block: "center" });
    if (region) region.focus({ preventScroll: true });
    return rows.length > 0;
  }

  function sentenceOf(trigger, claim) {
    const listed = trigger && trigger.closest(".receipts-index");
    const host = !listed && trigger && trigger.closest("h1, h2, h3, h4, p, li, figcaption, blockquote");
    const quote = h("blockquote", { class: "receipt__said" });
    if (host && host.contains(trigger) && host !== trigger) {
      // The sentence as the reader sees it, with this figure marked.
      const walk = (from, to) => {
        for (const node of from.childNodes) {
          if (node === trigger) to.append(h("mark", {}, trigger.textContent));
          else if (node.nodeType === 3) to.append(node.textContent);
          else if (node.nodeType === 1) to.append(node.textContent);
        }
      };
      walk(host, quote);
    } else {
      quote.textContent = (claim && claim.text) || (trigger ? trigger.textContent : "");
    }
    return quote;
  }

  function open(claimId, trigger) {
    if (!supported) return false;
    const claim = claimOf(claimId);
    const r = claim ? compute(claim) : null;
    const said = trigger ? trigger.textContent.trim() : "";
    const d = dialog();
    const inner = h("div", { class: "receipt__inner" });
    const close = h("button", { type: "button", class: "receipt__close", "aria-label": "Close" }, "×");
    close.addEventListener("click", () => d.close());
    inner.append(h("div", { class: "receipt__head" },
      // Focus starts on the title, so a screen reader reads the panel from the top.
      h("h2", { class: "receipt__title", id: "dstory-receipt-title", tabindex: "-1", autofocus: "" },
        said ? `Where “${said}” comes from` : "Where this number comes from"),
      close));
    inner.append(sentenceOf(trigger, claim));
    d.dataset.receiptClaim = claimId;
    delete d.dataset.receiptValue;
    if (!r || r.value === null) {
      d.dataset.receiptCheck = "missing";
      inner.append(h("p", { class: "receipt__check receipt__check--bad" },
        "This number could not be recomputed: the rows it was worked out from are not in this page’s data."));
    } else {
      const ok = agrees(claim, r.value);
      d.dataset.receiptCheck = ok ? "ok" : "differs";
      d.dataset.receiptValue = String(r.value);
      const sum = h("dl", { class: "receipt__sum" });
      for (const p of r.parts) {
        sum.append(h("div", {},
          h("dt", {}, h("span", { class: "receipt__role" }, NAMES[p.name] || p.name),
            h("span", { class: "receipt__what" }, ...operandLabel(p, r.rows.length))),
          h("dd", { class: "num" }, num(p.got.value))));
      }
      inner.append(h("h3", { class: "receipt__label" }, "The numbers"), sum);
      const eq = equation(r, said);
      if (eq) inner.append(h("h3", { class: "receipt__label" }, "The arithmetic"), h("p", { class: "receipt__equation" }, eq));
      const result = resultText(r.op, r.value, said);
      inner.append(h("p", { class: "receipt__check receipt__check--" + (ok ? "ok" : "bad"), role: "status" },
        ok ? h("span", { class: "receipt__tick", "aria-hidden": "true" }, "✓ ") : null,
        ok ? "Recomputed in your browser just now: " : "The data in this page gives ",
        h("strong", { "data-receipt-result": "" }, result),
        ok ? (said && said !== result ? `. The story writes “${said}”.` : ".")
           : `, which is not what the story says${said ? ` (“${said}”)` : ""}.`));
      const rk = ranking(claim, r);
      delete d.dataset.receiptRank;
      if (rk) {
        d.dataset.receiptRank = rk.ok ? "ok" : "differs";
        inner.append(rankBlock(rk, r.op, said));
      }
      const used = usedTable(r);
      inner.append(h("div", { class: "receipt__scroll", tabindex: "0", role: "region",
        "aria-label": "The rows used" }, used.table));
      if (used.more) inner.append(used.more);
      const sceneId = r.scene && r.scene.id;
      // Only a table the reader can see: in slides mode, or from the list at
      // the end, the scene may be on another slide.
      const table = sceneId && r.scene.dataset === r.dataset
        && document.querySelector(`details[data-scene-data="${CSS.escape(sceneId)}"]`);
      const hasTable = table && table.querySelector("tbody") && table.getClientRects().length > 0;
      if (hasTable) {
        const show = h("button", { type: "button", class: "receipt__show" }, "Show these rows in the data table");
        // The panel closes and focus moves to the table, not back to the link.
        show.addEventListener("click", () => { release(); d.close(); showInTable(sceneId, used.idx); });
        inner.append(h("p", { class: "receipt__actions" }, show));
      }
      inner.append(h("p", { class: "receipt__foot" },
        "Worked out from the data inside this page. Nothing was fetched."));
    }
    d.replaceChildren(inner);
    if (d.open) { release(); d.close(); }
    opener = trigger || null;
    if (opener) opener.setAttribute("aria-expanded", "true");
    d.showModal();
    inner.scrollTop = 0;
    serial += 1;
    d.dataset.receiptOpened = String(serial);
    return true;
  }

  // A number no claim backs (milestone 3): where the data holds it, or that
  // nothing checked it.
  function cellsOf(rows, idx, cols, scene) {
    const panel = window.__DSTORY_DATA_PANEL__;
    return (panel && scene) ? panel.cellText(rows, idx, cols, scene)
      : cols.map(c => { const v = rows[idx] ? rows[idx][c] : ""; return v == null ? "" : String(v); });
  }
  function matchedTable(mark, rows, scene) {
    const cols = [];
    for (const i of mark.rows) for (const k of Object.keys(rows[i] || {})) if (!cols.includes(k)) cols.push(k);
    const numeric = cols.map(c => mark.rows.every(i => rows[i] == null || rows[i][c] == null || typeof rows[i][c] === "number"));
    const table = h("table", { class: "receipt__rows", "data-receipt-rows": mark.rows.join(",") });
    table.append(h("caption", {}, `${mark.rows.length === 1 ? "The row that holds it" : "The rows that hold it"}: ${mark.rows.length.toLocaleString()} of ${rows.length.toLocaleString()}`));
    const hr = h("tr");
    cols.forEach((c, j) => hr.append(h("th", { scope: "col", class: numeric[j] ? "num" : "" }, c)));
    table.append(h("thead", {}, hr));
    const tbody = h("tbody");
    mark.rows.forEach((i, n) => {
      const tr = h("tr");
      cellsOf(rows, i, cols, scene).forEach((text, j) => {
        const cell = h(j === 0 ? "th" : "td", j === 0 ? { scope: "row" } : {}, text);
        if (numeric[j]) cell.classList.add("num");
        if (cols[j] === mark.columns[n]) cell.classList.add("receipt__used");
        tr.append(cell);
      });
      tbody.append(tr);
    });
    table.append(tbody);
    return table;
  }
  function openOther(i, trigger) {
    if (!supported) return false;
    const mark = OTHERS[i];
    if (!mark) return false;
    const said = trigger ? trigger.textContent.trim() || mark.said : mark.said;
    const d = dialog();
    const inner = h("div", { class: "receipt__inner" });
    const close = h("button", { type: "button", class: "receipt__close", "aria-label": "Close" }, "×");
    close.addEventListener("click", () => d.close());
    inner.append(h("div", { class: "receipt__head" },
      h("h2", { class: "receipt__title", id: "dstory-receipt-title", tabindex: "-1", autofocus: "" },
        mark.kind === "none" ? `“${said}” was not checked` : `Where “${said}” comes from`),
      close));
    inner.append(sentenceOf(trigger && !trigger.closest(".receipts-index") ? trigger : null,
      { text: sentenceAround(mark) }));
    d.dataset.receiptClaim = "";
    d.dataset.receiptOther = String(i);
    d.dataset.receiptKind = mark.kind;
    delete d.dataset.receiptValue;
    delete d.dataset.receiptRank;
    const data = dataOf();
    const rows = mark.dataset && data && data.datasets && Array.isArray(data.datasets[mark.dataset])
      ? data.datasets[mark.dataset] : null;
    const scene = sceneOf(mark.scene);
    if (mark.kind === "none") {
      d.dataset.receiptCheck = "unchecked";
      inner.append(h("p", { class: "receipt__check receipt__check--none", role: "status" },
        h("strong", {}, "Not checked against the data. "),
        "No claim in this story works this number out, and no value in this page’s data gives it, "
        + "so nothing could check it. It may well be right: the data here cannot show it."));
    } else if (rows && Array.isArray(mark.rows) && mark.rows.length && mark.rows.every(r => rows[r])) {
      d.dataset.receiptCheck = "matched";
      const n = mark.rows.length;
      inner.append(h("p", { class: "receipt__check receipt__check--data", role: "status" },
        h("strong", {}, "In the data. "),
        `This number is in ${n === 1 ? "this row" : `these ${n} rows`} of the scene’s data. `
        + "No claim says how it was worked out, so it was matched against the data, not recomputed."));
      inner.append(h("div", { class: "receipt__scroll", tabindex: "0", role: "region",
        "aria-label": n === 1 ? "The row that holds it" : "The rows that hold it" }, matchedTable(mark, rows, scene)));
      const table = scene && scene.dataset === mark.dataset
        && document.querySelector(`details[data-scene-data="${CSS.escape(mark.scene)}"]`);
      if (table && table.querySelector("tbody") && table.getClientRects().length > 0) {
        const show = h("button", { type: "button", class: "receipt__show" },
          n === 1 ? "Show this row in the data table" : "Show these rows in the data table");
        show.addEventListener("click", () => { release(); d.close(); showInTable(mark.scene, mark.rows); });
        inner.append(h("p", { class: "receipt__actions" }, show));
      }
    } else {
      d.dataset.receiptCheck = "matched";
      inner.append(h("p", { class: "receipt__check receipt__check--data", role: "status" },
        h("strong", {}, "In the data. "),
        "The scene’s data accounts for this number, as the story rounds it: it is one of the "
        + "values, or a count, total, average or share of them. No claim says which, so it was "
        + "matched, not recomputed."));
    }
    inner.append(h("p", { class: "receipt__foot" }, mark.kind === "none"
      ? "Looked for in the data inside this page when the story was built. Nothing was fetched."
      : "Matched when the story was built, against the data inside this page. Nothing was fetched."));
    d.replaceChildren(inner);
    if (d.open) { release(); d.close(); }
    opener = trigger || null;
    if (opener) opener.setAttribute("aria-expanded", "true");
    d.showModal();
    inner.scrollTop = 0;
    serial += 1;
    d.dataset.receiptOpened = String(serial);
    return true;
  }
  // The sentence of the scene's text that holds a mark, for the list at the end.
  function sentenceAround(mark) {
    const scene = sceneOf(mark.scene);
    const text = scene ? fieldText(scene, mark.field) : null;
    if (!text) return mark.said;
    // A sentence ends at . ! or ? before a space or the end: "29.3" goes on.
    const ends = (i) => /[.!?]/.test(text[i]) && (i + 1 >= text.length || /\s/.test(text[i + 1]));
    let a = mark.start, b = mark.end;
    while (a > 0 && !ends(a - 1)) a -= 1;
    while (b < text.length && !ends(b)) b += 1;
    return text.slice(a, b + 1).trim();
  }

  // ---- the links
  // `figure`: the element is a figure in the text (class receipt-link), not
  // a button in the list at the end.
  function arm(el, claimId, figure = true) {
    if (el.dataset.receipt) return;
    el.dataset.receipt = claimId;
    if (figure) el.classList.add("receipt-link");
    if (!el.matches("button, a[href]")) { el.setAttribute("role", "button"); el.setAttribute("tabindex", "0"); }
    el.setAttribute("aria-haspopup", "dialog");
    el.setAttribute("aria-expanded", "false");
    if (!el.title) el.title = "Show how this number was worked out";
    el.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); open(claimId, el); });
    el.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      if (el.matches("button, a[href]") && e.key === "Enter") return;   // the click does it
      e.preventDefault(); e.stopPropagation(); open(claimId, el);
    });
  }

  function armOther(el, i, figure = true) {
    const mark = OTHERS[i];
    if (el.dataset.receiptOther !== undefined) return;
    el.dataset.receiptOther = String(i);
    el.dataset.receiptKind = mark.kind;
    if (figure) el.classList.add("receipt-link", `receipt-link--${mark.kind}`);
    if (!el.matches("button, a[href]")) { el.setAttribute("role", "button"); el.setAttribute("tabindex", "0"); }
    el.setAttribute("aria-haspopup", "dialog");
    el.setAttribute("aria-expanded", "false");
    if (!el.title) el.title = mark.kind === "none" ? "Not checked against the data"
      : "Show where this number is in the data";
    el.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); openOther(i, el); });
    el.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      if (el.matches("button, a[href]") && e.key === "Enter") return;
      e.preventDefault(); e.stopPropagation(); openOther(i, el);
    });
  }

  const fieldText = (scene, path) => {
    let node = scene;
    for (const key of String(path).split(".")) node = node == null ? node : node[key];
    return typeof node === "string" ? node : null;
  };
  const placed = {};      // mark index -> the link, or null when it could not be placed
  const placedOther = {}; // the same for OTHERS
  // Wrap a mark's stretch of the scene's text in a link: the link, null when
  // the text changed or the stretch is taken, false while the scene is not drawn.
  function wrap(mark) {
    const scene = sceneOf(mark.scene);
    const section = document.getElementById(mark.scene);
    if (!scene || !section || !section.matches("[data-scene]")) return false;
    const text = fieldText(scene, mark.field);
    if (text === null || text.slice(mark.start, mark.end) !== mark.said) return null;
    const hosts = Array.from(section.querySelectorAll("h2, h3, p")).filter(n =>
      !n.closest("[data-mount], .scene-tools, .scene__source") && n.textContent === text);
    for (const host of hosts) {
      // Find the text node holding [start, end); a stretch already linked is skipped.
      let at = 0;
      const walker = document.createTreeWalker(host, NodeFilter.SHOW_TEXT);
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        const len = node.textContent.length;
        if (mark.start >= at && mark.end <= at + len) {
          if (node.parentElement.closest(".receipt-link")) break;
          const range = document.createRange();
          range.setStart(node, mark.start - at);
          range.setEnd(node, mark.end - at);
          const link = h("a", {});
          range.surroundContents(link);
          return link;
        }
        at += len;
      }
    }
    return hosts.length ? null : false;
  }
  function place(mark, i) {
    const link = wrap(mark);
    if (link === false) return false;
    placed[i] = link;
    if (link) {
      arm(link, mark.claim);
      if (noteOf[mark.claim]) link.dataset.receiptNote = String(noteOf[mark.claim]);
    }
    return true;
  }
  function placeOther(mark, i) {
    const link = wrap(mark);
    if (link === false) return false;
    placedOther[i] = link;
    if (link) {
      armOther(link, i);
      link.dataset.receiptNote = String(otherNote[i]);
    }
    return true;
  }
  function placeAll() {
    let done = true;
    MARKS.forEach((mark, i) => { if (placed[i] === undefined && !place(mark, i)) done = false; });
    OTHERS.forEach((mark, i) => { if (placedOther[i] === undefined && !placeOther(mark, i)) done = false; });
    return done;
  }
  // ---- the list at the end: every checked number, numbered as its footnote
  const noteOf = {};            // claim id -> its footnote number, in reading order
  MARKS.forEach(m => { if (!noteOf[m.claim]) noteOf[m.claim] = Object.keys(noteOf).length + 1; });
  // The numbers no claim backs come after the claims', in reading order.
  const otherNote = {};         // OTHERS index -> its footnote number
  OTHERS.forEach((m, i) => { otherNote[i] = Object.keys(noteOf).length + i + 1; });
  const nextNote = () => 1 + Math.max(0, ...Object.values(noteOf), ...Object.values(otherNote));
  const unchecked = OTHERS.filter(m => m.kind === "none").length;
  let index = null;
  const indexTitle = (n) =>
    `How the ${n === 1 ? "number" : `${n} numbers`} in this story ${n === 1 ? "was" : "were"} checked`
    + (unchecked ? ` (${unchecked === n ? (n === 1 ? "it was not" : "they were not")
      : `${unchecked} ${unchecked === 1 ? "was" : "were"} not`})` : "");
  const indexCount = () => Object.keys(noteOf).length + OTHERS.length;
  function buildIndex() {
    if (index || !indexCount()) return;
    const host = document.querySelector(".outro__inner");
    if (!host) return;
    const ids = Object.keys(noteOf);
    const list = h("ol", { class: "receipts-index__list receipts-index__claims" });
    for (const id of ids) list.append(indexEntry(id));
    index = h("details", { class: "receipts-index", "data-receipts-index": "" },
      h("summary", {}, indexTitle(indexCount())),
      h("p", { class: "receipts-index__lede" }, OTHERS.length
        ? "The numbers a claim backs are worked out again from the data inside this page. "
          + "The others follow, each with whether the data holds it. In print, each one is a "
          + "numbered footnote."
        : "Each figure below is worked out again from the data inside this page. In print, "
          + "each one is a numbered footnote."),
      list);
    if (OTHERS.length) {
      const rest = h("ol", { class: "receipts-index__list receipts-index__others",
        start: String(otherNote[0]) });
      OTHERS.forEach((m, i) => rest.append(otherEntry(i)));
      index.append(h("p", { class: "receipts-index__head" }, "Not worked out by a claim"), rest);
    }
    // In slides mode a click or a key on the list must not move the deck.
    index.addEventListener("click", (e) => e.stopPropagation());
    index.addEventListener("keydown", (e) => { if (e.key === " " || e.key === "Enter") e.stopPropagation(); });
    const credits = host.querySelector(".outro__credits");
    host.insertBefore(index, credits || null);
  }
  // A figure a custom scene hands over (STORY.receipt) joins the list too:
  // it is a checked number like any other.
  function noteFor(id) {
    if (!noteOf[id]) {
      noteOf[id] = nextNote();
      if (index) {
        index.querySelector(".receipts-index__claims").append(indexEntry(id));
        index.querySelector("summary").textContent = indexTitle(indexCount());
      } else buildIndex();
    }
    return noteOf[id];
  }
  function indexEntry(id) {
    const claim = claimOf(id);
    const r = claim ? compute(claim) : null;
    const li = h("li", { id: `receipt-note-${noteOf[id]}`, "data-receipt-note": String(noteOf[id]) });
    li.append(h("span", { class: "receipts-index__said" }, (claim && claim.text) || id));
    if (r && r.value !== null) {
      const eq = equation(r, "");
      const bits = r.parts.map(p => {
        const span = h("span", {});
        span.append(`${NAMES[p.name] || p.name}: `, ...operandLabel(p, r.rows.length), ` = ${num(p.got.value)}`);
        return span;
      });
      const math = h("span", { class: "receipts-index__math" });
      if (eq) math.append(eq, ". ");
      bits.forEach((b, j) => { if (j) math.append("; "); math.append(b); });
      math.append(".");
      const rk = ranking(claim, r);
      if (rk) {
        const where = rk.pos > 0 ? ordinal(rk.pos) : rk.pos === -1 ? "last" : ordinal(rk.scored.length + rk.pos + 1);
        math.append(` ${rk.me} ranks ${where} of ${rk.scored.length} by ${rk.by}.`);
      }
      li.append(" ", math);
    }
    const proof = h("button", { type: "button", class: "receipts-index__proof" }, "Show the proof");
    arm(proof, id, false);
    li.append(" ", proof);
    return li;
  }
  function otherEntry(i) {
    const mark = OTHERS[i];
    const li = h("li", { id: `receipt-note-${otherNote[i]}`, "data-receipt-note": String(otherNote[i]),
      "data-receipt-kind": mark.kind });
    li.append(h("span", { class: "receipts-index__said" }, `“${mark.said}”`), " in “",
      sentenceAround(mark), "” ",
      h("span", { class: "receipts-index__math" }, mark.kind === "none"
        ? "Not checked against the data: no claim works it out and no value in the data gives it."
        : Array.isArray(mark.rows) && mark.rows.length
          ? `In the data (${mark.rows.length === 1 ? "one row" : `${mark.rows.length} rows`}), not worked out by a claim.`
          : "The data accounts for it (a value, or a count, total, average or share), not worked out by a claim."));
    const proof = h("button", { type: "button", class: "receipts-index__proof" },
      mark.kind === "none" ? "Why" : "Show where");
    armOther(proof, i, false);
    li.append(" ", proof);
    return li;
  }
  // Print: the list opens, so every footnote has its arithmetic on paper.
  let wasOpen = null;
  window.addEventListener("beforeprint", () => { if (index) { wasOpen = index.open; index.open = true; } });
  window.addEventListener("afterprint", () => { if (index && wasOpen !== null) index.open = wasOpen; wasOpen = null; });

  function start() {
    // A story.js that loads late (as a module) replaces window.STORY: add it again.
    if (window.STORY && !window.STORY.receipt) window.STORY.receipt = receipt;
    if (!supported || !(MARKS.length || OTHERS.length)) return;
    buildIndex();
    if (placeAll()) return;
    const obs = new MutationObserver(() => { if (placeAll()) obs.disconnect(); });
    obs.observe(document.body, { childList: true, subtree: true });
    setTimeout(() => obs.disconnect(), 15000);
  }

  // A custom scene draws its own text: it can hand over the element that
  // shows a claim's figure.  window.STORY.receipt(el, "claim-id")
  function receipt(el, claimId) {
    const claim = claimOf(claimId);
    if (!supported || !(el instanceof Element) || !claim || !claim.from) return false;
    arm(el, claimId);
    el.dataset.receiptNote = String(noteFor(claimId));
    return true;
  }
  window.STORY = window.STORY || {};
  window.STORY.receipt = receipt;
  window.__DSTORY_RECEIPTS_RT__ = { marks: MARKS, placed, compute, agrees, open, receipt, supported,
                                    ranking, notes: noteOf, slides: slidesMode,
                                    others: OTHERS, placedOther, openOther, otherNotes: otherNote };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start, { once: true });
  else start();
})();
