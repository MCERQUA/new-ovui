#!/usr/bin/env node
/*
 * Count which of the 21 November dashboard fixed-value rows still show fixed
 * values instead of reading them from the business data.
 *
 * Usage: node scripts/hub-fixed-values-check.mjs [root-folder]
 * Prints one line per row:
 *   D1 FIXED|READS_DATA|GONE|CANNOT-TELL|ERROR file:line reason
 * then: open: N   (open = number of FIXED rows)
 *
 * Exit 0 only when every row is settled as READS_DATA or GONE (no FIXED, no
 * CANNOT-TELL, no ERROR). A missing or wrong root is an error and exits 2.
 *
 * - READS_DATA is only reported when the data read is tied to the fixed place.
 * - GONE is only reported when the fixed place was found and the fixed value
 *   is no longer there. If the place cannot be found, the row is CANNOT-TELL.
 * - A row that throws is reported as ERROR and counts as not clean.
 * - A fixed value kept only as the fallback when the business data is missing
 *   counts as READS_DATA. Only new files belong to this task; no row is repaired.
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(process.argv[2] || path.join(scriptDir, '..'));
const SKIP_DIRS = new Set(['node_modules', '.git', 'dist', 'build', '.next', 'coverage', '__pycache__']);

let rootStat;
try {
  rootStat = fs.statSync(root);
} catch (err) {
  console.error(`error: root not found: ${root} (${err && err.code ? err.code : err})`);
  process.exit(2);
}
if (!rootStat.isDirectory()) {
  console.error(`error: root is not a directory: ${root}`);
  process.exit(2);
}
try {
  fs.accessSync(root, fs.constants.R_OK);
} catch (err) {
  console.error(`error: root not readable: ${root} (${err && err.code ? err.code : err})`);
  process.exit(2);
}

function walk(dir, out) {
  let entries;
  try {
    entries = fs.readdirSync(dir, { withFileTypes: true });
  } catch (err) {
    if (dir === root) throw err;
    return;
  }
  for (const ent of entries) {
    if (ent.name.startsWith('.')) continue;
    const full = path.join(dir, ent.name);
    if (ent.isDirectory()) {
      if (!SKIP_DIRS.has(ent.name)) walk(full, out);
    } else if (ent.isFile() && ent.name.endsWith('.js')) {
      out.push(full);
    }
  }
}

const found = [];
try {
  walk(root, found);
} catch (err) {
  console.error(`error: root not readable: ${root} (${err && err.code ? err.code : err})`);
  process.exit(2);
}

// Index by basename: the hub JS moved from hub/assets/js to
// plugins/business/hub/assets/js, and made-up check folders use plain paths.
const index = new Map();
for (const abs of found) {
  const base = path.basename(abs);
  const rel = path.relative(root, abs).split(path.sep).join('/');
  if (!index.has(base)) index.set(base, []);
  index.get(base).push({ abs, rel, base });
}
for (const arr of index.values()) {
  arr.sort((a, b) => {
    const score = x => /(^|\/)hub\/assets\/js\//.test(x.rel) ? 0 : 1;
    return score(a) - score(b) || a.rel.length - b.rel.length || a.rel.localeCompare(b.rel);
  });
}

const KNOWN_HUB_FILES = new Set([
  'nav.js', 'api.js', 'app.js', 'ui.js', 'ads.js', 'home.js', 'home-live.js',
  'payments.js', 'account.js', 'adapters.js', 'ask.js', 'live-sections.js',
  'found.js', 'plan.js', 'connector-card.js',
]);
if (![...index.keys()].some(name => KNOWN_HUB_FILES.has(name))) {
  console.error(`error: not a hub folder (no known hub JS files under ${root})`);
  process.exit(2);
}

function file(name) {
  const arr = index.get(name);
  return arr && arr.length ? arr[0] : null;
}

/*
 * One small JS scanner gives two same-line-number views:
 *   code - comments removed, strings/templates preserved (for literal values)
 *   mask - comments removed, string/template text blanked (for identifier reads)
 * Template ${...} expressions stay as code in both views.
 */
function scanSource(src) {
  const code = [];
  const mask = [];
  const n = src.length;
  let i = 0;
  const put = (c, m) => {
    code.push(c);
    mask.push(m === undefined ? c : m);
  };
  function scanLineComment() {
    while (i < n && src[i] !== '\n') { put(' ', ' '); i++; }
  }
  function scanBlockComment() {
    put(' ', ' '); i++;
    put(' ', ' '); i++;
    while (i < n && !(src[i] === '*' && src[i + 1] === '/')) {
      if (src[i] === '\n') { put('\n', '\n'); i++; }
      else { put(' ', ' '); i++; }
    }
    if (i < n) {
      put(' ', ' '); i++;
      put(' ', ' '); i++;
    }
  }
  function scanString(quote) {
    put(quote, quote); i++;
    while (i < n) {
      const c = src[i];
      if (c === '\\') {
        put(c, ' '); i++;
        if (i < n) {
          const c2 = src[i];
          if (c2 === '\n') { put('\n', '\n'); i++; }
          else { put(c2, ' '); i++; }
        }
        continue;
      }
      if (c === '\n') { put('\n', '\n'); i++; continue; }
      if (c === quote) { put(c, c); i++; return; }
      put(c, ' '); i++;
    }
  }
  let scanExpr;
  function scanTemplate() {
    put('`', '`'); i++;
    while (i < n) {
      const c = src[i];
      if (c === '\\') {
        put(c, ' '); i++;
        if (i < n) {
          const c2 = src[i];
          if (c2 === '\n') { put('\n', '\n'); i++; }
          else { put(c2, ' '); i++; }
        }
        continue;
      }
      if (c === '`') { put('`', '`'); i++; return; }
      if (c === '$' && src[i + 1] === '{') {
        put('$', '$'); put('{', '{'); i += 2;
        scanExpr();
        continue;
      }
      if (c === '\n') { put('\n', '\n'); i++; continue; }
      put(c, ' '); i++;
    }
  }
  scanExpr = function scanExprFn() {
    let depth = 0;
    while (i < n) {
      const c = src[i];
      const nx = src[i + 1];
      if (c === '/' && nx === '/') { scanLineComment(); continue; }
      if (c === '/' && nx === '*') { scanBlockComment(); continue; }
      if (c === '\'' || c === '"') { scanString(c); continue; }
      if (c === '`') { scanTemplate(); continue; }
      if (c === '{') { depth++; put('{', '{'); i++; continue; }
      if (c === '}') {
        put('}', '}'); i++;
        if (depth === 0) return;
        depth--;
        continue;
      }
      put(c, c); i++;
    }
  };
  while (i < n) {
    const c = src[i];
    const nx = src[i + 1];
    if (c === '/' && nx === '/') { scanLineComment(); continue; }
    if (c === '/' && nx === '*') { scanBlockComment(); continue; }
    if (c === '\'' || c === '"') { scanString(c); continue; }
    if (c === '`') { scanTemplate(); continue; }
    put(c, c); i++;
  }
  return { code: code.join(''), mask: mask.join('') };
}

const viewCache = new Map();
function viewOf(entry) {
  if (!entry) return [];
  if (!viewCache.has(entry.abs)) {
    const raw = fs.readFileSync(entry.abs, 'utf8');
    const { code, mask } = scanSource(raw);
    const cLines = code.split(/\r?\n/);
    const mLines = mask.split(/\r?\n/);
    const count = Math.max(cLines.length, mLines.length);
    const out = [];
    for (let i = 0; i < count; i++) {
      out.push({ line: i + 1, code: cLines[i] || '', mask: mLines[i] || '' });
    }
    viewCache.set(entry.abs, out);
  }
  return viewCache.get(entry.abs);
}

function matchBrace(cl, lineIdx, col) {
  let depth = 0;
  for (let i = lineIdx; i < cl.length; i++) {
    const m = cl[i].mask;
    let j = i === lineIdx ? col : 0;
    for (; j < m.length; j++) {
      if (m[j] === '{') depth++;
      else if (m[j] === '}') {
        depth--;
        if (depth === 0) return i;
      }
    }
  }
  return -1;
}

function bodyStart(cl, lineIdx) {
  const m = cl[lineIdx].mask;
  const arrow = m.indexOf('=>');
  if (arrow >= 0) {
    const b = m.indexOf('{', arrow + 2);
    if (b >= 0) return { line: lineIdx, col: b };
  }
  const fnIdx = m.search(/\bfunction\b/);
  let openParen = -1;
  if (fnIdx >= 0) openParen = m.indexOf('(', fnIdx);
  else openParen = m.indexOf('(');
  if (openParen >= 0) {
    let depth = 0;
    let close = -1;
    for (let j = openParen; j < m.length; j++) {
      if (m[j] === '(') depth++;
      else if (m[j] === ')') {
        depth--;
        if (depth === 0) { close = j; break; }
      }
    }
    if (close >= 0) {
      const b = m.indexOf('{', close + 1);
      if (b >= 0) return { line: lineIdx, col: b };
    }
  }
  const b = m.indexOf('{');
  return b >= 0 ? { line: lineIdx, col: b } : null;
}

function findBlockFromLine(cl, startIdx) {
  const bs = bodyStart(cl, startIdx);
  if (!bs) return null;
  const end = matchBrace(cl, bs.line, bs.col);
  if (end < 0) return null;
  return { start: startIdx, end, exact: true };
}

const NOT_FUNCTION_WORDS = new Set([
  'if', 'for', 'while', 'switch', 'catch', 'with', 'function', 'return', 'await',
  'new', 'typeof', 'void', 'delete', 'throw', 'case', 'do', 'try', 'else', 'yield',
  'import', 'export',
]);

function isStarterLine(line) {
  const m = line.mask;
  if (/\bfunction\b/.test(m)) return true;
  if (/=>\s*\{/.test(m)) return true;
  const mm = m.match(/^\s*(?:export\s+)?(?:static\s+)?(?:async\s+)?([A-Za-z_$][\w$]*)\s*\(.*\)\s*\{/);
  if (mm && !NOT_FUNCTION_WORDS.has(mm[1])) return true;
  return false;
}

function blockAt(cl, idx) {
  for (let i = idx; i >= 0 && idx - i <= 160; i--) {
    if (!isStarterLine(cl[i])) continue;
    const block = findBlockFromLine(cl, i);
    if (block && block.end >= idx) return block;
  }
  return {
    start: Math.max(0, idx - 8),
    end: Math.min(cl.length - 1, idx + 8),
    exact: false,
  };
}

function inPlace(cl, placeIdx, hitIdx) {
  const block = blockAt(cl, placeIdx);
  return hitIdx >= block.start && hitIdx <= block.end;
}

function scan(entry, matchers) {
  if (!entry) return [];
  const cl = viewOf(entry);
  const list = Array.isArray(matchers)
    ? matchers
    : matchers && matchers.re instanceof RegExp
      ? [matchers]
      : [{ field: 'code', re: matchers }];
  const out = [];
  cl.forEach((x, idx) => {
    for (const matcher of list) {
      if (matcher.re.test(x[matcher.field])) {
        out.push({ entry, cl, idx, line: x.line, text: x[matcher.field] });
        break;
      }
    }
  });
  return out;
}

const fixed = (entry, line, reason) => ({
  status: 'FIXED', file: entry ? entry.rel : '-', line: line || 0, reason,
});
const reads = (entry, line, reason) => ({
  status: 'READS_DATA', file: entry ? entry.rel : '-', line: line || 0, reason,
});
const gone = (entry, line, reason) => ({
  status: 'GONE', file: entry ? entry.rel : '-', line: line || 0, reason,
});
const cannot = (entry, line, reason) => ({
  status: 'CANNOT-TELL', file: entry ? entry.rel : '-', line: line || 0, reason,
});
const error = reason => ({ status: 'ERROR', file: '-', line: 0, reason });

function firstHit(entries, matchers, field) {
  for (const entry of entries) {
    const hits = scan(entry, matchers);
    if (hits.length) return hits[0];
  }
  return null;
}

function tiedHits(entries, places, dataHits) {
  const out = [];
  for (const hit of dataHits) {
    for (const place of places) {
      if (place.entry !== hit.entry) continue;
      if (inPlace(hit.cl, place.idx, hit.idx)) {
        out.push(hit);
        break;
      }
    }
  }
  out.sort((a, b) => {
    const ea = entries.indexOf(a.entry);
    const eb = entries.indexOf(b.entry);
    return ea - eb || a.idx - b.idx;
  });
  return out;
}

function sourcesBlock(api) {
  if (!api) return null;
  const cl = viewOf(api);
  const startIdx = cl.findIndex(x => /export\s+const\s+SOURCES\s*=\s*\{|(?:const|let|var)\s+SOURCES\s*=\s*\{/.test(x.mask));
  if (startIdx < 0) return null;
  const endIdx = matchBrace(cl, startIdx, cl[startIdx].mask.indexOf('{'));
  if (endIdx < 0) return null;
  return { entry: api, cl, startIdx, endIdx };
}

function adsRegistryEntries(sources) {
  if (!sources || !sources.entry) return [];
  const { cl, startIdx, endIdx } = sources;
  const topKeys = [];
  for (let i = startIdx; i <= endIdx; i++) {
    if (/^\s*['"][^'"]+['"]\s*:/.test(cl[i].code)) topKeys.push(i);
  }
  const entries = [];
  for (let k = 0; k < topKeys.length; k++) {
    const keyIdx = topKeys[k];
    if (!/^\s*['"]ads\.[^'"]+['"]\s*:/.test(cl[keyIdx].code)) continue;
    const end = k + 1 < topKeys.length ? topKeys[k + 1] - 1 : endIdx;
    entries.push({
      entry: sources.entry,
      cl,
      keyIdx,
      line: keyIdx + 1,
      text: cl.slice(keyIdx, end + 1).map(x => x.code).join('\n'),
    });
  }
  return entries;
}

const ROWS = [
  {
    id: 'D1',
    run() {
      const nav = file('nav.js');
      if (!nav) return cannot(null, 0, 'no nav.js');
      const cl = viewOf(nav);
      const sectionLine = cl.find(x => /id:\s*['"]ads['"]/.test(x.code) && /\bpages\s*:/.test(cl.slice(cl.indexOf(x), cl.indexOf(x) + 2).map(y => y.mask).join(' ')));
      let block = null;
      if (sectionLine) {
        const idx = cl.indexOf(sectionLine);
        let braceIdx = idx;
        for (let j = idx - 3; j <= idx; j++) {
          if (j >= 0 && cl[j].mask.includes('{')) { braceIdx = j; break; }
        }
        const bs = bodyStart(cl, braceIdx);
        if (bs) {
          const endIdx = matchBrace(cl, bs.line, bs.col);
          if (endIdx >= idx) block = { entry: nav, cl, startIdx: braceIdx, endIdx };
        }
      }
      const fixedHits = scan(nav, /ads\.facebook|ads\.instagram|label:\s*['"]Facebook['"]|label:\s*['"]Instagram['"]/i);
      if (!block && !fixedHits.length) return cannot(nav, sectionLine ? sectionLine.line : 0, 'no ads menu section or fixed platform entries found');
      const allData = scan(nav, [
        { field: 'mask', re: /\bads_config\b|\badsConfig\b|\bsummary\s*\??\.\s*ads\b|\bsections\s*\??\.\s*ads\b|\bplatforms\b/i },
        { field: 'code', re: /api\.get\(\s*['"]ads\.config['"]|hub\/summary[^\n]*\bads\b/i },
      ]);
      const dataHits = block ? allData.filter(h => h.idx >= block.startIdx && h.idx <= block.endIdx) : [];
      if (dataHits.length) return reads(nav, dataHits[0].line, 'ad platforms read from ads_config/summary.ads inside the ads menu section');
      if (fixedHits.length && allData.length) {
        return cannot(nav, allData[0].line, 'ads data read present but not tied to the ads menu section');
      }
      if (fixedHits.length) {
        const hit = block ? fixedHits.find(h => h.idx >= block.startIdx && h.idx <= block.endIdx) || fixedHits[0] : fixedHits[0];
        return fixed(nav, hit.line, 'fixed Facebook/Instagram ad pages; no tied ads_config/summary.ads read');
      }
      if (allData.length) return cannot(nav, allData[0].line, 'ads data read present but not tied to the ads menu section');
      return gone(nav, block ? block.cl[block.startIdx].line : 0, 'ads menu section found but no fixed ad platform values');
    },
  },
  {
    id: 'D2',
    run() {
      const nav = file('nav.js');
      if (!nav) return cannot(null, 0, 'no nav.js');
      const anchors = scan(nav, [
        { field: 'mask', re: /\bNAV_GROUPS\s*=|\b(?:export\s+)?const\s+NAV\s*=/ },
        { field: 'code', re: /\bNAV_GROUPS\s*=|\b(?:export\s+)?const\s+NAV\s*=/ },
      ]);
      const fixedHits = scan(nav, /NAV_GROUPS\s*=|export\s+const\s+NAV\s*=\s*\[/);
      const dataHits = scan(nav, [
        { field: 'mask', re: /\bapp_pages\b|\bsummary\s*\??\.\s*menu\b/i },
        { field: 'code', re: /hub\/summary[^\n]*\bmenu\b/i },
      ]);
      if (!anchors.length) {
        if (dataHits.length) return cannot(nav, dataHits[0].line, 'menu data read found but no NAV menu definition found');
        return cannot(nav, 0, 'nav.js has no NAV menu definition');
      }
      const tied = tiedHits([nav], anchors, dataHits);
      if (tied.length) return reads(nav, tied[0].line, 'menu read from app_pages/summary.menu near the NAV definition');
      if (fixedHits.length && dataHits.length) return cannot(nav, dataHits[0].line, 'menu data read present but not tied to the NAV definition');
      if (fixedHits.length) return fixed(nav, fixedHits[0].line, 'menu sections fixed in nav.js; no tied app_pages/summary.menu read');
      if (dataHits.length) return cannot(nav, dataHits[0].line, 'menu data read present but not tied to the NAV definition');
      return gone(nav, anchors[0].line, 'NAV menu definition found but no fixed sections');
    },
  },
  {
    id: 'D3',
    run() {
      const entries = ['nav.js', 'plan.js', 'home.js', 'home-live.js'].map(file).filter(Boolean);
      if (!entries.length) return cannot(null, 0, 'no nav.js/plan.js/home.js/home-live.js');
      const dataMatchers = [
        { field: 'mask', re: /course\.total|courseTotal|course\s*\??\.\s*total|courseState[^\n]*\.total/ },
        { field: 'code', re: /\/course\/state/ },
      ];
      const fixedRe = /The 12 steps|Your 12 steps|View all 12 steps|All 12 steps|\bof 12\b/;
      const dynamicRe = /(?:The|Your|View all|All)\s*(?:\$\{[^}]+\}|\d+)\s+steps|of\s*(?:\$\{[^}]+\}|\d+)\b/;
      const structuralRe = /view:\s*['"]plan\.modules['"]|#\/plan\/modules/;
      const literalPlaces = [];
      const allPlaces = [];
      const dataHits = [];
      for (const entry of entries) {
        const cl = viewOf(entry);
        const dataLines = scan(entry, dataMatchers);
        dataHits.push(...dataLines);
        cl.forEach((x, idx) => {
          const place = { entry, cl, idx, line: x.line };
          if (fixedRe.test(x.code)) {
            literalPlaces.push({ ...place, literal: true });
            allPlaces.push(place);
          } else if (dynamicRe.test(x.code) || structuralRe.test(x.code)) {
            allPlaces.push(place);
          }
        });
      }
      const tied = tiedHits(entries, allPlaces, dataHits);
      if (literalPlaces.length) {
        const uncovered = literalPlaces.filter(place => !tied.some(hit => hit.entry === place.entry && inPlace(place.cl, place.idx, hit.idx)));
        if (uncovered.length) {
          if (dataHits.length) {
            return cannot(dataHits[0].entry, dataHits[0].line, 'course-state read present but not tied to the fixed 12-step wording place');
          }
          return fixed(uncovered[0].entry, uncovered[0].line, 'fixed 12-step wording; no tied course-state total read');
        }
        return reads(tied[0].entry, tied[0].line, 'step total read from course state');
      }
      if (tied.length) return reads(tied[0].entry, tied[0].line, 'step total read from course state');
      if (allPlaces.length) {
        if (dataHits.length) return cannot(dataHits[0].entry, dataHits[0].line, 'course-state read present but not tied to the 12-step wording place');
        return gone(allPlaces[0].entry, allPlaces[0].line, '12-step wording place found but no fixed wording or tied course-state read');
      }
      if (dataHits.length) return cannot(dataHits[0].entry, dataHits[0].line, 'course-state read found but no 12-step wording place found');
      return cannot(null, 0, 'no 12-step wording place found');
    },
  },
  {
    id: 'D4',
    run() {
      const nav = file('nav.js');
      if (!nav) return cannot(null, 0, 'no nav.js');
      const fixedHits = scan(nav, /TABS\s*=\s*NAV\.filter\([^)]*\)\.slice\(\s*0\s*,\s*4\s*\)|slice\(\s*0\s*,\s*4\s*\)/);
      const anchors = scan(nav, [
        { field: 'mask', re: /\bTABS\s*=|slice\s*\(\s*0\s*,\s*4\s*\)/ },
        { field: 'code', re: /\bTABS\s*=|slice\s*\(\s*0\s*,\s*4\s*\)/ },
      ]);
      const dataHits = scan(nav, {
        field: 'mask',
        re: /\bmenu\s*\??\.\s*pinned\b|\bsummary\s*\??\.\s*menu\s*\??\.\s*pinned\b|\bapp_pages[^\n]*pinned\b/i,
      });
      const places = anchors.length ? anchors : fixedHits;
      if (!places.length) {
        if (dataHits.length) return cannot(nav, dataHits[0].line, 'menu.pinned read found but no bottom-bar selection place found');
        return cannot(nav, 0, 'nav.js has no bottom-bar selection place');
      }
      const tied = tiedHits([nav], places, dataHits);
      if (tied.length) return reads(nav, tied[0].line, 'bottom bar read from menu.pinned near the bottom-bar selection');
      if (fixedHits.length && dataHits.length) return cannot(nav, dataHits[0].line, 'menu.pinned read present but not tied to the bottom-bar selection');
      if (fixedHits.length) return fixed(nav, fixedHits[0].line, 'phone bottom bar fixed to first 4 menu sections; no tied menu.pinned read');
      if (dataHits.length) return cannot(nav, dataHits[0].line, 'menu.pinned read present but not tied to the bottom-bar selection');
      return gone(nav, places[0].line, 'bottom-bar selection place found but no fixed slice');
    },
  },
  {
    id: 'D5',
    run() {
      const api = file('api.js');
      const ads = file('ads.js');
      if (!api && !ads) return cannot(null, 0, 'no api.js/ads.js');
      if (!api) return cannot(null, 0, 'no api.js source registry');
      const sources = sourcesBlock(api);
      if (!sources) {
        return cannot(api, 0, 'api.js has no SOURCES registry place');
      }
      const entries = adsRegistryEntries(sources);
      if (!entries.length) return cannot(api, sources.cl[sources.startIdx].line, 'SOURCES has no ads.* registry keys');
      const fixedEntry = entries.find(e => /live\s*:\s*null|ready\s*:\s*['"]none['"]/.test(e.text));
      const liveEntry = entries.find(e => /live\s*:\s*(?!null\b)/.test(e.text));
      if (fixedEntry && liveEntry) return cannot(api, liveEntry.line, 'ads.* registry has both placeholder and live keys');
      if (fixedEntry) return fixed(api, fixedEntry.line, 'ads.* key has live:null/ready:none instead of hub/summary.ads + ads/board');
      if (liveEntry) return reads(api, liveEntry.line, 'ads.* live key plus summary.ads/ads.config feeds');
      return cannot(api, entries[0].line, 'ads.* registry keys found but no live or fixed placeholder value');
    },
  },
  {
    id: 'D6',
    run() {
      const api = file('api.js');
      if (!api) return cannot(null, 0, 'no api.js');
      const sources = sourcesBlock(api);
      const fixedHits = scan(api, /ready:\s*['"](?:none|partial)['"]|coverage\s*:/);
      const dataHits = scan(api, [
        { field: 'mask', re: /\bsummary\s*\??\.\s*capabilities\b|\bcapabilities\s*[:=]/i },
        { field: 'code', re: /hub\/summary[^\n]*\bcapabilities\b/i },
      ]);
      const places = [];
      if (sources) {
        places.push({ entry: api, cl: sources.cl, idx: sources.startIdx, line: sources.cl[sources.startIdx].line });
      }
      for (const hit of fixedHits) places.push(hit);
      if (!places.length) {
        if (dataHits.length) return cannot(api, dataHits[0].line, 'capabilities read found but no readiness registry place found');
        return cannot(api, 0, 'api.js has no readiness/coverage place');
      }
      const tied = tiedHits([api], places, dataHits);
      if (tied.length) {
        const inSources = sources && tied[0].idx >= sources.startIdx && tied[0].idx <= sources.endIdx;
        if (inSources || fixedHits.length) return reads(api, tied[0].line, 'source readiness/coverage read from hub/summary.capabilities');
        return cannot(api, tied[0].line, 'capabilities read found near readiness place but not tied to registry');
      }
      if (fixedHits.length && dataHits.length) return cannot(api, dataHits[0].line, 'capabilities read present but not tied to readiness/coverage place');
      if (fixedHits.length) return fixed(api, fixedHits[0].line, 'fixed ready/coverage registry keys; no tied hub/summary.capabilities read');
      if (dataHits.length) return cannot(api, dataHits[0].line, 'capabilities read present but not tied to readiness/coverage place');
      return gone(api, sources ? sources.cl[sources.startIdx].line : 0, 'readiness registry place found but no fixed ready/coverage keys');
    },
  },
  {
    id: 'D7',
    run() {
      const ads = file('ads.js');
      const cc = file('connector-card.js');
      const entries = [ads, cc].filter(Boolean);
      if (!entries.length) return cannot(null, 0, 'no ads.js/connector-card.js');
      const fixedHits = [];
      const anchors = [];
      for (const entry of entries) {
        const cl = viewOf(entry);
        cl.forEach((x, idx) => {
          const hit = {
            entry, cl, idx, line: x.line,
            text: x.code,
          };
          if (/metaPage\(api,\s*['"]Facebook['"]\)|metaPage\(api,\s*['"]Instagram['"]\)|Meta Ads \(Facebook & Instagram\)|Connect Google Ads|['"]not connected['"]/i.test(x.code)) fixedHits.push(hit);
          if (/(?:export\s+)?(?:async\s+)?function\s+metaPage\b|\bmetaPage\s*\(|export\s+const\s+(?:facebook|instagram)\b|['"]meta_ads['"]/.test(x.code)) anchors.push(hit);
        });
      }
      const allData = [];
      for (const entry of entries) {
        allData.push(...scan(entry, /\bplatforms\s*(?:\?\.)?\.\s*(?:map|forEach|filter)\b|\.\s*platforms[^\n]*\b(?:map|forEach|filter)\b/));
      }
      const places = [...fixedHits, ...anchors];
      if (!places.length) {
        if (allData.length) return cannot(allData[0].entry, allData[0].line, 'platforms list read found but no platform naming place found');
        return cannot(null, 0, 'no fixed platform naming place found');
      }
      const tied = tiedHits(entries, places, allData);
      if (tied.length) return reads(tied[0].entry, tied[0].line, 'platform names/connect cards generated from platforms[] + state');
      if (fixedHits.length && allData.length) return cannot(allData[0].entry, allData[0].line, 'platforms list read present but not tied to platform naming place');
      if (fixedHits.length) return fixed(fixedHits[0].entry, fixedHits[0].line, 'platform names/connect wording fixed; not driven by tied platforms[]/ads state');
      if (allData.length) return cannot(allData[0].entry, allData[0].line, 'platforms list read present but not tied to platform naming place');
      return gone(anchors[0].entry, anchors[0].line, 'platform naming place found but no fixed names');
    },
  },
  {
    id: 'D8',
    run() {
      const ads = file('ads.js');
      if (!ads) return cannot(null, 0, 'no ads.js');
      const fixedHits = scan(ads, /cost per lead|cost per result|fixed tiles/i);
      const anchors = scan(ads, [
        { field: 'code', re: /\bfunction\s+gaugesHtml\b|\b(?:const|let|var)\s+gaugesHtml\s*=/ },
        { field: 'mask', re: /\bfunction\s+gaugesHtml\b|\b(?:const|let|var)\s+gaugesHtml\s*=/ },
      ]);
      const dataHits = scan(ads, {
        field: 'mask',
        re: /\bstop_line\b|\.\s*gauges\b|\bads\.counts\b|\bcounts\s*\??\.|\bcfg\.gauges\b/,
      });
      const places = [...fixedHits, ...anchors];
      if (!places.length) {
        if (dataHits.length) return cannot(ads, dataHits[0].line, 'gauge/count data read found but no tiles/gauges place found');
        return cannot(ads, 0, 'ads.js has no fixed tiles/gauges place');
      }
      const tied = tiedHits([ads], places, dataHits);
      if (tied.length) return reads(ads, tied[0].line, 'tiles/gauges/stop lines read from summary counts + ads_config');
      if (fixedHits.length && dataHits.length) return cannot(ads, dataHits[0].line, 'gauge/count data read present but not tied to tiles/gauges place');
      if (fixedHits.length) return fixed(ads, fixedHits[0].line, 'fixed tiles and cost-per-result without tied stop_line from ads_config');
      if (dataHits.length) return cannot(ads, dataHits[0].line, 'gauge/count data read present but not tied to tiles/gauges place');
      return gone(ads, anchors[0].line, 'gauges place found but no fixed tiles/stop-line markers');
    },
  },
  {
    id: 'D9',
    run() {
      const home = file('home.js');
      const live = file('home-live.js');
      const entries = [home, live].filter(Boolean);
      if (!entries.length) return cannot(null, 0, 'no home.js/home-live.js');
      const anchors = [];
      const fixedHome = [];
      const fixedLive = [];
      for (const entry of entries) {
        const cl = viewOf(entry);
        cl.forEach((x, idx) => {
          const place = { entry, cl, idx, line: x.line };
          if (/href:\s*['"]#\/ads['"]|\['ads',\s*'Advertising',\s*'#\/ads'|Google,\s*Facebook,\s*Instagram/.test(x.code)) anchors.push(place);
          if (entry === home && /Google,\s*Facebook,\s*Instagram/.test(x.code)) fixedHome.push(place);
          if (entry === live && /\['ads',\s*'Advertising',\s*'#\/ads'/.test(x.code)) fixedLive.push(place);
        });
      }
      const dataHits = [];
      for (const entry of entries) {
        dataHits.push(...scan(entry, [
          { field: 'mask', re: /\bsections\s*\??\.\s*ads\b|\bsummary\s*\??\.\s*sections\s*\??\.\s*ads\b|\bS\s*\??\.\s*sections\s*\??\.\s*ads\b/ },
          { field: 'code', re: /hub\/summary[^\n]*\bads\b/ },
        ]));
      }
      const fixedHits = [...fixedHome, ...fixedLive];
      if (!anchors.length && !fixedHits.length) {
        if (dataHits.length) return cannot(dataHits[0].entry, dataHits[0].line, 'ads section read found but no ads quick-link/row place found');
        return cannot(null, 0, 'no advertising quick-link/row place found');
      }
      const places = anchors.length ? anchors : fixedHits;
      const tied = tiedHits(entries, places, dataHits);
      if (tied.length) return reads(tied[0].entry, tied[0].line, 'ads quick link/row read from sections.ads');
      if (fixedHits.length && dataHits.length) return cannot(dataHits[0].entry, dataHits[0].line, 'sections.ads read present but not tied to ads quick-link/row place');
      if (fixedHits.length) return fixed(fixedHits[0].entry, fixedHits[0].line, 'fixed advertising quick link/row; no tied sections.ads read');
      if (dataHits.length) return cannot(dataHits[0].entry, dataHits[0].line, 'sections.ads read present but not tied to ads quick-link/row place');
      return gone(places[0].entry, places[0].line, 'advertising quick-link/row place found but no fixed meta/title');
    },
  },
  {
    id: 'D10',
    run() {
      const account = file('account.js');
      if (!account) return cannot(null, 0, 'no account.js');
      const fixedHits = scan(account, /name:\s*['"][^'"]+['"][^\n]*\bon:\s*(?:true|false)\b/);
      const anchors = scan(account, [
        { field: 'code', re: /\bconst\s+apps\s*=\s*\[|\basync\s+platforms\s*\(/ },
        { field: 'mask', re: /\bconst\s+apps\s*=\s*\[|\basync\s+platforms\s*\(/ },
      ]);
      const dataHits = scan(account, [
        { field: 'mask', re: /\bconnected_apps\b|\bconnectedApps\b/ },
        { field: 'code', re: /api\.get\(\s*['"]connected_apps['"]\)/ },
      ]);
      const places = [...fixedHits, ...anchors];
      if (!places.length) {
        if (dataHits.length) return cannot(account, dataHits[0].line, 'connected_apps read found but no connected-apps place found');
        return cannot(account, 0, 'account.js has no connected-apps place');
      }
      const tied = tiedHits([account], places, dataHits);
      if (tied.length) return reads(account, tied[0].line, 'connected apps read from connected_apps[] near the apps list');
      if (fixedHits.length && dataHits.length) return cannot(account, dataHits[0].line, 'connected_apps read present but not tied to connected-apps place');
      if (fixedHits.length) return fixed(account, fixedHits[0].line, 'fixed connected-apps list with on:true/false; no tied connected_apps read');
      if (dataHits.length) return cannot(account, dataHits[0].line, 'connected_apps read present but not tied to connected-apps place');
      return gone(account, anchors[0].line, 'connected-apps place found but no fixed apps list');
    },
  },
  {
    id: 'D11',
    run() {
      const app = file('app.js');
      if (!app) return cannot(null, 0, 'no app.js');
      const cl = viewOf(app);
      const places = [];
      const fixedHits = [];
      cl.forEach((x, idx) => {
        const place = { entry: app, cl, idx, line: x.line };
        if (/document\.title\s*=/.test(x.mask) || /\bsayBusiness\s*\(/.test(x.mask)) {
          if (!/\bfunction\s+sayBusiness\b/.test(x.mask)) places.push(place);
        }
        if (/document\.title\s*=\s*['"`][^'"`]+|sayBusiness\(\s*['"]/.test(x.code)) fixedHits.push(place);
      });
      const allPlaces = [...places, ...fixedHits];
      const dataHits = scan(app, [
        { field: 'mask', re: /\bcompany\s*\??\.\s*name\b/ },
        { field: 'code', re: /\bbusiness\.profile\b/ },
      ]);
      if (!allPlaces.length) {
        if (dataHits.length) return cannot(app, dataHits[0].line, 'company record read found but no title/sayBusiness place found');
        return cannot(app, 0, 'app.js has no title/sayBusiness place');
      }
      const tied = tiedHits([app], allPlaces, dataHits);
      if (tied.length) return reads(app, tied[0].line, 'page title and side name read from company record; demo name only non-live fallback');
      if (fixedHits.length && dataHits.length) return cannot(app, dataHits[0].line, 'company record read present but not tied to title/sayBusiness place');
      if (fixedHits.length) return fixed(app, fixedHits[0].line, 'fixed page title/side name; no tied company record read');
      if (dataHits.length) return cannot(app, dataHits[0].line, 'company record read present but not tied to title/sayBusiness place');
      return gone(app, allPlaces[0].line, 'title/sayBusiness place found but no fixed demo name');
    },
  },
  {
    id: 'D12',
    run() {
      const app = file('app.js');
      const ui = file('ui.js');
      const entries = [app, ui].filter(Boolean);
      if (!entries.length) return cannot(null, 0, 'no app.js/ui.js');
      const demoHits = [];
      for (const entry of entries) {
        demoHits.push(...scan(entry, { field: 'code', re: /demo[- ]only|demobar\b/i }));
      }
      if (!demoHits.length) return cannot(null, 0, 'no demo-only bar/text place found');
      const modeHits = [];
      for (const entry of entries) {
        modeHits.push(...scan(entry, {
          field: 'mask',
          re: /\bapi\.isLive\b|\bisLive\b|\bisFixture\b|\bisSample\b|\bMODE\b|\bmode\s*(?:===|!==)/,
        }));
      }
      for (const d of demoHits) {
        const cl = viewOf(d.entry);
        if (modeHits.some(m => m.entry === d.entry && inPlace(cl, d.idx, m.idx))) {
          return reads(d.entry, d.line, 'demo-only bar/text guarded by live/fixture/sample mode in the same place, not a name');
        }
      }
      if (modeHits.length) return cannot(demoHits[0].entry, demoHits[0].line, 'demo-only bar/text found but mode guard is not tied to it');
      return fixed(demoHits[0].entry, demoHits[0].line, 'demo-only bar/text shown unconditionally; does not depend on mode');
    },
  },
  {
    id: 'D13',
    run() {
      const api = file('api.js');
      if (!api) return cannot(null, 0, 'no api.js');
      const cl = viewOf(api);
      const startIdx = cl.findIndex(x => /(?:export\s+)?(?:async\s+)?function\s+badges\b|\bbadges\s*=\s*(?:async\s*)?\(/.test(x.mask));
      if (startIdx < 0) return cannot(api, 0, 'api.js has no badges() place');
      const block = findBlockFromLine(cl, startIdx);
      if (!block) return cannot(api, cl[startIdx].line, 'api.js badges() block could not be delimited');
      const inBlock = hit => hit.idx >= block.start && hit.idx <= block.end;
      const dataHits = scan(api, [
        { field: 'mask', re: /\bsummary\.sections\b|\bsummary\s*\??\.\s*sections\b|\bsections\s*=/ },
        { field: 'code', re: /hub\.summary|hub\/summary[^\n]*\bsections\b/ },
      ]).filter(inBlock);
      const guarded = scan(api, [
        { field: 'code', re: /\bMODE\s*(?:!==|===)\s*['"]live['"]/ },
        { field: 'mask', re: /\bapi\.isLive\b|\bisLive\b/ },
      ]).some(inBlock);
      const literals = scan(api, /yourTurn\s*:\s*\d+|approvals\s*:\s*\d+|newLeads\s*:\s*\d+/).filter(inBlock);
      if (dataHits.length && guarded) return reads(api, dataHits[0].line, 'live badges read hub/summary sections; fixture counts only non-live fallback');
      if (dataHits.length && !literals.length) return reads(api, dataHits[0].line, 'badge counts read from hub/summary sections inside badges()');
      if (dataHits.length && literals.length) return cannot(api, dataHits[0].line, 'badges() has both data read and fixed counts without a mode guard');
      if (literals.length) return fixed(api, literals[0].line, 'badge counts fixed literals; no tied hub/summary.badges read');
      return gone(api, cl[startIdx].line, 'badges() place found but no fixed counts or data read');
    },
  },
  {
    id: 'D14',
    run() {
      const payments = file('payments.js');
      const live = file('home-live.js');
      const entries = [payments, live].filter(Boolean);
      if (!entries.length) return cannot(null, 0, 'no payments.js/home-live.js');
      const preferredRe = /money\s*=\s*usd\b|\busd\s*\(|toLocaleString\(\s*['"]en-(?:US|CA)['"]\s*\)|['"]en-CA['"]|['"]\$['"]/;
      const anchorRe = /\bIntl\.NumberFormat\b|\btoLocaleString\b|\btoLocaleDateString\b|\bmoney\s*=|\bfunction\s+money\b|\bexport\s+(?:const|function)\s+money\b|\busd\b/;
      const places = [];
      const preferred = [];
      const dataHits = [];
      for (const entry of entries) {
        const cl = viewOf(entry);
        cl.forEach((x, idx) => {
          const place = { entry, cl, idx, line: x.line };
          if (preferredRe.test(x.code)) preferred.push(place);
          if (preferredRe.test(x.code) || anchorRe.test(x.mask) || anchorRe.test(x.code)) places.push(place);
        });
        dataHits.push(...scan(entry, [
          { field: 'mask', re: /\b(?:company|business|profile|hub|summary|cfg|config|tenant|settings)[^\n]{0,40}\b(?:currency|locale)\b|\b[A-Za-z_$][\w$]*\s*\??\.\s*(?:currency|locale)\b/i },
          { field: 'code', re: /api\.get\(\s*['"][^'"]*(?:currency|locale)[^'"]*['"]\)/i },
        ]));
      }
      const uniquePlaces = [];
      const seen = new Set();
      for (const p of places) {
        const key = `${p.entry.rel}:${p.idx}`;
        if (!seen.has(key)) { seen.add(key); uniquePlaces.push(p); }
      }
      if (!uniquePlaces.length) {
        if (dataHits.length) return cannot(dataHits[0].entry, dataHits[0].line, 'currency/locale read found but no money formatter place found');
        return cannot(null, 0, 'no fixed currency/locale formatting place found');
      }
      const tied = tiedHits(entries, uniquePlaces, dataHits);
      if (tied.length) return reads(tied[0].entry, tied[0].line, 'currency/locale read from company data near the formatter (fixed strings only fallback)');
      const anyUsd = firstHit(entries, { field: 'mask', re: /\busd\b/ });
      if ((preferred.length || anyUsd) && dataHits.length) {
        return cannot(dataHits[0].entry, dataHits[0].line, 'currency/locale read present but not tied to money formatter place');
      }
      if (preferred.length) return fixed(preferred[0].entry, preferred[0].line, 'fixed usd/$ or en-US/en-CA formatting; no tied company currency/locale read');
      if (anyUsd) return fixed(anyUsd.entry, anyUsd.line, 'fixed usd formatter; no tied company currency/locale read');
      if (dataHits.length) return cannot(dataHits[0].entry, dataHits[0].line, 'currency/locale read present but not tied to money formatter place');
      return gone(uniquePlaces[0].entry, uniquePlaces[0].line, 'money formatter place found but no fixed currency/locale formatting');
    },
  },
  {
    id: 'D15',
    run() {
      const live = file('home-live.js');
      if (!live) return cannot(null, 0, 'no home-live.js');
      const fixedHits = scan(live, /DOW_NAMES|MONTH_NAMES|getHours\(\)\s*<|toLocaleString\(\s*['"]en-US['"]|toLocaleDateString\(\s*['"]en-US['"]|Intl\.DateTimeFormat\(\s*['"]en-US['"]/);
      const anchors = scan(live, [
        { field: 'mask', re: /\bDOW_NAMES\b|\bMONTH_NAMES\b|\bgetHours\s*\(|\bIntl\.DateTimeFormat\b|\btoLocale(?:String|DateString)\b|\bgreeting\b/ },
        { field: 'code', re: /\bDOW_NAMES\b|\bMONTH_NAMES\b|\bgetHours\s*\(|\bIntl\.DateTimeFormat\b|\btoLocale(?:String|DateString)\b|\bgreeting\b/ },
      ]);
      const dataHits = scan(live, {
        field: 'mask',
        re: /\b(?:company|business|profile|settings)\s*\??\.\s*(?:timezone|timeZone|locale)\b|\.[ \t]*(?:timezone|timeZone)\b|\bIntl\.DateTimeFormat\([^)]*timeZone\b/i,
      });
      const places = [...fixedHits, ...anchors];
      if (!places.length) {
        if (dataHits.length) return cannot(live, dataHits[0].line, 'timezone/locale read found but no day/month/greeting place found');
        return cannot(live, 0, 'home-live.js has no day/month/greeting place');
      }
      const tied = tiedHits([live], places, dataHits);
      if (tied.length) return reads(live, tied[0].line, 'day/month/greeting use company timezone/locale near the greeting/formatting place');
      if (fixedHits.length && dataHits.length) return cannot(live, dataHits[0].line, 'timezone/locale read present but not tied to day/month/greeting place');
      if (fixedHits.length) return fixed(live, fixedHits[0].line, 'English day/month names, local greeting hours/en-US; no tied company timezone/locale');
      if (dataHits.length) return cannot(live, dataHits[0].line, 'timezone/locale read present but not tied to day/month/greeting place');
      return gone(live, places[0].line, 'day/month/greeting place found but no fixed day/month/greeting values');
    },
  },
  {
    id: 'D16',
    run() {
      const entries = [file('home.js'), file('home-live.js')].filter(Boolean);
      if (!entries.length) return cannot(null, 0, 'no home.js/home-live.js');
      const fixedRe = /awaiting_client\s*>\s*10\b|waiting\s*>\s*10\b|>\s*10\s*\?\s*['"]warn/;
      const anchorRe = /awaiting_client\s*>|waiting\s*>\s*[A-Za-z_$]|>\s*[A-Za-z_$][\w$]*\s*\?\s*['"]warn/;
      const fixedHits = [];
      const anchors = [];
      const dataHits = [];
      for (const entry of entries) {
        const cl = viewOf(entry);
        cl.forEach((x, idx) => {
          const place = { entry, cl, idx, line: x.line };
          if (fixedRe.test(x.code)) fixedHits.push(place);
          if (fixedRe.test(x.code) || anchorRe.test(x.mask)) anchors.push(place);
        });
        dataHits.push(...scan(entry, {
          field: 'mask',
          re: /\bsettings\s*\??\.|\bthreshold\b|\bwarn_above\b|\bwarning_above\b|\bwaiting_warn\b|\bwaiting_threshold\b|\bwarn_threshold\b|\bconfig\s*\??\./i,
        }));
      }
      const places = [...fixedHits, ...anchors];
      if (!places.length) {
        if (dataHits.length) return cannot(dataHits[0].entry, dataHits[0].line, 'threshold/settings read found but no waiting warning place found');
        return cannot(null, 0, 'no waiting warning threshold place found');
      }
      const tied = tiedHits(entries, places, dataHits);
      if (tied.length) return reads(tied[0].entry, tied[0].line, 'waiting warning threshold read from setting near the comparison (fixed 10 only fallback)');
      if (fixedHits.length && dataHits.length) return cannot(dataHits[0].entry, dataHits[0].line, 'threshold/settings read present but not tied to waiting warning place');
      if (fixedHits.length) return fixed(fixedHits[0].entry, fixedHits[0].line, 'warning threshold fixed at 10; no tied setting read');
      if (dataHits.length) return cannot(dataHits[0].entry, dataHits[0].line, 'threshold/settings read present but not tied to waiting warning place');
      return gone(places[0].entry, places[0].line, 'waiting warning place found but no fixed threshold');
    },
  },
  {
    id: 'D17',
    run() {
      const adapters = file('adapters.js');
      if (!adapters) return cannot(null, 0, 'no adapters.js');
      const fixedHits = scan(adapters, /JOB_STAGE_LABEL\s*=\s*\{|JOB_STAGE_ORDER\s*=\s*\[/);
      const anchors = scan(adapters, [
        { field: 'mask', re: /\bJOB_STAGE_LABEL\b|\bJOB_STAGE_ORDER\b/ },
        { field: 'code', re: /\bJOB_STAGE_LABEL\b|\bJOB_STAGE_ORDER\b/ },
      ]);
      const dataHits = scan(adapters, [
        { field: 'mask', re: /\bjob_schema\b|\bjobSchema\b|\bjobs?\s*\.\s*schema\b|\bpipeline_stages\b|\bjob_stages\b|\bjobStage[^\n]*schema\b|\bschema[^\n]*jobStage\b/i },
        { field: 'code', re: /api\.get\(\s*['"][^'"]*(?:job_schema|jobSchema|job\.schema|pipeline_stages|job_stages)[^'"]*['"]\)/i },
      ]);
      const places = [...fixedHits, ...anchors];
      if (!places.length) {
        if (dataHits.length) return cannot(adapters, dataHits[0].line, 'job schema read found but no job stage list place found');
        return cannot(adapters, 0, 'adapters.js has no fixed job stage place');
      }
      const tied = tiedHits([adapters], places, dataHits);
      if (tied.length) return reads(adapters, tied[0].line, 'job stages/order read from job schema near the stage list');
      if (fixedHits.length && dataHits.length) return cannot(adapters, dataHits[0].line, 'job schema read present but not tied to job stage list place');
      if (fixedHits.length) return fixed(adapters, fixedHits[0].line, 'nine job stages/order fixed in adapters; no tied job schema read');
      if (dataHits.length) return cannot(adapters, dataHits[0].line, 'job schema read present but not tied to job stage list place');
      return gone(adapters, anchors[0].line, 'job stage place found but no fixed stage list');
    },
  },
  {
    id: 'D18',
    run() {
      const ask = file('ask.js');
      if (!ask) return cannot(null, 0, 'no ask.js');
      const fixedHits = scan(ask, /const\s+stages\s*=\s*\[/);
      const anchors = scan(ask, [
        { field: 'mask', re: /\b(?:const|let|var)\s+stages\s*=/ },
        { field: 'code', re: /\b(?:const|let|var)\s+stages\s*=/ },
      ]);
      const dataHits = scan(ask, [
        { field: 'mask', re: /\bstatus_sets\b|\bstatusSets\b|\bstatus_schema\b|\bstages\s*=\s*[^\n]*(?:data|api|sets|schema)\b|\bapi\.get\([^\n]*status\b/ },
        { field: 'code', re: /api\.get\(\s*['"][^'"]*status[^'"]*['"]\)/i },
      ]);
      const places = [...fixedHits, ...anchors];
      if (!places.length) {
        if (dataHits.length) return cannot(ask, dataHits[0].line, 'request status data read found but no stages place found');
        return cannot(ask, 0, 'ask.js has no fixed request stages place');
      }
      const tied = tiedHits([ask], places, dataHits);
      if (tied.length) return reads(ask, tied[0].line, 'request stages read from status sets near the stages assignment');
      if (fixedHits.length && dataHits.length) return cannot(ask, dataHits[0].line, 'request status data read present but not tied to stages place');
      if (fixedHits.length) return fixed(ask, fixedHits[0].line, 'request stages fixed array; no tied status sets read');
      if (dataHits.length) return cannot(ask, dataHits[0].line, 'request status data read present but not tied to stages place');
      return gone(ask, anchors[0].line, 'request stages place found but no fixed stages array');
    },
  },
  {
    id: 'D19',
    run() {
      const ls = file('live-sections.js');
      if (!ls) return cannot(null, 0, 'no live-sections.js');
      const fixedHits = scan(ls, /name:\s*['"][^'"]+['"][^\n]*(?:phone|address|website)/i);
      const anchors = scan(ls, [
        { field: 'code', re: /\basync\s+business\s*\(|['"]Your business['"]|title:\s*['"]The basics['"]|\bconst\s+account\s*=\s*\{/ },
        { field: 'mask', re: /\baccount\s*=\s*\{/ },
      ]);
      const dataHits = scan(ls, [
        { field: 'mask', re: /\bcompany\s*\??\.\s*(?:schema|profile)\b|\bbusiness\s*\??\.\s*profile\b/ },
        { field: 'code', re: /api\.(?:get|request)\(\s*['"]business\.profile['"]\)|\bbusiness\.profile\b/ },
      ]);
      const places = [...fixedHits, ...anchors];
      if (!places.length) {
        if (dataHits.length) return cannot(ls, dataHits[0].line, 'business.profile read found but no profile fields place found');
        return cannot(ls, 0, 'live-sections.js has no fixed profile field place');
      }
      const tied = tiedHits([ls], places, dataHits);
      if (tied.length) return reads(ls, tied[0].line, 'business profile fields read from company record (business.profile) near the profile place');
      if (fixedHits.length && dataHits.length) return cannot(ls, dataHits[0].line, 'business.profile read present but not tied to profile field place');
      if (fixedHits.length) return fixed(ls, fixedHits[0].line, 'fixed business profile field values; no tied company schema read');
      if (dataHits.length) return cannot(ls, dataHits[0].line, 'business.profile read present but not tied to profile field place');
      return gone(ls, places[0].line, 'profile field place found but no fixed profile field values');
    },
  },
  {
    id: 'D20',
    run() {
      const payments = file('payments.js');
      const ls = file('live-sections.js');
      const entries = [payments, ls].filter(Boolean);
      if (!entries.length) return cannot(null, 0, 'no payments.js/live-sections.js');
      const fixedHits = [];
      const anchors = [];
      for (const entry of entries) {
        fixedHits.push(...scan(entry, /Stripe or similar/i));
        anchors.push(...scan(entry, [
          { field: 'code', re: /\bpayment\s+processor\b|Stripe or similar/i },
          { field: 'mask', re: /\bpayment\s+processor\b/ },
        ]));
      }
      const dataHits = payments ? scan(payments, [
        { field: 'mask', re: /\b(?:company|business|profile)\s*\??\.\s*payment[_-]?processor\b|\bpayment_processor\b|\bpaymentProcessor\b/i },
        { field: 'code', re: /api\.get\(\s*['"][^'"]*payment[_-]?processor[^'"]*['"]\)/i },
      ]) : [];
      const places = [...fixedHits, ...anchors];
      if (!places.length) {
        if (dataHits.length) return cannot(payments, dataHits[0].line, 'payment_processor read found but no processor wording place found');
        return cannot(null, 0, 'no fixed processor wording place found');
      }
      const tied = tiedHits(entries, places, dataHits);
      if (tied.length) return reads(payments, tied[0].line, 'payment processor name read from company payment_processor near the processor wording');
      if (fixedHits.length && dataHits.length) return cannot(payments, dataHits[0].line, 'payment_processor read present but not tied to processor wording place');
      if (fixedHits.length) return fixed(fixedHits[0].entry, fixedHits[0].line, 'fixed "Stripe or similar" wording; no tied company payment_processor read');
      if (dataHits.length) return cannot(payments, dataHits[0].line, 'payment_processor read present but not tied to processor wording place');
      return gone(anchors[0].entry, anchors[0].line, 'processor wording place found but no fixed processor wording');
    },
  },
  {
    id: 'D21',
    run() {
      const nav = file('nav.js');
      const foundJs = file('found.js');
      const entries = [nav, foundJs].filter(Boolean);
      if (!entries.length) return cannot(null, 0, 'no nav.js/found.js');
      const fixedNav = nav ? scan(nav, /label:\s*['"]Google Business['"]/) : [];
      const fixedFound = foundJs ? scan(foundJs, /Your Google Business listing|Google Business Rating/) : [];
      const fixedHits = [...fixedNav, ...fixedFound];
      const anchors = [];
      for (const entry of entries) {
        anchors.push(...scan(entry, [
          { field: 'code', re: /\bGoogle Business\b|found\.local/i },
          { field: 'mask', re: /\bfound\.local\b/ },
        ]));
      }
      const dataHits = [];
      for (const entry of entries) {
        dataHits.push(...scan(entry, [
          { field: 'mask', re: /\bdirectories\b|\bdirectory\b/i },
          { field: 'code', re: /api\.get\(\s*['"][^'"]*director(?:y|ies)[^'"]*['"]\)/i },
        ]));
      }
      const places = [...fixedHits, ...anchors];
      if (!places.length) {
        if (dataHits.length) return cannot(dataHits[0].entry, dataHits[0].line, 'directories read found but no Google Business place found');
        return cannot(null, 0, 'no fixed Google Business wording place found');
      }
      const tied = tiedHits(entries, places, dataHits);
      if (tied.length) return reads(tied[0].entry, tied[0].line, 'Google Business listing read from directories/company address near the listing place');
      if (fixedHits.length && dataHits.length) return cannot(dataHits[0].entry, dataHits[0].line, 'directories read present but not tied to Google Business place');
      if (fixedHits.length) return fixed(fixedHits[0].entry, fixedHits[0].line, 'fixed "Google Business" label/listing; no tied directories read');
      if (dataHits.length) return cannot(dataHits[0].entry, dataHits[0].line, 'directories read present but not tied to Google Business place');
      return gone(anchors[0].entry, anchors[0].line, 'Google Business place found but no fixed wording');
    },
  },
];

let open = 0;
let errors = 0;
let cannotTell = 0;
for (const row of ROWS) {
  let result;
  try {
    result = row.run();
    if (!result || !['FIXED', 'READS_DATA', 'GONE', 'CANNOT-TELL', 'ERROR'].includes(result.status)) {
      throw new Error(`row returned invalid status: ${result && result.status}`);
    }
  } catch (err) {
    result = error(`checker error: ${err && err.message ? err.message : String(err)}`);
  }
  if (result.status === 'FIXED') open++;
  else if (result.status === 'ERROR') errors++;
  else if (result.status === 'CANNOT-TELL') cannotTell++;
  const reason = String(result.reason || '').replace(/\s+/g, ' ').trim();
  const loc = result.file && result.file !== '-' ? `${result.file}:${result.line || 0}` : '-:0';
  console.log(`${row.id} ${result.status} ${loc} ${reason}`);
}
console.log(`open: ${open}`);
process.exitCode = open === 0 && errors === 0 && cannotTell === 0 ? 0 : 1;
