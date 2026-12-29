"""Token counts owned by the agent bridge, read from the CLI session files.

The bridge keeps its own position in the session files and its own UTC-day
totals. Turns never carry usage numbers. Stored state holds hashes and counts
only: no paths, no session ids, no text, and no zero for an unmeasured day.
"""
from __future__ import annotations

import http.client
import json
import queue
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parent.parent
for entry in (str(ROOT / "agent"), str(ROOT)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import token_usage as tu  # noqa: E402
import bridge as bridge_mod  # noqa: E402
import bridge_http  # noqa: E402
from app import token_history  # noqa: E402

DAY_1 = "2026-12-28"
DAY_2 = "2026-12-29"
TS_DAY_1 = "2026-12-28T12:00:00Z"
TS_DAY_2 = "2026-12-29T12:00:00Z"
FIELDS = ("input", "output", "cache_read", "cache_write")


def _codex_line(ts: str | None, input_tokens: int, output_tokens: int,
                cached: int = 0, *, last: bool = True, total: bool = True) -> str:
    """One made-up Codex token_count record. last/total may both carry a cumulative total."""
    usage = {
        "input_tokens": input_tokens,
        "cached_input_tokens": cached,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
    }
    info: dict = {}
    if last:
        info["last_token_usage"] = dict(usage)
    if total:
        info["total_token_usage"] = dict(usage)
    obj: dict = {"type": "event_msg", "payload": {"type": "token_count", "info": info}}
    if ts is not None:
        obj["timestamp"] = ts
    return json.dumps(obj) + "\n"


def _claude_line(ts: str | None, message_id: str, input_tokens: int, output_tokens: int,
                 content: str = "made-up chatter that must not be stored") -> str:
    obj: dict = {
        "type": "assistant",
        "sessionId": "session-id-made-up-0001",
        "message": {
            "id": message_id,
            "role": "assistant",
            "content": [{"type": "text", "text": content}],
            "usage": {
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cache_read_input_tokens": 0,
                "cache_creation_input_tokens": 0,
            },
        },
    }
    if ts is not None:
        obj["timestamp"] = ts
    return json.dumps(obj) + "\n"


def _setup(tmp_path: Path, fmt: str = "codex-jsonl"):
    base = tmp_path / "pr23"
    root = base / "sessions"
    root.mkdir(parents=True)
    state = base / "state"
    cfg = {"usage": {"format": fmt, "root_default": str(root)}}
    tu.init_state(state, cfg)
    return base, root, state, cfg


def _added(state: Path, cfg: dict) -> int:
    got = tu.usage_for(state, cfg, {}) or {}
    return sum(int(v) for v in got.values())


def _day_totals(state: Path, cfg: dict) -> dict:
    return tu.totals_by_day(state, cfg)


def _summary(state: Path, cfg: dict, days: int = 7, now: datetime | None = None) -> dict:
    return tu.summary(state, cfg, days=days, now=now)


def test_two_sessions_same_totals_count_twice_and_state_has_no_path(tmp_path: Path):
    base, root, state, cfg = _setup(tmp_path)
    line = _codex_line(TS_DAY_2, 10, 2)
    for name in ("session-A", "session-B"):
        (root / (name + ".jsonl")).write_text(line, encoding="utf-8")

    added = tu.usage_for(state, cfg, {}) or {}
    assert sum(added.values()) == 24
    totals = _day_totals(state, cfg)
    assert totals == {DAY_2: {"input": 20, "output": 4, "cache_read": 0, "cache_write": 0}}

    raw = tu.positions_path(state).read_text(encoding="utf-8")
    for banned in (str(root), "session-A", "session-B", ".jsonl", str(base)):
        assert banned not in raw, f"state must not store path or session id: {banned!r}"
    assert sorted(p.name for p in state.iterdir()) == ["usage-positions.json"]


def test_claude_state_has_no_session_id_message_id_path_or_text(tmp_path: Path):
    base, root, state, cfg = _setup(tmp_path, fmt="claude-jsonl")
    p = root / "session-id-made-up-0001.jsonl"
    p.write_text(
        _claude_line("2026-12-29T01:02:03Z", "msg-made-up-0001", 7, 3)
        + _claude_line("2026-12-29T01:02:04Z", "msg-made-up-0002", 5, 1),
        encoding="utf-8",
    )
    added = tu.usage_for(state, cfg, {}) or {}
    assert sum(added.values()) == 16
    assert _day_totals(state, cfg) == {DAY_2: {"input": 12, "output": 4, "cache_read": 0, "cache_write": 0}}
    raw = tu.positions_path(state).read_text(encoding="utf-8")
    for banned in (
        str(root), "session-id-made-up-0001", "msg-made-up-0001", "msg-made-up-0002",
        "made-up chatter", ".jsonl",
    ):
        assert banned not in raw


def test_continued_claude_session_copying_messages_counts_them_once(tmp_path: Path):
    _base, root, state, cfg = _setup(tmp_path, "claude-jsonl")
    first = _claude_line(TS_DAY_2, "msg-made-up-1", 10, 2)
    (root / "first.jsonl").write_text(first, encoding="utf-8")
    assert sum(tu.usage_for(state, cfg, {}).values()) == 12
    (root / "second.jsonl").write_text(
        first + _claude_line(TS_DAY_2, "msg-made-up-2", 5, 1), encoding="utf-8")
    assert sum(tu.usage_for(state, cfg, {}).values()) == 6
    assert sum(tu.totals_by_day(state, cfg)[DAY_2].values()) == 18


def test_same_cumulative_replay_after_restart_adds_zero(tmp_path: Path):
    base, root, state, cfg = _setup(tmp_path)
    path = root / "session-A.jsonl"
    line = _codex_line(TS_DAY_2, 10, 2)
    path.write_text(line, encoding="utf-8")
    assert _added(state, cfg) == 12

    with path.open("a", encoding="utf-8") as f:
        f.write(line)
    tu.init_state(state, cfg)
    assert _added(state, cfg) == 0
    assert _day_totals(state, cfg) == {DAY_2: {"input": 10, "output": 2, "cache_read": 0, "cache_write": 0}}


def test_restart_between_two_reads_uses_cumulative_last_total(tmp_path: Path):
    base, root, state, cfg = _setup(tmp_path)
    path = root / "session-A.jsonl"
    path.write_text(_codex_line(TS_DAY_2, 10, 2), encoding="utf-8")
    assert _added(state, cfg) == 12

    # The CLI records cumulative totals; last_token_usage repeats that same total.
    with path.open("a", encoding="utf-8") as f:
        f.write(_codex_line(TS_DAY_2, 20, 4))
    tu.init_state(state, cfg)
    assert _added(state, cfg) == 12
    assert _day_totals(state, cfg) == {DAY_2: {"input": 20, "output": 4, "cache_read": 0, "cache_write": 0}}


def test_same_line_across_midnight_utc_lands_on_its_own_day(tmp_path: Path):
    base, root, state, cfg = _setup(tmp_path)
    path = root / "session-A.jsonl"
    path.write_text(
        _codex_line("2026-12-28T23:59:59Z", 10, 2)
        + _codex_line("2026-12-29T00:00:01Z", 15, 3),
        encoding="utf-8",
    )
    assert _added(state, cfg) == 18
    assert _day_totals(state, cfg) == {
        DAY_1: {"input": 10, "output": 2, "cache_read": 0, "cache_write": 0},
        DAY_2: {"input": 5, "output": 1, "cache_read": 0, "cache_write": 0},
    }


def test_record_without_time_is_not_measured_never_today(tmp_path: Path):
    base, root, state, cfg = _setup(tmp_path)
    path = root / "session-A.jsonl"
    path.write_text(_codex_line(None, 10, 2), encoding="utf-8")
    assert _added(state, cfg) == 0
    assert _day_totals(state, cfg) == {}
    now = datetime(2026, 12, 29, 12, 0, 0, tzinfo=timezone.utc)
    s = _summary(state, cfg, now=now)
    assert s["measured"] is False
    assert s["today"] is None
    assert s["days"] == 7
    assert all(h["total"] is None and h["input"] is None for h in s["history"])


def test_file_replaced_by_shorter_one_keeps_counted_once_and_new_source_starts_at_zero(tmp_path: Path):
    base, root, state, cfg = _setup(tmp_path)
    path = root / "session-A.jsonl"
    line_a = _codex_line(TS_DAY_1, 10, 2)
    line_b = _codex_line(TS_DAY_2, 20, 4)
    path.write_text(line_a + line_b, encoding="utf-8")
    assert _added(state, cfg) == 24
    assert _day_totals(state, cfg) == {
        DAY_1: {"input": 10, "output": 2, "cache_read": 0, "cache_write": 0},
        DAY_2: {"input": 10, "output": 2, "cache_read": 0, "cache_write": 0},
    }

    # Replaced by a shorter file holding the already-counted first record.
    path.write_text(line_a, encoding="utf-8")
    assert _added(state, cfg) == 0
    assert _day_totals(state, cfg) == {
        DAY_1: {"input": 10, "output": 2, "cache_read": 0, "cache_write": 0},
        DAY_2: {"input": 10, "output": 2, "cache_read": 0, "cache_write": 0},
    }

    # A new record in the replacement starts from its own zero.
    path.write_text(_codex_line(TS_DAY_2, 7, 1), encoding="utf-8")
    assert _added(state, cfg) == 8
    assert _day_totals(state, cfg) == {
        DAY_1: {"input": 10, "output": 2, "cache_read": 0, "cache_write": 0},
        DAY_2: {"input": 17, "output": 3, "cache_read": 0, "cache_write": 0},
    }


def test_file_replaced_by_same_size_different_content_is_a_new_source(tmp_path: Path):
    base, root, state, cfg = _setup(tmp_path)
    path = root / "session-A.jsonl"
    path.write_text(_codex_line(TS_DAY_2, 10, 2), encoding="utf-8")
    size = path.stat().st_size
    assert _added(state, cfg) == 12
    path.write_text(_codex_line(TS_DAY_2, 20, 4), encoding="utf-8")
    assert path.stat().st_size == size
    assert _added(state, cfg) == 24
    assert _day_totals(state, cfg) == {DAY_2: {"input": 30, "output": 6, "cache_read": 0, "cache_write": 0}}


def _fake_bridge(state: Path, cfg: dict):
    b = object.__new__(bridge_mod.AgentBridge)
    b._lock = threading.RLock()
    b._work_cond = threading.Condition(b._lock)
    b._save_turn = lambda rec: None
    b._save_queue = lambda: None
    b.state_dir = state
    b.cli_cfg = cfg
    b._turns = {}
    b._streams = {}
    b._queue = []
    b._active_turn_id = None
    b._active_got_activity = False
    b.token = "made-up-bridge-token"
    b.tmux = None
    return b


def test_late_last_line_with_no_next_turn_is_counted(tmp_path: Path):
    base, root, state, cfg = _setup(tmp_path)
    path = root / "session-A.jsonl"
    path.write_text(_codex_line(TS_DAY_2, 10, 2), encoding="utf-8")
    b = _fake_bridge(state, cfg)
    tid = "t-123456789abc"
    b._active_turn_id = tid
    b._turns = {tid: {"status": "active"}}

    assert b.handle_say(tid, "", True, False)["status"] == "ok"
    assert "usage" not in b._turns[tid]
    with path.open("a", encoding="utf-8") as f:
        f.write(_codex_line(TS_DAY_2, 14, 3))
    # No next turn is made; the appended line is still counted on the right day.
    totals = _day_totals(state, cfg)
    assert totals == {DAY_2: {"input": 14, "output": 3, "cache_read": 0, "cache_write": 0}}


def test_detached_turn_done_has_no_usage_and_no_stream(tmp_path: Path):
    base, root, state, cfg = _setup(tmp_path)
    path = root / "session-A.jsonl"
    path.write_text(_codex_line(TS_DAY_2, 10, 2), encoding="utf-8")
    assert _added(state, cfg) == 12
    b = _fake_bridge(state, cfg)
    tid = "t-123456789abc"
    b._active_turn_id = tid
    b._turns = {tid: {"status": "active", "detached": True}}
    b._streams = {}
    before = tu.positions_path(state).read_bytes()
    with path.open("a", encoding="utf-8") as f:
        f.write(_codex_line(TS_DAY_2, 14, 3))

    res = b.handle_say(tid, "", True, False)
    assert res["status"] == "ok"
    assert b._turns[tid].get("usage") is None
    assert len(b._streams) == 0
    # Finishing with nobody listening does not consume the late line.
    assert tu.positions_path(state).read_bytes() == before
    assert _day_totals(state, cfg) == {DAY_2: {"input": 14, "output": 3, "cache_read": 0, "cache_write": 0}}


def test_queued_interrupt_stream_has_no_usage_and_active_line_is_still_counted(tmp_path: Path):
    base, root, state, cfg = _setup(tmp_path)
    path = root / "session-A.jsonl"
    path.write_text(_codex_line(TS_DAY_2, 10, 2), encoding="utf-8")
    b = _fake_bridge(state, cfg)
    tid, q = "t-123456789abc", "t-123456789abd"
    b._queue = [q]
    b._turns = {tid: {"status": "active"}, q: {"status": "queued"}}
    qu: queue.Queue = queue.Queue()
    b._streams = {q: qu}
    with path.open("a", encoding="utf-8") as f:
        f.write(_codex_line(TS_DAY_2, 15, 3))

    b.interrupt(q)
    ev, payload = qu.get_nowait()
    assert ev == "interrupted"
    assert payload == {"turn": q}
    assert "usage" not in payload
    totals = _day_totals(state, cfg)
    assert totals == {DAY_2: {"input": 15, "output": 3, "cache_read": 0, "cache_write": 0}}


def test_bridge_usage_report_is_authenticated_and_idempotent(tmp_path: Path):
    base, root, state, cfg = _setup(tmp_path)
    (root / "session-A.jsonl").write_text(_codex_line(TS_DAY_2, 10, 2), encoding="utf-8")
    b = _fake_bridge(state, cfg)
    srv = bridge_http.make_handler(b)
    from http.server import ThreadingHTTPServer
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), srv)
    port = httpd.server_address[1]
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    try:
        def get(path: str, token: str | None):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            headers = {"Authorization": f"Bearer {token}"} if token is not None else {}
            conn.request("GET", path, headers=headers)
            resp = conn.getresponse()
            raw = resp.read().decode("utf-8")
            conn.close()
            return resp.status, json.loads(raw)

        code, body = get("/usage", None)
        assert code == 401
        code, body = get("/usage", "wrong-token")
        assert code == 401
        code, body = get("/usage?days=7", "made-up-bridge-token")
        assert code == 200
        assert body["days"] == 7
        assert body["totals"] == {DAY_2: {"input": 10, "output": 2, "cache_read": 0, "cache_write": 0, "total": 12}}
        raw_state_first = tu.positions_path(state).read_bytes()
        code, body2 = get("/usage?days=7", "made-up-bridge-token")
        assert code == 200 and body2 == body
        assert tu.positions_path(state).read_bytes() == raw_state_first
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_bridge_usage_report_matches_days_range_and_no_unmeasured_zeros(tmp_path: Path):
    base, root, state, cfg = _setup(tmp_path)
    (root / "session-A.jsonl").write_text(_codex_line(TS_DAY_1, 10, 2), encoding="utf-8")
    b = _fake_bridge(state, cfg)
    body = b.usage_report(days=7)
    assert body["days"] == 7
    assert DAY_1 in body["totals"]
    assert body["totals"][DAY_1]["total"] == 12
    assert DAY_2 not in body["totals"], "unmeasured day is absent, never zero"
    assert b.usage_report(days=1)["totals"] == {}


def test_old_identities_kept_at_least_as_long_as_days_shown(tmp_path: Path):
    """A bridge record 40 days old is not counted again when the file is re-read."""
    old_day = (datetime.now(timezone.utc) - timedelta(days=40)).strftime("%Y-%m-%d")
    old_ts = old_day + "T12:00:00Z"
    base, root, state, cfg = _setup(tmp_path)
    path = root / "session-A.jsonl"
    line = _codex_line(old_ts, 10, 2)
    path.write_text(line, encoding="utf-8")
    assert _added(state, cfg) == 12
    # Rewrite the same record (same source, replaced file) and ask for 90 days.
    time.sleep(0.01)
    path.write_text(line, encoding="utf-8")
    assert _added(state, cfg) == 0
    s = _summary(state, cfg, days=90)
    assert s["days"] == 90
    assert any(h["day"] == old_day and h["total"] == 12 for h in s["history"])


def test_bridge_does_not_break_when_loading_by_file_path():
    # tests/test_codex_cli.py loads agent/bridge.py by path; sibling imports must still work.
    import importlib.util as iu
    spec = iu.spec_from_file_location("bridge_loaded_by_path_made_up", ROOT / "agent" / "bridge.py")
    mod = iu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert hasattr(mod, "AgentBridge")
    assert hasattr(mod, "bridge_http")
    assert hasattr(mod, "token_usage")


def _session_meta_line(ts: str | None, session_id: str, forked_from_id: str | None = None) -> str:
    payload: dict = {"id": session_id, "session_id": session_id}
    if forked_from_id is not None:
        payload["forked_from_id"] = forked_from_id
    obj: dict = {"type": "session_meta", "payload": payload}
    if ts is not None:
        obj["timestamp"] = ts
    return json.dumps(obj) + "\n"


def _settings_line(ts: str, thread_id: str | None) -> str:
    payload: dict = {"type": "thread_settings_applied"}
    if thread_id is not None:
        payload["thread_id"] = thread_id
    return json.dumps({"timestamp": ts, "type": "event_msg", "payload": payload}) + "\n"


def test_fork_copied_lines_then_new_work_counts_only_new_work(tmp_path: Path):
    base, root, state, cfg = _setup(tmp_path)
    parent = root / "parent-made-up.jsonl"
    parent.write_text(
        _session_meta_line(TS_DAY_1, "parent-made-up-1")
        + _codex_line(TS_DAY_1, 10, 2)
        + _codex_line(TS_DAY_1, 20, 4),
        encoding="utf-8",
    )
    fork = root / "fork-made-up.jsonl"
    fork.write_text(
        _session_meta_line(TS_DAY_2, "fork-made-up-1", "parent-made-up-1")
        + _session_meta_line(TS_DAY_2, "parent-made-up-1")
        + _codex_line(TS_DAY_2, 10, 2)
        + _codex_line(TS_DAY_2, 20, 4)
        + _codex_line(TS_DAY_2, 30, 6),
        encoding="utf-8",
    )

    added = tu.usage_for(state, cfg, {}) or {}
    assert sum(added.values()) == 36
    assert _day_totals(state, cfg) == {
        DAY_1: {"input": 20, "output": 4, "cache_read": 0, "cache_write": 0},
        DAY_2: {"input": 10, "output": 2, "cache_read": 0, "cache_write": 0},
    }
    raw = tu.positions_path(state).read_text(encoding="utf-8")
    for banned in ("parent-made-up-1", "fork-made-up-1", "parent-made-up", "fork-made-up"):
        assert banned not in raw, f"state must not store session id/path: {banned!r}"


def test_fork_of_fork_counts_only_its_own_new_work(tmp_path: Path):
    base, root, state, cfg = _setup(tmp_path)
    parent = root / "parent-made-up.jsonl"
    parent.write_text(
        _session_meta_line(TS_DAY_1, "parent-made-up-2")
        + _codex_line(TS_DAY_1, 10, 2)
        + _codex_line(TS_DAY_1, 20, 4),
        encoding="utf-8",
    )
    child_lines = (
        _session_meta_line(TS_DAY_2, "child-made-up-2", "parent-made-up-2")
        + _session_meta_line(TS_DAY_2, "parent-made-up-2")
        + _codex_line(TS_DAY_2, 10, 2)
        + _codex_line(TS_DAY_2, 20, 4)
        + _codex_line(TS_DAY_2, 30, 6)
    )
    child = root / "child-made-up.jsonl"
    child.write_text(child_lines, encoding="utf-8")
    grand = root / "grand-made-up.jsonl"
    grand.write_text(
        _session_meta_line(TS_DAY_2, "grand-made-up-2", "child-made-up-2")
        + child_lines
        + _codex_line(TS_DAY_2, 40, 8),
        encoding="utf-8",
    )

    added = tu.usage_for(state, cfg, {}) or {}
    assert sum(added.values()) == 48
    assert _day_totals(state, cfg) == {
        DAY_1: {"input": 20, "output": 4, "cache_read": 0, "cache_write": 0},
        DAY_2: {"input": 20, "output": 4, "cache_read": 0, "cache_write": 0},
    }


def test_fork_without_copies_starts_at_its_own_zero(tmp_path: Path):
    base, root, state, cfg = _setup(tmp_path)
    (root / "parent-made-up.jsonl").write_text(
        _session_meta_line(TS_DAY_1, "parent-made-up-3")
        + _codex_line(TS_DAY_1, 10, 2)
        + _codex_line(TS_DAY_1, 20, 4),
        encoding="utf-8",
    )
    (root / "fork-made-up.jsonl").write_text(
        _session_meta_line(TS_DAY_2, "fork-made-up-3", "parent-made-up-3")
        + _codex_line(TS_DAY_2, 25, 4),
        encoding="utf-8",
    )

    added = tu.usage_for(state, cfg, {}) or {}
    assert sum(added.values()) == 53
    assert _day_totals(state, cfg) == {
        DAY_1: {"input": 20, "output": 4, "cache_read": 0, "cache_write": 0},
        DAY_2: {"input": 25, "output": 4, "cache_read": 0, "cache_write": 0},
    }


def test_fork_with_parent_file_gone_counts_only_new_thread_lines(tmp_path: Path):
    base, root, state, cfg = _setup(tmp_path)
    fork = root / "fork-made-up.jsonl"
    fork.write_text(
        _session_meta_line(TS_DAY_2, "fork-made-up-4", "gone-made-up-4")
        + _session_meta_line(TS_DAY_2, "gone-made-up-4")
        + _codex_line(TS_DAY_2, 10, 2)
        + _codex_line(TS_DAY_2, 20, 4),
        encoding="utf-8",
    )
    assert _added(state, cfg) == 0
    assert _day_totals(state, cfg) == {}

    with fork.open("a", encoding="utf-8") as fh:
        fh.write(_settings_line("2026-12-29T13:00:00Z", "gone-made-up-4"))
        fh.write(_settings_line("2026-12-29T13:00:00Z", "fork-made-up-4"))
        fh.write(_codex_line("2026-12-29T13:00:00Z", 30, 6))
    assert _added(state, cfg) == 12
    assert _day_totals(state, cfg) == {
        DAY_2: {"input": 10, "output": 2, "cache_read": 0, "cache_write": 0},
    }


def test_two_independent_sessions_with_equal_totals_still_count_twice_with_meta(tmp_path: Path):
    base, root, state, cfg = _setup(tmp_path)
    for name in ("independent-A", "independent-B"):
        (root / (name + ".jsonl")).write_text(
            _session_meta_line(TS_DAY_2, "id-" + name)
            + _codex_line(TS_DAY_2, 10, 2),
            encoding="utf-8",
        )

    added = tu.usage_for(state, cfg, {}) or {}
    assert sum(added.values()) == 24
    assert _day_totals(state, cfg) == {
        DAY_2: {"input": 20, "output": 4, "cache_read": 0, "cache_write": 0},
    }


def test_restart_between_fork_copies_and_new_work_keeps_baseline(tmp_path: Path):
    base, root, state, cfg = _setup(tmp_path)
    (root / "parent-made-up.jsonl").write_text(
        _session_meta_line(TS_DAY_1, "parent-made-up-5")
        + _codex_line(TS_DAY_1, 10, 2)
        + _codex_line(TS_DAY_1, 20, 4),
        encoding="utf-8",
    )
    fork = root / "fork-made-up.jsonl"
    fork.write_text(
        _session_meta_line(TS_DAY_2, "fork-made-up-5", "parent-made-up-5")
        + _session_meta_line(TS_DAY_2, "parent-made-up-5")
        + _codex_line(TS_DAY_2, 10, 2)
        + _codex_line(TS_DAY_2, 20, 4),
        encoding="utf-8",
    )
    assert _added(state, cfg) == 24
    assert _day_totals(state, cfg) == {
        DAY_1: {"input": 20, "output": 4, "cache_read": 0, "cache_write": 0},
    }

    tu.init_state(state, cfg)
    with fork.open("a", encoding="utf-8") as fh:
        fh.write(_codex_line(TS_DAY_2, 30, 6))
    assert _added(state, cfg) == 12
    assert _day_totals(state, cfg) == {
        DAY_1: {"input": 20, "output": 4, "cache_read": 0, "cache_write": 0},
        DAY_2: {"input": 10, "output": 2, "cache_read": 0, "cache_write": 0},
    }


def test_restart_after_fork_header_before_copies_still_skips_copies(tmp_path: Path):
    base, root, state, cfg = _setup(tmp_path)
    (root / "parent-made-up.jsonl").write_text(
        _session_meta_line(TS_DAY_1, "parent-made-up-6")
        + _codex_line(TS_DAY_1, 10, 2)
        + _codex_line(TS_DAY_1, 20, 4),
        encoding="utf-8",
    )
    fork = root / "fork-made-up.jsonl"
    fork.write_text(_session_meta_line(TS_DAY_2, "fork-made-up-6", "parent-made-up-6"), encoding="utf-8")
    assert _added(state, cfg) == 24
    tu.init_state(state, cfg)
    with fork.open("a", encoding="utf-8") as fh:
        fh.write(
            _session_meta_line(TS_DAY_2, "parent-made-up-6")
            + _codex_line(TS_DAY_2, 10, 2)
            + _codex_line(TS_DAY_2, 20, 4)
            + _codex_line(TS_DAY_2, 30, 6)
        )
    assert _added(state, cfg) == 12
    assert _day_totals(state, cfg) == {
        DAY_1: {"input": 20, "output": 4, "cache_read": 0, "cache_write": 0},
        DAY_2: {"input": 10, "output": 2, "cache_read": 0, "cache_write": 0},
    }


def test_claude_old_message_present_before_first_start_adds_zero_when_copied_later(tmp_path: Path):
    base = tmp_path / "pr23"
    root = base / "sessions"
    root.mkdir(parents=True)
    state = base / "state"
    cfg = {"usage": {"format": "claude-jsonl", "root_default": str(root)}}
    old_line = _claude_line(TS_DAY_1, "msg-old-made-up-1", 10, 2)
    (root / "first-made-up.jsonl").write_text(old_line, encoding="utf-8")

    tu.init_state(state, cfg)
    assert _added(state, cfg) == 0
    assert _day_totals(state, cfg) == {}

    (root / "second-made-up.jsonl").write_text(
        old_line + _claude_line(TS_DAY_2, "msg-new-made-up-1", 5, 1),
        encoding="utf-8",
    )
    assert _added(state, cfg) == 6
    assert _day_totals(state, cfg) == {
        DAY_2: {"input": 5, "output": 1, "cache_read": 0, "cache_write": 0},
    }


def test_claude_message_written_while_the_first_start_reads_is_still_counted(tmp_path: Path, monkeypatch):
    base = tmp_path / "pr23"
    root = base / "sessions"
    root.mkdir(parents=True)
    state = base / "state"
    cfg = {"usage": {"format": "claude-jsonl", "root_default": str(root)}}
    session = root / "live-made-up.jsonl"
    session.write_text(_claude_line(TS_DAY_1, "msg-old-made-up-2", 10, 2), encoding="utf-8")
    anchor = tu._anchor_entry

    def anchor_then_new_message(path, st, fmt):
        entry = anchor(path, st, fmt)
        with session.open("a", encoding="utf-8") as fh:
            fh.write(_claude_line(TS_DAY_2, "msg-during-made-up-2", 5, 1))
        return entry

    monkeypatch.setattr(tu, "_anchor_entry", anchor_then_new_message)
    tu.init_state(state, cfg)
    monkeypatch.setattr(tu, "_anchor_entry", anchor)
    assert _added(state, cfg) == 6


@pytest.mark.parametrize("later", ["2026-12-29T12:00:00.999Z", "2026-12-29T12:00:01Z", "2026-12-29T13:00:00Z"])
@pytest.mark.parametrize("marker", [None, "no id", "gone-made-up-7"])
def test_time_alone_never_makes_a_copied_line_new_work(tmp_path: Path, later: str, marker: str | None):
    """A large fork writes its copies for seconds; only the new thread's own id ends the copied part."""
    base, root, state, cfg = _setup(tmp_path)
    start = "2026-12-29T12:00:00Z"
    fork = root / "fork-made-up.jsonl"
    text = (
        _session_meta_line(start, "fork-made-up-7", "gone-made-up-7")
        + _session_meta_line(start, "gone-made-up-7")
        + _codex_line(start, 10, 2)
    )
    if marker is not None:
        text += _settings_line(later, None if marker == "no id" else marker)
    fork.write_text(text + _codex_line(later, 20, 4), encoding="utf-8")
    assert _added(state, cfg) == 0
    with fork.open("a", encoding="utf-8") as fh:
        fh.write(_settings_line(later, "fork-made-up-7") + _codex_line(later, 30, 6))
    assert _added(state, cfg) == 12


@pytest.mark.parametrize("parent_file", ["gone", "worked on later", "same numbers later"])
def test_fork_made_before_any_tokens_counts_all_its_own_work(tmp_path: Path, parent_file: str):
    base, root, state, cfg = _setup(tmp_path)
    start = "2026-12-29T12:00:00Z"
    if parent_file != "gone":
        first = (10, 2) if parent_file == "same numbers later" else (7, 1)
        (root / "a-parent-made-up.jsonl").write_text(
            _session_meta_line(start, "parent-made-up-8") + _codex_line(start, *first), encoding="utf-8")
        assert _added(state, cfg) == sum(first)
    (root / "fork-made-up.jsonl").write_text(
        _session_meta_line(start, "fork-made-up-8", "parent-made-up-8")
        + _session_meta_line(start, "parent-made-up-8")
        + _settings_line(start, "parent-made-up-8")
        + _settings_line(start, "fork-made-up-8")
        + _codex_line(start, 10, 2),
        encoding="utf-8",
    )
    assert _added(state, cfg) == 12
