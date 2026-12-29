"""Integration tests for plugins/tmux-agent/ against the real bridge.py + real tmux + fake CLI."""
from __future__ import annotations

import ast
import importlib.util
import json
import queue
import re
import shutil
import sys
import threading
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PLUGIN_DIR = REPO / "plugins" / "tmux-agent"
PLUGIN_JSON = PLUGIN_DIR / "plugin.json"
GATEWAY_PY = PLUGIN_DIR / "gateway.py"
FAKES_DIR = REPO / "tests" / "fakes"

if str(REPO) not in sys.path:
    sys.path.append(str(REPO))
if str(REPO / "tests") not in sys.path:
    sys.path.append(str(REPO / "tests"))

from app.talk.gateways.base import GatewayBase  # noqa: E402
from test_agent_bridge import BridgeHarness  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux required")


def _load_plugin_cls():
    spec = importlib.util.spec_from_file_location("plugins.tmux_agent.gateway_test", str(GATEWAY_PY))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod.TmuxAgentGateway


def _drain(q: queue.Queue) -> list[dict]:
    items = []
    while True:
        try:
            items.append(q.get_nowait())
        except queue.Empty:
            return items


@pytest.fixture
def live_bridge(tmp_path: Path):
    h = BridgeHarness(tmp_path, "alpha", FAKES_DIR / "fake_cli_alpha.py", FAKES_DIR / "cli_alpha.json")
    h.start_tmux()
    h.start_bridge(push_reclaim_s=0.5)
    h.wait_ready("ready")
    try:
        yield h
    finally:
        h.cleanup()


def test_plugin_manifest_isolation_and_subclass():
    manifest = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
    assert manifest["id"] == "tmux-agent"
    assert manifest["provides"] == "gateway"
    assert manifest["gateway_class"] == "TmuxAgentGateway"

    cls = _load_plugin_cls()
    assert issubclass(cls, GatewayBase)
    assert cls.gateway_id == "tmux-agent"

    # Must import nothing from any other gateway (only services.gateways.base allowed).
    tree = ast.parse(GATEWAY_PY.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and "gateways" in node.module:
            assert node.module == "app.talk.gateways.base", f"forbidden gateway import: {node.module}"
        elif isinstance(node, ast.Import):
            for alias in node.names:
                assert "openclaw" not in alias.name, f"forbidden gateway import: {alias.name}"

    src_low = GATEWAY_PY.read_text(encoding="utf-8").lower()
    for banned in ("openclaw", "jambot", "/mnt/" + "system", "/mnt/" + "clients"):
        assert banned not in src_low


def test_plugin_health_and_agent_info_read_from_bridge(live_bridge: BridgeHarness):
    cls = _load_plugin_cls()
    gw = cls(bridge_url=f"http://127.0.0.1:{live_bridge.port}", token_file=str(live_bridge.token_file))
    assert gw.is_configured() is True
    ok, ms = gw.check_health()
    assert ok is True and isinstance(ms, float) and ms >= 0.0
    info = gw.get_agent_info()
    assert info["cli"] == "fake-alpha"
    assert info["session"] == live_bridge.session
    assert info["state"] == "ready"

    live_bridge.kill_cli()
    ok2, _ = gw.check_health()
    assert ok2 is False
    assert gw.get_agent_info()["state"] == "down"


def test_plugin_normal_turn_against_real_bridge(live_bridge: BridgeHarness):
    cls = _load_plugin_cls()
    gw = cls(bridge_url=f"http://127.0.0.1:{live_bridge.port}", token_file=str(live_bridge.token_file))
    q: queue.Queue = queue.Queue()
    gw.stream_to_queue(q, "hello from plugin", "sess-1", speaker="mike")
    events = _drain(q)
    types = [e["type"] for e in events]
    assert types == ["handshake", "delta", "text_done"]
    assert events[1]["text"] == "alpha:hello from plugin"
    assert events[2]["response"] == "alpha:hello from plugin"
    assert not events[2].get("deferred")


def test_plugin_detach_on_budget_then_push_with_retry_on_false(live_bridge: BridgeHarness):
    cls = _load_plugin_cls()
    received: list[dict] = []
    attempts = {"n": 0}
    got_delivered = threading.Event()

    def on_push(item: dict) -> bool:
        attempts["n"] += 1
        if attempts["n"] == 1:
            return False  # first attempt undelivered -> bridge must re-offer
        received.append(item)
        got_delivered.set()
        return True

    gw = cls(
        bridge_url=f"http://127.0.0.1:{live_bridge.port}",
        token_file=str(live_bridge.token_file),
        turn_budget_s=0.35,
        push_wait_s=1.0,
        push_handler=on_push,
    )
    try:
        q: queue.Queue = queue.Queue()
        gw.stream_to_queue(q, "SLEEP:0.8:arrives by push", "sess-detach")
        events = _drain(q)
        assert any(e["type"] == "handshake" for e in events)
        assert not any(e["type"] == "delta" for e in events), f"nothing should be spoken on detach: {events}"
        done_ev = next(e for e in events if e["type"] == "text_done")
        assert done_ev["response"] == ""
        assert done_ev["deferred"] is True

        assert got_delivered.wait(timeout=6.0), "push was not delivered after detach"
        assert attempts["n"] >= 2
        assert received[0]["text"] == "alpha:arrives by push"
    finally:
        gw.shutdown()


def test_plugin_interrupt_drops_late_words(live_bridge: BridgeHarness):
    cls = _load_plugin_cls()
    pushed: list[dict] = []
    gw = cls(
        bridge_url=f"http://127.0.0.1:{live_bridge.port}",
        token_file=str(live_bridge.token_file),
        push_wait_s=0.5,
        push_handler=lambda item: (pushed.append(item), True)[1],
    )
    try:
        q: queue.Queue = queue.Queue()
        th = threading.Thread(target=gw.stream_to_queue, args=(q, "SLEEP:0.6:should be dropped", "sess-int"))
        th.start()
        # Wait until handshake confirms active turn, then interrupt via plugin API.
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            if gw.interrupt("sess-int"):
                break
            time.sleep(0.05)
        th.join(timeout=5.0)
        events = _drain(q)
        assert not any(e["type"] == "delta" for e in events), f"late words leaked: {events}"
        done_ev = next((e for e in events if e["type"] == "text_done"), None)
        assert done_ev is not None, f"expected interrupted text_done: {events}"
        assert done_ev.get("interrupted") is True, f"expected interrupted=True: {done_ev}"
        assert not done_ev.get("deferred"), f"interrupted turn must not set deferred=True: {done_ev}"
        time.sleep(0.8)
        assert pushed == [], f"interrupted turn leaked into push: {pushed}"
    finally:
        gw.shutdown()


def test_plugin_cli_killed_mid_turn_emits_error_and_speaks_nothing(live_bridge: BridgeHarness):
    cls = _load_plugin_cls()
    gw = cls(bridge_url=f"http://127.0.0.1:{live_bridge.port}", token_file=str(live_bridge.token_file))
    q: queue.Queue = queue.Queue()
    threading.Timer(0.25, live_bridge.kill_cli).start()
    gw.stream_to_queue(q, "SLEEP:5.0:never completes", "sess-kill")
    events = _drain(q)
    assert not any(e["type"] == "delta" for e in events), f"canned/spoken text on crash: {events}"
    err_ev = next((e for e in events if e["type"] == "error"), None)
    assert err_ev is not None and err_ev["error"] == "agent_down"


def test_plugin_wrong_token_emits_not_accepted_error(live_bridge: BridgeHarness):
    cls = _load_plugin_cls()
    gw = cls(bridge_url=f"http://127.0.0.1:{live_bridge.port}", token="wrong-token-value")
    q: queue.Queue = queue.Queue()
    gw.stream_to_queue(q, "hi", "sess-auth")
    events = _drain(q)
    assert len(events) == 1
    assert events[0]["type"] == "error"
    assert events[0].get("not_accepted") is True
    assert "401" in events[0]["error"]


def test_plugin_raw_socket_split_sse_event_1s_apart():
    """Review 048#2: raw-socket reader preserves partial SSE event split across a 1.0s gap."""
    import socket

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    port = int(srv.getsockname()[1])
    srv.listen(5)
    srv.settimeout(10.0)

    def read_request(conn):
        conn.settimeout(10.0)
        req = b""
        while b"\r\n\r\n" not in req:
            chunk = conn.recv(4096)
            if not chunk:
                return req
            req += chunk
        # Take the body too: closing with unread bytes resets the connection, and the reader then sees an error.
        head, _, body = req.partition(b"\r\n\r\n")
        size = re.search(rb"content-length: *(\d+)", head, re.I)
        while size and len(body) < int(size[1]):
            chunk = conn.recv(4096)
            if not chunk:
                break
            body += chunk
        return req

    def serve_one():
        # A push thread left over from an earlier test may call this port first when the number is used again.
        # It gets nothing; the answer goes to the turn.
        try:
            while True:
                conn, _ = srv.accept()
                with conn:
                    if not read_request(conn).startswith(b"POST /turn "):
                        continue
                    conn.sendall(
                        b"HTTP/1.1 200 OK\r\n"
                        b"Content-Type: text/event-stream; charset=utf-8\r\n"
                        b"Connection: close\r\n\r\n"
                        b'event: accepted\ndata: {"turn": "t-111111111111"}\n\n'
                        b'event: say\ndata: {"turn": "t-111111111111", "text": "hel'
                    )
                    time.sleep(1.0)
                    conn.sendall(
                        b'lo split world"}\n\n'
                        b'event: done\ndata: {"turn": "t-111111111111"}\n\n'
                    )
                    return
        finally:
            srv.close()

    stray = socket.create_connection(("127.0.0.1", port), timeout=5.0)
    stray.sendall(b"GET /push HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")

    th = threading.Thread(target=serve_one, daemon=True)
    th.start()

    cls = _load_plugin_cls()
    gw = cls(bridge_url=f"http://127.0.0.1:{port}", token="tok", turn_budget_s=5.0, word_idle_budget_s=5.0)
    q: queue.Queue = queue.Queue()
    gw.stream_to_queue(q, "hi", "sess-split")
    th.join(timeout=4.0)
    stray.close()
    events = _drain(q)
    assert [e["type"] for e in events] == ["handshake", "delta", "text_done"]
    assert events[1]["text"] == "hello split world"
    assert events[2]["response"] == "hello split world"


def test_plugin_detaches_after_word_idle_budget_and_pushes_rest(tmp_path: Path):
    """Review 048#1: after first word, silence past word_idle_budget_s detaches and remaining words arrive via push."""
    two_stage = tmp_path / "two_stage_cli.py"
    two_stage.write_text(
        "import os, re, subprocess, sys, time\n"
        "SAY = os.environ['AGENT_SAY_BIN']\n"
        "RX = re.compile(r'TURN\\s+(t-[0-9a-f]{12})\\s+FILE\\s+(\\S+)')\n"
        "print('two> ', end='', flush=True)\n"
        "for raw in sys.stdin:\n"
        "    m = RX.search(raw)\n"
        "    if not m:\n"
        "        continue\n"
        "    tid = m.group(1)\n"
        "    print('WORKING...', flush=True)\n"
        "    subprocess.run([sys.executable, SAY, tid, 'first half'], check=False)\n"
        "    time.sleep(1.0)\n"
        "    subprocess.run([sys.executable, SAY, tid, 'second half'], check=False)\n"
        "    subprocess.run([sys.executable, SAY, tid, '--done'], check=False)\n"
        "    print('two> ', end='', flush=True)\n",
        encoding="utf-8",
    )
    cfg_path = tmp_path / "two.json"
    cfg_path.write_text(
        json.dumps({"name": "two-stage", "ready": [r"(?m)^two>\s*$"], "busy": [r"WORKING\.\.\."], "submit": "Enter"}),
        encoding="utf-8",
    )
    h = BridgeHarness(tmp_path, "two", two_stage, cfg_path)
    h.start_tmux()
    h.start_bridge(idle_close_s=10.0)
    pushed: list[dict] = []
    got_push = threading.Event()
    cls = _load_plugin_cls()
    gw = cls(
        bridge_url=f"http://127.0.0.1:{h.port}",
        token_file=str(h.token_file),
        turn_budget_s=5.0,
        word_idle_budget_s=0.45,
        push_wait_s=1.0,
        push_handler=lambda item: (pushed.append(item), got_push.set(), True)[2],
    )
    try:
        h.wait_ready("ready", timeout=5.0)
        q: queue.Queue = queue.Queue()
        gw.stream_to_queue(q, "start", "sess-word-idle")
        events = _drain(q)
        assert any(e["type"] == "delta" and e["text"] == "first half" for e in events), events
        done_ev = next(e for e in events if e["type"] == "text_done")
        assert done_ev["response"] == "first half"
        assert done_ev["deferred"] is True
        assert got_push.wait(timeout=5.0), "second half did not arrive via push after word-idle detach"
        assert pushed[0]["text"] == "second half"
    finally:
        gw.shutdown()
        h.cleanup()


def test_plugin_interrupt_same_session_stops_active_not_queued(live_bridge: BridgeHarness):
    """Review 048#4: two turns on one session_key -> interrupt(session_key) stops the active first turn, not the queued second."""
    cls = _load_plugin_cls()
    gw = cls(bridge_url=f"http://127.0.0.1:{live_bridge.port}", token_file=str(live_bridge.token_file))
    q1: queue.Queue = queue.Queue()
    q2: queue.Queue = queue.Queue()
    th1 = threading.Thread(target=gw.stream_to_queue, args=(q1, "SLEEP:1.2:first turn", "shared-sess"))
    th2 = threading.Thread(target=gw.stream_to_queue, args=(q2, "second survives", "shared-sess"))
    th1.start()
    # Wait until first turn is registered in _active_turns['shared-sess']
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        with gw._lock:
            if len(gw._active_turns.get("shared-sess", [])) >= 1:
                break
        time.sleep(0.03)
    th2.start()
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        with gw._lock:
            if len(gw._active_turns.get("shared-sess", [])) >= 2:
                break
        time.sleep(0.03)

    assert gw.interrupt("shared-sess") is True
    th1.join(timeout=6.0)
    th2.join(timeout=8.0)

    ev1 = _drain(q1)
    ev2 = _drain(q2)
    done1 = next(e for e in ev1 if e["type"] == "text_done")
    assert done1.get("interrupted") is True and not done1.get("deferred")
    assert not any(e["type"] == "delta" for e in ev1)

    assert [e["type"] for e in ev2] == ["handshake", "delta", "text_done"]
    assert ev2[2]["response"] == "alpha:second survives"


def test_plugin_get_agent_info_hides_raw_exception():
    """Review 048#5: unreachable bridge returns state='down' with no raw exception text leaked to callers."""
    import socket

    # Pick a closed loopback port
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    closed_port = int(s.getsockname()[1])
    s.close()

    cls = _load_plugin_cls()
    gw = cls(bridge_url=f"http://127.0.0.1:{closed_port}", token="tok")
    info = gw.get_agent_info(timeout=0.5)
    assert info == {"cli": "", "session": "", "model": "", "state": "down"}
    assert "error" not in info


def test_plugin_done_usage_writes_no_token_history_row(tmp_path: Path, monkeypatch):
    import http.server

    monkeypatch.setenv("JAMFLOW_RUNTIME_DIR", str(tmp_path / "rt"))

    class SSEHandler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, fmt, *args):
            return

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n:
                self.rfile.read(n)
            events = [
                ("accepted", {"turn": "t-gateway-made-up-1"}),
                ("say", {"turn": "t-gateway-made-up-1", "text": "hello from gateway"}),
                ("done", {"turn": "t-gateway-made-up-1", "usage": {
                    "input": 10, "output": 2, "cache_read": 0, "cache_write": 0,
                }}),
            ]
            body = b"".join(
                f"event: {ev}\ndata: {json.dumps(data)}\n\n".encode("utf-8")
                for ev, data in events
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SSEHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        cls = _load_plugin_cls()
        gw = cls(bridge_url=f"http://127.0.0.1:{srv.server_address[1]}", token="made-up-token", auto_push=False)
        q: queue.Queue = queue.Queue()
        gw.stream_to_queue(q, "hello", "sess-made-up-1", speaker="owner", turn_budget_s=5.0, word_idle_budget_s=5.0)
        events = _drain(q)
        assert any(e.get("type") == "text_done" and e.get("response") == "hello from gateway" for e in events)
        assert not (tmp_path / "rt" / "jamflow" / "token-history.json").exists()
    finally:
        srv.shutdown()
        srv.server_close()
