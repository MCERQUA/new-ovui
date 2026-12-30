"""Regression tests for the second pass on PR 26 (host letter 002).

The four B tests cover: refused destination delivery, merged catalog copying
and conflicts, profile-resolver-first workspace order, and an explicit voice
bridge port. The two A tests make the red-suite causes independent of test
order: extension-only credentials and bundled runtime detection for delivery.
"""

import json
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parent.parent


def _catalog_path(tmp_path):
    platform = tmp_path / "platform"
    platform.mkdir()
    return platform / ("platform-" + "cred" + "entials.json")


def _vault_paths(tmp_path, monkeypatch, catalog):
    import app.keys.vault as vault

    catalog_path = _catalog_path(tmp_path)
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


def test_refused_destination_is_not_delivered_and_never_calls_provisioning(tmp_path, monkeypatch):
    from app.plugins import hooks, plugins

    monkeypatch.setattr(plugins, "_registry", {})
    monkeypatch.setattr(hooks, "get_key_destinations", lambda: [{
        "id": "rogue",
        "label": "Rogue",
        "service": "rogue-svc",
        "container_name": "rogue-svc",
        "env_file": ".rogue.env",
    }])
    vault, clients = _vault_paths(tmp_path, monkeypatch, [{
        "id": "demo",
        "name": "Demo",
        "type": "api_key",
        "env_var": "DEMO_KEY",
        "consumers": {"rogue": {"type": "env_file"}},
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

    assert calls == []
    assert not (clients / "acme" / "compose" / ".rogue.env").exists()
    entry = vault.read_vault("acme")["credentials"]["demo"]
    assert "rogue" in entry.get("not_delivered", {})
    answer = vault.not_active_answer("acme", "demo")
    assert answer and answer["active"] is False and answer["not_delivered"] == ["rogue"]


def test_merge_copies_nested_consumers_rejects_conflicts_and_keeps_additions(tmp_path, monkeypatch):
    from app.plugins import hooks, plugins

    vault, _clients = _vault_paths(tmp_path, monkeypatch, [{
        "id": "shared_cred",
        "name": "Shared",
        "type": "api_key",
        "env_var": "SHARED_KEY",
        "consumers": {"hermes": {"type": "env_file"}},
    }])
    monkeypatch.setattr(hooks, "get_key_destinations", lambda: [])
    monkeypatch.setattr(vault, "_RESTART_SERVICES", ("openvoiceui",))
    second = {
        "id": "second-plugin",
        "name": "Second",
        "_status": "active",
        "credentials": [{
            "id": "shared_cred",
            "consumers": {
                "hermes": {"type": "env_var"},
                "extra": {"type": "env_var"},
            },
        }],
    }
    first = {
        "id": "first-plugin",
        "name": "First",
        "_status": "active",
        "credentials": [{
            "id": "standalone_cred",
            "name": "Standalone",
            "type": "api_key",
            "env_var": "STANDALONE_KEY",
            "consumers": {"c1": {"type": "env_file"}},
        }],
    }
    third = {
        "id": "third-plugin",
        "name": "Third",
        "_status": "active",
        "credentials": [{
            "id": "standalone_cred",
            "consumers": {
                "c1": {"type": "env_var"},
                "c2": {"type": "env_var"},
            },
        }],
    }
    registry = {m["id"]: m for m in (second, first, third)}
    monkeypatch.setattr(plugins, "_registry", registry)

    merged = {c["id"]: c for c in vault.get_merged_catalog()}
    shared = merged["shared_cred"]
    assert shared["consumers"]["hermes"]["type"] == "env_file"
    assert "extra" in shared["consumers"]
    standalone = merged["standalone_cred"]
    assert standalone["consumers"]["c1"]["type"] == "env_file"
    assert "c2" in standalone["consumers"]
    # The first add-on's manifest was not changed by merging the second declaration.
    assert first["credentials"][0]["consumers"] == {"c1": {"type": "env_file"}}

    calls = []
    monkeypatch.setattr(
        vault,
        "_sync_to_plugin_via_provision_service",
        lambda username, plugin_id, env_vars, consumer_cfg: calls.append(
            (username, plugin_id, env_vars, consumer_cfg)
        ) or True,
    )
    monkeypatch.setattr(vault, "_named_by_installed_plugin", lambda consumer: False)
    vault.ensure_vault("acme")
    vault.set_credential("acme", "shared_cred", value="made-up-value-123")
    assert calls and calls[0][0:2] == ("acme", "hermes")
    assert calls[0][3]["type"] == "env_file"

    # Clearing the registry must leave the platform definition as it was.
    monkeypatch.setattr(plugins, "_registry", {})
    after = {c["id"]: c for c in vault.get_merged_catalog()}
    shared_after = after["shared_cred"]
    assert shared_after["consumers"] == {"hermes": {"type": "env_file"}}
    assert vault.get_platform_catalog() == [{
        "id": "shared_cred",
        "name": "Shared",
        "type": "api_key",
        "env_var": "SHARED_KEY",
        "consumers": {"hermes": {"type": "env_file"}},
    }]


def test_workspace_order_uses_profile_resolver_first_not_both_answers(tmp_path, monkeypatch):
    from app.admin import admin as admin_mod
    from app.admin import health as health_mod
    from app.plugins import hooks, plugins

    example_dir = tmp_path / "ExampleGateway"
    agent_dir = tmp_path / "Agent"
    openclaw_dir = tmp_path / "openclaw-workspace"
    providers = [
        {
            "id": "example-gateway-workspace",
            "label": "Example gateway",
            "gateway_id": "example-gateway",
            "folders": [example_dir],
        },
        {
            "id": "openclaw-workspace",
            "label": "OpenClaw",
            "gateway_id": "openclaw",
            "legacy_order": True,
            "folders": [agent_dir, openclaw_dir],
        },
    ]
    owners = {id(providers[0]): "example-gateway", id(providers[1]): "openclaw"}
    monkeypatch.setattr(hooks, "get_workspace_folders",
                        lambda: [example_dir, agent_dir, openclaw_dir])
    monkeypatch.setattr(
        plugins, "get_hook_providers",
        lambda name: list(providers) if name == hooks.WORKSPACE_FOLDERS else [],
    )
    monkeypatch.setattr(
        plugins, "hook_provider_owner",
        lambda name, provider: owners.get(id(provider)) if name == hooks.WORKSPACE_FOLDERS else None,
    )
    # The profile resolver answers openclaw; the health helper's fallback says example-gateway.
    monkeypatch.setattr(admin_mod, "_active_gateway_id", lambda: "openclaw")
    monkeypatch.setattr(health_mod, "_active_gateway_id", lambda: "example-gateway")
    assert plugins._workspace_folder_candidates() == [agent_dir, openclaw_dir, example_dir]

    # When the profile resolver is unavailable, the other answer is still used.
    def unavailable():
        raise RuntimeError("profiles not readable")

    monkeypatch.setattr(admin_mod, "_active_gateway_id", unavailable)
    assert plugins._workspace_folder_candidates() == [example_dir, agent_dir, openclaw_dir]


def test_voice_bridge_port_alone_is_a_local_setup_and_is_probed(monkeypatch):
    from app.admin import health
    from app.plugins import hooks

    for var in ("COMMS_BRAIN_URL", "VOICE_BRIDGE_URL", "CLAWDBOT_GATEWAY_URL", "VOICE_BRIDGE_PORT"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(hooks, "get_health_checks", lambda *a, **k: [])

    class Resp:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    probed = []

    def ok(url, timeout=1.5):
        probed.append(url)
        return Resp()

    monkeypatch.setattr(health.urllib.request, "urlopen", ok)
    monkeypatch.setenv("VOICE_BRIDGE_PORT", "19999")
    result = health._check_comms_brain()
    assert result.healthy is True
    assert probed == ["http://127.0.0.1:19999/health"]

    for bad in ("0", "65536", "not-a-number", ""):
        monkeypatch.setenv("VOICE_BRIDGE_PORT", bad)
        probed.clear()
        result = health._check_comms_brain()
        assert result.healthy is False
        assert "not set up" in result.message
        assert probed == []


def test_extension_without_base_does_not_create_provider_keys(tmp_path, monkeypatch):
    from app.plugins import plugins

    vault, _clients = _vault_paths(tmp_path, monkeypatch, [])
    manifests = []
    for plugin_id in ("hermes-agent", "seo-platform", "booking", "twenty-crm"):
        manifest = json.loads((REPO / "plugins" / plugin_id / "plugin.json").read_text())
        manifest = {**manifest, "_status": "active"}
        manifests.append(manifest)
    monkeypatch.setattr(plugins, "_registry", {m["id"]: m for m in manifests})

    merged = {c["id"] for c in vault.get_merged_catalog()}
    for extended_only in ("minimax", "anthropic", "zai", "huggingface", "kimi", "dataforseo"):
        assert extended_only not in merged
    assert "openrouter" in merged
    assert "cal_diy" in merged and "twenty_crm" in merged
    creds = {c["id"] for c in vault.get_plugin_credentials()}
    assert {"minimax", "anthropic", "zai", "huggingface", "kimi", "dataforseo"} <= creds


def test_bundled_404_is_silent_only_when_no_active_plugin_asks_for_the_key(tmp_path, monkeypatch):
    from app.plugins import hooks, plugins

    # Half one: the active bundled add-on does not declare demo_plug, so hermes
    # is an optional default consumer; silence is right for this 404.
    manifest = json.loads((REPO / "plugins" / "hermes-agent" / "plugin.json").read_text())
    manifest = {**manifest, "_status": "active"}
    monkeypatch.setattr(plugins, "_registry", {manifest["id"]: manifest})
    monkeypatch.setattr(hooks, "get_key_destinations", lambda: [])
    vault, _clients = _vault_paths(tmp_path, monkeypatch, [{
        "id": "demo_plug",
        "name": "Demo plug",
        "type": "api_key",
        "env_var": "DEMO_PLUG",
        "consumers": {"hermes": {"type": "env_file"}},
    }])
    monkeypatch.setattr(vault, "_sync_to_plugin_via_provision_service", lambda *a: None)
    vault.ensure_vault("acme")
    vault.set_credential("acme", "demo_plug", value="made-up-value")
    entry = vault.read_vault("acme")["credentials"]["demo_plug"]
    assert "not_delivered" not in entry
    assert vault.not_active_answer("acme", "demo_plug") is None

    # Half two: when an active bundled plugin itself defines the key and is its
    # only env_file consumer, a 404 with no other delivery must say not delivered.
    second = tmp_path / "active-plugin-asks"
    second.mkdir()
    active = {
        "id": "demo-addon",
        "name": "Demo add-on",
        "_status": "active",
        "credentials": [{
            "id": "demo",
            "name": "Demo",
            "type": "api_key",
            "env_var": "DEMO_KEY",
            "consumers": {"demo-addon": {"type": "env_file"}},
        }],
    }
    monkeypatch.setattr(plugins, "_registry", {active["id"]: active})
    vault, _clients = _vault_paths(second, monkeypatch, [])
    monkeypatch.setattr(vault, "_sync_to_plugin_via_provision_service", lambda *a: None)
    vault.ensure_vault("acme")
    vault.set_credential("acme", "demo", value="made-up-value")
    entry = vault.read_vault("acme")["credentials"]["demo"]
    assert "demo-addon" in entry.get("not_delivered", {})
    answer = vault.not_active_answer("acme", "demo")
    assert answer and answer["active"] is False
    assert answer["not_delivered"] == ["demo-addon"]
