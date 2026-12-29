"""Tests for the "Reminders and promises" helper (host 2026-12-29-006).

Reminders come from workspace/reminders.jsonl. Due open reminders are noticed
exactly once through the owner's notice list (also after a restart), late ones
after time off are noticed once and marked late, unreadable lines are reported
on the helper's node, done/cancelled give no notice, and summer/winter clock
changes follow the reminder's time zone.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

PLUGIN_DIR = ROOT / "plugins" / "jamflow"


def _load_board_module():
    spec = importlib.util.spec_from_file_location("test_jf_rem_board", str(PLUGIN_DIR / "board.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_reminders_module():
    spec = importlib.util.spec_from_file_location("test_jf_reminders", str(PLUGIN_DIR / "reminders.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _setup(tmp_path: Path):
    bmod = _load_board_module()
    rt = tmp_path / "rt"
    canvas = rt / "canvas-pages"
    canvas.mkdir(parents=True, exist_ok=True)
    plugins = tmp_path / "plugins"
    plugins.mkdir(parents=True, exist_ok=True)
    board = bmod.JamFlowBoard(runtime_dir=rt, plugins_dir=plugins, canvas_dir=canvas)
    return bmod, board


def _utc_ts(y: int, mo: int, d: int, h: int, mi: int) -> float:
    return datetime(y, mo, d, h, mi, tzinfo=timezone.utc).timestamp()


def _rem(rid: str, text: str, due: str, tz: str = "UTC", **extra) -> str:
    row = {"id": rid, "text": text, "due": due, "tz": tz}
    row.update(extra)
    return json.dumps(row)


def _write_reminders(board, rows):
    board.workspace_dir.mkdir(parents=True, exist_ok=True)
    path = board.workspace_dir / "reminders.jsonl"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return path


def test_due_reminder_is_noticed_once_and_not_before_it_is_due(tmp_path: Path):
    _, board = _setup(tmp_path)
    rem = _load_reminders_module()
    due = _utc_ts(2026, 12, 30, 9, 0)
    _write_reminders(board, [_rem("dentist", "Call the dentist", "2026-12-30T09:00")])
    ctx = board._helper_context("reminders")

    ok, _ = rem.run(ctx, now=due - 1)
    assert ok is True
    assert board.recent_notices() == []

    ok, _ = rem.run(ctx, now=due)
    assert ok is True
    notices = board.recent_notices()
    assert len(notices) == 1
    assert notices[0]["helper"] == "reminders"
    assert notices[0]["text"] == "Call the dentist"

    ok, _ = rem.run(ctx, now=due)
    assert ok is True
    assert len(board.recent_notices()) == 1

    ok, _ = rem.run(ctx, now=due + 86400)
    assert len(board.recent_notices()) == 1


def test_restart_keeps_the_sent_state_and_does_not_repeat_a_notice(tmp_path: Path):
    bmod, board = _setup(tmp_path)
    rem = _load_reminders_module()
    due = _utc_ts(2026, 12, 30, 9, 0)
    _write_reminders(board, [_rem("dentist", "Call the dentist", "2026-12-30T09:00")])
    rem.run(board._helper_context("reminders"), now=due)
    assert len(board.recent_notices()) == 1
    assert (board.state_dir / "reminders-state.json").is_file()

    restarted = bmod.JamFlowBoard(
        runtime_dir=board.runtime_dir, plugins_dir=board.plugins_dir, canvas_dir=board.canvas_dir
    )
    ok, _ = rem.run(restarted._helper_context("reminders"), now=due + 60)
    assert ok is True
    assert len(restarted.recent_notices()) == 1


def test_reminder_after_a_night_off_is_noticed_once_and_marked_late(tmp_path: Path):
    _, board = _setup(tmp_path)
    rem = _load_reminders_module()
    _write_reminders(board, [_rem("dentist", "Call the dentist", "2026-12-30T09:00")])
    ctx = board._helper_context("reminders")
    morning = _utc_ts(2026, 12, 31, 8, 0)

    ok, reason = rem.run(ctx, now=morning)
    assert ok is True
    assert "late" in reason.lower()
    notices = board.recent_notices()
    assert len(notices) == 1
    assert notices[0]["text"] == "Late reminder: Call the dentist"
    state = json.loads((board.state_dir / "reminders-state.json").read_text(encoding="utf-8"))
    assert state["sent"]["dentist"]["late"] is True

    rem.run(ctx, now=morning + 60)
    assert len(board.recent_notices()) == 1


def test_unreadable_line_is_reported_on_the_node_and_readable_lines_still_work(tmp_path: Path):
    _, board = _setup(tmp_path)
    _write_reminders(board, [
        _rem("good", "Water the plants", "2020-01-01T00:00"),
        "this is not json",
        json.dumps({"id": "notz", "text": "No zone", "due": "2020-01-01T00:00"}),
    ])

    out = board.run_helper("reminders")
    assert out["ok"] is True, out
    reason = out["record"]["reason"]
    assert "unreadable" in reason
    assert "line 2" in reason
    assert "line 3" in reason

    notices = board.recent_notices()
    assert len(notices) == 1
    assert "Water the plants" in notices[0]["text"]

    standing = board.status_only()["standing"]["helper:reminders"]
    assert "unreadable" in standing["why"] and "line 2" in standing["why"]
    detail = board.node_detail("helper:reminders")
    assert any(
        "unreadable" in str(row.get("reason", "")) and "line 2" in str(row.get("reason", ""))
        for row in detail["history"]
    )


def test_switched_off_means_nothing_happens(tmp_path: Path):
    _, board = _setup(tmp_path)
    _write_reminders(board, [_rem("past", "Past due thing", "2020-01-01T00:00")])
    for hid in ("workspace-backup", "knowledge-check"):
        board.set_helper_state(hid, switched_off=True)

    # Asleep by default: not even the scheduler starts it.
    assert board.status_only()["standing"]["helper:reminders"]["helper_state"] == "asleep"
    assert board.run_due_helpers() == []
    assert board.recent_notices() == []

    board.set_helper_state("reminders", enabled=True, switched_off=True)
    assert board.status_only()["standing"]["helper:reminders"]["helper_state"] == "switched_off"
    assert board.run_due_helpers() == []
    assert board.recent_notices() == []


def test_reminders_start_asleep_and_scheduler_runs_them_once_switched_on(tmp_path: Path):
    _, board = _setup(tmp_path)
    _write_reminders(board, [_rem("past", "Past due thing", "2020-01-01T00:00")])
    for hid in ("workspace-backup", "knowledge-check"):
        board.set_helper_state(hid, switched_off=True)
    assert board.status_only()["standing"]["helper:reminders"]["helper_state"] == "asleep"

    board.set_helper_state("reminders", enabled=True)
    assert board.status_only()["standing"]["helper:reminders"]["helper_state"] == "awake"
    ran = board.run_due_helpers()
    assert "reminders" in ran
    notices = board.recent_notices()
    assert len(notices) == 1
    assert "Past due thing" in notices[0]["text"]
    assert "reminders" not in board.run_due_helpers()


def test_two_reminders_in_the_same_minute_each_fire_once(tmp_path: Path):
    _, board = _setup(tmp_path)
    rem = _load_reminders_module()
    due = _utc_ts(2026, 12, 30, 9, 0)
    _write_reminders(board, [
        _rem("a", "First thing", "2026-12-30T09:00"),
        _rem("b", "Second thing", "2026-12-30T09:00"),
    ])
    ctx = board._helper_context("reminders")
    rem.run(ctx, now=due)
    notices = board.recent_notices()
    assert sorted(n["text"] for n in notices) == ["First thing", "Second thing"]
    rem.run(ctx, now=due + 30)
    assert len(board.recent_notices()) == 2


def test_summer_and_winter_clock_changes_follow_the_time_zone(tmp_path: Path):
    rem = _load_reminders_module()
    winter_utc = _utc_ts(2026, 1, 15, 8, 0)   # 09:00 Europe/Amsterdam in winter (UTC+1)
    summer_utc = _utc_ts(2026, 7, 15, 7, 0)    # 09:00 Europe/Amsterdam in summer (UTC+2)
    from zoneinfo import ZoneInfo
    ams = ZoneInfo("Europe/Amsterdam")
    assert datetime.fromtimestamp(winter_utc, ams).hour == 9
    assert datetime.fromtimestamp(summer_utc, ams).hour == 9
    assert datetime.fromtimestamp(winter_utc, ams).utcoffset().total_seconds() == 3600
    assert datetime.fromtimestamp(summer_utc, ams).utcoffset().total_seconds() == 7200

    _, winter_board = _setup(tmp_path / "winter")
    _write_reminders(winter_board, [
        _rem("w", "Winter thing", "2026-01-15T09:00", tz="Europe/Amsterdam")
    ])
    wctx = winter_board._helper_context("reminders")
    rem.run(wctx, now=winter_utc - 60)
    assert winter_board.recent_notices() == []
    rem.run(wctx, now=winter_utc)
    assert len(winter_board.recent_notices()) == 1

    _, summer_board = _setup(tmp_path / "summer")
    _write_reminders(summer_board, [
        _rem("s", "Summer thing", "2026-07-15T09:00", tz="Europe/Amsterdam")
    ])
    sctx = summer_board._helper_context("reminders")
    rem.run(sctx, now=summer_utc - 60)
    assert summer_board.recent_notices() == []
    rem.run(sctx, now=summer_utc)
    assert len(summer_board.recent_notices()) == 1


def test_done_and_cancelled_reminders_give_no_notice(tmp_path: Path):
    _, board = _setup(tmp_path)
    rem = _load_reminders_module()
    _write_reminders(board, [
        _rem("done", "Already done", "2020-01-01T00:00", status="done"),
        _rem("cancelled", "No longer needed", "2020-01-01T00:00", status="cancelled"),
    ])
    ok, _ = rem.run(board._helper_context("reminders"), now=_utc_ts(2026, 12, 30, 9, 0))
    assert ok is True
    assert board.recent_notices() == []


def test_docs_document_the_reminder_file_and_helper_context():
    helpers_doc = (PLUGIN_DIR / "HELPERS.md").read_text(encoding="utf-8")
    assert "| Reminders and promises | nothing | asleep |" in helpers_doc
    assert "| Reminders and promises | nothing | not built yet |" not in helpers_doc
    assert "reminders.jsonl" in helpers_doc
    for field in ('"id"', '"text"', '"due"', '"tz"', '"status"'):
        assert field in helpers_doc
    assert "unreadable" in helpers_doc.lower()

    make_doc = (PLUGIN_DIR / "MAKE-A-HELPER.md").read_text(encoding="utf-8")
    assert "workspace_dir" in make_doc
    assert "ask(text, limit_seconds)" in make_doc
    assert "notify(text)" in make_doc
    assert "not connected" in make_doc
