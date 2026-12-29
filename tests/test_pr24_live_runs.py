"""PR 24 follow-up: a table of live runs, not one single target.

Every test here drives the real HTTP routes with gateways whose runs the test
holds and releases on purpose. Written before the repair; red on 89a5b5d.
"""
import json
import queue
import threading
import time
import types
from pathlib import Path

import pytest

import app.talk.conversation as conv

ROOT = Path(__file__).resolve().parent.parent
FAST = "no wait, stop that and do the other one"
PROMISE = "I'll update that file for you now."
STILL_RUNNING_LINE = "The last answer could not be stopped and is still running."


@pytest.fixture(scope="module")
def client():
    with pytest.MonkeyPatch.context() as mp:
        for var in ("CLERK_PUBLISHABLE_KEY", "VITE_CLERK_PUBLISHABLE_KEY",
                    "CLERK_SECRET_KEY", "CANVAS_REQUIRE_AUTH"):
            mp.delenv(var, raising=False)
        from app.factory import create_app
        app, _sock = create_app(config_override={"TESTING": True})
        from app.talk.conversation import conversation_bp
        if "conversation" not in app.blueprints:
            app.register_blueprint(conversation_bp)
        yield app.test_client()


# ---------------------------------------------------------------------------
# Gateways held and released one by one
# ---------------------------------------------------------------------------

class _HeldCall:
    def __init__(self, gateway_id, session_key, message, plan):
        self.gateway_id = gateway_id
        self.session_key = session_key
        self.message = message
        self.plan = dict(plan or {})
        self.q = queue.Queue()
        self.release = threading.Event()
        self.started = threading.Event()
        self.finished = threading.Event()


class _FakeGateway:
    def __init__(self, manager, gateway_id):
        self.manager = manager
        self.gateway_id = gateway_id

    def abort_active_run(self, session_key):
        self.manager.aborts.append((self.gateway_id, session_key))
        result = self.manager.abort_results.get(self.gateway_id, True)
        if callable(result):
            return bool(result(session_key))
        return bool(result)


class _HeldManager:
    def __init__(self):
        self.gateways = {}
        self.calls = []
        self.steers = []
        self.aborts = []
        self.plans = []
        self.abort_results = {}
        self._lock = threading.Lock()

    def is_configured(self):
        return True

    def get(self, gateway_id=None):
        gid = gateway_id or "default"
        if gid not in self.gateways:
            self.gateways[gid] = _FakeGateway(self, gid)
        return self.gateways[gid]

    def add_plan(self, **plan):
        self.plans.append(plan)

    def stream_to_queue(self, event_queue, message, session_key,
                        captured_actions=None, **kw):
        gid = kw.get("gateway_id")
        with self._lock:
            plan = self.plans.pop(0) if self.plans else {}
            call = _HeldCall(gid, session_key, message, plan)
            self.calls.append(call)
        event_queue.put({"type": "handshake", "ms": 1})
        call.started.set()
        event_queue.put({"type": "heartbeat", "elapsed": 1})
        call.release.wait(15)
        delay = call.plan.get("delay", 0)
        if delay:
            time.sleep(delay)
        event_queue.put({
            "type": "text_done",
            "response": call.plan.get("response", "Done"),
            "actions": [],
        })
        call.finished.set()

    def send_steer(self, message, session_key, gateway_id=None):
        self.steers.append((gateway_id, session_key, message))
        return True

    def last_call(self, gateway_id):
        found = [c for c in self.calls if c.gateway_id == gateway_id]
        assert found, f"no stream call for {gateway_id}: {[(c.gateway_id, c.session_key) for c in self.calls]}"
        return found[-1]


def _wait_until(predicate, timeout=2.0, what="condition"):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError(f"timed out waiting for {what}")


def _live_entries():
    live = getattr(conv, "_live_runs", None)
    assert live is not None, "conversation module has no table of live runs"
    with conv._active_run_lock:
        return [dict(entry) for entry in live.values()]


def _wait_table_empty(timeout=2.0):
    _wait_until(lambda: not _live_entries(), timeout=timeout,
                what="the table of live runs to be empty")


def _read_until(it, kind):
    for raw in it:
        text = raw.decode() if isinstance(raw, bytes) else raw
        for line in text.splitlines():
            if not line.strip():
                continue
            if json.loads(line).get("type") == kind:
                return
    raise AssertionError(f"stream ended before {kind}")


def _open_run(client, manager, message, gateway_id, index):
    resp = client.post(
        "/api/conversation?stream=1", buffered=False,
        json={"message": message, "tts_provider": "groq", "gateway_id": gateway_id},
    )
    assert resp.status_code == 200
    it = iter(resp.response)
    _read_until(it, "heartbeat")
    _wait_until(lambda: len(manager.calls) > index and manager.calls[index].started.is_set(),
                what=f"stream call {index}")
    return resp, it, manager.calls[index]


def _release(call):
    call.release.set()


def _drain(resp, it):
    try:
        for _chunk in it:
            pass
    except Exception:
        pass
    try:
        resp.close()
    except Exception:
        pass


def _release_all_and_drain(manager, responses):
    for call in list(manager.calls):
        call.release.set()
    for resp, it in responses:
        _drain(resp, it)


@pytest.fixture
def run_env(monkeypatch):
    from app.plugins import hooks
    manager = _HeldManager()
    session = {"value": "session-a"}
    monkeypatch.setattr(conv, "gateway_manager", manager)
    monkeypatch.setattr(conv, "get_voice_session_key", lambda: session["value"])
    monkeypatch.setattr(conv, "log_conversation", lambda *a, **k: None)
    monkeypatch.setattr(conv, "_tts_generate_b64", lambda *a, **k: "QUJD")
    monkeypatch.setattr(conv, "save_conversation_turn", lambda **k: None)
    monkeypatch.setattr(conv, "log_metrics", lambda m: None)
    monkeypatch.setattr(conv, "_STREAM_RELAY_ABORT_GRACE_S", 0, raising=False)
    monkeypatch.setattr(conv, "_last_user_abort_ts", 0.0, raising=False)
    monkeypatch.setattr(hooks, "agent_has_capability", lambda gid, cap: True)
    # Keep the real record_recent_steer/consume_recent_steer pair for the refire test.
    conv._recent_steer_by_session.clear()
    conv._clear_active_run()
    yield types.SimpleNamespace(manager=manager, session=session)
    for call in list(manager.calls):
        call.release.set()
    conv._recent_steer_by_session.clear()
    conv._clear_active_run()


# ---------------------------------------------------------------------------
# Required cases
# ---------------------------------------------------------------------------

def test_retry_of_a_while_b_runs_then_abort_b_reaches_b(client, run_env):
    m = run_env.manager
    m.add_plan(response="")       # A, openclaw: comes back empty
    m.add_plan(response="Done")   # B, other-gateway
    m.add_plan(response="Done")   # A's retry
    responses = []
    try:
        resp_a, it_a, call_a = _open_run(client, m, "turn A", "openclaw", 0)
        responses.append((resp_a, it_a))
        resp_b, it_b, call_b = _open_run(client, m, "turn B", "other-gateway", 1)
        responses.append((resp_b, it_b))

        # A's first attempt ends empty while B already runs; A's retry starts.
        _release(call_a)
        _read_until(it_a, "retrying")
        _wait_until(lambda: len(m.calls) == 3 and m.calls[2].started.is_set(),
                    what="A's retry to start")
        retry_call = m.calls[2]
        assert retry_call.gateway_id == "openclaw"

        entries = _live_entries()
        assert len(entries) == 2
        turns = {(e["gateway"], e["turn"], e["attempt"]) for e in entries}
        assert ("openclaw", 1, 2) in turns
        assert ("other-gateway", 2, 1) in turns

        # The run going on is B (turn 2), even though A's retry has a newer
        # attempt and took a newer number in the old single-target memory.
        r = client.post("/api/conversation/abort", json={
            "source": "test", "gateway_id": "other-gateway",
        })
        assert r.status_code == 200
        answer = r.get_json()
        assert answer["ok"] is True and answer["aborted"] is True
        assert answer["asked"] == 1 and answer["confirmed"] == 1
        assert answer["still_running"] is False
        assert m.aborts == [("other-gateway", "session-a")]

        _release(retry_call)
        _release(call_b)
        _drain(resp_a, it_a)
        _drain(resp_b, it_b)
        _wait_table_empty()
    finally:
        _release_all_and_drain(m, responses)


def test_b_ends_first_a_runs_third_gateway_sends_nothing_steer_a_reaches_a(client, run_env):
    m = run_env.manager
    m.add_plan(response="Done")   # A, openclaw
    m.add_plan(response="Done")   # B, other-gateway
    responses = []
    try:
        resp_a, it_a, call_a = _open_run(client, m, "turn A", "openclaw", 0)
        responses.append((resp_a, it_a))
        resp_b, it_b, call_b = _open_run(client, m, "turn B", "other-gateway", 1)
        responses.append((resp_b, it_b))

        # B ends first. A is still running and remains the run going on.
        _release(call_b)
        _drain(resp_b, it_b)
        responses.remove((resp_b, it_b))
        _wait_until(lambda: len(_live_entries()) == 1, what="B's entry to leave the table")
        assert _live_entries()[0]["gateway"] == "openclaw"
        assert _live_entries()[0]["turn"] == 1

        steer_third = client.post("/api/conversation/steer", json={
            "message": FAST, "source": "test", "gateway_id": "third-gateway",
        })
        assert steer_third.status_code == 200
        assert steer_third.get_json()["steered"] is False
        assert steer_third.get_json()["delivered"] is False
        assert m.steers == []

        abort_third = client.post("/api/conversation/abort", json={
            "source": "test", "gateway_id": "third-gateway",
        })
        assert abort_third.status_code == 200
        a3 = abort_third.get_json()
        assert a3["aborted"] is False and a3["delivered"] is False
        assert a3["asked"] == 0 and a3["confirmed"] == 0
        assert m.aborts == []

        steer_a = client.post("/api/conversation/steer", json={
            "message": FAST, "source": "test", "gateway_id": "openclaw",
        })
        assert steer_a.status_code == 200
        assert steer_a.get_json()["steered"] is True
        assert m.steers == [("openclaw", "session-a", FAST)]

        _release(call_a)
        _drain(resp_a, it_a)
        responses.remove((resp_a, it_a))
        _wait_table_empty()
    finally:
        _release_all_and_drain(m, responses)


def test_a_ends_first_b_stays(client, run_env):
    m = run_env.manager
    m.add_plan(response="")       # A, openclaw: empty, then retry
    m.add_plan(response="Done")   # B, other-gateway
    m.add_plan(response="Done")   # A's retry
    responses = []
    try:
        resp_a, it_a, call_a = _open_run(client, m, "turn A", "openclaw", 0)
        responses.append((resp_a, it_a))
        resp_b, it_b, call_b = _open_run(client, m, "turn B", "other-gateway", 1)
        responses.append((resp_b, it_b))

        _release(call_a)
        _read_until(it_a, "retrying")
        _wait_until(lambda: len(m.calls) == 3 and m.calls[2].started.is_set(),
                    what="A's retry to start")
        retry_call = m.calls[2]

        # A's retry ends first while B still runs. Only A's own entry goes.
        _release(retry_call)
        _drain(resp_a, it_a)
        responses.remove((resp_a, it_a))
        _wait_until(lambda: len(_live_entries()) == 1, what="A's entry to leave")
        assert _live_entries()[0]["gateway"] == "other-gateway"
        assert _live_entries()[0]["turn"] == 2

        # A is gone: a steer/abort for A's gateway is not delivered to B.
        steer_a = client.post("/api/conversation/steer", json={
            "message": FAST, "source": "test", "gateway_id": "openclaw",
        })
        assert steer_a.get_json()["steered"] is False
        assert m.steers == []
        abort_a = client.post("/api/conversation/abort", json={
            "source": "test", "gateway_id": "openclaw",
        })
        assert abort_a.get_json()["aborted"] is False
        assert m.aborts == []

        # B stays alive and receives its steer.
        steer_b = client.post("/api/conversation/steer", json={
            "message": FAST, "source": "test", "gateway_id": "other-gateway",
        })
        assert steer_b.get_json()["steered"] is True
        assert m.steers == [("other-gateway", "session-a", FAST)]

        _release(call_b)
        _drain(resp_b, it_b)
        responses.remove((resp_b, it_b))
        _wait_table_empty()
    finally:
        _release_all_and_drain(m, responses)


def test_forced_auto_continuation_keeps_the_turn_and_takes_a_new_attempt(client, run_env):
    m = run_env.manager
    m.add_plan(response=PROMISE, delay=1.1)  # >1s, promise, zero tools
    m.add_plan(response="Done")              # continuation attempt
    responses = []
    try:
        resp, it, first_call = _open_run(client, m, "please do it", "openclaw", 0)
        responses.append((resp, it))

        _release(first_call)
        _read_until(it, "retrying")
        # The retrying yield comes before the continuation thread starts; the
        # next heartbeat is from the continuation attempt.
        _read_until(it, "heartbeat")
        _wait_until(lambda: len(m.calls) == 2 and m.calls[1].started.is_set(),
                    what="continuation attempt to start")
        cont_call = m.calls[1]
        assert "[SYSTEM: You said you would do something" in cont_call.message

        entries = _live_entries()
        assert len(entries) == 1
        entry = entries[0]
        assert entry["turn"] == 1
        assert entry["attempt"] == 2
        assert entry["gateway"] == "openclaw"
        assert entry["session"] == "session-a"
        assert entry["user_session"] == "session-a"

        r = client.post("/api/conversation/abort", json={
            "source": "test", "gateway_id": "openclaw",
        })
        assert r.get_json()["aborted"] is True
        assert m.aborts == [("openclaw", "session-a")]

        _release(cont_call)
        _drain(resp, it)
        responses.remove((resp, it))
        _wait_table_empty()
    finally:
        _release_all_and_drain(m, responses)


def test_forced_auto_refire_keeps_the_turn_and_takes_a_new_attempt(client, run_env):
    m = run_env.manager
    m.add_plan(response="")      # first attempt comes back empty after a steer
    m.add_plan(response="Done")  # refire attempt
    responses = []
    try:
        resp, it, first_call = _open_run(client, m, "please do it", "openclaw", 0)
        responses.append((resp, it))

        steer = client.post("/api/conversation/steer", json={
            "message": FAST, "source": "test", "gateway_id": "openclaw",
        })
        assert steer.get_json()["steered"] is True
        assert m.steers == [("openclaw", "session-a", FAST)]
        assert "session-a" in conv._recent_steer_by_session

        _release(first_call)
        _read_until(it, "retrying")
        _read_until(it, "heartbeat")
        _wait_until(lambda: len(m.calls) == 2 and m.calls[1].started.is_set(),
                    what="refire attempt to start")
        refire_call = m.calls[1]
        assert FAST in refire_call.message

        entries = _live_entries()
        assert len(entries) == 1
        entry = entries[0]
        assert entry["turn"] == 1
        assert entry["attempt"] == 2
        assert entry["gateway"] == "openclaw"
        assert entry["session"] == "session-a"
        assert entry["user_session"] == "session-a"

        r = client.post("/api/conversation/abort", json={
            "source": "test", "gateway_id": "openclaw",
        })
        assert r.get_json()["aborted"] is True
        assert m.aborts == [("openclaw", "session-a")]

        _release(refire_call)
        _drain(resp, it)
        responses.remove((resp, it))
        _wait_table_empty()
    finally:
        _release_all_and_drain(m, responses)


def test_change_of_active_agent_then_stop_without_name_stops_old_run_at_its_gateway(
        client, run_env, monkeypatch):
    m = run_env.manager
    m.add_plan(response="Done")
    responses = []
    try:
        resp, it, call = _open_run(client, m, "old agent run", "openclaw", 0)
        responses.append((resp, it))

        # The user changed the active agent: the gateway in charge is now another.
        monkeypatch.setattr(conv, "_gateway_in_charge", lambda body: "other-gateway")

        r = client.post("/api/conversation/abort", json={"source": "stopVoiceInput"})
        assert r.status_code == 200
        answer = r.get_json()
        assert answer["ok"] is True
        assert answer["aborted"] is True
        assert answer["asked"] == 1 and answer["confirmed"] == 1
        assert answer["still_running"] is False
        assert m.aborts == [("openclaw", "session-a")]

        _release(call)
        _drain(resp, it)
        responses.remove((resp, it))
        _wait_table_empty()
    finally:
        _release_all_and_drain(m, responses)


def test_two_live_runs_stop_without_name_asks_both(client, run_env):
    m = run_env.manager
    m.add_plan(response="Done")
    m.add_plan(response="Done")
    responses = []
    try:
        resp_a, it_a, call_a = _open_run(client, m, "turn A", "openclaw", 0)
        responses.append((resp_a, it_a))
        resp_b, it_b, call_b = _open_run(client, m, "turn B", "other-gateway", 1)
        responses.append((resp_b, it_b))

        r = client.post("/api/conversation/abort", json={"source": "stopVoiceInput"})
        assert r.status_code == 200
        answer = r.get_json()
        assert answer["ok"] is True and answer["aborted"] is True
        assert answer["asked"] == 2 and answer["confirmed"] == 2
        assert answer["still_running"] is False
        assert sorted(m.aborts) == [
            ("openclaw", "session-a"),
            ("other-gateway", "session-a"),
        ]

        _release(call_a)
        _release(call_b)
        _drain(resp_a, it_a)
        _drain(resp_b, it_b)
        responses.clear()
        _wait_table_empty()
    finally:
        _release_all_and_drain(m, responses)


@pytest.mark.parametrize("abort_body", [
    {"source": "stopVoiceInput"},
    {"source": "test", "gateway_id": "openclaw"},
])
def test_retry_sends_the_users_own_session_key(client, run_env, abort_body):
    m = run_env.manager
    m.add_plan(response="")      # first attempt empty
    m.add_plan(response="Done")  # retry on the user's own session key
    responses = []
    try:
        resp, it, first_call = _open_run(client, m, "please do it", "openclaw", 0)
        responses.append((resp, it))
        _release(first_call)
        _read_until(it, "retrying")
        _wait_until(lambda: len(m.calls) == 2 and m.calls[1].started.is_set(),
                    what="retry attempt to start")
        retry_call = m.calls[1]
        assert retry_call.session_key == "session-a"

        entries = _live_entries()
        assert len(entries) == 1
        entry = entries[0]
        assert entry["turn"] == 1 and entry["attempt"] == 2
        assert entry["user_session"] == "session-a"
        assert entry["session"] == "session-a"

        r = client.post("/api/conversation/abort", json=abort_body)
        assert r.status_code == 200
        answer = r.get_json()
        assert answer["aborted"] is True
        assert answer["asked"] == 1 and answer["confirmed"] == 1
        assert answer["still_running"] is False
        assert m.aborts == [("openclaw", "session-a")]

        _release(retry_call)
        _drain(resp, it)
        responses.remove((resp, it))
        _wait_table_empty()
    finally:
        _release_all_and_drain(m, responses)


def test_an_entry_with_another_gateway_key_is_matched_by_user_session_and_sends_the_gateway_key(
        client, run_env):
    """The gateway can know another key (for example a recovery key). Put such an
    entry in the table directly: follow-ups match the user's session and send the
    key the gateway knows."""
    m = run_env.manager
    token = conv._remember_active_run(
        "openclaw", "gateway-key-1", turn=1, attempt=1, user_session="session-a",
    )
    try:
        r = client.post("/api/conversation/steer", json={
            "message": FAST, "source": "test", "gateway_id": "openclaw",
        })
        assert r.status_code == 200
        assert r.get_json()["steered"] is True
        assert m.steers == [("openclaw", "gateway-key-1", FAST)]

        r = client.post("/api/conversation/abort", json={
            "source": "test", "gateway_id": "openclaw",
        })
        assert r.status_code == 200
        answer = r.get_json()
        assert answer["aborted"] is True
        assert answer["asked"] == 1 and answer["confirmed"] == 1
        assert answer["still_running"] is False
        assert m.aborts == [("openclaw", "gateway-key-1")]
    finally:
        conv._clear_active_run(token)


def test_stop_with_no_recorded_run_and_a_gateway_that_answers_false_is_not_still_running(
        client, run_env, monkeypatch):
    m = run_env.manager
    m.abort_results["openclaw"] = False
    monkeypatch.setattr(conv, "_gateway_in_charge", lambda body: "openclaw")
    assert not _live_entries()
    r = client.post("/api/conversation/abort", json={"source": "stopVoiceInput"})
    assert r.status_code == 200
    answer = r.get_json()
    assert answer["ok"] is True
    assert answer["aborted"] is False
    assert answer["still_running"] is False
    assert m.aborts == [("openclaw", "session-a")]


def test_a_run_that_ends_while_its_gateway_is_asked_and_answers_false_is_not_still_running(
        client, run_env):
    m = run_env.manager
    m.add_plan(response="Done")
    responses = []

    def stop_after_it_ends(session_key):
        call.release.set()
        _wait_until(lambda: not _live_entries(),
                    what="the run to leave the table while its gateway is asked")
        return False

    m.abort_results["openclaw"] = stop_after_it_ends
    try:
        resp, it, call = _open_run(client, m, "please do it", "openclaw", 0)
        responses.append((resp, it))

        r = client.post("/api/conversation/abort", json={
            "source": "test", "gateway_id": "openclaw",
        })
        assert r.status_code == 200
        answer = r.get_json()
        assert answer["ok"] is True
        assert answer["aborted"] is False
        assert answer["asked"] == 1 and answer["confirmed"] == 0
        assert answer["still_running"] is False
        assert m.aborts == [("openclaw", "session-a")]

        _drain(resp, it)
        responses.remove((resp, it))
        _wait_table_empty()
    finally:
        _release_all_and_drain(m, responses)


@pytest.mark.parametrize("gateway_id", [None, ""], ids=["null", "empty-string"])
def test_abort_with_null_or_empty_gateway_name_is_unnamed_and_stops_the_run(
        client, run_env, gateway_id):
    m = run_env.manager
    m.add_plan(response="Done")
    responses = []
    try:
        resp, it, call = _open_run(client, m, "please do it", "openclaw", 0)
        responses.append((resp, it))

        r = client.post("/api/conversation/abort", json={
            "source": "test", "gateway_id": gateway_id,
        })
        assert r.status_code == 200
        answer = r.get_json()
        assert answer["ok"] is True
        assert answer["aborted"] is True
        assert answer["asked"] == 1 and answer["confirmed"] == 1
        assert answer["still_running"] is False
        assert m.aborts == [("openclaw", "session-a")]

        _release(call)
        _drain(resp, it)
        responses.remove((resp, it))
        _wait_table_empty()
    finally:
        _release_all_and_drain(m, responses)


def test_a_gateway_that_refuses_to_stop_sets_still_running(client, run_env):
    m = run_env.manager
    m.abort_results["openclaw"] = False
    m.add_plan(response="Done")
    responses = []
    try:
        resp, it, call = _open_run(client, m, "please do it", "openclaw", 0)
        responses.append((resp, it))

        r = client.post("/api/conversation/abort", json={"source": "stopVoiceInput"})
        assert r.status_code == 200
        answer = r.get_json()
        assert answer["ok"] is True
        assert answer["aborted"] is False
        assert answer["asked"] == 1 and answer["confirmed"] == 0
        assert answer["still_running"] is True
        assert m.aborts == [("openclaw", "session-a")]

        _release(call)
        _drain(resp, it)
        responses.remove((resp, it))
        _wait_table_empty()
    finally:
        _release_all_and_drain(m, responses)


def test_thread_that_does_not_start_leaves_no_entry(client, run_env, monkeypatch):
    m = run_env.manager
    m.add_plan(response="Done")
    real_start = threading.Thread.start
    fired = {"n": 0}

    def fail_first(self):
        if getattr(getattr(self, "_target", None), "__name__", "") != "_run_gateway":
            return real_start(self)
        fired["n"] += 1
        if fired["n"] == 1:
            raise RuntimeError("thread will not start")
        return real_start(self)

    monkeypatch.setattr(threading.Thread, "start", fail_first)
    r = client.post(
        "/api/conversation?stream=1", buffered=False,
        json={"message": "hello there", "tts_provider": "groq", "gateway_id": "openclaw"},
    )
    # The request either answers 500 or ends the stream; the table must not hold
    # an entry for the attempt whose thread never started.
    if r.status_code == 200:
        _drain(r, iter(r.response))
    else:
        r.close()
    assert fired["n"] == 1, "the primary run thread start was never attempted"
    _wait_until(lambda: not _live_entries(), timeout=2.0,
                what="the entry for the unstarted thread to leave")
