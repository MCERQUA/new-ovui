"""A plugin switched off must stay off after a restart (DS-0044).

Four tests, one for each required point:
1. The switched-off list is one small JSON file in the app's data folder,
   written in one step (temp file beside it, then rename) under the lock.
2. At start the list is read before plugins load; a listed plugin is reported
   disabled and can be switched on without a restart.
3. If the list cannot be read, the log and GET /api/plugins say so in one
   field; it is never silently treated as "all on".
4. If the write fails, the switch answers with an error and the state stays
   as it was.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path

import pytest
from flask import Flask


def _plugin_state(pm):
    return {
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
        "_startup_hook_orders": {},
        "_startup_hook_order_seq": 0,
        "_startup_registered_stops": {},
        "_startup_returned_stops": {},
        "_startup_workers": {},
        "_hook_orders": {},
        "_hook_order_seq": 0,
        "_disabled_plugins": set(),
        "_disabled_saved": {},
        "_disabled_store_error": None,
        "_failed_plugins": {},
        "_plugin_pages": {},
        "_loaded_modules": {},
        "_current_plugin_id": None,
        "_hooks_bootstrapped": True,
        "_plugins_loaded_roots": None,
        "_loaded_registry_id": None,
    }


def _simulate_restart(pm):
    """Forget every in-memory plugin fact, as a fresh process would."""
    for name, value in _plugin_state(pm).items():
        if hasattr(pm, name):
            setattr(pm, name, value)


def _write_demo_plugin(plugin_root: Path) -> None:
    pdir = plugin_root / "demo"
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "plugin.json").write_text(json.dumps({
        "id": "demo",
        "name": "Demo",
        "version": "1.0.0",
        "routes": [{"module": "register.py", "register": "register_routes"}],
    }), encoding="utf-8")
    (pdir / "register.py").write_text(
        "from flask import jsonify\n"
        "def register_routes(app):\n"
        "    app.add_url_rule('/api/demo/ping', 'demo_ping',\n"
        "                     lambda: jsonify({'ok': True, 'plugin': 'demo'}),\n"
        "                     methods=['GET'])\n",
        encoding="utf-8",
    )


@pytest.fixture()
def env(tmp_path, monkeypatch):
    from app.files import paths
    from app.pages import canvas
    from app.pages import canvas_storage_findings as csf
    from app.plugins import plugins as pm
    from app.plugins import plugins_routes

    for name, value in _plugin_state(pm).items():
        if hasattr(pm, name):
            monkeypatch.setattr(pm, name, value)

    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True)
    plugin_root = tmp_path / "plugins"
    bundled_root = tmp_path / "bundled"
    bundled_root.mkdir()
    _write_demo_plugin(plugin_root)
    pages_dir = tmp_path / "canvas-pages"
    pages_dir.mkdir()
    manifest_path = tmp_path / "canvas-manifest.json"

    monkeypatch.setattr(paths, "DB_PATH", data_dir / "usage.db")
    monkeypatch.setattr(pm, "PLUGIN_DIR", plugin_root)
    monkeypatch.setattr(pm, "BUNDLED_PLUGIN_DIR", bundled_root)
    monkeypatch.setattr(paths, "CANVAS_PAGES_DIR", pages_dir)
    monkeypatch.setattr(canvas, "CANVAS_PAGES_DIR", pages_dir)
    monkeypatch.setattr(canvas, "CANVAS_MANIFEST_PATH", manifest_path)
    monkeypatch.setattr(canvas, "_manifest_cache", {"data": None, "mtime": 0})
    monkeypatch.setattr(canvas, "_last_sync_time", 0)
    monkeypatch.setattr(csf, "record_scan", lambda *a, **k: None)

    def build_app():
        app = Flask("test-plugin-off-survives-restart")
        app.config["TESTING"] = True
        app.register_blueprint(plugins_routes.plugins_bp)
        loaded = pm.load_plugins(app)
        assert loaded in (0, 1, None)
        assert not pm._failed_plugins, pm._failed_plugins
        assert "demo" in pm._registry
        return app

    return {
        "pm": pm,
        "data_dir": data_dir,
        "store": data_dir / "disabled-plugins.json",
        "build_app": build_app,
    }


def _status(client, plugin_id="demo"):
    body = client.get("/api/plugins").get_json()
    entry = next(p for p in body["plugins"] if p["id"] == plugin_id)
    return entry["status"]


# ---------------------------------------------------------------------------
# 1. One small JSON file in the data folder, written temp-beside + rename
# ---------------------------------------------------------------------------

def test_switched_off_list_is_one_json_file_written_by_rename(env, monkeypatch):
    pm = env["pm"]
    store = env["store"]
    assert store.parent == env["data_dir"]
    client = env["build_app"]().test_client()

    calls = []
    real_replace = os.replace

    def spy_replace(src, dst):
        src_path = Path(src)
        dst_path = Path(dst)
        calls.append({
            "src": src_path,
            "dst": dst_path,
            "during": json.loads(src_path.read_text(encoding="utf-8")),
        })
        return real_replace(src, dst)

    monkeypatch.setattr(pm.os, "replace", spy_replace)
    res = client.post("/api/plugins/demo/disable")
    assert res.status_code == 200, res.get_data(as_text=True)

    matching = [call for call in calls if call["dst"] == store]
    assert len(matching) == 1, calls
    call = matching[0]
    assert call["src"].parent == store.parent, "temp file must sit beside the list file"
    assert call["during"] == ["demo"], "the rename must put the complete list in place"
    assert store.is_file()
    assert json.loads(store.read_text(encoding="utf-8")) == ["demo"]
    leftovers = [p.name for p in env["data_dir"].iterdir() if p.name != store.name]
    assert leftovers == [], f"temp file left behind: {leftovers}"


# ---------------------------------------------------------------------------
# 2. Read before plugins load; stays disabled; can be switched on in-place
# ---------------------------------------------------------------------------

def test_disabled_plugin_is_listed_disabled_after_restart_and_turns_on_without_restart(env):
    pm = env["pm"]
    first = env["build_app"]().test_client()
    assert _status(first) == "active"
    assert first.get("/api/demo/ping").status_code == 200

    res = first.post("/api/plugins/demo/disable")
    assert res.status_code == 200, res.get_data(as_text=True)
    assert first.get("/api/demo/ping").status_code == 404

    _simulate_restart(pm)
    second_app = env["build_app"]()
    second = second_app.test_client()

    assert _status(second) == "disabled"
    assert pm.is_plugin_active("demo") is False
    assert second.get("/api/demo/ping").status_code == 404

    res = second.post("/api/plugins/demo/enable")
    assert res.status_code == 200, res.get_data(as_text=True)
    assert res.get_json()["status"] == "active"
    assert _status(second) == "active"
    assert second.get("/api/demo/ping").status_code == 200
    assert json.loads(env["store"].read_text(encoding="utf-8")) == []


# ---------------------------------------------------------------------------
# 3. An unreadable list is logged and named in one GET /api/plugins field
# ---------------------------------------------------------------------------

def test_unreadable_list_is_logged_and_reported_in_one_field(env, caplog):
    env["store"].write_text("{this is not json", encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger="app.plugins.plugins"):
        client = env["build_app"]().test_client()
        res = client.get("/api/plugins")

    assert res.status_code == 200
    body = res.get_json()
    assert isinstance(body.get("disabled_plugins_error"), str)
    assert body["disabled_plugins_error"].strip()
    assert "disabled-plugins.json" in body["disabled_plugins_error"]
    assert any(
        rec.levelno >= logging.WARNING
        and "disabled-plugins.json" in rec.getMessage()
        and "cannot read" in rec.getMessage()
        for rec in caplog.records
    ), caplog.text
    # The plugin list still loads; the error field is the word that says the
    # switched-off list could not be read.
    assert any(p["id"] == "demo" for p in body["plugins"])


# ---------------------------------------------------------------------------
# 4. A failed write answers with an error and changes no state
# ---------------------------------------------------------------------------

def test_failed_write_answers_error_and_state_stays_as_it_was(env, monkeypatch):
    pm = env["pm"]
    store = env["store"]
    client = env["build_app"]().test_client()
    real_mkstemp = tempfile.mkstemp

    def failing_mkstemp(*args, **kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(pm.tempfile, "mkstemp", failing_mkstemp)

    # Switching off fails: error answer, still active, no list file written.
    res = client.post("/api/plugins/demo/disable")
    assert res.status_code >= 400, res.get_data(as_text=True)
    assert res.get_json().get("ok") is False
    assert res.get_json().get("error")
    assert _status(client) == "active"
    assert client.get("/api/demo/ping").status_code == 200
    assert not store.exists()

    # With the write working again, switching off succeeds and is saved.
    monkeypatch.setattr(pm.tempfile, "mkstemp", real_mkstemp)
    res = client.post("/api/plugins/demo/disable")
    assert res.status_code == 200, res.get_data(as_text=True)
    assert _status(client) == "disabled"
    assert json.loads(store.read_text(encoding="utf-8")) == ["demo"]

    # Switching on fails: error answer, still disabled, list unchanged.
    monkeypatch.setattr(pm.tempfile, "mkstemp", failing_mkstemp)
    res = client.post("/api/plugins/demo/enable")
    assert res.status_code >= 400, res.get_data(as_text=True)
    assert res.get_json().get("ok") is False
    assert res.get_json().get("error")
    assert _status(client) == "disabled"
    assert client.get("/api/demo/ping").status_code == 404
    assert json.loads(store.read_text(encoding="utf-8")) == ["demo"]

    # With the write working again, switching on succeeds and clears the list.
    monkeypatch.setattr(pm.tempfile, "mkstemp", real_mkstemp)
    res = client.post("/api/plugins/demo/enable")
    assert res.status_code == 200, res.get_data(as_text=True)
    assert _status(client) == "active"
    assert client.get("/api/demo/ping").status_code == 200
    assert json.loads(store.read_text(encoding="utf-8")) == []


# ---------------------------------------------------------------------------
# 5. A damaged list is never overwritten: the old file is renamed aside
# ---------------------------------------------------------------------------

def _aside_files(data_dir: Path, store: Path):
    return sorted(p for p in data_dir.iterdir() if p.name.startswith(store.name + ".damaged"))


def test_invalid_json_file_is_moved_aside_before_next_toggle(env):
    pm = env["pm"]
    store = env["store"]
    damaged_text = "{this is not json"
    store.write_text(damaged_text, encoding="utf-8")
    client = env["build_app"]().test_client()

    res = client.post("/api/plugins/demo/disable")
    assert res.status_code == 200, res.get_data(as_text=True)

    aside = _aside_files(env["data_dir"], store)
    assert len(aside) == 1, f"damaged list was overwritten, no aside copy: {list(env['data_dir'].iterdir())}"
    assert aside[0].read_text(encoding="utf-8") == damaged_text
    assert store.is_file()
    assert json.loads(store.read_text(encoding="utf-8")) == ["demo"]
    # The error stays visible after the move and names the .damaged copy.
    body = client.get("/api/plugins").get_json()
    assert isinstance(body.get("disabled_plugins_error"), str)
    assert aside[0].name in body["disabled_plugins_error"]
    assert ".damaged" in body["disabled_plugins_error"]

    # The bad file is kept beside the store, not deleted, on later writes either.
    res = client.post("/api/plugins/demo/enable")
    assert res.status_code == 200, res.get_data(as_text=True)
    assert _aside_files(env["data_dir"], store) == aside
    assert aside[0].read_text(encoding="utf-8") == damaged_text
    assert json.loads(store.read_text(encoding="utf-8")) == []
    assert "demo" not in pm._disabled_plugins
    body = client.get("/api/plugins").get_json()
    assert isinstance(body.get("disabled_plugins_error"), str)
    assert aside[0].name in body["disabled_plugins_error"]


# ---------------------------------------------------------------------------
# 6. A list with one bad entry keeps its valid string ids
# ---------------------------------------------------------------------------

def test_bad_entry_keeps_valid_ids(env):
    store = env["store"]
    store.write_text('["demo", 42]', encoding="utf-8")
    client = env["build_app"]().test_client()

    assert _status(client) == "disabled"
    body = client.get("/api/plugins").get_json()
    assert isinstance(body.get("disabled_plugins_error"), str)
    assert "disabled-plugins.json" in body["disabled_plugins_error"]

    # The valid id is live-disabled, so switching it on works and the damaged
    # file is moved aside before the new list is written, never overwritten.
    res = client.post("/api/plugins/demo/enable")
    assert res.status_code == 200, res.get_data(as_text=True)
    aside = _aside_files(env["data_dir"], store)
    assert len(aside) == 1
    assert aside[0].read_text(encoding="utf-8") == '["demo", 42]'
    assert json.loads(store.read_text(encoding="utf-8")) == []
    body = client.get("/api/plugins").get_json()
    assert isinstance(body.get("disabled_plugins_error"), str)
    assert aside[0].name in body["disabled_plugins_error"]


def test_next_toggle_keeps_valid_ids_from_damaged_list(env):
    store = env["store"]
    store.write_text('["other", 42]', encoding="utf-8")
    client = env["build_app"]().test_client()

    res = client.post("/api/plugins/demo/disable")
    assert res.status_code == 200, res.get_data(as_text=True)
    # "other" was a valid entry in the damaged list and must not be lost.
    assert json.loads(store.read_text(encoding="utf-8")) == ["demo", "other"]
    aside = _aside_files(env["data_dir"], store)
    assert len(aside) == 1
    assert aside[0].read_text(encoding="utf-8") == '["other", 42]'
    body = client.get("/api/plugins").get_json()
    assert isinstance(body.get("disabled_plugins_error"), str)
    assert aside[0].name in body["disabled_plugins_error"]


# ---------------------------------------------------------------------------
# 7. Uninstalling prunes the id, so a later reinstall starts switched on
# ---------------------------------------------------------------------------

def test_uninstall_prunes_disabled_id_so_reinstall_is_active(env):
    pm = env["pm"]
    store = env["store"]
    first = env["build_app"]().test_client()
    res = first.post("/api/plugins/demo/disable")
    assert res.status_code == 200, res.get_data(as_text=True)
    assert json.loads(store.read_text(encoding="utf-8")) == ["demo"]

    res = first.delete("/api/plugins/demo")
    assert res.status_code == 200, res.get_data(as_text=True)
    assert res.get_json().get("ok") is True
    assert json.loads(store.read_text(encoding="utf-8")) == []
    assert "demo" not in pm._disabled_plugins

    # Reinstall the same plugin and restart: it comes up switched on.
    _write_demo_plugin(Path(pm.PLUGIN_DIR))
    _simulate_restart(pm)
    second = env["build_app"]().test_client()
    assert _status(second) == "active"
    assert second.get("/api/demo/ping").status_code == 200


def test_failed_list_write_during_uninstall_leaves_plugin_installed(env, monkeypatch):
    pm = env["pm"]
    store = env["store"]
    client = env["build_app"]().test_client()
    res = client.post("/api/plugins/demo/disable")
    assert res.status_code == 200, res.get_data(as_text=True)
    dest = Path(pm.PLUGIN_DIR) / "demo"
    assert dest.is_dir()

    forgot = []
    import app.connect.live_connections as live_connections
    monkeypatch.setattr(live_connections, "forget_plugin", lambda pid: forgot.append(pid))

    def fail_write(plugin_ids):
        raise OSError("disk full")

    monkeypatch.setattr(pm, "_write_disabled_plugins", fail_write)
    res = client.delete("/api/plugins/demo")
    assert res.status_code == 500, res.get_data(as_text=True)
    body = res.get_json()
    assert body.get("ok") is False
    assert "disk full" in body.get("error", "")
    # Nothing was removed: folder, registry entry, disabled list and live state stay.
    assert dest.is_dir(), "plugin folder was removed although the list write failed"
    assert "demo" in pm._registry
    assert "demo" in pm._disabled_plugins
    assert json.loads(store.read_text(encoding="utf-8")) == ["demo"]
    assert forgot == []
    assert _status(client) == "disabled"
