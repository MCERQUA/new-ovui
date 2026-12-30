"""Example gateway registration hooks.

Shows how a gateway plugin fills general hooks without the core naming it. The
capability list is exposed through agent_capabilities, and one small route is
exposed through page_routes, so core asks what this program can do and mounts
its page without any OpenClaw-specific code.
"""
from __future__ import annotations

from pathlib import Path

from flask import jsonify

EXAMPLE_GATEWAY_ID = "example-gateway"
EXAMPLE_CAPABILITIES = frozenset({"streaming", "echo"})
EXAMPLE_PING_PATH = "/example-gateway/ping"

_CAPABILITIES_PROVIDER = {
    "gateway_id": EXAMPLE_GATEWAY_ID,
    "capabilities": EXAMPLE_CAPABILITIES,
}


def _bind_pages(app) -> None:
    app.add_url_rule(
        EXAMPLE_PING_PATH,
        "example_gateway_ping",
        lambda: jsonify({"ok": True, "gateway": EXAMPLE_GATEWAY_ID}),
    )


_PAGE_PROVIDER = {
    "id": f"{EXAMPLE_GATEWAY_ID}-pages",
    "bind": _bind_pages,
}


def _read_example_model(username: str) -> dict:
    """The example gateway keeps no model file, so it reports an empty selection."""
    return {"primary": "", "fallback": ""}


def _write_example_model(username: str, primary: str = None, fallback: str = None) -> dict:
    """The example gateway keeps no model file to write."""
    return {"ok": False, "error": "Model selection is not available."}


def _check_example_health():
    from app.admin.health import CheckResult
    return CheckResult(healthy=True, message=f"{EXAMPLE_GATEWAY_ID} is set up")


_KEY_PROVIDER = {
    "id": EXAMPLE_GATEWAY_ID,
    "label": "Example gateway",
    "env_file": ".example-gateway.env",
    "service": EXAMPLE_GATEWAY_ID,
    "container_name": EXAMPLE_GATEWAY_ID,
    "model_config": {
        "provider_type": "example_gateway_provider",
        "default": False,
        "read": _read_example_model,
        "write": _write_example_model,
    },
}

_HEALTH_PROVIDER = {
    "name": f"{EXAMPLE_GATEWAY_ID}-health",
    "gateway_id": EXAMPLE_GATEWAY_ID,
    "check": _check_example_health,
}

_WORKSPACE_PROVIDER = {
    "id": f"{EXAMPLE_GATEWAY_ID}-workspace",
    "label": "Example gateway",
    "gateway_id": EXAMPLE_GATEWAY_ID,
    "folders": [Path("/app/runtime/workspace/ExampleGateway")],
}


def register_example_hooks() -> None:
    """Register the example gateway's hooks (idempotent)."""
    from app.plugins.hooks import (
        AGENT_CAPABILITIES, HEALTH_CHECKS, KEY_DESTINATIONS, PAGE_ROUTES,
        WORKSPACE_FOLDERS,
    )
    from app.plugins.plugins import register_hook_provider
    register_hook_provider(
        AGENT_CAPABILITIES, _CAPABILITIES_PROVIDER,
        key=f"{EXAMPLE_GATEWAY_ID}-capabilities", plugin=EXAMPLE_GATEWAY_ID,
    )
    register_hook_provider(
        PAGE_ROUTES, _PAGE_PROVIDER,
        key=f"{EXAMPLE_GATEWAY_ID}-pages", plugin=EXAMPLE_GATEWAY_ID,
    )
    register_hook_provider(
        KEY_DESTINATIONS, _KEY_PROVIDER,
        key=f"{EXAMPLE_GATEWAY_ID}-keys", plugin=EXAMPLE_GATEWAY_ID,
    )
    register_hook_provider(
        HEALTH_CHECKS, _HEALTH_PROVIDER,
        key=f"{EXAMPLE_GATEWAY_ID}-health", plugin=EXAMPLE_GATEWAY_ID,
    )
    register_hook_provider(
        WORKSPACE_FOLDERS, _WORKSPACE_PROVIDER,
        key=f"{EXAMPLE_GATEWAY_ID}-workspace", plugin=EXAMPLE_GATEWAY_ID,
    )


def bind_example_app(app) -> None:
    """create_app() entry point: register the example add-on's hooks and route."""
    register_example_hooks()
