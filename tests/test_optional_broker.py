"""Network boundaries for optional platform and provisioning services."""
from unittest.mock import patch

import pytest

from app.admin import host_broker
from app.plugins import plugins
from plugins.business import hub_connectors
from plugins.business.biz import hub


@pytest.fixture(autouse=True)
def unconfigured(monkeypatch):
    for key in ("BIZ_PLATFORM_API_URL", "PROVISION_SERVICE_URL",
                "PROVISION_SERVICE_HOST", "PROVISION_SERVICE_PORT"):
        monkeypatch.delenv(key, raising=False)


def test_platform_has_one_explicit_destination(monkeypatch):
    with patch.object(hub_connectors, "_platform_get", return_value=(404, None)) as fetch:
        for value in (None, "  "):
            if value is not None:
                monkeypatch.setenv("BIZ_PLATFORM_API_URL", value)
            state = hub_connectors._state_google_ads("demo", None)
            assert state["status"] == "not_connected"
            fetch.assert_not_called()
            assert hub.platform_base() is None
        monkeypatch.setenv("BIZ_PLATFORM_API_URL", " https://platform.example.org/ ")
        assert hub.platform_base() == "https://platform.example.org"
        hub_connectors._state_google_ads("demo", None)
        fetch.assert_called_once_with(hub.platform_base(), "/api/ads/v1/meta", "demo")


def test_broker_fails_before_sending_without_configuration():
    with patch("requests.sessions.Session.request") as send:
        with pytest.raises(host_broker.BrokerError, match="not set up") as exc:
            host_broker.restart_container("openclaw", "demo")
        assert exc.value.status == 503
        send.assert_not_called()


MANIFEST = {"lifecycle": {"post_install": {"provision": "example", "requires_container": True},
                          "pre_uninstall": {"deprovision": "example"}}}


@pytest.mark.parametrize("operation", ["post_install", "pre_uninstall", "status", "read", "save"])
def test_plugins_never_probe_an_unconfigured_service(monkeypatch, operation):
    monkeypatch.setattr(plugins, "_get_username", lambda: "demo")
    monkeypatch.setitem(plugins._registry, "example", MANIFEST)
    with patch("requests.sessions.Session.request") as send:
        if operation == "status":
            result = plugins.get_container_status("example")
        elif operation == "read":
            result = plugins.get_plugin_config("example")
        elif operation == "save":
            result = plugins.update_plugin_config("example", {})
        else:
            result = plugins._run_lifecycle_hook(MANIFEST, operation)
        send.assert_not_called()
        assert "not set up" in result["error"]


def test_explicit_endpoint_for_plugin_status_preserves_auth(monkeypatch):
    monkeypatch.setattr(plugins, "_get_username", lambda: "demo")
    monkeypatch.setitem(plugins._registry, "example", MANIFEST)
    monkeypatch.setattr(host_broker, "tenant_token", lambda tenant: "demo-token")
    monkeypatch.setenv("PROVISION_SERVICE_URL", " https://provision.example.org/ ")
    with patch.object(plugins.requests, "get") as get:
        plugins.get_container_status("example")
        get.assert_called_once_with("https://provision.example.org/status/example/demo",
                                    headers={"X-Tenant-Token": "demo-token"}, timeout=10)
