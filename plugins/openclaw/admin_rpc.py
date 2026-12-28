"""OpenClaw admin RPC hook.

Everything that speaks the OpenClaw gateway protocol for the admin HTTP routes
lives here. Core app/admin/admin.py asks for the ``admin_gateway_rpc`` hook; when
the add-on is not installed there is no hook and the routes answer 404.
"""
import asyncio
import json
import logging
import os
import time
import uuid

import websockets

from app.talk.gateways.compat import build_connect_params, is_challenge_event

logger = logging.getLogger(__name__)

GATEWAY_URL = os.getenv('CLAWDBOT_GATEWAY_URL', 'ws://127.0.0.1:18791')
RPC_GATEWAY_ID = 'openclaw'


def _get_auth_token() -> str | None:
    return os.getenv('CLAWDBOT_AUTH_TOKEN')


async def gateway_rpc(method: str, params: dict, timeout: float = 10.0) -> dict:
    """
    Connect to Gateway, handshake, send one RPC request, return the response.

    Returns a dict with:
      {"ok": True, "result": <response payload>}
    or
      {"ok": False, "error": <message>}
    """
    auth_token = _get_auth_token()
    if not auth_token:
        return {"ok": False, "error": "CLAWDBOT_AUTH_TOKEN not set"}

    try:
        async with websockets.connect(GATEWAY_URL, open_timeout=timeout) as ws:
            # Step 1 — receive challenge
            raw = await asyncio.wait_for(ws.recv(), timeout=timeout)
            challenge = json.loads(raw)
            if not is_challenge_event(challenge):
                return {"ok": False, "error": f"Unexpected greeting: {challenge}"}

            # Step 2 — send connect request. Operator scopes are only granted
            # to a SIGNED device identity (Ed25519 over the challenge nonce) —
            # without the device block the gateway connects us with no scopes
            # and every RPC fails 'missing scope: operator.read'.
            from plugins.openclaw.gateway import _load_device_identity, _sign_device_connect
            nonce = challenge.get('payload', {}).get('nonce', '')
            scopes = ["operator.admin", "operator.read", "operator.write"]
            identity = _load_device_identity()
            # "backend" not "cli" — matches the main gateway connection; "cli" leaked
            # into agent-visible metadata (2026-07-11 greeting bug). Signature binds
            # client_id|client_mode, so keep both call args in lockstep.
            device_block = _sign_device_connect(
                identity, "gateway-client", "backend", "operator", scopes, auth_token, nonce
            )
            req_id = str(uuid.uuid4())
            connect_params = build_connect_params(
                auth_token=auth_token,
                client_id="gateway-client",
                client_mode="backend",
                platform="linux",
                user_agent="openvoice-ui-admin/1.0.0",
                scopes=scopes,
                caps=[],
                device_block=device_block,
            )
            await ws.send(json.dumps({
                "type": "req",
                "id": f"connect-{req_id}",
                "method": "connect",
                "params": connect_params,
            }))

            # Step 3 — receive hello
            raw = await asyncio.wait_for(ws.recv(), timeout=timeout)
            hello = json.loads(raw)
            if hello.get('type') != 'res' or hello.get('error'):
                return {"ok": False, "error": f"Gateway auth failed: {hello.get('error')}"}

            # Step 4 — send the actual RPC
            rpc_id = str(uuid.uuid4())
            await ws.send(json.dumps({
                "type": "req",
                "id": rpc_id,
                "method": method,
                "params": params,
            }))

            # Step 5 — collect response (drain until we get our req id back)
            start = time.time()
            while time.time() - start < timeout:
                raw = await asyncio.wait_for(ws.recv(), timeout=timeout)
                msg = json.loads(raw)
                if msg.get('id') == rpc_id:
                    if msg.get('error'):
                        return {"ok": False, "error": msg['error']}
                    return {"ok": True, "result": msg.get('result', msg.get('payload', {}))}
                # Skip unrelated events (heartbeat, presence, etc.)

            return {"ok": False, "error": "RPC timed out waiting for response"}

    except OSError as exc:
        return {"ok": False, "error": f"Gateway unreachable: {exc}"}
    except asyncio.TimeoutError:
        return {"ok": False, "error": "Gateway connection timed out"}
    except Exception as exc:
        logger.error(f"Gateway RPC error: {exc}")
        return {"ok": False, "error": "Internal server error"}


def run_rpc(method: str, params: dict, timeout: float = 10.0) -> dict:
    """Synchronous wrapper around gateway_rpc for use in Flask routes."""
    try:
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(gateway_rpc(method, params, timeout))
        finally:
            loop.close()
    except Exception as exc:
        logger.error("RPC error: %s", exc)
        return {"ok": False, "error": "Internal server error"}


ALLOWED_RPC_METHODS = frozenset({
    # Session management
    'sessions.list',
    'sessions.history',
    'sessions.abort',
    # Chat operations: 'chat.send' / 'chat.abort' intentionally NOT proxied here.
    # Diagnostic
    'ping',
    'status',
    'agent.status',
})


def send_install_chat(message: str) -> str:
    """Send the admin install request over the gateway chat.send and collect text."""
    gateway_url = os.environ.get('CLAWDBOT_GATEWAY_URL', 'ws://127.0.0.1:18791')
    auth_token = os.environ.get('CLAWDBOT_AUTH_TOKEN', '')

    async def _send():
        async with websockets.connect(gateway_url, open_timeout=10) as ws:
            challenge = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
            if not is_challenge_event(challenge):
                raise RuntimeError(f"Unexpected gateway greeting: {challenge.get('type')}")
            # Signed device block — operator scopes are not granted without it.
            from plugins.openclaw.gateway import _load_device_identity, _sign_device_connect
            nonce = challenge.get('payload', {}).get('nonce', '')
            scopes = ["operator.admin", "operator.read", "operator.write"]
            # Identify as the backend gateway-client, not 'cli' — the
            # 'cli' label leaked into agent-visible metadata elsewhere
            # (fixed in e154d32); this call site was missed. client_id
            # is enum-validated (GATEWAY_CLIENT_IDS); signature binds
            # client_id|client_mode, so keep both args in lockstep. (WS-12)
            device_block = _sign_device_connect(
                _load_device_identity(), 'gateway-client', 'backend', 'operator', scopes, auth_token, nonce
            )
            connect_id = str(uuid.uuid4())[:8]
            await ws.send(json.dumps({
                'type': 'req',
                'id': f'connect-{connect_id}',
                'method': 'connect',
                'params': build_connect_params(
                    auth_token=auth_token,
                    client_id='gateway-client',
                    client_mode='backend',
                    platform='linux',
                    user_agent='openvoice-ui-admin/1.0.0',
                    scopes=scopes,
                    caps=[],
                    device_block=device_block,
                ),
            }))
            hello = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
            if hello.get('type') != 'res' or hello.get('error'):
                raise RuntimeError(f"Gateway auth failed: {hello.get('error')}")
            req_id = str(uuid.uuid4())
            # Agent-scope the key (openclaw >=2026.8 rejects a bare key
            # when several agents are configured) — see wire_session_key.
            from plugins.openclaw.gateway import wire_session_key, extract_default_agent_id
            _sk = wire_session_key('admin-install', extract_default_agent_id(hello))
            await ws.send(json.dumps({
                'type': 'req', 'id': req_id, 'method': 'chat.send',
                'params': {'sessionKey': _sk, 'message': message, 'idempotencyKey': req_id},
            }))
            collected = ''
            for _ in range(120):
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=5)
                    evt = json.loads(raw)
                    if evt.get('stream') == 'assistant' and evt.get('text'):
                        collected = evt['text']
                    if evt.get('state') == 'final' or (
                        evt.get('stream') == 'lifecycle' and evt.get('phase') == 'end'
                    ):
                        break
                except asyncio.TimeoutError:
                    break
            return collected

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_send())
    finally:
        loop.close()
