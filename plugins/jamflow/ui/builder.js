/* JamFlow Flow Builder — visual node workflow editor & safe runner for this install.
   Persists workflows on the server under runtime/jamflow/workflows/ via /plugins/jamflow/api/builder/*. */
(function () {
  "use strict";

  const API = (window.JAMFLOW_PLUGIN_API || "/plugins/jamflow/api").replace(/\/+$/, "");
  const SVG_NS = "http://www.w3.org/2000/svg";

  const BLOCK_ICONS = {
    play: '<path d="M6 4l13 8-13 8z"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
    activity: '<path d="M3 12h4l2.5-7 5 14 2.5-7H21"/>',
    cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
    alert: '<path d="M12 4l9 16H3zM12 10v4M12 17v.5"/>',
    summary: '<path d="M6 3h9l4 4v14H6z"/><path d="M15 3v4h4M9 12h6M9 16h4"/>',
    log: '<path d="M4 5h16v14H4z"/><path d="M8 9h8M8 13h6"/>',
    helper: '<path d="M14.7 6.3a4 4 0 00-5.4 5.4L4 17l3 3 5.3-5.3a4 4 0 005.4-5.4l-2.3 2.3-2.5-2.5z"/>',
    mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0014 0M12 18v3M9 21h6"/>',
    app: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M8 9v11"/>',
    speaker: '<path d="M5 10v4h4l5 4V6l-5 4H5z"/><path d="M17.5 9a4.5 4.5 0 010 6"/>',
    agent: '<rect x="4" y="6" width="16" height="12" rx="3"/><path d="M9 11h.01M15 11h.01M9 15h6M12 3v3"/>',
    pages: '<path d="M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z"/>',
    plugins: '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M12 12l8-4.5M12 12v9M12 12L4 7.5"/>',
    memory: '<ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v12c0 1.7 3.1 3 7 3s7-1.3 7-3V6"/><path d="M5 12c0 1.7 3.1 3 7 3s7-1.3 7-3"/>',
    block: '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M9 12h6"/>',
  };

  const ICON_ALIASES = {
    TRG: "play",
    CLK: "clock",
    CHK: "activity",
    SYS: "cpu",
    ALT: "alert",
    SUM: "summary",
    LOG: "log",
    HLP: "helper",
    MIC: "mic",
    APP: "app",
    TTS: "speaker",
    AI: "agent",
    PG: "pages",
    PLG: "plugins",
    MEM: "memory",
    COR: "block",
    BLK: "block",
  };

  function blockIconSvg(iconKey, blockType) {
    let key = String(iconKey || "").trim();
    if (ICON_ALIASES[key]) key = ICON_ALIASES[key];
    if (!BLOCK_ICONS[key]) {
      const bt = String(blockType || "");
      if (bt === "trigger:schedule") key = "clock";
      else if (bt === "trigger:manual") key = "play";
      else if (bt === "check:health") key = "activity";
      else if (bt === "check:resources") key = "cpu";
      else if (bt === "check:alerts") key = "alert";
      else if (bt === "action:summary") key = "summary";
      else if (bt === "action:log") key = "log";
      else if (bt.startsWith("helper:")) key = "helper";
      else key = "block";
    }
    return `<svg class="blk-ic" viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">${BLOCK_ICONS[key]}</svg>`;
  }

  function formatShortTs(iso) {
    if (!iso) return "";
    const s = String(iso);
    const m = s.match(/^\d{4}-(\d{2}-\d{2})T(\d{2}:\d{2})/);
    if (m) return `${m[1]} ${m[2]}Z`;
    return s;
  }

  function formatInterval(minutes) {
    const m = Number(minutes);
    if (!Number.isFinite(m) || m <= 0) return "Invalid";
    if (m % 1440 === 0) {
      const d = m / 1440;
      return d === 1 ? "Every day" : `Every ${d}d`;
    }
    if (m % 60 === 0) {
      const h = m / 60;
      return h === 1 ? "Every 1h" : `Every ${h}h`;
    }
    return `Every ${m}m`;
  }

  function nodeScheduleView(node) {
    const p = (node && node.params) || {};
    const enabled = p.enabled === undefined ? true : Boolean(p.enabled && p.enabled !== "false");
    const everyMin = p.every_minutes !== undefined && p.every_minutes !== "" ? Number(p.every_minutes) : 60;
    const valid = Number.isFinite(everyMin) && everyMin >= 5 && everyMin <= 10080;
    const srv = B.schedule || null;
    const lastTs = srv && srv.last_run_ts ? srv.last_run_ts : null;
    const lastStatus = srv && srv.last_status ? srv.last_status : null;
    let nextTs = null;
    if (enabled && valid) {
      if (srv && srv.next_run_ts) {
        nextTs = srv.next_run_ts;
      } else if (lastTs) {
        const ms = Date.parse(lastTs);
        if (!Number.isNaN(ms)) {
          nextTs = new Date(ms + everyMin * 60 * 1000).toISOString().replace(/\.\d{3}Z$/, "Z");
        }
      }
    }
    return {
      enabled,
      valid,
      everyMin,
      intervalText: valid ? formatInterval(everyMin) : "Min 5m",
      lastTs,
      lastStatus,
      nextTs,
      lastText: lastTs ? formatShortTs(lastTs) : "Never",
      nextText: !enabled ? "Paused" : (!valid ? "Invalid" : (nextTs ? formatShortTs(nextTs) : "Due on tick")),
    };
  }

  const B = {
    active: false,
    catalog: [],
    catalogById: new Map(),
    workflows: [],
    wf: null,
    schedule: null,
    selNodeId: null,
    selEdgeId: null,
    pendingFrom: null,
    drag: null,
    runs: [],
    selectedRun: null,
    bound: false,
  };

  function blankWorkflow() {
    return {
      id: "",
      name: "New Workflow",
      nodes: [
        { id: "n1", type: "trigger:manual", label: "Manual Trigger", x: 70, y: 120, params: { label: "Manual run" } },
        { id: "n2", type: "check:health", label: "Check Install Health", x: 320, y: 120, params: {} },
      ],
      edges: [
        { id: "e1", from: ["n1", "out"], to: ["n2", "in"] },
      ],
    };
  }

  function nextId(prefix, list) {
    const used = new Set((list || []).map((x) => x.id));
    let i = 1;
    while (used.has(prefix + i)) i++;
    return prefix + i;
  }

  function setRunStatus(text, cls) {
    const el = $("#run-status");
    if (!el) return;
    el.textContent = text || "";
    el.className = cls || "";
  }

  function renderLibrary(filterText) {
    const lib = $("#library");
    if (!lib) return;
    const q = String(filterText || "").trim().toLowerCase();
    const groups = new Map();
    for (const t of B.catalog) {
      if (q && !(t.name.toLowerCase().includes(q) || t.id.toLowerCase().includes(q) || (t.desc || "").toLowerCase().includes(q))) {
        continue;
      }
      if (!groups.has(t.category)) groups.set(t.category, []);
      groups.get(t.category).push(t);
    }
    lib.innerHTML = "";
    if (!groups.size) {
      lib.innerHTML = '<div class="lib-more">No matching blocks on this install.</div>';
      return;
    }
    for (const [cat, items] of groups.entries()) {
      const h = document.createElement("div");
      h.className = "lib-cat";
      h.textContent = `${cat} (${items.length})`;
      lib.appendChild(h);
      for (const item of items) {
        const row = document.createElement("div");
        row.className = "lib-item";
        row.title = item.desc || item.name;
        row.innerHTML = `<span class="ic">${blockIconSvg(item.icon, item.id)}</span><span class="nm">${esc(item.name)}</span>`;
        row.addEventListener("click", () => addNodeFromCatalog(item));
        lib.appendChild(row);
      }
    }
  }

  function addNodeFromCatalog(item) {
    if (!B.wf) B.wf = blankWorkflow();
    const nid = nextId("n", B.wf.nodes);
    const params = {};
    for (const p of item.params || []) {
      params[p.name] = p.default !== undefined ? p.default : "";
    }
    const offset = B.wf.nodes.length;
    const node = {
      id: nid,
      type: item.id,
      label: item.name,
      x: 80 + (offset % 4) * 230,
      y: 90 + Math.floor(offset / 4) * 120,
      params,
    };
    B.wf.nodes.push(node);
    B.selNodeId = nid;
    B.selEdgeId = null;
    render();
    renderInspector();
    toast(`Added ${item.name}`);
  }

  function portPos(node, kind) {
    const w = node && node.type === "trigger:schedule" ? 216 : 190;
    const x = kind === "out" ? node.x + w : node.x;
    const y = node.y + 42;
    return { x, y };
  }

  function renderEdges() {
    if (!edgeLayer || !B.wf) return;
    edgeLayer.innerHTML = "";
    const byId = new Map(B.wf.nodes.map((n) => [n.id, n]));
    for (const e of B.wf.edges) {
      const fn = byId.get(e.from[0]);
      const tn = byId.get(e.to[0]);
      if (!fn || !tn) continue;
      const p = document.createElementNS(SVG_NS, "path");
      p.setAttribute("d", edgePath(portPos(fn, "out"), portPos(tn, "in")));
      p.setAttribute("class", "edge" + (B.selEdgeId === e.id ? " sel" : ""));
      p.addEventListener("click", (ev) => {
        ev.stopPropagation();
        B.selEdgeId = e.id;
        B.selNodeId = null;
        render();
        renderInspector();
      });
      edgeLayer.appendChild(p);
    }
  }

  function stepStatusMap() {
    const map = new Map();
    if (B.selectedRun && Array.isArray(B.selectedRun.steps)) {
      const types = new Map(B.wf.nodes.map((node) => [node.id, node.type]));
      for (const st of B.selectedRun.steps) {
        if (types.get(st.node_id) === st.type) map.set(st.node_id, st);
      }
    }
    return map;
  }

  function render() {
    if (!B.active || !canvas || !edgeLayer) return;
    if (!B.wf) B.wf = blankWorkflow();
    const steps = stepStatusMap();
    canvas.innerHTML = "";

    for (const node of B.wf.nodes) {
      const meta = B.catalogById.get(node.type) || {};
      const st = steps.get(node.id);
      const cls = ["node", "bnode"];
      if (node.type === "note:unmapped") cls.push("unmapped");
      if (node.type === "trigger:schedule") cls.push("bnode-sched-card");
      if (B.selNodeId === node.id) cls.push("sel");
      if (st) {
        if (st.status === "ok") cls.push("ok");
        else if (st.status === "warn") cls.push("warn");
        else if (st.status === "failed") cls.push("error");
      }

      const el = document.createElement("div");
      el.className = cls.join(" ");
      el.dataset.id = node.id;
      el.style.left = `${node.x}px`;
      el.style.top = `${node.y}px`;

      const hasIn = (meta.inputs || [{ name: "in" }]).length > 0 && !node.type.startsWith("trigger:");
      const hasOut = (meta.outputs || [{ name: "out" }]).length > 0 && node.type !== "action:log";
      const dur = st ? `${st.duration_ms}ms` : "";

      let schedHtml = "";
      if (node.type === "trigger:schedule") {
        const sv = nodeScheduleView(node);
        const pillCls = sv.enabled && sv.valid ? "on" : "off";
        const pillTxt = sv.enabled ? `${sv.intervalText} · On` : `${sv.intervalText} · Off`;
        schedHtml =
          `<div class="bnode-sched">` +
            `<div class="bnode-sched-meta"><span class="bnode-sched-pill ${pillCls}">${esc(pillTxt)}</span>` +
            (sv.lastStatus ? `<span class="bnode-sched-st s-${esc(sv.lastStatus === "ok" ? "ok" : (sv.lastStatus === "warn" ? "warn" : "bad"))}">${esc(sv.lastStatus)}</span>` : "") +
            `</div>` +
            `<div class="bnode-sched-row" title="${esc(sv.lastTs || "Not run yet")}"><span class="k">Last run</span><span class="v">${esc(sv.lastText)}</span></div>` +
            `<div class="bnode-sched-row" title="${esc(sv.nextTs || sv.nextText)}"><span class="k">Next run</span><span class="v">${esc(sv.nextText)}</span></div>` +
          `</div>`;
      }

      el.innerHTML =
        `<span class="nnum">${esc(node.id)}</span>` +
        `<div class="node-head"><span class="ic">${blockIconSvg(meta.icon, node.type)}</span><span class="nm">${esc(node.label || node.type)}</span><span class="dur">${esc(dur)}</span></div>` +
        `<div class="node-body">` +
        `<div class="port-row"><span>${hasIn ? "in" : ""}</span><span>${hasOut ? "out" : ""}</span>` +
        (hasIn ? `<span class="port in" data-node="${esc(node.id)}" data-port="in" title="Connect input"></span>` : "") +
        (hasOut ? `<span class="port out${B.pendingFrom === node.id ? " armed" : ""}" data-node="${esc(node.id)}" data-port="out" title="Click then click an input port"></span>` : "") +
        `</div>` +
        schedHtml +
        `<div class="bnode-type">${esc(node.type)}</div>` +
        `</div>`;

      el.addEventListener("mousedown", (ev) => {
        if (ev.target.classList.contains("port")) return;
        ev.stopPropagation();
        B.selNodeId = node.id;
        B.selEdgeId = null;
        B.drag = { node, sx: ev.clientX, sy: ev.clientY, ox: node.x, oy: node.y };
        render();
        renderInspector();
      });

      const outPort = el.querySelector(".port.out");
      if (outPort) {
        outPort.addEventListener("click", (ev) => {
          ev.stopPropagation();
          B.pendingFrom = B.pendingFrom === node.id ? null : node.id;
          render();
        });
      }
      const inPort = el.querySelector(".port.in");
      if (inPort) {
        inPort.addEventListener("click", (ev) => {
          ev.stopPropagation();
          if (B.pendingFrom && B.pendingFrom !== node.id) {
            const exists = B.wf.edges.some((e) => e.from[0] === B.pendingFrom && e.to[0] === node.id);
            if (!exists) {
              B.wf.edges.push({ id: nextId("e", B.wf.edges), from: [B.pendingFrom, "out"], to: [node.id, "in"] });
              toast(`Connected ${B.pendingFrom} -> ${node.id}`);
            }
            B.pendingFrom = null;
            render();
          }
        });
      }
      canvas.appendChild(el);
    }

    renderEdges();
    applyView();
  }

  function renderInspector() {
    if (!B.active) return;
    const empty = $("#inspector-empty");
    const body = $("#inspector-body");
    if (!empty || !body) return;

    if (B.selEdgeId && B.wf) {
      const edge = B.wf.edges.find((e) => e.id === B.selEdgeId);
      if (edge) {
        empty.hidden = true;
        body.hidden = false;
        body.innerHTML =
          `<h3>Connection</h3>` +
          `<div class="tid">${esc(edge.from[0])} → ${esc(edge.to[0])}</div>` +
          `<button type="button" class="b-danger" id="b-del-edge">Remove connection</button>`;
        const del = $("#b-del-edge");
        if (del) {
          del.addEventListener("click", () => {
            B.wf.edges = B.wf.edges.filter((e) => e.id !== edge.id);
            B.selEdgeId = null;
            render();
            renderInspector();
          });
        }
        return;
      }
    }

    const node = B.wf && B.wf.nodes.find((n) => n.id === B.selNodeId);
    if (!node) {
      empty.hidden = false;
      body.hidden = true;
      body.innerHTML = "";
      return;
    }

    const meta = B.catalogById.get(node.type) || {};
    const step = stepStatusMap().get(node.id);
    empty.hidden = true;
    body.hidden = false;

    let html =
      `<h3>${esc(node.label || node.type)}</h3>` +
      `<div class="tid">${esc(node.id)} · ${esc(node.type)}</div>` +
      `<div class="desc">${esc(meta.desc || "Workflow block on this install.")}</div>` +
      `<div class="fld"><label>Block Label</label><input id="b-node-label" type="text" value="${esc(node.label || "")}"></div>`;

    for (const p of meta.params || []) {
      const val = node.params && node.params[p.name] !== undefined ? node.params[p.name] : (p.default !== undefined ? p.default : "");
      if (p.type === "select" && Array.isArray(p.options)) {
        const opts = p.options.map((o) => `<option value="${esc(o)}"${String(val) === String(o) ? " selected" : ""}>${esc(o)}</option>`).join("");
        html += `<div class="fld"><label>${esc(p.label || p.name)}</label><select data-bparam="${esc(p.name)}">${opts}</select></div>`;
      } else if (p.type === "boolean") {
        const checked = Boolean(val && val !== "false");
        html += `<div class="fld"><label>${esc(p.label || p.name)}</label>` +
          `<label class="fld-check"><input type="checkbox" data-bparam="${esc(p.name)}" data-btype="boolean"${checked ? " checked" : ""}><span>Run automatically on schedule</span></label></div>`;
      } else if (p.type === "number") {
        const minAttr = p.min !== undefined ? ` min="${esc(p.min)}"` : "";
        const maxAttr = p.max !== undefined ? ` max="${esc(p.max)}"` : "";
        html += `<div class="fld"><label>${esc(p.label || p.name)}</label><input type="number" step="1"${minAttr}${maxAttr} data-bparam="${esc(p.name)}" data-btype="number" value="${esc(val)}"></div>`;
      } else {
        html += `<div class="fld"><label>${esc(p.label || p.name)}</label><input type="text" data-bparam="${esc(p.name)}" value="${esc(val)}"></div>`;
      }
    }

    if (node.type === "trigger:schedule") {
      const sv = nodeScheduleView(node);
      html += `<div class="b-sched-box">` +
        `<div class="b-sched-head">Schedule Status</div>` +
        `<div class="mrow"><span class="k">Cadence</span><span class="v">${esc(sv.enabled ? sv.intervalText : "Paused")}</span></div>` +
        `<div class="mrow"><span class="k">Last run</span><span class="v">${esc(sv.lastTs || "Never")}${sv.lastStatus ? ` (${esc(sv.lastStatus)})` : ""}</span></div>` +
        `<div class="mrow"><span class="k">Next run</span><span class="v">${esc(sv.nextTs || sv.nextText)}</span></div>` +
        `</div>`;
    }

    if (node.type === "note:unmapped") {
      const options = B.catalog.filter((t) => t.id !== node.type)
        .map((t) => `<option value="${esc(t.id)}">${esc(t.name)}</option>`).join("");
      html += `<div class="fld"><label for="b-replace">Replace placeholder</label>` +
        `<select id="b-replace"><option value="">Choose a block…</option>${options}</select></div>`;
    }
    if (step) {
      html += `<div class="fld"><label>Selected run (${esc(step.status)}, ${esc(step.duration_ms)}ms)</label>` +
        `<textarea readonly>${esc(JSON.stringify(step.output, null, 2))}</textarea></div>`;
    }

    html += `<button type="button" class="b-danger" id="b-del-node">Remove block</button>`;
    body.innerHTML = html;

    const replace = $("#b-replace");
    if (replace) replace.addEventListener("change", () => {
      const type = B.catalogById.get(replace.value);
      if (!type) return;
      node.type = type.id;
      node.params = Object.fromEntries((type.params || []).map((p) => [p.name, p.default ?? ""]));
      if (type.id === "trigger:schedule") node.params.enabled = false;
      render();
      renderInspector();
    });
    const lblInput = $("#b-node-label");
    if (lblInput) {
      lblInput.addEventListener("input", () => {
        node.label = lblInput.value;
        render();
      });
    }
    body.querySelectorAll("[data-bparam]").forEach((inp) => {
      const applyParam = () => {
        node.params = node.params || {};
        if (inp.dataset.btype === "boolean") {
          node.params[inp.dataset.bparam] = Boolean(inp.checked);
        } else if (inp.dataset.btype === "number") {
          const num = parseInt(inp.value, 10);
          node.params[inp.dataset.bparam] = Number.isNaN(num) ? inp.value : num;
        } else {
          node.params[inp.dataset.bparam] = inp.value;
        }
        if (node.type === "trigger:schedule") render();
      };
      inp.addEventListener("input", applyParam);
      inp.addEventListener("change", () => {
        applyParam();
        if (node.type === "trigger:schedule") renderInspector();
      });
    });
    const delBtn = $("#b-del-node");
    if (delBtn) {
      delBtn.addEventListener("click", () => {
        B.wf.nodes = B.wf.nodes.filter((n) => n.id !== node.id);
        B.wf.edges = B.wf.edges.filter((e) => e.from[0] !== node.id && e.to[0] !== node.id);
        B.selNodeId = null;
        render();
        renderInspector();
      });
    }
  }

  function populateSelect() {
    const sel = $("#wf-select");
    if (!sel) return;
    const cur = B.wf ? B.wf.id : "";
    sel.innerHTML = '<option value="">Saved workflows…</option>';
    for (const w of B.workflows) {
      const opt = document.createElement("option");
      opt.value = w.id;
      opt.textContent = `${w.name} (${w.node_count})`;
      if (w.id === cur) opt.selected = true;
      sel.appendChild(opt);
    }
    const nameInput = $("#wf-name");
    if (nameInput && B.wf) nameInput.value = B.wf.name || "";
  }

  async function refreshWorkflowList() {
    const data = await api(`${API}/builder/workflows`);
    B.workflows = data.workflows || [];
    populateSelect();
  }

  async function loadCatalog() {
    const data = await api(`${API}/builder/catalog`);
    B.catalog = data.types || [];
    B.catalogById = new Map(B.catalog.map((t) => [t.id, t]));
    const search = $("#lib-search");
    if (search && B.active) search.placeholder = `Search ${B.catalog.length} blocks…`;
    renderLibrary(search ? search.value : "");
  }

  async function openWorkflow(wfId) {
    if (!wfId) return;
    const data = await api(`${API}/builder/workflows/${encodeURIComponent(wfId)}`);
    showWorkflow(data);
  }

  function showWorkflow(data) {
    if (wrap) wrap.scrollTo(0, 0);
    B.wf = data.workflow;
    B.schedule = data.schedule || null;
    B.pendingFrom = null;
    B.drag = null;
    B.selNodeId = null;
    B.selEdgeId = null;
    populateSelect();
    setRuns(data.runs || []);
    setRunStatus("", "");
  }

  function setRuns(runs) {
    B.runs = runs;
    const history = $("#run-history");
    history.replaceChildren();
    history.disabled = !runs.length;
    if (!runs.length) history.add(new Option("No saved runs", ""));
    for (const run of runs) {
      history.add(new Option(`${run.started_at} · ${run.status} · ${run.run_id}`, run.run_id));
    }
    selectRun(runs[0]);
  }

  function selectRun(run) {
    B.selectedRun = run || null;
    render();
    renderInspector();
    paintRunDrawer(B.selectedRun);
  }

  async function saveWorkflow() {
    if (!B.wf) B.wf = blankWorkflow();
    const nameInput = $("#wf-name");
    if (nameInput && nameInput.value.trim()) {
      B.wf.name = nameInput.value.trim();
    }
    const creating = !B.wf.id;
    const url = creating
      ? `${API}/builder/workflows`
      : `${API}/builder/workflows/${encodeURIComponent(B.wf.id)}`;
    const method = creating ? "POST" : "PUT";
    const res = await api(url, { method, body: JSON.stringify(B.wf) });
    B.wf = res.workflow;
    B.schedule = res.schedule || null;
    await refreshWorkflowList();
    render();
    renderInspector();
    setRunStatus(`Saved ${B.wf.name}`, "ok");
    toast(`Saved workflow "${B.wf.name}"`);
    return B.wf;
  }

  function paintRunDrawer(run) {
    const log = $("#drawer-log");
    const out = $("#drawer-output");
    const title = $("#drawer-title");
    if (!log || !out) return;
    if (!run) {
      log.textContent = "Click Run to execute this workflow on this install.";
      out.textContent = "No step output recorded yet.";
      if (title) title.textContent = "";
      return;
    }
    if (title) title.textContent = `${run.workflow_name} · ${run.run_id} (${run.status})`;
    const lines = [
      `[${run.started_at}] Run ${run.run_id} — ${run.workflow_name}`,
      ...(run.steps || []).map((s) => `  ${s.status.toUpperCase().padEnd(6)} ${s.node_id} (${s.type}) · ${s.duration_ms}ms`),
      `[${run.finished_at}] Finished: ${run.status}`,
    ];
    log.textContent = lines.join("\n");
    out.textContent = JSON.stringify(run.steps || [], null, 2);
  }

  async function runCurrentWorkflow() {
    setRunStatus("Running…", "running");
    try {
      const wf = await saveWorkflow();
      const res = await api(`${API}/builder/workflows/${encodeURIComponent(wf.id)}/run`, { method: "POST" });
      if (B.wf.id !== wf.id) return;
      if (res.schedule !== undefined) B.schedule = res.schedule;
      setRuns([res.run, ...B.runs].slice(0, 10)); // Same recent window as get_workflow.
      await refreshWorkflowList();
      const st = res.run.status;
      setRunStatus(`Run ${st}`, st === "ok" ? "ok" : (st === "warn" ? "running" : "err"));
      toast(`Workflow finished (${st})`);
    } catch (err) {
      setRunStatus(`Error: ${err.message}`, "err");
      toast(`Run failed: ${err.message}`);
    }
  }

  async function importPicture(file) {
    if (!file) return;
    if (!["image/png", "image/jpeg", "image/webp"].includes(file.type) || file.size > 8 * 1024 * 1024) {
      toast("Choose a PNG, JPEG or WebP diagram up to 8 MiB.");
      return;
    }
    if (!window.confirm("Send this picture to the configured vision model? The result opens as a new saved workflow. Unsaved edits to the current workflow will be lost.")) return;
    const button = $("#btn-import-picture");
    const current = B.wf;
    const snapshot = JSON.stringify(current);
    button.disabled = true;
    button.textContent = "Reading diagram…";
    try {
      const result = await api(`${API}/builder/import/image`, {
        method: "POST", body: file, headers: { "Content-Type": file.type },
      });
      const { id, name, nodes } = result.workflow;
      B.workflows.unshift({ id, name, node_count: nodes.length });
      if (!B.active || B.wf !== current || snapshot !== JSON.stringify(current)) {
        populateSelect();
        toast(`Saved ${result.workflow.name}. Open it from Saved workflows.`, 7000);
        return;
      }
      showWorkflow(result);
      toast(`Imported ${result.workflow.nodes.length} blocks. Placeholders: ${result.placeholders}. Skipped links: ${result.skipped_links}. Schedules start paused.`, 8000);
    } catch (err) {
      toast(`Picture import failed: ${err.message}`, 8000);
    } finally {
      button.disabled = false;
      button.textContent = "Import picture…";
    }
  }

  function bindEvents() {
    if (B.bound) return;
    B.bound = true;

    const search = $("#lib-search");
    if (search) {
      search.addEventListener("input", () => {
        if (B.active) renderLibrary(search.value);
      });
    }

    const history = $("#run-history");
    history.addEventListener("change", () => selectRun(B.runs.find((run) => run.run_id === history.value)));
    const file = $("#import-file");
    $("#btn-import-picture").addEventListener("click", () => file.click());
    file.addEventListener("change", () => {
      const picture = file.files[0];
      file.value = "";
      importPicture(picture);
    });
    $("#wf-name").addEventListener("input", (ev) => {
      if (B.wf) B.wf.name = ev.target.value;
    });

    const wfSel = $("#wf-select");
    if (wfSel) {
      wfSel.addEventListener("change", () => {
        if (wfSel.value) openWorkflow(wfSel.value).catch((e) => toast(e.message));
      });
    }

    const btnNew = $("#btn-new");
    if (btnNew) {
      btnNew.addEventListener("click", () => {
        showWorkflow({ workflow: blankWorkflow() });
        setRunStatus("Draft", "");
      });
    }

    const btnSave = $("#btn-save");
    if (btnSave) {
      btnSave.addEventListener("click", () => {
        saveWorkflow().catch((e) => { setRunStatus(e.message, "err"); toast(e.message); });
      });
    }

    const btnRun = $("#btn-run");
    if (btnRun) {
      btnRun.addEventListener("click", () => { runCurrentWorkflow(); });
    }

    document.querySelectorAll(".dtab").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".dtab").forEach((x) => x.classList.remove("active"));
        btn.classList.add("active");
        const tab = btn.dataset.tab;
        const log = $("#drawer-log");
        const out = $("#drawer-output");
        if (log) log.hidden = tab !== "log";
        if (out) out.hidden = tab !== "output";
      });
    });

    window.addEventListener("mousemove", (ev) => {
      if (!B.active || !B.drag) return;
      const dx = (ev.clientX - B.drag.sx) / (S.view.s || 1);
      const dy = (ev.clientY - B.drag.sy) / (S.view.s || 1);
      B.drag.node.x = Math.round(B.drag.ox + dx);
      B.drag.node.y = Math.round(B.drag.oy + dy);
      render();
    });
    window.addEventListener("mouseup", () => { B.drag = null; });

    if (wrap) {
      wrap.addEventListener("click", () => {
        if (!B.active) return;
        B.selNodeId = null;
        B.selEdgeId = null;
        B.pendingFrom = null;
        render();
        renderInspector();
      });
    }
  }

  async function enter() {
    bindEvents();
    B.active = true;
    document.body.classList.add("builder-mode");
    S.view = { x: 0, y: 0, s: 1 };
    const insp = $("#inspector");
    if (insp) insp.classList.remove("wempty");
    try {
      await Promise.all([loadCatalog(), refreshWorkflowList()]);
      if (!B.wf) {
        if (B.workflows.length) {
          await openWorkflow(B.workflows[0].id);
        } else {
          B.wf = blankWorkflow();
          populateSelect();
          paintRunDrawer(null);
        }
      } else {
        populateSelect();
        paintRunDrawer(B.selectedRun);
      }
      render();
      renderInspector();
    } catch (err) {
      toast(`Builder load error: ${err.message}`);
    }
  }

  function leave() {
    if (!B.active) return;
    B.active = false;
    B.pendingFrom = null;
    B.drag = null;
    if (wrap) wrap.scrollTo(0, 0);
    document.body.classList.remove("builder-mode");
    if (canvas) canvas.innerHTML = "";
    if (edgeLayer) edgeLayer.innerHTML = "";
    const search = $("#lib-search");
    if (search) search.placeholder = "Search nodes & helpers…";
  }

  window.JFBuilder = { enter, leave, render, renderInspector, saveWorkflow, runCurrentWorkflow };
})();
