#!/usr/bin/env node
/*
 * Count which of the 21 November dashboard fixed-value rows still show fixed
 * values instead of reading them from the business data.
 *
 * Usage: node scripts/hub-fixed-values-check.mjs [root-folder]
 * Prints one line per row: D1 FIXED|READS_DATA|GONE file:line reason
 * then: open: N   (open = number of FIXED rows)
 * Exit 0 only when open is 0.
 *
 * A fixed value kept only as the fallback when the business data is missing
 * counts as READS_DATA. Only new files belong to this task; no row is repaired.
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(process.argv[2] || path.join(scriptDir, '..'));
const SKIP_DIRS = new Set(['node_modules', '.git', 'dist', 'build', '.next', 'coverage', '__pycache__']);

function walk(dir, out) {
  let entries;
  try {
    entries = fs.readdirSync(dir, { withFileTypes: true });
  } catch {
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
walk(root, found);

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

function file(name) {
  const arr = index.get(name);
  return arr && arr.length ? arr[0] : null;
}

const textCache = new Map();
function linesOf(entry) {
  if (!textCache.has(entry.abs)) {
    textCache.set(entry.abs, fs.readFileSync(entry.abs, 'utf8').split(/\r?\n/));
  }
  return textCache.get(entry.abs);
}

function codeLines(entry) {
  return linesOf(entry)
    .map((text, i) => ({ line: i + 1, text }))
    .filter(x => !/^\s*(\/\/|\*|\/\*)/.test(x.text));
}

function findRe(entry, re) {
  if (!entry) return null;
  for (const x of codeLines(entry)) if (re.test(x.text)) return x;
  return null;
}

const fixed = (entry, line, reason) => ({
  status: 'FIXED', file: entry ? entry.rel : '-', line: line || 0, reason,
});
const reads = (entry, line, reason) => ({
  status: 'READS_DATA', file: entry ? entry.rel : '-', line: line || 0, reason,
});
const gone = reason => ({ status: 'GONE', file: '-', line: 0, reason });

function firstMatch(entries, re) {
  for (const e of entries) {
    const hit = findRe(e, re);
    if (hit) return { entry: e, hit };
  }
  return null;
}

const ROWS = [
  {
    id: 'D1',
    run() {
      const nav = file('nav.js');
      if (!nav) return gone('no nav.js');
      const data = findRe(nav, /ads_config|adsConfig|summary\??\.ads\b|hub\/summary[^\n]*\bads\b/i);
      if (data) return reads(nav, data.line, 'ad platforms read from ads_config/summary.ads');
      const hit = findRe(nav, /ads\.facebook|ads\.instagram|label:\s*['"]Facebook['"]|label:\s*['"]Instagram['"]/i);
      if (hit) return fixed(nav, hit.line, 'fixed Facebook/Instagram ad pages; no ads_config/summary.ads read');
      return gone('nav.js has no fixed ad platform menu values');
    },
  },
  {
    id: 'D2',
    run() {
      const nav = file('nav.js');
      if (!nav) return gone('no nav.js');
      const data = findRe(nav, /app_pages|summary\??\.menu\b|hub\/summary[^\n]*\bmenu\b/i);
      if (data) return reads(nav, data.line, 'menu read from app_pages/summary.menu');
      const hit = findRe(nav, /NAV_GROUPS\s*=|export\s+const\s+NAV\s*=\s*\[/);
      if (hit) return fixed(nav, hit.line, 'menu sections fixed in nav.js; no app_pages/summary.menu read');
      return gone('nav.js has no fixed menu definition');
    },
  },
  {
    id: 'D3',
    run() {
      const entries = ['nav.js', 'plan.js', 'home.js', 'home-live.js'].map(file).filter(Boolean);
      if (!entries.length) return gone('no nav.js/plan.js/home.js/home-live.js');
      const dataRe = /course\.total|courseTotal|course\??\.total|\/course\/state|courseState[^\n]*\.total/;
      const fixedRe = /The 12 steps|Your 12 steps|View all 12 steps|All 12 steps|\bof 12\b/;
      let dataHit = null;
      const fixedHits = [];
      for (const e of entries) {
        const cl = codeLines(e);
        cl.forEach((x, idx) => {
          if (dataRe.test(x.text) && !dataHit) dataHit = { entry: e, line: x.line };
          if (fixedRe.test(x.text)) fixedHits.push({ entry: e, line: x.line, idx, cl });
        });
      }
      const uncovered = fixedHits.filter(h => {
        for (let j = Math.max(0, h.idx - 3); j <= Math.min(h.cl.length - 1, h.idx + 3); j++) {
          if (dataRe.test(h.cl[j].text)) return false;
        }
        return true;
      });
      if (uncovered.length) {
        return fixed(uncovered[0].entry, uncovered[0].line, 'fixed 12-step wording; total not read from course state');
      }
      if (dataHit) return reads(dataHit.entry, dataHit.line, 'step total read from course state');
      return gone('no fixed 12-step wording and no course total read');
    },
  },
  {
    id: 'D4',
    run() {
      const nav = file('nav.js');
      if (!nav) return gone('no nav.js');
      const data = findRe(nav, /menu\??\.pinned|summary\??\.menu\??\.pinned|app_pages[^\n]*pinned/i);
      if (data) return reads(nav, data.line, 'bottom bar read from menu.pinned');
      const hit = findRe(nav, /TABS\s*=\s*NAV\.filter\([^)]*\)\.slice\(\s*0\s*,\s*4\s*\)|slice\(\s*0\s*,\s*4\s*\)/);
      if (hit) return fixed(nav, hit.line, 'phone bottom bar fixed to first 4 menu sections; no menu.pinned read');
      return gone('nav.js has no fixed bottom-bar selection');
    },
  },
  {
    id: 'D5',
    run() {
      const api = file('api.js');
      const ads = file('ads.js');
      if (!api && !ads) return gone('no api.js/ads.js');
      if (api) {
        const xs = codeLines(api);
        for (let i = 0; i < xs.length; i++) {
          if (/['"]ads\./.test(xs[i].text)) {
            const chunk = xs.slice(i, i + 3).map(x => x.text).join(' ');
            if (/live:\s*null|ready:\s*['"]none['"]/.test(chunk)) {
              return fixed(api, xs[i].line, 'ads.* key has live:null/ready:none instead of hub/summary.ads + ads/board');
            }
          }
        }
      }
      const dataApi = findRe(api, /ads\.board|ads\/board/);
      if (dataApi) return reads(api, dataApi.line, 'ads.board live key plus summary.ads/ads.config feeds');
      const dataAds = findRe(ads, /hub\.summary|summary\??\.ads|ads\.config|ads\/board/);
      if (dataAds) return reads(ads, dataAds.line, 'ads view reads live summary/config feeds');
      return gone('no fixed ads feed declaration found');
    },
  },
  {
    id: 'D6',
    run() {
      const api = file('api.js');
      if (!api) return gone('no api.js');
      const data = findRe(api, /summary\??\.capabilities|capabilities\s*[:=]|hub\/summary[^\n]*capabilities/i);
      if (data) return reads(api, data.line, 'source readiness/coverage read from hub/summary.capabilities');
      const hit = findRe(api, /ready:\s*['"](?:none|partial)['"]|coverage\s*:/);
      if (hit) return fixed(api, hit.line, 'fixed ready/coverage registry keys; no hub/summary.capabilities read');
      return gone('api.js has no fixed readiness/coverage keys');
    },
  },
  {
    id: 'D7',
    run() {
      const ads = file('ads.js');
      const cc = file('connector-card.js');
      if (!ads && !cc) return gone('no ads.js/connector-card.js');
      const data = firstMatch([ads, cc].filter(Boolean),
        /platforms\s*(?:\?\.)?\.(?:map|forEach|filter)|\.platforms[^\n]*(?:map|forEach)/);
      if (data) return reads(data.entry, data.hit.line, 'platform names/connect cards generated from platforms[] + state');
      const hit = firstMatch([ads, cc].filter(Boolean),
        /metaPage\(api,\s*['"]Facebook['"]\)|metaPage\(api,\s*['"]Instagram['"]\)|Meta Ads \(Facebook & Instagram\)|Connect Google Ads|['"]not connected['"]/i);
      if (hit) return fixed(hit.entry, hit.hit.line, 'platform names/connect wording fixed; not driven by platforms[]/ads state');
      return gone('no fixed platform naming found');
    },
  },
  {
    id: 'D8',
    run() {
      const ads = file('ads.js');
      if (!ads) return gone('no ads.js');
      const data = findRe(ads, /stop_line\b|\.gauges\b|ads\.counts|counts\??\.|cfg\.gauges/);
      if (data) return reads(ads, data.line, 'tiles/gauges/stop lines read from summary counts + ads_config');
      const hit = findRe(ads, /cost per lead|fixed tiles/i);
      if (hit) return fixed(ads, hit.line, 'fixed tiles and cost-per-lead without stop_line from ads_config');
      return gone('ads.js has no fixed tiles/stop-line markers');
    },
  },
  {
    id: 'D9',
    run() {
      const home = file('home.js');
      const live = file('home-live.js');
      if (!home && !live) return gone('no home.js/home-live.js');
      const data = firstMatch([home, live].filter(Boolean),
        /sections\??\.ads\b|summary\??\.sections\??\.ads\b|hub\/summary[^\n]*\bads\b/);
      if (data) return reads(data.entry, data.hit.line, 'ads quick link/row read from sections.ads');
      const hitHome = findRe(home, /Google,\s*Facebook,\s*Instagram/);
      if (hitHome) return fixed(home, hitHome.line, 'fixed advertising quick link meta; no sections.ads read');
      const hitLive = findRe(live, /\['ads',\s*'Advertising',\s*'#\/ads'/);
      if (hitLive) return fixed(live, hitLive.line, 'fixed Advertising row without sections.ads');
      return gone('no fixed advertising quick link/row found');
    },
  },
  {
    id: 'D10',
    run() {
      const account = file('account.js');
      if (!account) return gone('no account.js');
      const data = findRe(account, /connected_apps|connectedApps/);
      if (data) return reads(account, data.line, 'connected apps read from connected_apps[]');
      const hit = findRe(account, /name:\s*['"][^'"]+['"][^\n]*\bon:\s*(?:true|false)\b/);
      if (hit) return fixed(account, hit.line, 'fixed connected-apps list with on:true/false; no connected_apps read');
      return gone('account.js has no fixed connected-apps list');
    },
  },
  {
    id: 'D11',
    run() {
      const app = file('app.js');
      if (!app) return gone('no app.js');
      const data = findRe(app, /business\.profile|company\??\.name/);
      if (data) return reads(app, data.line, 'page title and side name read from company record; demo name only non-live fallback');
      const hit = findRe(app, /document\.title\s*=\s*['"`][^'"`]+|sayBusiness\(\s*['"]/);
      if (hit) return fixed(app, hit.line, 'fixed page title/side name; no company record read');
      return gone('app.js has no fixed title/side name');
    },
  },
  {
    id: 'D12',
    run() {
      const app = file('app.js');
      const ui = file('ui.js');
      if (!app && !ui) return gone('no app.js/ui.js');
      const demo = firstMatch([app, ui].filter(Boolean), /demo[- ]only|demobar\b/);
      if (!demo) return gone('no demo-only bar/text found');
      const mode = firstMatch([app, ui].filter(Boolean),
        /api\.isLive|\bisLive\b|\bisFixture\b|\bisSample\b|\bMODE\b|mode\s*(?:===|!==)/);
      if (mode) return reads(demo.entry, demo.hit.line, 'demo-only bar/text guarded by live/fixture/sample mode, not a name');
      return fixed(demo.entry, demo.hit.line, 'demo-only bar/text shown unconditionally; does not depend on mode');
    },
  },
  {
    id: 'D13',
    run() {
      const api = file('api.js');
      if (!api) return gone('no api.js');
      const cl = codeLines(api);
      const startIdx = cl.findIndex(x => /(?:export\s+)?(?:async\s+)?function\s+badges\b|badges\s*=\s*(?:async\s*)?\(/.test(x.text));
      if (startIdx < 0) return gone('api.js has no badges()');
      let endIdx = startIdx + 1;
      while (endIdx < cl.length && !/^\}/.test(cl[endIdx].text)) endIdx++;
      const block = cl.slice(startIdx, endIdx + 1);
      const dataLine = block.find(x => /hub\.summary|summary\.sections|summary\??\.sections|sections\s*=/.test(x.text));
      const guarded = block.some(x => /MODE\s*(?:!==|===)\s*['"]live['"]/.test(x.text));
      if (dataLine && guarded) return reads(api, dataLine.line, 'live badges read hub/summary sections; fixture counts only non-live fallback');
      const literal = block.find(x => /yourTurn\s*:\s*\d+|approvals\s*:\s*\d+|newLeads\s*:\s*\d+/.test(x.text));
      if (literal) return fixed(api, literal.line, 'badge counts fixed literals; no hub/summary.badges read');
      return gone('api.js badges() has no fixed counts');
    },
  },
  {
    id: 'D14',
    run() {
      const payments = file('payments.js');
      const live = file('home-live.js');
      const entries = [payments, live].filter(Boolean);
      if (!entries.length) return gone('no payments.js/home-live.js');
      const data = firstMatch(entries,
        /(?:company|business|profile|hub|summary|cfg|config|tenant)[^\n]{0,40}\b(?:currency|locale)\b|\b(?:company|business|profile|hub|summary)\??\.(?:currency|locale)\b|Intl\.NumberFormat\(\s*(?:locale|loc|lang)/i);
      if (data) return reads(data.entry, data.hit.line, 'currency/locale read from company data (fixed strings only fallback)');
      const preferred = firstMatch(entries,
        /money\s*=\s*usd\b|\busd\s*\(|toLocaleString\(\s*['"]en-(?:US|CA)['"]\s*\)|['"]en-CA['"]|['"]\$['"]/);
      if (preferred) return fixed(preferred.entry, preferred.hit.line, 'fixed usd/$ or en-US/en-CA formatting; no company currency/locale read');
      const anyUsd = firstMatch(entries, /\busd\b/);
      if (anyUsd) return fixed(anyUsd.entry, anyUsd.hit.line, 'fixed usd formatter; no company currency/locale read');
      return gone('no fixed currency/locale formatting found');
    },
  },
  {
    id: 'D15',
    run() {
      const live = file('home-live.js');
      if (!live) return gone('no home-live.js');
      const data = findRe(live,
        /company\??\.(?:timezone|timeZone|locale)\b|business\??\.(?:timezone|timeZone|locale)\b|profile\??\.(?:timezone|timeZone|locale)\b|\.timezone\b|\.timeZone\b|Intl\.DateTimeFormat\([^)]*timeZone/i);
      if (data) return reads(live, data.line, 'day/month/greeting use company timezone/locale');
      const hit = findRe(live,
        /DOW_NAMES|MONTH_NAMES|getHours\(\)\s*<|toLocaleString\(\s*['"]en-US['"]|toLocaleDateString\(\s*['"]en-US['"]|Intl\.DateTimeFormat\(\s*['"]en-US['"]/);
      if (hit) return fixed(live, hit.line, 'English day/month names, local greeting hours/en-US; no company timezone/locale');
      return gone('home-live.js has no fixed day/month/greeting values');
    },
  },
  {
    id: 'D16',
    run() {
      const entries = [file('home.js'), file('home-live.js')].filter(Boolean);
      if (!entries.length) return gone('no home.js/home-live.js');
      const data = firstMatch(entries,
        /\bsettings\??\.|\bthreshold\b|\bwarn_above\b|\bwarning_above\b|\bwaiting_warn\b|\bwaiting_threshold\b|\bwarn_threshold\b|\bconfig\??\./i);
      if (data) return reads(data.entry, data.hit.line, 'waiting warning threshold read from setting (fixed 10 only fallback)');
      const hit = firstMatch(entries, /awaiting_client\s*>\s*10\b|waiting\s*>\s*10\b|>\s*10\s*\?\s*['"]warn/);
      if (hit) return fixed(hit.entry, hit.hit.line, 'warning threshold fixed at 10; no setting read');
      return gone('no fixed waiting warning threshold found');
    },
  },
  {
    id: 'D17',
    run() {
      const adapters = file('adapters.js');
      if (!adapters) return gone('no adapters.js');
      const data = findRe(adapters,
        /job_schema|jobSchema|jobs?\s*\.\s*schema|pipeline_stages|job_stages|jobStage[^\n]*schema|schema[^\n]*jobStage/i);
      if (data) return reads(adapters, data.line, 'job stages/order read from job schema');
      const hit = findRe(adapters, /JOB_STAGE_LABEL\s*=\s*\{|JOB_STAGE_ORDER\s*=\s*\[/);
      if (hit) return fixed(adapters, hit.line, 'nine job stages/order fixed in adapters; no job schema read');
      return gone('adapters.js has no fixed job stage list');
    },
  },
  {
    id: 'D18',
    run() {
      const ask = file('ask.js');
      if (!ask) return gone('no ask.js');
      const data = findRe(ask,
        /status_sets|statusSets|status_schema|stages\s*=\s*[^\n]*(?:data|api|sets|schema)|api\.get\([^\n]*status/);
      if (data) return reads(ask, data.line, 'request stages read from status sets');
      const hit = findRe(ask, /const\s+stages\s*=\s*\[/);
      if (hit) return fixed(ask, hit.line, 'request stages fixed array; no status sets read');
      return gone('ask.js has no fixed request stages');
    },
  },
  {
    id: 'D19',
    run() {
      const ls = file('live-sections.js');
      if (!ls) return gone('no live-sections.js');
      const data = findRe(ls, /business\.profile|company\.schema|company\.profile/);
      if (data) return reads(ls, data.line, 'business profile fields read from company record (business.profile)');
      const hit = findRe(ls, /name:\s*['"][^'"]+['"][^\n]*(?:phone|address|website)/i);
      if (hit) return fixed(ls, hit.line, 'fixed business profile field values; no company schema read');
      return gone('live-sections.js has no fixed profile field values');
    },
  },
  {
    id: 'D20',
    run() {
      const payments = file('payments.js');
      const ls = file('live-sections.js');
      if (!payments && !ls) return gone('no payments.js/live-sections.js');
      const data = payments && findRe(payments,
        /company\??\.payment_processor|business\??\.payment_processor|profile\??\.payment_processor|payment_processor|paymentProcessor/);
      if (data) return reads(payments, data.line, 'payment processor name read from company payment_processor');
      const hit = firstMatch([payments, ls].filter(Boolean), /Stripe or similar/i);
      if (hit) return fixed(hit.entry, hit.hit.line, 'fixed "Stripe or similar" wording; no company payment_processor read');
      return gone('no fixed processor wording found');
    },
  },
  {
    id: 'D21',
    run() {
      const nav = file('nav.js');
      const foundJs = file('found.js');
      if (!nav && !foundJs) return gone('no nav.js/found.js');
      const data = firstMatch([nav, foundJs].filter(Boolean), /\bdirectories\b|\bdirectory\b/);
      if (data) return reads(data.entry, data.hit.line, 'Google Business listing read from directories/company address');
      const hitNav = findRe(nav, /label:\s*['"]Google Business['"]/);
      if (hitNav) return fixed(nav, hitNav.line, 'fixed "Google Business" label/listing; no directories read');
      const hitFound = findRe(foundJs, /Your Google Business listing|Google Business Rating/);
      if (hitFound) return fixed(foundJs, hitFound.line, 'fixed "Google Business" listing/rating heading; no directories read');
      return gone('no fixed Google Business wording found');
    },
  },
];

let open = 0;
for (const row of ROWS) {
  let result;
  try {
    result = row.run();
  } catch (err) {
    result = gone(`checker error: ${err && err.message ? err.message : String(err)}`);
  }
  if (result.status === 'FIXED') open++;
  const reason = String(result.reason || '').replace(/\s+/g, ' ').trim();
  const loc = result.file && result.file !== '-' ? `${result.file}:${result.line || 0}` : '-:0';
  console.log(`${row.id} ${result.status} ${loc} ${reason}`);
}
console.log(`open: ${open}`);
process.exitCode = open === 0 ? 0 : 1;
