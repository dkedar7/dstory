// story.js — orchestration. Reads window.__STORY_DATA__ (injected at bundle time)
// or fetches data.json (dev mode), then builds scenes.
//
// Per-scene chart code lives in scenes/<scene-id>.js — author writes those.
// Each scene file calls window.STORY.register("scene-id", drawFn).
//
// Motion One is loaded via a tiny module-to-global wrapper in index.html
// and exposed on window.MOTION = { animate, stagger, inView, scroll }.
// (We avoid ES-module imports in this file so the bundled HTML works under
// the file:// protocol — browsers block cross-origin module fetches there.)

const SCENE_RENDERERS = {};

// Read Motion at call time, not at module-load — the ESM shim may not have
// resolved yet. Each call falls back to a no-op if Motion isn't ready.
const animate = (...args) => (window.MOTION?.animate || (() => {}))(...args);
const stagger = (...args) => (window.MOTION?.stagger || (() => 0))(...args);
const inView  = (target, fn, opts) =>
  (window.MOTION?.inView || ((t, f) => f({ target: t })))(target, fn, opts);

function register(id, fn) {
  SCENE_RENDERERS[id] = fn;
}

// ---------- tooltips (#80) ----------
// STORY.tooltip(g, marks, { along }) names the mark under the pointer, where
// `marks` are [{ x, y, w, h, text }] in the coordinates of the SVG group `g`
// (w and h are for bars; a mark may have `boxes`, a list of such places).
// along: "x" takes the nearest mark by x wherever the pointer is in the
// chart, as on a line; "y" the nearest row; without it, the nearest mark
// within reach. STORY.tooltip(selection, d => "text") does the same for the
// elements of a D3 selection, for a scene script of your own.
// A mouse or pen hovers; a tap shows a mark in a scroll story (in a deck a tap
// turns the page). By keyboard, the chart explorer reads the same values out.
// "tooltip": false on a scene turns it off. The text is set as text, never as
// HTML.
const TIP = { mounts: new WeakMap(), box: null, dot: null, owner: null };
const TIP_REACH = 32;     // px

function tipParts() {
  if (TIP.box) return;
  TIP.box = el("div", { class: "story-tip", "aria-hidden": "true", hidden: "" });
  TIP.dot = el("div", { class: "story-tip__mark", "aria-hidden": "true", hidden: "" });
  document.body.append(TIP.dot, TIP.box);
  window.addEventListener("scroll", hideTip, { passive: true });
  window.addEventListener("resize", hideTip);
}

function hideTip() {
  if (TIP.box) TIP.box.hidden = TIP.dot.hidden = true;
  TIP.owner = null;
}

// Where a mark is on the screen: [{ left, top, right, bottom }].
function tipPlaces(set, mark) {
  if (mark.node) {
    const r = mark.node.getBoundingClientRect();
    return r.width || r.height ? [r] : [];
  }
  const m = set.node.getScreenCTM?.();
  if (!m) return [];
  return (mark.boxes || [mark]).map(b => {
    const left = m.a * b.x + m.e, top = m.d * b.y + m.f;
    return { left, top, right: left + m.a * (b.w || 0), bottom: top + m.d * (b.h || 0) };
  });
}

function showTip(state, hit) {
  tipParts();
  const { place, mark } = hit, edge = 8;
  const text = typeof mark.text === "function" ? mark.text() : mark.text;
  TIP.owner = state;
  TIP.box.textContent = text;
  TIP.box.hidden = false;
  const cx = (place.left + place.right) / 2;
  const small = place.right - place.left < 2 && place.bottom - place.top < 2;
  TIP.dot.hidden = !small;
  TIP.dot.style.transform = `translate(${cx}px, ${place.top}px)`;
  const r = TIP.box.getBoundingClientRect(), wide = document.documentElement.clientWidth;
  const left = Math.max(edge, Math.min(wide - r.width - edge, cx - r.width / 2));
  const above = place.top - r.height - 12;
  const top = above >= edge ? above
    : Math.min(window.innerHeight - r.height - edge, place.bottom + 12);
  TIP.box.style.transform = `translate(${Math.round(left)}px, ${Math.round(top)}px)`;
}

// The mark nearest the pointer, or null.
function nearestMark(state, px, py) {
  let best = null;
  for (const set of state.sets) {
    if (!set.node?.isConnected && !set.marks[0]?.node?.isConnected) continue;
    for (const mark of set.marks) {
      for (const place of tipPlaces(set, mark)) {
        const dx = Math.max(place.left - px, 0, px - place.right);
        const dy = Math.max(place.top - py, 0, py - place.bottom);
        const far = Math.hypot(dx, dy);
        if (!set.along && far > TIP_REACH) continue;
        const key = set.along === "x" ? [dx, dy] : set.along === "y" ? [dy, dx] : [far, 0];
        if (!best || key[0] < best.key[0] || (key[0] === best.key[0] && key[1] < best.key[1]))
          best = { key, mark, place };
      }
    }
  }
  return best;
}

function tooltip(target, marks, opts = {}) {
  const nodes = typeof target?.nodes === "function" ? target.nodes()
    : target instanceof Element ? [target] : [...(target || [])];
  const first = nodes.find(Boolean);
  const mount = first?.closest?.("[data-mount]");
  if (!mount || mount.dataset.tooltip === "off") return;
  const set = typeof marks === "function"
    ? { node: null, along: opts.along, marks: nodes.map((node, i) => (
      { node, text: () => marks.call(node, node.__data__, i) })) }
    : { node: first, along: opts.along, marks };
  if (!set.marks.length) return;
  let state = TIP.mounts.get(mount);
  if (state) { state.sets.push(set); return; }
  state = { sets: [set] };
  TIP.mounts.set(mount, state);

  const point = (e) => {
    const hit = nearestMark(state, e.clientX, e.clientY);
    if (hit) showTip(state, hit); else if (TIP.owner === state) hideTip();
  };
  let frame = 0;
  mount.addEventListener("pointermove", (e) => {
    if (e.pointerType === "touch") return;      // a finger that moves is scrolling
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => point(e));
  });
  mount.addEventListener("pointerleave", (e) => {
    cancelAnimationFrame(frame);
    if (e.pointerType !== "touch" && TIP.owner === state) hideTip();
  });
  mount.addEventListener("click", (e) => {      // a tap, never a scroll
    if (e.pointerType === "touch" && !document.body.classList.contains("story-mode--slides")) point(e);
  });
  document.addEventListener("click", (e) => {
    if (TIP.owner === state && !mount.contains(e.target)) hideTip();
  });
}

// A Vizzu chart is a canvas: it says itself which marker the pointer is over.
function vizzuTips(chart, mount) {
  if (mount.dataset.tooltip === "off") return;
  let mouse = false, x = 0, y = 0;
  const seen = (e) => { mouse = e.pointerType !== "touch"; x = e.clientX; y = e.clientY; };
  mount.addEventListener("pointermove", seen, { capture: true, passive: true });
  mount.addEventListener("pointerleave", () => { mouse = false; if (TIP.owner === chart) hideTip(); });
  const num = (v) => v.toLocaleString("en-US",
    Math.abs(v) < 1 ? { maximumSignificantDigits: 3 } : { maximumFractionDigits: 2 });
  chart.on("pointermove", (e) => {
    const t = e.target?.tagName === "plot-marker-label" ? e.target.parent : e.target;
    if (!mouse || t?.tagName !== "plot-marker") { if (TIP.owner === chart) hideTip(); return; }
    const names = Object.values(t.categories || {}).join(", ");
    const values = Object.entries(t.values || {}).filter(([, v]) => typeof v === "number")
      .map(([k, v]) => /^(value|y|amount)$/i.test(k) ? num(v) : `${k}: ${num(v)}`);
    if (!values.length) return;
    const one = values.length === 1 && !values[0].includes(": ") && names;
    showTip(chart, { mark: { text: one ? `${names}: ${values[0]}` : [names, ...values].filter(Boolean).join("\n") },
      place: { left: x - 2, right: x + 2, top: y - 4, bottom: y + 4 } });
  });
}

// How to write these dates: "2024", "Mar 2024", "Mar 5, 2024" or with the time,
// whichever tells them apart.
function dateText(dates) {
  const every = f => dates.every(d => f(d));
  const midnight = every(d => +d % 864e5 === 0);
  const first = midnight && every(d => d.getUTCDate() === 1);
  return d3.utcFormat(first && every(d => d.getUTCMonth() === 0) ? "%Y"
    : first ? "%b %Y" : midnight ? "%b %-d, %Y" : "%b %-d, %Y, %H:%M");
}

// ---------- figure scenes (#77) ----------
// scene.figure names a picture of the author's own: a matplotlib figure saved
// as SVG, or an SVG / PNG file ("figures/trend.svg", or {src, narrow} with a
// second drawing for phones). `dstory bundle` inlines it as an inert
// <template data-dstory-figure="scene-id">, cleaned and restyled to the theme;
// this puts it into the scene's mount. In dev mode (`dstory preview`) there is
// no template, so the file is fetched from the project and shown as drawn.
// A scene script of your own can call window.STORY.figure(mount, scene) and
// then draw on top of it.
function mountFigure(mount, scene) {
  if (!mount || !scene || !scene.figure) return null;
  const cover = scene.kind === "bleed";   // a bleed figure fills the scene
  const fit = (node) => {
    if (cover && node.tagName.toLowerCase() === "svg") {
      node.setAttribute("preserveAspectRatio", "xMidYMid slice");
    }
    return node;
  };
  const tpl = Array.from(document.querySelectorAll("template[data-dstory-figure]"))
    .find(t => t.getAttribute("data-dstory-figure") === scene.id);
  if (tpl) {
    const nodes = Array.from(tpl.content.cloneNode(true).children).map(fit);
    mount.append(...nodes);
    return nodes[0] || null;
  }
  const spec = typeof scene.figure === "string" ? { src: scene.figure } : scene.figure;
  const fallback = () => {
    if (scene.alt && !mount.childElementCount) {
      mount.append(el("p", { class: "scene__fallback" }, scene.alt));
    }
  };
  for (const [key, variant] of [["src", spec.narrow ? "wide" : ""], ["narrow", "narrow"]]) {
    const src = spec[key];
    if (typeof src !== "string" || !src) continue;
    const cls = "figure" + (variant ? ` figure--${variant}` : "");
    if (!/\.svg$/i.test(src)) {
      mount.append(el("img", { class: cls, src, alt: scene.alt || "", "data-figure": scene.id }));
      continue;
    }
    fetch(src).then(r => { if (!r.ok) throw new Error(r.status); return r.text(); }).then(text => {
      const svg = new DOMParser().parseFromString(text, "image/svg+xml").documentElement;
      if (!svg || svg.tagName.toLowerCase() !== "svg") throw new Error("not an SVG");
      svg.querySelectorAll("script, foreignObject").forEach(n => n.remove());
      const w = parseFloat(svg.getAttribute("width")), h = parseFloat(svg.getAttribute("height"));
      if (!svg.getAttribute("viewBox") && w > 0 && h > 0) svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
      if (w > 0) svg.style.setProperty("--figure-w", `${/pt\s*$/.test(svg.getAttribute("width")) ? w * 4 / 3 : w}px`);
      svg.removeAttribute("width");
      svg.removeAttribute("height");
      svg.setAttribute("class", cls);
      svg.setAttribute("data-figure", scene.id);
      mount.append(fit(document.importNode(svg, true)));
    }).catch(err => {
      console.warn(`[dstory] figure "${src}" for scene "${scene.id}" could not be shown:`, err?.message || err);
      fallback();
    });
  }
  return null;
}
window.STORY = { register, figure: mountFigure, focus: (id) => FOCUS[id] || null, tooltip, dateText };

// Wait for Motion to load before init (so opening animations actually animate).
function waitForMotion(timeoutMs = 2500) {
  return new Promise(resolve => {
    if (window.MOTION) return resolve();
    const t = setTimeout(resolve, timeoutMs);  // proceed anyway after timeout
    const check = setInterval(() => {
      if (window.MOTION) { clearInterval(check); clearTimeout(t); resolve(); }
    }, 30);
  });
}

const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

async function getData() {
  if (window.__STORY_DATA__) return window.__STORY_DATA__;
  const res = await fetch("data.json");
  return res.json();
}

function el(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") n.className = v;
    else if (k === "html") n.innerHTML = v;
    else n.setAttribute(k, v);
  }
  for (const k of kids) {
    if (k == null) continue;
    n.append(typeof k === "string" ? document.createTextNode(k) : k);
  }
  return n;
}

function renderHero(meta) {
  const h = document.querySelector(".hero");
  if (!h) return;
  if (meta.hero_image) {
    const bg = h.querySelector(".hero__bg");
    if (bg) {
      bg.classList.add("hero__bg--image");
      bg.style.backgroundImage = `url("${meta.hero_image}")`;
    }
  }
  h.querySelector(".hero__eyebrow").textContent = meta.subtitle || "";
  h.querySelector(".hero__headline").textContent = meta.title || "Untitled";
  h.querySelector(".hero__deck").textContent = meta.deck || "";
  h.querySelector(".hero__author").textContent = meta.author || "";
  h.querySelector(".hero__date").textContent = meta.published || "";

  if (!reduceMotion) {
    animate(
      [h.querySelector(".hero__eyebrow"), h.querySelector(".hero__headline"),
       h.querySelector(".hero__deck"), h.querySelector(".hero__byline")],
      { opacity: [0, 1], y: [16, 0] },
      { duration: 0.8, easing: [0.22, 1, 0.36, 1], delay: stagger(0.12, { start: 0.1 }) }
    );
  }
}

function renderSources(sources = [], meta = {}) {
  const ul = document.getElementById("sources");
  if (!ul) return;
  // A source may be a plain string: it is the name, and a bare web address
  // is the link as well (#83).
  const list = (Array.isArray(sources) ? sources : [sources]).filter(s => s != null && s !== "");
  ul.replaceChildren(...list.map(src => {
    const s = typeof src === "string"
      ? (/^https?:\/\/\S+$/i.test(src.trim()) ? { name: src.trim(), url: src.trim() } : { name: src.trim() })
      : src;
    const li = el("li");
    // Only http(s), mailto or a relative link: never javascript: or data: (#44).
    // Browsers drop tabs/newlines anywhere and leading controls, as here.
    const bare = String(s.url || "").replace(/[\t\n\r]/g, "").replace(/^[\x00-\x20]+/, "");
    const scheme = /^([a-z][a-z0-9+.-]*):/i.exec(bare);
    if (s.url && (!scheme || /^(https?|mailto)$/i.test(scheme[1]))) {
      li.append(el("a", { href: s.url, target: "_blank", rel: "noopener" }, s.name));
      if (s.accessed) li.append(el("span", { class: "outro__accessed" }, ` · accessed ${s.accessed}`));
    } else {
      li.textContent = s.name;
    }
    return li;
  }));
  const author = document.getElementById("credits-author");
  const pub = document.getElementById("credits-published");
  if (author) author.textContent = meta.author || "";
  if (pub) pub.textContent = meta.published || "";
  // index.html puts a "·" between the two. Keep it only when both are there,
  // and drop the whole line when neither is.
  const sep = author && author.nextSibling;
  if (sep && sep.nodeType === 3) sep.textContent = meta.author && meta.published ? " · " : " ";
  const line = (author || pub) && (author || pub).closest(".outro__credits");
  if (line) line.style.display = meta.author || meta.published ? "" : "none";
}

function buildScene(scene) {
  let node;
  if (scene.kind === "scrolly")      node = buildScrollyScene(scene);
  else if (scene.kind === "bleed")   node = buildBleedScene(scene);
  else if (scene.kind === "pinned")  node = buildPinnedScene(scene);
  else if (scene.kind === "vizzu")   node = buildVizzuScene(scene);
  else if (scene.kind === "custom")  node = buildCustomScene(scene);
  else if (scene.kind === "focus")   node = buildFocusScene(scene);
  else                                node = buildSimpleScene(scene);
  // Apply width modifier if set (default | narrow | wide | full)
  if (scene.width && scene.width !== "default") {
    node.classList.add("scene--w-" + scene.width);
  }
  if (scene.tooltip === false) {
    const mount = node.matches("[data-mount]") ? node : node.querySelector("[data-mount]");
    if (mount) mount.dataset.tooltip = "off";
  }
  // Text alternative for the chart (scene.alt) → expose the mount to
  // screen readers. Without it the chart is a silent <div> of SVG paths.
  if (scene.alt) {
    const mount = node.matches("[data-mount]") ? node : node.querySelector("[data-mount]");
    if (mount) {
      mount.setAttribute("role", "img");
      mount.setAttribute("aria-label", scene.alt);
    }
  }
  return node;
}

function buildSimpleScene(scene) {
  const wrap = el("section", { class: "scene scene--simple", "data-scene": scene.id, id: scene.id });
  if (scene.chrome !== false) {
    wrap.append(el("h2", {}, scene.headline || ""));
    if (scene.commentary) wrap.append(el("p", {}, scene.commentary));
  }
  wrap.append(el("div", { class: "scene__graphic", "data-mount": scene.id }));
  if (scene.chrome !== false && scene.source_line) {
    wrap.append(el("p", { class: "scene__source" }, scene.source_line));
  }
  return wrap;
}

function buildCustomScene(scene) {
  // Chrome-free: no h2, no p, no .scene__graphic wrapper. The renderer gets
  // the full <section> as its mount and owns the entire DOM. Use for
  // typography animations, bespoke layouts, embedded interactives, etc.
  const wrap = el("section", {
    class: "scene scene--custom", "data-scene": scene.id, id: scene.id, "data-mount": scene.id,
  });
  return wrap;
}

// The scene's own headline and commentary, for kinds whose body is steps or a
// pinned graphic. Without this, scrolly and pinned scenes dropped them (#28).
function sceneLede(scene) {
  if (scene.chrome === false || !(scene.headline || scene.commentary)) return null;
  const lede = el("header", { class: "scene__lede" });
  if (scene.headline) lede.append(el("h2", {}, scene.headline));
  if (scene.commentary) lede.append(el("p", {}, scene.commentary));
  return lede;
}

function buildScrollyScene(scene) {
  const wrap = el("section", { class: "scene scene--scrolly", "data-scene": scene.id, id: scene.id });
  wrap.append(el("div", { class: "scene__graphic", "data-mount": scene.id }));
  const text = el("div", { class: "scene__text" });
  const lede = sceneLede(scene);
  if (lede) text.append(lede);
  (scene.steps || []).forEach((step, i) => {
    const s = el("div", { class: "step", "data-step": String(i) });
    s.append(el("h3", {}, step.headline || ""));
    if (step.commentary) s.append(el("p", {}, step.commentary));
    text.append(s);
  });
  wrap.append(text);
  if (scene.source_line) wrap.append(el("p", { class: "scene__source" }, scene.source_line));
  return wrap;
}

function buildBleedScene(scene) {
  const wrap = el("section", { class: "scene scene--bleed", "data-scene": scene.id, id: scene.id });
  wrap.append(el("div", { class: "scene__bleedbg", "data-mount": scene.id }));
  const inner = el("div", { class: "scene__bleedinner" });
  inner.append(el("h2", {}, scene.headline || ""));
  if (scene.commentary) inner.append(el("p", {}, scene.commentary));
  wrap.append(inner);
  return wrap;
}

function buildPinnedScene(scene) {
  const wrap = el("section", { class: "scene scene--pinned", "data-scene": scene.id, id: scene.id });
  const lede = sceneLede(scene);
  if (lede) wrap.append(lede);
  const pin = el("div", { class: "scene__pin", "data-mount": scene.id });
  wrap.append(pin);
  if (scene.source_line) wrap.append(el("p", { class: "scene__source" }, scene.source_line));
  return wrap;
}

function buildVizzuScene(scene) {
  // Same shape as scrolly: sticky chart + stepping text. The chart is a Vizzu
  // canvas that morphs between frames on each step.
  const wrap = el("section", { class: "scene scene--scrolly scene--vizzu", "data-scene": scene.id, id: scene.id });
  wrap.append(el("div", { class: "scene__graphic", "data-mount": scene.id }));
  const text = el("div", { class: "scene__text" });
  if (scene.headline) {
    const heading = el("h3", { class: "scene--vizzu__headline" }, scene.headline);
    text.append(heading);
  }
  (scene.frames || []).forEach((frame, i) => {
    const s = el("div", { class: "step", "data-step": String(i) });
    s.append(el("h3", {}, frame.headline || ""));
    if (frame.commentary) s.append(el("p", {}, frame.commentary));
    text.append(s);
  });
  wrap.append(text);
  if (scene.source_line) wrap.append(el("p", { class: "scene__source" }, scene.source_line));
  return wrap;
}

function activateScrollyScene(sceneEl, scene, data, slidesMode = false) {
  const renderer = SCENE_RENDERERS[scene.id];
  if (!renderer) return null;
  const mount = sceneEl.querySelector(`[data-mount="${scene.id}"]`);
  const ctrl = renderer(mount, data, scene); // expected to return { onStep(i, dir) } or null
  if (slidesMode) return ctrl;  // slides controller drives onStep

  const scroller = scrollama();
  scroller.setup({
    step: sceneEl.querySelectorAll(".step"),
    offset: 0.5,
    debug: false,
  }).onStepEnter(({ element, index, direction }) => {
    element.classList.add("is-active");
    if (ctrl && typeof ctrl.onStep === "function") ctrl.onStep(index, direction);
  }).onStepExit(({ element, direction }) => {
    if (direction === "up") element.classList.remove("is-active");
  });

  window.addEventListener("resize", () => scroller.resize());
  return ctrl;
}

function activateBleedScene(sceneEl, scene, data, slidesMode = false) {
  const renderer = SCENE_RENDERERS[scene.id];
  if (renderer) {
    const mount = sceneEl.querySelector(`[data-mount="${scene.id}"]`);
    renderer(mount, data, scene);
  }
  if (slidesMode || reduceMotion) return null;  // slides controller handles entry; CSS drives the rest
  inView(sceneEl, () => {
    animate(
      [sceneEl.querySelector("h2"), sceneEl.querySelector("p")].filter(Boolean),
      { opacity: [0, 1], y: [12, 0] },
      { duration: 0.7, easing: [0.22, 1, 0.36, 1], delay: stagger(0.12, { start: 0.1 }) }
    );
  }, { margin: "0px 0px -25% 0px" });
  return null;
}

function activatePinnedScene(sceneEl, scene, data, slidesMode = false) {
  const renderer = SCENE_RENDERERS[scene.id];
  if (!renderer) return null;
  const mount = sceneEl.querySelector(`[data-mount="${scene.id}"]`);
  const ctrl = renderer(mount, data, scene);
  if (!ctrl || typeof ctrl.onProgress !== "function") return ctrl;
  if (slidesMode) {
    // Pinned scenes are scroll-progress driven; in slides mode, show end state.
    ctrl.onProgress(1);
    return ctrl;
  }

  // Use IntersectionObserver + requestAnimationFrame for progress 0..1
  let raf = null;
  const update = () => {
    const r = sceneEl.getBoundingClientRect();
    const total = r.height - window.innerHeight;
    const p = Math.min(1, Math.max(0, -r.top / total));
    ctrl.onProgress(p);
    raf = null;
  };
  const onScroll = () => { if (!raf) raf = requestAnimationFrame(update); };
  window.addEventListener("scroll", onScroll, { passive: true });
  window.addEventListener("resize", onScroll);
  update();
  return ctrl;
}

function revealOnEnter(sceneEl) {
  // Gentle entry reveal for simple scenes (headline → commentary → chart).
  // Skipped under prefers-reduced-motion; harmless no-op if Motion is absent.
  if (reduceMotion) return;
  const targets = [
    sceneEl.querySelector(":scope > h2"),
    sceneEl.querySelector(":scope > p"),
    sceneEl.querySelector(".scene__graphic"),
  ].filter(Boolean);
  if (!targets.length) return;
  inView(sceneEl, () => {
    animate(
      targets,
      { opacity: [0, 1], y: [14, 0] },
      { duration: 0.65, easing: [0.22, 1, 0.36, 1], delay: stagger(0.1) }
    );
  }, { margin: "0px 0px -18% 0px" });
}

function activateSimpleScene(sceneEl, scene, data, slidesMode = false) {
  if (!slidesMode) revealOnEnter(sceneEl);
  const renderer = SCENE_RENDERERS[scene.id];
  if (!renderer) return null;
  const mount = sceneEl.querySelector(`[data-mount="${scene.id}"]`);
  // Render immediately. Renderer may use inView internally for entry animations.
  return renderer(mount, data, scene);
}

function activateCustomScene(sceneEl, scene, data, slidesMode = false) {
  // The section IS the mount. The renderer owns the entire DOM and is free to
  // build any layout, including reading scene.headline / scene.commentary /
  // scene.source_line itself if it wants to display them.
  const renderer = SCENE_RENDERERS[scene.id];
  if (!renderer) {
    console.warn(`[dstory] kind:"custom" scene "${scene.id}" has no registered renderer.`);
    return null;
  }
  return renderer(sceneEl, data, scene);
}

// ---------- focus scenes (#79) ----------
// kind:"focus" moves a camera over one picture as the reader scrolls: the
// scene's figure (an SVG or a PNG), sticky beside its steps. A step may
// zoom_to a target, pan_to a point [x, y] (fractions of the picture), set a
// scale, and highlight targets. A target is a CSS selector inside the SVG
// ("#coal", ".north") or a box [x0, y0, x1, y1] in fractions of the picture.
// The camera stays where a step leaves it; "scale": 1 shows the whole picture
// again. A highlight lasts for its own step. Under prefers-reduced-motion the
// camera cuts instead of gliding. window.STORY.focus(id) is the scene's
// controller: show(i) and inspect(i), which the vetter uses.
const FOCUS = {};
const FOCUS_MAX_SCALE = 12;

const isBox = (t) => Array.isArray(t) && t.length === 4 && t.every(v => typeof v === "number");

function buildFocusScene(scene) {
  const wrap = buildScrollyScene(scene);
  wrap.classList.add("scene--focus");
  const mount = wrap.querySelector("[data-mount]");
  const frame = el("div", { class: "focus__frame" });
  frame.append(el("div", { class: "focus__stage" }));
  mount.append(frame);
  return wrap;
}

function activateFocusScene(sceneEl, scene, data, slidesMode = false) {
  const mount = sceneEl.querySelector(`[data-mount="${scene.id}"]`);
  const frame = mount.querySelector(".focus__frame");
  const stage = mount.querySelector(".focus__stage");
  const steps = scene.steps || [];
  const renderer = SCENE_RENDERERS[scene.id];
  const own = renderer ? renderer(stage, data, scene) : null;
  let current = -1;

  // The picture on screen: a figure with a second drawing for phones has two.
  const picture = () => {
    const all = Array.from(stage.children).filter(n => !n.classList.contains("focus__box"));
    return all.find(n => n.getClientRects().length) || all[0] || null;
  };
  const natural = (pic) => {
    if (!pic) return null;
    if (pic.tagName.toLowerCase() === "img") {
      return pic.naturalWidth ? [pic.naturalWidth, pic.naturalHeight] : null;
    }
    const vb = pic.viewBox && pic.viewBox.baseVal;
    if (vb && vb.width > 0 && vb.height > 0) return [vb.width, vb.height];
    const r = pic.getBoundingClientRect();
    return r.width > 0 && r.height > 0 ? [r.width, r.height] : null;
  };
  // The frame takes the picture's shape, as large as the card allows. A photo
  // is never shown larger than its own pixels.
  const fit = () => {
    const pic = picture();
    const size = natural(pic);
    if (!size) return;
    const cs = getComputedStyle(mount);
    const px = (v) => parseFloat(v) || 0;
    const cw = mount.clientWidth - px(cs.paddingLeft) - px(cs.paddingRight);
    let ch = mount.clientHeight - px(cs.paddingTop) - px(cs.paddingBottom);
    if (!(ch > 0)) ch = Infinity;
    let w = cw;
    if (pic.tagName.toLowerCase() === "img") w = Math.min(w, size[0]);
    let h = w * size[1] / size[0];
    if (h > ch) { h = ch; w = h * size[0] / size[1]; }
    frame.style.width = `${Math.max(0, w)}px`;
    frame.style.height = `${Math.max(0, h)}px`;
  };
  // "#coal" in data.json is "#fig-<scene>-coal" in the bundled figure (its
  // ids are made unique on the page); the selector as written is tried too.
  const matches = (target) => {
    const pic = picture();
    if (!pic || target == null || isBox(target)) return [];
    const out = [];
    for (const sel of (Array.isArray(target) ? target : [target])) {
      if (typeof sel !== "string" || !sel.trim()) continue;
      const scoped = pic.id
        ? sel.replace(/#([A-Za-z_][\w-]*)/g, (_, name) => "#" + CSS.escape(`${pic.id}-${name}`))
        : sel;
      for (const q of scoped === sel ? [sel] : [scoped, sel]) {
        let found = [];
        try { found = Array.from(pic.querySelectorAll(q)); } catch (_) { found = []; }
        if (found.length) { out.push(...found); break; }
      }
    }
    return out;
  };
  // A target's box in fractions of the picture. The stage's own transform
  // scales both rectangles alike, so the fractions do not depend on it.
  const boxOf = (target) => {
    if (isBox(target)) return target.slice();
    const rects = matches(target).map(n => n.getBoundingClientRect()).filter(r => r.width || r.height);
    const st = stage.getBoundingClientRect();
    if (!rects.length || !st.width || !st.height) return null;
    return [(Math.min(...rects.map(r => r.left)) - st.left) / st.width,
            (Math.min(...rects.map(r => r.top)) - st.top) / st.height,
            (Math.max(...rects.map(r => r.right)) - st.left) / st.width,
            (Math.max(...rects.map(r => r.bottom)) - st.top) / st.height];
  };
  const clampScale = (s) => Math.min(FOCUS_MAX_SCALE, Math.max(1, Number(s) || 1));
  const cameraFor = (i) => {
    let cam = { x: 0.5, y: 0.5, s: 1 };
    for (let k = 0; k <= i && k < steps.length; k++) {
      const st = steps[k] || {};
      if (st.zoom_to != null) {
        const b = boxOf(st.zoom_to);
        if (b) {
          const bw = Math.max(b[2] - b[0], 1e-3), bh = Math.max(b[3] - b[1], 1e-3);
          cam = { x: (b[0] + b[2]) / 2, y: (b[1] + b[3]) / 2,
                  s: st.scale != null ? st.scale : Math.min(0.8 / bw, 0.8 / bh) };
        }
      } else if (Array.isArray(st.pan_to) && st.pan_to.length === 2) {
        cam = { x: +st.pan_to[0], y: +st.pan_to[1], s: st.scale != null ? st.scale : cam.s };
      } else if (st.scale != null) {
        cam = { ...cam, s: st.scale };
      }
    }
    return { ...cam, s: clampScale(cam.s) };
  };

  const show = (i, opts = {}) => {
    current = i;
    fit();
    const cam = i < 0 ? { x: 0.5, y: 0.5, s: 1 } : cameraFor(i);
    // Keep the picture covering the frame: never pan past its edge.
    const tx = Math.min(0, Math.max(1 - cam.s, 0.5 - cam.s * cam.x)) * 100;
    const ty = Math.min(0, Math.max(1 - cam.s, 0.5 - cam.s * cam.y)) * 100;
    const instant = opts.instant || reduceMotion;
    if (instant) stage.style.transition = "none";
    stage.style.setProperty("--focus-s", String(cam.s));
    stage.style.transform = `translate(${tx}%, ${ty}%) scale(${cam.s})`;
    if (instant) { void stage.offsetWidth; stage.style.transition = ""; }

    stage.querySelectorAll(".is-focus-hl").forEach(n => n.classList.remove("is-focus-hl"));
    const hl = i >= 0 && steps[i] ? steps[i].highlight : null;
    let box = stage.querySelector(":scope > .focus__box");
    let lit = [];
    if (isBox(hl)) {
      if (!box) { box = el("div", { class: "focus__box", "aria-hidden": "true" }); stage.append(box); }
      const [x0, y0, x1, y1] = hl;
      Object.assign(box.style, { left: `${x0 * 100}%`, top: `${y0 * 100}%`,
                                 width: `${(x1 - x0) * 100}%`, height: `${(y1 - y0) * 100}%` });
      box.hidden = false;
    } else {
      if (box) box.hidden = true;
      lit = matches(hl);
      lit.forEach(n => n.classList.add("is-focus-hl"));
    }
    stage.classList.toggle("is-focusing", lit.length > 0);
    sceneEl.setAttribute("data-focus-step", String(i));
    return cam;
  };

  // What step i shows, measured with the camera already there: for the
  // vetter, which holds each target to the frame it must be seen in.
  const rectOf = (r) => ({ left: r.left, top: r.top, right: r.right, bottom: r.bottom,
                           width: r.width, height: r.height });
  const fractionRect = (b) => {
    const st = stage.getBoundingClientRect();
    return { left: st.left + b[0] * st.width, top: st.top + b[1] * st.height,
             right: st.left + b[2] * st.width, bottom: st.top + b[3] * st.height,
             width: (b[2] - b[0]) * st.width, height: (b[3] - b[1]) * st.height };
  };
  const inspect = (i) => {
    const cam = show(i, { instant: true });
    const st = steps[i] || {};
    const pic = picture();
    const one = (target, role) => {
      if (isBox(target)) return { role, target, found: 1, rect: fractionRect(target) };
      const found = matches(target);
      const b = found.length ? boxOf(target) : null;
      return { role, target, found: found.length, rect: b ? fractionRect(b) : null };
    };
    const targets = [];
    if (st.zoom_to != null) targets.push(one(st.zoom_to, "zoom_to"));
    if (st.highlight != null) {
      if (isBox(st.highlight)) targets.push(one(st.highlight, "highlight"));
      else for (const t of (Array.isArray(st.highlight) ? st.highlight : [st.highlight])) {
        targets.push(one(t, "highlight"));
      }
    }
    return { step: i, camera: cam, picture: pic ? pic.tagName.toLowerCase() : null,
             frame: rectOf(frame.getBoundingClientRect()), targets };
  };

  // The figure may arrive after the scene (a photo loads, preview fetches
  // the SVG): put the camera where it should be once it is there.
  const again = () => show(current, { instant: true });
  new MutationObserver(again).observe(stage, { childList: true });
  stage.addEventListener("load", again, true);
  if (typeof ResizeObserver === "function") new ResizeObserver(again).observe(mount);
  else window.addEventListener("resize", again);
  show(-1, { instant: true });

  const ctrl = {
    onStep(i, dir) {
      show(i);
      if (own && typeof own.onStep === "function") own.onStep(i, dir);
    },
    show, inspect, matches, step: () => current,
  };
  FOCUS[scene.id] = ctrl;
  if (slidesMode) return ctrl;    // the deck calls onStep for each step's slide

  const scroller = scrollama();
  scroller.setup({ step: sceneEl.querySelectorAll(".step"), offset: 0.5, debug: false })
    .onStepEnter(({ element, index, direction }) => {
      element.classList.add("is-active");
      ctrl.onStep(index, direction);
    })
    .onStepExit(({ element, index, direction }) => {
      if (direction !== "up") return;
      element.classList.remove("is-active");
      // A jump up (Home, a link) skips the steps in between, and only this
      // exit fires: put the camera where the step now above the line puts it,
      // or show the whole picture above the first step.
      const line = window.innerHeight * 0.5;
      let at = -1;
      sceneEl.querySelectorAll(".step").forEach((s, k) => {
        if (s.getBoundingClientRect().top <= line) at = k;
      });
      if (at < 0) show(-1);
      else if (at !== index - 1) ctrl.onStep(at, "up");
    });
  window.addEventListener("resize", () => scroller.resize());
  return ctrl;
}

function waitForVizzu(timeoutMs = 4000) {
  return new Promise(resolve => {
    if (window.Vizzu) return resolve(window.Vizzu);
    const t = setTimeout(() => resolve(null), timeoutMs);
    const check = setInterval(() => {
      if (window.Vizzu) { clearInterval(check); clearTimeout(t); resolve(window.Vizzu); }
    }, 30);
  });
}

function buildVizzuStyle() {
  // Map theme CSS custom properties → Vizzu style object so charts inherit theme.
  const cs = getComputedStyle(document.documentElement);
  const get = k => (cs.getPropertyValue(k) || "").trim();
  const palette = [1, 2, 3, 4, 5, 6, 7]
    .map(i => get(`--cat-${i}`)).filter(Boolean).join(" ");
  const ink     = get("--ink") || "#111";
  const inkSoft = get("--ink-soft") || "#666";
  const inkFaint= get("--ink-faint") || "#999";
  const bgElev  = get("--bg-elev") || "#fff";
  const fontDisplay = get("--font-display") || "Georgia, serif";
  const fontBody    = get("--font-body")    || "system-ui, sans-serif";

  return {
    fontFamily: fontBody,
    backgroundColor: bgElev,
    plot: {
      backgroundColor: bgElev,
      marker: { colorPalette: palette || undefined },
      xAxis: {
        label: { fontSize: 11, color: inkFaint },
        title: { color: inkSoft, fontSize: 11 },
        interlacing: { color: "#00000000" },   // hide alternating bands (transparent)
      },
      yAxis: {
        label: { fontSize: 11, color: inkFaint },
        title: { color: inkSoft, fontSize: 11 },
        interlacing: { color: "#00000000" },
      },
    },
    title: {
      fontFamily: fontDisplay,
      color: ink,
      fontSize: 18,
      paddingTop: 8, paddingBottom: 8,
    },
    legend: {
      label: { color: inkSoft, fontSize: 11 },
      title: { color: inkSoft, fontSize: 11 },
    },
    logo: { filter: "opacity(0)" },             // hide Vizzu logo
  };
}

// Vizzu writes a label under every category on the x axis and turns the
// labels when they are tight. With many periods on a phone that is not
// enough: thirteen years in 140 px run into each other (#86). So labels
// that would touch are skipped, which leaves every second or third year, as
// an axis drawn by hand would have. The labels' boxes come from Vizzu's own
// draw events, so an author's label style (a steeper angle, a smaller size)
// is measured as drawn. The mount records how many were drawn, as
// data-axis-labels="7/13", and which, as data-axis-shown="2000|2002|...".
function thinAxisLabels(chart, mount) {
  // Vizzu draws the labels in the order of their text (Apr, Aug, Dec), not
  // from left to right, so one is compared with every label already kept, not
  // with the one drawn before it (#141). Which to keep is chosen from the
  // whole row of the draw before: every label, or every second, third and so
  // on, with the first and the last always among them (#87).
  let row = [], kept = [], lineY = null, chosen = null;
  const need = (a, b) => a.flat ? (a.w + b.w) / 2 + 4
    : Math.min((a.h + 2) / a.sin, a.cos > 0.05 ? (Math.max(a.w, b.w) + 6) / a.cos : Infinity);
  const touch = (a, b) => Math.abs(a.at - b.at) < need(a, b);
  function choose(boxes) {
    const all = boxes.slice().sort((a, b) => a.at - b.at), n = all.length;
    const clear = r => r.every((b, i) => !i || !touch(r[i - 1], b));
    for (let step = 1; step < n; step++) {
      const pick = all.filter((_, i) => i % step === 0), end = all[n - 1];
      if (pick[pick.length - 1] !== end) {
        // Off the stride: the last takes the place of a label it would crowd.
        if (pick.length > 1 && (touch(pick[pick.length - 1], end)
            || (n - 1) % step < step / 2)) pick.pop();
        pick.push(end);
      }
      if (clear(pick)) return pick;
    }
    return all.slice(0, 1);
  }
  chart.on("draw-begin", () => { row = []; kept = []; lineY = null; });
  chart.on("plot-axis-label-draw", (event) => {
    try {
      if (event.target?.parent?.id !== "x") return;
      const outer = event.detail?.outerRect, inner = event.detail?.innerRect;
      const t = outer?.transform;
      if (!t || !inner?.size || !outer.size) return;
      const cos = t[0][0], sin = t[1][0], y = t[1][2];
      if (lineY === null) lineY = y;
      if (Math.abs(y - lineY) > 1) return;         // not along a straight axis (polar): leave it
      const flat = Math.abs(sin) < 0.05;
      // Flat labels are compared by their centres, turned ones by where they start.
      const box = { text: String(event.detail.text ?? event.target?.value ?? ""), flat,
        at: flat ? t[0][2] + outer.size.x / 2 : t[0][2],
        w: inner.size.x, h: inner.size.y, sin: Math.abs(sin), cos: Math.abs(cos) };
      row.push(box);
      if ((chosen && box.text && !chosen.has(box.text)) || kept.some(k => touch(k, box))) {
        event.preventDefault();
        return;
      }
      kept.push(box);
    } catch (_) { /* a Vizzu build with other event details: draw every label */ }
  });
  chart.on("draw-complete", () => {
    const said = row.length ? `${kept.length}/${row.length}` : "";
    if ((mount.dataset.axisLabels || "") !== said) mount.dataset.axisLabels = said;
    const shown = kept.slice().sort((a, b) => a.at - b.at).map(b => b.text).join("|");
    if ((mount.dataset.axisShown || "") !== shown) mount.dataset.axisShown = shown;
    chosen = row.length > 1 ? new Set(choose(row).map(b => b.text)) : null;
  });
}

// Vizzu puts its legend in a narrow column left of the plot and cuts the names
// that do not fit: "Swimming l" for "Swimming lessons", at any width (#87). The
// page writes the legend itself, in a row above the plot that wraps, and the
// chart gets the full width. Vizzu keeps its own when the author styles or
// places it, and when the colours are not one category's (a measure, two
// dimensions, more categories than the palette has).
function vizzuLegend(mount, scene, records, theme) {
  const user = scene.style || {};
  const palette = String((user.plot || theme.plot)?.marker?.colorPalette || "").split(/\s+/).filter(Boolean);
  const dims = new Set((scene.series || []).filter(s => s.type !== "measure").map(s => s.name));
  const frames = scene.frames || [];
  const channel = (cfg, name) => {
    const c = cfg?.channels && name in cfg.channels ? cfg.channels[name] : cfg?.[name];
    return c === undefined ? undefined
      : [].concat(c && typeof c === "object" && !Array.isArray(c) ? c.set ?? [] : c ?? []);
  };
  let box = null, key = null, pad = 0;
  // The colour a frame draws with, its own or the one left by the frames before.
  const colourAt = (i) => {
    for (let k = Math.min(i, frames.length - 1); k >= 0; k--) {
      const c = channel(frames[k]?.config, "color");
      if (c) return c;
    }
    return [];
  };
  const own = !user.legend && !frames.some(f => f.config && ("legend" in f.config
    || channel(f.config, "lightness")?.length || f.config.channels?.color?.range));
  const names = (i) => {
    const c = colourAt(i);
    if (!own || c.length !== 1 || !dims.has(c[0])) return null;
    const all = [...new Set(records.map(r => String(r[c[0]] ?? "")))];
    return all.length <= palette.length && all.every(Boolean) ? all : null;
  };
  const measure = () => box ? Math.ceil(box.getBoundingClientRect().height) + 6 : 0;
  return {
    // What frame i adds to the chart's own config and style.
    frame(i) {
      const list = names(i);
      const now = list ? list.join("\n") : "";
      if (now !== key) {
        key = now;
        box?.remove();
        box = list && el("div", { class: "vizzu-legend", "aria-hidden": "true" });
        list?.forEach((name, k) => box.append(el("span", {},
          el("i", { style: `background:${palette[k]}` }), name)));
        if (box) mount.append(box);
      }
      pad = measure();
      return list ? { config: { legend: null }, style: { paddingTop: `${pad}px` } }
        : own ? { config: { legend: "auto" }, style: { paddingTop: null } } : { config: {}, style: {} };
    },
    // The names wrap onto more or fewer lines when the chart's width changes.
    follow(chart) {
      new ResizeObserver(() => {
        if (!box || measure() === pad || !mount.clientWidth) return;
        pad = measure();
        chart.animate({ style: { paddingTop: `${pad}px` } }, 0).catch?.(() => {});
      }).observe(mount);
    },
  };
}

async function activateVizzuScene(sceneEl, scene, data, slidesMode = false) {
  // Words, never an empty box: the chart's description stands in while the
  // library loads, and stays when it cannot (offline, not built with
  // --vendor). It is in the page from the first moment, so a deck opened
  // offline has it on the scene's first slide too (#30); the stylesheet
  // keeps it out of sight for the first instants, so a normal load shows
  // no flash of text before the chart.
  const waitingMount = sceneEl.querySelector(`[data-mount="${scene.id}"]`);
  let waiting = null;
  if (!window.Vizzu && waitingMount && scene.alt && !waitingMount.childElementCount) {
    waiting = el("p", { class: "scene__fallback scene__fallback--waiting" }, scene.alt);
    waitingMount.append(waiting);
  }
  const Vizzu = await waitForVizzu();
  if (!Vizzu) {
    console.warn("Vizzu not available — scene", scene.id, "will be inert.");
    if (waiting) {
      waiting.classList.remove("scene__fallback--waiting");
      waiting.textContent = `${scene.alt} (The animated chart needs an internet connection.)`;
    }
    return null;
  }
  if (waiting) waiting.remove();
  const records = data.datasets?.[scene.dataset];
  if (!Array.isArray(records) || records.length === 0) {
    console.warn("Vizzu scene", scene.id, "missing dataset:", scene.dataset);
    return null;
  }

  const mount = sceneEl.querySelector(`[data-mount="${scene.id}"]`);
  const chart = new Vizzu(mount);

  const series = (scene.series || []).map(s => ({
    name: s.name,
    type: s.type === "measure" ? "measure" : "dimension",
  }));

  // Custom renderer can override default behavior.
  const customRenderer = SCENE_RENDERERS[scene.id];
  if (customRenderer) {
    return customRenderer(mount, data, scene); // hand it the mount; it owns the chart
  }

  const themeStyle = buildVizzuStyle();
  const userStyle  = scene.style || {};

  await chart.initializing;
  try { thinAxisLabels(chart, mount); } catch (_) { /* no draw events: every label is drawn */ }
  try { vizzuTips(chart, mount); } catch (_) { /* no pointer events: no tooltips */ }
  const firstFrame = (scene.frames && scene.frames[0]) || {};
  const legend = vizzuLegend(mount, scene, records, themeStyle);
  const first = legend.frame(0);
  try {
    await chart.animate({
      data: { series, records },
      config: { ...firstFrame.config, ...first.config },
      style:  { ...themeStyle, ...first.style, ...userStyle },
    });
    legend.follow(chart);
  } catch (e) {
    console.error(`[dstory] Vizzu init failed for scene "${scene.id}":`, e?.message || e);
    // Recover gracefully: re-try without the theme style override. Most of our
    // Vizzu issues historically have been style-shape mismatches; the chart
    // itself is usually fine.
    try {
      await chart.animate({
        data: { series, records },
        config: firstFrame.config || {},
      });
      console.warn(`[dstory] Scene "${scene.id}" rendered with default Vizzu style (theme override rejected).`);
    } catch (e2) {
      console.error(`[dstory] Scene "${scene.id}" failed to render even without style:`, e2?.message || e2);
      // Don't throw — let the rest of the page initialize.
    }
  }

  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const duration = reduce ? 0 : (scene.duration || 1.0);

  // Morph scheduler: latest target wins. chart.animate() QUEUES animations,
  // so a fast scroll through N steps would otherwise play N back-to-back
  // morphs while the text runs ahead of the chart. While a morph is in
  // flight we keep only the newest requested frame and play it when the
  // current one finishes — stale intermediate frames are skipped. (Frames
  // should be self-contained for this reason: set geometry, coordSystem,
  // and any align/split resets explicitly in every frame.)
  let morphing = false;
  let queuedConfig = null;
  function morphTo(target) {
    if (morphing) { queuedConfig = target; return; }
    morphing = true;
    const next = () => {
      morphing = false;
      if (queuedConfig) {
        const c = queuedConfig;
        queuedConfig = null;
        morphTo(c);
      }
    };
    chart.animate(target, duration).then(next, next);
  }

  // ctrl that the slides controller (or scroll mode) can call to morph to a frame.
  const ctrl = {
    onStep(i /*, direction */) {
      const frame = (scene.frames || [])[i];
      if (!frame || !frame.config) return;
      const extra = legend.frame(i);
      morphTo({ config: { ...frame.config, ...extra.config },
        style: userStyle.paddingTop === undefined ? extra.style : {} });
    },
  };

  if (slidesMode) return ctrl;

  const scroller = scrollama();
  scroller.setup({
    step: sceneEl.querySelectorAll(".step"),
    offset: 0.5,
    debug: false,
  }).onStepEnter(({ element, index, direction }) => {
    element.classList.add("is-active");
    ctrl.onStep(index, direction);
  }).onStepExit(({ element, direction }) => {
    if (direction === "up") element.classList.remove("is-active");
  });
  window.addEventListener("resize", () => scroller.resize());
  return ctrl;
}

function setupProgressRail() {
  // Reading progress (scroll mode). The rail lives in index.html; we only
  // drive the fill's scaleX from scroll position, throttled to one rAF.
  const fill = document.querySelector("[data-progress] .progress-rail__fill");
  if (!fill) return;
  let raf = null;
  const update = () => {
    const total = document.documentElement.scrollHeight - window.innerHeight;
    const p = total > 0 ? Math.min(1, Math.max(0, window.scrollY / total)) : 0;
    fill.style.transform = `scaleX(${p})`;
    raf = null;
  };
  const onScroll = () => { if (!raf) raf = requestAnimationFrame(update); };
  window.addEventListener("scroll", onScroll, { passive: true });
  window.addEventListener("resize", onScroll);
  update();
}

function setupSlidesController(builtScenes, data) {
  const heroEl  = document.querySelector(".hero");
  const outroEl = document.querySelector(".outro");
  document.documentElement.classList.add("story-mode--slides");
  document.body.classList.add("story-mode--slides");

  // Flat slide list: [hero, ...one-per-step-or-frame, outro].
  const slides = [];
  if (heroEl) slides.push({ kind: "hero", el: heroEl });
  for (const entry of builtScenes) {
    const stepCount = entry.scene.steps?.length || entry.scene.frames?.length || 1;
    for (let i = 0; i < stepCount; i++) {
      slides.push({ kind: "scene", el: entry.node, sceneEntry: entry, stepIdx: i, totalSteps: stepCount });
    }
  }
  if (outroEl) slides.push({ kind: "outro", el: outroEl });

  // Initialize: every slide hidden except the first.
  slides.forEach((s, i) => {
    if (i === 0) {
      s.el.classList.add("is-current");
    } else {
      s.el.setAttribute("aria-hidden", "true");
    }
  });

  let current = 0;
  const indicator = document.querySelector("[data-slide-indicator]");
  const updateIndicator = () => {
    if (indicator) indicator.textContent = `${current + 1} / ${slides.length}`;
  };
  updateIndicator();

  // Deep-linking: keep #slide-N in the URL so a specific slide can be shared
  // ("open the deck at slide 12"). replaceState avoids history spam.
  const syncHash = () => {
    try { history.replaceState(null, "", `#slide-${current + 1}`); } catch (_) {}
  };

  function show(idx, dir = "forward") {
    if (idx < 0 || idx >= slides.length) return;
    if (idx === current) return;
    const prev = slides[current];
    const next = slides[idx];

    if (prev.el !== next.el) {
      // A chart left behind must not keep the arrow keys.
      if (prev.el.contains(document.activeElement)) document.activeElement.blur();
      hideTip();
      prev.el.classList.remove("is-current");
      prev.el.setAttribute("aria-hidden", "true");
      next.el.classList.add("is-current");
      next.el.removeAttribute("aria-hidden");
    }

    if (next.kind === "scene") {
      const steps = next.el.querySelectorAll(".step");
      steps.forEach((st, i) => st.classList.toggle("is-active", i === next.stepIdx));
      if (next.sceneEntry.ctrl?.onStep) {
        next.sceneEntry.ctrl.onStep(next.stepIdx, dir === "forward" ? "down" : "up");
      }
    }

    current = idx;
    updateIndicator();
    syncHash();
  }

  // A scene controller that arrived late (Vizzu): if its slide is showing,
  // apply the current step now.
  const ready = (entry) => {
    const cur = slides[current];
    if (cur?.kind === "scene" && cur.sceneEntry === entry && entry.ctrl?.onStep) {
      entry.ctrl.onStep(cur.stepIdx, "down");
    }
  };

  // Trigger first slide's chart state if applicable.
  const first = slides[0];
  if (first?.kind === "scene") {
    const steps = first.el.querySelectorAll(".step");
    steps.forEach((st, i) => st.classList.toggle("is-active", i === first.stepIdx));
    if (first.sceneEntry.ctrl?.onStep) first.sceneEntry.ctrl.onStep(first.stepIdx, "down");
  }

  // Keyboard navigation
  document.addEventListener("keydown", (e) => {
    if (e.target.matches?.("input, textarea, [contenteditable]")) return;
    switch (e.key) {
      case "ArrowRight":
      case "PageDown":
      case " ":
        e.preventDefault(); show(current + 1, "forward"); break;
      case "ArrowLeft":
      case "PageUp":
        e.preventDefault(); show(current - 1, "backward"); break;
      case "Home":
        e.preventDefault(); show(0, "backward"); break;
      case "End":
        e.preventDefault(); show(slides.length - 1, "forward"); break;
    }
  });

  // Click-anywhere navigation (skip interactive elements + the controls bar)
  document.addEventListener("click", (e) => {
    if (e.target.closest("a, button, input, textarea, select, [contenteditable], [data-slide-controls]")) return;
    if (e.shiftKey) show(current - 1, "backward");
    else show(current + 1, "forward");
  });

  // Buttons
  document.querySelector("[data-slide-prev]")?.addEventListener("click", () => show(current - 1, "backward"));
  document.querySelector("[data-slide-next]")?.addEventListener("click", () => show(current + 1, "forward"));

  // Reveal the controls.
  const controlsEl = document.querySelector("[data-slide-controls]");
  if (controlsEl) controlsEl.removeAttribute("hidden");

  // Honor an incoming #slide-N deep link.
  const hashMatch = location.hash.match(/^#slide-(\d+)$/);
  if (hashMatch) {
    const idx = Math.min(slides.length - 1, Math.max(0, parseInt(hashMatch[1], 10) - 1));
    if (idx > 0) show(idx, "forward");
  }
  return { ready };
}

async function init() {
  await waitForMotion();
  const data = await getData();

  // Language / direction — bundle time patches the static <html> tag; this
  // covers dev mode (fetch) and keeps the two paths consistent.
  if (data.meta?.lang) document.documentElement.lang = data.meta.lang;
  if (data.meta?.dir && data.meta.dir !== "ltr") document.documentElement.dir = data.meta.dir;

  renderHero(data.meta || {});
  renderSources(data.meta?.sources || [], data.meta || {});

  const slidesMode = data.meta?.mode === "slides";
  if (slidesMode) {
    document.documentElement.classList.add("story-mode--slides");
    document.body.classList.add("story-mode--slides");
  } else {
    setupProgressRail();
  }

  const story = document.getElementById("story");
  const built = (data.scenes || []).map(s => {
    const node = buildScene(s);
    story.append(node);
    return { node, scene: s, ctrl: null };
  });

  // A figure scene with no script of its own is drawn by the figure itself.
  for (const s of data.scenes || []) {
    if (s && s.figure && !SCENE_RENDERERS[s.id]) {
      SCENE_RENDERERS[s.id] = (mount, _data, scene) => { mountFigure(mount, scene); return null; };
    }
  }

  // Wait one frame so layout settles before activating renderers.
  // We use setTimeout(16) rather than requestAnimationFrame because rAF can
  // be starved on very long pages (>10k px) when other scripts (e.g. Vizzu
  // wasm) are still initializing. setTimeout always fires.
  await new Promise(r => setTimeout(r, 16));
  const reportFailure = (s, err) =>
    // Don't let one failing scene kill the rest of the page.
    console.error(`[dstory] Scene "${s.id}" failed to activate:`, err?.message || err);

  // Every non-Vizzu scene activates right away. Vizzu scenes wait for their
  // library + WASM (CDN, up to a 4 s timeout offline), so they initialise in
  // parallel and never hold back the charts that follow them.
  const pending = [];
  let deck = null;   // the slides controller, once it exists
  for (const entry of built) {
    const s = entry.scene;
    try {
      if (s.kind === "scrolly")      entry.ctrl = activateScrollyScene(entry.node, s, data, slidesMode);
      else if (s.kind === "bleed")   entry.ctrl = activateBleedScene(entry.node, s, data, slidesMode);
      else if (s.kind === "pinned")  entry.ctrl = activatePinnedScene(entry.node, s, data, slidesMode);
      else if (s.kind === "vizzu") {
        pending.push(
          activateVizzuScene(entry.node, s, data, slidesMode)
            .then(ctrl => { entry.ctrl = ctrl; if (deck) deck.ready(entry); })
            .catch(err => reportFailure(s, err))
        );
      }
      else if (s.kind === "custom")  entry.ctrl = activateCustomScene(entry.node, s, data, slidesMode);
      else if (s.kind === "focus")   entry.ctrl = activateFocusScene(entry.node, s, data, slidesMode);
      else                            entry.ctrl = activateSimpleScene(entry.node, s, data, slidesMode);
    } catch (sceneErr) {
      reportFailure(s, sceneErr);
    }
  }

  // The deck is navigable now, whatever Vizzu is doing: a Vizzu scene's
  // controller is handed to the deck when it arrives (deck.ready), and a
  // slide whose controller is still loading just shows without its frame.
  // Offline, a Vizzu slide stays inert, as documented.
  if (slidesMode) deck = setupSlidesController(built, data);
  await Promise.all(pending);
}

// Defer init until DOMContentLoaded so all `<script defer>` scenes have had
// a chance to call STORY.register() (defer scripts execute in document order
// and complete before DOMContentLoaded fires).
if (document.readyState === "complete") {
  // Page already fully loaded — call init directly on next microtask.
  Promise.resolve().then(init);
} else {
  document.addEventListener("DOMContentLoaded", () => init(), { once: true });
}
