"""General multi-provider plugin hooks: one fixed plain-dict shape per hook.

Core never asks a program or add-on by name: page_routes is bound by
create_app() and agent_capabilities answers the gateway question. Every hook
refuses any other shape at registration, naming the plugin and the key.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from flask import Flask

from app.plugins import hooks
from app.plugins import plugins as plugin_registry

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def providers(monkeypatch):
    """An empty multi-provider registry that does not bootstrap bundled plugins."""
    monkeypatch.setattr(plugin_registry, "_hook_providers", {})
    monkeypatch.setattr(plugin_registry, "_hook_provider_keys", {})
    monkeypatch.setattr(plugin_registry, "_hook_provider_owners", {})
    monkeypatch.setattr(plugin_registry, "_current_plugin_id", None)
    monkeypatch.setattr(plugin_registry, "_hooks_bootstrapped", True)
    return plugin_registry


def _plain_app():
    app = Flask("test-plugin-hooks")
    app.config["TESTING"] = True
    return app


# --- bundled example add-on and core connections ---------------------------

def test_create_app_serves_the_example_addon_page_route_over_http(monkeypatch):
    monkeypatch.setattr(plugin_registry, "_hook_providers", {})
    monkeypatch.setattr(plugin_registry, "_hook_provider_keys", {})
    monkeypatch.setattr(plugin_registry, "_hook_provider_owners", {})
    monkeypatch.setattr(plugin_registry, "_hooks_bootstrapped", False)

    from app.factory import create_app
    app, _sock = create_app(config_override={"TESTING": True})

    response = app.test_client().get("/example-gateway/ping")
    assert response.status_code == 200
    assert response.get_json() == {"ok": True, "gateway": "example-gateway"}
    assert "/example-gateway/ping" in {
        rule.rule for rule in app.url_map.iter_rules()
    }
    exact, prefixes = hooks.page_route_public_paths(app)
    assert exact == frozenset()
    assert prefixes == ()
    example_rule = next(rule for rule in app.url_map.iter_rules()
                        if rule.rule == "/example-gateway/ping")
    assert not hooks.page_route_rule_opens_public(app, example_rule)
    assert app.extensions.get("plugin_hook_failures") == {}


def _run_whole_app(tmp_path, *, auth_enabled):
    """Run app.main in its own process with a test provider registered before create_app."""
    env = {k: v for k, v in os.environ.items() if k not in (
        "OVU_EXT_DIR", "OVU_CLIENTS_ROOT", "PLATFORM_CONFIG_DIR", "ALLOWED_USER_IDS",
        "CLERK_PUBLISHABLE_KEY", "VITE_CLERK_PUBLISHABLE_KEY", "CANVAS_REQUIRE_AUTH",
        "AGENT_API_KEY", "UPLOADS_AUTH_MODE", "JAMBOT_TENANT",
    )}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["JAMBOT_TENANT"] = "probe"
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    if auth_enabled:
        env["CLERK_PUBLISHABLE_KEY"] = "pk_" + "test_plugin_hooks_whole_app"
    else:
        env["CANVAS_REQUIRE_AUTH"] = "true"
    run = subprocess.run(
        [sys.executable, str(ROOT / "tests" / "running_plugin_hooks_probe.py"), str(runtime)],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=240,
    )
    lines = [line for line in run.stdout.splitlines() if line.startswith("PROBE")]
    assert run.returncode == 0 and lines, run.stderr[-4000:]
    return json.loads(lines[-1][len("PROBE"):])


def _status(data, method, path):
    for answer in data["answers"]:
        if answer["method"] == method and answer["path"] == path:
            return answer["status"]
    raise AssertionError(f"{method} {path} was not asked")


CORE_API_ROUTES = [
    ("GET", "/api/plugins"),
    ("GET", "/api/commands"),
    ("GET", "/api/session"),
    ("GET", "/api/memory-status"),
    ("GET", "/api/services/catalog"),
    ("POST", "/api/workspace/mkdir"),
]


def test_whole_app_prefix_opening_is_only_the_providers_own_rules(tmp_path):
    data = _run_whole_app(tmp_path, auth_enabled=True)
    statuses = {(a["method"], a["path"]): a["status"] for a in data["answers"]}
    assert data["rules"] > 400
    assert _status(data, "GET", "/api/zz/ping") == 200
    refused = {path for method, path in CORE_API_ROUTES
               if _status(data, method, path) in (401, 403, 503)}
    assert len(refused) >= 5, statuses
    assert _status(data, "POST", "/api/workspace/mkdir") in (401, 403, 503), statuses
    # No matched rule (404) is not opened by the add-on prefix.
    assert _status(data, "GET", "/api/zz/missing") in (401, 403, 503), statuses
    # A core route with the same path as an add-on rule: opening dropped and error named.
    assert _status(data, "GET", "/api/plugins") in (401, 403, 503), statuses
    failures = data["hook_failures"].get("collide-plugin", [])
    assert failures and any("/api/plugins" in message and "page_routes" in message
                            for message in failures), data["hook_failures"]
    assert "zz-plugin" not in data["hook_failures"]
    # The shipped example add-on no longer opens its route to strangers.
    assert _status(data, "GET", "/example-gateway/ping") != 200, statuses


def test_whole_app_fail_closed_opening_is_only_the_providers_own_rules(tmp_path):
    data = _run_whole_app(tmp_path, auth_enabled=False)
    statuses = {(a["method"], a["path"]): a["status"] for a in data["answers"]}
    assert _status(data, "GET", "/api/zz/ping") == 200
    refused = {path for method, path in CORE_API_ROUTES
               if _status(data, method, path) in (401, 403, 503)}
    assert len(refused) >= 5, statuses
    assert _status(data, "POST", "/api/workspace/mkdir") == 503, statuses
    assert _status(data, "GET", "/api/zz/missing") == 503, statuses
    assert _status(data, "GET", "/api/plugins") == 503, statuses
    failures = data["hook_failures"].get("collide-plugin", [])
    assert failures and any("/api/plugins" in message and "page_routes" in message
                            for message in failures), data["hook_failures"]
    assert _status(data, "GET", "/example-gateway/ping") != 200, statuses


def test_example_gateway_fills_agent_capabilities_with_fixed_shape(monkeypatch):
    monkeypatch.setattr(plugin_registry, "_hook_providers", {})
    monkeypatch.setattr(plugin_registry, "_hook_provider_keys", {})
    monkeypatch.setattr(plugin_registry, "_hook_provider_owners", {})
    monkeypatch.setattr(plugin_registry, "_hooks_bootstrapped", False)

    caps = hooks.get_agent_capabilities("example-gateway")
    assert caps == frozenset({"streaming", "echo"})
    assert hooks.agent_has_capability("example-gateway", "echo")
    assert not hooks.agent_has_capability("example-gateway", "tool-events")
    assert not hooks.agent_has_capability("some-other-gateway", "echo")
    registered = plugin_registry.get_hook_providers(hooks.AGENT_CAPABILITIES)
    assert any(p.get("gateway_id") == "example-gateway" for p in registered)


def test_gateway_reports_tools_uses_the_capability_hook_not_the_program_name(providers):
    from app.talk.conversation import gateway_reports_tools
    assert gateway_reports_tools("custom-gateway") is False
    providers.register_hook_provider(hooks.AGENT_CAPABILITIES, {
        "gateway_id": "custom-gateway", "capabilities": ["tool-events"],
    }, plugin="custom-plugin")
    assert gateway_reports_tools("custom-gateway") is True


# --- one shape, refused with plugin and key --------------------------------

def test_hook_provider_registration_is_idempotent_with_a_key(providers):
    first = object()
    providers.register_hook_provider("demo_hook", first)
    providers.register_hook_provider("demo_hook", first)
    assert providers.get_hook_providers("demo_hook") == [first]

    keyed_one = object()
    keyed_two = object()
    providers.register_hook_provider("demo_hook", keyed_one, key="one")
    providers.register_hook_provider("demo_hook", keyed_two, key="one")
    assert providers.get_hook_providers("demo_hook") == [first, keyed_two]


@pytest.mark.parametrize("name,bad,expected_key", [
    (hooks.PAGE_ROUTES,
     {"id": "p", "bind": lambda app: None, "blueprint": object()}, "blueprint"),
    (hooks.AGENT_CAPABILITIES,
     {"gateway_id": "gw", "capabilities": "streaming"}, "capabilities"),
    (hooks.KEY_DESTINATIONS,
     {"id": "dest", "env_file": "sub/file.env"}, "env_file"),
    (hooks.INSTRUCTIONS_FOLDERS,
     {"scope": "agent", "files": {"soul": {"path": "SOUL.md", "extra": 1}}}, "extra"),
    (hooks.HEALTH_CHECKS,
     {"name": "probe", "check": "not-callable"}, "check"),
    (hooks.ADMIN_ACTIONS,
     {"name": "act", "handler": "not-callable"}, "handler"),
])
def test_bad_provider_shape_is_refused_naming_plugin_and_key(
        providers, name, bad, expected_key):
    with pytest.raises(hooks.HookShapeError) as excinfo:
        providers.register_hook_provider(
            name, bad, key="provider-key", plugin="bad-plugin")
    message = str(excinfo.value)
    assert "bad-plugin" in message
    assert "provider-key" in message
    assert expected_key in message
    assert providers.get_hook_providers(name) == []


@pytest.mark.parametrize("name,bad", [
    (hooks.PAGE_ROUTES, lambda app: None),
    (hooks.AGENT_CAPABILITIES, ["streaming"]),
    (hooks.KEY_DESTINATIONS, object()),
    (hooks.INSTRUCTIONS_FOLDERS, "agent"),
    (hooks.HEALTH_CHECKS, (lambda: True,)),
    (hooks.ADMIN_ACTIONS, None),
])
def test_non_dict_provider_is_refused(providers, name, bad):
    with pytest.raises(hooks.HookShapeError) as excinfo:
        providers.register_hook_provider(name, bad, plugin="shape-plugin")
    assert "shape-plugin" in str(excinfo.value)
    assert "plain dict" in str(excinfo.value)


def test_missing_key_is_refused_naming_the_key(providers):
    with pytest.raises(hooks.HookShapeError) as excinfo:
        providers.register_hook_provider(
            hooks.AGENT_CAPABILITIES, {"gateway_id": "gw"}, plugin="missing-key-plugin")
    assert "missing-key-plugin" in str(excinfo.value)
    assert "capabilities" in str(excinfo.value)


def test_plugin_load_context_names_the_plugin(providers):
    plugin_registry._current_plugin_id = "from-context"
    with pytest.raises(hooks.HookShapeError) as excinfo:
        providers.register_hook_provider(
            hooks.HEALTH_CHECKS, {"name": "probe", "check": lambda: True, "extra": 1})
    assert "from-context" in str(excinfo.value)
    assert "extra" in str(excinfo.value)


# --- page_routes: opens only its own routes, exact https origins ------------

def test_page_routes_binds_once_and_exposes_metadata(providers):
    app = _plain_app()
    bound = []

    def bind(flask_app):
        bound.append(flask_app)
        flask_app.add_url_rule("/plugin-page", "plugin_page", lambda: "page")
        flask_app.add_url_rule("/plugin-assets/app.js", "plugin_asset", lambda: "js")
        flask_app.add_url_rule("/plugin-ws", "plugin_ws", lambda: "ws")

    providers.register_hook_provider(hooks.PAGE_ROUTES, {
        "id": "demo-pages",
        "bind": bind,
        "public_exact": ["/plugin-page", "/plugin-ws"],
        "public_prefixes": ["/plugin-assets/"],
        "ws_origin_paths": ["/plugin-ws"],
        "cors_origins": ["https://plugin.example", "https://plugin.example:8443"],
    }, key="demo-pages", plugin="demo-plugin")

    assert hooks.bind_page_routes(app) == 1
    assert hooks.bind_page_routes(app) == 0
    assert bound == [app]
    assert app.test_client().get("/plugin-page").get_data(as_text=True) == "page"

    exact, prefixes = hooks.page_route_public_paths(app)
    assert exact == frozenset({"/plugin-page", "/plugin-ws"})
    assert prefixes == ("/plugin-assets/",)
    assert hooks.page_route_ws_origin_paths(app) == frozenset({"/plugin-ws"})
    assert hooks.page_route_cors_origins(app) == (
        "https://plugin.example", "https://plugin.example:8443",
    )
    assert app.extensions["plugin_hook_failures"] == {}


def test_public_prefix_chooses_only_the_providers_own_rules(providers):
    app = _plain_app()

    def bind(flask_app):
        flask_app.add_url_rule("/api/zz/ping", "zz_ping", lambda: "plugin")
        flask_app.add_url_rule("/plugin-private", "plugin_private", lambda: "private")

    providers.register_hook_provider(hooks.PAGE_ROUTES, {
        "id": "api-own",
        "bind": bind,
        "public_prefixes": ["/api/"],
    }, plugin="api-own-plugin")
    assert hooks.bind_page_routes(app) == 1

    # Registered after the add-on binds, as app.main's blueprints are.
    app.add_url_rule("/api/core/read", "core_read", lambda: "core")
    by_endpoint = {rule.endpoint: rule for rule in app.url_map.iter_rules()}
    assert hooks.page_route_rule_opens_public(app, by_endpoint["zz_ping"])
    assert not hooks.page_route_rule_opens_public(app, by_endpoint["plugin_private"])
    assert not hooks.page_route_rule_opens_public(app, by_endpoint["core_read"])
    assert not hooks.page_route_rule_opens_public(app, None)
    assert hooks.finalize_page_routes(app) == 0
    assert hooks.page_route_rule_opens_public(app, by_endpoint["zz_ping"])


def test_ws_origin_paths_chooses_only_the_providers_own_rules(providers):
    app = _plain_app()
    providers.register_hook_provider(hooks.PAGE_ROUTES, {
        "id": "ws-own",
        "bind": lambda flask_app: flask_app.add_url_rule(
            "/plugin-ws", "plugin_ws", lambda: "ws"),
        "ws_origin_paths": ["/plugin-ws"],
    }, plugin="ws-own-plugin")
    assert hooks.bind_page_routes(app) == 1
    app.add_url_rule("/core-ws", "core_ws", lambda: "core")
    by_endpoint = {rule.endpoint: rule for rule in app.url_map.iter_rules()}
    assert hooks.page_route_rule_checks_ws_origin(app, by_endpoint["plugin_ws"])
    assert not hooks.page_route_rule_checks_ws_origin(app, by_endpoint["core_ws"])
    assert not hooks.page_route_rule_checks_ws_origin(app, None)


def test_finalize_reports_core_collision_and_drops_that_opening(providers):
    app = _plain_app()

    def bind(flask_app):
        flask_app.add_url_rule("/api/plugins", "plugin_plugins", lambda: "plugin")
        flask_app.add_url_rule("/api/zz/ping", "plugin_ping", lambda: "ping")

    providers.register_hook_provider(hooks.PAGE_ROUTES, {
        "id": "collide-pages",
        "bind": bind,
        "public_prefixes": ["/api/"],
    }, plugin="collide-plugin")
    assert hooks.bind_page_routes(app) == 1

    # Core registers a route with the same path text after the add-on bound.
    app.add_url_rule("/api/plugins", "core_plugins", lambda: "core")
    assert hooks.finalize_page_routes(app) == 1

    by_endpoint = {rule.endpoint: rule for rule in app.url_map.iter_rules()}
    assert hooks.page_route_rule_opens_public(app, by_endpoint["plugin_ping"])
    assert not hooks.page_route_rule_opens_public(app, by_endpoint["plugin_plugins"])
    assert not hooks.page_route_rule_opens_public(app, by_endpoint["core_plugins"])

    failure = app.extensions["plugin_page_routes_failed"]["collide-pages"]
    assert "collide-plugin" in failure
    assert "/api/plugins" in failure
    assert "page_routes" in failure
    assert app.extensions["plugin_hook_failures"]["collide-plugin"] == [failure]

    # Finalizing again keeps one error message.
    hooks.finalize_page_routes(app)
    assert app.extensions["plugin_hook_failures"]["collide-plugin"] == [failure]


@pytest.mark.parametrize("prefix", [
    "/", "/no-end", "no-start/", "no-slash", "/a//b/", "/../", "/a/../",
])
def test_page_routes_refuses_bad_public_prefixes(providers, prefix):
    with pytest.raises(hooks.HookShapeError) as excinfo:
        providers.register_hook_provider(hooks.PAGE_ROUTES, {
            "id": "p", "bind": lambda app: None, "public_prefixes": [prefix],
        }, plugin="prefix-plugin")
    assert "prefix-plugin" in str(excinfo.value)
    assert "public_prefixes" in str(excinfo.value)


@pytest.mark.parametrize("origin", [
    "*", "http://plugin.example", "https://*.plugin.example",
    "^https://plugin.example$", "https://plugin.example/",
    "https://plugin.example/path", "https://plugin.example?x=1",
    "https://plugin.example:bad", "https://plugin.example:",
])
def test_page_routes_refuses_non_exact_https_cors_origins(providers, origin):
    with pytest.raises(hooks.HookShapeError) as excinfo:
        providers.register_hook_provider(hooks.PAGE_ROUTES, {
            "id": "p", "bind": lambda app: None, "cors_origins": [origin],
        }, plugin="cors-plugin")
    message = str(excinfo.value)
    assert "cors-plugin" in message
    assert "cors_origins" in message


def test_public_exact_covering_core_route_is_refused(providers):
    app = _plain_app()
    app.add_url_rule("/core/page", "core_page", lambda: "core")

    providers.register_hook_provider(hooks.PAGE_ROUTES, {
        "id": "exact-core",
        "bind": lambda flask_app: flask_app.add_url_rule(
            "/plugin/page", "plugin_page", lambda: "plugin"),
        "public_exact": ["/core/page"],
    }, plugin="exact-core-plugin")

    assert hooks.bind_page_routes(app) == 0
    failure = app.extensions["plugin_page_routes_failed"]["exact-core"]
    assert "exact-core-plugin" in failure and "public_exact" in failure
    assert app.extensions["plugin_hook_failures"]["exact-core-plugin"] == [failure]
    assert hooks.page_route_public_paths(app)[0] == frozenset()


def test_public_exact_not_added_by_provider_is_refused(providers):
    app = _plain_app()
    providers.register_hook_provider(hooks.PAGE_ROUTES, {
        "id": "exact-missing",
        "bind": lambda flask_app: flask_app.add_url_rule(
            "/other", "other", lambda: "other"),
        "public_exact": ["/not-added"],
    }, plugin="exact-missing-plugin")
    assert hooks.bind_page_routes(app) == 0
    failure = app.extensions["plugin_page_routes_failed"]["exact-missing"]
    assert "not-added" in failure and "public_exact" in failure


def test_public_prefix_covering_core_route_is_refused(providers):
    app = _plain_app()
    app.add_url_rule("/api/core", "core_api", lambda: "core")
    providers.register_hook_provider(hooks.PAGE_ROUTES, {
        "id": "prefix-core",
        "bind": lambda flask_app: flask_app.add_url_rule(
            "/api/plugin", "plugin_api", lambda: "plugin"),
        "public_prefixes": ["/api/"],
    }, plugin="prefix-core-plugin")
    assert hooks.bind_page_routes(app) == 0
    failure = app.extensions["plugin_page_routes_failed"]["prefix-core"]
    assert "prefix-core-plugin" in failure and "public_prefixes" in failure
    assert "/api/core" in failure


def test_public_prefix_covering_no_own_route_is_refused(providers):
    app = _plain_app()
    providers.register_hook_provider(hooks.PAGE_ROUTES, {
        "id": "prefix-empty",
        "bind": lambda flask_app: None,
        "public_prefixes": ["/plug/"],
    }, plugin="prefix-empty-plugin")
    assert hooks.bind_page_routes(app) == 0
    failure = app.extensions["plugin_page_routes_failed"]["prefix-empty"]
    assert "public_prefixes" in failure and "/plug/" in failure


def test_ws_origin_paths_covering_core_route_is_refused(providers):
    app = _plain_app()
    app.add_url_rule("/ws/core", "core_ws", lambda: "core")
    providers.register_hook_provider(hooks.PAGE_ROUTES, {
        "id": "ws-core",
        "bind": lambda flask_app: flask_app.add_url_rule(
            "/ws/plugin", "plugin_ws", lambda: "plugin"),
        "ws_origin_paths": ["/ws/core"],
    }, plugin="ws-core-plugin")
    assert hooks.bind_page_routes(app) == 0
    failure = app.extensions["plugin_page_routes_failed"]["ws-core"]
    assert "ws-core-plugin" in failure and "ws_origin_paths" in failure


def test_failed_bind_is_recorded_for_the_admin_plugin_list(providers, monkeypatch):
    app = _plain_app()

    def halfway(flask_app):
        flask_app.add_url_rule("/halfway", "halfway", lambda: "started")
        raise RuntimeError("cannot finish bind")

    providers.register_hook_provider(hooks.PAGE_ROUTES, {
        "id": "halfway-provider", "bind": halfway,
    }, plugin="broken-plugin")
    providers.register_hook_provider(hooks.PAGE_ROUTES, {
        "id": "working-provider",
        "bind": lambda flask_app: flask_app.add_url_rule(
            "/working", "working", lambda: "yes"),
    }, plugin="working-plugin")

    assert hooks.bind_page_routes(app) == 1
    assert "RuntimeError: cannot finish bind" in app.extensions["plugin_hook_failures"]["broken-plugin"]
    assert app.test_client().get("/working").status_code == 200
    assert app.test_client().get("/halfway").status_code == 200

    from app.plugins import plugins_routes
    admin_app = _plain_app()
    admin_app.extensions["plugin_hook_failures"] = dict(
        app.extensions["plugin_hook_failures"])
    monkeypatch.setattr(plugins_routes, "get_installed_plugins", lambda: [
        {"id": "broken-plugin", "name": "Broken", "description": "fails"},
        {"id": "working-plugin", "name": "Working", "description": "ok"},
    ])
    admin_app.register_blueprint(plugins_routes.plugins_bp)
    listed = admin_app.test_client().get("/api/plugins").get_json()["plugins"]
    by_id = {item["id"]: item for item in listed}
    assert by_id["broken-plugin"]["hook_errors"] == [
        "RuntimeError: cannot finish bind",
    ]
    assert by_id["working-plugin"]["hook_errors"] == []

    admin_html = (Path(__file__).resolve().parent.parent / "web" / "admin" / "index.html").read_text()
    assert "p.hook_errors" in admin_html
    assert "Hook bind failed" in admin_html


# --- the other hooks keep one fixed shape (connected in later PRs) ----------

def test_agent_capabilities_reads_fixed_dict_provider(providers):
    providers.register_hook_provider(hooks.AGENT_CAPABILITIES, {
        "gateway_id": "gw-one", "capabilities": {"steer", "sessions"},
    }, plugin="caps-plugin")
    assert hooks.get_agent_capabilities("gw-one") == frozenset({"steer", "sessions"})
    assert hooks.get_agent_capabilities("unknown") == frozenset()
    assert hooks.agent_has_capability("gw-one", "sessions")


@pytest.mark.parametrize("env_file", ["sub/file.env", "../escape.env", "..", "a/b"])
def test_key_destinations_env_file_is_a_plain_file_name(providers, env_file):
    with pytest.raises(hooks.HookShapeError) as excinfo:
        providers.register_hook_provider(
            hooks.KEY_DESTINATIONS, {"id": "dest", "env_file": env_file}, plugin="env-plugin")
    assert "env-plugin" in str(excinfo.value)
    assert "env_file" in str(excinfo.value)


@pytest.mark.parametrize("name,good", [
    (hooks.KEY_DESTINATIONS, {"id": "dest", "env_file": ".dest.env"}),
    (hooks.INSTRUCTIONS_FOLDERS,
     {"scope": "agent", "folder": "/tmp", "files": {"soul": {"path": "SOUL.md"}}}),
    (hooks.HEALTH_CHECKS, {"name": "probe", "check": lambda: True}),
    (hooks.ADMIN_ACTIONS, {"name": "act", "handler": lambda: None}),
])
def test_other_hooks_accept_their_fixed_shape(providers, name, good):
    providers.register_hook_provider(name, good, plugin="shape-ok-plugin")
    assert providers.get_hook_providers(name) == [good]
