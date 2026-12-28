"""OpenClaw WebSocket routes, owned by the add-on plugin.

Server core no longer imports the OpenClaw gateway or defines these handlers.
The plugin registers them on the Flask-Sock instance that create_app exposes
through app.extensions["ovu_sock"].
"""
import asyncio
import base64
import json
import logging
import os
import queue
import time
import uuid

import websockets

logger = logging.getLogger(__name__)


def _server_module():
    import sys
    for name in ("server", "__main__"):
        mod = sys.modules.get(name)
        if mod is not None and hasattr(mod, "_register_push_client"):
            return mod
    raise RuntimeError("server push helpers are not available")


def _server_helpers():
    srv = _server_module()
    return {
        "_register_push_client": srv._register_push_client,
        "_push_queue_for": srv._push_queue_for,
        "_handle_push_client_frame": srv._handle_push_client_frame,
        "_note_push_client_session": srv._note_push_client_session,
        "_tts_bytes": srv._tts_bytes,
        "_unregister_push_client": srv._unregister_push_client,
    }


def clawdbot_websocket(ws):
    """WebSocket proxy between the frontend and the OpenClaw Gateway.

    Connects to CLAWDBOT_GATEWAY_URL, performs the protocol-3 handshake,
    then bridges messages bidirectionally — generating TTS audio for every
    assistant response before forwarding to the client.
    """
    # --- Clerk auth check (uses same cookie/header as HTTP routes) ---
    from app.people.auth import verify_clerk_token, get_token_from_request
    token = get_token_from_request()
    user_id = verify_clerk_token(token) if token else None
    if not user_id:
        logger.warning("WebSocket rejected — no valid Clerk token")
        ws.send(json.dumps({"type": "error", "message": "Unauthorized"}))
        ws.close()
        return
    logger.info(f"WebSocket authenticated: user_id={user_id}")

    from plugins.openclaw.gateway import is_openclaw_gateway_disabled
    if is_openclaw_gateway_disabled():
        logger.info("OpenClaw UI WebSocket skipped — OPENCLAW_GATEWAY is disabled")
        ws.send(json.dumps({"type": "error", "message": "OpenClaw gateway is disabled"}))
        ws.close()
        return

    gateway_url = os.getenv("CLAWDBOT_GATEWAY_URL", "ws://127.0.0.1:18791")
    auth_token = os.getenv("CLAWDBOT_AUTH_TOKEN")

    if not auth_token:
        logger.error("CLAWDBOT_AUTH_TOKEN not set — WebSocket rejected")
        ws.send(json.dumps({"type": "error", "message": "Server configuration error"}))
        ws.close()
        return

    _helpers = _server_helpers()
    _register_push_client = _helpers["_register_push_client"]
    _push_queue_for = _helpers["_push_queue_for"]
    _handle_push_client_frame = _helpers["_handle_push_client_frame"]
    _note_push_client_session = _helpers["_note_push_client_session"]
    _tts_bytes = _helpers["_tts_bytes"]
    _unregister_push_client = _helpers["_unregister_push_client"]

    # Register for proactive push (agent-initiated messages) for the life of
    # this socket — delivery is independent of the gateway bridge below. It
    # counts as seen only while it reports visibility (_from_client below); the
    # app's own /ws/push socket is the one that normally reports.
    _register_push_client(ws, user_id=user_id)

    # Outbound queue for THIS socket. Every frame written to the browser —
    # gateway relays, keepalives, and proactive pushes — goes through here and
    # is drained by the single _writer() coroutine below, which is the only
    # thread that ever calls ws.send() (WS-2).
    out_q = _push_queue_for(ws)

    async def _run():
        loop = asyncio.get_running_loop()

        def _enqueue(frame):
            try:
                out_q.put_nowait(frame)
            except Exception:
                pass

        try:
            async with websockets.connect(gateway_url) as gw:
                logger.info(f"WebSocket connected to Gateway at {gateway_url}")

                # Handshake — these pre-writer sends are safe: no other thread
                # writes ws until _writer() starts (push only ENQUEUES).
                challenge = json.loads(await asyncio.wait_for(gw.recv(), timeout=10.0))
                logger.debug(f"Gateway challenge: {challenge.get('event')}")

                from app.talk.gateways.compat import build_connect_params
                connect_params = build_connect_params(
                    auth_token=auth_token,
                    client_id="webchat",
                    client_mode="webchat",
                    platform="web",
                    user_agent="openvoice-ui-webchat/1.0.0",
                    caps=[],
                )
                await gw.send(json.dumps({
                    "type": "req",
                    "id": f"connect-{uuid.uuid4()}",
                    "method": "connect",
                    "params": connect_params,
                }))

                resp = json.loads(await asyncio.wait_for(gw.recv(), timeout=10.0))
                if resp.get("type") != "res" or not resp.get("ok"):
                    logger.error(f"Gateway handshake failed: {resp}")
                    ws.send(json.dumps({"type": "error", "message": "Gateway handshake failed"}))
                    ws.close()
                    return

                logger.info("Gateway handshake OK")
                _enqueue(json.dumps({"type": "connected", "message": "Connected to OpenClaw Gateway"}))

                async def _writer():
                    """The ONLY writer to ws. Drains the per-client outbound
                    queue so flask_sock's non-thread-safe send() is never
                    called from two threads (WS-2). Proactive pushes that
                    arrive during this user's voice turn are held until it
                    ends (app/talk/push_turn_hold.py; fail-open)."""
                    try:
                        from app.talk.push_turn_hold import SocketHold
                        hold = SocketHold(user_id, "ws/clawdbot")
                    except Exception as e:
                        logger.warning(f"Proactive push: turn hold unavailable ({e}) — pushes are not held")
                        hold = None

                    def _next_frame():
                        if hold is not None and hold.held:
                            try:
                                return out_q.get(timeout=hold.wait_s(25.0))
                            except queue.Empty:
                                return False  # nothing new: re-check the hold
                        return out_q.get()

                    try:
                        while True:
                            frame = await loop.run_in_executor(None, _next_frame)
                            if frame is None:  # shutdown sentinel
                                break
                            out = [frame] if frame is not False else []
                            if hold is not None:
                                try:
                                    out = hold.offer(frame) if frame is not False else hold.due()
                                except Exception as e:  # fail-open: write it now
                                    logger.warning(f"Proactive push: turn hold failed ({e}) — writing unheld")
                            try:
                                for f in out:
                                    ws.send(f)
                            except Exception:
                                break
                    finally:
                        if hold is not None:
                            hold.lost_on_close()

                async def _from_client():
                    while True:
                        # run_in_executor so blocking ws.receive() doesn't
                        # starve _from_gateway() while the socket is idle (WS-3).
                        msg = await loop.run_in_executor(None, ws.receive)
                        if not msg:
                            break
                        if _handle_push_client_frame(ws, msg):
                            continue
                        data = json.loads(msg)
                        if data.get("type") == "chat.send":
                            _note_push_client_session(ws, data.get("sessionKey"))
                            await gw.send(json.dumps({
                                "type": "req",
                                "id": f"chat-{uuid.uuid4()}",
                                "method": "chat.send",
                                "params": {
                                    "content": data.get("content", ""),
                                    "sessionKey": data.get("sessionKey", "main"),
                                },
                            }))

                async def _from_gateway():
                    while True:
                        try:
                            data = json.loads(await asyncio.wait_for(gw.recv(), timeout=25.0))
                        except asyncio.TimeoutError:
                            # Idle is normal — keep both legs alive. The browser
                            # socket doubles as the proactive-push channel, so it
                            # must survive long silences (nginx idle timeouts too).
                            _enqueue(json.dumps({"type": "keepalive", "ts": time.time()}))
                            continue
                        if data.get("type") != "event":
                            continue
                        event = data.get("event")
                        payload = data.get("payload", {})

                        if event == "agent.message":
                            content = payload.get("content", "")
                            if content:
                                try:
                                    # Offload blocking TTS so it doesn't stall
                                    # keepalives/frames on this loop (WS-5).
                                    raw = await loop.run_in_executor(None, _tts_bytes, content)
                                    audio_b64 = base64.b64encode(raw).decode()
                                    _enqueue(json.dumps({
                                        "type": "assistant_message",
                                        "text": content,
                                        "audio": audio_b64,
                                    }))
                                except Exception as e:
                                    logger.error(f"TTS failed in WebSocket handler: {e}")
                                    _enqueue(json.dumps({"type": "assistant_message", "text": content}))

                        elif event == "agent.stream.delta":
                            _enqueue(json.dumps({
                                "type": "text_delta",
                                "delta": payload.get("delta", ""),
                            }))

                        elif event == "agent.stream.end":
                            _enqueue(json.dumps({"type": "stream_end"}))

                # WS-8: stop as soon as ANY leg ends; cancel the survivors.
                # An executor-blocked ws.receive()/out_q.get() can't be
                # cancelled directly — the None sentinel unblocks the writer and
                # exiting the `async with` (closing gw) + ws.close() unblocks the
                # rest, so the upstream connection can't leak.
                tasks = {asyncio.ensure_future(_writer()),
                         asyncio.ensure_future(_from_client()),
                         asyncio.ensure_future(_from_gateway())}
                try:
                    await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                finally:
                    _enqueue(None)  # release the writer's blocking get
                    for t in tasks:
                        t.cancel()
                    try:
                        ws.close()
                    except Exception:
                        pass

        except (ConnectionRefusedError, OSError) as e:
            logger.error(f"Cannot reach Gateway at {gateway_url}: {e}")
            try:
                ws.send(json.dumps({"type": "error", "message": "Cannot connect to Gateway"}))
                ws.close()
            except Exception:
                pass
        except Exception as e:
            logger.error(f"WebSocket error: {e}")
            try:
                ws.send(json.dumps({"type": "error", "message": "Connection error"}))
                ws.close()
            except Exception:
                pass

    try:
        asyncio.run(_run())
    except Exception as e:
        logger.error(f"Fatal WebSocket error: {e}")
    finally:
        _unregister_push_client(ws)


# ---------------------------------------------------------------------------
# OpenClaw Control UI — WebSocket proxy
# ---------------------------------------------------------------------------
# Accepts browser WS (Clerk-authed via __session cookie), connects to the
# internal openclaw gateway, and relays all frames bidirectionally.
# Transparently injects the gateway auth token into the connect handshake
# so the user never has to enter it.
def openclaw_ui_websocket(ws):
    """WebSocket proxy for OpenClaw Control UI behind Clerk ADMIN auth."""
    from app.people.auth import verify_clerk_token, get_token_from_request, is_admin_user
    token = get_token_from_request()
    user_id = verify_clerk_token(token) if token else None
    if not user_id:
        logger.warning("OpenClaw UI WebSocket rejected — no valid Clerk token")
        ws.send(json.dumps({"type": "error", "message": "Unauthorized"}))
        ws.close()
        return
    # This proxy injects the OPERATOR-scope gateway token into the handshake, so
    # it must be admin-only — an allowlisted voice user must NOT get operator RPC
    # (SEC-5/WS-4). Being in ALLOWED_USER_IDS gates the voice app, not admin ops.
    if not is_admin_user(user_id):
        logger.warning(f"OpenClaw UI WebSocket rejected — non-admin user_id={user_id}")
        ws.send(json.dumps({"type": "error", "message": "Admin access required"}))
        ws.close()
        return
    logger.info(f"OpenClaw UI WebSocket authenticated (admin): user_id={user_id}")

    # Same RPC method allowlist the hardened HTTP admin proxy enforces
    # (plugin admin_rpc ALLOWED_RPC_METHODS) — the proxy relays operator-scope
    # frames, so arbitrary methods (config.patch / chat.send / sessions.*) must
    # not be reachable here. `connect` is permitted (handshake).
    from plugins.openclaw.admin_rpc import ALLOWED_RPC_METHODS
    _allowed_ws_methods = set(ALLOWED_RPC_METHODS) | {"connect"}

    from plugins.openclaw.gateway import is_openclaw_gateway_disabled
    if is_openclaw_gateway_disabled():
        logger.info("OpenClaw UI WebSocket skipped — OPENCLAW_GATEWAY is disabled")
        ws.send(json.dumps({"type": "error", "message": "OpenClaw gateway is disabled"}))
        ws.close()
        return

    gateway_url = os.getenv("CLAWDBOT_GATEWAY_URL", "ws://127.0.0.1:18791")
    auth_token = os.getenv("CLAWDBOT_AUTH_TOKEN")

    if not auth_token:
        logger.error("CLAWDBOT_AUTH_TOKEN not set — OpenClaw UI WebSocket rejected")
        ws.send(json.dumps({"type": "error", "message": "Server configuration error"}))
        ws.close()
        return

    async def _run():
        loop = asyncio.get_running_loop()
        try:
            async with websockets.connect(gateway_url, origin="http://localhost:18789") as gw:
                logger.info(f"OpenClaw UI: connected to Gateway at {gateway_url}")

                async def _from_client():
                    """Relay browser → openclaw, injecting auth token on connect."""
                    while True:
                        # run_in_executor so blocking ws.receive() doesn't
                        # starve _from_gateway() while idle (WS-3).
                        msg = await loop.run_in_executor(None, ws.receive)
                        if not msg:
                            break
                        try:
                            data = json.loads(msg)
                            if data.get("type") == "req":
                                _method = data.get("method")
                                # Enforce the RPC method allowlist — reject any
                                # method the HTTP admin proxy also refuses.
                                if _method and _method not in _allowed_ws_methods:
                                    logger.warning(
                                        f"OpenClaw UI: blocked disallowed RPC method {_method!r}"
                                    )
                                    ws.send(json.dumps({
                                        "type": "res",
                                        "id": data.get("id"),
                                        "error": {"message": f"Method not allowed: {_method}"},
                                    }))
                                    continue
                                if _method == "connect":
                                    if "params" not in data:
                                        data["params"] = {}
                                    data["params"]["auth"] = {"token": auth_token}
                                    msg = json.dumps(data)
                        except (json.JSONDecodeError, TypeError):
                            pass  # Non-JSON frame — relay as-is
                        await gw.send(msg)

                async def _from_gateway():
                    """Relay openclaw → browser (raw, no transformation).
                    This is the ONLY writer to ws in this bridge (the client
                    leg only relays to the gateway), so no per-client queue is
                    needed here."""
                    while True:
                        try:
                            msg = await asyncio.wait_for(gw.recv(), timeout=300.0)
                            ws.send(msg)
                        except asyncio.TimeoutError:
                            logger.warning("OpenClaw UI: gateway recv() timed out")
                            ws.send(json.dumps({"type": "error", "message": "Gateway timeout"}))
                            return

                # WS-8: end as soon as either leg finishes; cancel the survivor.
                # The executor-blocked ws.receive() can't be cancelled, but
                # exiting the `async with` (closing gw) + ws.close() unblocks it,
                # so the upstream gateway connection can't leak.
                tasks = {asyncio.ensure_future(_from_client()),
                         asyncio.ensure_future(_from_gateway())}
                try:
                    await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                finally:
                    for t in tasks:
                        t.cancel()
                    try:
                        ws.close()
                    except Exception:
                        pass

        except (ConnectionRefusedError, OSError) as e:
            logger.error(f"OpenClaw UI: cannot reach Gateway at {gateway_url}: {e}")
            ws.send(json.dumps({"type": "error", "message": "Cannot connect to Gateway"}))
            ws.close()
        except Exception as e:
            logger.error(f"OpenClaw UI WebSocket error: {e}")
            ws.send(json.dumps({"type": "error", "message": "Connection error"}))
            ws.close()

    try:
        asyncio.run(_run())
    except Exception as e:
        logger.error(f"OpenClaw UI: fatal WebSocket error: {e}")


def register_sockets(app):
    """Register the add-on's two WebSocket routes on the app's Flask-Sock."""
    if app.extensions.get("openclaw_sockets_registered"):
        return
    sock = app.extensions.get("ovu_sock")
    if sock is None:
        logger.warning("OpenClaw sockets not registered: no Sock on app.extensions")
        return
    sock.route("/ws/clawdbot")(clawdbot_websocket)
    sock.route("/openclaw-ui")(openclaw_ui_websocket)
    app.extensions["openclaw_sockets_registered"] = True
