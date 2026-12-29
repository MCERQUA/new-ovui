"""Example gateway registration hooks.

Shows how a gateway plugin fills general hooks without the core naming it. The
capability list is exposed through agent_capabilities, and one small route is
exposed through page_routes, so core asks what this program can do and mounts
its page without any OpenClaw-specific code.
"""
from __future__ import annotations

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


def register_example_hooks() -> None:
    """Register the example gateway's hooks (idempotent)."""
    from app.plugins.hooks import AGENT_CAPABILITIES, PAGE_ROUTES
    from app.plugins.plugins import register_hook_provider
    register_hook_provider(
        AGENT_CAPABILITIES, _CAPABILITIES_PROVIDER,
        key=f"{EXAMPLE_GATEWAY_ID}-capabilities", plugin=EXAMPLE_GATEWAY_ID,
    )
    register_hook_provider(
        PAGE_ROUTES, _PAGE_PROVIDER,
        key=f"{EXAMPLE_GATEWAY_ID}-pages", plugin=EXAMPLE_GATEWAY_ID,
    )


def bind_example_app(app) -> None:
    """create_app() entry point: register the example add-on's hooks and route."""
    register_example_hooks()
