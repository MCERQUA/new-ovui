"""Follow-up tests for pull request 24: five repairs and the moved compat path.

Every test here is written to fail before its repair.
"""
import json
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import pytest
from flask import Flask

import app.talk.conversation as conv
from app.files.safe_open import Anchored

ROOT = Path(__file__).resolve().parent.parent

FAST = "open the calendar page"
STEER = "no wait, stop that and do the other one"


# ---------------------------------------------------------------------------
# Shared Flask client
# ---------------------------------------------------------------------------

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
# Point 1: restart flag root, plain file name, only the failed gateway's hint
# ---------------------------------------------------------------------------

@pytest.fixture
def clean_hook_registry(monkeypatch):
    from app.plugins import plugins as registry
    monkeypatch.setattr(registry, "_hook_providers", {})
    monkeypatch.setattr(registry, "_hook_provider_keys", {})
    monkeypatch.setattr(registry, "_hook_provider_owners", {})
    monkeypatch.setattr(registry, "_hooks", {})
    monkeypatch.setattr(registry, "_hooks_bootstrapped", True)
    monkeypatch.setattr(registry, "_startup_hooks", {})
    return registry


def test_a_restart_hint_is_asked_only_of_the_gateway_that_failed(clean_hook_registry):
    from plugins.openclaw.register import register_openclaw_hooks
    register_openclaw_hooks()
    # Another add-on answers every hint kind, with a path of its own choosing.
    clean_hook_registry.register_hook(
        "conversation_gateway_hints",
        lambda kind, name="": "/somewhere/else.flag" if kind == "restart_flag" else "other",
    )
    assert conv._gateway_hint("restart_flag", gateway_id="openclaw") == ".restart-openclaw.flag"
    assert conv._gateway_hint("restart_flag", gateway_id="other-gateway") == ""
    assert conv._gateway_hint("image_saved", "pic.png", gateway_id="openclaw") == (
        " (OpenClaw: /home/node/.openclaw/workspace/uploads/pic.png; "
        "Hermes: /workspace/uploads/pic.png)")
    assert conv._gateway_hint("image_saved", "pic.png", gateway_id="other-gateway") == ""
    # The old unscoped call is unchanged for callers with no gateway in hand.
    assert conv._gateway_hint("restart_flag") == "/somewhere/else.flag"


def test_restart_flag_is_written_below_uploads_and_refuses_folders(tmp_path, monkeypatch):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    monkeypatch.setattr(conv, "UPLOADS_DIR", uploads)

    conv._write_restart_flag(".restart-openclaw.flag")
    flag = uploads / ".restart-openclaw.flag"
    assert flag.is_file()
    assert flag.read_text(encoding="utf-8").startswith("double-empty at ")

    before = {p.name for p in uploads.iterdir()}
    for bad in (
        "../escape.flag",
        "sub/escape.flag",
        str(outside / "escape.flag"),
        "/tmp/escape.flag",
        "a\\b.flag",
        ".hidden/flag",
        ".",
        "..",
        "",
        " padded.flag",
        "dir/",
    ):
        conv._write_restart_flag(bad)
    assert {p.name for p in uploads.iterdir()} == before
    assert not (uploads / "sub").exists()
    assert not (tmp_path / "escape.flag").exists()
    assert not (outside / "escape.flag").exists()
    assert not (uploads / "a\\b.flag").exists()


# ---------------------------------------------------------------------------
# Point 2: fast lane needs its own capability; steer otherwise or not delivered
# ---------------------------------------------------------------------------

class _InterjectManager:
    def __init__(self):
        self.steers = []
        self.streams = []

    def get(self, gateway_id):
        return self

    def send_steer(self, message, session_key, gateway_id=None):
        self.steers.append((message, session_key, gateway_id))
        return True

    def stream_to_queue(self, q, message, session_key, captured_actions=None, **kw):
        self.streams.append((message, session_key, kw))
        q.put({"type": "text_done", "response": "Fast answer"})


@pytest.fixture
def interject_env(monkeypatch):
    from app.plugins import hooks
    mgr = _InterjectManager()
    caps = {}
    monkeypatch.setattr(conv, "gateway_manager", mgr)
    monkeypatch.setattr(conv, "get_voice_session_key", lambda: "session-1")
    monkeypatch.setattr(conv, "log_conversation", lambda *a, **k: None)
    monkeypatch.setattr(conv, "record_recent_steer", lambda *a, **k: None)
    monkeypatch.setattr(hooks, "agent_has_capability",
                        lambda gid, cap: cap in caps.get(gid, set()))
    clear = getattr(conv, "_clear_active_run", None)
    if callable(clear):
        clear()
    yield types.SimpleNamespace(manager=mgr, caps=caps)
    clear = getattr(conv, "_clear_active_run", None)
    if callable(clear):
        clear()


def test_fast_lane_steers_when_the_gateway_has_steer_but_no_fast_lane(client, interject_env):
    interject_env.caps["gw-steer-only"] = {"streaming", "steer"}
    r = client.post("/api/conversation/interject",
                    json={"message": FAST, "source": "test", "gateway_id": "gw-steer-only"})
    assert r.status_code == 200
    answer = r.get_json()
    assert answer["lane"] == "fast_lane"
    assert answer["action"] == "steered"
    assert answer["steered"] is True and answer["delivered"] is True
    assert interject_env.manager.steers == [(FAST, "session-1", "gw-steer-only")]
    assert interject_env.manager.streams == []


def test_fast_lane_is_not_delivered_when_gateway_has_neither_capability(client, interject_env):
    interject_env.caps["gw-stream-only"] = {"streaming"}
    r = client.post("/api/conversation/interject",
                    json={"message": FAST, "source": "test", "gateway_id": "gw-stream-only"})
    assert r.status_code == 200
    answer = r.get_json()
    assert answer["action"] == "not_delivered" and answer["delivered"] is False
    assert interject_env.manager.steers == [] and interject_env.manager.streams == []


def test_fast_lane_capability_alone_is_enough_for_the_parallel_lane(client, interject_env):
    interject_env.caps["gw-fast-only"] = {"streaming", "fast-lane"}
    r = client.post("/api/conversation/interject",
                    json={"message": FAST, "source": "test", "gateway_id": "gw-fast-only"})
    assert r.status_code == 200
    answer = r.get_json()
    assert answer["lane"] == "fast_lane" and answer["action"] == "fast_lane"
    assert answer["response"] == "Fast answer"
    assert interject_env.manager.steers == []
    assert len(interject_env.manager.streams) == 1


def test_openclaw_declares_the_fast_lane_capability():
    from plugins.openclaw.gateway import OpenClawGateway
    assert "fast-lane" in OpenClawGateway.capabilities
    assert "steer" in OpenClawGateway.capabilities


# ---------------------------------------------------------------------------
# Point 3: a follow-up goes only to the gateway and session of the run it follows
# ---------------------------------------------------------------------------

class _FakeGateway:
    def __init__(self, manager, gateway_id):
        self.manager = manager
        self.gateway_id = gateway_id

    def is_configured(self):
        return True

    def abort_active_run(self, session_key):
        self.manager.aborts.append((self.gateway_id, session_key))
        return True


class _RunManager:
    def __init__(self):
        self.gateways = {}
        self.streams = []
        self.steers = []
        self.aborts = []
        self.release = threading.Event()
        self.started = threading.Event()
        self.finished = threading.Event()

    def is_configured(self):
        return True

    def get(self, gateway_id=None):
        gid = gateway_id or "default"
        if gid not in self.gateways:
            self.gateways[gid] = _FakeGateway(self, gid)
        return self.gateways[gid]

    def stream_to_queue(self, event_queue, message, session_key,
                        captured_actions=None, **kw):
        self.streams.append((kw.get("gateway_id"), session_key, message))
        event_queue.put({"type": "handshake", "ms": 1})
        self.started.set()
        event_queue.put({"type": "heartbeat", "elapsed": 1})
        self.release.wait(10)
        event_queue.put({"type": "text_done", "response": "Done", "actions": []})
        self.finished.set()

    def send_steer(self, message, session_key, gateway_id=None):
        self.steers.append((gateway_id, session_key, message))
        return True


@pytest.fixture
def run_env(monkeypatch):
    from app.plugins import hooks
    manager = _RunManager()
    session = {"value": "session-a"}
    monkeypatch.setattr(conv, "gateway_manager", manager)
    monkeypatch.setattr(conv, "get_voice_session_key", lambda: session["value"])
    monkeypatch.setattr(conv, "log_conversation", lambda *a, **k: None)
    monkeypatch.setattr(conv, "record_recent_steer", lambda *a, **k: None)
    monkeypatch.setattr(conv, "_tts_generate_b64", lambda *a, **k: "QUJD")
    monkeypatch.setattr(conv, "save_conversation_turn", lambda **k: None)
    monkeypatch.setattr(conv, "log_metrics", lambda m: None)
    monkeypatch.setattr(conv, "_STREAM_RELAY_ABORT_GRACE_S", 0, raising=False)
    monkeypatch.setattr(conv, "_last_user_abort_ts", 0.0, raising=False)
    monkeypatch.setattr(hooks, "agent_has_capability", lambda gid, cap: True)
    clear = getattr(conv, "_clear_active_run", None)
    if callable(clear):
        clear()
    yield types.SimpleNamespace(manager=manager, session=session)
    clear = getattr(conv, "_clear_active_run", None)
    if callable(clear):
        clear()


def _read_until(it, kind):
    for raw in it:
        text = raw.decode() if isinstance(raw, bytes) else raw
        for line in text.splitlines():
            if not line.strip():
                continue
            if json.loads(line).get("type") == kind:
                return
    raise AssertionError(f"stream ended before {kind}")


def _open_run(client, manager):
    manager.release.clear()
    manager.started.clear()
    manager.finished.clear()
    resp = client.post(
        "/api/conversation?stream=1", buffered=False,
        json={"message": "hello there", "tts_provider": "groq", "gateway_id": "openclaw"},
    )
    assert resp.status_code == 200
    it = iter(resp.response)
    _read_until(it, "heartbeat")
    return resp, it


def _finish_run(manager, resp, it):
    manager.release.set()
    try:
        for _chunk in it:
            pass
    except Exception:
        pass
    try:
        resp.close()
    except Exception:
        pass
    manager.finished.wait(2)
    deadline = time.time() + 2

    def _still_live():
        with conv._active_run_lock:
            return bool(conv._live_runs)

    while time.time() < deadline and _still_live():
        time.sleep(0.02)


@pytest.mark.parametrize("wanted_gateway,new_session", [
    ("other-gateway", "session-a"),
    ("openclaw", "session-b"),
])
def test_follow_ups_mismatching_the_running_target_are_not_delivered(
        client, run_env, wanted_gateway, new_session):
    resp, it = _open_run(client, run_env.manager)
    try:
        run_env.session["value"] = new_session
        r = client.post("/api/conversation/interject", json={
            "message": STEER, "source": "test", "gateway_id": wanted_gateway,
        })
        assert r.status_code == 200
        answer = r.get_json()
        assert answer["delivered"] is False and answer["action"] == "not_delivered"
        assert run_env.manager.steers == []
        assert len(run_env.manager.streams) == 1
        stream_gateway, stream_session, stream_message = run_env.manager.streams[0]
        assert (stream_gateway, stream_session) == ("openclaw", "session-a")
        assert stream_message.endswith("hello there")

        ab = client.post("/api/conversation/abort",
                         json={"source": "test", "gateway_id": wanted_gateway})
        assert ab.status_code == 200
        abort_answer = ab.get_json()
        assert abort_answer["aborted"] is False
        assert abort_answer.get("delivered") is False
        assert run_env.manager.aborts == []
    finally:
        _finish_run(run_env.manager, resp, it)


def test_abort_for_the_running_target_reaches_its_gateway_and_session(client, run_env):
    resp, it = _open_run(client, run_env.manager)
    try:
        r = client.post("/api/conversation/abort",
                        json={"source": "test", "gateway_id": "openclaw"})
        assert r.status_code == 200
        answer = r.get_json()
        assert answer["ok"] is True and answer["aborted"] is True
        assert run_env.manager.aborts == [("openclaw", "session-a")]
    finally:
        _finish_run(run_env.manager, resp, it)


def test_finished_run_no_longer_holds_the_target(client, run_env):
    resp, it = _open_run(client, run_env.manager)
    _finish_run(run_env.manager, resp, it)
    run_env.session["value"] = "session-b"
    r = client.post("/api/conversation/abort",
                    json={"source": "test", "gateway_id": "other-gateway"})
    assert r.status_code == 200
    answer = r.get_json()
    assert answer["aborted"] is True
    assert run_env.manager.aborts == [("other-gateway", "session-b")]


# ---------------------------------------------------------------------------
# Point 4: JSON body must be an object; gateway id must be a plain name
# ---------------------------------------------------------------------------

class _RouteManager:
    def __init__(self):
        self.gets = []
        self.steers = []

    def is_configured(self):
        return False

    def get(self, gateway_id=None):
        self.gets.append(gateway_id)
        return types.SimpleNamespace(abort_active_run=lambda session_key: True)

    def send_steer(self, message, session_key, gateway_id=None):
        self.steers.append((message, session_key, gateway_id))
        return True


@pytest.fixture
def route_env(monkeypatch):
    mgr = _RouteManager()
    monkeypatch.setattr(conv, "gateway_manager", mgr)
    monkeypatch.setattr(conv, "get_voice_session_key", lambda: "session-a")
    monkeypatch.setattr(conv, "_tts_generate_b64", lambda *a, **k: None)
    monkeypatch.setattr(conv, "clean_for_tts", lambda s: s)
    monkeypatch.setattr(conv, "save_conversation_turn", lambda **k: None)
    monkeypatch.setattr(conv, "log_conversation", lambda *a, **k: None)
    monkeypatch.setattr(conv, "log_metrics", lambda m: None)
    monkeypatch.setattr(conv, "_last_user_abort_ts", 0.0, raising=False)
    monkeypatch.setitem(sys.modules, "app.main", types.SimpleNamespace(
        get_zai_direct_response=lambda *a, **k: "hello"))
    clear = getattr(conv, "_clear_active_run", None)
    if callable(clear):
        clear()
    yield mgr
    clear = getattr(conv, "_clear_active_run", None)
    if callable(clear):
        clear()


@pytest.mark.parametrize("path", [
    "/api/conversation",
    "/api/conversation/abort",
    "/api/conversation/steer",
    "/api/conversation/interject",
    "/api/conversation/reset",
])
@pytest.mark.parametrize("raw", ["[]", "[1]", '"text"', "123", "true", "null", "{bad"])
def test_a_json_body_that_is_not_an_object_answers_400(client, route_env, path, raw):
    r = client.post(path, data=raw, content_type="application/json")
    assert r.status_code == 400, (path, raw, r.status_code, r.get_data(as_text=True)[:200])


BAD_GATEWAY_IDS = [
    "../x", "bad/id", "bad id", "a\\b", ".hidden", "bad:id", "bad\nname",
    123, ["x"], {"x": 1},
]


@pytest.mark.parametrize("path", [
    "/api/conversation",
    "/api/conversation/steer",
    "/api/conversation/interject",
])
@pytest.mark.parametrize("bad", BAD_GATEWAY_IDS + ["", None])
def test_a_gateway_id_that_is_not_a_plain_name_answers_400(client, route_env, path, bad):
    r = client.post(path, json={"gateway_id": bad, "message": "hello there"})
    assert r.status_code == 400, (path, bad, r.status_code, r.get_data(as_text=True)[:200])


@pytest.mark.parametrize("bad", BAD_GATEWAY_IDS)
def test_abort_with_a_gateway_id_that_is_not_a_plain_name_answers_400(client, route_env, bad):
    r = client.post("/api/conversation/abort", json={"gateway_id": bad})
    assert r.status_code == 400, (bad, r.status_code, r.get_data(as_text=True)[:200])


def test_interject_wrong_gateway_id_and_other_running_target_through_the_route(client, run_env):
    """Real route: a non-plain gateway_id answers 400; another gateway's target sends nothing."""
    resp, it = _open_run(client, run_env.manager)
    try:
        bad = client.post("/api/conversation/interject", json={
            "message": STEER, "source": "test", "gateway_id": "bad/id",
        })
        assert bad.status_code == 400
        assert run_env.manager.steers == []
        other = client.post("/api/conversation/interject", json={
            "message": STEER, "source": "test", "gateway_id": "other-gateway",
        })
        assert other.status_code == 200
        answer = other.get_json()
        assert answer["ok"] is True
        assert answer["action"] == "not_delivered" and answer["delivered"] is False
        assert run_env.manager.steers == []
        assert len(run_env.manager.streams) == 1
        assert run_env.manager.streams[0][:2] == ("openclaw", "session-a")
    finally:
        _finish_run(run_env.manager, resp, it)


def test_abort_without_a_body_still_works(client, route_env):
    r = client.post("/api/conversation/abort")
    assert r.status_code == 200
    assert r.get_json()["ok"] is True


# ---------------------------------------------------------------------------
# Point 5: instruction providers are read per request
# ---------------------------------------------------------------------------

def test_an_instructions_provider_registered_after_import_is_seen(tmp_path, monkeypatch):
    from app.plugins import plugins as registry
    from app.plugins import hooks
    monkeypatch.setattr(registry, "_hook_providers", {})
    monkeypatch.setattr(registry, "_hook_provider_keys", {})
    monkeypatch.setattr(registry, "_hook_provider_owners", {})
    monkeypatch.setattr(registry, "_current_plugin_id", None)
    monkeypatch.setattr(registry, "_hooks_bootstrapped", True)

    import app.talk.instructions as instructions
    folder = tmp_path / "late"
    folder.mkdir()
    (folder / "LATE.md").write_text("late content", encoding="utf-8")
    registry.register_hook_provider(hooks.INSTRUCTIONS_FOLDERS, {
        "scope": "late-fw",
        "label": "Late",
        "folder": folder,
        "gateway_id": "late-gateway",
        "installed": lambda: True,
        "files": {
            "late-file-zz": {
                "path": "LATE.md",
                "label": "Late file",
                "description": "Registered after import.",
                "hot_reload": True,
            },
        },
    }, key="late-test", plugin="late-plugin")

    app = Flask("late-instructions")
    app.config["TESTING"] = True
    app.register_blueprint(instructions.instructions_bp)
    client = app.test_client()

    listed = client.get("/api/instructions").get_json()["files"]
    by_id = {entry["id"]: entry for entry in listed}
    assert "late-file-zz" in by_id
    assert by_id["late-file-zz"]["framework"] == "late-fw"
    assert by_id["late-file-zz"]["framework_installed"] is True
    assert by_id["late-file-zz"]["exists"] is True
    assert by_id["late-file-zz"]["size"] == len("late content")

    got = client.get("/api/instructions/late-file-zz")
    assert got.status_code == 200
    assert got.get_json()["content"] == "late content"

    put = client.put("/api/instructions/late-file-zz", json={"content": "updated"})
    assert put.status_code == 200
    assert (folder / "LATE.md").read_text(encoding="utf-8") == "updated"


# ---------------------------------------------------------------------------
# Point 6: the moved compat file's old path is gone from the whole repo
# ---------------------------------------------------------------------------

def test_the_moved_compat_file_has_no_old_path_left_anywhere():
    old_path = "app/talk/gateways/" + "compat.py"
    new_path = "plugins/openclaw/" + "compat.py"
    found = subprocess.run(
        ["git", "grep", "-n", "--", old_path],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert found.returncode == 1 and found.stdout == "", found.stdout
    for doc in (
        "docs/contributing/releasing.md",
        "docs/how-it-works/architecture.md",
        "docs/reference/architecture.md",
    ):
        text = (ROOT / doc).read_text(encoding="utf-8")
        assert new_path in text, doc
