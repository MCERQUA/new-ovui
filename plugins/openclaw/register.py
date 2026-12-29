"""OpenClaw add-on registration hooks.

Core never imports this module. app.plugins.plugins loads it when the plugin is
installed: ``register_openclaw_plugin`` for the Flask-Sock routes and
``register_openclaw_hooks`` / ``bind_openclaw_app`` for the admin RPC hook,
the page_routes and admin_actions providers, and the startup warm-up hook.
"""
from __future__ import annotations

import asyncio
import logging
import os
import threading
import time

logger = logging.getLogger(__name__)


def _warm_gateway_connection():
    """Open the persistent gateway WS at boot (it is otherwise lazy — first
    chat.send opens it). Without this, subagent completions that land after a
    server restart but before the first user message are invisible to the
    orphan-continuation watcher.

    Docker restarts a container's dependencies without compose `depends_on`
    ordering, so on a host reboot the openvoiceui container can come up
    before its openclaw gateway is listening. `_ensure_connected()` only
    makes 5 attempts before raising — without a retry here, the persistent
    WS never opens and stays down until a user turn happens to call
    `_ensure_connected()` lazily. So retry indefinitely in the background;
    once a lazy connect (or a later warm-up attempt) succeeds,
    `_ensure_connected()` short-circuits on `_connected` being True, so this
    loop's next pass is a cheap no-op and simply returns.
    """
    try:
        from plugins.openclaw.gateway import is_openclaw_gateway_disabled
        if is_openclaw_gateway_disabled():
            logger.info("Gateway boot warm-up skipped (OPENCLAW_GATEWAY disabled)")
            return
        from app.talk.gateway_manager import gateway_manager as _gm
        from app.talk.warmup_retry import retry_until_success
        _gw = _gm.get('openclaw')
        if _gw is None or not _gw.is_configured():
            return
        _conn = _gw._router._get_connection(None)
        _conn._ensure_started()

        def _connect():
            asyncio.run_coroutine_threadsafe(
                _conn._ensure_connected(), _conn._loop).result(timeout=30)

        def _log(msg):
            logger.warning(f"Gateway boot warm-up {msg}")

        attempts = retry_until_success(_connect, time.sleep, _log)
        logger.info(f"Gateway WS warmed at boot after {attempts} attempt(s) — "
                    f"orphan completion watcher live")
    except Exception as e:
        logger.warning(f"Gateway boot warm-up failed permanently (will connect lazily): {e}")


def _openclaw_startup():
    """Startup hook run by app/main.py's entry point main block."""
    try:
        from plugins.openclaw.gateway import OPENCLAW_TESTED_VERSION
        from plugins.openclaw.gateway import is_openclaw_gateway_disabled
        _oc_ver = OPENCLAW_TESTED_VERSION
        _should_warm = not is_openclaw_gateway_disabled()
    except Exception:
        _oc_ver = "unknown"
        _should_warm = True

    logger.info(f"  Gateway   → {os.getenv('CLAWDBOT_GATEWAY_URL', 'ws://127.0.0.1:18791')}")
    logger.info(f"  Tested OpenClaw version: {_oc_ver}")

    if _should_warm:
        threading.Thread(target=_warm_gateway_connection,
                         name='gateway-warmup', daemon=True).start()
    else:
        logger.info("Gateway boot warm-up thread not started (OPENCLAW_GATEWAY disabled)")


def _bind_openclaw_pages(app) -> None:
    from plugins.openclaw.ui_proxy import bind_ui_proxy
    from plugins.openclaw.admin_routes import bind_admin_routes
    from plugins.openclaw.session_reset import bind_session_reset
    bind_ui_proxy(app)
    bind_admin_routes(app)
    bind_session_reset(app)


def _openclaw_gateway_rpc_action(payload):
    from plugins.openclaw.admin_routes import run_gateway_rpc_action
    return run_gateway_rpc_action(payload)


_PAGE_ROUTES_PROVIDER = {
    "id": "openclaw-pages",
    "bind": _bind_openclaw_pages,
}

_ADMIN_ACTION_PROVIDER = {
    "name": "openclaw.gateway_rpc",
    "description": "Send one allowed RPC method to the OpenClaw gateway.",
    "handler": _openclaw_gateway_rpc_action,
}


def _openclaw_conversation_hints(kind, name=""):
    """OpenClaw-specific fragments the conversation core asks for by kind."""
    if kind == "voice_canvas_tool":
        return ("NEVER use the openclaw 'canvas' tool with action:'present' — "
                "it fails with 'node required'. ")
    if kind == "image_upload":
        return (f"; OpenClaw path /home/node/.openclaw/workspace/uploads/{name} if the "
                "image tool is ever needed — it rejects /app/runtime/uploads/.")
    if kind == "image_saved":
        return (f" (OpenClaw: /home/node/.openclaw/workspace/uploads/{name}; "
                f"Hermes: /workspace/uploads/{name})")
    if kind == "canvas_style":
        return (" (OpenClaw: /app/runtime/canvas-pages/canvas-styles/ACTIVE-STYLE.md; "
                "Hermes: /workspace/canvas-pages/canvas-styles/ACTIVE-STYLE.md)")
    if kind == "restart_flag":
        return ".restart-openclaw.flag"
    return ""


def _openclaw_instructions_provider():
    """Instructions folder provider for the OpenClaw workspace files."""
    from pathlib import Path
    from app.config.loader import config

    folder = Path(os.path.expanduser(
        config.get("paths.openclaw_workspace", "~/.openclaw/workspace")
        or "~/.openclaw/workspace"))
    return {
        "scope": "openclaw",
        "label": "OpenClaw",
        "folder": folder,
        "gateway_id": "openclaw",
        "files": {
            "soul": {
                "path": "SOUL.md",
                "label": "Soul (Core Identity)",
                "description": "Defines the agent's core identity, personality, and values.",
                "hot_reload": False,
            },
            "identity": {
                "path": "IDENTITY.md",
                "label": "Identity (Name & Role)",
                "description": "Agent name, role, business context, and client-specific identity.",
                "hot_reload": False,
            },
            "agent": {
                "path": "AGENT.md",
                "label": "Agent (Behavior)",
                "description": "Agent behavioral directives and operational rules.",
                "hot_reload": False,
            },
            "client": {
                "path": "CLIENT.md",
                "label": "Client (Business Info)",
                "description": "Client business details, services, hours, contact info.",
                "hot_reload": False,
            },
            "agents": {
                "path": "AGENTS.md",
                "label": "Agents (Sub-agents)",
                "description": "Sub-agent definitions and delegation rules.",
                "hot_reload": False,
            },
            "user": {
                "path": "USER.md",
                "label": "User (Context)",
                "description": "Dynamic user context — updated by the agent from conversations.",
                "hot_reload": False,
            },
            "tools": {
                "path": "TOOLS.md",
                "label": "Tools (Available Tools)",
                "description": "Tool definitions and usage rules.",
                "hot_reload": False,
            },
            "memory": {
                "path": "MEMORY.md",
                "label": "Memory (Persistent)",
                "description": "Agent long-term memory — key facts accumulated across sessions.",
                "hot_reload": False,
            },
            "claude": {
                "path": "CLAUDE.md",
                "label": "Claude (Capabilities)",
                "description": "Agent capability definitions and tool access rules.",
                "hot_reload": False,
            },
            "heartbeat": {
                "path": "HEARTBEAT.md",
                "label": "Heartbeat (Status)",
                "description": "Agent self-monitoring and status tracking.",
                "hot_reload": False,
            },
        },
    }


def register_openclaw_hooks() -> None:
    """Register all OpenClaw hooks and providers (idempotent)."""
    from app.plugins.hooks import ADMIN_ACTIONS, GATEWAY_HINTS, INSTRUCTIONS_FOLDERS, PAGE_ROUTES
    from app.plugins.plugins import register_hook, register_hook_provider, register_startup_hook
    from plugins.openclaw import admin_rpc, compat

    register_hook("admin_gateway_rpc", admin_rpc)
    register_hook("system_response", compat.is_system_response)
    register_hook("subagent_session_key", compat.is_subagent_session_key)
    register_hook("conversation_gateway_hints", _openclaw_conversation_hints)
    register_hook_provider(GATEWAY_HINTS, {
        "gateway_id": "openclaw",
        "hint": _openclaw_conversation_hints,
    }, key="openclaw-gateway-hints", plugin="openclaw")
    register_startup_hook("openclaw_startup", _openclaw_startup)
    register_hook_provider(PAGE_ROUTES, _PAGE_ROUTES_PROVIDER,
                           key="openclaw-pages", plugin="openclaw")
    register_hook_provider(ADMIN_ACTIONS, _ADMIN_ACTION_PROVIDER,
                           key="openclaw.gateway_rpc", plugin="openclaw")
    register_hook_provider(INSTRUCTIONS_FOLDERS, _openclaw_instructions_provider(),
                           key="openclaw-instructions", plugin="openclaw")


def bind_openclaw_app(app) -> None:
    """Bind plugin hooks and WebSocket routes on a Flask app (idempotent)."""
    register_openclaw_hooks()
    try:
        from plugins.openclaw.sockets import register_sockets
        register_sockets(app)
    except Exception as exc:
        logger.warning("OpenClaw sockets not registered: %s", exc)


def register_openclaw_plugin(app) -> None:
    """Route-register entry called by app.plugins.plugins.load_plugins."""
    bind_openclaw_app(app)
