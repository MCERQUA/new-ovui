"""Token counts reported by the agent bridge.

The bridge reports the four numbers the CLI program itself recorded for the
turn (input, output, cache read, cache write) in the `done` event. A program
that records nothing sends no figure. Counts are read from the recorded sample
session files in tests/fakes/ (made-up text and numbers).
"""
from __future__ import annotations

import importlib.util
import json
import os
import queue
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from test_agent_bridge import (
    BRIDGE_PY,
    DOCKERFILE,
    FAKES_DIR,
    REPO,
    BridgeHarness,
    _http_json,
    _stream_sse,
)

if str(REPO) not in sys.path:
    sys.path.append(str(REPO))

from app import token_history  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux required")

SAMPLE = FAKES_DIR / "sample_claude_session.jsonl"
SAMPLE_TURN2 = FAKES_DIR / "sample_claude_session_turn2.jsonl"
USAGE_CFG = FAKES_DIR / "cli_alpha_usage.json"
BETA_CFG = FAKES_DIR / "cli_beta.json"
BETA_SCRIPT = FAKES_DIR / "fake_cli_beta.py"
EXPECTED1 = {"input": 12, "output": 34, "cache_read": 400, "cache_write": 80}
EXPECTED2 = {"input": 7, "output": 9, "cache_read": 100, "cache_write": 20}
USAGE_FIELDS = ("input", "output", "cache_read", "cache_write")


def _load_token_usage():
    path = REPO / "agent" / "token_usage.py"
    assert path.is_file(), f"missing {path}"
    spec = importlib.util.spec_from_file_location("agent_token_usage_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def _load_cli_cfg(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _session_file(home: Path) -> Path:
    return home / "projects" / "demo" / "session-demo.jsonl"


def _seed_old_line(home: Path) -> None:
    p = _session_file(home)
    p.parent.mkdir(parents=True, exist_ok=True)
    old = {
        "type": "assistant",
        "message": {
            "id": "msg_old_turn_0000",
            "role": "assistant",
            "content": [{"type": "text", "text": "made-up earlier answer"}],
            "usage": {
                "input_tokens": 999,
                "output_tokens": 999,
                "cache_read_input_tokens": 999,
                "cache_creation_input_tokens": 999,
            },
        },
    }
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(old) + "\n")


def _wait_for_trace_line(trace_file: Path, prefix: str, timeout: float = 8.0) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if trace_file.is_file():
            for line in trace_file.read_text(encoding="utf-8").splitlines():
                if line.startswith(prefix):
                    return line
        time.sleep(0.05)
    raise AssertionError(f"trace never showed {prefix!r}")


def _start_usage_harness(tmp_path: Path, seed_old: bool = False) -> tuple[BridgeHarness, Path]:
    home = tmp_path / "claude-home"
    if seed_old:
        _seed_old_line(home)
    h = BridgeHarness(
        tmp_path, "alpha", FAKES_DIR / "fake_cli_alpha.py", USAGE_CFG,
        extra_env={"FAKE_CLAUDE_HOME": str(home)},
    )
    h.start_tmux()
    h.start_bridge()
    h.wait_ready("ready")
    return h, home


def _load_gateway_cls():
    path = REPO / "plugins" / "tmux-agent" / "gateway.py"
    spec = importlib.util.spec_from_file_location("plugins.tmux_agent.gateway_tokens_test", path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod.TmuxAgentGateway


def test_line_limit_and_deploy_copies_modules_beside_bridge():
    bridge_lines = BRIDGE_PY.read_text(encoding="utf-8").splitlines()
    assert len(bridge_lines) < 700, f"bridge.py must be under 700 lines, got {len(bridge_lines)}"
    mods = [REPO / "agent" / "token_usage.py", REPO / "agent" / "bridge_http.py"]
    dockerfile = DOCKERFILE.read_text(encoding="utf-8")
    for mod in mods:
        assert mod.is_file(), f"{mod.name} is missing"
        assert mod.name in dockerfile, f"agent/Dockerfile must copy {mod.name} beside bridge.py"
    for p in [BRIDGE_PY, DOCKERFILE, *mods]:
        low = p.read_text(encoding="utf-8").lower()
        assert "jambot" not in low and "/mnt/" + "system" not in low and "/mnt/" + "clients" not in low


def test_module_reads_sample_session_and_ignores_old_lines(tmp_path: Path, monkeypatch):
    tu = _load_token_usage()
    home = tmp_path / "claude-home"
    state = tmp_path / "state"
    monkeypatch.setenv("FAKE_CLAUDE_HOME", str(home))
    cfg = _load_cli_cfg(USAGE_CFG)

    _seed_old_line(home)
    # First start takes the present file ends as its beginning.
    assert tu.init_state(state, cfg) == state / tu.POSITIONS_FILE

    p = _session_file(home)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(SAMPLE.read_text(encoding="utf-8"))
    rec: dict = {}
    assert tu.done_fields(state, cfg, rec) == {"usage": EXPECTED1}
    # Cached on the turn record, so reading again gives the same four numbers.
    assert rec["usage"] == EXPECTED1
    assert tu.done_fields(state, cfg, rec) == {"usage": EXPECTED1}
    pos = json.loads((state / tu.POSITIONS_FILE).read_text(encoding="utf-8"))
    assert pos["files"][str(p)] == p.stat().st_size


def test_module_records_nothing_when_no_descriptor_or_no_new_lines(tmp_path: Path, monkeypatch):
    tu = _load_token_usage()
    home = tmp_path / "claude-home"
    state = tmp_path / "state"
    monkeypatch.setenv("FAKE_CLAUDE_HOME", str(home))
    cfg = _load_cli_cfg(USAGE_CFG)
    beta_cfg = _load_cli_cfg(BETA_CFG)
    assert tu.done_fields(state, beta_cfg, {}) == {}
    assert tu.init_state(state, beta_cfg) is None
    tu.init_state(state, cfg)
    rec: dict = {}
    assert tu.done_fields(state, cfg, rec) == {}
    assert "usage" not in rec


def test_module_forgets_files_that_no_longer_exist(tmp_path: Path, monkeypatch):
    tu = _load_token_usage()
    home = tmp_path / "claude-home"
    state = tmp_path / "state"
    monkeypatch.setenv("FAKE_CLAUDE_HOME", str(home))
    cfg = _load_cli_cfg(USAGE_CFG)
    tu.init_state(state, cfg)
    keep = _session_file(home)
    keep.parent.mkdir(parents=True, exist_ok=True)
    keep.write_text(SAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    gone = home / "projects" / "demo" / "session-gone.jsonl"
    gone.write_text(SAMPLE_TURN2.read_text(encoding="utf-8"), encoding="utf-8")
    both = {f: EXPECTED1[f] + EXPECTED2[f] for f in USAGE_FIELDS}
    assert tu.done_fields(state, cfg, {}) == {"usage": both}
    pos = json.loads((state / tu.POSITIONS_FILE).read_text(encoding="utf-8"))
    assert str(gone) in pos["files"] and str(keep) in pos["files"]

    gone.unlink()
    assert tu.done_fields(state, cfg, {}) == {}
    pos = json.loads((state / tu.POSITIONS_FILE).read_text(encoding="utf-8"))
    assert str(gone) not in pos["files"]
    assert str(keep) in pos["files"]


def test_module_parses_codex_rollout_token_counts(tmp_path: Path, monkeypatch):
    tu = _load_token_usage()
    home = tmp_path / "codex-home"
    monkeypatch.setenv("CODEX_HOME", str(home))
    cfg = {"usage": {
        "format": "codex-jsonl", "root_env": "CODEX_HOME",
        "root_default": "~/.codex-unset", "sessions_subdir": "sessions",
    }}
    state = tmp_path / "state"
    tu.init_state(state, cfg)
    p = home / "sessions" / "2026" / "12" / "29" / "rollout-madeup.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        {"type": "event_msg", "payload": {"type": "token_count", "info": {
            "total_token_usage": {"input_tokens": 50, "cached_input_tokens": 20, "output_tokens": 5, "total_tokens": 55},
            "last_token_usage": {"input_tokens": 50, "cached_input_tokens": 20, "output_tokens": 5, "total_tokens": 55},
        }}},
        {"type": "event_msg", "payload": {"type": "token_count", "info": {
            "total_token_usage": {"input_tokens": 80, "cached_input_tokens": 30, "output_tokens": 10, "total_tokens": 90},
            "last_token_usage": {"input_tokens": 30, "cached_input_tokens": 10, "output_tokens": 5, "total_tokens": 35},
        }}},
        # A repeated line for the same cumulative total is counted once.
        {"type": "event_msg", "payload": {"type": "token_count", "info": {
            "total_token_usage": {"input_tokens": 80, "cached_input_tokens": 30, "output_tokens": 10, "total_tokens": 90},
            "last_token_usage": {"input_tokens": 30, "cached_input_tokens": 10, "output_tokens": 5, "total_tokens": 35},
        }}},
    ]
    p.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    assert tu.done_fields(state, cfg, {}) == {
        "usage": {"input": 50, "output": 10, "cache_read": 30, "cache_write": 0}
    }


def test_done_reports_four_numbers_from_recorded_session(tmp_path: Path):
    h, home = _start_usage_harness(tmp_path, seed_old=True)
    try:
        events = _stream_sse(h.port, h.token, {"text": f"RECORD:{SAMPLE}:hello with tokens"})
        names = [e[0] for e in events]
        assert names == ["accepted", "say", "done"], names
        assert events[1][1]["text"] == "alpha:hello with tokens"
        usage = events[2][1].get("usage")
        assert isinstance(usage, dict), f"done must carry usage, got {events[2][1]!r}"
        assert set(usage) == set(USAGE_FIELDS)
        assert usage == EXPECTED1
    finally:
        h.cleanup()


def test_program_that_records_nothing_sends_no_figure(tmp_path: Path):
    # Alpha is configured to read session files, but this turn wrote none.
    h, _home = _start_usage_harness(tmp_path)
    try:
        events = _stream_sse(h.port, h.token, {"text": "no session lines written"})
        assert [e[0] for e in events] == ["accepted", "say", "done"]
        assert "usage" not in events[2][1], events[2][1]
    finally:
        h.cleanup()

    # Beta's descriptor has no usage block at all.
    beta_tmp = tmp_path / "beta"
    beta_tmp.mkdir()
    hb = BridgeHarness(beta_tmp, "beta", BETA_SCRIPT, BETA_CFG)
    hb.start_tmux()
    hb.start_bridge()
    try:
        hb.wait_ready("ready")
        events = _stream_sse(hb.port, hb.token, {"text": "hello beta"})
        assert [e[0] for e in events] == ["accepted", "say", "done"]
        assert "usage" not in events[2][1], events[2][1]
    finally:
        hb.cleanup()


def test_aborted_turn_reports_recorded_so_far_once(tmp_path: Path):
    h, home = _start_usage_harness(tmp_path)
    try:
        import threading

        holder: dict[str, str] = {}

        def on_ev(name: str, payload: dict):
            if name == "accepted":
                holder["turn"] = payload["turn"]

        result: dict[str, list] = {}

        def run():
            result["events"] = _stream_sse(
                h.port, h.token, {"text": f"RECORD:{SAMPLE}:SLEEP:5:never finished"}, on_event=on_ev
            )

        t = threading.Thread(target=run)
        t.start()
        tid = None
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline and tid is None:
            if "turn" in holder and _session_file(home).is_file():
                tid = holder["turn"]
                break
            time.sleep(0.05)
        assert tid is not None, "turn was never accepted"
        _wait_for_trace_line(h.trace_file, f"recorded:{tid}")
        code, res = _http_json(h.port, "POST", "/interrupt", h.token, {"turn": tid})
        assert code == 200 and res.get("ok") is True
        t.join(timeout=10.0)
        assert not t.is_alive(), "SSE did not close after interrupt"
        events = result["events"]
        names = [e[0] for e in events]
        assert names == ["accepted", "interrupted"], names
        usage = events[1][1].get("usage")
        assert usage == EXPECTED1, f"interrupted must carry recorded counts, got {events[1][1]!r}"
        assert sum(1 for e in events if isinstance(e[1], dict) and "usage" in e[1]) == 1
        time.sleep(0.4)
        # The turn is over; no second interrupted event or late say arrives.
        code, _ = _http_json(h.port, "GET", "/health", h.token)
        assert code == 200
    finally:
        h.cleanup()


def test_aborted_turn_without_records_sends_no_figure(tmp_path: Path):
    h, _home = _start_usage_harness(tmp_path)
    try:
        import threading

        holder: dict[str, str] = {}

        def on_ev(name: str, payload: dict):
            if name == "accepted":
                holder["turn"] = payload["turn"]

        result: dict[str, list] = {}

        def run():
            result["events"] = _stream_sse(
                h.port, h.token, {"text": "SLEEP:5:nothing written"}, on_event=on_ev
            )

        t = threading.Thread(target=run)
        t.start()
        deadline = time.monotonic() + 8.0
        while "turn" not in holder and time.monotonic() < deadline:
            time.sleep(0.05)
        assert "turn" in holder
        _wait_for_trace_line(h.trace_file, f"start:{holder['turn']}")
        code, res = _http_json(h.port, "POST", "/interrupt", h.token, {"turn": holder["turn"]})
        assert code == 200 and res.get("ok") is True
        t.join(timeout=10.0)
        events = result["events"]
        assert [e[0] for e in events] == ["accepted", "interrupted"]
        assert "usage" not in events[1][1], events[1][1]
    finally:
        h.cleanup()


def test_bridge_restart_does_not_count_the_same_lines_twice(tmp_path: Path):
    h, home = _start_usage_harness(tmp_path)
    try:
        first = _stream_sse(h.port, h.token, {"text": f"RECORD:{SAMPLE}:first turn"})
        assert first[2][0] == "done"
        assert first[2][1].get("usage") == EXPECTED1

        h.stop_bridge()
        h.start_bridge()
        h.wait_ready("ready")

        second = _stream_sse(h.port, h.token, {"text": f"RECORD:{SAMPLE_TURN2}:second turn"})
        assert second[2][0] == "done"
        usage = second[2][1].get("usage")
        assert usage == EXPECTED2, f"old session lines were counted again: {usage!r}"
        assert _session_file(home).is_file()
    finally:
        h.cleanup()


def test_saved_turns_have_no_usage_snap_and_one_small_position_file(tmp_path: Path):
    h, home = _start_usage_harness(tmp_path)
    try:
        first = _stream_sse(h.port, h.token, {"text": f"RECORD:{SAMPLE}:first turn"})
        assert first[2][0] == "done"
        assert first[2][1].get("usage") == EXPECTED1
        turns = sorted((h.state_dir / "turns").glob("t-*.json"))
        assert turns
        for p in turns:
            rec = json.loads(p.read_text(encoding="utf-8"))
            assert "usage_snap" not in rec, f"saved turn still carries usage_snap: {rec!r}"
        pos = h.state_dir / "usage-positions.json"
        assert pos.is_file(), "bridge state must hold one usage position file"
        data = json.loads(pos.read_text(encoding="utf-8"))
        assert str(_session_file(home)) in data["files"]
        assert pos.stat().st_size < 1000
    finally:
        h.cleanup()


def test_line_written_after_done_is_counted_once_in_next_turn_across_restart(tmp_path: Path):
    h, home = _start_usage_harness(tmp_path)
    try:
        first = _stream_sse(h.port, h.token, {"text": f"RECORD:{SAMPLE}:first turn"})
        assert first[2][0] == "done"
        assert first[2][1].get("usage") == EXPECTED1

        # The closing response is written only after the program said done.
        with _session_file(home).open("a", encoding="utf-8") as fh:
            fh.write(SAMPLE_TURN2.read_text(encoding="utf-8"))
        h.stop_bridge()
        h.start_bridge()
        h.wait_ready("ready")

        second = _stream_sse(h.port, h.token, {"text": "plain second turn"})
        assert second[2][0] == "done"
        assert second[2][1].get("usage") == EXPECTED2, f"late line was not counted in next turn: {second!r}"

        # A restart after reading that line must not count it again.
        h.stop_bridge()
        h.start_bridge()
        h.wait_ready("ready")
        third = _stream_sse(h.port, h.token, {"text": "plain third turn"})
        assert third[2][0] == "done"
        assert "usage" not in third[2][1], f"late line was counted twice: {third!r}"
    finally:
        h.cleanup()


def test_one_talk_turn_through_the_gateway_changes_the_days_row(tmp_path: Path, monkeypatch):
    runtime = tmp_path / "runtime"
    monkeypatch.setenv("JAMFLOW_RUNTIME_DIR", str(runtime))
    h, _home = _start_usage_harness(tmp_path)
    try:
        before = token_history.summary("core:agent", runtime_dir=runtime)
        assert before["today"] is None, "no turn yet: today must be unmeasured"

        cls = _load_gateway_cls()
        gw = cls(bridge_url=f"http://127.0.0.1:{h.port}", token_file=str(h.token_file))
        q: queue.Queue = queue.Queue()
        gw.stream_to_queue(q, f"RECORD:{SAMPLE}:talked through the gateway", "sess-talk", speaker="person")
        events = []
        while True:
            try:
                events.append(q.get_nowait())
            except queue.Empty:
                break
        assert events and events[-1].get("type") == "text_done", events

        after = token_history.summary("core:agent", runtime_dir=runtime, now=datetime.now(timezone.utc))
        assert after["measured"] is True
        assert after["today"] is not None
        for f in USAGE_FIELDS:
            assert after["today"][f] == EXPECTED1[f], after["today"]
    finally:
        h.cleanup()
