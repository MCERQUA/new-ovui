"""The SEO dashboard and the CRM plugin that ship with the app: keys on disk, endpoint names, page address."""
import importlib.util
import json
from pathlib import Path

import pytest
from flask import Flask

ROOT = Path(__file__).resolve().parents[1]


def _load(rel, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "plugins" / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _Answer:
    status_code = 200

    def json(self):
        return {"money": {"balance": 1}, "status_code": 0}


@pytest.fixture
def seo(tmp_path, monkeypatch):
    mod = _load("seo-platform/routes/seo.py", "seo_under_test")
    monkeypatch.setattr(mod, "PLUGIN_DATA", tmp_path / "seo")
    monkeypatch.setattr(mod, "CONFIG_FILE", tmp_path / "seo" / "config.json")
    monkeypatch.setattr(mod, "DB_PATH", tmp_path / "seo" / "seo.db")
    for name in ("DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    mod.asked = []
    monkeypatch.setattr(mod.http_requests, "get", lambda url, **k: _Answer())
    monkeypatch.setattr(mod.http_requests, "post", lambda url, **k: mod.asked.append(url) or _Answer())
    app = Flask("seo")
    app.register_blueprint(mod.seo_platform_bp)
    return mod, app.test_client()


def test_seo_login_is_kept_for_the_app_only_and_never_sent_back(seo):
    mod, client = seo
    assert client.post("/api/seo-platform/config", json={"login": "a", "password": "secret-word"}).status_code == 200
    assert mod.CONFIG_FILE.stat().st_mode & 0o777 == 0o600
    assert b"secret-word" not in client.get("/api/seo-platform/config").data


@pytest.mark.parametrize("endpoint", ["", "../v2/x", "x?y=1", "http://example.com", "a//b", "A/b", 5, "a/b\n"])
def test_seo_proxy_only_takes_plain_endpoint_names(seo, endpoint):
    mod, client = seo
    client.post("/api/seo-platform/config", json={"login": "a", "password": "b"})
    assert client.post("/api/seo-platform/proxy", json={"endpoint": endpoint}).status_code == 400
    assert mod.asked == []
    client.post("/api/seo-platform/proxy", json={"endpoint": "serp/google/organic/live/advanced"})
    assert mod.asked == ["https://api.dataforseo.com/v3/serp/google/organic/live/advanced"]


@pytest.mark.parametrize("workspace, url", [("", "https://crm.example.com"), ("shop", "https://shop.crm.example.com")])
def test_crm_address_with_and_without_a_workspace(tmp_path, monkeypatch, workspace, url):
    mod = _load("twenty-crm/routes/crm.py", "crm_under_test")
    monkeypatch.setattr(mod, "RUNTIME_DIR", tmp_path)
    monkeypatch.setattr(mod, "CONFIG_FILE", tmp_path / "crm-config.json")
    monkeypatch.setattr(mod.http_requests, "get", lambda *a, **k: _Answer())
    app = Flask("crm")
    app.register_blueprint(mod.twenty_crm_bp)
    client = app.test_client()
    client.post("/api/crm/config", json={"crm_url": "https://crm.example.com", "api_key": "k" * 20, "subdomain": workspace})
    assert mod.CONFIG_FILE.stat().st_mode & 0o777 == 0o600
    assert json.loads(client.get("/api/crm/iframe-url").data)["url"] == url
