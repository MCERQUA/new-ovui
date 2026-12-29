const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const html = fs.readFileSync(path.join(__dirname, '../../plugins/websites/pages/website-setup.html'), 'utf8');
const fn = html.match(/function getDevUrl\(\)\{[\s\S]*?\n\}/)[0];
function preview(hostname) {
  return vm.runInNewContext(fn + '\ngetDevUrl()', {window: {location: {hostname}}});
}
assert.equal(preview('shop.team.example.org'), 'https://dev-shop.team.example.org');
for (const host of ['example.org', 'localhost', '127.0.0.1', '[::1]', 'shop.localhost']) {
  assert.equal(preview(host), '');
}
