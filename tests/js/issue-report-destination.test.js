const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const web = name => fs.readFileSync(path.join(__dirname, '../../web', name), 'utf8');
const src = web('main.js').split('// ===== ISSUE REPORTER =====')[1].split('// ===== AUTH MODULE =====')[0];
async function check(destination, stale = false) {
    const fields = {};
    const window = {};
    let sent;
    const get = id => fields[id] ??= {style: {}};
    vm.runInNewContext(src, {
        window, document: {getElementById: id => stale && id === 'irm-destination' ? null : get(id)}, navigator: {platform: 'test', userAgent: ''},
        localStorage: {getItem() {}}, location: {pathname: '/'}, setTimeout() {},
        async fetch(url, options) {
            assert.equal(url, '/api/report-issue');
            if (options?.method === 'POST') {
                sent = JSON.parse(options.body);
                return {ok: true, json: async () => ({ok: true, message: 'Saved on this server only.'})};
            }
            assert.equal(get('irm-submit-btn').disabled, true);
            return {ok: true, json: async () => ({destination})};
        },
    });
    await window.IssueReporter.open();
    assert.match(web('ui/AppShell.js'), /id="irm-destination"/);
    if (!stale) assert.ok(get('irm-destination').textContent.includes(destination || 'this server only'));
    assert.equal(get('irm-submit-btn').disabled, false);
    get('irm-description').value = 'Issue';
    await window.IssueReporter.submit();
    assert.equal(sent.destination, destination);
    assert.equal(get('irm-status').textContent, 'Saved on this server only.');
}
Promise.all([check('', true), check(''), check('https://feedback.example.org')]).catch(err => {
    console.error(err.message.slice(0, 150));
    process.exitCode = 1;
});
