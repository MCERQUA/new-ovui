"""OpenClaw lives entirely in plugins/openclaw; core runs with or without it.

Covers letter 035 PATCH 1:
  * a scan that fails when any core .py file imports or names the add-on
    (app.talk.gateways.openclaw or plugins.openclaw / plugins/openclaw),
  * the full app with plugins/openclaw absent: no OpenClaw warning at startup,
    /, /health/live, a real conversation turn through the tmux plugin + fake
    CLI, the two socket addresses and the admin RPC answer 404 / plain
    "this add-on is not installed",
  * with plugins/openclaw present: both sockets are registered and the admin
    RPC hook/allowlist are the ones the add-on provides.
"""
from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
TESTS_DIR = REPO / "tests"
if str(REPO) not in sys.path:
    sys.path.append(str(REPO))

needs_tmux = pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux required")

CORE_SKIP_TOP = {"tests", "plugins", "tools"}
CORE_SKIP_PARTS = {"__pycache__", ".git", "runtime", "node_modules"}
FORBIDDEN_MODULES = ("app.talk.gateways.openclaw", "plugins.openclaw")
FORBIDDEN_TEXT = (
    "app.talk.gateways.openclaw",
    "plugins.openclaw",
    "plugins/openclaw",
)


def _core_py_files():
    for path in sorted(REPO.rglob("*.py")):
        rel = path.relative_to(REPO)
        if rel.parts and rel.parts[0] in CORE_SKIP_TOP:
            continue
        if any(part in CORE_SKIP_PARTS for part in rel.parts):
            continue
        yield path, rel


def _module_hits(module: str | None, names: list[str] | None = None) -> list[str]:
    hits = []
    module = module or ""
    for forbidden in FORBIDDEN_MODULES:
        if module == forbidden or module.startswith(forbidden + "."):
            hits.append(module)
        if module == forbidden.rsplit(".", 1)[0] and names and forbidden.rsplit(".", 1)[1] in names:
            hits.append(f"{module}.{forbidden.rsplit('.', 1)[1]}")
    return hits


def test_no_core_py_imports_or_names_openclaw_addon():
    offenders = []
    for path, rel in _core_py_files():
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(rel))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    for hit in _module_hits(alias.name):
                        offenders.append(f"{rel}:{node.lineno}: import {hit}")
            elif isinstance(node, ast.ImportFrom):
                names = [alias.name for alias in node.names]
                for hit in _module_hits(node.module, names):
                    offenders.append(f"{rel}:{node.lineno}: from {node.module} import {names}")
        for needle in FORBIDDEN_TEXT:
            if needle in src:
                offenders.append(f"{rel}: names {needle!r}")
    assert not offenders, "core files must not import or name the OpenClaw add-on:\n" + "\n".join(offenders)


def _copy_bundled_plugins_without_openclaw(tmp_path: Path) -> Path:
    bundled = tmp_path / "bundled-plugins"
    bundled.mkdir()
    for entry in (REPO / "plugins").iterdir():
        if not entry.is_dir() or entry.name.startswith(".") or entry.name == "openclaw":
            continue
        shutil.copytree(entry, bundled / entry.name, ignore=shutil.ignore_patterns("__pycache__"))
    return bundled


def _clean_env() -> dict:
    env = dict(os.environ)
    for key in list(env):
        if key.startswith(("CLERK_", "VITE_CLERK_")):
            env.pop(key, None)
    for key in (
        "AGENT_GATEWAY",
        "CANVAS_REQUIRE_AUTH",
        "CLAWDBOT_AUTH_TOKEN",
        "CLAWDBOT_GATEWAY_URL",
        "CLAWDBOT_MEMORY_DB",
        "CLAWDBOT_SESSIONS_DIR",
        "OPENCLAW_GATEWAY",
        "OPENCLAW_GATEWAY_URL",
    ):
        env.pop(key, None)
    env["PYTHONPATH"] = str(REPO)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["RATELIMIT_ENABLED"] = "false"
    return env


def _run_server_script(code: str, env: dict, timeout: int = 120) -> tuple[dict, str, str]:
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    assert proc.returncode == 0, (
        f"server subprocess failed rc={proc.returncode}\n"
        f"stdout tail:\n{proc.stdout[-3000:]}\nstderr tail:\n{proc.stderr[-3000:]}"
    )
    marker = "RESULT_JSON="
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith(marker)]
    assert lines, f"no result marker in stdout:\n{proc.stdout[-2000:]}"
    return json.loads(lines[-1][len(marker):]), proc.stdout, proc.stderr


@needs_tmux
def test_core_app_without_openclaw_folder_starts_and_answers_tmux_turn(tmp_path):
    from test_agent_bridge import BridgeHarness, FAKES_DIR

    harness = BridgeHarness(
        tmp_path / "bridge",
        "alpha",
        FAKES_DIR / "fake_cli_alpha.py",
        FAKES_DIR / "cli_alpha.json",
    )
    (tmp_path / "bridge").mkdir(parents=True, exist_ok=True)
    harness.start_tmux()
    try:
        harness.start_bridge(push_reclaim_s=0.5)
        harness.wait_ready("ready")

        bundled = _copy_bundled_plugins_without_openclaw(tmp_path)
        user_plugins = tmp_path / "user-plugins"
        user_plugins.mkdir()
        env = _clean_env()
        env.update({
            "BUNDLED_PLUGIN_DIR": str(bundled),
            "PLUGIN_DIR": str(user_plugins),
            "AGENT_GATEWAY": "tmux-agent",
            "AGENT_BRIDGE_URL": f"http://127.0.0.1:{harness.port}",
            "AGENT_TOKEN_FILE": str(harness.token_file),
            "OVUI_DB_PATH": str(tmp_path / "usage.db"),
            "CANVAS_PAGES_DIR": str(tmp_path / "canvas-pages"),
        })

        code = r'''
import json, os, sys
import app.main as server
app = server.app
app.config["TESTING"] = True
import app.talk.conversation as conv
conv._tts_generate_b64 = lambda text, **kw: "QUJD"
conv.save_conversation_turn = lambda **kw: None
conv.log_conversation = lambda *a, **kw: None
conv.log_metrics = lambda m: None
client = app.test_client()
out = {}
r = client.get("/")
out["root"] = r.status_code
r = client.get("/health/live")
out["health_live"] = r.status_code
r = client.get("/ws/clawdbot", headers={"Upgrade": "websocket", "Origin": "http://localhost"})
out["ws_clawdbot"] = {"status": r.status_code, "text": r.get_data(as_text=True)[:120]}
r = client.get("/openclaw-ui", headers={"Upgrade": "websocket", "Origin": "http://localhost"})
out["ws_openclaw_ui"] = {"status": r.status_code, "text": r.get_data(as_text=True)[:120]}
r = client.get("/openclaw-ui/")
out["http_openclaw_ui"] = {"status": r.status_code, "text": r.get_data(as_text=True)[:120]}
r = client.post("/api/admin/gateway/rpc", json={"method": "ping", "params": {}})
out["admin_rpc"] = {"status": r.status_code, "json": r.get_json(silent=True), "text": r.get_data(as_text=True)[:2000]}
r = client.post("/api/admin/install/start", json={"url": "https://example.invalid/framework"})
out["admin_install"] = {"status": r.status_code, "json": r.get_json(silent=True), "text": r.get_data(as_text=True)[:2000]}
out["rules"] = sorted(str(rule) for rule in app.url_map.iter_rules()
                     if str(rule) in ("/ws/clawdbot", "/openclaw-ui"))
out["sockets_registered"] = bool(app.extensions.get("openclaw_sockets_registered"))
r = client.post(
    "/api/conversation?stream=1",
    buffered=False,
    json={"message": "hello there", "tts_provider": "groq"},
)
out["conversation_status"] = r.status_code
events = []
for line in r.get_data(as_text=True).splitlines():
    line = line.strip()
    if not line:
        continue
    try:
        events.append(json.loads(line))
    except Exception:
        pass
done = [e for e in events if e.get("type") == "text_done"]
resp = (done[-1].get("response") or "") if done else ""
out["conversation"] = {
    "done": bool(done),
    "has_alpha": "alpha:" in resp,
    "has_message": "hello there" in resp,
    "response_len": len(resp),
}
# asked after an answered turn: before that the agent may still be starting
r = client.get("/api/admin/gateway/status")
out["admin_status"] = {"status": r.status_code, "json": r.get_json(silent=True)}
print("RESULT_JSON=" + json.dumps(out))
sys.stdout.flush()
os._exit(0)
'''
        result, stdout, stderr = _run_server_script(code, env)

        # no OpenClaw warning/log from a core start without the add-on
        log_text = "\n".join(
            ln for ln in (stdout + "\n" + stderr).splitlines()
            if not ln.startswith("RESULT_JSON=")
        ).lower()
        # the pytest tmp path carries the test name; remove it before looking
        # for any OpenClaw mention in startup/request logs.
        for path_text in (str(bundled), str(user_plugins), str(tmp_path)):
            log_text = log_text.replace(path_text.lower(), "<tmp>")
        assert "openclaw" not in log_text, log_text[-3000:]
        assert "clawdbot" not in log_text, log_text[-3000:]

        assert result["root"] == 200
        assert result["health_live"] == 200
        assert result["conversation_status"] == 200
        assert result["conversation"]["done"] is True
        assert result["conversation"]["has_alpha"] is True
        assert result["conversation"]["has_message"] is True

        # both socket addresses answer 404; the exact /openclaw-ui socket
        # fallback is core, and the HTTP proxy route belongs to the add-on
        assert result["sockets_registered"] is False
        assert result["ws_clawdbot"]["status"] == 404
        assert result["ws_openclaw_ui"]["status"] == 404
        assert "this add-on is not installed" in result["ws_openclaw_ui"]["text"]
        assert result["http_openclaw_ui"]["status"] == 404
        assert "openclaw" not in result["http_openclaw_ui"]["text"].lower()
        assert "clawdbot" not in result["http_openclaw_ui"]["text"].lower()

        # the status page still tells the truth about the agent that does answer
        assert result["admin_status"]["status"] == 200, result["admin_status"]
        assert result["admin_status"]["json"]["gateway"] == "tmux-agent"
        assert result["admin_status"]["json"]["connected"] is True, result["admin_status"]
        assert result["admin_status"]["json"]["rpc_gateway"] is None

        # the moved admin routes are gone with the add-on: plain 404, no
        # OpenClaw name in the answer
        for key in ("admin_rpc", "admin_install"):
            assert result[key]["status"] == 404, result[key]
            assert result[key]["json"] is None, result[key]
            assert "openclaw" not in result[key]["text"].lower()
            assert "clawdbot" not in result[key]["text"].lower()
    finally:
        harness.cleanup()


def test_app_with_openclaw_addon_registers_both_sockets_and_rpc_allowlist(tmp_path):
    user_plugins = tmp_path / "user-plugins"
    user_plugins.mkdir()
    env = _clean_env()
    env.update({
        "BUNDLED_PLUGIN_DIR": str(REPO / "plugins"),
        "PLUGIN_DIR": str(user_plugins),
        "AGENT_GATEWAY": "openclaw",
        "OVUI_DB_PATH": str(tmp_path / "usage.db"),
        "CANVAS_PAGES_DIR": str(tmp_path / "canvas-pages"),
    })
    code = r'''
import json, os, sys
import app.main as server
from app.plugins.plugins import get_hook
app = server.app
out = {}
out["rules"] = sorted(str(rule) for rule in app.url_map.iter_rules()
                     if str(rule) in ("/ws/clawdbot", "/openclaw-ui"))
out["sockets_registered"] = bool(app.extensions.get("openclaw_sockets_registered"))
hook = get_hook("admin_gateway_rpc")
out["hook_present"] = hook is not None
if hook is not None:
    out["gateway_id"] = getattr(hook, "RPC_GATEWAY_ID", None)
    out["allowed"] = sorted(getattr(hook, "ALLOWED_RPC_METHODS", []))
    out["has_install_chat"] = callable(getattr(hook, "send_install_chat", None))
    out["has_gateway_rpc"] = callable(getattr(hook, "gateway_rpc", None))
print("RESULT_JSON=" + json.dumps(out))
sys.stdout.flush()
os._exit(0)
'''
    result, _, _ = _run_server_script(code, env)
    assert result["sockets_registered"] is True
    assert result["rules"] == ["/openclaw-ui", "/ws/clawdbot"]
    assert result["hook_present"] is True
    assert result["gateway_id"] == "openclaw"
    assert result["allowed"] == [
        "agent.status",
        "ping",
        "sessions.abort",
        "sessions.history",
        "sessions.list",
        "status",
    ]
    assert result["has_install_chat"] is True
    assert result["has_gateway_rpc"] is True
