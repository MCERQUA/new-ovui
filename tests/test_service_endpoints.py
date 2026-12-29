"""Optional integrations have no implicit destination on a new installation."""
import importlib.util
import json
from pathlib import Path
from secrets import token_hex
from unittest.mock import patch

import pytest
from flask import Flask

ROOT = Path(__file__).resolve().parents[1]


def load(path, blueprint):
    spec = importlib.util.spec_from_file_location("service_test", ROOT / "plugins" / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    app = Flask(__name__)
    app.register_blueprint(getattr(mod, blueprint))
    return mod, app.test_client()


@pytest.mark.parametrize("plugin,setting", [
    ("booking", "CAL_API_URL"), ("twenty-crm", "TWENTY_CRM_URL"), ("music", "AIRADIO_URL"),
])
def test_service_settings(plugin, setting):
    manifest = json.loads((ROOT / "plugins" / plugin / "plugin.json").read_text())
    assert setting in manifest.get("requires_env", [])
    assert "# " + setting + "=" in (ROOT / ".env.example").read_text().splitlines()


def test_booking_requires_explicit_server_even_with_key(monkeypatch):
    monkeypatch.delenv("CAL_API_URL", raising=False)
    monkeypatch.setenv("CAL_API_KEY", token_hex())
    mod, client = load("booking/routes/booking.py", "booking_bp")
    monkeypatch.setattr(mod, "_load_config", lambda: {"username": "owner"})
    with patch("requests.sessions.Session.request") as outbound:
        outbound.return_value.status_code = 200
        status = client.get("/api/booking/status").get_json()
        assert not status["configured"] and "URL" in status["note"]
        assert client.get("/api/booking/bookings").status_code == 503
        assert not client.get("/api/booking/manage").get_json()["booking_url"]
        outbound.assert_not_called()
        monkeypatch.setattr(mod, "_load_config", lambda: {"api_url": "https://booking.example/"})
        assert client.get("/api/booking/status").get_json()["configured"]
        assert outbound.call_args.kwargs["url"] == "https://booking.example/v2/bookings"


def test_crm_uses_owner_url(monkeypatch, tmp_path):
    monkeypatch.delenv("TWENTY_CRM_URL", raising=False)
    mod, client = load("twenty-crm/routes/crm.py", "twenty_crm_bp")
    monkeypatch.setattr(mod, "CONFIG_FILE", tmp_path / "crm.json")
    with patch("requests.sessions.Session.request") as outbound:
        assert "URL" in client.get("/api/crm/status").get_json()["connection"]["message"]
        monkeypatch.setenv("TWENTY_CRM_URL", "https://crm.example/")
        assert client.get("/api/crm/config").get_json()["crm_url"] == "https://crm.example"
        outbound.assert_not_called()


def test_radio_missing_server_skips_browse_and_key_probe(monkeypatch):
    monkeypatch.delenv("AIRADIO_URL", raising=False)
    _, client = load("music/airadio_bridge.py", "airadio_bp")
    with patch("requests.sessions.Session.request") as outbound:
        outbound.return_value.status_code = 401
        outbound.return_value.json.return_value = {"error": {"message": "Unauthorized"}}
        assert client.get("/api/airadio/catalog").status_code == 503
        probe = client.post("/api/airadio/set-user-key", json={"key": "aia_sk_" + token_hex()})
        assert probe.status_code == 503 and "AIRADIO_URL" in probe.get_json()["error"]["message"]
        outbound.assert_not_called()
