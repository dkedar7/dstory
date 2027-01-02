// The script `dstory preview` adds to the page it serves (preview.py). It asks
// the server what was built and vetted, reloads the page after a save with the
// reader's place kept, and lists what needs fixing. No bundle carries it.
(() => {
  const P = window.__DSTORY_PREVIEW__, KEY = "dstory-preview-place";
  const make = (tag, text, attrs = {}) => {
    const n = document.createElement(tag);
    if (text) n.textContent = text;
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    return n;
  };

  // Back to where the page was. The charts are drawn by script, so the page
  // grows to its height over the first moments.
  try {
    const y = Number(sessionStorage.getItem(KEY));
    sessionStorage.removeItem(KEY);
    if (y > 0) {
      const end = Date.now() + 3000;
      const settle = () => {
        if (document.documentElement.scrollHeight - innerHeight >= y) {
          window.scrollTo({ top: y, behavior: "instant" });
        } else if (Date.now() < end) setTimeout(settle, 50);
      };
      settle();
    }
  } catch (_) { /* no storage: the page opens at its top */ }

  const host = make("div", "", { "data-dstory-preview": "" });
  const root = host.attachShadow({ mode: "open" });
  root.append(make("style", `
    :host { position: fixed; left: 12px; bottom: 12px; z-index: 2147483000; max-width: min(34rem, calc(100vw - 24px)); }
    details, p { margin: 0; font: 13px/1.45 system-ui, sans-serif; color: #1c1c1c; background: #fff;
      border: 1px solid #8a8a8a; border-left: 5px solid #2e7d32; border-radius: 4px; padding: 6px 10px;
      box-shadow: 0 4px 18px rgba(0,0,0,.25); }
    .bad { border-left-color: #c62828; }
    .wait { border-left-color: #8a8a8a; }
    summary { cursor: pointer; font-weight: 600; }
    ul { margin: 6px 0 2px; padding-left: 18px; max-height: 45vh; overflow: auto; }
    li { margin: 4px 0; overflow-wrap: anywhere; }
    pre { white-space: pre-wrap; overflow-wrap: anywhere; margin: 6px 0 2px; max-height: 45vh; overflow: auto;
      font: 12px/1.45 ui-monospace, monospace; }
    button { font: inherit; color: #0b57d0; background: none; border: 0; padding: 0; text-decoration: underline; cursor: pointer; }
  `));
  const box = make("div", "", { role: "status" });
  root.append(box);
  document.body.append(host);

  let shown = "", open = true;
  const list = (title, kids) => {
    const d = make("details", "", { class: "bad" });
    d.open = open;
    d.addEventListener("toggle", () => { open = d.open; });
    d.append(make("summary", title), ...kids);
    return d;
  };

  function draw(s) {
    const now = JSON.stringify([s.error, s.vet]);
    if (now === shown) return;
    shown = now;
    if (s.error) {
      box.replaceChildren(list(P.version ? "Not rebuilt: this is the last version that worked"
        : "The story could not be built", [make("pre", s.error)]));
      return;
    }
    const v = s.vet;
    if (!v) { box.replaceChildren(); return; }   // --no-vet, or the first moment after a save
    if (v.failures.length) {
      const ul = make("ul");
      for (const f of v.failures) {
        const li = make("li", f.message + " ");
        const scene = f.scene && document.getElementById(f.scene);
        if (scene && !document.body.classList.contains("story-mode--slides")) {
          const go = make("button", "Show the scene", { type: "button" });
          go.addEventListener("click", () => scene.scrollIntoView({ block: "start" }));
          li.append(go);
        }
        ul.append(li);
      }
      const n = v.failures.length;
      box.replaceChildren(list(`Vet: ${n} thing${n === 1 ? "" : "s"} to fix`
        + (v.running ? ", still checking" : ""), [ul]));
    } else {
      box.replaceChildren(make("p", v.running ? "Vet: the text passes, checking the charts…"
        : v.browser ? "Vet: passed" : "Vet: the text passes; the charts were not checked",
        { class: v.running ? "wait" : "" }));
    }
  }

  let quiet = 0;
  async function ask() {
    try {
      const s = await (await fetch(P.state, { cache: "no-store" })).json();
      quiet = 0;
      if (s.version !== P.version) {
        try { sessionStorage.setItem(KEY, String(Math.round(scrollY))); } catch (_) { /* as above */ }
        location.reload();
        return;
      }
      draw(s);
    } catch (_) {
      if (++quiet === 4) {
        shown = "";
        box.replaceChildren(make("p", "dstory preview has stopped: start it again to go on.", { class: "wait" }));
      }
    }
    setTimeout(ask, 500);
  }
  ask();
})();
