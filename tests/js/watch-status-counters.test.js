// watch-status-counters.test.js — the served watch.js puts the status event's LIVE and DOWN totals in the two counters.
//
//   node tests/js/watch-status-counters.test.js [watch.js on stdin or by path]
// With no file path and no stdin it reads plugins/jamflow/ui/watch.js; tests/test_jamflow_status_counters.py
// pipes the watch.js the server itself serves.
'use strict';

const fs = require('fs');
const path = require('path');

let src = '';
const argFile = process.argv[2];
if (argFile) src = fs.readFileSync(argFile, 'utf8');
else {
  try { src = fs.readFileSync(0, 'utf8'); } catch (e) { src = ''; }
}
if (!src) src = fs.readFileSync(path.join(__dirname, '../../plugins/jamflow/ui/watch.js'), 'utf8');

function grab(name) {
  const start = src.indexOf(`function ${name}(`);
  if (start < 0) throw new Error(`${name} not found`);
  let i = src.indexOf('{', start), depth = 0, quote = null, esc = false;
  for (; i < src.length; i++) {
    const c = src[i];
    if (quote) {
      if (esc) esc = false;
      else if (c === '\\') esc = true;
      else if (c === quote) quote = null;
      continue;
    }
    if (c === '"' || c === "'" || c === '`') { quote = c; continue; }
    if (c === '{') depth++;
    else if (c === '}' && --depth === 0) return src.slice(start, i + 1);
  }
  throw new Error(`${name} did not end`);
}

const els = { '#wc-live': { textContent: '–' }, '#wc-down': { textContent: '–' } };
const $ = (s) => els[s] || null;

const body = grab('applyStatusEvent');
const applyStatusEvent = new Function('$', `${body}\nreturn applyStatusEvent;`)($);

let failed = 0;
const check = (name, ok) => { console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}`); if (!ok) failed++; };

check('watches the named status event from the event stream', /addEventListener\(\s*["']status["']/.test(src));
check('before any measurement the dashes stay', els['#wc-live'].textContent === '–' && els['#wc-down'].textContent === '–');
applyStatusEvent(JSON.stringify({ live: 1, down: 1 }));
check('the status event changes both counters', els['#wc-live'].textContent === '1' && els['#wc-down'].textContent === '1');
applyStatusEvent(JSON.stringify({ live: 3, down: 0 }));
check('zero is a measurement, not a dash', els['#wc-live'].textContent === '3' && els['#wc-down'].textContent === '0');
applyStatusEvent(JSON.stringify({}));
check('a status without totals leaves what was measured', els['#wc-live'].textContent === '3' && els['#wc-down'].textContent === '0');
process.exit(failed ? 1 : 0);
