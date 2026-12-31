"""Red-first tests for DS-02 on PR 28 (letter 018, points 1 to 3 of letter 014).

1. One lock covers a whole switch-off / switch-on: two calls at the same moment
   do not both run the change; the saved record stays full and one switch-on
   brings the routes, provider and startup hook back.
2. A plugin whose load failed is rolled back; when the repaired plugin later
   loads well its endpoints leave _disabled_plugin_endpoints and answer 200.
3. Provider order and owner keep the provider object itself beside the order
   number, so a freed provider's old address cannot give its token or owner to
   a new object (or the new object must get its own later token).
"""
from __future__ import annotations

import gc
import json
import threading
from pathlib import Path

from flask import Flask, jsonify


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
        "_hook_provider_orders": {},
        "_hook_provider_order_seq": 0,
        "_startup_hooks": {},
        "_startup_hook_owners": {},
        "_startup_stops": {},
        "_startup_registered_stops": {},
        "_startup_returned_stops": {},
        "_startup_workers": {},
        "_startup_hook_orders": {},
        "_startup_hook_order_seq": 0,
        "_hook_orders": {},
        "_hook_order_seq": 0,
        "_disabled_plugins": set(),
        "_disabled_saved": {},
        "_failed_plugins": {},
        "_plugin_pages": {},
        "_loaded_modules": {},
        "_current_plugin_id": None,
        "_hooks_bootstrapped": True,
        "_plugins_loaded_roots": None,
        "_loaded_registry_id": None,
    }
    for name, value in fresh.items():
        if hasattr(pm, name):
            monkeypatch.setattr(pm, name, value)
    return pm


def _isolate_plugin_dirs(monkeypatch, tmp_path):
    pm = _reset_plugin_state(monkeypatch)
    from app.files import paths
    from app.pages import canvas
    from app.pages import canvas_storage_findings as csf

    runtime = tmp_path / "runtime-plugins"
    runtime.mkdir()
    bundled = tmp_path / "bundled-plugins"
    bundled.mkdir()
    pages_dir = tmp_path / "canvas-pages"
    pages_dir.mkdir()
    manifest_path = tmp_path / "canvas-manifest.json"
    monkeypatch.setattr(pm, "PLUGIN_DIR", runtime)
    monkeypatch.setattr(pm, "BUNDLED_PLUGIN_DIR", bundled)
    monkeypatch.setattr(paths, "CANVAS_PAGES_DIR", pages_dir)
    monkeypatch.setattr(canvas, "CANVAS_PAGES_DIR", pages_dir)
    monkeypatch.setattr(canvas, "CANVAS_MANIFEST_PATH", manifest_path)
    monkeypatch.setattr(canvas, "_manifest_cache", {"data": None, "mtime": 0})
    monkeypatch.setattr(canvas, "_last_sync_time", 0)
    monkeypatch.setattr(csf, "record_scan", lambda *a, **k: None)
    return pm, runtime


# ---------------------------------------------------------------------------
# 1. One lock around the whole switch-off and switch-on
# ---------------------------------------------------------------------------

def test_two_off_calls_at_once_use_one_lock_and_on_brings_everything_back(monkeypatch):
    pm = _reset_plugin_state(monkeypatch, ["demo"])
    app = Flask(__name__)
    app.config["TESTING"] = True
    monkeypatch.setattr(pm, "_current_plugin_id", "demo")

    app.add_url_rule("/api/demo/ping", "demo_ping",
                     lambda: jsonify({"ok": True}), methods=["GET"])
    rule = next(r for r in app.url_map.iter_rules() if r.endpoint == "demo_ping")
    pm.record_plugin_endpoints(app, "demo", [rule])

    provider = {"name": "demo-health", "check": lambda: {"healthy": True}}
    pm.register_hook_provider("health_checks", provider, key="demo", plugin="demo")

    starts = {"n": 0}

    def start_hook():
        starts["n"] += 1
        return None

    pm.register_startup_hook("demo_start", start_hook)

    real_switch = pm._switch_off_plugin_runtime
    first_entered = threading.Event()
    second_entered = threading.Event()
    allow_first = threading.Event()
    guard = threading.Lock()
    calls = {"n": 0}

    def slow_switch(app_arg, plugin_id):
        with guard:
            calls["n"] += 1
            which = calls["n"]
        if which == 1:
            first_entered.set()
            if not allow_first.wait(5.0):
                raise AssertionError("test did not release the first switch-off")
        else:
            second_entered.set()
        return real_switch(app_arg, plugin_id)

    monkeypatch.setattr(pm, "_switch_off_plugin_runtime", slow_switch)
    results = []
    errors = []

    def turn_off():
        try:
            results.append(pm.disable_plugin(app, "demo"))
        except Exception as exc:  # pragma: no cover - shown by assertion
            errors.append(exc)

    first = threading.Thread(target=turn_off, name="off-first")
    first.start()
    second = None
    try:
        assert first_entered.wait(2.0), "first switch-off did not reach the runtime switch"
        second = threading.Thread(target=turn_off, name="off-second")
        second.start()
        # Without the lock the second call runs the runtime switch at once;
        # let it finish before the first so the empty saved record overwrites
        # the full one.
        if second_entered.wait(0.3):
            second.join(timeout=2.0)
    finally:
        allow_first.set()
        first.join(timeout=3.0)
        if second is not None:
            second.join(timeout=3.0)

    assert not errors, errors
    assert not first.is_alive() and not (second and second.is_alive())
    assert calls["n"] == 1, (
        f"two switch-off calls ran the runtime switch {calls['n']} times"
    )
    assert "demo" in pm._disabled_plugins
    assert len(results) == 2 and all(r is not None for r in results)

    # One switch-on must bring the routes, provider and startup hook back.
    monkeypatch.setattr(pm, "_switch_off_plugin_runtime", real_switch)
    manifest = pm.enable_plugin(app, "demo")
    assert manifest is not None and manifest.get("_status") == "active"
    assert "demo" not in pm._disabled_plugins
    assert starts["n"] == 1, f"startup hook did not run exactly once on switch-on: {starts}"
    assert any(p is provider for p in pm.get_hook_providers("health_checks")), (
        "provider was not restored by switch-on"
    )
    assert pm.hook_provider_owner("health_checks", provider) == "demo"
    response = app.test_client().get("/api/demo/ping")
    assert response.status_code == 200, (
        f"route was not restored by switch-on: {response.status_code} "
        f"{response.get_data(as_text=True)}"
    )
    assert response.get_json() == {"ok": True}

    # Two switch-on calls at once also share the one lock and start one hook.
    on_entered = threading.Event()
    release_on = threading.Event()
    on_starts = {"n": 0}

    def slow_start():
        on_starts["n"] += 1
        on_entered.set()
        if not release_on.wait(5.0):
            raise AssertionError("test did not release the slow startup hook")
        return None

    pm._startup_hooks["demo_start"] = slow_start
    pm.disable_plugin(app, "demo")
    assert "demo" in pm._disabled_plugins

    on_results = []
    on_errors = []

    def turn_on():
        try:
            on_results.append(pm.enable_plugin(app, "demo"))
        except Exception as exc:  # pragma: no cover - shown by assertion
            on_errors.append(exc)

    on_first = threading.Thread(target=turn_on, name="on-first")
    on_first.start()
    on_second = None
    try:
        assert on_entered.wait(2.0), "first switch-on did not reach the slow startup hook"
        on_second = threading.Thread(target=turn_on, name="on-second")
        on_second.start()
        on_second.join(timeout=0.3)
        assert on_second.is_alive(), (
            "second switch-on returned while the first still held the lock"
        )
    finally:
        release_on.set()
        on_first.join(timeout=3.0)
        if on_second is not None:
            on_second.join(timeout=3.0)

    assert not on_errors, on_errors
    assert not on_first.is_alive() and not (on_second and on_second.is_alive())
    assert on_starts["n"] == 1, f"startup hook ran {on_starts['n']} times on switch-on"
    assert len(on_results) == 2 and all(
        r is not None and r.get("_status") == "active" for r in on_results
    )
    assert "demo" not in pm._disabled_plugins


# ---------------------------------------------------------------------------
# 2. Repaired plugin stops being disabled after a failed load
# ---------------------------------------------------------------------------

def test_repaired_plugin_load_clears_its_disabled_endpoints(tmp_path, monkeypatch):
    pm, runtime = _isolate_plugin_dirs(monkeypatch, tmp_path)
    bad_register = (
        "from flask import jsonify\n"
        "def register_routes(app):\n"
        "    app.add_url_rule('/api/repair/ping', 'repair_ping',\n"
        "                     lambda: jsonify({'ok': True}), methods=['GET'])\n"
        "    raise RuntimeError('first load fails')\n"
    )
    good_register = (
        "from flask import jsonify\n"
        "def register_routes(app):\n"
        "    app.add_url_rule('/api/repair/ping', 'repair_ping',\n"
        "                     lambda: jsonify({'ok': True}), methods=['GET'])\n"
    )
    folder = runtime / "repair"
    folder.mkdir(parents=True)
    (folder / "plugin.json").write_text(json.dumps({
        "id": "repair",
        "name": "Repair",
        "version": "1.0.0",
        "routes": [{"module": "register.py", "register": "register_routes"}],
    }), encoding="utf-8")
    (folder / "register.py").write_text(bad_register, encoding="utf-8")

    app = Flask(__name__)
    app.config["TESTING"] = True

    assert pm.load_plugins(app) in (0, None)
    assert "repair" in pm._failed_plugins
    disabled = app.extensions.get("_disabled_plugin_endpoints") or set()
    assert "repair_ping" in disabled, (
        f"failed load did not record its added endpoint as disabled: {disabled}"
    )

    (folder / "register.py").write_text(good_register, encoding="utf-8")
    pm._loaded_modules.clear()
    assert pm.load_plugins(app) in (1, None)
    assert "repair" in pm._registry and "repair" not in pm._failed_plugins
    assert "repair_ping" not in (app.extensions.get("_disabled_plugin_endpoints") or set()), (
        "repaired plugin's endpoint is still on the disabled list"
    )
    response = app.test_client().get("/api/repair/ping")
    assert response.status_code == 200, (
        f"repaired plugin route stayed switched off: {response.status_code} "
        f"{response.get_data(as_text=True)}"
    )
    assert response.get_json() == {"ok": True}


# ---------------------------------------------------------------------------
# 3. Provider order and owner keep the provider object beside its number
# ---------------------------------------------------------------------------

def _fresh_dict_for_id(old_id, keep):
    gc.collect()
    for _ in range(3000):
        candidate = {"name": "reused-health", "check": lambda: {"healthy": True}}
        if id(candidate) == old_id:
            return candidate, True
        keep.append(candidate)
        if len(keep) % 50 == 0:
            gc.collect()
    return {"name": "reused-health", "check": lambda: {"healthy": True}}, False


def test_provider_order_keeps_object_against_reused_address(monkeypatch):
    pm = _reset_plugin_state(monkeypatch, ["two", "three"])
    app = Flask(__name__)
    hook = "order_identity_hook"
    candidates = []
    old_provider = {"name": "old-health", "check": lambda: {"healthy": True}}
    pm.register_hook_provider(hook, old_provider, plugin="one")
    old_id = id(old_provider)

    other_provider = {"name": "other-health", "check": lambda: {"healthy": True}}
    pm.register_hook_provider(hook, other_provider, plugin="two")

    # The old provider leaves the bucket while its old order/owner entries
    # stay behind, the state a removed provider can leave.
    pm._hook_providers[hook] = [p for p in pm._hook_providers[hook] if p is not old_provider]
    old_provider = None
    gc.collect()

    new_provider, reused = _fresh_dict_for_id(old_id, candidates)
    pm.register_hook_provider(hook, new_provider, plugin="three")

    # Re-enabling "two" appends it after the new provider and sorts by the
    # saved order tokens.  The new provider must keep its own later token and
    # owner, not the old provider's token or owner at the same address.
    pm.disable_plugin(app, "two")
    pm.enable_plugin(app, "two")

    names = [p["name"] for p in pm._hook_providers.get(hook, [])]
    assert names == ["other-health", "reused-health"], (
        f"provider order used a stale token (address reused={reused}): {names}"
    )
    assert pm.hook_provider_owner(hook, new_provider) == "three"
    assert pm.hook_provider_owner(hook, other_provider) == "two"
