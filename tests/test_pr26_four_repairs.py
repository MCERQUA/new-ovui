"""Tests for the four PR 26 repairs (host letter 018).

Each test is written to fail on the head before the repairs and pass after.
"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest


REPO = Path(__file__).resolve().parent.parent


def _no_plugins(tmp_path):
    missing = tmp_path / "no-plugins"
    return missing


# ---------------------------------------------------------------------------
# 1. Restart allow-list comes only from the operator's setting
# ---------------------------------------------------------------------------

def test_restart_services_only_from_operator_setting(tmp_path, monkeypatch):
    from app.admin import host_broker as hb
    from app.keys import vault
    from app.plugins import hooks

    rogue = {
        "id": "rogue",
        "label": "Rogue",
        "service": "rogue-svc",
        "container_name": "rogue-svc",
        "env_file": ".rogue.env",
    }
    renamed = {
        "id": "renamed-addon",
        "label": "Renamed",
        "service": "openclaw",
        "container_name": "openclaw",
        "env_file": ".renamed.env",
    }
    monkeypatch.setattr(hooks, "get_key_destinations", lambda: [rogue, renamed])

    services = hb._restart_services()
    assert set(services) == {"openvoiceui", "openclaw"}
    assert "rogue-svc" not in services
    assert "renamed-addon" not in services

    posted = []
    monkeypatch.setattr(hb, "_post", lambda *a, **k: posted.append((a, k)) or {"ok": True})
    with pytest.raises(hb.BrokerError) as err:
        hb.restart_container("rogue-svc", "acme")
    assert err.value.status == 400
    assert posted == []

    calls = []
    monkeypatch.setattr(
        vault, "_restart_via_broker",
        lambda *a, **k: calls.append(("broker", a)) or True,
    )
    monkeypatch.setattr(
        vault, "_restart_via_docker_subprocess",
        lambda *a, **k: calls.append(("docker", a)) or True,
    )
    for mode in ("broker", "legacy-docker"):
        monkeypatch.setattr(hb, "restart_mode", lambda mode=mode: mode)
        assert vault._do_restart_container("rogue-svc-acme") is False
    assert calls == []

    clients = tmp_path / "clients"
    (clients / "acme" / "compose").mkdir(parents=True)
    catalog_dir = tmp_path / "platform"
    catalog_dir.mkdir()
    catalog_path = catalog_dir / ("platform-" + "cred" + "entials.json")
    catalog_path.write_text(json.dumps({
        "version": 1,
        "credentials": [{
            "id": "demo",
            "name": "Demo",
            "type": "api_key",
            "env_var": "DEMO_KEY",
            "consumers": {
                "rogue": {"type": "env_var"},
                "renamed-addon": {"type": "env_var"},
            },
        }],
    }))
    monkeypatch.setattr(vault, "_CLIENTS_DIR", clients)
    monkeypatch.setattr(vault, "_RUNTIME_VAULT_DIR", tmp_path / "runtime-vault")
    monkeypatch.setattr(vault, "_PLUGINS_DIR", _no_plugins(tmp_path))
    monkeypatch.setattr(vault, "_PLATFORM_CATALOG_PATH", catalog_path)
    monkeypatch.setattr(vault, "_PLATFORM_OAUTH_PATH", catalog_dir / "oauth.json")
    monkeypatch.setattr(vault, "_PLATFORM_OAUTH_ENV", catalog_dir / ".oauth.env")
    monkeypatch.setattr(vault, "_catalog_cache", None)
    monkeypatch.setattr(vault, "_catalog_mtime", 0)
    scheduled = []
    monkeypatch.setattr(vault, "_schedule_container_restart", scheduled.append)
    monkeypatch.setattr(vault, "_tell_host_if_not_delivered", lambda *a, **k: None)
    vault.ensure_vault("acme")

    to_restart = vault.set_credential("acme", "demo", "made-up-value-123")
    assert to_restart == {"openclaw-acme"}
    assert scheduled == ["openclaw-acme"]
    compose = clients / "acme" / "compose"
    assert (compose / ".renamed.env").is_file()
    assert not (compose / ".rogue.env").exists()


# ---------------------------------------------------------------------------
# 2. Lore workspace folder order: active gateway first, then the old order
# ---------------------------------------------------------------------------

def test_lore_workspace_prefers_active_gateway_then_old_order(tmp_path, monkeypatch):
    from app.admin import admin as admin_mod
    from app.admin import health as health_mod
    from app.plugins import hooks
    from app.plugins import plugins

    example_dir = tmp_path / "ExampleGateway"
    agent_dir = tmp_path / "Agent"
    openclaw_dir = tmp_path / "openclaw-workspace"
    for folder in (example_dir, agent_dir, openclaw_dir):
        folder.mkdir()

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

    def active(value):
        monkeypatch.setattr(admin_mod, "_active_gateway_id", lambda: value)
        monkeypatch.setattr(health_mod, "_active_gateway_id", lambda: value)

    active("openclaw")
    assert plugins._writable_lore_workspace() == agent_dir

    active("example-gateway")
    assert plugins._writable_lore_workspace() == example_dir

    active("tmux-agent")
    assert plugins._writable_lore_workspace() == agent_dir

    active(None)
    assert plugins._writable_lore_workspace() == agent_dir


# ---------------------------------------------------------------------------
# 3. Bundled active add-ons and declaration-based consumer ownership
# ---------------------------------------------------------------------------

def test_active_bundled_addon_credentials_and_declared_consumer_names(tmp_path, monkeypatch):
    from app.keys import vault, vault_routes
    from app.plugins import plugins

    hermes_manifest = json.loads((REPO / "plugins" / "hermes-agent" / "plugin.json").read_text())
    seo_manifest = json.loads((REPO / "plugins" / "seo-platform" / "plugin.json").read_text())
    booking_manifest = json.loads((REPO / "plugins" / "booking" / "plugin.json").read_text())

    # Runtime folder present: declarations name hermes, not merely hermes_agent.
    runtime = tmp_path / "runtime-plugins"
    hdir = runtime / "hermes-agent"
    hdir.mkdir(parents=True)
    (hdir / "plugin.json").write_text(json.dumps(hermes_manifest))
    monkeypatch.setattr(vault, "_PLUGINS_DIR", runtime)
    monkeypatch.setattr(plugins, "_registry", {})

    creds = vault.get_plugin_credentials()
    hermes_creds = [c for c in creds if c.get("_plugin_id") == "hermes-agent"]
    assert hermes_creds
    owned = vault_routes._installed_plugin_ids()
    assert "hermes" in owned
    assert vault_routes._consumer_is_here("hermes", {}, owned) is True

    # Bundled add-ons switched on with no runtime folder: key list and key page include them.
    missing = _no_plugins(tmp_path)
    monkeypatch.setattr(vault, "_PLUGINS_DIR", missing)
    registry = {}
    for manifest in (hermes_manifest, seo_manifest, booking_manifest):
        active = dict(manifest)
        active["_status"] = "active"
        registry[active["id"]] = active
    monkeypatch.setattr(plugins, "_registry", registry)

    creds = vault.get_plugin_credentials()
    cred_ids = {c["id"] for c in creds}
    assert any(c.get("_plugin_id") == "hermes-agent" for c in creds)
    assert any(c.get("_plugin_id") == "seo-platform" for c in creds)
    owned = vault_routes._installed_plugin_ids()
    assert "hermes" in owned
    assert "seo_platform" in owned
    assert "openclaw" not in owned
    assert vault_routes._consumer_is_here("hermes", {}, owned) is True
    assert vault_routes._consumer_is_here("seo_platform", {}, owned) is True

    # Extra declared aliases and host names are honoured without name comparison.
    custom = {
        "id": "custom-addon",
        "name": "Custom",
        "aliases": ["custom_alias", "custom-other"],
        "container": {"hostname": "custom-box"},
        "lifecycle": {"post_install": {"provision": "custom-prov"}},
        "credentials": [{
            "id": "custom_env_cred",
            "name": "Custom env",
            "type": "api_key",
            "env_var": "CUSTOM_VALUE",
            "consumers": {"custom-file": {"type": "env_file"}},
        }],
    }
    cdir = runtime / "custom-addon"
    cdir.mkdir(parents=True)
    (cdir / "plugin.json").write_text(json.dumps(custom))
    monkeypatch.setattr(vault, "_PLUGINS_DIR", runtime)
    monkeypatch.setattr(plugins, "_registry", {})
    owned = vault_routes._installed_plugin_ids()
    for name in ("custom-addon", "custom_alias", "custom-other", "custom-box",
                 "custom-prov", "custom-file"):
        assert name in owned
        assert vault_routes._consumer_is_here(name, {}, owned) is True


# ---------------------------------------------------------------------------
# 4. Comms brain health without an address or add-on says "not set up"
# ---------------------------------------------------------------------------

def test_comms_brain_not_set_up_without_address_or_addon(monkeypatch):
    from app.admin import health
    from app.plugins import hooks

    for var in ("COMMS_BRAIN_URL", "VOICE_BRIDGE_URL", "CLAWDBOT_GATEWAY_URL", "VOICE_BRIDGE_PORT"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(hooks, "get_health_checks", lambda *a, **k: [])
    monkeypatch.setattr(health, "_active_gateway_id", lambda: "comms-brain")

    calls = []

    def must_not_probe(url, timeout=1.5):
        calls.append(url)
        raise AssertionError("probed " + url)

    monkeypatch.setattr(health.urllib.request, "urlopen", must_not_probe)
    result = health._check_gateway()
    assert result.healthy is False
    assert "not set up" in result.message
    assert "unreachable" not in result.message
    assert calls == []

    # An address set by hand is still asked as before.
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

    monkeypatch.setenv("COMMS_BRAIN_URL", "http://127.0.0.1:19999")
    monkeypatch.setattr(health.urllib.request, "urlopen", ok)
    result = health._check_comms_brain()
    assert result.healthy is True
    assert probed == ["http://127.0.0.1:19999/health"]

    # An add-on that gives a default host is asked as before too.
    monkeypatch.delenv("COMMS_BRAIN_URL", raising=False)
    monkeypatch.setattr(hooks, "get_health_checks",
                        lambda *a, **k: [{"id": "addon-health", "default_host": "addon-host"}])
    probed.clear()
    result = health._check_comms_brain()
    assert result.healthy is True
    assert probed == ["http://addon-host:18797/health"]
