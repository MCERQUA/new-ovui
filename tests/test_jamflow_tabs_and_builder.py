"""Tests for JamFlow tabs (Overview, Agents, Machines, Local AI, Alerts, Numbers, Map)
and Flow Builder in plugins/jamflow/.
"""
from __future__ import annotations

import http.server
import importlib.util
import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from flask import Flask, g
from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

PLUGIN_DIR = ROOT / "plugins" / "jamflow"


def _load_jamflow():
    bspec = importlib.util.spec_from_file_location("test_jftb_board", str(PLUGIN_DIR / "board.py"))
    bmod = importlib.util.module_from_spec(bspec)
    bspec.loader.exec_module(bmod)

    rspec = importlib.util.spec_from_file_location("test_jftb_routes", str(PLUGIN_DIR / "routes" / "jamflow.py"))
    rmod = importlib.util.module_from_spec(rspec)
    rspec.loader.exec_module(rmod)
    return bmod, rmod


def _make_app(board, *, clerk_auth: bool = False, user_id: str | None = None) -> Flask:
    _, rmod = _load_jamflow()
    app = Flask(__name__)
    app.config["JAMFLOW_BOARD"] = board
    app.config["CLERK_AUTH_ENABLED"] = clerk_auth

    @app.before_request
    def _inject():
        g.clerk_user_id = user_id

    app.register_blueprint(rmod.jamflow_bp)
    return app


def _make_board(tmp_path: Path, **kwargs):
    bmod, _ = _load_jamflow()
    pages = tmp_path / "rt" / "canvas-pages"
    pages.mkdir(parents=True, exist_ok=True)
    pdir = tmp_path / "plugins"
    pdir.mkdir(parents=True, exist_ok=True)
    return bmod, bmod.JamFlowBoard(
        runtime_dir=tmp_path / "rt",
        plugins_dir=kwargs.pop("plugins_dir", pdir),
        canvas_dir=pages,
        bridge_url=kwargs.pop("bridge_url", ""),
        **kwargs,
    )


class _FakeHealthHandler(http.server.BaseHTTPRequestHandler):
    payload = {"state": "ready", "cli": "demo-cli", "model": "demo-model", "models": [{"name": "local-7b"}]}

    def do_GET(self):
        body = json.dumps(self.payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        return


def _start_fake_http():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _FakeHealthHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def test_tab_endpoints_empty_states_and_real_local_data(tmp_path: Path, monkeypatch):
    for var in ("AGENT_BRIDGE_URL", "STT_API_URL", "SUPERTONIC_API_URL", "LOCAL_LLM_URL", "OLLAMA_HOST", "VLLM_API_URL"):
        monkeypatch.delenv(var, raising=False)

    _, board = _make_board(tmp_path)
    (tmp_path / "rt" / "canvas-pages" / "hello.html").write_text("<h1>Hello</h1>", encoding="utf-8")
    client = _make_app(board).test_client()

    # 1. Overview
    ov = client.get("/plugins/jamflow/api/overview")
    assert ov.status_code == 200
    ov_d = ov.get_json()
    assert ov_d["health"]["total"] >= 10
    assert ov_d["health"]["live"] >= 1
    assert ov_d["alerts"]["count"] == 0
    assert ov_d["machine"]["cpu_cores"] >= 1
    assert ov_d["machine"]["label"] == "This machine"
    assert ov_d["workflows"]["count"] == 0

    # 2. Agents (unconfigured -> clean 1-line empty note)
    ag = client.get("/plugins/jamflow/api/agents")
    assert ag.status_code == 200
    ag_d = ag.get_json()
    assert ag_d["configured"] is False
    assert ag_d["items"] == []
    assert ag_d["empty_note"] == "Connect an agent gateway in Settings to see live agents on this install."

    # 3. Machines (real host/container stdlib data)
    mc = client.get("/plugins/jamflow/api/machines")
    assert mc.status_code == 200
    mc_d = mc.get_json()
    assert mc_d["counts"]["total"] == 1
    node = mc_d["nodes"][0]
    assert node["node"] == "local"
    assert node["cpu_cores"] >= 1
    assert len(node["disks"]) >= 1
    assert node["disks"][0]["total_gb"] > 0

    # 4. Local AI (unconfigured -> clean 1-line empty note)
    ai = client.get("/plugins/jamflow/api/local-ai")
    assert ai.status_code == 200
    ai_d = ai.get_json()
    assert ai_d["configured"] is False
    assert ai_d["items"] == []
    assert ai_d["empty_note"] == "Configure a local model, STT, or TTS endpoint in Settings to see local AI status here."

    # 5. Alerts (all clear on fresh install)
    al = client.get("/plugins/jamflow/api/alerts")
    assert al.status_code == 200
    al_d = al.get_json()
    assert al_d["count"] == 0
    assert al_d["items"] == []
    assert al_d["empty_note"] == "All clear — no active alerts on this install."

    # 6. Numbers (real measured counts)
    num = client.get("/plugins/jamflow/api/numbers")
    assert num.status_code == 200
    num_d = num.get_json()
    assert num_d["pages"]["count"] == 1
    assert num_d["helpers"]["runs_logged"] == 0
    assert len(num_d["hero"]) == 6


def test_agents_local_ai_and_alerts_reflect_live_signals(tmp_path: Path, monkeypatch):
    srv, url = _start_fake_http()
    try:
        monkeypatch.setenv("LOCAL_LLM_URL", url)
        monkeypatch.setenv("STT_API_URL", url)
        _, board = _make_board(tmp_path, bridge_url=url, bridge_token="demo-tok")
        client = _make_app(board).test_client()

        ag = client.get("/plugins/jamflow/api/agents").get_json()
        assert ag["configured"] is True
        assert ag["counts"]["ok"] == 1
        assert ag["items"][0]["name"] == "demo-cli"
        assert ag["items"][0]["model"] == "demo-model"
        assert "demo-tok" not in json.dumps(ag)

        ai = client.get("/plugins/jamflow/api/local-ai").get_json()
        assert ai["configured"] is True
        assert ai["counts"]["ok"] == 2
        assert any("local-7b" in it["models"] for it in ai["items"])

        # Trigger a real helper failure -> appears immediately in /api/alerts
        board.run_helper("knowledge-check", runner=lambda: (False, "simulated check failure"))
        al = client.get("/plugins/jamflow/api/alerts").get_json()
        assert al["count"] >= 1
        assert any(it["id"] == "helper:knowledge-check" and it["helper_state"] == "failed" for it in al["items"])
        assert al["empty_note"] == ""
    finally:
        srv.shutdown()
        srv.server_close()


def test_new_endpoints_enforce_admin_auth_gate(tmp_path: Path, monkeypatch):
    _, board = _make_board(tmp_path)
    import app.people.auth as auth_mod
    monkeypatch.setattr(auth_mod, "_ADMIN_USER_IDS", {"admin_1"})

    c_anon = _make_app(board, clerk_auth=True, user_id=None).test_client()
    c_user = _make_app(board, clerk_auth=True, user_id="voice_user").test_client()
    c_admin = _make_app(board, clerk_auth=True, user_id="admin_1").test_client()

    for path in (
        "/plugins/jamflow/api/overview",
        "/plugins/jamflow/api/agents",
        "/plugins/jamflow/api/machines",
        "/plugins/jamflow/api/local-ai",
        "/plugins/jamflow/api/alerts",
        "/plugins/jamflow/api/numbers",
        "/plugins/jamflow/api/builder/catalog",
        "/plugins/jamflow/api/builder/workflows",
    ):
        assert c_anon.get(path).status_code == 401
        assert c_user.get(path).status_code == 403
        assert c_admin.get(path).status_code == 200


def test_builder_catalog_crud_persistence_and_safe_execution(tmp_path: Path):
    bmod, board = _make_board(tmp_path)
    pages = tmp_path / "rt" / "canvas-pages"
    (pages / "index.html").write_text('<a href="ok.html">ok</a>', encoding="utf-8")
    (pages / "ok.html").write_text("<p>fine</p>", encoding="utf-8")
    client = _make_app(board).test_client()

    # Catalog includes triggers, checks, helpers, core nodes, actions
    cat = client.get("/plugins/jamflow/api/builder/catalog")
    assert cat.status_code == 200
    type_ids = {t["id"] for t in cat.get_json()["types"]}
    assert {"trigger:manual", "check:health", "check:resources", "helper:knowledge-check", "core:app", "action:summary"} <= type_ids

    # Create workflow
    wf_payload = {
        "name": "Daily Install Check",
        "nodes": [
            {"id": "n1", "type": "trigger:manual", "label": "Start", "x": 40, "y": 80, "params": {"label": "go"}},
            {"id": "n2", "type": "check:health", "label": "Health", "x": 260, "y": 80, "params": {}},
            {"id": "n3", "type": "helper:knowledge-check", "label": "Knowledge Check", "x": 480, "y": 80, "params": {}},
            {"id": "n4", "type": "action:summary", "label": "Summary", "x": 700, "y": 80, "params": {"title": "Result"}},
        ],
        "edges": [
            {"id": "e1", "from": ["n1", "out"], "to": ["n2", "in"]},
            {"id": "e2", "from": ["n2", "out"], "to": ["n3", "in"]},
            {"id": "e3", "from": ["n3", "out"], "to": ["n4", "in"]},
        ],
    }
    created = client.post("/plugins/jamflow/api/builder/workflows", json=wf_payload)
    assert created.status_code == 201
    wf_id = created.get_json()["workflow"]["id"]

    # Update workflow
    wf_payload["name"] = "Daily Install Check v2"
    updated = client.put(f"/plugins/jamflow/api/builder/workflows/{wf_id}", json=wf_payload)
    assert updated.status_code == 200
    assert updated.get_json()["workflow"]["name"] == "Daily Install Check v2"

    # Run workflow (executes real knowledge-check helper!)
    run_res = client.post(f"/plugins/jamflow/api/builder/workflows/{wf_id}/run")
    assert run_res.status_code == 200
    run_data = run_res.get_json()["run"]
    assert run_data["status"] == "ok"
    assert [s["node_id"] for s in run_data["steps"]] == ["n1", "n2", "n3", "n4"]
    assert "no dead links" in run_data["steps"][2]["output"]["reason"]

    # Persistence across fresh JamFlowBoard instance
    board2 = bmod.JamFlowBoard(runtime_dir=tmp_path / "rt", plugins_dir=tmp_path / "plugins", canvas_dir=pages)
    listed = board2.list_workflows()
    assert len(listed) == 1 and listed[0]["id"] == wf_id
    loaded = board2.get_workflow(wf_id)
    assert loaded is not None and len(loaded["runs"]) == 1

    # Negative controls: invalid wf_id rejected, cycles rejected, unbuilt helper fails honestly
    assert client.get("/plugins/jamflow/api/builder/workflows/..bad").status_code == 400
    cyc = client.post("/plugins/jamflow/api/builder/workflows", json={
        "name": "Cycle Test",
        "nodes": [
            {"id": "a", "type": "check:health", "x": 10, "y": 10},
            {"id": "b", "type": "check:alerts", "x": 200, "y": 10},
        ],
        "edges": [
            {"id": "e1", "from": ["a", "out"], "to": ["b", "in"]},
            {"id": "e2", "from": ["b", "out"], "to": ["a", "in"]},
        ],
    }).get_json()["workflow"]["id"]
    assert client.post(f"/plugins/jamflow/api/builder/workflows/{cyc}/run").status_code == 400

    unbuilt = client.post("/plugins/jamflow/api/builder/workflows", json={
        "name": "Unbuilt Helper Test",
        "nodes": [{"id": "u1", "type": "helper:bookkeeper", "x": 10, "y": 10}],
        "edges": [],
    }).get_json()["workflow"]["id"]
    unbuilt_run = client.post(f"/plugins/jamflow/api/builder/workflows/{unbuilt}/run").get_json()["run"]
    assert unbuilt_run["status"] == "failed"
    assert "not built" in unbuilt_run["steps"][0]["output"]["reason"]


def test_ui_assets_topbar_markup_and_js_syntax(tmp_path: Path):
    _, board = _make_board(tmp_path)
    client = _make_app(board).test_client()

    html = client.get("/plugins/jamflow/").get_data(as_text=True)
    for dom_id in (
        'id="sw-tab-overview"',
        'id="mode-ops"',
        'id="sw-tab-resources"',
        'id="mode-gpu"',
        'id="sw-tab-alerts"',
        'id="sw-alerts-badge"',
        'id="mode-kpi"',
        'id="mode-watch"',
        'id="mode-run"',
    ):
        assert dom_id in html, f"missing {dom_id} in index.html"

    for asset in ("tabs.css", "tabs.js", "builder.js", "watch.js", "watch-views.js"):
        assert client.get(f"/plugins/jamflow/ui/{asset}").status_code == 200
    assert client.get("/plugins/jamflow/ui/not-allowed.js").status_code == 404

    if shutil.which("node"):
        for js_name in ("tabs.js", "builder.js", "watch.js", "watch-views.js"):
            proc = subprocess.run(
                ["node", "--check", str(PLUGIN_DIR / "ui" / js_name)],
                capture_output=True,
                text=True,
                check=False,
            )
            assert proc.returncode == 0, f"node --check failed for {js_name}: {proc.stderr}"


def test_playwright_click_all_tabs_and_builder_zero_errors(tmp_path: Path, monkeypatch):
    pw = pytest.importorskip("playwright.sync_api")
    for var in ("AGENT_BRIDGE_URL", "STT_API_URL", "SUPERTONIC_API_URL", "LOCAL_LLM_URL", "OLLAMA_HOST", "VLLM_API_URL"):
        monkeypatch.delenv(var, raising=False)

    _, board = _make_board(tmp_path)
    (tmp_path / "rt" / "canvas-pages" / "welcome.html").write_text("<h1>Welcome</h1>", encoding="utf-8")
    app = _make_app(board)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    port = server.server_port
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()

    console_errors: list[str] = []
    page_errors: list[str] = []
    try:
        with pw.sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: page_errors.append(str(e)))

            page.goto(f"http://127.0.0.1:{port}/plugins/jamflow/", wait_until="networkidle")

            # 1. Overview (default)
            page.wait_for_selector("#sw-page h2:has-text('Overview')", timeout=8000)
            assert "This Machine" in page.inner_text("#sw-page")

            # 2. Agents
            page.click("#mode-ops")
            page.wait_for_selector("#ops-page h2:has-text('Agents')", timeout=8000)
            assert "Connect an agent gateway in Settings" in page.inner_text("#ops-page")

            # 3. Machines
            page.click("#sw-tab-resources")
            page.wait_for_selector("#sw-page h2:has-text('Machines')", timeout=8000)
            assert "This machine" in page.inner_text("#sw-page")

            # 4. Local AI
            page.click("#mode-gpu")
            page.wait_for_selector("#gpu-page h2:has-text('Local AI')", timeout=8000)
            assert "Configure a local model, STT, or TTS endpoint" in page.inner_text("#gpu-page")

            # 5. Alerts
            page.click("#sw-tab-alerts")
            page.wait_for_selector("#sw-page h2:has-text('Alerts')", timeout=8000)
            assert "All clear" in page.inner_text("#sw-page")

            # 6. Numbers
            page.click("#mode-kpi")
            page.wait_for_selector("#kpi-hero .hero-tile", timeout=8000)
            assert "live nodes" in page.inner_text("#kpi-hero").lower()

            # 7. Map
            page.click("#mode-watch")
            page.wait_for_selector("body.watch-mode #canvas .wnode", timeout=8000)
            assert page.locator("#canvas .wnode").count() >= 7

            # 8. Builder — save & run workflow end-to-end
            page.click("#mode-run")
            page.wait_for_selector("body.builder-mode #library .lib-item", timeout=8000)
            page.fill("#wf-name", "Browser E2E Check")
            page.click("#btn-run")
            page.wait_for_function(
                "() => (document.querySelector('#drawer-log')?.textContent || '').includes('Finished: ok')",
                timeout=8000,
            )

            browser.close()
    finally:
        server.shutdown()
        time.sleep(0.05)

    assert console_errors == [], f"Console errors: {console_errors}"
    assert page_errors == [], f"Page errors: {page_errors}"


def test_builder_scheduled_workflow_execution_and_api(tmp_path: Path):
    """Saved workflow with enabled trigger:schedule runs automatically via board.run_due_helpers(),
    respects next_run_ts, skips disabled/invalid schedules, and exposes schedule metadata via API."""
    bmod, board = _make_board(tmp_path)
    # Turn off built-in helpers so we only observe scheduled workflow execution
    board.set_helper_state("workspace-backup", switched_off=True)
    board.set_helper_state("knowledge-check", switched_off=True)
    client = _make_app(board).test_client()

    # Catalog advertises real Schedule block with every_minutes + enabled + note
    cat = client.get("/plugins/jamflow/api/builder/catalog").get_json()
    sched_block = next(t for t in cat["types"] if t["id"] == "trigger:schedule")
    assert sched_block["name"] == "Schedule"
    param_names = {p["name"] for p in sched_block["params"]}
    assert {"every_minutes", "enabled", "note"} <= param_names

    # 1. Enabled scheduled workflow (every 15 minutes)
    enabled_payload = {
        "name": "Scheduled Health Watch",
        "nodes": [
            {
                "id": "n1",
                "type": "trigger:schedule",
                "label": "Schedule",
                "x": 60,
                "y": 110,
                "params": {"every_minutes": 15, "enabled": True, "note": "Every 15m check"},
            },
            {"id": "n2", "type": "check:health", "label": "Check Install Health", "x": 310, "y": 110, "params": {}},
            {"id": "n3", "type": "action:summary", "label": "Build Status Summary", "x": 560, "y": 110, "params": {"title": "Scheduled"}},
        ],
        "edges": [
            {"id": "e1", "from": ["n1", "out"], "to": ["n2", "in"]},
            {"id": "e2", "from": ["n2", "out"], "to": ["n3", "in"]},
        ],
    }
    res_en = client.post("/plugins/jamflow/api/builder/workflows", json=enabled_payload)
    assert res_en.status_code == 201
    wf_en_id = res_en.get_json()["workflow"]["id"]

    # 2. Disabled scheduled workflow (negative control)
    disabled_payload = {
        "name": "Paused Schedule Flow",
        "nodes": [
            {
                "id": "n1",
                "type": "trigger:schedule",
                "label": "Schedule",
                "x": 60,
                "y": 110,
                "params": {"every_minutes": 15, "enabled": False, "note": "paused"},
            },
            {"id": "n2", "type": "check:health", "label": "Health", "x": 310, "y": 110, "params": {}},
        ],
        "edges": [{"id": "e1", "from": ["n1", "out"], "to": ["n2", "in"]}],
    }
    res_dis = client.post("/plugins/jamflow/api/builder/workflows", json=disabled_payload)
    assert res_dis.status_code == 201
    wf_dis_id = res_dis.get_json()["workflow"]["id"]

    # 3. Invalid interval (< 5 min) scheduled workflow (negative control)
    too_fast_payload = {
        "name": "Invalid Fast Schedule",
        "nodes": [
            {
                "id": "n1",
                "type": "trigger:schedule",
                "label": "Schedule",
                "x": 60,
                "y": 110,
                "params": {"every_minutes": 2, "enabled": True, "note": "too fast"},
            },
            {"id": "n2", "type": "check:health", "label": "Health", "x": 310, "y": 110, "params": {}},
        ],
        "edges": [{"id": "e1", "from": ["n1", "out"], "to": ["n2", "in"]}],
    }
    res_fast = client.post("/plugins/jamflow/api/builder/workflows", json=too_fast_payload)
    assert res_fast.status_code == 201
    wf_fast_id = res_fast.get_json()["workflow"]["id"]

    # First tick via board.run_due_helpers() -> ONLY enabled valid workflow runs
    t0 = time.time()
    ran1 = board.run_due_helpers()
    assert f"workflow:{wf_en_id}" in ran1
    assert f"workflow:{wf_dis_id}" not in ran1
    assert f"workflow:{wf_fast_id}" not in ran1

    # Inspect via GET /workflows/<id> and GET /workflows list
    item = client.get(f"/plugins/jamflow/api/builder/workflows/{wf_en_id}").get_json()
    assert len(item["runs"]) == 1
    assert item["runs"][0]["status"] == "ok"
    sched = item["schedule"]
    assert sched["enabled"] is True
    assert sched["every_s"] == 900
    assert sched["last_status"] == "ok"
    assert isinstance(sched["last_run_ts"], str) and sched["last_run_ts"].endswith("Z")
    assert isinstance(sched["next_run_ts"], str) and sched["next_run_ts"].endswith("Z")
    assert sched["next_run_ts"] > sched["last_run_ts"]

    listed = client.get("/plugins/jamflow/api/builder/workflows").get_json()["workflows"]
    by_id = {w["id"]: w for w in listed}
    assert by_id[wf_en_id]["schedule"]["last_run_ts"] == sched["last_run_ts"]
    assert by_id[wf_en_id]["schedule"]["next_run_ts"] == sched["next_run_ts"]
    assert by_id[wf_dis_id]["schedule"]["enabled"] is False
    assert by_id[wf_dis_id]["schedule"]["last_run_ts"] is None

    # Immediate second call does NOT re-run before next_run_ts
    ran2 = board.run_due_helpers()
    assert f"workflow:{wf_en_id}" not in ran2
    assert len(client.get(f"/plugins/jamflow/api/builder/workflows/{wf_en_id}").get_json()["runs"]) == 1

    # Advance time past next_run_ts -> triggers the second scheduled run
    be_spec = importlib.util.spec_from_file_location("test_be_sched", str(PLUGIN_DIR / "builder_engine.py"))
    be_mod = importlib.util.module_from_spec(be_spec)
    be_spec.loader.exec_module(be_mod)
    ran3 = be_mod.run_due_scheduled_workflows(board, now=t0 + 905)
    assert ran3 == [wf_en_id]

    item2 = client.get(f"/plugins/jamflow/api/builder/workflows/{wf_en_id}").get_json()
    assert len(item2["runs"]) == 2
    assert item2["schedule"]["last_run_ts"] > sched["last_run_ts"]
    assert item2["schedule"]["next_run_ts"] > sched["next_run_ts"]

    # Disabled workflow still never ran
    assert client.get(f"/plugins/jamflow/api/builder/workflows/{wf_dis_id}").get_json()["runs"] == []


def test_playwright_builder_schedule_card_and_svg_icons(tmp_path: Path, monkeypatch):
    """Playwright Chromium check: Schedule block renders Last run + Next run on canvas and inspector,
    and SVG icons replace all 3-letter acronym badges in both library and node headers with 0 errors."""
    pw = pytest.importorskip("playwright.sync_api")
    for var in ("AGENT_BRIDGE_URL", "STT_API_URL", "SUPERTONIC_API_URL", "LOCAL_LLM_URL", "OLLAMA_HOST", "VLLM_API_URL"):
        monkeypatch.delenv(var, raising=False)

    _, board = _make_board(tmp_path)
    board.set_helper_state("workspace-backup", switched_off=True)
    board.set_helper_state("knowledge-check", switched_off=True)
    (tmp_path / "rt" / "canvas-pages" / "home.html").write_text("<h1>Home</h1>", encoding="utf-8")

    # Pre-create a scheduled workflow and run it via the real scheduler so Last run + Next run are populated
    wf, _ = board.create_workflow({
        "name": "Hourly Health Patrol",
        "nodes": [
            {
                "id": "n1",
                "type": "trigger:schedule",
                "label": "Schedule",
                "x": 50,
                "y": 95,
                "params": {"every_minutes": 60, "enabled": True, "note": "Hourly check"},
            },
            {"id": "n2", "type": "check:health", "label": "Check Install Health", "x": 300, "y": 95, "params": {}},
            {"id": "n3", "type": "check:resources", "label": "Check Machine Resources", "x": 550, "y": 60, "params": {}},
            {"id": "n4", "type": "action:summary", "label": "Build Status Summary", "x": 550, "y": 195, "params": {"title": "Hourly Report"}},
        ],
        "edges": [
            {"id": "e1", "from": ["n1", "out"], "to": ["n2", "in"]},
            {"id": "e2", "from": ["n2", "out"], "to": ["n3", "in"]},
            {"id": "e3", "from": ["n2", "out"], "to": ["n4", "in"]},
        ],
    })
    ran = board.run_due_helpers()
    assert f"workflow:{wf['id']}" in ran

    app = _make_app(board)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    port = server.server_port
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()

    console_errors: list[str] = []
    page_errors: list[str] = []
    try:
        with pw.sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: page_errors.append(str(e)))

            page.goto(f"http://127.0.0.1:{port}/plugins/jamflow/#run", wait_until="networkidle")
            page.wait_for_selector("body.builder-mode #library .lib-item .ic svg.blk-ic", timeout=8000)
            page.wait_for_selector("#canvas .bnode[data-id='n1'] .bnode-sched", timeout=8000)

            # Verify Schedule card shows Last run and Next run on canvas
            sched_text = page.inner_text("#canvas .bnode[data-id='n1']")
            assert "Last run" in sched_text, f"Missing 'Last run' on Schedule card: {sched_text}"
            assert "Next run" in sched_text, f"Missing 'Next run' on Schedule card: {sched_text}"
            assert "Never" not in sched_text, f"Schedule card did not populate last run timestamp: {sched_text}"

            # Select Schedule node -> verify inspector also shows Last run & Next run + schedule params
            page.click("#canvas .bnode[data-id='n1'] .node-head")
            page.wait_for_selector("#inspector-body .b-sched-box", timeout=5000)
            insp_text = page.inner_text("#inspector-body")
            assert "Last run" in insp_text and "Next run" in insp_text

            # Verify SVG icons exist on EVERY library item and EVERY canvas node header, with ZERO letter badges
            acronyms = {"TRG", "CLK", "CHK", "SYS", "ALT", "SUM", "LOG", "HLP", "COR", "BLK"}
            lib_ics = page.locator("#library .lib-item .ic")
            assert lib_ics.count() >= 10
            for i in range(lib_ics.count()):
                ic = lib_ics.nth(i)
                assert ic.locator("svg.blk-ic").count() == 1
                assert ic.inner_text().strip() == ""
                assert ic.inner_text().strip().upper() not in acronyms

            node_ics = page.locator("#canvas .bnode .node-head .ic")
            assert node_ics.count() == 4
            for i in range(node_ics.count()):
                ic = node_ics.nth(i)
                assert ic.locator("svg.blk-ic").count() == 1
                assert ic.inner_text().strip() == ""

            browser.close()
    finally:
        server.shutdown()
        time.sleep(0.05)

    assert console_errors == [], f"Console errors: {console_errors}"
    assert page_errors == [], f"Page errors: {page_errors}"


# ── Host 2026-12-29-009: notices on the board page ───────────────────────────

def _seed_two_notices(board, bmod, monkeypatch):
    monkeypatch.setattr(bmod, "_utc_now", lambda: "2026-12-29T03:00:00Z")
    assert board._helper_context("reminders").notify(
        '<b id="notice-bold">bold</b><img src=x onerror="window.__xss=1">'
    ) is True
    monkeypatch.setattr(bmod, "_utc_now", lambda: "2026-12-29T04:00:00Z")
    assert board._helper_context("knowledge-check").notify("A newer notice") is True


def test_overview_api_serves_notices_with_helper_name(tmp_path: Path, monkeypatch):
    bmod, board = _make_board(tmp_path)
    _seed_two_notices(board, bmod, monkeypatch)
    client = _make_app(board).test_client()
    ov = client.get("/plugins/jamflow/api/overview").get_json()
    assert isinstance(ov.get("notices"), list)
    assert [n["text"] for n in ov["notices"]] == [
        '<b id="notice-bold">bold</b><img src=x onerror="window.__xss=1">',
        "A newer notice",
    ]
    assert ov["notices"][0]["helper_name"] == "Reminders and promises"
    assert ov["notices"][1]["helper_name"] == "Knowledge check"


def test_playwright_overview_notice_list_newest_first_as_text_in_reader_timezone(
    tmp_path: Path, monkeypatch
):
    pw = pytest.importorskip("playwright.sync_api")
    for var in ("AGENT_BRIDGE_URL", "STT_API_URL", "SUPERTONIC_API_URL", "LOCAL_LLM_URL", "OLLAMA_HOST", "VLLM_API_URL"):
        monkeypatch.delenv(var, raising=False)
    bmod, board = _make_board(tmp_path)
    app = _make_app(board)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    port = server.server_port
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()

    console_errors: list[str] = []
    page_errors: list[str] = []
    try:
        with pw.sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": 1440, "height": 900}, timezone_id="Europe/Amsterdam"
            )
            page = context.new_page()
            page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: page_errors.append(str(e)))

            page.goto(f"http://127.0.0.1:{port}/plugins/jamflow/", wait_until="networkidle")
            page.wait_for_selector("#sw-page h2:has-text('Overview')", timeout=8000)
            # Empty notice list shows nothing at all.
            assert page.locator("#jf-notices").count() == 0
            assert page.locator("#sw-page h3", has_text="Notices").count() == 0

            _seed_two_notices(board, bmod, monkeypatch)
            page.reload(wait_until="networkidle")
            page.wait_for_selector("#jf-notices li", timeout=8000)

            items = page.locator("#jf-notices li")
            assert items.count() == 2
            newest = items.nth(0).inner_text()
            oldest = items.nth(1).inner_text()
            assert "A newer notice" in newest
            assert "Knowledge check" in newest
            assert "Reminders and promises" in oldest
            assert '<b id="notice-bold">bold</b><img src=x onerror="window.__xss=1">' in oldest
            # Text is set as text, never as HTML.
            assert page.locator("#jf-notices b#notice-bold").count() == 0
            assert page.locator("#jf-notices img").count() == 0
            assert page.evaluate("() => window.__xss || null") is None

            expected = page.evaluate(
                """ts => new Date(ts).toLocaleString(undefined,
                    {year:'numeric', month:'2-digit', day:'2-digit',
                     hour:'2-digit', minute:'2-digit', hour12:false})""",
                "2026-12-29T04:00:00Z",
            )
            assert expected in newest
            assert "05:00" in newest  # Europe/Amsterdam winter is UTC+1
            browser.close()
    finally:
        server.shutdown()
        time.sleep(0.05)

    assert console_errors == [], f"Console errors: {console_errors}"
    assert page_errors == [], f"Page errors: {page_errors}"


IMPORT_URL = "/plugins/jamflow/api/builder/import/image"
WRITE = {"X-JamFlow-Write": "1"}


def _diagram_png():
    from io import BytesIO
    from PIL import Image, ImageDraw

    picture = Image.new("RGB", (360, 80), "white")
    draw = ImageDraw.Draw(picture)
    draw.rectangle((10, 10, 130, 70), outline="black")
    draw.text((30, 30), "Schedule", fill="black")
    draw.line((130, 40, 230, 40), fill="black")
    draw.rectangle((230, 10, 350, 70), outline="black")
    draw.text((245, 30), "Custom action", fill="black")
    data = BytesIO()
    picture.save(data, "PNG")
    return data.getvalue()


def _diagram_answer():
    return json.dumps({
        "id": "existing", "name": "Diagram",
        "nodes": [
            {"id": "start", "type": "trigger:schedule", "label": "Schedule",
             "params": {"enabled": True, "every_minutes": 5}},
            {"id": "next", "type": "helper:knowledge-check", "label": "<b>Custom</b>",
             "params": {"command": "unexpected"}},
        ],
        "edges": [{"from": "start", "to": "next"}, {"from": "missing", "to": "start"}],
    })


def test_builder_picture_vision_and_safe_persistence(tmp_path, monkeypatch):
    from app.talk import vision

    _, board = _make_board(tmp_path)
    board.create_workflow({"id": "existing", "name": "Original"})
    client = _make_app(board).test_client()
    calls = []

    def vision_reply(image, mime, prompt, model):
        calls.append((image, mime, prompt))
        return "```json\n" + _diagram_answer() + "\n```"

    monkeypatch.setattr(vision, "_gemini_vision", vision_reply)
    monkeypatch.setattr(vision, "_get_vision_model", lambda: ("test", "test"))
    response = client.post(IMPORT_URL, data=_diagram_png(), content_type="image/png", headers=WRITE)
    assert response.status_code == 201
    assert len(calls) == 1 and calls[0][0].startswith("/9j/") and calls[0][1] == "image/jpeg"
    assert "check:health" in calls[0][2]
    result = response.get_json()
    assert result["placeholders"] == result["skipped_links"] == 1
    saved = board.get_workflow(result["workflow"]["id"])
    assert saved["runs"] == [] and not saved["schedule"]["enabled"]
    assert board.get_workflow("existing")["workflow"]["name"] == "Original"
    assert saved["workflow"]["nodes"][1]["params"] == {}
    assert saved["workflow"]["nodes"][1]["type"] == "note:unmapped"
    assert [(e["from"], e["to"]) for e in saved["workflow"]["edges"]] == [(["n1", "out"], ["n2", "in"])]
    monkeypatch.setattr(board, "run_helper", lambda *_: pytest.fail("imported helper executed"))
    assert board.run_workflow(saved["workflow"]["id"])["steps"][1]["status"] == "warn"


def test_builder_picture_rejects_invalid_input(tmp_path, monkeypatch):
    from plugins.jamflow import picture_import

    _, board = _make_board(tmp_path)
    client = _make_app(board).test_client()
    locked = _make_app(board, clerk_auth=True).test_client()
    png = _diagram_png()
    def post(data):
        return client.post(IMPORT_URL, data=data, content_type="image/png", headers=WRITE)

    monkeypatch.setattr(picture_import, "read_diagram", lambda *_: pytest.fail("invalid file sent"))
    assert locked.post(IMPORT_URL, data=png, content_type="image/png", headers=WRITE).status_code == 401
    assert client.post(IMPORT_URL, data=png, content_type="image/png").status_code == 403
    assert client.post(IMPORT_URL, data=png, content_type="image/svg+xml", headers=WRITE).status_code == 415
    assert post(b"invalid").status_code == 400
    assert post(png[:20]).status_code == 400
    with monkeypatch.context() as patch:
        patch.setattr(picture_import, "MAX_PIXELS", 1)
        assert post(png).status_code == 400
        patch.setattr(picture_import, "MAX_PICTURE_BYTES", 1)
        assert post(png).status_code == 413
    for answer in ("invalid", "[]", "{}", '{"nodes":[]}', '{"nodes":[{"id":"a"},{"id":"a"}]}'):
        monkeypatch.setattr(picture_import, "read_diagram", lambda _, value=answer: value)
        assert post(png).status_code == 422

    def unavailable(_):
        raise RuntimeError("private upstream details")

    monkeypatch.setattr(picture_import, "read_diagram", unavailable)
    failure = post(png)
    assert failure.status_code == 503 and b"private" not in failure.data
    assert board.list_workflows() == []


def test_playwright_builder_saved_runs_and_picture(tmp_path, monkeypatch):
    from plugins.jamflow import picture_import

    pw = pytest.importorskip("playwright.sync_api")
    _, board = _make_board(tmp_path)
    wf, _ = board.create_workflow({
        "name": "Saved runs", "nodes": [
            {"id": "a", "type": "action:log", "label": "Note", "params": {"message": "first output"}},
        ],
    })
    first = board.run_workflow(wf["id"])
    wf["nodes"][0]["params"]["message"] = "second output"
    board.update_workflow(wf["id"], wf)
    second = board.run_workflow(wf["id"])
    monkeypatch.setattr(picture_import, "read_diagram", lambda _: _diagram_answer())
    server = make_server("127.0.0.1", 0, _make_app(board), threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    errors = []
    try:
        with pw.sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(6000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{server.server_port}/plugins/jamflow/#run")
            page.wait_for_selector("#canvas .bnode")
            assert page.input_value("#run-history") == second["run_id"]
            page.select_option("#run-history", first["run_id"])
            assert first["run_id"] in page.inner_text("#drawer-log")
            page.click(".dtab[data-tab=output]")
            assert "first output" in page.inner_text("#drawer-output")
            page.click("#canvas .bnode .nm")
            assert "first output" in page.input_value("#inspector-body textarea")
            page.select_option("#run-history", second["run_id"])
            assert "second output" in page.input_value("#inspector-body textarea")
            assert "second output" in page.inner_text("#drawer-output")
            assert len(board.get_workflow(wf["id"])["runs"]) == 2

            page.on("dialog", lambda dialog: dialog.accept())
            with page.expect_file_chooser() as picker:
                page.click("#btn-import-picture")
            picker.value.set_files({"name": "diagram.png", "mimeType": "image/png", "buffer": _diagram_png()})
            page.wait_for_selector("#canvas .unmapped")
            assert page.input_value("#wf-name") == "Diagram (imported)"
            assert page.is_disabled("#run-history")
            assert "second output" not in page.inner_text("#drawer-output")
            assert page.inner_text(".unmapped .nm") == "<b>Custom</b>"
            assert page.inner_text(".bnode-sched-pill").endswith("Off")
            page.click(".unmapped .nm")
            page.select_option("#b-replace", "check:health")
            assert page.locator(".unmapped").count() == 0
            page.click("#btn-new")
            assert page.is_disabled("#run-history")
            assert errors == []
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
