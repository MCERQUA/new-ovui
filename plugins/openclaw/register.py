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
import socket
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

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


def _read_model_selection(username: str) -> dict:
    """Read primary/fallback model selection from the gateway's config file."""
    import app.keys.vault as v

    phase15_path = Path('/app/runtime/openclaw-client.json')
    if v._safe_exists(phase15_path):
        config_path = phase15_path
    else:
        config_path = v._CLIENTS_DIR / username / 'openclaw' / 'openclaw.json'
        if not v._safe_exists(config_path):
            config_path = Path('/app/runtime/openclaw.json')
    if not v._safe_exists(config_path):
        return {'primary': '', 'fallback': '', 'unreadable': True}

    try:
        config = v._parse_jsonc(config_path.read_text())
    except (PermissionError, OSError) as exc:
        v.logger.warning(
            f"Cannot read {config_path} for model selection ({exc}); "
            f"returning empty defaults. This is expected when the app "
            f"and the gateway containers run as different UIDs."
        )
        return {'primary': '', 'fallback': '', 'unreadable': True}
    except Exception as exc:
        v.logger.error(f"Failed to parse {config_path}: {exc}")
        return {'primary': '', 'fallback': '', 'unreadable': True}

    defaults = config.get('agents', {}).get('defaults', {})
    model_cfg = defaults.get('model', {})
    fallbacks = model_cfg.get('fallbacks', [])

    return {
        'primary': model_cfg.get('primary', ''),
        'fallback': fallbacks[0] if fallbacks else '',
    }


def _write_model_selection(username: str, primary: str = None, fallback: str = None) -> dict:
    """Update primary/fallback model selection in the gateway's config file."""
    import app.keys.vault as v

    config_path = v._CLIENTS_DIR / username / 'openclaw' / 'openclaw.json'
    if not v._safe_exists(config_path):
        config_path = Path('/app/runtime/openclaw.json')
    if not v._safe_exists(config_path):
        return {'ok': False, 'error': 'openclaw.json not found — cannot set model selection'}

    try:
        config = v._parse_jsonc(config_path.read_text())
    except (PermissionError, OSError) as exc:
        v.logger.warning(
            f"Cannot read {config_path} to set model selection ({exc}); "
            f"skipping."
        )
        return {'ok': False, 'error': f'Cannot read openclaw.json ({exc})'}
    except Exception as exc:
        v.logger.error(f"Failed to parse {config_path}: {exc}")
        return {'ok': False, 'error': f'Failed to parse openclaw.json ({exc})'}

    defaults = config.setdefault('agents', {}).setdefault('defaults', {})
    model_cfg = defaults.setdefault('model', {})

    if primary:
        model_cfg['primary'] = primary
        defaults.setdefault('models', {})[primary] = {}
        defaults.setdefault('subagents', {})['model'] = primary

    if fallback is not None:
        model_cfg['fallbacks'] = [fallback] if fallback else []
        if fallback:
            defaults.setdefault('models', {})[fallback] = {}

    try:
        # In-place so a single-file bind mount keeps its inode.
        v._write_json_inplace(config_path, config)
    except (PermissionError, OSError) as exc:
        v.logger.warning(
            f"Cannot write {config_path} ({exc}); model selection update failed."
        )
        return {'ok': False, 'error': f'Cannot write openclaw.json ({exc})'}
    return {'ok': True}


def _openclaw_health_check():
    """Cheap gateway reachability probe registered for the health page."""
    from app.admin.health import CheckResult

    token = os.getenv("CLAWDBOT_AUTH_TOKEN")
    if not token:
        return CheckResult(healthy=False, message="CLAWDBOT_AUTH_TOKEN not set")
    gateway_url = os.getenv("CLAWDBOT_GATEWAY_URL", "")
    if not gateway_url:
        return CheckResult(healthy=False, message="CLAWDBOT_GATEWAY_URL not set")

    try:
        from app.talk.gateway_manager import gateway_manager as _gm
        _gw = _gm.get("openclaw")
        router = getattr(_gw, "_router", None)
        conns = getattr(router, "_connections", None) if router is not None else None
        if isinstance(conns, dict) and conns:
            if any(getattr(c, "_connected", False) for c in conns.values()):
                return CheckResult(healthy=True, message="Gateway connected (live)")
    except Exception:
        pass

    try:
        parsed = urlparse(gateway_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (443 if parsed.scheme in ("wss", "https") else 18789)
        with socket.create_connection((host, port), timeout=1.5):
            return CheckResult(healthy=True, message=f"Gateway reachable ({host}:{port})")
    except Exception as exc:
        return CheckResult(healthy=False, message=f"Gateway unreachable: {exc}")


_KEY_DESTINATION_PROVIDER = {
    "id": "openclaw",
    "label": "your agent",
    "env_file": ".openclaw.env",
    "service": "openclaw",
    "container_name": "openclaw",
    "model_config": {
        "provider_type": "openclaw_provider",
        "default": True,
        "read": _read_model_selection,
        "write": _write_model_selection,
    },
}

_HEALTH_PROVIDER = {
    "name": "openclaw-gateway",
    "gateway_id": "openclaw",
    "default_host": "openclaw",
    "check": _openclaw_health_check,
}

_WORKSPACE_PROVIDER = {
    "id": "openclaw-workspace",
    "label": "OpenClaw",
    "gateway_id": "openclaw",
    "legacy_order": True,
    "folders": [
        Path("/app/runtime/workspace/Agent"),
        Path("/app/runtime/openclaw-workspace"),
    ],
}


def register_openclaw_hooks() -> None:
    """Register all OpenClaw hooks and providers (idempotent)."""
    from app.plugins.hooks import (
        ADMIN_ACTIONS, GATEWAY_HINTS, HEALTH_CHECKS, INSTRUCTIONS_FOLDERS,
        KEY_DESTINATIONS, PAGE_ROUTES, WORKSPACE_FOLDERS,
    )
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
    register_hook_provider(KEY_DESTINATIONS, _KEY_DESTINATION_PROVIDER,
                           key="openclaw-key-destination", plugin="openclaw")
    register_hook_provider(HEALTH_CHECKS, _HEALTH_PROVIDER,
                           key="openclaw-health", plugin="openclaw")
    register_hook_provider(WORKSPACE_FOLDERS, _WORKSPACE_PROVIDER,
                           key="openclaw-workspace", plugin="openclaw")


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
