"""The board shows what really happens: helper runs, health changes and turns, in the shape the screen reads."""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from test_jamflow_plugin import PLUGIN_DIR, _load_jamflow_modules, _make_app

NOW = datetime(2030, 1, 10, 12, 0, tzinfo=timezone.utc)
API = "/plugins/jamflow/api/watch"


@pytest.fixture
def board(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENT_BRIDGE_URL", raising=False)
    monkeypatch.setenv("OVUI_DB_PATH", str(tmp_path / "usage.db"))
    bmod, _ = _load_jamflow_modules()
    b = bmod.JamFlowBoard(runtime_dir=tmp_path / "rt", plugins_dir=tmp_path / "plugins", canvas_dir=tmp_path / "pages")
    b.mod = bmod
    return b


def _messages(raw: bytes) -> list[dict]:
    """What EventSource.onmessage would get: only blocks without an event name."""
    blocks = [b for b in raw.decode().split("\n\n") if b.startswith("data: ")]
    return [json.loads(b[6:]) for b in blocks]


def _metrics(board, rows):
    con = sqlite3.connect(board._usage_db)
    con.execute("CREATE TABLE IF NOT EXISTS conversation_metrics (id INTEGER PRIMARY KEY AUTOINCREMENT, total_ms INTEGER, "
                "tts_text_len INTEGER, tts_success INTEGER, error TEXT)")
    con.executemany("INSERT INTO conversation_metrics (total_ms, tts_text_len, tts_success, error) VALUES (?, ?, ?, ?)", rows)
    con.commit()
    con.close()


def test_every_address_the_map_calls_is_answered(board):
    js = (PLUGIN_DIR / "ui" / "watch.js").read_text(encoding="utf-8")
    called = set()
    for tail in re.findall(r"\$\{WATCH_API\}(/[^`\"]*)", js):
        called.add(re.sub(r"\$\{[^}]*\}", "X", tail).split("?")[0])
    assert {"/node/X/history", "/node/X/log", "/node/X/doc", "/custody/X", "/events"} <= called
    known = _make_app(board).url_map.bind("localhost")
    assert "/helper/X/toggle" in called
    for tail in called:
        method = "POST" if tail == "/helper/X/toggle" else "GET"
        endpoint, _args = known.match(API + (tail + "X" if tail.endswith("/") else tail), method=method)
        if method == "POST":
            assert endpoint == "jamflow.api_helper_toggle"
        assert endpoint != "jamflow.api_watch_node" or tail == "/node/", f"{tail} falls into the node address"


def test_page_and_server_carry_the_same_version(board):
    js = (PLUGIN_DIR / "ui" / "watch.js").read_text(encoding="utf-8")
    assert board.mod.UI_VERSION and f'const UI_VERSION = "{board.mod.UI_VERSION}"' in js
    assert board.status_only()["ui_version"] == board.mod.UI_VERSION


def test_a_helper_run_reaches_the_map_as_a_plain_message(board):
    board.run_helper("check-mail", runner=lambda: (True, "looked"))
    raw = _make_app(board).test_client().get(f"{API}/events?once=1&backlog=80").data
    events = [e for e in _messages(raw) if e["kind"] == "helper"]
    assert [e["detail"]["status"] for e in events] == ["working", "ok"]
    ids = {n["id"] for n in board.build_graph()["nodes"]}
    for e in events:
        assert re.fullmatch(r"we-\d{13}-\d+", e["id"])
        assert datetime.fromisoformat(e["ts"].replace("Z", "+00:00"))
        assert set(e["hops"]) <= ids and e["line"] in board.mod.LINES
    assert len({e["id"] for e in events}) == 2


def test_a_turn_lights_the_way_and_shows_no_words(board, monkeypatch):
    monkeypatch.setattr(board, "_bridge_url", lambda: "http://bridge.test")
    state = {"state": "ready"}
    monkeypatch.setattr(board.mod, "_probe_http", lambda *a, **k: (True, 200, dict(state)))
    _metrics(board, [(900, 10, 1, None)])
    board.subscribe()
    assert board.look_for_turns() == 0, "what was there before the start is not news"
    state["state"] = "busy"
    assert board.look_for_turns() == 1
    assert board.look_for_turns() == 0, "one message is one event, however long the agent works"
    state["state"] = "ready"
    _metrics(board, [(8740, 31, 1, None), (500, 0, 1, None), (100, 0, 1, "bridge gone")])
    assert board.look_for_turns() == 3
    start, spoken, silent, failed = [e for e in board.recent_events(80) if e["kind"] == "turn"]
    assert start["hops"] == ["core:voice-in", "core:app", "core:agent"]
    assert spoken["hops"] == ["core:agent", "core:app", "core:voice-out"] and spoken["label"] == "The agent answered in 8.7 s"
    assert silent["hops"] == ["core:agent", "core:app"]
    assert failed["label"] == "A message got no answer" and "bridge gone" not in json.dumps(failed)
    edges = {(e["from"], e["to"]) for e in board.build_graph()["edges"]}
    for ev in (start, spoken, silent, failed):
        for a, b in zip(ev["hops"], ev["hops"][1:]):
            assert (a, b) in edges or (b, a) in edges, f"no line between {a} and {b}"


def test_nobody_watching_means_the_bridge_is_not_asked(board, monkeypatch):
    monkeypatch.setattr(board, "_bridge_url", lambda: "http://bridge.test")
    monkeypatch.setattr(board.mod, "_probe_http", lambda *a, **k: pytest.fail("asked the bridge for nobody"))
    assert board.look_for_turns() == 0


def test_an_app_without_a_database_yet(board):
    assert board.look_for_turns() == 0
    _metrics(board, [(700, 5, 1, None)])
    assert board.look_for_turns() == 1, "the very first answer of a new install counts"


def test_event_steps_and_an_event_that_is_gone(board):
    board.run_helper("check-mail", runner=lambda: (True, "looked"))
    client = _make_app(board).test_client()
    ev = board.recent_events(1)[0]
    answer = client.get(f"{API}/custody/{ev['id']}").get_json()
    assert answer["event"]["id"] == ev["id"] and answer["steps"][0]["where"] == "Check mail"
    assert client.get(f"{API}/custody/we-0000000000000-9").status_code == 404


def test_node_log_and_words(board):
    board.run_helper("check-mail", runner=lambda: (False, "refused"))
    client = _make_app(board).test_client()
    log = client.get(f"{API}/node/helper:check-mail/log").get_json()
    assert log["lines"][-1].endswith("failed refused") and [s["kind"] for s in log["sources"]] == ["runs", "changes"]
    assert client.get(f"{API}/node/helper:check-mail/doc?which=inspection").get_json()["text"].startswith("# Check mail")
    assert client.get(f"{API}/node/nothing:here/log").status_code == 404


def _write(board, *rows):
    with open(board.transitions_log, "a", encoding="utf-8") as fh:
        for hours_ago, row in rows:
            fh.write(json.dumps({"ts": (NOW - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ"), **row}) + "\n")


def _history(board, node, days=30):
    return board.mod._HI_MOD.node_history(board.transitions_log, node, days=days, now=NOW)


def test_history_counts_bad_time_and_not_the_time_the_server_was_off(board):
    _write(board,
           (10, {"kind": "boot", "by_node": {"core:agent": "ok"}}),
           (8, {"node": "core:agent", "was": "ok", "now": "bad", "why": "gone"}),
           (7, {"node": "core:agent", "was": "bad", "now": "ok", "why": "back"}),
           (5, {"kind": "alive"}),
           (2, {"kind": "boot", "by_node": {"core:agent": "ok"}}))
    h = _history(board, "core:agent")
    assert h["stats"]["time_in_state_s"] == {"ok": 6 * 3600, "bad": 3600}
    assert h["stats"]["unaccounted_s"] == 3 * 3600
    assert (h["stats"]["into_bad"], h["stats"]["recovered"], h["stats"]["bad_since"]) == (1, 1, None)
    assert h["stats"]["bad_intervals"] == [["2030-01-10T04:00:00Z", "2030-01-10T05:00:00Z", 3600]]
    assert h["covers_window"] is False and h["boots"] == 2
    assert h["rows"][0] == {"ts": "2030-01-10T04:00:00Z", "from": "ok", "to": "bad", "why": "gone"}


def test_history_still_bad_cut_by_a_restart_and_older_than_the_window(board):
    _write(board,
           (60, {"node": "core:voice-out", "was": "ok", "now": "bad"}),
           (30, {"kind": "boot", "by_node": {"core:agent": "bad"}}),
           (3, {"node": "core:agent", "was": "bad", "now": "fail"}))
    day = _history(board, "core:agent", days=1)
    assert day["covers_window"] is True
    assert sum(day["stats"]["time_in_state_s"].values()) == 24 * 3600, "never more time than the window has"
    assert day["stats"]["into_bad"] == 0, "bad to fail is the same bad stretch"
    assert day["stats"]["bad_since"] == "2030-01-09T06:00:00Z"
    assert _history(board, "core:voice-out")["stats"]["bad_intervals"] == [["2030-01-08T00:00:00Z", None, None]]


def test_summary_names_the_pair_that_goes_bad_together(board):
    for h in (20, 10):
        _write(board, (h, {"node": "core:agent", "was": "ok", "now": "bad"}),
               (h - 0.02, {"node": "core:voice-out", "was": "ok", "now": "bad"}),
               (h - 1, {"node": "core:agent", "was": "bad", "now": "ok"}),
               (h - 1, {"node": "core:voice-out", "was": "bad", "now": "ok"}))
    s = board.mod._HI_MOD.summary(board.transitions_log, days=7, now=NOW)
    assert s["went_bad_together"] == [{"pair": ["core:agent", "core:voice-out"], "count": 2}]
    assert s["rows"] == 8 and s["still_bad"] == []


def test_start_is_written_with_the_state_of_every_node(board):
    board.mark_start()
    row = json.loads(board.transitions_log.read_text().splitlines()[-1])
    assert row["kind"] == "boot" and row["by_node"]["core:app"] == "ok"
    assert board.get_node_history("core:app")["stats"] is None, "nothing changed yet, and it says no change"
    assert board.get_history_summary()["rows"] == 0


def test_side_panel_names_the_neighbours_and_what_went_through(board):
    client = _make_app(board).test_client()
    before = client.get(f"{API}/node/core:app").get_json()
    assert before["proof"] == {"status": "wired"} and before["last"] is None
    board.run_helper("workspace-backup", runner=lambda: (True, "packed"))
    d = client.get(f"{API}/node/core:app").get_json()
    assert {"id": "core:agent", "label": "Agent", "kind": "agent", "line": "agent"}.items() <= next(
        n for n in d["neighbors"]["out"] if n["id"] == "core:agent").items()
    assert d["last"]["label"].endswith("ok: packed") and len(d["recent"]) == 2
    assert d["proof"]["status"] == "proven" and d["proof"]["first_label"].endswith("working")
    again = board.mod.JamFlowBoard(runtime_dir=board.runtime_dir, plugins_dir=board.plugins_dir, canvas_dir=board.canvas_dir)
    assert again.snapshot()["proof"]["core:app"] == "proven", "remembered over a restart"
    assert again.snapshot()["proof"]["core:pages"] == "wired"


def test_a_page_that_opens_wakes_the_look_out(board):
    board._somebody_came.clear()
    board.subscribe()
    assert board._somebody_came.is_set()
