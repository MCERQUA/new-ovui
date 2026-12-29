"""Core admin_actions endpoint: only a signed-in admin runs one, checked by core.

The add-on registers a plain ``{name, handler}`` provider; it never checks
sign-in itself. Core refuses no sign-in (401), a signed-in non-admin (403),
and contains a raising handler (500) without taking the app down.
"""
from __future__ import annotations

import pytest
from flask import Flask

from app.plugins import hooks
from app.plugins import plugins as plugin_registry


@pytest.fixture()
def providers(monkeypatch):
    monkeypatch.setattr(plugin_registry, "_hook_providers", {})
    monkeypatch.setattr(plugin_registry, "_hook_provider_keys", {})
    monkeypatch.setattr(plugin_registry, "_hook_provider_owners", {})
    monkeypatch.setattr(plugin_registry, "_current_plugin_id", None)
    monkeypatch.setattr(plugin_registry, "_hooks_bootstrapped", True)
    return plugin_registry


@pytest.fixture()
def client():
    from app.admin.admin import admin_bp

    app = Flask("test-plugin-admin-actions")
    app.config["TESTING"] = True
    app.register_blueprint(admin_bp)

    @app.route("/")
    def home():
        return "home page"

    return app.test_client()


def _as(monkeypatch, user_id, *, admin=False, token="tok"):
    import app.people.auth as auth

    monkeypatch.setattr(auth, "get_token_from_request", lambda: token)
    monkeypatch.setattr(auth, "verify_clerk_token", lambda value: user_id)
    monkeypatch.setattr(auth, "is_admin_user", lambda value: admin if value else False)


def test_no_sign_in_is_refused_before_handler_runs(monkeypatch, providers, client):
    calls = []
    providers.register_hook_provider(hooks.ADMIN_ACTIONS, {
        "name": "sample.act",
        "description": "sample action",
        "handler": lambda payload: calls.append(payload),
    }, plugin="sample-plugin")
    _as(monkeypatch, None, admin=False, token=None)

    run = client.post("/api/admin/actions/sample.act", json={"n": 1})
    assert run.status_code == 401
    assert run.get_json()["code"] == "auth_required"
    assert calls == []

    listing = client.get("/api/admin/actions")
    assert listing.status_code == 401
    assert listing.get_json()["code"] == "auth_required"


def test_signed_in_without_admin_is_refused_before_handler_runs(monkeypatch, providers, client):
    calls = []
    providers.register_hook_provider(hooks.ADMIN_ACTIONS, {
        "name": "sample.act",
        "handler": lambda payload: calls.append(payload),
    }, plugin="sample-plugin")
    _as(monkeypatch, "user_plain", admin=False)

    run = client.post("/api/admin/actions/sample.act", json={"n": 2})
    assert run.status_code == 403
    assert run.get_json()["code"] == "admin_required"
    assert calls == []

    listing = client.get("/api/admin/actions")
    assert listing.status_code == 403


def test_signed_in_admin_runs_the_handler_and_sees_the_list(monkeypatch, providers, client):
    calls = []
    providers.register_hook_provider(hooks.ADMIN_ACTIONS, {
        "name": "sample.act",
        "description": "sample action",
        "handler": lambda payload: (calls.append(payload), {"ran": True})[1],
    }, plugin="sample-plugin")
    _as(monkeypatch, "user_admin", admin=True)

    listing = client.get("/api/admin/actions")
    assert listing.status_code == 200
    assert listing.get_json() == {"actions": [
        {"name": "sample.act", "description": "sample action"},
    ]}

    run = client.post("/api/admin/actions/sample.act", json={"n": 3})
    assert run.status_code == 200
    assert run.get_json() == {"ran": True}
    assert calls == [{"n": 3}]


def test_zero_argument_handler_is_supported(monkeypatch, providers, client):
    calls = []
    providers.register_hook_provider(hooks.ADMIN_ACTIONS, {
        "name": "sample.ping",
        "handler": lambda: calls.append("ran") or {"ok": True},
    }, plugin="sample-plugin")
    _as(monkeypatch, "user_admin", admin=True)

    run = client.post("/api/admin/actions/sample.ping", json={})
    assert run.status_code == 200
    assert run.get_json() == {"ok": True}
    assert calls == ["ran"]


def test_unknown_action_is_404_only_for_an_admin(monkeypatch, providers, client):
    _as(monkeypatch, "user_admin", admin=True)
    run = client.post("/api/admin/actions/not-there", json={})
    assert run.status_code == 404
    assert run.get_json()["ok"] is False

    _as(monkeypatch, "user_plain", admin=False)
    run = client.post("/api/admin/actions/not-there", json={})
    assert run.status_code == 403
    assert run.get_json()["code"] == "admin_required"


def test_a_raising_handler_answers_500_and_the_app_still_serves_pages(monkeypatch, providers, client):
    calls = []

    def boom(payload):
        calls.append(payload)
        raise RuntimeError("handler exploded")

    providers.register_hook_provider(hooks.ADMIN_ACTIONS, {
        "name": "sample.boom",
        "handler": boom,
    }, plugin="sample-plugin")
    _as(monkeypatch, "user_admin", admin=True)

    failed = client.post("/api/admin/actions/sample.boom", json={"n": 4})
    assert failed.status_code == 500
    body = failed.get_json()
    assert body["ok"] is False
    assert body["error"] == "Admin action failed"
    assert "handler exploded" not in failed.get_data(as_text=True)
    assert calls == [{"n": 4}]

    # The exception stayed inside the action response: the page and the next
    # action request still work.
    assert client.get("/").status_code == 200
    assert client.get("/").get_data(as_text=True) == "home page"
    again = client.post("/api/admin/actions/sample.boom", json={"n": 5})
    assert again.status_code == 500
    assert calls == [{"n": 4}, {"n": 5}]


def test_a_failing_sign_in_check_is_refused_not_500(monkeypatch, providers, client):
    import app.people.auth as auth

    calls = []
    providers.register_hook_provider(hooks.ADMIN_ACTIONS, {
        "name": "sample.act",
        "handler": lambda payload: calls.append(payload),
    }, plugin="sample-plugin")
    monkeypatch.setattr(auth, "get_token_from_request", lambda: "tok")
    monkeypatch.setattr(auth, "verify_clerk_token", lambda value: (_ for _ in ()).throw(RuntimeError("jwks down")))
    monkeypatch.setattr(auth, "is_admin_user", lambda value: True)

    run = client.post("/api/admin/actions/sample.act", json={})
    assert run.status_code == 401
    assert run.get_json()["code"] == "auth_required"
    assert calls == []
    assert client.get("/").status_code == 200
