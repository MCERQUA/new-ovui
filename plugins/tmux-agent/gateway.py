"""tmux-agent gateway plugin — connects OpenVoiceUI to any CLI agent running in tmux.

Subclasses GatewayBase and imports nothing from any other gateway.
Talks to agent/bridge.py over HTTP + SSE with Bearer token auth:
  - GET  /health           live agent state & metadata (never hardcoded in the app)
  - POST /turn             SSE stream: accepted, say, done, error, interrupted, detached
  - POST /interrupt        stop late words (and send CLI interrupt key) for the active turn
  - POST /detach           stop waiting; keep turn alive so remaining words/errors arrive via push
  - GET  /push?wait=25     long-poll for delayed/proactive answers
  - POST /push-ack         confirm delivery (or requeue on delivered=false)

Never speaks a canned sentence on any error, timeout, or down path.
"""
from __future__ import annotations

import http.client
import json
import logging
import os
import queue
import select
import socket
import ssl
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlparse

from app import token_history
from app.talk.gateways.base import GatewayBase, get_turn_speaker
from app.talk.proactive_push import (
    browser_connect_seq,
    deliver_proactive_error,
    deliver_proactive_message,
    get_proactive_error_sink,
    get_proactive_sink,
    on_sink_registered,
    wait_for_browser_connect,
    wake_browser_waiters,
)

logger = logging.getLogger(__name__)


class _RawSSEConnection:
    """Raw-socket HTTP/1.1 SSE client with its own bytearray buffer (no BufferedReader timeout issues)."""

    def __init__(self, url: str, path: str, body: bytes, headers: dict[str, str], connect_timeout: float):
        parsed = urlparse(url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        full_path = parsed.path.rstrip("/") + path

        raw_sock = socket.create_connection((host, port), timeout=connect_timeout)
        if parsed.scheme == "https":
            ctx = ssl.create_default_context()
            raw_sock = ctx.wrap_socket(raw_sock, server_hostname=host)
        self.sock: socket.socket = raw_sock
        self.buf = bytearray()
        self.eof = False
        self.status = 0
        self.headers: dict[str, str] = {}

        host_hdr = f"{host}:{port}" if (parsed.port is not None) else host
        req_lines = [f"POST {full_path} HTTP/1.1", f"Host: {host_hdr}", f"Content-Length: {len(body)}", "Connection: close"]
        for k, v in headers.items():
            req_lines.append(f"{k}: {v}")
        req_bytes = ("\r\n".join(req_lines) + "\r\n\r\n").encode("utf-8") + body
        self.sock.sendall(req_bytes)
        self._read_response_headers(connect_timeout)

    def _read_more(self, timeout: float) -> bool:
        if self.eof:
            return False
        readable, _, _ = select.select([self.sock], [], [], max(0.0, timeout))
        if not readable:
            return False
        chunk = self.sock.recv(4096)
        if not chunk:
            self.eof = True
            return False
        self.buf.extend(chunk)
        return True

    def _read_response_headers(self, timeout: float) -> None:
        deadline = time.monotonic() + max(0.5, timeout)
        while b"\r\n\r\n" not in self.buf:
            rem = deadline - time.monotonic()
            if rem <= 0:
                raise TimeoutError("timed out waiting for SSE response headers")
            if not self._read_more(min(0.25, rem)):
                if self.eof:
                    raise OSError("bridge closed connection before sending headers")
        hdr_end = self.buf.index(b"\r\n\r\n")
        raw_hdr = bytes(self.buf[:hdr_end]).decode("iso-8859-1", errors="replace")
        del self.buf[: hdr_end + 4]
        lines = raw_hdr.split("\r\n")
        if not lines:
            raise OSError("empty HTTP response from bridge")
        parts = lines[0].split(" ", 2)
        self.status = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 0
        for ln in lines[1:]:
            if ":" in ln:
                k, v = ln.split(":", 1)
                self.headers[k.strip().lower()] = v.strip()

    def read_all(self, timeout: float = 2.0) -> bytes:
        deadline = time.monotonic() + timeout
        while not self.eof and time.monotonic() < deadline:
            self._read_more(min(0.25, max(0.0, deadline - time.monotonic())))
        return bytes(self.buf)

    def read_line(self, timeout: float) -> Optional[str]:
        """Return next complete line (without trailing CRLF), '' on EOF with no data, or None on poll timeout."""
        nl = self.buf.find(b"\n")
        if nl != -1:
            line = bytes(self.buf[:nl]).rstrip(b"\r")
            del self.buf[: nl + 1]
            return line.decode("utf-8", errors="replace")
        if self.eof:
            if self.buf:
                line = bytes(self.buf).rstrip(b"\r")
                self.buf.clear()
                return line.decode("utf-8", errors="replace")
            return ""
        self._read_more(timeout)
        nl = self.buf.find(b"\n")
        if nl != -1:
            line = bytes(self.buf[:nl]).rstrip(b"\r")
            del self.buf[: nl + 1]
            return line.decode("utf-8", errors="replace")
        if self.eof:
            if self.buf:
                line = bytes(self.buf).rstrip(b"\r")
                self.buf.clear()
                return line.decode("utf-8", errors="replace")
            return ""
        return None

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


class TmuxAgentGateway(GatewayBase):
    """GatewayBase plugin backed by the local tmux agent bridge."""

    gateway_id = "tmux-agent"
    persistent = True
    capabilities = frozenset({"streaming", "sessions"})

    def __init__(
        self,
        *,
        bridge_url: str | None = None,
        token_file: str | None = None,
        token: str | None = None,
        turn_budget_s: float | None = None,
        word_idle_budget_s: float | None = None,
        push_wait_s: float | None = None,
        push_handler: Optional[Callable[[dict[str, Any]], bool]] = None,
        auto_push: bool = True,
    ) -> None:
        self.bridge_url = (bridge_url or os.getenv("AGENT_BRIDGE_URL", "http://agent:18797")).rstrip("/")
        self.token_file = Path(token_file or os.getenv("AGENT_TOKEN_FILE", "/run/agent-bridge/token"))
        self._explicit_token = token
        self.turn_budget_s = (
            float(turn_budget_s)
            if turn_budget_s is not None
            else float(os.getenv("TMUX_AGENT_TURN_BUDGET_S", "45"))
        )
        self.word_idle_budget_s = (
            float(word_idle_budget_s)
            if word_idle_budget_s is not None
            else float(os.getenv("TMUX_AGENT_WORD_IDLE_BUDGET_S", "20"))
        )
        self.push_wait_s = (
            float(push_wait_s)
            if push_wait_s is not None
            else float(os.getenv("TMUX_AGENT_PUSH_WAIT_S", "25"))
        )

        self._lock = threading.Lock()
        self._active_turns: dict[str, list[str]] = {}
        self._interrupted_turns: set[str] = set()
        self._auto_push = bool(auto_push)
        self._push_handler: Optional[Callable[[dict[str, Any]], bool]] = push_handler
        self._push_stop = threading.Event()
        self._push_thread: Optional[threading.Thread] = None
        if push_handler is not None:
            self._ensure_push_thread()
        elif self._auto_push:
            self._push_handler = self._app_push_handler
            on_sink_registered(self._on_app_sink_ready)

    # ── Token & HTTP helpers ──────────────────────────────────────────────────

    def _get_token(self) -> str:
        if self._explicit_token is not None:
            return self._explicit_token.strip()
        env_tok = os.getenv("AGENT_BRIDGE_TOKEN", "").strip()
        if env_tok:
            return env_tok
        try:
            return self.token_file.read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def _open_conn(self, timeout: float) -> tuple[http.client.HTTPConnection, str]:
        parsed = urlparse(self.bridge_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        cls = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
        prefix = parsed.path.rstrip("/")
        return cls(host, port, timeout=timeout), prefix

    def _request_json(
        self, method: str, path: str, body: dict[str, Any] | None = None, timeout: float = 5.0
    ) -> tuple[int, dict[str, Any]]:
        token = self._get_token()
        headers: dict[str, str] = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        raw = None
        if body is not None:
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        conn, prefix = self._open_conn(timeout)
        try:
            conn.request(method, prefix + path, body=raw, headers=headers)
            resp = conn.getresponse()
            data = resp.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(data) if data.strip() else {}
            except ValueError:
                parsed = {"raw": data.strip()}
            return resp.status, parsed if isinstance(parsed, dict) else {"data": parsed}
        finally:
            conn.close()

    # ── GatewayBase contract ──────────────────────────────────────────────────

    def is_configured(self) -> bool:
        return bool(self.bridge_url and self._get_token())

    def get_agent_info(self, timeout: float = 2.0) -> dict[str, Any]:
        """Read live agent metadata (cli, session, model, state) from bridge /health.

        Raw exception text is kept in the log; callers receive state only.
        """
        if not self.is_configured():
            return {"cli": "", "session": "", "model": "", "state": "unconfigured"}
        try:
            code, data = self._request_json("GET", "/health", timeout=timeout)
            if code == 200 and isinstance(data, dict):
                return data
            logger.warning("tmux-agent /health returned HTTP %s", code)
            return {"cli": "", "session": "", "model": "", "state": "error"}
        except (OSError, http.client.HTTPException) as exc:
            logger.warning("tmux-agent /health unreachable: %s", exc)
            return {"cli": "", "session": "", "model": "", "state": "down"}

    def check_health(self) -> tuple[bool, float | None]:
        if not self.is_configured():
            return (False, None)
        t0 = time.monotonic()
        info = self.get_agent_info(timeout=2.0)
        ms = round((time.monotonic() - t0) * 1000.0, 1)
        return (info.get("state") in ("ready", "busy"), ms)

    def is_healthy(self) -> bool:
        ok, _ = self.check_health()
        return ok

    def interrupt(self, session_key: str) -> bool:
        """Interrupt the oldest in-flight turn (the one the CLI is working on) for session_key."""
        with self._lock:
            turns = self._active_turns.get(session_key)
            turn_id = turns[0] if turns else None
        if not turn_id:
            return False
        return self.interrupt_turn(turn_id)

    def interrupt_turn(self, turn_id: str) -> bool:
        with self._lock:
            self._interrupted_turns.add(turn_id)
        try:
            code, data = self._request_json("POST", "/interrupt", {"turn": turn_id}, timeout=3.0)
            return code == 200 and bool(data.get("ok"))
        except (OSError, http.client.HTTPException):
            return False

    def detach_turn(self, turn_id: str) -> bool:
        try:
            code, data = self._request_json("POST", "/detach", {"turn": turn_id}, timeout=3.0)
            return code == 200 and bool(data.get("ok"))
        except (OSError, http.client.HTTPException):
            return False

    def _resolve_speaker(self, kwargs: dict[str, Any]) -> str:
        explicit = kwargs.get("speaker")
        if isinstance(explicit, str) and explicit.strip():
            return explicit.strip()
        sp = get_turn_speaker()
        if isinstance(sp, dict):
            return str(sp.get("name") or sp.get("clerk_id") or "")
        return ""

    def stream_to_queue(
        self,
        event_queue: queue.Queue,
        message: str,
        session_key: str,
        captured_actions: Optional[list] = None,
        **kwargs: Any,
    ) -> None:
        if captured_actions is None:
            captured_actions = []
        if not self.is_configured():
            event_queue.put({"type": "error", "error": "tmux-agent not configured", "not_accepted": True})
            return

        token = self._get_token()
        speaker = self._resolve_speaker(kwargs)
        budget = max(0.1, float(kwargs.get("turn_budget_s", self.turn_budget_s)))
        word_idle_budget = max(0.1, float(kwargs.get("word_idle_budget_s", self.word_idle_budget_s)))
        t0 = time.monotonic()
        first_word_deadline = t0 + budget
        last_word_at: float | None = None
        accepted_turn: str | None = None
        chunks: list[str] = []

        payload = {"text": message, "speaker": speaker, "session": session_key or ""}
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }

        sse: _RawSSEConnection | None = None
        try:
            sse = _RawSSEConnection(self.bridge_url, "/turn", raw, headers, connect_timeout=min(5.0, max(0.5, budget)))
            if sse.status != 200:
                detail = sse.read_all(timeout=1.0).decode("utf-8", errors="replace").strip()
                event_queue.put({
                    "type": "error",
                    "error": f"bridge HTTP {sse.status}: {detail or 'request rejected'}",
                    "not_accepted": True,
                })
                return

            ev_name: str | None = None
            while True:
                now = time.monotonic()
                if accepted_turn is not None:
                    timed_out = (
                        (not chunks and now >= first_word_deadline)
                        or (bool(chunks) and last_word_at is not None and (now - last_word_at) >= word_idle_budget)
                    )
                    if timed_out:
                        self.detach_turn(accepted_turn)
                        event_queue.put({
                            "type": "text_done",
                            "response": " ".join(chunks),
                            "actions": captured_actions,
                            "deferred": True,
                        })
                        return

                line = sse.read_line(timeout=0.25)
                if line is None:
                    continue
                if line == "" and sse.eof:
                    with self._lock:
                        was_interrupted = bool(accepted_turn and accepted_turn in self._interrupted_turns)
                    if was_interrupted:
                        event_queue.put({
                            "type": "text_done",
                            "response": " ".join(chunks),
                            "actions": captured_actions,
                            "interrupted": True,
                        })
                    else:
                        event_queue.put({"type": "error", "error": "bridge stream closed unexpectedly"})
                    return

                if not line or line.startswith(":"):
                    continue
                if line.startswith("event:"):
                    ev_name = line[6:].strip()
                    continue
                if not line.startswith("data:") or not ev_name:
                    continue

                try:
                    data = json.loads(line[5:].strip())
                except ValueError:
                    ev_name = None
                    continue

                cur_ev, ev_name = ev_name, None
                if cur_ev == "accepted":
                    accepted_turn = str(data.get("turn") or "")
                    if accepted_turn and session_key:
                        with self._lock:
                            self._active_turns.setdefault(session_key, []).append(accepted_turn)
                    event_queue.put({"type": "handshake", "ms": int((time.monotonic() - t0) * 1000)})
                elif cur_ev == "say":
                    txt = str(data.get("text") or "")
                    if txt:
                        prefix_sp = " " if chunks else ""
                        chunks.append(txt)
                        last_word_at = time.monotonic()
                        event_queue.put({"type": "delta", "text": prefix_sp + txt})
                elif cur_ev == "done":
                    if isinstance(data.get("usage"), dict):
                        token_history.record_bridge_turn(data["usage"], turn_id=accepted_turn)
                    event_queue.put({
                        "type": "text_done",
                        "response": " ".join(chunks),
                        "actions": captured_actions,
                    })
                    return
                elif cur_ev == "interrupted":
                    if isinstance(data.get("usage"), dict):
                        token_history.record_bridge_turn(data["usage"], turn_id=accepted_turn)
                    event_queue.put({
                        "type": "text_done",
                        "response": " ".join(chunks),
                        "actions": captured_actions,
                        "interrupted": True,
                    })
                    return
                elif cur_ev == "detached":
                    event_queue.put({
                        "type": "text_done",
                        "response": " ".join(chunks),
                        "actions": captured_actions,
                        "deferred": True,
                    })
                    return
                elif cur_ev == "error":
                    why = str(data.get("why") or "agent_error")
                    event_queue.put({"type": "error", "error": why})
                    return
        except (OSError, http.client.HTTPException) as exc:
            logger.warning("tmux-agent stream failed: %s", exc)
            ev: dict[str, Any] = {"type": "error", "error": "bridge connection failed"}
            if accepted_turn is None:
                ev["not_accepted"] = True
            event_queue.put(ev)
        finally:
            if sse is not None:
                sse.close()
            if accepted_turn:
                with self._lock:
                    self._interrupted_turns.discard(accepted_turn)
                    if session_key and session_key in self._active_turns:
                        turns = self._active_turns[session_key]
                        if accepted_turn in turns:
                            turns.remove(accepted_turn)
                        if not turns:
                            self._active_turns.pop(session_key, None)

    # ── Push long-poll listener ───────────────────────────────────────────────

    def _on_app_sink_ready(self) -> None:
        """Start the push loop once the app registers its proactive broadcaster."""
        if self._push_stop.is_set():
            return
        with self._lock:
            has_handler = self._push_handler is not None
        if has_handler:
            self._ensure_push_thread()

    def _app_push_handler(self, item: dict[str, Any]) -> bool:
        """Forward detached/unprompted bridge items to the app's proactive push broadcaster."""
        text = str(item.get("text") or "").strip()
        err = str(item.get("error") or "").strip()
        sess = str(item.get("session") or "").strip() or None
        turn = str(item.get("turn") or "").strip() or None
        if err and not text:
            logger.warning("tmux-agent detached turn %s ended with error: %s", turn, err)
            if get_proactive_error_sink() is None:
                return False
            seen = deliver_proactive_error(err, session_key=sess, run_id=turn)
            return seen > 0
        if not text:
            return True
        if get_proactive_sink() is None:
            return False
        seen = deliver_proactive_message(text, session_key=sess, run_id=turn)
        return seen > 0

    def set_push_handler(self, handler: Optional[Callable[[dict[str, Any]], bool]]) -> None:
        with self._lock:
            self._push_handler = handler
        if handler is not None:
            self._ensure_push_thread()

    def _ensure_push_thread(self) -> None:
        with self._lock:
            if self._push_thread is not None and self._push_thread.is_alive():
                return
            self._push_stop.clear()
            self._push_thread = threading.Thread(target=self._push_loop, name="tmux-agent-push", daemon=True)
            self._push_thread.start()

    def _push_loop(self) -> None:
        while not self._push_stop.is_set():
            with self._lock:
                handler = self._push_handler
            if handler is None or not self.is_configured():
                self._push_stop.wait(0.5)
                continue
            is_app_handler = handler == self._app_push_handler
            if is_app_handler and get_proactive_sink() is None:
                self._push_stop.wait(0.5)
                continue
            wait_s = max(0.2, min(25.0, self.push_wait_s))
            try:
                code, data = self._request_json("GET", f"/push?wait={wait_s}", timeout=wait_s + 5.0)
            except (OSError, http.client.HTTPException):
                self._push_stop.wait(0.5)
                continue
            if code != 200:
                self._push_stop.wait(0.5)
                continue
            item = data.get("item")
            if not isinstance(item, dict) or not item.get("id"):
                continue
            seq_before = browser_connect_seq() if is_app_handler else 0
            delivered = False
            try:
                delivered = bool(handler(item))
            except Exception as exc:
                logger.warning("tmux-agent push handler raised: %s", exc)
                delivered = False
            try:
                self._request_json("POST", "/push-ack", {"id": item["id"], "delivered": delivered}, timeout=3.0)
            except (OSError, http.client.HTTPException):
                pass
            if not delivered:
                if is_app_handler:
                    # Wait until a browser connects or reports visible — zero polling.
                    wait_for_browser_connect(seq_before, self._push_stop)
                else:
                    self._push_stop.wait(0.25)

    def shutdown(self) -> None:
        self._push_stop.set()
        wake_browser_waiters()
        t = self._push_thread
        if t is not None and t.is_alive():
            t.join(timeout=3.0)
