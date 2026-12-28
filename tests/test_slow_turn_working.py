"""
Slow-turn visible working state (host 2026-12-28).

A slow model can take tens of seconds on the first turn of an install. The
page used to show nothing for that whole time and then the turn ended as a
deferred `text_done` with no sound.

Rule: once a turn has run WORKING_NOTICE_S (8 s) with no agent words yet, the
app emits one `working` event so the page can show a visible "Working on it"
state. It is a page state only: no speech, no canned sentence (NO FAKE
REPLIES, Mike 2026-10-20), and the deferred turn still ends silently as in
tests/test_deferred_text_done.py. The page keeps the state until the late
answer arrives by push.

Controls: if the agent speaks before the notice window, no `working` event is
emitted; non-speech events (tool actions) streaming during the wait do not
suppress the notice.
"""

import json
import os
import time

import pytest

import app.talk.conversation as conv
from tests.test_deferred_text_done import app_client, spies  # noqa: F401  (fixtures)


class _TimedGateway:
    """Scripted gateway: puts (delay_before_s, event) pairs on the queue."""

    def __init__(self, script):
        self.script = script
        self.calls = []

    def is_configured(self):
        return True

    def get(self, gateway_id=None):
        return None

    def stream_to_queue(self, event_queue, message, session_key,
                        captured_actions=None, **kwargs):
        self.calls.append(message)
        for delay, evt in self.script:
            if delay:
                time.sleep(delay)
            event_queue.put(evt)


def _timed_stream(client, monkeypatch, gw, message='what is the weather like'):
    """Stream a turn unbuffered; return [(seconds_since_start, event), ...]."""
    monkeypatch.setattr(conv, 'gateway_manager', gw)
    t0 = time.monotonic()
    resp = client.post('/api/conversation?stream=1', buffered=False,
                       json={'message': message, 'tts_provider': 'groq'})
    assert resp.status_code == 200
    buf = b''
    out = []
    for chunk in iter(resp.response):
        if not chunk:
            continue
        buf += chunk if isinstance(chunk, bytes) else chunk.encode()
        while b'\n' in buf:
            line, buf = buf.split(b'\n', 1)
            if line.strip():
                out.append((time.monotonic() - t0, json.loads(line)))
    resp.close()
    return out


def test_default_notice_is_eight_seconds():
    if os.environ.get('VOICE_WORKING_NOTICE_S'):
        pytest.skip('VOICE_WORKING_NOTICE_S overrides the default in this environment')
    assert conv.WORKING_NOTICE_S == 8.0


def test_silent_turn_emits_working_once_then_ends_deferred(
        app_client, monkeypatch, spies):  # noqa: F811
    # Scale 8 s down to test time; the gateway stays silent past the deadline
    # and then ends the turn on purpose (deferred, as a slow model does).
    monkeypatch.setattr(conv, 'WORKING_NOTICE_S', 0.35)
    gw = _TimedGateway([
        (0.03, {'type': 'handshake', 'ms': 3}),
        (0.95, {'type': 'text_done', 'response': '', 'deferred': True, 'actions': []}),
    ])
    timed = _timed_stream(app_client, monkeypatch, gw)
    events = [e for _, e in timed]
    types_ = [e.get('type') for e in events]

    assert len(gw.calls) == 1
    assert types_.count('working') == 1, types_
    wi = types_.index('working')
    working = events[wi]
    assert working.get('elapsed') in (0, 1), working  # int(trunc) of ~0.35 s
    # Timings are relative to the turn itself: the handshake is the first
    # event and marks the stream start (request setup before it varies).
    assert types_[0] == 'handshake', types_
    base = timed[0][0]
    # Arrives at the notice deadline, not at the 10 s heartbeat or the reply.
    assert timed[wi][0] - base >= 0.30, 'working arrived too early: %.3fs' % (timed[wi][0] - base)
    assert timed[wi][0] - base < 0.85, 'working arrived too late: %.3fs' % (timed[wi][0] - base)
    # ... and before the deferred end of the turn.
    assert 'text_done' in types_
    di = types_.index('text_done')
    assert wi < di
    assert timed[di][0] - base >= 0.85

    # Page state only: nothing said, no fake text, no TTS.
    assert 'delta' not in types_
    assert 'text_interim' not in types_
    assert 'audio' not in types_
    assert spies['tts'] == []
    assert spies['saved'] == []
    assert [r for r in spies['logged'] if r[0] == 'assistant'] == []

    # The deferred end is unchanged (same shape as test_deferred_text_done).
    assert events[di]['response'] == ''
    assert events[di]['deferred'] is True
    assert any(e.get('type') == 'no_audio' and e.get('deferred') for e in events)
    assert [r for r in spies['metrics'] if r.get('deferred') == 1]

    # No canned sentence anywhere on the wire.
    body = json.dumps(events).lower()
    for filler in ('working on it', 'still working on that', 'one moment',
                   'here you go', 'took a bit longer', 'hang on'):
        assert filler not in body, filler


def test_agent_words_before_notice_emit_no_working_event(
        app_client, monkeypatch, spies):  # noqa: F811
    monkeypatch.setattr(conv, 'WORKING_NOTICE_S', 0.35)
    gw = _TimedGateway([
        (0.02, {'type': 'handshake', 'ms': 3}),
        (0.05, {'type': 'delta', 'text': 'Hello there.'}),
        (0.6, {'type': 'text_done', 'response': 'Hello there.', 'actions': []}),
    ])
    timed = _timed_stream(app_client, monkeypatch, gw)
    types_ = [e.get('type') for _, e in timed]
    assert 'working' not in types_, types_
    assert 'delta' in types_
    assert 'text_done' in types_
    assert spies['tts']  # the real reply is spoken as before


def test_non_speech_tool_events_do_not_hide_the_working_notice(
        app_client, monkeypatch, spies):  # noqa: F811
    """A slow turn may stream tool actions without saying anything yet."""
    monkeypatch.setattr(conv, 'WORKING_NOTICE_S', 0.2)
    script = [
        (0.02, {'type': 'handshake', 'ms': 3}),
    ]
    # Tool action events keep arriving every 30 ms across the notice deadline.
    for i in range(14):
        script.append((0.03, {
            'type': 'action',
            'action': {'type': 'tool', 'phase': 'start', 'name': 'exec',
                       'sessionKey': 'agent:main:main'},
        }))
    script.append((0.1, {
        'type': 'text_done', 'response': '', 'deferred': True, 'actions': []}))
    gw = _TimedGateway(script)
    timed = _timed_stream(app_client, monkeypatch, gw)
    events = [e for _, e in timed]
    types_ = [e.get('type') for e in events]
    assert types_.count('working') == 1, types_
    assert types_.index('working') < types_.index('text_done')
    # Still silent: actions are not words.
    assert 'delta' not in types_
    assert spies['tts'] == []
    assert spies['saved'] == []


def test_slow_agent_answering_after_the_notice_emits_working_once_then_its_words(
        app_client, monkeypatch, spies):  # noqa: F811
    """A made-up slow agent: silent past the notice, then it answers.

    The turn clock is scaled down (8 s -> 0.25 s here); the ordering is the
    same as a real model that answers after 60 seconds: working first, once,
    then the real words, with no second working event after it spoke.
    """
    monkeypatch.setattr(conv, 'WORKING_NOTICE_S', 0.25)
    gw = _TimedGateway([
        (0.02, {'type': 'handshake', 'ms': 20}),
        (0.50, {'type': 'delta', 'text': 'The answer is 42.'}),
        (0.05, {'type': 'text_done', 'response': 'The answer is 42.', 'actions': []}),
    ])
    timed = _timed_stream(app_client, monkeypatch, gw)
    events = [e for _, e in timed]
    types_ = [e.get('type') for e in events]

    assert types_.count('working') == 1, types_
    wi = types_.index('working')
    di = types_.index('delta')
    ti = types_.index('text_done')
    assert wi < di < ti
    assert types_[0] == 'handshake'
    base = timed[0][0]
    assert timed[wi][0] - base >= 0.20, 'working arrived too early'
    assert timed[wi][0] - base < 0.45, 'working arrived only with the answer'
    assert timed[di][0] - base >= 0.45, 'the made-up agent answered too early'
    # The answer itself is real: it is spoken and saved as usual.
    assert spies['tts'] == ['The answer is 42.']
    assert any(r[0] == 'assistant' and '42' in r[1] for r in spies['logged'])
