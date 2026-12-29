#!/usr/bin/env python3
"""bridge_http.py — HTTP handler for agent/bridge.py (stdlib only)."""
from __future__ import annotations

import json
import queue
from http.server import BaseHTTPRequestHandler
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlparse

if TYPE_CHECKING:  # pragma: no cover - bridge imports this module at runtime
    from bridge import AgentBridge

MAX_BODY_BYTES = 2 * 1024 * 1024
MAX_TEXT_CHARS = 500_000


def make_handler(bridge: AgentBridge):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        def log_message(self, fmt: str, *args: Any) -> None:
            pass

        def _send_json(self, code: int, obj: dict[str, Any]) -> None:
            raw = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
            self.send_response(code); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw))); self.send_header("Connection", "close")
            self.end_headers(); self.wfile.write(raw)

        def _require_auth(self) -> bool:
            if bridge.check_token(self.headers.get("Authorization")): return True
            self._send_json(401, {"error": "unauthorized"}); return False

        def _read_json(self) -> dict[str, Any] | None:
            try: length = int(self.headers.get("Content-Length") or "0")
            except ValueError: self._send_json(400, {"error": "invalid_content_length"}); return None
            if length < 0 or length > MAX_BODY_BYTES: self._send_json(413, {"error": "payload_too_large"}); return None
            try: data = json.loads((self.rfile.read(length) if length else b"{}").decode("utf-8"))
            except (UnicodeDecodeError, ValueError): self._send_json(400, {"error": "invalid_json"}); return None
            if not isinstance(data, dict): self._send_json(400, {"error": "json_object_required"}); return None
            return data

        def do_GET(self) -> None:
            if not self._require_auth():
                return
            parsed = urlparse(self.path)
            if parsed.path == "/health":
                return self._send_json(200, bridge.health())
            if parsed.path == "/usage":
                qs = parse_qs(parsed.query)
                try:
                    days = int((qs.get("days") or ["7"])[0])
                except ValueError:
                    days = 7
                try:
                    return self._send_json(200, bridge.usage_report(days))
                except OSError:
                    return self._send_json(500, {"error": "usage_unavailable"})
            if parsed.path == "/push":
                qs = parse_qs(parsed.query)
                try:
                    wait_s = float((qs.get("wait") or ["25"])[0])
                except ValueError:
                    wait_s = 25.0
                return self._send_json(200, {"item": bridge.poll_push(wait_s)})
            self._send_json(404, {"error": "not_found"})

        def do_POST(self) -> None:
            if not self._require_auth():
                return
            path, data = urlparse(self.path).path, self._read_json()
            if data is None:
                return
            if path == "/reflection":
                text = data.get("text")
                if set(data) != {"text"} or not isinstance(text, str) or not text.strip():
                    return self._send_json(400, {"error": "text_required"})
                if len(text) > MAX_TEXT_CHARS:
                    return self._send_json(413, {"error": "text_too_long"})
                answer = bridge.reflect(text)
                if answer is None:
                    return self._send_json(503, {"error": "tool_free_reflection_unavailable"})
                return self._send_json(200, {"text": answer})
            if path == "/turn":
                text = data.get("text")
                if not isinstance(text, str) or not text:
                    return self._send_json(400, {"error": "text_required"})
                if len(text) > MAX_TEXT_CHARS:
                    return self._send_json(413, {"error": "text_too_long"})
                tid, stream = bridge.submit_turn(
                    text=text, speaker=str(data.get("speaker") or ""),
                    session=str(data.get("session") or ""), client_turn=str(data.get("turn") or ""),
                )
                return self._stream_turn(tid, stream)
            if path == "/say":
                res = bridge.handle_say(
                    turn_id=data.get("turn") if isinstance(data.get("turn"), str) else None,
                    text=data.get("text") if isinstance(data.get("text"), str) else "",
                    done=bool(data.get("done")), push_only=bool(data.get("push")),
                )
                return self._send_json(404 if res.get("status") == "unknown" else 200, res)
            if path == "/interrupt":
                res = bridge.interrupt(str(data.get("turn") or ""))
                return self._send_json(200 if res.get("ok") else 404, res)
            if path == "/detach":
                res = bridge.detach(str(data.get("turn") or ""))
                return self._send_json(200 if res.get("ok") else 404, res)
            if path == "/push-ack":
                res = bridge.ack_push(str(data.get("id") or ""), bool(data.get("delivered")))
                return self._send_json(200 if res.get("ok") else 404, res)
            self._send_json(404, {"error": "not_found"})

        def _write_sse(self, event: str, payload: dict[str, Any]) -> None:
            self.wfile.write(f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8"))
            self.wfile.flush()

        def _stream_turn(self, tid: str, stream: queue.Queue[tuple[str, dict[str, Any]]]) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            try:
                self._write_sse("accepted", {"turn": tid})
                while True:
                    try:
                        ev, payload = stream.get(timeout=5.0)
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                        continue
                    if ev == "close":
                        return
                    self._write_sse(ev, payload)
                    if ev in ("done", "error", "detached", "interrupted"):
                        return
            except (BrokenPipeError, ConnectionResetError, OSError):
                bridge.on_stream_disconnect(tid)

    return Handler


