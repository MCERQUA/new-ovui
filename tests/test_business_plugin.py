"""Tests for the plugins/business add-on registration.

Verifies:
1. Zero direct imports from plugins/business in core (app.py, server.py, app/pages/canvas.py,
   app/talk/conversation.py, app/keys/key_page.py, app/keys/vault_routes.py, app/pages/appearance.py,
   app/connect/live_connections.py).
2. With plugins/business present: load_plugins(app, include_bundled=True) registers all
   6 blueprints (/api/biz/v1, /jb/v1, /hub/, /api/hub, /api/intake, /api/forms) and hooks,
   preserving every existing URL.
3. Without plugins/business present: app starts cleanly, all business/hub/jb/intake/forms
   URLs return 404, and core routes keep working without crashing.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest
from flask import Flask

ROOT = Path(__file__).resolve().parents[1]

BUSINESS_MODULES = {
    "plugins.business.biz_routes",
    "plugins.business.hub",
    "plugins.business.hub_connectors",
    "plugins.business.intake",
    "plugins.business.forms",
    "plugins.business.biz",
    "plugins.business.biz.store",
    "plugins.business.biz.sandbox",
    "plugins.business.biz.home_refresh",
}

CORE_FILES = (
    "app.py",
    "server.py",
    "app/pages/canvas.py",
    "app/talk/conversation.py",
    "app/keys/key_page.py",
    "app/keys/vault_routes.py",
    "app/pages/appearance.py",
    "app/connect/live_connections.py",
)


def _core_py_files() -> list[Path]:
    if (ROOT / "app").is_dir():
        return sorted((ROOT / "app").rglob("*.py"))
    return [ROOT / rel for rel in CORE_FILES if (ROOT / rel).is_file()]


def test_core_has_zero_direct_imports_of_business_plugin():
    violations: list[str] = []
    for path in _core_py_files():
        rel = path.relative_to(ROOT).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    if (
                        a.name in BUSINESS_MODULES
                        or a.name.startswith("plugins.business.biz.")
                        or a.name.startswith("plugins.business.")
                    ):
                        violations.append(f"{rel}:{node.lineno} import {a.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                if (
                    node.module in BUSINESS_MODULES
                    or node.module.startswith("plugins.business.biz.")
                    or node.module.startswith("plugins.business.")
                ):
                    violations.append(f"{rel}:{node.lineno} from {node.module}")
                for a in node.names:
                    full = f"{node.module}.{a.name}"
                    if full in BUSINESS_MODULES or full.startswith("plugins.business."):
                        violations.append(f"{rel}:{node.lineno} from {node.module} import {a.name}")
    assert violations == [], f"Core still imports business plugin directly: {violations}"


def test_business_plugin_manifest_and_registration_preserves_all_urls(tmp_path, monkeypatch):
    import app.plugins.plugins as pl

    manifest_path = ROOT / 'plugins' / 'business' / 'plugin.json'
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["id"] == "business"
    assert manifest.get("schemas_dir") == "schemas"

    monkeypatch.setattr(pl, "_registry", {})
    monkeypatch.setattr(pl, "_hooks", {})
    monkeypatch.setattr(pl, "_startup_hooks", {})
    monkeypatch.setattr(pl, "_hooks_bootstrapped", False)
    monkeypatch.setattr(pl, "BUNDLED_PLUGIN_DIR", ROOT / "plugins")
    monkeypatch.setattr(pl, "PLUGIN_DIR", tmp_path / "empty-user-plugins")

    app = Flask("test-with-business")
    pl.load_plugins(app, include_bundled=True)

    assert "business" in pl._registry
    for bp_name in ("biz", "jb_sdk", "hub", "hub_connectors", "intake", "forms"):
        assert bp_name in app.blueprints, f"missing blueprint {bp_name}"

    rules = {r.rule for r in app.url_map.iter_rules()}
    assert "/hub" in rules
    assert "/hub/" in rules
    assert any(r.startswith("/jb/v1/") for r in rules)
    assert any(r.startswith("/api/biz/v1/") for r in rules)
    assert any(r.startswith("/api/intake") for r in rules)
    assert any(r.startswith("/api/forms") for r in rules)

    for hook_name in (
        "api_key_sandbox_check",
        "canvas_platform_page_names",
        "canvas_shell_injection",
        "conversation_system_sections",
        "managed_connector_tenant",
        "managed_connector_state",
        "appearance_storage_dir",
        "staff_origin_auth",
    ):
        assert pl.get_hook(hook_name) is not None, f"missing hook {hook_name}"
    assert "business_home_refresh" in pl._startup_hooks


def test_install_without_business_plugin_starts_and_returns_404(tmp_path, monkeypatch):
    import app.factory as app_factory
    import app.plugins.plugins as pl

    empty_bundled = tmp_path / "empty-bundled"
    empty_user = tmp_path / "empty-user"
    empty_bundled.mkdir()
    empty_user.mkdir()

    monkeypatch.setattr(pl, "_registry", {})
    monkeypatch.setattr(pl, "_hooks", {})
    monkeypatch.setattr(pl, "_startup_hooks", {})
    monkeypatch.setattr(pl, "_hooks_bootstrapped", False)
    monkeypatch.setattr(pl, "BUNDLED_PLUGIN_DIR", empty_bundled)
    monkeypatch.setattr(pl, "PLUGIN_DIR", empty_user)
    monkeypatch.delenv("CANVAS_REQUIRE_AUTH", raising=False)

    app, sock = app_factory.create_app(config_override={"TESTING": True, "RATELIMIT_ENABLED": False})
    pl.load_plugins(app, sock=sock, include_bundled=True)

    assert "business" not in pl._registry
    client = app.test_client()
    for url in ("/hub/", "/hub/version.json", "/jb/v1/jb.js", "/api/biz/v1/company", "/api/intake/health", "/api/forms/submit"):
        resp = client.get(url)
        assert resp.status_code == 404, f"{url} returned {resp.status_code}, expected 404"


def test_load_app_hooks_caches_module_and_never_duplicates_before_request():
    """Calling _bootstrap_bundled_hooks, load_app_hooks twice, and load_plugins loads register.py once."""
    import app.factory as app_factory
    import app.plugins.plugins as pl

    app, _ = app_factory.create_app({"TESTING": True, "RATELIMIT_ENABLED": False})
    pl._bootstrap_bundled_hooks()
    pl.load_app_hooks(app)
    pl.load_app_hooks(app)
    pl.load_plugins(app, include_bundled=True)

    before_names = [getattr(fn, "__name__", "") for fn in app.before_request_funcs.get(None, ())]
    after_names = [getattr(fn, "__name__", "") for fn in app.after_request_funcs.get(None, ())]
    assert before_names.count("staff_host_gate") == 1, before_names
    assert after_names.count("staff_host_headers") == 1, after_names


@pytest.mark.parametrize("env_name, origin_url, host_header", [
    ("BIZ_STAFF_ORIGIN", "https://staff-acme.example.com", "staff-acme.example.com"),
    ("OWNER_KEY_ORIGIN", "https://keys-acme.example.com", "keys-acme.example.com"),
])
def test_protected_origin_fails_closed_when_business_manifest_broken(
    tmp_path, monkeypatch, env_name, origin_url, host_header
):
    """If BIZ_STAFF_ORIGIN or OWNER_KEY_ORIGIN is set and plugin.json is broken, requests on that Host are refused."""
    import app.factory as app_factory
    import app.plugins.plugins as pl

    broken_plugins = tmp_path / "bundled-plugins"
    biz_dir = broken_plugins / "business"
    biz_dir.mkdir(parents=True)
    (biz_dir / "plugin.json").write_text("{not valid json", encoding="utf-8")

    monkeypatch.setenv(env_name, origin_url)
    monkeypatch.setattr(pl, "BUNDLED_PLUGIN_DIR", broken_plugins)
    monkeypatch.setattr(pl, "PLUGIN_DIR", tmp_path / "empty-plugins")
    monkeypatch.setattr(pl, "_hooks", {})
    monkeypatch.setattr(pl, "_hooks_bootstrapped", False)
    monkeypatch.setattr(pl, "_loaded_modules", {})

    app, _ = app_factory.create_app({"TESTING": True, "RATELIMIT_ENABLED": False})
    assert "business" in app.extensions.get("plugin_app_hooks_failed", {})

    client = app.test_client()
    for path in ("/", "/api/health", "/hub/"):
        resp = client.get(path, headers={"Host": host_header})
        assert resp.status_code == 503, (env_name, path, resp.status_code, resp.get_data(as_text=True))
        assert resp.get_json()["code"] == "origin_gate_unavailable"


def test_protected_origin_fails_closed_when_bind_app_throws(tmp_path, monkeypatch):
    """If the business add-on throws while binding, requests to BIZ_STAFF_ORIGIN are refused."""
    import app.factory as app_factory
    import app.plugins.plugins as pl

    broken_plugins = tmp_path / "bundled-plugins"
    biz_dir = broken_plugins / "business"
    biz_dir.mkdir(parents=True)
    (biz_dir / "plugin.json").write_text(
        json.dumps({"id": "business", "app_hooks": {"module": "register.py", "bind_app": "bind_business_app"}}),
        encoding="utf-8",
    )
    (biz_dir / "register.py").write_text("def bind_business_app(app):\n    raise RuntimeError('boom')\n", encoding="utf-8")

    monkeypatch.setenv("BIZ_STAFF_ORIGIN", "https://staff-broken.example.com")
    monkeypatch.setattr(pl, "BUNDLED_PLUGIN_DIR", broken_plugins)
    monkeypatch.setattr(pl, "PLUGIN_DIR", tmp_path / "empty-plugins")
    monkeypatch.setattr(pl, "_hooks", {})
    monkeypatch.setattr(pl, "_hooks_bootstrapped", False)
    monkeypatch.setattr(pl, "_loaded_modules", {})

    app, _ = app_factory.create_app({"TESTING": True, "RATELIMIT_ENABLED": False})
    assert "business" in app.extensions.get("plugin_app_hooks_failed", {})

    resp = app.test_client().get("/", headers={"Host": "staff-broken.example.com"})
    assert resp.status_code == 503
    assert resp.get_json()["code"] == "origin_gate_unavailable"
