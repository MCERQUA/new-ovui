// Pressing stop while a run refuses to end must tell the owner, through the notice the page
// already has, that the last answer is still running. The real page, stop handler and UI module
// are run over the harness page with the server's abort answer held back until the test answers.
//   node tests/js/stop-still-running.test.js
const assert = require('assert');
const { makeApp, check, finish } = require('./app-harness.js');

const LINE = 'The last answer could not be stopped and is still running.';

function stopWith(answer) {
    const app = makeApp();
    app.other = (url) => {
        if (String(url).includes('/api/conversation/abort')) {
            return Promise.resolve({
                ok: true, status: 200,
                json: async () => answer,
            });
        }
        return undefined;
    };
    app.cm._voiceActive = true;
    app.cm._fetchAbortController = { abort() {} };
    app.cm.stopVoiceInput();
    return app;
}

(async () => {
    await check('stop with still_running shows the line in the existing notice', async () => {
        const app = stopWith({ ok: true, aborted: false, asked: 1, confirmed: 0, still_running: true });
        await app.settle();
        const note = app.doc.getElementById('error-message');
        assert.strictEqual(note.textContent, LINE);
        assert.ok(note.classList.contains('visible'), 'the existing notice is not visible');
    });

    await check('stop with every run stopped leaves the notice alone', async () => {
        const app = stopWith({ ok: true, aborted: true, asked: 1, confirmed: 1, still_running: false });
        await app.settle();
        const note = app.doc.getElementById('error-message');
        assert.strictEqual(note.textContent, '');
        assert.ok(!note.classList.contains('visible'));
    });

    await check('stop with nothing running and nothing stopped leaves the notice alone', async () => {
        const app = stopWith({ ok: true, aborted: false, asked: 1, confirmed: 0, still_running: false });
        await app.settle();
        const note = app.doc.getElementById('error-message');
        assert.strictEqual(note.textContent, '');
        assert.ok(!note.classList.contains('visible'));
    });

    await finish();
})();
