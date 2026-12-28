"""End-to-end tests for late/unprompted words reaching the browser's /ws/push stream.

Exercises the real `agent/bridge.py` + real `tmux` + real `plugins/tmux-agent/gateway.py`
(auto-wired via `app/talk/proactive_push.py` — no manual `set_push_handler()`) + real
`server.py` `push_proactive_message` and `_serve_push_socket` (lifted via AST like
`tests/test_push_socket.py`).
"""
from __future__ import annotations

import importlib.util
import json
import queue
import shutil
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))
if str(ROOT / "tests") not in sys.path:
    sys.path.append(str(ROOT / "tests"))

from app.talk import proactive_push  # noqa: E402
from test_agent_bridge import BridgeHarness, _http_json  # noqa: E402
from test_push_socket import FakeBrowserSocket, _load as _load_server_push  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux required")


def _load_tmux_gateway_cls():
    gw_file = ROOT / 'plugins' / 'tmux-agent' / 'gateway.py'
    spec = importlib.util.spec_from_file_location("plugins.tmux_agent_late.gateway", gw_file)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod.TmuxAgentGateway


def _drain(q: queue.Queue) -> list[dict]:
    out = []
    while True:
        try:
            out.append(q.get_nowait())
        except queue.Empty:
            return out


def _open_visible_browser(server_ns: dict) -> tuple[FakeBrowserSocket, threading.Thread]:
    ws = FakeBrowserSocket()
    th = threading.Thread(
        target=server_ns["_serve_push_socket"],
        args=(ws,),
        kwargs={"keepalive_s": 2.0, "user_id": "owner-1"},
        daemon=True,
    )
    th.start()
    # Wait for push_ready, then report tab visible just as the browser does.
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        with ws._sent_cv:
            if any(f.get("type") == "push_ready" for f in ws.sent):
                break
            ws._sent_cv.wait(timeout=0.1)
    ws._in.put(json.dumps({"type": "visibility", "visible": True, "playing": False}))
    time.sleep(0.05)
    return ws, th


def _wait_for_proactive(ws: FakeBrowserSocket, text_substr: str, timeout: float = 15.0) -> dict | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with ws._sent_cv:
            for frame in ws.sent:
                if frame.get("type") == "proactive_message" and text_substr in str(frame.get("text") or ""):
                    return frame
            ws._sent_cv.wait(timeout=0.2)
    return None


def _make_delayed_cli(tmp_path: Path, delay_s: float, first_text: str, late_text: str) -> tuple[Path, Path]:
    cli = tmp_path / "delayed_cli.py"
    cli.write_text(
        f"import os, re, subprocess, sys, time\n"
        f"SAY = os.environ['AGENT_SAY_BIN']\n"
        f"RX = re.compile(r'TURN\\s+(t-[0-9a-f]{{12}})\\s+FILE\\s+(\\S+)')\n"
        f"print('late> ', end='', flush=True)\n"
        f"for raw in sys.stdin:\n"
        f"    m = RX.search(raw)\n"
        f"    if not m:\n"
        f"        continue\n"
        f"    tid = m.group(1)\n"
        f"    print('WORKING...', flush=True)\n"
        f"    if {first_text!r}:\n"
        f"        subprocess.run([sys.executable, SAY, tid, {first_text!r}], check=False)\n"
        f"    time.sleep({float(delay_s)})\n"
        f"    subprocess.run([sys.executable, SAY, tid, {late_text!r}], check=False)\n"
        f"    subprocess.run([sys.executable, SAY, tid, '--done'], check=False)\n"
        f"    print('late> ', end='', flush=True)\n",
        encoding="utf-8",
    )
    cfg = tmp_path / "delayed.json"
    cfg.write_text(
        json.dumps({"name": "delayed", "ready": [r"(?m)^late>\s*$"], "busy": [r"WORKING\.\.\."], "submit": "Enter"}),
        encoding="utf-8",
    )
    return cli, cfg


@pytest.fixture(autouse=True)
def _reset_proactive_sink():
    prev = proactive_push.get_proactive_sink()
    proactive_push.register_proactive_sink(None)
    try:
        yield
    finally:
        proactive_push.register_proactive_sink(prev)


def test_server_py_registers_proactive_sink():
    src = (ROOT / 'app' / 'main.py').read_text(encoding="utf-8")
    assert "from app.talk.proactive_push import register_proactive_sink" in src
    assert "register_proactive_sink(push_proactive_message)" in src


def test_late_words_after_30s_silence_reach_browser_stream(tmp_path: Path):
    """Host 056 test: 30s of silence after the first word -> detaches at default 20s, rest arrives in browser /ws/push."""
    server_ns = _load_server_push(tmp_path / ".proactive-push.jsonl")
    proactive_push.register_proactive_sink(server_ns["push_proactive_message"])
    ws, ws_th = _open_visible_browser(server_ns)

    cli, cfg = _make_delayed_cli(tmp_path, delay_s=30.0, first_text="first word", late_text="late answer after thirty seconds")
    h = BridgeHarness(tmp_path, "late30", cli, cfg)
    h.start_tmux()
    h.start_bridge(idle_close_s=60.0)
    cls = _load_tmux_gateway_cls()
    # Auto-wired on load (NO manual set_push_handler); default word_idle_budget_s=20s detaches mid-30s silence.
    gw = cls(bridge_url=f"http://127.0.0.1:{h.port}", token_file=str(h.token_file), push_wait_s=2.0)
    try:
        h.wait_ready("ready", timeout=5.0)
        q: queue.Queue = queue.Queue()
        t0 = time.monotonic()
        gw.stream_to_queue(q, "take your time", "sess-30s", speaker="mike")
        detach_elapsed = time.monotonic() - t0

        events = _drain(q)
        assert any(e["type"] == "delta" and e["text"] == "first word" for e in events), events
        done_ev = next(e for e in events if e["type"] == "text_done")
        assert done_ev["response"] == "first word"
        assert done_ev["deferred"] is True
        assert 18.0 <= detach_elapsed <= 25.0, f"expected ~20s word-idle detach, got {detach_elapsed:.1f}s"

        frame = _wait_for_proactive(ws, "late answer after thirty seconds", timeout=20.0)
        assert frame is not None, f"late words never reached browser stream; saw {ws.sent}"
        assert frame["text"] == "late answer after thirty seconds"
        assert frame["audio"] == "QVVESU8="
        assert frame["sessionKey"] == "sess-30s"

        # Bridge push queue must be drained (acked delivered=true).
        time.sleep(0.2)
        code, rem = _http_json(h.port, "GET", "/push?wait=0.2", h.token)
        assert code == 200 and rem["item"] is None
    finally:
        gw.shutdown()
        ws._in.put(None)
        ws_th.join(timeout=2.0)
        h.cleanup()


def test_app_restart_picks_up_waiting_push_and_delivers_to_browser(tmp_path: Path):
    """After an app restart, newly loaded tmux-agent takes up waiting bridge pushes without a new turn."""
    cli, cfg = _make_delayed_cli(tmp_path, delay_s=0.6, first_text="", late_text="waiting across app restart")
    h = BridgeHarness(tmp_path, "restart", cli, cfg)
    h.start_tmux()
    h.start_bridge(idle_close_s=10.0)
    cls = _load_tmux_gateway_cls()

    # Phase 1: Turn detaches while app shuts down before answer arrives.
    gw1 = cls(
        bridge_url=f"http://127.0.0.1:{h.port}",
        token_file=str(h.token_file),
        turn_budget_s=0.25,
        auto_push=False,
    )
    try:
        h.wait_ready("ready", timeout=5.0)
        q: queue.Queue = queue.Queue()
        gw1.stream_to_queue(q, "run while app restarts", "sess-restart")
        done_ev = next(e for e in _drain(q) if e["type"] == "text_done")
        assert done_ev["deferred"] is True
        gw1.shutdown()

        # Wait until CLI finishes and pushes into the bridge's durable pending queue while app is "down".
        time.sleep(0.9)
        assert list((h.state_dir / "push" / "pending").glob("*.json")), "expected pending push on bridge"

        # Phase 2: App restarts — server registers push sink, plugin loads fresh, browser connects.
        server_ns = _load_server_push(tmp_path / ".proactive-push-restart.jsonl")
        ws, ws_th = _open_visible_browser(server_ns)
        proactive_push.register_proactive_sink(server_ns["push_proactive_message"])
        gw2 = cls(bridge_url=f"http://127.0.0.1:{h.port}", token_file=str(h.token_file), push_wait_s=1.0)
        try:
            frame = _wait_for_proactive(ws, "waiting across app restart", timeout=8.0)
            assert frame is not None, f"waiting push lost across app restart; saw {ws.sent}"
            assert frame["sessionKey"] == "sess-restart"
        finally:
            gw2.shutdown()
            ws._in.put(None)
            ws_th.join(timeout=2.0)
    finally:
        h.cleanup()


def test_plugin_loaded_before_sink_and_requeues_until_browser_connects(tmp_path: Path):
    """Plugin loaded before server registers sink wakes on registration and requeues until a browser is visible."""
    cli, cfg = _make_delayed_cli(tmp_path, delay_s=0.4, first_text="early", late_text="arrives when browser opens")
    h = BridgeHarness(tmp_path, "order", cli, cfg)
    h.start_tmux()
    h.start_bridge(idle_close_s=10.0)
    cls = _load_tmux_gateway_cls()

    # Load plugin BEFORE server.py registers push_proactive_message.
    gw = cls(
        bridge_url=f"http://127.0.0.1:{h.port}",
        token_file=str(h.token_file),
        word_idle_budget_s=0.2,
        push_wait_s=0.5,
    )
    server_ns = _load_server_push(tmp_path / ".proactive-push-order.jsonl")
    ws = None
    ws_th = None
    try:
        h.wait_ready("ready", timeout=5.0)
        proactive_push.register_proactive_sink(server_ns["push_proactive_message"])

        # Detach while ZERO browsers are connected -> push must be requeued (delivered=False), not dropped!
        q: queue.Queue = queue.Queue()
        gw.stream_to_queue(q, "go", "sess-late-browser")
        assert next(e for e in _drain(q) if e["type"] == "text_done")["deferred"] is True

        # Wait past CLI's 0.4s sleep so bridge attempts delivery with 0 browsers -> must requeue.
        time.sleep(0.7)

        # Now open the browser tab -> requeued late words must arrive!
        ws, ws_th = _open_visible_browser(server_ns)
        frame = _wait_for_proactive(ws, "arrives when browser opens", timeout=8.0)
        assert frame is not None, f"requeued late words never reached browser after it opened; saw {ws.sent}"
        assert frame["sessionKey"] == "sess-late-browser"
    finally:
        gw.shutdown()
        if ws is not None:
            ws._in.put(None)
        if ws_th is not None:
            ws_th.join(timeout=2.0)
        h.cleanup()
