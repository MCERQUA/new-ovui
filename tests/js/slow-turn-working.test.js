// slow-turn-working.test.js: a slow model that says nothing for the first stretch is shown as working
//
//   node tests/js/slow-turn-working.test.js
//   APP_SRC=/path/to/another/app.js node tests/js/slow-turn-working.test.js
//
// 2026-12-28: with a slow model the first turn of a new install said nothing for
// 45 seconds and ended as a deferred turn without any sound. After the turn has
// run 8 seconds with no agent words, the server emits a `working` event and the
// page shows a "Working..." sign. It is a page state only (never
// spoken, no canned sentence) and it stays through a deferred end until the
// late answer arrives by push.
'use strict';
const assert = require('assert');
const { makeApp, check, finish } = require('./app-harness.js');

const appWith = (answers) => {
    const chip = { text: null, show(_icon, text) { this.text = text; }, hide() { this.text = null; }, handleTag() {}, handleAction() {}, setSpeaking() {} };
    const app = makeApp({ browser: { isNewProactivePush: () => true, AgentActivityChip: chip } });
    app.chip = chip;
    app.answers = [answers];
    return app;
};
const sign = (app) => app.chip.text;   // the small activity sign the app already has

check('a slow turn shows the page state at 8 s, keeps it through a deferred end, and clears it for the late push at 60 s', async () => {
    const app = appWith([
        5000, { type: 'heartbeat', elapsed: 5 },            // t = 5 s: still silent, no notice yet
        3000, { type: 'working', elapsed: 8 },              // t = 8 s: the notice window is reached
        37000, { type: 'text_done', response: '', deferred: true, actions: [] },  // t = 45 s: turn ends deferred
        { type: 'no_audio', deferred: true },
        'end',
    ]);
    const turn = app.type('what is the weather like');

    await app.advance(5500);
    await app.advance(3000);
    const shown = sign(app);
    assert.ok(shown, 'the working state must be visible after 8 s of silence');
    assert.match(shown, /Working/);
    assert.match(shown, /8s/);

    // Nothing is spoken and no reply text is invented while waiting.
    assert.deepStrictEqual(app.spoken, []);
    assert.ok(!app.bubbles().some((t) => /working/i.test(t)), 'no canned reply in the transcript');

    // The deferred end and no_audio close the stream quietly; the state stays up.
    await app.advance(40000);
    await turn;
    await app.advance(100);
    assert.strictEqual(app.bubbles().filter((t) => /working/i.test(t)).length, 0);
    assert.ok(sign(app), 'the working state must stay through the deferred end');

    // The late answer arrives on the push channel at 60 s.
    await app.advance(15000);
    app.cm.handleMessage({ type: 'proactive_message', id: 'late-1', text: 'It is sunny today.' });
    await app.advance(50);
    assert.strictEqual(sign(app), null, 'the late push answer clears the working state');
    assert.ok(app.bubbles().some((t) => t.includes('It is sunny today.')), 'the late answer is shown');
});

check('the first words of the agent clear the working state before the turn ends', async () => {
    const app = appWith([
        1000, { type: 'working', elapsed: 8 },
        500, { type: 'delta', text: 'Hello there.' },
        { type: 'text_done', response: 'Hello there.', actions: [] },
        { type: 'no_audio' },
        'end',
    ]);
    const turn = app.type('hello');
    await app.advance(1200);
    assert.ok(sign(app), 'working state visible before the first word');
    await app.advance(500);
    assert.strictEqual(sign(app), null, 'the first delta hides the working state');
    await turn;
    await app.advance(100);
    assert.ok(app.bubbles().some((t) => t.includes('Hello there.')));
});

check('an answer that never comes does not leave the sign up for ever', async () => {
    const app = appWith([8000, { type: 'working', elapsed: 8 }, 1000, { type: 'text_done', response: '', deferred: true, actions: [] }, { type: 'no_audio', deferred: true }, 'end']);
    const turn = app.type('hello');
    await app.advance(9500); await turn;
    assert.ok(sign(app), 'still working');
    await app.advance(601000);
    assert.strictEqual(sign(app), null);
});

finish();
