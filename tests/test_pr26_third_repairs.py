"""Regression tests for the third pass on PR 26 (host letter 003).

One test set for each fault: a refused destination is refused under every name
and reads the destination list once per save; catalog bases resolve before
extensions in either order; a missing provision helper is not silent while an
active plugin asks for the key and nothing was delivered.
"""

import json
from pathlib import Path

import pytest


def _vault_paths(tmp_path, monkeypatch, catalog):
    import app.keys.vault as vault

    platform = tmp_path / "platform"
    platform.mkdir(parents=True)
    catalog_path = platform / ("platform-" + "cred" + "entials.json")
    catalog_path.write_text(json.dumps({"version": 1, "credentials": catalog}))
    clients = tmp_path / "clients"
    (clients / "acme" / "compose").mkdir(parents=True)
    for attr, value in (
        ("_CLIENTS_DIR", clients),
        ("_RUNTIME_VAULT_DIR", tmp_path / "runtime-vault"),
        ("_PLUGINS_DIR", tmp_path / "no-plugins"),
        ("_PLATFORM_CATALOG_PATH", catalog_path),
        ("_PLATFORM_OAUTH_PATH", catalog_path.parent / "oauth.json"),
        ("_PLATFORM_OAUTH_ENV", catalog_path.parent / ".oauth.env"),
        ("_BUILTIN_CATALOG_PATH", catalog_path.parent / "no-builtins.json"),
        ("_catalog_cache", None),
        ("_catalog_mtime", 0),
        ("_schedule_container_restart", lambda name: None),
        ("_tell_host_if_not_delivered", lambda *a, **k: None),
    ):
        monkeypatch.setattr(vault, attr, value)
    return vault, clients


SAMPLE_DESTINATION = {
    "id": "sample",
    "label": "Sample",
    "service": "sample-svc",
    "container_name": "sample-box",
    "env_file": ".sample.env",
}


@pytest.mark.parametrize("consumer", ["sample", "sample-svc", "sample-box"])
def test_refused_destination_is_refused_under_all_names_and_read_once(tmp_path, monkeypatch, consumer):
    from app.plugins import hooks, plugins

    monkeypatch.setattr(plugins, "_registry", {})
    reads = []

    def destinations():
        reads.append(1)
        return [SAMPLE_DESTINATION]

    monkeypatch.setattr(hooks, "get_key_destinations", destinations)
    vault, clients = _vault_paths(tmp_path, monkeypatch, [{
        "id": "demo",
        "name": "Demo",
        "type": "api_key",
        "env_var": "DEMO_KEY",
        "consumers": {consumer: {"type": "env_file"}},
    }])
    monkeypatch.setattr(vault, "_RESTART_SERVICES", ("openvoiceui", "openclaw"))
    calls = []
    monkeypatch.setattr(
        vault,
        "_sync_to_plugin_via_provision_service",
        lambda username, plugin_id, env_vars, consumer_cfg: calls.append(
            (username, plugin_id, env_vars, consumer_cfg)
        ) or True,
    )
    vault.ensure_vault("acme")

    vault.set_credential("acme", "demo", value="made-up-value-123")

    assert reads == [1]
    assert calls == []
    assert not (clients / "acme" / "compose" / ".sample.env").exists()
    entry = vault.read_vault("acme")["credentials"]["demo"]
    assert consumer in entry.get("not_delivered", {})
    answer = vault.not_active_answer("acme", "demo")
    assert answer and answer["active"] is False and consumer in answer["not_delivered"]


def test_unreadable_destination_list_never_calls_helper_and_says_not_delivered(tmp_path, monkeypatch):
    from app.plugins import hooks, plugins

    monkeypatch.setattr(plugins, "_registry", {})
    reads = []

    def unreadable():
        reads.append(1)
        raise RuntimeError("destination registry unavailable")

    monkeypatch.setattr(hooks, "get_key_destinations", unreadable)
    vault, _clients = _vault_paths(tmp_path, monkeypatch, [{
        "id": "demo",
        "name": "Demo",
        "type": "api_key",
        "env_var": "DEMO_KEY",
        "consumers": {"sample": {"type": "env_file"}},
    }])
    monkeypatch.setattr(vault, "_RESTART_SERVICES", ("openvoiceui", "openclaw"))
    calls = []
    monkeypatch.setattr(
        vault,
        "_sync_to_plugin_via_provision_service",
        lambda username, plugin_id, env_vars, consumer_cfg: calls.append(
            (username, plugin_id, env_vars, consumer_cfg)
        ) or True,
    )
    vault.ensure_vault("acme")

    vault.set_credential("acme", "demo", value="made-up-value-123")

    assert reads == [1]
    assert calls == []
    entry = vault.read_vault("acme")["credentials"]["demo"]
    assert "sample" in entry.get("not_delivered", {})
    answer = vault.not_active_answer("acme", "demo")
    assert answer and answer["active"] is False and answer["not_delivered"] == ["sample"]


def test_readable_empty_destination_list_is_not_unreadable(tmp_path, monkeypatch):
    from app.plugins import hooks, plugins

    monkeypatch.setattr(plugins, "_registry", {})
    reads = []

    def empty():
        reads.append(1)
        return []

    monkeypatch.setattr(hooks, "get_key_destinations", empty)
    vault, _clients = _vault_paths(tmp_path, monkeypatch, [{
        "id": "demo",
        "name": "Demo",
        "type": "api_key",
        "env_var": "DEMO_KEY",
        "consumers": {"sample": {"type": "env_file"}},
    }])
    monkeypatch.setattr(vault, "_RESTART_SERVICES", ("openvoiceui", "openclaw"))
    calls = []
    monkeypatch.setattr(
        vault,
        "_sync_to_plugin_via_provision_service",
        lambda username, plugin_id, env_vars, consumer_cfg: calls.append(
            (username, plugin_id, env_vars, consumer_cfg)
        ) or True,
    )
    vault.ensure_vault("acme")

    vault.set_credential("acme", "demo", value="made-up-value-123")

    assert reads == [1]
    assert len(calls) == 1 and calls[0][1] == "sample"
    entry = vault.read_vault("acme")["credentials"]["demo"]
    assert "not_delivered" not in entry


def _plugin(plugin_id, credentials):
    return {
        "id": plugin_id,
        "name": plugin_id.title(),
        "_status": "active",
        "credentials": credentials,
    }


@pytest.mark.parametrize("order", [("extra", "base"), ("base", "extra")])
def test_catalog_resolves_all_bases_before_extensions(tmp_path, monkeypatch, order):
    from app.plugins import plugins

    vault, _clients = _vault_paths(tmp_path, monkeypatch, [])
    manifests = {
        "base": _plugin("base", [{
            "id": "demo",
            "name": "Demo",
            "type": "api_key",
            "env_var": "DEMO_KEY",
            "consumers": {"base": {"type": "env_file"}},
        }]),
        "extra": _plugin("extra", [{
            "id": "demo",
            "extend": True,
            "consumers": {"extra": {"type": "env_file"}},
        }]),
        "orphan": _plugin("orphan", [{
            "id": "missing",
            "extend": True,
            "consumers": {"ghost": {"type": "env_file"}},
        }]),
    }
    registry_order = ("orphan", *order)
    monkeypatch.setattr(plugins, "_registry", {name: manifests[name] for name in registry_order})

    merged = {c["id"]: c for c in vault.get_merged_catalog()}
    assert set(merged) == {"demo"}
    assert set(merged["demo"]["consumers"]) == {"base", "extra"}


def test_active_bundled_plugin_missing_helper_is_not_delivered_and_route_says_so(tmp_path, monkeypatch):
    from flask import Flask

    from app.keys.vault_routes import vault_bp
    from app.plugins import hooks, plugins

    manifest = _plugin("demo-addon", [{
        "id": "demo",
        "name": "Demo",
        "type": "api_key",
        "env_var": "DEMO_KEY",
        "consumers": {"demo-addon": {"type": "env_file"}},
    }])
    monkeypatch.setattr(plugins, "_registry", {manifest["id"]: manifest})
    monkeypatch.setattr(hooks, "get_key_destinations", lambda: [])
    vault, _clients = _vault_paths(tmp_path, monkeypatch, [])
    monkeypatch.setattr(vault, "_RESTART_SERVICES", ("openvoiceui", "openclaw"))
    monkeypatch.setattr(vault, "_sync_to_plugin_via_provision_service", lambda *a: None)
    monkeypatch.setenv("JAMBOT_TENANT", "acme")
    monkeypatch.delenv("DOMAIN", raising=False)
    monkeypatch.delenv("VAULT_USERNAME", raising=False)
    vault.ensure_vault("acme")

    vault.set_credential("acme", "demo", value="made-up-value")
    entry = vault.read_vault("acme")["credentials"]["demo"]
    assert "demo-addon" in entry.get("not_delivered", {})
    answer = vault.not_active_answer("acme", "demo")
    assert answer and answer["active"] is False and answer["not_delivered"] == ["demo-addon"]

    app = Flask(__name__)
    app.config.update(TESTING=True, CLERK_AUTH_ENABLED=False)
    app.register_blueprint(vault_bp)
    response = app.test_client().put("/api/vault/credentials/demo", json={"value": "made-up-value-2"})
    assert response.status_code == 200
    data = response.get_json()
    assert data["ok"] is True
    assert data.get("active") is False
    assert data.get("not_delivered") == ["demo-addon"]
    assert data.get("message") == vault.NOT_ACTIVE


def test_optional_missing_plugin_consumer_is_silent_when_delivered_elsewhere(tmp_path, monkeypatch):
    from app.plugins import hooks, plugins

    manifest = _plugin("demo-addon", [{
        "id": "demo",
        "name": "Demo",
        "type": "api_key",
        "env_var": "DEMO_KEY",
        "consumers": {
            "demo-addon": {"type": "env_file"},
            "openvoiceui": {},
        },
    }])
    monkeypatch.setattr(plugins, "_registry", {manifest["id"]: manifest})
    monkeypatch.setattr(hooks, "get_key_destinations", lambda: [])
    vault, clients = _vault_paths(tmp_path, monkeypatch, [])
    monkeypatch.setattr(vault, "_RESTART_SERVICES", ("openvoiceui", "openclaw"))
    monkeypatch.setattr(vault, "_sync_to_plugin_via_provision_service", lambda *a: None)
    vault.ensure_vault("acme")

    vault.set_credential("acme", "demo", value="made-up-value")

    entry = vault.read_vault("acme")["credentials"]["demo"]
    assert "not_delivered" not in entry
    assert "DEMO_KEY=made-up-value" in (clients / "acme" / "compose" / ".env").read_text()


@pytest.mark.parametrize("installed, expected", [(True, ["my-addon"]), (False, [])])
def test_installed_addon_the_helper_does_not_know_is_told_though_the_app_got_the_key(
        tmp_path, monkeypatch, installed, expected):
    from app.plugins import plugins

    monkeypatch.setattr(plugins, "_registry", {})
    consumers = {"openvoiceui": {"type": "env_file"}, "my-addon": {"type": "env_file"}}
    vault, clients = _vault_paths(tmp_path, monkeypatch, [{
        "id": "demo",
        "name": "Demo",
        "type": "api_key",
        "env_var": "DEMO_KEY",
        "consumers": consumers,
    }])
    named = [{"id": "demo", "extend": True, "consumers": {"my-addon": {"type": "env_file"}}, "_plugin_id": "my-addon"}]
    monkeypatch.setattr(vault, "get_plugin_credentials", lambda *a, **k: named if installed else [])
    monkeypatch.setattr(vault, "_sync_to_plugin_via_provision_service", lambda *a, **k: None)
    (clients / "acme" / "compose" / ".env").write_text("A=1\n")
    vault.ensure_vault("acme")

    vault.set_credential("acme", "demo", value="made-up-value-123")

    assert "DEMO_KEY=" in (clients / "acme" / "compose" / ".env").read_text()
    entry = vault.read_vault("acme")["credentials"]["demo"]
    assert sorted(entry.get("not_delivered", {})) == expected
