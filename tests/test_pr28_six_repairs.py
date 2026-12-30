"""Red-first tests for the six repairs requested on PR 28 (letter 008).

1. A startup hook's separate stop function and its worker survive more than
   one off/on round; a worker that did not end is named in the log and no
   second one starts.
2. A plugin that fails halfway through loading leaves nothing reachable and is
   listed as failed with its reason.
3. A switched-off add-on gets no key delivery (and its declarations are not
   read as active).
4. Provider order is kept across off/on, including two plugins brought back
   in the opposite order.
5. A turn already running when its gateway goes off drains; a new turn is
   refused with a clear message.  Held on the example gateway.
6. /api/plugins/assets leaves out the face scripts of a switched-off plugin.
"""
from __future__ import annotations

import json
import logging
import queue
import shutil
import sys
import threading
import time
from pathlib import Path

import pytest
from flask import Flask


REPO = Path(__file__).resolve().parents[1]


def _reset_plugin_state(monkeypatch, plugin_ids=()):
    from app.plugins import plugins as pm

    fresh = {
        "_registry": {
            pid: {"id": pid, "name": pid, "version": "1.0.0", "_status": "active"}
            for pid in plugin_ids
        },
        "_hooks": {},
        "_hook_owners": {},
        "_hook_providers": {},
        "_hook_provider_keys": {},
        "_hook_provider_owners": {},
        "_startup_hooks": {},
        "_startup_hook_owners": {},
        "_startup_stops": {},
        "_disabled_plugins": set(),
        "_disabled_saved": {},
        "_plugin_pages": {},
        "_loaded_modules": {},
        "_current_plugin_id": None,
        "_hooks_bootstrapped": True,
        "_plugins_loaded_roots": None,
        "_loaded_registry_id": None,
    }
    future = {
        "_failed_plugins": {},
        "_hook_provider_orders": {},
        "_hook_provider_order_seq": 0,
        "_hook_orders": {},
        "_hook_order_seq": 0,
        "_startup_hook_orders": {},
        "_startup_hook_order_seq": 0,
        "_startup_registered_stops": {},
        "_startup_returned_stops": {},
        "_startup_workers": {},
    }
    for name, value in fresh.items():
        monkeypatch.setattr(pm, name, value)
    for name, value in future.items():
        if hasattr(pm, name):
            monkeypatch.setattr(pm, name, value)
    return pm


# ---------------------------------------------------------------------------
# 1. Startup hook stop + worker over two rounds
# ---------------------------------------------------------------------------

def test_startup_hook_stop_and_worker_survive_two_off_on_rounds(monkeypatch):
    from flask import Flask

    pm = _reset_plugin_state(monkeypatch, ["demo"])
    app = Flask(__name__)
    state = {"thread": None, "stop": None, "starts": 0}
    lock = threading.Lock()

    def start_worker():
        stop_event = threading.Event()
        t = threading.Thread(target=stop_event.wait, args=(10,), name="demo-bg", daemon=True)
        with lock:
            state["thread"] = t
            state["stop"] = stop_event
            state["starts"] += 1
        t.start()
        return t

    def stop_worker():
        with lock:
            t = state["thread"]
            ev = state["stop"]
        if ev is not None:
            ev.set()
        if t is not None:
            t.join(timeout=2.0)

    monkeypatch.setattr(pm, "_current_plugin_id", "demo")
    pm.register_startup_hook("demo_bg", start_worker, stop=stop_worker)
    pm.run_startup_hooks()

    def alive():
        t = state["thread"]
        return bool(t is not None and t.is_alive())

    assert alive(), "first startup hook did not start its worker"
    try:
        for round_no in (1, 2):
            pm.disable_plugin(app, "demo")
            assert not alive(), f"worker still alive after switch-off round {round_no}"
            assert state["starts"] == round_no, (
                f"unexpected start count after off round {round_no}: {state['starts']}"
            )
            pm.enable_plugin(app, "demo")
            assert alive(), f"worker not started again after switch-on round {round_no}"
            assert state["starts"] == round_no + 1, (
                f"expected exactly one worker after on round {round_no}: {state['starts']}"
            )
        pm.disable_plugin(app, "demo")
        assert not alive(), "worker still alive after final switch-off"
    finally:
        with lock:
            t = state["thread"]
            ev = state["stop"]
        if ev is not None:
            ev.set()
        if t is not None:
            t.join(timeout=2.0)


def test_startup_hook_old_worker_not_ended_is_logged_and_not_duplicated(monkeypatch, caplog):
    from flask import Flask

    pm = _reset_plugin_state(monkeypatch, ["demo"])
    app = Flask(__name__)
    release = threading.Event()
    state = {"thread": None, "starts": 0}
    lock = threading.Lock()

    def start_worker():
        t = threading.Thread(target=release.wait, args=(10,), name="demo-stubborn", daemon=True)
        with lock:
            state["thread"] = t
            state["starts"] += 1
        t.start()
        return t

    def stop_that_does_nothing():
        pass

    monkeypatch.setattr(pm, "_current_plugin_id", "demo")
    pm.register_startup_hook("demo_bg", start_worker, stop=stop_that_does_nothing)
    pm.run_startup_hooks()
    assert state["starts"] == 1
    try:
        with caplog.at_level(logging.WARNING):
            pm.disable_plugin(app, "demo")
            assert state["thread"].is_alive(), "test setup: old worker should still be alive"
            pm.enable_plugin(app, "demo")
        assert state["starts"] == 1, (
            f"a second worker started while the old one was still alive: {state['starts']} starts"
        )
        assert state["thread"].is_alive()
        messages = [r.getMessage() for r in caplog.records]
        assert any("demo_bg" in m and ("did not end" in m or "still alive" in m) for m in messages), (
            "the log did not say the old worker did not end: " + repr(messages)
        )
        # The old worker is still tracked: another off/on must still not start a second one.
        pm.disable_plugin(app, "demo")
        pm.enable_plugin(app, "demo")
        assert state["starts"] == 1
    finally:
        release.set()
        t = state.get("thread")
        if t is not None:
            t.join(timeout=2.0)


# ---------------------------------------------------------------------------
# 2. Half-loaded plugin is rolled back and listed as failed
# ---------------------------------------------------------------------------

def test_failed_half_load_leaves_nothing_reachable_and_lists_failure(tmp_path, monkeypatch):
    pm = _reset_plugin_state(monkeypatch)
    from app.files import paths
    from app.pages import canvas
    from app.pages import canvas_storage_findings as csf
    from app.plugins import plugins_routes

    plugin_dir = tmp_path / "plugins" / "half"
    (plugin_dir / "pages").mkdir(parents=True)
    (plugin_dir / "pages" / "half.html").write_text(
        "<!doctype html><html><body><h1>Half page</h1></body></html>", encoding="utf-8"
    )
    (plugin_dir / "plugin.json").write_text(json.dumps({
        "id": "half",
        "name": "Half Loaded",
        "version": "1.0.0",
        "routes": [{"module": "register.py", "register": "register_routes"}],
        "pages": [{"file": "pages/half.html", "title": "Half Page"}],
    }), encoding="utf-8")
    (plugin_dir / "register.py").write_text(
        "from flask import jsonify\n"
        "from app.plugins.plugins import (\n"
        "    register_hook, register_hook_provider, register_startup_hook,\n"
        ")\n"
        "def register_routes(app):\n"
        "    app.add_url_rule('/api/half/ping', 'half_ping',\n"
        "                     lambda: jsonify({'ok': True}), methods=['GET'])\n"
        "    register_hook('half_hook', lambda: 'half-value')\n"
        "    register_hook_provider('health_checks',\n"
        "        {'name': 'half-health', 'check': lambda: {'healthy': True}},\n"
        "        key='half-health')\n"
        "    register_startup_hook('half_startup', lambda: None)\n"
        "    raise RuntimeError('boom half load')\n",
        encoding="utf-8",
    )

    bundled = tmp_path / "bundled-plugins"
    bundled.mkdir()
    shutil.copytree(plugin_dir, bundled / "half")
    runtime_plugins = tmp_path / "runtime-plugins"
    runtime_plugins.mkdir()
    pages_dir = tmp_path / "canvas-pages"
    pages_dir.mkdir()
    manifest_path = tmp_path / "canvas-manifest.json"
    monkeypatch.setattr(pm, "BUNDLED_PLUGIN_DIR", bundled)
    monkeypatch.setattr(pm, "PLUGIN_DIR", runtime_plugins)
    monkeypatch.setattr(paths, "CANVAS_PAGES_DIR", pages_dir)
    monkeypatch.setattr(canvas, "CANVAS_PAGES_DIR", pages_dir)
    monkeypatch.setattr(canvas, "CANVAS_MANIFEST_PATH", manifest_path)
    monkeypatch.setattr(canvas, "_manifest_cache", {"data": None, "mtime": 0})
    monkeypatch.setattr(canvas, "_last_sync_time", 0)
    monkeypatch.setattr(csf, "record_scan", lambda *a, **k: None)

    app = Flask(__name__)
    app.config["TESTING"] = True
    app.register_blueprint(plugins_routes.plugins_bp)

    loaded = pm.load_plugins(app, include_bundled=True)
    assert loaded in (0, None)

    client = app.test_client()
    route = client.get("/api/half/ping")
    assert route.status_code == 404, (
        f"route added by failed plugin still answers {route.status_code}: {route.get_data(as_text=True)[:200]}"
    )
    assert pm.get_hook("half_hook", None) is None, "legacy hook of failed plugin is still reachable"
    assert pm.get_hook_providers("health_checks") == [], "provider of failed plugin is still reachable"
    assert "half_startup" not in pm._startup_hooks, "startup hook of failed plugin is still registered"
    manifest = canvas.load_canvas_manifest()
    assert "half" not in manifest.get("pages", {}), "page of failed plugin is still in the manifest"
    if hasattr(pm, "plugin_page_disabled"):
        assert pm.plugin_page_disabled("half.html") is True

    listing = client.get("/api/plugins")
    assert listing.status_code == 200
    entries = (listing.get_json() or {}).get("plugins", [])
    half = [p for p in entries if p.get("id") == "half"]
    assert len(half) == 1, f"failed plugin is not listed: {entries}"
    assert half[0].get("status") == "failed", half[0]
    assert "boom half load" in json.dumps(half[0]), (
        f"failed plugin's reason is missing from the listing: {half[0]}"
    )
    assert "half" not in pm._registry


# ---------------------------------------------------------------------------
# 3. Switched-off add-on gets no key delivery
# ---------------------------------------------------------------------------

def _vault_paths(tmp_path, monkeypatch, catalog):
    import app.keys.vault as vault

    platform = tmp_path / "platform"
    platform.mkdir()
    catalog_path = platform / "platform-catalog.json"
    catalog_path.write_text(json.dumps({"version": 1, "credentials": catalog}), encoding="utf-8")
    clients = tmp_path / "clients"
    (clients / "acme" / "compose").mkdir(parents=True)
    plugins_dir = tmp_path / "runtime-plugins"
    plugins_dir.mkdir()
    for attr, value in (
        ("_CLIENTS_DIR", clients),
        ("_RUNTIME_VAULT_DIR", tmp_path / "runtime-vault"),
        ("_PLUGINS_DIR", plugins_dir),
        ("_PLATFORM_CATALOG_PATH", catalog_path),
        ("_PLATFORM_OAUTH_PATH", platform / "oauth.json"),
        ("_PLATFORM_OAUTH_ENV", platform / ".oauth.env"),
        ("_BUILTIN_CATALOG_PATH", platform / "no-builtins.json"),
        ("_catalog_cache", None),
        ("_catalog_mtime", 0),
        ("_schedule_container_restart", lambda name: None),
        ("_tell_host_if_not_delivered", lambda *a, **k: None),
    ):
        monkeypatch.setattr(vault, attr, value)
    return vault, clients, plugins_dir


def test_switched_off_addon_gets_no_key_delivery(tmp_path, monkeypatch):
    from app.plugins import hooks, plugins

    manifest = {
        "id": "demo-addon",
        "name": "Demo Add-on",
        "version": "1.0.0",
        "credentials": [{
            "id": "addon_own_key",
            "name": "Own key",
            "type": "api_key",
            "env_var": "ADDON_OWN_KEY",
            "consumers": {"demo-addon": {"type": "env_file"}},
        }],
    }
    vault, _clients, plugins_dir = _vault_paths(tmp_path, monkeypatch, [{
        "id": "shared_key",
        "name": "Shared",
        "type": "api_key",
        "env_var": "SHARED_KEY",
        "consumers": {"demo-addon": {"type": "env_file"}},
    }])
    addon_dir = plugins_dir / "demo-addon"
    addon_dir.mkdir()
    (addon_dir / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")

    disabled_manifest = dict(manifest)
    disabled_manifest["_status"] = "disabled"
    monkeypatch.setattr(plugins, "_registry", {"demo-addon": disabled_manifest})
    monkeypatch.setattr(plugins, "_disabled_plugins", {"demo-addon"})
    if hasattr(plugins, "_failed_plugins"):
        monkeypatch.setattr(plugins, "_failed_plugins", {})
    monkeypatch.setattr(hooks, "get_key_destinations", lambda: [])
    monkeypatch.setattr(vault, "_RESTART_SERVICES", ("openvoiceui",))

    calls = []

    def fake_sync(username, plugin_id, env_vars, consumer_cfg):
        calls.append((username, plugin_id, dict(env_vars), consumer_cfg))
        return True

    monkeypatch.setattr(vault, "_sync_to_plugin_via_provision_service", fake_sync)
    vault.ensure_vault("acme")

    cred_ids = {c["id"] for c in vault.get_plugin_credentials()}
    assert "addon_own_key" not in cred_ids, (
        "credentials of a switched-off runtime add-on are still listed as active"
    )

    vault.set_credential("acme", "shared_key", value="made-up-value-123")
    assert calls == [], f"switched-off add-on was still given the key: {calls}"
    entry = vault.read_vault("acme")["credentials"]["shared_key"]
    assert "demo-addon" in entry.get("not_delivered", {}), (
        f"undelivered destination not noted while plugin is off: {entry}"
    )

    # Switch the add-on on again: the key is delivered now.
    disabled_manifest["_status"] = "active"
    plugins._disabled_plugins.discard("demo-addon")
    calls.clear()
    vault.set_credential("acme", "shared_key", value="made-up-value-456")
    assert len(calls) == 1 and calls[0][0:2] == ("acme", "demo-addon"), calls
    assert "addon_own_key" in {c["id"] for c in vault.get_plugin_credentials()}


# ---------------------------------------------------------------------------
# 4. Provider order stays as it was
# ---------------------------------------------------------------------------

def test_provider_order_is_kept_across_off_on_and_reverse_restore(monkeypatch):
    from flask import Flask

    pm = _reset_plugin_state(monkeypatch, ["alpha", "beta"])
    app = Flask(__name__)
    alpha = {"name": "alpha-health", "check": lambda: {"healthy": True}}
    beta = {"name": "beta-health", "check": lambda: {"healthy": True}}

    monkeypatch.setattr(pm, "_current_plugin_id", "alpha")
    pm.register_hook_provider("health_checks", alpha, key="alpha", plugin="alpha")
    monkeypatch.setattr(pm, "_current_plugin_id", "beta")
    pm.register_hook_provider("health_checks", beta, key="beta", plugin="beta")

    def order():
        return [p["name"] for p in pm._hook_providers.get("health_checks", [])]

    assert order() == ["alpha-health", "beta-health"], order()

    # One plugin off/on keeps its place.
    pm.disable_plugin(app, "alpha")
    assert order() == ["beta-health"], order()
    pm.enable_plugin(app, "alpha")
    assert order() == ["alpha-health", "beta-health"], (
        f"provider order changed after one off/on: {order()}"
    )

    # Both off, switched back on in the opposite order: original order returns.
    pm.disable_plugin(app, "alpha")
    pm.disable_plugin(app, "beta")
    assert order() == []
    pm.enable_plugin(app, "beta")
    pm.enable_plugin(app, "alpha")
    assert order() == ["alpha-health", "beta-health"], (
        f"provider order changed after reverse bring-back: {order()}"
    )

    # Same again in forward order.
    pm.disable_plugin(app, "beta")
    pm.disable_plugin(app, "alpha")
    pm.enable_plugin(app, "alpha")
    pm.enable_plugin(app, "beta")
    assert order() == ["alpha-health", "beta-health"], order()


# ---------------------------------------------------------------------------
# 5. Gateway turn in flight drains when its gateway goes off
# ---------------------------------------------------------------------------

def _drain_queue(q: queue.Queue) -> list[dict]:
    items = []
    while True:
        try:
            items.append(q.get_nowait())
        except queue.Empty:
            return items


def test_example_gateway_running_turn_drains_and_new_turn_is_refused(monkeypatch, tmp_path):
    import app.talk.gateway_manager as gm_mod

    plugins_dir = tmp_path / "plugins"
    plugins_dir.mkdir()
    shutil.copytree(REPO / "plugins" / "example-gateway", plugins_dir / "example-gateway")
    monkeypatch.setattr(gm_mod, "_PLUGINS_DIR", plugins_dir)
    mgr = gm_mod.GatewayManager()
    mgr._load_plugins()
    assert "example-gateway" in mgr._gateways

    gw = mgr._gateways["example-gateway"]
    started = threading.Event()
    allow_finish = threading.Event()
    stream_finished = threading.Event()
    orig_stream = gw.stream_to_queue

    def gated_stream(event_queue, message, session_key, captured_actions=None, **kwargs):
        started.set()
        if not allow_finish.wait(5.0):
            raise AssertionError("test did not release the running turn")
        try:
            return orig_stream(
                event_queue, message, session_key, captured_actions, **kwargs
            )
        finally:
            stream_finished.set()

    shutdown_calls = []
    orig_shutdown = getattr(gw, "shutdown", None)

    def record_shutdown():
        shutdown_calls.append(stream_finished.is_set())
        if callable(orig_shutdown):
            orig_shutdown()

    monkeypatch.setattr(gw, "stream_to_queue", gated_stream)
    monkeypatch.setattr(gw, "shutdown", record_shutdown)

    q = queue.Queue()
    turn_errors = []

    def run_turn():
        try:
            mgr.stream_to_queue(q, "hello there", "session-1", gateway_id="example-gateway")
        except Exception as exc:  # pragma: no cover - reported below
            turn_errors.append(exc)

    turn = threading.Thread(target=run_turn, daemon=True)
    turn.start()
    assert started.wait(5.0), "turn did not start"
    assert turn.is_alive(), "turn should still be running"

    # Switch the gateway's plugin off while the turn is in flight.
    mgr.deactivate_plugin("example-gateway")
    assert turn.is_alive(), "running turn was cut off instead of draining"
    assert shutdown_calls == [], (
        f"gateway shutdown ran while its turn was still in flight: {shutdown_calls}"
    )

    # A new turn while off is refused with a clear message.
    q_new = queue.Queue()
    mgr.stream_to_queue(q_new, "new turn", "session-2", gateway_id="example-gateway")
    new_events = _drain_queue(q_new)
    assert new_events and new_events[0].get("type") == "error", new_events
    message = str(new_events[0].get("error", "")).lower()
    assert "switched off" in message or "disabled" in message, (
        f"refusal message is not clear: {new_events[0]}"
    )
    assert "not installed" not in message, (
        f"refusal wrongly says the gateway is not installed: {new_events[0]}"
    )

    # Let the running turn finish: it drains to text_done, then shutdown runs.
    allow_finish.set()
    turn.join(5.0)
    assert not turn.is_alive(), "running turn did not finish"
    assert turn_errors == [], turn_errors
    events = _drain_queue(q)
    assert any(
        e.get("type") == "text_done" and e.get("response") == "Echo: hello there"
        for e in events
    ), f"running turn did not finish its response: {events}"
    deadline = time.time() + 2.0
    while not shutdown_calls and time.time() < deadline:
        time.sleep(0.01)
    assert shutdown_calls == [True], (
        f"shutdown should run only after the running turn finished: {shutdown_calls}"
    )

    # Switch back on: a new turn works again.
    mgr.activate_plugin("example-gateway")
    assert "example-gateway" in mgr._gateways
    q_after = queue.Queue()
    mgr.stream_to_queue(q_after, "again", "session-3", gateway_id="example-gateway")
    after_events = _drain_queue(q_after)
    assert any(
        e.get("type") == "text_done" and e.get("response") == "Echo: again"
        for e in after_events
    ), after_events


# ---------------------------------------------------------------------------
# 6. /api/plugins/assets leaves out switched-off faces
# ---------------------------------------------------------------------------

def test_plugin_assets_hide_switched_off_face_scripts(monkeypatch):
    from flask import Flask
    from app.plugins import plugins_routes

    pm = _reset_plugin_state(monkeypatch)
    pm._registry.clear()
    face = lambda script, css: [{"id": "face", "script": script, "css": css}]
    pm._registry["off-face"] = {
        "id": "off-face",
        "name": "Off Face",
        "version": "1.0.0",
        "_status": "disabled",
        "faces": face("faces/Off.js", "faces/off.css"),
    }
    pm._registry["on-face"] = {
        "id": "on-face",
        "name": "On Face",
        "version": "1.0.0",
        "_status": "active",
        "faces": face("faces/On.js", "faces/on.css"),
    }
    monkeypatch.setattr(pm, "_disabled_plugins", {"off-face"})

    app = Flask(__name__)
    app.register_blueprint(plugins_routes.plugins_bp)
    resp = app.test_client().get("/api/plugins/assets")
    assert resp.status_code == 200
    body = resp.get_json()
    assert "/plugins/on-face/faces/On.js" in body["scripts"]
    assert "/plugins/on-face/faces/on.css" in body["styles"]
    assert "/plugins/off-face/faces/Off.js" not in body["scripts"], body
    assert "/plugins/off-face/faces/off.css" not in body["styles"], body
