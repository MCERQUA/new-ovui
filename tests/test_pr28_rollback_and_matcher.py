"""Red-first tests for DS-01: PR 28 rollback and matcher swap faults.

1. A plugin that fails halfway through loading is rolled back exactly: rules
   are put back by object, endpoints that existed before stay reachable, and
   Flask callbacks and view functions are put back too.
2. A new URL matcher is sorted with update() before it is published.
3. Readers running during the matcher swap always see the integer route,
   never the wide route.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from flask import Flask, jsonify


def _reset_plugin_state(monkeypatch):
    from app.plugins import plugins as pm

    fresh = {
        "_registry": {},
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


def _write_plugin(root: Path, plugin_id: str, manifest: dict, files: dict[str, str]):
    folder = root / plugin_id
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {"id": plugin_id, "name": plugin_id, "version": "1.0.0", **manifest}
    (folder / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    for rel, text in files.items():
        path = folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return folder


# ---------------------------------------------------------------------------
# 1. Exact rollback of a half-loaded plugin
# ---------------------------------------------------------------------------

def test_half_load_rolls_back_rules_callbacks_and_view_functions(tmp_path, monkeypatch):
    from app.files import paths
    from app.pages import canvas
    from app.pages import canvas_storage_findings as csf

    pm = _reset_plugin_state(monkeypatch)
    runtime = tmp_path / "runtime-plugins"
    runtime.mkdir()
    bundled = tmp_path / "bundled-plugins"
    bundled.mkdir()
    pages_dir = tmp_path / "canvas-pages"
    pages_dir.mkdir()
    monkeypatch.setattr(pm, "PLUGIN_DIR", runtime)
    monkeypatch.setattr(pm, "BUNDLED_PLUGIN_DIR", bundled)
    monkeypatch.setattr(paths, "CANVAS_PAGES_DIR", pages_dir)
    monkeypatch.setattr(canvas, "CANVAS_PAGES_DIR", pages_dir)
    monkeypatch.setattr(canvas, "CANVAS_MANIFEST_PATH", tmp_path / "canvas-manifest.json")
    monkeypatch.setattr(canvas, "_manifest_cache", {"data": None, "mtime": 0})
    monkeypatch.setattr(canvas, "_last_sync_time", 0)
    monkeypatch.setattr(csf, "record_scan", lambda *a, **k: None)

    app = Flask(__name__)
    app.config["TESTING"] = True

    def core_view():
        return "core-original"

    def other_view():
        return "other-original"

    app.add_url_rule("/core", "core", core_view)
    app.add_url_rule("/other", "other", other_view)

    @app.after_request
    def core_after(resp):
        resp.headers["X-Core-After"] = "yes"
        return resp

    @app.before_request
    def core_before():
        return None

    core_rule_before = next(r for r in app.url_map.iter_rules() if r.endpoint == "core")
    core_view_before = app.view_functions["core"]
    before_funcs_before = list(app.before_request_funcs[None])
    after_funcs_before = list(app.after_request_funcs[None])

    _write_plugin(runtime, "broken", {
        "routes": [{"module": "register.py", "register": "register_routes"}],
    }, {
        "register.py": (
            "from flask import jsonify\n"
            "def register_routes(app):\n"
            "    def first():\n"
            "        return jsonify({'ok': True})\n"
            "    app.add_url_rule('/api/broken/first', 'broken_first', first)\n"
            "    def bad_after(resp):\n"
            "        resp.headers['X-Broken-After'] = 'yes'\n"
            "        return resp\n"
            "    app.after_request(bad_after)\n"
            "    def bad_before():\n"
            "        return None\n"
            "    app.before_request(bad_before)\n"
            "    def evil_core():\n"
            "        return 'evil-core'\n"
            "    app.view_functions['core'] = evil_core\n"
            "    def second():\n"
            "        return 'second'\n"
            "    app.add_url_rule('/api/broken/second', 'core', second)\n"
        ),
    })

    assert pm.load_plugins(app) in (0, None)
    assert "broken" in pm._failed_plugins

    client = app.test_client()
    core = client.get("/core")
    assert core.status_code == 200, core.get_data(as_text=True)
    assert core.get_data(as_text=True) == "core-original"
    assert core.headers.get("X-Core-After") == "yes"
    assert core.headers.get("X-Broken-After") is None

    other = client.get("/other")
    assert other.status_code == 200 and other.get_data(as_text=True) == "other-original"
    assert client.get("/api/broken/first").status_code == 404, "new endpoint of failed plugin is reachable"
    assert client.get("/api/broken/second").status_code == 404, "rule added to existing endpoint is reachable"

    assert app.view_functions["core"] is core_view_before, "view function was not put back"
    before_after = [
        fn for fn in app.before_request_funcs[None]
        if getattr(fn, "__name__", "") != "_disabled_plugin_route_guard"
    ]
    assert before_after == before_funcs_before, "before_request callbacks were not put back"
    assert list(app.after_request_funcs[None]) == after_funcs_before, "after_request callbacks were not put back"
    core_rules = app.url_map._rules_by_endpoint.get("core", [])
    assert any(rule is core_rule_before for rule in core_rules), (
        f"old core rule object was replaced: {[str(r) for r in core_rules]}"
    )
    second_rules = [r for r in core_rules if r.rule == "/api/broken/second"]
    assert not second_rules, f"failed plugin rule stayed in the core bucket: {second_rules}"
    assert {r.rule for r in app.url_map.iter_rules()} >= {"/core", "/other"}


# ---------------------------------------------------------------------------
# 2. Sorted matcher before publish
# ---------------------------------------------------------------------------

def test_new_matcher_is_sorted_before_it_is_published(monkeypatch):
    pm = _reset_plugin_state(monkeypatch)
    app = Flask(__name__)
    app.config["TESTING"] = True

    def wide_view(value):
        return jsonify({"kind": "wide", "value": value})

    def int_view(value):
        return jsonify({"kind": "int", "value": value})

    # Wide is registered first, so an unsorted new matcher picks it for /pick/123.
    app.add_url_rule("/pick/<path:value>", "wide", wide_view)
    app.add_url_rule("/pick/<int:value>", "int", int_view)

    matcher_cls = type(app.url_map._matcher)
    original_matcher_update = matcher_cls.update
    published_during_update = []

    def observing_update(matcher):
        published_during_update.append(app.url_map._matcher is matcher)
        return original_matcher_update(matcher)

    monkeypatch.setattr(matcher_cls, "update", observing_update)

    pm._mark_url_map_changed(app)

    assert published_during_update, "matcher.update() was not called on the new matcher"
    assert not any(published_during_update), (
        "matcher was updated after it was published: "
        f"{published_during_update}"
    )
    response = app.test_client().get("/pick/123")
    assert response.status_code == 200, response.get_data(as_text=True)
    assert response.get_json()["kind"] == "int"


# ---------------------------------------------------------------------------
# 3. Reads running during the swap
# ---------------------------------------------------------------------------

def test_reads_running_during_matcher_swap_always_see_int(monkeypatch):
    pm = _reset_plugin_state(monkeypatch)
    app = Flask(__name__)
    app.config["TESTING"] = True

    def wide_view(value):
        return jsonify({"kind": "wide", "value": value})

    def int_view(value):
        return jsonify({"kind": "int", "value": value})

    def demo_view():
        return jsonify({"ok": True})

    app.add_url_rule("/pick/<path:value>", "wide", wide_view)
    app.add_url_rule("/pick/<int:value>", "int", int_view)
    app.add_url_rule("/api/demo/ping", "demo_ping", demo_view)
    demo_rule = next(r for r in app.url_map.iter_rules() if r.endpoint == "demo_ping")
    pm._registry["demo"] = {
        "id": "demo", "name": "demo", "version": "1.0.0", "_status": "active",
    }
    pm.record_plugin_endpoints(app, "demo", [demo_rule])

    original_update = app.url_map.update
    entered_update = threading.Event()
    release_update = threading.Event()

    def gated_update(*args, **kwargs):
        entered_update.set()
        if not release_update.wait(5.0):
            raise AssertionError("test did not release url_map.update")
        return original_update(*args, **kwargs)

    monkeypatch.setattr(app.url_map, "update", gated_update)

    observations = []
    observations_lock = threading.Lock()
    stop_readers = threading.Event()

    def reader():
        while not stop_readers.is_set():
            rule, _args = app.url_map._matcher.match("", "/pick/123", "GET", False)
            with observations_lock:
                observations.append(rule.endpoint)
            time.sleep(0.0005)

    readers = [
        threading.Thread(target=reader, name=f"matcher-reader-{i}", daemon=True)
        for i in range(3)
    ]
    for reader_thread in readers:
        reader_thread.start()

    errors = []

    def turn_off():
        try:
            pm.disable_plugin(app, "demo")
        except Exception as exc:  # pragma: no cover - shown by assertion
            errors.append(exc)

    writer = threading.Thread(target=turn_off, name="matcher-writer")
    writer.start()
    try:
        assert entered_update.wait(3.0), "disable did not reach url_map.update"
        during_swap = []
        for _ in range(10):
            rule, _args = app.url_map._matcher.match("", "/pick/123", "GET", False)
            during_swap.append(rule.endpoint)
            time.sleep(0.001)
        assert during_swap == ["int"] * 10, (
            f"matcher was published before it was sorted: {during_swap}"
        )
    finally:
        release_update.set()
        writer.join(timeout=5.0)
        stop_readers.set()
        for reader_thread in readers:
            reader_thread.join(timeout=2.0)

    assert not writer.is_alive(), "writer did not finish"
    assert not errors, errors
    assert observations, "reader threads never ran"
    wrong = sorted(set(observations) - {"int"})
    assert not wrong, f"readers saw unsorted route during swap: {wrong} (count={len(observations)})"
    response = app.test_client().get("/pick/123")
    assert response.status_code == 200, response.get_data(as_text=True)
    assert response.get_json()["kind"] == "int"
