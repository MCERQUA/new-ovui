// Token history bars in the Agents tab, drawn only from served numbers.
// Run: node jamflow-token-history.test.js <served-agents.json> < served/tabs.js
'use strict';
const fs = require('fs');
const assert = require('assert');

const src = fs.readFileSync(0, 'utf8');
const servedPath = process.argv[2];
if (!servedPath) throw new Error('usage: node jamflow-token-history.test.js <served-agents.json> < served-tabs.js');
const served = JSON.parse(fs.readFileSync(servedPath, 'utf8'));

function grab(name) {
  const sig = 'function ' + name + '(';
  const at = src.indexOf(sig);
  if (at < 0) throw new Error('served tabs.js is missing ' + name);
  const open = src.indexOf('{', at);
  let depth = 0;
  for (let i = open; i < src.length; i++) {
    if (src[i] === '{') depth++;
    else if (src[i] === '}') {
      depth--;
      if (depth === 0) return src.slice(at, i + 1);
    }
  }
  throw new Error('unclosed function ' + name);
}

const esc = (s) => String(s == null ? '' : s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const build = new Function('esc', grab('renderTokenHistory') + '\nreturn renderTokenHistory;')(esc);

// The Agents tab must call the panel with the served data.
assert.ok(src.includes('renderTokenHistory(d.token_history)'), 'renderAgents must draw the token history panel from served data');

assert.ok(served.token_history, 'served /api/agents must carry token_history');
const th = served.token_history;
const agents = th.agents || [];
const items = served.items || [];
const measured = agents.find((a) => a.measured && a.today && a.today.total != null);
const quiet = agents.find((a) => a.measured === false && a.today == null);
assert.ok(measured, 'served data must include a measured agent');
assert.ok(quiet, 'served data must include an agent without counts');
assert.ok(items.some((it) => it.id === measured.agent), 'measured agent is a connected gateway');
assert.ok(items.some((it) => it.id === quiet.agent), 'quiet agent is a connected gateway');
assert.ok(measured.today.total > 0);

const html = build(th);

// Today's measured number is shown as served.
assert.ok(html.includes('data-today="' + measured.today.total + '"'), 'today figure must come from served numbers');
assert.ok(html.includes('>' + measured.today.total + '</b>'), 'today figure is displayed');
assert.ok(html.includes(measured.name) && html.includes(quiet.name), 'both agents are listed');

// Bars are scaled from the served daily totals, day by day.
const measuredDays = measured.history.filter((h) => h.total != null);
assert.ok(measuredDays.length >= 2, 'need at least two measured days in served history');
const maxTotal = Math.max(...measuredDays.map((h) => h.total));
for (const h of measuredDays) {
  const pct = Math.max(4, Math.round((h.total / maxTotal) * 100));
  const needle = 'data-day="' + h.day + '" data-total="' + h.total + '" style="height:' + pct + '%"';
  assert.ok(html.includes(needle), 'missing bar drawn from served number: ' + needle);
}
for (const h of measured.history.filter((x) => x.total == null)) {
  assert.ok(html.includes('title="' + h.day + ': not measured"'), 'unmeasured day says not measured: ' + h.day);
}

// The quiet agent says "not measured", never 0.
assert.ok(html.includes('>not measured<'), 'unmeasured agent must say not measured');
assert.ok(!html.includes('data-total="0"'), 'never draw a zero nobody counted');

// Bars follow the numbers they are given, not hard-coded values.
const synthetic = {
  days: 3,
  agents: [{
    agent: 'core:agent',
    name: 'Demo',
    measured: true,
    today: { day: '2026-12-29', total: 200 },
    history: [
      { day: '2026-12-27', total: 50 },
      { day: '2026-12-28', total: null },
      { day: '2026-12-29', total: 200 },
    ],
  }],
};
const html2 = build(synthetic);
assert.ok(html2.includes('data-day="2026-12-27" data-total="50" style="height:25%"'), 'small day is a quarter bar');
assert.ok(html2.includes('data-day="2026-12-29" data-total="200" style="height:100%"'), 'largest day is a full bar');
assert.ok(html2.includes('title="2026-12-28: not measured"'), 'unmeasured day is labelled, not a zero bar');

console.log('PASS jamflow token history: bars and numbers come from served counts; no counted-zero for unmeasured agents');
