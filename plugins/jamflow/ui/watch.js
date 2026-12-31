/* JamFlow WATCH MODE — live system view ON THE ORIGINAL FLOW-BUILDER CANVAS.
   Same node cards, same bezier wiring, same side inspector as Run mode — but the graph
   is the REAL server (auto-built from crontab + tenants + the recording layer) and the
   activity is REAL events streamed over /api/watch/events (SSE).
   The inspector can change opt-in helper schedules. It never starts a manual run.

   Shares app.js globals on purpose: S.view / applyView / portCenter / edgePath /
   render / renderInspector / canvas / edgeLayer / wrap. app.js stands down while
   body.watch-mode is set (see the inWatchMode guards there). */
"use strict";
  const WATCH_API = (window.JAMFLOW_API_BASE || WATCH_API).replace(/\/+$/, "");
(function () {
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const hhmm = (ts) => (ts || "").slice(11, 19);
  // Date-aware stamp. hhmm() strips the date entirely, which is fine for the live
  // ticker (everything there is minutes old) but LIES on any durable record: a proof
  // frozen on 2026-06-12 rendered as "06:34:39" and read as this morning. Show the
  // date whenever the stamp is not from today.
  const stamp = (ts) => {
    const s = String(ts || "");
    if (!s) return "";
    return s.slice(0, 10) === new Date().toISOString().slice(0, 10)
      ? s.slice(11, 19)
      : `${s.slice(0, 10)} ${s.slice(11, 19)}`;
  };
  const inWatch = () => document.body.classList.contains("watch-mode");
  // esc() + wrap any http(s) URL in a clickable new-tab link (deploy URLs in
  // fire labels). Anchors get .evlink; wireLinks() stops row-click bubbling.
  function linkify(s) {
    s = String(s ?? "");
    const re = /https?:\/\/[^\s<>"']+/g;
    let out = "", last = 0, m;
    while ((m = re.exec(s))) {
      let url = m[0];
      const trail = url.match(/[.,;:!?)\]]+$/);   // don't swallow trailing punctuation
      if (trail) url = url.slice(0, -trail[0].length);
      out += esc(s.slice(last, m.index)) +
        `<a class="evlink" href="${esc(url)}" target="_blank" rel="noopener">${esc(url)}</a>`;
      last = m.index + url.length;
    }
    return out + esc(s.slice(last));
  }
  function wireLinks(box) {
    box.querySelectorAll("a.evlink").forEach((a) =>
      a.addEventListener("click", (e) => e.stopPropagation()));
  }

  // ════════════════════════════════════════ M2: staleness banner helpers
  // The banner is a fixed strip at the top of the canvas-wrap. It only appears
  // in Watch mode and has three states: hidden (fresh), amber (quiet/stale),
  // red (disconnected). updateStaleBanner() is called by a 5s interval (same
  // cadence as updateEpm) so the "N seconds ago" counter ticks without waiting
  // for a new event.
  function updateStaleBanner() {
    if (!inWatch()) return;
    const banner = document.getElementById("watch-stale-banner");
    if (!banner) return;
    if (!W.sseConnected) {
      // Red: EventSource errored / closed
      const frozenAt = W.lastSseAt
        ? new Date(W.lastSseAt).toLocaleTimeString()
        : "unknown";
      banner.className = "stale-red";
      banner.textContent = `🔌 event stream disconnected — view is FROZEN at ${frozenAt}; reconnecting…`;
      banner.hidden = false;
      return;
    }
    const age = W.lastSseAt ? Math.floor((Date.now() - W.lastSseAt) / 1000) : null;
    if (age !== null && age >= 90) {
      // Amber: connected but no event in ≥90s
      banner.className = "stale-amber";
      banner.textContent = `⚠ feed quiet/stale — last event ${age}s ago (the collector may be wedged)`;
      banner.hidden = false;
      return;
    }
    // Hidden: all good
    banner.hidden = true;
    banner.className = "";
    banner.textContent = "";
  }

  // Start the staleness-check ticker (once, when we first enter Watch mode).
  // We reuse the existing 5s cadence already running for updateEpm; here we
  // piggyback an additional interval so the banner N-count ticks on its own.
  function startStaleTimer() {
    if (W.staleT) return;
    W.staleT = setInterval(() => { if (inWatch()) updateStaleBanner(); }, 5000);
  }

  // ════════════════════════════════════════ M3: proof helpers
  // Proof glyphs sit in the bottom-right of each wnode card. Three visual states:
  //   proven  ● green  — a real event has been observed through this node
  //   wired   ◐ grey   — watcher attached but no event yet
  //   dark    ○ dim    — honestly no live source
  // The badge is a <span class="proof-glyph"> appended to the card element.
  // applyProof() is idempotent: it re-applies whenever W.proof changes.
  const PROOF_GLYPH  = { proven: "●", wired: "◐", dark: "○" };
  const PROOF_TITLE  = {
    proven: "proven — event observed through this node",
    wired:  "wired — watcher attached, no event seen yet",
    dark:   "dark — no live source",
  };

  function applyProof() {
    if (!W.graph) return;
    for (const n of W.graph.nodes) {
      const el = W.nodeEl[n.id];
      if (!el) continue;
      const status = W.proof[n.id] || "";
      if (el.dataset.proof === status) continue;   // unchanged — keep the existing glyph
      el.dataset.proof = status;
      // Remove previous proof classes + glyph
      el.classList.remove("proof-proven", "proof-wired", "proof-dark");
      const old = el.querySelector(".proof-glyph");
      if (old) old.remove();
      if (!status) continue;
      el.classList.add("proof-" + status);
      const glyph = document.createElement("span");
      glyph.className = "proof-glyph";
      glyph.textContent = PROOF_GLYPH[status] || "";
      glyph.title = PROOF_TITLE[status] || status;
      el.appendChild(glyph);
    }
    updateProofBar();
  }

  function updateProofBar() {
    const bar = document.getElementById("watch-proof-bar");
    if (!bar) return;
    if (!W.proofCounts) { bar.hidden = true; return; }
    const pc = W.proofCounts;
    bar.innerHTML =
      `<span class="proof-bar-proven">● ${pc.proven ?? 0} proven</span> · ` +
      `<span class="proof-bar-wired">◐ ${pc.wired ?? 0} wired</span> · ` +
      `<span class="proof-bar-dark">○ ${pc.dark ?? 0} dark</span>`;
    bar.hidden = false;
  }

  const W = {
    graph: null, status: {},
    stand: {},            // standing service-state per node {state, why, src} (5th pass)
    cursors: {},          // onboarding flow: oflow node id -> prospects awaiting that turn
    proof: {},            // M3: proof status per node id → "proven"|"wired"|"dark"
    proofCounts: null,    // M3: {proven:N, wired:M, dark:K} or null when absent
    nodeEl: {}, edgeEl: {}, capEl: {},   // capEl: moveable zone-title elements by zone id
    es: null,
    seen: new Set(),      // event-id dedupe across SSE reconnects
    times: [],            // fresh event timestamps for ev/min
    lastAt: {},           // node id -> {ts,label} (client-side; server keeps its own)
    sel: null,            // selected node id
    msel: new Set(),      // marquee multi-selected node ids (group move — layout only)
    overrides: {},        // operator's saved node positions {id:{x,y}} — server-persisted
    saveT: null,          // debounce timer for layout PUT
    entered: false,
    runView: null,        // Run-mode view saved while watching
    watchView: null,      // Watch view saved across mode toggles
    hintRun: null,
    // M2: staleness tracking
    lastSseAt: 0,         // Date.now() of the last SSE event received (any event)
    sseConnected: false,  // true while the EventSource is open without an error
    staleT: null,         // interval id for the banner update ticker
    // batched event pipeline (perf): SSE events queue and render once per frame
    evq: [],              // events awaiting the next rAF flush
    buf: [],              // ring of last 400 events — rebuild source after collapse/hidden
    needsRebuild: false,  // drawer panes went un-rendered (collapsed / hidden tab)
    // step 7 (2026-09-02): per-graph lookups so a drag never walks the DOM
    portEl: {},           // node id -> {in, out} port elements (built once per render)
    edgesByNode: {},      // node id -> [edge INDEX, …] into W.graph.edges
    portC: {},            // node id -> {in:{x,y}, out:{x,y}, x, y} port centres (canvas coords)
    edgeP: [],            // edge index -> <path> (W.edgeEl stays keyed by id for animate/styleEdges)
    edgeLbl: {},          // edge index -> <text> label (decision-branch wires)
    statusStale: false,   // perf-07: a hidden tab skipped a status poll — catch up on return
    pendingSel: null,     // #node=<id> deep link waiting for the graph to render
    doc: null,            // Document pane state {base,kind,title,n,src,path,nid} — W only, never storage
  };
  const lineColor = (l) => ((W.graph && W.graph.lines[l]) || {}).color || "#4a5568";

  // ════════════════════════════════════════ mode toggle
  function setMode(watch) {
    if (watch === inWatch()) { if (watch) connectSSE(); return; }
    if (W.docTitle === undefined) W.docTitle = document.title;
    if (watch) {
      W.runView = { ...S.view };
      document.body.classList.add("watch-mode");
      document.title = "👁 SYSTEM WATCH — JamFlow live server map";
      if (!location.hash.startsWith("#node=")) location.hash = "watch";   // a deep link keeps its node
      enterWatch();
    } else {
      W.watchView = { ...S.view };
      document.body.classList.remove("watch-mode");
      document.title = W.docTitle;
      if (location.hash === "#watch" || location.hash.startsWith("#node=")) location.hash = "";
      leaveWatch();
    }
    if ($("#mode-watch")) $("#mode-watch").classList.toggle("active", watch);
    if ($("#mode-run")) $("#mode-run").classList.toggle("active", !watch);
  }
  if ($("#mode-run")) $("#mode-run").addEventListener("click", () => setMode(false));
  if ($("#mode-watch")) $("#mode-watch").addEventListener("click", () => setMode(true));
  if (location.hash === "#watch") setTimeout(() => setMode(true), 20);
  // #node=<id> deep link (insp-09): enters Watch AND selects + centres that card once the
  // graph has rendered. The exact "#watch" match above is untouched on purpose.
  const nodeHash = () => location.hash.startsWith("#node=") ? decodeURIComponent(location.hash.slice(6)) : null;
  if (nodeHash()) { W.pendingSel = nodeHash(); setTimeout(() => setMode(true), 50); }
  window.addEventListener("hashchange", () => {
    const nid = nodeHash();
    if (!nid) return;
    if (inWatch() && W.graph && nodeObj(nid)) { centerOn(nodeObj(nid)); return; }
    W.pendingSel = nid;
    // leaving #kpi: its own hashchange handler tears KPI down; the button is the tested path
    if (document.body.classList.contains("kpi-mode")) $("#mode-watch").click();
    else if (!inWatch()) setMode(true);
  });

  // ════════════════════════════════════════ panel resize + retract (all 3 panels,
  // server-side layout only
  // server-side layout only
  // board logic
  (function panelChrome() {
    const _memPrefs = new Map();
    const lsGet = (k) => _memPrefs.get(k) ?? null;
    const lsSet = (k, v) => { _memPrefs.set(k, v); };
    const clamp = (n, lo, hi) => Math.max(lo, Math.min(hi, n));

    function dragResize(handle, panel, opts) {
      if (!handle || !panel) return;
      handle.addEventListener("mousedown", (e) => {
        e.preventDefault();
        const axisProp = opts.axis === "x" ? "width" : "height";
        const startPos = opts.axis === "x" ? e.clientX : e.clientY;
        const startSize = panel.getBoundingClientRect()[axisProp];
        panel.classList.add("dragging");
        handle.classList.add("dragging");
        function onMove(ev) {
          const pos = opts.axis === "x" ? ev.clientX : ev.clientY;
          const delta = (pos - startPos) * opts.sign;
          panel.style[axisProp] = clamp(startSize + delta, opts.min, opts.max) + "px";
        }
        function onUp() {
          panel.classList.remove("dragging");
          handle.classList.remove("dragging");
          document.removeEventListener("mousemove", onMove);
          document.removeEventListener("mouseup", onUp);
          lsSet(opts.storageKey, Math.round(panel.getBoundingClientRect()[axisProp]));
        }
        document.addEventListener("mousemove", onMove);
        document.addEventListener("mouseup", onUp);
      });
    }

    // restore persisted widths before anything else touches these panels
    const sbW = lsGet("jamflow.sidebarWidth");
    if (sbW) $("#sidebar").style.width = sbW + "px";
    const inW = lsGet("jamflow.inspectorWidth");
    if (inW) $("#inspector").style.width = inW + "px";
    const drH = lsGet("jamflow.drawerHeight");
    if (drH) $("#drawer").style.height = drH + "px";

    dragResize($("#sidebar-resize"), $("#sidebar"),
      { axis: "x", sign: 1, min: 160, max: 600, storageKey: "jamflow.sidebarWidth" });
    dragResize($("#inspector-resize"), $("#inspector"),
      { axis: "x", sign: -1, min: 220, max: 700, storageKey: "jamflow.inspectorWidth" });
    dragResize($("#drawer-resize"), $("#drawer"),
      { axis: "y", sign: -1, min: 33, max: Math.round(window.innerHeight * 0.75),
        storageKey: "jamflow.drawerHeight" });

    // side-panel retract toggles (topbar buttons) — mirror the drawer's collapse pattern
    function initSideToggle(btn, panel, storageKey, openArrow, closedArrow) {
      function apply(collapsed) {
        panel.classList.toggle("collapsed", collapsed);
        btn.classList.toggle("collapsed", collapsed);
        btn.textContent = collapsed ? closedArrow : openArrow;
        btn.title = collapsed ? "Bring the panel back" : "Retract this panel";
        lsSet(storageKey, collapsed ? "1" : "0");
      }
      btn.addEventListener("click", () => apply(!panel.classList.contains("collapsed")));
      if (lsGet(storageKey) === "1") apply(true);
    }
    initSideToggle($("#sidebar-toggle"), $("#sidebar"), "jamflow.sidebarCollapsed", "◂", "▸");
    initSideToggle($("#inspector-toggle"), $("#inspector"), "jamflow.inspectorCollapsed", "▸", "◂");

    // popup-drawer: drop the live drawer down to its title bar / open it back up —
    // now coordinates with drag-resize: collapsing clears the inline height (so the
    // .collapsed CSS rule's 33px wins), expanding restores the last dragged/saved height.
    const drawer = $("#drawer");
    const dtog = $("#drawer-toggle");
    if (lsGet("jamflow.drawerCollapsed") === "1" && drawer) {
      drawer.classList.add("collapsed");
      drawer.style.height = "";
      if (dtog) { dtog.textContent = "▴"; dtog.title = "Open the live drawer back up"; }
    }
    if (dtog) dtog.addEventListener("click", () => {
      const collapsed = drawer.classList.toggle("collapsed");
      dtog.textContent = collapsed ? "▴" : "▾";
      dtog.title = collapsed ? "Open the live drawer back up" : "Drop the live drawer down";
      if (collapsed) {
        drawer.style.height = "";           // let the .collapsed CSS rule (33px) win
      } else {
        const saved = lsGet("jamflow.drawerHeight");
        if (saved) drawer.style.height = saved + "px";
      }
      lsSet("jamflow.drawerCollapsed", collapsed ? "1" : "0");
      // pane rendering is skipped while collapsed — catch the panes up on reopen
      if (!collapsed && W.needsRebuild) rebuildPanes();
    });
    // Document pane (step 7) opens the drawer through the toggle's OWN click path, so the
    // saved-height restore + persisted flag live in exactly one place.
    W.openDrawer = () => { if (drawer && dtog && drawer.classList.contains("collapsed")) dtog.click(); };
  })();

  async function enterWatch() {
    if (!W.sel) showInsp(false);   // panel stays collapsed from the first frame
    const hint = $("#canvas-hint");
    if (hint) {
      if (W.hintRun === null) W.hintRun = hint.textContent;
      hint.textContent = "click a card for info · scroll zoom · drag pan · dbl-click = fit all";
    }
    const search = $("#lib-search");
    if (W.searchRunPh === undefined) W.searchRunPh = search.placeholder;
    search.placeholder = "find a node on the live map… (Enter = next)";
    search.value = "";
    if (!W.graph) {
      if (W.views) await W.views.ready;                // which view the address names
      try {
        const resp = await fetch(`${WATCH_API}/graph`);
        noteServerClock(resp);
        const r = await resp.json();
        if (!resp.ok || !r.graph) throw new Error("answer " + resp.status);
        W.graph = r.graph; W.status = r.node_status || {};
        W.stand = r.standing || {};
        W.cursors = r.onboard_cursors || {};             // live "current question" cursor
        W.proof = r.proof || {};                         // M3: defensive — absent = {}
        W.proofCounts = r.proof_counts || null;          // M3: null when absent
        takeLayout(r);
        applyOverrides();
      } catch (e) {
        // came here by itself (renewal): nobody is there to press reload, so ask again until it answers
        if (W.cameFor) { clearTimeout(W.againT); W.againT = setTimeout(() => { if (inWatch() && !W.graph) enterWatch(); }, 4000); }
        showInsp(true);
        $("#watch-inspector").innerHTML = `<div class="cmeta">watch graph unavailable: ${esc(e.message)}</div>`;
        return;
      }
      renderLegend();
    }
    if (!inWatch()) return;   // user toggled back to Run while the graph was loading
    // apply the watch view BEFORE rendering so the transform on screen always
    // matches the state edges are measured under (belt + suspenders to wPortCenter)
    if (W.watchView) { S.view = { ...W.watchView }; applyView(); }
    else fitWatch("all");     // spiderweb default: the whole web at a glance
    updateLayoutBar();
    renderWatch();
    if (W.sel && W.nodeEl[W.sel]) { W.nodeEl[W.sel].classList.add("sel"); showInsp(true); }
    else showInsp(false);
    if (W.pendingSel) {                // #node=<id>: select + centre once the cards exist
      const pn = nodeObj(W.pendingSel);
      W.pendingSel = null;
      // next tick: when we arrive via the KPI exit the wrap is display:none until that
      // click handler finishes; centerOn measures the wrap, so let the unhide land first
      if (pn) setTimeout(() => { if (inWatch()) centerOn(pn); }, 0);
    }
    if (W.backSel) { const s = W.backSel; W.backSel = null; if (nodeObj(s)) selectNode(s); }   // came back from a renewal
    connectSSE();
    drawMinimap();
    applyProof();                      // M3: apply proof badges from the freshly-loaded graph
    loadLock();                        // layout lock: server-held state, fetched on every entry
    if (!W.entered) {
      W.entered = true;
      setInterval(() => { if (inWatch() && !document.hidden) loadLock(); }, 30000);
      setInterval(refreshStatus, 30000);
      setInterval(refreshBusy, 5000);
      refreshBusy();
      setInterval(updateEpm, 3000);
      setInterval(drawMinimap, 600);   // cheap full redraw: tracks pan/zoom/fires
    }
    startStaleTimer();                 // M2: start the banner ticker (idempotent)
    setTimeout(stageWarm, 300);        // the sheet for the live light, ready before the first event
    updateStaleBanner();               // M2: initial state while events may not have arrived yet
  }

  function leaveWatch() {
    closeDoc();                                   // Document pane is Watch-only chrome
    if (W.es) { W.es.close(); W.es = null; }
    if (W.reconnectT) { clearTimeout(W.reconnectT); W.reconnectT = null; }  // 2026-08-26: no zombie reconnect after teardown
    // M2: hide the banner and reset SSE-connected flag when leaving Watch
    const banner = document.getElementById("watch-stale-banner");
    if (banner) { banner.hidden = true; banner.className = ""; }
    W.sseConnected = false;
    $("#inspector").classList.remove("wempty");   // Run inspector always shows
    $("#watch-conn").classList.remove("on");
    if (W.hintRun !== null) $("#canvas-hint").textContent = W.hintRun;
    if (W.searchRunPh !== undefined) {
      $("#lib-search").placeholder = W.searchRunPh;
      $("#lib-search").value = "";
      // re-render the Run library — otherwise it stays filtered by the watch query
      if (typeof renderLibrary === "function") renderLibrary();
    }
    if (W.runView) S.view = { ...W.runView };
    applyView();         // restore the Run transform FIRST — render() measures port
    render();            // positions through it; reversed order drew displaced edges
    renderInspector();
  }

  async function refreshStatus() {
    if (!inWatch()) return;
    // perf-07: a backgrounded tab downloads NOTHING — the missed poll is caught up by the
    // visibilitychange handler (W.statusStale) the moment the tab is looked at again.
    if (document.hidden) { W.statusStale = true; return; }
    try {
      // perf-03: /api/watch/status is the graph payload minus nodes/edges (~90 KB vs
      // ~865 KB). Until that route is live it 404s — fall back to the full graph so the
      // board logic
      let resp = await fetch(`${WATCH_API}/status` + glowReport());
      if (!resp.ok) resp = await fetch(`${WATCH_API}/graph`);
      if (!resp.ok) throw new Error(resp.statusText);
      noteServerClock(resp);
      const r = await resp.json();
      W.status = r.node_status || {};
      W.stand = r.standing || {};
      W.cursors = r.onboard_cursors || {};
      W.proof = r.proof || {};                    // M3: refresh proof on every 30s poll
      W.proofCounts = r.proof_counts || null;     // M3: null = absent (field not yet live)
      applyStatusEvent(r);
      applyStatus();
      applyStanding();
      applyProof();                               // M3: re-badge after refresh
      applyCursors();                             // onboarding "current question" rings
      W.statusStale = false;                      // only a SUCCESSFUL poll clears the catch-up flag
      renewIfOld(r.ui_version);                   // the server has newer page files: load them, same place and zoom
    } catch (e) { /* feed optional */ }
  }

  // ════════════════════════════════════════ canvas rendering (builder node cards)
  function renderWatch() {
    canvas.innerHTML = "";
    edgeLayer.innerHTML = "";
    W.nodeEl = {}; W.edgeEl = {}; W.capEl = {};
    W.portEl = {}; W.edgesByNode = {}; W.portC = {}; W.edgeP = []; W.edgeLbl = {};
    // edge adjacency ONCE per graph — a drag only re-paths the edges incident to the
    // moved cards (updateEdgesFor), never the whole 1,100-edge layer
    W.graph.edges.forEach((e, i) => {
      (W.edgesByNode[e.from] = W.edgesByNode[e.from] || []).push(i);
      (W.edgesByNode[e.to] = W.edgesByNode[e.to] || []).push(i);
    });
    const cfrag = document.createDocumentFragment();   // one append for ~470 cards, not 470
    for (const z of W.graph.zones || []) {
      const zx = z.x ?? 60;
      if (z.w != null) {                 // spiderweb zone band (outline only — edges stay visible)
        const band = document.createElement("div");
        band.className = "wband" + (z.hub ? " hub" : "");
        band.style.left = zx + "px"; band.style.top = z.y + "px";
        band.style.width = z.w + "px"; band.style.height = z.h + "px";
        cfrag.appendChild(band);
      }
      // zone TITLE = its own moveable element (transparent, no card chrome).
      // Marquee selects it, group-drag carries it with the nodes, position
      // persists through the same layout overrides as cards (id zcap:<zone>).
      const capId = "zcap:" + z.id;
      const o = W.overrides[capId];
      const cap = document.createElement("div");
      cap.className = "wzone wzcap";
      cap.dataset.id = capId;
      cap.style.left = ((o && Number.isFinite(o.x)) ? o.x : zx + 8) + "px";
      cap.style.top = ((o && Number.isFinite(o.y)) ? o.y : z.y - 30) + "px";
      cap.textContent = z.label;
      cap.title = "zone title — drag to move it, ⇧drag-select it WITH the zone's cards to carry it along";
      if (W.msel.has(capId)) cap.classList.add("gsel");
      cfrag.appendChild(cap);
      W.capEl[z.id] = cap;
    }
    for (const n of W.graph.nodes) {
      const el = document.createElement("div");
      el.className = "node wnode" + (n.compact ? " compact" : "");
      if (n.phase) el.classList.add("ph-" + n.phase);   // onboarding flow phase accent
      el.dataset.id = n.id;
      el.style.left = n.x + "px"; el.style.top = n.y + "px";
      el.style.color = lineColor(n.line);
      if (W.msel.has(n.id)) el.classList.add("gsel");
      const last = W.lastAt[n.id];
      el.innerHTML = (n.num ? `<span class="nnum" title="stable reference number — same forever, searchable">${esc(n.num)}</span>` : "") +
        `<div class="node-head"><span>${esc(n.icon)}</span>` +
        `<span class="nm" title="${esc(n.label)}">${esc(n.label)}</span>` +
        `<span class="dur wlast">${last ? esc(hhmm(last.ts)) : ""}</span></div>` +
        `<div class="node-body"><div class="port-row">` +
        `<span><span class="port in" data-node="${esc(n.id)}" data-port="in"></span>` +
        (n.sub ? `<span class="wsub">${esc(n.sub)}</span>` : "") + `</span>` +
        `<span><span class="port out" data-node="${esc(n.id)}" data-port="out"></span></span>` +
        `</div></div>`;
      // every card hovers with its identity first — zoomed out you can't read the
      // tiny label, so the tooltip must always lead with "n## · name" (standing
      // info gets appended by applyStanding, which preserves this header)
      el.title = `${n.num ? n.num + " · " : ""}${n.label}` + (n.sub ? `\n${n.sub}` : "");
      cfrag.appendChild(el);
      W.nodeEl[n.id] = el;
      // scoped lookups inside the card we just built — no canvas-wide querySelector later
      W.portEl[n.id] = { in: el.querySelector(".port.in"), out: el.querySelector(".port.out") };
    }
    canvas.appendChild(cfrag);
    renderWatchEdges();
    applyStatus();
    applyStanding();
    applyProof();                                // M3: stamp proof badges after render
    applyCursors();                              // onboarding "current question" rings
    W.busyKey = null; applyBusy();               // GPU in-use look survives a re-render
    if (W.views) W.views.titles();
  }

  // ── GPU IN USE (2026-10-19): a card whose GPU is working looks different for the WHOLE time it is
  // busy (steady cyan-green border + tinted header + breathing ring + "IN USE · 99% · 600 W" badge),
  // not just a flash. Driven by /api/watch/gpu-busy (server decides: util/power over >= 2 fresh samples,
  // empty when the feed is stale/offline). Polled every 5 s so it clears within ~30 s of going idle.
  function applyBusy() {
    const busy = W.busy || {}, off = W.offline || {}, subs = W.gpuSubs || {};
    // secondary label of the per-GPU nodes (index · cooling · model): cooling is read live server-side
    for (const id of Object.keys(subs)) {
      const el = W.nodeEl && W.nodeEl[id];
      const w = el && el.querySelector(".wsub");
      if (w && w.textContent !== subs[id]) w.textContent = subs[id];
    }
    const key = JSON.stringify([Object.keys(busy).sort().map((k) => [k, busy[k].badge, busy[k].label]),
                                Object.keys(off).sort().map((k) => [k, off[k].text])]);
    if (key === W.busyKey) return;               // unchanged — no DOM churn
    W.busyKey = key;
    for (const id of Object.keys(W.nodeEl || {})) {
      const el = W.nodeEl[id];
      const b = busy[id], o = !b && off[id];     // busy wins; an offline note is never a reading
      const oldB = el.querySelector(".gbusy"), oldO = el.querySelector(".goff");
      if (!b) { el.classList.remove("gpu-busy"); if (oldB) oldB.remove(); }
      if (!o) { el.classList.remove("gpu-offline"); if (oldO) oldO.remove(); }
      if (b) {
        el.classList.add("gpu-busy");
        if (oldO) oldO.remove(); el.classList.remove("gpu-offline");
        // server names each GPU on a multi-GPU box ("GPU0 60% 166 W · GPU1 idle"); single GPU = numbers
        const txt = `\u26A1 IN USE \u00B7 ${b.badge || (Math.round(b.util) + "% \u00B7 " + Math.round(b.power) + " W")}`;
        if (oldB) { oldB.textContent = txt; oldB.title = b.label; continue; }
        const t = document.createElement("span");
        t.className = "gbusy"; t.textContent = txt; t.title = b.label;
        el.appendChild(t);
      } else if (o) {
        el.classList.add("gpu-offline");
        const txt = `\u23FB ${o.text}`;
        if (oldO) { oldO.textContent = txt; continue; }
        const t = document.createElement("span");
        t.className = "goff"; t.textContent = txt;
        t.title = "GPU box is not reporting — no reading is shown, so nothing here can be mistaken for current load";
        el.appendChild(t);
      }
    }
  }
  async function refreshBusy() {
    if (document.hidden) return;
    try {
      const r = await fetch(`${WATCH_API}/status`);
      if (!r.ok) return;                         // 404/503: keep what we have until it ages out below
      const j = await r.json();
      W.busy = j.busy || {};
      W.offline = j.offline || {};
      W.gpuSubs = j.subs || {};
    } catch (e) { W.busy = {}; W.offline = {}; }                 // cannot reach the server = cannot tell = NOT busy
    if (W.graph) applyBusy();
  }

  // Port center in CANVAS coordinates, measured against the canvas's OWN rendered
  // rect (not screenToCanvas/S.view — those can be out of sync with the actually
  // applied CSS transform during enterWatch, which drew every edge offset by the
  // stale Run-mode view → visible gaps at the node ports).
  function wPortCenter(nid, kind) {
    const el = canvas.querySelector(`.port.${kind}[data-node="${CSS.escape(nid)}"]`);
    const n = W.graph.nodes.find((x) => x.id === nid);
    // A HIDDEN canvas measures as 0x0 at 0,0 -- and every rect below would return a
    // well-formed but FALSE {x:0,y:0}, collapsing all edges to M0,0 with nothing to
    // re-render them on unhide (edges stayed gone until a page refresh). kpi-mode sets
    // `#main{display:none}`, so any render that lands while the KPI view is open hit
    // this. Measure only when the canvas actually has layout; otherwise fall through to
    // board logic
    const measurable = canvas.offsetWidth > 0 && canvas.getBoundingClientRect().width > 0;
    if (el && measurable) {
      const cr = canvas.getBoundingClientRect();
      const s = canvas.offsetWidth ? cr.width / canvas.offsetWidth : 1;
      const r = el.getBoundingClientRect();
      return { x: (r.left + r.width / 2 - cr.left) / s,
               y: (r.top + r.height / 2 - cr.top) / s };
    }
    if (!n) return { x: 0, y: 0 };
    // pure-geometry fallback: card width 190 (170 compact), ports hang ±1px past the
    // border, first port-row sits just under the head
    const w = n.compact ? 170 : 190, rowY = n.compact ? 38 : 46;
    return { x: n.x + (kind === "out" ? w - 1 : 1), y: n.y + rowY };
  }

  // kpi.js lives in its own IIFE and cannot call in here, but it is what hides #main.
  // When the topology becomes visible again it fires this so edges re-measure EXACTLY
  // (the hidden-canvas path above falls back to approximate pure geometry on purpose).
  document.addEventListener("jamflow:canvas-visible", () => {
    if (W.graph && W.graph.edges && W.graph.edges.length) renderWatchEdges();
  });

  // pure-geometry port centre (no layout needed): card width 190 (170 compact), ports
  // hang ±1px past the border, first port-row sits just under the head
  function geomPort(nid, kind) {
    const n = nodeObj(nid);
    if (!n) return { x: 0, y: 0 };
    const w = n.compact ? 170 : 190, rowY = n.compact ? 38 : 46;
    return { x: n.x + (kind === "out" ? w - 1 : 1), y: n.y + rowY };
  }
  // edgePath() is a cubic whose two control points are mirror images, so the curve's
  // arc-length midpoint is exactly the endpoint average — no getPointAtLength (which
  // would need the path attached and laid out) for the decision-branch labels
  const edgeMid = (a, b) => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });

  // PASS 1 of the edge render — reads only. perf-01: the old per-edge loop interleaved
  // a getBoundingClientRect (read) with an appendChild (write) 1,100 times, forcing
  // ~1,127 synchronous layouts per drag frame. Here the canvas rect + scale are read
  // ONCE, ports come from W.portEl (no querySelector), nodes from nodeObj() (no
  // .find), and only WIRED cards are measured. The result is cached in W.portC so a
  // drag can translate the moved card's centres instead of re-measuring anything.
  function measurePorts() {
    const measurable = canvas.offsetWidth > 0 && canvas.getBoundingClientRect().width > 0;
    const cr = measurable ? canvas.getBoundingClientRect() : null;
    const s = cr && canvas.offsetWidth ? cr.width / canvas.offsetWidth : 1;
    const out = {};
    for (const n of W.graph.nodes) {
      if (!W.edgesByNode[n.id]) continue;
      const pe = W.portEl[n.id];
      let cin, cout;
      if (cr && pe && pe.in && pe.out) {
        const ri = pe.in.getBoundingClientRect(), ro = pe.out.getBoundingClientRect();
        cin  = { x: (ri.left + ri.width / 2 - cr.left) / s, y: (ri.top + ri.height / 2 - cr.top) / s };
        cout = { x: (ro.left + ro.width / 2 - cr.left) / s, y: (ro.top + ro.height / 2 - cr.top) / s };
      } else {              // hidden canvas (kpi-mode) measures 0x0 — pure geometry instead
        cin = geomPort(n.id, "in"); cout = geomPort(n.id, "out");
      }
      out[n.id] = { in: cin, out: cout, x: n.x, y: n.y };
    }
    return out;
  }
  const portOf = (nid, kind) => (W.portC[nid] || {})[kind] || geomPort(nid, kind);

  function renderWatchEdges() {
    edgeLayer.innerHTML = "";
    W.edgeEl = {}; W.edgeP = []; W.edgeLbl = {};
    W.portC = measurePorts();                              // pass 1: reads
    W._edgesFor = W.graph;                                 // updateEdgesFor detects a swapped graph
    const frag = document.createDocumentFragment();        // pass 2: writes, appended once
    W.graph.edges.forEach((e, i) => {
      // 2026-12-15: an edge whose endpoint is not a rendered node has no port and used to be
      // drawn to (0,0) -- a wire out of empty space. Drop it (updateEdgesFor skips a missing W.edgeP[i]).
      if (!W.portC[e.from] || !W.portC[e.to]) {
        console.warn("[watch] dropped dangling edge", e.id); return;
      }
      const a = portOf(e.from, "out"), b = portOf(e.to, "in");
      const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
      p.setAttribute("d", edgePath(a, b));
      p.setAttribute("class", "edge wedge");
      p.dataset.eid = e.id;                                // read-only hook: which graph edge this wire is
      p.style.color = lineColor(e.line);
      frag.appendChild(p);
      W.edgeEl[e.id] = p; W.edgeP[i] = p;
      if (e.label) {        // decision-branch label (onboarding flow: YES/NO/…)
        const mid = edgeMid(a, b);
        const t = document.createElementNS("http://www.w3.org/2000/svg", "text");
        t.setAttribute("x", mid.x); t.setAttribute("y", mid.y - 4);
        t.setAttribute("class", "welbl");
        t.style.fill = lineColor(e.line);
        t.textContent = e.label;
        frag.appendChild(t);
        W.edgeLbl[i] = t;
      }
    });
    edgeLayer.appendChild(frag);
    styleEdges();   // keep the broken-path styling on the fresh paths
    if (W.pin) applyPin();   // a pinned flow survives every re-render (cards + wires are fresh elements)
  }

  // Drag path: re-`d` ONLY the edges incident to the moved cards, in place. No
  // innerHTML wipe, so .flow highlights survive the drag (live light is on its own sheet, see GLOW STAGE).
  // The moved card's port centres are its cached centres translated by the card's own
  // delta — the ports ride the card, so nothing needs re-measuring (zero forced layouts).
  function updateEdgesFor(ids) {
    if (!edgeLayer.childElementCount || W._edgesFor !== W.graph) { renderWatchEdges(); return; }
    const touched = new Set();
    for (const nid of ids) {
      const c = W.portC[nid], n = nodeObj(nid);
      if (!n) continue;
      if (!c) { if (W.edgesByNode[nid]) { renderWatchEdges(); return; } continue; }   // unmeasured but wired: full render
      const dx = n.x - c.x, dy = n.y - c.y;
      if (dx || dy) {
        c.in.x += dx; c.in.y += dy; c.out.x += dx; c.out.y += dy; c.x = n.x; c.y = n.y;
      }
      for (const i of W.edgesByNode[nid] || []) touched.add(i);
    }
    for (const i of touched) {
      const e = W.graph.edges[i], p = W.edgeP[i];
      if (!p) continue;
      const a = portOf(e.from, "out"), b = portOf(e.to, "in");
      p.setAttribute("d", edgePath(a, b));
      const t = W.edgeLbl[i];
      if (t) { const m = edgeMid(a, b); t.setAttribute("x", m.x); t.setAttribute("y", m.y - 4); }
    }
  }

  // ── onboarding flow: the CURRENT QUESTION each active prospect is awaiting ──
  // rings + badges the turn card(s) carrying a live cursor (server feed: per-
  // prospect status.json — the only onboarding-specific feed; never hand-set)
  function applyCursors() {
    if (!W.graph) return;
    for (const n of W.graph.nodes) {
      // onboarding turns + flow-board stages (meeting/build/brief/idle/lead) both
      // carry a live cursor in the same feed (server merges them) — ring either family
      if (!/^(oflow|mflow|bflow|brflow|iflow|lflow):/.test(n.id)
          && n.id !== "onboard:playbook") continue;
      const el = W.nodeEl[n.id];
      if (!el) continue;
      const who = (W.cursors || {})[n.id];
      const ckey = who && who.length ? who.join(",") : "";
      if (el.dataset.cur === ckey) continue;   // unchanged cursor — skip DOM churn
      el.dataset.cur = ckey;
      el.classList.remove("qlive");
      const old = el.querySelector(".qcur");
      if (old) old.remove();
      if (!who || !who.length) continue;
      el.classList.add("qlive");
      const b = document.createElement("span");
      b.className = "qcur";
      b.textContent = who.length > 1 ? `👤×${who.length} HERE`
        : `👤 ${who[0].replace("prospect-", "…")} HERE`;
      b.title = "current question — " + who.join(", ") + " awaiting an answer here";
      el.appendChild(b);
    }
  }

  function applyStatus() {
    for (const n of W.graph.nodes) {
      const el = W.nodeEl[n.id];
      if (!el) continue;
      const st = W.status[n.id] || "";
      if (el.dataset.st === st) continue;   // unchanged since last pass — no DOM churn
      el.dataset.st = st;
      el.classList.remove("live", "down", "sleep");
      if (st) el.classList.add(st);
    }
  }

  // ── standing service-state → card BACKGROUND tint + broken paths + alerts ──
  // ok = normal · idle = calm dark red (EXPECTED down/quiet) · held = dim
  // (deliberate pause) · bad = bright flashing red (down but SHOULD be up)
  // ext = external provider, no local signal. Severity reads through color:
  // dull = resting, vivid+pulsing = wrong.
  const STAND_STATES = ["st-ok", "st-idle", "st-held", "st-bad", "st-ext", "st-warn", "st-blocked", "st-unevaluated", "st-unknown"];
  const STAND_WORD = { ok: "UP / healthy", idle: "SLEEPING — expected down, not an alarm",
    held: "HELD — deliberately paused", bad: "DOWN BUT SHOULD BE UP — wrong!",
    ext: "EXTERNAL — no local signal, assumed up",
    warn: "UP BUT EXPOSED / MISCONFIGURED — posture warning, not an outage",
    // board logic
    blocked: "BLOCKED — up but CAN'T WORK (account capped / auth expired / stuck on a prompt)",
    // 2026-12-02 (checkup 176): a feed that has not been evaluated, or a rule that returned "unknown", is
    // CANNOT-TELL. It used to fall through to the "UP" badge. Never green, never "UP".
    unevaluated: "UNEVALUATED — CANNOT-TELL: the signal has not been judged yet, not a health reading",
    unknown: "UNKNOWN — CANNOT-TELL: the rule could not read its signal, not a health reading" };
  // the can-work overlay (scripts/agent-blocked-detector.py): partial / cannot-tell annotate, never recolour
  const CW_CLASSES = ["cw-partial", "cw-unknown"];
  const stBlocked = (s) => s === "bad" || s === "held" || s === "blocked";

  // can-work chip on the card face (2026-11-20): "since HH:MMZ" must be readable without hovering.
  function setCanWorkChip(el, st) {
    let c = el.querySelector(":scope > .wblk");
    const cw = st && st.can_work;
    const show = st && (st.state === "blocked" || cw === "partial" || cw === "cannot-tell");
    if (!show) { if (c) c.remove(); return; }
    if (!c) { c = document.createElement("span"); c.className = "wblk"; el.appendChild(c); }
    const kind = String(st.blocked_kind || "").split("+")[0];
    const short = { "account-capped": "capped", "auth-expired": "auth", "stuck-on-prompt": "prompt" }[kind] || "blocked";
    const since = (st.blocked_tag || "").match(/since (\d\d:\d\dZ)/);
    if (st.state === "blocked") { c.dataset.cw = "blocked"; c.textContent = `⛔ ${short}${since ? " · " + since[1] : ""}`; }
    else if (cw === "partial") {
      // 2026-11-20: a tenant PARTIAL names the lanes (gateway capped, voice/sms still answer) — "fallback" only
      // when the detector did not name them (an account-route partial: primary capped, fallback answers)
      const W2 = { gateway: "gateway", sms: "sms", voice: "voice" };
      const dn = (st.can_work_down || []).map((g) => W2[g] || g).join("+");
      const ok = (st.can_work_ok || []).map((g) => W2[g] || g).join("+");
      c.dataset.cw = "partial";
      c.textContent = ok ? `◩ ${dn || "?"} ${short} · ${ok} ok${since ? " · " + since[1] : ""}`
                         : `◩ ${short} (fallback)${since ? " · " + since[1] : ""}`;
    }
    else { c.dataset.cw = "unknown"; c.textContent = "? can-work"; }
  }

  function applyStanding() {
    if (!W.graph) return;
    for (const n of W.graph.nodes) {
      const el = W.nodeEl[n.id];
      if (!el) continue;
      const st = W.stand[n.id];
      const key = st ? `${st.state}|${st.why}|${st.src}|${st.latch || ""}|${st.renew_by || ""}|${st.can_work || ""}|${st.blocked_tag || ""}` : "";
      if (el.dataset.stand === key) continue;   // unchanged — skip class + title writes
      el.dataset.stand = key;
      el.classList.remove(...STAND_STATES, "latched", ...CW_CLASSES);
      setCanWorkChip(el, st);
      if (!st) continue;
      el.classList.add("st-" + st.state);
      if (st.can_work === "partial") el.classList.add("cw-partial");
      else if (st.can_work === "cannot-tell") el.classList.add("cw-unknown");
      // WAITING-ON latch (2026-10-05): the state is still the truth (yellow/red); `latched` only
      // marks it as OWNED — the thing that moves it is named and outside this box.
      if (st.latch === "HOLDS") el.classList.add("latched");
      // board logic
      // zoomed out) — then the standing detail
      // The CARD text is clipped so a node packing several findings into one string does
      // not render a cut-off sentence; `why_full` carries the untruncated text and is
      // present ONLY when something was actually removed. A tooltip has no layout budget
      // board logic
      // their GPU card was ending mid-word at "Virtual Machine Pl".)
      el.title = `${n.num ? n.num + " · " : ""}${n.label}` + (n.sub ? ` — ${n.sub}` : "") +
        `\n${STAND_WORD[st.state] || st.state}\n${st.why_full || st.why}\nhealth source: ${st.src}` +
        (st.state === "blocked" && st.underlying_state ? `\nunderneath: ${st.underlying_state} — ${st.underlying_why || ""}` : "") +
        (st.can_work && st.state !== "blocked" ? `\ncan-work: ${st.can_work_why || st.can_work}` : "") +
        (st.latch === "HOLDS" ? `\n⏸ WAITING ON: ${st.waiting_on} (renew by ${String(st.renew_by || "").slice(0, 10)})`
          : st.latch ? `\nwaiting-on latch ${st.latch}: ${st.latch_reason}` : "");
    }
    applyZoneHealth();
    styleEdges();
    renderAlerts();
  }

  // ── per-zone health rollup (cockpit build 2026-06-12): each zone title gets a
  // live badge so "what's wrong right now" is answerable at a glance — a red
  // count surfaces instead of hiding in 185-node noise. Pure client-side derive
  // from W.stand (same real probes — never a second status source).
  function applyZoneHealth() {
    if (!W.graph) return;
    const zc = {};
    for (const n of W.graph.nodes) {
      const st = W.stand[n.id];
      if (!st) continue;
      const z = n.zone;
      zc[z] = zc[z] || { ok: 0, idle: 0, held: 0, bad: 0, ext: 0, warn: 0, blocked: 0, badIds: [], warnIds: [], blkIds: [] };
      if (zc[z][st.state] != null) zc[z][st.state]++;
      if (st.state === "bad") zc[z].badIds.push(n.label || n.id);
      if (st.state === "warn") zc[z].warnIds.push(n.label || n.id);
      if (st.state === "blocked") zc[z].blkIds.push(n.label || n.id);
    }
    for (const z of W.graph.zones || []) {
      const cap = W.capEl[z.id];
      if (!cap) continue;
      let b = cap.querySelector(".zhealth");
      if (!b) { b = document.createElement("span"); b.className = "zhealth"; cap.appendChild(b); }
      const c = zc[z.id] || { ok: 0, idle: 0, held: 0, bad: 0, warn: 0, blocked: 0, badIds: [], warnIds: [], blkIds: [] };
      const title = `zone health — ${c.ok} ok · ${c.idle} sleeping · ${c.held} held · ${c.bad} WRONG-down · ${c.warn} posture-warn` +
        (c.badIds.length ? `\nWRONG: ${c.badIds.join(", ")}` : "") +
        (c.warnIds.length ? `\nPOSTURE: ${c.warnIds.join(", ")}` : "") +
        (c.blkIds.length ? `\nBLOCKED (can't work): ${c.blkIds.join(", ")}` : "");
      if (b.title === title) continue;   // rollup unchanged — skip the writes
      b.title = title;
      if (c.bad) { b.textContent = `● ${c.bad} WRONG`; b.dataset.lvl = "bad"; }
      else if (c.blocked) { b.textContent = `⛔ ${c.blocked} blocked`; b.dataset.lvl = "blocked"; }
      else if (c.warn) { b.textContent = `▲ ${c.warn} posture`; b.dataset.lvl = "warn"; }
      else if (c.held) { b.textContent = `◐ ${c.held} held`; b.dataset.lvl = "held"; }
      else { b.textContent = "● ok"; b.dataset.lvl = "ok"; }
    }
  }

  // a down-or-held node visibly SEVERS the flow: edges OUT of it are cut
  // (the path past it is dead), edges INTO it dead-end (dimmed), idle
  // neighbors just dim. So a stalled chain shows exactly where it stopped.
  function styleEdges() {
    if (!W.graph) return;
    for (const e of W.graph.edges) {
      const p = W.edgeEl[e.id];
      if (!p) continue;
      const a = (W.stand[e.from] || {}).state, b = (W.stand[e.to] || {}).state;
      const cls = stBlocked(a) ? "cut" : stBlocked(b) ? "dimto"
        : (a === "idle" || b === "idle") ? "wdimmed" : "";
      if (p.dataset.ec === cls) continue;   // unchanged — 890 edges, skip the churn
      p.dataset.ec = cls;
      p.classList.remove("cut", "dimto", "wdimmed");
      if (cls) p.classList.add(cls);
    }
  }

  function renderAlerts() {
    const box = $("#watch-alerts"), list = $("#watch-alerts-list"), cnt = $("#wa-count");
    if (!box) return;
    const bads = Object.entries(W.stand)
      .filter(([, v]) => v.state === "bad" || v.state === "blocked")
      .map(([id, v]) => ({ id, v, n: W.graph.nodes.find((x) => x.id === id) }))
      .filter((x) => x.n);
    const akey = bads.map((b) => b.id + "|" + b.v.why + "|" + (b.v.latch || "")).join("\n");
    if (W._alertsKey === akey) return;   // same alerts as last pass — keep the DOM
    W._alertsKey = akey;
    box.classList.toggle("alert", bads.length > 0);
    cnt.textContent = bads.length ? `· ${bads.length}` : "· none ✓";
    list.innerHTML = bads.map((b) => `<div class="warow${b.v.state === "blocked" ? " warow-blk" : ""}" data-nid="${esc(b.id)}">
        <b>${esc(b.n.icon)} ${esc(b.n.label)}</b>
        <span class="why">${esc(b.v.why)}</span>${b.v.latch === "HOLDS"
          ? `<span class="why wlatch">⏸ waiting on ${esc(b.v.waiting_on)}</span>` : ""}</div>`).join("");
    list.querySelectorAll(".warow").forEach((el) =>
      el.addEventListener("click", () => {
        const n = W.graph.nodes.find((x) => x.id === el.dataset.nid);
        if (n) centerOn(n);
      }));
  }

  function fitWatch(mode) {
    if (W.views && W.views.fit(mode)) return;
    // 2026-12-15: skip nodes with non-finite x/y — one unplaced card made the bounds NaN and killed zoom/pan
    const ns = W.graph.nodes.filter((n) => Number.isFinite(n.x) && Number.isFinite(n.y));
    if (!ns.length) return;
    const minX = Math.min(...ns.map((n) => n.x)) - 50, maxX = Math.max(...ns.map((n) => n.x)) + 240;
    const minY = Math.min(...ns.map((n) => n.y)) - 80, maxY = Math.max(...ns.map((n) => n.y)) + 140;
    const r = wrap.getBoundingClientRect();
    let s;
    if (mode === "width") {       // default: readable cards, start at the top, pan down
      s = Math.min(0.9, Math.max(0.45, r.width / (maxX - minX)));
      S.view = { s, x: (r.width - (maxX - minX) * s) / 2 - minX * s, y: 14 - minY * s };
    } else {                      // fit all
      s = Math.max(0.1, Math.min(r.width / (maxX - minX), r.height / (maxY - minY), 1));
      S.view = { s, x: (r.width - (maxX - minX) * s) / 2 - minX * s,
                 y: (r.height - (maxY - minY) * s) / 2 - minY * s };
    }
    applyView();
  }

  // ════════════════════════════════════════ custom layout persistence (server-side)
  // The auto-layout is the clean default; the operator's drag / marquee group-move
  // tweaks are saved as {id:{x,y}} overrides via PUT /api/watch/layout (a JamFlow
  // server-side layout only
  // re-applied on top of the fresh auto-layout at next load.
  function applyOverrides() {
    if (!W.graph) return;
    for (const [id, p] of Object.entries(W.overrides || {})) {
      const n = W.graph.nodes.find((x) => x.id === id);
      if (n && Number.isFinite(p.x) && Number.isFinite(p.y)) { n.x = p.x; n.y = p.y; }
    }
    placeNewCards();
    if (W.views) W.views.took();                       // his places are in; views 2 and 3 put theirs
  }
  // A card added after the operator saved the layout has only its automatic place, which belongs to a
  // different arrangement: two new cards 8,000 units below the saved board shrank the whole-board view
  // from zoom 0.24 to 0.10 (2026-12-24). It goes to the free spot nearest to its most specific
  // neighbour (the linked card with the fewest wires). Not saved until the operator drags it.
  function placeNewCards() {
    const has = (n) => { const p = (W.overrides || {})[n.id]; return !!p && Number.isFinite(p.x) && Number.isFinite(p.y); };
    const all = W.graph.nodes, saved = all.filter(has), fresh = all.filter((n) => !has(n));
    if (!fresh.length || fresh.length > saved.length) return;      // no saved layout: the automatic one stands
    const box = (n) => ({ x: n.x, y: n.y, w: n.compact ? 170 : 190, h: n.compact ? 58 : 92 });
    const taken = saved.map(box), wires = {}, byId = {};
    for (const n of saved) byId[n.id] = n;
    for (const e of W.graph.edges) { wires[e.from] = (wires[e.from] || 0) + 1; wires[e.to] = (wires[e.to] || 0) + 1; }
    const xs = saved.map((n) => n.x), ys = saved.map((n) => n.y);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    for (const n of fresh) {
      const near = W.graph.edges.filter((e) => e.from === n.id || e.to === n.id)
        .map((e) => byId[e.from === n.id ? e.to : e.from]).filter(Boolean).sort((a, b) => wires[a.id] - wires[b.id]);
      const a = near[0] || saved.find((s) => s.zone === n.zone) || saved[0], me = box(n);
      let best = null;
      for (let r = 1; r <= 40 && !best; r++) {
        for (let i = -r; i <= r; i++) for (let j = -r; j <= r; j++) {
          if (Math.max(Math.abs(i), Math.abs(j)) !== r) continue;
          const x = a.x + i * 105, y = a.y + j * 52, d = Math.hypot(x - a.x, y - a.y);
          if (x < x0 || x > x1 || y < y0 || y > y1 || (best && best.d <= d)) continue;
          if (taken.some((t) => x < t.x + t.w + 12 && t.x < x + me.w + 12 && y < t.y + t.h + 12 && t.y < y + me.h + 12)) continue;
          best = { x, y, d };
        }
      }
      if (!best) continue;
      n.x = best.x; n.y = best.y; taken.push(box(n)); byId[n.id] = n;
    }
  }
  // The answer that carries the graph also carries the saved arrangement. If the server could not READ it, this page
  // knows no saved place, and one drag would write ONE card over all 820: then nothing is saved from here.
  // "none" = there is no saved arrangement (after a reset), so the first drag may begin a new one.
  function takeLayout(r) {
    W.layoutRead = !!(r.layout && r.layout.positions) || r.layout_state === "none";
    W.overrides = (r.layout && r.layout.positions) || {};
  }
  // W.unsaved: a move the server has not confirmed yet. It is set with the move and cleared only by the answer to the
  // NEWEST one (stored, or 423 = locked and undone here). While it is set the page never renews itself (held()).
  // One save at a time, so an older arrangement can never arrive after a newer one; a failed one is tried again.
  W.moveNo = 0; W.unsaved = false; W.putting = false;
  function saveNote(t) {
    if (W.views) { W.note = t; W.views.bar(); if (t) $("#watch-layout-bar").hidden = false; return; }     // the bar also names the open view
    const s = $("#watch-layout-bar span"); if (!s) return;
    if (W.barText === undefined) W.barText = s.textContent;
    s.textContent = t || W.barText; if (t) $("#watch-layout-bar").hidden = false;
  }
  function saveLayout() {
    if (W.views && W.views.save()) return;       // a drag in view 2 or 3 is saved under that view's name
    clearTimeout(W.saveT); W.moveNo++; W.saveTry = 0;
    if (W.locked) { W.unsaved = false; reloadLayoutFromServer(); return; }
    W.unsaved = true;
    if (!W.layoutRead) { saveNote("NOT saved: the saved arrangement could not be read. Reload the page."); return; }
    W.saveT = setTimeout(putLayout, 700);
  }
  async function putLayout() {
    if (W.putting) return;                  // the answer on its way starts the next one
    clearTimeout(W.saveT); W.putting = true;
    const no = W.moveNo; let r = null, why = "";
    try {
      r = await fetch(`${WATCH_API}/layout`, {
        method: "PUT", headers: { "Content-Type": "application/json", "X-JamFlow-Write": "1" },  // write guard (main.py 2026-12-06)
        body: JSON.stringify({ positions: W.views ? W.views.his() : W.overrides }), signal: AbortSignal.timeout(15000),
      });
      if (!r.ok) why = await r.text();
    } catch (e) { r = null; }
    W.putting = false;
    const undo = r && (r.status === 423 || (r.status === 403 && why.includes("read-only")));   // locked, or a view that may only look
    if (undo) {
      clearTimeout(W.saveT); W.unsaved = false; saveNote("");
      if (r.status === 423) { W.locked = true; renderLock(); }
      reloadLayoutFromServer(); return;
    }
    if (!W.unsaved) return;                 // reset to the automatic arrangement meanwhile: nothing left to store
    if (no !== W.moveNo) { putLayout(); return; }       // moved again meanwhile: only the newest answer counts
    if (r && r.ok) { W.unsaved = false; saveNote(""); return; }
    if (r && r.status === 409) { saveNote("NOT saved: the server refused, too many cards would be lost. Reload the page."); return; }
    if (W.saveTry < 8) { W.saveT = setTimeout(putLayout, Math.min(30000, 2000 * 2 ** W.saveTry++)); saveNote("not saved yet, trying again"); }
    else saveNote("NOT saved: no answer from the server. Move a card to try again.");
  }

  // ════════════════════════════════════════ layout LOCK (2026-11-20, server-held)
  // board logic
  // State = data/watch/layout-lock.json via GET/POST /api/watch/layout/lock (never browser
  // storage). The server refuses PUT/DELETE /api/watch/layout with 423 while locked and
  // refuses UNLOCK to tailnet-forwarded viewers (can_unlock=false). Fail-closed: until the
  // state is read, the board behaves as locked.
  W.locked = true; W.canUnlock = false; W.unlockNote = "";
  const LOCK_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" ' +
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="11" width="16" ' +
    'height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>';
  const UNLOCK_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" ' +
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="11" width="16" ' +
    'height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 7.5-2"/></svg>';
  function renderLock() {
    const b = $("#btn-watch-lock");
    document.body.classList.toggle("layout-locked", !!W.locked);
    const rb = $("#btn-watch-reset");
    if (rb) { rb.disabled = !!W.locked; rb.title = W.locked ? "layout is locked — unlock to reset"
                                                             : "discard your tweaks, back to the fresh auto-layout"; }
    if (!b) return;
    b.classList.toggle("locked", !!W.locked);
    b.classList.toggle("unlocked", !W.locked);
    b.classList.toggle("noperm", !!W.locked && !W.canUnlock);
    b.setAttribute("aria-pressed", W.locked ? "true" : "false");
    b.querySelector(".lk-ico").innerHTML = W.locked ? LOCK_SVG : UNLOCK_SVG;
    b.querySelector(".lk-txt").textContent = W.locked ? "Locked" : "Unlocked";
    b.title = W.locked
      ? (W.canUnlock ? "Locks card positions only; pan and zoom always work. Click to unlock and rearrange."
                     : "Locks card positions only; pan and zoom always work. " + (W.unlockNote || "Unlock only from the VPS direct path."))
      : "Cards can be moved and the arrangement is saved. Locks card positions only; pan and zoom always work. Click to lock.";
  }
  async function loadLock() {
    try {
      const r = await fetch(`${WATCH_API}/layout/lock`, { cache: "no-store" }).then((x) => x.json());
      W.locked = r.locked !== false; W.canUnlock = !!r.can_unlock; W.unlockNote = r.unlock_note || "";
    } catch (e) { W.locked = true; }        // cannot read the state -> behave as locked
    renderLock();
  }
  async function reloadLayoutFromServer() {
    try {
      const r = await fetch(`${WATCH_API}/graph`).then((x) => x.json());
      W.graph = r.graph; W.status = r.node_status || {};
      W.stand = r.standing || {};
      W.cursors = r.onboard_cursors || {};
      takeLayout(r);
      applyOverrides();
    } catch (e) { return; }
    if (!inWatch()) return;
    updateLayoutBar();
    renderWatch();
    if (W.sel && W.nodeEl[W.sel]) W.nodeEl[W.sel].classList.add("sel");
    drawMinimap();
  }
  const lockBtn = $("#btn-watch-lock");
  if (lockBtn) lockBtn.addEventListener("click", async () => {
    if (W.locked && !W.canUnlock) {
      const t = lockBtn.querySelector(".lk-txt");
      t.textContent = "VPS only";
      setTimeout(() => renderLock(), 2500);
      return;
    }
    try {
      const r = await fetch(`${WATCH_API}/layout/lock`, {
        method: "POST", headers: { "Content-Type": "application/json", "X-JamFlow-Write": "1" },  // write guard (main.py 2026-12-06)
        body: JSON.stringify({ locked: !W.locked }),
      });
      if (r.status === 403) { W.canUnlock = false; }
    } catch (e) { /* fall through to a re-read */ }
    await loadLock();
  });
  function updateLayoutBar() {
    const bar = $("#watch-layout-bar");
    if (bar) bar.hidden = !Object.keys(W.overrides || {}).length;
  }
  const resetBtn = $("#btn-watch-reset");
  if (resetBtn) resetBtn.addEventListener("click", async () => {
    if (W.locked) return;                    // layout lock: positions are frozen
    if (W.views && !(await W.views.reset())) return;   // the open view only; asks before it touches his own
    // a save that waits for its next try must not bring the old arrangement back after the reset
    const was = W.unsaved; clearTimeout(W.saveT); W.moveNo++; W.unsaved = false; saveNote("");
    try {
      const rr = await fetch(`${WATCH_API}/layout`, { method: "DELETE", headers: { "X-JamFlow-Write": "1" } });
      if (rr.status === 423) { W.locked = true; renderLock(); return; }
      if (!rr.ok) throw new Error("not reset");
    } catch (e) { if (was) saveLayout(); return; }   // not reset on the server: keep, and store, what is on the screen
    W.overrides = {}; W.layoutRead = true;   // the arrangement was put aside: the next drag begins a new one
    try {        // refetch: graph always carries the fresh auto-layout positions
      const r = await fetch(`${WATCH_API}/graph`).then((x) => x.json());
      W.graph = r.graph; W.status = r.node_status || {};
      W.stand = r.standing || {};
      W.cursors = r.onboard_cursors || {};
    } catch (e) { return; }
    updateLayoutBar();
    renderWatch();
    if (W.sel && W.nodeEl[W.sel]) W.nodeEl[W.sel].classList.add("sel");
    fitWatch("all");
    drawMinimap();
  });

  // ════════════════════════════════════════ minimap (whole server at a glance)
  const MM = { el: null, ctx: null, b: null, k: 1, ox: 0, oy: 0 };
  function mmBounds() {
    const ns = W.graph.nodes.filter((n) => Number.isFinite(n.x) && Number.isFinite(n.y));
    if (!ns.length) return { minX: 0, maxX: 1000, minY: 0, maxY: 700 };
    return { minX: Math.min(...ns.map((n) => n.x)) - 40,
             maxX: Math.max(...ns.map((n) => n.x)) + 230,
             minY: Math.min(...ns.map((n) => n.y)) - 70,
             maxY: Math.max(...ns.map((n) => n.y)) + 120 };
  }
  function drawMinimap() {
    if (!inWatch() || !W.graph || document.hidden) return;   // no redraws in a hidden tab
    if (!MM.el) {
      MM.el = $("#watch-minimap");
      if (!MM.el) return;
      const dpr = window.devicePixelRatio || 1;
      MM.el.width = 256 * dpr; MM.el.height = 170 * dpr;
      MM.ctx = MM.el.getContext("2d");
      MM.ctx.scale(dpr, dpr);
      MM.el.addEventListener("mousedown", mmJump);
    }
    const c = MM.ctx, b = (MM.b = mmBounds());
    const k = (MM.k = Math.min(256 / (b.maxX - b.minX), 170 / (b.maxY - b.minY)));
    MM.ox = (256 - (b.maxX - b.minX) * k) / 2;
    MM.oy = (170 - (b.maxY - b.minY) * k) / 2;
    c.clearRect(0, 0, 256, 170);
    for (const z of W.graph.zones || []) {           // zone bands (spiderweb blocks)
      c.fillStyle = "rgba(70,84,107,.12)";
      c.fillRect(MM.ox + ((z.x ?? b.minX) - b.minX) * k, MM.oy + (z.y - b.minY) * k,
                 (z.w ?? (b.maxX - b.minX)) * k, z.h * k);
    }
    const now = Date.now();
    for (const n of W.graph.nodes) {                 // node dots in line color
      const el = W.nodeEl[n.id];
      const hot = el && W.lit.has(n.id);
      const bad = (W.stand[n.id] || {}).state === "bad";
      const last = W.lastAt[n.id];
      const warm = last && now - Date.parse(last.ts) < 60000;
      c.fillStyle = bad ? "#ff4d4f" : lineColor(n.line);   // wrong-down screams on the minimap too
      c.globalAlpha = bad ? 1 : hot ? 1 : warm ? 0.85 : 0.38;
      const w = (n.compact ? 170 : 190) * k, h = (n.compact ? 50 : 84) * k;
      c.fillRect(MM.ox + (n.x - b.minX) * k, MM.oy + (n.y - b.minY) * k,
                 Math.max(2, w), Math.max(1.5, h));
      if (hot) {                                     // firing glow
        c.globalAlpha = 0.9; c.strokeStyle = "#ffd766";
        c.strokeRect(MM.ox + (n.x - b.minX) * k - 1, MM.oy + (n.y - b.minY) * k - 1,
                     Math.max(2, w) + 2, Math.max(1.5, h) + 2);
      }
    }
    c.globalAlpha = 1;
    const r = wrap.getBoundingClientRect();          // current viewport rect
    const vx = (-S.view.x / S.view.s - b.minX) * k + MM.ox;
    const vy = (-S.view.y / S.view.s - b.minY) * k + MM.oy;
    c.strokeStyle = "#e6edf3"; c.lineWidth = 1;
    c.strokeRect(vx, vy, (r.width / S.view.s) * k, (r.height / S.view.s) * k);
  }
  function mmJump(e) {
    if (!MM.b) return;
    const mr = MM.el.getBoundingClientRect();
    const cx = (e.clientX - mr.left - MM.ox) / MM.k + MM.b.minX;
    const cy = (e.clientY - mr.top - MM.oy) / MM.k + MM.b.minY;
    const r = wrap.getBoundingClientRect();
    S.view.x = r.width / 2 - cx * S.view.s;
    S.view.y = r.height / 2 - cy * S.view.s;
    applyView();
    drawMinimap();
  }

  function renderLegend() {
    $("#watch-legend").innerHTML = Object.values(W.graph.lines).map((l) =>
      `<span class="lg"><span class="sw" style="background:${l.color}"></span>${esc(l.label)}</span>`).join("") +
      `<span class="lg"><span class="sw" style="background:transparent;border:1px solid var(--ok)"></span>live</span>` +
      `<span class="lg"><span class="sw" style="background:transparent;border:1px dashed #8b97a8"></span>sleep</span>` +
      `<span class="lg"><span class="sw" style="background:transparent;border:1px solid var(--err)"></span>down</span>` +
      // standing-state card tints (5th pass): dull = resting · vivid+pulsing = WRONG
      `<span class="lg"><span class="sw stsw-idle"></span>sleeping (expected)</span>` +
      `<span class="lg"><span class="sw stsw-bad"></span>WRONG-down</span>` +
      `<span class="lg" title="up but CAN'T WORK: account capped, auth expired/invalid, or stuck on a prompt nobody answers — chip shows the kind and since HH:MMZ"><span class="sw stsw-blocked"></span>BLOCKED — can't work</span>` +
      `<span class="lg" title="PARTIAL: one lane can't work but another still answers — primary account capped with a fallback open, or a tenant whose openclaw gateway is capped while its voice / SMS brain still answers (chip names which)"><span class="sw stsw-partial"></span>partial (some lanes work)</span>` +
      `<span class="lg" title="the can-work signal for this card is missing or stale — not a health claim"><span class="sw stsw-cwunk"></span>? can-work unknown</span>` +
      `<span class="lg"><span class="sw stsw-held"></span>held / paused</span>`;
  }

  // ════════════════════════════════════════ interactions (read-only: look, don't touch)
  // marquee + group move reuse app.js's jfMarquee — pure view/layout convenience here,
  // selection + dragging NEVER trigger anything (no fetch, no run, no node-info call).
  function clearWMsel() {
    if (!W.msel.size) return;
    W.msel = new Set();
    canvas.querySelectorAll(".gsel").forEach((el) => el.classList.remove("gsel"));
  }

  // group-drag items: marquee selections can mix node cards AND zone titles —
  // both move together and both persist through the same layout overrides
  function groupItems() {
    const items = [];
    for (const id of W.msel) {
      if (id.startsWith("zcap:")) {
        const el = canvas.querySelector(`.wzcap[data-id="${CSS.escape(id)}"]`);
        if (el) items.push({ cap: id, el, ox: parseFloat(el.style.left) || 0,
                             oy: parseFloat(el.style.top) || 0 });
      } else {
        const m = W.graph.nodes.find((x) => x.id === id);
        if (m) items.push({ n: m, ox: m.x, oy: m.y });
      }
    }
    return items;
  }

  // Ctrl/⌘-click = TOGGLE one element in/out of the multi-selection (additive
  // hand-pick of scattered cards; complements the ⇧/Ctrl-DRAG marquee, which only
  // starts on EMPTY canvas — so a Ctrl-click on a card can never open a marquee).
  function wToggleMsel(id, el) {
    if (W.msel.has(id)) { W.msel.delete(id); el.classList.remove("gsel"); }
    else { W.msel.add(id); el.classList.add("gsel"); }
  }

  let wdrag = null;
  const SLIP_PX = 4;                         // a hand that slips 1 or 2 px while clicking moves nothing
  wrap.addEventListener("mousedown", (e) => {
    if (!inWatch()) return;
    if (e.button !== 0) return;               // the right and the middle button never take a card
    const capEl = e.target.closest(".wzcap");
    if (capEl) {                                  // zone title: drag alone or with its group
      const cid = capEl.dataset.id;
      if (e.ctrlKey || e.metaKey) {               // Ctrl/⌘-click = toggle title in the group
        wToggleMsel(cid, capEl);
        e.preventDefault();
        return;
      }
      if (W.locked) { e.preventDefault(); return; }   // layout lock: titles stay put
      if (W.msel.size > 1 && W.msel.has(cid)) {
        wdrag = { kind: "group", sx: e.clientX, sy: e.clientY, items: groupItems() };
      } else {
        if (!W.msel.has(cid)) clearWMsel();
        wdrag = { kind: "cap", el: capEl, id: cid, sx: e.clientX, sy: e.clientY,
                  ox: parseFloat(capEl.style.left) || 0, oy: parseFloat(capEl.style.top) || 0 };
      }
      e.preventDefault();
      return;
    }
    const nodeEl = e.target.closest(".wnode");
    if (nodeEl) {
      const n = W.graph.nodes.find((x) => x.id === nodeEl.dataset.id);
      if (!n) return;
      if (e.ctrlKey || e.metaKey) {               // Ctrl/⌘-click = toggle card in the group
        wToggleMsel(n.id, nodeEl);
        e.preventDefault();
        return;
      }
      if (!W.locked && W.msel.size > 1 && W.msel.has(n.id) && e.target.closest(".node-head")) {
        // group move: drag any selected card → whole selection (incl. titles) moves together
        wdrag = { kind: "group", sx: e.clientX, sy: e.clientY, items: groupItems() };
        e.preventDefault();
        return;
      }
      if (!W.msel.has(n.id)) clearWMsel();
      selectNode(n.id);
      if (!W.locked && e.target.closest(".node-head")) {   // layout lock: no card drag
        wdrag = { kind: "node", n, el: nodeEl, sx: e.clientX, sy: e.clientY, ox: n.x, oy: n.y };
        e.preventDefault();
      }
      return;
    }
    if (e.shiftKey || e.ctrlKey || e.metaKey) {   // ⇧/Ctrl/⌘ + drag = marquee multi-select
      wdrag = { kind: "marquee" };
      jfMarquee.start(e);
      e.preventDefault();
      return;
    }
    clearWMsel();                                 // normal click on empty canvas clears it
    wdrag = { kind: "pan", sx: e.clientX, sy: e.clientY, ox: S.view.x, oy: S.view.y };
  });
  window.addEventListener("mousemove", (e) => {
    if (!wdrag || !inWatch()) return;
    if (!wdrag.on && ["node", "group", "cap"].includes(wdrag.kind)) {
      if (Math.hypot(e.clientX - wdrag.sx, e.clientY - wdrag.sy) < SLIP_PX) return;
      wdrag.on = true;
    }
    if (wdrag.kind === "pan") {
      S.view.x = wdrag.ox + e.clientX - wdrag.sx;
      S.view.y = wdrag.oy + e.clientY - wdrag.sy;
      applyView();
    } else if (wdrag.kind === "marquee") {
      jfMarquee.update(e);
    } else if (wdrag.kind === "group") {
      const dx = (e.clientX - wdrag.sx) / S.view.s, dy = (e.clientY - wdrag.sy) / S.view.s;
      const moved = [];
      for (const it of wdrag.items) {
        if (it.cap) {                             // zone title rides along with the nodes
          it.cx = Math.round(it.ox + dx); it.cy = Math.round(it.oy + dy);
          it.el.style.left = it.cx + "px"; it.el.style.top = it.cy + "px";
          continue;
        }
        it.n.x = Math.round(it.ox + dx); it.n.y = Math.round(it.oy + dy);
        const el = W.nodeEl[it.n.id];
        if (el) { el.style.left = it.n.x + "px"; el.style.top = it.n.y + "px"; }
        moved.push(it.n.id);
      }
      updateEdgesFor(moved);                      // incident edges only, in place
    } else if (wdrag.kind === "cap") {            // zone title alone — no edges to redraw
      wdrag.cx = Math.round(wdrag.ox + (e.clientX - wdrag.sx) / S.view.s);
      wdrag.cy = Math.round(wdrag.oy + (e.clientY - wdrag.sy) / S.view.s);
      wdrag.el.style.left = wdrag.cx + "px";
      wdrag.el.style.top = wdrag.cy + "px";
    } else {
      wdrag.n.x = Math.round(wdrag.ox + (e.clientX - wdrag.sx) / S.view.s);
      wdrag.n.y = Math.round(wdrag.oy + (e.clientY - wdrag.sy) / S.view.s);
      wdrag.el.style.left = wdrag.n.x + "px";
      wdrag.el.style.top = wdrag.n.y + "px";
      updateEdgesFor([wdrag.n.id]);               // incident edges only, in place
    }
  });
  window.addEventListener("mouseup", (e) => {
    if (wdrag?.kind === "marquee" && inWatch()) W.msel = jfMarquee.end(e);
    // a finished node/title/group drag = a layout tweak → persist it server-side
    if (inWatch() && wdrag && !W.locked && (wdrag.kind === "node" || wdrag.kind === "group" || wdrag.kind === "cap")) {
      let dirty = false;
      if (wdrag.kind === "cap") {
        if (wdrag.cx != null && (wdrag.cx !== wdrag.ox || wdrag.cy !== wdrag.oy)) {
          W.overrides[wdrag.id] = { x: wdrag.cx, y: wdrag.cy };
          dirty = true;
        }
      } else if (wdrag.kind === "node") {
        if (wdrag.n.x !== wdrag.ox || wdrag.n.y !== wdrag.oy) {
          W.overrides[wdrag.n.id] = { x: wdrag.n.x, y: wdrag.n.y };
          dirty = true;
        }
      } else {
        for (const it of wdrag.items) {
          if (it.cap) {
            if (it.cx != null && (it.cx !== it.ox || it.cy !== it.oy)) {
              W.overrides[it.cap] = { x: it.cx, y: it.cy };
              dirty = true;
            }
          } else if (it.n.x !== it.ox || it.n.y !== it.oy) {
            W.overrides[it.n.id] = { x: it.n.x, y: it.n.y };
            dirty = true;
          }
        }
      }
      if (dirty) {
        saveLayout();
        updateLayoutBar();
      }
    }
    wdrag = null;
  });
  wrap.addEventListener("wheel", (e) => {
    if (!inWatch()) return;       // app.js already preventDefault()ed
    const f = e.deltaY < 0 ? 1.1 : 0.9;
    const ns = Math.min(2.2, Math.max(0.08, S.view.s * f));
    const r = wrap.getBoundingClientRect();
    const mx = e.clientX - r.left, my = e.clientY - r.top;
    S.view.x = mx - (mx - S.view.x) * (ns / S.view.s);
    S.view.y = my - (my - S.view.y) * (ns / S.view.s);
    S.view.s = ns; applyView();
  }, { passive: false });
  wrap.addEventListener("dblclick", (e) => {
    if (!inWatch() || e.target.closest(".wnode")) return;
    fitWatch("all");
  });

  // node finder — reuses the builder's search box ("where is the bookkeeper?")
  let findIdx = 0;
  const findNodes = (q) => {
    q = q.trim().toLowerCase();
    if (!q) return [];
    // "n47" finds THE node n47 (stable reference numbers are exact-match first)
    if (/^n\d+$/.test(q)) {
      const exact = W.graph.nodes.filter((n) => (n.num || "").toLowerCase() === q);
      if (exact.length) return exact;
    }
    return W.graph.nodes.filter((n) =>
      (n.id + " " + (n.num || "") + " " + n.label + " " + (n.sub || "")).toLowerCase().includes(q));
  };
  function centerOn(n) {
    const r = wrap.getBoundingClientRect();
    const s = Math.max(S.view.s, 0.85);
    S.view = { s, x: r.width / 2 - (n.x + 95) * s, y: r.height / 2 - (n.y + 40) * s };
    applyView();
    pulse(n.id);
    selectNode(n.id);
  }
  $("#lib-search").addEventListener("input", (e) => {
    if (!inWatch() || !W.graph) return;
    findIdx = 0;
    const m = findNodes(e.target.value);
    if (m.length) centerOn(m[0]);
  });
  $("#lib-search").addEventListener("keydown", (e) => {
    if (!inWatch() || !W.graph || e.key !== "Enter") return;
    const m = findNodes(e.target.value);
    if (m.length) { findIdx = (findIdx + 1) % m.length; centerOn(m[findIdx]); }
  });

  function selectNode(nid) {
    W.sel = nid;
    document.querySelectorAll(".wnode.sel").forEach((x) => x.classList.remove("sel"));
    const el = W.nodeEl[nid];
    if (el) el.classList.add("sel");
    showNodeInfo(nid);
  }

  // ════════════════════════════════════════ inspector — node info (same side panel as Run)
  const stDot = (st) => st === "live" ? "🟢" : st === "down" ? "🔴" : st === "sleep" ? "💤" : "⚪";
  const fmtAge = (s) => s == null ? "—" : s < 120 ? s + "s" : s < 7200 ? Math.round(s / 60) + "m" : Math.round(s / 3600) + "h";

  // The inspector panel stays COLLAPSED until something is clicked — no filler text,
  // the canvas gets the full width. ✕ collapses it again.
  function showInsp(show) {
    $("#inspector").classList.toggle("wempty", !show);
  }
  function inspClose() {
    return `<div class="wclose" title="close panel">✕</div>`;
  }
  // ── side-panel ownership: the panel shows ONE thing. Whoever writes it takes it first;
  // that aborts the previous owner's requests (they hold the browser's few connections,
  // which made the NEXT click slow) and marks any answer still on its way as stale.
  const PANEL_TIMEOUT_MS = () => window.JAMFLOW_PANEL_TIMEOUT_MS || 30000;
  let panelSeq = 0, panelAbort = null;
  function panelTake() {
    if (panelAbort) panelAbort.abort();
    const ac = panelAbort = new AbortController(), seq = ++panelSeq;
    return { signal: ac.signal, live: () => seq === panelSeq };
  }
  // fetch JSON with a time limit, so nothing in the panel spins for ever
  async function panelJson(url, signal, options = {}) {
    const ac = new AbortController(), limit = PANEL_TIMEOUT_MS();
    let timedOut = false;
    const t = setTimeout(() => { timedOut = true; ac.abort(); }, limit);
    const stop = () => ac.abort();
    if (signal) { if (signal.aborted) ac.abort(); else signal.addEventListener("abort", stop); }
    try {
      const r = await fetch(url, { ...options, signal: ac.signal });
      if (!r.ok) {
        const error = await r.json().catch(() => ({}));
        throw new Error(error.detail || error.error || `HTTP ${r.status}`);
      }
      return await r.json();
    } catch (err) {
      throw timedOut ? new Error(`no answer after ${Math.round(limit / 1000)}s`) : err;
    } finally {
      clearTimeout(t);
      if (signal) signal.removeEventListener("abort", stop);
    }
  }
  function wireClose(box) {
    const x = box.querySelector(".wclose");
    if (x) x.addEventListener("click", () => {
      panelTake();
      showInsp(false);
      W.sel = null;
      document.querySelectorAll(".wnode.sel").forEach((el) => el.classList.remove("sel"));
      document.querySelectorAll("#watch-ticker .tick.sel").forEach((el) => el.classList.remove("sel"));
    });
  }

  // shown the instant a card is clicked, from data the board already holds. Only identity
  // and description: live state waits for the server's own answer.
  function nodeHeader(nid) {
    const n = nodeObj(nid) || { id: nid, label: nid };
    return inspClose() + `<h3>${esc(n.icon || "")} ${esc(n.label)}</h3>
      <div class="tid">${n.num ? `<b class="tnum">${esc(n.num)}</b> · ` : ""}${esc(nid)}${n.kind ? " · " + esc(n.kind) : ""}</div>` +
      (n.desc ? `<div class="desc">${esc(n.desc)}</div>` : "");
  }

  function wireHelperSwitch(box, own, nid) {
    const control = box.querySelector(".whelper-switch");
    if (!control) return;
    const helper = nid.slice("helper:".length);
    const message = box.querySelector(".whelper-message");
    control.addEventListener("click", async () => {
      const enable = control.getAttribute("aria-checked") !== "true";
      control.disabled = true;
      message.textContent = "Saving schedule…";
      try {
        const result = await panelJson(`${WATCH_API}/helper/${encodeURIComponent(helper)}/toggle`, own.signal, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-JamFlow-Write": "1" },
          body: JSON.stringify({ enabled: enable, switched_off: !enable }),
        });
        if (!own.live()) return;
        if (!result.ok || result.helper !== helper || result.standing?.schedule_enabled !== enable)
          throw new Error("No confirmation from the board");
        refreshStatus();
        // Re-read health and any unmet requirements. Enabling does not imply a successful run.
        await showNodeInfo(nid, true);
      } catch (err) {
        if (!own.live()) return;
        message.textContent = `Schedule change unconfirmed. ${err.message}. Try again or reopen this card.`;
        control.disabled = false;
        control.focus({ preventScroll: true });
      }
    });
  }

  async function showNodeInfo(nid, focusSwitch = false) {
    const box = $("#watch-inspector");
    const own = panelTake();
    showInsp(true);
    box.innerHTML = nodeHeader(nid) + `<div class="cmeta wpanel-loading">loading details…</div>`;
    box.scrollTop = 0;
    wireClose(box);
    let d;
    try {
      d = await panelJson(`${WATCH_API}/node/` + encodeURIComponent(nid), own.signal);
    } catch (err) {
      if (!own.live()) return;
      box.innerHTML = nodeHeader(nid) + `<div class="cmeta wpanel-error">details unavailable: ${esc(err.message)}</div>` +
        `<button type="button" class="wretry">retry</button>`;
      wireClose(box);
      box.querySelector(".wretry").addEventListener("click", () => showNodeInfo(nid));
      return;
    }
    if (!own.live()) return;       // another card was clicked while this was in flight
    const n = d.node;
    const stg = d.standing;
    const canSwitch = nid.startsWith("helper:") && typeof stg?.schedule_enabled === "boolean";
    let html = inspClose() + `<h3>${esc(n.icon)} ${esc(n.label)}</h3>
      <div class="tid">${n.num ? `<b class="tnum">${esc(n.num)}</b> · ` : ""}${esc(n.id)} · ${esc(n.kind)}</div>
      <div class="badges">
        <span class="badge" style="color:${lineColor(n.line)};border-color:${lineColor(n.line)}">${esc((W.graph.lines[n.line] || {}).label || n.line)}</span>
        ${stg ? `<span class="badge stb-${esc(stg.state)}">${esc(stg.state === "bad" ? "⚠ WRONG-DOWN" : stg.state === "blocked" ? "⛔ BLOCKED — CAN'T WORK" : stg.state === "warn" ? "▲ POSTURE" : stg.state === "idle" ? "💤 SLEEPING" : stg.state === "held" ? (String(stg.why || "").startsWith("PAUSED") ? "⏸ PAUSED" : "⏸ HELD") : stg.state === "ext" ? "EXTERNAL" : stg.state === "unevaluated" ? "? UNEVALUATED" : stg.state === "unknown" ? "? UNKNOWN" : stg.state === "ok" ? "✓ UP" : "? " + String(stg.state).toUpperCase())}</span>` : ""}
        ${d.status ? `<span class="badge st-${esc(d.status)}">${esc(d.status).toUpperCase()}</span>` : ""}
        ${canSwitch ? "" : '<span class="badge">read-only</span>'}
      </div>
      ${canSwitch ? `<div class="whelper-row">Automatic runs
        <button type="button" class="whelper-switch" role="switch" aria-label="Automatic runs for ${esc(n.label)}"
          aria-checked="${stg.schedule_enabled}">${stg.schedule_enabled ? "On" : "Off"}</button>
      </div><div class="whelper-message" role="alert"></div>` : ""}
      ${stg ? `<div class="wnow wnow-${esc(stg.state)}">${esc(stg.why)}</div>` : ""}
      ${stg && stg.state === "blocked" && stg.underlying_state ? `<div class="wnow wnow-${esc(stg.underlying_state)}">underneath (${esc(stg.underlying_state)}): ${esc(stg.underlying_why || "")}</div>` : ""}
      ${stg && stg.can_work && stg.state !== "blocked" && stg.can_work !== "clear" ? `<div class="wnow wnow-cw-${esc(stg.can_work)}">can-work: ${esc(stg.can_work_why || stg.can_work)}</div>` : ""}
      ${stg && stg.latch === "HOLDS" ? `<div class="wnow wlatch">⏸ WAITING ON: ${esc(stg.waiting_on)} · renew by ${esc(String(stg.renew_by || "").slice(0, 10))} · not paged while this holds</div>`
        : stg && stg.latch ? `<div class="wnow wlatch-lapsed">waiting-on latch ${esc(stg.latch)}: ${esc(stg.latch_reason)} — alarming normally</div>` : ""}
      <div class="desc">${esc(n.desc)}</div>`;
    if (stg)
      html += `<div class="wfield"><label>standing state — ${esc(STAND_WORD[stg.state] || stg.state)}</label>
        <div class="cmeta"><span class="mono">health source: ${esc(stg.src)}</span></div></div>`;
    // M3: proof field — defensive: d.proof may be absent until the server wave lands
    if (d.proof) {
      const ps = d.proof.status || "dark";
      const glyphMap = { proven: "●", wired: "◐", dark: "○" };
      const clsMap   = { proven: "p-proven", wired: "p-wired", dark: "p-dark" };
      let proofDetail = "";
      if (ps === "proven" && (d.proof.first_ts || d.proof.first_label)) {
        const ts = d.proof.first_ts ? `${esc(stamp(d.proof.first_ts))} ` : "";
        const lbl = d.proof.first_label ? esc(d.proof.first_label) : "";
        // "first proven", never a bare "proven since" — this label is FROZEN at the
        // node's first proof and is not what happened most recently. 2026-07-28:
        // svc:admin-honeypot rendered "proven since 21:35:15 🚨 WRONG-DOWN ·
        // board logic
        // 2m ago" while the service had been up 6 days straight. The alarm was real
        // once (07-21 21:35, resolved 4 min later) but the card spliced that frozen
        // label onto a live "last fire" age and read as a current outage. 44 of 340
        // nodes carry a WRONG-DOWN as their frozen first proof, some from June.
        proofDetail = ` — first proven ${ts}${lbl}`;
        // A resolved failure must never stand as unqualified proof. If the frozen
        // label is an alarm but the node is not currently bad, say so on the card.
        if (/WRONG-DOWN/.test(String(d.proof.first_label || "")) && stg && stg.state !== "bad")
          proofDetail += ` [that alarm is RESOLVED — node is now ${esc(stg.state)}]`;
        // age half of the proof age+due-schedule audit gap: how recently did it
        // last actually fire (d.last is the journal-backed last activity). Name the
        // kind so recent activity can't be mistaken for a recurrence of the label above.
        if (d.last && d.last.ts) {
          const ageS = Math.max(0, Math.round((Date.now() - Date.parse(d.last.ts)) / 1000));
          const lk = d.history && d.history.last_kind ? ` ${esc(d.history.last_kind)}` : "";
          if (isFinite(ageS)) proofDetail += ` · last${lk} activity ${fmtAge(ageS)} ago`;
        }
      } else if (ps === "wired") {
        proofDetail = " — watcher attached, no event seen yet";
      } else {
        proofDetail = " — no live source";
      }
      html += `<div class="wfield"><label>event proof</label>` +
        `<div class="proof-status">` +
        `<span class="${clsMap[ps] || "p-dark"}">${glyphMap[ps] || "○"} ${esc(ps)}${proofDetail}</span>` +
        `</div></div>`;
    }
    // ── 2 WHAT HAPPENED (insp-03): the node's DURABLE history — totals since its first
    // event ever, not the current journal window (which is what "recent fires" shows)
    if (d.history && d.history.count_by_kind && Object.keys(d.history.count_by_kind).length) {
      const cbk = Object.entries(d.history.count_by_kind).sort((a, b) => b[1] - a[1])
        .map(([k, v]) => `${Number(v).toLocaleString("en-US")} ${k}`).join(" · ");
      html += `<div class="wfield"><label>what happened</label><div class="cmeta">${esc(cbk)}` +
        (d.history.first_ts ? ` since ${esc(String(d.history.first_ts).slice(0, 10))}` : "") +
        (d.history.last_ts ? ` · last ${esc(stamp(d.history.last_ts))}` : "") + `</div></div>`;
    }
    // ── 2b VERDICT HISTORY (board memory, 2026-09-14): what the standing journal remembers
    // about this node — filled by loadVerdictHistory() after render, so the panel never waits
    html += `<div class="wfield whist" data-nid="${esc(nid)}" data-verdict="loading">` +
      `<label>verdict history — ${HIST_DAYS} d</label><div class="cmeta">loading…</div></div>`;
    if (n.records && n.records !== "—")
      html += `<div class="wfield"><label>records to</label><div class="mono">${esc(n.records)}</div></div>`;
    if (n.watched && n.watched !== "—")
      html += `<div class="wfield"><label>how watch sees it</label><div class="mono">${esc(n.watched)}</div></div>`;
    // ── 3 BACKING: containers · member crons (+ the raw crontab cmd, insp-07) · heartbeats
    if (d.containers)
      html += `<div class="wfield"><label>containers (live status feed)</label><table class="members">` +
        Object.entries(d.containers).map(([c, st]) =>
          `<tr><td>${stDot(st)} ${esc(c)}</td><td>${esc(st || "?")}</td></tr>`).join("") + `</table></div>`;
    if (n.members && n.members.length)
      html += `<div class="wfield"><label>${n.members.length} member cron${n.members.length !== 1 ? "s" : ""}</label>
        <table class="members">` + n.members.map((m) =>
          `<tr><td>${esc(m.schedule)}</td><td>${esc(m.script)}` +
          (m.cmd ? `<span class="lbl2 mono" title="crontab command line">${esc(m.cmd)}</span>` : "") + `</td>` +
          `<td>${m.hb ? "💓" : ""}${m.log ? `<span class="pathlink" data-path="${esc(m.log)}" title="${esc(m.log)}">📜</span>` : ""}</td></tr>`).join("") +
        `</table></div>`;
    if (d.heartbeats)
      html += `<div class="wfield"><label>heartbeat board — age vs .maxage (🔴 = stale, cron may be dead)</label>
        <table class="members">` + d.heartbeats.map((h) =>
          `<tr><td>${h.stale ? "🔴" : h.disabled ? "⚪" : "🟢"} ${esc(h.name)}</td>
           <td>${fmtAge(h.age_s)} ago</td><td>max ${fmtAge(h.maxage_s)}</td><td>${esc(h.schedule || "")}</td></tr>`).join("") +
        `</table></div>`;
    // ── 4 TOUCHED FILES (insp-06/09): stat of every path the node's records name —
    // each existing path opens in the Document pane through the /log route
    if (Array.isArray(d.records_stat) && d.records_stat.length) {
      html += `<div class="wfield"><label>touched files (${d.records_stat.length}) — click a path to read it</label><table class="members">` +
        d.records_stat.map((f) => `<tr><td>` +
          (f.exists === false ? `<span class="lbl2" title="not on disk">${esc(f.path)} — missing</span>`
                              : `<span class="pathlink" data-path="${esc(f.path)}">${esc(f.path)}</span>`) +
          `</td><td>${f.size != null ? esc(fmtBytes(f.size)) : ""}</td><td>${f.mtime ? esc(stamp(isoOf(f.mtime))) : ""}</td></tr>`).join("") +
        `</table></div>`;
    }
    // ── 5 NEIGHBORS (insp-06): the wires in and out, each a jump to that card
    if (d.neighbors && (Array.isArray(d.neighbors.in) || Array.isArray(d.neighbors.out))) {
      const inn = d.neighbors.in || [], out = d.neighbors.out || [];
      const nrow = (x, arrow) => `<div class="tick" data-nid="${esc(x.id)}" title="${esc(x.id)}">
          <span class="dot" style="background:${lineColor(x.line)}"></span>
          <span class="t">${arrow}</span>
          <span class="lbl">${stDot(x.status)} ${esc(x.label || x.id)}${x.kind ? ` <span class="lbl2">${esc(x.kind)}</span>` : ""}</span></div>`;
      html += `<div class="wfield"><label>neighbors — ${inn.length} in · ${out.length} out — click to jump</label>` +
        inn.map((x) => nrow(x, "←")).join("") + out.map((x) => nrow(x, "→")).join("") + `</div>`;
    }
    // ── 6 DOCS (insp-04/09): the per-node inspection doc, an overview doc when one is
    // mapped, and the learnings log — each opens in the Document pane (/doc route)
    if (d.registry || d.overview || (d.docs && d.docs.overview)) {
      const links = [];
      const rg = d.registry;
      if (rg && rg.exists !== false) {
        const when = rg.inspected || rg.mtime;
        // the registry verdict already carries its count ("FINDINGS(1)") — only add one when it doesn't
        const vd = String(rg.verdict || "?");
        links.push(`<span class="pathlink" data-doc="registry" title="${esc(rg.path || "")}">📋 inspection ${esc(vd)}` +
          (rg.findings_n != null && !/\(\d+\)/.test(vd) ? `(${esc(rg.findings_n)})` : "") +
          (when ? ` · ${esc(isoOf(when).slice(0, 10))}` : "") + `</span>`);
      } else if (rg) links.push(`<span class="lbl2" title="${esc(rg.path || "")}">📋 not inspected yet</span>`);
      const ov = d.overview || (d.docs && d.docs.overview);
      if (ov) links.push(`<span class="pathlink" data-doc="overview" title="${esc(typeof ov === "string" ? ov : (ov.path || ""))}">📘 overview</span>`);
      const ln = d.learnings_n ?? (d.learnings && (d.learnings.count ?? d.learnings.n)) ?? (rg && rg.learnings_n);
      links.push(`<span class="pathlink" data-doc="learnings">🧠 ${ln != null ? esc(ln) + " " : ""}learnings</span>`);
      html += `<div class="wfield"><label>docs</label><div class="cmeta docs">${links.join(" · ")}</div></div>`;
    }
    // ── 7 CAPABILITIES (insp-05, tenants): the probe verdicts — FAILED first, stale flagged
    if (d.capabilities && d.capabilities.data) {
      const cd = d.capabilities.data, rows = (cd.capabilities || []).slice();
      const rank = { FAILED: 0, UNPROVABLE: 1, SKIPPED: 2, PROVEN: 3 };
      rows.sort((a, b) => (rank[a.verdict] ?? 9) - (rank[b.verdict] ?? 9));
      const cnt = cd.counts || {};
      html += `<div class="wfield"><label>capabilities — ${esc(cnt.PROVEN ?? 0)} proven · ${esc(cnt.FAILED ?? 0)} failed · ${esc(cnt.UNPROVABLE ?? 0)} unprovable` +
        (d.capabilities.age_s != null ? ` · probed ${esc(fmtAge(d.capabilities.age_s))} ago` : "") +
        (d.capabilities.stale ? ` · <span class="cap-stale">STALE</span>` : "") + `</label>` +
        (cd.manifest_error ? `<div class="cmeta">manifest error: ${esc(cd.manifest_error)}</div>` : "") +
        `<table class="members">` + rows.map((c) =>
          `<tr><td class="cap-${esc(String(c.verdict || "").toLowerCase())}">${esc(c.verdict)}</td>` +
          `<td>${esc(c.name)}${c.scope ? ` <span class="lbl2">${esc(c.scope)}</span>` : ""}</td><td>${esc(c.note || "")}</td></tr>`).join("") +
        `</table></div>`;
    }
    // ── 8 everything else on the node object (insp-05: ~19 server-computed fields were
    // silently dropped). RENDERED = what the panel already draws above; the rest goes
    // through one generic renderer, every value via esc().
    const RENDERED = new Set(["id", "label", "kind", "line", "zone", "icon", "sub", "desc", "records",
      "watched", "x", "y", "num", "members", "open_tickets", "compact", "phase"]);
    for (const k of Object.keys(n)) {
      if (RENDERED.has(k)) continue;
      const v = n[k];
      if (v == null || v === "" || (Array.isArray(v) && !v.length)) continue;
      html += `<div class="wfield"><label>${esc(k.replace(/_/g, " "))}</label>${genericField(v)}</div>`;
    }
    if (n.open_tickets && n.open_tickets.length) {
      W.curTickets = {};
      n.open_tickets.forEach((t) => { W.curTickets[t.id] = t; });
      html += `<div class="wfield"><label>${n.open_tickets.length} open ticket${n.open_tickets.length !== 1 ? "s" : ""} — click one for full detail</label>` +
        n.open_tickets.map((t) => `<div class="tick" data-tkt="${esc(t.id)}">
          <span class="dot" style="background:${PRIO_COLOR(t.priority)}"></span>
          <span class="t">${esc(t.id)}</span>
          <span class="lbl" title="${esc(t.title)}">[${esc(t.priority)}] (${esc(t.client)}) ${esc(t.title)}</span></div>`).join("") +
        `</div>`;
    }
    // last activity: journal-window first; otherwise the durable record (insp-03 — the
    // old "none since the watch hub started" was false for 127 of 456 nodes). stamp()
    // not hhmm(): these rows can be days old and a bare clock time reads as today (insp-08).
    html += `<div class="wfield"><label>last activity</label><div class="cmeta">` +
      (d.last ? `${esc(stamp(d.last.ts))} — ${linkify(d.last.label)}`
        : (d.history && d.history.last_ts)
          ? `last ${esc(stamp(d.history.last_ts))} — ${linkify(d.history.last_label || "")} ` +
            `<span class="lbl2">(durable record; not in the current journal window)</span>`
          : "none since the watch hub started") +
      `</div></div>`;
    // ── 9 FIRES: label + a detail second line (insp-02: rc · duration · log/file · bytes)
    if (d.recent && d.recent.length) {
      html += `<div class="wfield"><label>recent fires here (${d.recent.length}) — click one for its chain of custody</label>` +
        `<div class="wfires">` +
        d.recent.map((ev) => `<div class="tick" data-ev="${esc(ev.id)}">
          <span class="dot" style="background:${lineColor(ev.line)}"></span>
          <span class="t">${esc(stamp(ev.ts))}</span>
          <span class="lbl" title="${esc(ev.label)}">${linkify(ev.label)}${fireDetail(ev)}</span></div>`).join("") +
        `</div></div>`;
    }
    box.innerHTML = html;
    wireClose(box);
    wireLinks(box);
    wireHelperSwitch(box, own, nid);
    if (focusSwitch) box.querySelector(".whelper-switch")?.focus({ preventScroll: true });
    box.querySelectorAll(".tick[data-ev]").forEach((el) =>
      el.addEventListener("click", () => openCustody({ id: el.dataset.ev })));
    box.querySelectorAll(".tick[data-tkt]").forEach((el) =>
      el.addEventListener("click", () => openTicket(nid, el.dataset.tkt)));
    box.querySelectorAll(".tick[data-nid]").forEach((el) =>
      el.addEventListener("click", () => { pulse(el.dataset.nid); selectNode(el.dataset.nid); }));
    // a path inside a fire row must not ALSO open that row's custody view
    box.querySelectorAll(".pathlink[data-path]").forEach((el) =>
      el.addEventListener("click", (e) => { e.stopPropagation(); openLogFor(nid, el.dataset.path); }));
    box.querySelectorAll(".pathlink[data-doc]").forEach((el) =>
      el.addEventListener("click", () => openDoc({
        base: `${WATCH_API}/node/${encodeURIComponent(nid)}/doc?which=${encodeURIComponent(el.dataset.doc)}`,
        kind: "doc", title: `${el.dataset.doc} — ${nid}`, nid })));
    loadVerdictHistory(box, nid, own.signal);
  }

  // ── 2b verdict history (board memory, 2026-09-14) ──
  // Reads standing_history through /api/watch/node/<id>/history, plus the summary — the only
  // place went_bad_together is computed. data-verdict carries FOUR outcomes, never folded:
  //   history      stats present
  //   no-change    journal exists, this node never changed in the window. NOT "healthy":
  //                the journal records changes only, so silence is not a health claim
  //   no-journal   no journal on disk — CANNOT-TELL
  //   unavailable  the request failed — CANNOT-TELL, never rendered as zeros
  // bad_intervals tuples: [start,end,secs] closed · [start,null,secs] still bad ·
  // [start,null,null] cut by a board restart (the module refuses to call it bad or recovered).
  const HIST_DAYS = 30;
  const HIST_COLOR = { bad: "#ff5552", blocked: "#2dd4bf", warn: "#e3b341", ok: "#3fb950", idle: "#7a3a44", held: "#3a4252", ext: "#46546b" };
  const HIST_ORDER = ["bad", "blocked", "warn", "ok", "idle", "held", "ext"];
  const fmtDur = (s) => {
    s = Math.max(0, Math.round(Number(s) || 0));
    const two = (a, ua, b, ub) => a + ua + (b ? " " + b + ub : "");
    if (s < 60) return s + "s";
    if (s < 3600) return two(Math.floor(s / 60), "m", s % 60, "s");
    if (s < 86400) return two(Math.floor(s / 3600), "h", Math.floor((s % 3600) / 60), "m");
    return two(Math.floor(s / 86400), "d", Math.floor((s % 86400) / 3600), "h");
  };
  // compact UTC stamp for the narrow history tables. Keeps the DATE whenever it is not today —
  // stamp()'s rule, a time-only durable record reads as this morning — and drops only the year
  // and seconds. The full value goes in the cell's title.
  const histStamp = (ts) => {
    const s = String(ts || "");
    if (!s) return "";
    return s.slice(0, 10) === new Date().toISOString().slice(0, 10) ? s.slice(11, 19) : `${s.slice(5, 10)} ${s.slice(11, 16)}`;
  };
  async function loadVerdictHistory(box, nid, signal) {
    const slot = box.querySelector(".whist");
    if (!slot) return;
    const settle = (u) => panelJson(u, signal).then((value) => ({ status: "fulfilled", value }),
      (reason) => ({ status: "rejected", reason }));
    const summaryP = settle(`${WATCH_API}/history/summary?days=${HIST_DAYS}&top=100`);
    const hr = await settle(`${WATCH_API}/node/${encodeURIComponent(nid)}/history?days=${HIST_DAYS}`);
    // the panel was re-rendered (another node, a ticket) while this was in flight
    if (!slot.isConnected || slot.dataset.nid !== nid) return;
    const label = `<label>verdict history — ${HIST_DAYS} d</label>`;
    const set = (verdict, body) => { slot.dataset.verdict = verdict; slot.innerHTML = label + body; };
    if (hr.status !== "fulfilled" || !hr.value || typeof hr.value !== "object") {
      set("unavailable", `<div class="cmeta">CANNOT-TELL — history unavailable` +
        `${hr.reason ? ": " + esc(hr.reason.message) : ""}</div><button type="button" class="wretry">retry</button>`);
      slot.querySelector(".wretry").addEventListener("click", () => {
        slot.dataset.verdict = "loading";
        slot.innerHTML = label + `<div class="cmeta">loading…</div>`;
        loadVerdictHistory(box, nid, signal);
      });
      return;
    }
    const h = hr.value;
    if (!h.history_begins)
      return set("no-journal", `<div class="cmeta">CANNOT-TELL — no verdict journal on disk yet ` +
        `<span class="mono">data/watch/standing-history.jsonl</span></div>`);
    const win = h.covers_window ? "" :
      `<div class="cmeta whist-window">journal begins ${esc(stamp(h.history_begins))} — shorter than ${HIST_DAYS} d; ` +
      `nothing before that is known</div>`;
    const boots = Number(h.boots) || 0;
    if (!h.stats)
      return set("no-change", win + `<div class="cmeta">no verdict change recorded for this node since the journal ` +
        `began — the journal records changes only, so this is not a claim about its state (the live badge above is)</div>`);

    const st = h.stats;
    const t = Number(st.transitions) || 0;
    let body = win + `<div class="whist-counts">${t} change${t !== 1 ? "s" : ""} · ${esc(st.into_bad ?? 0)} into bad · ` +
      `${esc(st.recovered ?? 0)} recovered` +
      (boots ? ` <span class="lbl2">· ${boots} board restart${boots !== 1 ? "s" : ""} in window</span>` : "") + `</div>`;

    // time in state — exact proportions, unaccounted (restart gaps) as its own hatched segment
    const rank = (k) => (HIST_ORDER.indexOf(k) < 0 ? 50 : HIST_ORDER.indexOf(k));
    const parts = Object.entries(st.time_in_state_s || {}).filter(([, v]) => Number(v) > 0)
      .sort((a, b) => rank(a[0]) - rank(b[0]));
    if (Number(st.unaccounted_s) > 0) parts.push(["unaccounted", Number(st.unaccounted_s)]);
    const total = parts.reduce((a, [, v]) => a + Number(v), 0);
    if (total > 0) {
      const sw = (k) => k === "unaccounted" ? `class="u"` : `style="background:${HIST_COLOR[k] || "#8b97a8"}"`;
      body += `<div class="whist-bar">` + parts.map(([k, v]) =>
        `<div class="whist-seg" data-state="${esc(k)}" title="${esc(k)} ${esc(fmtDur(v))}" ` +
        `style="width:${(100 * v / total).toFixed(3)}%;${k === "unaccounted" ? "" : "background:" + (HIST_COLOR[k] || "#8b97a8")}"></div>`).join("") +
        `</div><div class="whist-legend">` + parts.map(([k, v]) =>
          `<span><i ${sw(k)}></i>${esc(k)} ${esc(fmtDur(v))}</span>`).join("") + `</div>`;
      if (Number(st.unaccounted_s) > 0)
        body += `<div class="cmeta">unaccounted = from a node's last recorded change to a board restart — the journal ` +
          `has no shutdown row, so it cannot tell what held in that span</div>`;
    }

    // bad intervals, newest first
    const ivs = Array.isArray(st.bad_intervals) ? st.bad_intervals : [];
    const shown = ivs.slice(-10).reverse();
    body += `<div class="cmeta whist-sub">bad intervals (${ivs.length}${ivs.length > 10 ? ", newest 10" : ""})</div>`;
    body += shown.length ? `<table class="members">` + shown.map(([s0, e0, secs]) => {
      const kind = e0 != null ? "closed" : secs != null ? "open" : "cut";
      const end = kind === "closed" ? `→ <span title="${esc(e0)}">${esc(histStamp(e0))}</span>`
        : kind === "open" ? `<b class="whist-open">still bad</b>`
        : `<span class="lbl2">cut by board restart — outcome unaccounted</span>`;
      const dur = secs != null ? fmtDur(secs) + (kind === "open" ? " so far" : "") : "—";
      return `<tr class="whist-int" data-kind="${kind}"><td title="${esc(s0)}">${esc(histStamp(s0))}</td>` +
        `<td>${end}</td><td>${esc(dur)}</td></tr>`;
    }).join("") + `</table>` : `<div class="cmeta">did not go bad in the covered span</div>`;

    body += `<div class="whist-together"><div class="cmeta whist-sub">went bad together: loading…</div></div>`;

    // the recorded changes themselves
    const rows = Array.isArray(h.rows) ? h.rows : [];
    if (rows.length)
      body += `<div class="cmeta whist-sub">recent changes (${Math.min(8, rows.length)} of ${rows.length})</div>` +
        `<table class="members">` + rows.slice(-8).reverse().map((r) =>
          `<tr class="whist-chg"><td title="${esc(r.ts)}">${esc(histStamp(r.ts))}</td>` +
          `<td>${esc(r.from ?? "?")} → <b class="whist-to-${esc(r.to)}">${esc(r.to ?? "?")}</b></td></tr>` +
          (r.why ? `<tr class="whist-why"><td colspan="2">${esc(r.why || "")}</td></tr>` : "")).join("") + `</table>`;

    set("history", body);
    const sr = await summaryP;
    const tg = slot.querySelector(".whist-together");
    if (!tg || !tg.isConnected) return;
    let out;
    // went bad together — pairs from the summary that name this node
    if (sr.status !== "fulfilled" || !sr.value) {
      out = `<div class="cmeta whist-sub">went bad together: unavailable${sr.reason ? " (" + esc(sr.reason.message) + ")" : ""}</div>`;
    } else {
      const all = Array.isArray(sr.value.went_bad_together) ? sr.value.went_bad_together : [];
      const mine = all.filter((x) => x && Array.isArray(x.pair) && x.pair.includes(nid));
      const capped = all.length >= 100 ? " · top 100 pairs only" : "";
      out = mine.length
        ? `<div class="cmeta whist-sub">went bad together — ≥2 into-bad within 5 min${capped} · click to jump</div>` +
          mine.map((x) => {
            const other = x.pair[0] === nid ? x.pair[1] : x.pair[0];
            return `<div class="tick whist-pair" data-nid="${esc(other)}" title="${esc(other)}">` +
              `<span class="t">×${esc(x.count)}</span><span class="lbl">${esc(other)}</span></div>`;
          }).join("")
        : `<div class="cmeta whist-sub">went bad together: none — needs ≥2 into-bad events within 5 min of another node${capped}</div>`;
    }

    tg.innerHTML = out;
    tg.querySelectorAll(".whist-pair").forEach((el) => el.addEventListener("click", () => {
      const o = nodeObj(el.dataset.nid);
      if (o) centerOn(o); else selectNode(el.dataset.nid);
    }));
  }

  // ── inspector helpers (step 7) ──
  const fmtBytes = (b) => { b = Number(b); return !isFinite(b) ? "" : b < 1024 ? `${b} B`
    : b < 1048576 ? `${(b / 1024).toFixed(1)} KB` : `${(b / 1048576).toFixed(1)} MB`; };
  // server stamps may be ISO strings or epoch seconds/ms — normalise to ISO for stamp()
  const isoOf = (v) => typeof v === "number"
    ? new Date(v > 1e12 ? v : v * 1000).toISOString() : String(v ?? "");
  // second line under a fire row — built from the compact detail the server attaches
  // (rc, dur_s, name/script, log/file, bytes, heartbeat, status_code, rowid, tenant,
  // proof, lines[]). Only the three spec glyphs exist on this panel; everything else is words.
  function fireDetail(ev) {
    const dt = ev.detail;
    if (!dt || typeof dt !== "object") return "";
    const parts = [];
    if (dt.rc != null) parts.push(`rc=${esc(dt.rc)}`);
    if (dt.dur_s != null) parts.push(`${esc(dt.dur_s)}s`);
    if (dt.status_code != null) parts.push(`http ${esc(dt.status_code)}`);
    if (dt.name) parts.push(esc(dt.name)); else if (dt.script) parts.push(esc(dt.script));
    const target = dt.log || dt.file;
    if (target)
      parts.push(`→ <span class="pathlink" data-path="${esc(target)}">${esc(target)}</span>` +
        (dt.bytes != null ? ` (${dt.log ? "+" : ""}${esc(dt.bytes)} B)` : ""));
    if (dt.heartbeat) parts.push(`hb ${esc(dt.heartbeat)}`);
    if (dt.tenant) parts.push(`tenant ${esc(dt.tenant)}`);
    if (dt.rowid != null) parts.push(`row ${esc(dt.rowid)}`);
    if (dt.proof) parts.push(`proof: ${esc(dt.proof)}`);
    if (Array.isArray(ev.hops) && ev.hops.length > 1) parts.push(`${ev.hops.length} hops`);
    let out = parts.length ? `<span class="lbl2 mono">${parts.join(" · ")}</span>` : "";
    if (Array.isArray(dt.lines))
      out += dt.lines.slice(0, 3).map((l) => `<span class="lbl2 mono fline">${esc(l)}</span>`).join("");
    return out;
  }
  // generic renderer for node fields the panel has no bespoke section for:
  // array of objects -> .members table (union of keys as the header) · array of scalars
  // -> one row each · plain object -> key/value rows · string -> as-is · other -> JSON
  function genericField(v) {
    const cell = (x) => esc(x == null ? "" : typeof x === "object" ? JSON.stringify(x) : x);
    if (Array.isArray(v)) {
      if (v.every((x) => x && typeof x === "object" && !Array.isArray(x))) {
        const cols = [...new Set(v.flatMap((x) => Object.keys(x)))];
        return `<table class="members"><tr>${cols.map((c) => `<td class="lbl2">${esc(c)}</td>`).join("")}</tr>` +
          v.map((x) => `<tr>${cols.map((c) => `<td>${cell(x[c])}</td>`).join("")}</tr>`).join("") + `</table>`;
      }
      return `<table class="members">${v.map((x) => `<tr><td>${cell(x)}</td></tr>`).join("")}</table>`;
    }
    if (v && typeof v === "object")
      return `<table class="members">${Object.entries(v).map(([k, x]) =>
        `<tr><td class="lbl2">${esc(k)}</td><td>${cell(x)}</td></tr>`).join("")}</table>`;
    return `<div class="mono">${typeof v === "string" ? esc(v) : esc(JSON.stringify(v))}</div>`;
  }

  // ════════════════════════════════════════ Document pane (drawer tab "📄 Document")
  // Read-only viewer for what the inspector links to: a node's registry / overview /
  // learnings doc (markdown, /doc route) or one of its log sources (tail, /log route).
  // State is W.doc ONLY — never browser storage; the drawer height it restores is the
  // one pre-existing persisted preference, reached through W.openDrawer (the toggle's
  // own path). Every byte from the server passes esc() (via linkify) before innerHTML.
  const docEls = () => ({ head: $("#drawer-doc-head"), pane: $("#drawer-doc"),
                          tab: $(".dtab.wtab"), drawer: $("#drawer") });
  function showDocPane(on) {
    const { head, pane, tab, drawer } = docEls();
    if (!head || !pane || !drawer) return;
    drawer.classList.toggle("doc-open", on);
    head.hidden = !on; pane.hidden = !on;
    if (tab) tab.classList.toggle("active", on);
  }
  function closeDoc() {
    const { drawer } = docEls();
    if (!drawer || !drawer.classList.contains("doc-open")) return;
    showDocPane(false);
    // hand the drawer tabs back to app.js exactly as it left them (Run log active)
    const lg = document.querySelector('.dtab[data-tab="log"]');
    if (lg) lg.click();
  }
  const docClose = () => `<span class="dclose" title="close the document">✕</span>`;
  function docUrl(o) {
    if (o.kind !== "log") return o.base;
    const sep = o.base.includes("?") ? "&" : "?";
    return `${o.base}${sep}n=${o.n}${o.src != null ? `&src=${encodeURIComponent(o.src)}` : ""}`;
  }
  async function openDoc(o) {
    W.doc = { base: o.base, kind: o.kind || "doc", title: o.title || "", n: o.n || 200,
              src: o.src ?? null, path: o.path || null, nid: o.nid || null };
    if (W.openDrawer) W.openDrawer();              // un-collapse + restore the saved height
    showDocPane(true);
    const { head, pane } = docEls();
    if (!head || !pane) return;
    head.innerHTML = `<span class="dtitle">📄 ${esc(W.doc.title)}</span><span class="dmeta">loading…</span>${docClose()}`;
    pane.textContent = ""; pane.classList.remove("md");
    wireDocHead(head);
    const mine = W.doc;
    let r, j = {};
    try {
      r = await fetch(docUrl(mine));
      try { j = await r.json(); } catch (e) { j = {}; }
    } catch (err) { head.querySelector(".dmeta").textContent = `unavailable: ${err.message}`; return; }
    if (W.doc !== mine) return;                    // a newer openDoc superseded this fetch
    if (!r.ok) {
      const dm = head.querySelector(".dmeta");
      dm.textContent = `${r.status} — ${(j && j.detail) || r.statusText || "error"}` +
        (r.status === 404 ? " (route not live on this board yet)" : "");
      return;
    }
    if (mine.kind === "log") renderLogDoc(j); else renderMdDoc(j);
  }
  // a path clicked in the inspector -> the /log route indexes this node's sources
  // server-side (src=<i>), so resolve the path to its index first; an unknown path
  // still opens the pane, showing which sources ARE available for the node
  async function openLogFor(nid, path) {
    const base = `${WATCH_API}/node/${encodeURIComponent(nid)}/log`;
    let src = null;
    try {
      const r = await fetch(`${base}?n=1`);
      if (r.ok) {
        const j = await r.json();
        const srcs = Array.isArray(j.sources) ? j.sources : [];
        const k = srcs.findIndex((s) => s && s.path === path);
        if (k >= 0) src = srcs[k].i ?? k;
      }
    } catch (e) { /* the openDoc below reports the failure in the pane header */ }
    openDoc({ base, kind: "log", title: path, nid, path, src });
  }
  const shortPath = (p) => { const s = String(p || ""); return s.length > 48 ? "…" + s.slice(-46) : s; };
  function wireDocHead(head) {
    const x = head.querySelector(".dclose");
    if (x) x.addEventListener("click", closeDoc);
    const more = head.querySelector(".dmore");
    if (more) more.addEventListener("click", () => { if (W.doc) { W.doc.n *= 2; openDoc(W.doc); } });
    head.querySelectorAll(".dsrc").forEach((el) => el.addEventListener("click", () => {
      if (!W.doc) return;
      W.doc.src = el.dataset.src; W.doc.n = 200; W.doc.path = null; W.doc.title = el.title || W.doc.title;
      openDoc(W.doc);
    }));
  }
  function renderLogDoc(j) {
    const { head, pane } = docEls();
    const srcs = Array.isArray(j.sources) ? j.sources : [];
    const idx = (s, k) => s.i ?? k;
    const sel = srcs.find((s, k) => idx(s, k) === j.selected) || null;
    const lines = Array.isArray(j.lines) ? j.lines : [];
    const chips = srcs.map((s, k) => `<span class="dsrc${idx(s, k) === j.selected ? " on" : ""}" data-src="${esc(idx(s, k))}" title="${esc(s.path)}">${esc(s.kind || "log")} ${esc(shortPath(s.path))}</span>`).join(" ");
    const note = (W.doc.path && sel && sel.path !== W.doc.path)
      ? `<span class="lbl2">${esc(W.doc.path)} is not one of this node's log sources — showing ${esc(sel.path)}</span>` : "";
    head.innerHTML = `<span class="dtitle">📄 ${esc(sel ? sel.path : W.doc.title)}</span>` +
      `<span class="dmeta">${sel && sel.size != null ? esc(fmtBytes(sel.size)) + " · " : ""}` +
      `${sel && sel.mtime ? esc(stamp(isoOf(sel.mtime))) + " · " : ""}${lines.length} lines` +
      `${j.truncated ? " (truncated)" : ""}${j.redacted_n ? ` · ${esc(j.redacted_n)} redacted` : ""}</span>` +
      note + `<span class="dmore" title="fetch twice as many lines">↑ more</span>${docClose()}` +
      // the node's other sources: ONE scrolling row under the title line (18 chips wrapped
      // into four rows on cron:hub:comms and left no room for the log itself)
      (chips ? `<span class="dsrcs">${chips}</span>` : "");
    // ISO prefixes get the date-aware stamp() — a log line from last week must not read as today
    pane.innerHTML = lines.map((l) => {
      const m = /^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})(?:[.,]\d+)?(?:Z|[+-]\d\d:?\d\d)?\s?/.exec(l);
      return m ? `<span class="t">${esc(stamp(m[1]))}</span> ${linkify(l.slice(m[0].length))}` : linkify(l);
    }).join("\n");
    wireDocHead(head);
  }
  function renderMdDoc(j) {
    const { head, pane } = docEls();
    const meta = [j.path, j.size != null ? fmtBytes(j.size) : "", j.mtime ? stamp(isoOf(j.mtime)) : "",
      j.verdict ? `verdict ${j.verdict}` : "", j.findings_n != null ? `${j.findings_n} findings` : "",
      j.truncated ? "truncated" : ""].filter(Boolean).join(" · ");
    head.innerHTML = `<span class="dtitle">📄 ${esc(W.doc.title)}</span><span class="dmeta">${esc(meta)}</span>${docClose()}`;
    let text = j.text;
    if ((text == null || text === "") && Array.isArray(j.entries) && j.entries.length)
      text = j.entries.map((e) => "- " + (typeof e === "string" ? e : (e.text || e.title || e.label || JSON.stringify(e)))).join("\n");
    pane.classList.add("md");
    pane.innerHTML = text ? renderMd(text)
      : `<span class="lbl2">${j.which === "learnings" ? "(no learnings entries recorded for this node)" : "(empty)"}</span>`;
    wireDocHead(head);
  }
  // ~20-line markdown: # / ## / ### headings, "- " bullets, | tables -> table.members,
  // `code` and **bold** inline; everything escapes through linkify() (= esc + URL anchors)
  const mdInline = (s) => linkify(s)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>");

  // board logic
  // board logic
  // unbroken source line, often 1-3 KB, with structure carried only by internal markers:
  // a leading "**DATE — title.**" header, ALL-CAPS "LABEL:" / "**LABEL —…**" section marks,
  // and "(1) (2) (3)" / "(a) (b) (c)" enumerations. Below LONG_BULLET_CHARS that reads fine
  // as one item (registry/overview bullets mostly stay under it — verified, no regression);
  // above it, split ONLY at those real markers into an entry header + paragraphs. This is a
  // LAYOUT change only: every chunk still goes through mdInline() (escape-first, via
  // linkify()) exactly like the plain-bullet path below, so nothing new can reach innerHTML
  // unescaped — we are inserting break POSITIONS in the raw text, never new characters that
  // survive into the DOM. Does not touch the SKILL.md source.
  const LONG_BULLET_CHARS = 240;
  const BRK = "\u0001";                       // never appears in source markdown
  // "**GOTCHA (cost one restart):**" / "**HEALTH — swap headroom LEADS…:**" style — a bold
  // span whose visible text SHOUTS (starts with 3+ consecutive caps): these are the host's
  // own emphasis-as-section-label convention throughout the learnings log.
  const BOLD_LABEL_RE = /\*\*([A-Z]{3,}[^*]{0,90}?)\*\*/g;
  // "STILL OPEN: `svc:host-mesh`" style — a plain (unbolded) multi-char ALL-CAPS label
  // immediately followed by ": " — length-gated so short acronyms ("URL:", "TTS:") embedded
  // mid-sentence don't fragment a normal clause.
  const PLAIN_LABEL_RE = /\b([A-Z]{2,}(?:[ -][A-Z0-9]{2,}){0,5}):(?=\s)/g;
  // "(1) …" / "(a) …" enumeration markers, whitespace-delimited on both sides.
  const NUM_MARK_RE = /\s(\(\d{1,2}\)|\([a-z]\))(?=\s)/g;
  function markBreaks(text) {
    text = text.replace(BOLD_LABEL_RE, (m, _inner, off) => (off === 0 ? m : BRK + m));
    text = text.replace(PLAIN_LABEL_RE, (m, label, off) => (off === 0 || label.length < 5 ? m : BRK + m));
    text = text.replace(NUM_MARK_RE, (m, _mark, off) => (off === 0 ? m : BRK + m));
    return text;
  }
  // the entry always opens "- **<date> — <title>.**…" (SKILL.md _ENTRY_SPLIT convention) —
  // pull that first bold span out as a standalone header rather than leaving it fused into
  // running prose.
  function splitLongBullet(content) {
    const hm = /^\*\*([^*]+?)\*\*/.exec(content);
    const header = hm ? hm[1] : null;
    const rest = hm ? content.slice(hm[0].length) : content;
    const paragraphs = markBreaks(rest).split(BRK).map((s) => s.trim()).filter(Boolean);
    return { header, paragraphs };
  }
  function renderMd(text) {
    const out = []; let table = null;
    const flush = () => { if (table) { out.push(`<table class="members">${table.join("")}</table>`); table = null; } };
    for (const raw of String(text).split("\n")) {
      const line = raw.replace(/\r$/, "");
      if (/^\s*\|.*\|\s*$/.test(line)) {
        if (/^\s*\|[\s:|-]+\|\s*$/.test(line)) continue;        // header separator row
        const cells = line.trim().slice(1, -1).split("|").map((c) => `<td>${mdInline(c.trim())}</td>`);
        (table = table || []).push(`<tr>${cells.join("")}</tr>`);
        continue;
      }
      flush();
      let m;
      if ((m = /^(#{1,3})\s+(.*)$/.exec(line))) out.push(`<span class="mdh mdh${m[1].length}">${mdInline(m[2])}</span>`);
      else if ((m = /^\s*[-*]\s+(.*)$/.exec(line))) {
        const content = m[1];
        if (content.length < LONG_BULLET_CHARS) { out.push(`<span class="mdli">• ${mdInline(content)}</span>`); continue; }
        const { header, paragraphs } = splitLongBullet(content);
        let html = `<div class="mdli mdli-long">`;
        if (header) {
          html += `<div class="mdli-head">• ${mdInline(header)}</div>` +
            paragraphs.map((p) => `<p class="mdli-p">${mdInline(p)}</p>`).join("");
        } else if (paragraphs.length) {
          html += `<p class="mdli-p">• ${mdInline(paragraphs[0])}</p>` +
            paragraphs.slice(1).map((p) => `<p class="mdli-p">${mdInline(p)}</p>`).join("");
        }
        out.push(html + `</div>`);
      }
      else out.push(mdInline(line));
    }
    flush();
    return out.join("\n");
  }
  // the drawer's "📄 Document" tab: toggles the pane; with nothing opened yet it says so.
  // app.js's own .dtab handler also runs on this click (hides its Run panes) — harmless
  // in Watch mode, and closeDoc() hands the tabs back by clicking "Run log".
  const wtab = $(".dtab.wtab");
  if (wtab) wtab.addEventListener("click", () => {
    const { drawer, head, pane } = docEls();
    if (!drawer) return;
    if (drawer.classList.contains("doc-open")) { closeDoc(); return; }
    if (W.doc) { openDoc(W.doc); return; }
    if (W.openDrawer) W.openDrawer();
    showDocPane(true);
    head.innerHTML = `<span class="dtitle">📄 Document</span><span class="dmeta">nothing open — click a path, 📋 inspection, 📘 overview or 🧠 learnings in a node's panel</span>${docClose()}`;
    pane.textContent = "";
    wireDocHead(head);
  });

  // priority → dot color (matches the ticket severity language)
  function PRIO_COLOR(p) {
    return ({ urgent: "#ef4444", critical: "#ef4444", high: "#f59e0b",
              ticket: "#3b82f6", low: "#64748b" })[String(p || "").toLowerCase()] || "#3b82f6";
  }

  // ════════════════════════════════════════ inspector — single ticket detail
  function openTicket(nid, tid) {
    const t = (W.curTickets || {})[tid];
    const box = $("#watch-inspector");
    panelTake();
    showInsp(true);
    let html = inspClose() + `<div class="wback">← back to node info (${esc(nid)})</div>`;
    if (!t) { box.innerHTML = html + `<div class="cmeta">ticket ${esc(tid)} no longer open.</div>`;
      wireClose(box); const b = box.querySelector(".wback");
      if (b) b.addEventListener("click", () => showNodeInfo(nid)); return; }
    html += `<h3>🎫 ${esc(t.id)}</h3>
      <div class="tid">${esc(t.client)} · ${esc(t.type || "ticket")} · ${esc(t.status)}</div>
      <div class="badges">
        <span class="badge" style="color:${PRIO_COLOR(t.priority)};border-color:${PRIO_COLOR(t.priority)}">${esc(String(t.priority).toUpperCase())}</span>
        <span class="badge">read-only</span>
      </div>
      <div class="desc">${esc(t.title)}</div>`;
    if (t.body)
      html += `<div class="wfield"><label>detail</label><div class="cmeta">${esc(t.body)}</div></div>`;
    const meta = [
      t.assignee ? `assignee: ${t.assignee}` : "",
      t.opened_by ? `opened by: ${t.opened_by}` : "",
      t.opened_at ? `opened: ${t.opened_at}` : "",
      t.event_count ? `${t.event_count} audit event(s)` : "",
    ].filter(Boolean).join(" · ");
    if (meta)
      html += `<div class="wfield"><label>meta</label><div class="cmeta mono">${esc(meta)}</div></div>`;
    if (t.last_event)
      html += `<div class="wfield"><label>last audit event</label><div class="cmeta mono">${esc(typeof t.last_event === "string" ? t.last_event : JSON.stringify(t.last_event))}</div></div>`;
    box.innerHTML = html;
    wireClose(box);
    const b = box.querySelector(".wback");
    if (b) b.addEventListener("click", () => showNodeInfo(nid));
  }

  // ════════════════════════════════════════ inspector — chain of custody
  async function openCustody(ev) {
    document.querySelectorAll("#watch-ticker .tick.sel").forEach((x) => x.classList.remove("sel"));
    const row = document.querySelector(`#watch-ticker .tick[data-id="${CSS.escape(ev.id)}"]`);
    if (row) row.classList.add("sel");
    const box = $("#watch-inspector");
    const own = panelTake();
    showInsp(true);
    box.innerHTML = inspClose() + `<div class="cmeta">resolving chain of custody…</div>`;
    wireClose(box);
    try {
      const c = await panelJson(`${WATCH_API}/custody/${encodeURIComponent(ev.id)}`, own.signal);
      if (!own.live()) return;
      const e = c.event;
      (e.hops || [e.node]).forEach(pulse);
      let html = inspClose() + (W.sel ? `<div class="wback">← back to node info (${esc(W.sel)})</div>` : "");
      html += `<h3>⛓ Chain of custody</h3>
        <div class="cmeta">${linkify(e.label)}<br>
        <b>when:</b> ${esc(e.ts)} · <b>kind:</b> ${esc(e.kind)} · <b>id:</b> ${esc(e.id)}</div>`;
      for (const s of c.steps) {
        const cls = s.verified === true ? "ok" : s.verified === false ? "pending" : "";
        html += `<div class="cstep ${cls}">
          <div class="what">${esc(s.what)}</div>
          <div class="who">by ${esc(s.who)}</div>
          <div class="where">→ ${esc(s.where)}</div>
          ${s.receipt ? `<div class="receipt">${esc(s.receipt)}</div>` : ""}
        </div>`;
      }
      box.innerHTML = html;
      wireClose(box);
      wireLinks(box);
      const back = box.querySelector(".wback");
      if (back) back.addEventListener("click", () => showNodeInfo(W.sel));
    } catch (err) {
      if (!own.live()) return;
      box.innerHTML = inspClose() + `<div class="cmeta wpanel-error">custody unavailable: ${esc(err.message)}</div>` +
        `<button type="button" class="wretry">retry</button>`;
      wireClose(box);
      box.querySelector(".wretry").addEventListener("click", () => openCustody(ev));
    }
  }

  // ════════════════════════════════════════ live events (SSE journal tail)
  // RECONNECT (2026-08-26) ──────────────────────────────────────────────────────
  // onerror used to only paint the banner red. EventSource auto-retries a transient
  // drop, but when the SERVER goes away the stream ends CLOSED — and a CLOSED
  // EventSource never retries. `W.es` stayed truthy, so connectSSE()'s `if (W.es)
  // return` guard made the freeze permanent: the board sat static until someone
  // manually refreshed. jamflow-keeper restarts the board on a */2 cron whenever it
  // is down, so EVERY board restart silently froze every open tab.
  // The stale banner already claimed "reconnecting…" and the URL already carried
  // ?backlog=80 with W.seen id-dedupe "backlog replay on reconnect" — the replay
  // path was built for this and the reconnect that feeds it was never wired up.
  // A UI that says it is reconnecting must actually reconnect.
  function scheduleReconnect() {
    if (W.reconnectT) return;                    // one timer only
    W.reconnectDelay = Math.min((W.reconnectDelay || 1000) * 2, 30000);
    W.reconnectT = setTimeout(() => {
      W.reconnectT = null;
      if (!inWatch()) return;                    // tab left the watch view — don't resurrect
      connectSSE();
    }, W.reconnectDelay);
  }

  // The named status event carries the measured LIVE and DOWN totals; a field that was not
  // measured is absent, so its dash stays.
  function applyStatusEvent(data) {
    let ev = data;
    if (typeof data === "string") {
      try { ev = JSON.parse(data); } catch (e) { return; }
    }
    if (!ev || typeof ev !== "object") return;
    const live = $("#wc-live"), down = $("#wc-down");
    if (live && ev.live !== undefined && ev.live !== null) live.textContent = String(ev.live);
    if (down && ev.down !== undefined && ev.down !== null) down.textContent = String(ev.down);
  }

  function connectSSE() {
    if (W.es) return;
    W.es = new EventSource(`${WATCH_API}/events?backlog=` + (W.cameFor ? 300 : 80));
    W.es.onopen = () => {
      $("#watch-conn").classList.add("on");
      W.sseConnected = true;                     // M2: mark connected
      W.reconnectDelay = 1000;                   // reset backoff on a real connect
      updateStaleBanner();
    };
    W.es.onerror = () => {
      $("#watch-conn").classList.remove("on");
      W.sseConnected = false;                    // M2: mark disconnected → red banner
      updateStaleBanner();
      // Only tear down when the browser has actually given up. While readyState is
      // CONNECTING the native retry is still working and must not be interrupted.
      if (!W.es || W.es.readyState === 2 /* CLOSED */) {
        if (W.es) { try { W.es.close(); } catch (e) {} }
        W.es = null;
        scheduleReconnect();
      }
    };
    W.es.onmessage = (m) => {
      let ev; try { ev = JSON.parse(m.data); } catch (e) { return; }
      W.lastSseAt = Date.now();                  // M2: timestamp every received event
      onEvent(ev);
    };
    W.es.addEventListener("status", (m) => {
      W.lastSseAt = Date.now();
      applyStatusEvent(m.data);
    });
  }

  // Events are QUEUED here and rendered once per animation frame (boardFrame).
  // Rendering per-event forced 2+ synchronous layouts each (scrollHeight reads
  // after appendChild) — at burst rates of ~300 ev/min that froze the tab
  // whenever the drawer was open. The queue turns a burst into ONE batched
  // DOM append + ONE scroll per pane per frame.
  //
  // LIVE OR HISTORY (2026-12-24). The page used to compare the event's own time with THIS computer's
  // clock and to animate only what was "younger than 90 s". Two false answers came out of that: a
  // computer whose clock is a minute or two off animated nothing at all while the feed ran on (measured:
  // 3 of 281), and an event the server reported late because it is loaded stayed dark although it had
  // only just arrived. Now: every event id carries the moment the SERVER wrote it (we-<ms>-<n>), the
  // server's own clock comes from the Date header of its answers, and an event is live when it was
  // written less than LIVE_MS ago. Its real age never decides about the glow; it stands in the text.
  const LIVE_MS = 45000, LATE_MS = 90000;
  W.clockOff = null; W.clockHdr = false;       // ms this computer's clock runs ahead of the server's
  function noteServerClock(resp) {
    const d = Date.parse((resp && resp.headers.get("date")) || "");
    if (Number.isFinite(d)) { W.clockOff = Date.now() - (d + 500); W.clockHdr = true; }   // header = whole seconds
  }
  const serverNow = () => Date.now() - (W.clockOff || 0);
  function isLive(ev) {
    if (serverNow() - ev._em > LIVE_MS) return false;      // replayed history after a (re)connect
    // the server marks remote runs it is only catching up on: old history, not a run that just happened
    if (ev.kind === "ext" && !(ev.detail && ev.detail.live_pickup) && ev._late > LATE_MS) return false;
    return true;
  }
  // real age of a late event, for the feed text ("" when it was reported promptly)
  function lateText(ev) {
    const s = Math.round((ev._late || 0) / 1000);
    if (s * 1000 < LATE_MS) return "";
    return s < 5400 ? `${Math.round(s / 60)} min` : `${Math.round(s / 3600)} h`;
  }
  const lateTag = (ev) => { const t = lateText(ev);
    return t ? ` <span class="evlate" title="this happened ${t} before the server could report it">${t} late</span>` : ""; };
  // What this page really did since the last status poll, sent along with that poll (numbers only), so
  // the access log shows whether the board somebody is LOOKING AT glows: ev = live events that arrived,
  // gl = how many of them lit a card (counted when it is drawn), nc = no card, co = clock offset in seconds,
  // z = zoom, wf = longest wait between two pictures while something glowed (ms), sf = how many over 50 ms.
  W.tel = { ev: 0, gl: 0, nc: 0, wf: 0, sf: 0 };
  function glowReport() {
    const t = W.tel; W.tel = { ev: 0, gl: 0, nc: 0, wf: 0, sf: 0 };
    return `?ev=${t.ev}&gl=${t.gl}&nc=${t.nc}&co=${Math.round((W.clockOff || 0) / 1000)}&z=${(S.view.s || 0).toFixed(2)}&wf=${t.wf}&sf=${t.sf}&v=${UI_VERSION}`;
  }

  function onEvent(ev) {
    if (W.seen.has(ev.id)) return;            // backlog replay on reconnect
    W.seen.add(ev.id);
    if (W.seen.size > 3000) W.seen = new Set([...W.seen].slice(-1500));
    const em = /^we-(\d{13})-/.exec(ev.id || "");
    ev._ms = Date.parse(ev.ts || "") || serverNow();
    ev._em = em ? Number(em[1]) : ev._ms;      // when the server wrote it
    ev._late = Math.max(0, ev._em - ev._ms);   // how long before that it really happened
    if (!W.clockHdr) {                         // no Date header readable: the newest event is the best clock
      const off = Date.now() - ev._em;
      W.clockOff = W.clockOff === null ? off : Math.min(W.clockOff, off);
    }
    if (serverNow() - ev._ms < 90000) {       // replayed history must not inflate ev/min
      W.times.push(ev._ms + (W.clockOff || 0));
      if (W.times.length > 400) W.times = W.times.slice(-200);
    }
    (ev.hops || [ev.node]).forEach((nid) => { W.lastAt[nid] = { ts: ev.ts, label: ev.label }; });
    W.buf.push(ev);                           // ring buffer — rebuild source after collapse/hidden
    if (W.buf.length > 400) W.buf = W.buf.slice(-400);
    // Hidden tab: queue NOTHING. Browsers pause requestAnimationFrame for a hidden document, so
    // boardFrame (the only thing that drains W.evq) cannot run until the tab is shown again —
    // the old check inside it never fired, and the queue grew for as long as the tab
    // stayed in the background (~2,900 events/hour), then rendered the whole backlog in one
    // frame on return. W.buf above already holds what rebuildPanes() redraws. (2026-09-14)
    if (document.hidden) { W.needsRebuild = true; return; }
    W.evq.push(ev);
    needFrame();
  }

  // ═══════════════════════ THE PAGE RENEWS ITSELF (2026-12-25)
  // board logic
  // status answer carries the version the server has on disk (`ui_version`, read from the line below). When it
  // differs, and nobody has touched the page for RENEW_REST_MS, and nothing is being held (a card in the hand, a move
  // the server has not confirmed,
  // a pinned flow, a group, a text field, an open window), the page loads itself again and comes back at the
  // same place, zoom and open card. They travel in the address and are taken out of it at once: no browser
  // storage. One try per version, so a server that keeps saying "other version" can never make it go in circles.
  // RELEASING A CHANGE to any file under ui/ = raise this number. Without that, open pages stay as they are.
  const UI_VERSION = "2026-12-28.1";
  const RENEW_REST_MS = 10000;
  W.touched = performance.now(); W.renewT = null;
  (function comeBack() {
    const q = new URLSearchParams(location.search);
    if (!q.has("renew")) return;
    W.cameFor = q.get("renew");
    const at = (q.get("at") || "").split(",").map(Number);
    if (at.length === 3 && at.every(Number.isFinite) && at[2] >= 0.02 && at[2] <= 4) W.watchView = { x: at[0], y: at[1], s: at[2] };
    if (q.get("sel")) W.backSel = q.get("sel");
    history.replaceState(null, "", location.pathname + location.hash);
  })();
  { let px = null, py = null;                  // a mouse that lies still is not a touch
    const touch = (e) => { if (e.type === "pointermove") { if (e.screenX === px && e.screenY === py) return; px = e.screenX; py = e.screenY; }
      W.touched = performance.now(); };
    for (const t of ["pointermove", "pointerdown", "pointerup", "wheel", "keydown", "touchmove"]) window.addEventListener(t, touch, { passive: true, capture: true }); }
  function held() {                            // something open or in the hand that a reload would take away
    const a = document.activeElement, modal = document.getElementById("watch-parked-modal");
    return !!(wdrag || W.unsaved || (W.views && W.views.unsaved()) || W.pin || W.msel.size || (modal && !modal.hidden) ||
      (a && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName) && a.value) || $("#drawer").classList.contains("doc-open"));
  }
  function renewIfOld(v) {
    clearTimeout(W.renewT); W.renewT = null;
    if (!v || v === UI_VERSION || v === W.cameFor || !inWatch() || document.hidden || held()) return;   // the next status answer asks again
    const rest = RENEW_REST_MS - (performance.now() - W.touched);
    if (rest > 0) { W.renewT = setTimeout(() => renewIfOld(v), rest + 50); return; }
    const q = new URLSearchParams({ renew: v, at: [S.view.x.toFixed(1), S.view.y.toFixed(1), S.view.s.toFixed(4)].join(",") });
    if (W.sel && !$("#inspector").classList.contains("wempty")) q.set("sel", W.sel);
    if (W.views) q.set("view", W.views.cur);       // the same view again
    location.replace(`${location.pathname}?${q}${location.hash.startsWith("#node=") ? "#watch" : location.hash}`);
  }
  window.jfRenewCheck = () => refreshStatus();   // tests: ask for the status now instead of waiting for the 30 s poll

  // ═══════════════════════ ONE PLACE PER FRAME (2026-12-24)
  // board logic
  // test copy with a real burst (157 events, 75 cards in 2 s, zoom 0.23): no program step was long, the
  // graphics part was, up to 121 ms for one frame. Every firing card changed its own look and every
  // "last fired" time was rewritten, and since all 808 cards lie on one sheet the browser painted large
  // parts of the whole board again each time.
  // So: NOTHING ON THE BOARD CHANGES WHEN SOMETHING FIRES. boardFrame() is the one place where a live event
  // reaches the page, at most once per frame: 1 the only size read, 2 new events, 3 all light, drawn on one
  // clear sheet above the board (canvas#glow-stage), 4 a bounded number of text rows. Anything that moves or
  // lights cards (other views of the board too) asks needFrame() and keeps n.x / n.y (and W.portC through
  // updateEdgesFor) right; the light follows by itself, in the same frame as the pan or zoom.
  const ROWS_PER_FRAME = 24;
  W.rowq = []; W.frameT = null; W.stamp = new Map(); W.stampAt = 0; W.stampT = null;
  function needFrame() { if (!W.frameT && !document.hidden) W.frameT = requestAnimationFrame(boardFrame); }
  function boardFrame(now) {
    W.frameT = null;
    const q = W.evq;
    W.evq = [];
    // hidden tab: no DOM work at all — panes + ticker rebuilt on return
    if (document.hidden) { W.needsRebuild = true; return; }
    if (q.length) {
      const covered = !canvas.offsetWidth;      // another page (KPI, GPU, ...) covers the map
      for (const ev of q) {
        if (!ev._row) W.rowq.push(ev);
        if (covered || !isLive(ev)) continue;
        W.tel.ev++;
        enqueueGlow(ev);
        if (ev.detail && ev.detail.fire) enqueueFire(ev.detail.fire);
      }
    }
    const lit = stageFrame(now);
    rowsFrame(now);
    if (lit || W.rowq.length) needFrame();
  }

  // the text side of a burst: sidebar ticker, drawer panes, counters; at most ROWS_PER_FRAME events per
  // frame, in order, so 200 events take a few frames instead of one long one. No size is read here.
  function rowsFrame(now) {
    const q = W.rowq.splice(0, ROWS_PER_FRAME);
    for (const ev of q) (ev.hops || [ev.node]).forEach((nid) => W.stamp.set(nid, ev.ts));
    if (W.stamp.size) stampFrame(now);
    if (!q.length) return;
    const calm = q.length + W.rowq.length <= 12;   // the short tint of a new row, only while single rows can be told apart
    const t = $("#watch-ticker");
    if (t) {                                       // newest first — one fragment prepend
      const frag = document.createDocumentFragment();
      for (let i = q.length - 1; i >= 0; i--) frag.appendChild(tickRow(q[i], calm));
      t.prepend(frag);
      while (t.children.length > 200) t.lastChild.remove();
    }
    $("#wc-last").textContent = hhmm(q[q.length - 1].ts);
    for (const ev of q) {
      if (ev.kind === "status" && ev.detail) applyStatusEvent(ev.detail);
    }
    // drawer panes: skip ALL their layout work while collapsed — rebuilt on reopen
    if ($("#drawer").classList.contains("collapsed")) W.needsRebuild = true;
    else appendPanes(q, calm);
  }

  // "last fired" times on the cards: 10-unit text, so below half zoom nobody can read them, and writing
  // them repaints the board. They wait in W.stamp (newest per card) and are written, together and at most
  // once a second, when the board is close enough to read. applyView() (app.js) calls jfViewChanged().
  const STAMP_ZOOM = 0.5;
  function stampFrame(now) {
    if ((S.view.s || 1) < STAMP_ZOOM) return;
    if (now - W.stampAt < 1000) {
      if (!W.stampT) W.stampT = setTimeout(() => { W.stampT = null; needFrame(); }, 1000 - (now - W.stampAt));
      return;
    }
    W.stampAt = now;
    for (const [nid, ts] of W.stamp) {
      const el = W.nodeEl[nid], t = el && el.querySelector(".wlast");
      if (t) t.textContent = hhmm(ts);
    }
    W.stamp.clear();
  }
  window.jfViewChanged = () => { if (W.stamp.size && inWatch() && (S.view.s || 1) >= STAMP_ZOOM) needFrame(); };

  // ═══════════════════════ GLOW STAGE (2026-12-24)
  // Every live event is its own run across the board: card, pulse on the wire, card. Nothing is dropped and
  // nothing is summed up: 14 events on the same way are 14 pulses behind each other and the last card counts
  // them (x14 = how many ended here within one glow). A burst only spreads its STARTS, over GLOW_SPREAD_MS at
  // most, each way's first run before any second one. All sizes are SCREEN pixels: the whole board is looked
  // at from far away (zoom about 0.24), where an 18-unit halo is 4 px and nobody could see it.
  const GLOW_STEP_MS = 40, GLOW_SPREAD_MS = 500, HOP_MS = 350, GLOW_HOLD_MS = 2600, FIRE_REST_MS = 2600;
  const perPx = () => 1 / Math.max(0.02, Math.min(1, S.view.s || 1));     // canvas units per screen pixel
  W.fresh = [];              // runs that have no start time yet
  W.fx = [];                 // parts of runs whose moment has not come: {t, k: "card" | "seg" | "comet", ...}
  W.lit = new Map();         // card id -> its light
  W.wires = new Map();       // way (path text) -> the brightened wire
  W.segs = []; W.comets = []; W.fireCount = 0; W.stageAt = 0;
  W.tags = new Map();        // account -> its name label
  W.spots = new Map();       // label -> where it was put, so it stays there while it lives
  W.drawn = [];              // what was really drawn first on the sheet (tests read it through jfStage)

  function enqueueGlow(ev) {
    const all = ev.hops && ev.hops.length ? ev.hops : [ev.node];
    const hops = all.filter((h) => W.nodeEl[h]);
    if (!hops.length) { W.tel.nc++; return; }              // no card on the map for any stop of this event
    const runs = Math.max(1, (ev.detail && Number(ev.detail.runs)) || 1);   // cron launches come grouped: one run each
    const o = { color: lineColor(ev.line), late: ev._late > LATE_MS }, who = whose(ev) || (o.late ? null : what(ev));
    for (let i = 0; i < runs; i++) W.fresh.push({ way: hops.join(">"), hops, o, first: i === 0, who: i ? null : who });
  }
  // ═══════════════════════ WHOSE IS IT (2026-12-25)
  // board logic
  // board logic
  // nothing longer. Only that name and a few words of direction, never a number, a
  // customer's customer or a word of the message: the label is put together here from fixed words, nothing of
  // ev.label goes into it. The account must be STATED by the event (detail.tenant, the router's own
  // "tenant=<name>" note, or a card on its way that belongs to one account); none or two = no label, no guess.
  // One text leaves several traces (router, ledger, line card). All of them show the name; only the ledger file
  // written once per message counts, so "×2" is two texts.
  function whose(ev) {
    const d = ev.detail || {}, hops = ev.hops && ev.hops.length ? ev.hops : [ev.node], L = ev.label || "";
    if (!["voice", "sms", "comms", "call", "track", "email", "mesh"].includes(ev.kind)) return null;
    const names = new Set();
    if (typeof d.tenant === "string") names.add(d.tenant);
    const lane = /^tenant=([\w-]+)/.exec(d.lane || "");
    if (lane) names.add(lane[1]);
    for (const h of hops) { const m = /^(?:tenant:|comms:line-)([\w-]+)$/.exec(h) || /^agent:([\w-]+)-host$/.exec(h); if (m) names.add(m[1]); }
    const own = [...names].filter((a) => nodeObj("tenant:" + a));
    if (own.length !== 1) return null;
    const a = own[0], book = d.dir === "tenant";              // the ledger file: one per message, "in" or "out" in its name
    const dir = d.dir === "in" || d.dir === "out" ? d.dir : book ? (/ SMS (in|out) · /.exec(L) || [])[1] || "" : null;
    let act = null, n = 0;
    if (ev.kind === "voice") act = "voice call";
    else if (ev.kind === "call" || (ev.kind === "comms" && hops.includes("svc:phone-agent"))) act = "phone call";
    else if (ev.kind === "comms" && d.dir === "out" && hops.includes("email:out")) act = d.error ? "e-mail not sent" : "e-mail out";
    else if (ev.kind === "track") { if (d.new > 0 && /mail picked up/.test(L)) { act = "e-mail in"; n = Number(d.new); } }
    else if ((ev.kind === "sms" || ev.kind === "comms") && (dir !== null || d.dir === "route-520")) {
      act = d.blocked || d.error ? "text not sent" : dir ? "text " + dir : "text";
      if (book) n = 1;
    }
    // a letter to or from the client's own text or voice agent (server: detail.tenant + detail.agent)
    else if (ev.kind === "mesh" && (d.agent === "text" || d.agent === "voice")) act = d.agent + " agent mail";
    // no action = no customer did anything: a mailbox looked at and empty, a system note handed to a text agent
    // ("injected from=SYSTEM-...", 71 of them on a day with 15 real texts)
    if (!act) return null;
    const at = ["tenant:" + a, "comms:line-" + a, `agent:${a}-host`].find((c) => hops.includes(c)) || hops[Math.min(1, hops.length - 1)];
    return { a, act, n, at };
  }
  // ═══════════════════════ WHAT IS IT (2026-12-25)
  // board logic
  // board logic
  // with whose brain, a graphics card at work, work saved, a job that did not end well, a card gone red or fine again,
  // who talks in the voice room. Put together from fixed words like the names above: nothing of ev.label goes in, only a
  // job's own name and a card's own title. What we do not know for sure gets no note; an event told late gets none either.
  const plain = (t, n) => { t = String(t || "").replace(/\[.*?\]|\(.*?\)|\.(py|sh|mjs|js)\b/g, " ").replace(/[^A-Za-z ]+/g, " ").replace(/\s+/g, " ").trim();
    return t.length <= n ? t : t.slice(0, n + 1).replace(/ \S*$/, ""); };
  function what(ev) {
    const d = ev.detail || {};
    const note = (a, act, at, rank = 1) => (a && act && nodeObj(at) ? { a, act, n: 1, at, rank } : null);
    if (ev.kind === "helper") {
      return note(plain((nodeObj(ev.node) || {}).label, 26), String(d.status || "running"), ev.node, 2);
    }
    if (ev.kind === "health" && d.was !== d.now && (d.now === "fail" || d.now === "bad" || ((d.was === "fail" || d.was === "bad") && d.now === "ok"))) {
      return note(plain((nodeObj(ev.node) || {}).label, 26), d.now === "ok" ? "fine again" : "needs a look", ev.node, 3);
    }
    return null;
  }
  const TAG_MS = 4000, TAG_FADE_MS = 500, NOTE_MAX = 10;     // accounts are always shown; notes are ten at most, the important ones first
  function sayWho(w, now) {
    let g = W.tags.get(w.a);
    if (!g && w.rank) {
      const notes = [...W.tags].filter(([, x]) => x.rank);
      if (notes.length >= NOTE_MAX) {
        const [k, low] = notes.reduce((x, y) => (y[1].rank < x[1].rank ? y : x));
        if (low.rank >= w.rank) return;
        W.tags.delete(k); W.spots.delete("who|" + k);
      }
    }
    if (!g) W.tags.set(w.a, g = { a: w.a, at: w.at, acts: new Map(), when: new Map(), color: w.color, rank: w.rank || 0 });
    if (!w.rank) g.rank = 0;                                 // a customer's text or call on a card that carried a note
    // a label that is kept alive by new events must not go on saying what was over long ago
    for (const [act, t] of g.when) if (now - t > TAG_MS || (w.one && act.startsWith(w.one + "|"))) { g.when.delete(act); g.acts.delete(act.slice(act.indexOf("|") + 1)); }
    g.acts.set(w.act, (g.acts.get(w.act) || 0) + w.n); g.when.set(`${w.one || ""}|${w.act}`, now); g.t = now;
  }
  const tagText = (g) => `${g.a}: ${[...g.acts].filter(([act]) => act !== "text" || ![...g.acts.keys()].some((k) => k.startsWith("text "))).slice(-3).map(([act, n]) => act + (n > 1 ? ` ×${n}` : "")).join(", ")}`;
  // board logic
  // each mesh message?" Every real message file the server sees land in an inbox (server `_mesh_fire`, one per
  // file, lane ids only) draws a comet straight from the SENDER's card to the READER's card. No edge needed:
  // agent-to-agent traffic has no static wire, and drawing hundreds of them would bury the board.
  function enqueueFire(f) {
    if (!f || !f.from || !f.to) return;
    if (!W.nodeEl[f.from] && !W.nodeEl[f.to]) return;    // neither card on screen: nothing to draw
    const name = f.from_lane && f.to_lane ? `${f.from_lane} \u2192 ${f.to_lane}` : "";
    W.fresh.push({ way: `mesh|${f.from}>${f.to}|${name}`, fire: { from: f.from, to: f.to, name } });
  }

  // give every new run its start: the first run of each way first, then the repeats
  function schedule(now) {
    const seen = new Set(), first = [], more = [];
    for (const r of W.fresh) { (seen.has(r.way) ? more : first).push(r); seen.add(r.way); }
    const list = first.concat(more), step = Math.min(GLOW_STEP_MS, GLOW_SPREAD_MS / list.length);
    W.fresh = [];
    list.forEach((r, k) => {
      const t = now + k * step;
      if (r.fire) { W.fx.push({ t, k: "comet", ...r.fire }); return; }
      const h = r.hops, end = h.length - 1;
      W.fx.push({ t, k: "card", nid: h[0], o: r.o, end: end === 0, tel: r.first, who: r.who });
      for (let i = 0; i < end; i++) {
        W.fx.push({ t: t + i * HOP_MS, k: "seg", from: h[i], to: h[i + 1], o: r.o });
        W.fx.push({ t: t + i * HOP_MS, k: "card", nid: h[i + 1], o: r.o, end: i + 1 === end });
      }
    });
  }

  // ── geometry ── from the graph's own numbers; a card's size is measured once per render, never per event
  function cardBox(nid) {
    const n = nodeObj(nid), el = W.nodeEl[nid];
    if (!n || !el) return null;
    if (!el._box) { const w = el.offsetWidth; if (!w) return { x: n.x, y: n.y, w: n.compact ? 170 : 190, h: 60 }; el._box = [w, el.offsetHeight]; }
    return { x: n.x, y: n.y, w: el._box[0], h: el._box[1] };
  }
  // a card's anchor: its out-port (sender) / in-port (reader); a card with no wires has no
  // measured ports, so fall back to the card centre from its own box
  function fireAnchor(nid, kind) {
    if (W.portC[nid] && W.portC[nid][kind]) return W.portC[nid][kind];
    const b = cardBox(nid);
    return b && { x: b.x + b.w / 2, y: b.y + b.h / 2 };
  }
  function bowPath(a, b) {                     // a bowed arc, so it never sits on a drawn wire
    const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2, dx = b.x - a.x, dy = b.y - a.y, k = 0.18;
    return `M ${a.x} ${a.y} Q ${mx - dy * k} ${my + dx * k} ${b.x} ${b.y}`;
  }
  // a way as a line of points with its running length, worked out once per way (no element, no layout)
  const FLAT = new Map();
  function flat(d) {
    let f = FLAT.get(d);
    if (f) return f;
    const v = (d.match(/-?\d+(?:\.\d+)?(?:e-?\d+)?/g) || []).map(Number), cubic = v.length >= 8, pts = [];
    const span = Math.abs(v[v.length - 2] - v[0]) + Math.abs(v[v.length - 1] - v[1]);
    const N = Math.max(24, Math.min(96, Math.round(span / 50)));
    for (let i = 0; i <= N; i++) {
      const t = i / N, u = 1 - t;
      const w = cubic ? [u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t] : [u * u, 2 * u * t, t * t];
      let x = 0, y = 0;
      w.forEach((c, j) => { x += c * v[2 * j]; y += c * v[2 * j + 1]; });
      pts.push(x, y);
    }
    const cum = [0];
    for (let i = 1; i <= N; i++) cum.push(cum[i - 1] + Math.hypot(pts[2 * i] - pts[2 * i - 2], pts[2 * i + 1] - pts[2 * i - 1]));
    if (FLAT.size > 3000) FLAT.clear();
    FLAT.set(d, f = { pts, cum, len: Math.max(1, cum[N]), path: new Path2D(d) });
    return f;
  }
  function trace(g, f, a, b) {                 // the stretch from length a to length b
    a = Math.max(0, a); b = Math.min(f.len, b);
    if (b - a < 0.5) return;
    let i = 1;
    while (i < f.cum.length - 1 && f.cum[i] < a) i++;
    const at = (k, s) => { const r = (s - f.cum[k - 1]) / Math.max(1e-6, f.cum[k] - f.cum[k - 1]);
      return [f.pts[2 * k - 2] + r * (f.pts[2 * k] - f.pts[2 * k - 2]), f.pts[2 * k - 1] + r * (f.pts[2 * k + 1] - f.pts[2 * k - 1])]; };
    g.moveTo(...at(i, a));
    while (i < f.cum.length - 1 && f.cum[i] < b) { g.lineTo(f.pts[2 * i], f.pts[2 * i + 1]); i++; }
    g.lineTo(...at(i, b));
  }

  // ── starts ──
  function lightCard(x, now) {
    if (!W.nodeEl[x.nid]) return;
    let c = W.lit.get(x.nid);
    if (c) c.from = cardLevel(c, now);         // already lit: it flares up again, it never blinks dark in between
    else W.lit.set(x.nid, c = { from: 0, ends: [] });
    c.t = now; c.color = x.o.color; c.late = !!x.o.late; c.shown = false;
    if (x.end) c.ends.push(now);
    if (x.tel) c.tel = (c.tel || 0) + 1;       // counted as shown when it is drawn, not before
    if (x.who) sayWho({ ...x.who, color: x.o.color }, now);
  }
  const cardLevel = (c, now) => { const a = (now - c.t) / GLOW_HOLD_MS;
    return a < 0.07 ? c.from + (1 - c.from) * Math.max(0, a) / 0.07 : a < 0.6 ? 1 : a < 1 ? (1 - a) / 0.4 : 0; };
  // Light a wire end-to-end: the whole wire brightens AND a glowing segment travels its full length from the
  // out-port to the in-port. Against the drawn direction it runs in-port → out-port. Two stops with no wire
  // between them get a bowed line, like a mesh message.
  function startSeg(x, now) {
    const fwd = W.edgeEl[`${x.from}>${x.to}`], rev = fwd ? null : W.edgeEl[`${x.to}>${x.from}`], base = fwd || rev;
    let d = base && base.isConnected ? base.getAttribute("d") : null;
    if (!d) {
      const a = fireAnchor(x.from, "out"), b = fireAnchor(x.to, "in");
      if (!a || !b || x.from === x.to) return;
      d = bowPath(a, b);
    }
    const f = flat(d), px = perPx();
    const seg = Math.max(28, Math.min(160 * Math.max(1, px / 2), f.len * 0.3));   // pulse length scales with the wire
    const dur = Math.max(550, Math.min(1500, f.len * 1.6));                       // travel time scales with the wire
    W.segs.push({ f, seg, t: now, dur, rev: !!rev, color: x.o.color, late: !!x.o.late });
    const w = W.wires.get(d);
    W.wires.set(d, { f, t: now, T: dur + 900, color: x.o.color, from: w ? wireLevel(w, now) : 0 });
    note({ k: "seg", from: x.from, to: x.to, wired: !!base });
  }
  const wireLevel = (w, now) => { const a = (now - w.t) / w.T;
    return a < 0.12 ? w.from + (0.85 - w.from) * Math.max(0, a) / 0.12 : a < 0.6 ? 0.85 - 0.15 * (a - 0.12) / 0.48 : a < 1 ? 0.7 * (1 - a) / 0.4 : 0; };
  function startComet(x, now) {
    const a = fireAnchor(x.from, "out"), b = fireAnchor(x.to, "in");
    if (!a || !b) return;
    const f = flat(x.from === x.to             // a lane writing to itself: a loop over its own card
      ? `M ${a.x} ${a.y} C ${a.x + 90} ${a.y - 110}, ${b.x - 90} ${b.y - 110}, ${b.x} ${b.y}` : bowPath(a, b));
    const seg = Math.max(24, Math.min(90, f.len * 0.18)), dur = Math.max(900, Math.min(2200, f.len * 1.2));
    const o = { color: lineColor("mesh") };
    W.comets.push({ f, seg, t: now, dur, color: o.color, name: x.name, key: `${x.from}>${x.to}|${x.name}` });
    lightCard({ nid: x.from, o }, now);
    W.fx.push({ t: now + dur, k: "card", nid: x.to, o });
    W.fireCount++;
    document.documentElement.dataset.meshFires = String(W.fireCount);   // read-only proof hook for tests
    note({ k: "comet", from: x.from, to: x.to });
  }
  function note(x) { x.t = Math.round(performance.now()); W.drawn.push(x); if (W.drawn.length > 4000) W.drawn = W.drawn.slice(-2000); }

  // ── the sheet ──
  function stageCanvas() {
    if (W.stage) return W.stage;
    const cv = document.createElement("canvas");
    cv.id = "glow-stage";
    canvas.after(cv);
    W.stage = { cv, g: cv.getContext("2d"), w: 0, h: 0, k: 1, spr: new Map() };
    const fit = () => { W.stage.w = wrap.clientWidth; W.stage.h = wrap.clientHeight; W.stage.fit = true; };
    fit();
    new ResizeObserver(fit).observe(wrap);
    return W.stage;
  }
  // Before the first real event: make the sheet and use each kind of brush once, as good as invisible (alpha
  // 1/250, a corner, wiped at once). The first use costs the graphics part up to 70 ms; not in a real glow.
  function stageWarm() {
    if (document.hidden || !inWatch() || W.stageAt) return;
    const st = stageCanvas(), g = st.g, f = flat("M 4 4 C 20 4, 30 30, 60 30");
    stageFit(st);
    g.setTransform(st.k, 0, 0, st.k, 0, 0); g.globalAlpha = 0.004; g.lineWidth = 2; g.strokeStyle = "#fff"; g.font = "700 11px ui-monospace,monospace";
    for (const far of [true, false]) g.drawImage(sprite(st, 44, 12, "#58a6ff", false, far, 3), 0, 0, 104, 72);
    g.beginPath(); g.roundRect(4, 4, 44, 12, 3); g.stroke();
    g.lineCap = "round"; g.stroke(f.path); g.beginPath(); trace(g, f, 5, 40); g.stroke();
    g.setLineDash([4, 6]); g.stroke(f.path); g.setLineDash([]);
    g.strokeText("x2", 10, 20); g.fillText("x2", 10, 20);
    requestAnimationFrame(() => { if (!W.stageAt) { g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, st.cv.width, st.cv.height); } });
  }
  function stageFit(st) {                      // at most 6 million points: soft light does not need the full sharpness of a 4K screen
    if (!st.fit) return;
    st.fit = false;
    st.k = Math.min(window.devicePixelRatio || 1, 2, Math.sqrt(6e6 / Math.max(1, st.w * st.h)));
    st.cv.width = Math.round(st.w * st.k); st.cv.height = Math.round(st.h * st.k); st.spr.clear();
  }
  // ready-made light for a card of this size and colour: halo, white ring, and from far away (the text
  // cannot be read there) the card filled. Late runs: dashed ring, fainter halo, no fill.
  const SPR_PAD = 30;
  function sprite(st, w, h, color, late, far, r) {
    const key = `${w}|${h}|${color}|${late}|${far}`;
    let c = st.spr.get(key);
    if (c) return c;
    if (st.spr.size > 500) st.spr.clear();
    c = document.createElement("canvas");
    c.width = Math.ceil((w + 2 * SPR_PAD) * st.k); c.height = Math.ceil((h + 2 * SPR_PAD) * st.k);
    const g = c.getContext("2d"), box = (o) => { g.beginPath(); g.roundRect(SPR_PAD - o, SPR_PAD - o, w + 2 * o, h + 2 * o, r + Math.max(0, o)); };
    g.scale(st.k, st.k);
    g.save();
    g.shadowColor = color; g.shadowBlur = (late ? 8 : 12) * st.k; g.shadowOffsetX = c.width + 50;
    g.translate(-(c.width + 50) / st.k, 0); box(late ? 2 : 4); g.fill();
    g.restore();
    g.save(); g.globalCompositeOperation = "destination-out"; box(0); g.fill(); g.restore();
    if (far && !late) { g.globalAlpha = 0.6; g.fillStyle = color; box(0); g.fill(); g.globalAlpha = 1; }
    g.strokeStyle = "#fff"; g.lineWidth = late ? 1.5 : 1.8;
    if (late) g.setLineDash([4, 3]);
    box(0.9); g.stroke();
    st.spr.set(key, c);
    return c;
  }

  // Draw all light of this frame in one go. Returns true while there is still something to show.
  function stageFrame(now) {
    if (W.fresh.length) schedule(now);
    if (!W.fx.length && !W.lit.size && !W.segs.length && !W.comets.length && !W.wires.size && !W.tags.size) { W.stageAt = 0; return false; }
    const st = stageCanvas(), g = st.g, v = S.view, s = v.s || 1, px = perPx();
    if (W.stageAt) {                           // how smooth it really was on THIS screen, sent with the status poll
      const gap = now - W.stageAt;
      W.tel.wf = Math.max(W.tel.wf, Math.round(gap));
      if (gap > 50) W.tel.sf++;
    }
    W.stageAt = now;
    if (!inWatch()) { stageClear(); return false; }
    // 1 starts that are due
    const due = [], later = [];
    for (const x of W.fx) (x.t <= now ? due : later).push(x);
    W.fx = later;
    for (const x of due) x.k === "card" ? lightCard(x, now) : x.k === "seg" ? startSeg(x, now) : startComet(x, now);
    // 2 a clean sheet
    stageFit(st);
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, st.cv.width, st.cv.height);
    // 3 cards, in screen pixels
    g.setTransform(st.k, 0, 0, st.k, 0, 0);
    const far = s < 0.5, tags = [];
    for (const [nid, c] of W.lit) {
      if (now - c.t >= GLOW_HOLD_MS) { W.lit.delete(nid); continue; }
      const a = cardLevel(c, now), b = cardBox(nid);
      if (!b) { W.tel.nc += c.tel || 0; W.lit.delete(nid); continue; }       // the card left the board meanwhile
      if (a < 0.02) continue;                  // its very first moment: drawn, and counted, in the next frame
      const x = b.x * s + v.x, y = b.y * s + v.y, w = b.w * s, h = b.h * s;
      if (!c.shown) showCard(nid, c);
      if (x + w < -SPR_PAD || y + h < -SPR_PAD || x > st.w + SPR_PAD || y > st.h + SPR_PAD) continue;
      const W0 = Math.max(4, Math.round(w)), H0 = Math.max(4, Math.round(h)), r = Math.min(9 * s + 1, 12);
      g.globalAlpha = a;
      g.drawImage(sprite(st, W0, H0, c.color, c.late, far, r), x - SPR_PAD, y - SPR_PAD, w + 2 * SPR_PAD, h + 2 * SPR_PAD);
      const kick = 1 - (now - c.t) / 260;      // each new event on a lit card is a short white flare of its ring
      if (kick > 0 && !c.late) {
        g.globalAlpha = kick; g.strokeStyle = "#fff"; g.lineWidth = 1.8 + 2.4 * kick;
        g.beginPath(); g.roundRect(x - 1.5, y - 1.5, w + 3, h + 3, r + 1); g.stroke();
      }
      while (c.ends.length && now - c.ends[0] > GLOW_HOLD_MS) c.ends.shift();
      if (c.ends.length > 1) tags.push([nid, c, a]);
    }
    // 4 wires and pulses, in board units; everything of one colour goes into one stroke
    g.setTransform(st.k * s, 0, 0, st.k * s, st.k * v.x, st.k * v.y);
    g.lineCap = "round"; g.lineJoin = "round";
    g.lineWidth = 1.8 * px;
    for (const [d, w] of W.wires) {
      const a = wireLevel(w, now);
      if (now - w.t >= w.T) { W.wires.delete(d); continue; }
      g.globalAlpha = a; g.strokeStyle = w.color; g.stroke(w.f.path);
    }
    W.segs = W.segs.filter((p) => now - p.t < p.dur);
    strokeRuns(g, W.segs, 10 * px, 4 * px, 0.3);
    // 5 mesh comets: a dashed trail shows the route, the bright head travels it; arrived, the line and the
    // two names stay readable for a moment
    const names = new Map();
    if (W.comets.length) {
      W.comets = W.comets.filter((p) => now - p.t < p.dur + 350 + FIRE_REST_MS);
      g.strokeStyle = lineColor("mesh"); g.lineWidth = 2.2 * px; g.setLineDash([4 * px, 6 * px]);
      for (const p of W.comets) {
        const rest = (now - p.t - p.dur - 350) / FIRE_REST_MS, a = rest < 0.6 ? 1 : (1 - rest) / 0.4;
        g.globalAlpha = (rest < 0 ? 0.6 : 0.8) * a; g.stroke(p.f.path);
        const l = names.get(p.key);
        if (l) { l.n++; l.a = Math.max(l.a, a); } else names.set(p.key, { p, n: 1, a });
      }
      g.setLineDash([]);
      strokeRuns(g, W.comets.filter((p) => now - p.t < p.dur), 16 * px, 5.5 * px, 0.28);
    }
    // 6 words: who writes to whom (lane names, never a subject), and how many events ended at a card
    g.setTransform(st.k, 0, 0, st.k, 0, 0);
    g.lineJoin = "round";
    const word = (t, x, y, size, color, a, align) => { g.globalAlpha = a; g.font = `700 ${size}px ui-monospace,monospace`;
      g.textAlign = align; g.strokeStyle = "#0b0f14"; g.lineWidth = size > 12 ? 4 : 3; g.strokeText(t, x, y); g.fillStyle = color; g.fillText(t, x, y); };
    for (const [nid, c, a] of tags) {
      const p = fireAnchor(nid, "out");
      if (p) word(`x${c.ends.length}`, p.x * s + v.x + 4, p.y * s + v.y + 4, 11, c.color, a, "left");
    }
    const say = [];
    for (const [k, t] of W.tags) {
      const old = now - t.t - TAG_MS, b = old < TAG_FADE_MS && cardBox(t.at);
      if (!b) { W.tags.delete(k); W.spots.delete("who|" + k); continue; }
      say.push({ key: "who|" + k, text: tagText(t), size: 15, color: t.color, a: Math.min(1, 1 - old / TAG_FADE_MS),
        x: (b.x + b.w / 2) * s + v.x, y: (b.y + b.h / 2) * s + v.y, r: b.h * s / 2 + 5 });
    }
    for (const [k, { p, n, a }] of names) {
      const t = (p.name || "") + (n > 1 ? ` x${n}` : ""), m = p.f.pts, i = 2 * Math.floor(m.length / 4);
      if (t) say.push({ key: k, text: t, size: 13, a, x: m[i] * s + v.x, y: m[i + 1] * s + v.y - 6, r: 0 });
    }
    W.said = placeWords(st, say);
    for (const q of W.said) {
      if (!q.color) { word(q.text, q.cx, q.cy + 4.5, 13, "#dbeaff", q.a, "center"); continue; }
      g.globalAlpha = q.a;                       // an account name: dark plate, rim in the colour of its flow
      if (Math.abs(q.cy - q.y) > q.r + q.h) { g.strokeStyle = q.color; g.lineWidth = 1.2; g.beginPath(); g.moveTo(q.x, q.y); g.lineTo(q.cx, q.cy); g.stroke(); }
      g.beginPath(); g.roundRect(q.cx - q.w / 2, q.cy - q.h / 2, q.w, q.h, 6);
      g.fillStyle = "rgba(11,15,20,.92)"; g.fill(); g.strokeStyle = q.color; g.lineWidth = 1.6; g.stroke();
      g.font = TAG_FONT; g.textAlign = "center"; g.fillStyle = "#fff"; g.fillText(q.text, q.cx, q.cy + 5.2);
    }
    if (W.spots.size > say.length + 40) { const live = new Set(say.map((q) => q.key)); for (const k of W.spots.keys()) if (!live.has(k)) W.spots.delete(k); }
    g.globalAlpha = 1;
    return true;

    function strokeRuns(g, list, wide, thin, soft) {
      const by = new Map();
      for (const p of list) { const key = p.color + (p.late ? "|" : ""); (by.get(key) || by.set(key, []).get(key)).push(p); }
      for (const ps of by.values()) {
        g.beginPath();
        for (const p of ps) {
          const t = Math.min(1, (now - p.t) / p.dur), e = t * t * (3 - 2 * t), run = e * (p.f.len + p.seg);   // slow, fast, slow
          const a = p.rev ? p.f.len - run : run - p.seg;
          trace(g, p.f, a, a + p.seg);
        }
        g.strokeStyle = ps[0].color;
        g.globalAlpha = ps[0].late ? soft / 2 : soft; g.lineWidth = wide; g.stroke();
        g.globalAlpha = ps[0].late ? 0.35 : 1; g.lineWidth = thin; g.stroke();
      }
    }
  }
  // the operator's own click or jump: a short flash on that card, no event, not counted
  function pulse(nid) {
    if (!W.runColor) W.runColor = getComputedStyle(document.documentElement).getPropertyValue("--run").trim() || "#d29922";
    W.fx.push({ t: 0, k: "card", nid, o: { color: W.runColor } });
    needFrame();
  }
  // Labels never cover each other: account names first, then who writes to whom, each at the first free place around
  // its card or line. It keeps that place while it lives; one that finds none is left out until there is room.
  const TAG_FONT = "700 15px Inter,system-ui,-apple-system,'Segoe UI',sans-serif", WIDE = new Map();
  function placeWords(st, say) {
    const put = [], g = st.g, free = (b) => b.cx - b.w / 2 > 2 && b.cx + b.w / 2 < st.w - 2 && b.cy - b.h / 2 > 2 && b.cy + b.h / 2 < st.h - 2 &&
      !put.some((o) => Math.abs(o.cx - b.cx) < (o.w + b.w) / 2 + 3 && Math.abs(o.cy - b.cy) < (o.h + b.h) / 2 + 3);
    for (const q of say) {
      if (q.x < 0 || q.y < 0 || q.x > st.w || q.y > st.h) continue;      // its card is outside the picture
      const wk = q.size + q.text;
      if (!WIDE.has(wk)) { if (WIDE.size > 800) WIDE.clear(); g.font = q.color ? TAG_FONT : `700 ${q.size}px ui-monospace,monospace`; WIDE.set(wk, g.measureText(q.text).width); }
      q.w = WIDE.get(wk) + (q.color ? 16 : 4); q.h = q.color ? 24 : 17;
      const at = ([dx, dy]) => { q.cx = q.x + dx; q.cy = q.y + dy; return free(q); };
      let spot = W.spots.get(q.key);
      if (!spot || !at(spot)) {
        const rows = [], e = q.r + q.h / 2, side = q.w / 2 + 30;
        for (let i = 0; i < 6; i++) rows.push([0, -e - i * (q.h + 3)], [0, (q.r ? e : 0) + i * (q.h + 3)], [side, -i * (q.h + 3)], [-side, i * (q.h + 3)]);
        spot = rows.find(at);
        if (!spot) { W.spots.delete(q.key); continue; }
        W.spots.set(q.key, spot); at(spot);
        if (q.color) note({ k: "name", text: q.text });
      }
      put.push(q);
    }
    return put;
  }
  function showCard(nid, c) {
    c.shown = true;
    if (c.tel) { W.tel.gl += c.tel; c.tel = 0; }
    note({ k: "card", id: nid, late: c.late });
  }
  // Nobody looks (tab hidden, other mode): what is still on the sheet is over; the counters forget what was
  // waiting, because it was not shown.
  function stageClear() {
    let waiting = 0;
    for (const x of W.fx) if (x.tel) waiting++;
    for (const r of W.fresh) if (r.first) waiting++;
    W.tel.ev = Math.max(0, W.tel.ev - waiting);
    W.fresh = []; W.fx = []; W.lit.clear(); W.wires.clear(); W.segs = []; W.comets = []; W.tags.clear(); W.spots.clear(); W.said = []; W.stageAt = 0;
    if (W.stage) { W.stage.g.setTransform(1, 0, 0, 1, 0, 0); W.stage.g.clearRect(0, 0, W.stage.cv.width, W.stage.cv.height); }
  }
  // read-only, for the tests: what is lit now, and what was drawn
  window.jfStage = { lit: () => [...W.lit.keys()], drawn: () => W.drawn.slice(), waiting: () => W.fresh.length + W.fx.length,
    moving: () => W.segs.length + W.comets.length, box: cardBox, tel: () => ({ ...W.tel }), whose, what,
    said: () => (W.said || []).map((q) => ({ text: q.text, who: !!q.color, cx: q.cx, cy: q.cy, w: q.w, h: q.h, a: q.a })) };

  // append a batch of queued events to the two drawer panes — a single fragment append each, then at most
  // one scroll write each, last. Autoscroll only when the operator is already reading the tail (scrolled-up
  // history stays put); that is noted when somebody scrolls, not measured on every batch.
  function atTail(pane) {
    if (pane._tail === undefined) {
      const look = () => { pane._tail = pane.scrollHeight - pane.scrollTop - pane.clientHeight < 60; };
      look(); pane.addEventListener("scroll", look, { passive: true });
    }
    return pane._tail;
  }
  function appendPanes(q, calm) {
    const epane = $("#drawer-watch"), fpane = $("#drawer-flows"), down = [];
    const flows = q.filter((ev) => (ev.hops || []).length >= 2);
    if (epane) {
      if (atTail(epane)) down.push(epane);
      const frag = document.createDocumentFragment();
      for (const ev of q) frag.appendChild(evRow(ev));
      epane.appendChild(frag);
      while (epane.children.length > 400) epane.firstChild.remove();
    }
    if (fpane && flows.length) {
      if (atTail(fpane)) down.push(fpane);
      const frag = document.createDocumentFragment();
      for (const ev of flows) frag.appendChild(flowRow(ev, calm));
      fpane.appendChild(frag);
      while (fpane.children.length > 200)       // the pinned row stays: its second click is the way to unpin
        (fpane.firstChild.classList.contains("pinned") ? fpane.children[1] : fpane.firstChild).remove();
    }
    for (const pane of down) pane.scrollTop = 1e9;
  }

  // full rebuild from the ring buffer — after the drawer reopens or the tab
  // becomes visible again (rendering was deliberately skipped meanwhile)
  function rebuildPanes() {
    W.needsRebuild = false;
    W.rowq = [];  // everything still queued is already in W.buf, redrawn below — a later frame would draw it twice
    for (const ev of W.evq) ev._row = true;      // new in this very moment: the row is drawn here, the light in boardFrame()
    const t = $("#watch-ticker");
    if (t) {
      const frag = document.createDocumentFragment();
      const rows = W.buf.slice(-200);
      for (let i = rows.length - 1; i >= 0; i--) frag.appendChild(tickRow(rows[i]));
      t.replaceChildren(frag);
    }
    const epane = $("#drawer-watch");
    if (epane) {
      const frag = document.createDocumentFragment();
      for (const ev of W.buf) frag.appendChild(evRow(ev));
      epane.replaceChildren(frag);
      epane.scrollTop = epane.scrollHeight;
    }
    const fpane = $("#drawer-flows");
    if (fpane) {
      const frag = document.createDocumentFragment();
      const allFlows = W.buf.filter((e) => (e.hops || []).length >= 2);
      const flows = allFlows.slice(-200);
      // the pinned row stays, as in appendPanes: its second click is the way to unpin
      if (W.pin && W.pin.ev && !flows.some((e) => e.id === W.pin.ev.id)) {
        const pinned = allFlows.find((e) => e.id === W.pin.ev.id);
        if (pinned) { if (flows.length >= 200) flows.shift(); flows.unshift(pinned); }
      }
      for (const ev of flows) frag.appendChild(flowRow(ev));
      fpane.replaceChildren(frag);
      fpane.scrollTop = fpane.scrollHeight;
    }
    // node last-fired stamps missed while hidden
    for (const ev of W.buf) (ev.hops || [ev.node]).forEach((nid) => {
      const el = W.nodeEl[nid];
      if (el) { const s = el.querySelector(".wlast"); if (s) s.textContent = hhmm(ev.ts); }
    });
  }
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) { if (inWatch()) { stageClear(); W.rowq = []; W.needsRebuild = true; } return; }
    if (!inWatch()) return;
    if (W.needsRebuild) rebuildPanes();
    if (W.statusStale) refreshStatus();           // perf-07: the poll skipped while hidden
  });

  function updateEpm() {
    const cut = Date.now() - 60000;
    W.times = W.times.filter((t) => t > cut);
    $("#wc-epm").textContent = W.times.length;
  }

  // row builders — used by both the per-frame flush and the reopen rebuild
  function tickRow(ev, fresh) {
    const d = document.createElement("div");
    d.className = fresh ? "tick new" : "tick"; d.dataset.id = ev.id;
    d.innerHTML = `<span class="dot" style="background:${lineColor(ev.line)}"></span>
      <span class="t">${esc(hhmm(ev.ts))}</span>
      <span class="lbl" title="${esc(ev.label)}">${esc(ev.label)}</span>${lateTag(ev)}`;
    d.addEventListener("click", () => openCustody(ev));
    return d;
  }

  function evRow(ev) {
    const d = document.createElement("div");
    d.innerHTML = `<span class="t">${esc(hhmm(ev.ts))}</span> ` +
      `<span class="dot" style="background:${lineColor(ev.line)}"></span> ${esc(ev.label)}${lateTag(ev)}`;
    return d;
  }

  // id -> node object, cached per loaded graph (self-invalidates when W.graph swaps)
  function nodeObj(nid) {
    if (W._byIdFor !== W.graph) {
      W._byId = {}; W._byIdFor = W.graph;
      if (W.graph) for (const n of W.graph.nodes) W._byId[n.id] = n;
    }
    return W._byId ? W._byId[nid] : null;
  }

  // FLOWS feed (right column): one row per real multi-node flow, showing the
  // whole chain start→finish in order — e.g. n62 sms-host → n63 SMS-in → …
  function flowRow(ev, fresh) {
    const hops = ev.hops || [];
    const chain = hops.map((nid) => {
      const n = nodeObj(nid);
      const num = n && n.num ? `<span class="fnum">${esc(n.num)}</span>` : "";
      return `<span class="fhop">${num}${esc(n ? (n.label || nid) : nid)}</span>`;
    }).join('<span class="farrow">→</span>');
    const d = document.createElement("div");
    d.className = (fresh ? "frow new" : "frow") + (W.pin && W.pin.ev.id === ev.id ? " pinned" : "");
    d.dataset.id = ev.id;
    d.title = "Click to PIN this flow: its whole path stays lit on the board while selected (click again or Esc to clear)";
    d.innerHTML =
      `<div class="fmeta"><span class="t">${esc(hhmm(ev.ts))}</span>` +
      `<span class="dot" style="background:${lineColor(ev.line)}"></span>` +
      `<span class="flbl" title="${esc(ev.label)}">${esc(ev.label)}</span>${lateTag(ev)}</div>` +
      `<div class="fchain">${chain}</div>`;
    d.addEventListener("click", () => togglePin(ev));
    return d;
  }

  // ═══════════════════════ PINNED FLOW (2026-12-05)
  // board logic
  // one flow to review it (the live triggers continue)". Clicking a row in the FLOWS drawer pins
  // THAT fired event: every card in its `hops` (the server-emitted path of the real event, in
  // order) and every drawn wire joining consecutive hops (the SAME graph-edge lookup animate()
  // uses: from>to, else to>from) carry `.fpin` until it is cleared. Nothing is synthesised: no
  // hops = nothing to pin, a hop pair with no drawn wire is reported as "not wired", never faked.
  // The pin is a CLASS, not an animation, so live pulses/comets keep running on top of it.
  // State is W.pin in page memory only (no browser storage); re-applied after any re-render.
  W.pin = null;
  function pinPath(ev) {
    const hops = ev.hops || [];
    const nodes = [], edges = [], gaps = [], offBoard = [];
    hops.forEach((nid, i) => {
      if (!nodes.includes(nid)) nodes.push(nid);
      if (!W.nodeEl[nid]) { if (!offBoard.includes(nid)) offBoard.push(nid); }
      if (i === hops.length - 1) return;
      const nx = hops[i + 1];
      // Every drawn wire joining these hops: both directions, and parallel
      // variants (e.g. "A>B:alt"), not just the first from>to / to>from hit.
      let found = false;
      if (W.graph && Array.isArray(W.graph.edges)) {
        for (const e of W.graph.edges) {
          if (!e || !W.edgeEl[e.id]) continue;
          if ((e.from === nid && e.to === nx) || (e.from === nx && e.to === nid)) {
            found = true;
            if (!edges.includes(e.id)) edges.push(e.id);
          }
        }
      }
      // a wire that is drawn but not in the graph list: its id names both ends exactly
      for (const id of [`${nid}>${nx}`, `${nx}>${nid}`]) {
        if (!(W.edgeEl || {})[id]) continue;
        found = true;
        if (!edges.includes(id)) edges.push(id);
      }
      if (!found) gaps.push(`${nid} → ${nx}`);
    });
    return { nodes, edges, gaps, offBoard };
  }
  function unpaintPin() {
    document.querySelectorAll(".wnode.fpin").forEach((el) => {
      el.classList.remove("fpin");
      const b = el.querySelector(".fpin-step"); if (b) b.remove();
    });
    if (typeof edgeLayer !== "undefined" && edgeLayer)
      edgeLayer.querySelectorAll("path.fpin").forEach((p) => p.classList.remove("fpin"));
  }
  function applyPin() {
    unpaintPin();
    const bar = pinBar();
    document.querySelectorAll("#drawer-flows .frow.pinned").forEach((r) => r.classList.remove("pinned"));
    document.documentElement.dataset.flowPin = W.pin ? W.pin.ev.id : "";   // read-only proof hook for tests
    if (!W.pin) { bar.hidden = true; return; }
    const ev = W.pin.ev, hops = ev.hops || [];
    const path = W.pin.path = pinPath(ev);
    hops.forEach((nid, i) => {                     // step numbers: a card seen twice shows both
      const el = W.nodeEl[nid];
      if (!el) return;
      el.classList.add("fpin");
      let b = el.querySelector(".fpin-step");
      if (!b) { b = document.createElement("span"); b.className = "fpin-step"; el.appendChild(b); }
      b.textContent = b.textContent ? `${b.textContent},${i + 1}` : String(i + 1);
    });
    for (const id of path.edges) { const p = W.edgeEl[id]; if (p) p.classList.add("fpin"); }
    const row = document.querySelector(`#drawer-flows .frow[data-id="${CSS.escape(ev.id)}"]`);
    if (row) row.classList.add("pinned");
    const missing = [];
    if (path.gaps.length) missing.push(`${path.gaps.length} hop${path.gaps.length > 1 ? "s" : ""} not wired on the board: ${path.gaps.join(", ")}`);
    if (path.offBoard.length) missing.push(`not on the board: ${path.offBoard.join(", ")}`);
    bar.innerHTML =
      `<span class="fpb-k">PINNED FLOW</span>` +
      `<span class="fpb-t">fired ${esc((ev.ts || "").slice(0, 10))} ${esc(hhmm(ev.ts))}Z</span>` +
      `<span class="fpb-l" title="${esc(ev.label)}">${esc(ev.label)}</span>` +
      `<span class="fpb-n">${path.nodes.length - path.offBoard.length} cards · ${path.edges.length} wires lit</span>` +
      (missing.length ? `<span class="fpb-gap" title="${esc(missing.join("\n"))}">${esc(missing.join(" · "))}</span>` : "") +
      `<button class="fpb-x" title="Clear the pin (Esc)">✕ clear</button>`;
    bar.querySelector(".fpb-x").addEventListener("click", () => setPin(null));
    bar.hidden = false;
  }
  function pinBar() {
    let bar = document.getElementById("flow-pin-bar");
    if (!bar) {
      bar = document.createElement("div");
      bar.id = "flow-pin-bar"; bar.hidden = true;
      const host = document.getElementById("canvas-wrap") || document.body;
      host.appendChild(bar);
    }
    return bar;
  }
  // bring the whole pinned path into view (fit its cards' bounding box, never zoom past 1.2x)
  function fitPin() {
    if (!W.pin || typeof S === "undefined" || typeof wrap === "undefined") return;
    const ns = W.pin.path.nodes.map(nodeObj).filter((n) => n && Number.isFinite(n.x) && Number.isFinite(n.y));   // as fitWatch: one unplaced card must not make the bounds NaN
    if (!ns.length) return;
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const n of ns) {
      const el = W.nodeEl[n.id], w = (el && el.offsetWidth) || 190, h = (el && el.offsetHeight) || 60;
      x0 = Math.min(x0, n.x); y0 = Math.min(y0, n.y); x1 = Math.max(x1, n.x + w); y1 = Math.max(y1, n.y + h);
    }
    const r = wrap.getBoundingClientRect();
    if (!r.width || !r.height) return;
    const pad = 80;
    const s = Math.max(0.25, Math.min(1.2, (r.width - pad * 2) / (x1 - x0), (r.height - pad * 2) / (y1 - y0)));
    S.view = { s, x: r.width / 2 - ((x0 + x1) / 2) * s, y: r.height / 2 - ((y0 + y1) / 2) * s };
    applyView();
  }
  function setPin(ev) {
    W.pin = ev && (ev.hops || []).length ? { ev, path: null } : null;
    applyPin();
    if (W.pin) fitPin();
  }
  function togglePin(ev) { setPin(W.pin && W.pin.ev.id === ev.id ? null : ev); }
  W.setPin = setPin;
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !W.pin || !inWatch()) return;
    const tag = document.activeElement?.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
    setPin(null);
  });

  // Views 1, 2, 3 of this board (watch-views.js): places only
  if (window.JFViews) W.views = window.JFViews(W, { fitWatch, updateEdgesFor, drawMinimap, perPx, loadLock, updateLayoutBar, clearSel: clearWMsel, dragging: () => !!wdrag });


})();
