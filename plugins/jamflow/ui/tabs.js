/* JamFlow multi-tab controller & renderers for THIS install.
   Tabs: Overview (#watch/overview), Agents (#ops), Machines (#watch/resources),
   Local AI (#gpu), Alerts (#watch/alerts), Numbers (#kpi), Map (#watch), Builder (#run).
   Read-only state + URL hash routing only (no browser storage). */
(function () {
  "use strict";

  const API = (window.JAMFLOW_PLUGIN_API || "/plugins/jamflow/api").replace(/\/+$/, "");

  const TABS = [
    { id: "overview", btn: "sw-tab-overview", hash: "#watch/overview", modeClass: "sw-mode", title: "Overview — JamFlow" },
    { id: "agents", btn: "mode-ops", hash: "#ops", modeClass: "ops-mode", title: "Agents — JamFlow" },
    { id: "machines", btn: "sw-tab-resources", hash: "#watch/resources", modeClass: "sw-mode", title: "Machines — JamFlow" },
    { id: "local-ai", btn: "mode-gpu", hash: "#gpu", modeClass: "gpu-mode", title: "Local AI — JamFlow" },
    { id: "alerts", btn: "sw-tab-alerts", hash: "#watch/alerts", modeClass: "sw-mode", title: "Alerts — JamFlow" },
    { id: "numbers", btn: "mode-kpi", hash: "#kpi", modeClass: "kpi-mode", title: "Numbers — JamFlow" },
    { id: "map", btn: "mode-watch", hash: "#watch", modeClass: "watch-mode", title: "Map — JamFlow" },
    { id: "builder", btn: "mode-run", hash: "#run", modeClass: "builder-mode", title: "Builder — JamFlow" },
  ];

  const MODE_CLASSES = ["sw-mode", "ops-mode", "gpu-mode", "kpi-mode", "builder-mode"];

  const T = {
    current: null,
    pollTimer: null,
    token: 0,
  };

  function fmtUptime(sec) {
    if (sec == null || !isFinite(sec)) return "n/a";
    const s = Math.max(0, Math.floor(sec));
    const d = Math.floor(s / 86400);
    const h = Math.floor((s % 86400) / 3600);
    const m = Math.floor((s % 3600) / 60);
    if (d > 0) return `${d}d ${h}h`;
    if (h > 0) return `${h}h ${m}m`;
    if (m > 0) return `${m}m ${s % 60}s`;
    return `${s}s`;
  }

  function fmtNoticeTime(ts) {
    const raw = String(ts || "");
    const d = new Date(raw);
    if (!raw || isNaN(d.getTime())) return raw;
    try {
      return d.toLocaleString(undefined, {
        year: "numeric", month: "2-digit", day: "2-digit",
        hour: "2-digit", minute: "2-digit", hour12: false,
      });
    } catch (e) {
      return d.toLocaleString();
    }
  }

  function stateCls(st) {
    if (st === "ok" || st === "live" || st === "awake" || st === "working") return "s-ok";
    if (st === "warn" || st === "late") return "s-warn";
    if (st === "bad" || st === "blocked" || st === "failed" || st === "down") return "s-bad";
    return "s-idle";
  }

  function meterHtml(pct, tone) {
    if (pct == null || !isFinite(pct)) {
      return '<div class="v-meter s-idle"><div class="t"><i style="width:0%"></i></div><b>n/a</b></div>';
    }
    const clamped = Math.max(0, Math.min(100, Number(pct)));
    const cls = tone || (clamped >= 92 ? "s-bad" : (clamped >= 82 ? "s-warn" : "s-info"));
    return `<div class="v-meter ${cls}"><div class="t"><i style="width:${clamped}%"></i></div><b>${clamped.toFixed(1)}%</b></div>`;
  }

  function pillHtml(label, st) {
    return `<span class="sw-pill ${stateCls(st)}">${esc(label || st || "idle")}</span>`;
  }

  function setAlertBadge(count) {
    const badge = $("#sw-alerts-badge");
    if (!badge) return;
    const n = Number(count || 0);
    badge.textContent = String(n);
    badge.hidden = n <= 0;
  }

  async function refreshAlertBadge() {
    try {
      const data = await api(`${API}/alerts`);
      setAlertBadge(data.count || 0);
    } catch (e) {
      /* ignore transient background badge errors */
    }
  }

  // ── Page Renderers ──────────────────────────────────────────────────────────

  function renderOverview(d) {
    const root = $("#sw-page");
    if (!root) return;
    setAlertBadge(d.alerts ? d.alerts.count : 0);
    const h = d.health || {};
    const hlp = d.helpers || {};
    const m = d.machine || {};
    const al = d.alerts || { count: 0, items: [], empty_note: "" };
    const ag = d.agents || {};
    const ai = d.local_ai || {};
    const notices = Array.isArray(d.notices) ? d.notices.slice().reverse() : [];
    const disk = (m.disks && m.disks[0]) || null;

    let html =
      `<div class="ov-h">` +
        `<div><h2>Overview</h2><p>Live status of this installation — updated ${esc(d.generated_at || "")}</p></div>` +
        `<div class="sw-head-actions">` +
          `<button type="button" class="sw-btn" data-jf-refresh="overview">↻ Refresh</button>` +
          `<a class="sw-btn primary" href="#watch">Open live Map</a>` +
        `</div>` +
      `</div>`;

    if (al.count > 0) {
      html += `<div class="ov-att">` + al.items.map((it) =>
        `<a class="it ${stateCls(it.severity)}" href="#node=${encodeURIComponent(it.id)}">` +
          `<i>${esc(it.helper_state || it.state)}</i>` +
          `<span><b>${esc(it.label)}</b> — ${esc(it.why)}</span>` +
        `</a>`
      ).join("") + `</div>`;
    }

    html +=
      `<div class="sw-summary-strip">` +
        `<div class="sw-stat ${h.bad ? "st-bad" : "st-ok"}"><div class="sl">Live Nodes</div><div class="sv">${esc(h.live ?? 0)} / ${esc(h.total ?? 0)}</div><div class="sn">${esc(h.idle ?? 0)} idle · ${esc(h.warn ?? 0)} warn</div></div>` +
        `<div class="sw-stat ${al.count ? "st-bad" : "st-ok"}"><div class="sl">Active Alerts</div><div class="sv">${esc(al.count)}</div><div class="sn">${al.count ? "Needs attention" : "All clear"}</div></div>` +
        `<div class="sw-stat ${hlp.failed ? "st-bad" : (hlp.late ? "st-warn" : "st-ok")}"><div class="sl">Helpers Awake</div><div class="sv">${esc((hlp.awake || 0) + (hlp.working || 0))} / ${esc(hlp.total || 0)}</div><div class="sn">${esc(hlp.runs_logged || 0)} run log entries</div></div>` +
        `<div class="sw-stat"><div class="sl">Workflows</div><div class="sv">${esc((d.workflows && d.workflows.count) || 0)}</div><div class="sn">${esc((d.transitions && d.transitions.rows) || 0)} health transitions</div></div>` +
      `</div>`;

    if (notices.length) {
      html +=
        `<section class="ov-panel ov-notices" id="jf-notices">` +
          `<header><div><h3>Notices</h3><p>Messages from helpers for the owner, newest first</p></div></header>` +
          `<ul class="ov-notices-list">` +
          notices.map((n) => {
            const who = n.helper_name || n.helper || "";
            return `<li>` +
              `<span class="ov-notice-meta">` +
                `<time class="ov-notice-time">${esc(fmtNoticeTime(n.ts))}</time>` +
                (who ? `<b class="ov-notice-helper">${esc(who)}</b>` : "") +
              `</span>` +
              `<span class="ov-notice-text">${esc(n.text)}</span>` +
            `</li>`;
          }).join("") +
          `</ul>` +
        `</section>`;
    }

    html +=
      `<div class="ov-two">` +
        `<section class="ov-panel">` +
          `<header><div><h3>This Machine</h3><p>${esc(m.cpu_cores || 1)} CPU core(s) · uptime ${esc(fmtUptime(m.uptime_s))}</p></div><a href="#watch/resources">Machines →</a></header>` +
          `<table class="ov-m"><tbody>` +
            `<tr><td>CPU Load</td><td>${meterHtml(m.cpu_pct)}</td><td class="o-dim">1m: ${esc(m.load1 ?? "n/a")} · 5m: ${esc(m.load5 ?? "n/a")}</td></tr>` +
            `<tr><td>Memory</td><td>${meterHtml(m.ram_pct)}</td><td class="o-dim">${m.ram_total_mb != null ? esc(`${m.ram_used_mb} / ${m.ram_total_mb} MB`) : "n/a"}</td></tr>` +
            `<tr><td>Disk (${esc(disk ? disk.mount : "runtime")})</td><td>${meterHtml(disk ? disk.pct : null)}</td><td class="o-dim">${disk ? esc(`${disk.free_gb} GB free of ${disk.total_gb} GB`) : "n/a"}</td></tr>` +
          `</tbody></table>` +
        `</section>` +
        `<section class="ov-panel">` +
          `<header><div><h3>Agents &amp; Local AI</h3><p>Configured bridges and local voice/model services</p></div><a href="#ops">Agents →</a></header>` +
          `<div class="mrow"><span class="k">Agent gateways</span><span class="v">${ag.configured ? pillHtml(`${ag.counts.ok}/${ag.counts.total} healthy`, ag.counts.bad ? "bad" : "ok") : pillHtml("Not connected", "idle")}</span></div>` +
          (!ag.configured ? `<p style="margin:6px 0 12px;color:var(--dim);font-size:12.5px">${esc(ag.empty_note)}</p>` : "") +
          `<div class="mrow"><span class="k">Local AI endpoints</span><span class="v">${ai.configured ? pillHtml(`${ai.counts.ok}/${ai.counts.total} healthy`, ai.counts.bad ? "bad" : "ok") : pillHtml("Not configured", "idle")}</span></div>` +
          (!ai.configured ? `<p style="margin:6px 0 0;color:var(--dim);font-size:12.5px">${esc(ai.empty_note)}</p>` : "") +
        `</section>` +
      `</div>`;

    const nodes = d.nodes || [];
    html +=
      `<section class="ov-panel">` +
        `<header><div><h3>Board Nodes &amp; Helpers</h3><p>Live standing from this install — click any row to inspect it on the Map</p></div><a href="#watch">View Map →</a></header>` +
        `<table class="ov-m"><thead><tr><th>Node</th><th>Zone</th><th>State</th><th>Live Detail</th></tr></thead><tbody>` +
        nodes.map((n) =>
          `<tr>` +
            `<td><span class="dot ${stateCls(n.state)}"></span><a href="#node=${encodeURIComponent(n.id)}">${esc(n.label)}</a></td>` +
            `<td>${esc(n.zone)}</td>` +
            `<td>${pillHtml(n.helper_state || n.state, n.helper_state || n.state)}</td>` +
            `<td style="color:var(--dim)">${esc(n.why)}</td>` +
          `</tr>`
        ).join("") +
        `</tbody></table>` +
      `</section>`;

    root.innerHTML = html;
  }

  function renderTokenHistory(th) {
    if (!th || !Array.isArray(th.agents) || !th.agents.length) return "";
    const days = th.days || 7;
    let html =
      `<section class="ov-panel" id="jf-token-history">` +
        `<header><div><h3>Token History</h3><p>Tokens each agent program recorded per UTC day, last ${esc(days)} days — measured counts only</p></div></header>` +
        `<div class="ov-token-agents">`;
    for (const a of th.agents) {
      const name = esc(a.name != null ? a.name : a.agent);
      const today = a.today;
      const todayHtml = (a.measured && today && today.total != null)
        ? `<b data-today="${esc(today.total)}">${esc(today.total)}</b>`
        : `<b>not measured</b>`;
      const hist = Array.isArray(a.history) ? a.history : [];
      const measuredTotals = hist
        .filter((h) => h && h.total != null && Number(h.total) > 0)
        .map((h) => Number(h.total));
      const maxTotal = measuredTotals.length ? Math.max(...measuredTotals) : 0;
      let bars = "";
      for (const h of hist) {
        if (!h) continue;
        const day = esc(h.day);
        const total = h.total != null ? Number(h.total) : null;
        if (total != null && total > 0 && maxTotal > 0) {
          const pct = Math.max(4, Math.round((total / maxTotal) * 100));
          bars += `<div class="ov-token-bar" data-day="${day}" data-total="${esc(h.total)}" style="height:${pct}%" title="${day}: ${esc(h.total)} tokens"></div>`;
        } else {
          bars += `<div class="ov-token-bar ov-token-unmeasured" title="${day}: not measured"></div>`;
        }
      }
      html +=
        `<div class="ov-token-agent">` +
          `<div class="ov-token-head"><span class="ov-token-name">${name}</span>` +
          `<span class="ov-token-today">Today: ${todayHtml}</span></div>` +
          `<div class="ov-token-bars">${bars}</div>` +
        `</div>`;
    }
    html += `</div></section>`;
    return html;
  }

  function renderAgents(d) {
    const root = $("#ops-page");
    if (!root) return;
    const c = d.counts || {};
    const items = d.items || [];

    let html =
      `<div class="ov-h">` +
        `<div><h2>Agents</h2><p>Configured agent gateway bridges and plugins on this install</p></div>` +
        `<div class="sw-head-actions"><button type="button" class="sw-btn" data-jf-refresh="agents">↻ Refresh</button></div>` +
      `</div>` +
      `<div class="sw-summary-strip">` +
        `<div class="sw-stat"><div class="sl">Configured</div><div class="sv">${esc(c.total || 0)}</div><div class="sn">On this install</div></div>` +
        `<div class="sw-stat st-ok"><div class="sl">Healthy</div><div class="sv">${esc(c.ok || 0)}</div><div class="sn">Responding</div></div>` +
        `<div class="sw-stat st-warn"><div class="sl">Warning</div><div class="sv">${esc(c.warn || 0)}</div><div class="sn">Starting / login</div></div>` +
        `<div class="sw-stat st-bad"><div class="sl">Down</div><div class="sv">${esc(c.bad || 0)}</div><div class="sn">Unreachable</div></div>` +
      `</div>`;

    if (!items.length) {
      html += `<div class="jf-empty">${esc(d.empty_note || "Connect an agent gateway in Settings to see live agents on this install.")}</div>`;
    } else {
      html +=
        `<section class="ov-panel"><header><div><h3>Connected Gateways</h3><p>Live /health probe results</p></div></header>` +
        `<table class="ov-m"><thead><tr><th>Agent</th><th>Kind</th><th>State</th><th>Model</th><th>Detail</th><th>Source</th></tr></thead><tbody>` +
        items.map((it) =>
          `<tr>` +
            `<td><span class="dot ${stateCls(it.state)}"></span><b>${esc(it.name)}</b></td>` +
            `<td>${esc(it.kind)}</td>` +
            `<td>${pillHtml(it.bridge_state || it.state, it.state)}</td>` +
            `<td>${esc(it.model || "—")}</td>` +
            `<td style="color:var(--dim)">${esc(it.detail)}</td>` +
            `<td style="color:var(--dim)">${esc(it.configured_via)}</td>` +
          `</tr>`
        ).join("") +
        `</tbody></table></section>`;
    }
    html += renderTokenHistory(d.token_history);
    root.innerHTML = html;
  }

  function renderMachines(d) {
    const root = $("#sw-page");
    if (!root) return;
    const nodes = d.nodes || [];
    const c = d.counts || {};

    let html =
      `<div class="ov-h">` +
        `<div><h2>Machines</h2><p>Live host and container resources measured from this install</p></div>` +
        `<div class="sw-head-actions"><button type="button" class="sw-btn" data-jf-refresh="machines">↻ Refresh</button></div>` +
      `</div>` +
      `<div class="sw-summary-strip">` +
        `<div class="sw-stat"><div class="sl">Machines</div><div class="sv">${esc(c.total || 0)}</div><div class="sn">Local install</div></div>` +
        `<div class="sw-stat st-ok"><div class="sl">Healthy</div><div class="sv">${esc(c.ok || 0)}</div><div class="sn">Within limits</div></div>` +
        `<div class="sw-stat st-warn"><div class="sl">Warning</div><div class="sv">${esc(c.warn || 0)}</div><div class="sn">High usage</div></div>` +
        `<div class="sw-stat st-bad"><div class="sl">Critical</div><div class="sv">${esc(c.bad || 0)}</div><div class="sn">Over threshold</div></div>` +
      `</div>`;

    for (const m of nodes) {
      html +=
        `<section class="ov-panel">` +
          `<header><div><h3>${esc(m.label)}</h3><p>${esc(m.platform)} ${esc(m.arch)} · Python ${esc(m.python)} · ${esc(m.cpu_cores)} core(s) · uptime ${esc(fmtUptime(m.uptime_s))}</p></div>${pillHtml(m.status, m.status)}</header>` +
          `<table class="ov-m"><thead><tr><th>Resource</th><th>Usage</th><th>Measured Detail</th></tr></thead><tbody>` +
            `<tr><td>CPU Load</td><td>${meterHtml(m.cpu_pct)}</td><td style="color:var(--dim)">Load avg: ${esc(m.load1 ?? "n/a")} / ${esc(m.load5 ?? "n/a")} / ${esc(m.load15 ?? "n/a")} (${esc(m.cpu_cores)} core(s))</td></tr>` +
            `<tr><td>Memory (RAM)</td><td>${meterHtml(m.ram_pct)}</td><td style="color:var(--dim)">${m.ram_total_mb != null ? esc(`${m.ram_used_mb} MB used / ${m.ram_total_mb} MB total`) : "Unavailable in this environment"}</td></tr>` +
            `<tr><td>Swap</td><td>${meterHtml(m.swap_pct)}</td><td style="color:var(--dim)">${m.swap_total_mb != null ? esc(`${m.swap_used_mb} MB used / ${m.swap_total_mb} MB total`) : "Unavailable"}</td></tr>` +
            (m.disks || []).map((dk) =>
              `<tr><td>Disk (${esc(dk.mount)})</td><td>${meterHtml(dk.pct)}</td><td style="color:var(--dim)">${esc(`${dk.used_gb} GB used · ${dk.free_gb} GB free · ${dk.total_gb} GB total`)}</td></tr>`
            ).join("") +
          `</tbody></table>` +
        `</section>`;
    }
    root.innerHTML = html;
  }

  function renderLocalAi(d) {
    const root = $("#gpu-page");
    if (!root) return;
    const items = d.items || [];
    const c = d.counts || {};

    let html =
      `<div class="ov-h">` +
        `<div><h2>Local AI</h2><p>Configured local speech-to-text, voice synthesis, and model endpoints on this install</p></div>` +
        `<div class="sw-head-actions"><button type="button" class="sw-btn" data-jf-refresh="local-ai">↻ Refresh</button></div>` +
      `</div>` +
      `<div class="sw-summary-strip">` +
        `<div class="sw-stat"><div class="sl">Endpoints</div><div class="sv">${esc(c.total || 0)}</div><div class="sn">Configured locally</div></div>` +
        `<div class="sw-stat st-ok"><div class="sl">Healthy</div><div class="sv">${esc(c.ok || 0)}</div><div class="sn">HTTP 2xx</div></div>` +
        `<div class="sw-stat st-warn"><div class="sl">Warning</div><div class="sv">${esc(c.warn || 0)}</div><div class="sn">Reachable non-2xx</div></div>` +
        `<div class="sw-stat st-bad"><div class="sl">Down</div><div class="sv">${esc(c.bad || 0)}</div><div class="sn">Unreachable</div></div>` +
      `</div>`;

    if (!items.length) {
      html += `<div class="jf-empty">${esc(d.empty_note || "Configure a local model, STT, or TTS endpoint in Settings to see local AI status here.")}</div>`;
    } else {
      html +=
        `<section class="ov-panel"><header><div><h3>Local Endpoints</h3><p>Live probes from this install</p></div></header>` +
        `<table class="ov-m"><thead><tr><th>Service</th><th>Kind</th><th>State</th><th>Latency</th><th>Models</th><th>Config Var</th></tr></thead><tbody>` +
        items.map((it) =>
          `<tr>` +
            `<td><span class="dot ${stateCls(it.state)}"></span><b>${esc(it.name)}</b></td>` +
            `<td>${esc(it.kind)}</td>` +
            `<td>${pillHtml(it.state, it.state)}</td>` +
            `<td>${esc(it.latency_ms != null ? `${it.latency_ms} ms` : "n/a")}</td>` +
            `<td style="color:var(--dim)">${esc((it.models && it.models.length) ? it.models.join(", ") : it.detail)}</td>` +
            `<td style="color:var(--dim)">${esc(it.configured_via)}</td>` +
          `</tr>`
        ).join("") +
        `</tbody></table></section>`;
    }
    root.innerHTML = html;
  }

  function renderAlerts(d) {
    const root = $("#sw-page");
    if (!root) return;
    setAlertBadge(d.count || 0);
    const items = d.items || [];

    let html =
      `<div class="ov-h">` +
        `<div><h2>Alerts</h2><p>Nodes and helpers currently down, blocked, failed, or late on this install</p></div>` +
        `<div class="sw-head-actions"><button type="button" class="sw-btn" data-jf-refresh="alerts">↻ Refresh</button></div>` +
      `</div>`;

    if (!items.length) {
      html += `<div class="jf-empty">${esc(d.empty_note || "All clear — no active alerts on this install.")}</div>`;
    } else {
      html +=
        `<section class="ov-panel"><header><div><h3>Active Alerts (${esc(items.length)})</h3><p>Click a node to jump straight to it on the Map</p></div></header>` +
        `<table class="ov-m"><thead><tr><th>Node</th><th>Zone</th><th>State</th><th>Reason</th></tr></thead><tbody>` +
        items.map((it) =>
          `<tr>` +
            `<td><span class="dot ${stateCls(it.severity)}"></span><a href="#node=${encodeURIComponent(it.id)}">${esc(it.label)}</a></td>` +
            `<td>${esc(it.zone)}</td>` +
            `<td>${pillHtml(it.helper_state || it.state, it.severity)}</td>` +
            `<td style="color:var(--dim)">${esc(it.why)}</td>` +
          `</tr>`
        ).join("") +
        `</tbody></table></section>`;
    }
    root.innerHTML = html;
  }

  function renderNumbers(d) {
    const heroEl = $("#kpi-hero");
    const left = $("#kpi-col-left");
    const mid = $("#kpi-col-mid");
    const right = $("#kpi-col-right");
    if (!heroEl || !left || !mid || !right) return;

    heroEl.innerHTML = (d.hero || []).map((t) =>
      `<div class="hero-tile ${stateCls(t.state)}">` +
        `<div class="hl">${esc(t.label)}</div>` +
        `<div class="hv">${esc(t.display)}</div>` +
        `<div class="hs">${esc(t.sub)}</div>` +
      `</div>`
    ).join("");

    const n = d.nodes || {};
    const h = d.helpers || {};
    const sys = d.system || {};
    const tr = d.transitions || {};
    const wf = d.workflows || {};

    left.innerHTML =
      `<section class="ov-panel">` +
        `<header><div><h3>Board Health</h3><p>Live standing counts</p></div></header>` +
        `<div class="mrow"><span class="k">Total nodes</span><span class="v">${esc(n.total ?? 0)}</span></div>` +
        `<div class="mrow"><span class="k">Live (ok)</span><span class="v">${esc(n.live ?? 0)}</span></div>` +
        `<div class="mrow"><span class="k">Warning</span><span class="v">${esc(n.warn ?? 0)}</span></div>` +
        `<div class="mrow"><span class="k">Bad / down</span><span class="v">${esc(n.bad ?? 0)}</span></div>` +
        `<div class="mrow"><span class="k">Idle / asleep</span><span class="v">${esc(n.idle ?? 0)}</span></div>` +
        `<div class="mrow"><span class="k">Paused (held)</span><span class="v">${esc(n.held ?? 0)}</span></div>` +
      `</section>`;

    mid.innerHTML =
      `<section class="ov-panel">` +
        `<header><div><h3>Helpers &amp; Workflows</h3><p>Measured runs on this install</p></div></header>` +
        `<div class="mrow"><span class="k">Helpers awake</span><span class="v">${esc((h.awake || 0) + (h.working || 0))} / ${esc(h.total || 0)}</span></div>` +
        `<div class="mrow"><span class="k">Helpers not built yet</span><span class="v">${esc(h.not_built ?? 0)}</span></div>` +
        `<div class="mrow"><span class="k">Helper runs logged</span><span class="v">${esc(h.runs_logged ?? 0)}</span></div>` +
        `<div class="mrow"><span class="k">Helper runs ok / failed</span><span class="v">${esc(h.runs_ok ?? 0)} / ${esc(h.runs_failed ?? 0)}</span></div>` +
        `<div class="mrow"><span class="k">Saved workflows</span><span class="v">${esc(wf.count ?? 0)}</span></div>` +
        `<div class="mrow"><span class="k">Workflow runs logged</span><span class="v">${esc(wf.runs_logged ?? 0)}</span></div>` +
      `</section>`;

    right.innerHTML =
      `<section class="ov-panel">` +
        `<header><div><h3>Storage &amp; System</h3><p>Real local measurements</p></div></header>` +
        `<div class="mrow"><span class="k">Saved canvas pages</span><span class="v">${esc((d.pages && d.pages.count) ?? 0)}</span></div>` +
        `<div class="mrow"><span class="k">Transcripts / uploads</span><span class="v">${esc((d.memory && d.memory.transcripts) ?? 0)} / ${esc((d.memory && d.memory.uploads) ?? 0)}</span></div>` +
        `<div class="mrow"><span class="k">Installed plugins</span><span class="v">${esc((d.plugins && d.plugins.count) ?? 0)}</span></div>` +
        `<div class="mrow"><span class="k">Health transitions</span><span class="v">${esc(tr.rows ?? 0)}</span></div>` +
        `<div class="mrow"><span class="k">CPU load (1m)</span><span class="v">${esc(sys.load1 ?? "n/a")} (${esc(sys.cpu_cores ?? 1)}c)</span></div>` +
        `<div class="mrow"><span class="k">App uptime</span><span class="v">${esc(fmtUptime(sys.process_uptime_s))}</span></div>` +
      `</section>`;
  }

  // ── Data Loading & Tab Routing ──────────────────────────────────────────────

  const FETCH_MAP = {
    overview: { url: `${API}/overview`, render: renderOverview },
    agents: { url: `${API}/agents`, render: renderAgents },
    machines: { url: `${API}/machines`, render: renderMachines },
    "local-ai": { url: `${API}/local-ai`, render: renderLocalAi },
    alerts: { url: `${API}/alerts`, render: renderAlerts },
    numbers: { url: `${API}/numbers`, render: renderNumbers },
  };

  async function refreshTab(tabId) {
    const spec = FETCH_MAP[tabId];
    if (!spec) return;
    const tok = ++T.token;
    try {
      const data = await api(spec.url);
      if (tok !== T.token || T.current !== tabId) return;
      spec.render(data);
      const kt = $("#kpi-title");
      if (kt) kt.textContent = `Updated ${data.generated_at || ""}`;
    } catch (err) {
      if (tok !== T.token) return;
      const kt = $("#kpi-title");
      if (kt) kt.innerHTML = `<b>Connection error:</b> ${esc(err.message)}`;
    }
  }

  function updateActiveNav(tabId) {
    TABS.forEach((t) => {
      const b = document.getElementById(t.btn);
      if (b) b.classList.toggle("active", t.id === tabId);
    });
  }

  function leaveWatchIfActive() {
    if (document.body.classList.contains("watch-mode")) {
      const runBtn = $("#mode-run");
      if (runBtn) runBtn.dispatchEvent(new MouseEvent("click", { bubbles: false }));
    }
  }

  function activateTab(tabId, opts) {
    opts = opts || {};
    const tab = TABS.find((t) => t.id === tabId) || TABS[0];
    T.current = tab.id;

    if (T.pollTimer) {
      clearInterval(T.pollTimer);
      T.pollTimer = null;
    }

    // Tear down modes we are leaving
    if (tab.id !== "builder" && window.JFBuilder) {
      window.JFBuilder.leave();
    }
    for (const cls of MODE_CLASSES) {
      document.body.classList.remove(cls);
    }

    if (tab.id === "map") {
      if (!opts.keepHash && location.hash !== "#watch" && !location.hash.startsWith("#node=")) {
        location.hash = "watch";
      }
      if (!document.body.classList.contains("watch-mode")) {
        const wb = $("#mode-watch");
        if (wb) wb.dispatchEvent(new MouseEvent("click", { bubbles: false }));
      }
      updateActiveNav("map");
      return;
    }

    // Leave watch-mode cleanly before entering Builder or any full-page tab
    leaveWatchIfActive();

    if (tab.id === "builder") {
      if (!opts.keepHash && location.hash !== "#run") location.hash = "run";
      document.title = tab.title;
      updateActiveNav("builder");
      if (window.JFBuilder) window.JFBuilder.enter();
      return;
    }

    // Full-page data tabs (Overview, Agents, Machines, Local AI, Alerts, Numbers)
    document.body.classList.add(tab.modeClass);
    document.title = tab.title;
    if (!opts.keepHash && location.hash !== tab.hash) {
      location.hash = tab.hash.slice(1);
    }
    updateActiveNav(tab.id);
    refreshTab(tab.id);
    T.pollTimer = setInterval(() => {
      if (!document.hidden && T.current === tab.id) refreshTab(tab.id);
    }, 20000);
  }

  function tabFromHash(h) {
    const hash = String(h || "");
    if (hash === "#watch/overview") return "overview";
    if (hash === "#ops" || hash.startsWith("#ops/")) return "agents";
    if (hash === "#watch/resources") return "machines";
    if (hash === "#gpu" || hash.startsWith("#gpu/")) return "local-ai";
    if (hash === "#watch/alerts") return "alerts";
    if (hash === "#kpi") return "numbers";
    if (hash === "#watch" || hash.startsWith("#node=")) return "map";
    if (hash === "#run") return "builder";
    return "overview";
  }

  function init() {
    TABS.forEach((tab) => {
      const btn = document.getElementById(tab.btn);
      if (!btn) return;
      btn.addEventListener("click", (ev) => {
        if (!ev.isTrusted && ev.bubbles === false) return; // programmatic teardown call
        activateTab(tab.id);
      }, true);
    });

    const logo = $("#logo");
    if (logo) logo.addEventListener("click", () => activateTab("overview"));

    document.addEventListener("click", (ev) => {
      const btn = ev.target && ev.target.closest && ev.target.closest("[data-jf-refresh]");
      if (btn) refreshTab(btn.dataset.jfRefresh);
    });

    window.addEventListener("hashchange", () => {
      const target = tabFromHash(location.hash);
      if (target !== T.current) {
        activateTab(target, { keepHash: true });
      }
    });

    const initial = tabFromHash(location.hash);
    activateTab(initial, { keepHash: Boolean(location.hash) });
    refreshAlertBadge();
    setInterval(() => { if (!document.hidden) refreshAlertBadge(); }, 30000);
  }

  window.JFTabs = { activateTab, refreshTab, tabFromHash };
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
