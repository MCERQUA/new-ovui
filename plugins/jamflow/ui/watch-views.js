const _WV_API = (window.JAMFLOW_API_BASE || _WV_API).replace(/\/+$/, "");
/* Three views of the ONE live board: 1 Mine, 2 Tidy, 3 Flow (2026-12-24).
   Touches the PLACES of the cards only: n.x / n.y and left / top. Events, light, health and
   the cards themselves stay with watch.js, so a switch neither reloads anything nor loses an event.

   His own arrangement (W.overrides of view 1) is a separate object from the cards moved in 2 and 3. watch.js saves his
   through his(); what is dragged in 2 and 3 goes to the server under its view's name (server/watch_views.py). */
"use strict";
const JF_ASKED = new URLSearchParams(location.search).get("view");      // read at once: a page that renews itself empties its address
window.JFViews = function (W, api) {
  const URL_ = `${_WV_API}/layout`, MADE = ["tidy", "flow"], ALL = ["mine", ...MADE];
  const LABEL = { mine: "Mine", tidy: "Tidy", flow: "Flow" };
  const TIP = { mine: "Your own arrangement (key 1)", tidy: "Your arrangement in clean rows (key 2)",
    flow: "By group, read from left to right (key 3)" };
  const GLIDE_MS = 500, MARGIN = 28, CARD_W = 190, CARD_H = 64;
  const $ = (s) => document.querySelector(s);
  const V = { on: false, cur: "mine", want: null, data: {}, moved: { tidy: {}, flow: {} }, his: null, hisAt: null,
    pend: {}, saveT: {}, busy: null, fitted: "", down: false, sent: null, tries: 0, note: "", run: null, sheet: null, pollT: null };

  // ── the server's side
  const send = (v, body, more) => fetch(`${URL_}?view=${v}`, { method: "PUT", ...more,
    headers: { "Content-Type": "application/json", "X-JamFlow-Write": "1" }, body: JSON.stringify({ view: v, ...body }) });
  async function load() {
    const r = await fetch(URL_, { cache: "no-store" });
    if (!r.ok) throw new Error("no views");            // a server without them: the page stays as it was
    const j = await r.json();
    if (!Array.isArray(j.views) || !j.made) throw new Error("no views");
    for (const v of MADE) {
      if (j.made[v]) { V.data[v] = j.made[v]; Object.assign(V.data[v].positions, V.sent && V.sent.v === v ? V.sent.cards : {}, V.pend[v]); }
    }
    V.on = true;
    return j;
  }
  function named() {                                   // ?view=tidy, ?view=2 in the address
    const q = JF_ASKED;
    return q === null ? null : ALL.includes(q) ? q : ALL[Number(q) - 1] || null;
  }
  // the open view stands in the address, so a reload keeps it; an address without one is his own view, on every screen
  function address(v) {
    const u = new URL(location.href);
    if (v === "mine") u.searchParams.delete("view"); else u.searchParams.set("view", v);
    if (u.href !== location.href) history.replaceState(null, "", u);
  }
  const first = load().then(() => {
    V.want = named() || "mine"; address(V.want); bar();
    if (W.graph && V.want !== V.cur && !go(V.want)) poll();  // the answer came after the board was drawn
  }).catch(() => {});
  const ready = Promise.race([first, new Promise((r) => setTimeout(r, 4000))]);
  // being arranged for the first time takes some seconds; then the wanted view opens by itself
  function poll() {
    if (V.pollT) return;
    V.pollT = setTimeout(() => { V.pollT = null; load().then(() => { if (V.want && V.want !== V.cur && !go(V.want) && api.dragging()) poll(); }).catch(poll); }, 1500);
  }

  // ── places
  const spots = () => { const o = {}; for (const n of W.graph.nodes) o[n.id] = { x: n.x, y: n.y }; return o; };
  function lay(v) {                                    // the places of view v into the graph; false = a card has none yet
    const at = v === "mine" ? V.hisAt : V.data[v].positions;
    let all = true;
    for (const n of W.graph.nodes) { const p = at[n.id]; if (p) { n.x = p.x; n.y = p.y; } else all = false; }
    W.overrides = v === "mine" ? V.his : V.moved[v];
    return all;
  }
  const has = (v) => v === "mine" || !!V.data[v];

  // watch.js has just put his own places into a fresh graph
  function took() {
    if (!V.on) return;
    V.his = W.overrides; V.hisAt = spots();
    if (V.want && V.want !== V.cur && !api.dragging()) { if (has(V.want)) V.cur = V.want; else poll(); }
    if (V.cur !== "mine" && !lay(V.cur)) later();
    document.body.classList.toggle("wv-made", V.cur !== "mine");
    bar();
  }
  function later() { load().then(() => { if (V.cur !== "mine") move(() => lay(V.cur)); }).catch(() => {}); }   // a card added since

  // ── the switch: all places in one pass, the way there drawn on one sheet
  // Never while watch.js holds a card (its release may have got lost outside the window): the next release writes that
  // card's place into the view that is open THEN, which could be his own.
  function go(v) {
    if (!V.on || V.down || api.dragging() || !W.graph || !ALL.includes(v)) return false;
    V.want = v; address(v);
    if (!has(v)) { bar(); poll(); return false; }
    if (v === V.cur) { bar(); fit(); return true; }
    api.clearSel();
    if (V.cur === "mine") { V.his = W.overrides; V.hisAt = spots(); }      // with what was dragged here
    move(() => {
      V.cur = v;
      if (!lay(v)) later();
      document.body.classList.toggle("wv-made", v !== "mine");
      bar();
      if (!fit()) api.fitWatch("all");
      remember_fit();
    });
    return true;
  }
  // Measured (2026-12-24): one transform animation per card makes the browser build and paint 808 layers first, a freeze of
  // most of a second before anything moves. So the glide is drawn: ONE sheet over the board, all cards in one pass per frame.
  // The real cards change places under it once, at the end, while the sheet stands still; then the sheet goes.
  function move(change) {
    const nodes = W.graph.nodes, was = V.run ? V.run.at() : {}, { s: s0, x: x0, y: y0 } = S.view;
    if (!V.run) for (const n of nodes) was[n.id] = [n.x * s0 + x0, n.y * s0 + y0, s0];
    if (V.run) V.run.drop();
    change();
    const { s, x, y } = S.view, calm = document.hidden || !canvas.offsetWidth || matchMedia("(prefers-reduced-motion: reduce)").matches;
    document.dispatchEvent(new CustomEvent("jamflow:cards-move", { detail: { ms: calm ? 0 : GLIDE_MS } }));
    if (calm) { settle(); document.body.classList.remove("wv-glide"); return; }
    glide(nodes.filter((n) => was[n.id]).map((n) => ({ n, a: was[n.id], b: [n.x * s + x, n.y * s + y, s] })));
  }
  function settle() {                                  // the real cards and wires, one pass, writes only
    const ids = [];
    for (const n of W.graph.nodes) {
      const el = W.nodeEl[n.id];
      if (!el) continue;
      el.style.left = n.x + "px"; el.style.top = n.y + "px";
      ids.push(n.id);
      if (el.classList.contains("fire")) el.style.setProperty("--fz", api.perPx().toFixed(2));
    }
    // light on its way between the OLD places ends here; the glow of a card is on the card and goes on with it
    document.querySelectorAll("#mesh-fire-layer > *").forEach((g) => g.remove());
    if (W.lit) { W.segs = []; W.comets = []; W.wires.clear(); }          // the same, where all light is on one sheet (#glow-stage)
    api.updateEdgesFor(ids);
    titles();
    api.drawMinimap();
    document.dispatchEvent(new CustomEvent("jamflow:cards-moved"));
  }
  // the colour a card is lit in right now, "" = not lit (all light on one sheet: W.lit; before that: a class on the card)
  const light = (q) => { const c = W.lit && W.lit.get(q.n.id), el = W.nodeEl[q.n.id];
    return c ? c.color || q.col : el && el.classList.contains("fire") ? el.style.getPropertyValue("--fc") || q.col : ""; };
  const INK = { bad: ["#5a0e15", "#ff5552"], warn: ["#2e2408", "#e3b341"], blocked: ["#0b2d2c", "#2dd4bf"], idle: ["#141a24", "#344052"] };
  function glide(list) {
    const r = wrap.getBoundingClientRect(), dpr = Math.min(2, window.devicePixelRatio || 1), sheet = V.sheet || (V.sheet = document.createElement("canvas"));
    sheet.id = "wv-sheet"; sheet.width = Math.round(r.width * dpr); sheet.height = Math.round(r.height * dpr);
    const c = sheet.getContext("2d"), css = getComputedStyle(document.documentElement), v = (k, d) => css.getPropertyValue(k).trim() || d;
    const panel = v("--panel", "#161b22"), panel2 = v("--panel2", "#1c2330"), line = v("--border", "#2d3645");
    for (const q of list) {
      const ink = INK[(W.stand[q.n.id] || {}).state] || [panel, line];
      q.fill = ink[0]; q.rim = ink[1]; q.col = ((W.graph.lines[q.n.line]) || {}).color || line;
      q.w = q.n.compact ? 170 : CARD_W; q.h = q.n.compact ? 41 : CARD_H;
    }
    list.sort((p, q) => p.fill < q.fill ? -1 : p.fill > q.fill ? 1 : 0);
    let k = 0, dead = false, raf = 0;
    const t0 = performance.now(), ease = (t) => t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
    const at = (q) => [q.a[0] + (q.b[0] - q.a[0]) * k, q.a[1] + (q.b[1] - q.a[1]) * k, q.a[2] + (q.b[2] - q.a[2]) * k];
    const draw = () => {
      c.setTransform(dpr, 0, 0, dpr, 0, 0);
      c.clearRect(0, 0, r.width, r.height);
      c.lineWidth = 1;
      for (const q of list) {
        const [px, py, z] = at(q), w = q.w * z, h = q.h * z, lit = light(q);
        if (px + w < 0 || py + h < 0 || px > r.width || py > r.height) continue;
        c.fillStyle = lit || q.fill; c.fillRect(px, py, w, h);
        if (!lit) { c.fillStyle = panel2; c.fillRect(px, py, w, h * .42); }
        c.fillStyle = q.col; c.fillRect(px + 9 * z, py + 11 * z, w * .55, Math.max(1, 6 * z));      // where its name stands
        c.strokeStyle = lit ? "#fff" : q.rim; c.strokeRect(px + .5, py + .5, w, h);
      }
    };
    const step = (now) => {
      if (dead) return;
      const t = Math.min(1, Math.max(0, now - t0) / GLIDE_MS);
      k = ease(t); draw();
      if (t < 1) { raf = requestAnimationFrame(step); return; }
      setTimeout(() => {                               // arrived: the real cards follow under the standing picture
        if (dead) return;
        settle();
        requestAnimationFrame(() => requestAnimationFrame(() => { if (!dead) { V.run.drop(); document.body.classList.remove("wv-glide"); } }));
      }, 0);
    };
    V.run = { at: () => Object.fromEntries(list.map((q) => [q.n.id, at(q)])), drop: () => { dead = true; cancelAnimationFrame(raf); V.run = null; } };
    draw();
    if (!sheet.isConnected) wrap.appendChild(sheet);
    document.body.classList.add("wv-glide");
    raf = requestAnimationFrame(step);
  }
  for (const k of ["mousedown", "wheel", "dblclick"])   // half a second without a hand on the board
    wrap.addEventListener(k, (e) => { if (V.run) { e.stopImmediatePropagation(); e.preventDefault(); } }, { capture: true, passive: false });

  // ── the camera of 2 and 3: cards and titles, edge to edge
  function fit(mode) {
    if (V.cur === "mine") { if (V.on && mode !== "width") setTimeout(remember_fit, 0); return false; }
    if (mode === "width" || !has(V.cur)) return false;
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    const add = (x, y, w, h) => { x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x + w); y1 = Math.max(y1, y + h); };
    for (const n of W.graph.nodes) if (Number.isFinite(n.x) && Number.isFinite(n.y)) add(n.x, n.y, CARD_W, CARD_H);
    for (const t of V.data[V.cur].titles) add(t.x, t.y, t.w, t.h);
    if (x1 < x0) return false;
    const r = wrap.getBoundingClientRect(), w = x1 - x0 + 2 * MARGIN, h = y1 - y0 + 2 * MARGIN;
    const s = Math.max(0.05, Math.min(r.width / w, r.height / h, 1));
    S.view = { s, x: (r.width - (x1 + x0) * s) / 2, y: (r.height - (y1 + y0) * s) / 2 };
    applyView();
    remember_fit();
    return true;
  }
  function remember_fit() { V.fitted = JSON.stringify(S.view); }
  // the whole board stays whole when the MAP changes size: the window, but also the left panel, which slides open while the page starts
  new ResizeObserver(() => {
    if (V.on && W.graph && wrap.offsetWidth && document.body.classList.contains("watch-mode") && V.fitted === JSON.stringify(S.view)) {
      if (!fit()) api.fitWatch("all");
      remember_fit();
    }
  }).observe(wrap);

  // ── group titles of 2 and 3, with the health of their cards
  function titles() {
    if (!V.on) return;
    canvas.querySelectorAll(".wvt").forEach((e) => e.remove());
    if (V.cur !== "mine" && has(V.cur)) {
      const frag = document.createDocumentFragment();
      for (const t of V.data[V.cur].titles) {
        const d = document.createElement("div");
        d.className = "wvt"; d.dataset.group = t.id;
        d.style.cssText = `left:${t.x}px;top:${t.y}px;width:${t.w}px;height:${t.h}px`;
        d.textContent = t.text;
        d.appendChild(document.createElement("i"));
        d._ids = t.ids;
        frag.appendChild(d);
      }
      canvas.appendChild(frag);
      health();
    }
    bar();
  }
  function health() {
    canvas.querySelectorAll(".wvt").forEach((d) => {
      const c = { bad: 0, blocked: 0, warn: 0 };
      for (const id of d._ids) { const s = (W.stand[id] || {}).state; if (s in c) c[s]++; }
      const l = c.bad ? "bad" : c.blocked ? "blocked" : c.warn ? "warn" : "ok";
      const t = { bad: `\u25cf ${c.bad} wrong`, blocked: `\u25cf ${c.blocked} blocked`, warn: `\u25b2 ${c.warn}`, ok: "\u25cf ok" }[l];
      const i = d.lastChild;
      if (i.textContent !== t) { i.textContent = t; i.dataset.lvl = l; }
    });
  }
  setInterval(() => { if (!document.hidden && V.cur !== "mine") health(); }, 3000);

  // ── what is dragged in 2 and 3. true = done here, his own layout is not saved
  function save() {
    if (V.cur === "mine") return false;
    const v = V.cur, d = V.data[v], p = (V.pend[v] = V.pend[v] || {});
    if (W.locked) { back(v); return true; }
    for (const id in V.moved[v]) if (!id.startsWith("zcap:")) { p[id] = V.moved[v][id]; d.positions[id] = { ...p[id] }; }
    for (const id in V.moved[v]) delete V.moved[v][id];
    clearTimeout(V.saveT[v]); V.tries = 0;
    V.saveT[v] = setTimeout(() => put(v), 700);
    return true;
  }
  // One save at a time. A move counts as saved only when the server has said so; until then it is tried again.
  async function put(v) {
    clearTimeout(V.saveT[v]);
    const cards = V.pend[v] || {}, again = (ms) => { V.saveT[v] = setTimeout(() => put(v), ms); };
    if (!Object.keys(cards).length) return;
    if (V.sent) return again(300);
    V.sent = { v, cards }; V.pend[v] = {};
    let r = null;
    try { r = await send(v, { cards }, { signal: AbortSignal.timeout(15000) }); } catch (e) { /* no answer */ }
    V.sent = null; V.note = "";
    if (r && (r.status === 423 || r.status === 403)) {      // locked, or somebody who may only look: undone here too
      if (r.status === 423) { W.locked = true; api.loadLock(); }
      back(v);
    } else if (!r || !r.ok) {
      V.pend[v] = { ...cards, ...V.pend[v] };
      if (V.tries < 8) { V.note = "not saved yet, trying again"; again(Math.min(30000, 2000 * 2 ** V.tries++)); }
      else V.note = "NOT saved: no answer from the server. Move a card to try again.";
    }
    bar();
  }
  const unsaved = () => !!V.sent || MADE.some((v) => Object.keys(V.pend[v] || {}).length > 0);
  function back(v) {                                   // locked meanwhile: the server's places again
    V.pend[v] = {};
    load().then(() => { if (V.cur === v) move(() => lay(v)); }).catch(() => {});
  }

  // ── the button in the left panel acts on the OPEN view. true = go on and reset his own
  async function reset() {
    if (V.cur === "mine")
      return window.confirm("This discards YOUR OWN arrangement of the board and goes back to the automatic one.\n\nReally discard it?");
    if (V.busy) return false;
    const v = V.cur;
    V.busy = v; bar();
    try {
      clearTimeout(V.saveT[v]); V.pend[v] = {}; V.note = "";
      const r = await send(v, { reset: true }), j = await r.json();
      if (r.status === 423) { W.locked = true; api.loadLock(); }
      if (r.ok && j.made) {
        V.data[v] = j.made;
        for (const id in V.moved[v]) delete V.moved[v][id];
        if (V.cur === v) move(() => { lay(v); fit(); });
      }
    } catch (e) { /* the old arrangement stays */ }
    V.busy = null; bar();
    return false;
  }

  // ── buttons, keys, and the words beside the reset button
  const box = document.createElement("div");
  box.id = "watch-views"; box.setAttribute("role", "group"); box.setAttribute("aria-label", "Views of the board");
  for (const v of ALL) {
    const b = document.createElement("button");
    b.type = "button"; b.dataset.view = v; b.textContent = LABEL[v];
    b.addEventListener("click", () => { go(v); b.blur(); });
    box.appendChild(b);
  }
  const lock = $("#btn-watch-lock");
  if (lock) lock.before(box);
  const words = $("#watch-layout-bar span"), again = $("#btn-watch-reset"), W0 = words && words.textContent, A0 = again && again.textContent;
  function bar() {
    box.classList.toggle("on", V.on);
    for (const b of box.children) {
      const v = b.dataset.view, on = v === V.cur;
      b.classList.toggle("active", on); b.setAttribute("aria-pressed", on ? "true" : "false");
      b.textContent = LABEL[v] + (V.busy === v || (V.want === v && !has(v)) ? " \u2026" : "");
      b.title = has(v) ? TIP[v] : "is being arranged for the first time, a few seconds";
    }
    if (!words || !again) return;
    const made = V.cur !== "mine";
    words.textContent = V.note || W.note ? V.note || W.note : made ? `view \u201c${LABEL[V.cur]}\u201d (saved)` : W0;
    again.textContent = made ? (V.busy ? "arranging \u2026" : "\u21ba arrange anew") : A0;
    if (made) $("#watch-layout-bar").hidden = false;
    else if (V.on) api.updateLayoutBar();
  }
  document.addEventListener("keydown", (e) => {
    const i = ["1", "2", "3"].indexOf(e.key), t = e.target;
    if (i < 0 || e.ctrlKey || e.metaKey || e.altKey || e.repeat || (t && t.closest && t.closest("input,textarea,select,[contenteditable]"))) return;
    if (!V.on || !box.offsetWidth) return;             // another page covers the map
    go(ALL[i]);
  });
  window.addEventListener("mousedown", () => { V.down = true; }, true);      // no switch in the middle of a drag
  window.addEventListener("mouseup", () => { V.down = false; }, true);
  window.addEventListener("blur", () => { V.down = false; });

  return { ready, took, titles, fit, save, reset, go, bar, unsaved, his: () => V.cur === "mine" ? W.overrides : V.his, get cur() { return V.cur; } };
};
