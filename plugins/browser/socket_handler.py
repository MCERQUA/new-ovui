"""Co-browsing WebSocket screencast proxy (/ws/browse-stream) and core hooks.

Bridges the browser viewer canvas to the co-browsing service's CDP screencast
WebSocket and registers the `browse_state` hook consumed by core conversation
context assembly without direct imports from plugins/browser.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os

from flask import request

logger = logging.getLogger(__name__)


def _get_browse_state():
    from plugins.browser import browse
    return browse.get_browse_state()


def register_browser_hooks(app=None) -> None:
    """Register stateless browser hooks on app.plugins.plugins."""
    from app.plugins.plugins import register_hook
    register_hook("browse_state", _get_browse_state)


def register_browser_plugin(app) -> None:
    """Register co-browsing HTTP routes and core hooks."""
    from plugins.browser.browse import browse_bp

    register_browser_hooks(app)
    if browse_bp.name not in app.blueprints:
        app.register_blueprint(browse_bp)


def browse_stream_websocket(ws):
    import websockets
    from app.people.auth import _CLERK_CONFIGURED, get_token_from_request, verify_clerk_token

    if _CLERK_CONFIGURED:
        _agent_key = os.getenv("AGENT_API_KEY", "").strip()
        _presented = request.args.get("agent_key", "") or request.headers.get("X-Agent-Key", "")
        _agent_ok = bool(_agent_key) and _presented == _agent_key
        token = get_token_from_request()
        if not _agent_ok and not (token and verify_clerk_token(token)):
            try:
                ws.send(json.dumps({"type": "error", "message": "Unauthorized"}))
            finally:
                ws.close()
            return

    from plugins.browser.browse import SETUP_MESSAGE, stream_upstream
    upstream = stream_upstream()
    if upstream is None:
        try:
            ws.send(json.dumps({"type": "error", "message": SETUP_MESSAGE}))
        finally:
            ws.close()
        return
    tenant, stream_url, up_headers = upstream

    async def _run():
        try:
            async with websockets.connect(
                stream_url,
                max_size=8 * 1024 * 1024,
                additional_headers=up_headers,
            ) as up:
                logger.info("browse-stream connected upstream tenant=%s", tenant)

                async def _down():
                    """Upstream frames -> browser."""
                    async for frame in up:
                        ws.send(frame)

                async def _up():
                    """Browser viewer events -> upstream."""
                    loop = asyncio.get_running_loop()
                    while True:
                        msg = await loop.run_in_executor(None, ws.receive)
                        if msg is None:
                            break
                        await up.send(msg)

                done, pending = await asyncio.wait(
                    [asyncio.create_task(_down()), asyncio.create_task(_up())],
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for t in pending:
                    t.cancel()
        except Exception as e:
            logger.info("browse-stream closed tenant=%s: %s", tenant, e)
            try:
                ws.send(json.dumps({"type": "error", "message": "browse stream ended"}))
            except Exception:
                pass

    try:
        asyncio.run(_run())
    finally:
        try:
            ws.close()
        except Exception:
            pass


def register_browse_ws(sock):
    sock.route("/ws/browse-stream")(browse_stream_websocket)
