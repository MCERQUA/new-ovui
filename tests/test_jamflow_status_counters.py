"""The watch counters (LIVE and DOWN) come from the standing the server measured."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from test_jamflow_plugin import ROOT, _load_jamflow_modules, _make_app


@pytest.fixture
def board(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENT_BRIDGE_URL", raising=False)
    monkeypatch.setenv("OVUI_DB_PATH", str(tmp_path / "usage.db"))
    bmod, _ = _load_jamflow_modules()
    b = bmod.JamFlowBoard(runtime_dir=tmp_path / "rt", plugins_dir=tmp_path / "plugins", canvas_dir=tmp_path / "pages")
    b.mod = bmod
    return b


def test_one_running_one_stopped_one_sleeping_one_not_built_gives_1_and_1(board, monkeypatch):
    def standing(*_args, **_kwargs):
        # what the board really returns: live = measured running, down = should run and does not,
        # sleep = asleep / not built / switched off (counts in neither)
        rows = {
            "core:running": ("ok", "live"),
            "core:stopped": ("bad", "down"),
            "helper:sleeping": ("idle", "sleep"),
            "helper:not-built": ("idle", "sleep"),
        }
        return (
            {nid: {"state": state, "why": "test"} for nid, (state, _ns) in rows.items()},
            {nid: ns for nid, (_state, ns) in rows.items()},
        )

    monkeypatch.setattr(board, "_eval_core", lambda: standing())
    monkeypatch.setattr(board, "_eval_helpers", lambda _core: ({}, {}))
    status = board.status_only()
    assert (status["live"], status["down"]) == (1, 1)


def test_the_served_watch_js_status_handler_changes_both_counters(board):
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    client = _make_app(board).test_client()
    served = client.get("/plugins/jamflow/ui/watch.js")
    assert served.status_code == 200
    done = subprocess.run(
        [node, str(ROOT / "tests" / "js" / "watch-status-counters.test.js")],
        input=served.get_data(as_text=True),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stdout + done.stderr
