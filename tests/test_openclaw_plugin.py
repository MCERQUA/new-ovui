"""OpenClaw is an add-on gateway plugin (plugins/openclaw), not core.

Proof:
  1. services/gateways/openclaw.py is gone; plugins/openclaw/{plugin.json,gateway.py}
     is a gateway plugin like plugins/tmux-agent.
  2. No file under services/ or routes/ imports the old openclaw module or the
     plugins.openclaw add-on.
  3. gateway_manager never imports or registers OpenClaw: DEFAULT_GATEWAY_ID comes
     from AGENT_GATEWAY else 'tmux-agent', and a missing chosen gateway is named
     in the error instead of silently falling back to another gateway.
  4. The app starts with plugins/openclaw missing and answers a turn through a
     small fake gateway plugin.
  5. The app starts with plugins/openclaw present and gateway_manager finds it as
     a plugin.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import os
import queue
import subprocess
import sys
import types
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PLUGIN_DIR = REPO / "plugins" / "openclaw"
OLD_MODULE = REPO / "services" / "gateways" / "openclaw.py"
if str(REPO) not in sys.path:
    sys.path.append(str(REPO))

from app.talk.gateways.base import GatewayBase  # noqa: E402


def _write_fake_plugin(plugins_dir: Path, plugin_id: str = "fake-gateway") -> None:
    pdir = plugins_dir / plugin_id
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "plugin.json").write_text(json.dumps({
        "id": plugin_id,
        "name": "Fake Gateway",
        "version": "1.0.0",
        "provides": "gateway",
        "gateway_class": "FakeGateway",
        "requires_env": [],
        "description": "Small stand-in gateway for tests.",
    }))
    (pdir / "gateway.py").write_text(
        "from app.talk.gateways.base import GatewayBase\n"
        "\n"
        "class FakeGateway(GatewayBase):\n"
        f"    gateway_id = {plugin_id!r}\n"
        "    persistent = False\n"
        "\n"
        "    def is_configured(self):\n"
        "        return True\n"
        "\n"
        "    def stream_to_queue(self, event_queue, message, session_key,\n"
        "                        captured_actions=None, **kwargs):\n"
        "        if captured_actions is None:\n"
        "            captured_actions = []\n"
        "        event_queue.put({'type': 'delta', 'text': 'fake answer'})\n"
        "        event_queue.put({'type': 'text_done', 'response': 'fake answer',\n"
        "                         'actions': captured_actions})\n"
    )


def _drain(q: queue.Queue) -> list[dict]:
    items = []
    while True:
        try:
            items.append(q.get_nowait())
        except queue.Empty:
            return items


@pytest.fixture
def restore_sys_modules():
    before = set(sys.modules)
    yield
    for name in sorted(set(sys.modules) - before):
        if name == "plugins" or name.startswith("plugins."):
            sys.modules.pop(name, None)


def _load_fresh_manager(monkeypatch, plugins_dir: Path):
    import app.talk.gateway_manager as gm_mod
    monkeypatch.setattr(gm_mod, "_PLUGINS_DIR", plugins_dir)
    mgr = gm_mod.GatewayManager()
    # Old startup registered built-in gateways before scanning plugins; the new
    # manager has no built-in loader. Call it when present so this test is red
    # on the old state too.
    if hasattr(mgr, "_load_builtin_gateways"):
        mgr._load_builtin_gateways()
    mgr._load_plugins()
    return gm_mod, mgr


def _importers_of_old_path():
    importers = {}
    for folder in ("services", "routes"):
        for path in sorted((REPO / folder).rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            lines = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name == "app.talk.gateways.openclaw" or alias.name.startswith(
                            "app.talk.gateways.openclaw."
                        ):
                            lines.append(node.lineno)
                elif isinstance(node, ast.ImportFrom) and node.module and (
                    node.module == "app.talk.gateways.openclaw"
                    or node.module.startswith("app.talk.gateways.openclaw.")
                ):
                    lines.append(node.lineno)
            if lines:
                importers[str(path.relative_to(REPO))] = sorted(set(lines))
    return importers


# ── 1. the plugin folder and manifest ───────────────────────────────────────

def test_openclaw_moved_to_plugin_with_manifest():
    assert not OLD_MODULE.exists(), "services/gateways/openclaw.py must be moved, not copied"
    assert (PLUGIN_DIR / "gateway.py").is_file()
    manifest = json.loads((PLUGIN_DIR / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["id"] == "openclaw"
    assert manifest["provides"] == "gateway"
    assert manifest["gateway_class"] == "OpenClawGateway"

    spec = importlib.util.spec_from_file_location(
        "plugins.openclaw.gateway_manifest_test", PLUGIN_DIR / "gateway.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    assert issubclass(mod.OpenClawGateway, GatewayBase)
    assert mod.OpenClawGateway.gateway_id == "openclaw"

    # The plugin must not reach back into the old core module path.
    src = (PLUGIN_DIR / "gateway.py").read_text(encoding="utf-8")
    assert "app.talk.gateways.openclaw" not in src


# ── 2. the core no longer imports openclaw ──────────────────────────────────

def test_core_does_not_import_openclaw_at_startup():
    importers = _importers_of_old_path()
    assert importers == {}, importers


def test_gateway_manager_has_no_openclaw_references():
    src = (REPO / 'app' / 'talk' / 'gateway_manager.py').read_text(encoding="utf-8")
    assert "openclaw" not in src.lower()
    assert "DEFAULT_GATEWAY_ID = " in src


# ── 3. default gateway and honest missing-gateway answer ─────────────────────

def _run_python(code: str, env_extra: dict | None = None) -> str:
    env = dict(os.environ)
    env.pop("AGENT_GATEWAY", None)
    if env_extra:
        env.update(env_extra)
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    return proc.stdout.strip()


def test_default_gateway_comes_from_agent_gateway_env_else_tmux_agent():
    code = "import app.talk.gateway_manager as g; print(g.DEFAULT_GATEWAY_ID)"
    assert _run_python(code) == "tmux-agent"
    assert _run_python(code, {"AGENT_GATEWAY": "openclaw"}) == "openclaw"


def test_missing_gateway_is_named_and_never_silently_replaced(monkeypatch, tmp_path, restore_sys_modules):
    plugins_dir = tmp_path / "plugins"
    _write_fake_plugin(plugins_dir)
    gm_mod, mgr = _load_fresh_manager(monkeypatch, plugins_dir)
    assert "fake-gateway" in mgr._gateways

    # Requested but not installed: error names it; the registered fake does not answer.
    q: queue.Queue = queue.Queue()
    mgr.stream_to_queue(q, "hello", "sess-1", gateway_id="openclaw")
    events = _drain(q)
    assert events and events[-1]["type"] == "error"
    assert "openclaw" in events[-1]["error"]
    assert "not installed" in events[-1]["error"]

    # The default also never falls to a different gateway when it is missing.
    monkeypatch.setattr(gm_mod, "DEFAULT_GATEWAY_ID", "tmux-agent")
    q2: queue.Queue = queue.Queue()
    mgr.stream_to_queue(q2, "hello", "sess-1", gateway_id=None)
    events2 = _drain(q2)
    assert events2 and events2[-1]["type"] == "error"
    assert "tmux-agent" in events2[-1]["error"]


# ── 4. app starts without plugins/openclaw and answers via a fake gateway ───

@pytest.fixture(scope="module")
def app_client():
    with pytest.MonkeyPatch.context() as mp:
        for var in ("CLERK_PUBLISHABLE_KEY", "VITE_CLERK_PUBLISHABLE_KEY",
                    "CLERK_SECRET_KEY", "CANVAS_REQUIRE_AUTH"):
            mp.delenv(var, raising=False)
        from app.factory import create_app
        app, _ = create_app(config_override={"TESTING": True})
        from app.pages.canvas import canvas_bp
        from app.talk.conversation import conversation_bp
        if "canvas" not in app.blueprints:
            app.register_blueprint(canvas_bp)
        if "conversation" not in app.blueprints:
            app.register_blueprint(conversation_bp)
        yield app.test_client()


def test_app_starts_without_openclaw_and_answers_through_fake_gateway(
    app_client, monkeypatch, tmp_path, restore_sys_modules
):
    plugins_dir = tmp_path / "plugins"
    _write_fake_plugin(plugins_dir)
    gm_mod, mgr = _load_fresh_manager(monkeypatch, plugins_dir)
    assert "openclaw" not in mgr._gateways

    import app.talk.conversation as conv
    monkeypatch.setattr(conv, "gateway_manager", mgr)
    monkeypatch.setattr(conv, "_tts_generate_b64", lambda text, **kw: "QUJD")
    monkeypatch.setattr(conv, "save_conversation_turn", lambda **kw: None)
    monkeypatch.setattr(conv, "log_conversation", lambda *a, **kw: None)
    monkeypatch.setattr(conv, "log_metrics", lambda m: None)
    fake_server = types.ModuleType("server")
    fake_server.get_zai_direct_response = lambda *a, **kw: "FLASH"
    monkeypatch.setitem(sys.modules, "server", fake_server)

    resp = app_client.post(
        "/api/conversation?stream=1",
        buffered=False,
        json={"message": "hello there", "tts_provider": "groq",
              "gateway_id": "fake-gateway"},
    )
    assert resp.status_code == 200
    lines = [json.loads(l) for l in resp.get_data(as_text=True).splitlines() if l.strip()]
    done = [e for e in lines if e.get("type") == "text_done"]
    assert done and done[-1]["response"] == "fake answer", lines


# ── 5. app starts with plugins/openclaw present and finds it as a plugin ────

def test_app_finds_openclaw_as_a_plugin_when_present(monkeypatch, restore_sys_modules):
    gm_mod, mgr = _load_fresh_manager(monkeypatch, REPO / "plugins")
    assert "openclaw" in mgr._gateways
    gw = mgr.get("openclaw")
    assert gw is not None and gw.gateway_id == "openclaw"
    assert type(gw).__name__ == "OpenClawGateway"
    info = mgr._info.get("openclaw", {})
    assert info.get("source") == "plugin:openclaw"
    assert info.get("name") == "OpenClaw"
