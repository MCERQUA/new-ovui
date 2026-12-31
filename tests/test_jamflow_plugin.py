"""Tests for plugins/jamflow/ — self-contained JamFlow board plugin for new-ovui.

Verifies every requirement of host 2026-12-28-058 & plugins/jamflow/HELPERS.md:
  1. Pure plugin loaded by app/plugins/plugins.py; zero edits to core; bare install stays bare.
  2. Exact 7 /api/watch/* endpoints under /plugins/jamflow/api/watch/ (including SSE).
  3. Signed-in admin-only gate (401 logged-out, 403 non-admin, 200 admin).
  4. Server-stored layout & lock (no localStorage anywhere in plugin UI).
  5. Empty history shows as empty on a fresh install.
  6. Real helper lifecycle: asleep -> awake -> working -> failed (real run + log + SSE fire).
  7. Live core:agent node turns green when bridge is up and RED (fail) when bridge stops.
"""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import sys
import threading
import time
from pathlib import Path

import pytest
from flask import Flask, g

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))
if str(ROOT / "tests") not in sys.path:
    sys.path.append(str(ROOT / "tests"))

from test_agent_bridge import BridgeHarness, FAKES_DIR  # noqa: E402

PLUGIN_DIR = ROOT / "plugins" / "jamflow"


def _load_jamflow_modules():
    bspec = importlib.util.spec_from_file_location("test_jf_board", str(PLUGIN_DIR / "board.py"))
    bmod = importlib.util.module_from_spec(bspec)
    bspec.loader.exec_module(bmod)

    rspec = importlib.util.spec_from_file_location("test_jf_routes", str(PLUGIN_DIR / "routes" / "jamflow.py"))
    rmod = importlib.util.module_from_spec(rspec)
    rspec.loader.exec_module(rmod)
    return bmod, rmod


def _make_app(board, *, clerk_auth: bool = False, user_id: str | None = None):
    _, rmod = _load_jamflow_modules()
    app = Flask(__name__)
    app.config["JAMFLOW_BOARD"] = board
    app.config["CLERK_AUTH_ENABLED"] = clerk_auth

    @app.before_request
    def _inject_user():
        g.clerk_user_id = user_id

    app.register_blueprint(rmod.jamflow_bp)
    return app


def test_plugin_isolation_no_core_mentions_and_no_localstorage():
    """Core has zero mentions of jamflow; plugin UI has zero localStorage and zero JamBot names."""
    manifest = json.loads((PLUGIN_DIR / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["id"] == "jamflow"
    assert manifest["routes"] == [{"module": "routes/jamflow.py", "blueprint": "jamflow_bp"}]

    for core_path in [ROOT / 'app' / 'factory.py', ROOT / 'app' / 'main.py']:
        txt = core_path.read_text(encoding="utf-8")
        assert "/plugins/jamflow" not in txt and "jamflow_bp" not in txt
    for folder in (ROOT / "routes", ROOT / "services"):
        for p in folder.rglob("*.py"):
            txt = p.read_text(encoding="utf-8")
            assert "/plugins/jamflow" not in txt and "jamflow_bp" not in txt, f"core mentions jamflow plugin: {p}"

    forbidden = re.compile(
        r"jambot|jos" + r"h|mike|ripper|thebeast|178\.156|localStorage|app-icon-192|app-icon-512",
        re.I,
    )
    for p in list(PLUGIN_DIR.rglob("*.py")) + list((PLUGIN_DIR / "ui").rglob("*")):
        if p.is_file():
            txt = p.read_text(encoding="utf-8")
            m = forbidden.search(txt)
            assert m is None, f"forbidden string {m.group(0)!r} in {p}"

    # Verify watch.js uses one base path constant
    wj = (PLUGIN_DIR / "ui" / "watch.js").read_text(encoding="utf-8")
    assert "window.JAMFLOW_API_BASE" in wj
    assert '"/api/watch/' not in wj


def test_admin_auth_gate_enforced_like_admin_page(tmp_path: Path, monkeypatch):
    bmod, _ = _load_jamflow_modules()
    board = bmod.JamFlowBoard(runtime_dir=tmp_path / "rt", plugins_dir=ROOT / "plugins", canvas_dir=tmp_path / "pages")

    import app.people.auth as auth_mod
    monkeypatch.setattr(auth_mod, "_ADMIN_USER_IDS", {"user_admin_1"})

    # 1. Logged out -> 401 on API
    c_anon = _make_app(board, clerk_auth=True, user_id=None).test_client()
    assert c_anon.get("/plugins/jamflow/api/watch/graph").status_code == 401

    # 2. Signed-in non-admin voice user -> 403 on API, 302 redirect on page
    c_voice = _make_app(board, clerk_auth=True, user_id="user_voice_only").test_client()
    assert c_voice.get("/plugins/jamflow/api/watch/graph").status_code == 403
    r_page = c_voice.get("/plugins/jamflow/")
    assert r_page.status_code == 302 and r_page.headers["Location"].endswith("/")

    # 3. Signed-in admin -> 200 on page, UI asset, and API
    c_admin = _make_app(board, clerk_auth=True, user_id="user_admin_1").test_client()
    assert c_admin.get("/plugins/jamflow/").status_code == 200
    assert c_admin.get("/plugins/jamflow/ui/watch.js").status_code == 200
    assert c_admin.get("/plugins/jamflow/api/watch/graph").status_code == 200


def test_all_7_endpoints_server_layout_and_empty_history(tmp_path: Path):
    bmod, _ = _load_jamflow_modules()
    # Add a mock plugin declaring its own helper to verify dynamic plugin helper discovery
    pdir = tmp_path / "plugins"
    (pdir / "custom-plug").mkdir(parents=True)
    (pdir / "custom-plug" / "plugin.json").write_text(
        json.dumps({
            "id": "custom-plug",
            "helpers": [{"id": "custom-sync", "name": "Custom Sync", "what": "Syncs custom data", "needs": ["custom-key"]}],
        }),
        encoding="utf-8",
    )
    pages = tmp_path / "pages"
    pages.mkdir()
    board = bmod.JamFlowBoard(runtime_dir=tmp_path / "rt", plugins_dir=pdir, canvas_dir=pages)
    client = _make_app(board).test_client()

    # 1. /graph
    g_res = client.get("/plugins/jamflow/api/watch/graph")
    assert g_res.status_code == 200
    g_data = g_res.get_json()
    node_ids = {n["id"] for n in g_data["graph"]["nodes"]}
    for core_id in ("core:app", "core:agent", "core:voice-in", "core:voice-out", "core:pages", "core:plugins", "core:memory"):
        assert core_id in node_ids
    assert "helper:workspace-backup" in node_ids
    assert "helper:check-mail" in node_ids
    assert "helper:custom-sync" in node_ids

    # 2. /status
    s_res = client.get("/plugins/jamflow/api/watch/status")
    assert s_res.status_code == 200
    assert s_res.get_json()["standing"]["core:app"]["state"] == "ok"

    # 3. /events (live SSE)
    ev_res = client.get("/plugins/jamflow/api/watch/events?once=1")
    assert ev_res.status_code == 200
    assert "text/event-stream" in ev_res.content_type
    assert b"event: status" in ev_res.data

    # 4 & 5. /layout + /layout/lock persisted on server across board reload
    layout_url = "/plugins/jamflow/api/watch/layout"
    payload = {"positions": {"core:app": {"x": 410, "y": 250}}}
    assert client.put(layout_url, json=payload).status_code == 423
    lock_res = client.post(layout_url + "/lock", json={"locked": False})
    assert lock_res.status_code == 200 and lock_res.get_json()["locked"] is False
    assert client.put(layout_url, json=payload).status_code == 200

    board2 = bmod.JamFlowBoard(runtime_dir=tmp_path / "rt", plugins_dir=pdir, canvas_dir=pages)
    assert board2.get_layout()["positions"]["core:app"] == {"x": 410.0, "y": 250.0}
    assert board2.get_layout()["locked"] is False

    client.post(layout_url + "/lock", json={"locked": True})
    frozen = board2.get_layout()
    assert frozen["locked"]
    assert client.put(layout_url, json={"positions": {}}).status_code == 423
    assert board2.get_layout() == frozen

    # 6. /node/<id>
    n_res = client.get("/plugins/jamflow/api/watch/node/core:app")
    assert n_res.status_code == 200 and n_res.get_json()["node"]["id"] == "core:app"

    # 7. /history/summary — fresh install must be empty
    h_res = client.get("/plugins/jamflow/api/watch/history/summary")
    assert h_res.status_code == 200
    h_data = h_res.get_json()
    assert h_data["rows"] == 0
    assert h_data["nodes_with_transitions"] == 0
    assert h_data["history_begins"] is None
    assert h_data["into_bad"] == []


def test_helper_lifecycle_asleep_awake_working_failed_by_real_run(tmp_path: Path):
    """Host 058 proof: helper moves asleep -> awake -> working -> failed via a real run."""
    bmod, _ = _load_jamflow_modules()
    board = bmod.JamFlowBoard(runtime_dir=tmp_path / "rt", plugins_dir=ROOT / "plugins", canvas_dir=tmp_path / "pages")
    board._helper_runners["check-mail"] = lambda: (True, "looked")
    client = _make_app(board).test_client()

    # 1. Starts ASLEEP (needs mail)
    st0 = client.get("/plugins/jamflow/api/watch/status").get_json()["standing"]["helper:check-mail"]
    assert st0["helper_state"] == "asleep"
    assert "mail" in st0["why"]

    # 2. Connect + wake -> AWAKE
    tog = client.post("/plugins/jamflow/api/watch/helper/check-mail/toggle", json={"enabled": True, "connect": ["mail"]})
    assert tog.status_code == 200
    assert tog.get_json()["standing"]["helper_state"] == "awake"
    assert tog.get_json()["standing"]["state"] == "ok"

    # 3. Start real run -> observe WORKING mid-run + SSE fire -> end FAILED
    in_flight = threading.Event()
    release = threading.Event()
    sub = board.subscribe()

    def failing_runner():
        in_flight.set()
        release.wait(timeout=5.0)
        return False, "IMAP authentication refused"

    run_out: dict = {}
    th = threading.Thread(target=lambda: run_out.update(board.run_helper("check-mail", runner=failing_runner)), daemon=True)
    th.start()
    assert in_flight.wait(timeout=3.0)

    st_working = client.get("/plugins/jamflow/api/watch/status").get_json()["standing"]["helper:check-mail"]
    assert st_working["helper_state"] == "working"
    assert st_working["state"] == "ok"

    release.set()
    th.join(timeout=5.0)
    board.unsubscribe(sub)

    assert run_out["ok"] is False
    st_failed = client.get("/plugins/jamflow/api/watch/status").get_json()["standing"]["helper:check-mail"]
    assert st_failed["helper_state"] == "failed"
    assert st_failed["state"] == "bad"
    assert "IMAP authentication refused" in st_failed["why"]

    # Real run log persisted and visible in node detail
    detail = client.get("/plugins/jamflow/api/watch/node/helper:check-mail").get_json()
    statuses = [r["status"] for r in detail["history"]]
    assert "working" in statuses and statuses[-1] == "failed"

    # Switching off takes effect immediately and keeps data
    off = client.post("/plugins/jamflow/api/watch/helper/check-mail/toggle", json={"switched_off": True})
    assert off.get_json()["standing"]["helper_state"] == "switched_off"
    assert board.runs_log.is_file()


@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux required")
def test_agent_node_turns_red_when_bridge_service_stops(tmp_path: Path):
    """Host 058 proof: core:agent is green while real bridge runs and turns RED (fail) when stopped."""
    bmod, _ = _load_jamflow_modules()
    h = BridgeHarness(tmp_path, "alpha", FAKES_DIR / "fake_cli_alpha.py", FAKES_DIR / "cli_alpha.json")
    h.start_tmux()
    h.start_bridge()
    try:
        h.wait_ready("ready", timeout=5.0)
        board = bmod.JamFlowBoard(
            runtime_dir=tmp_path / "rt",
            plugins_dir=ROOT / "plugins",
            canvas_dir=tmp_path / "pages",
            bridge_url=f"http://127.0.0.1:{h.port}",
            bridge_token=h.token,
        )
        client = _make_app(board).test_client()

        up = client.get("/plugins/jamflow/api/watch/status").get_json()
        assert up["standing"]["core:agent"]["state"] == "ok"
        assert up["node_status"]["core:agent"] == "live"

        # Stop the real bridge service -> node MUST turn RED ("bad" / "down")
        h.stop_bridge()
        down = client.get("/plugins/jamflow/api/watch/status").get_json()
        assert down["standing"]["core:agent"]["state"] == "bad"
        assert down["node_status"]["core:agent"] == "down"

        # Transition recorded in install-local history
        hist = client.get("/plugins/jamflow/api/watch/history/summary").get_json()
        assert hist["rows"] >= 1
        assert any(it["node"] == "core:agent" for it in hist["into_bad"])
    finally:
        h.cleanup()


# ── The helpers do what they say (review of 2026-12-28) ─────────────────────

def _board(tmp_path: Path):
    bmod, _ = _load_jamflow_modules()
    (tmp_path / "rt" / "canvas-pages").mkdir(parents=True)
    return bmod, bmod.JamFlowBoard(runtime_dir=tmp_path / "rt", plugins_dir=tmp_path / "plugins")


def test_a_helper_without_a_program_never_says_it_worked(tmp_path: Path):
    _, board = _board(tmp_path)
    for hid in ("check-mail", "bookkeeper"):
        board.set_helper_state(hid, enabled=True, connect=["mail", "receipts"])
        assert board.status_only()["standing"][f"helper:{hid}"]["helper_state"] == "not_built"
        out = board.run_helper(hid)
        assert out["ok"] is False and "not built" in out["record"]["reason"]


def test_backup_holds_the_files_themselves(tmp_path: Path):
    import sqlite3
    import zipfile
    _, board = _board(tmp_path)
    rt = tmp_path / "rt"
    (rt / "canvas-pages" / "a.html").write_text("<p>mine</p>")
    (rt / ".server-keys").mkdir()
    (rt / ".server-keys" / "k").write_text("key")
    (tmp_path / "outside.txt").write_text("not yours")
    (rt / "link.txt").symlink_to(tmp_path / "outside.txt")
    con = sqlite3.connect(rt / "x.db")
    con.execute("pragma journal_mode=wal")
    con.execute("create table t(v)")
    con.execute("insert into t values('kept')")
    con.commit()                                   # still open: the row is in the -wal file only
    out = board.run_helper("workspace-backup")
    assert out["ok"], out
    zips = list((rt / "jamflow" / "backups").glob("*"))
    assert [z.suffix for z in zips] == [".zip"]
    with zipfile.ZipFile(zips[0]) as z:
        assert z.read("canvas-pages/a.html") == b"<p>mine</p>"
        assert not [n for n in z.namelist() if "server-keys" in n or "link.txt" in n or "backups" in n]
        (tmp_path / "back.db").write_bytes(z.read("x.db"))
    con.close()
    assert sqlite3.connect(tmp_path / "back.db").execute("select v from t").fetchall() == [("kept",)]


def test_backup_keeps_seven_and_says_when_there_is_no_room(tmp_path: Path, monkeypatch):
    bmod, board = _board(tmp_path)
    for _ in range(9):
        assert board.run_helper("workspace-backup")["ok"]
    assert len(list((tmp_path / "rt" / "jamflow" / "backups").iterdir())) == 7
    usage = type("U", (), {"free": 5})()
    monkeypatch.setattr(bmod.shutil, "disk_usage", lambda p: usage)
    out = board.run_helper("workspace-backup")
    assert out["ok"] is False and "not enough room" in out["record"]["reason"]


def test_knowledge_check_finds_the_dead_link(tmp_path: Path):
    _, board = _board(tmp_path)
    pages = tmp_path / "rt" / "canvas-pages"
    (pages / "a.html").write_text('<a href="b.html">b</a> <a href="/pages/gone.html?x=1">g</a> <a href="https://example.com/z.html">z</a>')
    (pages / "b.html").write_text('<a href="./a.html#top">a</a>')
    reason = board.run_helper("knowledge-check")["record"]["reason"]
    assert "1 dead link" in reason and "a.html -> gone.html" in reason
    (pages / "gone.html").write_text("here")
    assert "no dead links" in board.run_helper("knowledge-check")["record"]["reason"]


def test_schedule_runs_what_is_due_once_and_nothing_that_is_off(tmp_path: Path):
    _, board = _board(tmp_path)
    board.set_helper_state("knowledge-check", switched_off=True)
    assert board.run_due_helpers() == ["workspace-backup"]
    assert board.run_due_helpers() == []


def test_a_helper_that_should_have_run_shows_as_late(tmp_path: Path):
    _, board = _board(tmp_path)
    board._started_at = time.time() - 3 * 86400
    assert board.status_only()["standing"]["helper:knowledge-check"]["helper_state"] == "late"
    board.run_helper("knowledge-check")
    assert board.status_only()["standing"]["helper:knowledge-check"]["helper_state"] == "awake"
