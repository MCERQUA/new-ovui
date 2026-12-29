"""Tests for the helper context (host 2026-12-29-006).

Every helper gets a small context with the workspace folder, one way to ask the
owner's agent program a question and one way to put a notice in front of the owner.
The bridge address and password stay inside the board: str(), repr() and a JSON
dump of the context must contain neither of them.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

PLUGIN_DIR = ROOT / "plugins" / "jamflow"

PW_CTX = "-".join(["test", "bridge", "password", "42"])
PW_OK = "-".join(["bridge", "pass", "xyz"])
PW_NONE = "-".join(["secret", "pass", "abc"])
PW_401 = "-".join(["secret", "pass", "xyz"])
PW_DOWN = "-".join(["secret", "pass", "down"])
PW_HANG = "-".join(["secret", "pass", "hang"])


def _load_board_module():
    spec = importlib.util.spec_from_file_location("test_jf_ctx_board", str(PLUGIN_DIR / "board.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _board(tmp_path: Path, **kwargs):
    mod = _load_board_module()
    rt = tmp_path / "rt"
    canvas = rt / "canvas-pages"
    canvas.mkdir(parents=True, exist_ok=True)
    plugins = tmp_path / "plugins"
    plugins.mkdir(parents=True, exist_ok=True)
    board = mod.JamFlowBoard(runtime_dir=rt, plugins_dir=plugins, canvas_dir=canvas, **kwargs)
    return mod, board


class _BridgeServer:
    """Tiny stdlib stand-in for the agent bridge's /turn SSE endpoint."""

    def __init__(self, mode: str = "ok"):
        self.mode = mode
        self.requests: list[dict] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n)
                outer.requests.append({
                    "path": self.path,
                    "auth": self.headers.get("Authorization"),
                    "accept": self.headers.get("Accept"),
                    "raw": raw,
                })
                if outer.mode == "401":
                    body = b'{"error":"unauthorized"}'
                    self.send_response(401)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if outer.mode == "hang":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.wfile.write(b'event: accepted\ndata: {"turn": 1}\n\n')
                    self.wfile.flush()
                    time.sleep(1.5)
                    try:
                        self.wfile.write(b'event: done\ndata: {"turn": 1}\n\n')
                        self.wfile.flush()
                    except OSError:
                        pass
                    return
                if outer.mode == "no_done":
                    body = (
                        b'event: accepted\ndata: {"turn": 7}\n\n'
                        b'event: say\ndata: {"turn": 7, "text": "Half an answer."}\n\n'
                    )
                elif outer.mode == "empty":
                    body = (
                        b'event: accepted\ndata: {"turn": 7}\n\n'
                        b'event: done\ndata: {"turn": 7}\n\n'
                    )
                else:
                    body = (
                        b'event: accepted\ndata: {"turn": 7}\n\n'
                        b'event: say\ndata: {"turn": 7, "text": "Nothing is due."}\n\n'
                        b": keepalive\n\n"
                        b'event: done\ndata: {"turn": 7}\n\n'
                    )
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
                self.wfile.flush()

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2.0)


def test_context_offers_workspace_ask_notify_and_hides_bridge_address_and_password(tmp_path: Path):
    mod, board = _board(tmp_path, bridge_url="http://127.0.0.1:18999", bridge_token=PW_CTX)
    ctx = board._helper_context("reminders")
    assert ctx["workspace_dir"] == board.workspace_dir
    assert ctx.workspace_folder == board.workspace_dir
    assert ctx["runtime_dir"] == board.runtime_dir
    assert callable(ctx["ask"])
    assert callable(ctx["notify"])
    assert callable(ctx["log"])

    dump = json.dumps(ctx, default=str)
    for text in (str(ctx), repr(ctx), dump):
        assert PW_CTX not in text
        assert "http://127.0.0.1:18999" not in text
        assert "18999" not in text
    assert "bridge_url" not in ctx
    assert "bridge_token" not in ctx


def test_ask_sends_one_question_and_returns_the_answer(tmp_path: Path):
    bridge = _BridgeServer("ok")
    try:
        _, board = _board(tmp_path, bridge_url=bridge.url, bridge_token=PW_OK)
        ctx = board._helper_context("reminders")
        answer = ctx.ask("What is due today?", 5)
    finally:
        bridge.close()
    assert answer == "Nothing is due."
    assert len(bridge.requests) == 1
    req = bridge.requests[0]
    assert req["path"] == "/turn"
    assert req["auth"] == "Bearer " + PW_OK
    assert req["accept"] == "text/event-stream"
    payload = json.loads(req["raw"].decode("utf-8"))
    assert payload["text"] == "What is due today?"
    assert payload["speaker"] == "helper:reminders"


def test_ask_says_not_connected_without_an_address_and_keeps_secrets_out_of_the_error(
    tmp_path: Path, monkeypatch
):
    monkeypatch.delenv("AGENT_BRIDGE_URL", raising=False)
    _, board = _board(tmp_path, bridge_url="", bridge_token=PW_NONE)
    ctx = board._helper_context("reminders")
    with pytest.raises(RuntimeError) as ei:
        ctx.ask("hello", 1)
    message = str(ei.value)
    assert "not connected" in message
    assert PW_NONE not in message
    assert "127.0.0.1" not in message


def test_ask_says_not_connected_when_rejected_or_unreachable(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("AGENT_BRIDGE_URL", raising=False)
    bridge = _BridgeServer("401")
    try:
        _, board = _board(tmp_path, bridge_url=bridge.url, bridge_token=PW_401)
        ctx = board._helper_context("reminders")
        with pytest.raises(RuntimeError) as ei:
            ctx.ask("hello", 2)
        message = str(ei.value)
        assert "not connected" in message
        assert PW_401 not in message
        assert bridge.url not in message
    finally:
        bridge.close()

    _, board2 = _board(tmp_path / "down", bridge_url="http://127.0.0.1:1", bridge_token=PW_DOWN)
    ctx2 = board2._helper_context("reminders")
    with pytest.raises(RuntimeError) as ei2:
        ctx2.ask("hello", 2)
    message2 = str(ei2.value)
    assert "not connected" in message2
    assert PW_DOWN not in message2
    assert "127.0.0.1" not in message2


def test_ask_stops_waiting_at_limit_seconds(tmp_path: Path):
    bridge = _BridgeServer("hang")
    try:
        _, board = _board(tmp_path, bridge_url=bridge.url, bridge_token=PW_HANG)
        ctx = board._helper_context("reminders")
        started = time.monotonic()
        with pytest.raises(RuntimeError) as ei:
            ctx.ask("hello", 0.3)
        elapsed = time.monotonic() - started
    finally:
        bridge.close()
    assert "not connected" in str(ei.value)
    assert elapsed < 1.2


def test_notify_puts_one_line_in_the_notice_list_and_is_capped_per_helper_per_day(
    tmp_path: Path, monkeypatch
):
    mod, board = _board(tmp_path)
    cap = mod.NOTIFY_PER_DAY
    assert cap == 3
    ctx = board._helper_context("notices-test")
    assert ctx.notify("first\nsecond") is True
    with pytest.raises(ValueError):
        ctx.notify("   \n ")
    notices = board.snapshot()["notices"]
    assert len(notices) == 1
    assert notices[0]["helper"] == "notices-test"
    assert notices[0]["helper_name"] == "notices-test"
    assert notices[0]["text"] == "first second"
    assert str(notices[0]["ts"]).endswith("Z")

    for i in range(cap - 1):
        assert ctx.notify(f"more {i}") is True
    assert len(board.recent_notices()) == cap
    assert len(board.status_only()["notices"]) == cap
    assert ctx.notify("over the daily limit") is False
    assert len(board.recent_notices()) == cap

    other = board._helper_context("other-helper")
    assert other.notify("from another helper") is True

    monkeypatch.setattr(mod, "_utc_now", lambda: "2099-01-02T00:00:00Z")
    assert ctx.notify("next day") is True


def test_notify_limit_comes_from_helper_limits_notices_per_day(tmp_path: Path):
    mod, board = _board(tmp_path)
    helpers = {h["id"]: h for h in board._all_helpers()}
    assert helpers["reminders"]["limits"].get("notices_per_day") == 50
    assert helpers["check-mail"]["limits"].get("notices_per_day") is None

    pdir = board.plugins_dir
    plug = pdir / "limited"
    plug.mkdir(parents=True, exist_ok=True)
    (plug / "plugin.json").write_text(json.dumps({
        "id": "limited",
        "helpers": [{
            "id": "limited-helper",
            "name": "Limited Helper",
            "limits": {"notices_per_day": 2},
        }],
    }), encoding="utf-8")
    ctx = board._helper_context("limited-helper")
    assert ctx.notify("one") is True
    assert ctx.notify("two") is True
    assert ctx.notify("three") is False
    notices = board.recent_notices()
    assert [n["text"] for n in notices] == ["one", "two"]
    assert notices[0]["helper_name"] == "Limited Helper"


def test_ask_raises_when_the_stream_ends_without_done(tmp_path: Path):
    bridge = _BridgeServer("no_done")
    try:
        _, board = _board(tmp_path, bridge_url=bridge.url, bridge_token=PW_OK)
        ctx = board._helper_context("reminders")
        with pytest.raises(RuntimeError) as ei:
            ctx.ask("hello", 2)
    finally:
        bridge.close()
    assert str(ei.value) == "not connected: the answer broke off"


def test_ask_raises_on_an_empty_answer_after_done(tmp_path: Path):
    bridge = _BridgeServer("empty")
    try:
        _, board = _board(tmp_path, bridge_url=bridge.url, bridge_token=PW_OK)
        ctx = board._helper_context("reminders")
        with pytest.raises(RuntimeError) as ei:
            ctx.ask("hello", 2)
    finally:
        bridge.close()
    message = str(ei.value)
    assert "not connected" in message
    assert "empty" in message
