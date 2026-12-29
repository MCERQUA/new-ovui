"""Token history: per-agent, per-UTC-day token counts measured by the programs themselves.

Numbers only: no conversation text, no paths, no session ids in the stored rows.
Agents without counts say "not measured", never a zero nobody counted.
"""
from __future__ import annotations

import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

from test_jamflow_tabs_and_builder import _make_app, _make_board

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from app import token_history

DAY1 = datetime(2026, 12, 28, 23, 59, 59, tzinfo=timezone.utc)
DAY2 = datetime(2026, 12, 29, 0, 0, 1, tzinfo=timezone.utc)
U1 = {"input": 10, "output": 20, "cache_read": 30, "cache_write": 40}
U2 = {"input": 1, "output": 2, "cache_read": 3, "cache_write": 4}
FIELDS = ("input", "output", "cache_read", "cache_write")


class _StubBridge:
    """Tiny HTTP stand-in for the agent bridge: /health, /usage and scripted SSE /turn replies."""

    def __init__(self, responses=None, health=None, usage=None):
        self.responses = list(responses or [])
        self.health = health or {"state": "ready", "cli": "demo-cli", "model": "demo-model"}
        self.usage = usage
        self.bodies: list[dict] = []
        self.calls = 0
        self.usage_requests: list[str | None] = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, fmt, *args):
                return

            def do_GET(self):
                path = self.path.split("?")[0]
                if path == "/health":
                    raw = json.dumps(outer.health).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                elif path == "/usage" and outer.usage is not None:
                    outer.usage_requests.append(self.headers.get("Authorization"))
                    raw = json.dumps(outer.usage).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n) if n else b"{}"
                outer.bodies.append(json.loads(raw.decode("utf-8") or "{}"))
                idx = outer.calls
                outer.calls += 1
                events = outer.responses[idx] if idx < len(outer.responses) else []
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.end_headers()
                for ev, payload in events:
                    self.wfile.write(f"event: {ev}\ndata: {json.dumps(payload)}\n\n".encode("utf-8"))
                    self.wfile.flush()

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()


def _sum4(u: dict) -> int:
    return sum(int(u[k]) for k in FIELDS)


def _make_plugin_dir(tmp_path: Path, plugin_id: str = "quiet", name: str = "Quiet Agent") -> Path:
    pdir = tmp_path / "plugins"
    d = pdir / plugin_id
    d.mkdir(parents=True, exist_ok=True)
    (d / "plugin.json").write_text(json.dumps({
        "id": plugin_id,
        "name": name,
        "capabilities": ["gateway"],
        "description": "test gateway plugin",
    }), encoding="utf-8")
    return pdir


def test_two_answers_on_one_day_add_up_and_store_has_only_counts(tmp_path: Path):
    rt = tmp_path / "rt"
    first = dict(U1, text="made-up chatter that must not be stored", session="session-id-xyz")
    assert token_history.record("core:agent", first, turn_id="t-111111111111", runtime_dir=rt, now=DAY2) is True
    assert token_history.record("core:agent", U2, turn_id="t-222222222222", runtime_dir=rt, now=DAY2) is True

    s = token_history.summary("core:agent", runtime_dir=rt, now=DAY2)
    assert s["measured"] is True
    today = s["today"]
    assert today["day"] == "2026-12-29"
    assert (today["input"], today["output"], today["cache_read"], today["cache_write"]) == (11, 22, 33, 44)
    assert today["total"] == 110
    hist = s["history"]
    assert len(hist) == 7
    assert hist[-1]["day"] == "2026-12-29" and hist[-1]["total"] == 110
    assert all(h["total"] is None and h["input"] is None for h in hist[:-1])

    rows_path = rt / "jamflow" / "token-history.json"
    data = json.loads(rows_path.read_text(encoding="utf-8"))
    assert data["version"] == 2
    assert len(data["rows"]) == 1
    row = data["rows"][0]
    assert set(row) == {"agent", "day", "input", "output", "cache_read", "cache_write"}
    assert row == {"agent": "core:agent", "day": "2026-12-29", "input": 11, "output": 22, "cache_read": 33, "cache_write": 44}
    raw = rows_path.read_text(encoding="utf-8")
    for banned in ("t-111111111111", "t-222222222222", "made-up chatter", "session-id-xyz", "projects/", ".jsonl"):
        assert banned not in raw, f"stored rows must not hold {banned!r}"
    assert not (rt / "jamflow" / "token-history-turns.json").exists()


def test_restart_keeps_rows_and_the_same_turn_is_counted_once(tmp_path: Path):
    rt = tmp_path / "rt"
    assert token_history.record("core:agent", U1, turn_id="t-333333333333", runtime_dir=rt, now=DAY2) is True
    # Delivered again after a restart: no second count.
    assert token_history.record("core:agent", U1, turn_id="t-333333333333", runtime_dir=rt, now=DAY2) is False
    assert token_history.record("core:agent", U2, turn_id="t-333333333333", runtime_dir=rt, now=DAY2) is False

    script = (
        "import json, sys\n"
        "from datetime import datetime\n"
        "from app import token_history\n"
        "rt, iso = sys.argv[1], sys.argv[2]\n"
        "now = datetime.fromisoformat(iso.replace('Z', '+00:00'))\n"
        "print(json.dumps(token_history.summary('core:agent', runtime_dir=rt, now=now)))\n"
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT)
    done = subprocess.run(
        [sys.executable, "-c", script, str(rt), "2026-12-29T12:00:00Z"],
        cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=60,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    s = json.loads(done.stdout)
    assert s["measured"] is True
    assert s["today"]["total"] == _sum4(U1)
    assert (s["today"]["input"], s["today"]["output"], s["today"]["cache_read"], s["today"]["cache_write"]) == (
        U1["input"], U1["output"], U1["cache_read"], U1["cache_write"]
    )


def test_day_change_puts_new_counts_in_a_new_row(tmp_path: Path):
    rt = tmp_path / "rt"
    assert token_history.record("core:agent", U1, turn_id="t-aaaaaaaaaaaa", runtime_dir=rt, now=DAY1) is True
    assert token_history.record("core:agent", U2, turn_id="t-bbbbbbbbbbbb", runtime_dir=rt, now=DAY2) is True

    s2 = token_history.summary("core:agent", runtime_dir=rt, now=DAY2)
    assert s2["today"]["day"] == "2026-12-29" and s2["today"]["total"] == _sum4(U2)
    assert s2["history"][-1]["day"] == "2026-12-29" and s2["history"][-1]["total"] == _sum4(U2)
    assert s2["history"][-2]["day"] == "2026-12-28" and s2["history"][-2]["total"] == _sum4(U1)
    assert all(h["total"] is None for h in s2["history"][:-2])

    s1 = token_history.summary("core:agent", runtime_dir=rt, now=DAY1)
    assert s1["today"]["day"] == "2026-12-28" and s1["today"]["total"] == _sum4(U1)
    assert s1["history"][-1]["day"] == "2026-12-28" and s1["history"][-1]["total"] == _sum4(U1)
    assert all(h["day"] <= "2026-12-28" for h in s1["history"])

    rows = json.loads((rt / "jamflow" / "token-history.json").read_text(encoding="utf-8"))["rows"]
    assert [(r["day"], r["input"]) for r in rows] == [("2026-12-28", U1["input"]), ("2026-12-29", U2["input"])]


def test_agent_without_counts_is_not_measured_never_zero(tmp_path: Path):
    rt = tmp_path / "rt"
    s = token_history.summary("core:agent", runtime_dir=rt, now=DAY2)
    assert s["measured"] is False
    assert s["today"] is None
    assert len(s["history"]) == 7
    assert all(h["total"] is None and h["input"] is None and h["output"] is None for h in s["history"])
    assert not (rt / "jamflow" / "token-history.json").exists(), "asking must not invent a row or a zero"

    # Another agent having counts does not make this one measured.
    assert token_history.record("plugin:other", U1, turn_id="t-cccccccccccc", runtime_dir=rt, now=DAY2) is True
    s2 = token_history.summary("core:agent", runtime_dir=rt, now=DAY2)
    assert s2["measured"] is False and s2["today"] is None
    assert all(h["total"] is None for h in s2["history"])


@pytest.mark.parametrize("bad", [
    None,
    {},
    {"input": 1, "output": 2, "cache_read": 3},
    {"input": -1, "output": 2, "cache_read": 3, "cache_write": 4},
    {"input": True, "output": 2, "cache_read": 3, "cache_write": 4},
    {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0},
    {"input": 1.5, "output": 2, "cache_read": 3, "cache_write": 4},
    {"input": "1", "output": 2, "cache_read": 3, "cache_write": 4},
])
def test_bad_or_empty_usage_is_ignored(tmp_path: Path, bad):
    rt = tmp_path / "rt"
    assert token_history.record("core:agent", bad, turn_id="t-dddddddddddd", runtime_dir=rt, now=DAY2) is False
    s = token_history.summary("core:agent", runtime_dir=rt, now=DAY2)
    assert s["measured"] is False and s["today"] is None


def test_failed_write_then_retry_counts_turn_once_and_uses_one_file(tmp_path: Path):
    usage = {"input": 10, "output": 2, "cache_read": 0, "cache_write": 0}
    orig = token_history._atomic_write
    calls: list[str] = []

    def fault(path, data):
        calls.append(path.name)
        if path.name == "token-history.json":
            raise OSError("simulated")
        orig(path, data)

    with patch.object(token_history, "_atomic_write", fault):
        try:
            failed = token_history.record("core:agent", usage, turn_id="t1", runtime_dir=tmp_path)
        except OSError:
            failed = False
    assert failed is False
    assert calls == ["token-history.json"], "only one file write contains row and already-counted"
    assert not (tmp_path / "jamflow" / "token-history.json").exists()
    s_failed = token_history.summary("core:agent", runtime_dir=tmp_path)
    assert s_failed["measured"] is False
    assert s_failed["today"] is None

    calls.clear()
    with patch.object(token_history, "_atomic_write", side_effect=lambda p, d: (calls.append(p.name), orig(p, d))):
        retry = token_history.record("core:agent", usage, turn_id="t1", runtime_dir=tmp_path)
    assert retry is True
    assert calls == ["token-history.json"]
    s = token_history.summary("core:agent", runtime_dir=tmp_path)
    assert s["measured"] is True
    assert s["today"]["total"] == 12
    assert not (tmp_path / "jamflow" / "token-history-turns.json").exists()


def test_same_turn_after_40_days_is_still_counted_once_when_90_days_shown(tmp_path: Path):
    rt = tmp_path / "rt"
    assert token_history.record("core:agent", U1, turn_id="t-keep44444444", runtime_dir=rt, now=DAY2) is True
    later = DAY2 + timedelta(days=40)
    assert token_history.record("core:agent", U2, turn_id="t-keep55555555", runtime_dir=rt, now=later) is True
    # Same old turn delivered again after 40 days: identities are kept at least as long as shown days.
    assert token_history.record("core:agent", U1, turn_id="t-keep44444444", runtime_dir=rt, now=later) is False
    s = token_history.summary("core:agent", runtime_dir=rt, days=90, now=later)
    assert s["today"]["total"] == _sum4(U2)


def test_asking_summary_twice_changes_nothing(tmp_path: Path):
    rt = tmp_path / "rt"
    assert token_history.record("core:agent", U1, turn_id="t-read66666666", runtime_dir=rt, now=DAY2) is True
    p = rt / "jamflow" / "token-history.json"
    before = p.read_bytes()
    a = token_history.summary("core:agent", runtime_dir=rt, now=DAY2)
    b = token_history.summary("core:agent", runtime_dir=rt, now=DAY2)
    assert a == b
    assert p.read_bytes() == before


def test_helper_ask_done_usage_writes_no_row_and_works_without_usage(tmp_path: Path):
    turn = "t-abc123abc123"
    sse_with = [
        ("accepted", {"turn": turn}),
        ("say", {"turn": turn, "text": "hello from helper"}),
        ("done", {"turn": turn, "usage": U1}),
    ]
    sse_plain = [
        ("accepted", {"turn": "t-def456def456"}),
        ("say", {"turn": "t-def456def456", "text": "plain answer"}),
        ("done", {"turn": "t-def456def456"}),
    ]
    sse_dup = [
        ("accepted", {"turn": turn}),
        ("say", {"turn": turn, "text": "again"}),
        ("done", {"turn": turn, "usage": U2}),
    ]
    stub = _StubBridge([sse_with, sse_plain, sse_dup]).start()
    try:
        _, board = _make_board(tmp_path, bridge_url=stub.url, bridge_token="made-up-token")
        assert board._helper_ask("demo-helper", "first question") == "hello from helper"
        s = token_history.summary("core:agent", runtime_dir=board.runtime_dir)
        assert s["measured"] is False and s["today"] is None
        assert not (tmp_path / "rt" / "jamflow" / "token-history.json").exists()

        # Old bridge: done has no usage. Still works, and no figure is invented.
        assert board._helper_ask("demo-helper", "second question") == "plain answer"
        s2 = token_history.summary("core:agent", runtime_dir=board.runtime_dir)
        assert s2["measured"] is False and s2["today"] is None

        # Same turn id delivered again: still works and writes no row.
        assert board._helper_ask("demo-helper", "third question") == "again"
        s3 = token_history.summary("core:agent", runtime_dir=board.runtime_dir)
        assert s3["measured"] is False and s3["today"] is None
    finally:
        stub.stop()


def test_agents_view_serves_token_history_with_unmeasured_agent(tmp_path: Path):
    pdir = _make_plugin_dir(tmp_path)
    stub = _StubBridge().start()
    try:
        _, board = _make_board(tmp_path, bridge_url=stub.url, bridge_token="made-up-token")
        now = datetime.now(timezone.utc)
        assert token_history.record("core:agent", U1, turn_id="t-eeeeeeeeeeee", runtime_dir=board.runtime_dir, now=now) is True

        ag = board.get_agents()
        assert [it["id"] for it in ag["items"]] == ["core:agent", "plugin:quiet"]
        th = ag["token_history"]
        assert th["days"] == 7
        rows = {a["agent"]: a for a in th["agents"]}
        assert rows["core:agent"]["name"] == "demo-cli"
        assert rows["core:agent"]["measured"] is True
        assert rows["core:agent"]["today"]["total"] == _sum4(U1)
        assert rows["core:agent"]["history"][-1]["day"] == now.strftime("%Y-%m-%d")
        assert rows["core:agent"]["history"][-1]["total"] == _sum4(U1)
        quiet = rows["plugin:quiet"]
        assert quiet["name"] == "Quiet Agent"
        assert quiet["measured"] is False
        assert quiet["today"] is None
        assert all(h["total"] is None for h in quiet["history"])
    finally:
        stub.stop()

    # Fresh install with the bridge but no measured turns: not measured, never zero.
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    pdir2 = _make_plugin_dir(fresh)
    stub2 = _StubBridge().start()
    try:
        _, board2 = _make_board(fresh, bridge_url=stub2.url, bridge_token="made-up-token", plugins_dir=pdir2)
        ag2 = board2.get_agents()
        rows2 = {a["agent"]: a for a in ag2["token_history"]["agents"]}
        assert rows2["core:agent"]["measured"] is False
        assert rows2["core:agent"]["today"] is None
        assert all(h["total"] is None for h in rows2["core:agent"]["history"])
    finally:
        stub2.stop()


def test_agents_view_bridge_figure_alone_wins_for_same_day_over_stored_row(tmp_path: Path):
    now = datetime.now(timezone.utc)
    today_day = now.strftime("%Y-%m-%d")
    bridge_u = {"input": 5, "output": 6, "cache_read": 7, "cache_write": 8, "total": 26}
    yesterday = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    bridge_usage = {
        "days": 7,
        "totals": {
            today_day: dict(bridge_u),
            yesterday: {"input": 1, "output": 1, "cache_read": 0, "cache_write": 0, "total": 2},
        },
    }
    pdir = _make_plugin_dir(tmp_path)
    stub = _StubBridge(usage=bridge_usage).start()
    try:
        _, board = _make_board(tmp_path, bridge_url=stub.url, bridge_token="made-up-token", plugins_dir=pdir)
        local_u = {"input": 10, "output": 20, "cache_read": 30, "cache_write": 40}
        assert token_history.record("core:agent", local_u, turn_id="t-merge1111111", runtime_dir=board.runtime_dir, now=now) is True

        ag = board.get_agents()
        assert stub.usage_requests, "the app must ask the bridge for its day totals"
        assert stub.usage_requests[0] == "Bearer made-up-token"
        rows = {a["agent"]: a for a in ag["token_history"]["agents"]}
        core = rows["core:agent"]
        assert core["measured"] is True
        assert core["today"]["day"] == today_day
        assert core["today"]["total"] == bridge_u["total"]
        assert (core["today"]["input"], core["today"]["output"], core["today"]["cache_read"], core["today"]["cache_write"]) == (
            bridge_u["input"], bridge_u["output"], bridge_u["cache_read"], bridge_u["cache_write"]
        )
        hist = {h["day"]: h for h in core["history"]}
        assert hist[today_day]["total"] == bridge_u["total"]
        assert hist[yesterday]["total"] == 2
        # A bridge-only plugin agent with no local rows still shows its bridge totals.
        quiet = rows["plugin:quiet"]
        assert quiet["measured"] is False and quiet["today"] is None
    finally:
        stub.stop()


def test_agents_view_bridge_totals_only_without_local_rows(tmp_path: Path):
    now = datetime.now(timezone.utc)
    today_day = now.strftime("%Y-%m-%d")
    bridge_usage = {"days": 7, "totals": {today_day: {"input": 4, "output": 5, "cache_read": 0, "cache_write": 0, "total": 9}}}
    pdir = _make_plugin_dir(tmp_path)
    stub = _StubBridge(usage=bridge_usage).start()
    try:
        _, board = _make_board(tmp_path, bridge_url=stub.url, bridge_token="made-up-token", plugins_dir=pdir)
        ag = board.get_agents()
        rows = {a["agent"]: a for a in ag["token_history"]["agents"]}
        core = rows["core:agent"]
        assert core["measured"] is True
        assert core["today"]["total"] == 9
        assert core["history"][-1]["day"] == today_day and core["history"][-1]["total"] == 9
        # Unmeasured earlier days stay None, never zero.
        assert all(h["total"] is None for h in core["history"][:-1])
    finally:
        stub.stop()


def test_served_page_draws_token_bars_from_served_numbers(tmp_path: Path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    pdir = _make_plugin_dir(tmp_path)
    stub = _StubBridge().start()
    try:
        _, board = _make_board(tmp_path, bridge_url=stub.url, bridge_token="made-up-token", plugins_dir=pdir)
        now = datetime.now(timezone.utc)
        today_u = {"input": 100, "output": 50, "cache_read": 100, "cache_write": 50}   # total 300
        yesterday_u = {"input": 40, "output": 10, "cache_read": 40, "cache_write": 10}  # total 100
        assert token_history.record("core:agent", today_u, turn_id="t-ffffffffffff", runtime_dir=board.runtime_dir, now=now) is True
        assert token_history.record("core:agent", yesterday_u, turn_id="t-999999999999", runtime_dir=board.runtime_dir,
                                    now=now - timedelta(days=1)) is True

        client = _make_app(board).test_client()
        resp = client.get("/plugins/jamflow/api/agents")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["token_history"]["days"] == 7
        rows = {a["agent"]: a for a in data["token_history"]["agents"]}
        assert rows["core:agent"]["today"]["total"] == 300
        assert rows["core:agent"]["history"][-1]["total"] == 300
        assert rows["core:agent"]["history"][-2]["total"] == 100
        assert rows["plugin:quiet"]["measured"] is False and rows["plugin:quiet"]["today"] is None

        tabs = client.get("/plugins/jamflow/ui/tabs.js")
        assert tabs.status_code == 200
        served_json = tmp_path / "served-agents.json"
        served_json.write_text(json.dumps(data), encoding="utf-8")
        done = subprocess.run(
            [node, str(ROOT / "tests" / "js" / "jamflow-token-history.test.js"), str(served_json)],
            input=tabs.get_data(as_text=True),
            capture_output=True, text=True, timeout=60,
        )
        assert done.returncode == 0, done.stdout + done.stderr
    finally:
        stub.stop()
